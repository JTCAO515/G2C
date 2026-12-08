# Step 16 (schema 62 -> 63, 0063_formal_signin, #2338 b61b19dc; 12-17). The step-7 (62) Demo extension checks are
# gone: 0063 provisions nothing. Plain L releases do not use this file. The three release identities come from
# the gate (coordinator 12-03: the step-16 source is fixed only on 12-16, after this program is reviewed).
"""B-only single-step schema cutover after the 59 chain (S line, generalized from first59-release-program).

Preflight is read-only; apply is one-shot. Runs on the Hong Kong host as root from
/srv/g2c-beta/probes/step<TARGET>-release-<day>/ with its gate.json next to it:

    python3 -B step-release-program.py <dir>/gate.json            # preflight
    python3 -B step-release-program.py <dir>/gate.json --apply    # one cutover

Order: close API (drain proof) -> stop worker -> original data snapshot and safety export
with the old operator image (schema 1..FROM) -> `demo_schema.upgrade(target=TARGET)` with the
new operator image (#2017: one migration, its own signed anchor) -> the original rows and
sequences are unchanged, the tables the migration's down would drop are empty, cj_ops_console
stays NOLOGIN, the 59 and every later anchor are COMPLETE -> both selectors switch atomically ->
API/worker start on the new image -> readiness and a final idle proof. Any failure after
ingress closes leaves API/worker stopped for reconciliation: it never starts the FROM binary
on TARGET and never rewinds data. Source CI, reviews, the release range and hk-verify are
checked before the gate is written; the gate pins the exact images that hk-verify compared.
"""
import fcntl,hashlib,json,os,re,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path('/srv/g2c-beta')
# Release identities, set from the gate by main() (40 hex each): SOURCE is the step-16 main head with C7-B and
# #2338; OLD is the running app (step 15's source); OLD_OPERATOR is the operator that compose.env selects
# (CJ_BETA_OPERATOR_IMAGE, checked below), NOT backup.image: the backup pin may name another operator (on 12-07 HK
# the selector named 9c2deba0 while backup.image held 86effffb), and it is only saved and then moved, never compared.
# Every image is still checked by id and by its revision label against them below; the new operator must know 63.
SOURCE=OLD=OLD_OPERATOR=None
# The S16 gate list (coord/reminders.md, 12-16 line; coordinator 12-07): the step-16 source must contain each of
# these merges, and content B (C7, merged 12-16; its merge is named in the gate as 'content_b'). HK has no git:
# step-gate.sh checks every one with `git merge-base --is-ancestor` before it writes the gate and records the
# list there; this program refuses a gate whose list is not exactly this one plus content_b.
SOURCE_CONTAINS={
    '#2338 0063_formal_signin':'b61b19dc90f32d4da0d05ed13d6ae5ae2b2730e5',
    '#2442 CJ_LIO_PROMPT_V2':'6c05238c1dbe667fadcef10d0d63a900cb111c1e',
    '#2445 CJ_LIO_TARGETED_MAX':'96051f3e2da242b1b3aaf884bf8adc151825d38f',
    '#2434 tool-loop degrade':'782e2583a82eb2bdf702ed3f2b235ccdada7a9a6',
    '#2450 FACT_BLOCKS prerequisites':'7aaeed02e68ad427561f7fe4bd287ba35d55c9bc',
    '#2454 travel fact cards':'58dc93fbd7b87d3be7da099c300807fd87297fc3',
    '#2457 answer length 800/500':'8da95a6130b3962c9bb99c9cafada9bad8ae47ec',
    '#2460 red-line display filter':'59b745b582460b1405e121f68251e3515e21e2f3',
    '#2440 visa-free 2028':'4d05ab36d45581b8abebb4713f4522bd92d8eaf1',
    '#2463 red-line full-width prefix':'e9d669639b283123dd7e538c9ebd6206237d37ec',
    '#2473 skip-intake names via common.env':'9b18b62ccf0a0969fb7e12820985da5b7d78e441',
}
FROM,TARGET=62,63
FILES=('common.env','api.env','worker.env','operator.env','deploy/hk/compose.yaml','deploy/hk/compose.local-pg.yaml')
# 0063 adds no column to an existing table, and writes no row: it creates cj_signin_worker and four new tables,
# and on cj_message_scope only drops and re-adds cj_demo_invitation_shape (wider) and replaces
# cj_demo_guard_invitation (C8 12-03, checked against the 0063 text in main). Every original row and sequence
# must stay byte-identical; a later step that adds a column must list it here.
ADDED_COLUMNS={}
# Pool accounts (0063: a Demo scope row with no invitation digest). None may exist at 62, none is written by
# 0063, and the 63 down refuses while one exists; HK has no pool until formal sign-in opens (JT, later).
POOL_ROWS="SELECT count(*) FROM public.cj_message_scope WHERE demo_invite_digest IS NULL AND demo_invite_expires_at IS NOT NULL"

def command(arguments):
    return subprocess.check_output(arguments,stderr=subprocess.PIPE,timeout=300)

def inspect(name):return json.loads(command(['docker','inspect',name]))[0]
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def instant(value):return datetime.strptime(value,'%Y-%m-%dT%H:%M:%S.%f+00:00').replace(tzinfo=timezone.utc)
def idle(proof):
    return proof['global_pending']==proof['global_active']==0 and not any(
        proof[k].get(s,0)for k,states in (('background_states',('queued','running','publishing')),
            ('memory_states',('pending','inflight')))for s in states)

def selectors(raw):
    if b'\r'in raw:raise ValueError('canonical LF selector required')
    result={}
    for line in raw.decode().splitlines():
        if not line.strip()or line.startswith('#'):continue
        match=re.fullmatch(r'(CJ_BETA_IMAGE|CJ_BETA_OPERATOR_IMAGE)=([^\s]+)',line)
        if match is None or match[1]in result:raise ValueError('single canonical selector assignment required')
        result[match[1]]=match[2]
    if set(result)!={'CJ_BETA_IMAGE','CJ_BETA_OPERATOR_IMAGE'}:raise ValueError('complete canonical selectors required')
    return result

PREFIX=("from pathlib import Path;import json;from deploy.hk.configuration import load_secret_environment;"
        "load_secret_environment('recovery');from deploy.hk import checkpoint;")

def snapshot_program(tables=None,sequences=None):
    """Row-multiset hashes of the original tables (without any added column), plus sequences.

    jsonb minus a missing key is a no-op, so the same expression hashes the FROM and TARGET rows alike.
    """
    added={table:column for table,(column,_) in ADDED_COLUMNS.items()}
    return PREFIX+(
        "from deploy.hk import staging;import migrate,hashlib;from psycopg import sql\n"
        "added="+repr(added)+"\n"
        "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
        "  db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')\n"
        "  tables="+("[t for t in staging.business_tables(migrate.inventory(db))]" if tables is None else repr(tables))+"\n"
        "  names="+("staging.sequence_names(db)" if sequences is None else repr(sequences))+"\n"
        "  data={}\n"
        "  for t in tables:\n"
        "   rows=db.execute(sql.SQL(\"SELECT encode(sha256(convert_to((to_jsonb(r)-%s::text)::text,'UTF8')),'hex') FROM {} r ORDER BY 1\").format(sql.Identifier(*t.split('.'))),(added.get(t,''),)).fetchall()\n"
        "   data[t]=dict(count=len(rows),sha256=hashlib.sha256(''.join(x[0] for x in rows).encode('ascii')).hexdigest())\n"
        "  print(json.dumps({'tables':tables,'data':data,'sequences':staging.sequence_state(db,names)},sort_keys=True))")

QUALIFY=PREFIX+(
    "from deploy.hk import demo_schema;import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION READ ONLY')\n"
    "  assert migrate.applied(db)==list(range(1,"+str(TARGET+1)+"))\n"
    "  demo_schema.rollback_rows(db,"+str(TARGET)+")\n"
    "  assert db.execute(\"SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_ops_console'\").fetchall()==[(False,)]\n"
    # Login-gated roles (cj_signin_worker, later ones too): NOLOGIN, or LOGIN with JT's signed marker for this lineage.
    "  demo_schema.require_login_gated_roles(db,Path('/control'),checkpoint.identity(db)[1])\n"
    # Pool rows: none before formal sign-in opens; from then on the byte-identical row comparison covers them.
    +("  assert db.execute("+repr(POOL_ROWS)+").fetchone()==(0,)\n" if TARGET==63 else "")
    +"".join("  assert db.execute("+repr('SELECT count(*) FROM '+table+' WHERE NOT ('+predicate+')')+").fetchone()==(0,)\n"
             for table,(_,predicate) in ADDED_COLUMNS.items())+
    "  prior=checkpoint.verified(Path('/control/demo-schema59.json'))\n"
    "  assert prior['state']=='COMPLETE' and prior['from_version']==55\n"
    "  for n in range(60,"+str(TARGET+1)+"):\n"
    "   marker=checkpoint.verified(Path('/control/demo-schema%d.json'%n))\n"
    "   assert marker['state']=='COMPLETE' and 'from_version' not in marker and marker['lineage']==prior['lineage']\n"
    "  print('SCHEMA"+str(TARGET)+"_QUALIFIED')")

# Read-only, at FROM: no pool account and no cj_signin_worker role yet (0063 has not run on HK).
EXPECT=PREFIX+(
    "import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION READ ONLY')\n"
    "  assert migrate.applied(db)==list(range(1,"+str(FROM+1)+"))\n"
    "  print(json.dumps(dict(pool_rows=db.execute("+repr(POOL_ROWS)+").fetchone()[0],"
    "signin_role=db.execute(\"SELECT count(*) FROM pg_roles WHERE rolname='cj_signin_worker'\").fetchone()[0])))")
EXPECTED=dict(pool_rows=0,signin_role=0)
# The reviewed 0063 text (#2338 b61b19dc). SOURCE comes from the gate, so the new operator must also carry exactly
# this migration and its down; read from inside the image before anything stops (Opus P2 on ccd5a402).
MIGRATION_SHA256={'backend/migrations/0063_formal_signin.sql':
                      '98f3372f76ad5bbe8a4c7f3a7ee734e0e94ea4aa50ae1263751e3bdbf53097bf',
                  'backend/migrations/down/0063_formal_signin.down.sql':
                      '876539363822c1b1ea912bdf26e5333c1d8bfd11fdf8d0bdb57b8dc13404f046'}
MIGRATION_PROGRAM=("import hashlib,json,migrate;print(json.dumps({n:hashlib.sha256((migrate.ROOT/n).read_bytes()).hexdigest()"
                   "for n in "+repr(sorted(MIGRATION_SHA256))+"}))")
IDENTITY=re.compile('[0-9a-f]{40}')

def main(arguments=None):
    args=sys.argv[1:]if arguments is None else arguments
    if len(args)not in(1,2)or len(args)==2 and args[1]!='--apply':raise ValueError('explicit preflight or one apply required')
    global SOURCE,OLD,OLD_OPERATOR
    gate_path=Path(args[0]);gate=json.loads(gate_path.read_bytes())
    identities=(gate['source'],gate['previous_source'],gate['previous_operator_source'])
    if not all(type(x)is str and IDENTITY.fullmatch(x)for x in identities)or gate['source']in identities[1:]:
        raise ValueError('three exact release identities required, the new source differing from both')
    SOURCE,OLD,OLD_OPERATOR=identities
    contains=gate.get('source_contains')
    if(type(contains)is not dict or {k:v for k,v in contains.items()if k!='content_b'}!=SOURCE_CONTAINS or
            type(contains.get('content_b'))is not str or IDENTITY.fullmatch(contains['content_b'])is None or
            contains['content_b']in SOURCE_CONTAINS.values()):
        raise ValueError('gate must record the exact S16 source list and content B (step-gate.sh)')
    directory=gate_path.parent
    if re.fullmatch(r'step'+str(TARGET)+r'-release-20261[12][0-9]{2}',directory.name)is None or directory.parent!=ROOT/'probes':
        raise ValueError('fixed private release directory required')
    if digest(Path(__file__))!=gate['script_sha256']:raise ValueError('fixed reviewed release program required')
    def save(name,value):
        fd=os.open(str(directory/name),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb')as f:f.write(json.dumps(value,sort_keys=True).encode());f.flush();os.fsync(f.fileno())
        fd=os.open(str(directory),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    def window():
        now=datetime.now(timezone.utc);start=instant(gate['starts_at']);end=instant(gate['ends_at'])
        if not start<=now<end or not 0<(end-start).total_seconds()<=7200:
            raise ValueError('current bounded announced-idle window required')
    base=['docker','compose','--env-file',str(ROOT/'compose.env'),'-f',str(ROOT/'deploy/hk/compose.yaml'),
        '-f',str(ROOT/'deploy/hk/compose.local-pg.yaml')]
    lock=(ROOT/'probes/application-deploy.lock').open('r');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    window()
    if not gate['independent_review_approved']:raise ValueError('independent review of this program required')
    static={name:digest(ROOT/name)for name in FILES}
    if static!=gate['configuration_sha256']:raise ValueError('original configuration changed')
    selector=(ROOT/'compose.env').read_bytes()
    if hashlib.sha256(selector).hexdigest()!=gate['selector_sha256']:raise ValueError('original selector changed')
    if any(key in os.environ for key in ('CJ_BETA_IMAGE','CJ_BETA_OPERATOR_IMAGE')):
        raise ValueError('ambient selectors forbidden')
    if selectors(selector)!={'CJ_BETA_IMAGE':'g2c-beta:'+OLD,'CJ_BETA_OPERATOR_IMAGE':'g2c-beta-operator:'+OLD_OPERATOR}:
        raise ValueError('single exact original selectors required')
    for name,key,source in (('g2c-beta:'+SOURCE,'image_id',SOURCE),
            ('g2c-beta-operator:'+SOURCE,'operator_image_id',SOURCE),
            ('g2c-beta:'+OLD,'previous_image_id',OLD),
            ('g2c-beta-operator:'+OLD_OPERATOR,'previous_operator_image_id',OLD_OPERATOR)):
        item=inspect(name)
        if item['Id']!=gate[key]or item['Architecture']!='amd64'or item['Config']['Labels']['org.opencontainers.image.revision']!=source:
            raise ValueError('exact actual loaded image required')
    for role in ('api','worker'):
        item=inspect('g2c-beta-'+role+'-1')
        if(item['Image']!=gate['previous_image_id']or not item['State']['Running']or
                item['Config']['Labels']['org.opencontainers.image.revision']!=OLD or item['Config']['Cmd']!=[role]):
            raise ValueError('original running application required')
    control=(ROOT/'control/budget/adoption.json').read_bytes()
    expected_selector=selector
    def unchanged():
        if({name:digest(ROOT/name)for name in FILES}!=static or
                (ROOT/'control/budget/adoption.json').read_bytes()!=control or
                (ROOT/'compose.env').read_bytes()!=expected_selector):
            raise ValueError('original configuration or financial control changed')
        for name,key in (('g2c-beta:'+SOURCE,'image_id'),('g2c-beta-operator:'+SOURCE,'operator_image_id'),
                ('g2c-beta-operator:'+OLD_OPERATOR,'previous_operator_image_id')):
            if inspect(name)['Id']!=gate[key]:raise ValueError('pinned image tag changed')
    def run(image,program,*,write=False):
        flags=['docker','run','--pull=never','--rm','--network','none','--read-only','--tmpfs','/tmp',
            '--user','10001:10001','--env-file',str(ROOT/'common.env'),'--entrypoint','python']
        for source,target,mutable in (('operator.env','/run/secrets/operator.env',False),
                ('control','/control',write),('local-pg-socket','/run/g2c-pg',False),
                ('backups','/backups',write),('budget','/budget',False),
                ('probes/836-platform-release-proof-plan.json','/plan.json',False),
                ('probes/836-release-export.py','/export.py',False),
                ('836-platform-release-evidence','/evidence',False)):
            mount='type=bind,src='+str(ROOT/source)+',dst='+target+(''if mutable else',readonly')
            flags+=['--mount',mount]
        if write:unchanged();window()
        execution=['-B',program]if program=='/export.py'else['-B','-c',program]
        output=command(flags+[image,*execution])
        if write:window()
        return output
    def proof(image):return json.loads(run(image,'/export.py'))
    old_image=gate['previous_image_id'];new_image=gate['image_id']
    before=proof(old_image)
    if not idle(before)or before['ledger']!=gate['ledger']:raise ValueError('empty original financial anchor required')
    # The daily backup runs a pinned operator image (backup.image). A schema step must move that pin to
    # the new operator in the same cutover: on 2026-11-28 the first 03:00 backup after 60 -> 61 still ran
    # an operator that knew 55, failed, and left the service stopped for 45 minutes.
    backup_pin=ROOT/'backup.image'
    pinned_versions=int(run(gate['operator_image_id'],
        "from deploy.hk import checkpoint;print(len(checkpoint.versions()))").decode().strip())
    if pinned_versions!=TARGET:raise ValueError('new operator image must know exactly schema %d'%TARGET)
    if json.loads(run(gate['operator_image_id'],MIGRATION_PROGRAM))!=MIGRATION_SHA256:
        raise ValueError('new operator image must carry the reviewed 0063 migration')
    def backup_idle():
        state=subprocess.run(['systemctl','is-active','g2c-beta-backup.service'],stdout=subprocess.PIPE,
            universal_newlines=True).stdout.strip()
        # Only a known idle state passes; anything else, including an unreadable state, refuses.
        if state not in ('inactive','failed'):
            raise ValueError('daily backup must be idle (state %r); retry after it finishes'%state)
    backup_idle()
    window();unchanged()
    expected=json.loads(run(gate['previous_operator_image_id'],EXPECT))
    if expected!=EXPECTED:raise ValueError('schema%d with no pool account and no sign-in role required'%FROM)
    print(json.dumps(dict(stage='STEP%d_PREFLIGHT_PASS'%TARGET,ledger=before['ledger'],source=SOURCE,
        previous_source=OLD,previous_operator_source=OLD_OPERATOR,content_b=contains['content_b'],schema=expected)),flush=True)
    if '--apply'not in args:return
    save('intent.json',dict(source=SOURCE,gate_sha256=digest(gate_path),ledger=before['ledger'],
        original_selector_sha256=hashlib.sha256(selector).hexdigest(),configuration_sha256=static))
    closed=False
    try:
        backup_idle();unchanged();window();closed=True;command(base+['stop','-t','20','api'])
        drained=proof(old_image);save('drained.json',drained)
        if not idle(drained)or drained['ledger']!=before['ledger']:raise ValueError('new original during ingress close')
        unchanged();window();command(base+['stop','-t','20','worker']);window();unchanged()
        original=json.loads(run(gate['previous_operator_image_id'],snapshot_program()))
        save('original-data.json',original)
        pre=PREFIX+"m=checkpoint.export(Path('/backups/step"+str(TARGET)+"-before-'+"+repr(SOURCE[:8])+"),Path('/control'));print(json.dumps({'schema':m['schema'],'dump_sha256':m['dump_sha256'],'lineage':m['lineage']}))"
        backup=json.loads(run(gate['previous_operator_image_id'],pre,write=True));save('before-backup.json',backup)
        if backup['schema']!=list(range(1,FROM+1)):raise ValueError('original schema'+str(FROM)+' safety checkpoint required')
        window();unchanged()
        upgrade=PREFIX+"from deploy.hk import demo_schema;demo_schema.upgrade(Path('/control'),Path('/backups'),target="+str(TARGET)+")"
        if json.loads(run(gate['previous_operator_image_id'],EXPECT))!=EXPECTED:raise ValueError('schema%d expectation changed'%FROM)
        printed=run(gate['operator_image_id'],upgrade,write=True).decode()
        if len(re.findall(r'(?m)^PASS exact additive '+str(TARGET)+r' with original deletion fences and new signed local backup base$',printed))!=1:
            raise ValueError('one exact additive%d upgrade required'%TARGET)
        after=json.loads(run(gate['operator_image_id'],snapshot_program(original['tables'],list(original['sequences']))))
        save('schema%d-data.json'%TARGET,after)
        if after!=original:raise ValueError('original data or sequence changed during additive'+str(TARGET))
        run(gate['operator_image_id'],QUALIFY)
        upgraded=proof(new_image);save('schema%d-proof.json'%TARGET,upgraded)
        if not idle(upgraded)or upgraded['ledger']!=before['ledger']:raise ValueError('original ledger or drain changed')
        window();unchanged()
        updated=selector.decode()
        for key,old,new in (('CJ_BETA_IMAGE','g2c-beta:'+OLD,'g2c-beta:'+SOURCE),
                ('CJ_BETA_OPERATOR_IMAGE','g2c-beta-operator:'+OLD_OPERATOR,'g2c-beta-operator:'+SOURCE)):
            pattern=r'(?m)^'+key+'='+re.escape(old)+r'$'
            if len(re.findall(pattern,updated))!=1:raise ValueError('exact selector occurrence required')
            updated=re.sub(pattern,key+'='+new,updated)
        save('selector.before.json',dict(sha256=hashlib.sha256(selector).hexdigest()))
        kept=directory/'compose.before.env'
        fd=os.open(str(kept),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb')as f:f.write(selector);f.flush();os.fsync(f.fileno())
        p=ROOT/'compose.env';metadata=p.stat();temporary=directory/'compose.pending.env'
        fd=os.open(str(temporary),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,metadata.st_mode&0o777)
        with os.fdopen(fd,'wb')as f:f.write(updated.encode());f.flush();os.fsync(f.fileno())
        os.chown(str(temporary),metadata.st_uid,metadata.st_gid);unchanged();window();temporary.replace(p)
        expected_selector=updated.encode()
        if backup_pin.exists() or backup_pin.is_symlink():
            # Move the daily-backup pin to the new operator together with the selectors; keep the old one.
            pin_meta=backup_pin.lstat()
            if not stat.S_ISREG(pin_meta.st_mode):raise ValueError('regular backup image pin required')
            previous_pin=backup_pin.read_bytes()
            fd=os.open(str(directory/'backup.image.before'),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb')as f:f.write(previous_pin);f.flush();os.fsync(f.fileno())
            pin=('g2c-beta-operator:'+SOURCE+' '+gate['operator_image_id']+'\n').encode()
            pending=directory/'backup.image.pending'
            fd=os.open(str(pending),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,pin_meta.st_mode&0o777)
            with os.fdopen(fd,'wb')as f:f.write(pin);f.flush();os.fsync(f.fileno())
            os.chown(str(pending),pin_meta.st_uid,pin_meta.st_gid);pending.replace(backup_pin)
            # daily_backup_image.py reads the relative path backup.image: run it from ROOT, and an empty
            # selection (file not found) is a failure, never a match (#2121 review P1).
            selected=subprocess.check_output(['python3','-B',str(ROOT/'deploy/hk/daily_backup_image.py')],
                cwd=str(ROOT),stderr=subprocess.PIPE,timeout=60).strip()
            if not selected or selected!=pin.strip():raise ValueError('daily backup pin readback differs')
            save('backup-image.json',dict(before=previous_pin.decode().strip(),after=pin.decode().strip()))
        directory_fd=os.open(str(ROOT),os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory_fd)
        finally:os.close(directory_fd)
        unchanged();window();command(base+['up','-d','--no-deps','api','worker'])
        end=time.monotonic()+180
        while True:
            api=inspect('g2c-beta-api-1');worker=inspect('g2c-beta-worker-1')
            if api['Image']!=new_image or worker['Image']!=new_image:raise ValueError('new actual image differs')
            if api['State'].get('Health',{}).get('Status')=='healthy'and worker['State']['Running']:
                window();break
            if time.monotonic()>end:raise ValueError('new application readiness unknown')
            window();time.sleep(3)
        unchanged();window();post=proof(new_image);save('post.json',post)
        if not idle(post)or post['ledger']!=before['ledger']:raise ValueError('post-cutover original work requires reconciliation')
        window();save('result.json',dict(stage='STEP%d_CUTOVER_PASS'%TARGET,source=SOURCE,ledger=post['ledger'],
            image_id=new_image,operator_image_id=gate['operator_image_id'],schema=TARGET,
            rollback='check-rollback %d then down to %d and the %s image; no schema%d restart on %d'%(TARGET,FROM,OLD[:8],FROM,TARGET),
            provider_calls=0))
        print('STEP%d_CUTOVER_PASS'%TARGET,flush=True)
    except BaseException:
        if closed:command(base+['stop','-t','20','api','worker'])
        raise

if __name__=='__main__':main()
