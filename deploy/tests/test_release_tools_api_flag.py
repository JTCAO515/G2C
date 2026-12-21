"""s-api-flag.sh writes the three Me switches (`on` only) to api.env only. It refuses changes while
common.env, worker.env or switches.env holds a managed name, or on an image that does not register it;
`unset` gives back the same bytes;
and every other api.env line stays byte for byte. The bash wrapper's argument checks run with a fake `timeout` and a
failing `ssh`. The host program runs against a fake /srv/g2c-beta: `docker exec` answers the read-back from the fake
api.env, `docker compose up` records a recreate, and `systemctl` says the backup is inactive. Nothing here reaches
Hong Kong."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from unittest.mock import patch

import pytest

from deploy.hk import configuration
from cj_api import me_profile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy/release-tools/s-api-flag.sh'
NAME = 'CJ_ME_PROFILE'
MEMORY = 'CJ_ME_MEMORY_UPDATES'
AVATAR = 'CJ_ME_AVATAR'
ME_KEYS = (NAME, MEMORY, AVATAR)
IMAGE, IMAGE_ID = 'g2c-beta:fake', 'sha256:' + 'f' * 64
API = 'CJ_FIXTURE_API_SECRET=fixture-only\nCJ_LIO_ANSWER_RICH=on\n'
COMMON = 'CJ_BETA_SUBJECTS_JSON=[]\n'

FAKE_DOCKER = r'''import json,os,sys
from datetime import datetime,timezone
from pathlib import Path
state=Path(os.environ['FAKE_STATE']);root=Path(os.environ['FAKE_ROOT'])
args=sys.argv[1:]
def env_names(path):
    return [l.split('=',1)[0] for l in path.read_text().split('\n') if l.strip() and not l.lstrip().startswith('#')]
if args[:1]==['exec']:
    assert args[1]=='g2c-beta-api-1',args
    values={}
    for line in (root/'api.env').read_bytes().split(b'\n'):
        k,_,v=line.partition(b'=')
        values.setdefault(k.decode(),v.decode())
    keys=json.loads(os.environ['FAKE_KEYS'])
    if os.environ['FAKE_BAD_READBACK'] and (state/'recreates').exists() and (state/'recreates').read_text()=='up\n':
        values.pop(os.environ['FAKE_BAD_READBACK'],None)
    print(json.dumps(dict(known=json.loads(os.environ['FAKE_KNOWN']),seen={k:values.get(k) for k in keys},
                          hot=json.loads(os.environ['FAKE_HOT']))));sys.exit(0)
if args[:1]==['compose']:
    assert args[-5:]==['up','-d','--no-deps','--force-recreate','api'],args
    (state/'started').write_text(datetime.now(timezone.utc).isoformat().replace('+00:00','Z'))
    with open(str(state/'recreates'),'a') as f:f.write('up\n')
    sys.exit(0)
if args[:2]==['image','inspect']:
    print(os.environ['FAKE_IMAGE_ID']);sys.exit(0)
if args[:1]==['inspect']:
    started=(state/'started').read_text()
    print(json.dumps([dict(Config=dict(Image=os.environ['FAKE_IMAGE'],Env=[n+'=x' for n in env_names(root/'common.env')]+['PATH=x']),
                           Image=os.environ['FAKE_IMAGE_ID'],RestartCount=0,
                           State=dict(Running=True,Restarting=False,StartedAt=started,Health=dict(Status='healthy')))]))
    sys.exit(0)
sys.exit('fake docker: unexpected '+' '.join(args))
'''


def program():
    return SCRIPT.read_text().split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]


@pytest.mark.parametrize("entry", ["api", "verify"])
def test_optimized_python_refuses_before_reading_arguments_or_state(entry, tmp_path):
    code = program() if entry == "api" else (SCRIPT.parent / "s54-release-verify.py").read_text()
    result = subprocess.run([sys.executable, "-I", "-B", "-O", "-"], input=code, cwd=tmp_path,
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert result.stderr.strip() == "release checks require Python assertions"
    assert not result.stdout and not list(tmp_path.iterdir())


def constants():
    head = program().split('\nmode=sys.argv[1]', 1)[0]
    tree = ast.parse(head)
    names = {'Path': Path}
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.Assign)], type_ignores=[]), 'host', 'exec'),
         names)
    return names


def sha(b):
    return hashlib.sha256(b).hexdigest()


class FakeHost:
    def __init__(self, tmp_path, *, api=API, worker='', common=COMMON, known=ME_KEYS, hot=(), bad_readback=''):
        self.root = tmp_path / 'srv'
        (self.root / 'probes').mkdir(parents=True)
        self.state = tmp_path / 'state'
        self.state.mkdir()
        (self.state / 'started').write_text('2026-01-01T00:00:00Z')
        self.bin = tmp_path / 'fakebin'
        self.bin.mkdir()
        (self.bin / 'fake_docker.py').write_text(FAKE_DOCKER)
        docker = self.bin / 'docker'
        docker.write_text('#!/bin/sh\nexec %s %s "$@"\n' % (shlex.quote(sys.executable), shlex.quote(str(self.bin / 'fake_docker.py'))))
        docker.chmod(0o755)
        systemctl = self.bin / 'systemctl'
        systemctl.write_text('#!/bin/sh\necho inactive\n')
        systemctl.chmod(0o755)
        for name, content in (('api.env', api), ('worker.env', worker), ('common.env', common),
                              ('compose.env', 'CJ_BETA_IMAGE=' + IMAGE + '\n')):
            self.write(name, content)
        st = (self.root / 'api.env').stat()
        text = program()
        for old, new in ((f"R=Path('/srv/g2c-beta')", 'R=Path(%r)' % str(self.root)),
                         ('OWNER=(10001,10001)', 'OWNER=(%d,%d)' % (st.st_uid, st.st_gid)),
                         ('time.sleep(20)', 'time.sleep(0)')):
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        self.program = text
        self.known = list(known)
        self.hot = list(hot)
        self.bad_readback = bad_readback

    def write(self, name, content):
        path = self.root / name
        path.write_bytes(content.encode())
        path.chmod(0o600)

    def read(self, name):
        return (self.root / name).read_bytes()

    def recreates(self):
        path = self.state / 'recreates'
        return len(path.read_text().split()) if path.exists() else 0

    def run(self, *args):
        env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'], FAKE_ROOT=str(self.root),
                   FAKE_STATE=str(self.state), FAKE_KEYS=json.dumps(list(constants()['KEYS'])),
                   FAKE_KNOWN=json.dumps(self.known), FAKE_IMAGE=IMAGE, FAKE_IMAGE_ID=IMAGE_ID,
                   FAKE_HOT=json.dumps(self.hot), FAKE_BAD_READBACK=self.bad_readback)
        result = subprocess.run([sys.executable, '-', *args], input=self.program, env=env, cwd=str(self.root),
                                capture_output=True, text=True, timeout=120)
        lines = result.stdout.strip().splitlines()
        try:
            report = json.loads(lines[-1]) if lines else None
        except ValueError:
            report = None
        return result.returncode, report, result.stderr


def wrapper(*args, tmp_path):
    """The bash wrapper with a fake `timeout` (records what reaches it) and an `ssh` that must never run."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / 'reached'
    fake = bin_dir / 'timeout'
    fake.write_text('#!/bin/sh\necho "$@" > "%s"\ncat > /dev/null\nexit 0\n' % log)
    fake.chmod(0o755)
    ssh = bin_dir / 'ssh'
    ssh.write_text('#!/bin/sh\necho "fake ssh must never run" >&2\nexit 97\n')
    ssh.chmod(0o755)
    result = subprocess.run(['bash', str(SCRIPT), *args], env=dict(os.environ, PATH=str(bin_dir) + ':' + os.environ['PATH']),
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    reached = log.read_text() if log.exists() else None
    if log.exists():
        log.unlink()
    return result.returncode, reached


def test_supported_keys_are_me_api_switches_and_set_writes_only_on():
    assert NAME == me_profile.SWITCH and 'on' in me_profile.MODES
    assert NAME in configuration.LIO_SWITCHES and NAME not in configuration.COMMON_ENV_NAMES
    c = constants()
    assert c['PROFILE'] == NAME and c['KEYS'] == ME_KEYS and c['ON'] == dict.fromkeys(ME_KEYS, 'on')
    assert c['AVATAR'] == me_profile.AVATAR_SWITCH and AVATAR in configuration.LIO_SWITCHES
    assert MEMORY not in configuration.LIO_SWITCHES | configuration.COMMON_ENV_NAMES
    assert me_profile.MIN_AGE_KEY not in SCRIPT.read_text().split("<<'PY'\n", 1)[1]
    with patch.dict(os.environ, {NAME: c['ON'][NAME]}, clear=True):
        assert me_profile.profile_enabled() is True
    with patch.dict(os.environ, {}, clear=True):
        assert me_profile.profile_enabled() is False


@pytest.mark.parametrize('key', ME_KEYS)
def test_wrapper_arguments(tmp_path, key):
    code, reached = wrapper('set', key + '=on', tmp_path=tmp_path)
    assert code == 0 and reached is not None and ('set ' + key + '=on') in reached
    for bad in ('1', 'off', 'true', 'on ', '', 'on$(false)'):
        code, reached = wrapper('set', key + '=' + bad, tmp_path=tmp_path)
        assert code == 1 and reached is None, bad
    for args in (('set', 'CJ_ME_PROFILE_MIN_AGE=18'), ('set', 'CJ_LIO_ANSWER_RICH=on'),
                 ('unset', 'CJ_LIO_ANSWER_RICH', 'unchecked'), ('unset', key), ('unset', key, 'abc'),
                 ('set', key + '=on', '--unset', 'CJ_LIO_TRIP_AUTOSAVE'), ('show', 'x'), ('lab-off',)):
        code, reached = wrapper(*args, tmp_path=tmp_path)
        assert code == 1 and reached is None, args
    for expect in ('unchecked', 'a' * 64):
        code, reached = wrapper('unset', key, expect, tmp_path=tmp_path)
        assert code == 0 and reached is not None
    code, reached = wrapper('show', tmp_path=tmp_path)
    assert code == 0 and reached is not None


@pytest.mark.parametrize('key', ME_KEYS)
def test_set_then_unset_on_a_fake_host_gives_back_the_same_bytes(tmp_path, key):
    fake = FakeHost(tmp_path)
    before = fake.read('api.env')
    code, report, err = fake.run('show')
    assert code == 0 and report['present'] == dict.fromkeys(ME_KEYS, 0)
    assert report['registered'] == {'profile': True, 'memory_updates': True, 'avatar': True}
    assert report['in_common'] == report['in_worker'] == report['in_hot'] == dict.fromkeys(ME_KEYS, False)
    off = dict.fromkeys(ME_KEYS)
    code, report, err = fake.run('set', key + '=on')
    assert code == 0 and report['ok'] is True, (err, report)
    assert report['before'] == sha(before) and report['seen'] == {**off, key: 'on'} and report['seen_before'] == off
    assert fake.read('api.env') == before + key.encode() + b'=on\n' and fake.recreates() == 1
    # the secret's value never leaves the host
    assert 'fixture-only' not in json.dumps(report) and 'fixture-only' not in err
    # running it again changes nothing and recreates nothing
    code, report, err = fake.run('set', key + '=on')
    assert code == 0 and report['changed'] is False and fake.recreates() == 1
    # unset with a wrong sha writes nothing
    code, report, err = fake.run('unset', key, 'b' * 64)
    assert code != 0 and fake.read('api.env') == before + key.encode() + b'=on\n' and fake.recreates() == 1
    # unset with the "before" sha gives back the original bytes
    code, report, err = fake.run('unset', key, sha(before))
    assert code == 0 and report['ok'] is True and report['seen'] == off, (err, report)
    assert fake.read('api.env') == before and fake.recreates() == 2
    assert not list((fake.root).glob('.api.env*'))


@pytest.mark.parametrize('where', ['common.env', 'worker.env'])
@pytest.mark.parametrize('key', ME_KEYS)
def test_set_refuses_while_another_file_holds_the_name(tmp_path, where, key):
    files = dict(common=COMMON, worker='')
    files[where.split('.')[0]] += key + '=on\n'
    fake = FakeHost(tmp_path, **files)
    before = fake.read('api.env')
    code, report, err = fake.run('set', key + '=on')
    assert code != 0 and where in err and fake.read('api.env') == before and fake.recreates() == 0


@pytest.mark.parametrize(('key', 'label'), ((NAME, 'profile'), (MEMORY, 'memory_updates'), (AVATAR, 'avatar')))
def test_set_refuses_on_an_image_that_does_not_register_it(tmp_path, key, label):
    fake = FakeHost(tmp_path, known=set(ME_KEYS) - {key})
    before = fake.read('api.env')
    code, report, err = fake.run('set', key + '=on')
    assert code != 0 and 'does not register' in err and fake.read('api.env') == before and fake.recreates() == 0
    code, report, err = fake.run('show')
    assert code == 0 and report['registered'] == {
        **dict.fromkeys(('profile', 'memory_updates', 'avatar'), True), label: False}


def test_host_program_refuses_other_keys_and_values(tmp_path):
    fake = FakeHost(tmp_path)
    before = fake.read('api.env')
    for args in (('set', NAME + '=1'), ('set', 'CJ_ME_PROFILE_MIN_AGE=18'), ('set', 'CJ_LIO_ANSWER_RICH=on'),
                 ('unset', 'CJ_LIO_ANSWER_RICH', 'unchecked'), ('set', NAME + '=on', 'extra')):
        code, report, err = fake.run(*args)
        assert code != 0 and 'bad argument' in err, args
    assert fake.read('api.env') == before and fake.recreates() == 0


@pytest.mark.parametrize('key', ME_KEYS)
def test_refuses_hot_copy_even_if_cold_unset_would_be_a_noop(tmp_path, key):
    fake = FakeHost(tmp_path, hot=(key,))
    before = fake.read('api.env')
    code, report, _ = fake.run('show')
    assert code == 0 and report['in_hot'] == {k: k == key for k in ME_KEYS}
    for args in (('set', key + '=on'), ('unset', key, sha(before))):
        code, _, err = fake.run(*args)
        assert code != 0 and 'switches.env' in err
        assert fake.read('api.env') == before and fake.recreates() == 0


def test_reverse_order_rollback_preserves_sibling_and_original_bytes(tmp_path):
    fake = FakeHost(tmp_path, api=API.rstrip('\n') + '\n' + NAME + '=on')
    original = fake.read('api.env')
    code, first, err = fake.run('set', MEMORY + '=on')
    assert code == 0 and first['seen'] == {NAME: 'on', MEMORY: 'on', AVATAR: None}, err
    after_first = fake.read('api.env')
    code, second, err = fake.run('set', AVATAR + '=on')
    assert code == 0 and second['seen'] == dict.fromkeys(ME_KEYS, 'on'), err
    full = fake.read('api.env')
    code, _, err = fake.run('unset', MEMORY, first['before'])
    assert code != 0 and 'expected file' in err and fake.read('api.env') == full and fake.recreates() == 2
    for key, receipt, expected in ((AVATAR, second, after_first), (MEMORY, first, original)):
        code, report, err = fake.run('unset', key, receipt['before'])
        assert code == 0 and report['ok'] and fake.read('api.env') == expected, (report, err)
    assert fake.recreates() == 4


@pytest.mark.parametrize('key', (MEMORY, AVATAR))
def test_failed_recreate_readback_restores_original_bytes_and_settings(tmp_path, key):
    fake = FakeHost(tmp_path, api=API + NAME + '=on\n', bad_readback=key)
    before = fake.read('api.env')
    code, report, err = fake.run('set', key + '=on')
    assert code != 0 and report['ok'] is False and report['restore'] == 'ok', (report, err)
    assert report['seen_after_restore'] == {NAME: 'on', MEMORY: None, AVATAR: None}
    assert fake.read('api.env') == before and sha(before) == report['before'] and fake.recreates() == 2
    assert not list(fake.root.glob('.api.env*'))


@pytest.mark.parametrize('memory_known', (False, True))
def test_probe_checks_memory_in_the_image_loader_and_masks_values(tmp_path, capsys, memory_known):
    from deploy.hk import hot_switches

    prog = ast.parse(program())
    assignment = next(node for node in prog.body if isinstance(node, ast.Assign)
                      and ast.unparse(node.targets[0]) == 'PROBE')
    code = eval(compile(ast.Expression(assignment.value), 'probe', 'eval'), constants())
    path = tmp_path / 'api.env'
    path.write_text(''.join(k + '=fixture-only\n' for k in sorted(configuration.SECRET_FILES['api']['api']))
                    + NAME + '=private\n')
    path.chmod(0o600)
    load_environment = configuration.load_secret_environment

    def load(role, *, root=tmp_path):
        if root != tmp_path and not memory_known:
            raise ValueError('explicit_secret_environment_fields_required')
        load_environment(role, root=root)

    with (patch.dict(os.environ, {}, clear=True),
          patch.object(configuration, 'load_secret_environment', side_effect=load),
          patch.object(hot_switches, 'read', return_value={AVATAR: 'on', 'CJ_LIO_CARDS': 'on'})):
        exec(code, {})
    got = json.loads(capsys.readouterr().out)
    assert set(got['known']) == ({NAME, AVATAR, MEMORY} if memory_known else {NAME, AVATAR})
    assert got['seen'] == {NAME: 'unexpected', MEMORY: None, AVATAR: None}
    assert got['hot'] == [AVATAR]
