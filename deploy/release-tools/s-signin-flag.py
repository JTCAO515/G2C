#!/usr/bin/env python3
"""Formal sign-in switches on Hong Kong (#1883; coord/notes/signin-hk-runbook-open.md, C9 review 12-08).

usage (from the operator Mac, through rel.sh):
  s-signin-flag.py show
      worker.env/api.env sha256, which formal sign-in / DirectMail names each file holds (counts), what the running
      worker and api read for them (switch values, the allowlist as a count, secrets only as "loaded"), and whether
      the running images register them.
  s-signin-flag.py check [--assume <methods>]
      Offline pre-check of the files as they are now, no write and no recreate: in a throw-away container of the
      running image (--network=none, --read-only, --user 10001:10001, common.env, the role's env file mounted read-only,
      as deploy/hk/application_release_host.py does) run load_secret_environment, Runtime.load and, for the worker,
      deploy.hk.formal_signin.load_worker(). With --assume, that process alone sets METHODS=<methods> for the worker,
      in place of worker.env's METHODS line if there is one (and MAILER=directmail when email/password is among them
      and no MAILER line exists): the keys a method needs are checked before it is switched on (step 1 with no
      METHODS yet; step 4b `--assume apple,email,password` while METHODS=email,password). The four Apple revocation
      keys (#2560) are read only when all four are present: none at all also passes, so count them first (`show`,
      each 1). Nothing is written; the methods must be in the fixed order apple,google,email,password. The report
      says assumed=true when the value was applied; its `methods` are then the assumed ones, not the file's.
  s-signin-flag.py set worker KEY=VALUE
      KEY: CJ_FORMAL_SIGNIN_METHODS | _ADMISSION | _MAILER | _APPLE_AUDIENCE | _GOOGLE_AUDIENCE | _APPLE_WEB_AUDIENCE | _GOOGLE_WEB_AUDIENCE | _APPLE_TEAM_ID |
      _APPLE_KEY_ID (the last two from #2408: the running image must register them, as for every `set`) |
      _DAILY_ACCOUNTS (1-1000) | _DAILY_MAILS (1-10000) (ADR-0017; no line keeps the code's 20 and 300)
  s-signin-flag.py set worker CJ_FORMAL_SIGNIN_ALLOWLIST_JSON --from <file name in /srv/g2c-beta/probes>
      The compact JSON array `python -B -m deploy.hk.beta_users prepare-allowlist` printed (JT's run, redirected to
      /srv/g2c-beta/probes/allowlist-<UTC stamp>.json); its digests are never printed, only their number.
  s-signin-flag.py set api CJ_FORMAL_SIGNIN_METHODS=VALUE
  s-signin-flag.py set worker CJ_SIGNIN_ADMIN_ENABLED=1
      User admin P2/P3 step 5 (L3-admin-P2P3-for-C9-1208.md; coordinator 12-09 reminders 214): the staff admin socket
      of the worker (deploy/hk/signin_admin.py). Only `1`; worker.env only. Refused unless worker.env already holds
      exactly one CJ_SIGNIN_ADMIN_URI line (written by `s-signin-hk.py open cj_signin_admin`); the running image must
      register the name (configuration.SIGNIN_ADMIN_WORKER). The offline pre-check also builds the admin
      (signin_admin.load_admin: identity key and database URI present), and after the recreate the host socket
      /srv/g2c-beta/signin-admin-socket/admin.sock must be a socket 10001:10031 0660. Off: `unset worker
      CJ_SIGNIN_ADMIN_ENABLED <sha|unchecked>` (runbook step 8; `s-signin-hk.py close cj_signin_admin` needs it gone).
      Before `set` writes anything, the host directory must be 10001:10031 2750 and compose.local-pg.yaml must mount it
      for the worker (the offline pre-check cannot see either). After `unset` the report's admin_socket is informational
      only: the worker is stopped by SIGKILL (no SIGTERM handler), so a stale admin.sock file may remain and read `ok`.
      CJ_SIGNIN_ADMIN_URI itself is never written or removed here (s-signin-hk.py open/close); it is counted and read
      back only as "loaded".
  s-signin-flag.py unset worker|api KEY <sha256-after-removal|unchecked> [--stopped]
      Removes the line (off = no line; an empty value is refused by the loader). worker also takes the names JT
      writes (CJ_SIGNIN_WORKER_URI, the two HMAC keys, the three CJ_DIRECTMAIL_*, and from #2408 the Apple private key
      and the revocation key): removal only, values never read.
      --stopped (C9 review of runbook v4.3: the 1b window, the disaster re-open): only while that role's container is
      not running (stopped or absent). Same lock, order checks and offline pre-check (image: compose.env's
      CJ_BETA_IMAGE), then the file alone is replaced: no read-back from a container, no recreate. Start the role
      afterwards with `docker compose ... up -d --no-deps --force-recreate <role>` (runbook rule: always recreate, so
      the container also takes common.env and the compose file as they are now; `docker start` would not), then
      `show`. A container that was already running when the file was renamed keeps reading the old file (single-file
      bind mount), which is why a role started during the write is reported as a failure.
  s-signin-flag.py rollback-check
      Read-only. Exit 0 only when no formal sign-in, DirectMail or sign-in admin name is a line of worker.env, api.env
      or common.env: an image that does not register them (before the 0063 registration, before #2501 for the mailer
      and DirectMail names, before the 0066 registration for the two admin names) refuses to start with them (runbook
      general rule 11). Run it, together with
      `s-worker-flag.sh rollback-check`, right before any image rollback or quick-restore.

Each write: the same lock as s-worker-flag.sh / s-common-flag.sh / s-api-flag.sh (one api/worker change at a time);
the key line is replaced in place, appended, or removed, every other line stays byte for byte; the CANDIDATE file
passes the offline pre-check above before it replaces the live file (a worker that refuses to start takes Lio, the
relays and invite login down with it, and restarts in a loop); then only that role is recreated (healthy, then 20 s
without a restart, started after the write) and its loader must read exactly the new value. On any failure after the
write, the old bytes are put back (only over our own write) and the role recreated again. The report always carries
`before` (the full sha256 of the file before the change) for the rollback.

Order (runbook general rule 3; checked on the files, also with `unchecked`):
  on:  worker METHODS first, then api METHODS; api METHODS must be a subset of worker METHODS.
  off: api first; `set worker METHODS` may not drop a method api still lists; `unset worker METHODS` needs no api line.
Never written: CJ_FORMAL_SIGNIN_TEST_JWKS_JSON / _TEST_MAILER (refused on hk-beta); any of these names in common.env
(#2466: the loader refuses a secret-file name already in the environment); a worker-only name in api.env. Writes are
refused while any of those is found.

The part below `HOST` runs on Hong Kong as root under Python 3.6 (`ssh ... python3 - host <args>`, this file on stdin):
keep it free of syntax newer than 3.6. Nothing here prints a secret value: the in-container probe turns secrets into
"loaded" before printing, switch values are masked again on the host unless they pass the same validation `set` uses,
and the pre-check prints only a fixed-alphabet error message.
"""
import fcntl,hashlib,json,os,re,signal,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path

METHODS='CJ_FORMAL_SIGNIN_METHODS'
ADMISSION='CJ_FORMAL_SIGNIN_ADMISSION'
MAILER='CJ_FORMAL_SIGNIN_MAILER'
ALLOWLIST='CJ_FORMAL_SIGNIN_ALLOWLIST_JSON'
APPLE='CJ_FORMAL_SIGNIN_APPLE_AUDIENCE'
GOOGLE='CJ_FORMAL_SIGNIN_GOOGLE_AUDIENCE'
APPLE_WEB='CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE'
GOOGLE_WEB='CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE'
DAILY_ACCOUNTS='CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS'          # ADR-0017 site-wide daily caps (formal_signin.DAILY_ENV)
DAILY_MAILS='CJ_FORMAL_SIGNIN_DAILY_MAILS'
DAILY_MAX={DAILY_ACCOUNTS:1000,DAILY_MAILS:10000}         # cj_auth.formal_signin DAILY_ACCOUNTS_MAX, DAILY_MAILS_MAX
TEAM_ID='CJ_FORMAL_SIGNIN_APPLE_TEAM_ID'                 # #2408 (coordinator 12-08): C9 writes, JT gives the value
KEY_ID='CJ_FORMAL_SIGNIN_APPLE_KEY_ID'
SECRETS=('CJ_SIGNIN_WORKER_URI','CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64','CJ_FORMAL_SIGNIN_CODE_KEY_B64',
         'CJ_DIRECTMAIL_ACCESS_KEY_ID','CJ_DIRECTMAIL_ACCESS_KEY_SECRET','CJ_DIRECTMAIL_ACCOUNT_NAME',
         # #2408: written by JT only; this tool removes them and rollback-check counts them, never writes or reads them
         'CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64','CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64')
TEST_ONLY=('CJ_FORMAL_SIGNIN_TEST_JWKS_JSON','CJ_FORMAL_SIGNIN_TEST_MAILER')
ADMIN='CJ_SIGNIN_ADMIN_ENABLED'                          # user admin P2/P3 step 5 (reminders 214): only `1`, worker only
ADMIN_URI='CJ_SIGNIN_ADMIN_URI'                          # s-signin-hk.py open/close only: counted, read back as "loaded"
ADMIN_SOCKET_OWNER=(10001,10031,0o660)                   # deploy/hk/signin_admin.py: worker uid, workbench group, 0660
ADMIN_DIR_OWNER=(10001,10031,0o2750)                     # runbook P2/P3 step 2, jt-workbench/install.sh:53 (Opus #2638 P2)
ADMIN_MOUNT=b'/srv/g2c-beta/signin-admin-socket:/run/g2c-signin-admin'   # compose.local-pg.yaml worker volume (#2569)
SHOWN=(METHODS,ADMISSION,MAILER,APPLE,GOOGLE,APPLE_WEB,GOOGLE_WEB,TEAM_ID,KEY_ID,ADMIN,DAILY_ACCOUNTS,DAILY_MAILS)   # values shown (after validation), never secret
WRITABLE={'worker':SHOWN+(ALLOWLIST,),'api':(METHODS,)}  # what `set` may write per file
REMOVABLE={'worker':WRITABLE['worker']+SECRETS,'api':(METHODS,)}
ALL=SHOWN+(ALLOWLIST,)+SECRETS+(ADMIN_URI,)+TEST_ONLY    # every name this tool knows; rollback-check counts them all
REGISTRATION={'worker':('FORMAL_SIGNIN_WORKER','SIGNIN_ADMIN_WORKER'),'api':('FORMAL_SIGNIN_API',)}
ORDER=('apple','google','email','password')             # deploy/hk/formal_signin.py ORDER
CODE_METHODS=('email','password')
HEX64=re.compile(r'[0-9a-f]{64}')
MEMORY=805306368                                         # compose mem_limit 768m for api and worker
ALLOWLIST_FILE=re.compile(r'allowlist-[0-9]{8}T[0-9]{6}Z\.json')
WORD=re.compile(r'[A-Za-z0-9_=,.-]{1,200}')              # every argument shipped to the host matches this


def valid(key,value):
    """The only values `set` writes, and the only ones `show` prints unmasked."""
    if type(value) is not str:return False
    if key==METHODS:
        items=value.split(',')
        return (value!='' and len(set(items))==len(items) and all(i in ORDER for i in items)
                and items==sorted(items,key=ORDER.index))
    if key==ADMISSION:return value in ('closed','allowlist','open')
    if key==MAILER:return value=='directmail'
    if key==ADMIN:return value=='1'                     # signin_admin.enabled(): '' or '1'; off means no line
    if key in (APPLE,APPLE_WEB):return len(value)<=100 and re.fullmatch(r'[a-z][a-z0-9-]*(\.[a-z0-9-]+){2,5}',value) is not None
    if key in DAILY_MAX:return re.fullmatch(r'[1-9][0-9]{0,4}',value) is not None and int(value)<=DAILY_MAX[key]
    if key in (TEAM_ID,KEY_ID):return re.fullmatch(r'[A-Z0-9]{10}',value) is not None   # Apple's 10-character ids
    if key in (GOOGLE,GOOGLE_WEB):return re.fullmatch(r'[0-9]{6,20}-[a-z0-9]{20,40}\.apps\.googleusercontent\.com',value) is not None
    if key==ALLOWLIST:
        try:items=json.loads(value)
        except ValueError:return False
        return (type(items) is list and 1<=len(items)<=50
                and all(type(d) is str and HEX64.fullmatch(d) is not None for d in items)
                and items==sorted(set(items)) and json.dumps(items,separators=(',',':'))==value)
    return False


def methods_of(value):
    return frozenset(value.split(',')) if value else frozenset()


def admin_host_refusal(directory,compose):
    """Why the worker could not serve the admin socket after `set ... ADMIN=1` (None when it could). `directory` is the
    os.lstat result of /srv/g2c-beta/signin-admin-socket (None when absent), `compose` the bytes of
    deploy/hk/compose.local-pg.yaml. The offline pre-check runs without this mount, so without these checks a missing
    directory or mount would only show as a worker restarting in a loop until the 240 s recreate bound (Opus #2638 P2)."""
    if directory is None:return 'signin-admin-socket directory absent (runbook P2/P3 step 2 first)'
    if not stat.S_ISDIR(directory.st_mode) or stat.S_ISLNK(directory.st_mode):return 'signin-admin-socket is not a real directory'
    if (directory.st_uid,directory.st_gid,stat.S_IMODE(directory.st_mode))!=ADMIN_DIR_OWNER:
        return 'signin-admin-socket must be 10001:10031 2750 (runbook P2/P3 step 2)'
    lines=[l.strip() for l in compose.split(b'\n')]
    if b'- '+ADMIN_MOUNT not in lines:return 'compose.local-pg.yaml has no signin-admin-socket mount for the worker (P2/P3 step 4)'
    return None


def parse(argv):
    """argv (after the program name) -> dict; ValueError with a usage line when refused. Same check on both sides."""
    if not argv:raise ValueError('show | check [--assume M] | set worker|api KEY=VALUE | set worker '+ALLOWLIST+' --from FILE | unset worker|api KEY SHA|unchecked [--stopped] | rollback-check')
    if any(WORD.fullmatch(a) is None for a in argv):raise ValueError('arguments: letters, digits and _=,.- only')
    mode,rest=argv[0],argv[1:]
    if mode in ('show','rollback-check'):
        if rest:raise ValueError(mode+' takes no argument')
        return dict(mode=mode)
    if mode=='check':
        if not rest:return dict(mode=mode,assume=None)
        if len(rest)==2 and rest[0]=='--assume' and valid(METHODS,rest[1]):return dict(mode=mode,assume=rest[1])
        raise ValueError('check [--assume <methods, e.g. email or email,password>]')
    if mode=='set':
        if len(rest)==4 and rest[0]=='worker' and rest[1]==ALLOWLIST and rest[2]=='--from' and ALLOWLIST_FILE.fullmatch(rest[3]):
            return dict(mode=mode,role='worker',key=ALLOWLIST,value=None,source=rest[3])
        if len(rest)==2 and rest[0] in WRITABLE and '=' in rest[1]:
            key,value=rest[1].split('=',1)
            if key in WRITABLE[rest[0]] and key!=ALLOWLIST and valid(key,value):
                return dict(mode=mode,role=rest[0],key=key,value=value,source=None)
        raise ValueError('set worker '+'|'.join(k for k in WRITABLE['worker'] if k!=ALLOWLIST)+'=VALUE | set worker '+ALLOWLIST+
                         ' --from allowlist-<YYYYMMDDTHHMMSSZ>.json | set api '+METHODS+'=VALUE (values as validated in valid())')
    if mode=='unset':
        stopped=rest[3:]==['--stopped']
        if (len(rest)==3 or stopped and len(rest)==4) and rest[0] in REMOVABLE and rest[1] in REMOVABLE[rest[0]] \
                and (rest[2]=='unchecked' or HEX64.fullmatch(rest[2])):
            return dict(mode=mode,role=rest[0],key=rest[1],expect=rest[2],stopped=stopped)
        raise ValueError('unset worker|api KEY <sha256 of the file after removal|unchecked> [--stopped]')
    raise ValueError('unknown mode '+mode)


def names(raw):
    """Names only: the part before the first '='. Values are not decoded here."""
    return [l.split(b'=',1)[0] for l in raw.split(b'\n')]


def count(raw,key):
    return names(raw).count(key.encode())


def value_of(raw,key):
    """The value of a non-secret switch line, or None; only for SHOWN keys and the allowlist."""
    assert key in SHOWN+(ALLOWLIST,),'never read a secret value'
    found=[l.split(b'=',1)[1] for l in raw.split(b'\n') if l.split(b'=',1)[0]==key.encode() and b'=' in l]
    return found[0].decode('utf8','replace') if len(found)==1 else None


def edit(raw,key,value):
    """raw with the single `key` line replaced in place (or appended as the last line, keeping the file's own ending),
    or removed when value is None. Every other line stays byte for byte."""
    lines=raw.split(b'\n');k=key.encode()
    at=[i for i,l in enumerate(lines) if l.split(b'=',1)[0]==k]
    if len(at)>1:raise ValueError(key+' appears more than once')
    if value is None:return b'\n'.join(l for i,l in enumerate(lines) if i not in at)
    line=k+b'='+value.encode()
    if at:
        lines[at[0]]=line
        return b'\n'.join(lines)
    return raw+line+b'\n' if raw.endswith(b'\n') or not raw else raw+b'\n'+line


def refusal(role,key,new,worker_raw,api_raw,common_raw):
    """Why this change may not be written (None when it may). `new` is the candidate of `role`'s file."""
    w=new if role=='worker' else worker_raw
    a=new if role=='api' else api_raw
    # Closing the api (its METHODS line removed) is never refused (Opus R4 P3-g): it is the first step of every
    # emergency close, often needed exactly when worker.env or common.env is in a state the worker refuses. The
    # api's own read-back after the change still has to show no METHODS.
    if role=='api' and key==METHODS and value_of(new,METHODS) is None and count(new,METHODS)==0:return None
    for k in ALL:
        if count(common_raw,k):return k+' is in common.env: the loader refuses a secret-file name already in the environment; remove it there first'
    for k in TEST_ONLY:
        if count(w,k) or count(a,k):return k+' is set: refused on hk-beta (runbook rule 9); remove it by hand first'
    for k in ALL:
        if k!=METHODS and count(a,k):return k+' is in api.env: worker only'
        if count(w,k)>1 or count(a,k)>1:return k+' appears more than once'
    # Opus R2 P3-a: read-backs are judged by the tool's own canonical forms, so a hand-written line the loader would
    # still accept (an unsorted allowlist, CRLF endings) is refused before any write instead of failing the read-back.
    # Only the file this change writes (Opus R3 P3-f: a hand-written worker line must never block closing the api), and
    # only the allowlist (R3 P3-e: the other values read back as 'unexpected' on both sides, and the pre-check decides
    # whether they start; checking one key cannot lock two bad lines against each other).
    if b'\r' in new:return role+'.env has CR line endings; rewrite it with LF only first'
    if role=='worker' and value_of(w,ALLOWLIST) is not None and not valid(ALLOWLIST,value_of(w,ALLOWLIST)):
        return 'worker.env holds a non-canonical '+ALLOWLIST+' line; rewrite it with set --from (or unset it) first'
    wm,am=value_of(w,METHODS),value_of(a,METHODS)
    # The api's METHODS must always be valid (it is checked on every change, and closing it is always possible); the
    # worker's only matters when the api lists methods (R3 P3-f: closing the api never depends on worker.env).
    if am is not None and not valid(METHODS,am):return 'api.env holds an unexpected '+METHODS+' value'
    if (role=='worker' or am is not None) and wm is not None and not valid(METHODS,wm):return 'worker.env holds an unexpected '+METHODS+' value'
    if role=='worker' and key==ADMIN and value_of(new,ADMIN) is not None and count(new,ADMIN_URI)!=1:
        return ADMIN+' needs exactly one '+ADMIN_URI+' line in worker.env (s-signin-hk.py open cj_signin_admin) first'
    if not methods_of(am)<=methods_of(wm):
        if role=='api':return 'api '+METHODS+' must be a subset of worker '+METHODS+' (open the worker first)'
        return 'api.env still lists a method this change takes off the worker: change api first (close the api first)'
    return None


def masked_seen(seen):
    """What the in-container probe printed, masked again: switch values only if valid, the allowlist only as a count,
    secrets only as loaded/None. Anything else becomes 'unexpected'."""
    if type(seen) is not dict or set(seen)!=set(ALL):return None
    out={}
    for k,v in seen.items():
        if v is None:out[k]=None
        elif k in SHOWN:out[k]=v if valid(k,v) else 'unexpected'
        elif k==ALLOWLIST:out[k]=v if type(v) is str and re.fullmatch(r'n=[0-9]{1,2}',v) else 'unexpected'
        else:out[k]='loaded' if v=='loaded' else 'unexpected'
    return out


def expected_seen(raw):
    """What a container created from env file `raw` reads, in masked_seen's terms. Derived from the file, not from
    the container before the change: a single-file mount keeps reading the old inode after an editor, `sed -i` or a
    failed earlier recreate replaced the file, so the running container may be stale (Opus P2-1)."""
    out={}
    for k in ALL:
        if count(raw,k)!=1:out[k]=None if count(raw,k)==0 else 'unexpected'
        elif k in SHOWN:
            v=value_of(raw,k);out[k]=v if valid(k,v) else 'unexpected'
        elif k==ALLOWLIST:
            v=value_of(raw,k);out[k]='n=%d'%len(json.loads(v)) if valid(k,v) else 'unexpected'
        else:out[k]='loaded'
    return out


def precheck_result(stdout,returncode,candidate,role):
    """Parse the pre-check's last stdout line; ok only when the container answered in the expected shape and read
    the candidate's own METHODS (proof that it read the candidate file, Opus P3-2)."""
    lines=(stdout or '').strip().splitlines()
    try:got=json.loads(lines[-1]) if lines else None
    except ValueError:got=None
    if type(got) is not dict or type(got.get('ok')) is not bool:return dict(ok=False,error='no_answer',rc=returncode)
    if not got['ok']:
        error=got.get('error')
        return dict(ok=False,error=error if type(error) is str and re.fullmatch(r'[A-Za-z]{1,40}',error) else 'masked',
                    message=safe_message(got.get('message')))
    m,built,assumed,admin=got.get('methods'),got.get('worker_built'),got.get('assumed'),got.get('admin_built')
    written=value_of(candidate,METHODS)
    # admin_built (reminders 214): the worker built the staff admin exactly when the candidate switches it on, which
    # also shows the candidate's ADMIN line was read; the api never reads it.
    shape=(set(got)=={'ok','methods','worker_built','assumed','admin_built'} and type(m) is list and all(x in ORDER for x in m)
           and type(assumed) is bool and built in ((bool(m),) if role=='worker' else (None,))   # Opus R2 P3-c
           and (type(admin) is bool and admin==(value_of(candidate,ADMIN)=='1') if role=='worker' else admin is None))
    if not shape or returncode!=0:return dict(ok=False,error='unexpected_answer',rc=returncode)
    # Compared as sets (Opus R2 P3-b): the loader reorders a hand-written METHODS; set refuses such a value anyway.
    if not assumed and set(m)!=set(written.split(',') if written else []):return dict(ok=False,error='candidate_not_read')
    return dict(ok=True,methods=m,worker_built=built,assumed=assumed,admin_built=admin)


def probe_program(role):
    """Runs inside a container of the image (docker exec). One JSON line: the names this role's registration knows,
    and what its loader reads; secrets become "loaded" inside the container, never printed."""
    return PROBE%(REGISTRATION[role],ALL,role,SHOWN,SECRETS+(ADMIN_URI,)+TEST_ONLY,ALLOWLIST,ALLOWLIST,ALLOWLIST)


def safe_message(text):
    """Loader and formal sign-in errors are fixed phrases of plain words (at least two, no quotes, no '+/=@:'); anything
    else (it could quote a value: a key, a connection string, an address) is masked."""
    ok=(type(text) is str and len(text)<=120
        and (re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*( [A-Za-z0-9_.-]+){1,15}',text) is not None
             # configuration.py's loader errors: one snake_case phrase of letters only (Opus P3-3)
             or re.fullmatch(r'[a-z]+(_[a-z]+){2,12}',text) is not None))
    return text if ok else 'masked'


# Runs inside a container of the image. Prints one JSON line; secrets become "loaded" there, never printed.
PROBE=("import json,os\nimport deploy.hk.configuration as c\n"
       "k=sorted(set().union(*(getattr(c,n,frozenset()) for n in %r))&set(%r))\n"
       "c.load_secret_environment(%r)\ne=os.environ\ns={x:e.get(x) for x in %r}\n"
       "s.update({x:('loaded' if e.get(x) else None) for x in %r})\n"
       "a=e.get(%r)\n"
       "try:s[%r]=None if a is None else 'n=%%d'%%len(json.loads(a))\n"
       "except Exception:s[%r]='unexpected'\n"
       "print(json.dumps(dict(known=k,seen=s)))")
# The offline pre-check (the throw-away container). argv: role, assumed methods or ''.
CHECK=("import json,os,sys\n"
       "role,assume=sys.argv[1],sys.argv[2]\n"
       "try:\n"
       " from deploy.hk.configuration import Runtime,load_secret_environment\n"
       " load_secret_environment(role)\n"
       " Runtime.load('/tmp/release-config',worker=role=='worker').close()\n"
       " from deploy.hk import formal_signin as f\n"
       " assumed=False\n"
       " if assume:\n"
       "  os.environ[f.METHODS_ENV]=assume;assumed=True\n"
       "  if set(assume.split(','))&set(f.CODE_METHODS) and f.MAILER_ENV not in os.environ:os.environ[f.MAILER_ENV]='directmail'\n"
       " m=list(f.enabled_methods())\n"
       " built=f.load_worker() is not None if role=='worker' else None\n"
       " admin=None\n"
       " if role=='worker':\n"
       "  admin=False\n"
       "  if os.environ.get('CJ_SIGNIN_ADMIN_ENABLED'):\n"
       "   from deploy.hk.signin_admin import load_admin\n"
       "   admin=load_admin() is not None\n"
       " print(json.dumps(dict(ok=True,methods=m,worker_built=built,assumed=assumed,admin_built=admin)))\n"
       "except Exception as error:\n"
       " print(json.dumps(dict(ok=False,error=type(error).__name__,message=str(error))))\n")


def host(argv):
    """Hong Kong side. Python 3.6."""
    request=parse(argv);mode=request['mode']
    R=Path('/srv/g2c-beta');COMMON=R/'common.env'
    FILES={'worker':R/'worker.env','api':R/'api.env'}
    NAMES={'worker':'g2c-beta-worker-1','api':'g2c-beta-api-1'}
    OWNER=(10001,10001);LIMIT=65536
    digest=lambda b:hashlib.sha256(b).hexdigest()

    def sh(argv,timeout=120):
        r=subprocess.run(argv,cwd=str(R),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                         universal_newlines=True,timeout=timeout)
        return r.returncode,(r.stdout or '').strip()

    def read(role):
        """The file's bytes, after the checks the loader makes (regular, 0600, 10001:10001, bounded)."""
        fd=os.open(str(FILES[role]),os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            st=os.fstat(f.fileno())
            assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and (st.st_uid,st.st_gid)==OWNER,role+'.env must be a 0600 file owned by 10001:10001'
            raw=f.read(LIMIT+1)
        assert len(raw)<=LIMIT,role+'.env over the loader limit'
        return raw

    def state(role):return json.loads(sh(['docker','inspect',NAMES[role]])[1])[0]

    def probe(role):
        """(names the running image registers, masked read-back) from a short-lived process in the running container.
        stderr is dropped: a loader error could otherwise echo more than names."""
        r=subprocess.run(['docker','exec',NAMES[role],'python','-B','-c',probe_program(role)],stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,universal_newlines=True,timeout=90)
        lines=(r.stdout or '').strip().splitlines()
        try:got=json.loads(lines[-1]) if r.returncode==0 and lines else None
        except ValueError:got=None
        if type(got) is not dict:return frozenset(),None
        return frozenset(got.get('known') or ()),masked_seen(got.get('seen'))

    def compose_tag():
        tags=[l.split(b'=',1)[1].strip() for l in (R/'compose.env').read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_BETA_IMAGE']
        return tags[0].decode() if len(tags)==1 else None

    def not_running(role):
        """--stopped: the container is absent, or present and neither running nor restarting. Any other inspect
        failure counts as running (refused)."""
        code,out=sh(['docker','inspect','--format','{{.State.Running}} {{.State.Restarting}}',NAMES[role]])
        if code!=0:return re.search(r'No such (object|container)',out) is not None
        return out=='false false'

    def preflight(role):
        """image_matches: the recreate uses compose.env's CJ_BETA_IMAGE; the running container must be that tag and
        image id. common_names_known: the recreate adds no common.env name the running container was not created with."""
        s0=state(role)
        tag=compose_tag()
        image_matches=False
        if tag is not None and tag==s0['Config']['Image']:
            code,image_id=sh(['docker','image','inspect','--format','{{.Id}}',tag])
            image_matches=code==0 and image_id==s0['Image']
        created={e.split('=',1)[0].encode() for e in s0['Config']['Env']}
        common={l.split(b'=',1)[0].strip() for l in COMMON.read_bytes().split(b'\n') if l.strip() and not l.lstrip().startswith(b'#')}
        return dict(image_matches=image_matches,common_names_known=common<=created,image=s0['Image'])

    def precheck(role,path,image,content,assume=''):
        """Offline: the role's env file at `path` (bytes `content`), read-only, in a throw-away container of `image`,
        with compose's memory limit (a password-enabled worker hashes once at start) and no container log (Opus P3-4)."""
        r=subprocess.run(['docker','run','--rm','--network=none','--read-only','--tmpfs','/tmp','--user','10001:10001',
                          '--memory',str(MEMORY),'--log-driver','none',
                          '--env-file',str(COMMON),'-v',str(path)+':/run/secrets/'+role+'.env:ro',
                          '--entrypoint','python',image,'-B','-c',CHECK,role,assume],
                         cwd=str(R),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                         universal_newlines=True,timeout=180)
        return precheck_result(r.stdout,r.returncode,content,role)

    def counts(raw):return {k:count(raw,k) for k in ALL if count(raw,k)}

    def leftover(role):
        """A pre-check candidate (a full copy of the file) is left only if this program was killed mid-check."""
        c=R/('.'+role+'.env.signin-check');return c.exists() or c.is_symlink()

    if mode=='show':
        out=dict()
        for role in ('worker','api'):
            raw=read(role);known,seen=probe(role)
            out[role]=dict(sha256=digest(raw),present=counts(raw),seen=seen,registered=sorted(known),preflight=preflight(role),
                           file_matches_container=seen==expected_seen(raw),leftover_candidate=leftover(role))
            out[role]['preflight'].pop('image')
        out['common.env']=counts(COMMON.read_bytes())
        print(json.dumps(out,sort_keys=True));return 0

    if mode=='rollback-check':
        present={role:counts(read(role)) for role in ('worker','api')};present['common.env']=counts(COMMON.read_bytes())
        ready=not any(present.values())
        print(json.dumps(dict(present=present,rollback_ready=ready,leftover_candidate={r:leftover(r) for r in ('worker','api')}),sort_keys=True))
        if not ready:
            print('a formal sign-in, DirectMail or sign-in admin name is still in worker.env, api.env or common.env: close api METHODS, then worker '
                  'METHODS, then unset the rest (this tool; for the admin: unset worker CJ_SIGNIN_ADMIN_ENABLED, then '
                  's-signin-hk.py close cj_signin_admin) before rolling back to an image that does not register them',file=sys.stderr)
            return 1
        return 0

    if mode=='check':
        out={}
        for role in ('worker','api'):
            p=preflight(role)
            out[role]=precheck(role,FILES[role],p['image'],read(role),(request['assume'] or '') if role=='worker' else '')
        print(json.dumps(out,sort_keys=True))
        return 0 if all(v['ok'] for v in out.values()) else 1

    role,key=request['role'],request['key'];other='api' if role=='worker' else 'worker'
    removed=mode=='unset'
    lockfile=open(str(R/'probes/common-flag.lock'),'a')
    try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:raise SystemExit('another api/worker flag change is running')
    raw=read(role);before=digest(raw);other_raw=read(other);common_raw=COMMON.read_bytes()
    value=request.get('value')
    if mode=='set' and key==ALLOWLIST:
        src=R/'probes'/request['source']
        fd=os.open(str(src),os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            st=os.fstat(f.fileno())
            assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)&0o077==0,'allowlist file must be a regular file readable by its owner only'
            data=f.read(8193)
        assert len(data)<=8192,'allowlist file too large'
        value=data[:-1].decode('ascii') if data.endswith(b'\n') else data.decode('ascii')
        assert valid(ALLOWLIST,value),'allowlist file is not the compact sorted JSON array of 1-50 lowercase hex64 digests'
    new=edit(raw,key,value)
    if new==raw:
        matches=None if not removed or request['expect']=='unchecked' else before==request['expect']
        print(json.dumps(dict(changed=False,mode=mode,role=role,key=key,sha256=before,matches=matches),sort_keys=True))
        return 1 if matches is False else 0   # Opus P3-7: nothing to remove, but not the file the caller expected
    if removed:assert request['expect']=='unchecked' or digest(new)==request['expect'],'removing the line does not give the expected file; nothing written'
    assert len(new)<=LIMIT,role+'.env would exceed the loader limit'
    worker_raw,api_raw=(raw,other_raw) if role=='worker' else (other_raw,raw)
    why=refusal(role,key,new,worker_raw,api_raw,common_raw)
    if why:raise SystemExit(why+'; nothing written')
    others=lambda b:[l for l in b.split(b'\n') if l.split(b'=',1)[0]!=key.encode()]
    assert others(new)==others(raw),'a line other than the key would change'
    stopped=request.get('stopped',False)
    if stopped:
        # Nothing runs to read back or recreate: the pre-check uses the image the next recreate will use.
        assert not_running(role),'the '+role+' is running: --stopped is only for a stopped '+role+' (drop --stopped)'
        tag=compose_tag();assert tag is not None,'compose.env must hold one CJ_BETA_IMAGE line'
        code,image=sh(['docker','image','inspect','--format','{{.Id}}',tag])
        assert code==0 and re.fullmatch(r'sha256:[0-9a-f]{64}',image),'compose.env CJ_BETA_IMAGE is not a local image'
        checks=dict(image=image);pre=None
    else:
        checks=preflight(role)
        assert checks['image_matches'],'running '+role+' image differs from compose.env CJ_BETA_IMAGE'
        assert checks['common_names_known'],'common.env has names the running '+role+' was not created with'
        known,pre=probe(role)
        assert pre is not None,'read-back before the change failed'
        assert removed or key in known,'the running '+role+' image does not register '+key
    if role=='api' and not removed:
        # Opus P3-6: the order is checked on the files above; the running worker must also read them already.
        worker_seen=probe('worker')[1]
        assert worker_seen is not None and worker_seen[METHODS] not in (None,'unexpected') and \
            methods_of(value)<=methods_of(worker_seen[METHODS]),'the running worker does not read these methods yet: recreate it (set worker) first'
    mount_stale=None if stopped else pre!=expected_seen(raw)   # reported only: the recreate resolves the mount again
    backup=sh(['systemctl','is-active','g2c-beta-backup.service'])[1]
    assert backup in ('inactive','failed'),'backup running'
    if key==ADMIN and not removed:
        try:directory=os.lstat(str(R/'signin-admin-socket'))
        except FileNotFoundError:directory=None
        why=admin_host_refusal(directory,(R/'deploy/hk/compose.local-pg.yaml').read_bytes())
        if why:raise SystemExit(why+'; nothing written')
    signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)

    def put(path,content):
        fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),*OWNER);os.fchmod(f.fileno(),0o600)
            f.write(content);f.flush();os.fsync(f.fileno())

    # The candidate is a full copy of the file (secrets included) for the few seconds of the pre-check: next to the
    # live file (same directory, same owner and mode), removed in `finally`, never left behind.
    candidate=R/('.'+role+'.env.signin-check')
    if candidate.exists() or candidate.is_symlink():candidate.unlink()
    try:
        put(candidate,new)
        pre_check=precheck(role,candidate,checks['image'],new)
    finally:
        if candidate.exists() or candidate.is_symlink():candidate.unlink()
    if not pre_check['ok']:
        print(json.dumps(dict(changed=False,mode=mode,role=role,key=key,before=before,precheck=pre_check),sort_keys=True))
        raise SystemExit('offline pre-check failed: the '+role+' would not start with this change; nothing written, nothing recreated')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    B=R/'probes'/('signin-flag-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)   # compose log and result only
    wrote=[]

    def write(content,current):
        """Replace the live file (temporary file, same owner and mode, rename); `current` guards against an edit
        made by someone else since we read it."""
        if current is not None:assert read(role)==current,role+'.env changed under us'
        tmp=FILES[role].with_name('.'+role+'.env.signin-flag.tmp')
        if tmp.exists() or tmp.is_symlink():tmp.unlink()
        try:
            put(tmp,content);tmp.replace(FILES[role]);wrote.append(True)
        finally:
            if tmp.exists():tmp.unlink()
        d=os.open(str(R),os.O_RDONLY);os.fsync(d);os.close(d)
        assert read(role)==content,role+'.env read-back differs'

    def admin_socket(wait):
        """The host side of the worker's admin socket: 'ok' (a socket 10001:10031 0660), 'absent' or what differs."""
        path=R/'signin-admin-socket'/'admin.sock'
        end=time.monotonic()+(30 if wait else 0)
        while True:
            try:
                st=os.lstat(str(path))
                got='ok' if stat.S_ISSOCK(st.st_mode) and (st.st_uid,st.st_gid,stat.S_IMODE(st.st_mode))==ADMIN_SOCKET_OWNER else 'not 10001:10031 0660 socket'
            except FileNotFoundError:got='absent'
            if got!='absent' or time.monotonic()>=end:return got
            time.sleep(2)

    base=['docker','compose','--env-file',str(R/'compose.env'),'-f',str(R/'deploy/hk/compose.yaml'),'-f',str(R/'deploy/hk/compose.local-pg.yaml')]

    def recreate(written):
        """Recreate this role only; healthy, then 20 s without a restart; started after `written`."""
        if sh(['systemctl','is-active','g2c-beta-backup.service'])[1] not in ('inactive','failed'):raise RuntimeError('backup started')
        with open(str(B/'compose.log'),'ab') as log:
            subprocess.check_call(base+['up','-d','--no-deps','--force-recreate',role],cwd=str(R),stdin=subprocess.DEVNULL,
                                  stdout=log,stderr=subprocess.STDOUT,timeout=300)
        end=time.monotonic()+240
        while True:
            try:s=state(role)
            except (ValueError,IndexError,KeyError):s={'State':{}}
            if s['State'].get('Health',{}).get('Status')=='healthy' and s['State'].get('Running') and s['State'].get('Restarting') is False:break
            if time.monotonic()>end:raise RuntimeError(role+' not healthy')
            time.sleep(3)
        started,restarts=s['State']['StartedAt'],s['RestartCount'];time.sleep(20)
        s2=state(role)
        assert s2['State']['Running'] and s2['State']['StartedAt']==started and s2['RestartCount']==restarts,role+' restarted'
        assert started[:19]>=written[:19],role+' did not start after the write'
        return started

    report=dict(mode=mode,role=role,key=key,before=before,after=digest(new),probe=str(B),seen_before=pre,precheck=pre_check,
                mount_stale=mount_stale,stopped=stopped)

    def save():
        try:
            with open(str(B/'result.json'),'w') as f:json.dump(report,f,sort_keys=True)
        except OSError:pass

    if stopped:
        try:
            write(new,raw);report.update(written_at=datetime.now(timezone.utc).isoformat(),recreated=False)
        except BaseException as error:
            report.update(ok=False,error=type(error).__name__+(': '+str(error) if isinstance(error,AssertionError) else ''),
                          replaced=bool(wrote));save();print(json.dumps(report,sort_keys=True),flush=True)
            raise SystemExit('write failed; '+('the file was replaced but reads back differently: check now ('+str(B)+')'
                                               if wrote else role+'.env untouched'))
        # Started while we wrote: it may hold the old file (renamed away under its bind mount).
        try:still=not_running(role)
        except BaseException:still=False   # Opus #2556 P3-2: the file is replaced; never end without the report
        report.update(still_stopped=still,ok=True,
                      next='start with: docker compose ... up -d --no-deps --force-recreate '+role+' (never docker start), then show')
        if not report['still_stopped']:report.update(ok=False,error='the '+role+' was started meanwhile')
        save();print(json.dumps(report,sort_keys=True),flush=True)
        if not report['ok']:raise SystemExit(role+'.env written, but the '+role+' was started meanwhile and may read the old '
                                             'file: recreate it now (up -d --no-deps --force-recreate '+role+'), then show')
        return 0

    try:
        write(new,raw);written=datetime.now(timezone.utc).isoformat();report.update(written_at=written)
        report.update(started_at=recreate(written))
        got=probe(role)[1];report.update(seen=got)
        assert got==expected_seen(new),role+' reads other values than the new file holds'
        if key==ADMIN:
            report.update(admin_socket=admin_socket(wait=not removed))
            assert removed or report['admin_socket']=='ok','admin socket not served: '+report['admin_socket']
        report.update(ok=True)
    except BaseException as error:
        report.update(ok=False,error=type(error).__name__+(': '+str(error) if isinstance(error,(AssertionError,RuntimeError)) else ''))
        if not wrote:
            report.update(restore='not needed');save();print(json.dumps(report,sort_keys=True),flush=True)
            raise SystemExit('change refused before writing; '+role+'.env and the '+role+' untouched')
        try:current=read(role)
        except FileNotFoundError:current=None
        except BaseException:current=b''
        if current is not None and current not in (new,raw):
            report.update(restore='not done: '+role+'.env changed by someone else');save()
            print(json.dumps(report,sort_keys=True))
            raise SystemExit('change failed and '+role+'.env was changed by someone else meanwhile: not restored; stop and tell the coordinator')
        for attempt in (1,2,3):
            try:
                write(raw,None);break
            except BaseException:time.sleep(2)
        else:
            report.update(restore='FAILED');save();print(json.dumps(report,sort_keys=True))
            raise SystemExit('restore failed: '+role+'.env may still hold the change; put the '+key+' line back as it was by hand '
                             '(do not print the file; sha256 must equal '+before+'), then recreate the '+role)
        try:
            recreate(datetime.now(timezone.utc).isoformat())
            after=probe(role)[1];report.update(seen_after_restore=after)
            report.update(restore='ok' if digest(read(role))==before and after==expected_seen(raw) else
                          'sha differs' if digest(read(role))!=before else 'readback differs')
        except BaseException as again:report.update(restore='recreate '+type(again).__name__)
    save();print(json.dumps(report,sort_keys=True),flush=True)
    if not report['ok']:
        raise SystemExit('change failed; '+role+'.env restored and '+role+' recreated' if report.get('restore')=='ok' else
                         'change failed; restore incomplete ('+str(report.get('restore'))+'): check now ('+str(B)+')')
    return 0


def local(argv):
    """Operator Mac: refuse a bad argument list here too, then run this file on Hong Kong."""
    try:parse(argv)
    except ValueError as error:
        print(str(error),file=sys.stderr);return 64
    source=Path(__file__).read_bytes()
    ssh=['ssh','-i',str(Path.home()/'.ssh/g2c-beta.pem'),'-o','BatchMode=yes','root@47.83.147.176',
         'python3 - host '+' '.join(argv)]
    return subprocess.run(['timeout','1800']+ssh,input=source).returncode


if __name__=='__main__':
    if sys.argv[1:2]==['host']:sys.exit(host(sys.argv[2:]))
    sys.exit(local(sys.argv[1:]))
