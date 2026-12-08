"""Formal sign-in accounts over the CJ staff admin socket (#1883 user admin P2 read, P3 writes)."""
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
    b'[' * 200000 + b']' * 200000 + b'\n',  # deeply nested: RecursionError inside json, still "unavailable"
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


def test_client_only_connects_and_never_writes_to_the_mount():
    # The mount is read-only (overlay test above); connect() to a socket needs no write to it. The client never
    # binds, unlinks or creates anything there.
    source = (Path(__file__).resolve().parents[1] / 'signin_admin.py').read_text()
    assert '.connect(' in source
    assert not any(call in source for call in ('.bind(', 'unlink', 'mkdir', 'open(', 'write_text'))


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


# P3: end sessions, suspend, resume (CJ migration 0067).
REASON = '测试者报告手机丢失'


def writes_answer(outcome='ok'):
    return lambda request: ({'outcome': outcome} if request['op'] in ('revoke_sessions', 'suspend', 'resume')
                            else {'outcome': 'ok', 'accounts': [BOUND, SUSPENDED]})


def act(browser, csrf, action='suspend', account='a1b2c3d4e5f6', confirm=None, reason=REASON, origin=ORIGIN):
    return browser.post('/admin/beta-users/account', headers={'Origin': origin}, data={
        'csrf': csrf, 'action': action, 'account': account, 'confirm': account if confirm is None else confirm,
        'reason': reason})


def changes(auth):
    kinds = (AuditAction.SIGNIN_SESSIONS_REVOKED, AuditAction.SIGNIN_ACCOUNT_SUSPENDED, AuditAction.SIGNIN_ACCOUNT_RESUMED)
    return [(event.action, event.result, event.signin_account, event.signin_reason)
            for event in auth.store.audit_events() if event.action in kinds]


def test_client_sends_each_write_and_reads_applied_or_conflict(cj):
    client = SigninAdminClient(cj.path)
    for op in ('revoke_sessions', 'suspend', 'resume'):
        cj.reply = lambda request: {'outcome': 'ok'}
        assert client.change('admin', op, 'a1b2c3d4e5f6') is True
        assert cj.requests[-1] == {'op': op, 'staff': 'admin', 'account': 'a1b2c3d4e5f6', 'version': 'SIGNIN-ADMIN.1'}
        cj.reply = lambda request: {'outcome': 'conflict'}
        assert client.change('admin', op, 'a1b2c3d4e5f6') is False
    for reply in ({'outcome': 'unavailable'}, {'outcome': 'invalid'}, {'outcome': 'ok', 'account': None},
                  {'outcome': 'conflict', 'detail': 'x'}, {'outcome': 'ok', 'accounts': []}):
        cj.reply = lambda request, reply=reply: reply
        with pytest.raises(SigninAdminUnavailable):
            client.change('admin', 'suspend', 'a1b2c3d4e5f6')
    cj.reply = lambda request: {'outcome': 'conflict'}  # a read never accepts "conflict"
    with pytest.raises(SigninAdminUnavailable):
        client.accounts('admin')
    sent = len(cj.requests)
    for op, account in (('delete', 'a1b2c3d4e5f6'), ('suspend', 'A1B2C3D4E5F6'), ('suspend', 'short')):
        with pytest.raises(ValueError):
            client.change('admin', op, account)
    assert len(cj.requests) == sent


def test_account_action_applies_and_both_sides_audit_with_the_reason(cj, auth):
    cj.reply = writes_answer()
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        csrf = authenticate(browser, auth)
        page = browser.get('/admin/beta-users').text
        assert 'action="/admin/beta-users/account"' in page and '再输一次账号 ID' in page
        assert '不会停用已经绑定的账号' in page
        for action, text in (('revoke_sessions', '已结束这个账号的全部会话'), ('suspend', '已停用这个账号'),
                             ('resume', '已恢复这个账号')):
            response = act(browser, csrf, action, reason=f'  {REASON}\n第二行  ')
            assert response.status_code == 200 and text in response.text, action
    ops = [request['op'] for request in cj.requests if request['op'] != 'accounts']
    assert ops == ['revoke_sessions', 'suspend', 'resume']
    reason = f'{REASON} 第二行'  # folded to one line
    assert changes(auth) == [
        (AuditAction.SIGNIN_SESSIONS_REVOKED, AuditResult.SUCCESS, 'a1b2c3d4e5f6', reason),
        (AuditAction.SIGNIN_ACCOUNT_SUSPENDED, AuditResult.SUCCESS, 'a1b2c3d4e5f6', reason),
        (AuditAction.SIGNIN_ACCOUNT_RESUMED, AuditResult.SUCCESS, 'a1b2c3d4e5f6', reason)]
    assert all(event.actor == 'admin' for event in auth.store.audit_events() if event.signin_account)


def test_account_action_refusals_reach_cj_only_when_the_form_is_complete(cj, auth):
    clock = [0.0]
    cj.reply = writes_answer()
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path),
                     signin_admin_rate=StaffRateLimit(2, 60.0, lambda: clock[0]))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        operator = authenticate(browser, auth, 'operator')
        assert act(browser, operator).status_code == 403
        csrf = authenticate(browser, auth)
        assert act(browser, 'invalid').status_code == 403
        assert act(browser, csrf, origin=BETA_ORIGIN).status_code == 403
        for action, account in (('delete', 'a1b2c3d4e5f6'), ('suspend', 'A1B2C3D4E5F6'), ('suspend', '')):
            assert act(browser, csrf, action, account).status_code == 400  # malformed form: no audit row possible
        assert cj.requests == []
        mismatch = act(browser, csrf, confirm='a1b2c3d4e5f7')
        assert mismatch.status_code == 400 and '两次输入的账号 ID 不一致' in mismatch.text
        for reason in ('', '   ', 'x' * 201, 'a\x07b'):
            refused = act(browser, csrf, reason=reason)
            assert refused.status_code == 400 and '请填写原因' in refused.text
        assert all(request['op'] == 'accounts' for request in cj.requests)  # no write reached CJ
        cj.reply = writes_answer('conflict')
        conflict = act(browser, csrf, 'resume')
        assert conflict.status_code == 409 and '没有改动' in conflict.text
        assert act(browser, csrf).status_code == 409  # second write this minute (still a conflict)
        limited = act(browser, csrf)
        assert limited.status_code == 429 and '操作太频繁' in limited.text
        clock[0] = 61.0
        cj.reply = lambda request: {'outcome': 'unavailable'}
        down = act(browser, csrf)
        assert down.status_code == 503 and '以刷新后的列表为准' in down.text
    events = changes(auth)
    assert [event[1] for event in events] == [AuditResult.DENIED] * 9
    assert events[0] == (AuditAction.SIGNIN_ACCOUNT_SUSPENDED, AuditResult.DENIED, 'a1b2c3d4e5f6', REASON)
    assert [event[3] for event in events[1:5]] == [None] * 4  # an invalid reason is not kept
    assert events[5][0] is AuditAction.SIGNIN_ACCOUNT_RESUMED
    assert sum(request['op'] == 'suspend' for request in cj.requests) == 2  # second suspend, then the outage


def test_account_action_page_is_not_served_when_the_workbench_audit_fails(cj, auth, monkeypatch):
    cj.reply = writes_answer()
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as browser:
        csrf = authenticate(browser, auth)

        def refuse(event):
            raise RuntimeError('audit refused')
        monkeypatch.setattr(auth.store, 'append_audit', refuse)
        response = act(browser, csrf)
        assert response.status_code == 500 and '已停用' not in response.text
    # The CJ side applied and audited it in its own transaction: documented residual (README, PR).
    assert [request['op'] for request in cj.requests] == ['suspend']


def test_account_action_route_is_absent_without_the_live_channel_and_the_fragment_has_no_form(cj, auth):
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        assert act(browser, csrf).status_code == 404
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path), beta_frontend_origin=BETA_ORIGIN)
    with TestClient(app, base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        fragment = browser.get('/admin/beta-users/fragment', headers={'Origin': BETA_ORIGIN}).text
        assert '/admin/beta-users/account' not in fragment and '账号操作</h2>' not in fragment


def test_audit_page_shows_the_account_and_the_reason(cj, auth):
    cj.reply = writes_answer()
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        act(browser, csrf)
        audit = browser.get('/admin/audit').text
    assert '停用正式账号' in audit and 'a1b2c3d4e5f6' in audit and REASON in audit


def test_real_cj_socket_server_answers_this_clients_writes():
    from cj_auth.signin_admin import Conflict
    from deploy.hk import signin_admin as cj_socket

    class Admin:
        def __init__(self):
            self.done = []

        def _write(self, op, staff, account):
            if account == 'c' * 12:
                raise Conflict('state')
            self.done.append((op, staff, account))
            return True

        def revoke_sessions(self, staff, account):
            return self._write('revoke_sessions', staff, account)

        def suspend(self, staff, account):
            return self._write('suspend', staff, account)

        def resume(self, staff, account):
            return self._write('resume', staff, account)

    root = Path(tempfile.mkdtemp(prefix='wsw', dir='/tmp'))
    admin = Admin()
    try:
        root.chmod(0o750)
        path = root / 'admin.sock'
        with cj_socket.admin_socket(path=path, admin=admin):
            client = SigninAdminClient(path)
            for op in ('revoke_sessions', 'suspend', 'resume'):
                assert client.change('admin', op, 'a1b2c3d4e5f6') is True
                assert client.change('admin', op, 'c' * 12) is False
    finally:
        shutil.rmtree(root)
    assert [op for op, _, _ in admin.done] == ['revoke_sessions', 'suspend', 'resume']


@pytest.mark.parametrize('kind', ('lookup', 'account'))
def test_session_ending_while_cj_answers_still_audits_but_shows_nothing(cj, auth, kind):
    # #2573 review P3-1: the CJ side has already acted; the workbench records it under the checked administrator.
    app = create_app(auth, signin_admin=SigninAdminClient(cj.path))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        csrf = authenticate(browser, auth)
        token = browser.cookies.get(SESSION_COOKIE)

        def reply(request):
            if request['op'] == 'accounts':
                return {'outcome': 'ok', 'accounts': [BOUND]}
            auth.logout(token, csrf)  # the session ends while CJ is answering
            return {'outcome': 'ok', 'account': 'a1b2c3d4e5f6'} if kind == 'lookup' else {'outcome': 'ok'}
        cj.reply = reply
        response = lookup(browser, csrf) if kind == 'lookup' else act(browser, csrf)
        assert response.status_code in (401, 403) and 'a1b2c3d4e5f6' not in response.text
    if kind == 'lookup':
        assert [(event.actor, event.result, event.signin_account) for event in lookups(auth)] == [
            ('admin', AuditResult.SUCCESS, 'a1b2c3d4e5f6')]
    else:
        assert changes(auth) == [(AuditAction.SIGNIN_ACCOUNT_SUSPENDED, AuditResult.SUCCESS, 'a1b2c3d4e5f6', REASON)]


def test_writes_wait_longer_than_reads():
    from jt.workbench import signin_admin as client_module
    assert client_module.WRITE_TIMEOUT >= 30 > client_module.TIMEOUT
