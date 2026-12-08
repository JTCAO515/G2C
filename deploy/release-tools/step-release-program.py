# Step 21 (schema 63 -> 67 in one reviewed chain: 0064 #2534, 0065 #2545, 0066 #2551, 0067 #2573; coordinator
# 12-08 option b). Every image accepts exactly its own migration chain, so the four migrations go in under the one
# anchor demo-schema67 (from_version 63, deploy/hk/schema_chain.py) instead of four images and four downtimes.
# Plain L releases do not use this file. The three release identities come from the gate.
"""B-only schema cutover after the 59 chain (S line, generalized from first59-release-program): one step, or one
reviewed chain under a single anchor (deploy/hk/schema_chain.py).

Preflight is read-only; apply is one-shot. Runs on the Hong Kong host as root from
/srv/g2c-beta/probes/step<TARGET>-release-<day>/ with its gate.json next to it:

    python3 -B step-release-program.py <dir>/gate.json            # preflight
    python3 -B step-release-program.py <dir>/gate.json --apply    # one cutover

Order: close API (drain proof) -> stop worker -> original data snapshot and safety export
with the old operator image (schema 1..FROM) -> `demo_schema.upgrade(target=TARGET)` with the
new operator image (the 63 -> 67 chain: 0064-0067 under one signed anchor) -> the original rows
and sequences are unchanged, the tables the four downs would drop are empty, cj_ops_console and the
gated roles stay NOLOGIN, the 59 and every later anchor are COMPLETE -> both selectors switch atomically ->
API/worker start on the new image -> readiness and a final idle proof. Any failure after
ingress closes leaves API/worker stopped for reconciliation: it never starts the FROM binary
on TARGET and never rewinds data. Source CI, reviews, the release range and hk-verify are
checked before the gate is written; the gate pins the exact images that hk-verify compared.
"""
import fcntl,hashlib,json,os,re,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path('/srv/g2c-beta')
# Release identities, set from the gate by main() (40 hex each): SOURCE is the step-21 main head (L2's build-61
# release merge, coordinator 12-08); OLD is the running app (the previous step's source); OLD_OPERATOR is the operator that compose.env selects
# (CJ_BETA_OPERATOR_IMAGE, checked below), NOT backup.image: the backup pin may name another operator (on 12-07 HK
# the selector named 9c2deba0 while backup.image held 86effffb), and it is only saved and then moved, never compared.
# Every image is still checked by id and by its revision label against them below; the new operator must know exactly TARGET.
SOURCE=OLD=OLD_OPERATOR=None
# The S21 gate list (coord/reminders.md 12-08 lines 104, 107, 121, 125, 146, 164; coordinator 12-09: plus #2570,
# #2569 and #2554, which change the images; #2558, #2564 and #2572 are workstation tools and tests only): the step-21
# source must contain each of these merges. HK has no git: step-gate.sh checks every one with `git merge-base --is-ancestor` before it writes
# the gate and records the list there; this program refuses a gate whose list is not exactly this one.
SOURCE_CONTAINS={
    '#2534 0064_roadbook_place_cache':'dbdb026d290d35394ab0e02113de6fcfc21d9ffa',
    '#2545 0065_signin_password':'3ca95e3a31e073b4ad60d2fd40f388ac6a100918',
    '#2551 0066_signin_admin':'e3fa152405df7b56c39584089cd4d38306742d9f',
    '#2573 0067_signin_admin_actions':'d2c6932244ea18794cd4920afe2931fed6539ea8',
    '#2537 access_log quota_exceeded':'bb55686b7436020f16866a5de65326f95a585098',
    '#2538 s55 taxi quota':'7ac8c1f718149f9451852a910d4effcb0be1be88',
    '#2542 sign-in retention':'eb4ca7bb41d940b03ac1ca4236d131f9c6a3b1ab',
    '#2543 Google iOS client':'1edea9bf2d1121b64a433de593013e98ebc34902',
    '#2544 verification mail':'cc58a20c8a139e73f114ae0a29be2a51923325a2',
    '#2549 sign-in C8 follow-ups':'e3c8d71271c3e07394fce6cd080b489776e04728',
    '#2571 cleanup confirmation digest':'798c5d39c0793f32b8d3bdbaba01efe8fd51c624',
    '#2575 P0-C allergy tasting safety':'6bdacb26f68c3bb706c7252dfcbcf122bf01038f',
    '#2578 P0-B entry rules':'190c0b817fdf9b8b2bafcdcdccf5e87ee2f6d887',
    '#2580 P0-A dialogue history':'0e5951685e24547541f04c4094d503ff95e408dd',
    '#2583 Apple revocation':'791c84e5c785f2f0f52fdc4eef4fdd4847ad5722',
    '#2570 sign-in pool plugin and quota':'9915103c0895e20d416900a77ec96ceed0b7f3ae',
    '#2569 user admin P2 live lookup':'949ef9970d2f8ffeb570f5b4029c0375865266ea',
    '#2554 migration checks by registry':'fbb5cfae86865601eadc6e8da7ce130a5dd0348e',
}
FROM,TARGET=63,67
FILES=('common.env','api.env','worker.env','operator.env','deploy/hk/compose.yaml','deploy/hk/compose.local-pg.yaml')
# 0064-0067 add no column to an existing table and write no row: 0064 creates cj_roadbook_place_cache, 0065
# cj_signin_password, 0066 two roles, cj_signin_staff_audit and an email match function, 0067 only changes 0066's
# audit constraints and policies; on cj_message_scope they add a grant, a policy and replace cj_demo_guard_invitation
# (0065, 0067). Every original row and sequence must stay byte-identical; a later step that adds a column lists it here.
ADDED_COLUMNS={}
# Pool accounts (0063: a Demo scope row with no invitation digest). None exists at 63 on HK (formal sign-in is not
# open; JT, later) and 0064-0067 write none: checked at 63 below, and the byte-identical comparison covers the rest.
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

# Every in-image program checks with assert: refuse to run at all if the interpreter would skip them (-O or
# PYTHONOPTIMIZE from an env file; Opus P3 on #2590).
PREFIX=("import sys\nif sys.flags.optimize:raise SystemExit('step program checks need python without -O')\n"
        "from pathlib import Path;import json;from deploy.hk.configuration import load_secret_environment;"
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

# Read-only at 67, as the HK operator (initdb superuser) sees the catalog; each query's rows must be exactly these
# (L1 0065 and L3 0066/0067 expectations 12-08; values read from PostgreSQL 17 at 67). scripts/hk_demo_local_check.py
# runs the same table in the rehearsal.
READBACK={
    # cj_signin_admin: 18 column privileges, no table-level grant (so no DELETE anywhere)
    "SELECT count(*) FROM information_schema.column_privileges WHERE grantee='cj_signin_admin'":[[18]],
    "SELECT count(*) FROM information_schema.role_table_grants WHERE grantee='cj_signin_admin'":[[0]],
    # the one SECURITY DEFINER function in public (0066; owner and ACL checked by require_signin_email_match)
    "SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
    "WHERE n.nspname='public' AND p.prosecdef ORDER BY 1":[['cj_signin_admin_find_email(text)']],
    "SELECT tablename||'.'||policyname||'.'||cmd FROM pg_policies WHERE 'cj_signin_admin'=ANY(roles) ORDER BY 1":[
        ['cj_message_scope.signin_admin_act.UPDATE'],['cj_message_scope.signin_admin_read.SELECT'],
        ['cj_signin_identity.signin_admin_read.SELECT'],['cj_signin_password.signin_admin_read.SELECT'],
        ['cj_signin_pool.signin_admin_read.SELECT'],['cj_signin_staff_audit.signin_admin_audit.INSERT']],
    "SELECT tablename,count(*) FROM pg_policies WHERE tablename IN "
    "('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit') GROUP BY 1 ORDER BY 1":[
        ['cj_roadbook_place_cache',4],['cj_signin_password',6],['cj_signin_staff_audit',5]],
    # cj_message_scope keeps exactly its 63 trigger; the new tables carry only their reviewed ones
    "SELECT tgname FROM pg_trigger WHERE tgrelid='public.cj_message_scope'::regclass AND NOT tgisinternal ORDER BY 1":[
        ['cj_demo_guard_invitation']],
    "SELECT tgrelid::regclass::text||'.'||tgname FROM pg_trigger WHERE tgrelid IN ('public.cj_roadbook_place_cache'::regclass,"
    "'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) AND NOT tgisinternal ORDER BY 1":[
        ['cj_roadbook_place_cache.cj_roadbook_place_cache_stamp'],['cj_signin_password.cj_signin_password_guard'],
        ['cj_signin_password.cj_signin_password_no_truncate'],['cj_signin_staff_audit.cj_signin_staff_audit_append_only'],
        ['cj_signin_staff_audit.cj_signin_staff_audit_no_truncate']],
    "SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid IN ('public.cj_roadbook_place_cache'::regclass,"
    "'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) ORDER BY 1":[
        ['cj_roadbook_place_cache',True,True],['cj_signin_password',True,True],['cj_signin_staff_audit',True,True]],
    # Opus P3 on #2590: who else may touch the new tables, and the trigger functions behind them. Owners are compared
    # with 0063's cj_signin_pool (the HK operator), never named.
    "SELECT g.table_name||'.'||g.grantee||'.'||string_agg(g.privilege_type,',' ORDER BY g.privilege_type) "
    "FROM information_schema.role_table_grants g JOIN pg_class c ON c.oid=('public.'||g.table_name)::regclass "
    "WHERE g.table_schema='public' AND g.table_name IN ('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit') "
    "AND g.grantee<>pg_get_userbyid(c.relowner) GROUP BY g.table_name,g.grantee ORDER BY 1":[
        ['cj_roadbook_place_cache.cj_local_cleanup.DELETE,SELECT'],['cj_roadbook_place_cache.cj_m1_runtime.INSERT,SELECT'],
        ['cj_signin_password.cj_local_cleanup.DELETE,SELECT'],['cj_signin_password.cj_signin_worker.SELECT'],
        ['cj_signin_staff_audit.cj_local_cleanup.DELETE,SELECT']],
    "SELECT g.table_name||'.'||g.grantee||'.'||g.privilege_type||'.'||count(*) "
    "FROM information_schema.column_privileges g JOIN pg_class c ON c.oid=('public.'||g.table_name)::regclass "
    "WHERE g.table_schema='public' AND g.table_name IN ('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit') "
    "AND g.grantee<>pg_get_userbyid(c.relowner) GROUP BY g.table_name,g.grantee,g.privilege_type ORDER BY 1":[
        ['cj_roadbook_place_cache.cj_local_cleanup.SELECT.4'],['cj_roadbook_place_cache.cj_m1_runtime.INSERT.4'],
        ['cj_roadbook_place_cache.cj_m1_runtime.SELECT.4'],['cj_signin_password.cj_local_cleanup.SELECT.5'],
        ['cj_signin_password.cj_signin_admin.SELECT.2'],['cj_signin_password.cj_signin_worker.INSERT.2'],
        ['cj_signin_password.cj_signin_worker.SELECT.5'],['cj_signin_password.cj_signin_worker.UPDATE.3'],
        ['cj_signin_staff_audit.cj_local_cleanup.SELECT.5'],['cj_signin_staff_audit.cj_local_cleanup.UPDATE.1'],
        ['cj_signin_staff_audit.cj_signin_admin.INSERT.3']],
    "SELECT relname,relowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass) FROM pg_class "
    "WHERE oid IN ('public.cj_roadbook_place_cache'::regclass,'public.cj_signin_password'::regclass,"
    "'public.cj_signin_staff_audit'::regclass) ORDER BY 1":[
        ['cj_roadbook_place_cache',True],['cj_signin_password',True],['cj_signin_staff_audit',True]],
    # their trigger functions: invoker rights, fixed search_path, owned by the operator
    "SELECT DISTINCT p.oid::regprocedure::text,p.prosecdef,array_to_string(p.proconfig,';'),"
    "p.proowner=(SELECT relowner FROM pg_class WHERE oid='public.cj_signin_pool'::regclass) FROM pg_proc p "
    "JOIN pg_trigger t ON t.tgfoid=p.oid WHERE t.tgrelid IN ('public.cj_roadbook_place_cache'::regclass,"
    "'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) AND NOT t.tgisinternal ORDER BY 1":[
        ['cj_roadbook_place_cache_stamp()',False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_signin_password_guard()',False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_signin_reject_truncate()',False,'search_path=pg_catalog, public, pg_temp',True],
        ['cj_signin_staff_audit_append_only()',False,'search_path=pg_catalog, public, pg_temp',True]],
    # ... and EXECUTE for nobody but their owner (a NULL ACL would mean PUBLIC)
    "SELECT count(*) FROM pg_proc p WHERE p.oid IN (SELECT tgfoid FROM pg_trigger WHERE tgrelid IN "
    "('public.cj_roadbook_place_cache'::regclass,'public.cj_signin_password'::regclass,'public.cj_signin_staff_audit'::regclass) "
    "AND NOT tgisinternal) AND (p.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(p.proacl) a WHERE a.grantee<>p.proowner))":[
        [0]],
}

QUALIFY=PREFIX+(
    "from deploy.hk import demo_schema,schema_chain;import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION READ ONLY')\n"
    "  assert migrate.applied(db)==list(range(1,"+str(TARGET+1)+"))\n"
    # Every table a down of the chain would drop is empty (newest first: 0067, 0066, 0065, 0064).
    "  demo_schema.rollback_step_rows(db,"+str(TARGET)+")\n"
    "  assert db.execute(\"SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_ops_console'\").fetchall()==[(False,)]\n"
    # Login-gated roles (cj_signin_worker, later ones too): NOLOGIN, or LOGIN with JT's signed marker for this lineage.
    "  demo_schema.require_login_gated_roles(db,Path('/control'),checkpoint.identity(db)[1])\n"
    # 0066's email match owner: NOLOGIN, no members, the definer function as reviewed.
    "  demo_schema.require_signin_email_match(db)\n"
    # Grants, policies, triggers and RLS: the checkpoint export compares tables, rows and sequences only (L3 on #2590).
    "  for query,want in "+repr(sorted(READBACK.items()))+":\n"
    "   assert [list(r) for r in db.execute(query).fetchall()]==want,query\n"
    # Pool rows: none before formal sign-in opens; from then on the byte-identical row comparison covers them.
    +("  assert db.execute("+repr(POOL_ROWS)+").fetchone()==(0,)\n" if TARGET==63 else "")
    +"".join("  assert db.execute("+repr('SELECT count(*) FROM '+table+' WHERE NOT ('+predicate+')')+").fetchone()==(0,)\n"
             for table,(_,predicate) in ADDED_COLUMNS.items())+
    "  prior=checkpoint.verified(Path('/control/demo-schema59.json'))\n"
    "  assert prior['state']=='COMPLETE' and prior['from_version']==55\n"
    # 60..63 and 67: one anchor each, 67 recording its chain start; 64..66 have none (never a HK schema).
    "  for n in schema_chain.signed_anchors("+str(TARGET)+"):\n"
    "   marker=checkpoint.verified(Path('/control/demo-schema%d.json'%n))\n"
    "   assert marker['state']=='COMPLETE' and marker.get('from_version')==schema_chain.CHAIN_FROM.get(n) and marker['lineage']==prior['lineage']\n"
    "  assert not any(Path('/control/demo-schema%d.json'%n).exists() for n in range("+str(FROM+1)+","+str(TARGET)+"))\n"
    "  print('SCHEMA"+str(TARGET)+"_QUALIFIED')")

# Read-only, at FROM: no pool account; 0063's cj_signin_worker exists; nothing of 0064-0067 exists yet.
NEW_TABLES=('cj_roadbook_place_cache','cj_signin_password','cj_signin_staff_audit')
EXPECT=PREFIX+(
    "import migrate\n"
    "with checkpoint.operator()as pair:\n db=pair[0]\n with db.transaction():\n"
    "  db.execute('SET TRANSACTION READ ONLY')\n"
    "  assert migrate.applied(db)==list(range(1,"+str(FROM+1)+"))\n"
    "  role=lambda name:db.execute('SELECT count(*) FROM pg_roles WHERE rolname=%s',(name,)).fetchone()[0]\n"
    "  print(json.dumps(dict(pool_rows=db.execute("+repr(POOL_ROWS)+").fetchone()[0],"
    "signin_role=role('cj_signin_worker'),admin_role=role('cj_signin_admin'),email_match_role=role('cj_signin_email_match'),"
    "new_tables=[t for t in "+repr(NEW_TABLES)+" if db.execute('SELECT to_regclass(%s)',('public.'+t,)).fetchone()[0] is not None],"
    # default privileges would add grants READBACK refuses at 67: find them here, before the stop
    "default_acl=db.execute('SELECT count(*) FROM pg_default_acl').fetchone()[0])))")
EXPECTED=dict(pool_rows=0,signin_role=1,admin_role=0,email_match_role=0,new_tables=[],default_acl=0)
# The reviewed 0064-0067 texts and downs (main at d2c69322, unchanged since). SOURCE comes from the gate, so the new
# operator must also carry exactly these; read from inside the image before anything stops (Opus P2 on ccd5a402).
MIGRATION_SHA256={
    'backend/migrations/0064_roadbook_place_cache.sql':'9dfe265788e5950ce80c94540965c8d69f80210e44ba6f73ce6d64fd37121c88',
    'backend/migrations/0065_signin_password.sql':'6f74af4711db02552fcf183e98f00e18ab70153c03622150987819989a51e773',
    'backend/migrations/0066_signin_admin.sql':'6e5e8187e351fd3d59b814d535afe8b29f0a5104ea8b6d6de2c23db25b3bb00b',
    'backend/migrations/0067_signin_admin_actions.sql':'47c7d16435187ab3f13d6361e2dca1dfcbad3e51e7a439caae07050dd156e2c0',
    'backend/migrations/down/0064_roadbook_place_cache.down.sql':'d35a37bf83edfd3b849cd3db6cdd7825e154c5e0fc139d5c04749c180e8d35ca',
    'backend/migrations/down/0065_signin_password.down.sql':'d34748bed6737b002c1611c2c54a3cc929fee3432dda395780dbc3b535066270',
    'backend/migrations/down/0066_signin_admin.down.sql':'a735e55f25826d7b292a490956ef4aee8c4f1ae579ba9ac4650655775fd584f9',
    'backend/migrations/down/0067_signin_admin_actions.down.sql':'ab209580864191fa63d880855f2ff66c598db454a74310cc15f88d0756c7cabd',
}
# The new operator must apply 64..67 as one chain from 63 (deploy/hk/schema_chain.py).
CHAIN_PROGRAM="from deploy.hk import schema_chain;print(schema_chain.CHAIN_FROM.get("+str(TARGET)+"))"
# QUALIFY is written here but runs in the new operator after the database is at TARGET: every demo_schema and
# schema_chain name it uses must exist in that image (e.g. require_signin_email_match, #2592), checked before the stop.
QUALIFY_NAMES=sorted(set(re.findall(r'\b(demo_schema|schema_chain)\.([A-Za-z_]+)',QUALIFY)))
QUALIFY_NAMES_PROGRAM=("from deploy.hk import demo_schema,schema_chain;m=dict(demo_schema=demo_schema,schema_chain=schema_chain);"
                       "print([n for n in "+repr(QUALIFY_NAMES)+" if not hasattr(m[n[0]],n[1])])")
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
    if contains!=SOURCE_CONTAINS:raise ValueError('gate must record the exact S21 source list (step-gate.sh)')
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
        raise ValueError('new operator image must carry the reviewed 0064-0067 migrations')
    if run(gate['operator_image_id'],CHAIN_PROGRAM).decode().strip()!=str(FROM):
        raise ValueError('new operator image must apply %d..%d as one chain from %d'%(FROM+1,TARGET,FROM))
    if run(gate['operator_image_id'],QUALIFY_NAMES_PROGRAM).decode().strip()!='[]':
        raise ValueError('new operator image must provide every check QUALIFY calls')
    def backup_idle():
        state=subprocess.run(['systemctl','is-active','g2c-beta-backup.service'],stdout=subprocess.PIPE,
            universal_newlines=True).stdout.strip()
        # Only a known idle state passes; anything else, including an unreadable state, refuses.
        if state not in ('inactive','failed'):
            raise ValueError('daily backup must be idle (state %r); retry after it finishes'%state)
    backup_idle()
    window();unchanged()
    expected=json.loads(run(gate['previous_operator_image_id'],EXPECT))
    if expected!=EXPECTED:raise ValueError('schema%d with no pool account and nothing of 0064-0067 required'%FROM)
    print(json.dumps(dict(stage='STEP%d_PREFLIGHT_PASS'%TARGET,ledger=before['ledger'],source=SOURCE,
        previous_source=OLD,previous_operator_source=OLD_OPERATOR,schema=expected)),flush=True)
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
        if run(gate['operator_image_id'],QUALIFY).decode().splitlines()!=['SCHEMA%d_QUALIFIED'%TARGET]:
            raise ValueError('schema%d qualification required'%TARGET)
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
            rollback='check-rollback %d (0067..0064 empty) then downs 0067..0064 to %d and the %s image; no schema%d restart on %d'%(TARGET,FROM,OLD[:8],FROM,TARGET),
            provider_calls=0))
        print('STEP%d_CUTOVER_PASS'%TARGET,flush=True)
    except BaseException:
        if closed:command(base+['stop','-t','20','api','worker'])
        raise

if __name__=='__main__':main()
