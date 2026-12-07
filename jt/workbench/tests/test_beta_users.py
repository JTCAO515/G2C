from datetime import UTC, datetime
import json

from fastapi.testclient import TestClient
import pytest

from cj_auth.beta_roster import BATCH_VERSION, EnrollmentBatch, prepare_allowlist
from cj_auth.formal_signin import Configuration, FormalSignin
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.security import PasswordHash
from jt.workbench.store import Account, AuditAction, MemoryStore, Role


ORIGIN = 'https://127.0.0.1:8443'
PASSWORD = 'synthetic beta workbench password'
SUBJECT = 'm4-synthetic-demo-0123456789ab'
EMAIL = 'traveller@example.test'


@pytest.fixture
def workspace(tmp_path):
    store = MemoryStore()
    now = datetime(2026, 12, 7, 8, 30, tzinfo=UTC)
    auth = Auth(store, clock=now.timestamp, monotonic=now.timestamp)
    auth.bootstrap_admin('admin', PASSWORD)
    store.save_account(Account('operator', Role.OPERATOR, PasswordHash.make(PASSWORD)))
    path = tmp_path / 'users.json'
    path.write_text(json.dumps({
        'version': 'G2C-beta-users.1', 'captured_at': now.isoformat(),
        'users': [{
            'subject': SUBJECT, 'state': 'bound', 'providers': ['apple', 'email'],
            'bound_at': now.isoformat(), 'last_signin_at': now.isoformat(),
        }],
    }))
    path.chmod(0o640)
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
        assert SUBJECT in page.text and 'Apple、邮箱' in page.text
        assert EMAIL not in page.text and 'identity_digest' not in page.text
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
        bad = browser.post(url, headers={'Origin': ORIGIN},
                           data={'csrf': token, 'emails': f'a,{EMAIL}'})
        assert bad.status_code == 400 and EMAIL not in bad.text
        result = browser.post(url, headers={'Origin': ORIGIN}, data={'csrf': token, 'emails': text})
        assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
        assert result.json() == {'version': BATCH_VERSION, 'emails': [EMAIL]}
        assert 'attachment;' in result.headers['content-disposition']
        assert SUBJECT in browser.get('/admin/beta-users').text
        assert any(event.action is AuditAction.EXPORT and event.actor == 'admin' for event in auth.store.audit_events())
        assert EMAIL not in repr(auth.store.audit_events())


@pytest.mark.parametrize('broken', ('missing', 'malformed', 'unsafe'))
def test_invalid_snapshot_fails_closed_without_fabricating_accounts(workspace, broken):
    auth, path = workspace
    if broken == 'unsafe':
        path.chmod(0o666)
    elif broken == 'missing':
        path = path.with_name('missing.json')
    else:
        path.write_text(path.read_text().replace('"providers":', '"email": "private", "providers":'))
    with TestClient(create_app(auth, beta_snapshot=path), base_url=ORIGIN) as browser:
        authenticate(browser, auth)
        page = browser.get('/admin/beta-users')
        assert page.status_code == 200 and '登录库快照暂不可用' in page.text
        assert SUBJECT not in page.text and 'private' not in page.text


def test_unconfigured_workbench_disables_intake(workspace):
    auth, _ = workspace
    with TestClient(create_app(auth), base_url=ORIGIN) as browser:
        csrf = authenticate(browser, auth)
        assert '配置后可录入邮箱' in browser.get('/admin/beta-users').text
        assert browser.post('/admin/beta-users/intake', headers={'Origin': ORIGIN},
                            data={'csrf': csrf, 'emails': EMAIL}).status_code == 503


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
