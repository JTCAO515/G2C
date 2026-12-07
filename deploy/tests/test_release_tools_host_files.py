"""#2243: host-files.py lists every host/source difference and changes only what an accept file names.

The host program runs here against a temporary "host" (MANIFEST and ROOT re-pointed) with a fake systemctl; the
source is a temporary git checkout. Nothing touches the real host.
"""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

TOOL = Path(__file__).resolve().parents[2] / 'deploy/release-tools/host-files.py'


class Host:
    def __init__(self, tmp, backup_state='inactive'):
        self.root = tmp / 'srv'
        (self.root / 'probes').mkdir(parents=True)
        (self.root / 'deploy/hk').mkdir(parents=True)
        (tmp / 'units').mkdir()
        bin_ = tmp / 'bin'
        bin_.mkdir()
        (bin_ / 'systemctl').write_text('#!/bin/sh\necho %s\n' % backup_state)
        (bin_ / 'systemctl').chmod(0o755)
        self.env = dict(os.environ, PATH=str(bin_) + os.pathsep + os.environ['PATH'])
        self.calls = []

    def remote(self, args, data=None, timeout=400):
        assert args[:4] == ['python3', '-I', '-B', '-c']
        self.calls.append(json.loads(data)['action'])
        return subprocess.run([sys.executable, '-I', '-B', '-c', args[4]], input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=self.env, timeout=60)


@pytest.fixture
def world(tmp_path):
    tool = runpy.run_path(str(TOOL))
    g = tool['main'].__globals__
    host = Host(tmp_path)
    g['ROOT'] = str(host.root)
    g['LOCK'] = str(host.root / 'probes/application-deploy.lock')
    g['MANIFEST'] = {
        'deploy/hk/Caddyfile': (str(host.root / 'deploy/hk/Caddyfile'), 'caddy restart'),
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
    path, = state.glob('*.accept-template.json')
    return path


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
    # The same accept file cannot be applied twice (the backup directory exists).
    with pytest.raises(SystemExit):
        lines_of(tool['apply'], source, template(state), remote=host.remote, cwd=repo)

    code, rows = lines_of(tool['restore'], rows[-1]['backup'], remote=host.remote)
    assert code == 0 and rows[-1]['status'] == 'PASS'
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
