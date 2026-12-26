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

Password (ADR-0013, ACCOUNT-SIGNIN@1.1, migration 0065): hashing runs on the worker's separate password lane, never
on the signer thread. password-setup does its code check and writes under SIGNER_LOCK, which the signer also holds
for every request, so code checks stay one at a time. Password sign-in touches no challenge: it counts a failure in
a transaction of its own before comparing. A password is never logged, raised, returned or stored (only its hash).
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import base64
import functools
import hashlib
import hmac
from pathlib import Path
import re
import secrets
import threading
import unicodedata

import jwt
import psycopg

from .directmail import SUPPORTED_LANGUAGES as EMAIL_LANGUAGES, normalize_language as normalize_email_language

PROVIDERS = ('apple', 'google')
METHODS = ('apple', 'google', 'email', 'password')
CODE_METHODS = ('email', 'password')  # either one opens the email-challenge route (password needs it for setup)
ADMISSIONS = ('closed', 'allowlist', 'open')
SCOPE_PREFIX = 'local:https://local.g2c.invalid:'
SUBJECT = re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')
DYNAMIC_ALPHABET = 'abcdefghijklmnopqrstuvwxyz0123456789'
CHALLENGE_ID = re.compile(r'[A-Za-z0-9_-]{22,64}')
NONCE = re.compile(r'[A-Za-z0-9_-]{43}')
CODE = re.compile(r'[0-9]{6}')
HEX64 = re.compile(r'[a-f0-9]{64}')
MAIL_SLOTS = threading.BoundedSemaphore(8)  # background code mails in flight
VALIDITY = timedelta(minutes=10)
MAX_ATTEMPTS = 5
EMAIL_PER_HOUR, EMAIL_PER_DAY = 5, 10
# ADR-0017 section 4 (coordinator 12-10, reminders 946): site-wide caps over the last 24 hours, overridable in
# worker.env (deploy/hk/formal_signin.py DAILY_ENV). New accounts: pool rows bound (cj_signin_pool.bound_at). Mails:
# email and link codes written (one row per code handed to the mailer). Like the 5-try cap, both counts assume the
# signer serves one request at a time.
DAILY_ACCOUNTS, DAILY_MAILS = 20, 300
DAILY_ACCOUNTS_MAX, DAILY_MAILS_MAX = 1000, 10000
LEEWAY_SECONDS = 60
APPLE_ISSUER = 'https://appleid.apple.com'
GOOGLE_ISSUERS = ('https://accounts.google.com', 'accounts.google.com')
APPLE_RELAY = 'privaterelay.appleid.com'
# Password (ADR-0013 sections 4, 5, 7).
PASSWORD_MIN, PASSWORD_MAX = 8, 128
SCRYPT_LN, SCRYPT_R, SCRYPT_P, SCRYPT_SALT, SCRYPT_LEN = 17, 8, 1, 16, 32
SCRYPT_MAXMEM = 2**28  # 128 * r * 2**ln = 128 MiB per hash; 2**27 is refused
PHC = re.compile(r'\$scrypt\$ln=([0-9]{1,2}),r=([0-9]{1,2}),p=([0-9]{1,2})\$([A-Za-z0-9+/]{22})\$([A-Za-z0-9+/]{43})')
COOLDOWN_AFTER = 5
SIGNER_LOCK = threading.Lock()  # held by the signer for each request and by password-setup around its code check
SIGNER_LOCK_WAIT = 2  # seconds; password-setup answers 503 rather than wait longer
COMMON_PASSWORDS = Path(__file__).with_name('common_passwords.txt')
# The counting statement of password sign-in. One try counts only outside a cooldown; reaching 5 starts a cooldown
# that doubles with every further failure: 15 min, 30 min, 1 h, 2 h, then 4 h at most. A NULL scope matches nothing,
# so every path runs the same statements.
_COUNT = ("UPDATE cj_signin_password SET failed_count=failed_count+1,cooldown_until=CASE WHEN failed_count+1>=%s "
          "THEN clock_timestamp()+interval '15 minutes'*(2^least(failed_count+1-%s,4)) ELSE cooldown_until END "
          'WHERE scope=%s AND (cooldown_until IS NULL OR cooldown_until<=clock_timestamp()) RETURNING password_hash')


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


class PasswordRejected(Exception):
    """400 ACCOUNT_PASSWORD_REJECTED: the new password breaks a rule (length, common, email)."""

    def __init__(self, rule):
        super().__init__('password rejected')
        self.rule = rule


def normalize_password(value):
    """NFKC; the hash input is its UTF-8. Never raises with the value in the message.

    A string that has no UTF-8 form (a lone surrogate such as \\ud800, valid in JSON) is not a password: ValueError,
    so sign-in treats it as unusable (no count, the dummy hash, 401) and setup rejects it as `length` (review P2-1)."""
    if type(value) is not str:
        raise ValueError('password required')
    normalized = unicodedata.normalize('NFKC', value)
    try:
        normalized.encode('utf-8')
    except UnicodeEncodeError:
        raise ValueError('password has no UTF-8 form') from None
    return normalized


@functools.cache
def common_passwords(path=COMMON_PASSWORDS):
    """(source, frozenset of lower-cased entries). The source line says whether this is the approved list."""
    lines = path.read_text(encoding='utf-8').splitlines()
    source = next((line[len('# source:'):].strip() for line in lines if line.startswith('# source:')), '')
    entries = frozenset(line.strip().lower() for line in lines if line.strip() and not line.startswith('#'))
    if not source or not entries:
        raise ValueError('explicit common-password list required')
    return source, entries


def password_rule(password):
    """The first broken account-independent rule ('length' or 'common'), or None. `password` is NFKC already.
    Control characters count as 'length' (not a valid password form; the App cannot type them)."""
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX or any(unicodedata.category(c) == 'Cc' for c in password):
        return 'length'
    if password.lower() in common_passwords()[1]:
        return 'common'
    return None


def _b64(raw):
    return base64.b64encode(raw).decode('ascii').rstrip('=')


def hash_password(password):
    """PHC string for an NFKC password: $scrypt$ln=17,r=8,p=1$<salt>$<hash> (base64, no padding)."""
    salt = secrets.token_bytes(SCRYPT_SALT)
    raw = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**SCRYPT_LN, r=SCRYPT_R, p=SCRYPT_P,
                         maxmem=SCRYPT_MAXMEM, dklen=SCRYPT_LEN)
    return f'$scrypt$ln={SCRYPT_LN},r={SCRYPT_R},p={SCRYPT_P}${_b64(salt)}${_b64(raw)}'


def verify_password(stored, password):
    """One scrypt with the stored parameters; False for any malformed value (never raises on the password)."""
    match = PHC.fullmatch(stored) if type(stored) is str else None
    if match is None:
        return False
    ln, r, p = (int(match[i]) for i in (1, 2, 3))
    if not (10 <= ln <= 20 and 1 <= r <= 16 and 1 <= p <= 4):
        return False
    salt, expected = (base64.b64decode(match[i] + '=' * (-len(match[i]) % 4)) for i in (4, 5))
    raw = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**ln, r=r, p=p,
                         maxmem=max(SCRYPT_MAXMEM, 129 * r * 2**ln * p), dklen=len(expected))
    return hmac.compare_digest(raw, expected)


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
    web_audience: str | None = None  # an explicitly registered second client of this provider

    def __post_init__(self):
        if self.provider not in PROVIDERS or type(self.audience) is not str or not self.audience or not callable(self.keys):
            raise ValueError('explicit provider profile required')
        if self.web_audience is not None:
            pattern = (r'[a-z][a-z0-9-]*(?:\.[a-z0-9-]+){2,5}' if self.provider == 'apple'
                       else r'[0-9]{6,20}-[a-z0-9]{20,40}\.apps\.googleusercontent\.com')
            if (type(self.web_audience) is not str or self.web_audience == self.audience or len(self.web_audience) > 100
                    or re.fullmatch(pattern, self.web_audience) is None):
                raise ValueError('one distinct registered web client required')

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
            audiences = (self.audience, self.web_audience) if self.web_audience is not None else self.audience
            claims = jwt.decode(token, key, algorithms=['RS256'], audience=audiences,
                                leeway=LEEWAY_SECONDS,
                                options={'require': ['iss', 'aud', 'exp', 'iat', 'sub', 'nonce'], 'verify_iss': False})
        except jwt.PyJWTError as exc:
            raise Denied('token claims') from exc
        issuer = claims['iss']
        if (self.provider == 'apple' and issuer != APPLE_ISSUER
                or self.provider == 'google' and issuer not in GOOGLE_ISSUERS):
            raise Denied('issuer')
        if type(claims['aud']) is not str:
            raise Denied('audience')
        if self.provider == 'google' and 'azp' in claims and claims['azp'] != claims['aud']:
            raise Denied('azp')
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
    daily_accounts: int = DAILY_ACCOUNTS
    daily_mails: int = DAILY_MAILS
    # #2563 (ADR-0019, migration 0081): when True, _claim falls back to dynamic cj_account + cj_signin_pool creation
    # once no unbound pool slot remains, removing the static pool exhaustion cap.
    dynamic_accounts: bool = False
    account_expires_at: datetime | None = None

    def __post_init__(self):
        if (type(self.methods) is not tuple or len(set(self.methods)) != len(self.methods)
                or any(m not in METHODS for m in self.methods)
                or self.admission not in ADMISSIONS
                or any(type(d) is not str or HEX64.fullmatch(d) is None for d in self.allowlist)
                or type(self.identity_key) is not bytes or len(self.identity_key) < 32
                or type(self.code_key) is not bytes or len(self.code_key) < 32
                or hmac.compare_digest(self.identity_key, self.code_key)
                or any(p not in self.profiles for p in self.methods if p in PROVIDERS)
                or type(self.daily_accounts) is not int or not 1 <= self.daily_accounts <= DAILY_ACCOUNTS_MAX
                or type(self.daily_mails) is not int or not 1 <= self.daily_mails <= DAILY_MAILS_MAX
                or type(self.dynamic_accounts) is not bool
                or (self.dynamic_accounts and (not isinstance(self.account_expires_at, datetime)
                                              or self.account_expires_at.tzinfo is None))
                or (not self.dynamic_accounts and self.account_expires_at is not None)):
            raise ValueError('explicit formal sign-in configuration required')


def _iso(value):
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


class FormalSignin:
    def __init__(self, configuration, connect, mailer, *, log=lambda line: None, lock=SIGNER_LOCK):
        """`connect` opens a cj_signin_worker connection (autocommit off). `mailer` may be None only when no code
        can be needed (no email/password method); a link code then answers Unavailable."""
        self.c, self.connect, self.mailer, self.log, self.lock = configuration, connect, mailer, log, lock
        # Compared against when there is nothing real to compare, so every password request costs one scrypt.
        self._dummy = hash_password(secrets.token_urlsafe(24)) if 'password' in configuration.methods else None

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
        if not any(m in self.c.methods for m in CODE_METHODS):
            raise ValueError('method not enabled')
        resolved_language = normalize_email_language(language)
        normalized = normalize_email(email)
        digest = self.email_digest(normalized)
        challenge_id, code = secrets.token_urlsafe(16), f'{secrets.randbelow(10**6):06d}'
        with self._tx() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (digest,))
            held = cur.execute("SELECT 1 FROM cj_signin_identity WHERE provider='email' AND identity_digest=%s",
                               (digest,)).fetchone() is not None
            skip_reason = None
            if not (held or self._admitted(digest)):
                skip_reason = 'admission_' + self.c.admission
            elif not self._under_limit(cur, digest):
                skip_reason = 'email_rate_limit'
            elif not self._under_daily_mails(cur):
                skip_reason = 'daily_cap'  # _under_daily_mails already logged ACCOUNT_SIGNIN_MAIL_DAILY_CAP
            send = skip_reason is None
            if send:
                expires = cur.execute(
                    "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,expires_at) "
                    "VALUES (%s,'email_code',%s,%s,clock_timestamp()+%s) RETURNING expires_at",
                    (challenge_id, self._secret('code', challenge_id, code), digest, VALIDITY)).fetchone()[0]
            else:  # same answer, no row: the id matches nothing, so any code for it is denied
                expires = cur.execute('SELECT clock_timestamp()+%s', (VALIDITY,)).fetchone()[0]
        if skip_reason is not None and skip_reason != 'daily_cap':
            self.log('ACCOUNT_SIGNIN_MAIL_SKIPPED ' + skip_reason)
        if send:  # off the request path: the answer time must not say whether a code was sent (P2 review P2-4)
            self._queue_send(normalized, code, resolved_language)
        return dict(challenge_id=challenge_id, expires_at=_iso(expires))

    def _queue_send(self, email, code, language):
        """Dispatch a code email off the request path and outside SIGNER_LOCK."""
        if MAIL_SLOTS.acquire(blocking=False):
            try:
                threading.Thread(target=self._send_slot, args=(email, code, language), daemon=True).start()
            except Exception:  # noqa: BLE001 - never leak a slot
                MAIL_SLOTS.release()
                self.log('ACCOUNT_SIGNIN_MAIL_BUSY')
        else:  # bounded: a slow mailer never piles up threads; the code row simply expires unused
            self.log('ACCOUNT_SIGNIN_MAIL_BUSY')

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
                        "WHERE challenge_id=%s AND kind='nonce' AND consumed_at IS NULL FOR UPDATE", (nonce_id,)).fetchone()
                    if (row is None or not row[1]
                            or not hmac.compare_digest(row[0], self._secret('nonce', nonce_id, nonce))):
                        raise Denied('nonce')
                    outcome = self._resolve(cur, method, identity, email_digest)
                    # Identity rows (if any) are written; only now touch the challenge.
                    if cur.execute('UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at=clock_timestamp() '
                                   'WHERE challenge_id=%s AND consumed_at IS NULL AND expires_at>clock_timestamp()',
                                   (nonce_id,)).rowcount != 1:
                        raise Denied('nonce spent')
                if type(outcome) is tuple:  # committed link code: send off-thread after commit, then 409
                    link, code = outcome
                    if code is not None:
                        self._queue_send(claims.email, code, 'en')
                    raise link
                return outcome
            except psycopg.errors.UniqueViolation:
                if attempt:
                    raise Unavailable('identity race')  # the second read finds the winner's binding

    def _require_roster_active(self, cur, scope):
        if not self.c.dynamic_accounts:
            return
        row = cur.execute('SELECT state, expires_at IS NULL OR expires_at > clock_timestamp() '
                          'FROM cj_account WHERE scope=%s', (scope,)).fetchone()
        if row != ('active', True):
            raise Denied('account unavailable')

    def _resolve(self, cur, provider, identity, email_digest):
        # One statement reads the identity and its account state together: two separate reads could straddle a
        # concurrent first sign-in's commit and take a fresh binding for a retired one.
        bound = cur.execute('SELECT i.scope,p.state FROM cj_signin_identity i JOIN cj_signin_pool p USING (scope) '
                            'WHERE i.provider=%s AND i.identity_digest=%s', (provider, identity)).fetchone()
        if bound is not None and bound[1] != 'bound':
            raise Denied('account retired')  # bound to a revoked account: never a second account
        if bound is not None:
            self._require_roster_active(cur, bound[0])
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
                self._require_roster_active(cur, holder[0])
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
        if self.mailer is None:  # @1 promises a sent code with 409; none can be sent (ACCOUNT-SIGNIN@1.1 Gate)
            self.log('ACCOUNT_SIGNIN_LINK_NO_MAILER')
            raise Unavailable('no mailer for a link code')
        challenge_id, code = secrets.token_urlsafe(16), f'{secrets.randbelow(10**6):06d}'
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (email_digest,))
        # same per-address limits as email codes (P2 review P2-5), and the same site-wide daily cap (ADR-0017)
        if not self._under_limit(cur, email_digest):
            self.log('ACCOUNT_SIGNIN_MAIL_SKIPPED link_email_rate_limit')
            expires = cur.execute('SELECT clock_timestamp()+%s', (VALIDITY,)).fetchone()[0]
            return LinkRequired(challenge_id, _iso(expires)), None
        if not self._under_daily_mails(cur):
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

    def _under_daily_mails(self, cur):
        """Site-wide: at the cap no code is written or sent; callers answer exactly as for an unsent code."""
        sent = cur.execute("SELECT count(*) FROM cj_signin_challenge WHERE kind IN ('email_code','link_code') "
                           "AND created_at > clock_timestamp()-interval '1 day'").fetchone()[0]
        if sent < self.c.daily_mails:
            return True
        self.log('ACCOUNT_SIGNIN_MAIL_DAILY_CAP')
        return False

    def _claim(self, cur):
        opened = cur.execute("SELECT count(*) FROM cj_signin_pool "
                             "WHERE bound_at > clock_timestamp()-interval '1 day'").fetchone()[0]
        if opened >= self.c.daily_accounts:  # answered as an exhausted pool: 503, nothing claimed
            self.log('ACCOUNT_POOL_DAILY_CAP')
            raise Unavailable('daily account cap')
        row = cur.execute("SELECT scope FROM cj_signin_pool WHERE state='unbound' ORDER BY created_at "
                          'LIMIT 1 FOR UPDATE SKIP LOCKED').fetchone()
        if row is not None:
            cur.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (row[0],))
            if cur.execute("SELECT to_regclass('public.cj_account') IS NOT NULL").fetchone()[0]:
                subject = row[0].rpartition(':')[2]
                cur.execute("INSERT INTO cj_account(scope,subject,source,expires_at) "
                            "VALUES (%s,%s,'pool_backfill',%s) ON CONFLICT (scope) DO NOTHING",
                            (row[0], subject, self.c.account_expires_at))
            return row[0]
        if not self.c.dynamic_accounts:
            self.log('ACCOUNT_POOL_EXHAUSTED')
            raise Unavailable('pool exhausted')
        return self._provision_dynamic(cur)

    def _provision_dynamic(self, cur):
        for attempt in range(5):
            subject = 'm4-synthetic-demo-' + ''.join(secrets.choice(DYNAMIC_ALPHABET) for _ in range(12))
            scope = SCOPE_PREFIX + subject
            cur.execute('SAVEPOINT cj_dynamic_account')
            try:
                cur.execute("INSERT INTO cj_account(scope,subject,source,expires_at) VALUES (%s,%s,'dynamic',%s)",
                            (scope, subject, self.c.account_expires_at))
                cur.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (scope,))
                cur.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (scope,))
                cur.execute('SELECT public.cj_account_provision_dynamic(%s,%s)', (scope, self.c.account_expires_at))
                cur.execute('RELEASE SAVEPOINT cj_dynamic_account')
                return scope
            except psycopg.errors.UniqueViolation:
                cur.execute('ROLLBACK TO SAVEPOINT cj_dynamic_account')
                cur.execute('RELEASE SAVEPOINT cj_dynamic_account')
                if attempt == 4:
                    raise Unavailable('dynamic subject collision')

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
            self._require_roster_active(cur, held[0])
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
        self._require_roster_active(cur, scope)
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

    # Password (ADR-0013) ---------------------------------------------------------------------
    def sign_in_password(self, email, password):
        """Returns the account scope, or raises Denied for every failure (one answer, one scrypt each).
        ValueError only for an email that is not an address (the API already answers 400 for it)."""
        if 'password' not in self.c.methods:
            raise ValueError('method not enabled')
        digest = self.email_digest(email)
        try:
            candidate = normalize_password(password)
        except ValueError:
            candidate = ''
        usable = PASSWORD_MIN <= len(candidate) <= PASSWORD_MAX
        with self._tx() as cur:  # the count commits on its own, before the comparison
            query = ("SELECT i.scope FROM cj_signin_identity i JOIN cj_signin_pool p USING (scope) "
                     "WHERE i.provider='email' AND i.identity_digest=%s AND p.state='bound'")
            if self.c.dynamic_accounts:
                query += (" AND EXISTS (SELECT 1 FROM cj_account a WHERE a.scope=i.scope AND a.state='active' "
                          "AND (a.expires_at IS NULL OR a.expires_at>clock_timestamp()))")
            row = cur.execute(query, (digest,)).fetchone()
            scope = row[0] if row is not None and usable else None
            counted = cur.execute(_COUNT, (COOLDOWN_AFTER, COOLDOWN_AFTER, scope)).fetchone()
        stored = counted[0] if counted is not None else self._dummy
        matched = verify_password(stored, candidate if usable else '')
        if counted is None or not matched:
            raise Denied('password')
        with self._tx() as cur:  # identity first, then the password row (erasure lock order)
            if cur.execute("UPDATE cj_signin_identity SET last_signin_at=clock_timestamp() "
                           "WHERE provider='email' AND identity_digest=%s AND scope=%s", (digest, scope)).rowcount != 1:
                raise Denied('identity gone')
            if cur.execute('UPDATE cj_signin_password SET failed_count=0,cooldown_until=NULL '
                           'WHERE scope=%s AND password_hash=%s', (scope, stored)).rowcount != 1:
                raise Denied('password changed')  # a reset committed in between
        return scope

    def password_setup(self, challenge_id, code, password):
        """Register, reset or add a password with an email code. Returns (scope, session floor): the caller signs
        only once its clock reaches the floor. Raises PasswordRejected / Denied / NotOpen / Unavailable."""
        if 'password' not in self.c.methods:
            raise ValueError('method not enabled')
        if type(challenge_id) is not str or CHALLENGE_ID.fullmatch(challenge_id) is None \
                or type(code) is not str or CODE.fullmatch(code) is None:
            raise Denied('code shape')
        try:
            candidate = normalize_password(password)
        except ValueError:
            raise PasswordRejected('length') from None
        rule = password_rule(candidate)
        if rule is not None:
            raise PasswordRejected(rule)
        new_hash = hash_password(candidate)  # before the code: the time does not depend on it
        if not self.lock.acquire(timeout=SIGNER_LOCK_WAIT):
            raise Unavailable('signer busy')
        try:
            for attempt in (0, 1):
                try:
                    return self._setup(challenge_id, code, candidate, new_hash)
                except psycopg.errors.UniqueViolation:
                    if attempt:
                        raise Unavailable('identity race')
        finally:
            self.lock.release()

    def _setup(self, challenge_id, code, candidate, new_hash):
        with self._tx() as cur:
            # Bounded waits: the signer socket waits for this lock (ADR-0013 section 8).
            cur.execute("SET LOCAL lock_timeout='500ms'")
            cur.execute("SET LOCAL statement_timeout='2s'")
            row = cur.execute(
                'SELECT secret_digest,expires_at>clock_timestamp(),attempts,email_digest FROM cj_signin_challenge '
                "WHERE challenge_id=%s AND kind='email_code' AND consumed_at IS NULL", (challenge_id,)).fetchone()
            if row is None or not row[1] or row[2] >= MAX_ATTEMPTS or row[3] is None:
                raise Denied('challenge')
            if not hmac.compare_digest(row[0], self._secret('code', challenge_id, code)):
                cur.execute('UPDATE cj_signin_challenge SET attempts=attempts+1 '
                            'WHERE challenge_id=%s AND attempts<%s', (challenge_id, MAX_ATTEMPTS))
                wrong = True
            else:
                wrong = False
                try:  # only now: before the code, this answer would tell whether the address holds an account
                    same = hmac.compare_digest(self.email_digest(candidate), row[3])
                except ValueError:
                    same = False
                if same:
                    raise PasswordRejected('email')  # rolls back: nothing counted, the code stays usable
                scope = self._resolve_email(cur, row[3])  # identity rows first
                cur.execute('INSERT INTO cj_signin_password(scope,password_hash) VALUES (%s,%s) '
                            'ON CONFLICT (scope) DO UPDATE SET password_hash=EXCLUDED.password_hash,'
                            'failed_count=0,cooldown_until=NULL', (scope, new_hash))
                floors = cur.execute('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor '
                                     'WHERE scope=%s RETURNING demo_session_floor', (scope,)).fetchall()
                if len(floors) != 1:
                    raise Unavailable('session floor')
                if cur.execute('UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at=clock_timestamp() '
                               'WHERE challenge_id=%s AND consumed_at IS NULL AND attempts<%s '
                               'AND expires_at>clock_timestamp()', (challenge_id, MAX_ATTEMPTS)).rowcount != 1:
                    raise Denied('challenge spent')
        if wrong:
            raise Denied('code')
        return scope, floors[0][0]

    # Renewal --------------------------------------------------------------------------------
    def account_active(self, scope):
        """Bound (not retired), holding at least one identity, and active in cj_account when roster mode is on."""
        query = ("SELECT EXISTS (SELECT 1 FROM cj_signin_pool p WHERE p.scope=%s AND p.state='bound' "
                 'AND EXISTS (SELECT 1 FROM cj_signin_identity i WHERE i.scope=p.scope)')
        if self.c.dynamic_accounts:
            query += (" AND EXISTS (SELECT 1 FROM cj_account a WHERE a.scope=p.scope AND a.state='active' "
                      "AND (a.expires_at IS NULL OR a.expires_at>clock_timestamp()))")
        query += ')'
        with self._tx() as cur:
            return cur.execute(query, (scope,)).fetchone()[0]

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
