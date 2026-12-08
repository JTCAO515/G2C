"""#2408 Apple token revocation (cj_auth.apple_revocation): client secret, Apple calls on a mock transport, sealing,
the worker service's queue, staging and retries. Synthetic keys and values only; Apple is never called."""
import threading
from urllib.parse import parse_qs

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
import httpx
import jwt
import pytest

from cj_auth import apple_revocation as ar

KEY = ec.generate_private_key(ec.SECP256R1())
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
CODE = 'c0123456789abcdef.0.rxyz.synthetic'
TEAM, KID, CLIENT = 'A1B2C3D4E5', 'K1L2M3N4P5', 'space.go2china.app'


def client(handler, **kw):
    return ar.AppleClient(TEAM, KID, PEM, CLIENT, transport=httpx.MockTransport(handler), clock=lambda: 1_800_000_000,
                          **kw)


def form(request):
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def test_client_secret_is_an_es256_jwt_apple_accepts():
    secret = client(lambda r: httpx.Response(500)).client_secret()
    assert jwt.get_unverified_header(secret) == dict(alg='ES256', kid=KID, typ='JWT')
    claims = jwt.decode(secret, KEY.public_key(), algorithms=['ES256'], audience='https://appleid.apple.com',
                        options=dict(verify_exp=False, verify_iat=False))
    assert claims == dict(iss=TEAM, iat=1_800_000_000, exp=1_800_000_300, aud='https://appleid.apple.com', sub=CLIENT)


@pytest.mark.parametrize('args', [
    ('a1b2c3d4e5', KID, PEM, CLIENT), (TEAM, 'K1', PEM, CLIENT), (TEAM, KID, PEM, ''), (TEAM, KID, b'not a key', CLIENT),
    (TEAM, KID, rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), CLIENT),
    (TEAM, KID, ec.generate_private_key(ec.SECP384R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), CLIENT)])
def test_client_refuses_a_malformed_configuration_without_echoing_it(args):
    with pytest.raises(ValueError) as refused:
        ar.AppleClient(*args)
    assert 'BEGIN' not in str(refused.value) and 'PRIVATE' not in str(refused.value)


def test_exchange_then_revoke_send_exactly_the_documented_forms():
    seen = []

    def apple(request):
        seen.append((str(request.url), form(request)))
        if request.url.path == '/auth/token':
            return httpx.Response(200, json=dict(access_token='at-1', token_type='Bearer', expires_in=3600,
                                                 refresh_token='rt-1', id_token='x.y.z'))
        return httpx.Response(200)
    c = client(apple)
    assert c.exchange(CODE) == ('rt-1', 'refresh_token')
    assert c.revoke('rt-1', 'refresh_token') is True
    (token_url, token_form), (revoke_url, revoke_form) = seen
    assert token_url == 'https://appleid.apple.com/auth/token' and revoke_url == 'https://appleid.apple.com/auth/revoke'
    assert set(token_form) == {'client_id', 'client_secret', 'code', 'grant_type'}
    assert token_form['grant_type'] == 'authorization_code' and token_form['code'] == CODE
    assert token_form['client_id'] == revoke_form['client_id'] == CLIENT
    assert set(revoke_form) == {'client_id', 'client_secret', 'token', 'token_type_hint'}
    assert revoke_form['token'] == 'rt-1' and revoke_form['token_type_hint'] == 'refresh_token'
    jwt.decode(revoke_form['client_secret'], KEY.public_key(), algorithms=['ES256'],
               audience='https://appleid.apple.com', options=dict(verify_exp=False, verify_iat=False))


def test_exchange_falls_back_to_the_access_token_and_gives_up_on_anything_else():
    assert client(lambda r: httpx.Response(200, json=dict(access_token='at-2'))).exchange(CODE) == ('at-2', 'access_token')
    for response in (httpx.Response(400, json=dict(error='invalid_grant')), httpx.Response(200, json=dict(x=1)),
                     httpx.Response(200, content=b'not json'), httpx.Response(302, headers=dict(location='https://x')),
                     httpx.Response(200, content=b'{"refresh_token":"rt-1","refresh_token":"rt-2"}'),
                     httpx.Response(200, content=b'{"refresh_token":"' + b'a' * ar.MAX_RESPONSE + b'"}')):
        assert client(lambda r, response=response: response).exchange(CODE) is None

    def down(request):
        raise httpx.ConnectError('down')
    assert client(down).exchange(CODE) is None
    called = []
    assert client(lambda r: called.append(r) or httpx.Response(200)).exchange('short') is None and not called


def test_revoke_is_true_only_on_apples_200():
    assert client(lambda r: httpx.Response(200)).revoke('t', 'access_token') is True
    for status in (400, 401, 429, 500, 503, 302):
        assert client(lambda r, status=status: httpx.Response(status)).revoke('t', 'refresh_token') is False

    def slow(request):
        raise httpx.ReadTimeout('slow')
    assert client(slow).revoke('t', 'refresh_token') is False


def test_sealing_round_trips_and_refuses_another_key_or_a_changed_byte():
    sealer = ar.Sealer(b'k' * 32)
    blob = sealer.seal('rt-secret', 'refresh_token')
    assert b'rt-secret' not in blob and 16 <= len(blob) <= 8192 and sealer.seal('rt-secret', 'refresh_token') != blob
    assert sealer.open(blob) == ('rt-secret', 'refresh_token') and sealer.open(memoryview(blob)) == ('rt-secret', 'refresh_token')
    with pytest.raises(Exception):
        ar.Sealer(b'o' * 32).open(blob)
    with pytest.raises(Exception):
        sealer.open(blob[:-1] + bytes([blob[-1] ^ 1]))
    for key in (b'short', 'k' * 32, b'k' * 31):
        with pytest.raises(ValueError):
            ar.Sealer(key)
    with pytest.raises(ValueError):
        sealer.seal('rt', 'id_token')
    assert 'k' * 8 not in repr(sealer)


class FakeApple:
    def __init__(self, exchange=('rt-9', 'refresh_token'), revoke=True):
        self.result, self.ok, self.revoked = exchange, revoke, []

    def exchange(self, code):
        return self.result

    def revoke(self, token, hint):
        self.revoked.append((token, hint))
        return self.ok


class FakeDatabase:
    """Records statements; `rows` answers the retry SELECT."""

    def __init__(self, rows=(), fail=False):
        self.statements, self.rows, self.fail = [], list(rows), fail

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        if self.fail:
            raise RuntimeError('database down')
        self.statements.append((' '.join(sql.split()), params))
        return self

    def fetchall(self):
        return self.rows


def test_a_revoked_token_or_a_failed_exchange_leaves_nothing():
    for apple, outcome in ((FakeApple(), 'done'), (FakeApple(exchange=None), 'exchange_failed')):
        db, lines = FakeDatabase(), []
        assert ar.Revocation(apple, ar.Sealer(b'k' * 32), db, log=lines.append).handle(CODE) == outcome
        assert db.statements == [] and lines == ['APPLE_REVOCATION_' + outcome.upper()]


def test_a_failed_revocation_stages_the_sealed_token_for_seven_days():
    db, lines, sealer = FakeDatabase(), [], ar.Sealer(b'k' * 32)
    assert ar.Revocation(FakeApple(revoke=False), sealer, db, log=lines.append).handle(CODE) == 'staged'
    (sql, (revocation_id, blob)), = db.statements
    assert sql.startswith('INSERT INTO public.cj_signin_revocation(revocation_id,token_ciphertext,expires_at)')
    assert "interval '7 days'" in sql and ar.re.fullmatch(r'[A-Za-z0-9_-]{22,64}', revocation_id)
    assert sealer.open(blob) == ('rt-9', 'refresh_token') and lines == ['APPLE_REVOCATION_STAGED']
    lines.clear()
    down = ar.Revocation(FakeApple(revoke=False), sealer, FakeDatabase(fail=True), log=lines.append)
    assert down.handle(CODE) == 'stage_failed' and lines == ['APPLE_REVOCATION_STAGE_FAILED RuntimeError']


def test_retry_marks_done_counts_failures_and_never_logs_a_token():
    sealer = ar.Sealer(b'k' * 32)
    rows = [('id-ok-0123456789abcdefghij', sealer.seal('rt-a', 'refresh_token')),
            ('id-bad-0123456789abcdefghij', ar.Sealer(b'o' * 32).seal('rt-b', 'refresh_token'))]
    db, lines, apple = FakeDatabase(rows), [], FakeApple()
    assert ar.Revocation(apple, sealer, db, log=lines.append).retry() == (1, 1)
    select, done, attempt = db.statements
    assert 'done_at IS NULL AND expires_at>clock_timestamp() AND attempts<%s' in select[0] and select[1] == (100, 50)
    assert 'ORDER BY attempts,created_at LIMIT %s' in select[0]  # fresh rows are not starved by unopenable ones
    assert done[0].startswith('UPDATE public.cj_signin_revocation SET done_at=clock_timestamp(),token_ciphertext=NULL')
    assert done[1] == ('id-ok-0123456789abcdefghij',)
    assert attempt[0].startswith('UPDATE public.cj_signin_revocation SET attempts=attempts+1') and \
        attempt[1] == ('id-bad-0123456789abcdefghij', 100)
    assert apple.revoked == [('rt-a', 'refresh_token')] and lines == ['APPLE_REVOCATION_RETRY done=1 failed=1']


def test_submit_never_blocks_and_takes_only_a_code():
    service = ar.Revocation(FakeApple(), ar.Sealer(b'k' * 32), FakeDatabase(), queue_size=2)
    assert service.submit(CODE) and service.submit(CODE)
    assert service.submit(CODE) is False  # full: answered at once
    assert service.submit('short') is False and service.submit(None) is False and service.submit('a b' * 10) is False


def test_running_threads_handle_codes_and_retries_and_stop():
    handled = threading.Event()

    class Apple(FakeApple):
        def revoke(self, token, hint):
            handled.set()
            return True
    lines = []
    service = ar.Revocation(Apple(), ar.Sealer(b'k' * 32), FakeDatabase(), log=lines.append)
    with service.running(every=0.05):
        assert service.submit(CODE)
        assert handled.wait(5)
    assert 'APPLE_REVOCATION_DONE' in lines
    assert not any(t.name.startswith('apple-revocation') and t.is_alive() for t in threading.enumerate())


def test_logs_and_reprs_hold_no_secret():
    c = client(lambda r: httpx.Response(200))
    assert 'BEGIN' not in repr(c) and TEAM in repr(c)
    source = open(ar.__file__).read()
    assert 'log(' in source and not any(word in line for line in source.splitlines() if 'self.log(' in line
                                       for word in ('code)', 'token)', '+code', '+token', '{code', '{token'))
