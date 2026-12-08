"""s-signin-smoke.py renew (coordinator 12-08: JT runs it in step 3; C9 review of runbook v4.3).

Nothing here reaches Hong Kong: every answer comes from a scripted server that behaves like the real one where it
matters (a token is a pure function of its claims, so a renewal in the same second returns the same token; the floor
refuses every session issued before password-setup). The checks are that the flow asks for what it needs in order,
sends each session only in the Authorization header of a renewal, shows the same older session accepted before and
refused after the floor moves, and never prints an address, a code, a password or a token."""
import json
from pathlib import Path
import runpy
from urllib.request import Request

import pytest

from deploy.hk import demo_login, formal_signin

ROOT = Path(__file__).resolve().parents[2]
SMOKE = runpy.run_path(str(ROOT / 'deploy/release-tools/s-signin-smoke.py'), run_name='not_main')

EMAIL_ADDRESS = 'jt-test-fixture@example.com'
CODES = ['135790', '246801', '975310', '864201', '112233']
PASSWORDS = ['FixtureOnly-Passw0rd-1', 'FixtureOnly-Passw0rd-2', 'FixtureOnly-Passw0rd-3']


def jwt(name):
    return 'eyJhbGciOiJSUzI1NiJ9.' + name + '.c2lnbmF0dXJl'


T1, T1R, T2, T2R = jwt('Zmlyc3Q'), jwt('Zmlyc3RyZW5ld2Vk'), jwt('c2Vjb25k'), jwt('c2Vjb25kcmVuZXdlZA')
SECRETS = [EMAIL_ADDRESS, *CODES, *PASSWORDS, T1, T1R, T2, T2R, 'Zmlyc3Q', 'c2Vjb25k']
DENIED_SESSION = (401, {'error': {'code': 'DEMO_SESSION_DENIED'}})
DENIED_SIGNIN = (401, {'error': {'code': 'ACCOUNT_SIGNIN_DENIED'}})
CHALLENGE = (202, {'version': SMOKE['EMAIL'], 'challenge_id': 'c' * 22, 'expires_at': 'x'})
REJECTED = (400, {'error': {'code': 'ACCOUNT_PASSWORD_REJECTED'}, 'password_rule': 'common'})


def session(token):
    return 200, {'version': SMOKE['SESSION'], 'access_token': token, 'subject': 'm4-synthetic-demo-abcdefabcdef',
                 'expires_at': '2026-12-08T12:00:00Z'}


class Server:
    """Hong Kong as far as renew can see it. `codes` / `setups` are the answers in order; anything else is right."""

    def __init__(self, *, challenges=None, signins=None, setups=None, renewals=None, floor_works=True):
        self.log, self.paused, self.floor = [], False, False
        self.challenges = list(challenges or [CHALLENGE, CHALLENGE])
        self.signins = list(signins or [session(T1)])
        self.setups = list(setups or [session(T2)])
        self.renewals = renewals or {}
        self.floor_works = floor_works

    def pause(self, seconds):
        assert seconds >= 1.1
        self.paused = True

    def __call__(self, route, body=None, token=None):
        self.log.append((route, (body or {}).get('method'), token))
        if route == '/v2/account-email-challenges':
            assert body == {'version': SMOKE['EMAIL'], 'email': EMAIL_ADDRESS, 'language': 'zh'} and token is None
            return self.challenges.pop(0)
        if route == '/v2/account-sessions':
            assert token is None and body['code'] in CODES and body['challenge_id'] == 'c' * 22
            if body['method'] == 'email':
                assert set(body) == {'version', 'method', 'challenge_id', 'code'}
                return self.signins.pop(0)
            assert body['method'] == 'password-setup' and body['password'] in PASSWORDS
            answer = self.setups.pop(0)
            self.floor = self.floor or answer[0] == 200
            return answer
        assert route == SMOKE['RENEW_ROUTE'] and body == {'version': SMOKE['RENEW']}
        if token in self.renewals:
            return self.renewals[token]
        if token == T1:
            return session(T1R if self.paused else T1)  # same second, same claims, same token
        if token == T1R:
            return DENIED_SESSION if self.floor and self.floor_works else session(jwt('b2xkZXI'))
        if token == T2:
            return session(T2R)
        return DENIED_SESSION


def typed():
    answers = {'email': [EMAIL_ADDRESS], 'code': list(CODES), 'password': list(PASSWORDS)}
    asked = []

    def ask(kind):
        asked.append(kind)
        return answers[kind].pop(0)
    return ask, asked


def run(server, capsys):
    ask, asked = typed()
    lines = []
    for name, ok, detail in SMOKE['renewal'](ask, server, pause=server.pause):
        lines.append(dict(check=name, ok=ok, **detail))
    out = capsys.readouterr()
    text = json.dumps(lines) + out.out + out.err
    for secret in SECRETS:
        assert secret not in text
    for line in lines:
        assert set(line) <= {'check', 'ok', 'status', 'code', 'ms', 'rule'}
    return lines, asked


def failed(lines):
    return [l['check'] for l in lines if l['ok'] is False]


def test_constants_follow_the_code():
    assert SMOKE['SESSION'] == formal_signin.SESSION_VERSION
    assert SMOKE['RENEW'] == demo_login.RENEW_VERSION
    assert "@app.post('" + SMOKE['RENEW_ROUTE'] + "')" in (ROOT / 'deploy/hk/demo_login.py').read_text()
    assert 'common' in formal_signin.PASSWORD_RULES


def test_renew_passes_with_the_same_older_session_accepted_then_refused(capsys):
    server = Server()
    lines, asked = run(server, capsys)
    assert [l['check'] for l in lines] == ['code request', 'sign in', 'renew', 'code request for password-setup',
                                           'older session renews before password-setup', 'password setup',
                                           'older session refused', 'new session renews']
    assert all(l['ok'] is True and type(l['ms']) is int for l in lines)
    assert asked == ['email', 'code', 'code', 'password']
    renewals = [token for route, _, token in server.log if route == SMOKE['RENEW_ROUTE']]
    assert renewals == [T1, T1R, T1R, T2]


def test_the_first_renewal_waits_past_the_second_of_the_sign_in(capsys):
    server = Server()
    server.pause = lambda seconds: None  # no pause: the server answers with the very same token
    lines, _ = run(server, capsys)
    assert failed(lines) == ['renew'] and len(lines) == 3


def test_main_waits_with_the_real_sleep_by_default():
    import inspect
    import time
    assert inspect.signature(SMOKE['renewal']).parameters['pause'].default is time.sleep
    assert SMOKE['PAUSE'] >= 1.1


@pytest.mark.parametrize('setups,asked_more,rule_lines', [
    ([REJECTED, session(T2)], ['password'], 1),
    ([DENIED_SIGNIN, session(T2)], ['code'], 0),
    ([REJECTED, DENIED_SIGNIN, session(T2)], ['password', 'code'], 1),
])
def test_password_setup_may_be_retried(setups, asked_more, rule_lines, capsys):
    lines, asked = run(Server(setups=setups), capsys)
    assert failed(lines) == [] and lines[-1]['check'] == 'new session renews'
    assert asked == ['email', 'code', 'code', 'password'] + asked_more
    rules = [l for l in lines if l['check'].startswith('password rule')]
    assert len(rules) == rule_lines and all(l['rule'] == 'common' and l['ok'] is None for l in rules)


def test_three_refused_passwords_fail(capsys):
    lines, _ = run(Server(setups=[REJECTED, REJECTED, REJECTED]), capsys)
    assert failed(lines) == ['password setup']
    assert not any(l['check'] == 'older session refused' for l in lines)


def test_a_refused_sign_in_code_may_be_typed_again_up_to_three_times(capsys):
    lines, asked = run(Server(signins=[DENIED_SIGNIN, session(T1)]), capsys)
    assert failed(lines) == [] and asked[:3] == ['email', 'code', 'code']
    lines, _ = run(Server(signins=[DENIED_SIGNIN, DENIED_SIGNIN, DENIED_SIGNIN]), capsys)
    assert failed(lines) == ['sign in'] and [l['ok'] for l in lines] == [True, None, None, False]


@pytest.mark.parametrize('server,where', [
    (Server(floor_works=False), 'older session refused'),
    (Server(renewals={T2: DENIED_SESSION}), 'new session renews'),
    (Server(renewals={T1: DENIED_SESSION}), 'renew'),
    (Server(renewals={T1R: DENIED_SESSION}), 'older session renews before password-setup'),
    (Server(challenges=[(400, {'error': {'code': 'INVALID_INPUT'}})]), 'code request'),
    (Server(challenges=[CHALLENGE, (503, None)]), 'code request for password-setup'),
    (Server(signins=[session('not a jwt\r\nX: y')]), 'sign in'),
])
def test_renew_fails_on_the_wrong_answer(server, where, capsys):
    lines, _ = run(server, capsys)
    assert failed(lines) == [where]
    assert lines[-1]['check'] in (where, 'new session renews')  # the last two renewals are both reported


def test_throttled_steps_stop_there(capsys):
    throttled = (SMOKE['THROTTLED'], None)
    server = Server(signins=[throttled])
    ask, _ = typed()
    assert SMOKE['main'](['renew'], call=server, ask=ask) == 3
    assert [route for route, _, _ in server.log] == ['/v2/account-email-challenges', '/v2/account-sessions']
    server = Server(setups=[throttled])
    server.paused = True  # main sleeps for real; this server only learns of it through pause()
    ask, _ = typed()
    assert SMOKE['main'](['renew'], call=server, ask=ask) == 3
    assert server.log[-1][1] == 'password-setup'
    out = capsys.readouterr()
    assert json.loads(out.out.splitlines()[-1]) == {'result': 'THROTTLED'}


@pytest.mark.parametrize('stdin,stderr', [(False, True), (True, False)])
def test_renew_needs_a_terminal_and_asks_nothing_otherwise(stdin, stderr, monkeypatch):
    calls = []
    monkeypatch.setattr('sys.stdin.isatty', lambda: stdin, raising=False)
    monkeypatch.setattr('sys.stderr.isatty', lambda: stderr, raising=False)
    monkeypatch.setattr('builtins.input', lambda *a: calls.append('input'))
    with pytest.raises(SystemExit):
        SMOKE['main'](['renew'], call=lambda *a, **k: calls.append(a))
    assert calls == []


def test_anything_but_yes_starts_nothing(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr('sys.stdin.isatty', lambda: True, raising=False)
    monkeypatch.setattr('sys.stderr.isatty', lambda: True, raising=False)
    monkeypatch.setattr('builtins.input', lambda *a: 'y')
    monkeypatch.setitem(SMOKE['main'].__globals__, 'ask_terminal', lambda kind: calls.append(kind))
    with pytest.raises(SystemExit):
        SMOKE['main'](['renew'], call=lambda *a, **k: calls.append(a))
    out = capsys.readouterr()
    assert calls == [] and out.out == '' and '其他所有设备' in out.err and 'yes' in out.err


def test_terminal_input_checks_the_code_and_asks_twice_for_address_and_password():
    said = []

    def reads(*values):
        it = iter(values)
        return lambda prompt: next(it)
    ask = SMOKE['ask_terminal']
    assert ask('code', read=reads('12345', 'abcdef', ' 135790 '), say=said.append) == '135790'
    assert ask('email', read=reads('a@example.com', 'b@example.com', 'a@example.com', ' a@example.com '),
               say=said.append) == 'a@example.com'
    assert ask('password', read=reads('Pass word1', 'Pass word1 ', 'Pass word1', 'Pass word1'),
               say=said.append) == 'Pass word1'
    assert ask('code', read=reads('', '246801'), say=said.append) == '246801'
    assert said == ['验证码是 6 位数字，请重输'] * 2 + ['两次不一致，请重输'] * 2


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
