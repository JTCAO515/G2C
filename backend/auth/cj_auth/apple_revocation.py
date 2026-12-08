"""Apple token revocation at account deletion (#2408; ADR-0011; CLEANUP-API@1.1; App Store Review Guideline 5.1.1(v)).

At deletion the App asks Apple for a fresh authorization and sends its authorization code with the confirmation. The
API hands the code to the worker over the signer socket (ACCOUNT-apple-revocation.1) once the deletion is confirmed;
the worker only queues it there, so the single-threaded signer never waits on Apple. A background thread then:

  1. signs a client secret (ES256 JWT, five minutes) with the Sign in with Apple key: iss Team ID, sub the App's
     client id (the Apple audience), aud https://appleid.apple.com, kid the Key ID;
  2. exchanges the code at POST /auth/token (grant_type authorization_code);
  3. revokes the refresh token (or, without one, the access token) at POST /auth/revoke at once.

Nothing is kept when that works. When the exchange worked but the revocation did not, the token is sealed with
AES-GCM under a worker-only key and staged in cj_signin_revocation (not linked to any account, at most 7 days,
migration 0063); a second thread retries every 15 minutes and destroys the ciphertext on success. The code itself is
never stored: a code that cannot be exchanged is only counted in the log. Failures never change the deletion.

Sources, read 2026-12-08:
  https://developer.apple.com/documentation/sign_in_with_apple/generate_and_validate_tokens
  https://developer.apple.com/documentation/sign_in_with_apple/revoke_tokens
  https://developer.apple.com/documentation/accountorganizationaldatasharing/creating-a-client-secret
Logs carry fixed words and counts only: never a code, a token, a key or a response body.
"""
from contextlib import contextmanager
import json
import queue
import re
import secrets
import threading
import time

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import load_pem_private_key
import httpx
import jwt

from cj_strict_json import reject_duplicates

APPLE = 'https://appleid.apple.com'
TOKEN_URL = APPLE + '/auth/token'
REVOKE_URL = APPLE + '/auth/revoke'
TEAM_OR_KEY = re.compile(r'[A-Z0-9]{10}')
CLIENT_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9.-]{0,254}')
CODE = re.compile(r'[A-Za-z0-9._-]{16,1024}')  # what the API forwards; Apple's codes are dot-separated [a-z0-9]
TOKEN = re.compile(r'[\x21-\x7e]{1,4096}')
SECRET_SECONDS = 300
TIMEOUT = httpx.Timeout(3.0)
MAX_RESPONSE = 16 * 1024
QUEUE_SIZE = 32
RETRY_EVERY = 900  # seconds
RETRY_BATCH = 50
MAX_ATTEMPTS = 100  # the table's own bound
AAD = b'cj_signin_revocation.1'
HINTS = ('refresh_token', 'access_token')


class Sealer:
    """AES-256-GCM over {"t": token, "h": hint}; a random 96-bit nonce leads the ciphertext."""

    def __init__(self, key):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError('explicit 32-byte revocation key required')
        self.__aead = AESGCM(key)

    def __repr__(self):
        return 'Sealer(AES-256-GCM)'

    def seal(self, token, hint):
        if type(token) is not str or TOKEN.fullmatch(token) is None or hint not in HINTS:
            raise ValueError('explicit Apple token required')
        nonce = secrets.token_bytes(12)
        plain = json.dumps(dict(t=token, h=hint), separators=(',', ':')).encode('ascii')
        return nonce + self.__aead.encrypt(nonce, plain, AAD)

    def open(self, blob):
        blob = bytes(blob)
        value = json.loads(self.__aead.decrypt(blob[:12], blob[12:], AAD))
        if (type(value) is not dict or set(value) != {'t', 'h'} or type(value['t']) is not str
                or TOKEN.fullmatch(value['t']) is None or value['h'] not in HINTS):
            raise ValueError('sealed Apple token not understood')
        return value['t'], value['h']


class AppleClient:
    """`transport` is for tests only (an httpx transport); production verifies TLS, takes no proxy from the
    environment and follows no redirect."""

    def __init__(self, team_id, key_id, private_key_pem, client_id, *, transport=None, clock=time.time):
        if type(team_id) is not str or TEAM_OR_KEY.fullmatch(team_id) is None:
            raise ValueError('explicit Apple team id required')
        if type(key_id) is not str or TEAM_OR_KEY.fullmatch(key_id) is None:
            raise ValueError('explicit Apple key id required')
        if type(client_id) is not str or CLIENT_ID.fullmatch(client_id) is None:
            raise ValueError('explicit Apple client id required')
        try:
            key = load_pem_private_key(private_key_pem, password=None)
        except (TypeError, ValueError):
            raise ValueError('explicit Apple private key required') from None
        if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != 'secp256r1':
            raise ValueError('explicit Apple private key required')
        self.team_id, self.key_id, self.client_id = team_id, key_id, client_id
        self.__key, self._transport, self._clock = key, transport, clock

    def __repr__(self):
        return f'AppleClient(team_id={self.team_id!r}, key_id={self.key_id!r}, client_id={self.client_id!r})'

    def client_secret(self):
        now = int(self._clock())
        return jwt.encode(dict(iss=self.team_id, iat=now, exp=now + SECRET_SECONDS, aud=APPLE, sub=self.client_id),
                          self.__key, algorithm='ES256', headers=dict(kid=self.key_id))

    def _post(self, url, form):
        """(status, parsed JSON or None); any transport failure is (None, None)."""
        try:
            with httpx.Client(transport=self._transport, timeout=TIMEOUT, follow_redirects=False,
                              trust_env=False) as client:
                with client.stream('POST', url, data=form, headers={'Accept': 'application/json',
                                                                     'Accept-Encoding': 'identity'}) as response:
                    raw = b''
                    if response.status_code == 200:  # a refusal's body is never read
                        for chunk in response.iter_bytes():
                            raw += chunk
                            if len(raw) > MAX_RESPONSE:
                                return response.status_code, None
                    try:
                        value = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate Apple member')) if raw else None
                    except ValueError:
                        value = None
                    return response.status_code, value
        except httpx.HTTPError:
            return None, None

    def exchange(self, code):
        """(token, hint) or None: a code is used once and never kept, so any failure ends here."""
        if type(code) is not str or CODE.fullmatch(code) is None:
            return None
        status, value = self._post(TOKEN_URL, dict(client_id=self.client_id, client_secret=self.client_secret(),
                                                   code=code, grant_type='authorization_code'))
        if status != 200 or type(value) is not dict:
            return None
        for hint in HINTS:
            token = value.get(hint)
            if type(token) is str and TOKEN.fullmatch(token):
                return token, hint
        return None

    def revoke(self, token, hint):
        """True only on Apple's 200."""
        status, _ = self._post(REVOKE_URL, dict(client_id=self.client_id, client_secret=self.client_secret(),
                                                token=token, token_type_hint=hint))
        return status == 200


_STAGE = """INSERT INTO public.cj_signin_revocation(revocation_id,token_ciphertext,expires_at)
    VALUES (%s,%s,clock_timestamp()+interval '7 days')"""
_DUE = """SELECT revocation_id,token_ciphertext FROM public.cj_signin_revocation
    WHERE done_at IS NULL AND expires_at>clock_timestamp() AND attempts<%s ORDER BY attempts,created_at LIMIT %s"""
_DONE = """UPDATE public.cj_signin_revocation SET done_at=clock_timestamp(),token_ciphertext=NULL
    WHERE revocation_id=%s AND done_at IS NULL"""
_ATTEMPT = """UPDATE public.cj_signin_revocation SET attempts=attempts+1
    WHERE revocation_id=%s AND done_at IS NULL AND attempts<%s"""


class Revocation:
    """The worker's revocation service. `connect` opens a cj_signin_worker connection (commit on leaving `with`)."""

    def __init__(self, client, sealer, connect, *, log=lambda line: None, queue_size=QUEUE_SIZE):
        self.client, self.sealer, self.connect, self.log = client, sealer, connect, log
        self._codes = queue.Queue(queue_size)

    def submit(self, code):
        """Called under the signer lock: never blocks. False when the code is malformed or the queue is full."""
        if type(code) is not str or CODE.fullmatch(code) is None:
            return False
        try:
            self._codes.put_nowait(code)
        except queue.Full:
            self.log('APPLE_REVOCATION_BUSY')
            return False
        return True

    def handle(self, code):
        pair = self.client.exchange(code)
        if pair is None:
            self.log('APPLE_REVOCATION_EXCHANGE_FAILED')
            return 'exchange_failed'
        if self.client.revoke(*pair):
            self.log('APPLE_REVOCATION_DONE')
            return 'done'
        try:
            with self.connect() as connection:
                connection.execute(_STAGE, (secrets.token_urlsafe(32), self.sealer.seal(*pair)))
        except Exception as error:  # noqa: BLE001 - the deletion is already done; only a class name is logged
            self.log('APPLE_REVOCATION_STAGE_FAILED ' + type(error).__name__)
            return 'stage_failed'
        self.log('APPLE_REVOCATION_STAGED')
        return 'staged'

    def retry(self, *, batch=RETRY_BATCH):
        """One pass over staged tokens: (done, failed). Apple is called outside any transaction."""
        with self.connect() as connection:
            rows = connection.execute(_DUE, (MAX_ATTEMPTS, batch)).fetchall()
        done = failed = 0
        for revocation_id, ciphertext in rows:
            try:
                ok = self.client.revoke(*self.sealer.open(ciphertext))
            except Exception:  # noqa: BLE001 - an unreadable row only counts an attempt until it expires
                ok = False
            with self.connect() as connection:
                connection.execute(_DONE if ok else _ATTEMPT, (revocation_id,) if ok else (revocation_id, MAX_ATTEMPTS))
            done, failed = done + ok, failed + (not ok)
        if rows:
            self.log(f'APPLE_REVOCATION_RETRY done={done} failed={failed}')
        return done, failed

    @contextmanager
    def running(self, *, every=RETRY_EVERY):
        """Two daemon threads: new codes (5-minute codes never wait behind a retry pass) and the retry pass."""
        stop = threading.Event()

        def codes():
            while (code := self._codes.get()) is not None:
                try:
                    self.handle(code)
                except Exception as error:  # noqa: BLE001 - one broken code never stops the thread
                    self.log('APPLE_REVOCATION_FAILED ' + type(error).__name__)

        def retries():
            while not stop.wait(every):
                try:
                    self.retry()
                except Exception as error:  # noqa: BLE001 - a database outage waits for the next pass
                    self.log('APPLE_REVOCATION_RETRY_FAILED ' + type(error).__name__)

        threads = [threading.Thread(target=codes, name='apple-revocation-codes', daemon=True),
                   threading.Thread(target=retries, name='apple-revocation-retries', daemon=True)]
        for thread in threads:
            thread.start()
        try:
            yield self
        finally:
            stop.set()
            try:
                self._codes.put(None, timeout=1)
            except queue.Full:
                pass
            for thread in threads:
                thread.join(timeout=5)
