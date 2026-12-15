"""#1883 L1/L0: formal sign-in (Apple, Google, email) on a local simulator against the real worker core.

Layer: local formal sign-in: real worker core + private PG + local test providers. Real Apple, Google and email
providers are NOT exercised: this proves the App flow and the server's checks, not that the real providers work.

Server side (all in this process, nothing leaves 127.0.0.1):
- a private PostgreSQL 17 (pg_suites.cluster), every migration, a fresh HK release checkpoint and pool accounts
  opened with demo_accounts.manage(runtime, 'pool', ...), exactly as scripts/hk_demo_local_check.py does;
- the real cj_auth FormalSignin worker core, built by deploy/hk/formal_signin.load_worker from a plain local
  environment with CJ_FORMAL_SIGNIN_TEST_JWKS_JSON (locally generated RSA keys standing in for Apple/Google) and a
  capturing mailer (the email code never leaves the process);
- the real API (create_local_app + demo_login.register_demo_login + the private signer socket) served by uvicorn on
  127.0.0.1, plus test-only routes under /__fixture/ (local stand-ins for Apple's sheet and Google's pages, and the
  latest email code for the UI test).

App side (generated copy only; the repository sources are pinned before and after the run):
- every request for the Beta origin is forwarded to the loopback server by a fixture URLProtocol;
- Apple: the system Sign in with Apple sheet is REPLACED in the copy: appleToken(_:) asks the local server for an
  Apple-shaped ID token (iss https://appleid.apple.com, aud space.go2china.app, nonce = SHA-256 of the raw nonce);
- Google: a synthetic client ID; the authorization endpoint is a local page that redirects straight back to the
  callback scheme with code + state, the token endpoint returns a locally signed ID token. PKCE, state and nonce
  are checked by the App's own unchanged code (and the local token endpoint checks the PKCE verifier);
- email: the UI test reads the code from /__fixture/email-code.

L0 (always runs first, plain HTTP against the same local API): Apple and Google tampered signature, expired, unknown
kid, wrong key, wrong aud, wrong iss, nonce mismatch, nonce replay, cross-provider token; email wrong code, replay,
expired, a code against another challenge; cross-account isolation. Each case asserts the exact status and code.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
BACKEND = ROOT / 'backend'
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts'), str(BACKEND),
                *sorted(str(p) for p in BACKEND.iterdir() if p.is_dir())]
os.environ.setdefault('CJ_ENV', 'local')

# What the Lio read routes answer A for B's data: an exact status and body (they carry no error code).
TIMELINE_FOREIGN = (400, {'failure': 'unavailable'})
FORGED_TOKEN = (401, {'failure': 'unavailable'})
LAYER = 'local formal sign-in: real worker core + private PG + local test providers'
APPLE_AUDIENCE = 'space.go2china.app'
GOOGLE_CLIENT = '000000000000-l1fixture.apps.googleusercontent.com'  # synthetic, never registered with Google
GOOGLE_REDIRECT = 'com.googleusercontent.apps.000000000000-l1fixture:/oauth2redirect'
APPLE_ISSUER, GOOGLE_ISSUER = 'https://appleid.apple.com', 'https://accounts.google.com'
# Pool accounts (subjects match cj_auth.formal_signin.SUBJECT). Six: three for the UI, three for L0.
# L0 opens four accounts, the UI run one each for Apple and Google and (--signin-a) one for the password register.
POOL = tuple(f'm4-synthetic-demo-c1{n:010d}' for n in range(1, 8))
# The identities the local providers vouch for in the UI run (distinct emails: three distinct accounts).
UI_APPLE = dict(sub='l1-apple-ui-0001', email='l1-apple-ui@example.invalid')
UI_GOOGLE = dict(sub='l1-google-ui-0001', email='l1-google-ui@gmail.com')
UI_EMAIL = 'l1-email-ui@example.invalid'
UI_PASSWORD_EMAIL = 'l1-password-ui@example.invalid'
PG_PORT = 55893  # not 55649/55651 (hk_demo_local_check) nor 55890 (formal_signin group)
PRODUCT_SOURCES = ('ios/Modules/CJAuth/Sources/CJSession/SessionLifecycle.swift',
                   'ios/Modules/CJAuth/Sources/CJSession/ProviderResumeReceipt.swift',
                   'ios/Modules/CJShell/Sources/CJShell/DevelopmentAccountHost.swift',
                   'ios/Modules/CJCleanupClient/Sources/CJCleanupClient/DeviceCleanupClient.swift',
                   'ios/App/AccountSignInClient.swift', 'ios/App/AccountSignInConfiguration.swift',
                   'ios/App/DemoInviteClient.swift', 'ios/App/DevelopmentTripHost.swift', 'ios/App/CJProbeApp.swift',
                   'ios/App/DemoBetaApp.swift', 'ios/App/DemoBetaConfiguration.swift', 'ios/App/Info.plist',
                   'deploy/hk/formal_signin.py', 'deploy/hk/demo_login.py', 'backend/auth/cj_auth/formal_signin.py')


def pin():
    files = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in PRODUCT_SOURCES}
    for path in sorted((ROOT / 'ios/Modules/CJShell/Sources/CJLioUser').glob('*.swift')):
        files[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


# Local test providers ------------------------------------------------------------------------------------------
class Providers:
    """Locally generated RSA keys; the JWKS goes to the worker through CJ_FORMAL_SIGNIN_TEST_JWKS_JSON."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        import jwt
        self.jwt = jwt
        self.keys = {kid: rsa.generate_private_key(public_exponent=65537, key_size=2048)
                     for kid in ('l1-apple', 'l1-google')}
        self.outsider = rsa.generate_private_key(public_exponent=65537, key_size=2048)  # never published

    def jwks(self):
        keys = []
        for kid, key in self.keys.items():
            jwk = json.loads(self.jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
            keys.append(dict(jwk, kid=kid, use='sig', alg='RS256'))
        return json.dumps(dict(keys=keys))

    def token(self, provider, sub, raw_nonce=None, *, nonce_claim=None, email=None, verified=True, aud=None,
              iss=None, exp=600, kid=None, key=None):
        from cj_auth.formal_signin import nonce_hash
        now = int(time.time())
        claims = dict(iss=iss or (APPLE_ISSUER if provider == 'apple' else GOOGLE_ISSUER),
                      aud=aud or (APPLE_AUDIENCE if provider == 'apple' else GOOGLE_CLIENT),
                      sub=sub, iat=min(now - 5, now + exp - 5), exp=now + exp,
                      nonce=nonce_claim if nonce_claim is not None else nonce_hash(raw_nonce))
        if email is not None:
            claims.update(email=email, email_verified='true' if provider == 'apple' and verified else verified)
        if provider == 'google':
            claims['azp'] = claims['aud']
        kid = kid or ('l1-apple' if provider == 'apple' else 'l1-google')
        return self.jwt.encode(claims, key or self.keys.get(kid) or self.outsider, algorithm='RS256',
                               headers={'kid': kid})


class Mail:
    """Captures codes the worker sends (off the request path, so wait for them)."""

    def __init__(self):
        self.sent, self.changed = [], threading.Condition()

    def send_code(self, email, code, language):
        with self.changed:
            self.sent.append((email, code, language))
            self.changed.notify_all()

    def latest(self, email, after=0, timeout=10):
        with self.changed:
            found = lambda: [c for e, c, _ in self.sent[after:] if e == email]
            if not self.changed.wait_for(found, timeout):
                return None
            return found()[-1]


# Backend ---------------------------------------------------------------------------------------------------------
@contextmanager
def backend(work, providers, mail, report):
    """Private PG + migrations + HK checkpoint + pool accounts + real worker + real API on uvicorn."""
    import psycopg
    import uvicorn
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
    from fastapi import Request
    from fastapi.responses import JSONResponse, RedirectResponse
    from cj_api.local_app import LocalDatabase, create_local_app, load_confirmation_signer
    from cj_api.local_run_context import load_run_context
    from cj_memory.typed_runtime import TypedRuntimeConfiguration
    from cj_usage.authorization_budget import DEADLINE, DEMO_DEADLINE
    from deploy.hk import checkpoint, demo_accounts, demo_login, formal_signin
    from deploy.hk.configuration import Runtime, demo_chain, demo_periods
    import dev_auth
    import migrate
    import pg_suites

    with pg_suites.cluster('formal-l1', port=PG_PORT, role='cj_formal_l1', root=work / 'pg', socket=work / 's') as conninfo:
        with psycopg.connect(**conninfo, autocommit=True) as connection:
            migrations = migrate.load()
            migrate.up(connection, migrations, migrations[-1]['version'])
        report['migration'] = migrations[-1]['version']
        auth = work / 'auth'
        dev_auth.init(auth, list(POOL))
        path = work / 'conn.json'
        path.write_text(json.dumps(conninfo))
        context_path = work / 'meter.json'
        context_path.write_text(json.dumps(dict(version='CJ-LOCAL-RUN@2', current=dict(meter=dict(
            unit='provider_call', budget=800, period_start=int(DEADLINE.timestamp()) - 30 * 86400,
            period_end=int(DEADLINE.timestamp()), max_steps=8, max_tools=2, max_output=60000, max_seconds=600),
            output_limits=dict(model=4000, tool=2000, memory=1000)), history=[])))
        original = load_run_context(context_path, require_active=False)
        _, following = demo_periods(original, int(DEADLINE.timestamp()) - 3600)
        extension = demo_chain(original)[2]
        context, _ = demo_periods(original, int(time.time()))
        database = LocalDatabase(path, run_context=context, travel_context=True, needs_context=True)
        profile = dict(subjects=['self'], slots={'quiet.entrance': dict(kind='preference', collection_allowed=True,
                       semantic_resolved=True)}, extents=['long_term'], context_ids=[])
        collection = dict(version='local-memory-typed.1', collection=dict(version='local-memory-policy.1',
            expires_at=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            profiles={s: profile for s in POOL}), travel_contexts={s: [] for s in POOL})
        memory = TypedRuntimeConfiguration.from_bytes(json.dumps(dict(version='local-memory-run.2', collection=collection,
            selections={s: dict(subject='self', slots=['quiet.entrance'], max_bytes=1000) for s in POOL})).encode())
        runtime = Runtime(auth, original, context_path, [], memory_runtime=memory, subjects=frozenset(POOL),
                          demo_subjects=frozenset(POOL), demo_next_context=following, demo_later_contexts=(extension,))
        runtime._database = database
        control, operation, signer = work / 'control', work / 'operation', work / 'signer'
        operation.mkdir(mode=0o700)
        signer.mkdir(mode=0o700)
        recovery = Ed25519PrivateKey.generate()
        env = dict(CJ_DEPLOY_TARGET='hk-beta', CJ_M4_SYNTHETIC_ONLY='1', CJ_BETA_DB_TARGET='hk-local',
                   CJ_TRIAL_VALID_UNTIL=DEMO_DEADLINE.astimezone(timezone.utc).isoformat(),
                   CJ_BETA_DEMO_SUBJECTS_JSON=json.dumps(list(POOL)), CJ_FORMAL_SIGNIN_METHODS='apple,google,email,password',
                   CJ_BETA_RECOVERY_PRIVATE_B64=base64.b64encode(recovery.private_bytes(
                       Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode(),
                   CJ_BETA_RECOVERY_PUBLIC_B64=base64.b64encode(recovery.public_key().public_bytes(
                       Encoding.Raw, PublicFormat.Raw)).decode())
        # The worker comes from the real loader on a PLAIN LOCAL environment (no CJ_DEPLOY_TARGET): the test JWKS is
        # only accepted there. Only the mailer is injected so the code stays in this process.
        worker_env = dict(CJ_FORMAL_SIGNIN_METHODS='apple,google,email,password', CJ_FORMAL_SIGNIN_ADMISSION='open',
                          CJ_FORMAL_SIGNIN_TEST_JWKS_JSON=providers.jwks(),
                          CJ_FORMAL_SIGNIN_APPLE_AUDIENCE=APPLE_AUDIENCE, CJ_FORMAL_SIGNIN_GOOGLE_AUDIENCE=GOOGLE_CLIENT,
                          CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64=base64.b64encode(secrets.token_bytes(32)).decode(),
                          CJ_FORMAL_SIGNIN_CODE_KEY_B64=base64.b64encode(secrets.token_bytes(32)).decode())
        worker = formal_signin.load_worker(worker_env, connect=lambda: psycopg.connect(
            **dict(conninfo, user='cj_signin_worker'), autocommit=False), mailer=mail)
        assert worker is not None and worker.c.methods == ('apple', 'google', 'email', 'password') and worker.c.admission == 'open'

        @contextmanager
        def operator():
            with psycopg.connect(**conninfo, autocommit=True) as connection:
                yield connection, conninfo

        with patch.dict(os.environ, env), patch.object(checkpoint, 'operator', operator), \
                patch.object(demo_login, 'SOCKET', signer / 'login.sock'), \
                patch.object(formal_signin, 'load_worker', lambda *a, **k: worker):
            checkpoint.bootstrap(control, lambda _: None)
            expiry = datetime.now(timezone.utc) + timedelta(days=10)
            for subject in POOL:
                assert demo_accounts.manage(runtime, 'pool', subject, control, operation, (None, expiry)) == 'bootstrapped'
                assert demo_accounts.manage(runtime, 'insert', subject, control, operation) == 'activated'
            app = create_local_app(conninfo_path=None, auth_dir=auth, run_context=context, database=database,
                                   account_admission=True, confirmation_signer=load_confirmation_signer(auth),
                                   demo_dialogue_subjects=frozenset(POOL), lio_dialogue_subjects=frozenset(POOL))
            demo_login.register_demo_login(app)
            fixture_routes(app, providers, mail, report, Request, JSONResponse, RedirectResponse)
            lock = threading.Lock()

            @app.middleware('http')
            async def record(request, call_next):
                response = await call_next(request)
                with lock:
                    report['requests'].append(dict(method=request.method, path=request.url.path,
                                                   status=response.status_code))
                return response

            with demo_login.signing_socket(runtime):
                listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(('127.0.0.1', 0))
                server = uvicorn.Server(uvicorn.Config(app, log_level='warning', lifespan='auto'))
                thread = threading.Thread(target=server.run, kwargs=dict(sockets=[listener]), daemon=True)
                thread.start()
                for _ in range(200):
                    if server.started:
                        break
                    time.sleep(0.05)
                assert server.started, 'local API did not start'
                try:
                    yield SimpleNamespace(base='http://127.0.0.1:' + str(listener.getsockname()[1]),
                                          conninfo=conninfo, worker=worker)
                finally:
                    server.should_exit = True
                    thread.join(10)
                    listener.close()


def fixture_routes(app, providers, mail, report, Request, JSONResponse, RedirectResponse):
    """Test-only stand-ins, reachable only on this loopback server (never part of the product API)."""
    from starlette.concurrency import run_in_threadpool
    grants = {}

    @app.post('/__fixture/apple-token')
    async def apple_token(request: Request):
        # Replaces the system Sign in with Apple sheet in the generated App copy: the App sends hex(SHA-256(nonce)),
        # the value it would have put into ASAuthorizationAppleIDRequest.nonce.
        value = json.loads(await request.body())
        if set(value) != {'nonce'} or re.fullmatch(r'[0-9a-f]{64}', value['nonce']) is None:
            return JSONResponse(dict(error='bad'), status_code=400)
        report['fixture'].append('apple-token')
        return JSONResponse(dict(id_token=providers.token('apple', UI_APPLE['sub'], nonce_claim=value['nonce'],
                                                          email=UI_APPLE['email'])))

    @app.get('/__fixture/google/auth')
    async def google_auth(request: Request):
        query = parse_qs(request.url.query, keep_blank_values=True, strict_parsing=True)
        single = {k: v[0] for k, v in query.items() if len(v) == 1}
        expected = dict(client_id=GOOGLE_CLIENT, redirect_uri=GOOGLE_REDIRECT, response_type='code',
                        scope='openid email', code_challenge_method='S256', prompt='select_account')
        if (len(single) != len(query) or set(single) != {*expected, 'state', 'nonce', 'code_challenge'}
                or any(single[k] != v for k, v in expected.items())
                or re.fullmatch(r'[0-9a-f]{64}', single['nonce']) is None
                or re.fullmatch(r'[A-Za-z0-9_-]{43}', single['code_challenge']) is None):
            report['fixture'].append('google-auth-refused')
            return JSONResponse(dict(error='invalid_request'), status_code=400)
        code = secrets.token_urlsafe(24)
        grants[code] = single
        report['fixture'].append('google-auth')
        return RedirectResponse(GOOGLE_REDIRECT + '?' + urlencode(dict(code=code, state=single['state'])), status_code=302)

    @app.post('/__fixture/google/token')
    async def google_token(request: Request):
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode('ascii')).items() if len(v) == 1}
        grant = grants.pop(form.get('code', ''), None)
        challenge = b64url(hashlib.sha256(form.get('code_verifier', '').encode()).digest())
        if (grant is None or form.get('grant_type') != 'authorization_code' or form.get('client_id') != GOOGLE_CLIENT
                or form.get('redirect_uri') != GOOGLE_REDIRECT or challenge != grant['code_challenge']):
            report['fixture'].append('google-token-refused')
            return JSONResponse(dict(error='invalid_grant'), status_code=400)
        report['fixture'].append('google-token')
        return JSONResponse(dict(id_token=providers.token('google', UI_GOOGLE['sub'], nonce_claim=grant['nonce'],
                                                          email=UI_GOOGLE['email']),
                                 access_token='synthetic-unused', token_type='Bearer', expires_in=3599))

    @app.get('/__fixture/email-code')
    async def email_code(request: Request):
        address = request.query_params.get('email', '')
        code = await run_in_threadpool(mail.latest, address)
        report['fixture'].append('email-code' if code else 'email-code-missing')
        return JSONResponse(dict(code=code), status_code=200 if code else 404)


# L0 --------------------------------------------------------------------------------------------------------------
def l0(base, providers, mail, conninfo):
    """Negative cases over HTTP against the real routes, socket, worker core and PG. Returns the case list."""
    import httpx
    import psycopg
    from cj_auth.formal_signin import nonce_hash
    client = httpx.Client(base_url=base, timeout=20)
    cases = []
    counter = iter(range(1, 10_000))

    def headers(**extra):
        # One synthetic client address per request: the formal throttle (5 failures per client) must not turn an
        # expected 401 into a 503; the global budget (60/h) is far above this run.
        return {'X-Forwarded-For': f'198.51.100.{next(counter) % 250 + 1}', **extra}

    def post(path, body, **extra):
        return client.post(path, json=body, headers=headers(**extra))

    def nonce(method):
        response = post('/v2/account-signin-nonces', dict(version='ACCOUNT-signin-nonce.1', method=method))
        assert response.status_code == 200, response.text
        return response.json()

    def session(method, n, token):
        return post('/v2/account-sessions', dict(version='ACCOUNT-signin.1', method=method, nonce_id=n['nonce_id'],
                                                 nonce=n['nonce'], id_token=token))

    def bound():
        with psycopg.connect(**conninfo) as db:
            return db.execute("SELECT count(*) FROM cj_signin_pool WHERE state='bound'").fetchone()[0]

    def expect(name, response, status, code=None):
        body = response.json() if response.headers.get('content-type', '').startswith('application/json') else {}
        got = (body.get('error') or {}).get('code')
        ok = response.status_code == status and (code is None or got == code)
        cases.append(dict(case=name, status=response.status_code, code=got, expected=[status, code], ok=ok))
        assert ok, (name, response.status_code, response.text)
        assert response.headers.get('cache-control') == 'no-store', name
        return body

    denied = (401, 'ACCOUNT_SIGNIN_DENIED')

    def expect_body(name, response, status, body):
        ok = response.status_code == status and response.json() == body
        cases.append(dict(case=name, status=response.status_code, code=None, body=response.json(),
                          expected=[status, body], ok=ok))
        assert ok, (name, response.status_code, response.text)
        assert response.headers.get('cache-control') == 'no-store', name
    before = bound()
    for provider in ('apple', 'google'):
        sub = f'l0-{provider}-negative'
        tok = lambda n, **kw: providers.token(provider, sub, n['nonce'], email=f'l0-{provider}-neg@gmail.com', **kw)
        n = nonce(provider)
        good = tok(n)
        head, payload, signature = good.split('.')
        flipped = signature[:-6] + ('AAAAAA' if not signature.endswith('AAAAAA') else 'BBBBBB')
        expect(f'{provider}: tampered signature', session(provider, n, f'{head}.{payload}.{flipped}'), *denied)
        forged = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        forged['sub'] = 'someone-else'
        expect(f'{provider}: tampered claims (sub) with original signature',
               session(provider, n, f'{head}.{b64url(json.dumps(forged).encode())}.{signature}'), *denied)
        expect(f'{provider}: expired exp (beyond the 60 s leeway)', session(provider, n, tok(n, exp=-3600)), *denied)
        expect(f'{provider}: unknown kid', session(provider, n, tok(n, kid='l1-unknown')), *denied)
        expect(f'{provider}: wrong key under a published kid',
               session(provider, n, tok(n, key=providers.outsider)), *denied)
        expect(f'{provider}: wrong aud', session(provider, n, tok(n, aud='other.example.app')), *denied)
        expect(f'{provider}: wrong iss', session(provider, n, tok(n, iss='https://issuer.example.invalid')), *denied)
        swapped_iss = GOOGLE_ISSUER if provider == 'apple' else APPLE_ISSUER
        expect(f'{provider}: the other provider\'s iss', session(provider, n, tok(n, iss=swapped_iss)), *denied)
        expect(f'{provider}: nonce claim of another nonce', session(provider, n, tok(n, nonce_claim=nonce_hash('x' * 43))), *denied)
        expect(f'{provider}: raw nonce instead of its SHA-256', session(provider, n, tok(n, nonce_claim=n['nonce'])), *denied)
        other = nonce(provider)
        expect(f'{provider}: token for nonce A sent with nonce B', session(provider, other, good), *denied)
        cross = 'google' if provider == 'apple' else 'apple'
        n_cross = nonce(cross)
        expect(f'{provider} token presented as {cross}', session(cross, n_cross,
               providers.token(provider, sub, n_cross['nonce'])), *denied)
        assert bound() == before, f'{provider}: a refused token bound a pool account'
        # The refusals did not spend the nonce; the good token now signs in once, and the nonce is single use.
        first = session(provider, n, good)
        assert first.status_code == 200, first.text
        cases.append(dict(case=f'{provider}: good token after the refusals', status=200, code=None,
                          expected=[200, None], ok=True))
        expect(f'{provider}: nonce replay (same nonce, same valid token)', session(provider, n, good), *denied)
        before = bound()

    # Email: wrong code, replay, expired, a code against another challenge.
    address = 'l0-email@example.invalid'
    sent = len(mail.sent)
    challenge = post('/v2/account-email-challenges', dict(version='ACCOUNT-email-challenge.1', email=address, language='en'))
    assert challenge.status_code == 202, challenge.text
    challenge = challenge.json()
    code = mail.latest(address, sent)
    assert code is not None
    wrong = '000000' if code != '000000' else '111111'
    email_session = lambda ch, c: post('/v2/account-sessions', dict(version='ACCOUNT-signin.1', method='email',
                                                                    challenge_id=ch['challenge_id'], code=c))
    expect('email: wrong code', email_session(challenge, wrong), *denied)
    unknown = dict(challenge_id=secrets.token_urlsafe(16))
    expect('email: right code against an unknown challenge id', email_session(unknown, code), *denied)
    second_sent = len(mail.sent)
    # The second challenge is issued with a 2-second validity (the worker's own VALIDITY, read at call time); the
    # challenge row's expiry is then the database clock's, and the guard trigger forbids editing it afterwards.
    from cj_auth import formal_signin as core
    for _ in range(3):  # two codes can coincide (1 in 10^6); issue B again rather than skip the case
        with patch.object(core, 'VALIDITY', timedelta(seconds=2)):
            second = post('/v2/account-email-challenges', dict(version='ACCOUNT-email-challenge.1', email=address,
                                                               language='en')).json()
        second_issued = time.monotonic()
        second_code = mail.latest(address, second_sent)
        assert second_code is not None
        if second_code != code: break
        second_sent = len(mail.sent)
    assert second_code != code, 'three challenges drew the same code'
    expect('email: code of challenge B against challenge A', email_session(challenge, second_code), *denied)
    signed = email_session(challenge, code)
    assert signed.status_code == 200, signed.text
    email_subject = signed.json()['subject']
    expect('email: code replay after a successful sign-in', email_session(challenge, code), *denied)
    time.sleep(max(0, 3 - (time.monotonic() - second_issued)))
    with psycopg.connect(**conninfo) as db:
        assert db.execute('SELECT expires_at<clock_timestamp(),consumed_at IS NULL FROM cj_signin_challenge '
                          'WHERE challenge_id=%s', (second['challenge_id'],)).fetchone() == (True, True)
    expect('email: expired code (right digits, past expires_at)', email_session(second, second_code), *denied)
    # The link method on a fresh, unspent email-code challenge with its right code: refused by kind alone. The same
    # code then signs in with the email method, so the refusal was not a spent or expired challenge.
    third_sent = len(mail.sent)
    third = post('/v2/account-email-challenges', dict(version='ACCOUNT-email-challenge.1', email=address, language='en'))
    assert third.status_code == 202, third.text
    third = third.json()
    third_code = mail.latest(address, third_sent)
    assert third_code is not None
    expect('email: link method on a fresh email-code challenge with its right code',
           post('/v2/account-sessions', dict(version='ACCOUNT-signin.1', method='link',
                                            challenge_id=third['challenge_id'], code=third_code)), *denied)
    with psycopg.connect(**conninfo) as db:
        assert db.execute('SELECT consumed_at IS NULL FROM cj_signin_challenge WHERE challenge_id=%s',
                          (third['challenge_id'],)).fetchone() == (True,)
    after_link = email_session(third, third_code)
    assert after_link.status_code == 200 and after_link.json()['subject'] == email_subject, after_link.text
    cases.append(dict(case='email: control, the same fresh challenge and code then sign in with the email method',
                      status=200, code=None, expected=[200, None], ok=True))

    # Password (ACCOUNT-SIGNIN@1.1, design A): register = email code + new password; refusals by rule spend nothing;
    # wrong password and unknown email answer the same 401; a reset (same request) replaces the password.
    def password_challenge(address):
        sent = len(mail.sent)
        answer = post('/v2/account-email-challenges', dict(version='ACCOUNT-email-challenge.1', email=address,
                                                           language='en'))
        assert answer.status_code == 202, answer.text
        code = mail.latest(address, sent)
        assert code is not None
        return answer.json(), code

    def setup(ch, code, password):
        return post('/v2/account-sessions', dict(version='ACCOUNT-signin.1', method='password-setup',
                                                 challenge_id=ch['challenge_id'], code=code, password=password))

    def password_sign_in(address, password):
        return post('/v2/account-sessions', dict(version='ACCOUNT-signin.1', method='password', email=address,
                                                 password=password))

    def rejected(name, response, rule):
        body = expect(name, response, 400, 'ACCOUNT_PASSWORD_REJECTED')
        assert body.get('password_rule') == rule, (name, response.text)

    owner = 'l0-password@example.invalid'
    ch, code = password_challenge(owner)
    rejected('password: register with a 7-character password', setup(ch, code, 'short12'), 'length')
    rejected('password: register with a common password', setup(ch, code, 'password123'), 'common')
    rejected('password: register with the email as password', setup(ch, code, owner), 'email')
    expect('password: register with a wrong code', setup(ch, '000000' if code != '000000' else '111111',
                                                         'lantern-river-1'), *denied)
    registered = setup(ch, code, 'lantern-river-1')  # the refusals by rule spent nothing: the same code still works
    assert registered.status_code == 200 and registered.json()['version'] == 'ACCOUNT-session.1', registered.text
    password_subject = registered.json()['subject']
    cases.append(dict(case='password: register with the same code after the refusals', status=200, code=None,
                      expected=[200, None], ok=True))
    expect('password: the spent code cannot set a password again', setup(ch, code, 'another-river-2'), *denied)
    signed = password_sign_in(owner, 'lantern-river-1')
    assert signed.status_code == 200 and signed.json()['subject'] == password_subject, signed.text
    cases.append(dict(case='password: sign in with the new password', status=200, code=None, expected=[200, None],
                      ok=True))
    wrong = password_sign_in(owner, 'lantern-river-2')
    unknown_email = password_sign_in('l0-nobody@example.invalid', 'lantern-river-1')
    expect('password: wrong password', wrong, *denied)
    expect('password: unknown email', unknown_email, *denied)
    strip = lambda r: {k: v for k, v in r.json().items() if k != 'request_id'}
    assert strip(wrong) == strip(unknown_email), (wrong.text, unknown_email.text)
    cases.append(dict(case='password: wrong password and unknown email answer the same body', status=401,
                      code='ACCOUNT_SIGNIN_DENIED', expected=[401, 'same body'], ok=True))
    ch, code = password_challenge(owner)  # reset: the same request on a new challenge
    reset = setup(ch, code, 'harbour-lights-3')
    assert reset.status_code == 200 and reset.json()['subject'] == password_subject, reset.text
    cases.append(dict(case='password: reset keeps the account', status=200, code=None, expected=[200, None], ok=True))
    expect('password: the old password after the reset', password_sign_in(owner, 'lantern-river-1'), *denied)
    after = password_sign_in(owner, 'harbour-lights-3')
    assert after.status_code == 200 and after.json()['subject'] == password_subject, after.text
    cases.append(dict(case='password: the new password after the reset', status=200, code=None, expected=[200, None],
                      ok=True))
    assert password_subject != email_subject

    # Cross-account isolation.
    def sign_in(provider, sub, email):
        n = nonce(provider)
        response = session(provider, n, providers.token(provider, sub, n['nonce'], email=email))
        assert response.status_code == 200, response.text
        return response.json()

    a = sign_in('apple', 'l0-apple-negative', 'l0-apple-neg@gmail.com')  # account bound above
    b = sign_in('google', 'l0-google-negative', 'l0-google-neg@gmail.com')
    assert len({a['subject'], b['subject'], email_subject}) == 3
    again = sign_in('apple', 'l0-apple-negative', 'l0-apple-neg@gmail.com')
    assert again['subject'] == a['subject']
    cases.append(dict(case='isolation: A, B and the email account have three distinct subjects; A again is A',
                      status=200, code=None, expected=[200, None], ok=True))
    nb = nonce('apple')
    na = nonce('apple')
    a_token_for_na = providers.token('apple', 'l0-apple-negative', na['nonce'], email='l0-apple-neg@gmail.com')
    expect("nonce binding across accounts: A's identity token on B's nonce", session('apple', nb, a_token_for_na), *denied)
    # B's subject under A's email: a new identity with A's verified email is never merged silently (409 link).
    nl = nonce('google')
    linked = session('google', nl, providers.token('google', 'l0-google-intruder', nl['nonce'], email='l0-apple-neg@gmail.com'))
    body = expect("isolation: another identity carrying A's verified email", linked, 409, 'ACCOUNT_LINK_REQUIRED')
    assert set(body) >= {'challenge_id', 'expires_at'} and a['subject'] not in linked.text and b['subject'] not in linked.text
    ba = {'Authorization': 'Bearer ' + b['access_token'], 'Content-Type': 'application/octet-stream'}
    aa = {'Authorization': 'Bearer ' + a['access_token'], 'Content-Type': 'application/octet-stream'}
    raw = json.dumps(dict(version='LIO-message.2', message_id='l0-b-private', text='B private question', locale='en',
                          new_conversation=True)).encode()
    created = client.post('/v2/lio/messages', content=raw, headers=ba)
    assert created.status_code == 200, created.text
    conversation = created.json()['conversation_id']
    lookup = dict(message_id='l0-b-private', input_sha256=hashlib.sha256(raw).hexdigest())
    mine = client.get('/v2/lio/messages', params=lookup, headers=ba)
    assert mine.status_code == 200 and mine.json()['receipt'] is not None, mine.text
    theirs = client.get('/v2/lio/messages', params=lookup, headers=aa)
    assert theirs.status_code == 200 and theirs.json()['receipt'] is None, theirs.text
    cases.append(dict(case="isolation: A's access token cannot see B's Lio message receipt", status=theirs.status_code,
                      code=None, expected=[200, 'receipt null'], ok=True))
    timeline = client.get('/v2/lio/timeline', params=dict(conversation_id=conversation), headers=aa)
    assert 'B private question' not in timeline.text and 'l0-b-private' not in timeline.text, timeline.text
    expect_body("isolation: A's access token reading B's conversation timeline", timeline, *TIMELINE_FOREIGN)
    own = client.get('/v2/lio/timeline', params=dict(conversation_id=conversation), headers=ba)
    assert own.status_code == 200 and 'B private question' in own.text, own.text  # the probe itself can see B's data
    head, payload, signature = a['access_token'].split('.')
    claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
    claims['sub'] = b['subject']
    forged = f'{head}.{b64url(json.dumps(claims).encode())}.{signature}'
    refused = client.get('/v2/lio/messages', params=lookup, headers={**aa, 'Authorization': 'Bearer ' + forged})
    expect_body("isolation: A's access token rewritten to B's sub (signature kept)", refused, *FORGED_TOKEN)
    from deploy.hk import demo_login
    renewed = client.post('/v2/demo-session-renewals', json=dict(version=demo_login.RENEW_VERSION),
                          headers={'Authorization': 'Bearer ' + a['access_token']})
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()['subject'] == a['subject'] and renewed.json()['version'] == 'ACCOUNT-session.1', renewed.text
    cases.append(dict(case="isolation: renewing A's session returns A's subject only", status=200, code=None,
                      expected=[200, None], ok=True))
    client.close()
    return cases


# App generation -------------------------------------------------------------------------------------------------
def generate(output, endpoint, report, signin_a=False):
    import importlib.util
    spec = importlib.util.spec_from_file_location('trip_builder', ROOT / 'scripts/check_ios_trip_confirm.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = object.__new__(module.XCTestDriver)
    builder.directory = output
    builder.write_project(0)
    tests = (HERE / 'FormalSignInUITests.swift').read_text().replace('__SIGNIN_ENDPOINT__', endpoint)
    tests = tests.replace('__UI_EMAIL__', UI_EMAIL).replace('__UI_PASSWORD_EMAIL__', UI_PASSWORD_EMAIL)
    tests = tests.replace('__SIGNIN_A__', 'true' if signin_a else 'false')
    (output / 'G2CControl.swift').write_text(tests)
    project = output / 'G2CAcceptance.xcodeproj'
    pbx = project / 'project.pbxproj'
    text = pbx.read_text()

    def swap(source, generated, content):
        nonlocal text
        generated.write_text(content)
        assert text.count(json.dumps(str(source))) >= 1, source
        text = text.replace(json.dumps(str(source)), json.dumps(str(generated)))

    entry = ROOT / 'ios/App/CJProbeApp.swift'
    probe = entry.read_text()
    assert probe.count('@main\nstruct CJProbeApp: App') == 1
    startup = 'init() { LioReminderPresentation.install() }'
    root = 'DemoBetaRootView(shell: shell, root: demo)'
    assert probe.count(startup) == probe.count(root) == 1
    # Installation failure must abort before any network-capable view is constructed.
    probe = probe.replace(startup, 'init() { try! NoRedirectTransport.installB691LocalFixture(FormalSignInFixtureHTTP.self); LioReminderPresentation.install() }')
    probe = probe.replace(root, 'FormalSignInFixture(shell: shell, root: demo)')
    swap(entry, output / 'FormalSignInApp.swift', probe + '\n' + (HERE / 'FormalSignInFixture.swift').read_text())
    assert text.count('DEBUG G2C_LIO_APP') >= 1
    text = text.replace('DEBUG G2C_LIO_APP', 'DEBUG G2C_LIO_APP G2C_DEMO_BETA')

    # AccountSignInClient: loopback transport, synthetic Google client ID, Apple sheet replaced by the local provider.
    client_path = ROOT / 'ios/App/AccountSignInClient.swift'
    client = client_path.read_text()
    needle = 'let session = URLSession(configuration: configuration, delegate: AccountSignInRedirectBlocker(), delegateQueue: nil)'
    assert client.count(needle) == 1
    client = client.replace(needle, 'configuration.protocolClasses = [FormalSignInFixtureHTTP.self]\n        ' + needle)
    # The synthetic Google client ID goes into the generated Info.plist below (G2CGoogleIOSClientID).
    assert client.count('forInfoDictionaryKey: "G2CGoogleIOSClientID"') == 1
    apple = re.search(r'    private func appleToken\(_ nonce: AccountSignIn.Nonce\) async throws -> String \{\n.*?\n    \}\n',
                      client, re.S)
    assert apple and 'ASAuthorizationAppleIDProvider().createRequest()' in apple[0]
    client = client.replace(apple[0], '''    /// L1 FIXTURE (#1883, generated copy only): the system Sign in with Apple sheet is replaced by the local test
    /// provider. It receives exactly what the sheet would get (hex SHA-256 of the server nonce) and answers with an
    /// Apple-shaped ID token signed by a locally generated key.
    private func appleToken(_ nonce: AccountSignIn.Nonce) async throws -> String {
        var request = URLRequest(url: DemoBetaConfiguration.endpoint.appending(path: "/__fixture/apple-token"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["nonce": nonce.forProvider])
        let (body, http) = try await read(request)
        guard http.statusCode == 200, let object = try JSONSerialization.jsonObject(with: body) as? [String: Any],
              let token = object["id_token"] as? String else { throw AccountSignIn.Failure.unavailable }
        return token
    }
''')
    swap(client_path, output / 'AccountSignInClient.swift', client)

    configuration_path = ROOT / 'ios/App/AccountSignInConfiguration.swift'
    configuration = configuration_path.read_text()
    port = urlsplit(endpoint).port
    for old, new in (('URL(string: "https://accounts.google.com/o/oauth2/v2/auth")!',
                      f'URL(string: "http://127.0.0.1:{port}/__fixture/google/auth")!  // L1 FIXTURE'),
                     ('URL(string: "https://oauth2.googleapis.com/token")!',
                      'URL(string: "https://api-beta.go2china.space/__fixture/google/token")!  // L1 FIXTURE: via the loopback transport')):
        assert configuration.count(old) == 1, old
        configuration = configuration.replace(old, new)
    swap(configuration_path, output / 'AccountSignInConfiguration.swift', configuration)

    invite_path = ROOT / 'ios/App/DemoInviteClient.swift'
    invite = invite_path.read_text()
    needle = 'let session = URLSession(configuration: configuration, delegate: DemoInviteRedirectBlocker(), delegateQueue: nil)'
    assert invite.count(needle) == 2
    swap(invite_path, output / 'DemoInviteClient.swift',
         invite.replace(needle, 'configuration.protocolClasses = [FormalSignInFixtureHTTP.self]\n        ' + needle))

    host = ROOT / 'ios/App/DevelopmentTripHost.swift'
    store = 'persistence: persistence, demoMode: demoMode, providerReceipt: providerReceipt'
    source = host.read_text()
    assert source.count(store) == 1
    source = source.replace(store, 'persistence: FormalExitFixtureStore(persistence, receipt: providerReceipt), '
                            'demoMode: demoMode, providerReceipt: providerReceipt')
    swap(host, output / 'DevelopmentTripHost.swift', source + '''
#if DEBUG && G2C_DEMO_BETA && targetEnvironment(simulator)
extension DevelopmentAccountRoot {
    /// "empty" (no item), "blocked" (sign-out replaced the session with the non-secret block marker,
    /// KeychainSessionStore.clearAndBlock), "present" (session bytes saved) or "unreadable".
    func fixtureSavedMaterialState() -> String {
        do { return try persistence.load() == nil ? "empty" : "present" }
        catch SessionFailure.restorationBlocked { return "blocked" }
        catch { return "unreadable" }
    }
    func fixtureSavedSubject() -> String {
        guard let material = try? persistence.load(),
              let session = try? material.withBytes({ try DemoInviteSession.decode($0) }) else { return "none" }
        return session.grant.subject
    }
}
#endif
''')
    assert text.count('space.go2china.foundation.local') >= 1 and text.count('space.go2china.foundation.control') >= 1
    text = text.replace('space.go2china.foundation.local', 'space.go2china.app').replace(
        'space.go2china.foundation.control', 'space.go2china.formalsignin.control')
    info = output / 'FormalSignIn.Info.plist'
    values = plistlib.loads((ROOT / 'ios/App/Info.plist').read_bytes())
    values.update(G2CDemoBeta=True, G2CB691LocalFixture=True, G2CNewSignInScreenEnabled='YES',
                  G2CFormalSignInEnabled='YES', G2CGoogleIOSClientID=GOOGLE_CLIENT)
    if signin_a:
        values.update(G2CSignInAEnabled='YES')  # design A, #2546: password group instead of the email button
    info.write_bytes(plistlib.dumps(values))
    text = text.replace(json.dumps(str(ROOT / 'ios/App/Info.plist')), json.dumps(str(info)))
    entitlements = output / 'FormalSignIn.entitlements'
    entitlements.write_bytes(plistlib.dumps({'application-identifier': 'space.go2china.app',
                                             'keychain-access-groups': ['space.go2china.app']}))
    text = text.replace(json.dumps(str(ROOT / 'ios/App/Development.entitlements')), json.dumps(str(entitlements)))
    pbx.write_text(text)
    report['generated'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.glob('*.swift'))}
    return project


def ui(output, build, project, simulator, report, signin_a=False):
    destination = 'platform=iOS Simulator,id=' + simulator if simulator else 'generic/platform=iOS Simulator'
    action = 'test' if simulator else 'build-for-testing'
    cmd = ['xcodebuild', '-project', str(project), '-scheme', 'G2CControl', '-destination', destination,
           '-derivedDataPath', str(build), '-resultBundlePath', str(output / 'formal.xcresult'),
           '-onlyUsePackageVersionsFromResolvedFile', '-parallel-testing-enabled', 'NO', 'ARCHS=arm64',
           'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=YES', 'CODE_SIGN_IDENTITY=-', action]
    env = {k: v for k, v in os.environ.items() if not k.startswith(('G2C_DEV_', 'SIMCTL_CHILD_'))}
    started = time.monotonic()
    with (output / 'xcodebuild.log').open('w') as log:
        result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=1800)
    report['xcodebuild'] = dict(exit=result.returncode, seconds=round(time.monotonic() - started), action=action)
    if not simulator:
        assert result.returncode == 0, 'build-for-testing failed; see xcodebuild.log'
        return
    summary = subprocess.check_output(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary',
                                       '--path', str(output / 'formal.xcresult')])
    (output / 'summary.json').write_bytes(summary)
    value = json.loads(summary)
    report['xcresult'] = {k: value.get(k) for k in ('result', 'totalTestCount', 'passedTests', 'failedTests', 'skippedTests')}
    found = re.findall(r'FORMAL_L1_SUBJECT (apple|google|email|password[a-z-]*) (m4-synthetic-demo-[a-z0-9]{12})',
                       (output / 'xcodebuild.log').read_text())
    subjects = dict(found)
    report['ui_subjects'] = subjects
    assert value['passedTests'] == 3 and value['failedTests'] == 0, report['xcresult']
    if signin_a:  # register, password, reset and sign-in after the reset are one account
        passwords = {k: v for k, v in subjects.items() if k.startswith('password')}
        assert set(passwords) == {'password-register', 'password', 'password-reset', 'password-after-reset'}, subjects
        assert len(set(passwords.values())) == 1, subjects
        assert len({subjects['apple'], subjects['google'], subjects['password']}) == 3, subjects
    else:
        assert set(subjects) == {'apple', 'google', 'email'} and len(set(subjects.values())) == 3, subjects


def server_side_ui_checks(conninfo, report, signin_a=False):
    """The UI accounts as the worker recorded them: three pool accounts, one identity method each."""
    import psycopg
    with psycopg.connect(**conninfo) as db:
        rows = db.execute("SELECT scope, array_agg(provider ORDER BY provider) FROM cj_signin_identity "
                          'GROUP BY scope ORDER BY scope').fetchall()
    scopes = {scope.rpartition(':')[2]: providers for scope, providers in rows}
    subjects = report.get('ui_subjects', {})
    assert scopes.get(subjects['apple']) == ['apple', 'email'], scopes  # Apple + its verified email
    assert scopes.get(subjects['google']) == ['email', 'google'], scopes  # Google + its verified gmail address
    if signin_a:  # the password account is an email identity with a password row
        assert scopes.get(subjects['password']) == ['email'], scopes
        with psycopg.connect(**conninfo) as db:
            assert db.execute('SELECT count(*) FROM cj_signin_password WHERE scope LIKE %s',
                              ('%:' + subjects['password'],)).fetchone()[0] == 1
    else:
        assert scopes.get(subjects['email']) == ['email'], scopes
    routes = [(r['method'], r['path'], r['status']) for r in report['requests']]
    for path in ('/v2/account-signin-options', '/v2/account-signin-nonces', '/v2/account-email-challenges',
                 '/v2/account-sessions', '/__fixture/google/auth', '/__fixture/google/token', '/__fixture/apple-token'):
        assert any(p == path for _, p, _ in routes), path
    report['server_side_ui'] = 'three bound pool accounts: apple+email, google+email, ' + (
        'email with a password' if signin_a else 'email')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, required=True, help='new evidence directory outside the repository')
    parser.add_argument('--build-dir', type=Path, help='DerivedData directory outside the repository')
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--owned-simulator', help='UDID of a simulator the caller created and will delete')
    target.add_argument('--build-only', action='store_true', help='L0 plus compiling the generated App')
    target.add_argument('--l0-only', action='store_true', help='server-side negatives only, no Xcode')
    parser.add_argument('--signin-a', action='store_true',
                        help='design A (#2546): Apple, Google and password register / sign-in / reset in the UI')
    args = parser.parse_args()
    # A kill from the caller unwinds like Ctrl-C, so the private PG, the API and the work directory are cleaned up.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or (args.build_dir and args.build_dir.resolve().is_relative_to(ROOT)):
        parser.error('keep generated projects and evidence outside the repository')
    if not args.l0_only and args.build_dir is None:
        parser.error('--build-dir is required unless --l0-only')
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    before = pin()
    report = dict(layer=LAYER, real_providers='NOT EXERCISED',
                  apple_sheet='REPLACED in the generated App copy by a local test provider (system sheet not shown)',
                  google='synthetic client ID; local authorization page and token endpoint; App PKCE/state/nonce code unchanged',
                  email='worker mailer captured in-process; the UI test reads the code from /__fixture/email-code',
                  not_covered=['real Apple / Google / email providers and the real client IDs, keys and mail (on Beta)',
                               'the system Sign in with Apple sheet (replaced in the generated copy)',
                               'the 409 link-code page in the UI (L0 covers the 409 answer over HTTP)',
                               'POST /v4/cleanup-devices: the local API is composed without the cleanup host, so it '
                               'answers 503 after sign-in; the App stays signed in and this run does not judge it',
                               'Chinese UI outside the interrupted sign-out case'],
                  source_pin=before, simulator=args.owned_simulator, requests=[], fixture=[])
    save = lambda: (output / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    started = time.monotonic()
    providers, mail = Providers(), Mail()
    work = Path(tempfile.mkdtemp(prefix='fl1-', dir=os.environ.get('CJ_FORMAL_L1_WORK', '/tmp')))
    try:
        with backend(work, providers, mail, report) as live:
            report['endpoint'] = live.base
            report['l0'] = l0(live.base, providers, mail, live.conninfo)
            report['l0_passed'] = sum(1 for c in report['l0'] if c['ok'])
            save()
            print(f"PASS L0: {report['l0_passed']} cases", flush=True)
            if not args.l0_only:
                report['requests'].clear()
                project = generate(output, live.base.replace('localhost', '127.0.0.1'), report, args.signin_a)
                save()
                ui(output, args.build_dir.resolve(), project, args.owned_simulator, report, args.signin_a)
                if args.owned_simulator:
                    server_side_ui_checks(live.conninfo, report, args.signin_a)
                    print('PASS L1: Apple, Google and ' + ('password register / sign-in / reset' if args.signin_a
                          else 'email') + ' sign-in -> sign-out on the simulator', flush=True)
        report['source_unchanged'] = pin() == before
        assert report['source_unchanged'], 'product sources changed during the run'
        report['result'] = 'passed'
    except BaseException as exc:
        report['result'] = 'failed: ' + type(exc).__name__ + ': ' + str(exc)[:500]
        raise
    finally:
        report['seconds'] = round(time.monotonic() - started)
        save()
        subprocess.run(['rm', '-rf', str(work)], check=False)


if __name__ == '__main__':
    main()
