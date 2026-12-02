from pathlib import Path
import os
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from deploy.hk.daily_backup_image import read_selection


SOURCE = 'a' * 40
TAG = 'g2c-beta-operator:' + SOURCE
IMAGE = 'sha256:' + 'b' * 64
SCRIPT = Path(__file__).resolve().parents[1] / 'hk' / 'daily-backup.sh'


@pytest.mark.parametrize('selected,expected,config_issue,upload_exit,status,running', [
    (False, True, None, 0, 0, 'api worker'),
    (True, True, None, 0, 0, 'api worker'),
    (True, False, None, 0, 1, 'api worker'),
    (True, True, None, 37, 37, 'api worker'),
    (True, True, 'unavailable', 0, 38, 'api worker'),
    (True, True, 'always', 0, 1, 'api worker'),
    (True, True, 'other_image', 0, 1, 'api worker'),
    (False, True, None, 0, 0, 'api'),
    (False, True, None, 0, 0, 'worker'),
    (False, True, None, 0, 0, ''),
])
def test_backup_image_selection_scopes_changes_to_backup(
    tmp_path, selected, expected, config_issue, upload_exit, status, running,
):
    unit = tmp_path / 'daily-backup.sh'
    unit.write_text(SCRIPT.read_text().replace('/srv/g2c-beta', str(tmp_path)))
    (tmp_path / 'common.env').write_text('CJ_BETA_DB_TARGET=hk-local\n')
    if selected:
        (tmp_path / 'backup.image').write_text(f'{TAG} {IMAGE}\n')
    reader = tmp_path / 'python3'
    reader.write_text('''#!/bin/sh
if [ "$1" = "-c" ]; then exec "$BACKUP_TEST_PYTHON" "$@"; fi
if [ -f backup.image ]; then cat backup.image; fi
''')
    reader.chmod(0o700)
    docker = tmp_path / 'docker'
    docker.write_text('''#!/bin/sh
printf '%s|%s\n' "${CJ_BETA_OPERATOR_IMAGE-unset}" "$*" >> "$BACKUP_TEST_CALLS"
case "$*" in
    'image inspect '*) printf '%s\n' "$BACKUP_TEST_IMAGE" ;;
    *'ps -q --status running api')
        case " $BACKUP_TEST_RUNNING " in *' api '*) printf 'api\n' ;; esac ;;
    *'ps -q --status running worker')
        case " $BACKUP_TEST_RUNNING " in *' worker '*) printf 'worker\n' ;; esac ;;
    *'stop api worker') touch "$BACKUP_TEST_TAG_CHANGED" ;;
esac
case "$*" in
    *'run --pull '*) printf 'unknown flag: --pull\n' >&2; exit 125 ;;
    *'config --format json')
        if [ "$BACKUP_TEST_CONFIG_EXIT" != 0 ]; then exit "$BACKUP_TEST_CONFIG_EXIT"; fi
        printf '{"services":{"backup":{"image":"%s","pull_policy":"%s"}}}\n' "$BACKUP_TEST_CONFIG_IMAGE" "$BACKUP_TEST_PULL_POLICY"
        ;;
    *'run '* )
        if [ -f "$BACKUP_TEST_TAG_CHANGED" ] && [ "${CJ_BETA_OPERATOR_IMAGE-unset}" = "$BACKUP_TEST_MUTABLE_TAG" ]; then
            exit 42
        fi
        ;;
esac
case "$*" in
    *'--rm --no-deps backup') exit "$BACKUP_TEST_UPLOAD_EXIT" ;;
esac
''')
    docker.chmod(0o700)
    calls = tmp_path / 'calls'
    runtime_image = IMAGE if expected else 'sha256:' + 'c' * 64
    run = subprocess.run(['/bin/sh', str(unit)], text=True, capture_output=True, check=False, env={
        'PATH': str(tmp_path) + os.pathsep + os.defpath,
        'BACKUP_TEST_CALLS': str(calls),
        'BACKUP_TEST_IMAGE': f'{runtime_image} amd64 {SOURCE}',
        'BACKUP_TEST_PYTHON': sys.executable,
        'BACKUP_TEST_CONFIG_EXIT': '38' if config_issue == 'unavailable' else '0',
        'BACKUP_TEST_CONFIG_IMAGE': TAG if config_issue == 'other_image' else IMAGE,
        'BACKUP_TEST_PULL_POLICY': 'always' if config_issue == 'always' else 'never',
        'BACKUP_TEST_UPLOAD_EXIT': str(upload_exit),
        'BACKUP_TEST_RUNNING': running,
        'BACKUP_TEST_TAG_CHANGED': str(tmp_path / 'tag-changed'),
        'BACKUP_TEST_MUTABLE_TAG': TAG,
    })
    assert run.returncode == status, run.stderr
    invocations = [tuple(line.split('|', 1)) for line in calls.read_text().splitlines()]
    if not expected:
        (environment, command), = invocations
        assert environment == 'unset' and command.startswith('image inspect ')
        return
    overlay = '-f deploy/hk/compose.backup-image.yaml --profile operator'
    config = [row for row in invocations if row[1].endswith('config --format json')]
    if selected:
        (environment, command), = config
        assert environment == IMAGE and overlay in command
    else:
        assert not config
    if config_issue is not None:
        assert len(invocations) == 2
        if config_issue != 'unavailable':
            assert run.stderr.strip() == 'ALERT beta_backup_image_policy_invalid'
        return
    backup, = [row for row in invocations if row[1].endswith('--rm --no-deps backup')]
    assert backup[0] == (IMAGE if selected else 'unset')
    assert (overlay in backup[1]) is selected
    recovery = [row for row in invocations if row[1].endswith('--check-release')]
    if upload_exit:
        (environment, command), = recovery
        assert environment == IMAGE and overlay in command
    else:
        assert not recovery
    for row in invocations:
        if row != backup and row not in config + recovery:
            assert row[0] == 'unset' and overlay not in row[1]
    assert any(row[1].endswith('stop api worker') for row in invocations)
    restarts = [command.split('up -d --no-deps ', 1)[1]
                for _, command in invocations if 'up -d --no-deps ' in command]
    assert restarts == ([running] if running else [])


@pytest.mark.parametrize('uid,mode', [(10001, 0o600), (0, 0o620), (0, 0o602)])
def test_pin_rejects_non_root_owner_or_other_writers(tmp_path, monkeypatch, uid, mode):
    selector = tmp_path / 'backup.image'
    selector.write_text(f'{TAG} {IMAGE}\n')
    selector.chmod(mode)
    real_fstat = os.fstat

    def fstat(fd):
        return SimpleNamespace(st_uid=uid, st_mode=real_fstat(fd).st_mode)

    with monkeypatch.context() as env:
        env.setattr(os, 'fstat', fstat)
        with pytest.raises(ValueError, match='root-owned'):
            read_selection(selector)


def test_pin_checks_and_reads_the_same_opened_file(tmp_path, monkeypatch):
    selector = tmp_path / 'backup.image'
    selector.write_text(f'{TAG} {IMAGE}\n')
    selector.chmod(0o600)
    replacement = tmp_path / 'alternate'
    different_id = 'sha256:' + 'c' * 64
    replacement.write_text(f'{TAG} {different_id}\n')
    real_fstat = os.fstat

    def fstat(fd):
        checked = real_fstat(fd)
        replacement.replace(selector)
        return SimpleNamespace(st_uid=0, st_mode=checked.st_mode)

    with monkeypatch.context() as env:
        env.setattr(os, 'fstat', fstat)
        assert read_selection(selector) == (TAG, IMAGE)
    assert selector.read_text() == f'{TAG} {different_id}\n'


def test_pin_rejects_a_dangling_symlink_and_recognizes_absence(tmp_path):
    selector = tmp_path / 'backup.image'
    assert read_selection(selector) is None
    selector.symlink_to(tmp_path / 'absent')
    with pytest.raises(OSError):
        read_selection(selector)


@pytest.mark.parametrize('pin_state', ['untrusted', 'removed_before_open'])
def test_invalid_pin_fails_before_docker(tmp_path, pin_state):
    unit = tmp_path / 'daily-backup.sh'
    unit.write_text(SCRIPT.read_text().replace('/srv/g2c-beta', str(tmp_path)))
    helper = tmp_path / 'deploy/hk/daily_backup_image.py'
    helper.parent.mkdir(parents=True)
    shutil.copyfile(SCRIPT.with_name(helper.name), helper)
    selector = tmp_path / 'backup.image'
    selector.write_text(f'{TAG} {IMAGE}\n')
    selector.chmod(0o622)
    reader = tmp_path / 'python3'
    if pin_state == 'untrusted':
        reader.symlink_to(sys.executable)
    else:
        reader.write_text('#!/bin/sh\nexit 0\n')
        reader.chmod(0o700)
    docker = tmp_path / 'docker'
    docker.write_text('#!/bin/sh\nprintf docker-called\n')
    docker.chmod(0o700)
    run = subprocess.run(['/bin/sh', str(unit)], text=True, capture_output=True, check=False,
                         env={'PATH': str(tmp_path) + os.pathsep + os.defpath})
    assert run.returncode == 1
    assert run.stdout == ''
    assert run.stderr.strip() == 'ALERT beta_backup_image_selection_invalid'


ONLINE_DOCKER = """#!/bin/sh
printf '%s\\n' "$*" >> "$BACKUP_TEST_CALLS"
case "$*" in
    *'ps -q --status running api') printf 'api\\n' ;;
    *'ps -q --status running worker') printf 'worker\\n' ;;
    *'-e CJ_BACKUP_ONLINE=0 --rm --no-deps backup') exit "$BACKUP_TEST_OFFLINE_EXIT" ;;
    *'--rm --no-deps backup') exit "$BACKUP_TEST_ONLINE_EXIT" ;;
    *'--check-release') exit "$BACKUP_TEST_CHECK_EXIT" ;;
esac
"""


def run_online(tmp_path, online_exit, offline_exit=0, check_exit=0):
    unit = tmp_path / 'daily-backup.sh'
    unit.write_text(SCRIPT.read_text().replace('/srv/g2c-beta', str(tmp_path)))
    (tmp_path / 'common.env').write_text('CJ_BETA_DB_TARGET=hk-local\nCJ_BACKUP_ONLINE=1\n')
    docker = tmp_path / 'docker'
    docker.write_text(ONLINE_DOCKER)
    docker.chmod(0o700)
    calls = tmp_path / 'calls'
    run = subprocess.run(['/bin/sh', str(unit)], text=True, capture_output=True, check=False, env={
        'PATH': str(tmp_path) + os.pathsep + os.defpath, 'BACKUP_TEST_CALLS': str(calls),
        'BACKUP_TEST_ONLINE_EXIT': str(online_exit), 'BACKUP_TEST_OFFLINE_EXIT': str(offline_exit),
        'BACKUP_TEST_CHECK_EXIT': str(check_exit),
    })
    return run, calls.read_text().splitlines()


def test_online_success_neither_stops_nor_starts_the_application(tmp_path):
    """CJ_BACKUP_ONLINE=1 in common.env: one online run, no stop/up, no release check (#2196)."""
    run, commands = run_online(tmp_path, 0)
    assert run.returncode == 0, run.stderr
    assert [c for c in commands if 'backup' in c] == [c for c in commands if c.endswith('run --rm --no-deps backup')]
    assert len(commands) == 1 and run.stderr == ''


@pytest.mark.parametrize('offline_exit', [0, 37])
def test_online_timeout_falls_back_to_the_stopping_export(tmp_path, offline_exit):
    """Exit 75 (no quiet moment, nothing changed): alert, then stop, offline export with the switch off, start."""
    run, commands = run_online(tmp_path, 75, offline_exit)
    assert run.returncode == offline_exit, run.stderr
    assert 'ALERT beta_backup_online_timeout_fallback_offline' in run.stderr
    online = [i for i, c in enumerate(commands) if c.endswith('run --rm --no-deps backup') and '-e CJ_BACKUP_ONLINE=0' not in c]
    offline = [i for i, c in enumerate(commands) if c.endswith('run -e CJ_BACKUP_ONLINE=0 --rm --no-deps backup')]
    stop = [i for i, c in enumerate(commands) if c.endswith('stop api worker')]
    up = [i for i, c in enumerate(commands) if 'up -d --no-deps api worker' in c]
    assert len(online) == len(offline) == len(stop) == len(up) == 1
    assert online[0] < stop[0] < offline[0] < up[0]
    assert sum(c.endswith('--check-release') for c in commands) == (1 if offline_exit else 0)


@pytest.mark.parametrize('check_exit', [0, 5])
def test_online_failure_does_not_fall_back_and_checks_the_release(tmp_path, check_exit):
    """Any other failure: no stop, no offline export; the release is checked and the status kept."""
    run, commands = run_online(tmp_path, 37, check_exit=check_exit)
    assert run.returncode == 37, run.stderr
    assert not any(' stop ' in c or ' up ' in c or 'CJ_BACKUP_ONLINE=0' in c for c in commands)
    assert sum(c.endswith('--check-release') for c in commands) == 1
    assert ('ALERT beta_backup_online_release_unverified' in run.stderr) is bool(check_exit)
    assert 'fallback' not in run.stderr


@pytest.mark.parametrize('line', ['CJ_BACKUP_ONLINE=0', 'CJ_BACKUP_ONLINE=', 'CJ_BACKUP_ONLINE=1 ', '# CJ_BACKUP_ONLINE=1', ''])
def test_anything_but_the_exact_online_line_keeps_the_stopping_backup(tmp_path, line):
    unit = tmp_path / 'daily-backup.sh'
    unit.write_text(SCRIPT.read_text().replace('/srv/g2c-beta', str(tmp_path)))
    (tmp_path / 'common.env').write_text(f'CJ_BETA_DB_TARGET=hk-local\n{line}\n')
    docker = tmp_path / 'docker'
    docker.write_text('''#!/bin/sh
printf '%s\\n' "$*" >> "$BACKUP_TEST_CALLS"
case "$*" in *'ps -q --status running api') printf 'api\\n' ;; esac
''')
    docker.chmod(0o700)
    calls = tmp_path / 'calls'
    run = subprocess.run(['/bin/sh', str(unit)], text=True, capture_output=True, check=False,
                         env={'PATH': str(tmp_path) + os.pathsep + os.defpath, 'BACKUP_TEST_CALLS': str(calls)})
    assert run.returncode == 0, run.stderr
    assert any(command.endswith('stop api worker') for command in calls.read_text().splitlines())
