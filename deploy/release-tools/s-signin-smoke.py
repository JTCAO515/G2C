"""Formal sign-in smoke over the public API origin (runbook signin-hk-runbook-open v4; C9 review P1-4).

Standard library only, run from the Mac; no state file and no R, so it can run any number of times. It never signs
anybody in: every address is a fresh `@example.invalid` one (reserved, never delivered; not on any allowlist, so the
worker writes no code row and sends no mail), every code and password is wrong.

usage: s-signin-smoke.py off                    every formal sign-in route answers 404 (METHODS unset in api.env)
       s-signin-smoke.py on METHODS             METHODS is the comma list api.env holds, e.g. email or email,password
                                                - options lists exactly those methods (fixed order apple,google,
                                                  email,password)
                                                - email or password: a code request for a fresh address is 202 with
                                                  a challenge id, and a wrong code for it is 401
                                                - password: a wrong password for a fresh address is 401
                                                - apple / google: a nonce request is 200 with nonce_id and nonce
Prints one JSON line per check and a final {"result": "PASS" | "FAIL"}; exit 0 only on PASS. 429 or 503 is FAIL
(a throttle or an unavailable worker is not a pass); run it again after a minute if it was the throttle.
"""
import json
import secrets
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = 'https://api-beta.go2china.space'
ORDER = ('apple', 'google', 'email', 'password')  # deploy/hk/formal_signin.py ORDER (a test keeps them equal)
OPTIONS = 'ACCOUNT-signin-options.1'
NONCE = 'ACCOUNT-signin-nonce.1'
EMAIL = 'ACCOUNT-email-challenge.1'
SIGNIN = 'ACCOUNT-signin.1'
ROUTES = ('/v2/account-signin-options', '/v2/account-signin-nonces', '/v2/account-email-challenges',
          '/v2/account-sessions')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(route, body=None, *, opener=None):
    """(status, parsed JSON body or None); the body is bounded and never echoed beyond named fields."""
    opener = opener or build_opener(NoRedirect())
    headers = {'Accept': 'application/json'}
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


def checks(mode, methods, call=call):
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
    if 'email' in methods or 'password' in methods:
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


def _code(value):
    if not isinstance(value, dict):
        return None
    error = value.get('error')
    return error.get('code') if isinstance(error, dict) else value.get('code')


def parse(argv):
    if argv == ['off']:
        return 'off', ()
    if len(argv) == 2 and argv[0] == 'on':
        items = argv[1].split(',')
        if items and len(set(items)) == len(items) and all(i in ORDER for i in items):
            return 'on', tuple(m for m in ORDER if m in items)
    raise SystemExit(__doc__.split('usage:', 1)[1].split('Prints', 1)[0])


def main(argv, call=call):
    mode, methods = parse(argv)
    passed = True
    for name, ok, detail in checks(mode, methods, call):
        passed = passed and ok
        print(json.dumps(dict(check=name, ok=ok, **detail), sort_keys=True), flush=True)
    print(json.dumps(dict(result='PASS' if passed else 'FAIL')))
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
