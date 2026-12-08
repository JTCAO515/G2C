"""Live formal sign-in accounts over the CJ staff admin socket (#1883 user admin P2)."""
from contextlib import contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import shutil
import socket
from socketserver import StreamRequestHandler, UnixStreamServer
import tempfile
import threading

from fastapi.testclient import TestClient
import pytest

from jt.workbench import production
from jt.workbench.app import SESSION_COOKIE, StaffRateLimit, create_app
from jt.workbench.auth import Auth
from jt.workbench.security import PasswordHash
from jt.workbench.signin_admin import InvalidEmail, SigninAdminClient, SigninAdminUnavailable, socket_path
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role

ORIGIN = 'https://127.0.0.1:8443'
BETA_ORIGIN = 'https://beta-admin.go2china.space'
PASSWORD = 'synthetic signin admin workbench password'
EMAIL = 'traveller@example.test'
NOW = datetime(2026, 12, 8, 8, 30, tzinfo=UTC)
BOUND = {'account': 'a1b2c3d4e5f6', 'state': 'bound', 'bound_at': '2026-12-01T02:00:00Z', 'retired_at': None,
         'suspended_at': None, 'sessions_since': '2026-12-05T04:00:00Z',
         'methods': [{'provider': 'apple', 'since': '2026-12-01T02:00:00Z', 'last_signin_at': '2026-12-07T09:15:00Z'},
                     {'provider': 'email', 'since': '2026-12-02T02:00:00Z', 'last_signin_at': None}]}
SUSPENDED = dict(BOUND, account='0000aaaa1111', suspended_at='2026-12-06T00:00:00Z', methods=[], sessions_since=None)
RETIRED = {'account': 'ffffeeeedddd', 'state': 'retired', 'bound_at': None, 'retired_at': '2026-12-03T00:00:00Z',
           'suspended_at': None, 'sessions_since': None, 'methods': []}
UNBOUND = dict(RETIRED, account='9999888877aa', state='unbound', retired_at=None)


class FakeCj:
    """A stand-in for deploy/hk/signin_admin.py: records each request line and answers with `reply`."""

    def __init__(self):
        self.requests = []
        self.reply = lambda request: {'outcome': 'ok', 'accounts': [BOUND, SUSPENDED, RETIRED, UNBOUND]}

    def answer(self, raw):
        request = json.loads(raw)
        self.requests.append(request)
        reply = self.reply(request)
        return reply if isinstance(reply, bytes) else json.dumps(reply).encode() + b'\n'


@contextmanager
def serving(cj):
    root = Path(tempfile.mkdtemp(prefix='wsa', dir='/tmp'))  # AF_UNIX paths stay short
    path = root / 'admin.sock'

    class Handler(StreamRequestHandler):
        def handle(self):
            self.wfile.write(cj.answer(self.rfile.readline(4096)))

    try:
        with UnixStreamServer(str(path), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield path
            finally:
                server.shutdown()
                thread.join()
    finally:
        shutil.rmtree(root)


@pytest.fixture
def cj():
    fake = FakeCj()
    with serving(fake) as path:
        fake.path = path
        yield fake


@pytest.fixture
def auth():
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    auth.bootstrap_admin('admin', PASSWORD)
    store.save_account(Account('operator', Role.OPERATOR, PasswordHash.make(PASSWORD)))
    return auth


def authenticate(browser, auth, username='admin'):
    token = auth.login(username, PASSWORD)
    browser.cookies.set(SESSION_COOKIE, token)
    return auth.require_session(token).csrf


def test_client_parses_the_exact_answer_and_sends_the_protocol_line(cj):
    client = SigninAdminClient(cj.path)
    accounts = client.accounts('admin')
    assert [item.account for item in accounts] == ['a1b2c3d4e5f6', '0000aaaa1111', 'ffffeeeedddd', '9999888877aa']
    assert accounts[0].methods[0].provider == 'apple' and accounts[0].methods[1].last_signin_at is None
    assert accounts[0].sessions_since == datetime(2026, 12, 5, 4, tzinfo=UTC)
    assert cj.requests == [{'op': 'accounts', 'staff': 'admin', 'version': 'SIGNIN-ADMIN.1'}]
    cj.reply = lambda request: {'outcome': 'ok', 'account': 'a1b2c3d4e5f6'}
    assert client.lookup('admin', EMAIL) == 'a1b2c3d4e5f6'
    assert cj.requests[-1] == {'op': 'lookup', 'staff': 'admin', 'email': EMAIL, 'version': 'SIGNIN-ADMIN.1'}
    cj.reply = lambda request: {'outcome': 'ok', 'account': None}
    assert client.lookup('admin', EMAIL) is None
    cj.reply = lambda request: {'outcome': 'invalid'}
    with pytest.raises(InvalidEmail):
        client.lookup('admin', 'not an address')


@pytest.mark.parametrize('reply', [
    {'outcome': 'unavailable'},
    {'outcome': 'invalid', 'detail': 'x'},
    {'outcome': 'ok', 'accounts': [dict(BOUND, email=EMAIL)]},
    {'outcome': 'ok', 'accounts': [dict(BOUND, account='A1B2C3D4E5F6')]},
    {'outcome': 'ok', 'accounts': [dict(BOUND, state='deleted')]},
    {'outcome': 'ok', 'accounts': [dict(BOUND, bound_at='2026-12-01 02:00')]},
    {'outcome': 'ok', 'accounts': [dict(BOUND, methods=[BOUND['methods'][0]] * 2)]},
    {'outcome': 'ok', 'accounts': [dict(BOUND, methods=[dict(BOUND['methods'][0], provider='wechat')])]},
    {'outcome': 'ok', 'accounts': [BOUND, BOUND]},
    {'outcome': 'ok', 'accounts': [dict(BOUND, account=f'{index:012x}') for index in range(257)]},
    {'outcome': 'ok', 'accounts': [], 'extra': 1},
    b'{"outcome":"ok","outcome":"ok","accounts":[]}\n',
    b'{"outcome":"ok","accounts":[]}',
    b'not json\n',
])
def test_client_refuses_any_unexpected_answer(cj, reply):
    cj.reply = lambda request: reply
    with pytest.raises(SigninAdminUnavailable):
        SigninAdminClient(cj.path).accounts('admin')


def test_client_refuses_an_unexpected_lookup_answer_and_a_missing_socket(cj, tmp_path):
    for reply in ({'outcome': 'ok', 'account': 'short'}, {'outcome': 'ok', 'accounts': []},
                  {'outcome': 'ok', 'account': None, 'extra': 1}):
        cj.reply = lambda request, reply=reply: reply
        with pytest.raises(SigninAdminUnavailable):
            SigninAdminClient(cj.path).lookup('admin', EMAIL)
    with pytest.raises(SigninAdminUnavailable):
        SigninAdminClient(Path('/tmp/missing-signin-admin/admin.sock')).accounts('admin')
    for value in ('relative/admin.sock', '/run/g2c-signin-admin/other.sock'):
        with pytest.raises(RuntimeError):
            socket_path(value)


def test_live_page_shows_numbers_states_methods_and_times_but_never_an_email(cj, auth):
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        assert browser.get('/admin/beta-users').status_code == 401
        authenticate(browser, auth, 'operator')
        assert browser.get('/admin/beta-users').status_code == 403
        assert cj.requests == []  # nothing reaches CJ before the administrator check
        authenticate(browser, auth)
        page = browser.get('/admin/beta-users')
        assert page.status_code == 200 and page.headers['cache-control'] == 'no-store'
        text = page.text
        for account in ('a1b2c3d4e5f6', '0000aaaa1111', 'ffffeeeedddd', '9999888877aa'):
            assert account in text
        assert 'Apple · 最近登录 <time>2026-12-07 17:15</time>' in text and '邮箱 · 最近登录 —' in text
        assert '已停用 <time>2026-12-06 08:00</time>' in text and '退役于 <time>2026-12-03 08:00</time>' in text
        assert '即时查询' in text and '按邮箱查账号' in text and '一小时后失效' not in text
        assert EMAIL not in text and 'digest' not in text
        assert cj.requests == [{'op': 'accounts', 'staff': 'admin', 'version': 'SIGNIN-ADMIN.1'}]
        retired = browser.get('/admin/beta-users?state=retired').text
        assert 'ffffeeeedddd' in retired and 'a1b2c3d4e5f6' not in retired
    views = [event for event in auth.store.audit_events() if event.action is AuditAction.VIEW]
    assert len(views) == 2 and all(event.actor == 'admin' for event in views)


def test_live_page_shows_nothing_when_cj_refuses(cj, auth):
    cj.reply = lambda request: {'outcome': 'unavailable'}
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        page = browser.get('/admin/beta-users')
        assert page.status_code == 200 and '登录库暂时查不到' in page.text and '<tbody>' not in page.text


def lookup(browser, csrf, email=EMAIL, origin=ORIGIN):
    return browser.post('/admin/beta-users/lookup', headers={'Origin': origin}, data={'csrf': csrf, 'email': email})


def lookups(auth):
    return [event for event in auth.store.audit_events() if event.action is AuditAction.SIGNIN_USER_LOOKUP]


def test_lookup_answers_the_account_and_both_sides_audit_without_the_address(cj, auth):
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        operator = authenticate(browser, auth, 'operator')
        assert lookup(browser, operator).status_code == 403
        csrf = authenticate(browser, auth)
        assert lookup(browser, 'invalid').status_code == 403
        assert lookup(browser, csrf, origin=BETA_ORIGIN).status_code == 403
        assert cj.requests == []
        cj.reply = lambda request: ({'outcome': 'ok', 'account': 'a1b2c3d4e5f6'} if request['op'] == 'lookup'
                                    else {'outcome': 'ok', 'accounts': [BOUND]})
        hit = lookup(browser, csrf)
        assert hit.status_code == 200 and '这个邮箱对应账号 <code>a1b2c3d4e5f6</code>' in hit.text
        assert EMAIL not in hit.text
        cj.reply = lambda request: ({'outcome': 'ok', 'account': None} if request['op'] == 'lookup'
                                    else {'outcome': 'ok', 'accounts': [BOUND]})
        miss = lookup(browser, csrf)
        assert miss.status_code == 200 and '没有账号验证过这个邮箱' in miss.text and EMAIL not in miss.text
        cj.reply = lambda request: {'outcome': 'invalid'} if request['op'] == 'lookup' else {'outcome': 'ok', 'accounts': []}
        assert lookup(browser, csrf, 'not an address').status_code == 400
        cj.reply = lambda request: {'outcome': 'unavailable'}
        assert lookup(browser, csrf).status_code == 503
        sent = len(cj.requests)
        assert lookup(browser, csrf, 'x' * 255).status_code == 400 and len(cj.requests) == sent + 1  # list only
    events = lookups(auth)
    assert [(event.result, event.signin_account) for event in events] == [
        (AuditResult.SUCCESS, 'a1b2c3d4e5f6'), (AuditResult.SUCCESS, None), (AuditResult.DENIED, None),
        (AuditResult.DENIED, None), (AuditResult.DENIED, None)]
    assert all(event.actor == 'admin' and event.signin_reason is None for event in events)
    assert EMAIL not in repr(auth.store.audit_events())
    assert [request['staff'] for request in cj.requests] == ['admin'] * len(cj.requests)


def test_lookup_is_rate_limited_per_administrator_before_reaching_cj(cj, auth):
    clock = [0.0]
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path),
                     signin_admin_rate=StaffRateLimit(2, 60.0, lambda: clock[0]))
    cj.reply = lambda request: ({'outcome': 'ok', 'account': None} if request['op'] == 'lookup'
                                else {'outcome': 'ok', 'accounts': []})
    with TestClient(app, base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        assert [lookup(browser, csrf).status_code for _ in range(3)] == [200, 200, 429]
        assert sum(request['op'] == 'lookup' for request in cj.requests) == 2
        clock[0] = 61.0
        assert lookup(browser, csrf).status_code == 200
    assert [event.result for event in lookups(auth)] == [AuditResult.SUCCESS, AuditResult.SUCCESS,
                                                         AuditResult.DENIED, AuditResult.SUCCESS]


def test_lookup_result_is_not_served_when_the_workbench_audit_fails(cj, auth, monkeypatch):
    cj.reply = lambda request: {'outcome': 'ok', 'account': 'a1b2c3d4e5f6'}
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as browser:
        csrf = authenticate(browser, auth)

        def refuse(event):
            raise RuntimeError('audit refused')
        monkeypatch.setattr(auth.store, 'append_audit', refuse)
        response = lookup(browser, csrf)
        assert response.status_code == 500 and 'a1b2c3d4e5f6' not in response.text


def test_lookup_route_is_absent_without_the_live_channel(auth):
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        assert lookup(browser, csrf).status_code == 404


def test_vercel_fragment_is_a_read_only_live_list(cj, auth):
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path), beta_frontend_origin=BETA_ORIGIN)
    with TestClient(app, base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        fragment = browser.get('/admin/beta-users/fragment', headers={'Origin': BETA_ORIGIN})
        assert fragment.status_code == 200 and 'a1b2c3d4e5f6' in fragment.text
        assert fragment.headers['access-control-allow-origin'] == BETA_ORIGIN
        assert '<form method="post"' not in fragment.text and '按邮箱查账号</h2>' not in fragment.text
        assert f'href="{ORIGIN}/admin/beta-users"' in fragment.text


def test_production_reads_the_socket_only_from_its_variable(monkeypatch):
    seen = {}
    monkeypatch.setattr(production, 'create_app', lambda auth, **kwargs: seen.update(kwargs) or object())
    monkeypatch.setattr(production, 'private_listener', lambda path: (_ for _ in ()).throw(SystemExit))
    monkeypatch.setattr(production, 'generate_demo_dataset', lambda: type('D', (), {'signals': (), 'workflow': None,
                                                                                     'cases': ()})())
    monkeypatch.setattr(production, 'CaseWorkspace', lambda *args: None)
    store = type('S', (), {'seed': lambda self, signals: None, 'check_ready': lambda self: None})()
    monkeypatch.setenv('JT_WORKBENCH_PUBLIC_HOST', 'jtadmin.go2china.space')
    monkeypatch.setenv('JT_WORKBENCH_HTTP_SOCKET', '/run/jt-workbench/http.sock')
    monkeypatch.delenv('JT_WORKBENCH_SIGNIN_ADMIN_SOCKET', raising=False)
    with pytest.raises(SystemExit):
        production.serve_workbench(store, None)
    assert seen['signin_admin'] is None
    monkeypatch.setenv('JT_WORKBENCH_SIGNIN_ADMIN_SOCKET', '/run/g2c-signin-admin/admin.sock')
    with pytest.raises(SystemExit):
        production.serve_workbench(store, None)
    assert isinstance(seen['signin_admin'], SigninAdminClient)
    monkeypatch.setenv('JT_WORKBENCH_SIGNIN_ADMIN_SOCKET', '/run/g2c-signin-admin/other.sock')
    with pytest.raises(RuntimeError):
        production.serve_workbench(store, None)


def test_overlay_mounts_the_socket_directory_read_only():
    text = (Path(__file__).resolve().parents[3] / 'deploy/hk/jt-workbench/compose.signin-admin.yaml').read_text()
    assert 'JT_WORKBENCH_SIGNIN_ADMIN_SOCKET: /run/g2c-signin-admin/admin.sock' in text
    assert 'source: /srv/g2c-beta/signin-admin-socket' in text and 'read_only: true' in text
    settings = [line for line in text.splitlines() if not line.lstrip().startswith('#')]
    assert 'create_host_path: false' in text and not any('CJ_' in line for line in settings)


def test_socket_connect_needs_no_write_to_the_mount(cj):
    # The workbench connects; it never binds, unlinks or writes anything in the shared directory.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.connect(str(cj.path))


def test_real_cj_socket_server_and_this_client_speak_the_same_protocol():
    # deploy/hk/signin_admin.py is the server the CJ worker runs; only the database side is replaced here.
    from deploy.hk import signin_admin as cj_socket

    class Admin:
        def accounts(self, staff):
            assert staff == 'admin'
            return [BOUND, RETIRED]

        def lookup(self, staff, email):
            if '@' not in email:
                raise ValueError('address')
            return 'a1b2c3d4e5f6' if email == EMAIL else None

    root = Path(tempfile.mkdtemp(prefix='wsr', dir='/tmp'))
    try:
        root.chmod(0o750)
        path = root / 'admin.sock'
        with cj_socket.admin_socket(path=path, admin=Admin()):
            client = SigninAdminClient(path)
            assert [item.account for item in client.accounts('admin')] == ['a1b2c3d4e5f6', 'ffffeeeedddd']
            assert client.lookup('admin', EMAIL) == 'a1b2c3d4e5f6'
            assert client.lookup('admin', 'other@example.test') is None
            with pytest.raises(InvalidEmail):
                client.lookup('admin', 'not an address')
    finally:
        shutil.rmtree(root)
