from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import builtins
import json

from fastapi.testclient import TestClient
import pytest

from cj_auth.beta_roster import BATCH_VERSION, SNAPSHOT_VERSION, BetaSnapshot, EnrollmentBatch, prepare_allowlist
from cj_auth.formal_signin import Configuration, FormalSignin
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.security import PasswordHash
from jt.workbench.store import Account, AuditAction, MemoryStore, Role


ORIGIN = 'https://127.0.0.1:8443'
BETA_ORIGIN = 'https://beta-admin.go2china.space'
PASSWORD = 'synthetic beta workbench password'
SUBJECT = 'm4-synthetic-demo-0123456789ab'
EMAIL = 'traveller@example.test'
NOW = datetime(2026, 12, 7, 8, 30, tzinfo=UTC)


def write_snapshot(path, captured_at, **extra):
    user = {'subject': SUBJECT, 'state': 'bound', **extra}
    path.write_text(json.dumps({'version': SNAPSHOT_VERSION, 'captured_at': captured_at.isoformat(), 'users': [user]}))
    path.chmod(0o640)


@pytest.fixture
def workspace(tmp_path):
    store = MemoryStore()
    auth = Auth(store, clock=NOW.timestamp, monotonic=NOW.timestamp)
    auth.bootstrap_admin('admin', PASSWORD)
    store.save_account(Account('operator', Role.OPERATOR, PasswordHash.make(PASSWORD)))
    path = tmp_path / 'users.json'
    write_snapshot(path, NOW)
    return auth, path


def authenticate(browser, auth, username='admin'):
    token = auth.login(username, PASSWORD)
    browser.cookies.set(SESSION_COOKIE, token)
    return auth.require_session(token).csrf


def test_beta_page_requires_admin_and_renders_the_real_projection_shape(workspace):
    auth, path = workspace
    app = create_app(auth, beta_snapshot=path)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        assert browser.get('/admin/beta-users').status_code == 401
        operator_csrf = authenticate(browser, auth, 'operator')
        assert browser.get('/admin/beta-users').status_code == 403
        assert browser.post('/admin/beta-users/intake', headers={'Origin': ORIGIN},
                            data={'csrf': operator_csrf, 'emails': EMAIL}).status_code == 403
        authenticate(browser, auth)
        page = browser.get('/admin/beta-users')
        assert page.status_code == 200
        assert page.headers['cache-control'] == 'no-store'
        assert SUBJECT in page.text and '已绑定' in page.text and '一小时后失效' in page.text
        assert EMAIL not in page.text and 'identity_digest' not in page.text
        assert '登录方式' not in page.text and '最近登录' not in page.text
        retired = browser.get('/admin/beta-users?state=retired')
        assert SUBJECT not in retired.text and '没有符合条件的账号' in retired.text


def test_intake_download_is_audited_and_does_not_admit_users(workspace):
    auth, path = workspace
    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        token = authenticate(browser, auth)
        url = '/admin/beta-users/intake'
        text = EMAIL.upper() + '\n' + EMAIL
        assert browser.post(url, headers={'Origin': 'https://unrelated.test'},
                            data={'csrf': token, 'emails': text}).status_code == 403
        assert browser.post(url, headers={'Origin': ORIGIN},
                            data={'csrf': 'invalid', 'emails': text}).status_code == 403
        views = sum(event.action is AuditAction.VIEW for event in auth.store.audit_events())
        bad = browser.post(url, headers={'Origin': ORIGIN},
                           data={'csrf': token, 'emails': f'a,{EMAIL}'})
        assert bad.status_code == 400 and EMAIL not in bad.text
        # The refusal shows the list again, so it is also a view (#1883 P2 review P3-1).
        assert sum(event.action is AuditAction.VIEW for event in auth.store.audit_events()) == views + 1
        result = browser.post(url, headers={'Origin': ORIGIN}, data={'csrf': token, 'emails': text})
        assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
        assert result.json() == {'version': BATCH_VERSION, 'emails': [EMAIL]}
        assert 'attachment;' in result.headers['content-disposition']
        assert SUBJECT in browser.get('/admin/beta-users').text
        downloads = [event for event in auth.store.audit_events() if event.action is AuditAction.BETA_ROSTER_EXPORT]
        assert [(event.actor, event.result.value) for event in downloads] == [('admin', 'denied'), ('admin', 'success')]
        assert not any(event.action is AuditAction.EXPORT for event in auth.store.audit_events())
        assert '下载外测名单' in browser.get('/admin/audit').text
        assert EMAIL not in repr(auth.store.audit_events())


@pytest.mark.parametrize('broken', ('missing', 'malformed', 'unsafe'))
def test_invalid_snapshot_fails_closed_without_fabricating_accounts(workspace, broken):
    auth, path = workspace
    if broken == 'unsafe':
        path.chmod(0o666)
    elif broken == 'missing':
        path = path.with_name('missing.json')
    else:
        path.write_text(path.read_text().replace('"state":', '"email": "private", "state":'))
    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        page = browser.get('/admin/beta-users')
        assert page.status_code == 200 and '登录库快照暂不可用' in page.text
        assert SUBJECT not in page.text and 'private' not in page.text


@pytest.mark.parametrize('field', (
    {'providers': ['apple']}, {'bound_at': NOW.isoformat()}, {'last_signin_at': NOW.isoformat()},
))
def test_snapshot_with_fields_erased_with_the_account_is_refused(workspace, field):
    # storage-registry business/signin-identities: methods and sign-in times go with the account, so a file
    # that outlives it may hold only the pool number and state. Older files that carried them are not shown.
    auth, path = workspace
    write_snapshot(path, NOW, **field)
    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        page = browser.get('/admin/beta-users')
        assert '登录库快照暂不可用' in page.text and SUBJECT not in page.text
    old_version = json.loads(path.read_text().replace(SNAPSHOT_VERSION, 'G2C-beta-users.1'))
    old_version['users'][0].pop(next(iter(field)))
    path.write_text(json.dumps(old_version))
    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        assert SUBJECT not in browser.get('/admin/beta-users').text


def test_projection_model_holds_only_pool_number_and_state():
    assert set(BetaSnapshot.model_fields['users'].annotation.__args__[0].model_fields) == {'subject', 'state'}


@pytest.mark.parametrize('captured_at, shown', (
    (NOW, True),
    (NOW - timedelta(hours=1), True),
    (NOW - timedelta(hours=1, seconds=1), False),
    (NOW - timedelta(days=30), False),
    (NOW + timedelta(seconds=1), False),
    (NOW + timedelta(days=1), False),
))
def test_stale_or_future_snapshot_is_not_rendered(workspace, captured_at, shown):
    auth, path = workspace
    write_snapshot(path, captured_at)
    app = create_app(auth, beta_snapshot=path, beta_frontend_origin=BETA_ORIGIN)
    with TestClient(app, base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        for response in (browser.get('/admin/beta-users'),
                         browser.get('/admin/beta-users/fragment', headers={'Origin': BETA_ORIGIN})):
            assert response.status_code == 200
            assert (SUBJECT in response.text) is shown
            assert ('已超过一小时或时间异常' in response.text) is not shown
            assert ('<dl class="beta-metrics"' in response.text) is shown


class TransactionClockStore(MemoryStore):
    """Like PostgresStore: the clock is read from the database, so only inside locked()."""

    def __init__(self):
        super().__init__()
        self.depth = 0

    @contextmanager
    def locked(self):
        with super().locked():
            self.depth += 1
            try:
                yield
            finally:
                self.depth -= 1

    def clock(self):
        if not self.depth:
            raise LookupError('workbench_transaction')
        return NOW.timestamp()


def test_production_style_clock_is_read_inside_the_transaction(tmp_path):
    store = TransactionClockStore()
    auth = Auth(store, clock=store.clock, monotonic=NOW.timestamp)
    with store.locked():
        auth.bootstrap_admin('admin', PASSWORD)
    path = tmp_path / 'users.json'
    write_snapshot(path, NOW)
    app = create_app(auth, beta_snapshot=path, beta_frontend_origin=BETA_ORIGIN)
    with TestClient(app, base_url=ORIGIN) as browser:
        with store.locked():
            token = auth.login('admin', PASSWORD)
            csrf = auth.require_session(token).csrf
        browser.cookies.set(SESSION_COOKIE, token)
        page = browser.get('/admin/beta-users')
        assert page.status_code == 200 and SUBJECT in page.text
        fragment = browser.get('/admin/beta-users/fragment', headers={'Origin': BETA_ORIGIN})
        assert fragment.status_code == 200 and SUBJECT in fragment.text
        invalid = browser.post('/admin/beta-users/intake', headers={'Origin': ORIGIN},
                               data={'csrf': csrf, 'emails': 'not an address'})
        assert invalid.status_code == 400 and SUBJECT in invalid.text
        download = browser.post('/admin/beta-users/intake', headers={'Origin': ORIGIN},
                                data={'csrf': csrf, 'emails': EMAIL})
        assert download.status_code == 200 and download.json()['emails'] == [EMAIL]


def test_runtime_image_without_the_signin_projection_refuses_intake_cleanly(workspace, monkeypatch):
    auth, path = workspace
    real_import = builtins.__import__

    def no_projection(name, *args, **kwargs):
        if name == 'cj_auth.beta_roster':
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        monkeypatch.setattr(builtins, '__import__', no_projection)
        assert '登录库快照暂不可用' in browser.get('/admin/beta-users').text
        refused = browser.post('/admin/beta-users/intake', headers={'Origin': ORIGIN},
                               data={'csrf': csrf, 'emails': EMAIL})
        assert refused.status_code == 503 and EMAIL not in refused.text


def test_unconfigured_workbench_disables_intake(workspace):
    auth, _ = workspace
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        assert '配置后可录入邮箱' in browser.get('/admin/beta-users').text
        assert browser.post('/admin/beta-users/intake', headers={'Origin': ORIGIN},
                            data={'csrf': csrf, 'emails': EMAIL}).status_code == 503


def test_vercel_frontend_uses_existing_admin_session_and_exact_origin(workspace):
    auth, path = workspace
    app = create_app(auth, beta_snapshot=path, beta_frontend_origin=BETA_ORIGIN)
    fragment = '/admin/beta-users/fragment'
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as browser:
        anonymous = browser.get(fragment, headers={'Origin': BETA_ORIGIN})
        assert anonymous.status_code == 401 and SUBJECT not in anonymous.text
        assert anonymous.headers['access-control-allow-origin'] == BETA_ORIGIN
        assert anonymous.headers['access-control-allow-credentials'] == 'true'
        authenticate(browser, auth, 'operator')
        assert browser.get(fragment, headers={'Origin': BETA_ORIGIN}).status_code == 403

        csrf = authenticate(browser, auth)
        elsewhere = browser.get(fragment, headers={'Origin': 'https://elsewhere.go2china.space'})
        assert elsewhere.status_code == 404 and 'access-control-allow-origin' not in elsewhere.headers
        assert elsewhere.headers['vary'] == 'Origin'
        result = browser.get(fragment, headers={'Origin': BETA_ORIGIN})
        assert result.status_code == 200 and SUBJECT in result.text and EMAIL not in result.text
        assert result.headers['vary'] == 'Origin' and result.headers['cache-control'] == 'no-store'
        # #1883 P2: the shell is read-only. No form reaches it; it links to the workbench page instead.
        assert '<form method="post"' not in result.text and 'csrf' not in result.text
        assert f'href="{ORIGIN}/admin/beta-users"' in result.text

        intake = '/admin/beta-users/intake'
        for origin in (BETA_ORIGIN, 'https://elsewhere.go2china.space'):
            assert browser.post(intake, headers={'Origin': origin},
                                data={'csrf': csrf, 'emails': EMAIL}).status_code == 403
        download = browser.post(intake, headers={'Origin': ORIGIN}, data={'csrf': csrf, 'emails': EMAIL})
        assert download.status_code == 200 and download.json()['emails'] == [EMAIL]
        assert browser.post('/admin/accounts/create', headers={'Origin': BETA_ORIGIN},
                            data={'csrf': csrf, 'username': 'unwanted', 'role': 'admin',
                                  'password': PASSWORD, 'confirm': PASSWORD}).status_code == 403


def test_vercel_fragment_stays_disabled_without_an_approved_origin(workspace):
    auth, path = workspace
    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        response = browser.get('/admin/beta-users/fragment', headers={'Origin': BETA_ORIGIN})
        assert response.status_code == 404 and 'access-control-allow-origin' not in response.headers
    with pytest.raises(ValueError, match='same-site'):
        create_app(auth, beta_snapshot=path, beta_frontend_origin='https://beta-admin.vercel.app')


def test_prepared_batch_uses_the_same_digest_as_actual_signin():
    key = b'i' * 32
    signer = FormalSignin(Configuration((), 'closed', frozenset(), key, b'c' * 32, {}), None, None)
    prior = signer.email_digest('existing@example.test')
    batch = EnrollmentBatch(version=BATCH_VERSION, emails=(EMAIL.upper(), EMAIL))
    desired = prepare_allowlist(key, [prior], batch)
    assert set(desired) == {prior, signer.email_digest(EMAIL)}
    assert EMAIL not in repr(desired)
    with pytest.raises(ValueError, match='allowance exceeded'):
        prepare_allowlist(key, [f'{index:064x}' for index in range(50)], batch)
