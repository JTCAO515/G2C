"""Formal sign-in pool subjects into the Hong Kong rosters (#1883; runbook signin-hk-runbook-open v4.3 step 1b).

Every new formal account takes one pool subject (`demo_accounts pool` + `insert`). The API and the worker refuse to
start unless each such subject is in all of the rosters their start-up checks read (deploy/hk/configuration.py):

  common.env  CJ_BETA_SUBJECTS_JSON            invited synthetic subjects
              CJ_BETA_DEMO_SUBJECTS_JSON       == the `m4-synthetic-demo-` part of the above, at most 256
              CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON  a full Lio list (coordinator 12-08, P3-8, runbook
                                               appendix A): when present it must hold every demo subject and the
                                               new ones go in with them; absent stays absent; a subset is refused
  api.env     CJ_BETA_TYPED_MEMORY_POLICY_B64 | _GZIP_B64   local-memory-typed.1: profiles + travel_contexts
              CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON           planning subjects (assembly pair + demo) must be in it
  worker.env  CJ_BETA_MEMORY_RUN_POLICY_B64 | _GZIP_B64     local-memory-run.2: the same collection + selections

Not touched: CJ_BETA_ASSEMBLY_*_SUBJECTS_JSON (exactly the bilingual assembly pair, a pool subject there stops the
worker), the Lio grey-release subsets (CJ_LIO_ANSWER_LAYOUT_ / CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON: formal accounts
stay out until the coordinator makes them full) and the plug-in rosters (deploy/hk/plugin_roster.py: G2C@01-99 only).

usage: s-signin-pool-roster.py show            read-only: per file sha256 and roster sizes, how many demo subjects
                                               there are, whether all demo subjects share one memory profile (the
                                               template `add` copies), whether api and worker are stopped, and
                                               the memory-gate list's size and whether it is full (when present)
       s-signin-pool-roster.py add N           1 <= N <= 50 fresh `m4-synthetic-demo-<12 [a-z0-9]>` subjects, made
                                               on the host, appended to every roster above with the profile,
                                               travel contexts and selection all current demo subjects share (refused
                                               when they differ). Only adds: every existing subject and every other
                                               line stays as it is. API and worker must be stopped (step 1b window);
                                               the three candidates pass the loaders of compose.env's image offline
                                               (load_secret_environment + Runtime.load, api and worker) before any
                                               file is replaced. Prints the subjects (they are no secret: the
                                               database holds them) for the `pool` / `insert` runs that follow
       s-signin-pool-roster.py restore PROBE   puts the changed lines of one `add` back (PROBE is the probe name
                                               its report gave, roster-add-<UTC stamp>-<pid>): only while every file
                                               is still exactly what that `add` wrote; result must equal its
                                               `before` sha256; same offline loader check; API and worker stopped
       s-signin-pool-roster.py readd PROBE     appends again the subjects of an earlier `add` (its probe name) that a
                                               `restore` took out, e.g. pool subjects already in the database: none
                                               may be in any roster now; otherwise exactly `add` (same template,
                                               checks, report and a new roster-add-... probe that `restore` takes back)

Each write: the lock of s-worker-flag.sh / s-signin-flag.py / s-signin-hk.py (probes/common-flag.lock); refused
while the backup runs; files replaced atomically with their owner and mode; on any failure every file that holds
what this run wrote is put back. The probe directory (0700) keeps only the old values of the changed lines (rosters
and memory policies, no credential) and the report; nothing prints a file line, a policy or a credential.

The part in HOST runs on Hong Kong as root under Python 3.6 (`ssh ... python3 -E - <mode> [arg]`, program on stdin).
"""
from pathlib import Path
import re
import subprocess
import sys

SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', 'root@47.83.147.176']
PROBE = re.compile(r'roster-add-[0-9]{8}T[0-9]{6}Z-[0-9]{1,7}')
MAX_BATCH = 50

# Runs on the Hong Kong host (python3 -E; kept to 3.6, standard library only). The pure part (above MAIN) is also
# what the tests run; the side effects only start below MAIN.
HOST = r'''
import base64,fcntl,gzip,hashlib,io,json,os,re,secrets,signal,stat,subprocess,sys,zlib
from datetime import datetime,timezone
from pathlib import Path
if not __debug__:raise SystemExit('run with assertions on (python3 -E, no -O)')
SUBJECTS='CJ_BETA_SUBJECTS_JSON';DEMO='CJ_BETA_DEMO_SUBJECTS_JSON'
GATE='CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON'   # full Lio list in common.env (P3-8); optional
TYPED=('CJ_BETA_TYPED_MEMORY_POLICY_B64','CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64')
MESSAGE='CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON'
RUN=('CJ_BETA_MEMORY_RUN_POLICY_B64','CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64')
KEYS={'common':(SUBJECTS,DEMO,GATE),'api':TYPED+(MESSAGE,),'worker':RUN}
DEMO_RE=re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')
ALPHABET='abcdefghijklmnopqrstuvwxyz0123456789'
MAX_DEMO=256;MAX_BATCH=50;ENV_LIMIT=65536;POLICY_LIMIT=262144
digest=lambda b:hashlib.sha256(b).hexdigest()

def lines(raw):return raw.split(b'\n')
def name(line):return line.split(b'=',1)[0].strip()
def find(raw,key):
    """Index of the one line `key=...`; None when absent; refuses a key that appears twice."""
    hits=[i for i,l in enumerate(lines(raw)) if name(l)==key.encode()]
    assert len(hits)<=1,key+' appears more than once; nothing written'
    return hits[0] if hits else None
def value(raw,key):
    i=find(raw,key)
    return None if i is None else lines(raw)[i].split(b'=',1)[1].decode('utf8')
def with_value(raw,key,new):
    i=find(raw,key);assert i is not None,key+' missing'
    ls=lines(raw);ls[i]=key.encode()+b'='+new.encode('utf8')
    return b'\n'.join(ls)
def one_of(raw,keys):
    present=[k for k in keys if find(raw,k) is not None]
    assert len(present)==1,'exactly one of '+'/'.join(keys)+' required; nothing written'
    return present[0]
def dumps_like(old,obj):
    """Same separators as the value it replaces (the loaders accept both)."""
    return json.dumps(obj,separators=(', ',': ') if ', ' in old else (',',':'))
def policy_decode(key,text):
    raw=base64.b64decode(text,validate=True)
    if key.endswith('_GZIP_B64'):
        inflater=zlib.decompressobj(16+zlib.MAX_WBITS);raw=inflater.decompress(raw,POLICY_LIMIT+1)
        assert inflater.eof and not inflater.unused_data,key+' is not one complete gzip member'
    assert len(raw)<=POLICY_LIMIT,key+' over the policy limit'
    return json.loads(raw.decode('utf8'))
def policy_encode(key,obj):
    raw=json.dumps(obj,separators=(',',':'),ensure_ascii=False).encode('utf8')
    assert len(raw)<=POLICY_LIMIT,key+' would exceed the policy limit'
    if key.endswith('_GZIP_B64'):
        buf=io.BytesIO()
        with gzip.GzipFile(fileobj=buf,mode='wb',mtime=0) as g:g.write(raw)   # one member, no name, fixed time
        raw=buf.getvalue()
    return base64.b64encode(raw).decode()
def shared(mapping,subjects,what):
    """The one value every current demo subject has in `mapping` (the template for new subjects)."""
    values={json.dumps(mapping[s],sort_keys=True) for s in subjects}
    assert len(values)==1,'demo subjects do not share one '+what+'; nothing written'
    return json.loads(values.pop())
def gate_list(raw):
    """The memory-gate list as backend/cj_api/lio_memory_gate.py accepts it (distinct names, none blank), else refused.
    An empty or blank value is off for everybody there: refused here too (delete the line or make it full by hand)."""
    try:g=json.loads(raw)
    except (ValueError,RecursionError):g=None
    assert type(g) is list and all(type(x) is str and x.strip() for x in g) and len(set(g))==len(g),\
        GATE+' is not a list of distinct non-blank names; nothing written'
    return g
def templates(files):
    """Everything `add` copies from the current demo subjects, checked for being one value each."""
    common,api,worker=files['common'],files['api'],files['worker']
    demo=json.loads(value(common,DEMO) or '[]')
    assert demo,'no demo subject to copy the memory profile from; nothing written'
    tk=one_of(api,TYPED);typed=policy_decode(tk,value(api,tk))
    rk=one_of(worker,RUN);run=policy_decode(rk,value(worker,rk))
    message=json.loads(value(api,MESSAGE) or 'null')
    assert type(message) is list and set(demo)<=set(message),MESSAGE+' must list every demo subject; nothing written'
    gate=value(common,GATE)
    if gate is not None:
        assert set(demo)<=set(gate_list(gate)),GATE+' must list every demo subject (a full list); nothing written'
    for s in demo:
        assert s in typed['collection']['profiles'] and s in run['collection']['collection']['profiles'] and s in run['selections'],\
            'a demo subject without a memory profile or selection; nothing written'
    return dict(profile=shared(typed['collection']['profiles'],demo,'typed profile'),
                travel=shared(typed['travel_contexts'],demo,'typed travel context list'),
                run_profile=shared(run['collection']['collection']['profiles'],demo,'run profile'),
                run_travel=shared(run['collection']['travel_contexts'],demo,'run travel context list'),
                selection=shared(run['selections'],demo,'run selection'))
def fresh(existing,n,choice=secrets.choice):
    assert 1<=n<=MAX_BATCH,'1 to %d subjects per batch'%MAX_BATCH
    out=[]
    while len(out)<n:
        s='m4-synthetic-demo-'+''.join(choice(ALPHABET) for _ in range(12))
        if s not in existing and s not in out:out.append(s)
    return out
def add(files,new):
    """New bytes of the three files with `new` appended to every roster; only the roster lines change."""
    common,api,worker=files['common'],files['api'],files['worker']
    t=templates(files)
    subjects=json.loads(value(common,SUBJECTS));demo=json.loads(value(common,DEMO))
    assert all(DEMO_RE.fullmatch(s) for s in new) and len(set(new))==len(new) and not set(new)&set(subjects),'bad new subjects'
    assert len(demo)+len(new)<=MAX_DEMO,'the demo roster would exceed %d'%MAX_DEMO
    tk=one_of(api,TYPED);typed=policy_decode(tk,value(api,tk))
    rk=one_of(worker,RUN);run=policy_decode(rk,value(worker,rk))
    message=json.loads(value(api,MESSAGE))
    gate=None if value(common,GATE) is None else gate_list(value(common,GATE))
    assert not set(new)&(set(message)|set(typed['collection']['profiles'])|set(run['selections'])|set(gate or ())),\
        'a new subject is already in a memory roster; nothing written'
    for s in new:
        typed['collection']['profiles'][s]=t['profile'];typed['travel_contexts'][s]=t['travel']
        run['collection']['collection']['profiles'][s]=t['run_profile'];run['collection']['travel_contexts'][s]=t['run_travel']
        run['selections'][s]=t['selection']
    common_new=with_value(with_value(common,SUBJECTS,dumps_like(value(common,SUBJECTS),subjects+new)),
                          DEMO,dumps_like(value(common,DEMO),demo+new))
    if gate is not None:common_new=with_value(common_new,GATE,dumps_like(value(common,GATE),gate+new))
    out=dict(common=common_new,
             api=with_value(with_value(api,tk,policy_encode(tk,typed)),MESSAGE,dumps_like(value(api,MESSAGE),message+new)),
             worker=with_value(worker,rk,policy_encode(rk,run)))
    for f in ('api','worker'):assert len(out[f])<=ENV_LIMIT,f+'.env would exceed the loader limit; nothing written'
    for f in out:
        keep=lambda raw:[l for l in lines(raw) if name(l).decode('utf8','replace') not in KEYS[f]]
        assert keep(out[f])==keep(files[f]) and len(lines(out[f]))==len(lines(files[f])),'a line other than a roster would change'
    return out
def sizes(files):
    common,api,worker=files['common'],files['api'],files['worker']
    demo=json.loads(value(common,DEMO) or '[]')
    out=dict(subjects=len(json.loads(value(common,SUBJECTS) or '[]')),demo=len(demo))
    if value(common,GATE) is not None:
        try:g=gate_list(value(common,GATE));out.update(memory_gate=len(g),memory_gate_full=set(demo)<=set(g))
        except AssertionError:out.update(memory_gate=None,memory_gate_full=False)   # the other sizes still print
    tk=[k for k in TYPED if find(api,k) is not None];rk=[k for k in RUN if find(worker,k) is not None]
    if len(tk)==1:p=policy_decode(tk[0],value(api,tk[0]));out.update(typed_profiles=len(p['collection']['profiles']),typed_encoding=tk[0])
    if len(rk)==1:p=policy_decode(rk[0],value(worker,rk[0]));out.update(run_selections=len(p['selections']),run_encoding=rk[0])
    m=value(api,MESSAGE)
    if m is not None:out.update(typed_message=len(json.loads(m)))
    return out
def changed_lines(before,after):
    """{file: {key: old line value}} for the keys whose line differs (what `restore` writes back)."""
    out={}
    for f in before:
        for k in KEYS[f]:
            if find(before[f],k) is not None and value(before[f],k)!=value(after[f],k):out.setdefault(f,{})[k]=value(before[f],k)
    return out
def readd_subjects(saved):
    """The subjects of an earlier `add` (its saved.json), checked, for `readd`."""
    s=saved.get('subjects') if isinstance(saved,dict) else None
    assert type(s) is list and 1<=len(s)<=MAX_BATCH and all(type(x) is str and DEMO_RE.fullmatch(x) for x in s) \
        and len(set(s))==len(s),'that probe holds no valid subject list; nothing written'
    return s
def restored(current,saved):
    out=dict(current)
    for f,keys in saved.items():
        for k,v in keys.items():out[f]=with_value(out[f],k,v)
    return out

MAIN=__name__=='__main__'
# common.env reaches the containers through env_file, read only when a container is created: start with a recreate.
START=('then start (never docker start): cd /srv/g2c-beta && docker compose --env-file compose.env -f deploy/hk/compose.yaml '
       '-f deploy/hk/compose.local-pg.yaml up -d --no-deps --force-recreate worker, then the same for api')
if MAIN:
    R=Path('/srv/g2c-beta');PATHS={'common':R/'common.env','api':R/'api.env','worker':R/'worker.env'}
    API_C='g2c-beta-api-1';WORKER_C='g2c-beta-worker-1';OWNER=(10001,10001)
    mode=sys.argv[1];arg=sys.argv[2] if len(sys.argv)>2 else None
    assert (mode=='show' and arg is None) or (mode=='add' and re.fullmatch(r'[0-9]{1,2}',arg or '')) \
        or (mode in('restore','readd') and re.fullmatch(r'roster-add-[0-9]{8}T[0-9]{6}Z-[0-9]{1,7}',arg or '')),'bad argument'
    def sh(argv,timeout=120):
        r=subprocess.run(argv,cwd=str(R),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout)
        return r.returncode,r.stdout
    def read(f):
        p=PATHS[f];fd=os.open(str(p),os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as h:
            st=os.fstat(h.fileno());assert stat.S_ISREG(st.st_mode),p.name+' must be a regular file'
            if f!='common':assert stat.S_IMODE(st.st_mode)==0o600 and (st.st_uid,st.st_gid)==OWNER,p.name+' must be a 0600 file owned by 10001:10001'
            raw=h.read(4*ENV_LIMIT+1)
        assert len(raw)<=4*ENV_LIMIT,p.name+' too large'
        return raw
    def running(c):
        # Only a missing container counts as stopped; any other inspect failure counts as running (nothing written).
        r=subprocess.run(['docker','inspect','--format','{{.State.Running}}',c],cwd=str(R),stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
        if r.returncode!=0:return b'No such object' not in r.stderr and b'No such container' not in r.stderr
        return r.stdout.strip()!=b'false'
    LEFTOVER=('.common.env.roster*','.api.env.roster*','.worker.env.roster*')
    def compose_image():
        tags=[l.split(b'=',1)[1].strip().decode() for l in (R/'compose.env').read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_BETA_IMAGE']
        assert len(tags)==1,'one CJ_BETA_IMAGE in compose.env required'
        return tags[0]
    # In a throw-away container of the image: the role's loaders on the candidate files; fixed words or a class name only.
    CHECK=("import json,re,sys\nrole=sys.argv[1]\ntry:\n from deploy.hk.configuration import Runtime,load_secret_environment\n"
           " load_secret_environment(role)\n Runtime.load('/tmp/roster-check',worker=role=='worker').close()\n out=dict(ok=True)\n"
           "except Exception as x:\n m=str(x) if isinstance(x,ValueError) else ''\n"
           " out=dict(ok=False,error=m if re.fullmatch(r'[A-Za-z][A-Za-z_ ]{0,100}',m) else type(x).__name__)\nprint(json.dumps(out))")
    def precheck(cand,image):
        out={}
        for role in ('api','worker'):
            c,o=sh(['docker','run','--rm','--network=none','--read-only','--tmpfs','/tmp','--user','10001:10001',
                    '--memory','805306368','--log-driver','none','--env-file',str(cand['common']),
                    '-v',str(cand[role])+':/run/secrets/'+role+'.env:ro','--entrypoint','python',image,'-B','-c',CHECK,role],timeout=180)
            got=None
            try:got=json.loads(o.decode().strip().splitlines()[-1]) if c==0 else None
            except (ValueError,IndexError):pass
            out[role]=got if isinstance(got,dict) else dict(ok=False,error='no answer')
        return out
    def replace(f,content,current):
        p=PATHS[f];assert p.read_bytes()==current,p.name+' changed under us'
        st=os.lstat(str(p));tmp=p.with_name('.'+p.name+'.roster.'+str(os.getpid()))
        fd=os.open(str(tmp),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,'wb') as h:
                os.fchown(h.fileno(),st.st_uid,st.st_gid);os.fchmod(h.fileno(),stat.S_IMODE(st.st_mode))
                h.write(content);h.flush();os.fsync(h.fileno())
            tmp.replace(p)
        finally:
            if tmp.exists():tmp.unlink()
        d=os.open(str(p.parent),os.O_RDONLY);os.fsync(d);os.close(d)
        assert p.read_bytes()==content,p.name+' read-back differs'
    files={f:read(f) for f in PATHS}
    if mode=='show':
        out=dict(sha256={f:digest(b) for f,b in files.items()},api_running=running(API_C),worker_running=running(WORKER_C),
                 leftover=sorted(p.name for g in LEFTOVER for p in R.glob(g)))  # a killed run's candidates: delete them
        try:out.update(sizes(files))
        except Exception as e:out.update(sizes='unreadable: '+type(e).__name__)
        try:templates(files);out.update(one_shared_template=True)
        except AssertionError as e:out.update(one_shared_template=False,why=str(e)[:120])
        except Exception as e:out.update(one_shared_template=False,why='unreadable: '+type(e).__name__)  # never a value
        print(json.dumps(out,sort_keys=True));sys.exit(0)
    lockfile=open(str(R/'probes/common-flag.lock'),'a')
    try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:raise SystemExit('another api/worker flag change is running')
    if sh(['systemctl','is-active','g2c-beta-backup.service'])[1].decode().strip() not in('inactive','failed'):raise SystemExit('backup running')
    assert not running(API_C) and not running(WORKER_C),'api and worker must be stopped (step 1b window); nothing written'
    signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    if mode=='readd':
        A=R/'probes'/arg;assert A.is_dir() and (A/'saved.json').is_file(),'no such add probe'
        again=readd_subjects(json.loads((A/'saved.json').read_text()))
    if mode in('add','readd'):   # a readd is an add of known subjects: same probe kind, so `restore` takes it back
        B=R/'probes'/('roster-add-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)
    else:
        B=R/'probes'/arg;assert B.is_dir() and (B/'saved.json').is_file(),'no such add probe'
        B=B/('restore-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)
    report=dict(mode=mode,probe=str(B),before={f:digest(b) for f,b in files.items()})
    def finish(code):
        try:
            with open(str(B/'result.json'),'w') as h:json.dump(report,h,sort_keys=True)
        except OSError:pass
        print(json.dumps(report,sort_keys=True),flush=True);sys.exit(code)
    new=None;cand={}
    try:
        if mode in('add','readd'):
            existing=set(json.loads(value(files['common'],SUBJECTS)))
            subjects=fresh(existing,int(arg)) if mode=='add' else again
            if mode=='readd':report.update(readd_of=arg)
            new=add(files,subjects)
            saved=changed_lines(files,new)
            with open(str(B/'saved.json'),'x') as h:json.dump(dict(saved=saved,after={f:digest(b) for f,b in new.items()},
                                                                  before=report['before'],subjects=subjects,
                                                                  readd_of=arg if mode=='readd' else None),h)
            os.chmod(str(B/'saved.json'),0o600)
            report.update(subjects=subjects,sizes_before=sizes(files),sizes_after=sizes(new))
        else:
            s=json.loads((B.parent/'saved.json').read_text())
            for f in PATHS:assert digest(files[f])==s['after'][f],PATHS[f].name+' is no longer what that add wrote; nothing written'
            new=restored(files,s['saved'])
            for f in PATHS:assert digest(new[f])==s['before'][f],'restored '+PATHS[f].name+' differs from that add\'s before'
            report.update(subjects_removed=len(s['subjects']),sizes_after=sizes(new))
        changed=[f for f in PATHS if new[f]!=files[f]]
        image=compose_image()
        for f in changed:
            p=PATHS[f];c=p.with_name('.'+p.name+'.roster-check.'+str(os.getpid()))
            fd=os.open(str(c),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as h:
                os.fchown(h.fileno(),*OWNER);os.fchmod(h.fileno(),0o600);h.write(new[f]);h.flush()
            cand[f]=c
        for f in PATHS:cand.setdefault(f,PATHS[f])
        pre=precheck(cand,image);report.update(precheck=pre)
        assert all(v.get('ok') is True for v in pre.values()),'the image loaders refuse the candidate files; nothing written'
        for f in ('worker','api','common'):
            if f in changed:replace(f,new[f],files[f])
        report.update(ok=True,after={f:digest(new[f]) for f in PATHS},
                      next=('operator container, per subject: demo_accounts pool <subject> --expires-at <RFC3339>, then insert <subject>; ' if mode=='add'
                            else 'operator container, per subject (runbook orphan step): inspect first; insert where pool ran, pool then insert where it never ran; ' if mode=='readd'
                            else '')+START)
    except BaseException as error:
        report.update(ok=False,error=type(error).__name__+': '+(str(error)[:200] if isinstance(error,AssertionError) else ''))
        if new is not None:
            restore={}
            for f in PATHS:
                try:
                    if new[f]!=files[f] and PATHS[f].read_bytes()==new[f]:replace(f,files[f],new[f]);restore[f]='ok'
                except BaseException as again:restore[f]='FAILED '+type(again).__name__
            report.update(restore=restore)
        finish(1)
    finally:
        for f,c in cand.items():
            if c!=PATHS[f] and c.exists():c.unlink()
    finish(0)
'''


def main(argv):
    ok = (argv == ['show'] or (len(argv) == 2 and argv[0] == 'add' and re.fullmatch(r'[0-9]{1,2}', argv[1])
                                and 1 <= int(argv[1]) <= MAX_BATCH)
          or (len(argv) == 2 and argv[0] in ('restore', 'readd') and PROBE.fullmatch(argv[1])))
    if not ok:
        print(__doc__.split('usage:', 1)[1].split('Each write', 1)[0], file=sys.stderr)
        return 2
    return subprocess.run(SSH + ['timeout', '900', 'python3', '-E', '-', *argv], input=HOST.encode(),
                          timeout=960).returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
