"""s-signin-smoke.py renew (coordinator 12-08: JT runs it in step 3; C9 review of runbook v4.3).

Nothing here reaches Hong Kong: every answer is scripted. The checks are that the flow asks for what it needs in order,
sends each session only in the Authorization header of a renewal, judges the floor with the newest token of the first
session, and never prints an address, a code, a password or a token."""
import json
from pathlib import Path
import runpy
from urllib.request import Request

import pytest

from deploy.hk import demo_login, formal_signin

ROOT = Path(__file__).resolve().parents[2]
SMOKE = runpy.run_path(str(ROOT / 'deploy/release-tools/s-signin-smoke.py'), run_name='not_main')

EMAIL_ADDRESS = 'jt-test-fixture@example.com'
CODES = ['135790', '246801']
PASSWORDS = ['FixtureOnly-Passw0rd-1', 'FixtureOnly-Passw0rd-2', 'FixtureOnly-Passw0rd-3']
T1, T1R, T2, T2R = ('tok-first-' + 'a' * 30, 'tok-first-renewed-' + 'b' * 30, 'tok-second-' + 'c' * 30,
                    'tok-second-renewed-' + 'd' * 30)
SECRETS = [EMAIL_ADDRESS, *CODES, *PASSWORDS, T1, T1R, T2, T2R]


def session(token):
    return 200, {'version': SMOKE['SESSION'], 'access_token': token, 'subject': 'm4-synthetic-demo-abcdefabcdef',
                 'expires_at': '2026-12-08T12:00:00Z'}


DENIED = (401, {'error': {'code': 'DEMO_SESSION_DENIED'}})
CHALLENGE = (202, {'version': SMOKE['EMAIL'], 'challenge_id': 'c' * 22, 'expires_at': 'x'})
REJECTED = (400, {'error': {'code': 'ACCOUNT_PASSWORD_REJECTED'}, 'password_rule': 'too_common'})


class Server:
    """Answers like Hong Kong would, from a table keyed by (route, method or token)."""

    def __init__(self, renewals=None, setups=None, signin=None):
        self.log = []
        self.renewals = renewals or {T1: session(T1R), T1R: DENIED, T2: session(T2R)}
        self.setups = list(setups or [session(T2)])
        self.signin = signin or session(T1)

    def __call__(self, route, body=None, token=None):
        self.log.append((route, (body or {}).get('method'), token))
        if route == '/v2/account-email-challenges':
            assert body == {'version': SMOKE['EMAIL'], 'email': EMAIL_ADDRESS, 'language': 'zh'} and token is None
            return CHALLENGE
        if route == '/v2/account-sessions':
            assert token is None
            if body['method'] == 'email':
                assert body == {'version': SMOKE['SIGNIN'], 'method': 'email', 'challenge_id': 'c' * 22, 'code': CODES[0]}
                return self.signin
            assert body['method'] == 'password-setup' and body['code'] == CODES[1] and body['password'] in PASSWORDS
            return self.setups.pop(0)
        assert route == SMOKE['RENEW_ROUTE'] and body == {'version': SMOKE['RENEW']}
        return self.renewals[token]


def typed():
    answers = {'email': [EMAIL_ADDRESS], 'code': list(CODES), 'password': list(PASSWORDS)}
    asked = []

    def ask(kind):
        asked.append(kind)
        return answers[kind].pop(0)
    return ask, asked


def run(server, capsys):
    ask, asked = typed()
    code = SMOKE['main'](['renew'], call=server, ask=ask)
    out = capsys.readouterr()
    for secret in SECRETS:
        assert secret not in out.out and secret not in out.err
    lines = [json.loads(line) for line in out.out.splitlines()]
    for line in lines[:-1]:
        assert set(line) <= {'check', 'ok', 'status', 'code', 'ms', 'rule'}
    return code, lines, asked, out.err


def test_constants_follow_the_code():
    assert SMOKE['SESSION'] == formal_signin.SESSION_VERSION
    assert SMOKE['RENEW'] == demo_login.RENEW_VERSION
    assert "@app.post('" + SMOKE['RENEW_ROUTE'] + "')" in (ROOT / 'deploy/hk/demo_login.py').read_text()


def test_renew_passes_and_judges_the_floor_with_the_newest_old_token(capsys):
    server = Server()
    code, lines, asked, err = run(server, capsys)
    assert code == 0 and lines[-1] == {'result': 'PASS'}
    assert [l['check'] for l in lines[:-1]] == ['code request', 'sign in', 'renew', 'code request for password-setup',
                                                'password setup', 'older session refused', 'new session renews']
    assert all(l['ok'] is True and type(l['ms']) is int for l in lines[:-1])
    assert asked == ['email', 'code', 'code', 'password']
    renewals = [token for route, _, token in server.log if route == SMOKE['RENEW_ROUTE']]
    assert renewals == [T1, T1R, T2]
    assert '其他所有设备' in err


def test_a_rejected_password_asks_again_with_the_same_code(capsys):
    server = Server(setups=[REJECTED, session(T2)])
    code, lines, asked, _ = run(server, capsys)
    assert code == 0 and asked == ['email', 'code', 'code', 'password', 'password']
    assert {'check': 'password rule', 'ok': None, 'status': 400, 'rule': 'too_common', 'ms': lines[4]['ms']} == lines[4]


def test_three_rejected_passwords_fail(capsys):
    server = Server(setups=[REJECTED, REJECTED, REJECTED])
    code, lines, _, _ = run(server, capsys)
    assert code == 1 and lines[-2]['check'] == 'password setup' and lines[-2]['ok'] is False
    assert not any(route == SMOKE['RENEW_ROUTE'] and token in (T1R, T2) for route, _, token in server.log)


@pytest.mark.parametrize('renewals,failed', [
    ({T1: session(T1R), T1R: session('tok-x' + 'e' * 30), T2: session(T2R)}, 'older session refused'),  # floor not raised
    ({T1: session(T1R), T1R: DENIED, T2: DENIED}, 'new session renews'),
    ({T1: session(T1), T1R: DENIED, T2: session(T2R)}, 'renew'),  # the same token back is no renewal
    ({T1: (401, {'error': {'code': 'DEMO_SESSION_DENIED'}})}, 'renew'),
])
def test_renew_fails_on_the_wrong_answer(renewals, failed, capsys):
    code, lines, _, _ = run(Server(renewals=renewals), capsys)
    assert code == 1 and lines[-1] == {'result': 'FAIL'}
    assert [l['check'] for l in lines[:-1] if l['ok'] is False] == [failed]


def test_a_throttled_sign_in_stops_there(capsys):
    server = Server(signin=(SMOKE['THROTTLED'], None))
    code, lines, asked, _ = run(server, capsys)
    assert code == 3 and lines[-1] == {'result': 'THROTTLED'} and asked == ['email', 'code']
    assert [route for route, _, _ in server.log] == ['/v2/account-email-challenges', '/v2/account-sessions']


def test_renew_needs_a_terminal_and_asks_nothing_otherwise(monkeypatch):
    calls = []
    monkeypatch.setattr('sys.stdin.isatty', lambda: False, raising=False)
    with pytest.raises(SystemExit):
        SMOKE['main'](['renew'], call=lambda *a, **k: calls.append(a))
    assert calls == []


@pytest.mark.parametrize('argv', [['renew', 'x'], ['renew', 'email'], ['Renew']])
def test_renew_takes_no_argument(argv):
    with pytest.raises(SystemExit):
        SMOKE['parse'](argv)


def test_the_token_goes_only_in_the_authorization_header():
    sent = []

    class Opener:
        def open(self, request, timeout):
            assert isinstance(request, Request)
            sent.append(request)
            raise OSError('stop')

    status, value = SMOKE['call'](SMOKE['RENEW_ROUTE'], {'version': SMOKE['RENEW']}, opener=Opener(), token=T1)
    assert status == 'transport OSError' and value is None
    request = sent[0]
    assert request.get_header('Authorization') == 'Bearer ' + T1
    assert T1 not in request.data.decode() and T1 not in request.full_url
    SMOKE['call']('/v2/account-signin-options', opener=Opener())
    assert sent[1].get_header('Authorization') is None
