"""#2527/#2529: CJ_LIO_SAFETY_LINES is registered for the worker only, off unless set, and only `1` can be written.

The loader accepts it from worker.env (and api.env, as every LIO_SWITCHES name) and refuses it from the container
environment (common.env, #2466); the reader refuses any value but 0/1; s-worker-flag.sh writes only `=1`, removes it
with `unset`, and counts it in rollback-check. Nothing here reaches Hong Kong: ssh is never started."""
import ast
import os
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from deploy.hk import configuration
from cj_message.lio_safety import safety_lines_enabled

NAME = 'CJ_LIO_SAFETY_LINES'
ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy/release-tools/s-worker-flag.sh'


def test_registered_as_lio_switch_and_never_in_common_env():
    assert NAME in configuration.LIO_SWITCHES
    assert NAME not in configuration.COMMON_ENV_NAMES
    assert NAME not in configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER


def worker_env(tmp_path, extra=''):
    base = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES['worker']['worker']))
    path = tmp_path / 'worker.env'
    path.write_text(base + extra)
    path.chmod(0o600)


def test_worker_loader_reads_it_from_worker_env_and_absent_stays_off(tmp_path):
    worker_env(tmp_path, NAME + '=1\n')
    with patch.dict(os.environ, {}, clear=True):
        configuration.load_secret_environment('worker', root=tmp_path)
        assert os.environ[NAME] == '1' and safety_lines_enabled() is True
    worker_env(tmp_path)
    with patch.dict(os.environ, {}, clear=True):
        configuration.load_secret_environment('worker', root=tmp_path)
        assert NAME not in os.environ and safety_lines_enabled() is False
    with patch.dict(os.environ, {NAME: '1'}, clear=True), \
            pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
        configuration.load_secret_environment('worker', root=tmp_path)


@pytest.mark.parametrize('value', ['on', 'true', 'yes', '2', ' 1', 'off', ''])
def test_reader_refuses_any_value_but_0_or_1(value):
    with patch.dict(os.environ, {NAME: value}, clear=True), pytest.raises(ValueError):
        safety_lines_enabled()


def run(*args, tmp_path):
    """Run the script with a fake `timeout` and a failing `ssh` first on PATH: an accepted argument list reaches the
    fake `timeout` (and stops there, recorded), a refused one never does."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / 'reached'
    fake = bin_dir / 'timeout'
    fake.write_text('#!/bin/sh\necho "$@" > "%s"\ncat > /dev/null\nexit 0\n' % log)
    fake.chmod(0o755)
    # Second line of defence: should the script ever call ssh without going through `timeout`, it fails here instead
    # of reaching Hong Kong.
    ssh = bin_dir / 'ssh'
    ssh.write_text('#!/bin/sh\necho "fake ssh must never run" >&2\nexit 97\n')
    ssh.chmod(0o755)
    result = subprocess.run(['bash', str(SCRIPT), *args], env=dict(os.environ, PATH=str(bin_dir) + ':' + os.environ['PATH']),
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    reached = log.read_text() if log.exists() else None
    if log.exists():
        log.unlink()
    return result.returncode, reached


def test_script_set_accepts_only_1_and_unset_needs_a_sha_or_unchecked(tmp_path):
    code, reached = run('set', NAME + '=1', tmp_path=tmp_path)
    assert code == 0 and reached is not None and ('set ' + NAME + '=1') in reached
    for bad in ('on', '0', 'true', '11', '1 ', ''):
        code, reached = run('set', NAME + '=' + bad, tmp_path=tmp_path)
        assert code == 1 and reached is None, bad
    code, reached = run('set', NAME + '=1', '--unset', 'CJ_LIO_TRIP_AUTOSAVE', tmp_path=tmp_path)
    assert code == 1 and reached is None
    for expect in ('unchecked', 'a' * 64):
        code, reached = run('unset', NAME, expect, tmp_path=tmp_path)
        assert code == 0 and reached is not None
    for expect in ('', 'A' * 64, 'a' * 63, 'checked'):
        code, reached = run('unset', NAME, expect, tmp_path=tmp_path)
        assert code == 1 and reached is None, expect


def host_constants():
    """The Hong Kong program's constants (everything before its first statement that reads argv), run without the host."""
    text = SCRIPT.read_text()
    program = text.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    head = program.split('\nmode=sys.argv[1]', 1)[0]
    tree = ast.parse(head)
    names = {}
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.Assign)], type_ignores=[]), 'host', 'exec'),
         {'Path': Path}, names)
    return names


def test_host_program_writes_only_1_and_rollback_check_counts_it():
    c = host_constants()
    assert c['SAFETY'] == NAME and c['ON'][NAME] == '1'
    assert NAME in c['KEYS'] and NAME in c['NEWER'] and NAME not in c['LABOFF']
    text = SCRIPT.read_text()
    # rollback-check also counts it in common.env, and `set` refuses while api.env holds it.
    assert NAME in c['WORKER_ONLY']
    assert "'common.env':{k:count(common,k) for k in WORKER_ONLY}" in text


def test_set_refuses_while_api_env_holds_it_on_a_fake_host(tmp_path):
    from deploy.tests.test_release_tools_worker_flag_dialogue import host
    from deploy.tests.worker_flag_fake_host import FakeHost
    secrets = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES['worker']['worker']))
    fake = FakeHost(tmp_path, worker=secrets, api=NAME + '=1\n', common='CJ_BETA_SUBJECTS_JSON=[]\n')
    before = fake.read('worker.env')
    code, report, err = fake.run('set', NAME + '=1', constants=host())
    assert code != 0 and 'is in api.env' in err and fake.read('worker.env') == before and fake.recreates() == 0
