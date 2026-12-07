"""#2243: keep the Hong Kong host's own copies of deploy/hk files in step with the release source, explicitly.

The image carries the application. The host itself runs some files of the same source: the Compose files, the
Caddyfile, the daily backup scripts, the host alerts and the systemd units (MANIFEST). A release that only swaps
the image leaves them as they were (12-02: compose.yaml was still the 11-23 version, so #2238's worker
healthcheck and the lio-log mount had never taken effect). This tool makes every difference visible and every
change explicit:

    rel.sh host-files.py diff <S>                 read only: compare MANIFEST on the host with the source checkout
    rel.sh host-files.py apply <S> <accept.json>  write only the accepted files: back up, replace atomically, read back
    rel.sh host-files.py restore <backup name>    put the backed-up originals back and read them back

`diff` prints one row per file (path, host and source sha256, lines added/removed, what makes it take effect) and
writes the full unified diff and an accept template into the private state directory; it exits 0 when the host
matches and 3 when it does not. Nothing is written on the host.

`apply` takes an accept file that names every differing file, each either synchronised
({"from": <host sha256 or null>, "to": <source sha256>}) or kept on purpose ({"from": <host sha256>, "keep": true});
a difference the file does not name, a file that is not different, or a host file that changed since the accept
file was written refuses the whole apply before anything is written. It runs only while the daily backup is not
active and under the release lock, copies each original into probes/host-files-<source>-<accept>/ with a manifest,
replaces each file atomically (temporary file in the same directory, owner and mode kept, fsync, rename) and reads
every sha256 back. A failure part way puts the files already replaced back. Nothing is restarted or reloaded: the
output lists what each change needs (`compose up`, `systemctl daemon-reload`, `caddy restart`, the next backup or
alert run), for the release run book to do in its own step.

`restore` checks that each file still has the sha256 apply wrote, then puts the original back (a file apply created
is moved into the backup directory, never deleted) and reads it back.

Contents are host configuration, not secrets (the env files with secrets are not in MANIFEST); the full diff stays
in the private state directory and stdout carries hashes and counts only.
"""
import base64
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

CODE = Path(__file__).resolve().parent
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
ROOT = '/srv/g2c-beta'
UNITS = '/etc/systemd/system'
# repo path -> (host path, what makes a change take effect). Changing this list is a reviewed change of this tool.
MANIFEST = {
    'deploy/hk/compose.yaml': (ROOT + '/deploy/hk/compose.yaml', 'compose up'),
    'deploy/hk/compose.local-pg.yaml': (ROOT + '/deploy/hk/compose.local-pg.yaml', 'compose up'),
    'deploy/hk/compose.backup-image.yaml': (ROOT + '/deploy/hk/compose.backup-image.yaml', 'next daily backup'),
    'deploy/hk/Caddyfile': (ROOT + '/deploy/hk/Caddyfile', 'caddy restart'),
    'deploy/hk/daily-backup.sh': (ROOT + '/deploy/hk/daily-backup.sh', 'next daily backup'),
    'deploy/hk/daily_backup_image.py': (ROOT + '/deploy/hk/daily_backup_image.py', 'next daily backup'),
    'deploy/hk/ops_alerts.py': (ROOT + '/deploy/hk/ops_alerts.py', 'next alert or backup run'),
    **{'deploy/hk/' + unit: (UNITS + '/' + unit, 'systemctl daemon-reload') for unit in (
        'g2c-beta-backup.service', 'g2c-beta-backup.timer', 'g2c-beta-ops-alerts.service', 'g2c-beta-ops-alerts.timer',
        'g2c-rejected-intakes-prune.service', 'g2c-rejected-intakes-prune.timer')},
}
LOCK = ROOT + '/probes/application-deploy.lock'
BACKUP_SERVICE = 'g2c-beta-backup.service'
SHA = re.compile(r'[0-9a-f]{64}')
SOURCE = re.compile(r'[0-9a-f]{40}')
BACKUP = re.compile(r'host-files-[0-9a-f]{12}-[0-9a-f]{12}')

# Runs on the host with its own python3 (3.6, standard library only). Reads one JSON request on stdin.
HOST_PROGRAM = r'''
import base64,fcntl,hashlib,json,os,subprocess,sys
request=json.loads(sys.stdin.read())
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(path):
    try:
        with open(path,'rb') as f:return f.read()
    except FileNotFoundError:return None
def facts(path):
    raw=read(path)
    if raw is None:return None
    st=os.stat(path)
    return dict(sha256=sha(raw),mode=st.st_mode&0o7777,uid=st.st_uid,gid=st.st_gid)
def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
def put(path,raw,mode,uid,gid):
    tmp=path+'.host-files.tmp'
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        os.write(fd,raw)
        if uid is not None:os.fchown(fd,uid,gid)   # a new file keeps the creating (root) owner
        os.fchmod(fd,mode);os.fsync(fd)
    finally:os.close(fd)
    try:os.rename(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    fsync_dir(os.path.dirname(path))
    if sha(read(path) or b'')!=sha(raw):raise RuntimeError('readback differs')
def backup_idle():
    state=subprocess.run(['systemctl','is-active',request['backup_service']],stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,universal_newlines=True).stdout.strip()
    if state in ('active','activating','deactivating','reloading'):raise SystemExit('daily backup is running; wait for it')
def locked():
    fd=os.open(request['lock'],os.O_RDWR|os.O_CREAT,0o600)
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:raise SystemExit('release lock is held by another step')
    return fd
action=request['action']
if action=='read':
    out={path:facts(path) for path in request['paths']}
    if request.get('contents'):
        out={path:dict(value,content=base64.b64encode(read(path)).decode())
             if value is not None and path in request['contents'] else value for path,value in out.items()}
    print(json.dumps(out,sort_keys=True))
elif action=='apply':
    lock=locked();backup_idle()
    directory=request['backup_dir'];os.mkdir(directory,0o700)
    entries=[]
    for item in request['files']:
        now=facts(item['host'])
        if (now and now['sha256'])!=item['from']:raise SystemExit('host file changed since the accept file: '+item['repo'])
        saved=os.path.join(directory,item['repo'].replace('/','__'))
        if now is not None:
            raw=read(item['host'])
            with open(saved,'xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        entries.append(dict(item,existed=now is not None,saved=saved,
                            mode=now['mode'] if now else 0o644,uid=now['uid'] if now else None,gid=now['gid'] if now else None))
    with open(os.path.join(directory,'manifest.json'),'x') as f:
        json.dump(dict(version='host-files-backup.1',source=request['source'],entries=entries),f,sort_keys=True)
        f.flush();os.fsync(f.fileno())
    fsync_dir(directory)
    done=[]
    try:
        for entry in entries:
            raw=base64.b64decode(request['payload'][entry['repo']])
            if sha(raw)!=entry['to']:raise RuntimeError('payload differs from the accepted sha256')
            put(entry['host'],raw,entry['mode'],entry['uid'],entry['gid']);done.append(entry)
    except Exception as error:
        restored=[]
        for entry in reversed(done):
            if entry['existed']:put(entry['host'],read(entry['saved']),entry['mode'],entry['uid'],entry['gid'])
            else:os.rename(entry['host'],entry['saved']+'.applied')
            restored.append(entry['repo'])
        print(json.dumps(dict(status='FAIL',error=type(error).__name__,restored=restored,backup=directory),sort_keys=True))
        raise SystemExit(2)
    print(json.dumps(dict(status='PASS',backup=directory,files={e['repo']:facts(e['host'])['sha256'] for e in entries}),sort_keys=True))
elif action=='restore':
    lock=locked();backup_idle()
    directory=request['backup_dir']
    with open(os.path.join(directory,'manifest.json')) as f:manifest=json.load(f)
    entries=manifest['entries']
    for entry in entries:
        now=facts(entry['host'])
        if (now and now['sha256'])!=entry['to']:raise SystemExit('host file is no longer what apply wrote: '+entry['repo'])
    for entry in entries:
        if entry['existed']:put(entry['host'],read(entry['saved']),entry['mode'],entry['uid'],entry['gid'])
        else:os.rename(entry['host'],entry['saved']+'.applied');fsync_dir(os.path.dirname(entry['host']))
    after={entry['repo']:(facts(entry['host']) or {}).get('sha256') for entry in entries}
    ok=all(after[e['repo']]==e['from'] for e in entries)
    print(json.dumps(dict(status='PASS' if ok else 'FAIL',backup=directory,files=after),sort_keys=True))
    if not ok:raise SystemExit(2)
'''


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def source_files(source, cwd=Path.cwd()):
    """MANIFEST contents at the release source: the checkout must be clean and exactly at it."""
    def git(*args):
        return subprocess.run(['git', '-C', str(cwd), *args], stdout=subprocess.PIPE, check=True).stdout
    if SOURCE.fullmatch(source) is None or git('rev-parse', 'HEAD').decode().strip() != source:
        raise SystemExit('run from the clean release-source checkout at the full 40-hex source commit')
    if git('status', '--porcelain'):
        raise SystemExit('release-source checkout is not clean')
    return {repo: (cwd / repo).read_bytes() for repo in MANIFEST}


def host(remote, request):
    result = remote(['python3', '-I', '-B', '-c', HOST_PROGRAM], json.dumps(request).encode())
    if result.returncode != 0:
        raise SystemExit('host step failed: ' + result.stderr.decode(errors='replace')[-300:]
                         + result.stdout.decode(errors='replace')[-300:])
    return json.loads(result.stdout)


def compare(files, found):
    """Rows for the files whose host copy differs from the source (absent on the host counts as different)."""
    rows = []
    for repo, (path, effect) in sorted(MANIFEST.items()):
        new = sha256(files[repo])
        old = (found.get(path) or {}).get('sha256')
        if old != new:
            rows.append(dict(path=repo, host=path, host_sha256=old, source_sha256=new, effect=effect))
    return rows


def diff(source, *, remote, out=print, cwd=Path.cwd(), state=STATE, clock=time.time):
    files = source_files(source, cwd)
    paths = [path for path, _ in MANIFEST.values()]
    rows = compare(files, host(remote, dict(action='read', paths=paths)))
    contents = host(remote, dict(action='read', paths=paths, contents=[row['host'] for row in rows])) if rows else {}
    full = []
    for row in rows:
        before = contents[row['host']]
        old = [] if before is None else base64.b64decode(before['content']).decode('utf-8', 'replace').splitlines(True)
        lines = list(difflib.unified_diff(old, files[row['path']].decode('utf-8', 'replace').splitlines(True),
                                          'host/' + row['path'], 'source/' + row['path']))
        row.update(added=sum(1 for l in lines if l.startswith('+') and not l.startswith('+++')),
                   removed=sum(1 for l in lines if l.startswith('-') and not l.startswith('---')))
        full.extend(lines)
        out(json.dumps(dict(kind='host_file_differs', **{k: row[k] for k in (
            'path', 'host_sha256', 'source_sha256', 'added', 'removed', 'effect')}), sort_keys=True))
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(clock()))
    name = 'host-files-%s-%s' % (source[:12], stamp)
    template = dict(version='host-files-accept.1', source=source,
                    files={row['path']: {'from': row['host_sha256'], 'to': row['source_sha256']} for row in rows})
    write_private(state / (name + '.diff'), ''.join(full).encode())
    write_private(state / (name + '.accept-template.json'), (json.dumps(template, indent=2, sort_keys=True) + '\n').encode())
    out(json.dumps(dict(kind='host_files', status='SAME' if not rows else 'DIFFERS', differing=len(rows),
                        checked=len(MANIFEST), evidence=name), sort_keys=True))
    return 0 if not rows else 3


def write_private(path, raw):
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def accepted(source, accept, files, found):
    """The sync list from an accept file that names exactly the current differences, each synchronised or kept."""
    rows = {row['path']: row for row in compare(files, found)}
    if (type(accept) is not dict or set(accept) != {'version', 'source', 'files'} or accept['version'] != 'host-files-accept.1'
            or accept['source'] != source or type(accept['files']) is not dict):
        raise SystemExit('accept file must be host-files-accept.1 for this source')
    if set(accept['files']) != set(rows):
        raise SystemExit('accept file must name exactly the differing files: missing %s, not differing %s' % (
            sorted(set(rows) - set(accept['files'])), sorted(set(accept['files']) - set(rows))))
    sync = []
    for repo, choice in sorted(accept['files'].items()):
        row = rows[repo]
        if type(choice) is not dict or choice.get('from') != row['host_sha256']:
            raise SystemExit('host file changed since the accept file was written: ' + repo)
        if set(choice) == {'from', 'keep'} and choice['keep'] is True:
            continue
        if set(choice) != {'from', 'to'} or choice['to'] != row['source_sha256']:
            raise SystemExit('each differing file is either {"from","to": source sha256} or {"from","keep": true}: ' + repo)
        sync.append(dict(repo=repo, host=row['host'], to=row['source_sha256'], **{'from': row['host_sha256']}))
    return sync


def apply(source, accept_path, *, remote, out=print, cwd=Path.cwd()):
    raw = Path(accept_path).read_bytes()
    accept = json.loads(raw)
    files = source_files(source, cwd)
    paths = [path for path, _ in MANIFEST.values()]
    sync = accepted(source, accept, files, host(remote, dict(action='read', paths=paths)))
    if not sync:
        out(json.dumps(dict(kind='host_files_apply', status='PASS', synchronised=[], kept=sorted(accept['files'])), sort_keys=True))
        return 0
    backup = ROOT + '/probes/host-files-%s-%s' % (source[:12], sha256(raw)[:12])
    result = host(remote, dict(action='apply', source=source, files=sync, backup_dir=backup, lock=LOCK,
                               backup_service=BACKUP_SERVICE,
                               payload={item['repo']: base64.b64encode(files[item['repo']]).decode() for item in sync}))
    ok = result.get('status') == 'PASS' and result.get('files') == {item['repo']: item['to'] for item in sync}
    needs = sorted({MANIFEST[item['repo']][1] for item in sync})
    out(json.dumps(dict(kind='host_files_apply', status='PASS' if ok else 'FAIL', synchronised=[i['repo'] for i in sync],
                        kept=sorted(set(accept['files']) - {i['repo'] for i in sync}), backup=Path(backup).name,
                        needs=needs), sort_keys=True))
    return 0 if ok else 2


def restore(name, *, remote, out=print):
    if BACKUP.fullmatch(name) is None:
        raise SystemExit('backup name is host-files-<12 hex>-<12 hex> from the apply report')
    result = host(remote, dict(action='restore', backup_dir=ROOT + '/probes/' + name, lock=LOCK, backup_service=BACKUP_SERVICE))
    out(json.dumps(dict(kind='host_files_restore', status=result.get('status'), files=result.get('files')), sort_keys=True))
    return 0 if result.get('status') == 'PASS' else 2


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    remote = runpy.run_path(str(CODE / 'hk-operator.py'))['remote']
    if len(args) == 2 and args[0] == 'diff':
        return diff(args[1], remote=remote)
    if len(args) == 3 and args[0] == 'apply':
        return apply(args[1], args[2], remote=remote)
    if len(args) == 2 and args[0] == 'restore':
        return restore(args[1], remote=remote)
    raise SystemExit('usage: host-files.py diff <S> | apply <S> <accept.json> | restore <backup name>')


if __name__ == '__main__':
    raise SystemExit(main())
