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
a difference the file does not name, a file that is not different, a host file that changed since the accept
file was written, or a host path that is not a regular file (a symlink) refuses the whole apply before anything is
written. It runs only while the daily backup is not active (checked again before every file) and under the release
lock, copies each original into probes/host-files-<source>-<accept>-<time>/ with a manifest, replaces each file
(temporary file in the same directory, owner and mode kept, checked, fsync, rename; the Caddyfile is rewritten in
place because caddy mounts it as a single file) and reads every sha256 back. A failure part way puts back every file
it touched, the failing one included, and names any it could not put back. Nothing is restarted or reloaded: the
output lists what each change needs (`compose up`, `systemctl daemon-reload`, `caddy reload`, the next backup or
alert run), for the release run book to do in its own step.

`restore` checks that each file still has the sha256 apply wrote and that each backup copy still has the original
sha256, then puts the originals back (a file apply created is moved into the backup directory, never deleted), reads
them back and lists what the restore needs to take effect, like apply.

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
    'deploy/hk/Caddyfile': (ROOT + '/deploy/hk/Caddyfile', 'caddy reload'),
    'deploy/hk/daily-backup.sh': (ROOT + '/deploy/hk/daily-backup.sh', 'next daily backup'),
    'deploy/hk/daily_backup_image.py': (ROOT + '/deploy/hk/daily_backup_image.py', 'next daily backup'),
    'deploy/hk/ops_alerts.py': (ROOT + '/deploy/hk/ops_alerts.py', 'next alert or backup run'),
    # P1-1 / P1-2: keep host authorization deadlines & budget-ledger archive wrapper in sync with release source.
    'backend/usage/cj_usage/authorization_deadlines.json': (ROOT + '/deploy/hk/authorization_deadlines.json', 'next alert or backup run'),
    'deploy/hk/m4-budget-archive.sh': (ROOT + '/deploy/hk/m4-budget-archive.sh', 'next budget archive run'),
    **{'deploy/hk/' + unit: (UNITS + '/' + unit, 'systemctl daemon-reload') for unit in (
        'g2c-beta-backup.service', 'g2c-beta-backup.timer', 'g2c-beta-ops-alerts.service', 'g2c-beta-ops-alerts.timer',
        'g2c-rejected-intakes-prune.service', 'g2c-rejected-intakes-prune.timer',
        'g2c-m4-budget-archive.service', 'g2c-m4-budget-archive.timer',
        # #2542 / #1883: sign-in retention (deletes expired challenges); first installed by C9 after S21 (coordinator 12-09)
        'g2c-signin-retention.service', 'g2c-signin-retention.timer')},
}
# Written in place (same inode), because caddy mounts it as a single file; the others are replaced by rename.
INPLACE = {'deploy/hk/Caddyfile'}
LOCK = ROOT + '/probes/application-deploy.lock'
BACKUP_SERVICE = 'g2c-beta-backup.service'
SHA = re.compile(r'[0-9a-f]{64}')
SOURCE = re.compile(r'[0-9a-f]{40}')
BACKUP = re.compile(r'host-files-[0-9a-f]{12}-[0-9a-f]{12}-[0-9]{8}T[0-9]{6}\.[0-9]{6}Z')


def stamp(now):
    return time.strftime('%Y%m%dT%H%M%S', time.gmtime(now)) + '.%06dZ' % int(now % 1 * 1e6)

# Runs on the host with its own python3 (3.6, standard library only). Reads one JSON request on stdin.
HOST_PROGRAM = r'''
import base64,fcntl,hashlib,json,os,signal,stat,subprocess,sys
request=json.loads(sys.stdin.read())
if request['action']!='read':
    # A dropped ssh session must not stop a write half way (the Caddyfile is rewritten in place).
    signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(path):
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    except FileNotFoundError:return None
    with os.fdopen(fd,'rb') as f:return f.read()
def facts(path):
    try:st=os.lstat(path)
    except FileNotFoundError:return None
    if not stat.S_ISREG(st.st_mode):return dict(sha256=None,irregular=True)   # a symlink or other: never followed or replaced
    return dict(sha256=sha(read(path)),mode=st.st_mode&0o7777,uid=st.st_uid,gid=st.st_gid)
def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
def write_all(fd,raw):
    view=memoryview(raw)
    while view:view=view[os.write(fd,view):]   # os.write may write less than asked (e.g. a nearly full disk)
def put(path,raw,mode,uid,gid,inplace):
    if inplace and os.path.lexists(path):
        # A single-file bind mount (Caddyfile) keeps seeing the inode it was started with: rewrite that inode.
        fd=os.open(path,os.O_WRONLY|os.O_NOFOLLOW)
        try:os.ftruncate(fd,0);write_all(fd,raw);os.fsync(fd)
        finally:os.close(fd)
    else:
        tmp=path+'.host-files.tmp'
        if os.path.lexists(tmp):os.unlink(tmp)   # this tool's own name, left by an interrupted run
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            write_all(fd,raw)
            if uid is not None:os.fchown(fd,uid,gid)   # a new file keeps the creating (root) owner
            os.fchmod(fd,mode);os.fsync(fd)
        finally:os.close(fd)
        try:
            if sha(read(tmp) or b'')!=sha(raw):raise RuntimeError('temporary file differs')
            os.rename(tmp,path)
        finally:
            if os.path.lexists(tmp):os.unlink(tmp)
        fsync_dir(os.path.dirname(path))
    if sha(read(path) or b'')!=sha(raw):raise RuntimeError('readback differs')
def backup_running():
    state=subprocess.run(['systemctl','is-active',request['backup_service']],stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,universal_newlines=True).stdout.strip()
    return state in ('active','activating','deactivating','reloading')
def locked():
    fd=os.open(request['lock'],os.O_RDWR|os.O_CREAT,0o600)
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:raise SystemExit('release lock is held by another step')
    return fd
def put_back(entries):
    # Original bytes, mode and owner back for each entry (a file that did not exist is moved into the backup
    # directory, never deleted); every entry is tried, the ones that fail are named.
    restored,failed=[],[]
    for entry in entries:
        try:
            if entry['existed']:
                now=facts(entry['host'])
                if not (now and now['sha256']==entry['from']):   # a file still as it was is left alone
                    put(entry['host'],read(entry['saved']),entry['mode'],entry['uid'],entry['gid'],entry.get('inplace',False))
            elif os.path.lexists(entry['host']):
                os.rename(entry['host'],entry['saved']+'.applied');fsync_dir(os.path.dirname(entry['host']))
            restored.append(entry['repo'])
        except Exception:failed.append(entry['repo'])
    return restored,failed
action=request['action']
if action=='read':
    out={path:facts(path) for path in request['paths']}
    if request.get('contents'):
        out={path:dict(value,content=base64.b64encode(read(path)).decode())
             if value is not None and not value.get('irregular') and path in request['contents'] else value
             for path,value in out.items()}
    print(json.dumps(out,sort_keys=True))
elif action=='apply':
    lock=locked()
    if backup_running():raise SystemExit('daily backup is running; wait for it')
    checked=[]
    for item in request['files']:   # everything is checked before the backup directory is made
        now=facts(item['host'])
        if now is not None and now.get('irregular'):raise SystemExit('not a regular file (symlink?), replace it by hand: '+item['repo'])
        if (now and now['sha256'])!=item['from']:raise SystemExit('host file changed since the accept file: '+item['repo'])
        if sha(base64.b64decode(request['payload'][item['repo']]))!=item['to']:raise SystemExit('payload differs from the accepted sha256: '+item['repo'])
        checked.append((item,now))
    directory=request['backup_dir']
    try:os.mkdir(directory,0o700)
    except FileExistsError:raise SystemExit('backup directory exists; run apply again')
    entries=[]
    for item,now in checked:
        saved=os.path.join(directory,item['repo'].replace('/','__'))
        if now is not None:
            raw=read(item['host'])
            if sha(raw)!=item['from']:raise SystemExit('host file changed while backing up: '+item['repo'])
            with open(saved,'xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        entries.append(dict(item,existed=now is not None,saved=saved,
                            mode=now['mode'] if now else 0o644,uid=now['uid'] if now else None,gid=now['gid'] if now else None))
    with open(os.path.join(directory,'manifest.json'),'x') as f:
        json.dump(dict(version='host-files-backup.1',source=request['source'],
                       entries=entries),f,sort_keys=True)
        f.flush();os.fsync(f.fileno())
    fsync_dir(directory)
    done=[]
    try:
        for entry in entries:
            # The daily backup is not under the release lock: look again before every replacement.
            if backup_running():raise RuntimeError('daily backup started')
            done.append(entry)   # before put(): a failure part way through this file is put back too
            put(entry['host'],base64.b64decode(request['payload'][entry['repo']]),entry['mode'],entry['uid'],entry['gid'],entry['inplace'])
    except Exception as error:
        restored,failed=put_back(reversed(done))
        print(json.dumps(dict(status='FAIL',error=type(error).__name__,restored=restored,not_restored=failed,backup=directory),sort_keys=True))
        raise SystemExit(2)
    print(json.dumps(dict(status='PASS',backup=directory,files={e['repo']:facts(e['host'])['sha256'] for e in entries}),sort_keys=True))
elif action=='restore':
    lock=locked()
    if backup_running():raise SystemExit('daily backup is running; wait for it')
    directory=request['backup_dir']
    with open(os.path.join(directory,'manifest.json')) as f:manifest=json.load(f)
    entries=manifest['entries']
    for entry in entries:
        now=facts(entry['host'])
        if (now and now['sha256'])!=entry['to']:raise SystemExit('host file is no longer what apply wrote: '+entry['repo'])
        if entry['existed'] and sha(read(entry['saved']) or b'')!=entry['from']:raise SystemExit('backup copy differs from the original: '+entry['repo'])
    restored,failed=put_back(entries)
    after={entry['repo']:(facts(entry['host']) or {}).get('sha256') for entry in entries}
    ok=not failed and all(after[e['repo']]==e['from'] for e in entries)
    print(json.dumps(dict(status='PASS' if ok else 'FAIL',backup=directory,files=after,not_restored=failed),sort_keys=True))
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
    return {repo: git('show', source + ':' + repo) for repo in MANIFEST}


def host(remote, request):
    result = remote(['python3', '-I', '-B', '-c', HOST_PROGRAM], json.dumps(request).encode())
    if result.returncode != 0:
        # The host's own FAIL report (what was put back, what was not) is its last stdout line: keep it whole.
        last = (result.stdout.decode(errors='replace').strip().splitlines() or [''])[-1]
        raise SystemExit('host step failed: ' + result.stderr.decode(errors='replace')[-300:]
                         + (last if last.startswith('{') and len(last) < 8000 else result.stdout.decode(errors='replace')[-300:]))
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
        old = [] if not before or 'content' not in before else base64.b64decode(before['content']).decode('utf-8', 'replace').splitlines(True)
        lines = list(difflib.unified_diff(old, files[row['path']].decode('utf-8', 'replace').splitlines(True),
                                          'host/' + row['path'], 'source/' + row['path']))
        row.update(added=sum(1 for l in lines if l.startswith('+') and not l.startswith('+++')),
                   removed=sum(1 for l in lines if l.startswith('-') and not l.startswith('---')))
        full.extend(lines)
        out(json.dumps(dict(kind='host_file_differs', **{k: row[k] for k in (
            'path', 'host_sha256', 'source_sha256', 'added', 'removed', 'effect')}), sort_keys=True))
    name = 'host-files-%s-%s' % (source[:12], stamp(clock()))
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


def apply(source, accept_path, *, remote, out=print, cwd=Path.cwd(), clock=time.time):
    raw = Path(accept_path).read_bytes()
    accept = json.loads(raw)
    files = source_files(source, cwd)
    paths = [path for path, _ in MANIFEST.values()]
    sync = accepted(source, accept, files, host(remote, dict(action='read', paths=paths)))
    if not sync:
        out(json.dumps(dict(kind='host_files_apply', status='PASS', synchronised=[], kept=sorted(accept['files'])), sort_keys=True))
        return 0
    # The time keeps names apart: the same accept file is valid again after a restore (a release re-run on the same S).
    backup = ROOT + '/probes/host-files-%s-%s-%s' % (source[:12], sha256(raw)[:12], stamp(clock()))
    for item in sync:
        item['inplace'] = item['repo'] in INPLACE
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
        raise SystemExit('backup name is host-files-<12 hex>-<12 hex>-<time> from the apply report')
    result = host(remote, dict(action='restore', backup_dir=ROOT + '/probes/' + name, lock=LOCK, backup_service=BACKUP_SERVICE))
    files = result.get('files') or {}
    out(json.dumps(dict(kind='host_files_restore', status=result.get('status'), files=files,
                        needs=sorted({MANIFEST[repo][1] for repo in files if repo in MANIFEST})), sort_keys=True))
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
