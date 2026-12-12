"""s-signin-flag.py (formal sign-in switches on Hong Kong; C9 review of signin-hk-runbook-open.md, 12-08).

Only the pure parts run here: argument checks, the values `set` may write, the line edit, the open/close order, the
masking of read-backs, and that the names and programs it ships agree with the code they run against. Nothing here
reaches Hong Kong: ssh is never started (the local entry point is run with a fake `timeout` and a failing `ssh`)."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from deploy.hk import configuration, formal_signin, signin_admin

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy/release-tools/s-signin-flag.py'
spec = importlib.util.spec_from_file_location('s_signin_flag', SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

GOOGLE = '492785181830-u58gffmuk5jd841hhmkk5ppjii05ftug.apps.googleusercontent.com'
D1, D2 = 'a' * 64, 'b' * 64
# #2408 (#2560): the four Apple revocation names, registered with the loader; all four or none, read only with `apple`.
APPLE_REVOCATION = set(formal_signin.REVOCATION_ENV)


def test_host_part_is_python_36_syntax():
    ast.parse(SCRIPT.read_text(), feature_version=(3, 6))


def test_names_agree_with_the_registration():
    registered = set(configuration.FORMAL_SIGNIN_WORKER) | set(configuration.SIGNIN_ADMIN_WORKER)
    assert set(tool.ALL) - set(tool.TEST_ONLY) == registered >= APPLE_REVOCATION
    assert (tool.ADMIN, tool.ADMIN_URI) == (signin_admin.ENABLED_ENV, signin_admin.DATABASE_ENV)
    assert {tool.ADMIN, tool.ADMIN_URI} == set(configuration.SIGNIN_ADMIN_WORKER)
    assert tool.REGISTRATION['worker'] == ('FORMAL_SIGNIN_WORKER', 'SIGNIN_ADMIN_WORKER')
    assert {tool.TEAM_ID, tool.KEY_ID} <= set(tool.WRITABLE['worker']) and {tool.TEAM_ID, tool.KEY_ID} <= set(tool.SHOWN)
    assert APPLE_REVOCATION - {tool.TEAM_ID, tool.KEY_ID} <= set(tool.SECRETS) - set(tool.WRITABLE['worker'])
    assert set(tool.WRITABLE['api']) == set(configuration.FORMAL_SIGNIN_API)
    assert tool.ORDER == formal_signin.ORDER and tool.CODE_METHODS == formal_signin.CODE_METHODS
    assert (tool.METHODS, tool.ADMISSION, tool.ALLOWLIST, tool.MAILER) == (
        formal_signin.METHODS_ENV, formal_signin.ADMISSION_ENV, formal_signin.ALLOWLIST_ENV, formal_signin.MAILER_ENV)
    assert (tool.APPLE, tool.GOOGLE) == (formal_signin.AUDIENCE_ENV['apple'], formal_signin.AUDIENCE_ENV['google'])
    assert set(tool.TEST_ONLY) == {formal_signin.TEST_JWKS_ENV, formal_signin.TEST_MAILER_ENV}
    assert set(tool.SECRETS) - APPLE_REVOCATION == {formal_signin.DATABASE_ENV, formal_signin.IDENTITY_KEY_ENV, formal_signin.CODE_KEY_ENV,
                                 *formal_signin.DIRECTMAIL_ENV}
    assert not set(tool.ALL) & set(configuration.COMMON_ENV_NAMES)


def test_shipped_programs_compile_and_use_existing_names():
    compile(tool.probe_program('worker'), 'probe', 'exec')
    compile(tool.probe_program('api'), 'probe', 'exec')
    compile(tool.CHECK, 'check', 'exec')
    for name in ('METHODS_ENV', 'MAILER_ENV', 'CODE_METHODS', 'enabled_methods', 'load_worker'):
        assert hasattr(formal_signin, name)
    for name in ('Runtime', 'load_secret_environment', 'FORMAL_SIGNIN_WORKER', 'FORMAL_SIGNIN_API', 'SIGNIN_ADMIN_WORKER'):
        assert hasattr(configuration, name)
    assert hasattr(signin_admin, 'load_admin') and signin_admin.SOCKET.name == 'admin.sock'


@pytest.mark.parametrize('value', ['email', 'email,password', 'apple,email,password', 'apple,google,email,password', 'google'])
def test_methods_valid_in_fixed_order(value):
    assert tool.valid(tool.METHODS, value)
    assert formal_signin.enabled_methods({tool.METHODS: value}) == tuple(value.split(','))


@pytest.mark.parametrize('value', ['', 'email,', 'password,email', 'email,email', 'Email', 'email, password', 'sms', 'all'])
def test_methods_refused(value):
    assert not tool.valid(tool.METHODS, value)


def test_other_values():
    assert [tool.valid(tool.ADMISSION, v) for v in ('closed', 'allowlist', 'open', 'Open', '')] == [True] * 3 + [False] * 2
    assert tool.valid(tool.MAILER, 'directmail') and not tool.valid(tool.MAILER, 'log') and not tool.valid(tool.MAILER, '')
    assert tool.valid(tool.APPLE, 'space.go2china.app') and not tool.valid(tool.APPLE, 'go2china') and not tool.valid(tool.APPLE, 'Space.Go2China.App')
    assert tool.valid(tool.GOOGLE, GOOGLE) and not tool.valid(tool.GOOGLE, GOOGLE.upper()) and not tool.valid(tool.GOOGLE, 'x.apps.googleusercontent.com')
    assert tool.valid(tool.ALLOWLIST, json.dumps([D1, D2], separators=(',', ':')))
    for bad in (json.dumps([D2, D1], separators=(',', ':')), json.dumps([D1, D2]), '[]', '["%s","%s"]' % (D1, D1),
                '["%s"]' % ('A' * 64), '[' + ','.join('"%064x"' % i for i in range(51)) + ']', 'not json'):
        assert not tool.valid(tool.ALLOWLIST, bad)
    assert not tool.valid('CJ_DIRECTMAIL_ACCESS_KEY_ID', 'anything')
    for key in (tool.TEAM_ID, tool.KEY_ID):
        assert tool.valid(key, 'A1B2C3D4E5') and tool.valid(key, '0123456789')
        assert not any(tool.valid(key, v) for v in ('a1b2c3d4e5', 'A1B2C3D4E', 'A1B2C3D4E5F', 'A1B2C3D4E-', ''))
    for key in APPLE_REVOCATION - {tool.TEAM_ID, tool.KEY_ID}:
        assert not tool.valid(key, 'QUJD') and key not in tool.SHOWN


def test_web_audiences_are_single_explicit_worker_only_values():
    for key, provider, value in ((tool.APPLE_WEB, 'apple', 'space.go2china.web'), (tool.GOOGLE_WEB, 'google', GOOGLE)):
        assert key == formal_signin.WEB_AUDIENCE_ENV[provider]
        assert key in configuration.FORMAL_SIGNIN_WORKER and key not in configuration.FORMAL_SIGNIN_API
        assert tool.parse(['set','worker',key+'='+value])['value'] == value
        assert key in tool.ALL and key in tool.REMOVABLE['worker']
        with pytest.raises(ValueError):
            tool.parse(['set','api',key+'='+value])
        for bad in ('', '*', ' '+value, value+','+value):
            assert not tool.valid(key,bad)


def test_parse():
    assert tool.parse(['set', 'worker', tool.METHODS + '=email'])['value'] == 'email'
    assert tool.parse(['set', 'api', tool.METHODS + '=email,password'])['role'] == 'api'
    assert tool.parse(['set', 'worker', tool.ALLOWLIST, '--from', 'allowlist-20261208T101500Z.json'])['source']
    assert tool.parse(['unset', 'worker', 'CJ_DIRECTMAIL_ACCESS_KEY_SECRET', 'unchecked'])['key'] == 'CJ_DIRECTMAIL_ACCESS_KEY_SECRET'
    assert tool.parse(['check', '--assume', 'email'])['assume'] == 'email'
    assert tool.parse(['set', 'worker', tool.TEAM_ID + '=A1B2C3D4E5'])['key'] == tool.TEAM_ID
    assert tool.parse(['unset', 'worker', 'CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64', 'unchecked'])['stopped'] is False
    assert tool.parse(['unset', 'api', tool.METHODS, 'unchecked', '--stopped'])['stopped'] is True
    assert tool.parse(['unset', 'worker', tool.METHODS, D1, '--stopped'])['expect'] == D1
    for bad in ([], ['set', 'api', tool.ADMISSION + '=open'], ['set', 'worker', tool.ALLOWLIST + '=[]'],
                ['set', 'worker', tool.ALLOWLIST, '--from', '../worker.env'], ['set', 'worker', 'CJ_SIGNIN_WORKER_URI=x'],
                ['set', 'worker', 'CJ_FORMAL_SIGNIN_TEST_MAILER=log'], ['unset', 'api', tool.MAILER, 'unchecked'],
                ['unset', 'worker', tool.METHODS, 'abc'], ['check', '--assume', 'password,email'], ['show', 'x'],
                ['set', 'worker', tool.METHODS + '=email;reboot'], ['set', 'worker', tool.METHODS + '=email password'],
                # --stopped: removal only, and only as the last argument
                ['set', 'worker', tool.METHODS + '=email', '--stopped'], ['unset', 'worker', tool.METHODS, '--stopped'],
                ['unset', 'worker', tool.METHODS, '--stopped', 'unchecked'], ['unset', 'api', tool.METHODS, 'unchecked', '--stop'],
                ['unset', 'api', tool.METHODS, 'unchecked', '--stopped', '--stopped'],
                ['set', 'worker', 'CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64=QUJD'], ['set', 'worker', tool.KEY_ID + '=abcdefghij'],
                ['set', 'api', tool.TEAM_ID + '=A1B2C3D4E5'], ['unset', 'api', 'CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64', 'unchecked']):
        with pytest.raises(ValueError):
            tool.parse(bad)


def test_edit_keeps_every_other_line():
    raw = b'A=1\nCJ_FORMAL_SIGNIN_METHODS=email\nB=2\n'
    assert tool.edit(raw, tool.METHODS, 'email,password') == b'A=1\nCJ_FORMAL_SIGNIN_METHODS=email,password\nB=2\n'
    assert tool.edit(raw, tool.METHODS, None) == b'A=1\nB=2\n'
    assert tool.edit(b'A=1\n', tool.ADMISSION, 'allowlist') == b'A=1\nCJ_FORMAL_SIGNIN_ADMISSION=allowlist\n'
    assert tool.edit(b'A=1', tool.ADMISSION, 'allowlist') == b'A=1\nCJ_FORMAL_SIGNIN_ADMISSION=allowlist'
    added = tool.edit(b'A=1\n', tool.MAILER, 'directmail')
    assert tool.edit(added, tool.MAILER, None) == b'A=1\n'
    with pytest.raises(ValueError):
        tool.edit(raw + b'CJ_FORMAL_SIGNIN_METHODS=email\n', tool.METHODS, 'email')


def files(worker_methods=None, api_methods=None, worker_extra=b'', api_extra=b'', common=b'CJ_DEPLOY_TARGET=hk-beta\n'):
    w = b'X=1\n' + (b'CJ_FORMAL_SIGNIN_METHODS=' + worker_methods.encode() + b'\n' if worker_methods else b'') + worker_extra
    a = b'Y=1\n' + (b'CJ_FORMAL_SIGNIN_METHODS=' + api_methods.encode() + b'\n' if api_methods else b'') + api_extra
    return w, a, common


def test_order_open_worker_first_close_api_first():
    w, a, c = files()
    # api may not list a method the worker has not opened
    assert 'subset' in tool.refusal('api', tool.METHODS, tool.edit(a, tool.METHODS, 'email'), w, a, c)
    w, a, c = files('email')
    assert tool.refusal('api', tool.METHODS, tool.edit(a, tool.METHODS, 'email'), w, a, c) is None
    assert tool.refusal('worker', tool.METHODS, tool.edit(w, tool.METHODS, 'email,password'), w, a, c) is None
    w, a, c = files('email,password', 'email,password')
    assert 'change api first' in tool.refusal('worker', tool.METHODS, tool.edit(w, tool.METHODS, 'email'), w, a, c)
    assert 'change api first' in tool.refusal('worker', tool.METHODS, tool.edit(w, tool.METHODS, None), w, a, c)
    assert tool.refusal('api', tool.METHODS, tool.edit(a, tool.METHODS, 'email'), w, a, c) is None
    assert tool.refusal('api', tool.METHODS, tool.edit(a, tool.METHODS, None), w, a, c) is None
    w, a, c = files('email')
    assert tool.refusal('worker', tool.METHODS, tool.edit(w, tool.METHODS, None), w, a, c) is None


def test_refused_whatever_the_change():
    w, a, c = files('email')
    change = lambda w, a, c: tool.refusal('worker', tool.ADMISSION, tool.edit(w, tool.ADMISSION, 'allowlist'), w, a, c)
    assert 'common.env' in change(w, a, c + b'CJ_FORMAL_SIGNIN_MAILER=directmail\n')
    assert 'rule 9' in change(w + b'CJ_FORMAL_SIGNIN_TEST_MAILER=log\n', a, c)
    assert 'worker only' in change(w, a + b'CJ_FORMAL_SIGNIN_ADMISSION=open\n', c)
    assert 'more than once' in change(w + b'CJ_SIGNIN_WORKER_URI=x\nCJ_SIGNIN_WORKER_URI=y\n', a, c)
    assert 'unexpected' in change(files('email,sms')[0], a, c)
    assert 'CR line endings' in change(w.replace(b'\n', b'\r\n'), a, c)
    unsorted = ('CJ_FORMAL_SIGNIN_ALLOWLIST_JSON=["%s","%s"]\n' % (D2, D1)).encode()
    assert 'non-canonical' in change(w + unsorted, a, c)
    # R3 P3-f: a bad worker line never blocks closing the api
    close_api = lambda w, a, c: tool.refusal('api', tool.METHODS, tool.edit(a, tool.METHODS, None), w, a, c)
    wa, aa, ca = files('email', 'email')
    assert close_api(wa + unsorted, aa, ca) is None and close_api(wa.replace(b'\n', b'\r\n'), aa, ca) is None
    # R4 P3-g: not even a worker.env the worker refuses, or a name in common.env, blocks closing the api
    for bad_w, bad_c in ((wa + b'CJ_SIGNIN_WORKER_URI=x\nCJ_SIGNIN_WORKER_URI=y\n', ca), (wa + b'CJ_FORMAL_SIGNIN_TEST_MAILER=log\n', ca),
                         (wa, ca + b'CJ_FORMAL_SIGNIN_MAILER=directmail\n'), (wa, ca)):
        assert close_api(bad_w, aa.replace(b'\n', b'\r\n'), bad_c) is None
    # R3 P3-e: two bad lines do not lock each other; each can be fixed
    both = w + unsorted + b'CJ_FORMAL_SIGNIN_ADMISSION=Open\n'
    assert tool.refusal('worker', tool.ALLOWLIST, tool.edit(both, tool.ALLOWLIST, None), both, a, c) is None
    fixed = tool.edit(both, tool.ALLOWLIST, None)
    assert tool.refusal('worker', tool.ADMISSION, tool.edit(fixed, tool.ADMISSION, 'open'), fixed, a, c) is None
    assert change(w, a, c) is None


def test_read_backs_are_masked():
    seen = {k: None for k in tool.ALL}
    seen.update({tool.METHODS: 'email', tool.ADMISSION: 'sideways', tool.ALLOWLIST: 'n=2',
                 'CJ_DIRECTMAIL_ACCESS_KEY_SECRET': 'loaded', 'CJ_SIGNIN_WORKER_URI': 'postgresql://u:p@/x'})
    got = tool.masked_seen(seen)
    assert got[tool.METHODS] == 'email' and got[tool.ADMISSION] == 'unexpected' and got[tool.ALLOWLIST] == 'n=2'
    assert got['CJ_DIRECTMAIL_ACCESS_KEY_SECRET'] == 'loaded' and got['CJ_SIGNIN_WORKER_URI'] == 'unexpected'
    assert tool.masked_seen({tool.METHODS: 'email'}) is None


def test_expectation_comes_from_the_file_not_the_running_container():
    raw = (b'X=1\nCJ_FORMAL_SIGNIN_METHODS=email\nCJ_FORMAL_SIGNIN_ADMISSION=sideways\nCJ_DIRECTMAIL_ACCESS_KEY_SECRET=s3cret\n'
           b'CJ_FORMAL_SIGNIN_ALLOWLIST_JSON=' + json.dumps([D1], separators=(',', ':')).encode() + b'\n')
    want = tool.expected_seen(raw)
    assert set(want) == set(tool.ALL)
    assert want[tool.METHODS] == 'email' and want[tool.ADMISSION] == 'unexpected' and want[tool.ALLOWLIST] == 'n=1'
    assert want['CJ_DIRECTMAIL_ACCESS_KEY_SECRET'] == 'loaded' and want['CJ_SIGNIN_WORKER_URI'] is None
    assert 's3cret' not in json.dumps(want)
    # Opus P2-1: JT's six keys written by an editor, worker not recreated: the container reads None for them, the
    # new file holds them; the expectation after the change is the file's, so a recreate that loads them is a pass.
    stale = dict(want, **{'CJ_DIRECTMAIL_ACCESS_KEY_SECRET': None})
    assert stale != want and tool.expected_seen(tool.edit(raw, tool.MAILER, 'directmail'))[tool.MAILER] == 'directmail'


def test_precheck_answer_must_show_the_candidate_was_read():
    candidate = b'X=1\nCJ_FORMAL_SIGNIN_METHODS=email,password\n'
    ok = json.dumps(dict(ok=True, methods=['email', 'password'], worker_built=True, assumed=False, admin_built=False))
    assert tool.precheck_result('noise\n' + ok, 0, candidate, 'worker')['ok'] is True
    assert tool.precheck_result(ok, 0, b'X=1\nCJ_FORMAL_SIGNIN_METHODS=email\n', 'worker') == dict(ok=False, error='candidate_not_read')
    assert tool.precheck_result(ok, 1, candidate, 'worker')['ok'] is False
    assert tool.precheck_result(json.dumps(dict(ok=True, methods='email', worker_built=True, assumed=False, admin_built=False)), 0, candidate, 'worker')['ok'] is False
    assert tool.precheck_result(json.dumps(dict(ok=True, methods=[], worker_built=False, assumed=False, extra=1)), 0, b'', 'worker')['ok'] is False
    assumed = json.dumps(dict(ok=True, methods=['email'], worker_built=True, assumed=True, admin_built=False))
    assert tool.precheck_result(assumed, 0, b'X=1\n', 'worker')['ok'] is True
    leaked = json.dumps(dict(ok=False, error='ValueError', message='bad key Zm9vYmFy+/='))
    assert tool.precheck_result(leaked, 1, candidate, 'worker') == dict(ok=False, error='ValueError', message='masked')
    assert tool.precheck_result('', 125, candidate, 'worker') == dict(ok=False, error='no_answer', rc=125)
    api = json.dumps(dict(ok=True, methods=['email'], worker_built=None, assumed=False, admin_built=None))
    assert tool.precheck_result(api, 0, b'CJ_FORMAL_SIGNIN_METHODS=email\n', 'api')['ok'] is True
    assert tool.precheck_result(api, 0, b'CJ_FORMAL_SIGNIN_METHODS=email\n', 'worker')['ok'] is False
    unbuilt = json.dumps(dict(ok=True, methods=['email'], worker_built=False, assumed=False, admin_built=False))
    assert tool.precheck_result(unbuilt, 0, b'CJ_FORMAL_SIGNIN_METHODS=email\n', 'worker')['ok'] is False
    reordered = json.dumps(dict(ok=True, methods=['email', 'password'], worker_built=True, assumed=False, admin_built=False))
    assert tool.precheck_result(reordered, 0, b'CJ_FORMAL_SIGNIN_METHODS=password,email\n', 'worker')['ok'] is True
    loader = json.dumps(dict(ok=False, error='ValueError', message='explicit_secret_environment_fields_required'))
    assert tool.precheck_result(loader, 1, candidate, 'worker')['message'] == 'explicit_secret_environment_fields_required'
    assert tool.safe_message('explicit formal sign-in key required') == 'explicit formal sign-in key required'
    assert tool.safe_message('explicit_secret_environment_fields_required') == 'explicit_secret_environment_fields_required'
    assert tool.safe_message('abc_def') == 'masked' and tool.safe_message('a_b_c1') == 'masked'
    for leaky in ("'CJ_DIRECTMAIL_ACCOUNT_NAME'", 'bad value Ab+/=', 'sender a@b.example', 'uri postgresql://u:p@/x',
                  'oneTokenWithoutSpaces', 'x ' * 70, None):
        assert tool.safe_message(leaky) == 'masked'


def test_formal_signin_messages_pass_the_mask():
    source = (ROOT / 'deploy/hk/formal_signin.py').read_text()
    for message in ('explicit formal sign-in methods required', 'explicit formal sign-in allowlist required',
                    'explicit formal sign-in key required', 'explicit provider audience required',
                    'explicit formal sign-in mailer required', 'formal sign-in mailer unavailable',
                    'explicit DirectMail credentials required', 'approved common-password list required',
                    'explicit signin worker database required', 'test provider refused on hk-beta'):
        assert message in source
        assert tool.safe_message(message) == message


def run(*args, tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / 'reached'
    (bin_dir / 'timeout').write_text('#!/bin/sh\necho "$@" > "%s"\ncat > /dev/null\nexit 0\n' % log)
    (bin_dir / 'ssh').write_text('#!/bin/sh\necho "fake ssh must never run" >&2\nexit 97\n')
    for name in ('timeout', 'ssh'):
        (bin_dir / name).chmod(0o755)
    result = subprocess.run([sys.executable, str(SCRIPT), *args], env=dict(os.environ, PATH=str(bin_dir) + ':' + os.environ['PATH']),
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    reached = log.read_text() if log.exists() else None
    if log.exists():
        log.unlink()
    return result.returncode, reached


def test_local_entry_ships_only_accepted_argument_lists(tmp_path):
    code, reached = run('set', 'worker', tool.METHODS + '=email', tmp_path=tmp_path)
    assert code == 0 and reached and reached.rstrip().endswith('python3 - host set worker ' + tool.METHODS + '=email')
    code, reached = run('set', 'worker', tool.METHODS + '=email;id', tmp_path=tmp_path)
    assert code == 64 and reached is None
    code, reached = run('unset', 'worker', 'CJ_SIGNIN_WORKER_URI', 'unchecked', tmp_path=tmp_path)
    assert code == 0 and reached


# The two programs shipped into containers, run here in-process: the loader reads a fixture worker.env from tmp_path
# instead of /run/secrets, Runtime.load (the rest of the release configuration check) is stubbed out.
FIXTURE_SECRETS = {
    'CJ_SIGNIN_WORKER_URI': 'postgresql://cj_signin_worker:FixtureOnlyPassword0123456789abcdefghijklmn@/postgres?host=%2Frun&port=5432&sslmode=disable',
    'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64': 'MTExMTExMTExMTExMTExMTExMTExMTExMTExMTExMTE=',
    'CJ_FORMAL_SIGNIN_CODE_KEY_B64': 'MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjI=',
    'CJ_DIRECTMAIL_ACCESS_KEY_ID': 'LTAIfixtureOnly0123456789',
    'CJ_DIRECTMAIL_ACCESS_KEY_SECRET': 'FixtureOnlySecret0123456789abcd',
    'CJ_DIRECTMAIL_ACCOUNT_NAME': 'noreply@mail.example.com',
}


REAL_LOADER = configuration.load_secret_environment


@pytest.fixture(autouse=True)
def restore_environment():
    """Opus P2-2: the loader and the shipped programs write os.environ directly (not through monkeypatch): put the
    whole environment back after every test so no fixture value reaches a later test file."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


def in_container(program, argv, tmp_path, monkeypatch, capsys, extra):
    base = ''.join(n + '=fixture-only\n' for n in sorted(configuration.SECRET_FILES['worker']['worker']))
    path = tmp_path / 'worker.env'
    path.write_text(base + ''.join(k + '=' + v + '\n' for k, v in extra.items()))
    path.chmod(0o600)
    monkeypatch.setattr(configuration, 'load_secret_environment', lambda role: REAL_LOADER(role, root=tmp_path))
    monkeypatch.setattr(configuration.Runtime, 'load', classmethod(lambda cls, root, worker=False: type('R', (), {'close': lambda self: None})()))
    for name in list(os.environ):
        if name in tool.ALL or name in configuration.SECRET_FILES['worker']['worker']:
            monkeypatch.delenv(name)
    monkeypatch.setenv('CJ_DEPLOY_TARGET', 'hk-beta')
    monkeypatch.setattr(sys, 'argv', ['-c', *argv])
    exec(compile(program, 'shipped', 'exec'), {'__name__': '__main__'})
    out = capsys.readouterr().out.strip().splitlines()[-1]
    for value in FIXTURE_SECRETS.values():
        assert value not in out and value.split('@')[0] not in out
    return json.loads(out)


def test_precheck_program_builds_the_worker_with_assumed_methods(tmp_path, monkeypatch, capsys):
    got = in_container(tool.CHECK, ['worker', 'email'], tmp_path, monkeypatch, capsys, FIXTURE_SECRETS)
    assert got == dict(ok=True, methods=['email'], worker_built=True, assumed=True, admin_built=False)


def test_precheck_assumption_replaces_methods_already_in_the_file(tmp_path, monkeypatch, capsys):
    # runbook step 4b: METHODS is already on in the file, --assume must still be applied (C9 12-08)
    extra = dict(FIXTURE_SECRETS, CJ_FORMAL_SIGNIN_METHODS='email', CJ_FORMAL_SIGNIN_MAILER='directmail')
    got = in_container(tool.CHECK, ['worker', 'email,password'], tmp_path, monkeypatch, capsys, extra)
    assert got == dict(ok=True, methods=['email', 'password'], worker_built=True, assumed=True, admin_built=False)
    # apple is really read: without its audience the assumed worker refuses with that fixed message
    got = in_container(tool.CHECK, ['worker', 'apple,email'], tmp_path, monkeypatch, capsys, extra)
    assert got == dict(ok=False, error='ValueError', message='explicit provider audience required')
    # step 4b's own case: METHODS=email,password in the file, the audience written, apple assumed on top
    ready = dict(extra, CJ_FORMAL_SIGNIN_METHODS='email,password', CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app')
    got = in_container(tool.CHECK, ['worker', 'apple,email,password'], tmp_path, monkeypatch, capsys, ready)
    assert got == dict(ok=True, methods=['apple', 'email', 'password'], worker_built=True, assumed=True, admin_built=False)
    # without --assume the file's own value is what is checked
    got = in_container(tool.CHECK, ['worker', ''], tmp_path, monkeypatch, capsys, extra)
    assert got == dict(ok=True, methods=['email'], worker_built=True, assumed=False, admin_built=False)


def apple_revocation_keys(curve=None):
    """Fixture values of the four #2408 names: a fresh P-256 key (the .p8 PEM, base64) and a 32-byte sealing key."""
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    pem = ec.generate_private_key(curve or ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return {formal_signin.APPLE_TEAM_ENV: 'A1B2C3D4E5', formal_signin.APPLE_KEY_ID_ENV: 'F6G7H8J9K0',
            formal_signin.APPLE_PRIVATE_KEY_ENV: base64.b64encode(pem).decode(),
            formal_signin.REVOCATION_KEY_ENV: base64.b64encode(bytes(range(32))).decode()}


def test_check_assume_apple_reads_the_four_revocation_keys(tmp_path, monkeypatch, capsys):
    # runbook step 4b item 5: with apple assumed, one to three of the four names is refused; all four build the worker
    import itertools
    from cryptography.hazmat.primitives.asymmetric import ec
    ready = dict(FIXTURE_SECRETS, CJ_FORMAL_SIGNIN_METHODS='email,password', CJ_FORMAL_SIGNIN_MAILER='directmail',
                 CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app')
    keys = apple_revocation_keys()
    run = lambda env: in_container(tool.CHECK, ['worker', 'apple,email,password'], tmp_path, monkeypatch, capsys, env)
    for count in (1, 2, 3):
        for names in itertools.combinations(formal_signin.REVOCATION_ENV, count):
            assert run(dict(ready, **{n: keys[n] for n in names})) == dict(
                ok=False, error='ValueError', message='explicit Apple revocation configuration required'), names
    assert run(dict(ready, **keys)) == dict(ok=True, methods=['apple', 'email', 'password'], worker_built=True, assumed=True, admin_built=False)
    # all four present but wrong: a sealing key of another size or equal to an HMAC key, a key on another curve
    for bad in (dict(keys, **{formal_signin.REVOCATION_KEY_ENV: 'MTIz'}),
                dict(keys, **{formal_signin.REVOCATION_KEY_ENV: FIXTURE_SECRETS['CJ_FORMAL_SIGNIN_CODE_KEY_B64']})):
        assert run(dict(ready, **bad)) == dict(ok=False, error='ValueError', message='explicit Apple revocation key required')
    other = apple_revocation_keys(ec.SECP384R1())
    assert run(dict(ready, **other)) == dict(ok=False, error='ValueError', message='explicit Apple private key required')
    # none of the four: revocation off, the check passes (why step 4b item 4 reads the counts with `show` first)
    assert run(ready) == dict(ok=True, methods=['apple', 'email', 'password'], worker_built=True, assumed=True, admin_built=False)


def test_precheck_reads_the_candidate_unless_assumed():
    content = b'CJ_FORMAL_SIGNIN_METHODS=email\n'
    answer = json.dumps(dict(ok=True, methods=['email', 'password'], worker_built=True, assumed=True, admin_built=False))
    assert tool.precheck_result(answer, 0, content, 'worker')['ok'] is True
    answer = json.dumps(dict(ok=True, methods=['email', 'password'], worker_built=True, assumed=False, admin_built=False))
    assert tool.precheck_result(answer, 0, content, 'worker') == dict(ok=False, error='candidate_not_read')


def test_precheck_program_reports_a_fixed_message_only(tmp_path, monkeypatch, capsys):
    same = dict(FIXTURE_SECRETS, CJ_FORMAL_SIGNIN_CODE_KEY_B64=FIXTURE_SECRETS['CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64'])
    got = in_container(tool.CHECK, ['worker', 'email'], tmp_path, monkeypatch, capsys, same)
    assert got['ok'] is False and tool.safe_message(got['message']) == got['message']
    upper = dict(FIXTURE_SECRETS, CJ_DIRECTMAIL_ACCOUNT_NAME='NoReply@mail.example.com')
    got = in_container(tool.CHECK, ['worker', 'email'], tmp_path, monkeypatch, capsys, upper)
    assert got == dict(ok=False, error='ValueError', message='explicit DirectMail sender address required')
    no_mail = {k: v for k, v in FIXTURE_SECRETS.items() if 'DIRECTMAIL' not in k}
    got = in_container(tool.CHECK, ['worker', 'email'], tmp_path, monkeypatch, capsys, no_mail)
    assert got == dict(ok=False, error='ValueError', message='explicit DirectMail credentials required')


def test_precheck_program_with_methods_empty_and_no_assumption_builds_nothing(tmp_path, monkeypatch, capsys):
    got = in_container(tool.CHECK, ['worker', ''], tmp_path, monkeypatch, capsys, {})
    assert got == dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=False)


def test_probe_program_prints_secrets_only_as_loaded(tmp_path, monkeypatch, capsys):
    extra = dict(FIXTURE_SECRETS, CJ_FORMAL_SIGNIN_METHODS='email', CJ_FORMAL_SIGNIN_MAILER='directmail',
                 CJ_FORMAL_SIGNIN_ALLOWLIST_JSON=json.dumps([D1, D2], separators=(',', ':')))
    program = tool.probe_program('worker')
    got = in_container(program, [], tmp_path, monkeypatch, capsys, extra)
    assert D1 not in json.dumps(got)
    seen = tool.masked_seen(got['seen'])
    assert seen[tool.METHODS] == 'email' and seen[tool.MAILER] == 'directmail' and seen[tool.ALLOWLIST] == 'n=2'
    assert all(seen[k] == ('loaded' if k in FIXTURE_SECRETS else None) for k in tool.SECRETS) and seen[tool.ADMISSION] is None
    assert set(got['known']) == set(configuration.FORMAL_SIGNIN_WORKER) | set(configuration.SIGNIN_ADMIN_WORKER)
    assert seen[tool.ADMIN] is None and seen[tool.ADMIN_URI] is None
    assert seen == tool.expected_seen(Path(tmp_path / 'worker.env').read_bytes())


ADMIN_URI_FIXTURE = 'postgresql://cj_signin_admin:FixtureOnlyAdminPassword0123456789abcdefghij@/postgres?host=%2Frun&port=5432&sslmode=disable'


def test_admin_switch_values_and_parse():
    # reminders 214: only `1`; worker.env only; the URI is never written or removed by this tool
    assert tool.valid(tool.ADMIN, '1') and not any(tool.valid(tool.ADMIN, v) for v in ('', '0', 'on', 'true', '1 ', ' 1'))
    assert tool.parse(['set', 'worker', tool.ADMIN + '=1']) == dict(mode='set', role='worker', key=tool.ADMIN, value='1', source=None)
    assert tool.parse(['unset', 'worker', tool.ADMIN, 'unchecked'])['key'] == tool.ADMIN
    for bad in (['set', 'worker', tool.ADMIN + '=0'], ['set', 'api', tool.ADMIN + '=1'], ['unset', 'api', tool.ADMIN, 'unchecked'],
                ['set', 'worker', tool.ADMIN_URI + '=x'], ['unset', 'worker', tool.ADMIN_URI, 'unchecked']):
        with pytest.raises(ValueError):
            tool.parse(bad)


def test_admin_switch_needs_the_admin_uri_line():
    w, a, c = files()
    on = lambda w: tool.refusal('worker', tool.ADMIN, tool.edit(w, tool.ADMIN, '1'), w, a, c)
    assert 'needs exactly one CJ_SIGNIN_ADMIN_URI' in on(w)
    with_uri = w + b'CJ_SIGNIN_ADMIN_URI=x\n'
    assert on(with_uri) is None
    assert 'more than once' in on(with_uri + b'CJ_SIGNIN_ADMIN_URI=y\n')
    # off is never held back by the URI, and other keys are not affected by the admin pair
    lit = tool.edit(with_uri, tool.ADMIN, '1')
    assert tool.refusal('worker', tool.ADMIN, tool.edit(lit, tool.ADMIN, None), lit, a, c) is None
    assert tool.refusal('worker', tool.ADMIN, tool.edit(w + b'CJ_SIGNIN_ADMIN_ENABLED=1\n', tool.ADMIN, None),
                        w + b'CJ_SIGNIN_ADMIN_ENABLED=1\n', a, c) is None
    assert tool.refusal('worker', tool.ADMISSION, tool.edit(w, tool.ADMISSION, 'allowlist'), w, a, c) is None
    # worker only, never common.env
    assert 'worker only' in tool.refusal('worker', tool.ADMIN, tool.edit(with_uri, tool.ADMIN, '1'), with_uri,
                                         a + b'CJ_SIGNIN_ADMIN_ENABLED=1\n', c)
    assert 'common.env' in tool.refusal('worker', tool.ADMIN, tool.edit(with_uri, tool.ADMIN, '1'), with_uri, a,
                                        c + b'CJ_SIGNIN_ADMIN_URI=x\n')


def test_admin_read_backs_are_masked():
    raw = b'X=1\nCJ_SIGNIN_ADMIN_URI=' + ADMIN_URI_FIXTURE.encode() + b'\nCJ_SIGNIN_ADMIN_ENABLED=1\n'
    want = tool.expected_seen(raw)
    assert want[tool.ADMIN] == '1' and want[tool.ADMIN_URI] == 'loaded' and 'FixtureOnly' not in json.dumps(want)
    seen = {k: None for k in tool.ALL}
    seen.update({tool.ADMIN: 'yes', tool.ADMIN_URI: ADMIN_URI_FIXTURE})
    got = tool.masked_seen(seen)
    assert got[tool.ADMIN] == 'unexpected' and got[tool.ADMIN_URI] == 'unexpected'


def test_precheck_answer_must_show_the_admin_line_was_read():
    on = b'X=1\nCJ_SIGNIN_ADMIN_ENABLED=1\n'
    built = json.dumps(dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=True))
    unbuilt = json.dumps(dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=False))
    assert tool.precheck_result(built, 0, on, 'worker') == dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=True)
    assert tool.precheck_result(unbuilt, 0, on, 'worker')['ok'] is False
    assert tool.precheck_result(built, 0, b'X=1\n', 'worker')['ok'] is False
    assert tool.precheck_result(unbuilt, 0, b'X=1\n', 'worker')['ok'] is True
    old_shape = json.dumps(dict(ok=True, methods=[], worker_built=False, assumed=False))
    assert tool.precheck_result(old_shape, 0, b'X=1\n', 'worker')['ok'] is False
    api = json.dumps(dict(ok=True, methods=[], worker_built=None, assumed=False, admin_built=None))
    assert tool.precheck_result(api, 0, b'Y=1\n', 'api')['ok'] is True
    assert tool.precheck_result(api.replace('null}', 'false}'), 0, b'Y=1\n', 'api')['ok'] is False


def test_precheck_program_builds_the_admin(tmp_path, monkeypatch, capsys):
    keys = {k: FIXTURE_SECRETS[k] for k in ('CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64', 'CJ_FORMAL_SIGNIN_CODE_KEY_B64')}
    got = in_container(tool.CHECK, ['worker', ''], tmp_path, monkeypatch, capsys,
                       dict(keys, CJ_SIGNIN_ADMIN_URI=ADMIN_URI_FIXTURE, CJ_SIGNIN_ADMIN_ENABLED='1'))
    assert got == dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=True)
    assert 'FixtureOnlyAdmin' not in json.dumps(got)
    # the switch without the URI: the fixed loader message, which passes the mask
    got = in_container(tool.CHECK, ['worker', ''], tmp_path, monkeypatch, capsys, dict(keys, CJ_SIGNIN_ADMIN_ENABLED='1'))
    assert got == dict(ok=False, error='ValueError', message='explicit signin admin database required')
    assert tool.safe_message(got['message']) == got['message']
    got = in_container(tool.CHECK, ['worker', ''], tmp_path, monkeypatch, capsys,
                       dict(keys, CJ_SIGNIN_ADMIN_URI=ADMIN_URI_FIXTURE, CJ_SIGNIN_ADMIN_ENABLED='on'))
    assert got == dict(ok=False, error='ValueError', message='explicit signin admin switch required')
    # off: the admin module is not even imported, so the check keeps working on any image
    got = in_container(tool.CHECK, ['worker', ''], tmp_path, monkeypatch, capsys, dict(keys, CJ_SIGNIN_ADMIN_URI=ADMIN_URI_FIXTURE))
    assert got == dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=False)


def test_probe_program_reads_the_admin_pair(tmp_path, monkeypatch, capsys):
    extra = dict(CJ_SIGNIN_ADMIN_URI=ADMIN_URI_FIXTURE, CJ_SIGNIN_ADMIN_ENABLED='1')
    got = in_container(tool.probe_program('worker'), [], tmp_path, monkeypatch, capsys, extra)
    assert 'FixtureOnlyAdmin' not in json.dumps(got)
    seen = tool.masked_seen(got['seen'])
    assert seen[tool.ADMIN] == '1' and seen[tool.ADMIN_URI] == 'loaded'
    assert {tool.ADMIN, tool.ADMIN_URI} <= set(got['known'])
    assert seen == tool.expected_seen(Path(tmp_path / 'worker.env').read_bytes())


def test_admin_host_directory_and_mount_are_checked_before_any_write():
    # Opus #2638 P2: the offline pre-check cannot see the mount, so set refuses before writing when it would loop
    import stat as st
    from types import SimpleNamespace as NS
    compose = (ROOT / 'deploy/hk/compose.local-pg.yaml').read_bytes()
    ready = NS(st_mode=st.S_IFDIR | 0o2750, st_uid=10001, st_gid=10031)
    assert tool.admin_host_refusal(ready, compose) is None
    assert 'absent' in tool.admin_host_refusal(None, compose)
    assert 'real directory' in tool.admin_host_refusal(NS(st_mode=st.S_IFLNK | 0o777, st_uid=0, st_gid=0), compose)
    for bad in (NS(st_mode=st.S_IFDIR | 0o755, st_uid=0, st_gid=0),            # the bare mount point docker makes
                NS(st_mode=st.S_IFDIR | 0o2750, st_uid=10001, st_gid=10001),
                NS(st_mode=st.S_IFDIR | 0o750, st_uid=10001, st_gid=10031)):
        assert '10001:10031 2750' in tool.admin_host_refusal(bad, compose)
    without = b'\n'.join(l for l in compose.split(b'\n') if tool.ADMIN_MOUNT not in l)
    assert without != compose and 'no signin-admin-socket mount' in tool.admin_host_refusal(ready, without)
    assert 'no signin-admin-socket mount' in tool.admin_host_refusal(ready, b'# ' + tool.ADMIN_MOUNT + b'\n')


def test_precheck_admin_answer_must_be_a_bool():
    one = json.dumps(dict(ok=True, methods=[], worker_built=False, assumed=False, admin_built=1))
    assert tool.precheck_result(one, 0, b'X=1\nCJ_SIGNIN_ADMIN_ENABLED=1\n', 'worker')['ok'] is False
    zero = json.dumps(dict(ok=True, methods=[], worker_built=None, assumed=False, admin_built=0))
    assert tool.precheck_result(zero, 0, b'Y=1\n', 'api')['ok'] is False


def test_the_environment_is_clean_after_the_in_process_runs():
    # Runs after the in-process tests in this file (pytest keeps file order): no fixture name is left behind.
    assert not set(os.environ) & (set(tool.ALL) | set(configuration.SECRET_FILES['worker']['worker']))


def test_daily_caps_are_worker_only_bounded_decimals():
    """ADR-0017: the two site-wide caps, registered for the worker and written only as plain bounded decimals."""
    from cj_auth.formal_signin import DAILY_ACCOUNTS_MAX, DAILY_MAILS_MAX
    assert tool.DAILY_MAX == {tool.DAILY_ACCOUNTS: DAILY_ACCOUNTS_MAX, tool.DAILY_MAILS: DAILY_MAILS_MAX}
    for key, field, top in ((tool.DAILY_ACCOUNTS, 'daily_accounts', DAILY_ACCOUNTS_MAX),
                            (tool.DAILY_MAILS, 'daily_mails', DAILY_MAILS_MAX)):
        assert key == formal_signin.DAILY_ENV[field] and key in tool.SHOWN
        assert key in configuration.FORMAL_SIGNIN_WORKER and key not in configuration.FORMAL_SIGNIN_API
        assert tool.parse(['set', 'worker', key + '=20'])['value'] == '20'
        assert key in tool.ALL and key in tool.REMOVABLE['worker']
        with pytest.raises(ValueError):
            tool.parse(['set', 'api', key + '=20'])
        assert tool.valid(key, '1') and tool.valid(key, str(top))
        for bad in ('', '0', '-1', '+5', '05', ' 5', '5 ', '1e3', str(top + 1), '20,30'):
            assert not tool.valid(key, bad), bad
