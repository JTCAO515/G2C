"""#3317 (S25, coordinator 12-16): s-worker-flag.sh writes CJ_LIO_INTAKE_DEDUPE (`1` only) to worker.env only, refuses
`set` while common.env or api.env holds the name (#2466), removes it with `unset`, refuses `set` on an image that does
not register it, and rollback-check counts it in worker.env, api.env and common.env. The host program is run against
a fake host (deploy/tests/worker_flag_fake_host.py). Nothing here reaches Hong Kong: ssh is never started."""
import hashlib
import os
from unittest.mock import patch

import pytest

from deploy.hk import configuration
from deploy.tests.test_release_tools_worker_flag_dialogue import host
from deploy.tests.test_release_tools_worker_flag_safety import run
from deploy.tests.worker_flag_fake_host import FakeHost
from cj_api import lio_flat_intake

NAME = 'CJ_LIO_INTAKE_DEDUPE'
SECRETS = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES['worker']['worker']))
COMMON = 'CJ_BETA_SUBJECTS_JSON=[]\n'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def test_registered_for_the_lio_roles_only_and_the_tool_writes_only_1():
    assert NAME == lio_flat_intake.DEDUPE_SWITCH
    assert NAME in configuration.LIO_SWITCHES and NAME not in configuration.COMMON_ENV_NAMES
    assert NAME not in configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER
    c = host()
    assert c['DEDUPE'] == NAME and c['ON'][NAME] == '1'
    assert NAME in c['KEYS'] and NAME in c['NEWER'] and NAME in c['WORKER_ONLY'] and NAME not in c['LABOFF']
    with patch.dict(os.environ, {NAME: c['ON'][NAME]}, clear=True):
        assert lio_flat_intake.dedupe_enabled() is True
    with patch.dict(os.environ, {}, clear=True):
        assert lio_flat_intake.dedupe_enabled() is False


def test_script_arguments(tmp_path):
    code, reached = run('set', NAME + '=1', tmp_path=tmp_path)
    assert code == 0 and reached is not None and ('set ' + NAME + '=1') in reached
    for bad in ('on', '0', 'true', '11', '1 ', ''):
        code, reached = run('set', NAME + '=' + bad, tmp_path=tmp_path)
        assert code == 1 and reached is None, bad
    for expect in ('unchecked', 'a' * 64):
        code, reached = run('unset', NAME, expect, tmp_path=tmp_path)
        assert code == 0 and reached is not None


def test_set_then_unset_on_a_fake_host_gives_back_the_same_bytes(tmp_path):
    c = host()
    fake = FakeHost(tmp_path, worker=SECRETS + 'CJ_LIO_SAFETY_FIRST=1\n', common=COMMON)
    before = fake.read('worker.env')
    code, report, err = fake.run('set', NAME + '=1', constants=c)
    assert code == 0 and report['ok'] is True, (err, report)
    assert report['before'] == sha(before) and report['seen'][NAME] == '1' and report['seen_before'][NAME] is None
    assert fake.read('worker.env') == before + NAME.encode() + b'=1\n' and fake.recreates() == 1
    # running it again changes nothing and recreates nothing
    code, report, err = fake.run('set', NAME + '=1', constants=c)
    assert code == 0 and report['changed'] is False and fake.recreates() == 1
    # show reports it registered and present; rollback-check refuses while it is there
    code, report, err = fake.run('show', constants=c)
    assert code == 0 and report['registered']['intake_dedupe'] is True and report['present'][NAME] == 1
    assert report['rollback_ready'] is False
    code, report, err = fake.run('rollback-check', constants=c)
    assert code != 0 and report['present']['worker.env'][NAME] == 1 and NAME in err and '1c9a8e1c' in err
    # unset with the "before" sha gives back the original bytes
    code, report, err = fake.run('unset', NAME, sha(before), constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][NAME] is None, (err, report)
    assert fake.read('worker.env') == before and fake.recreates() == 2


@pytest.mark.parametrize('where', ['api.env', 'common.env'])
def test_set_refuses_while_another_file_holds_the_name(tmp_path, where):
    c = host()
    files = dict(worker=SECRETS, api='', common=COMMON)
    files[where.split('.')[0]] += NAME + '=1\n'
    fake = FakeHost(tmp_path, **files)
    before = fake.read('worker.env')
    code, report, err = fake.run('set', NAME + '=1', constants=c)
    assert code != 0 and fake.read('worker.env') == before and fake.recreates() == 0
    assert ('api.env' in err) if where == 'api.env' else ('common.env' in err)
    code, report, err = fake.run('rollback-check', constants=c)
    assert code != 0 and report['present'][where][NAME] == 1


def test_set_refuses_on_an_image_that_does_not_register_it(tmp_path):
    c = host()
    fake = FakeHost(tmp_path, worker=SECRETS, common=COMMON, known=[k for k in c['SHOWN'] if k != NAME])
    before = fake.read('worker.env')
    code, report, err = fake.run('set', NAME + '=1', constants=c)
    assert code != 0 and 'does not register' in err and fake.read('worker.env') == before and fake.recreates() == 0
    code, report, err = fake.run('show', constants=c)
    assert code == 0 and report['registered']['intake_dedupe'] is False
