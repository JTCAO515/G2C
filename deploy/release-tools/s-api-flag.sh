#!/bin/bash
# Set one API-only Me switch in /srv/g2c-beta/api.env, on the coordinator's separate order:
# - CJ_ME_PROFILE (#1883): after the compatible build is installed and the privacy policy is read back.
# - CJ_ME_MEMORY_UPDATES (#3399): after schema 0076, typed API and privacy readiness are verified.
# - CJ_ME_AVATAR (#3379): after schema 0075, policy and disclosure are verified and Build 102 is installed and checked.
# Image registration below checks configuration compatibility. The release owner verifies these release prerequisites.
# Derived from the reviewed step-21 annex tool coord/notes/s-step68-scripts/s-api-flag.sh (CJ_LIO_ANSWER_RICH, sha
# 24d8eb29da48) with the retired CJ_LIO_TRIP_AUTOSAVE pair logic taken out; the same rules as s-worker-flag.sh:
# - api.env holds the api's secrets: the file is never copied and no line of it is printed. Only its sha256 is
#   reported. `set` appends exactly one line, `unset` deletes exactly that line; every other line stays byte for byte.
# - `set` takes only `on`; `unset` restores the default off. CJ_ME_PROFILE_MIN_AGE is outside this tool's scope.
#   Refused if a managed name is in common.env, worker.env or switches.env.
#   The running image must accept the selected name in api.env.
# - only the api is recreated (`up -d --no-deps --force-recreate api`; worker and migrate untouched); about half a
#   minute without the App's API. Tell the coordinator before every run that changes something.
# - read-back runs load_secret_environment('api') inside the running api and reports only the managed settings.
# - one api/worker change at a time: the same lock as s-common-flag.sh and s-worker-flag.sh.
# - rollback: remove any key the target image does not accept before switching images. Undo multiple changes in reverse order.
# usage: s-api-flag.sh set <CJ_ME_PROFILE|CJ_ME_MEMORY_UPDATES|CJ_ME_AVATAR>=on
#        s-api-flag.sh unset <CJ_ME_PROFILE|CJ_ME_MEMORY_UPDATES|CJ_ME_AVATAR> <sha256-before-the-set|unchecked>
#            the sha256 is the "before" value printed by the `set` run being undone. The line is removed only if the
#            result equals it byte for byte; otherwise nothing is written (stop and tell the coordinator).
#            `unchecked` skips that comparison only; use it only when the coordinator says so.
#        s-api-flag.sh show
#            api.env sha256, managed key counts/locations, what the running image reads, preflight and registration.
set -euo pipefail
MODE=${1:?set|unset|show}; shift
KEYS='CJ_ME_(PROFILE|MEMORY_UPDATES|AVATAR)'
KEY_HELP='CJ_ME_PROFILE|CJ_ME_MEMORY_UPDATES|CJ_ME_AVATAR'
case "$MODE" in
    set) { [ $# -eq 1 ] && [[ "$1" =~ ^${KEYS}=on$ ]]; } \
             || { echo "set <$KEY_HELP>=on" >&2; exit 1; };;
    unset) { [ $# -eq 2 ] && [[ "$1" =~ ^${KEYS}$ && "$2" =~ ^([0-9a-f]{64}|unchecked)$ ]]; } \
               || { echo "unset <$KEY_HELP> <sha256|unchecked>" >&2; exit 1; };;
    show) [ $# -eq 0 ] || { echo 'show takes no argument' >&2; exit 1; };;
    *) echo 'set|unset|show' >&2; exit 1;;
esac
SSH=(ssh -i "$HOME/.ssh/g2c-beta.pem" -o BatchMode=yes root@47.83.147.176)
# Arguments are checked above against a fixed alphabet, so they can be passed as plain words.
timeout 1800 "${SSH[@]}" "python3 - $MODE $*" <<'PY'
import fcntl,hashlib,json,os,re,signal,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
if sys.flags.optimize:
    raise SystemExit('release checks require Python assertions')

R=Path('/srv/g2c-beta');A=R/'api.env';COMMON=R/'common.env';WORKER=R/'worker.env';NAME='g2c-beta-api-1'
PROFILE='CJ_ME_PROFILE';MEMORY_UPDATES='CJ_ME_MEMORY_UPDATES';AVATAR='CJ_ME_AVATAR'
KEYS=(PROFILE,MEMORY_UPDATES,AVATAR)
ON=dict.fromkeys(KEYS,'on')
OWNER=(10001,10001);LIMIT=65536   # compose runs the api as 10001:10001; the loader reads at most 65536 bytes
mode=sys.argv[1]
if mode=='set':
    assert len(sys.argv)==3,'bad argument'
    key,value=sys.argv[2].split('=',1);assert key in ON and value==ON[key],'bad argument'
elif mode=='unset':
    assert len(sys.argv)==4,'bad argument'
    key,expect=sys.argv[2],sys.argv[3];assert key in ON and re.fullmatch(r'[0-9a-f]{64}|unchecked',expect),'bad argument'
else:assert mode=='show' and len(sys.argv)==2,'bad argument';key=None
digest=lambda b:hashlib.sha256(b).hexdigest()
def sh(argv,timeout=120):
    r=subprocess.run(argv,cwd=str(R),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,universal_newlines=True,timeout=timeout)
    return r.returncode,(r.stdout or '').strip()
def read_api():
    """api.env bytes, after the checks the loader makes (regular file, 0600, api's owner, bounded)."""
    fd=os.open(str(A),os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and (st.st_uid,st.st_gid)==OWNER,'api.env must be a 0600 file owned by 10001:10001'
        raw=f.read(LIMIT+1)
    assert len(raw)<=LIMIT,'api.env over the loader limit'
    return raw
def names(raw):
    # Names only: the part before the first '='. Values are never decoded or printed.
    return [l.split(b'=',1)[0] for l in raw.split(b'\n')]
def count(raw,k):return names(raw).count(k.encode())
def in_api(code):
    """Run `code` in a short-lived process inside the running api (same image, user and mounts); only stdout's
    last line is used, stderr is dropped (a loader error could otherwise echo more than names)."""
    r=subprocess.run(['docker','exec',NAME,'python','-B','-c',code],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL,universal_newlines=True,timeout=90)
    lines=(r.stdout or '').strip().splitlines()
    return json.loads(lines[-1]) if r.returncode==0 and lines else None
# Runs inside the API. The memory switch is registered in the API loader, outside LIO_SWITCHES. Test acceptance with
# dummy values in the container's private /tmp, never by copying the real secret file.
PROBE="""import json,os
from pathlib import Path
from tempfile import TemporaryDirectory
from deploy.hk import configuration as c, hot_switches

keys=%r
memory=%r
known=c.LIO_SWITCHES.intersection(keys)
hot=sorted(set(hot_switches.read('api')).intersection(keys))
c.load_secret_environment('api')
seen={k:os.environ.get(k) for k in keys}
seen={k:(v if v in (None,'on','off') else 'unexpected') for k,v in seen.items()}
os.environ.clear()
with TemporaryDirectory(dir='/tmp') as directory:
    root=Path(directory)
    required=c.SECRET_FILES['api']['api']
    path=root/'api.env'
    path.touch(mode=0o600)
    path.write_text(''.join(k+'=fixture-only\\n' for k in sorted(required))+memory+'=on\\n')
    try:
        c.load_secret_environment('api',root=root)
    except ValueError as error:
        if str(error)!='explicit_secret_environment_fields_required':
            raise
    else:
        if os.environ.get(memory)=='on':
            known=known|{memory}
print(json.dumps(dict(known=sorted(known),seen=seen,hot=hot)))
"""%(KEYS,MEMORY_UPDATES)
def probe():
    got=in_api(PROBE)
    if not isinstance(got,dict) or not isinstance(got.get('seen'),dict) or set(got['seen'])!=set(KEYS):
        return (), 'readback_failed', ()
    seen={k:(v if v in (None,'on','off') else 'unexpected') for k,v in got['seen'].items()}
    return got['known'],seen,got['hot']
def readback():
    _,seen,hot=probe()
    return seen if not hot else 'hot_setting_conflict'
def same(a,b):return isinstance(a,dict) and isinstance(b,dict) and a==b
def state():return json.loads(sh(['docker','inspect',NAME])[1])[0]
def preflight():
    """Two checks made before any write, also shown by `show` (booleans only, no image or variable names):
    image_matches: the recreate uses compose.env's CJ_BETA_IMAGE; the running api must be that tag and that image id.
    common_names_known: every name in common.env was already in the running api's environment, so the recreate adds
      no name that could make the loader refuse to start (names only, values are not compared)."""
    s0=state()
    tags=[l.split(b'=',1)[1].strip() for l in (R/'compose.env').read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_BETA_IMAGE']
    image_matches=False
    if len(tags)==1 and tags[0].decode()==s0['Config']['Image']:
        code,image_id=sh(['docker','image','inspect','--format','{{.Id}}',tags[0].decode()])
        image_matches=code==0 and image_id==s0['Image']
    created={e.split('=',1)[0].encode() for e in s0['Config']['Env']}
    common={l.split(b'=',1)[0].strip() for l in COMMON.read_bytes().split(b'\n') if l.strip() and not l.lstrip().startswith(b'#')}
    return dict(image_matches=image_matches,common_names_known=common<=created)
if mode=='show':
    raw=read_api()
    reg,seen,hot=probe()
    print(json.dumps(dict(sha256=digest(raw),present={k:count(raw,k) for k in KEYS},
                          in_common={k:k.encode() in names(COMMON.read_bytes()) for k in KEYS},
                          in_worker={k:k.encode() in names(WORKER.read_bytes()) for k in KEYS},seen=seen,
                          in_hot={k:k in hot for k in KEYS} if isinstance(seen,dict) else None,
                          preflight=preflight(),registered=dict(profile=PROFILE in reg,memory_updates=MEMORY_UPDATES in reg,
                                                               avatar=AVATAR in reg)),sort_keys=True));sys.exit(0)
# One api/worker change at a time: the same lock as s-common-flag.sh and s-worker-flag.sh.
lockfile=open(str(R/'probes/common-flag.lock'),'a')
try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
except OSError:raise SystemExit('another api/worker flag change is running')
raw=read_api();before=digest(raw)
for k in KEYS:assert count(raw,k)<=1,'a switch appears twice in api.env'
# Never into common.env: the loader refuses to start when an api.env name is already in the environment, and a line
# left there could keep the API routes on after `unset` here. Never in worker.env: the API is the only reader.
common=names(COMMON.read_bytes())
for k in KEYS:assert k.encode() not in common,k+' is in common.env; the api would refuse to start or keep reading it'
worker=names(WORKER.read_bytes())
for k in KEYS:assert k.encode() not in worker,k+' is in worker.env; the API is its only reader: take it off there first'
known,pre,hot=probe()
assert isinstance(pre,dict),'read-back before the change failed'
assert not hot,'a managed key is in switches.env; use only api.env'
lines=raw.split(b'\n');line=(key+'='+ON.get(key,'')).encode()
without=lambda ls,k:[l for l in ls if l.split(b'=',1)[0]!=k.encode()]
touched=(key,)
if mode=='set':
    base=lines
    # Appended as the last line, keeping the file's own ending, so that `unset` gives back the same bytes.
    new=b'\n'.join(base) if line in base else (b'\n'.join(base)+line+b'\n' if raw.endswith(b'\n') or not raw else b'\n'.join(base)+b'\n'+line)
    assert count(new,key)==1,'key already in api.env with another value; unset it first'
    if new==raw:print(json.dumps(dict(changed=False,mode=mode,key=key,sha256=before),sort_keys=True));sys.exit(0)
else:
    if count(raw,key)==0:
        print(json.dumps(dict(changed=False,mode=mode,key=key,sha256=before,matches=None if expect=='unchecked' else before==expect),sort_keys=True));sys.exit(0)
    new=b'\n'.join(without(lines,key))
    assert expect=='unchecked' or digest(new)==expect,'removing the line does not give the expected file; nothing written'
assert len(new)<=LIMIT,'api.env would exceed the loader limit'
# Every line but the touched keys' stays byte for byte as it was.
others=lambda b:[l for l in b.split(b'\n') if l.split(b'=',1)[0] not in {k.encode() for k in touched}]
assert others(new)==others(raw),'a line other than the keys would change'
checks=preflight()
assert checks['image_matches'],'running api image differs from compose.env CJ_BETA_IMAGE'
assert checks['common_names_known'],'common.env has names the running api was not created with'
assert key in known,'the running image does not register this key'
backup=sh(['systemctl','is-active','g2c-beta-backup.service'])[1]
assert backup in('inactive','failed'),'backup running'
signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)
stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
B=R/'probes'/('api-flag-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)   # compose log and result only; never a copy of api.env
def write(content,current):
    """Replace api.env by `content` (temporary file, same owner and mode, rename); `current` guards against an
    edit made by someone else since we read it."""
    if current is not None:assert read_api()==current,'api.env changed under us'
    tmp=A.with_name('.api.env.flag.tmp')
    if tmp.exists() or tmp.is_symlink():tmp.unlink()
    fd=os.open(str(tmp),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),*OWNER);os.fchmod(f.fileno(),0o600)
            f.write(content);f.flush();os.fsync(f.fileno())
        tmp.replace(A);wrote.append(True)
    finally:
        # Never leave a full copy of api.env behind.
        if tmp.exists():tmp.unlink()
    d=os.open(str(A.parent),os.O_RDONLY);os.fsync(d);os.close(d)
    assert read_api()==content,'api.env read-back differs'
base=['docker','compose','--env-file',str(R/'compose.env'),'-f',str(R/'deploy/hk/compose.yaml'),'-f',str(R/'deploy/hk/compose.local-pg.yaml')]
def recreate(written):
    """Recreate the api only (--no-deps: migrate and worker untouched; the single-file mount is resolved again, so it
    sees the new file); wait for healthy, then 20 s without a restart. The new container must have started after
    `written`."""
    if sh(['systemctl','is-active','g2c-beta-backup.service'])[1] not in('inactive','failed'):raise RuntimeError('backup started')
    with open(str(B/'compose.log'),'ab') as log:
        subprocess.check_call(base+['up','-d','--no-deps','--force-recreate','api'],cwd=str(R),stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=300)
    end=time.monotonic()+240   # healthcheck: interval 15 s, retries 3, no start_period
    while True:
        try:s=state()
        except (ValueError,IndexError,KeyError):s={'State':{}}   # inspect right after recreate may fail; retry
        if s['State'].get('Health',{}).get('Status')=='healthy' and s['State']['Running'] and s['State'].get('Restarting') is False:break
        if time.monotonic()>end:raise RuntimeError('api not healthy')
        time.sleep(3)
    started,restarts=s['State']['StartedAt'],s['RestartCount'];time.sleep(20)
    s2=state()
    assert s2['State']['Running'] and s2['State']['StartedAt']==started and s2['RestartCount']==restarts,'api restarted'
    assert started[:19]>=written[:19],'api did not start after the write'
    return started
def save_result():
    try:
        with open(str(B/'result.json'),'w') as f:json.dump(report,f,sort_keys=True)
    except OSError:pass
report=dict(mode=mode,key=key,before=before,after=digest(new),probe=str(B),seen_before=pre);wrote=[]
try:
    write(new,raw);written=datetime.now(timezone.utc).isoformat();report.update(written_at=written)
    report.update(api_started_at=recreate(written))
    got=readback();report.update(seen=got)
    want=dict(pre,**{key:ON[key] if mode=='set' else None})
    assert same(got,want),'api reads other values'
    report.update(ok=True)
except BaseException as error:
    report.update(ok=False,error=type(error).__name__+(': '+str(error) if isinstance(error,(AssertionError,RuntimeError)) else ''))
    if not wrote:
        # Nothing was replaced (e.g. someone else edited api.env): leave the file and the api as they are.
        report.update(restore='not needed');save_result();print(json.dumps(report,sort_keys=True),flush=True)
        raise SystemExit('flag change refused before writing; api.env and the api untouched')
    # Restore only over our own write; an edit made by someone else since then is not overwritten.
    try:current=read_api()
    except FileNotFoundError:current=None   # gone: writing it back is the restore
    except BaseException:current=b''        # unreadable or owner/mode changed by someone else: do not overwrite
    if current is not None and current not in (new,raw):
        report.update(restore='not done: api.env changed by someone else');save_result()
        try:print(json.dumps(report,sort_keys=True))
        except OSError:pass
        raise SystemExit('flag change failed and api.env was changed by someone else meanwhile: not restored; stop and tell the coordinator')
    for attempt in (1,2,3):
        try:write(raw,None);break
        except BaseException:time.sleep(2)
    else:
        report.update(restore='FAILED');save_result()
        try:print(json.dumps(report,sort_keys=True))
        except OSError:pass
        raise SystemExit('restore failed: api.env may still hold the change; '+
                         ('remove the '+key+' line' if mode=='set' else
                          'put the removed '+key+' line back at its original position, same value')+
                         ' by hand (do not print the file; sha256 must equal '+before+'), then recreate the api')
    try:
        recreate(datetime.now(timezone.utc).isoformat())
        after=readback();report.update(seen_after_restore=after)
        # Restored means the same bytes and the api reading what it read before the change.
        report.update(restore='ok' if digest(read_api())==before and same(after,pre) else
                      'sha differs' if digest(read_api())!=before else 'readback differs')
    except BaseException as again:report.update(restore='recreate '+type(again).__name__)
save_result()
try:print(json.dumps(report,sort_keys=True),flush=True)
except OSError:pass
if not report['ok']:
    raise SystemExit('flag change failed; api.env restored (sha matches, api reads the old value) and api recreated' if report.get('restore')=='ok' else
                     'flag change failed; restore incomplete ('+str(report.get('restore'))+'): check now ('+str(B)+')')
PY
