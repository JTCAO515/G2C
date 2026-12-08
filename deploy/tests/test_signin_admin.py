"""Staff admin socket of the signing worker (#1883 user admin P1): off by default, strict request shape, private
directory, and nothing but the fixed answers leaves it."""
import base64
import json
import os
from pathlib import Path
import socket
import tempfile

import pytest

from cj_auth import signin_admin as core
from deploy.hk import configuration, signin_admin

KEY = base64.b64encode(b'k' * 32).decode()


class FakeAdmin:
    def __init__(self):
        self.calls = []

    def accounts(self, staff):
        core._staff(staff)
        self.calls.append(('accounts', staff))
        return [dict(account='a' * 12, state='bound', methods=[])]

    def lookup(self, staff, email):
        core._staff(staff)
        core.normalize_email(email)
        self.calls.append(('lookup', staff))
        if email == 'down@example.com':
            raise core.Unavailable('database')
        return 'b' * 12 if email == 'held@example.com' else None


def line(**request):
    return json.dumps(request).encode() + b'\n'


def test_switch_is_off_unless_exactly_one():
    assert signin_admin.load_admin({}) is None
    assert signin_admin.load_admin({'CJ_SIGNIN_ADMIN_ENABLED': ''}) is None
    for value in ('0', 'true', 'yes', ' 1'):
        with pytest.raises(ValueError):
            signin_admin.load_admin({'CJ_SIGNIN_ADMIN_ENABLED': value})


def test_enabled_needs_its_own_database_and_the_identity_key():
    with pytest.raises(ValueError, match='database'):
        signin_admin.load_admin({'CJ_SIGNIN_ADMIN_ENABLED': '1', 'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64': KEY})
    with pytest.raises(ValueError, match='key'):
        signin_admin.load_admin({'CJ_SIGNIN_ADMIN_ENABLED': '1', 'CJ_SIGNIN_ADMIN_URI': 'postgresql:///x'})
    admin = signin_admin.load_admin({'CJ_SIGNIN_ADMIN_ENABLED': '1', 'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64': KEY},
                                    connect=lambda: None)
    assert isinstance(admin, core.SigninAdmin)


def test_names_are_registered_for_the_worker_only():
    assert configuration.SIGNIN_ADMIN_WORKER == {'CJ_SIGNIN_ADMIN_ENABLED', 'CJ_SIGNIN_ADMIN_URI'}
    assert not configuration.SIGNIN_ADMIN_WORKER & (configuration.FORMAL_SIGNIN_API | configuration.FORMAL_SIGNIN_WORKER)
    assert not configuration.SIGNIN_ADMIN_WORKER & configuration.COMMON_ENV_NAMES


def test_answers_have_fixed_shapes():
    admin = FakeAdmin()
    v = signin_admin.VERSION
    assert signin_admin.answer(admin, line(version=v, op='accounts', staff='jt')) == {
        'outcome': 'ok', 'accounts': [{'account': 'a' * 12, 'state': 'bound', 'methods': []}]}
    assert signin_admin.answer(admin, line(version=v, op='lookup', staff='jt', email='held@example.com')) == {
        'outcome': 'ok', 'account': 'b' * 12}
    assert signin_admin.answer(admin, line(version=v, op='lookup', staff='jt', email='new@example.com')) == {
        'outcome': 'ok', 'account': None}
    assert signin_admin.answer(admin, line(version=v, op='lookup', staff='jt', email='down@example.com')) == {
        'outcome': 'unavailable'}
    assert admin.calls == [('accounts', 'jt')] + [('lookup', 'jt')] * 3


@pytest.mark.parametrize('raw', [
    b'{"version":"SIGNIN-ADMIN.1","op":"accounts","staff":"jt"}',  # no newline
    line(version='SIGNIN-ADMIN.2', op='accounts', staff='jt'),
    line(version='SIGNIN-ADMIN.1', op='delete', staff='jt'),
    line(version='SIGNIN-ADMIN.1', op='accounts', staff='jt', email='a@b.co'),
    line(version='SIGNIN-ADMIN.1', op='lookup', staff='jt'),
    line(version='SIGNIN-ADMIN.1', op='accounts', staff='JT Admin'),
    line(version='SIGNIN-ADMIN.1', op='accounts', staff=7),
    line(version='SIGNIN-ADMIN.1', op='lookup', staff='jt', email='not an address'),
    b'{"version":"SIGNIN-ADMIN.1","op":"accounts","op":"accounts","staff":"jt"}\n',
    line(version='SIGNIN-ADMIN.1', op=[], staff='jt'), line(version='SIGNIN-ADMIN.1', op={}, staff='jt'),
    b'[]\n', b'\xff\n', b'x' * 2000 + b'\n',
])
def test_any_other_request_is_invalid_and_reaches_nothing(raw):
    admin = FakeAdmin()
    assert signin_admin.answer(admin, raw) == {'outcome': 'invalid'}
    assert admin.calls == []


def ask(path, raw):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
        channel.settimeout(5)
        channel.connect(str(path))
        channel.sendall(raw)
        return json.loads(channel.makefile('rb').readline())


def short_dir():
    # macOS caps AF_UNIX paths near 104 bytes; pytest's tmp_path is too deep.
    root = Path(tempfile.mkdtemp(prefix='sa', dir='/tmp' if os.path.isdir('/tmp') else None))
    os.chmod(root, 0o750)
    return root


def remove(root):
    for name in ('admin.lock', 'admin.sock'):
        if (root / name).exists() or (root / name).is_symlink():
            (root / name).unlink()
    os.rmdir(root)


def test_unexpected_failure_still_answers_one_fixed_line():
    class Broken(FakeAdmin):
        def accounts(self, staff):
            raise RuntimeError('held@example.com')
    assert signin_admin.answer(Broken(), line(version=signin_admin.VERSION, op='accounts', staff='jt')) == {
        'outcome': 'unavailable'}


def test_socket_serves_from_a_private_directory_and_cleans_up():
    root = short_dir()
    try:
        path = root / 'admin.sock'
        admin = FakeAdmin()
        with signin_admin.admin_socket({}, path=path, admin=admin):
            assert oct(path.stat().st_mode & 0o777) == '0o660'
            assert ask(path, line(version=signin_admin.VERSION, op='accounts', staff='jt'))['outcome'] == 'ok'
            assert ask(path, b'nonsense\n') == {'outcome': 'invalid'}
        assert not path.exists()
        assert oct((root / 'admin.lock').stat().st_mode & 0o777) == '0o600'
    finally:
        remove(root)


def test_off_switch_opens_no_socket():
    root = short_dir()
    try:
        with signin_admin.admin_socket({}, path=root / 'admin.sock'):
            assert list(root.iterdir()) == []
    finally:
        remove(root)


@pytest.mark.parametrize('mode', (0o700, 0o755, 0o770))
def test_directory_must_be_exactly_0750(mode):
    root = short_dir()
    try:
        os.chmod(root, mode)
        with pytest.raises(ValueError, match='directory'):
            with signin_admin.admin_socket({}, path=root / 'admin.sock', admin=FakeAdmin()):
                pass
    finally:
        remove(root)


def test_a_planted_file_at_the_socket_path_is_refused():
    root = short_dir()
    try:
        (root / 'admin.sock').write_text('x')
        with pytest.raises(ValueError, match='original'):
            with signin_admin.admin_socket({}, path=root / 'admin.sock', admin=FakeAdmin()):
                pass
    finally:
        remove(root)


def test_a_second_worker_cannot_take_over_the_socket():
    root = short_dir()
    try:
        path = root / 'admin.sock'
        with signin_admin.admin_socket({}, path=path, admin=FakeAdmin()):
            with pytest.raises(ValueError, match='already served'):
                with signin_admin.admin_socket({}, path=path, admin=FakeAdmin()):
                    pass
            assert ask(path, line(version=signin_admin.VERSION, op='accounts', staff='jt'))['outcome'] == 'ok'
    finally:
        remove(root)


def test_setgid_directory_is_accepted_and_the_socket_takes_its_group():
    root = short_dir()
    try:
        os.chmod(root, 0o2750)
        if os.stat(root).st_mode & 0o2000 == 0:
            pytest.skip('setgid not kept on this filesystem')
        path = root / 'admin.sock'
        with signin_admin.admin_socket({}, path=path, admin=FakeAdmin()):
            assert path.stat().st_gid == root.stat().st_gid
    finally:
        remove(root)


def test_worker_enters_the_admin_socket_next_to_the_signer():
    text = (Path(__file__).resolve().parents[1] / 'hk/entrypoint.py').read_text()
    assert 'with signing_socket(runtime), admin_socket(), ' in text
