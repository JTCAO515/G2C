"""#2243: host-files.py lists every host/source difference and changes only what an accept file names.

The host program runs here against a temporary "host" (MANIFEST and ROOT re-pointed) with a fake systemctl; the
source is a temporary git checkout. Nothing touches the real host.
"""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

TOOL = Path(__file__).resolve().parents[2] / 'deploy/release-tools/host-files.py'


class Host:
    """The host: the HOST_PROGRAM runs locally. `prelude` is code run first (fault injection); systemctl answers
    from the file `backup_states`, one line per call (the last line repeats)."""
    def __init__(self, tmp, backup_state='inactive'):
        self.root = tmp / 'srv'
        (self.root / 'probes').mkdir(parents=True)
        (self.root / 'deploy/hk').mkdir(parents=True)
        (tmp / 'units').mkdir()
        bin_ = tmp / 'bin'
        bin_.mkdir()
        self.states = tmp / 'backup_states'
        self.states.write_text(backup_state + '\n')
        (bin_ / 'systemctl').write_text('#!/bin/sh\nn=$(cat "%s.n" 2>/dev/null || echo 0); echo $((n+1)) > "%s.n"\n'
                                        'sed -n "$((n+1))p" "%s" | grep . || tail -n 1 "%s"\n' % ((self.states,) * 4))
        (bin_ / 'systemctl').chmod(0o755)
        self.env = dict(os.environ, PATH=str(bin_) + os.pathsep + os.environ['PATH'])
        self.calls = []
        self.prelude = ''

    def remote(self, args, data=None, timeout=400):
        assert args[:4] == ['python3', '-I', '-B', '-c']
        self.calls.append(json.loads(data)['action'])
        return subprocess.run([sys.executable, '-I', '-B', '-c', self.prelude + args[4]], input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=self.env, timeout=60)


@pytest.fixture
def world(tmp_path):
    tool = runpy.run_path(str(TOOL))
    g = tool['main'].__globals__
    host = Host(tmp_path)
    g['ROOT'] = str(host.root)
    g['LOCK'] = str(host.root / 'probes/application-deploy.lock')
    g['MANIFEST'] = {
        'deploy/hk/Caddyfile': (str(host.root / 'deploy/hk/Caddyfile'), 'caddy reload'),
        'deploy/hk/compose.yaml': (str(host.root / 'deploy/hk/compose.yaml'), 'compose up'),
        'deploy/hk/x.service': (str(tmp_path / 'units/x.service'), 'systemctl daemon-reload'),
    }
    repo = tmp_path / 'source'
    (repo / 'deploy/hk').mkdir(parents=True)
    for name, text in (('Caddyfile', 'caddy new\n'), ('compose.yaml', 'services:\n  api: {}\n  worker: {}\n'),
                       ('x.service', '[Unit]\nDescription=x\n')):
        (repo / 'deploy/hk' / name).write_text(text)
    git = ['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid']
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    subprocess.run([*git, 'add', '.'], check=True)
    subprocess.run([*git, 'commit', '-qm', 's'], check=True)
    source = subprocess.run([*git, 'rev-parse', 'HEAD'], stdout=subprocess.PIPE, check=True).stdout.decode().strip()
    state = tmp_path / 'state'
    state.mkdir()
    # The host: Caddyfile identical, compose.yaml older (no worker), x.service absent.
    (host.root / 'deploy/hk/Caddyfile').write_text('caddy new\n')
    (host.root / 'deploy/hk/compose.yaml').write_text('services:\n  api: {}\n')
    (host.root / 'deploy/hk/compose.yaml').chmod(0o640)
    return tool, host, repo, source, state


def lines_of(fn, *args, **kwargs):
    rows = []
    code = fn(*args, out=lambda line: rows.append(json.loads(line)), **kwargs)
    return code, rows


def template(state):
    return sorted(state.glob('*.accept-template.json'))[-1]   # the latest diff's


def test_diff_lists_every_difference_and_writes_nothing_on_the_host(world):
    tool, host, repo, source, state = world
    before = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    code, rows = lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    assert code == 3 and host.calls == ['read', 'read']
    differs = {row['path']: row for row in rows if row['kind'] == 'host_file_differs'}
    assert set(differs) == {'deploy/hk/compose.yaml', 'deploy/hk/x.service'}
    assert differs['deploy/hk/compose.yaml']['added'] == 1 and differs['deploy/hk/compose.yaml']['removed'] == 0
    assert differs['deploy/hk/x.service']['host_sha256'] is None and differs['deploy/hk/x.service']['effect'] == 'systemctl daemon-reload'
    assert rows[-1]['status'] == 'DIFFERS' and rows[-1]['differing'] == 2
    accept = json.loads(template(state).read_text())
    assert set(accept['files']) == set(differs) and accept['source'] == source
    assert '+  worker: {}' in next(state.glob('*.diff')).read_text()
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == before and not (host.root.parent / 'units/x.service').exists()
    assert 'worker' not in json.dumps(rows)   # stdout carries hashes and counts, never contents


def test_diff_is_zero_when_the_host_matches(world):
    tool, host, repo, source, state = world
    (host.root / 'deploy/hk/compose.yaml').write_bytes((repo / 'deploy/hk/compose.yaml').read_bytes())
    (host.root.parent / 'units/x.service').write_bytes((repo / 'deploy/hk/x.service').read_bytes())
    code, rows = lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    assert code == 0 and rows == [dict(kind='host_files', status='SAME', differing=0, checked=3, evidence=rows[0]['evidence'])]


def test_apply_replaces_exactly_the_accepted_files_keeping_owner_and_mode_and_restore_puts_them_back(world):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    old = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    code, rows = lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    assert code == 0 and rows[-1]['status'] == 'PASS'
    assert rows[-1]['synchronised'] == ['deploy/hk/compose.yaml', 'deploy/hk/x.service'] and rows[-1]['kept'] == []
    assert rows[-1]['needs'] == ['compose up', 'systemctl daemon-reload']
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == (repo / 'deploy/hk/compose.yaml').read_bytes()
    assert (host.root / 'deploy/hk/compose.yaml').stat().st_mode & 0o777 == 0o640
    assert (host.root.parent / 'units/x.service').read_bytes() == (repo / 'deploy/hk/x.service').read_bytes()
    backup = host.root / 'probes' / rows[-1]['backup']
    assert (backup / 'deploy__hk__compose.yaml').read_bytes() == old and json.loads((backup / 'manifest.json').read_text())['source'] == source
    assert not list(host.root.rglob('*.host-files.tmp'))
    # The same accept file is refused while it is applied (nothing differs any more).
    with pytest.raises(SystemExit, match='accept file must name exactly the differing files'):
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)

    code, rows = lines_of(tool['restore'], rows[-1]['backup'], remote=host.remote)
    assert code == 0 and rows[-1]['status'] == 'PASS' and rows[-1]['needs'] == ['compose up', 'systemctl daemon-reload']
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == old
    assert not (host.root.parent / 'units/x.service').exists() and (backup / 'deploy__hk__x.service.applied').exists()


def test_a_kept_difference_is_left_alone_and_must_be_named(world):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    accept = json.loads(template(state).read_text())
    accept['files']['deploy/hk/compose.yaml'] = {'from': accept['files']['deploy/hk/compose.yaml']['from'], 'keep': True}
    path = state / 'accept.json'
    path.write_text(json.dumps(accept))
    old = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    code, rows = lines_of(tool['apply'], source, path, remote=host.remote, cwd=repo)
    assert code == 0 and rows[-1]['synchronised'] == ['deploy/hk/x.service'] and rows[-1]['kept'] == ['deploy/hk/compose.yaml']
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == old


@pytest.mark.parametrize('change', ['drop_one', 'name_identical', 'stale_from', 'wrong_to', 'wrong_source', 'keep_false'])
def test_apply_refuses_any_accept_file_that_is_not_exactly_the_current_differences(world, change):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    accept = json.loads(template(state).read_text())
    files = accept['files']
    if change == 'drop_one':
        del files['deploy/hk/x.service']
    elif change == 'name_identical':
        files['deploy/hk/Caddyfile'] = {'from': None, 'to': '0' * 64}
    elif change == 'stale_from':
        (host.root / 'deploy/hk/compose.yaml').write_text('services:\n  api: {edited: true}\n')
    elif change == 'wrong_to':
        files['deploy/hk/compose.yaml']['to'] = '0' * 64
    elif change == 'wrong_source':
        accept['source'] = 'f' * 40
    elif change == 'keep_false':
        files['deploy/hk/compose.yaml'] = {'from': files['deploy/hk/compose.yaml']['from'], 'keep': False}
    path = state / 'accept.json'
    path.write_text(json.dumps(accept))
    before = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    with pytest.raises(SystemExit):
        lines_of(tool['apply'], source, path, remote=host.remote, cwd=repo)
    assert 'apply' not in host.calls and not list((host.root / 'probes').glob('host-files-*'))
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == before


def test_apply_waits_for_a_running_daily_backup_and_writes_nothing(world, tmp_path):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    (tmp_path / 'bin/systemctl').write_text('#!/bin/sh\necho active\n')
    before = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    with pytest.raises(SystemExit, match='daily backup is running'):
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == before and not list((host.root / 'probes').glob('host-files-*'))


def test_a_failure_part_way_puts_the_replaced_files_back(world, tmp_path):
    tool, host, repo, source, state = world
    g = tool['main'].__globals__
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    # x.service is new on the host and its directory disappears after the diff: the second replacement fails.
    (tmp_path / 'units').rmdir()
    old = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    with pytest.raises(SystemExit, match='host step failed'):
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == old
    assert g['MANIFEST']['deploy/hk/x.service'][0].startswith(str(tmp_path))


def test_the_source_checkout_must_be_clean_and_exactly_at_the_source(world):
    tool, host, repo, source, state = world
    with pytest.raises(SystemExit, match='full 40-hex source'):
        tool['source_files']('a' * 40, repo)
    (repo / 'deploy/hk/Caddyfile').write_text('dirty\n')
    with pytest.raises(SystemExit, match='not clean'):
        tool['source_files'](source, repo)


def test_the_real_manifest_names_existing_host_side_files_and_no_secret_env_file():
    manifest = runpy.run_path(str(TOOL))['MANIFEST']
    root = TOOL.parents[2]
    assert all((root / repo).is_file() for repo in manifest)
    assert not any(repo.endswith('.env') or '.env.' in repo for repo in manifest)
    assert manifest['deploy/hk/compose.yaml'][0] == '/srv/g2c-beta/deploy/hk/compose.yaml'
    assert manifest['deploy/hk/g2c-beta-backup.service'][0] == '/etc/systemd/system/g2c-beta-backup.service'
    # the sign-in retention units (#2542) are host files too: a release diff shows them until they are installed
    for unit in ('g2c-signin-retention.service', 'g2c-signin-retention.timer'):
        assert manifest['deploy/hk/' + unit] == ('/etc/systemd/system/' + unit, 'systemctl daemon-reload')


def applied(world):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    code, rows = lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    assert code == 0
    return rows[-1]['backup']


def snapshot(root):
    return {str(p): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file() and 'probes' not in p.parts
            and not p.name.startswith('backup_states')}


def test_after_a_restore_the_same_source_can_be_applied_again(world):
    tool, host, repo, source, state = world
    first = applied(world)
    lines_of(tool['restore'], first, remote=host.remote)
    second = applied(world)   # same S, byte-identical accept template: a new backup directory
    assert second != first and tool['BACKUP'].fullmatch(second)
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == (repo / 'deploy/hk/compose.yaml').read_bytes()


@pytest.mark.parametrize('action', ['apply', 'restore'])
def test_the_release_lock_is_taken(world, action):
    tool, host, repo, source, state = world
    backup = applied(world) if action == 'restore' else None
    if action == 'apply':
        lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    before = snapshot(host.root.parent)
    with open(host.root / 'probes/application-deploy.lock', 'a') as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(SystemExit, match='release lock is held'):
            if action == 'apply':
                lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
            else:
                lines_of(tool['restore'], backup, remote=host.remote)
    assert snapshot(host.root.parent) == before


def host_request(world, **change):
    """An apply request as the client builds it, then changed (the host must not trust the client's checks)."""
    tool, host, repo, source, state = world
    g = tool['main'].__globals__
    compose = (repo / 'deploy/hk/compose.yaml').read_bytes()
    old = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    item = dict(repo='deploy/hk/compose.yaml', host=g['MANIFEST']['deploy/hk/compose.yaml'][0], inplace=False,
                to=hashlib.sha256(compose).hexdigest(), **{'from': hashlib.sha256(old).hexdigest()})
    request = dict(action='apply', source=source, files=[item], backup_dir=str(host.root / 'probes/host-files-x'),
                   lock=g['LOCK'], backup_service='b', payload={item['repo']: base64.b64encode(compose).decode()})
    for key, value in change.items():
        if key in ('from', 'to'):
            item[key] = value
        else:
            request[key] = value
    return tool, host, request


@pytest.mark.parametrize('change', [{'from': '0' * 64}, {'payload': {'deploy/hk/compose.yaml': base64.b64encode(b'x').decode()}}])
def test_the_host_checks_from_and_payload_itself_before_making_the_backup(world, change):
    tool, host, request = host_request(world, **change)
    before = snapshot(host.root.parent)
    with pytest.raises(SystemExit, match='host step failed'):
        tool['host'](host.remote, request)
    assert snapshot(host.root.parent) == before and not (host.root / 'probes/host-files-x').exists()


def test_a_symlinked_host_file_is_refused_not_followed(world, tmp_path):
    tool, host, request = host_request(world)
    target = tmp_path / 'elsewhere.yaml'
    target.write_bytes((host.root / 'deploy/hk/compose.yaml').read_bytes())
    (host.root / 'deploy/hk/compose.yaml').unlink()
    (host.root / 'deploy/hk/compose.yaml').symlink_to(target)
    request['files'][0]['from'] = None
    with pytest.raises(SystemExit, match='not a regular file'):
        tool['host'](host.remote, request)
    assert (host.root / 'deploy/hk/compose.yaml').is_symlink() and target.read_bytes().startswith(b'services:\n  api')


def test_the_client_fails_when_the_host_reports_other_hashes(world):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)

    def lying(args, data=None, timeout=400):
        result = host.remote(args, data, timeout)
        if json.loads(data)['action'] == 'apply':
            report = json.loads(result.stdout)
            report['files'] = {k: '0' * 64 for k in report['files']}
            result.stdout = json.dumps(report).encode()
        return result
    code, rows = lines_of(tool['apply'], source, template(state), remote=lying, cwd=repo)
    assert code == 2 and rows[-1]['status'] == 'FAIL'


def test_short_writes_are_completed(world):
    tool, host, repo, source, state = world
    host.prelude = ('import os\n_w=os.write\nos.write=lambda fd,data:_w(fd,bytes(data[:3]))\n')
    applied(world)
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == (repo / 'deploy/hk/compose.yaml').read_bytes()
    assert (host.root.parent / 'units/x.service').read_bytes() == (repo / 'deploy/hk/x.service').read_bytes()


def test_a_failed_readback_puts_back_every_file_touched_including_the_failing_one(world):
    tool, host, repo, source, state = world
    # Caddyfile absent on the host (a new file, sorted first); compose.yaml is corrupted once right after its rename.
    (host.root / 'deploy/hk/Caddyfile').unlink()
    old = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    host.prelude = ('import os\n_r=os.rename\n_n=[0]\n'
                    'def rename(a,b):\n'
                    '    _r(a,b)\n'
                    '    if b.endswith("compose.yaml") and not _n[0]:\n'
                    '        _n[0]=1\n        open(b,"ab").write(b"#")\n'
                    'os.rename=rename\n')
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    with pytest.raises(SystemExit, match='host step failed') as failed:
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    report = json.loads(str(failed.value)[str(failed.value).index('{'):])
    assert report['status'] == 'FAIL' and report['error'] == 'RuntimeError' and report['not_restored'] == []
    assert report['restored'] == ['deploy/hk/compose.yaml', 'deploy/hk/Caddyfile']
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == old
    assert (host.root / 'deploy/hk/compose.yaml').stat().st_mode & 0o777 == 0o640
    assert not (host.root / 'deploy/hk/Caddyfile').exists() and not (host.root.parent / 'units/x.service').exists()
    assert not list(host.root.rglob('*.host-files.tmp'))


def test_a_daily_backup_starting_part_way_stops_and_puts_back(world):
    tool, host, repo, source, state = world
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    old = (host.root / 'deploy/hk/compose.yaml').read_bytes()
    host.states.write_text('inactive\ninactive\nactive\n')   # start, before compose.yaml, before x.service
    with pytest.raises(SystemExit, match='host step failed'):
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    assert (host.root / 'deploy/hk/compose.yaml').read_bytes() == old and not (host.root.parent / 'units/x.service').exists()


def test_the_caddyfile_is_rewritten_in_place(world):
    tool, host, repo, source, state = world
    caddy = host.root / 'deploy/hk/Caddyfile'
    caddy.write_text('caddy old\n')
    inode = caddy.stat().st_ino
    backup = applied(world)
    assert caddy.read_text() == 'caddy new\n' and caddy.stat().st_ino == inode
    code, rows = lines_of(tool['restore'], backup, remote=host.remote)
    assert code == 0 and caddy.read_text() == 'caddy old\n' and caddy.stat().st_ino == inode
    assert 'caddy reload' in rows[-1]['needs']


@pytest.mark.parametrize('tamper', ['host_changed', 'backup_changed', 'backup_running'])
def test_restore_refuses_before_writing_anything(world, tamper):
    tool, host, repo, source, state = world
    backup = applied(world)
    if tamper == 'host_changed':
        (host.root / 'deploy/hk/compose.yaml').write_text('edited by hand\n')
    elif tamper == 'backup_changed':
        (host.root / 'probes' / backup / 'deploy__hk__compose.yaml').write_text('not the original\n')
    else:
        host.states.write_text('active\n')
        (host.root.parent / 'backup_states.n').unlink()
    before = snapshot(host.root.parent)
    with pytest.raises(SystemExit):
        lines_of(tool['restore'], backup, remote=host.remote)
    assert snapshot(host.root.parent) == before


def test_a_corrupted_temporary_file_is_caught_before_the_rename(world):
    tool, host, repo, source, state = world
    compose = host.root / 'deploy/hk/compose.yaml'
    inode, old = compose.stat().st_ino, compose.read_bytes()
    # The first write into a temporary file is corrupted: the host file must never be renamed over.
    host.prelude = ('import os\n_o,_w=os.open,os.write\n_t=set()\n_n=[0]\n'
                    'def op(p,*a,**k):\n'
                    '    fd=_o(p,*a,**k)\n'
                    '    if str(p).endswith(".host-files.tmp"):_t.add(fd)\n'
                    '    return fd\n'
                    'def wr(fd,data):\n'
                    '    if fd in _t and not _n[0]:\n'
                    '        _n[0]=1;return _w(fd,b"#"+bytes(data[1:]))\n'
                    '    return _w(fd,data)\n'
                    'os.open,os.write=op,wr\n')
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    with pytest.raises(SystemExit, match='host step failed'):
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    assert compose.read_bytes() == old and compose.stat().st_ino == inode


@pytest.mark.skipif(os.geteuid() == 0, reason='root ignores the read-only backup directory')
def test_restore_reports_fail_and_names_a_file_it_could_not_put_back(world):
    tool, host, repo, source, state = world
    backup = applied(world)   # x.service is new: restore moves it into the backup directory
    directory = host.root / 'probes' / backup
    directory.chmod(0o500)
    try:
        with pytest.raises(SystemExit, match='host step failed') as failed:
            lines_of(tool['restore'], backup, remote=host.remote)
    finally:
        directory.chmod(0o700)
    report = json.loads(str(failed.value)[str(failed.value).index('{'):])
    assert report['status'] == 'FAIL' and report['not_restored'] == ['deploy/hk/x.service']


def test_a_failed_in_place_write_is_put_back_in_place(world):
    tool, host, repo, source, state = world
    caddy = host.root / 'deploy/hk/Caddyfile'
    caddy.write_text('caddy old\n')
    inode = caddy.stat().st_ino
    # The first write into the Caddyfile itself (in place, after the truncate) writes 2 bytes, then fails.
    host.prelude = ('import os,errno\n_o,_w=os.open,os.write\n_c=set()\n_n=[0]\n'
                    'def op(p,*a,**k):\n'
                    '    fd=_o(p,*a,**k)\n'
                    '    if str(p).endswith("/Caddyfile"):_c.add(fd)\n'
                    '    return fd\n'
                    'def wr(fd,data):\n'
                    '    if fd in _c and not _n[0]:\n'
                    '        _n[0]=1;_w(fd,bytes(data[:2]));raise OSError(errno.ENOSPC,"full")\n'
                    '    return _w(fd,data)\n'
                    'os.open,os.write=op,wr\n')
    lines_of(tool['diff'], source, remote=host.remote, cwd=repo, state=state)
    with pytest.raises(SystemExit, match='host step failed') as failed:
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)
    report = json.loads(str(failed.value)[str(failed.value).index('{'):])
    assert report['restored'] == ['deploy/hk/Caddyfile'] and report['not_restored'] == []
    assert caddy.read_text() == 'caddy old\n' and caddy.stat().st_ino == inode
