"""Formal sign-in smoke over the public API origin (runbook signin-hk-runbook-open v4; C9 review P1-4).

Standard library only, run from the Mac; no state file and no R. It never signs anybody in: every address is a fresh
`@example.invalid` one (reserved, never delivered), every code and password is wrong.

usage: s-signin-smoke.py off                    every formal sign-in route answers 404 (METHODS unset in api.env)
       s-signin-smoke.py on METHODS ADMISSION   METHODS is the comma list api.env holds, e.g. email or email,password;
                                                ADMISSION is worker.env's: allowlist or open
                                                - options lists exactly those methods (fixed order apple,google,
                                                  email,password)
                                                - email or password, allowlist only: a code request for a fresh
                                                  address is 202 with a challenge id (not admitted: no code row, no
                                                  mail), and a wrong code for it is 401. Skipped when open: there the
                                                  worker would really send mail to the reserved address
                                                - password: a wrong password for a fresh address is 401
                                                - apple / google: a nonce request is 200 with nonce_id and nonce
       s-signin-smoke.py renew                  JT ONLY, in JT's own terminal (runbook step 3, password on; C9 never
                                                runs it): signs JT's test account in with an email code, then
                                                - after a pause of PAUSE seconds (a token is a pure function of its
                                                  claims, iat in whole seconds: renewing within the same second gives
                                                  the same token back), renewal is 200 with a new session R
                                                - R renews (200) right before password-setup
                                                - password-setup (a second code, a new password) is 200 with a session
                                                  and raises the account's session floor: THIS SIGNS THE ACCOUNT OUT ON
                                                  EVERY OTHER DEVICE
                                                - the same R is then refused renewal: 401 DEMO_SESSION_DENIED
                                                - renewal of the new session is 200
                                                Address (typed twice), codes and password (twice) are typed hidden
                                                (getpass, a terminal is required); a refused code or a refused password
                                                may be typed again (3 tries each); sessions stay in memory only, never
                                                printed or written; each line carries only the status, the error code
                                                and the time taken.
                                                One run sends 2 code mails. The worker sends at most 5 per address per
                                                hour and 10 per day (cj_auth formal_signin EMAIL_PER_HOUR/_DAY), the
                                                app checks of step 3 included; past that, and for an address not on
                                                the allowlist, the answer is still 202 but no mail comes: no mail
                                                within a few minutes means Ctrl-C, not waiting.
                                                A revoked account (pool account retired) is refused renewal too: that
                                                is irreversible, so it is covered by deploy/tests/
                                                test_formal_signin_routes.py, never on Hong Kong.
Prints one JSON line per check and a final {"result": "PASS" | "FAIL" | "THROTTLED"}; exit 0 on PASS, 1 on FAIL,
3 on THROTTLED. Every refused attempt counts against the API's sign-in throttle for this source address (5 failures
per 15 minutes, 60 per hour for all; deploy/hk/login_throttle.py), which answers 503 with Retry-After: that is
THROTTLED, neither a pass nor a fault: wait the Retry-After seconds (900) and run once more. One run spends 2
failures with email,password (1 with email only), so run it at most twice per 15 minutes from one address, and not
while JT tests from the same address. Any other 503 is FAIL.
"""
import getpass
import json
import re
import secrets
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = 'https://api-beta.go2china.space'
ORDER = ('apple', 'google', 'email', 'password')  # deploy/hk/formal_signin.py ORDER (a test keeps them equal)
OPTIONS = 'ACCOUNT-signin-options.1'
NONCE = 'ACCOUNT-signin-nonce.1'
EMAIL = 'ACCOUNT-email-challenge.1'
SIGNIN = 'ACCOUNT-signin.1'
SESSION = 'ACCOUNT-session.1'                 # deploy/hk/formal_signin.py SESSION_VERSION
RENEW = 'DEMO-session-renewal.1'              # deploy/hk/demo_login.py RENEW_VERSION
RENEW_ROUTE = '/v2/demo-session-renewals'
WARNING = ('renew: 只由 JT 本人运行。它会给这个账号设置新密码，并让这个账号在其他所有设备上的登录全部退出'
           '（旧会话下次续期返回 401）。一次会发 2 封验证码邮件；同一邮箱每小时最多 5 封、每天最多 10 封（含 App 验收发的），'
           '超过上限或地址不在名单里时不会收到邮件，几分钟收不到就按 Ctrl-C 退出。')
PAUSE = 1.1          # seconds between a sign-in answer and its renewal: iat is whole seconds (scripts/dev_auth.py)
TRIES = 3            # per refused code and per refused password
TOKEN = re.compile(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+')   # a JWT; 0x21-0x7e as demo_login checks
THROTTLED = 'throttled'
ROUTES = ('/v2/account-signin-options', '/v2/account-signin-nonces', '/v2/account-email-challenges',
          '/v2/account-sessions')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(route, body=None, *, opener=None, token=None):
    """(status, parsed JSON body or None); the body is bounded and never echoed beyond named fields. `token` (renew
    only) goes in the Authorization header and nowhere else."""
    opener = opener or build_opener(NoRedirect())
    headers = {'Accept': 'application/json'}
    if token is not None:
        headers['Authorization'] = 'Bearer ' + token
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode()
    try:
        with opener.open(Request(ORIGIN + route, data=data, headers=headers,
                                 method='GET' if body is None else 'POST'), timeout=20) as response:
            status, raw = response.status, response.read(65537)
    except HTTPError as error:
        status, raw = error.code, error.read(65537)
        if status == 503 and error.headers.get('Retry-After'):
            status = THROTTLED  # the sign-in throttle (formal_signin.unavailable(retry=True)), not a fault
        error.close()
    except (URLError, OSError) as error:
        return 'transport ' + type(error).__name__, None
    try:
        value = json.loads(raw) if raw and len(raw) <= 65536 else None
    except ValueError:
        value = None
    return status, value


def fresh_email():
    return 'g2c-smoke-' + secrets.token_hex(8) + '@example.invalid'


def checks(mode, methods, admission=None, call=call):
    """Yields (name, ok, detail); detail holds statuses and field names only."""
    if mode == 'off':
        for route in ROUTES:
            status, _ = call(route) if route.endswith('options') else call(route, {'version': 'x'})
            yield 'off ' + route, status == 404, dict(status=status)
        return
    status, value = call('/v2/account-signin-options')
    listed = value.get('methods') if isinstance(value, dict) else None
    yield ('options', status == 200 and isinstance(value, dict) and value.get('version') == OPTIONS
           and listed == list(methods), dict(status=status, methods=listed, expected=list(methods)))
    if ('email' in methods or 'password' in methods) and admission == 'allowlist':
        status, value = call('/v2/account-email-challenges', {'version': EMAIL, 'email': fresh_email(), 'language': 'en'})
        challenge = value.get('challenge_id') if isinstance(value, dict) else None
        yield ('code request', status == 202 and type(challenge) is str and value.get('version') == EMAIL
               and 'expires_at' in value, dict(status=status, fields=sorted(value) if isinstance(value, dict) else None))
        if type(challenge) is str:
            method = 'email' if 'email' in methods else None
            if method:
                status, value = call('/v2/account-sessions', {'version': SIGNIN, 'method': 'email',
                                                              'challenge_id': challenge, 'code': '000000'})
                yield 'wrong code', status == 401 and _code(value) == 'ACCOUNT_SIGNIN_DENIED', dict(
                    status=status, code=_code(value))
    if 'password' in methods:
        status, value = call('/v2/account-sessions', {'version': SIGNIN, 'method': 'password', 'email': fresh_email(),
                                                      'password': 'smoke-' + secrets.token_urlsafe(18)})
        yield 'wrong password', status == 401 and _code(value) == 'ACCOUNT_SIGNIN_DENIED', dict(
            status=status, code=_code(value))
    for provider in ('apple', 'google'):
        if provider in methods:
            status, value = call('/v2/account-signin-nonces', {'version': NONCE, 'method': provider})
            yield ('nonce ' + provider, status == 200 and isinstance(value, dict) and value.get('version') == NONCE
                   and type(value.get('nonce_id')) is str and type(value.get('nonce')) is str,
                   dict(status=status, fields=sorted(value) if isinstance(value, dict) else None))


def _session(status, value):
    """(ok, access token or None) for a 200 ACCOUNT-session.1 answer. The token is returned to the caller's local
    variable only; one that is not a plain JWT is refused here (it could not go in a header without an error that
    shows it)."""
    token = value.get('access_token') if isinstance(value, dict) else None
    ok = (status == 200 and isinstance(value, dict) and value.get('version') == SESSION and type(token) is str
          and 0 < len(token) <= 4096 and TOKEN.fullmatch(token) is not None and type(value.get('expires_at')) is str)
    return ok, token if ok else None


def renewal(ask, call=call, clock=time.monotonic, pause=time.sleep):
    """`renew`: yields (name, ok, detail) like checks(); detail holds status, error code and milliseconds only (and a
    password rule's name). Every step needs the one before, so the first failure ends the run. `ask(kind)` returns
    what JT typed: 'email', 'code' or 'password'. A retry is announced as a line with ok None."""
    def timed(route, body, token=None):
        start = clock()
        status, value = call(route, body, token=token)
        return status, value, int(round((clock() - start) * 1000))

    def detail(status, value, ms):
        return dict(status=status, code=_code(value), ms=ms)

    def challenge(name):
        status, value, ms = timed('/v2/account-email-challenges', {'version': EMAIL, 'email': email, 'language': 'zh'})
        found = value.get('challenge_id') if isinstance(value, dict) else None
        ok = status == 202 and isinstance(value, dict) and value.get('version') == EMAIL and type(found) is str
        return (name, ok, detail(status, value, ms)), found if ok else None

    def renew(token):
        status, value, ms = timed(RENEW_ROUTE, {'version': RENEW}, token)
        return status, value, ms

    email = ask('email')
    result, first = challenge('code request')
    yield result
    if first is None:
        return
    for attempt in range(1, TRIES + 1):
        status, value, ms = timed('/v2/account-sessions', {'version': SIGNIN, 'method': 'email', 'challenge_id': first,
                                                           'code': ask('code')})
        if status == 401 and _code(value) == 'ACCOUNT_SIGNIN_DENIED' and attempt < TRIES:
            yield 'code refused, type it again', None, detail(status, value, ms)
            continue
        break
    ok, signed = _session(status, value)
    yield 'sign in', ok, detail(status, value, ms)
    if not ok:
        return
    pause(PAUSE)
    status, value, ms = renew(signed)
    ok, older = _session(status, value)
    ok = ok and older != signed
    yield 'renew', ok, detail(status, value, ms)
    if not ok:
        return
    result, second = challenge('code request for password-setup')
    yield result
    if second is None:
        return
    code, password = ask('code'), ask('password')
    # `older` renews right before the floor moves, so its refusal below is the floor's doing, not the token's.
    status, value, ms = renew(older)
    ok, _ = _session(status, value)
    yield 'older session renews before password-setup', ok, detail(status, value, ms)
    if not ok:
        return
    codes = passwords = 1
    while True:
        status, value, ms = timed('/v2/account-sessions', {'version': SIGNIN, 'method': 'password-setup',
                                                           'challenge_id': second, 'code': code, 'password': password})
        if status == 400 and _code(value) == 'ACCOUNT_PASSWORD_REJECTED' and passwords < TRIES:
            # a rule, not a guess: the code stays usable (cj_auth formal_signin._setup rolls back)
            rule = value.get('password_rule') if isinstance(value, dict) else None
            yield 'password rule, choose another', None, dict(
                status=status, rule=rule if type(rule) is str and re.fullmatch(r'[a-z_]{1,40}', rule) else 'masked', ms=ms)
            passwords += 1
            password = ask('password')
            continue
        if status == 401 and _code(value) == 'ACCOUNT_SIGNIN_DENIED' and codes < TRIES:
            yield 'code refused, type it again', None, detail(status, value, ms)
            codes += 1
            code = ask('code')
            continue
        break
    ok, new = _session(status, value)
    yield 'password setup', ok, detail(status, value, ms)
    if not ok:
        return
    status, value, ms = renew(older)
    yield 'older session refused', status == 401 and _code(value) == 'DEMO_SESSION_DENIED', detail(status, value, ms)
    status, value, ms = renew(new)
    ok, _ = _session(status, value)
    yield 'new session renews', ok, detail(status, value, ms)


def ask_terminal(kind, read=getpass.getpass, say=lambda text: print(text, file=sys.stderr)):
    """Hidden input from the terminal; never echoed, never returned anywhere but to renewal()."""
    prompts = {'email': 'JT 测试邮箱（不显示）: ', 'code': '邮件里的 6 位验证码（不显示）: ', 'password': '新密码（不显示）: '}
    while True:
        value = read(prompts[kind])
        if kind != 'password':
            value = value.strip()
        if not value:
            continue
        if kind == 'code' and not re.fullmatch(r'[0-9]{6}', value):
            say('验证码是 6 位数字，请重输')
            continue
        again = read('再输一次（不显示）: ') if kind in ('email', 'password') else value
        if (again.strip() if kind == 'email' else again) != value:
            say('两次不一致，请重输')
            continue
        return value


def _code(value):
    if not isinstance(value, dict):
        return None
    error = value.get('error')
    return error.get('code') if isinstance(error, dict) else value.get('code')


def parse(argv):
    if argv == ['off']:
        return 'off', (), None
    if argv == ['renew']:
        return 'renew', (), None
    if len(argv) == 3 and argv[0] == 'on' and argv[2] in ('allowlist', 'open'):
        items = argv[1].split(',')
        if items and len(set(items)) == len(items) and all(i in ORDER for i in items):
            return 'on', tuple(m for m in ORDER if m in items), argv[2]
    raise SystemExit(__doc__.split('usage:', 1)[1].split('Prints', 1)[0])


def main(argv, call=call, ask=None):
    mode, methods, admission = parse(argv)
    failed = throttled = False
    if mode == 'renew':
        if ask is None:
            if not (sys.stdin.isatty() and sys.stderr.isatty()):
                raise SystemExit('renew: JT only, in a terminal (hidden input); not from a script or a pipe')
            ask = ask_terminal
            print(WARNING, file=sys.stderr, flush=True)
            print('继续请输入 yes: ', end='', file=sys.stderr, flush=True)   # the prompt stays off stdout (JSON lines)
            if input().strip() != 'yes':
                raise SystemExit('renew: not started')
        else:
            print(WARNING, file=sys.stderr, flush=True)
        source = renewal(ask, call)
    else:
        source = checks(mode, methods, admission, call)
    for name, ok, detail in source:
        if detail.get('status') == THROTTLED:
            throttled, ok = True, None
        failed = failed or ok is False
        print(json.dumps(dict(check=name, ok=ok, **detail), sort_keys=True), flush=True)
    result = 'FAIL' if failed else 'THROTTLED' if throttled else 'PASS'
    print(json.dumps(dict(result=result)))
    return {'PASS': 0, 'FAIL': 1, 'THROTTLED': 3}[result]


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
