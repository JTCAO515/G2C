"""Short-lived HMAC-SHA256 SSE direct-connect tokens to offload Vercel Serverless streaming.

How it works:
  1. Browser on `go2china.space/plan` stays authenticated via same-origin HttpOnly cookie at `/api/chat`.
  2. Before opening an SSE stream for a `turn_id`, the browser calls `POST /api/chat?op=stream-token`
     (protected by Origin/Fetch-Metadata + `X-Chat-Session` CSRF).
  3. `/api/chat` exchanges the HttpOnly session token server-side at HK `POST /v2/turns/stream-tokens`
     for a **short-lived (default 60s, max 90s), single-use turn-scoped HMAC stream token**.
  4. Browser connects directly to `https://api.go2china.space/v2/turns/{turn_id}/events` passing the
     short-lived stream token exclusively via `Authorization: Bearer g2csse1.*` header (NEVER URL query)
     — offloading long-lived SSE connections completely from Vercel!

Security invariants (fail-closed):
  - Dedicated >= 32-byte server secret (`CJ_SSE_STREAM_TOKEN_SECRET_B64` or explicit `secret_key`).
  - Token is bound strictly to `(scope, turn_id, jti, exp, purpose='v2_turns_sse')`.
  - Strict single-use `jti` consumption (`verify_and_consume`) prevents token replay within the TTL window.
  - Per-scope active concurrent SSE stream cap (default <= 2) prevents connection-slot exhaustion.
  - Bounded in-memory eviction on both rate-limit buckets and consumed-jti table prevents OOM.
"""
from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from typing import Callable, Mapping

ENV_SSE_STREAM_TOKEN_SECRET_B64 = 'CJ_SSE_STREAM_TOKEN_SECRET_B64'
ENV_SSE_DIRECT_BASE_URL = 'CJ_SSE_DIRECT_BASE_URL'
MIN_SSE_SECRET_BYTES = 32
DEFAULT_SSE_TOKEN_TTL_SECONDS = 60
MIN_SSE_TOKEN_TTL_SECONDS = 15
MAX_SSE_TOKEN_TTL_SECONDS = 90
DEFAULT_MAX_CONCURRENT_STREAMS_PER_SCOPE = 2
SSE_TOKEN_PURPOSE = 'v2_turns_sse'
SSE_TOKEN_PREFIX = 'g2csse1.'
_TURN_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,128}$')


class SseStreamTokenNotConfiguredError(RuntimeError):
    """Raised fail-closed when the SSE stream token HMAC secret is absent or < 32 bytes."""


class SseStreamTokenError(ValueError):
    """Raised when an SSE stream token is invalid, expired, replayed, tampered, or bound to a different turn."""


class SseStreamTokenRateLimitError(RuntimeError):
    """Raised when a caller exceeds the short-lived SSE stream token issuance rate limit."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__('sse stream token rate limit exceeded')
        self.retry_after_seconds = retry_after_seconds


class SseConcurrencyLimitError(RuntimeError):
    """Raised when a caller exceeds the concurrent active SSE stream limit for their scope."""


def resolve_sse_stream_secret(
    secret_key: bytes | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> bytes:
    if secret_key is not None:
        if type(secret_key) is not bytes or len(secret_key) < MIN_SSE_SECRET_BYTES:
            raise SseStreamTokenNotConfiguredError('SSE stream secret_key must be >= 32 bytes')
        return secret_key
    source = os.environ if env is None else env
    raw_b64 = (source.get(ENV_SSE_STREAM_TOKEN_SECRET_B64) or '').strip()
    if not raw_b64:
        raise SseStreamTokenNotConfiguredError(f'missing {ENV_SSE_STREAM_TOKEN_SECRET_B64}')
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except ValueError as exc:
        raise SseStreamTokenNotConfiguredError(f'invalid base64 in {ENV_SSE_STREAM_TOKEN_SECRET_B64}') from exc
    if len(decoded) < MIN_SSE_SECRET_BYTES:
        raise SseStreamTokenNotConfiguredError(f'{ENV_SSE_STREAM_TOKEN_SECRET_B64} must be >= 32 bytes')
    return decoded


@dataclass(frozen=True)
class IssuedSseStreamToken:
    stream_token: str
    turn_id: str
    expires_at: datetime
    ttl_seconds: int
    jti: str

    def to_public_dict(self, *, direct_base_url: str | None = None) -> dict[str, object]:
        payload: dict[str, object] = {
            'stream_token': self.stream_token,
            'turn_id': self.turn_id,
            'expires_at': self.expires_at.isoformat(),
            'ttl_seconds': self.ttl_seconds,
            'token_type': 'Bearer',
            'purpose': SSE_TOKEN_PURPOSE,
            'single_use': True,
        }
        if direct_base_url:
            base = direct_base_url.rstrip('/')
            payload['direct_url'] = f'{base}/v2/turns/{self.turn_id}/events'
        return payload


@dataclass(frozen=True)
class VerifiedSseStreamClaims:
    scope: str
    turn_id: str
    jti: str
    exp: int


class SseDirectTokenService:
    """Issues and verifies single-use short-lived turn-scoped SSE tokens with rate & concurrency limits."""

    def __init__(
        self,
        *,
        secret_key: bytes | None = None,
        env: Mapping[str, str] | None = None,
        max_per_window: int = 30,
        window_seconds: float = 60.0,
        max_concurrent_streams_per_scope: int = DEFAULT_MAX_CONCURRENT_STREAMS_PER_SCOPE,
        max_tracked_jtis: int = 20_000,
        max_rate_buckets: int = 10_000,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._explicit_secret = secret_key
        self._env = env
        self._max_per_window = max_per_window
        self._window_seconds = window_seconds
        self._max_concurrent = max(1, int(max_concurrent_streams_per_scope))
        self._max_tracked_jtis = max(32, int(max_tracked_jtis))
        self._max_rate_buckets = max(32, int(max_rate_buckets))
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._consumed_jtis: dict[str, int] = {}
        self._active_streams: dict[str, int] = {}

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> 'SseDirectTokenService | None':
        source = os.environ if env is None else env
        try:
            secret = resolve_sse_stream_secret(None, env=source)
        except SseStreamTokenNotConfiguredError:
            return None
        return cls(secret_key=secret, env=source)

    def _secret(self, env_override: Mapping[str, str] | None = None) -> bytes:
        return resolve_sse_stream_secret(
            self._explicit_secret,
            env=env_override if env_override is not None else self._env,
        )

    def _evict_stale_locked(self, now_ts: float) -> None:
        now_int = int(now_ts)
        if len(self._consumed_jtis) >= self._max_tracked_jtis:
            expired_jtis = [j for j, exp in self._consumed_jtis.items() if exp <= now_int]
            for j in expired_jtis:
                self._consumed_jtis.pop(j, None)
            while len(self._consumed_jtis) >= self._max_tracked_jtis:
                self._consumed_jtis.pop(next(iter(self._consumed_jtis)), None)

        if len(self._buckets) >= self._max_rate_buckets:
            cutoff = now_ts - self._window_seconds
            empty_scopes = [
                sc for sc, dq in self._buckets.items()
                if not dq or dq[-1] <= cutoff
            ]
            for sc in empty_scopes:
                self._buckets.pop(sc, None)
            while len(self._buckets) >= self._max_rate_buckets:
                self._buckets.pop(next(iter(self._buckets)), None)

    def _enforce_rate_limit(self, scope: str, now_ts: float) -> None:
        cutoff = now_ts - self._window_seconds
        with self._lock:
            self._evict_stale_locked(now_ts)
            bucket = self._buckets.get(scope)
            if bucket is None:
                bucket = deque()
                self._buckets[scope] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_per_window:
                retry_after = max(1, int(self._window_seconds - (now_ts - bucket[0])) + 1)
                raise SseStreamTokenRateLimitError(retry_after)
            bucket.append(now_ts)

    def issue(
        self,
        *,
        scope: str,
        turn_id: str,
        ttl_seconds: int = DEFAULT_SSE_TOKEN_TTL_SECONDS,
        env_override: Mapping[str, str] | None = None,
    ) -> IssuedSseStreamToken:
        secret = self._secret(env_override)
        clean_scope = (scope or '').strip()
        clean_turn = (turn_id or '').strip()
        if not clean_scope or len(clean_scope) > 256:
            raise ValueError('valid scope is required')
        if not _TURN_ID_RE.fullmatch(clean_turn):
            raise ValueError('valid turn_id is required')
        if type(ttl_seconds) is not int or not (MIN_SSE_TOKEN_TTL_SECONDS <= ttl_seconds <= MAX_SSE_TOKEN_TTL_SECONDS):
            raise ValueError(
                f'ttl_seconds must be in [{MIN_SSE_TOKEN_TTL_SECONDS}, {MAX_SSE_TOKEN_TTL_SECONDS}]'
            )

        now_ts = float(self._clock())
        self._enforce_rate_limit(clean_scope, now_ts)

        iat = int(now_ts)
        exp = iat + ttl_seconds
        jti = secrets.token_hex(12)
        claims = {
            'p': SSE_TOKEN_PURPOSE,
            's': clean_scope,
            't': clean_turn,
            'j': jti,
            'i': iat,
            'e': exp,
        }
        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(claims, separators=(',', ':'), sort_keys=True).encode('utf-8')
        ).decode('ascii').rstrip('=')
        mac = hmac.new(secret, payload_b64.encode('ascii'), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(mac).decode('ascii').rstrip('=')
        token = f'{SSE_TOKEN_PREFIX}{payload_b64}.{sig_b64}'
        return IssuedSseStreamToken(
            stream_token=token,
            turn_id=clean_turn,
            expires_at=datetime.fromtimestamp(exp, tz=timezone.utc),
            ttl_seconds=ttl_seconds,
            jti=jti,
        )

    def verify(
        self,
        token: str,
        *,
        expected_turn_id: str | None = None,
        consume: bool = False,
        env_override: Mapping[str, str] | None = None,
    ) -> VerifiedSseStreamClaims:
        secret = self._secret(env_override)
        clean = (token or '').strip()
        if not clean.startswith(SSE_TOKEN_PREFIX):
            raise SseStreamTokenError('invalid stream token prefix')
        rest = clean[len(SSE_TOKEN_PREFIX):]
        if rest.count('.') != 1:
            raise SseStreamTokenError('malformed stream token')
        payload_b64, sig_b64 = rest.split('.', 1)
        expected_mac = hmac.new(secret, payload_b64.encode('ascii'), hashlib.sha256).digest()
        expected_sig = base64.urlsafe_b64encode(expected_mac).decode('ascii').rstrip('=')
        if not hmac.compare_digest(expected_sig, sig_b64):
            raise SseStreamTokenError('stream token signature mismatch')

        padded = payload_b64 + '=' * (-len(payload_b64) % 4)
        try:
            claims = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
        except (ValueError, UnicodeDecodeError) as exc:
            raise SseStreamTokenError('stream token payload unreadable') from exc
        if not isinstance(claims, dict) or claims.get('p') != SSE_TOKEN_PURPOSE:
            raise SseStreamTokenError('stream token purpose mismatch')

        scope = str(claims.get('s') or '').strip()
        turn_id = str(claims.get('t') or '').strip()
        jti = str(claims.get('j') or '').strip()
        exp = claims.get('e')
        if not scope or not _TURN_ID_RE.fullmatch(turn_id) or not jti or type(exp) is not int:
            raise SseStreamTokenError('stream token claims incomplete')
        now_ts = float(self._clock())
        if int(now_ts) >= exp:
            raise SseStreamTokenError('stream token expired')
        if expected_turn_id is not None and turn_id != expected_turn_id:
            raise SseStreamTokenError('stream token turn_id mismatch')

        if consume:
            with self._lock:
                self._evict_stale_locked(now_ts)
                if jti in self._consumed_jtis:
                    raise SseStreamTokenError('stream token jti already consumed')
                self._consumed_jtis[jti] = exp

        return VerifiedSseStreamClaims(scope=scope, turn_id=turn_id, jti=jti, exp=exp)

    def acquire_stream_slot(self, scope: str) -> None:
        with self._lock:
            current = self._active_streams.get(scope, 0)
            if current >= self._max_concurrent:
                raise SseConcurrencyLimitError('concurrent SSE stream limit exceeded for scope')
            self._active_streams[scope] = current + 1

    def release_stream_slot(self, scope: str) -> None:
        with self._lock:
            current = self._active_streams.get(scope, 0)
            if current <= 1:
                self._active_streams.pop(scope, None)
            else:
                self._active_streams[scope] = current - 1
