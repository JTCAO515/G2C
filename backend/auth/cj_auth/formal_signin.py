"""Formal sign-in, worker side (ADR-0011, contract ACCOUNT-SIGNIN@1, migration 0063).

Only the Demo signing worker constructs FormalSignin: it alone holds the cj_signin_worker connection and the
two HMAC keys. The API process reaches it through the private signer socket. Nothing here signs a session:
callers get an account scope back and sign with the existing worker key and Demo rules.

Write order: inside one transaction, identity rows are written before any challenge row is locked or updated
(the account-erasure hook retires the pool row, then takes SHARE on identity and challenge; 0063 review P2-4).
Codes are therefore read without FOR UPDATE and consumed by a conditional UPDATE whose row count decides
(P2 review P2-1); a nonce is never touched by erasure and keeps its row lock. The 5-try cap on a code assumes the
signer serves one request at a time (single-threaded UnixStreamServer): a concurrent signer must count the try
before comparing.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
import threading
import unicodedata

import jwt
import psycopg

PROVIDERS = ('apple', 'google')
METHODS = ('apple', 'google', 'email')
ADMISSIONS = ('closed', 'allowlist', 'open')
SCOPE_PREFIX = 'local:https://local.g2c.invalid:'
SUBJECT = re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')
CHALLENGE_ID = re.compile(r'[A-Za-z0-9_-]{22,64}')
NONCE = re.compile(r'[A-Za-z0-9_-]{43}')
CODE = re.compile(r'[0-9]{6}')
HEX64 = re.compile(r'[a-f0-9]{64}')
MAIL_SLOTS = threading.BoundedSemaphore(8)  # background code mails in flight
VALIDITY = timedelta(minutes=10)
MAX_ATTEMPTS = 5
EMAIL_PER_HOUR, EMAIL_PER_DAY = 5, 10
LEEWAY_SECONDS = 60
APPLE_ISSUER = 'https://appleid.apple.com'
GOOGLE_ISSUERS = ('https://accounts.google.com', 'accounts.google.com')
APPLE_RELAY = 'privaterelay.appleid.com'


class Denied(Exception):
    """401: invalid token, nonce or code."""


class NotOpen(Exception):
    """403: identity unknown and not admitted."""


class LinkRequired(Exception):
    """409: a link code was sent to the verified email held by another account."""

    def __init__(self, challenge_id, expires_at):
        super().__init__('account link required')
        self.challenge_id, self.expires_at = challenge_id, expires_at


class Unavailable(Exception):
    """503: dependency failure or pool exhausted."""


def normalize_email(value):
    if type(value) is not str:
        raise ValueError('email required')
    email = unicodedata.normalize('NFKC', value.strip()).lower()
    local, at, domain = email.rpartition('@')
    if (not at or not local or not domain or len(email) > 254 or '.' not in domain
            or any(c.isspace() or ord(c) < 0x21 for c in email) or email.count('@') != 1):
        raise ValueError('email required')
    return email


def _mac(key, *parts):
    return hmac.new(key, b'\x00'.join(p.encode('utf-8') for p in parts), hashlib.sha256).hexdigest()


def nonce_hash(nonce):
    """What the App hands the provider and what the token's nonce claim must equal."""
    return hashlib.sha256(nonce.encode('ascii')).hexdigest()


@dataclass(frozen=True)
class Claims:
    provider: str
    sub: str
    email: str | None
    email_verified: bool


@dataclass(frozen=True)
class ProviderProfile:
    """Fixed-claim verification profile for one provider; the original strict path is not loosened."""
    provider: str
    audience: str
    keys: object  # callable kid -> public key or None (JWKS source chosen by the deployment)

    def __post_init__(self):
        if self.provider not in PROVIDERS or type(self.audience) is not str or not self.audience or not callable(self.keys):
            raise ValueError('explicit provider profile required')

    def verify(self, token, nonce):
        if type(token) is not str or not 0 < len(token) <= 8192:
            raise Denied('token shape')
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise Denied('token header') from exc
        if header.get('alg') != 'RS256' or type(header.get('kid')) is not str or set(header) - {'alg', 'kid', 'typ'}:
            raise Denied('token header')
        key = self.keys(header['kid'])
        if key is None:
            raise Denied('unknown key')
        try:
            claims = jwt.decode(token, key, algorithms=['RS256'], audience=self.audience,
                                leeway=LEEWAY_SECONDS,
                                options={'require': ['iss', 'aud', 'exp', 'iat', 'sub', 'nonce'], 'verify_iss': False})
        except jwt.PyJWTError as exc:
            raise Denied('token claims') from exc
        issuer = claims['iss']
        if (self.provider == 'apple' and issuer != APPLE_ISSUER
                or self.provider == 'google' and issuer not in GOOGLE_ISSUERS):
            raise Denied('issuer')
        if self.provider == 'google' and 'azp' in claims and claims['azp'] != self.audience:
            raise Denied('azp')
        if type(claims['aud']) is not str:
            raise Denied('audience')
        if type(claims['nonce']) is not str or not hmac.compare_digest(claims['nonce'], nonce_hash(nonce)):
            raise Denied('nonce')
        sub = claims['sub']
        if type(sub) is not str or not 0 < len(sub) <= 255:
            raise Denied('subject')
        email, verified = None, False
        if type(claims.get('email')) is str:
            try:
                email = normalize_email(claims['email'])
            except ValueError:
                email = None
        raw = claims.get('email_verified')
        flag = raw is True or raw == 'true'
        if email is not None and flag:
            domain = email.rpartition('@')[2]
            if self.provider == 'apple':
                verified = domain != APPLE_RELAY
            else:  # Google: non-Google domains may carry a stale verification state
                verified = domain == 'gmail.com' or type(claims.get('hd')) is str
        return Claims(self.provider, sub, email, verified)


class Mailer:
    """Sends a 6-digit code. Implementations: LogMailer (local), cj_auth.directmail.DirectMail (behind a switch)."""

    def send_code(self, email, code, language):
        raise NotImplementedError


@dataclass(frozen=True, repr=False)
class Configuration:
    methods: tuple
    admission: str
    allowlist: frozenset
    identity_key: bytes
    code_key: bytes
    profiles: dict

    def __post_init__(self):
        if (type(self.methods) is not tuple or len(set(self.methods)) != len(self.methods)
                or any(m not in METHODS for m in self.methods)
                or self.admission not in ADMISSIONS
                or any(type(d) is not str or HEX64.fullmatch(d) is None for d in self.allowlist)
                or type(self.identity_key) is not bytes or len(self.identity_key) < 32
                or type(self.code_key) is not bytes or len(self.code_key) < 32
                or hmac.compare_digest(self.identity_key, self.code_key)
                or any(p not in self.profiles for p in self.methods if p in PROVIDERS)):
            raise ValueError('explicit formal sign-in configuration required')


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


class FormalSignin:
    def __init__(self, configuration, connect, mailer, *, log=lambda line: None):
        """`connect` opens a cj_signin_worker connection (autocommit off)."""
        self.c, self.connect, self.mailer, self.log = configuration, connect, mailer, log

    # Digests --------------------------------------------------------------------------------
    def identity_digest(self, provider, sub):
        return _mac(self.c.identity_key, provider, sub)

    def email_digest(self, email):
        return _mac(self.c.identity_key, 'email', normalize_email(email))

    def _secret(self, kind, challenge_id, secret):
        return _mac(self.c.code_key, kind, challenge_id, secret)

    def _admitted(self, email_digest):
        if self.c.admission == 'open':
            return True
        return self.c.admission == 'allowlist' and email_digest is not None and email_digest in self.c.allowlist

    # Nonce ----------------------------------------------------------------------------------
    def issue_nonce(self, method):
        if method not in PROVIDERS or method not in self.c.methods:
            raise ValueError('method not enabled')
        challenge_id, nonce = secrets.token_urlsafe(16), secrets.token_urlsafe(32)
        with self._tx() as cur:
            expires = cur.execute(
                "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,expires_at) "
                "VALUES (%s,'nonce',%s,clock_timestamp()+%s) RETURNING expires_at",
                (challenge_id, self._secret('nonce', challenge_id, nonce), VALIDITY)).fetchone()[0]
        return dict(nonce_id=challenge_id, nonce=nonce, expires_at=_iso(expires))

    # Email code -----------------------------------------------------------------------------
    def email_challenge(self, email, language):
        """Always returns a challenge id; sends only when admitted or held, and under the per-email limits."""
        if 'email' not in self.c.methods or language not in ('en', 'zh'):
            raise ValueError('method not enabled')
        normalized = normalize_email(email)
        digest = self.email_digest(normalized)
        challenge_id, code = secrets.token_urlsafe(16), f'{secrets.randbelow(10**6):06d}'
        with self._tx() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (digest,))
            held = cur.execute("SELECT 1 FROM cj_signin_identity WHERE provider='email' AND identity_digest=%s",
                               (digest,)).fetchone() is not None
            send = (held or self._admitted(digest)) and self._under_limit(cur, digest)
            if send:
                expires = cur.execute(
                    "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,expires_at) "
                    "VALUES (%s,'email_code',%s,%s,clock_timestamp()+%s) RETURNING expires_at",
                    (challenge_id, self._secret('code', challenge_id, code), digest, VALIDITY)).fetchone()[0]
            else:  # same answer, no row: the id matches nothing, so any code for it is denied
                expires = cur.execute('SELECT clock_timestamp()+%s', (VALIDITY,)).fetchone()[0]
        if send:  # off the request path: the answer time must not say whether a code was sent (P2 review P2-4)
            if MAIL_SLOTS.acquire(blocking=False):
                try:
                    threading.Thread(target=self._send_slot, args=(normalized, code, language), daemon=True).start()
                except Exception:  # noqa: BLE001 - never leak a slot
                    MAIL_SLOTS.release()
                    self.log('ACCOUNT_SIGNIN_MAIL_BUSY')
            else:  # bounded: a slow mailer never piles up threads; the code row simply expires unused
                self.log('ACCOUNT_SIGNIN_MAIL_BUSY')
        return dict(challenge_id=challenge_id, expires_at=_iso(expires))

    def _send_slot(self, email, code, language):
        try:
            self._send(email, code, language)
        finally:
            MAIL_SLOTS.release()

    def _send(self, email, code, language):
        try:
            self.mailer.send_code(email, code, language)
        except Exception as exc:  # noqa: BLE001 - logged by kind only, never the address or code
            self.log('ACCOUNT_SIGNIN_MAIL_FAILED ' + type(exc).__name__)

    # Sign-in --------------------------------------------------------------------------------
    def sign_in_token(self, method, nonce_id, nonce, token):
        """Returns the account scope. Raises Denied / NotOpen / LinkRequired / Unavailable."""
        if method not in PROVIDERS or method not in self.c.methods:
            raise ValueError('method not enabled')
        if type(nonce_id) is not str or CHALLENGE_ID.fullmatch(nonce_id) is None or type(nonce) is not str \
                or NONCE.fullmatch(nonce) is None:
            raise Denied('nonce shape')
        claims = self.c.profiles[method].verify(token, nonce)
        identity = self.identity_digest(method, claims.sub)
        email_digest = self.email_digest(claims.email) if claims.email_verified else None
        for attempt in (0, 1):
            try:
                with self._tx() as cur:
                    row = cur.execute(
                        "SELECT secret_digest,expires_at>clock_timestamp() FROM cj_signin_challenge "
                        "WHERE challenge_id=%s AND kind='nonce' FOR UPDATE", (nonce_id,)).fetchone()
                    if (row is None or not row[1]
                            or not hmac.compare_digest(row[0], self._secret('nonce', nonce_id, nonce))):
                        raise Denied('nonce')
                    outcome = self._resolve(cur, method, identity, email_digest)
                    # Identity rows (if any) are written; only now touch the challenge.
                    cur.execute('UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at=clock_timestamp() '
                                'WHERE challenge_id=%s', (nonce_id,))
                if type(outcome) is tuple:  # committed link code: send it to the verified email, then 409
                    link, code = outcome
                    if code is not None:
                        self._send(claims.email, code, 'en')
                    raise link
                return outcome
            except psycopg.errors.UniqueViolation:
                if attempt:
                    raise Unavailable('identity race')  # the second read finds the winner's binding

    def _resolve(self, cur, provider, identity, email_digest):
        # One statement reads the identity and its account state together: two separate reads could straddle a
        # concurrent first sign-in's commit and take a fresh binding for a retired one.
        bound = cur.execute('SELECT i.scope,p.state FROM cj_signin_identity i JOIN cj_signin_pool p USING (scope) '
                            'WHERE i.provider=%s AND i.identity_digest=%s', (provider, identity)).fetchone()
        if bound is not None and bound[1] != 'bound':
            raise Denied('account retired')  # bound to a revoked account: never a second account
        if bound is not None:
            # An erasure that committed after the read leaves nothing to touch: no session (P2 review P2-2).
            if cur.execute('UPDATE cj_signin_identity SET last_signin_at=clock_timestamp() '
                           'WHERE provider=%s AND identity_digest=%s', (provider, identity)).rowcount != 1:
                raise Denied('identity gone')
            return bound[0]
        if email_digest is not None:
            holder = cur.execute('SELECT i.scope,p.state FROM cj_signin_identity i JOIN cj_signin_pool p USING (scope) '
                                 "WHERE i.provider='email' AND i.identity_digest=%s", (email_digest,)).fetchone()
            if holder is not None:
                if holder[1] != 'bound':
                    raise Denied('account retired')
                return self._link_code(cur, provider, identity, email_digest, holder[0])
        if not self._admitted(email_digest):
            raise NotOpen()
        scope = self._claim(cur)
        cur.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                    (provider, identity, scope))
        if email_digest is not None:
            cur.execute("INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES ('email',%s,%s)",
                        (email_digest, scope))
        return scope

    def _link_code(self, cur, provider, identity, email_digest, scope):
        """Never merges automatically: the caller sends the code to the verified email the account holds."""
        challenge_id, code = secrets.token_urlsafe(16), f'{secrets.randbelow(10**6):06d}'
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (email_digest,))
        if not self._under_limit(cur, email_digest):  # same per-address limits as email codes (P2 review P2-5)
            expires = cur.execute('SELECT clock_timestamp()+%s', (VALIDITY,)).fetchone()[0]
            return LinkRequired(challenge_id, _iso(expires)), None
        expires = cur.execute(
            "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,link_provider,"
            "link_identity_digest,link_scope,expires_at) VALUES (%s,'link_code',%s,%s,%s,%s,%s,clock_timestamp()+%s) "
            'RETURNING expires_at',
            (challenge_id, self._secret('code', challenge_id, code), email_digest, provider, identity, scope,
             VALIDITY)).fetchone()[0]
        return LinkRequired(challenge_id, _iso(expires)), code

    @staticmethod
    def _under_limit(cur, email_digest):
        hour, day = cur.execute(
            "SELECT count(*) FILTER (WHERE created_at > clock_timestamp()-interval '1 hour'),count(*) "
            "FROM cj_signin_challenge WHERE email_digest=%s AND created_at > clock_timestamp()-interval '1 day'",
            (email_digest,)).fetchone()
        return hour < EMAIL_PER_HOUR and day < EMAIL_PER_DAY

    def _claim(self, cur):
        row = cur.execute("SELECT scope FROM cj_signin_pool WHERE state='unbound' ORDER BY created_at "
                          'LIMIT 1 FOR UPDATE SKIP LOCKED').fetchone()
        if row is None:
            self.log('ACCOUNT_POOL_EXHAUSTED')
            raise Unavailable('pool exhausted')
        cur.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (row[0],))
        return row[0]

    def sign_in_code(self, method, challenge_id, code):
        """method email: sign in (or open) the account holding the email; method link: bind and sign in."""
        if method == 'email' and 'email' not in self.c.methods or method not in ('email', 'link'):
            raise ValueError('method not enabled')
        if type(challenge_id) is not str or CHALLENGE_ID.fullmatch(challenge_id) is None \
                or type(code) is not str or CODE.fullmatch(code) is None:
            raise Denied('code shape')
        kind = 'email_code' if method == 'email' else 'link_code'
        for attempt in (0, 1):
            try:
                with self._tx() as cur:
                    # No row lock here: erasure locks identity before challenge (module docstring).
                    row = cur.execute(
                        'SELECT secret_digest,expires_at>clock_timestamp(),attempts,email_digest,link_provider,'
                        'link_identity_digest,link_scope FROM cj_signin_challenge '
                        'WHERE challenge_id=%s AND kind=%s AND consumed_at IS NULL', (challenge_id, kind)).fetchone()
                    if row is None or not row[1] or row[2] >= MAX_ATTEMPTS or row[3] is None:
                        raise Denied('challenge')
                    if not hmac.compare_digest(row[0], self._secret('code', challenge_id, code)):
                        cur.execute('UPDATE cj_signin_challenge SET attempts=attempts+1 '
                                    'WHERE challenge_id=%s AND attempts<%s', (challenge_id, MAX_ATTEMPTS))
                        wrong = True
                    else:
                        wrong = False
                        if method == 'email':
                            scope = self._resolve_email(cur, row[3])
                        else:
                            scope = self._bind_link(cur, row[4], row[5], row[6])
                        # Exactly one request consumes the code; a concurrent twin rolls back its writes.
                        if cur.execute('UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at=clock_timestamp() '
                                       'WHERE challenge_id=%s AND consumed_at IS NULL AND attempts<%s '
                                       'AND expires_at>clock_timestamp()',
                                       (challenge_id, MAX_ATTEMPTS)).rowcount != 1:
                            raise Denied('challenge spent')
                if wrong:
                    raise Denied('code')
                return scope
            except psycopg.errors.UniqueViolation:
                if attempt:
                    raise Unavailable('identity race')

    def _resolve_email(self, cur, email_digest):
        held = cur.execute("SELECT i.scope,p.state FROM cj_signin_identity i JOIN cj_signin_pool p USING (scope) "
                           "WHERE i.provider='email' AND i.identity_digest=%s", (email_digest,)).fetchone()
        if held is not None and held[1] != 'bound':
            raise Denied('account retired')  # one statement: see _resolve
        if held is not None:
            if cur.execute("UPDATE cj_signin_identity SET last_signin_at=clock_timestamp() "
                           "WHERE provider='email' AND identity_digest=%s", (email_digest,)).rowcount != 1:
                raise Denied('identity gone')
            return held[0]
        if not self._admitted(email_digest):
            raise NotOpen()
        scope = self._claim(cur)
        cur.execute("INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES ('email',%s,%s)",
                    (email_digest, scope))
        return scope

    def _bind_link(self, cur, provider, identity, scope):
        if cur.execute("SELECT state FROM cj_signin_pool WHERE scope=%s", (scope,)).fetchone() != ('bound',):
            raise Denied('link target')
        existing = cur.execute('SELECT scope FROM cj_signin_identity WHERE provider=%s AND identity_digest=%s',
                               (provider, identity)).fetchone()
        if existing is not None:  # already linked (e.g. a retried request)
            if existing[0] != scope:
                raise Denied('identity bound elsewhere')
            return scope
        if cur.execute('SELECT 1 FROM cj_signin_identity WHERE scope=%s AND provider=%s',
                       (scope, provider)).fetchone() is not None:
            raise Denied('account already has this method')  # ADR-0011: no second identity per method
        cur.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                    (provider, identity, scope))  # unique (scope, provider): one per method per account
        return scope

    # Renewal --------------------------------------------------------------------------------
    def account_active(self, scope):
        """Bound (not retired) and still holding at least one identity."""
        with self._tx() as cur:
            return cur.execute("SELECT EXISTS (SELECT 1 FROM cj_signin_pool p WHERE p.scope=%s AND p.state='bound' "
                               'AND EXISTS (SELECT 1 FROM cj_signin_identity i WHERE i.scope=p.scope))',
                               (scope,)).fetchone()[0]

    @contextmanager
    def _tx(self):
        """One transaction: commits when the block ends normally, rolls back on any exception."""
        try:
            connection = self.connect()
        except psycopg.Error as exc:
            raise Unavailable('signin database') from exc
        try:
            with connection:
                yield connection.cursor()
        except psycopg.errors.UniqueViolation:
            raise
        except psycopg.Error as exc:
            raise Unavailable('signin database') from exc
