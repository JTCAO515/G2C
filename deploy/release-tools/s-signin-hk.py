"""Formal sign-in on the Hong Kong host: read-backs, egress, pg_hba and database login for the login-gated roles.

Runbook coord/notes/signin-hk-runbook-open.md (v4), C9 review P1-1, P1-2, P2-6. Run from the release checkout on the
Mac, like s-worker-flag.sh; one ssh, the host program comes on stdin and the database tool
(deploy/hk/signin_db_tool.py) runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env.
C9 never sees a credential: the role password is made on the host, given to the database tool on stdin, written
once into worker.env as the role's connection line and never printed, logged or copied.

usage: s-signin-hk.py readback                 read-only, no lock. Step 0 and every read-back: schema, roles,
                                               pg_hba (file rules), sign-in row counts, sign-in names in the three
                                               env files (counts only), role-login markers, worker memory (cgroup
                                               v1), retention timer, the image's common-password list (source kind)
       s-signin-hk.py pool-memory [--single SUBJECT]
                                               read-only, no lock (#3019): Memory rows of the formal pool accounts
                                               (common.env CJ_SIGNIN_POOL_SUBJECTS_JSON), counts only: items by status
                                               (a Lio suggestion is an item with status candidate), extraction jobs by
                                               state, suggestion decisions by operation, accounts with any row. With
                                               --single, one pool subject (refused unless on the roster; JT's own
                                               account, say) is counted apart from the others; it is never printed
       s-signin-hk.py egress                   read-only: DNS, TCP and TLS from the running worker to the three
                                               sign-in hosts on 443
       s-signin-hk.py keycheck                 read-only: a throw-away container of compose.env's image loads
                                               worker.env and builds the sign-in worker (load_worker, no network, no
                                               database) with METHODS and MAILER as written, or email/directmail
                                               when absent, so keys, allowlist and DirectMail credentials are checked
                                               before any switch; prints ok or the loader's fixed error text
       s-signin-hk.py hba-add ROLE             one `local postgres ROLE scram-sha-256` line right before
       s-signin-hk.py hba-remove ROLE          `local all all reject` (after the include and the base line), HUP,
                                               read back; on any failure the file is put back and PG reloaded
       s-signin-hk.py open ROLE                password -> offline loader check of the candidate worker.env ->
                                               ALTER ROLE ROLE LOGIN PASSWORD <SCRAM verifier> -> one real login ->
                                               worker.env gets the connection line (atomic, 10001 0600) -> a
                                               throw-away worker-image container logs in with that very line.
                                               Any failure after the ALTER closes the role again and puts
                                               worker.env back. The worker is not recreated (its sign-in is off
                                               until METHODS is set by s-worker-flag.sh, which recreates it).
       s-signin-hk.py close ROLE               worker.env loses the line, then NOLOGIN PASSWORD NULL and the
                                               role's sessions end. Refused while worker.env holds the switch that
                                               makes the worker use the role (turn that off first).
ROLE is a login-gated role, with its connection line and the switch that uses it: cj_signin_worker
(CJ_SIGNIN_WORKER_URI, CJ_FORMAL_SIGNIN_METHODS) or cj_signin_admin (CJ_SIGNIN_ADMIN_URI, CJ_SIGNIN_ADMIN_ENABLED;
L3 0066, refused by the loader check until the image registers the name). The role-login marker
(`python -B -m deploy.hk.demo_schema --mark-role-login ROLE`, operator container) is written after `open`; `close`
leaves it (deleting it is a deletion: report to the coordinator).
"""
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve()
TOOL = HERE.parents[1] / 'hk' / 'signin_db_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', 'root@47.83.147.176']
ROLES = {'cj_signin_worker': 'CJ_SIGNIN_WORKER_URI', 'cj_signin_admin': 'CJ_SIGNIN_ADMIN_URI'}
# The worker.env switch under which the worker connects as the role: `close` refuses while it is there (v4 P2-5).
GATES = {'cj_signin_worker': 'CJ_FORMAL_SIGNIN_METHODS', 'cj_signin_admin': 'CJ_SIGNIN_ADMIN_ENABLED'}
MODES = {'readback': 0, 'egress': 0, 'keycheck': 0, 'hba-add': 1, 'hba-remove': 1, 'open': 1, 'close': 1}
POOL_SUBJECT = re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')   # deploy/hk/plugin_roster.py POOL_SUBJECT

# Runs on the Hong Kong host (python3; kept to 3.6). TOOL_SOURCE is put in front by program().
HOST = r'''
import fcntl,hashlib,json,os,re,secrets,signal,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
if not __debug__:raise SystemExit('run with assertions on (python3 -E, no -O)')   # #2554 review P3-2
R=Path('/srv/g2c-beta');W=R/'worker.env';API=R/'api.env';COMMON=R/'common.env';CONTROL=R/'control'
PG='g2c-beta-postgres-1';WORKER='g2c-beta-worker-1'
HBA=R/'local-pg/pg/data/pg_hba.conf'
INCLUDE=b'include jt_workbench_hba.conf'
BASE=b'local postgres cj,cj_m1_runtime,cj_local_cleanup scram-sha-256'
REJECT=b'local all all reject'
ROLES=%(roles)r
GATES=%(gates)r
# configuration.py FORMAL_SIGNIN_WORKER (a test keeps them equal) and L3's admin connection and switch: names only.
NAMES=%(names)r
EGRESS=('appleid.apple.com','www.googleapis.com','dm.ap-southeast-1.aliyuncs.com')
OWNER=(10001,10001);LIMIT=65536
mode=sys.argv[1];role=sys.argv[2] if len(sys.argv)>2 else None
POOL_RE=re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')
assert (mode in('readback','egress','keycheck') and role is None) or (mode in('hba-add','hba-remove','open','close') and role in ROLES) or (mode=='pool-memory' and (role is None or POOL_RE.fullmatch(role))),'bad argument'
digest=lambda b:hashlib.sha256(b).hexdigest()
def sh(argv,data=None,timeout=120):
    r=subprocess.run(argv,cwd=str(R),input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    return r.returncode,r.stdout,r.stderr
def last_json(raw):
    lines=(raw or b'').decode('utf8','replace').strip().splitlines()
    try:return json.loads(lines[-1]) if lines else None
    except ValueError:return None
def db(request):
    """The database tool in the PG container; the request (and so the password) goes on stdin only."""
    code,out,err=sh(['docker','exec','-i',PG,'python','-B','-c',TOOL_SOURCE],json.dumps(request).encode(),timeout=120)
    if code!=0:
        refused=last_json(err)
        detail=refused.get('detail') if isinstance(refused,dict) and refused.get('result')=='SIGNIN_DB_TOOL_REFUSED' else 'exit '+str(code)
        raise RuntimeError('database tool: '+str(detail))
    got=last_json(out)
    if not isinstance(got,dict):raise RuntimeError('database tool: no answer')
    return got
def read_private(path):
    """Bytes of a 10001 0600 env file, with the loader's checks; never printed."""
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and (st.st_uid,st.st_gid)==OWNER,path.name+' must be a 0600 file owned by 10001:10001'
        raw=f.read(LIMIT+1)
    assert len(raw)<=LIMIT,path.name+' over the loader limit'
    return raw
def names(raw):return [l.split(b'=',1)[0].strip() for l in raw.split(b'\n')]
def count(raw,k):return names(raw).count(k.encode())
def env_counts():
    # worker.env with the loader's checks; api.env and common.env are only counted by name here.
    files={'worker.env':read_private(W),'api.env':API.read_bytes(),'common.env':COMMON.read_bytes()}
    return {f:{k:count(raw,k) for k in NAMES} for f,raw in files.items()}
def inspect(name):
    code,out,_=sh(['docker','inspect',name])
    return json.loads(out.decode())[0] if code==0 else None
def memory():
    s=inspect(WORKER)
    if s is None:return None
    base=Path('/sys/fs/cgroup/memory/docker')/s['Id']
    read=lambda n:int((base/n).read_text().strip()) if (base/n).exists() else None
    mib=lambda v:None if v is None else round(v/1048576,1)
    rss=None
    if (base/'memory.stat').exists():
        for line in (base/'memory.stat').read_text().splitlines():
            k,_,v=line.partition(' ')
            if k=='total_rss':rss=int(v)
    # max_usage includes page cache; total_rss is what the process itself holds (v4 review P3-9).
    return dict(cgroup='v1' if base.exists() else 'not found',max_usage_mib=mib(read('memory.max_usage_in_bytes')),rss_mib=mib(rss),
                limit_mib=mib(read('memory.limit_in_bytes')),started_at=s['State'].get('StartedAt'),restarts=s.get('RestartCount'))
def timer():
    unit='g2c-signin-retention'
    out=dict(enabled=sh(['systemctl','is-enabled',unit+'.timer'])[1].decode().strip() or 'absent',
             active=sh(['systemctl','is-active',unit+'.timer'])[1].decode().strip())
    code,show,_=sh(['systemctl','show',unit+'.service','-p','Result','-p','ExecMainStatus','-p','ExecMainExitTimestamp'])
    for line in show.decode().splitlines():
        k,_,v=line.partition('=');out[k]=v
    return out
# Runs in the worker: what kind of common-password list the image carries (#2545; "sample" must never go live).
LIST=("import json\ntry:\n import cj_auth.formal_signin as f\n s=f.common_passwords()[0]\n"
      " k='seclists' if s.startswith('https://github.com/danielmiessler/SecLists/') else 'sample' if s.startswith('sample') else 'other'\n"
      "except Exception as e:k='absent: '+type(e).__name__\nprint(json.dumps(k))")
def image():
    s=inspect(WORKER)
    code,out,_=sh(['docker','exec',WORKER,'python','-B','-c',LIST],timeout=60)
    return dict(running=s and s['Config']['Image'],common_passwords=last_json(out) if code==0 else 'unreadable')
def hba_lines():
    st=os.lstat(str(HBA))
    assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and (st.st_uid,st.st_gid)==OWNER,'pg_hba.conf must be a 0600 file owned by 10001:10001'
    return HBA.read_bytes()
def role_line(r):return ('local postgres '+r+' scram-sha-256').encode()
def hba_layout(raw):
    """Names of the lines only (no secrets live in this file): include, base, gated role lines, then the reject."""
    lines=raw.split(b'\n')
    gated={role_line(r):r for r in ROLES}
    out=[]
    for l in lines:
        out.append('include' if l==INCLUDE else 'base' if l==BASE else 'reject' if l==REJECT else gated.get(l,'other' if l.strip() else 'empty'))
    return out
def egress():
    code=("import json,socket,ssl,time\nout={}\nfor h in %%r:\n t=time.monotonic();r=dict(dns=False,tcp=False,tls=False)\n"
          " try:\n  a=socket.getaddrinfo(h,443,type=socket.SOCK_STREAM);r['dns']=bool(a)\n"
          "  with socket.create_connection((h,443),timeout=5) as s:\n   r['tcp']=True\n"
          "   with ssl.create_default_context().wrap_socket(s,server_hostname=h) as t2:r['tls']=t2.version()\n"
          " except Exception as e:r['error']=type(e).__name__\n r['ms']=int((time.monotonic()-t)*1000);out[h]=r\n"
          "print(json.dumps(out))")%%(EGRESS,)
    c,out,_=sh(['docker','exec',WORKER,'python','-B','-c',code],timeout=90)
    got=last_json(out) if c==0 else None
    ok=isinstance(got,dict) and set(got)==set(EGRESS) and all(v.get('dns') and v.get('tcp') and v.get('tls') for v in got.values())
    return ok,got
SOCKETS=R/'demo-auth-socket'
def sockets():
    out={}
    for name in ('login.sock','password.sock'):
        try:st=os.lstat(str(SOCKETS/name))
        except FileNotFoundError:out[name]=None;continue
        out[name]=dict(socket=stat.S_ISSOCK(st.st_mode),mode=oct(stat.S_IMODE(st.st_mode)),owner='%%d:%%d'%%(st.st_uid,st.st_gid))
    return out
# Counted in the worker's log since it started; lines are never printed (runbook steps 2-5).
KEYWORDS=('ACCOUNT_SIGNIN_MAIL_FAILED','ACCOUNT_SIGNIN_MAIL_SKIPPED','ACCOUNT_SIGNIN_MAIL_BUSY',
          'ACCOUNT_SIGNIN_LINK_NO_MAILER','DIRECTMAIL_SEND_FAILED','Traceback','explicit formal sign-in',
          # ADR-0017: the pool and the two site-wide daily caps
          'ACCOUNT_POOL_EXHAUSTED','ACCOUNT_POOL_DAILY_CAP','ACCOUNT_SIGNIN_MAIL_DAILY_CAP',
          # #2408: Apple revocation outcomes (fixed words only, never a code or a token); 'RETRY done=' counts retry rounds
          # that had due rows, not revoked rows
          'APPLE_REVOCATION_BUSY','APPLE_REVOCATION_DONE','APPLE_REVOCATION_EXCHANGE_FAILED','APPLE_REVOCATION_STAGED',
          'APPLE_REVOCATION_STAGE_FAILED','APPLE_REVOCATION_FAILED','APPLE_REVOCATION_RETRY done=','APPLE_REVOCATION_RETRY_FAILED')
def log_counts():
    s=inspect(WORKER)
    if s is None:return None
    c,out,err=sh(['docker','logs','--since',s['State']['StartedAt'],WORKER],timeout=120)
    if c!=0:return 'unreadable'
    text=(out or b'')+b'\n'+(err or b'')
    return dict(since=s['State']['StartedAt'],**{k:text.count(k.encode()) for k in KEYWORDS})
if mode=='readback':
    hba=hba_lines()
    report=dict(db=db({'action':'readback'}),env=env_counts(),hba_file=dict(sha256=digest(hba),lines=hba_layout(hba)),
                markers={r:(CONTROL/('role-login-'+r+'.json')).exists() for r in ROLES},
                memory=memory(),retention_timer=timer(),image=image(),sockets=sockets(),worker_log=log_counts(),
                # temporary files of an `open` that was killed (they may hold the connection line): names only
                leftover=sorted(p.name for g in ('.worker.env.signin*','.common.env.roster*','.api.env.roster*','.worker.env.roster*') for p in R.glob(g)))
    print(json.dumps(report,sort_keys=True));sys.exit(0)
def pool_roster(raw):
    """(present, subjects) of common.env's CJ_SIGNIN_POOL_SUBJECTS_JSON; a malformed roster is refused, never shown."""
    found=[l.split(b'=',1)[1] for l in raw.split(b'\n') if b'=' in l and l.split(b'=',1)[0].strip()==b'CJ_SIGNIN_POOL_SUBJECTS_JSON']
    assert len(found)<=1,'CJ_SIGNIN_POOL_SUBJECTS_JSON appears more than once in common.env'
    if not found:return False,[]
    try:pool=json.loads(found[0].decode('utf8'))
    except (ValueError,UnicodeError):raise AssertionError('the pool roster in common.env is not JSON') from None
    assert (isinstance(pool,list) and len(pool)<=256 and len(set(pool))==len(pool)
            and all(isinstance(s,str) and POOL_RE.fullmatch(s) for s in pool)),'the pool roster in common.env is malformed'
    return True,pool
if mode=='pool-memory':
    # #3019: counts only; the single subject (role) is checked against the roster here and in the tool, never printed.
    present,pool=pool_roster(COMMON.read_bytes())
    assert role is None or role in pool,'--single: that subject is not in the pool roster'
    print(json.dumps(dict(roster_present=present,**db({'action':'pool_memory','subjects':pool,'single':role})),sort_keys=True))
    sys.exit(0)
if mode=='egress':
    ok,got=egress();print(json.dumps(dict(ok=ok,hosts=got),sort_keys=True))
    sys.exit(0 if ok else 'egress check failed')
def compose_image():
    tags=[l.split(b'=',1)[1].strip().decode() for l in (R/'compose.env').read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_BETA_IMAGE']
    assert len(tags)==1,'one CJ_BETA_IMAGE in compose.env required'
    return tags[0]
def throwaway(image,env_file,program,socket=False):
    """The given image, no network, read-only, worker user; only the last stdout line is used (stderr dropped)."""
    argv=['docker','run','--rm','--network=none','--read-only','--tmpfs','/tmp','--user','10001:10001',
          '--env-file',str(COMMON),'-v',str(env_file)+':/run/secrets/worker.env:ro']
    if socket:argv+=['-v',str(R/'local-pg-socket')+':/run/g2c-pg:ro']
    c,out,_=sh(argv+['--entrypoint','python',image,'-B','-c',program],timeout=180)
    return last_json(out) if c==0 else None
# Runs in the throw-away container: the loader's own error texts are fixed words; anything else (a digit, a word over
# 15 letters, any other character) is reduced to the class name, so no key, secret or address can be printed.
KEYCHECK=("import json,os,re\nfrom deploy.hk.configuration import load_secret_environment\n"
          "try:\n load_secret_environment('worker')\n import deploy.hk.formal_signin as f\n e=dict(os.environ)\n"
          " e.setdefault('CJ_FORMAL_SIGNIN_METHODS','email');e.setdefault('CJ_FORMAL_SIGNIN_MAILER','directmail')\n"
          " w=f.load_worker(e)\n out=dict(ok=w is not None,methods=list(f.enabled_methods(e)),"
          "assumed=[k for k in ('CJ_FORMAL_SIGNIN_METHODS','CJ_FORMAL_SIGNIN_MAILER') if k not in os.environ])\n"
          "except Exception as x:\n m=str(x) if isinstance(x,ValueError) else ''\n"
          " out=dict(ok=False,error=m if re.fullmatch(r'[a-z][A-Za-z(),_-]{0,14}( [A-Za-z(),_-]{1,15}){0,12}',m) else type(x).__name__)\n"
          "print(json.dumps(out))")
if mode=='keycheck':
    read_private(W)
    got=throwaway(compose_image(),W,KEYCHECK)
    print(json.dumps(dict(result=got if isinstance(got,dict) else 'no answer'),sort_keys=True))
    sys.exit(0 if isinstance(got,dict) and got.get('ok') is True else 'keycheck failed')
lockfile=open(str(R/'probes/common-flag.lock'),'a')   # one api/worker change at a time (s-worker-flag.sh's lock)
try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
except OSError:raise SystemExit('another api/worker flag change is running')
if sh(['systemctl','is-active','g2c-beta-backup.service'])[1].decode().strip() not in('inactive','failed'):raise SystemExit('backup running')
stamp=datetime.now(timezone.utc).strftime('%%Y%%m%%dT%%H%%M%%SZ')
B=R/'probes'/('signin-'+mode+'-'+role+'-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)   # outside pgdata; never a copy of worker.env
def replace(path,content,current,owner_of):
    """Atomic: temporary file in the same directory, owner and mode of `owner_of`, fsync, rename, fsync the directory.
    `current` guards against an edit made by someone else since the file was read."""
    if current is not None:assert path.read_bytes()==current,path.name+' changed under us'
    st=os.lstat(str(owner_of))
    tmp=path.with_name('.'+path.name+'.signin.'+str(os.getpid()))
    fd=os.open(str(tmp),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode))
            f.write(content);f.flush();os.fsync(f.fileno())
        tmp.replace(path)
    finally:
        if tmp.exists():tmp.unlink()
    d=os.open(str(path.parent),os.O_RDONLY);os.fsync(d);os.close(d)
    assert path.read_bytes()==content,path.name+' read-back differs'
def hup():
    c,_,_=sh(['docker','kill','--signal','HUP',PG])
    if c!=0:raise RuntimeError('reload signal failed')
    time.sleep(2)
report=dict(mode=mode,role=role,probe=str(B))
def finish(code=0):
    try:
        with open(str(B/'result.json'),'w') as f:json.dump(report,f,sort_keys=True)
    except OSError:pass
    print(json.dumps(report,sort_keys=True),flush=True)
    sys.exit(code)
signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)
if mode in('hba-add','hba-remove'):
    raw=hba_lines();lines=raw.split(b'\n');line=role_line(role);gated={role_line(r) for r in ROLES}
    # Expected layout (C9 12-08): include, base, any gated role lines, the local reject, the rest untouched.
    assert len(lines)>3 and lines[0]==INCLUDE and lines[1]==BASE and REJECT in lines,'unexpected pg_hba.conf layout; nothing written'
    at=lines.index(REJECT)
    assert all(l in gated for l in lines[2:at]),'unexpected line before the local reject; nothing written'
    assert lines[at+1:].count(line)==0,'role line after the reject; fix by hand'
    state=db({'action':'readback'})
    assert state['hba']['errors']==0,'pg_hba.conf already has errors; nothing written'
    report.update(before=digest(raw))
    if mode=='hba-add':
        assert lines[2:at].count(line)==0,'role already has its line; nothing written'
        new=b'\n'.join(lines[:at]+[line]+lines[at:])
    else:
        assert lines[2:at].count(line)==1,'role has no line; nothing written'
        assert state['roles'][role].get('login') is not True,'role still has LOGIN: close it first; nothing written'
        new=b'\n'.join(l for l in lines if l!=line)
    with open(str(B/'pg_hba.before'),'xb') as f:f.write(raw)   # 0600 under the 0700 probe directory, outside pgdata
    os.chmod(str(B/'pg_hba.before'),0o600)
    want=[dict(type='local',database=['postgres'],users=[role],method='scram-sha-256',before_reject=True)] if mode=='hba-add' else []
    try:
        replace(HBA,new,raw,HBA);hup()
        got=db({'action':'readback'})['hba']
        assert got['errors']==0,'pg_hba.conf has errors after the change'
        assert got['rules'][role]==want,'pg_hba rules for the role are not as expected'
        report.update(ok=True,after=digest(new),rules=got['rules'][role],
                      note='file rules only; the rule in force is proven by the real login of `open`')
    except BaseException as error:
        report.update(ok=False,error=type(error).__name__+': '+str(error)[:200])
        # By content, not by a flag: a failure after the rename (directory fsync, read-back) still restores (v4 P3-6).
        if HBA.read_bytes()==new:
            try:
                replace(HBA,raw,new,HBA);hup()
                report.update(restore='ok' if digest(HBA.read_bytes())==report['before'] and db({'action':'readback'})['hba']['errors']==0 else 'check')
            except BaseException as again:report.update(restore='FAILED '+type(again).__name__)
        finish(1)
    finish(0)
name=ROLES[role]
if mode=='close':
    raw=read_private(W)
    assert count(raw,GATES[role])==0,GATES[role]+' is in worker.env: turn it off first (s-worker-flag.sh); nothing written'
    assert count(raw,name)<=1,name+' appears more than once; fix by hand'
    report.update(before=digest(raw))
    try:
        if count(raw,name):
            # Same stripped name as count() (#2554 review P3-4): a line written with spaces is removed too.
            new=b'\n'.join(l for l in raw.split(b'\n') if l.split(b'=',1)[0].strip()!=name.encode())
            replace(W,new,raw,W);report.update(after=digest(new))
        report.update(db=db({'action':'close','role':role}))
        assert count(read_private(W),name)==0,'line still there'
        assert db({'action':'readback'})['roles'][role].get('login') is False,'role still has LOGIN'
        report.update(ok=True,marker_left=(CONTROL/('role-login-'+role+'.json')).exists())
    except BaseException as error:
        # Safe to run again: the line is gone or not, the role is NOLOGIN or not; the report says which step failed.
        report.update(ok=False,error=type(error).__name__+': '+(str(error)[:200] if isinstance(error,(AssertionError,RuntimeError)) else ''))
        finish(1)
    finish(0)
# open
raw=read_private(W)
for f,counts in env_counts().items():assert counts[name]==0,name+' already in '+f+'; nothing written'
state=db({'action':'readback'})
assert state['roles'][role].get('exists') and state['roles'][role].get('login') is False,'role must exist and be NOLOGIN'
assert state['hba']['rules'][role]==[dict(type='local',database=['postgres'],users=[role],method='scram-sha-256',before_reject=True)],'run hba-add first'
s0=inspect(WORKER);IMAGE=compose_image()
assert s0 is not None and IMAGE==s0['Config']['Image'],'running worker image differs from compose.env CJ_BETA_IMAGE'
password=secrets.token_urlsafe(32)
assert re.fullmatch(r'[A-Za-z0-9_-]{43}',password)
line=(name+'=postgresql://'+role+':'+password+'@/postgres?host=%%2Frun%%2Fg2c-pg&port=5432&sslmode=disable').encode()
new=raw+line+b'\n' if raw.endswith(b'\n') or not raw else raw+b'\n'+line
assert len(new)<=LIMIT,'worker.env would exceed the loader limit'
others=lambda b:[l for l in b.split(b'\n') if l.split(b'=',1)[0]!=name.encode()]
assert others(new)==others(raw),'a line other than the role connection would change'
report.update(before=digest(raw))
LOADED=("import json,os\nfrom deploy.hk.configuration import load_secret_environment\nload_secret_environment('worker')\n"
        "print(json.dumps(dict(loaded=bool(os.environ.get(%%r)))))")%%(name,)
LOGIN=("import json,os,psycopg\nfrom deploy.hk.configuration import load_secret_environment\nload_secret_environment('worker')\n"
       "with psycopg.connect(os.environ[%%r],connect_timeout=5) as c:u=c.execute('SELECT current_user').fetchone()[0]\n"
       "print(json.dumps(dict(current_user=u)))")%%(name,)
candidate=W.with_name('.worker.env.signin-candidate.'+str(os.getpid()))
opened=False
try:
    fd=os.open(str(candidate),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:
        os.fchown(f.fileno(),*OWNER);os.fchmod(f.fileno(),0o600);f.write(new);f.flush();os.fsync(f.fileno())
    pre=throwaway(IMAGE,candidate,LOADED)
    assert pre==dict(loaded=True),'the image loader refuses the candidate worker.env (an image that does not register '+name+'?)'
    candidate.unlink()
    opened=True   # from here on a failure closes the role again
    report.update(db=db({'action':'open','role':role,'password':password}))
    replace(W,new,raw,W);report.update(after=digest(new))
    got=throwaway(IMAGE,W,LOGIN,socket=True)
    assert got==dict(current_user=role),'login with the written worker.env line failed'
    after=db({'action':'readback'})['roles'][role]
    assert after.get('login') is True and count(read_private(W),name)==1,'read-back differs'
    report.update(ok=True,login_with_worker_env=True,
                  next='operator container: python -B -m deploy.hk.demo_schema --mark-role-login '+role)
except BaseException as error:
    report.update(ok=False,error=type(error).__name__+': '+(str(error)[:200] if isinstance(error,(AssertionError,RuntimeError)) else ''))
    if candidate.exists():candidate.unlink()
    try:
        # By content (v4 P3-6): restored when worker.env is what this run wrote, even if the failure came after the rename.
        current=W.read_bytes()
        if current==new:replace(W,raw,new,W);report.update(env_restore='ok')
        elif current!=raw:report.update(env_restore='not done: worker.env changed by someone else')
    except BaseException as again:report.update(env_restore='FAILED '+type(again).__name__)
    if opened:
        try:db({'action':'close','role':role});report.update(role_restore='NOLOGIN')
        except BaseException as again:report.update(role_restore='FAILED '+type(again).__name__)
    finish(1)
finally:
    password=line=new=None
finish(0)
'''


def program(mode):
    names = sorted(NAMES)
    return 'TOOL_SOURCE=' + repr(TOOL.read_text()) + '\n' + HOST % dict(roles=ROLES, gates=GATES, names=tuple(names))


# configuration.py FORMAL_SIGNIN_WORKER plus L3's admin connection (deploy/tests/test_signin_hk_tools.py).
NAMES = frozenset({'CJ_FORMAL_SIGNIN_METHODS', 'CJ_FORMAL_SIGNIN_ADMISSION', 'CJ_FORMAL_SIGNIN_ALLOWLIST_JSON',
                   'CJ_FORMAL_SIGNIN_APPLE_AUDIENCE', 'CJ_FORMAL_SIGNIN_GOOGLE_AUDIENCE', 'CJ_SIGNIN_WORKER_URI',
                   'CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE', 'CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE',
                   'CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS', 'CJ_FORMAL_SIGNIN_DAILY_MAILS',
                   'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64', 'CJ_FORMAL_SIGNIN_CODE_KEY_B64', 'CJ_FORMAL_SIGNIN_MAILER',
                   'CJ_DIRECTMAIL_ACCESS_KEY_ID', 'CJ_DIRECTMAIL_ACCESS_KEY_SECRET', 'CJ_DIRECTMAIL_ACCOUNT_NAME',
                   'CJ_FORMAL_SIGNIN_APPLE_TEAM_ID', 'CJ_FORMAL_SIGNIN_APPLE_KEY_ID',
                   'CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64', 'CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64',  # #2408
                   'CJ_SIGNIN_ADMIN_URI', 'CJ_SIGNIN_ADMIN_ENABLED'})


def main(argv):
    if argv[:1] == ['pool-memory']:
        # #3019: `pool-memory` or `pool-memory --single SUBJECT`; the remote command line gets the subject alone.
        if argv[1:] == []:
            remote = ['pool-memory']
        elif len(argv) == 3 and argv[1] == '--single' and POOL_SUBJECT.fullmatch(argv[2]):
            remote = ['pool-memory', argv[2]]
        else:
            print(__doc__.split('usage:', 1)[1].split('ROLE is', 1)[0], file=sys.stderr)
            return 2
        return subprocess.run(SSH + ['timeout', '900', 'python3', '-E', '-', *remote], input=program(remote[0]).encode(),
                              timeout=960).returncode
    if not argv or argv[0] not in MODES or len(argv) != 1 + MODES[argv[0]] \
            or (MODES[argv[0]] and argv[1] not in ROLES):
        print(__doc__.split('usage:', 1)[1].split('ROLE is', 1)[0], file=sys.stderr)
        return 2
    assert all(re.fullmatch(r'[a-z_-]+', a) for a in argv)  # plain words on the remote command line
    return subprocess.run(SSH + ['timeout', '900', 'python3', '-E', '-', *argv], input=program(argv[0]).encode(),
                          timeout=960).returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
