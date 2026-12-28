"""Short-lived, single-use, anti-replay Web-to-App QR real-time sync handoff tokens.

After a web checkout on `go2china.space/checkout` reaches CONFIRMED state, the backend issues
a short-lived HMAC-authenticated opaque handoff token embedded in a Universal Link QR:
    https://go2china.space/r/sync?ht=<opaque_signed_token>

Security invariants (fail-closed):
  - Requires a >= 32-byte server secret (`CJ_WEB_HANDOFF_SECRET_B64` or explicit `secret_key`).
    Zero ephemeral fallback or hardcoded key.
  - Short TTL strictly bounded to [30, 600] seconds (default 300s = 5 minutes).
  - Strict single-use anti-replay: redeeming once atomically transitions status to `consumed`;
    any replay raises `HandoffTokenReplayedError` (HTTP 409).
  - Strict owner binding: the authenticated iOS/Android App caller MUST match `owner_user_id`
    (cross-account QR scan raises `HandoffTokenOwnershipError`, HTTP 403).
  - Zero credentials and zero PII inside the QR token payload (never carries session JWTs,
    emails, passport numbers, or card data).
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets
import threading
from typing import Any, Mapping

from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id

ENV_WEB_HANDOFF_SECRET_B64 = 'CJ_WEB_HANDOFF_SECRET_B64'
MIN_HANDOFF_SECRET_BYTES = 32
DEFAULT_HANDOFF_TTL_SECONDS = 300
MIN_HANDOFF_TTL_SECONDS = 30
MAX_HANDOFF_TTL_SECONDS = 600
HANDOFF_UNIVERSAL_LINK_BASE = 'https://go2china.space/r/sync'


class HandoffNotConfiguredError(RuntimeError):
    """Raised fail-closed when the handoff HMAC signing secret is missing or too short."""


class HandoffTokenInvalidError(ValueError):
    """Raised when a handoff token is malformed, tampered, or unknown."""


class HandoffTokenExpiredError(ValueError):
    """Raised when a handoff token has passed its short expiration timestamp."""


class HandoffTokenReplayedError(ValueError):
    """Raised when a handoff token has already been consumed (strict single-use anti-replay)."""


class HandoffTokenOwnershipError(PermissionError):
    """Raised when a caller attempts to redeem another user's Web-to-App QR sync token."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_utc(dt: datetime, label: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f'{label} must be timezone-aware')
    return dt.astimezone(timezone.utc)


def resolve_handoff_secret(
    secret_key: bytes | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> bytes:
    if secret_key is not None:
        if type(secret_key) is not bytes or len(secret_key) < MIN_HANDOFF_SECRET_BYTES:
            raise HandoffNotConfiguredError('handoff secret_key must be >= 32 bytes')
        return secret_key
    source = os.environ if env is None else env
    raw_b64 = (source.get(ENV_WEB_HANDOFF_SECRET_B64) or '').strip()
    if not raw_b64:
        raise HandoffNotConfiguredError(f'missing {ENV_WEB_HANDOFF_SECRET_B64}')
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except ValueError as exc:
        raise HandoffNotConfiguredError(f'invalid base64 in {ENV_WEB_HANDOFF_SECRET_B64}') from exc
    if len(decoded) < MIN_HANDOFF_SECRET_BYTES:
        raise HandoffNotConfiguredError(f'{ENV_WEB_HANDOFF_SECRET_B64} must decode to >= 32 bytes')
    return decoded


@dataclass(frozen=True)
class HandoffTokenRecord:
    token_id: str
    token_hash: str
    owner_user_id: str
    session_id: str
    target_path: str
    entitlement_id: str | None
    order_ids: tuple[str, ...]
    coupon_ids: tuple[str, ...]
    issued_at: datetime
    expires_at: datetime
    consumed_at: datetime | None = None


@dataclass(frozen=True)
class IssuedHandoffToken:
    token_id: str
    token: str
    qr_universal_link: str
    target_path: str
    issued_at: datetime
    expires_at: datetime
    ttl_seconds: int

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'token_id': self.token_id,
            'token': self.token,
            'qr_universal_link': self.qr_universal_link,
            'target_path': self.target_path,
            'issued_at': self.issued_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'ttl_seconds': self.ttl_seconds,
            'single_use': True,
            'contains_credentials': False,
        }


class WebToAppHandoffStore:
    """Thread-safe short-lived single-use QR handoff token store with bounded memory eviction."""

    is_persistent: bool = False

    def __init__(
        self,
        *,
        secret_key: bytes | None = None,
        env: Mapping[str, str] | None = None,
        max_entries: int = 10_000,
    ) -> None:
        self._explicit_secret = secret_key
        self._env = env
        self._max_entries = max(16, int(max_entries))
        self._lock = threading.RLock()
        self._by_id: dict[str, HandoffTokenRecord] = {}

    def _evict_expired_locked(self, now: datetime) -> None:
        if len(self._by_id) < self._max_entries:
            return
        stale_keys = [
            tid for tid, rec in self._by_id.items()
            if rec.expires_at <= now or rec.consumed_at is not None
        ]
        for tid in stale_keys:
            self._by_id.pop(tid, None)
        while len(self._by_id) >= self._max_entries:
            oldest = next(iter(self._by_id))
            self._by_id.pop(oldest, None)

    def _secret(self, env_override: Mapping[str, str] | None = None) -> bytes:
        return resolve_handoff_secret(
            self._explicit_secret,
            env=env_override if env_override is not None else self._env,
        )

    def issue(
        self,
        *,
        owner_user_id: str,
        session_id: str,
        target_path: str = 'wallet/sync',
        entitlement_id: str | None = None,
        order_ids: tuple[str, ...] = (),
        coupon_ids: tuple[str, ...] = (),
        ttl_seconds: int = DEFAULT_HANDOFF_TTL_SECONDS,
        now: datetime | None = None,
        env_override: Mapping[str, str] | None = None,
    ) -> IssuedHandoffToken:
        secret = self._secret(env_override)
        clean_user = (owner_user_id or '').strip()
        clean_session = (session_id or '').strip()
        clean_path = (target_path or '').strip().lstrip('/')
        if not clean_user or not clean_session:
            raise ValueError('owner_user_id and session_id are required')
        if not clean_path or '..' in clean_path or '://' in clean_path or len(clean_path) > 128:
            raise ValueError('invalid target_path')
        if type(ttl_seconds) is not int or not (MIN_HANDOFF_TTL_SECONDS <= ttl_seconds <= MAX_HANDOFF_TTL_SECONDS):
            raise ValueError(
                f'ttl_seconds must be an integer between {MIN_HANDOFF_TTL_SECONDS} and {MAX_HANDOFF_TTL_SECONDS}'
            )
        assert_no_sensitive_data(
            {
                'session_id': clean_session,
                'target_path': clean_path,
                'entitlement_id': entitlement_id,
                'order_ids': list(order_ids),
                'coupon_ids': list(coupon_ids),
            },
            context='handoff_token.issue',
        )

        issued_at = _utc_now() if now is None else _require_aware_utc(now, 'now')
        expires_at = issued_at + timedelta(seconds=ttl_seconds)
        token_id = generate_safe_opaque_id('ht', 16)
        nonce = secrets.token_urlsafe(18)
        exp_ts = int(expires_at.timestamp())
        mac_input = f'g2c-handoff-v1:{token_id}:{nonce}:{exp_ts}'.encode('utf-8')
        mac = hmac.new(secret, mac_input, hashlib.sha256).hexdigest()[:32]
        raw_token = f'{token_id}.{nonce}.{exp_ts}.{mac}'
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()

        record = HandoffTokenRecord(
            token_id=token_id,
            token_hash=token_hash,
            owner_user_id=clean_user,
            session_id=clean_session,
            target_path=clean_path,
            entitlement_id=entitlement_id,
            order_ids=tuple(order_ids),
            coupon_ids=tuple(coupon_ids),
            issued_at=issued_at,
            expires_at=expires_at,
        )
        with self._lock:
            self._evict_expired_locked(issued_at)
            self._by_id[token_id] = record

        return IssuedHandoffToken(
            token_id=token_id,
            token=raw_token,
            qr_universal_link=f'{HANDOFF_UNIVERSAL_LINK_BASE}?ht={raw_token}',
            target_path=clean_path,
            issued_at=issued_at,
            expires_at=expires_at,
            ttl_seconds=ttl_seconds,
        )

    def redeem(
        self,
        *,
        token: str,
        caller_user_id: str,
        now: datetime | None = None,
        env_override: Mapping[str, str] | None = None,
    ) -> HandoffTokenRecord:
        """Atomically verify HMAC, expiry, ownership, and consume the token once (anti-replay)."""
        secret = self._secret(env_override)
        clean_token = (token or '').strip()
        parts = clean_token.split('.')
        if len(parts) != 4:
            raise HandoffTokenInvalidError('malformed handoff token')
        token_id, nonce, exp_str, provided_mac = parts
        if not exp_str.isascii() or not exp_str.isdigit() or len(provided_mac) != 32:
            raise HandoffTokenInvalidError('malformed handoff token components')

        mac_input = f'g2c-handoff-v1:{token_id}:{nonce}:{exp_str}'.encode('utf-8')
        expected_mac = hmac.new(secret, mac_input, hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(expected_mac, provided_mac):
            raise HandoffTokenInvalidError('handoff token signature mismatch')

        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        token_hash = hashlib.sha256(clean_token.encode('utf-8')).hexdigest()

        with self._lock:
            record = self._by_id.get(token_id)
            if record is None or not hmac.compare_digest(record.token_hash, token_hash):
                raise HandoffTokenInvalidError('handoff token not found')
            # P1-8: Check ownership FIRST before consumed/expired to eliminate cross-account state enumeration oracle!
            if record.owner_user_id != (caller_user_id or '').strip():
                raise HandoffTokenOwnershipError('handoff token belongs to another account')
            if record.consumed_at is not None:
                raise HandoffTokenReplayedError('handoff token already redeemed')
            if current >= record.expires_at or int(current.timestamp()) >= int(exp_str):
                raise HandoffTokenExpiredError('handoff token expired')
            consumed = replace(record, consumed_at=current)
            self._by_id[token_id] = consumed
            return consumed
