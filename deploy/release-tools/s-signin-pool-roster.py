"""Formal sign-in pool subjects into the Hong Kong rosters (#1883; runbook signin-hk-runbook-open v4.3 step 1b).

Every new formal account takes one pool subject (`demo_accounts pool` + `insert`). The API and the worker refuse to
start unless each such subject is in all of the rosters their start-up checks read (deploy/hk/configuration.py):

  common.env  CJ_BETA_SUBJECTS_JSON            invited synthetic subjects
              CJ_BETA_DEMO_SUBJECTS_JSON       == the `m4-synthetic-demo-` part of the above, at most 256
              CJ_SIGNIN_POOL_SUBJECTS_JSON     the formal pool subjects alone (#2565), part of the demo roster;
                                               the first `add` writes the line, every later one appends to it
              CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON  a full Lio list (coordinator 12-08, P3-8, runbook
                                               appendix A): when present it must hold every demo subject and the
                                               new ones go in with them; absent stays absent; a subset is refused
  api.env     CJ_BETA_TYPED_MEMORY_POLICY_B64 | _GZIP_B64   local-memory-typed.1: profiles + travel_contexts
              CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON           planning subjects (assembly pair + demo) must be in it
  worker.env  CJ_BETA_MEMORY_RUN_POLICY_B64 | _GZIP_B64     local-memory-run.2: the same collection + selections

The plug-in rosters (#2565, coordinator 12-08: a roster may name G2C@01-99 and formal pool subjects, see
deploy/hk/plugin_roster.py) change only in `plugins`, which needs an image that knows the formal pool:

  api.env     CJ_TAXI_INTERNAL_SUBJECTS_JSON, CJ_ECB_INTERNAL_SUBJECTS_JSON
  worker.env  CJ_TRANSLATION_ / NEARBY_ / HOTEL_ / TRANSIT_ / ROADBOOK_ / METRO_NEARBY_ / MENU_INTERNAL_SUBJECTS_JSON

Not touched: CJ_BETA_ASSEMBLY_*_SUBJECTS_JSON (exactly the bilingual assembly pair, a pool subject there stops the
worker) and the Lio grey-release subsets (CJ_LIO_ANSWER_LAYOUT_ / CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON: formal accounts
stay out until the coordinator makes them full).

usage: s-signin-pool-roster.py show            read-only: per file sha256 and roster sizes, how many demo subjects
                                               there are, the memory template `add` copies (the
                                               one at least 95% of demo subjects share exactly: its sha256, how many
                                               share it, and per other subject its demo index and the names of the
                                               fields that differ, never a value), whether api and worker are stopped, and
                                               the memory-gate list's size and whether it is full (when present),
                                               the pool roster's size and, per plug-in roster present, its size
                                               and how many pool subjects it holds
       s-signin-pool-roster.py add N           1 <= N <= 50 fresh `m4-synthetic-demo-<12 [a-z0-9]>` subjects, made
                                               on the host, appended to every roster above with that template
                                               (refused when fewer than 95% share one; the other subjects are never
                                               changed). Only adds: every existing subject and every other
                                               line stays as it is. API and worker must be stopped (step 1b window);
                                               the three candidates pass the loaders of compose.env's image offline
                                               (load_secret_environment + Runtime.load, api and worker) before any
                                               file is replaced. Prints the subjects (they are no secret: the
                                               database holds them) for the `pool` / `insert` runs that follow
       s-signin-pool-roster.py plugins         appends every pool subject a plug-in roster above lacks to that
                                               roster; a roster line that is absent (plug-in off) stays absent.
                                               Same window, checks and report as `add`, and the candidates must
                                               also pass the image's plug-in roster check (deploy/hk/plugin_roster
                                               .check_plugin_rosters: refused by an image without #2565). Run it
                                               after every `add`, before ADMISSION goes `open`
       s-signin-pool-roster.py restore PROBE   puts the changed lines of one `add` or `plugins` back (PROBE is the
                                               probe name its report gave, roster-add-<UTC stamp>-<pid> or
                                               roster-plugins-...): only while every file is still exactly what that
                                               run wrote (so a later `plugins` is restored first); result must equal
                                               its `before` sha256; same offline loader check; API and worker stopped
       s-signin-pool-roster.py readd PROBE     appends again the subjects of an earlier `add` (its probe name) that a
                                               `restore` took out, e.g. pool subjects already in the database: none
                                               may be in any roster now; otherwise exactly `add` (same template,
                                               checks, report and a new roster-add-... probe that `restore` takes back)
       s-signin-pool-roster.py memory-max-bytes N
                                               sets max_bytes of every selection in worker.env's memory run policy to
                                               N (1 <= N <= 32768, the bound of backend/memory/cj_memory/runtime.py
                                               Selection; #2619): every other policy field, the encoding and every
                                               other line stay as they are. API keeps running; the worker must run
                                               the compose.env image with every common.env name it was created with.
                                               Same lock, backup and image loader checks as `add`; then the worker
                                               alone is recreated (healthy, 20 s without a restart) and the running
                                               worker's loader must read N for every selection and the planned
                                               policy (sha256). Probe roster-memory-...: `restore` puts the old line
                                               back the same way (worker recreated, API untouched). Report: sha256,
                                               selection count and the max_bytes distribution only. Confirm before
                                               it that no run is in flight (s-signin-hk.py readback: runs 0). Once
                                               any of the three files changed again (add, plugins, a flag), that
                                               restore is refused: set the old value with memory-max-bytes instead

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
PROBE = re.compile(r'roster-(add|plugins|memory)-[0-9]{8}T[0-9]{6}Z-[0-9]{1,7}')
MEMORY_MAX = 32768
MAX_BATCH = 50

# Runs on the Hong Kong host (python3 -E; kept to 3.6, standard library only). The pure part (above MAIN) is also
# what the tests run; the side effects only start below MAIN.
HOST = r'''
import base64,fcntl,gzip,hashlib,io,json,os,re,secrets,signal,stat,subprocess,sys,time,zlib
from datetime import datetime,timezone
from pathlib import Path
if not __debug__:raise SystemExit('run with assertions on (python3 -E, no -O)')
SUBJECTS='CJ_BETA_SUBJECTS_JSON';DEMO='CJ_BETA_DEMO_SUBJECTS_JSON'
GATE='CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON'   # full Lio list in common.env (P3-8); optional
EVERYONE='all'
POOL='CJ_SIGNIN_POOL_SUBJECTS_JSON'               # the formal pool subjects (#2565); the first add writes the line
TYPED=('CJ_BETA_TYPED_MEMORY_POLICY_B64','CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64')
MESSAGE='CJ_BETA_TYPED_MESSAGE_SUBJECTS_JSON'
RUN=('CJ_BETA_MEMORY_RUN_POLICY_B64','CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64')
ADD_KEYS={'common':(SUBJECTS,DEMO,GATE,POOL),'api':TYPED+(MESSAGE,),'worker':RUN}
PLUGINS={'common':(),'api':('CJ_TAXI_INTERNAL_SUBJECTS_JSON','CJ_ECB_INTERNAL_SUBJECTS_JSON'),
         'worker':('CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON','CJ_NEARBY_INTERNAL_SUBJECTS_JSON',
                   'CJ_HOTEL_INTERNAL_SUBJECTS_JSON','CJ_TRANSIT_INTERNAL_SUBJECTS_JSON',
                   'CJ_ROADBOOK_INTERNAL_SUBJECTS_JSON','CJ_METRO_NEARBY_INTERNAL_SUBJECTS_JSON',
                   'CJ_MENU_INTERNAL_SUBJECTS_JSON')}
KEYS={f:ADD_KEYS[f]+PLUGINS[f] for f in ADD_KEYS}   # every line some mode may change (restore)
DEMO_RE=re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')
ALPHABET='abcdefghijklmnopqrstuvwxyz0123456789'
MAX_DEMO=256;MAX_BATCH=50;ENV_LIMIT=65536;POLICY_LIMIT=262144
MEMORY_MAX=32768   # backend/memory/cj_memory/runtime.py Selection: 1 <= max_bytes <= 32768 (#2619)
MAJORITY_PERCENT=95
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
def appended(raw,key,new):
    """`key=new` as a new last line (keeping a final newline); `without` takes exactly it away again."""
    assert find(raw,key) is None,key+' already present'
    line=key.encode()+b'='+new.encode('utf8')
    return raw+line+b'\n' if raw.endswith(b'\n') else raw+b'\n'+line
def without(raw,key):
    i=find(raw,key);assert i is not None,key+' missing'
    ls=lines(raw);del ls[i]
    return b'\n'.join(ls)
def only(before,after,keys,added=0):
    """Refuses a change outside the lines of `keys` (and more than `added` new lines)."""
    keep=lambda raw:[l for l in lines(raw) if name(l).decode('utf8','replace') not in keys]
    assert keep(after)==keep(before) and len(lines(after))==len(lines(before))+added,'a line other than a roster would change'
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
def subject_memory(typed,run,s):
    """What `add` copies for one subject: its typed profile and travel contexts, run profile, travel contexts, selection."""
    return dict(profile=typed['collection']['profiles'][s],travel=typed['travel_contexts'][s],
                run_profile=run['collection']['collection']['profiles'][s],
                run_travel=run['collection']['travel_contexts'][s],selection=run['selections'][s])
def canon(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def differing(a,b,prefix='',depth=2):
    """Dotted names (at most `depth` levels) of the fields where a and b differ: names only, never a value."""
    if a==b:return []
    if depth==0 or type(a) is not dict or type(b) is not dict:return [prefix or '(value)']
    out=[]
    for k in sorted(set(a)|set(b)):
        out+=differing(a.get(k),b.get(k),prefix+('.' if prefix else '')+str(k),depth-1) if k in a and k in b \
            else [prefix+('.' if prefix else '')+str(k)]
    return out
def majority(typed,run,demo):
    """(template, report): the memory every new subject gets is the one at least MAJORITY_PERCENT of the demo
    subjects share exactly (coordinator 12-08, #2565). The report gives its sha256, how many share it, and per other
    subject only its index in the demo roster and the names of the fields that differ; those subjects stay as they are."""
    groups={}
    for i,s in enumerate(demo):groups.setdefault(canon(subject_memory(typed,run,s)),[]).append(i)
    key,members=max(groups.items(),key=lambda kv:len(kv[1]))
    assert len(members)*100>=MAJORITY_PERCENT*len(demo),\
        'no memory template shared exactly by %d%% of the demo subjects; nothing written'%MAJORITY_PERCENT
    template=json.loads(key);inside=set(members)
    outliers=[[i,differing(template,subject_memory(typed,run,s))] for i,s in enumerate(demo) if i not in inside]
    return template,dict(sha256=digest(key.encode('utf8')),shared=len(members),demo=len(demo),outliers=outliers)
def gate_list(raw):
    """The memory-gate list as backend/cj_api/lio_memory_gate.py accepts it (distinct names, none blank, or `all`), else refused.
    An empty or blank value is off for everybody there: refused here too (delete the line or make it full by hand)."""
    if raw==EVERYONE:return EVERYONE
    try:g=json.loads(raw)
    except (ValueError,RecursionError):g=None
    assert type(g) is list and all(type(x) is str and x.strip() for x in g) and len(set(g))==len(g),\
        GATE+' is not a list of distinct non-blank names; nothing written'
    return g
def pool_list(raw,demo):
    """The formal pool roster: distinct pool-shaped subjects, all in the demo roster (deploy/hk/plugin_roster.py
    refuses anything else and then every plug-in that names a pool subject stays closed)."""
    try:p=json.loads(raw)
    except (ValueError,RecursionError):p=None
    assert type(p) is list and all(type(x) is str and DEMO_RE.fullmatch(x) for x in p) and len(set(p))==len(p),\
        POOL+' is not a list of distinct pool subjects; nothing written'
    assert set(p)<=set(demo),POOL+' names a subject outside the demo roster; nothing written'
    return p
def templates(files):
    """(template, report) of `majority` over the current demo subjects, after the roster checks `add` needs."""
    common,api,worker=files['common'],files['api'],files['worker']
    demo=json.loads(value(common,DEMO) or '[]')
    assert demo,'no demo subject to copy the memory profile from; nothing written'
    tk=one_of(api,TYPED);typed=policy_decode(tk,value(api,tk))
    rk=one_of(worker,RUN);run=policy_decode(rk,value(worker,rk))
    message=json.loads(value(api,MESSAGE) or 'null')
    assert type(message) is list and set(demo)<=set(message),MESSAGE+' must list every demo subject; nothing written'
    gate=value(common,GATE)
    if gate is not None:
        g=gate_list(gate)
        if g!=EVERYONE:assert set(demo)<=set(g),GATE+' must list every demo subject (a full list); nothing written'
    for s in demo:
        assert s in typed['collection']['profiles'] and s in run['collection']['collection']['profiles'] and s in run['selections'],\
            'a demo subject without a memory profile or selection; nothing written'
    return majority(typed,run,demo)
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
    t=templates(files)[0]
    subjects=json.loads(value(common,SUBJECTS));demo=json.loads(value(common,DEMO))
    assert all(DEMO_RE.fullmatch(s) for s in new) and len(set(new))==len(new) and not set(new)&set(subjects),'bad new subjects'
    assert len(demo)+len(new)<=MAX_DEMO,'the demo roster would exceed %d'%MAX_DEMO
    tk=one_of(api,TYPED);typed=policy_decode(tk,value(api,tk))
    rk=one_of(worker,RUN);run=policy_decode(rk,value(worker,rk))
    message=json.loads(value(api,MESSAGE))
    gate=None if value(common,GATE) is None else gate_list(value(common,GATE))
    assert not set(new)&(set(message)|set(typed['collection']['profiles'])|set(run['selections'])|(set() if gate in (None,EVERYONE) else set(gate))),\
        'a new subject is already in a memory roster; nothing written'
    pool=None if value(common,POOL) is None else pool_list(value(common,POOL),demo)
    for s in new:
        typed['collection']['profiles'][s]=t['profile'];typed['travel_contexts'][s]=t['travel']
        run['collection']['collection']['profiles'][s]=t['run_profile'];run['collection']['travel_contexts'][s]=t['run_travel']
        run['selections'][s]=t['selection']
    common_new=with_value(with_value(common,SUBJECTS,dumps_like(value(common,SUBJECTS),subjects+new)),
                          DEMO,dumps_like(value(common,DEMO),demo+new))
    if gate not in (None,EVERYONE):common_new=with_value(common_new,GATE,dumps_like(value(common,GATE),gate+new))
    common_new=(appended(common_new,POOL,json.dumps(new,separators=(',',':'))) if pool is None
                else with_value(common_new,POOL,dumps_like(value(common,POOL),pool+new)))
    out=dict(common=common_new,
             api=with_value(with_value(api,tk,policy_encode(tk,typed)),MESSAGE,dumps_like(value(api,MESSAGE),message+new)),
             worker=with_value(worker,rk,policy_encode(rk,run)))
    for f in ('api','worker'):assert len(out[f])<=ENV_LIMIT,f+'.env would exceed the loader limit; nothing written'
    for f in out:only(files[f],out[f],ADD_KEYS[f],1 if f=='common' and pool is None else 0)
    return out
def plugins(files):
    """(new bytes, subjects added): every pool subject appended to each plug-in roster present that lacks it."""
    common=files['common'];demo=json.loads(value(common,DEMO) or '[]')
    raw=value(common,POOL);assert raw is not None,POOL+' missing (add writes it); nothing written'
    pool=pool_list(raw,demo);assert pool,POOL+' is empty; nothing written'
    out=dict(files);added=set()
    for f,keys in PLUGINS.items():
        for k in keys:
            v=value(out[f],k)
            if v is None:continue   # a plug-in that is off stays off
            try:r=json.loads(v)
            except (ValueError,RecursionError):r=None
            assert type(r) is list and all(type(x) is str for x in r),k+' is not a list of subjects; nothing written'
            missing=[s for s in pool if s not in r]
            if missing:out[f]=with_value(out[f],k,dumps_like(v,r+missing));added.update(missing)
    for f in ('api','worker'):assert len(out[f])<=ENV_LIMIT,f+'.env would exceed the loader limit; nothing written'
    for f in out:only(files[f],out[f],PLUGINS[f])
    return out,sorted(added)
def plugin_sizes(files):
    """Per plug-in roster present: its size and how many pool subjects it holds (names and counts only)."""
    try:pool=set(json.loads(value(files['common'],POOL) or '[]'))
    except (ValueError,RecursionError):pool=set()
    out={}
    for f,keys in PLUGINS.items():
        for k in keys:
            v=value(files[f],k)
            if v is None:continue
            try:r=json.loads(v);out[k]=[len(r),len(pool&set(r))] if type(r) is list else 'not a list'
            except (ValueError,RecursionError,TypeError):out[k]='unreadable'
    return out
def sizes(files):
    common,api,worker=files['common'],files['api'],files['worker']
    demo=json.loads(value(common,DEMO) or '[]')
    out=dict(subjects=len(json.loads(value(common,SUBJECTS) or '[]')),demo=len(demo))
    if value(common,GATE) is not None:
        try:
            g=gate_list(value(common,GATE))
            out.update(memory_gate=EVERYONE if g==EVERYONE else len(g),memory_gate_full=True if g==EVERYONE else set(demo)<=set(g))
        except AssertionError:out.update(memory_gate=None,memory_gate_full=False)   # the other sizes still print
    if value(common,POOL) is not None:
        try:out.update(pool=len(pool_list(value(common,POOL),demo)))
        except AssertionError:out.update(pool=None)
    out.update(plugins=plugin_sizes(files))
    tk=[k for k in TYPED if find(api,k) is not None];rk=[k for k in RUN if find(worker,k) is not None]
    if len(tk)==1:p=policy_decode(tk[0],value(api,tk[0]));out.update(typed_profiles=len(p['collection']['profiles']),typed_encoding=tk[0])
    if len(rk)==1:
        p=policy_decode(rk[0],value(worker,rk[0]));out.update(run_selections=len(p['selections']),run_encoding=rk[0])
        try:out.update(run_max_bytes=max_bytes_counts(p))
        except (KeyError,TypeError,AttributeError):out.update(run_max_bytes='unreadable')
    m=value(api,MESSAGE)
    if m is not None:out.update(typed_message=len(json.loads(m)))
    return out
def changed_lines(before,after):
    """{file: {key: old line value, or None for a line the run added}} for the keys whose line differs (what
    `restore` writes back)."""
    out={}
    for f in before:
        for k in KEYS[f]:
            if value(before[f],k)!=value(after[f],k):out.setdefault(f,{})[k]=value(before[f],k)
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
        for k,v in keys.items():out[f]=without(out[f],k) if v is None else with_value(out[f],k,v)
    return out
def max_bytes_counts(run):
    """{max_bytes: how many selections} of a run policy (numbers only)."""
    out={}
    for r in run['selections'].values():out[str(r['max_bytes'])]=out.get(str(r['max_bytes']),0)+1
    return out
def run_policy(worker):
    rk=one_of(worker,RUN);return rk,policy_decode(rk,value(worker,rk))
def memory_max_bytes(files,n):
    """New bytes of the three files with every run-policy selection's max_bytes set to n (#2619); the encoding stays,
    and no other policy field and no other line changes."""
    assert type(n) is int and 1<=n<=MEMORY_MAX,'max_bytes must be 1 to %d; nothing written'%MEMORY_MAX
    worker=files['worker'];rk,run=run_policy(worker)
    sel=run.get('selections') if type(run) is dict else None
    assert type(sel) is dict and sel and all(type(r) is dict and set(r)=={'subject','slots','max_bytes'}
                                             and type(r['max_bytes']) is int for r in sel.values()),\
        'the run policy selections are not subject/slots/max_bytes rows; nothing written'
    for r in sel.values():r['max_bytes']=n
    new=with_value(worker,rk,policy_encode(rk,run))
    assert len(new)<=ENV_LIMIT,'worker.env would exceed the loader limit; nothing written'
    want=run_policy(worker)[1]
    for r in want['selections'].values():r['max_bytes']=n
    assert canon(run_policy(new)[1])==canon(want),'a run policy field other than max_bytes would change; nothing written'
    only(worker,new,RUN)
    return dict(files,worker=new)

MAIN=__name__=='__main__'
# common.env reaches the containers through env_file, read only when a container is created: start with a recreate.
START=('then start (never docker start): cd /srv/g2c-beta && docker compose --env-file compose.env -f deploy/hk/compose.yaml '
       '-f deploy/hk/compose.local-pg.yaml up -d --no-deps --force-recreate worker, then the same for api')
if MAIN:
    R=Path('/srv/g2c-beta');PATHS={'common':R/'common.env','api':R/'api.env','worker':R/'worker.env'}
    API_C='g2c-beta-api-1';WORKER_C='g2c-beta-worker-1';OWNER=(10001,10001)
    mode=sys.argv[1];arg=sys.argv[2] if len(sys.argv)>2 else None
    assert (mode in('show','plugins') and arg is None) or (mode=='add' and re.fullmatch(r'[0-9]{1,2}',arg or '')) \
        or (mode=='readd' and re.fullmatch(r'roster-add-[0-9]{8}T[0-9]{6}Z-[0-9]{1,7}',arg or '')) \
        or (mode=='restore' and re.fullmatch(r'roster-(add|plugins|memory)-[0-9]{8}T[0-9]{6}Z-[0-9]{1,7}',arg or '')) \
        or (mode=='memory-max-bytes' and re.fullmatch(r'[1-9][0-9]{0,4}',arg or '') and int(arg)<=MEMORY_MAX),'bad argument'
    # #2619: the memory max_bytes change (and its restore) keeps the API running and recreates the worker alone.
    MEMORY=mode=='memory-max-bytes' or (mode=='restore' and arg.startswith('roster-memory-'))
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
    # In a throw-away container of the image: the role's loaders on the candidate files, and for `plugins` the image's
    # plug-in roster check (#2565: an image without it refuses); fixed words or a class name only.
    CHECK=("import json,re,sys\nrole=sys.argv[1]\ntry:\n from deploy.hk.configuration import Runtime,load_secret_environment\n"
           " load_secret_environment(role)\n"
           " if sys.argv[2:]==['plugins']:\n  from deploy.hk.plugin_roster import check_plugin_rosters\n  check_plugin_rosters(role)\n"
           " Runtime.load('/tmp/roster-check',worker=role=='worker').close()\n out=dict(ok=True)\n"
           "except Exception as x:\n m=str(x) if isinstance(x,ValueError) else ''\n"
           " out=dict(ok=False,error=m if re.fullmatch(r'[A-Za-z][A-Za-z_ ]{0,100}',m) else type(x).__name__)\nprint(json.dumps(out))")
    def precheck(cand,image,extra=()):
        out={}
        for role in ('api','worker'):
            c,o=sh(['docker','run','--rm','--network=none','--read-only','--tmpfs','/tmp','--user','10001:10001',
                    '--memory','805306368','--log-driver','none','--env-file',str(cand['common']),
                    '-v',str(cand[role])+':/run/secrets/'+role+'.env:ro','--entrypoint','python',image,'-B','-c',CHECK,role,
                    *extra],timeout=180)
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
    def state():
        r=subprocess.run(['docker','inspect',WORKER_C],cwd=str(R),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,timeout=60)
        assert r.returncode==0,'worker inspect failed'
        return json.loads(r.stdout.decode())[0]
    def worker_ready(image):
        """The worker runs healthy, on the compose.env image (tag and id), created with every common.env name, so
        the recreate changes nothing but worker.env (names only, never a value)."""
        s=state();assert s['State'].get('Running') is True and s['State'].get('Health',{}).get('Status')=='healthy',\
            'the worker must be running and healthy; nothing written'
        c,o=sh(['docker','image','inspect','--format','{{.Id}}',image],timeout=60)
        assert s['Config'].get('Image')==image and c==0 and o.decode().strip()==s.get('Image'),\
            'the running worker is not the compose.env image; nothing written'
        names={e.split('=',1)[0] for e in s['Config'].get('Env') or []}
        common={name(l).decode('utf8','replace') for l in lines(files['common']) if l.strip() and not l.lstrip().startswith(b'#')}   # a bare NAME line counts too (s-worker-flag.sh)
        assert common<=names,'common.env has names the running worker was not created with; nothing written'
    COMPOSE=['docker','compose','--env-file',str(R/'compose.env'),'-f',str(R/'deploy/hk/compose.yaml'),'-f',str(R/'deploy/hk/compose.local-pg.yaml')]
    def recreate(written):
        """The worker alone (s-worker-flag.sh's recreate): healthy, then 20 s without a restart, started after `written`."""
        if sh(['systemctl','is-active','g2c-beta-backup.service'])[1].decode().strip() not in('inactive','failed'):raise RuntimeError('backup started')
        with open(str(B/'compose.log'),'ab') as log:
            subprocess.check_call(COMPOSE+['up','-d','--no-deps','--force-recreate','worker'],cwd=str(R),
                                  stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=300)
        end=time.monotonic()+240   # healthcheck: interval 30 s, start_period 60 s
        while True:
            try:s=state()
            except (AssertionError,ValueError,IndexError,KeyError):s={'State':{}}   # inspect right after recreate may fail
            if s['State'].get('Health',{}).get('Status')=='healthy' and s['State'].get('Running') and s['State'].get('Restarting') is False:break
            if time.monotonic()>end:raise RuntimeError('worker not healthy')
            time.sleep(3)
        started,restarts=s['State']['StartedAt'],s['RestartCount'];time.sleep(20)
        s2=state()
        assert s2['State']['Running'] and s2['State']['StartedAt']==started and s2['RestartCount']==restarts,'worker restarted'
        assert started[:19]>=written[:19],'worker did not start after the write'
        return started
    # In the running worker: its own loader on its own worker.env; numbers and a sha256 only.
    SEEN=("import hashlib,json\nfrom deploy.hk.configuration import load_secret_environment,memory_run_policy_bytes\n"
          "load_secret_environment('worker')\np=json.loads(memory_run_policy_bytes().decode('utf8'))\nc={}\n"
          "for r in p['selections'].values():c[str(r['max_bytes'])]=c.get(str(r['max_bytes']),0)+1\n"
          "out=dict(selections=len(p['selections']),max_bytes=c,sha256=hashlib.sha256(json.dumps(p,sort_keys=True,"
          "separators=(',',':'),ensure_ascii=False).encode('utf8')).hexdigest())\nprint(json.dumps(out))")
    def seen():
        c,o=sh(['docker','exec',WORKER_C,'python','-B','-c',SEEN],timeout=60)
        assert c==0,'the running worker could not read its run policy'
        return json.loads(o.decode().strip().splitlines()[-1])
    def policy_view(raw):
        p=run_policy(raw)[1]
        return dict(selections=len(p['selections']),max_bytes=max_bytes_counts(p),sha256=digest(canon(p).encode('utf8')))
    files={f:read(f) for f in PATHS}
    if mode=='show':
        out=dict(sha256={f:digest(b) for f,b in files.items()},api_running=running(API_C),worker_running=running(WORKER_C),
                 leftover=sorted(p.name for g in LEFTOVER for p in R.glob(g)))  # a killed run's candidates: delete them
        try:out.update(sizes(files))
        except Exception as e:out.update(sizes='unreadable: '+type(e).__name__)
        try:out.update(template=templates(files)[1])
        except AssertionError as e:out.update(template=None,why=str(e)[:120])
        except Exception as e:out.update(template=None,why='unreadable: '+type(e).__name__)  # never a value
        print(json.dumps(out,sort_keys=True));sys.exit(0)
    lockfile=open(str(R/'probes/common-flag.lock'),'a')
    try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:raise SystemExit('another api/worker flag change is running')
    if sh(['systemctl','is-active','g2c-beta-backup.service'])[1].decode().strip() not in('inactive','failed'):raise SystemExit('backup running')
    if not MEMORY:assert not running(API_C) and not running(WORKER_C),'api and worker must be stopped (step 1b window); nothing written'
    signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    if mode=='readd':
        A=R/'probes'/arg;assert A.is_dir() and (A/'saved.json').is_file(),'no such add probe'
        again=readd_subjects(json.loads((A/'saved.json').read_text()))
    if mode in('add','readd','plugins'):   # a readd is an add of known subjects: same probe kind, so `restore` takes it back
        B=R/'probes'/('roster-'+('plugins' if mode=='plugins' else 'add')+'-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)
    elif mode=='memory-max-bytes':
        B=R/'probes'/('roster-memory-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)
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
    if mode=='plugins':   # outside the try below: its handler would take finish()'s SystemExit for a failure
        try:planned=plugins(files)
        except Exception as error:
            report.update(ok=False,error=type(error).__name__+': '+(str(error)[:200] if isinstance(error,AssertionError) else ''))
            finish(1)
        if not planned[1]:
            report.update(ok=True,nothing_to_do='every plug-in roster present already holds every pool subject');finish(0)
    if mode=='memory-max-bytes':
        try:target=memory_max_bytes(files,int(arg))
        except Exception as error:
            report.update(ok=False,error=type(error).__name__+': '+(str(error)[:200] if isinstance(error,AssertionError) else ''))
            finish(1)
        if list(policy_view(files['worker'])['max_bytes'])==[arg]:   # already N everywhere: no re-encoding, no recreate
            report.update(ok=True,nothing_to_do='every selection already has max_bytes '+arg,max_bytes=policy_view(files['worker'])['max_bytes'])
            finish(0)
    try:
        if mode=='memory-max-bytes':
            new=target
            saved=changed_lines(files,new)
            with open(str(B/'saved.json'),'x') as h:json.dump(dict(saved=saved,after={f:digest(b) for f,b in new.items()},
                                                                  before=report['before'],subjects=[],readd_of=None,max_bytes=int(arg)),h)
            os.chmod(str(B/'saved.json'),0o600)
            report.update(max_bytes_before=policy_view(files['worker']),max_bytes_after=policy_view(new['worker']))
        elif mode=='plugins':
            new,subjects=planned
            saved=changed_lines(files,new)
            with open(str(B/'saved.json'),'x') as h:json.dump(dict(saved=saved,after={f:digest(b) for f,b in new.items()},
                                                                  before=report['before'],subjects=subjects,readd_of=None),h)
            os.chmod(str(B/'saved.json'),0o600)
            report.update(subjects_added=len(subjects),plugins_before=plugin_sizes(files),plugins_after=plugin_sizes(new))
        elif mode in('add','readd'):
            existing=set(json.loads(value(files['common'],SUBJECTS)))
            subjects=fresh(existing,int(arg)) if mode=='add' else again
            if mode=='readd':report.update(readd_of=arg)
            new=add(files,subjects)
            saved=changed_lines(files,new)
            with open(str(B/'saved.json'),'x') as h:json.dump(dict(saved=saved,after={f:digest(b) for f,b in new.items()},
                                                                  before=report['before'],subjects=subjects,
                                                                  readd_of=arg if mode=='readd' else None),h)
            os.chmod(str(B/'saved.json'),0o600)
            report.update(subjects=subjects,template=templates(files)[1],sizes_before=sizes(files),sizes_after=sizes(new))
        else:
            s=json.loads((B.parent/'saved.json').read_text())
            for f in PATHS:assert digest(files[f])==s['after'][f],PATHS[f].name+' is no longer what that add wrote; nothing written'
            new=restored(files,s['saved'])
            for f in PATHS:assert digest(new[f])==s['before'][f],'restored '+PATHS[f].name+' differs from that add\'s before'
            report.update(subjects_removed=len(s['subjects']),sizes_after=sizes(new))
            if MEMORY:report.update(max_bytes_before=policy_view(files['worker']),max_bytes_after=policy_view(new['worker']))
        changed=[f for f in PATHS if new[f]!=files[f]]
        image=compose_image()
        for f in changed:
            p=PATHS[f];c=p.with_name('.'+p.name+'.roster-check.'+str(os.getpid()))
            fd=os.open(str(c),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as h:
                os.fchown(h.fileno(),*OWNER);os.fchmod(h.fileno(),0o600);h.write(new[f]);h.flush()
            cand[f]=c
        for f in PATHS:cand.setdefault(f,PATHS[f])
        if MEMORY:worker_ready(image)
        pre=precheck(cand,image,('plugins',) if mode=='plugins' else ());report.update(precheck=pre)
        assert all(v.get('ok') is True for v in pre.values()),'the image loaders refuse the candidate files; nothing written'
        for f in ('worker','api','common'):
            if f in changed:replace(f,new[f],files[f])
        if MEMORY:
            written=datetime.now(timezone.utc).isoformat();report.update(written_at=written)
            report.update(worker_started_at=recreate(written))
            got=seen();report.update(seen=got)
            assert got==policy_view(new['worker']),'the running worker reads another run policy'
        report.update(ok=True,after={f:digest(new[f]) for f in PATHS},
                      next=('operator container, per subject: demo_accounts pool <subject> --expires-at <RFC3339>, then insert <subject>; '
                            'then (image with #2565) s-signin-pool-roster.py plugins; ' if mode=='add'
                            else 'operator container, per subject (runbook orphan step): inspect first; insert where pool ran, pool then insert where it never ran; ' if mode=='readd'
                            else '')+START)
        if MEMORY:report.update(next='done: the worker was recreated and reads the new policy; watch 10 minutes (ALERT, 5xx)')
    except BaseException as error:
        report.update(ok=False,error=type(error).__name__+': '+(str(error)[:200] if isinstance(error,AssertionError) else ''))
        if new is not None:
            restore={}
            for f in PATHS:
                try:
                    if new[f]!=files[f] and PATHS[f].read_bytes()==new[f]:replace(f,files[f],new[f]);restore[f]='ok'
                except BaseException as again:restore[f]='FAILED '+type(again).__name__
            if MEMORY and restore.get('worker')=='ok':
                try:restore.update(worker_started_at=recreate(datetime.now(timezone.utc).isoformat()))
                except BaseException as again:restore.update(worker_recreate='FAILED '+type(again).__name__)
                else:   # #2620 review P3-1: the recreated worker's own loader must read the old policy again
                    try:back=seen();restore.update(seen=back,seen_ok=back==policy_view(files['worker']))
                    except BaseException as again:restore.update(seen_ok='FAILED '+type(again).__name__)
            report.update(restore=restore)
        finish(1)
    finally:
        for f,c in cand.items():
            if c!=PATHS[f] and c.exists():c.unlink()
    finish(0)
'''


def main(argv):
    ok = (argv in (['show'], ['plugins']) or (len(argv) == 2 and argv[0] == 'add' and re.fullmatch(r'[0-9]{1,2}', argv[1])
                                             and 1 <= int(argv[1]) <= MAX_BATCH)
          or (len(argv) == 2 and argv[0] == 'restore' and PROBE.fullmatch(argv[1]))
          or (len(argv) == 2 and argv[0] == 'readd' and PROBE.fullmatch(argv[1]) and argv[1].startswith('roster-add-'))
          or (len(argv) == 2 and argv[0] == 'memory-max-bytes' and re.fullmatch(r'[1-9][0-9]{0,4}', argv[1])
              and int(argv[1]) <= MEMORY_MAX))
    if not ok:
        print(__doc__.split('usage:', 1)[1].split('Each write', 1)[0], file=sys.stderr)
        return 2
    return subprocess.run(SSH + ['timeout', '900', 'python3', '-E', '-', *argv], input=HOST.encode(),
                          timeout=960).returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
