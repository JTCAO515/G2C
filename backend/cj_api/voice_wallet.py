"""Call Lio Voice Minutes Wallet, Idempotent StoreKit 2 Ledger & Billing Audit (Build 115 Track A, #2969).

Backed by PostgreSQL 17 migration `0088_commerce_and_voice_ledger.sql` (`cj_voice_wallets`,
`cj_voice_ledger`, `cj_voice_sessions`) with an in-memory fallback (`InMemoryVoiceWalletService`)
for offline unit tests.

Business & compliance invariants (fail-closed):
  1. Strict deduction priority:
       (1) `free_trial`:       5 minutes (300s) one-time trial; single-session cap 2 minutes (120s)
                               when no paid Pass or Top-Up balance is available.
       (2) `trip_pass_grant`:  Included with active Trip Pass (expires with Pass):
                               - 7-Day Sprint (`pass_sprint_7d`):        30 min (1,800s)
                               - 14-Day Explorer (`pass_explorer_14d`):  60 min (3,600s)
                               - 30-Day Explorer (`pass_explorer_30d`): 120 min (7,200s)
                               - Duo 14-Day (`pass_duo_14d`):           120 min (7,200s)
                               - Guardian VIP (`pass_guardian_14d`):    200 min (12,000s)
                               - Business Annual (`pass_business_annual`): 200 min (12,000s)
       (3) Consumable IAP top-ups (valid 365 days from purchase):
                               - `g2c.voice.pack.30m`:  +30 min (1,800s), $4.99
                               - `g2c.voice.pack.120m`: +120 min (7,200s), $14.99
  2. Strict idempotency & concurrency safety:
       - Duplicate Apple StoreKit 2 `transaction_id` submissions NEVER credit twice (enforced by
         both application logic and PG17 partial unique indexes).
       - Apple refund / revocation notifications claw back ONLY the unconsumed remainder and are
         strictly idempotent.
       - Concurrent debits serialize via `SELECT ... FOR UPDATE` on `cj_voice_wallets` with DB
         `CHECK (... >= 0)` balance floors so balances NEVER go negative or double-deduct.
  3. Safety, Privacy & Copy redlines:
       - Exhausted voice wallet ONLY rejects paid voice calls; NEVER blocks 110/120/12308/12367
         SOS emergency cards or text chat (`sos_always_free=True`, `text_chat_unaffected=True`).
       - Copy & catalog payloads strictly forbid the word "Unlimited".
       - Zero raw audio, zero transcripts, and zero user dialogue PII stored anywhere.
  4. Fail-closed gate:
       - Controlled by `CJ_VOICE_WALLET_ENABLED` (default `'off'`). Invalid values fail closed.
       - Refuses non-persistent in-memory stores under multi-worker runtime (`CJ_API_PROCESSES > 1`).
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
import re
import threading
from typing import Any, Callable, Iterator, Literal, Mapping, Protocol, Sequence, runtime_checkable

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .commerce.orders.pii_guard import SensitiveDataError, assert_no_sensitive_data, generate_safe_opaque_id
from .commerce.registry import is_multi_worker_runtime
from .commerce.sku_catalog import (
    DEFAULT_PRODUCT_CATALOG,
    ProductCatalogRegistry,
    VoiceTopupSpec,
)
from .commerce.trip_pass import (
    AppleIapVerificationError,
    AppleIapVerifierNotConfiguredError,
    AppleTransactionJwsVerifier,
    DEFAULT_APPLE_BUNDLE_ID,
    VerifiedAppleTransaction,
    X5cAppleStoreKitJwsVerifier,
)

# ---------------------------------------------------------------------------
# Fail-Closed Switch & Core Constants
# ---------------------------------------------------------------------------

SWITCH_VOICE_WALLET_ENABLED = 'CJ_VOICE_WALLET_ENABLED'
_ENABLED_VALUES = frozenset(('1', 'on'))
_DISABLED_VALUES = frozenset(('0', 'off'))
_AUDIT = logging.getLogger('cj_usage.audit')

FREE_TRIAL_TOTAL_SECONDS = 300         # 5 minutes one-time trial
FREE_TRIAL_MAX_SESSION_SECONDS = 120   # 2 minutes single-session cap on free trial
MAX_PAID_SESSION_SECONDS = 1800        # 30 minutes safety ceiling per single paid session
TOPUP_NEVER_EXPIRES = True             # RT-11 (Apple 3.1.1): purchased IAP voice packs NEVER expire
TOPUP_VALIDITY_DAYS: int | None = None

VoiceSourceType = Literal[
    'free_trial',
    'trip_pass_grant',
    'iap_topup',
    'iap_topup_30m',
    'iap_topup_120m',
    'call_debit',
    'refund_reversal',
]
IAP_TOPUP_SOURCE_TYPES: frozenset[str] = frozenset(('iap_topup', 'iap_topup_30m', 'iap_topup_120m'))
CREDIT_GRANT_SOURCE_TYPES: frozenset[str] = frozenset(('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m'))

VoiceTrack = Literal['track1_qwen', 'track2_gemini', 'track3_on_device']
VoiceSessionStatus = Literal['active', 'settled', 'aborted']
SessionEndReason = Literal[
    'user_hangup',
    'silence_timeout_60s',
    'trial_cap_120s',
    'wallet_exhausted',
    'budget_cap',
    'upstream_error',
    'network_disconnect',
    'client_aborted',
    'server_shutdown',
    'zombie_heartbeat_timeout',
    'wall_clock_limit_reached',
    'audio_guide_resume',
    'sos_switch',
]

ALLOWED_VOICE_TRACKS: frozenset[str] = frozenset(('track1_qwen', 'track2_gemini', 'track3_on_device'))
ALLOWED_END_REASONS: frozenset[str] = frozenset((
    'user_hangup',
    'silence_timeout_60s',
    'trial_cap_120s',
    'wallet_exhausted',
    'budget_cap',
    'upstream_error',
    'network_disconnect',
    'client_aborted',
    'server_shutdown',
    'zombie_heartbeat_timeout',
    'wall_clock_limit_reached',
    'audio_guide_resume',
    'sos_switch',
))

SOS_EMERGENCY_NUMBERS: Mapping[str, str] = {
    'police': '110',
    'ambulance': '120',
    'consular_protection': '12308',
    'immigration_nia': '12367',
}

# Trip Pass included voice minutes (strictly aligned with Build 115 specification).
TRIP_PASS_VOICE_MINUTES: Mapping[str, int] = {
    'pass_sprint_7d': 30,
    'pass_explorer_14d': 60,
    'pass_explorer_30d': 120,
    'pass_duo_14d': 120,
    'pass_guardian_14d': 200,
    'pass_business_annual': 200,
}

_SAFE_IDEM_KEY_RE = re.compile(r'^[A-Za-z0-9_.:-]{4,192}\Z', re.ASCII)
_SAFE_TX_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,128}\Z', re.ASCII)
_SAFE_SESSION_ID_RE = re.compile(r'^vs_[0-9a-f]{32}\Z', re.ASCII)
_UNLIMITED_RE = re.compile(r'\bunlimited\b|无限(?:时长|分钟|通话|额度)', re.IGNORECASE)


def is_voice_wallet_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed switch reader for `CJ_VOICE_WALLET_ENABLED` (default off)."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_VOICE_WALLET_ENABLED)
    if raw is None:
        return False
    if type(raw) is not str:
        _AUDIT.warning('VOICE_WALLET_SWITCH_INVALID name=%s value_length=0 mode=off', SWITCH_VOICE_WALLET_ENABLED)
        return False
    norm = raw.strip().lower()
    if norm in _ENABLED_VALUES:
        return True
    if norm in _DISABLED_VALUES or norm == '':
        return False
    _AUDIT.warning(
        'VOICE_WALLET_SWITCH_INVALID name=%s value_length=%d mode=off',
        SWITCH_VOICE_WALLET_ENABLED,
        len(raw),
    )
    return False


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_utc(dt: datetime, label: str) -> datetime:
    if not isinstance(dt, datetime) or dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f'{label} must be timezone-aware')
    return dt.astimezone(timezone.utc)


def _validate_account_id(account_id: str) -> str:
    clean = (account_id or '').strip()
    if not clean or len(clean) > 256:
        raise ValueError('valid account_id (1..256 chars) is required')
    return clean


def _validate_idempotency_key(key: str) -> str:
    clean = (key or '').strip()
    if not _SAFE_IDEM_KEY_RE.fullmatch(clean):
        raise ValueError('invalid idempotency_key format')
    assert_no_sensitive_data(clean, context='voice_wallet.idempotency_key')
    return clean


def _validate_apple_tx_id(tx_id: str) -> str:
    clean = (tx_id or '').strip()
    if not _SAFE_TX_ID_RE.fullmatch(clean):
        raise ValueError('invalid apple_transaction_id format')
    return clean


def assert_no_unlimited_claim(value: Any, *, context: str = 'voice_wallet_copy') -> None:
    """Enforce compliance redline: voice wallet copy/catalog MUST NEVER claim 'Unlimited'."""
    if isinstance(value, str):
        if _UNLIMITED_RE.search(value):
            raise VoiceWalletComplianceError(f'forbidden unlimited claim detected in {context}')
        return
    if isinstance(value, Mapping):
        for k, v in value.items():
            assert_no_unlimited_claim(str(k), context=context)
            assert_no_unlimited_claim(v, context=f'{context}.{k}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_unlimited_claim(item, context=context)


def _free_trial_idempotency_key(account_id: str) -> str:
    # Hash account_id so idempotency_key is strictly safe ASCII and contains zero account_id residue post-erasure.
    return f'free_trial:{hashlib.sha256(account_id.encode("utf-8")).hexdigest()[:32]}'


def compute_billable_seconds(*, active_seconds: int, standby_seconds: int = 0) -> int:
    """Unified half-second integer rounding (RT-08): accumulate half-seconds once, then floor // 2."""
    if type(active_seconds) is not int or active_seconds < 0:
        raise ValueError('active_seconds must be a non-negative integer')
    if type(standby_seconds) is not int or standby_seconds < 0:
        raise ValueError('standby_seconds must be a non-negative integer')
    total_half_seconds = (active_seconds * 2) + standby_seconds
    return total_half_seconds // 2


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class VoiceWalletError(ValueError):
    """Base error for voice wallet operations."""


class VoiceWalletComplianceError(VoiceWalletError):
    """Raised when a compliance rule (no 'Unlimited', Apple IAP product mismatch, etc.) is violated."""


class VoiceWalletDisabledError(RuntimeError):
    """Raised fail-closed when `CJ_VOICE_WALLET_ENABLED` is off."""


class VoiceWalletConflictError(VoiceWalletError):
    """Raised on conflicting idempotency replay or cross-account Apple transaction_id reuse."""


class VoiceWalletExpiredGrantError(VoiceWalletError):
    """Raised when attempting to credit an already-expired Trip Pass or historical StoreKit 2 top-up."""


class InsufficientVoiceBalanceError(VoiceWalletError):
    """Raised when a strict voice debit exceeds available seconds (never blocks SOS/text)."""

    sos_always_free: bool = True
    text_chat_unaffected: bool = True


class VoiceSessionNotFoundError(LookupError):
    """Raised when a voice call session_id does not exist for the account."""


class VoiceSessionStateError(VoiceWalletError):
    """Raised on invalid voice session state transition or non-monotonic counter update."""


class VoiceSessionCapExceededError(VoiceSessionStateError):
    """Raised when strict call billing exceeds the session's authorized `max_session_seconds` ceiling."""


# ---------------------------------------------------------------------------
# Consumable StoreKit 2 Voice Pack Catalog (Zero "Unlimited")
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VoicePackSku:
    sku_id: str
    apple_product_id: str
    source_type: Literal['iap_topup', 'iap_topup_30m', 'iap_topup_120m']
    minutes: int
    seconds: int
    price_usd_minor: int
    name_en: str
    name_zh: str
    validity_days: int | None = None
    never_expires: bool = True

    @property
    def price_display_usd(self) -> str:
        return f'${self.price_usd_minor / 100:.2f}'

    def to_public_dict(self) -> dict[str, Any]:
        payload = {
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'billing_kind': 'consumable_iap',
            'source_type': self.source_type,
            'minutes': self.minutes,
            'seconds': self.seconds,
            'price_usd_minor': self.price_usd_minor,
            'price_display_usd': self.price_display_usd,
            'currency': 'USD',
            'validity_days': None,
            'never_expires': True,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'sos_always_free': True,
        }
        assert_no_unlimited_claim(payload, context='voice_pack_sku')
        return payload


def _spec_to_voice_pack_sku(spec: VoiceTopupSpec) -> VoicePackSku:
    return VoicePackSku(
        sku_id=spec.sku_id,
        apple_product_id=spec.apple_product_id,
        source_type=spec.source_type,
        minutes=spec.minutes,
        seconds=spec.seconds,
        price_usd_minor=spec.price_usd_minor,
        name_en=spec.name_en,
        name_zh=spec.name_zh,
        validity_days=None,
        never_expires=True,
    )


VOICE_PACK_CATALOG: tuple[VoicePackSku, ...] = tuple(
    _spec_to_voice_pack_sku(spec) for spec in DEFAULT_PRODUCT_CATALOG.voice_topups
)

VOICE_PACK_BY_SKU_ID: Mapping[str, VoicePackSku] = {sku.sku_id: sku for sku in VOICE_PACK_CATALOG}
VOICE_PACK_BY_APPLE_PRODUCT_ID: Mapping[str, VoicePackSku] = {
    sku.apple_product_id: sku for sku in VOICE_PACK_CATALOG
}
VOICE_PACK_APPLE_PRODUCT_IDS: frozenset[str] = frozenset(VOICE_PACK_BY_APPLE_PRODUCT_ID.keys())


def resolve_voice_pack_sku(
    product_id_or_sku: str,
    *,
    catalog: ProductCatalogRegistry | None = None,
    env: Mapping[str, str] | None = None,
) -> VoicePackSku | None:
    """SKU-agnostic voice pack lookup via configurable ProductCatalogRegistry."""
    active_catalog = (
        catalog
        if catalog is not None
        else (ProductCatalogRegistry.from_env(env) if env is not None else DEFAULT_PRODUCT_CATALOG)
    )
    spec = active_catalog.lookup_voice_topup(product_id_or_sku)
    if spec is not None:
        return _spec_to_voice_pack_sku(spec)
    return None


def build_voice_wallet_catalog(
    *,
    catalog: ProductCatalogRegistry | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return non-PII public Voice Minutes catalog (verified free of any 'Unlimited' claim)."""
    active_catalog = (
        catalog
        if catalog is not None
        else (ProductCatalogRegistry.from_env(env) if env is not None else DEFAULT_PRODUCT_CATALOG)
    )
    packs = [_spec_to_voice_pack_sku(s).to_public_dict() for s in active_catalog.voice_topups]
    pass_minutes = {
        s.sku_id: s.voice_minutes_included
        for s in active_catalog.trip_passes
        if s.voice_minutes_included > 0
    }
    payload: dict[str, Any] = {
        'schema': 'g2c.voice_wallet_catalog.v1',
        'deduction_priority': ['free_trial', 'trip_pass_grant', 'iap_topup'],
        'topup_never_expires': True,
        'free_trial': {
            'total_minutes': FREE_TRIAL_TOTAL_SECONDS // 60,
            'total_seconds': FREE_TRIAL_TOTAL_SECONDS,
            'single_session_cap_minutes': FREE_TRIAL_MAX_SESSION_SECONDS // 60,
            'single_session_cap_seconds': FREE_TRIAL_MAX_SESSION_SECONDS,
            'one_time_per_account': True,
        },
        'trip_pass_included_minutes': pass_minutes,
        'topup_packs': packs,
        'sos_always_free': True,
        'text_chat_unaffected': True,
        'emergency_numbers': dict(SOS_EMERGENCY_NUMBERS),
        'raw_audio_persisted': False,
    }
    assert_no_unlimited_claim(payload, context='voice_wallet_catalog')
    return payload


# ---------------------------------------------------------------------------
# Domain Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VoiceWalletSnapshot:
    account_id: str
    free_seconds_remaining: int
    free_trial_granted_at: datetime | None
    pass_seconds_remaining: int
    pass_expires_at: datetime | None
    topup_seconds_remaining: int
    topup_expires_at: datetime | None
    updated_at: datetime
    free_expires_at: datetime | None = None

    def effective_at(self, now: datetime | None = None) -> 'VoiceWalletSnapshot':
        """Return a view with expired gifted/pass buckets zeroed; purchased IAP top-up NEVER expires (RT-11)."""
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        eff_free = self.free_seconds_remaining
        eff_free_exp = self.free_expires_at
        if eff_free > 0 and eff_free_exp is not None and current >= eff_free_exp:
            eff_free = 0
            eff_free_exp = None
        eff_pass = self.pass_seconds_remaining
        eff_pass_exp = self.pass_expires_at
        if eff_pass > 0 and (eff_pass_exp is None or current >= eff_pass_exp):
            eff_pass = 0
            eff_pass_exp = None
        # RT-11 (Apple 3.1.1): topup_expires_at is None for all purchased IAP packs -> NEVER expires!
        eff_topup = self.topup_seconds_remaining
        eff_topup_exp = self.topup_expires_at
        if eff_topup > 0 and eff_topup_exp is not None and current >= eff_topup_exp:
            eff_topup = 0
            eff_topup_exp = None
        if (
            eff_free == self.free_seconds_remaining
            and eff_pass == self.pass_seconds_remaining
            and eff_topup == self.topup_seconds_remaining
        ):
            return self
        return replace(
            self,
            free_seconds_remaining=eff_free,
            free_expires_at=eff_free_exp,
            pass_seconds_remaining=eff_pass,
            pass_expires_at=eff_pass_exp,
            topup_seconds_remaining=eff_topup,
            topup_expires_at=eff_topup_exp,
        )

    @property
    def total_seconds_remaining(self) -> int:
        return self.free_seconds_remaining + self.pass_seconds_remaining + self.topup_seconds_remaining

    @property
    def is_trial_only(self) -> bool:
        return (
            self.free_seconds_remaining > 0
            and self.pass_seconds_remaining == 0
            and self.topup_seconds_remaining == 0
        )

    @property
    def max_next_session_seconds(self) -> int:
        total = self.total_seconds_remaining
        if total <= 0:
            return 0
        if self.is_trial_only:
            return min(FREE_TRIAL_MAX_SESSION_SECONDS, self.free_seconds_remaining)
        return min(MAX_PAID_SESSION_SECONDS, total)

    def to_public_dict(self, *, now: datetime | None = None) -> dict[str, Any]:
        eff = self.effective_at(now)
        payload = {
            'free_seconds_remaining': eff.free_seconds_remaining,
            'free_trial_claimed': eff.free_trial_granted_at is not None,
            'free_expires_at': eff.free_expires_at.isoformat() if eff.free_expires_at else None,
            'pass_seconds_remaining': eff.pass_seconds_remaining,
            'pass_expires_at': eff.pass_expires_at.isoformat() if eff.pass_expires_at else None,
            'topup_seconds_remaining': eff.topup_seconds_remaining,
            'topup_expires_at': eff.topup_expires_at.isoformat() if eff.topup_expires_at else None,
            'topup_never_expires': True,
            'total_seconds_remaining': eff.total_seconds_remaining,
            'can_start_paid_call': eff.total_seconds_remaining > 0,
            'max_next_session_seconds': eff.max_next_session_seconds,
            'free_trial_single_session_cap_seconds': FREE_TRIAL_MAX_SESSION_SECONDS,
            'deduction_priority': ['free_trial', 'trip_pass_grant', 'iap_topup'],
            'sos_always_free': True,
            'text_chat_unaffected': True,
            'emergency_numbers': dict(SOS_EMERGENCY_NUMBERS),
            'updated_at': eff.updated_at.isoformat(),
        }
        return payload


@dataclass(frozen=True)
class VoiceLedgerEntry:
    ledger_id: str
    account_id: str
    source_type: VoiceSourceType
    idempotency_key: str
    apple_transaction_id: str | None
    call_session_id: str | None
    entitlement_id: str | None
    reversal_of_ledger_id: str | None
    seconds_delta: int
    free_seconds_delta: int
    pass_seconds_delta: int
    topup_seconds_delta: int
    balance_after_seconds: int
    expires_at: datetime | None
    created_at: datetime

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'ledger_id': self.ledger_id,
            'source_type': self.source_type,
            'idempotency_key': self.idempotency_key,
            'apple_transaction_id': self.apple_transaction_id,
            'call_session_id': self.call_session_id,
            'entitlement_id': self.entitlement_id,
            'reversal_of_ledger_id': self.reversal_of_ledger_id,
            'seconds_delta': self.seconds_delta,
            'free_seconds_delta': self.free_seconds_delta,
            'pass_seconds_delta': self.pass_seconds_delta,
            'topup_seconds_delta': self.topup_seconds_delta,
            'balance_after_seconds': self.balance_after_seconds,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'created_at': self.created_at.isoformat(),
        }


@dataclass(frozen=True)
class VoiceLotRecord:
    lot_id: str
    account_id: str
    bucket: Literal['trip_pass', 'iap_topup']
    source_type: Literal['trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m']
    source_ledger_id: str
    apple_transaction_id: str | None
    entitlement_id: str | None
    initial_seconds: int
    remaining_seconds: int
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class VoiceSessionRecord:
    session_id: str
    account_id: str
    active_seconds: int
    standby_seconds: int
    billed_seconds: int
    track: VoiceTrack
    micro_usd_cost: int
    status: VoiceSessionStatus
    max_session_seconds: int
    end_reason: SessionEndReason | None
    started_at: datetime
    ended_at: datetime | None
    updated_at: datetime
    is_trial_only: bool = False
    lease_epoch: int = 1
    session_cap_micro_usd: int = 180_000
    media_ready_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    upstream_paused: bool = False
    pricing_region: str = 'cn-beijing'
    gateway_state: Mapping[str, Any] = field(default_factory=dict)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'session_id': self.session_id,
            'active_seconds': self.active_seconds,
            'standby_seconds': self.standby_seconds,
            'billed_seconds': self.billed_seconds,
            'track': self.track,
            'micro_usd_cost': self.micro_usd_cost,
            'status': self.status,
            'max_session_seconds': self.max_session_seconds,
            'is_trial_only': self.is_trial_only,
            'lease_epoch': self.lease_epoch,
            'session_cap_micro_usd': self.session_cap_micro_usd,
            'media_ready_at': self.media_ready_at.isoformat() if self.media_ready_at else None,
            'last_heartbeat_at': self.last_heartbeat_at.isoformat() if self.last_heartbeat_at else None,
            'upstream_paused': self.upstream_paused,
            'pricing_region': self.pricing_region,
            'end_reason': self.end_reason,
            'started_at': self.started_at.isoformat(),
            'ended_at': self.ended_at.isoformat() if self.ended_at else None,
            'updated_at': self.updated_at.isoformat(),
        }


@dataclass(frozen=True)
class CallAuthorizationResult:
    allowed: bool
    reason: str
    session_id: str | None
    max_session_seconds: int
    track: VoiceTrack
    wallet: VoiceWalletSnapshot
    sos_always_free: bool = True
    text_chat_unaffected: bool = True

    def to_public_dict(self, *, now: datetime | None = None) -> dict[str, Any]:
        return {
            'allowed': self.allowed,
            'reason': self.reason,
            'session_id': self.session_id,
            'max_session_seconds': self.max_session_seconds,
            'track': self.track,
            'wallet': self.wallet.to_public_dict(now=now),
            'sos_always_free': True,
            'text_chat_unaffected': True,
            'emergency_numbers': dict(SOS_EMERGENCY_NUMBERS),
        }


@dataclass(frozen=True)
class VoiceDebitResult:
    wallet: VoiceWalletSnapshot
    ledger_entry: VoiceLedgerEntry
    created: bool
    debited_seconds: int
    free_debited: int
    pass_debited: int
    topup_debited: int
    wallet_exhausted: bool
    session: VoiceSessionRecord | None = None


# ---------------------------------------------------------------------------
# VoiceWalletPort Protocol (integration contract for Build 115 Track B Call Lio)
# ---------------------------------------------------------------------------


@runtime_checkable
class VoiceWalletPort(Protocol):
    """Port consumed by Track B (`Call Lio`) for voice quota checks, call billing, and top-ups."""

    is_persistent: bool

    def get_wallet(
        self,
        account_id: str,
        *,
        now: datetime | None = None,
    ) -> VoiceWalletSnapshot: ...

    def ensure_free_trial(
        self,
        account_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]: ...

    def authorize_call_session(
        self,
        account_id: str,
        *,
        track: VoiceTrack = 'track1_qwen',
        auto_grant_free_trial: bool = True,
        session_cap_micro_usd: int = 180_000,
        pricing_region: str = 'cn-beijing',
        gateway_state: Mapping[str, Any] | None = None,
        max_session_seconds_override: int | None = None,
        now: datetime | None = None,
    ) -> CallAuthorizationResult: ...

    def get_session(
        self,
        account_id: str,
        session_id: str,
    ) -> VoiceSessionRecord | None: ...

    def save_session_gateway_state(
        self,
        *,
        account_id: str,
        session_id: str,
        expected_lease_epoch: int | None = None,
        active_seconds: int | None = None,
        standby_seconds: int | None = None,
        micro_usd_cost: int | None = None,
        media_ready_at: datetime | None = None,
        last_heartbeat_at: datetime | None = None,
        upstream_paused: bool | None = None,
        gateway_state: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> VoiceSessionRecord: ...

    def list_active_sessions(
        self,
        account_id: str | None = None,
        *,
        limit: int = 200,
    ) -> tuple[VoiceSessionRecord, ...]: ...

    def debit_call_usage(
        self,
        *,
        account_id: str,
        session_id: str,
        idempotency_key: str,
        active_seconds: int,
        standby_seconds: int = 0,
        debit_seconds_override: int | None = None,
        micro_usd_cost: int = 0,
        track: VoiceTrack | None = None,
        end_reason: SessionEndReason | None = None,
        finalize_session: bool = False,
        allow_partial_floor: bool = False,
        now: datetime | None = None,
    ) -> VoiceDebitResult: ...

    def grant_trip_pass_minutes(
        self,
        *,
        account_id: str,
        sku_id: str,
        entitlement_id: str,
        expires_at: datetime,
        apple_transaction_id: str | None = None,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        catalog: ProductCatalogRegistry | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]: ...

    def credit_apple_topup_from_verified_jws(
        self,
        *,
        account_id: str,
        verified_tx: VerifiedAppleTransaction,
        catalog: ProductCatalogRegistry | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]: ...

    def process_apple_refund_reversal(
        self,
        *,
        account_id: str,
        apple_transaction_id: str,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]: ...

    def is_apple_transaction_tombstoned(
        self,
        apple_transaction_id: str,
        *,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        account_id: str | None = None,
    ) -> bool: ...

    def revoke_trip_pass_minutes(
        self,
        *,
        account_id: str,
        entitlement_id: str,
        apple_transaction_id: str | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]: ...

    def list_ledger(
        self,
        account_id: str,
        *,
        limit: int = 50,
    ) -> tuple[VoiceLedgerEntry, ...]: ...

    def list_sessions(
        self,
        account_id: str,
        *,
        limit: int = 50,
    ) -> tuple[VoiceSessionRecord, ...]: ...


# ---------------------------------------------------------------------------
# Pure Deduction Engine Helper
# ---------------------------------------------------------------------------


def _compute_priority_debit(
    wallet: VoiceWalletSnapshot,
    requested_seconds: int,
    *,
    allow_partial_floor: bool,
    now: datetime,
) -> tuple[VoiceWalletSnapshot, int, int, int, int]:
    """Apply strict priority (free_trial -> trip_pass -> topup) returning (next_wallet, debited, d_free, d_pass, d_topup)."""
    if type(requested_seconds) is not int or requested_seconds < 0:
        raise ValueError('requested_seconds must be a non-negative integer')
    eff = wallet.effective_at(now)
    available = eff.total_seconds_remaining
    if requested_seconds > available and not allow_partial_floor:
        raise InsufficientVoiceBalanceError(
            f'insufficient voice wallet balance: need {requested_seconds}s, available {available}s'
        )
    target = min(requested_seconds, available) if allow_partial_floor else requested_seconds

    rem = target
    d_free = min(rem, eff.free_seconds_remaining)
    rem -= d_free
    d_pass = min(rem, eff.pass_seconds_remaining)
    rem -= d_pass
    d_topup = min(rem, eff.topup_seconds_remaining)
    rem -= d_topup

    next_free = eff.free_seconds_remaining - d_free
    next_pass = eff.pass_seconds_remaining - d_pass
    next_topup = eff.topup_seconds_remaining - d_topup
    next_wallet = VoiceWalletSnapshot(
        account_id=eff.account_id,
        free_seconds_remaining=next_free,
        free_trial_granted_at=eff.free_trial_granted_at,
        pass_seconds_remaining=next_pass,
        pass_expires_at=eff.pass_expires_at if next_pass > 0 else None,
        topup_seconds_remaining=next_topup,
        topup_expires_at=eff.topup_expires_at if next_topup > 0 else None,
        updated_at=now,
    )
    return next_wallet, target, d_free, d_pass, d_topup


def _recompute_snapshot_from_lots(
    *,
    account_id: str,
    free_seconds_remaining: int,
    free_trial_granted_at: datetime | None,
    lots: Sequence[VoiceLotRecord],
    updated_at: datetime,
    now: datetime,
    free_expires_at: datetime | None = None,
) -> VoiceWalletSnapshot:
    eff_free = free_seconds_remaining
    eff_free_exp = free_expires_at
    if eff_free > 0 and eff_free_exp is not None and now >= eff_free_exp:
        eff_free = 0
        eff_free_exp = None
    pass_sec = 0
    pass_exp: datetime | None = None
    topup_sec = 0
    topup_exp: datetime | None = None
    for lot in lots:
        if lot.revoked_at is not None or lot.remaining_seconds <= 0:
            continue
        if lot.expires_at is not None and lot.expires_at <= now:
            continue
        if lot.bucket == 'trip_pass':
            pass_sec += lot.remaining_seconds
            if lot.expires_at is not None and (pass_exp is None or lot.expires_at > pass_exp):
                pass_exp = lot.expires_at
        elif lot.bucket == 'iap_topup':
            topup_sec += lot.remaining_seconds
            if lot.expires_at is not None and (topup_exp is None or lot.expires_at > topup_exp):
                topup_exp = lot.expires_at
    return VoiceWalletSnapshot(
        account_id=account_id,
        free_seconds_remaining=eff_free,
        free_trial_granted_at=free_trial_granted_at,
        pass_seconds_remaining=pass_sec,
        pass_expires_at=pass_exp if pass_sec > 0 else None,
        topup_seconds_remaining=topup_sec,
        topup_expires_at=topup_exp if topup_sec > 0 else None,
        updated_at=updated_at,
        free_expires_at=eff_free_exp,
    )


def _debit_lots_fifo(
    lots: Sequence[VoiceLotRecord],
    *,
    bucket: Literal['trip_pass', 'iap_topup'],
    needed: int,
    now: datetime,
) -> tuple[dict[str, VoiceLotRecord], int]:
    """Consume earliest-expiring active lots first (NULLS LAST for never-expiring topups), FIFO."""
    if needed <= 0:
        return {}, 0
    eligible = [
        lot
        for lot in lots
        if lot.bucket == bucket
        and lot.revoked_at is None
        and lot.remaining_seconds > 0
        and (lot.expires_at is None or lot.expires_at > now)
    ]
    _MAX_DT = datetime.max.replace(tzinfo=timezone.utc)
    eligible.sort(key=lambda l: (l.expires_at is None, l.expires_at or _MAX_DT, l.created_at, l.lot_id))
    rem = needed
    updates: dict[str, VoiceLotRecord] = {}
    debited = 0
    for lot in eligible:
        if rem <= 0:
            break
        take = min(rem, lot.remaining_seconds)
        updates[lot.lot_id] = replace(lot, remaining_seconds=lot.remaining_seconds - take, updated_at=now)
        rem -= take
        debited += take
    return updates, debited


# ---------------------------------------------------------------------------
# In-Memory Implementation (Offline Unit Test Fallback)
# ---------------------------------------------------------------------------


class InMemoryVoiceWalletService:
    """Thread-safe in-memory `VoiceWalletPort` fallback for offline unit tests."""

    is_persistent: bool = False

    def __init__(self, *, catalog: ProductCatalogRegistry | None = None) -> None:
        self._lock = threading.RLock()
        self._catalog = catalog if catalog is not None else DEFAULT_PRODUCT_CATALOG
        self._wallets: dict[str, VoiceWalletSnapshot] = {}
        self._ledger_by_id: dict[str, VoiceLedgerEntry] = {}
        self._ledger_order: list[str] = []
        self._ledger_by_idem: dict[str, str] = {}
        self._grant_by_apple_tx: dict[str, str] = {}
        self._refund_by_apple_tx: dict[str, str] = {}
        self._grant_by_entitlement: dict[str, str] = {}
        self._reversal_by_orig_ledger: dict[str, str] = {}
        self._lots_by_id: dict[str, VoiceLotRecord] = {}
        self._lot_by_ledger_id: dict[str, str] = {}
        self._sessions: dict[str, VoiceSessionRecord] = {}
        # RT-35: authoritative (environment, bundle_id, apple_transaction_id) state & revocation tombstones
        self._apple_tx_states: dict[tuple[str, str, str], dict[str, Any]] = {}

    def _account_lots_locked(self, account_id: str) -> list[VoiceLotRecord]:
        return [l for l in self._lots_by_id.values() if l.account_id == account_id]

    def _get_or_init_locked(self, account_id: str, now: datetime) -> VoiceWalletSnapshot:
        w = self._wallets.get(account_id)
        if w is None:
            w = VoiceWalletSnapshot(
                account_id=account_id,
                free_seconds_remaining=0,
                free_trial_granted_at=None,
                pass_seconds_remaining=0,
                pass_expires_at=None,
                topup_seconds_remaining=0,
                topup_expires_at=None,
                updated_at=now,
            )
            self._wallets[account_id] = w
            return w
        return _recompute_snapshot_from_lots(
            account_id=account_id,
            free_seconds_remaining=w.free_seconds_remaining,
            free_trial_granted_at=w.free_trial_granted_at,
            lots=self._account_lots_locked(account_id),
            updated_at=w.updated_at,
            now=now,
            free_expires_at=w.free_expires_at,
        )

    def _append_ledger_locked(self, entry: VoiceLedgerEntry) -> None:
        self._ledger_by_id[entry.ledger_id] = entry
        self._ledger_order.append(entry.ledger_id)
        self._ledger_by_idem[entry.idempotency_key] = entry.ledger_id
        if entry.apple_transaction_id is not None:
            if entry.source_type in CREDIT_GRANT_SOURCE_TYPES:
                self._grant_by_apple_tx[entry.apple_transaction_id] = entry.ledger_id
            elif entry.source_type == 'refund_reversal':
                self._refund_by_apple_tx[entry.apple_transaction_id] = entry.ledger_id
        if entry.entitlement_id is not None and entry.source_type == 'trip_pass_grant':
            self._grant_by_entitlement[entry.entitlement_id] = entry.ledger_id
        if entry.reversal_of_ledger_id is not None:
            self._reversal_by_orig_ledger[entry.reversal_of_ledger_id] = entry.ledger_id

    def get_wallet(
        self,
        account_id: str,
        *,
        now: datetime | None = None,
    ) -> VoiceWalletSnapshot:
        clean_acc = _validate_account_id(account_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            w = self._wallets.get(clean_acc)
            if w is None:
                return VoiceWalletSnapshot(
                    account_id=clean_acc,
                    free_seconds_remaining=0,
                    free_trial_granted_at=None,
                    pass_seconds_remaining=0,
                    pass_expires_at=None,
                    topup_seconds_remaining=0,
                    topup_expires_at=None,
                    updated_at=stamp,
                )
            return _recompute_snapshot_from_lots(
                account_id=clean_acc,
                free_seconds_remaining=w.free_seconds_remaining,
                free_trial_granted_at=w.free_trial_granted_at,
                lots=self._account_lots_locked(clean_acc),
                updated_at=w.updated_at,
                now=stamp,
                free_expires_at=w.free_expires_at,
            )

    def ensure_free_trial(
        self,
        account_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        clean_acc = _validate_account_id(account_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        idem = _free_trial_idempotency_key(clean_acc)
        with self._lock:
            existing_id = self._ledger_by_idem.get(idem)
            w = self._get_or_init_locked(clean_acc, stamp)
            if existing_id is not None or w.free_trial_granted_at is not None:
                return w, (self._ledger_by_id.get(existing_id) if existing_id else None), False
            next_w = replace(
                w,
                free_seconds_remaining=FREE_TRIAL_TOTAL_SECONDS,
                free_trial_granted_at=stamp,
                updated_at=stamp,
            )
            entry = VoiceLedgerEntry(
                ledger_id=generate_safe_opaque_id('vl', 16),
                account_id=clean_acc,
                source_type='free_trial',
                idempotency_key=idem,
                apple_transaction_id=None,
                call_session_id=None,
                entitlement_id=None,
                reversal_of_ledger_id=None,
                seconds_delta=FREE_TRIAL_TOTAL_SECONDS,
                free_seconds_delta=FREE_TRIAL_TOTAL_SECONDS,
                pass_seconds_delta=0,
                topup_seconds_delta=0,
                balance_after_seconds=next_w.total_seconds_remaining,
                expires_at=None,
                created_at=stamp,
            )
            self._wallets[clean_acc] = next_w
            self._append_ledger_locked(entry)
            return next_w, entry, True

    def authorize_call_session(
        self,
        account_id: str,
        *,
        track: VoiceTrack = 'track1_qwen',
        auto_grant_free_trial: bool = True,
        session_cap_micro_usd: int = 180_000,
        pricing_region: str = 'cn-beijing',
        gateway_state: Mapping[str, Any] | None = None,
        max_session_seconds_override: int | None = None,
        now: datetime | None = None,
    ) -> CallAuthorizationResult:
        clean_acc = _validate_account_id(account_id)
        if track not in ALLOWED_VOICE_TRACKS:
            raise ValueError(f'unsupported voice track: {track!r}')
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            if auto_grant_free_trial:
                wallet, _, _ = self.ensure_free_trial(clean_acc, now=stamp)
            else:
                wallet = self._get_or_init_locked(clean_acc, stamp)
            if wallet.total_seconds_remaining <= 0:
                return CallAuthorizationResult(
                    allowed=False,
                    reason='wallet_exhausted',
                    session_id=None,
                    max_session_seconds=0,
                    track=track,
                    wallet=wallet,
                )
            trial_only = wallet.is_trial_only
            # RT-33: Enforce single active session per account for ALL accounts (trial AND paid!).
            has_active = any(
                s.account_id == clean_acc and s.status == 'active'
                for s in self._sessions.values()
            )
            if has_active:
                return CallAuthorizationResult(
                    allowed=False,
                    reason='trial_concurrent_session_active' if trial_only else 'concurrent_session_active',
                    session_id=None,
                    max_session_seconds=0,
                    track=track,
                    wallet=wallet,
                )
            max_sec = wallet.max_next_session_seconds
            if max_session_seconds_override is not None:
                max_sec = max(1, min(max_sec, int(max_session_seconds_override)))
            session = VoiceSessionRecord(
                session_id=generate_safe_opaque_id('vs', 16),
                account_id=clean_acc,
                active_seconds=0,
                standby_seconds=0,
                billed_seconds=0,
                track=track,
                micro_usd_cost=0,
                status='active',
                max_session_seconds=max_sec,
                end_reason=None,
                started_at=stamp,
                ended_at=None,
                updated_at=stamp,
                is_trial_only=trial_only,
                lease_epoch=1,
                session_cap_micro_usd=max(0, int(session_cap_micro_usd)),
                media_ready_at=None,
                last_heartbeat_at=stamp,
                upstream_paused=False,
                pricing_region=pricing_region if pricing_region in ('cn-beijing', 'ap-southeast-1') else 'cn-beijing',
                gateway_state=dict(gateway_state or {}),
            )
            self._sessions[session.session_id] = session
            return CallAuthorizationResult(
                allowed=True,
                reason='authorized',
                session_id=session.session_id,
                max_session_seconds=max_sec,
                track=track,
                wallet=wallet,
            )

    def get_session(
        self,
        account_id: str,
        session_id: str,
    ) -> VoiceSessionRecord | None:
        clean_acc = _validate_account_id(account_id)
        clean_sid = (session_id or '').strip()
        with self._lock:
            sess = self._sessions.get(clean_sid)
            if sess is None or sess.account_id != clean_acc:
                return None
            return sess

    def save_session_gateway_state(
        self,
        *,
        account_id: str,
        session_id: str,
        expected_lease_epoch: int | None = None,
        active_seconds: int | None = None,
        standby_seconds: int | None = None,
        micro_usd_cost: int | None = None,
        media_ready_at: datetime | None = None,
        last_heartbeat_at: datetime | None = None,
        upstream_paused: bool | None = None,
        gateway_state: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> VoiceSessionRecord:
        clean_acc = _validate_account_id(account_id)
        clean_sid = (session_id or '').strip()
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            sess = self._sessions.get(clean_sid)
            if sess is None or sess.account_id != clean_acc:
                raise VoiceSessionNotFoundError(clean_sid)
            if sess.status != 'active':
                raise VoiceSessionStateError(f'voice session {clean_sid} is already {sess.status}')
            if expected_lease_epoch is not None and sess.lease_epoch != expected_lease_epoch:
                raise VoiceSessionStateError('stale voice session lease_epoch')
            next_active = sess.active_seconds if active_seconds is None else max(sess.active_seconds, active_seconds)
            next_standby = sess.standby_seconds if standby_seconds is None else max(sess.standby_seconds, standby_seconds)
            next_cost = sess.micro_usd_cost if micro_usd_cost is None else max(sess.micro_usd_cost, micro_usd_cost)
            next_media_ready = sess.media_ready_at if sess.media_ready_at is not None else media_ready_at
            next_hb = last_heartbeat_at if last_heartbeat_at is not None else sess.last_heartbeat_at
            next_paused = sess.upstream_paused if upstream_paused is None else bool(upstream_paused)
            next_gw = dict(gateway_state) if gateway_state is not None else dict(sess.gateway_state)
            updated = replace(
                sess,
                active_seconds=next_active,
                standby_seconds=next_standby,
                micro_usd_cost=next_cost,
                lease_epoch=sess.lease_epoch + 1,
                media_ready_at=next_media_ready,
                last_heartbeat_at=next_hb,
                upstream_paused=next_paused,
                gateway_state=next_gw,
                updated_at=stamp,
            )
            self._sessions[clean_sid] = updated
            return updated

    def list_active_sessions(
        self,
        account_id: str | None = None,
        *,
        limit: int = 200,
    ) -> tuple[VoiceSessionRecord, ...]:
        cap = max(1, min(int(limit), 500))
        with self._lock:
            rows = [
                s for s in self._sessions.values()
                if s.status == 'active' and (account_id is None or s.account_id == account_id)
            ]
        rows.sort(key=lambda s: (s.started_at, s.session_id))
        return tuple(rows[:cap])

    def debit_call_usage(
        self,
        *,
        account_id: str,
        session_id: str,
        idempotency_key: str,
        active_seconds: int,
        standby_seconds: int = 0,
        debit_seconds_override: int | None = None,
        micro_usd_cost: int = 0,
        track: VoiceTrack | None = None,
        end_reason: SessionEndReason | None = None,
        finalize_session: bool = False,
        allow_partial_floor: bool = False,
        now: datetime | None = None,
    ) -> VoiceDebitResult:
        clean_acc = _validate_account_id(account_id)
        clean_sid = (session_id or '').strip()
        if not _SAFE_SESSION_ID_RE.fullmatch(clean_sid):
            raise ValueError('invalid session_id format')
        clean_idem = _validate_idempotency_key(idempotency_key)
        if type(micro_usd_cost) is not int or micro_usd_cost < 0:
            raise ValueError('micro_usd_cost must be a non-negative integer')
        if track is not None and track not in ALLOWED_VOICE_TRACKS:
            raise ValueError(f'unsupported track: {track!r}')
        if finalize_session:
            if end_reason is None or end_reason not in ALLOWED_END_REASONS:
                raise ValueError('valid closed end_reason is required when finalize_session=True')
        elif end_reason is not None and end_reason not in ALLOWED_END_REASONS:
            raise ValueError(f'unsupported end_reason: {end_reason!r}')
        total_billable = compute_billable_seconds(
            active_seconds=active_seconds,
            standby_seconds=standby_seconds,
        )
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')

        with self._lock:
            existing_lid = self._ledger_by_idem.get(clean_idem)
            if existing_lid is not None:
                existing = self._ledger_by_id[existing_lid]
                if existing.account_id != clean_acc or existing.source_type != 'call_debit' or existing.call_session_id != clean_sid:
                    raise VoiceWalletConflictError('idempotency_key conflict on call_debit')
                w = self._get_or_init_locked(clean_acc, stamp)
                sess = self._sessions.get(clean_sid)
                return VoiceDebitResult(
                    wallet=w,
                    ledger_entry=existing,
                    created=False,
                    debited_seconds=-existing.seconds_delta,
                    free_debited=-existing.free_seconds_delta,
                    pass_debited=-existing.pass_seconds_delta,
                    topup_debited=-existing.topup_seconds_delta,
                    wallet_exhausted=w.total_seconds_remaining == 0,
                    session=sess,
                )

            sess = self._sessions.get(clean_sid)
            if sess is None or sess.account_id != clean_acc:
                raise VoiceSessionNotFoundError(clean_sid)
            if sess.status != 'active':
                raise VoiceSessionStateError(f'voice session {clean_sid} is already {sess.status}')
            if active_seconds < sess.active_seconds or standby_seconds < sess.standby_seconds or micro_usd_cost < sess.micro_usd_cost:
                raise VoiceSessionStateError('session counters must be monotonic non-decreasing')
            next_track = sess.track if track is None else track
            if next_track == 'track3_on_device' and micro_usd_cost != 0:
                raise VoiceWalletComplianceError('track3_on_device must record zero micro_usd_cost')

            if debit_seconds_override is not None:
                if type(debit_seconds_override) is not int or debit_seconds_override < 0:
                    raise ValueError('debit_seconds_override must be a non-negative integer')
                delta_requested = debit_seconds_override
            else:
                delta_requested = max(0, total_billable - sess.billed_seconds)

            remaining_cap = max(0, sess.max_session_seconds - sess.billed_seconds)
            cap_clamped = False
            if delta_requested > remaining_cap:
                if not allow_partial_floor:
                    raise VoiceSessionCapExceededError(
                        f'voice session debit {delta_requested}s exceeds remaining max_session_seconds cap ({remaining_cap}s)'
                    )
                delta_requested = remaining_cap
                cap_clamped = True

            wallet = self._get_or_init_locked(clean_acc, stamp)
            available = wallet.total_seconds_remaining
            if delta_requested > available and not allow_partial_floor:
                raise InsufficientVoiceBalanceError(
                    f'insufficient voice wallet balance: need {delta_requested}s, available {available}s'
                )
            target = min(delta_requested, available) if allow_partial_floor else delta_requested

            rem = target
            d_free = min(rem, wallet.free_seconds_remaining)
            rem -= d_free
            acct_lots = self._account_lots_locked(clean_acc)
            pass_updates, d_pass = _debit_lots_fifo(acct_lots, bucket='trip_pass', needed=rem, now=stamp)
            rem -= d_pass
            topup_updates, d_topup = _debit_lots_fifo(acct_lots, bucket='iap_topup', needed=rem, now=stamp)
            rem -= d_topup
            debited = d_free + d_pass + d_topup

            for lid, updated_lot in pass_updates.items():
                self._lots_by_id[lid] = updated_lot
            for lid, updated_lot in topup_updates.items():
                self._lots_by_id[lid] = updated_lot

            next_wallet = _recompute_snapshot_from_lots(
                account_id=clean_acc,
                free_seconds_remaining=wallet.free_seconds_remaining - d_free,
                free_trial_granted_at=wallet.free_trial_granted_at,
                lots=self._account_lots_locked(clean_acc),
                updated_at=stamp,
                now=stamp,
                free_expires_at=wallet.free_expires_at,
            )
            entry = VoiceLedgerEntry(
                ledger_id=generate_safe_opaque_id('vl', 16),
                account_id=clean_acc,
                source_type='call_debit',
                idempotency_key=clean_idem,
                apple_transaction_id=None,
                call_session_id=clean_sid,
                entitlement_id=None,
                reversal_of_ledger_id=None,
                seconds_delta=-debited,
                free_seconds_delta=-d_free,
                pass_seconds_delta=-d_pass,
                topup_seconds_delta=-d_topup,
                balance_after_seconds=next_wallet.total_seconds_remaining,
                expires_at=None,
                created_at=stamp,
            )
            effective_finalize = finalize_session or cap_clamped
            effective_end_reason: SessionEndReason | None = (
                end_reason
                if (effective_finalize and end_reason is not None)
                else (
                    ('trial_cap_120s' if sess.is_trial_only else 'budget_cap')
                    if effective_finalize
                    else None
                )
            )
            next_status: VoiceSessionStatus = (
                'aborted' if (effective_finalize and effective_end_reason == 'client_aborted')
                else ('settled' if effective_finalize else 'active')
            )
            updated_sess = replace(
                sess,
                active_seconds=active_seconds,
                standby_seconds=standby_seconds,
                billed_seconds=sess.billed_seconds + debited,
                track=next_track,
                micro_usd_cost=micro_usd_cost,
                status=next_status,
                end_reason=effective_end_reason,
                ended_at=stamp if effective_finalize else None,
                updated_at=stamp,
            )
            self._wallets[clean_acc] = next_wallet
            self._sessions[clean_sid] = updated_sess
            self._append_ledger_locked(entry)
            return VoiceDebitResult(
                wallet=next_wallet,
                ledger_entry=entry,
                created=True,
                debited_seconds=debited,
                free_debited=d_free,
                pass_debited=d_pass,
                topup_debited=d_topup,
                wallet_exhausted=next_wallet.total_seconds_remaining == 0,
                session=updated_sess,
            )

    def grant_trip_pass_minutes(
        self,
        *,
        account_id: str,
        sku_id: str,
        entitlement_id: str,
        expires_at: datetime,
        apple_transaction_id: str | None = None,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        catalog: ProductCatalogRegistry | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        clean_acc = _validate_account_id(account_id)
        clean_sku = (sku_id or '').strip()
        active_catalog = catalog if catalog is not None else self._catalog
        minutes = active_catalog.trip_pass_voice_minutes(clean_sku)
        if minutes is None:
            minutes = TRIP_PASS_VOICE_MINUTES.get(clean_sku)
        if minutes is None:
            raise ValueError(f'unsupported Trip Pass sku_id for voice grant: {sku_id!r}')
        seconds = minutes * 60
        exp_utc = _require_aware_utc(expires_at, 'expires_at')
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_tx = _validate_apple_tx_id(apple_transaction_id) if apple_transaction_id else None
        clean_env = (environment or 'Production').strip() or 'Production'
        clean_bundle = (bundle_id or DEFAULT_APPLE_BUNDLE_ID).strip() or DEFAULT_APPLE_BUNDLE_ID
        idem = f'trip_pass_grant:{entitlement_id}'

        with self._lock:
            if clean_tx is not None:
                tx_state = self._apple_tx_states.get((clean_env, clean_bundle, clean_tx))
                if tx_state is not None:
                    owner = tx_state.get('account_id')
                    if owner is not None and owner != clean_acc:
                        raise VoiceWalletConflictError('apple_transaction_id belongs to another account')
                    if tx_state.get('state') == 'revoked':
                        raise VoiceWalletConflictError('apple_transaction_id is revoked/tombstoned')

            existing_lid = self._ledger_by_idem.get(idem)
            if existing_lid is None and clean_tx is not None:
                existing_lid = self._grant_by_apple_tx.get(clean_tx)
            if existing_lid is not None:
                existing = self._ledger_by_id[existing_lid]
                if existing.account_id != clean_acc or existing.source_type != 'trip_pass_grant':
                    raise VoiceWalletConflictError('trip_pass_grant already bound to another account or source')
                return self._get_or_init_locked(clean_acc, stamp), existing, False

            if exp_utc <= stamp:
                raise VoiceWalletExpiredGrantError('cannot grant voice minutes for an already-expired Trip Pass')

            wallet = self._get_or_init_locked(clean_acc, stamp)
            ledger_id = generate_safe_opaque_id('vl', 16)
            lot = VoiceLotRecord(
                lot_id=generate_safe_opaque_id('vt', 16),
                account_id=clean_acc,
                bucket='trip_pass',
                source_type='trip_pass_grant',
                source_ledger_id=ledger_id,
                apple_transaction_id=clean_tx,
                entitlement_id=entitlement_id,
                initial_seconds=seconds,
                remaining_seconds=seconds,
                expires_at=exp_utc,
                revoked_at=None,
                created_at=stamp,
                updated_at=stamp,
            )
            self._lots_by_id[lot.lot_id] = lot
            self._lot_by_ledger_id[ledger_id] = lot.lot_id
            next_w = _recompute_snapshot_from_lots(
                account_id=clean_acc,
                free_seconds_remaining=wallet.free_seconds_remaining,
                free_trial_granted_at=wallet.free_trial_granted_at,
                lots=self._account_lots_locked(clean_acc),
                updated_at=stamp,
                now=stamp,
                free_expires_at=wallet.free_expires_at,
            )
            entry = VoiceLedgerEntry(
                ledger_id=ledger_id,
                account_id=clean_acc,
                source_type='trip_pass_grant',
                idempotency_key=idem,
                apple_transaction_id=clean_tx,
                call_session_id=None,
                entitlement_id=entitlement_id,
                reversal_of_ledger_id=None,
                seconds_delta=seconds,
                free_seconds_delta=0,
                pass_seconds_delta=seconds,
                topup_seconds_delta=0,
                balance_after_seconds=next_w.total_seconds_remaining,
                expires_at=exp_utc,
                created_at=stamp,
            )
            if clean_tx is not None:
                self._apple_tx_states.setdefault(
                    (clean_env, clean_bundle, clean_tx),
                    {
                        'state': 'granted',
                        'account_id': clean_acc,
                        'product_id': clean_sku,
                        'revoked_at': None,
                    },
                )
            self._wallets[clean_acc] = next_w
            self._append_ledger_locked(entry)
            return next_w, entry, True

    def is_apple_transaction_tombstoned(
        self,
        apple_transaction_id: str,
        *,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        account_id: str | None = None,
    ) -> bool:
        clean_tx = _validate_apple_tx_id(apple_transaction_id)
        key = (environment.strip() or 'Production', bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID, clean_tx)
        with self._lock:
            st = self._apple_tx_states.get(key)
            return st is not None and st.get('state') == 'revoked'

    def _record_tombstone_reversal_locked(
        self,
        *,
        account_id: str,
        apple_transaction_id: str,
        environment: str,
        bundle_id: str,
        product_id: str | None,
        revoked_at: datetime,
        stamp: datetime,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        key = (environment, bundle_id, apple_transaction_id)
        existing_st = self._apple_tx_states.get(key)
        if existing_st is None:
            self._apple_tx_states[key] = {
                'state': 'revoked',
                'account_id': account_id,
                'product_id': product_id,
                'revoked_at': revoked_at,
            }
        else:
            existing_st['state'] = 'revoked'
            if existing_st.get('revoked_at') is None:
                existing_st['revoked_at'] = revoked_at

        idem = f'refund_reversal:{apple_transaction_id}'
        existing_rev_id = self._refund_by_apple_tx.get(apple_transaction_id) or self._ledger_by_idem.get(idem)
        wallet = self._get_or_init_locked(account_id, stamp)
        if existing_rev_id is not None:
            return wallet, self._ledger_by_id[existing_rev_id], False

        entry = VoiceLedgerEntry(
            ledger_id=generate_safe_opaque_id('vl', 16),
            account_id=account_id,
            source_type='refund_reversal',
            idempotency_key=idem,
            apple_transaction_id=apple_transaction_id,
            call_session_id=None,
            entitlement_id=None,
            reversal_of_ledger_id=None,
            seconds_delta=0,
            free_seconds_delta=0,
            pass_seconds_delta=0,
            topup_seconds_delta=0,
            balance_after_seconds=wallet.total_seconds_remaining,
            expires_at=None,
            created_at=stamp,
        )
        self._append_ledger_locked(entry)
        return wallet, entry, True

    def credit_apple_topup_from_verified_jws(
        self,
        *,
        account_id: str,
        verified_tx: VerifiedAppleTransaction,
        now: datetime | None = None,
        catalog: ProductCatalogRegistry | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        clean_acc = _validate_account_id(account_id)
        active_catalog = catalog if catalog is not None else self._catalog
        pack = resolve_voice_pack_sku(verified_tx.product_id, catalog=active_catalog)
        if pack is None:
            raise VoiceWalletComplianceError(f'unknown Voice Pack Apple productId: {verified_tx.product_id!r}')
        clean_tx = _validate_apple_tx_id(verified_tx.transaction_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        idem = f'apple_iap:{clean_tx}'
        tx_key = (verified_tx.environment, verified_tx.bundle_id, clean_tx)

        with self._lock:
            if verified_tx.revocation_date is not None:
                orig_lid = self._grant_by_apple_tx.get(clean_tx)
                if orig_lid is None:
                    # RT-35 Path A: Revoked JWS arrived BEFORE purchase grant -> persist irreversible tombstone!
                    w_tomb, tomb_entry, tomb_created = self._record_tombstone_reversal_locked(
                        account_id=clean_acc,
                        apple_transaction_id=clean_tx,
                        environment=verified_tx.environment,
                        bundle_id=verified_tx.bundle_id,
                        product_id=verified_tx.product_id,
                        revoked_at=verified_tx.revocation_date,
                        stamp=stamp,
                    )
                    return w_tomb, tomb_entry, tomb_created
                w_rev, rev_entry, rev_created = self.process_apple_refund_reversal(
                    account_id=clean_acc,
                    apple_transaction_id=clean_tx,
                    environment=verified_tx.environment,
                    bundle_id=verified_tx.bundle_id,
                    now=stamp,
                )
                return w_rev, rev_entry, rev_created

            # RT-35 + P0-1: Check authoritative state & cross-account ownership BEFORE granting!
            existing_state = self._apple_tx_states.get(tx_key)
            if existing_state is not None:
                owner = existing_state.get('account_id')
                if owner is not None and owner != clean_acc:
                    raise VoiceWalletConflictError('apple_transaction_id already claimed or revoked by another account')
                if existing_state.get('state') == 'revoked':
                    # Late/stale un-revoked purchase JWS arrived AFTER refund tombstone -> strictly refuse credit!
                    return self._get_or_init_locked(clean_acc, stamp), None, False

            existing_lid = self._grant_by_apple_tx.get(clean_tx) or self._ledger_by_idem.get(idem)
            if existing_lid is not None:
                existing = self._ledger_by_id[existing_lid]
                if existing.account_id != clean_acc or existing.source_type != pack.source_type:
                    raise VoiceWalletConflictError('apple_transaction_id already claimed by another account or SKU')
                return self._get_or_init_locked(clean_acc, stamp), existing, False

            # RT-11 (Apple 3.1.1): Purchased IAP voice packs NEVER expire (`expires_at=None`)!
            wallet = self._get_or_init_locked(clean_acc, stamp)
            ledger_id = generate_safe_opaque_id('vl', 16)
            lot = VoiceLotRecord(
                lot_id=generate_safe_opaque_id('vt', 16),
                account_id=clean_acc,
                bucket='iap_topup',
                source_type=pack.source_type,
                source_ledger_id=ledger_id,
                apple_transaction_id=clean_tx,
                entitlement_id=None,
                initial_seconds=pack.seconds,
                remaining_seconds=pack.seconds,
                expires_at=None,
                revoked_at=None,
                created_at=stamp,
                updated_at=stamp,
            )
            self._lots_by_id[lot.lot_id] = lot
            self._lot_by_ledger_id[ledger_id] = lot.lot_id
            next_w = _recompute_snapshot_from_lots(
                account_id=clean_acc,
                free_seconds_remaining=wallet.free_seconds_remaining,
                free_trial_granted_at=wallet.free_trial_granted_at,
                lots=self._account_lots_locked(clean_acc),
                updated_at=stamp,
                now=stamp,
                free_expires_at=wallet.free_expires_at,
            )
            entry = VoiceLedgerEntry(
                ledger_id=ledger_id,
                account_id=clean_acc,
                source_type=pack.source_type,
                idempotency_key=idem,
                apple_transaction_id=clean_tx,
                call_session_id=None,
                entitlement_id=None,
                reversal_of_ledger_id=None,
                seconds_delta=pack.seconds,
                free_seconds_delta=0,
                pass_seconds_delta=0,
                topup_seconds_delta=pack.seconds,
                balance_after_seconds=next_w.total_seconds_remaining,
                expires_at=None,
                created_at=stamp,
            )
            self._apple_tx_states[tx_key] = {
                'state': 'granted',
                'account_id': clean_acc,
                'product_id': verified_tx.product_id,
                'revoked_at': None,
            }
            self._wallets[clean_acc] = next_w
            self._append_ledger_locked(entry)
            return next_w, entry, True

    def _reverse_grant_locked(
        self,
        *,
        account_id: str,
        orig: VoiceLedgerEntry,
        idem_key: str,
        apple_transaction_id: str | None,
        stamp: datetime,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        if orig.account_id != account_id:
            raise VoiceWalletConflictError('refund target ledger entry belongs to another account')
        existing_rev_id = self._reversal_by_orig_ledger.get(orig.ledger_id) or self._ledger_by_idem.get(idem_key)
        if existing_rev_id is not None:
            return self._get_or_init_locked(account_id, stamp), self._ledger_by_id[existing_rev_id], False

        wallet = self._get_or_init_locked(account_id, stamp)
        if orig.source_type not in CREDIT_GRANT_SOURCE_TYPES:
            raise VoiceWalletConflictError(f'source_type {orig.source_type!r} cannot be refunded')

        lot_id = self._lot_by_ledger_id.get(orig.ledger_id)
        target_lot = self._lots_by_id.get(lot_id) if lot_id is not None else None
        if target_lot is not None:
            clawback = (
                target_lot.remaining_seconds
                if (target_lot.revoked_at is None and (target_lot.expires_at is None or target_lot.expires_at > stamp))
                else 0
            )
            self._lots_by_id[target_lot.lot_id] = replace(
                target_lot,
                remaining_seconds=0,
                revoked_at=stamp,
                updated_at=stamp,
            )
        else:
            clawback = 0

        next_w = _recompute_snapshot_from_lots(
            account_id=account_id,
            free_seconds_remaining=wallet.free_seconds_remaining,
            free_trial_granted_at=wallet.free_trial_granted_at,
            lots=self._account_lots_locked(account_id),
            updated_at=stamp,
            now=stamp,
            free_expires_at=wallet.free_expires_at,
        )
        d_pass = -clawback if orig.source_type == 'trip_pass_grant' else 0
        d_topup = -clawback if orig.source_type in IAP_TOPUP_SOURCE_TYPES else 0

        entry = VoiceLedgerEntry(
            ledger_id=generate_safe_opaque_id('vl', 16),
            account_id=account_id,
            source_type='refund_reversal',
            idempotency_key=idem_key,
            apple_transaction_id=apple_transaction_id or orig.apple_transaction_id,
            call_session_id=None,
            entitlement_id=orig.entitlement_id,
            reversal_of_ledger_id=orig.ledger_id,
            seconds_delta=-clawback,
            free_seconds_delta=0,
            pass_seconds_delta=d_pass,
            topup_seconds_delta=d_topup,
            balance_after_seconds=next_w.total_seconds_remaining,
            expires_at=None,
            created_at=stamp,
        )
        self._wallets[account_id] = next_w
        self._append_ledger_locked(entry)
        return next_w, entry, True

    def process_apple_refund_reversal(
        self,
        *,
        account_id: str,
        apple_transaction_id: str,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        clean_acc = _validate_account_id(account_id)
        clean_tx = _validate_apple_tx_id(apple_transaction_id)
        clean_env = environment.strip() or 'Production'
        clean_bundle = bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        idem = f'refund_reversal:{clean_tx}'

        with self._lock:
            existing_rev = self._refund_by_apple_tx.get(clean_tx)
            if existing_rev is not None:
                rev = self._ledger_by_id[existing_rev]
                if rev.account_id != clean_acc:
                    raise VoiceWalletConflictError('apple_transaction_id refund belongs to another account')
                tx_key = (clean_env, clean_bundle, clean_tx)
                self._apple_tx_states.setdefault(
                    tx_key,
                    {'state': 'revoked', 'account_id': clean_acc, 'product_id': None, 'revoked_at': stamp},
                )['state'] = 'revoked'
                return self._get_or_init_locked(clean_acc, stamp), rev, False

            orig_lid = self._grant_by_apple_tx.get(clean_tx)
            if orig_lid is None:
                # RT-35 Path B: Apple Server Notification V2 refund arrived BEFORE purchase grant!
                # Persist irreversible tombstone so any late purchase JWS is strictly rejected (net balance == 0).
                return self._record_tombstone_reversal_locked(
                    account_id=clean_acc,
                    apple_transaction_id=clean_tx,
                    environment=clean_env,
                    bundle_id=clean_bundle,
                    product_id=None,
                    revoked_at=stamp,
                    stamp=stamp,
                )
            orig = self._ledger_by_id[orig_lid]
            tx_key = (clean_env, clean_bundle, clean_tx)
            st = self._apple_tx_states.setdefault(
                tx_key,
                {'state': 'revoked', 'account_id': clean_acc, 'product_id': None, 'revoked_at': stamp},
            )
            st['state'] = 'revoked'
            if st.get('revoked_at') is None:
                st['revoked_at'] = stamp
            return self._reverse_grant_locked(
                account_id=clean_acc,
                orig=orig,
                idem_key=idem,
                apple_transaction_id=clean_tx,
                stamp=stamp,
            )

    def revoke_trip_pass_minutes(
        self,
        *,
        account_id: str,
        entitlement_id: str,
        apple_transaction_id: str | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        clean_acc = _validate_account_id(account_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            orig_lid = self._grant_by_entitlement.get(entitlement_id)
            if orig_lid is None:
                return self._get_or_init_locked(clean_acc, stamp), None, False
            orig = self._ledger_by_id[orig_lid]
            idem = f'refund_reversal:ent:{entitlement_id}'
            return self._reverse_grant_locked(
                account_id=clean_acc,
                orig=orig,
                idem_key=idem,
                apple_transaction_id=apple_transaction_id or orig.apple_transaction_id,
                stamp=stamp,
            )

    def list_ledger(
        self,
        account_id: str,
        *,
        limit: int = 50,
    ) -> tuple[VoiceLedgerEntry, ...]:
        clean_acc = _validate_account_id(account_id)
        cap = max(1, min(int(limit), 200))
        with self._lock:
            rows = [
                self._ledger_by_id[lid]
                for lid in reversed(self._ledger_order)
                if self._ledger_by_id[lid].account_id == clean_acc
            ]
        return tuple(rows[:cap])

    def list_sessions(
        self,
        account_id: str,
        *,
        limit: int = 50,
    ) -> tuple[VoiceSessionRecord, ...]:
        clean_acc = _validate_account_id(account_id)
        cap = max(1, min(int(limit), 200))
        with self._lock:
            rows = [s for s in self._sessions.values() if s.account_id == clean_acc]
        rows.sort(key=lambda s: (s.started_at, s.session_id), reverse=True)
        return tuple(rows[:cap])


# ---------------------------------------------------------------------------
# PostgreSQL 17 Implementation (Migration 0088, FORCE RLS, FOR UPDATE)
# ---------------------------------------------------------------------------

_WALLET_SELECT_COLS = (
    'account_id, free_seconds_remaining, free_trial_granted_at, '
    'pass_seconds_remaining, pass_expires_at, '
    'topup_seconds_remaining, topup_expires_at, updated_at, free_expires_at'
)
_LEDGER_SELECT_COLS = (
    'ledger_id, account_id, source_type, idempotency_key, apple_transaction_id, '
    'call_session_id, entitlement_id, reversal_of_ledger_id, seconds_delta, '
    'free_seconds_delta, pass_seconds_delta, topup_seconds_delta, '
    'balance_after_seconds, expires_at, created_at'
)
_SESSION_SELECT_COLS = (
    'session_id, account_id, active_seconds, standby_seconds, billed_seconds, '
    'track, micro_usd_cost, status, max_session_seconds, end_reason, '
    'started_at, ended_at, updated_at, is_trial_only, '
    'lease_epoch, session_cap_micro_usd, media_ready_at, last_heartbeat_at, '
    'upstream_paused, pricing_region, gateway_state_json'
)
_LOT_INSERT_COLS = (
    'lot_id, account_id, bucket, source_type, source_ledger_id, '
    'apple_transaction_id, entitlement_id, initial_seconds, remaining_seconds, '
    'expires_at, revoked_at, created_at, updated_at'
)


def _row_to_wallet(row: tuple[Any, ...]) -> VoiceWalletSnapshot:
    return VoiceWalletSnapshot(
        account_id=row[0],
        free_seconds_remaining=int(row[1]),
        free_trial_granted_at=row[2],
        pass_seconds_remaining=int(row[3]),
        pass_expires_at=row[4],
        topup_seconds_remaining=int(row[5]),
        topup_expires_at=row[6],
        updated_at=row[7],
        free_expires_at=row[8] if len(row) > 8 else None,
    )


def _row_to_ledger(row: tuple[Any, ...]) -> VoiceLedgerEntry:
    return VoiceLedgerEntry(
        ledger_id=row[0],
        account_id=row[1],
        source_type=row[2],
        idempotency_key=row[3],
        apple_transaction_id=row[4],
        call_session_id=row[5],
        entitlement_id=row[6],
        reversal_of_ledger_id=row[7],
        seconds_delta=int(row[8]),
        free_seconds_delta=int(row[9]),
        pass_seconds_delta=int(row[10]),
        topup_seconds_delta=int(row[11]),
        balance_after_seconds=int(row[12]),
        expires_at=row[13],
        created_at=row[14],
    )


def _row_to_session(row: tuple[Any, ...]) -> VoiceSessionRecord:
    raw_gw = row[20] if len(row) > 20 else {}
    if isinstance(raw_gw, str):
        try:
            raw_gw = json.loads(raw_gw)
        except ValueError:
            raw_gw = {}
    gw_map = dict(raw_gw) if isinstance(raw_gw, Mapping) else {}
    return VoiceSessionRecord(
        session_id=row[0],
        account_id=row[1],
        active_seconds=int(row[2]),
        standby_seconds=int(row[3]),
        billed_seconds=int(row[4]),
        track=row[5],
        micro_usd_cost=int(row[6]),
        status=row[7],
        max_session_seconds=int(row[8]),
        end_reason=row[9],
        started_at=row[10],
        ended_at=row[11],
        updated_at=row[12],
        is_trial_only=bool(row[13]),
        lease_epoch=int(row[14]) if len(row) > 14 and row[14] is not None else 1,
        session_cap_micro_usd=int(row[15]) if len(row) > 15 and row[15] is not None else 180_000,
        media_ready_at=row[16] if len(row) > 16 else None,
        last_heartbeat_at=row[17] if len(row) > 17 else None,
        upstream_paused=bool(row[18]) if len(row) > 18 else False,
        pricing_region=str(row[19]) if len(row) > 19 and row[19] else 'cn-beijing',
        gateway_state=gw_map,
    )


class PostgresVoiceWalletService:
    """PostgreSQL 17 persistent `VoiceWalletPort` (migrations 0088+0089, FORCE RLS, row-locked atomicity)."""

    is_persistent: bool = True

    def __init__(
        self,
        conn: Any = None,
        *,
        connect_scoped: Callable[[str], Any] | None = None,
        catalog: ProductCatalogRegistry | None = None,
    ) -> None:
        if conn is None and connect_scoped is None:
            raise ValueError('PostgresVoiceWalletService requires either conn or connect_scoped')
        self._conn = conn
        self._connect_scoped = connect_scoped
        self._catalog = catalog if catalog is not None else DEFAULT_PRODUCT_CATALOG

    @contextmanager
    def _connection(self, account_id: str) -> Iterator[Any]:
        if self._conn is not None:
            yield self._conn
            return
        assert self._connect_scoped is not None
        with self._connect_scoped(account_id) as conn:
            conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (account_id,))
            yield conn

    def _recompute_wallet_from_lots(
        self,
        cur: Any,
        *,
        account_id: str,
        free_seconds_remaining: int,
        free_trial_granted_at: datetime | None,
        updated_at: datetime,
        now: datetime,
        free_expires_at: datetime | None = None,
    ) -> VoiceWalletSnapshot:
        eff_free = free_seconds_remaining
        eff_free_exp = free_expires_at
        if eff_free > 0 and eff_free_exp is not None and now >= eff_free_exp:
            eff_free = 0
            eff_free_exp = None
        cur.execute(
            'SELECT bucket, COALESCE(SUM(remaining_seconds), 0), MAX(expires_at) '
            'FROM public.cj_voice_lots '
            'WHERE account_id = %s AND remaining_seconds > 0 '
            'AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > %s) '
            'GROUP BY bucket',
            (account_id, now),
        )
        pass_sec = 0
        pass_exp: datetime | None = None
        topup_sec = 0
        topup_exp: datetime | None = None
        for bucket, total_sec, max_exp in cur.fetchall():
            sec_int = int(total_sec)
            if bucket == 'trip_pass' and sec_int > 0:
                pass_sec = sec_int
                pass_exp = max_exp
            elif bucket == 'iap_topup' and sec_int > 0:
                topup_sec = sec_int
                topup_exp = max_exp
        return VoiceWalletSnapshot(
            account_id=account_id,
            free_seconds_remaining=eff_free,
            free_trial_granted_at=free_trial_granted_at,
            pass_seconds_remaining=pass_sec,
            pass_expires_at=pass_exp,
            topup_seconds_remaining=topup_sec,
            topup_expires_at=topup_exp,
            updated_at=updated_at,
            free_expires_at=eff_free_exp,
        )

    def _lock_or_create_wallet(self, cur: Any, account_id: str, now: datetime) -> VoiceWalletSnapshot:
        cur.execute(
            'INSERT INTO public.cj_voice_wallets ('
            'account_id, free_seconds_remaining, free_trial_granted_at, free_expires_at, '
            'pass_seconds_remaining, pass_expires_at, '
            'topup_seconds_remaining, topup_expires_at, created_at, updated_at'
            ') VALUES (%s, 0, NULL, NULL, 0, NULL, 0, NULL, %s, %s) '
            'ON CONFLICT (account_id) DO NOTHING',
            (account_id, now, now),
        )
        cur.execute(
            f'SELECT {_WALLET_SELECT_COLS} FROM public.cj_voice_wallets '
            'WHERE account_id = %s FOR UPDATE',
            (account_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise VoiceWalletConflictError('voice wallet unavailable under active account scope')
        raw = _row_to_wallet(row)
        return self._recompute_wallet_from_lots(
            cur,
            account_id=raw.account_id,
            free_seconds_remaining=raw.free_seconds_remaining,
            free_trial_granted_at=raw.free_trial_granted_at,
            updated_at=raw.updated_at,
            now=now,
            free_expires_at=raw.free_expires_at,
        )

    def _insert_lot_row(
        self,
        cur: Any,
        *,
        account_id: str,
        bucket: Literal['trip_pass', 'iap_topup'],
        source_type: Literal['trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m'],
        source_ledger_id: str,
        apple_transaction_id: str | None,
        entitlement_id: str | None,
        seconds: int,
        expires_at: datetime | None,
        now: datetime,
    ) -> str:
        lot_id = generate_safe_opaque_id('vt', 16)
        cur.execute(
            f'INSERT INTO public.cj_voice_lots ({_LOT_INSERT_COLS}) VALUES ('
            '%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s'
            ') RETURNING lot_id',
            (
                lot_id,
                account_id,
                bucket,
                source_type,
                source_ledger_id,
                apple_transaction_id,
                entitlement_id,
                seconds,
                seconds,
                expires_at,
                now,
                now,
            ),
        )
        return cur.fetchone()[0]

    def _debit_lots_fifo_sql(
        self,
        cur: Any,
        *,
        account_id: str,
        bucket: Literal['trip_pass', 'iap_topup'],
        needed: int,
        now: datetime,
    ) -> int:
        if needed <= 0:
            return 0
        cur.execute(
            'SELECT lot_id, remaining_seconds FROM public.cj_voice_lots '
            'WHERE account_id = %s AND bucket = %s '
            'AND remaining_seconds > 0 AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > %s) '
            'ORDER BY expires_at ASC NULLS LAST, created_at ASC, lot_id ASC FOR UPDATE',
            (account_id, bucket, now),
        )
        rem = needed
        debited = 0
        for lot_id, lot_rem in cur.fetchall():
            if rem <= 0:
                break
            take = min(rem, int(lot_rem))
            cur.execute(
                'UPDATE public.cj_voice_lots '
                'SET remaining_seconds = remaining_seconds - %s, updated_at = %s '
                'WHERE lot_id = %s',
                (take, now, lot_id),
            )
            rem -= take
            debited += take
        return debited

    def _persist_wallet(self, cur: Any, wallet: VoiceWalletSnapshot) -> VoiceWalletSnapshot:
        cur.execute(
            'UPDATE public.cj_voice_wallets '
            'SET free_seconds_remaining = %s, free_trial_granted_at = %s, free_expires_at = %s, '
            'pass_seconds_remaining = %s, pass_expires_at = %s, '
            'topup_seconds_remaining = %s, topup_expires_at = %s, updated_at = %s '
            f'WHERE account_id = %s RETURNING {_WALLET_SELECT_COLS}',
            (
                wallet.free_seconds_remaining,
                wallet.free_trial_granted_at,
                wallet.free_expires_at,
                wallet.pass_seconds_remaining,
                wallet.pass_expires_at,
                wallet.topup_seconds_remaining,
                wallet.topup_expires_at,
                wallet.updated_at,
                wallet.account_id,
            ),
        )
        return _row_to_wallet(cur.fetchone())

    def _insert_ledger_row(self, cur: Any, entry: VoiceLedgerEntry) -> VoiceLedgerEntry | None:
        cur.execute(
            f'INSERT INTO public.cj_voice_ledger ({_LEDGER_SELECT_COLS}) VALUES ('
            '%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s'
            ') ON CONFLICT DO NOTHING '
            f'RETURNING {_LEDGER_SELECT_COLS}',
            (
                entry.ledger_id,
                entry.account_id,
                entry.source_type,
                entry.idempotency_key,
                entry.apple_transaction_id,
                entry.call_session_id,
                entry.entitlement_id,
                entry.reversal_of_ledger_id,
                entry.seconds_delta,
                entry.free_seconds_delta,
                entry.pass_seconds_delta,
                entry.topup_seconds_delta,
                entry.balance_after_seconds,
                entry.expires_at,
                entry.created_at,
            ),
        )
        row = cur.fetchone()
        return None if row is None else _row_to_ledger(row)

    def get_wallet(
        self,
        account_id: str,
        *,
        now: datetime | None = None,
    ) -> VoiceWalletSnapshot:
        clean_acc = _validate_account_id(account_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_WALLET_SELECT_COLS} FROM public.cj_voice_wallets WHERE account_id = %s',
                    (clean_acc,),
                )
                row = cur.fetchone()
                if row is None:
                    return VoiceWalletSnapshot(
                        account_id=clean_acc,
                        free_seconds_remaining=0,
                        free_trial_granted_at=None,
                        pass_seconds_remaining=0,
                        pass_expires_at=None,
                        topup_seconds_remaining=0,
                        topup_expires_at=None,
                        updated_at=stamp,
                    )
                raw = _row_to_wallet(row)
                return self._recompute_wallet_from_lots(
                    cur,
                    account_id=raw.account_id,
                    free_seconds_remaining=raw.free_seconds_remaining,
                    free_trial_granted_at=raw.free_trial_granted_at,
                    updated_at=raw.updated_at,
                    now=stamp,
                    free_expires_at=raw.free_expires_at,
                )

    def _ensure_free_trial_with_cursor(
        self,
        cur: Any,
        account_id: str,
        stamp: datetime,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        wallet = self._lock_or_create_wallet(cur, account_id, stamp)
        idem = _free_trial_idempotency_key(account_id)
        if wallet.free_trial_granted_at is not None:
            cur.execute(
                f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                "WHERE account_id = %s AND source_type = 'free_trial' LIMIT 1",
                (account_id,),
            )
            row = cur.fetchone()
            return wallet, (None if row is None else _row_to_ledger(row)), False

        next_w = replace(
            wallet,
            free_seconds_remaining=FREE_TRIAL_TOTAL_SECONDS,
            free_trial_granted_at=stamp,
            updated_at=stamp,
        )
        candidate = VoiceLedgerEntry(
            ledger_id=generate_safe_opaque_id('vl', 16),
            account_id=account_id,
            source_type='free_trial',
            idempotency_key=idem,
            apple_transaction_id=None,
            call_session_id=None,
            entitlement_id=None,
            reversal_of_ledger_id=None,
            seconds_delta=FREE_TRIAL_TOTAL_SECONDS,
            free_seconds_delta=FREE_TRIAL_TOTAL_SECONDS,
            pass_seconds_delta=0,
            topup_seconds_delta=0,
            balance_after_seconds=next_w.total_seconds_remaining,
            expires_at=None,
            created_at=stamp,
        )
        inserted = self._insert_ledger_row(cur, candidate)
        if inserted is None:
            cur.execute(
                f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                "WHERE account_id = %s AND source_type = 'free_trial' LIMIT 1",
                (account_id,),
            )
            existing = cur.fetchone()
            return wallet, (None if existing is None else _row_to_ledger(existing)), False
        saved_w = self._persist_wallet(cur, next_w)
        return saved_w, inserted, True

    def ensure_free_trial(
        self,
        account_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        clean_acc = _validate_account_id(account_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                return self._ensure_free_trial_with_cursor(cur, clean_acc, stamp)

    def authorize_call_session(
        self,
        account_id: str,
        *,
        track: VoiceTrack = 'track1_qwen',
        auto_grant_free_trial: bool = True,
        session_cap_micro_usd: int = 180_000,
        pricing_region: str = 'cn-beijing',
        gateway_state: Mapping[str, Any] | None = None,
        max_session_seconds_override: int | None = None,
        now: datetime | None = None,
    ) -> CallAuthorizationResult:
        clean_acc = _validate_account_id(account_id)
        if track not in ALLOWED_VOICE_TRACKS:
            raise ValueError(f'unsupported voice track: {track!r}')
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_region = pricing_region if pricing_region in ('cn-beijing', 'ap-southeast-1') else 'cn-beijing'
        gw_json = json.dumps(dict(gateway_state or {}), separators=(',', ':'), sort_keys=True)

        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                if auto_grant_free_trial:
                    wallet, _, _ = self._ensure_free_trial_with_cursor(cur, clean_acc, stamp)
                else:
                    wallet = self._lock_or_create_wallet(cur, clean_acc, stamp)
                if wallet.total_seconds_remaining <= 0:
                    return CallAuthorizationResult(
                        allowed=False,
                        reason='wallet_exhausted',
                        session_id=None,
                        max_session_seconds=0,
                        track=track,
                        wallet=wallet,
                    )
                trial_only = wallet.is_trial_only
                # RT-33: Enforce single active session per account for ALL accounts (trial AND paid!)
                cur.execute(
                    'SELECT 1 FROM public.cj_voice_sessions '
                    "WHERE account_id = %s AND status = 'active' LIMIT 1",
                    (clean_acc,),
                )
                if cur.fetchone() is not None:
                    return CallAuthorizationResult(
                        allowed=False,
                        reason='trial_concurrent_session_active' if trial_only else 'concurrent_session_active',
                        session_id=None,
                        max_session_seconds=0,
                        track=track,
                        wallet=wallet,
                    )
                max_sec = wallet.max_next_session_seconds
                if max_session_seconds_override is not None:
                    max_sec = max(1, min(max_sec, int(max_session_seconds_override)))
                session_id = generate_safe_opaque_id('vs', 16)
                cur.execute(
                    f'INSERT INTO public.cj_voice_sessions ({_SESSION_SELECT_COLS}) VALUES ('
                    '%s, %s, 0, 0, 0, %s, 0, %s, %s, NULL, %s, NULL, %s, %s, '
                    '1, %s, NULL, %s, false, %s, %s::jsonb'
                    f') RETURNING {_SESSION_SELECT_COLS}',
                    (
                        session_id,
                        clean_acc,
                        track,
                        'active',
                        max_sec,
                        stamp,
                        stamp,
                        trial_only,
                        max(0, int(session_cap_micro_usd)),
                        stamp,
                        clean_region,
                        gw_json,
                    ),
                )
                created_sess = _row_to_session(cur.fetchone())
                return CallAuthorizationResult(
                    allowed=True,
                    reason='authorized',
                    session_id=created_sess.session_id,
                    max_session_seconds=created_sess.max_session_seconds,
                    track=created_sess.track,
                    wallet=wallet,
                )

    def get_session(
        self,
        account_id: str,
        session_id: str,
    ) -> VoiceSessionRecord | None:
        clean_acc = _validate_account_id(account_id)
        clean_sid = (session_id or '').strip()
        if not _SAFE_SESSION_ID_RE.fullmatch(clean_sid):
            return None
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions '
                    'WHERE session_id = %s AND account_id = %s',
                    (clean_sid, clean_acc),
                )
                row = cur.fetchone()
        return None if row is None else _row_to_session(row)

    def save_session_gateway_state(
        self,
        *,
        account_id: str,
        session_id: str,
        expected_lease_epoch: int | None = None,
        active_seconds: int | None = None,
        standby_seconds: int | None = None,
        micro_usd_cost: int | None = None,
        media_ready_at: datetime | None = None,
        last_heartbeat_at: datetime | None = None,
        upstream_paused: bool | None = None,
        gateway_state: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> VoiceSessionRecord:
        clean_acc = _validate_account_id(account_id)
        clean_sid = (session_id or '').strip()
        if not _SAFE_SESSION_ID_RE.fullmatch(clean_sid):
            raise ValueError('invalid session_id format')
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions '
                    'WHERE session_id = %s AND account_id = %s FOR UPDATE',
                    (clean_sid, clean_acc),
                )
                row = cur.fetchone()
                if row is None:
                    raise VoiceSessionNotFoundError(clean_sid)
                sess = _row_to_session(row)
                if sess.status != 'active':
                    raise VoiceSessionStateError(f'voice session {clean_sid} is already {sess.status}')
                if expected_lease_epoch is not None and sess.lease_epoch != expected_lease_epoch:
                    raise VoiceSessionStateError('stale voice session lease_epoch')
                next_active = sess.active_seconds if active_seconds is None else max(sess.active_seconds, active_seconds)
                next_standby = sess.standby_seconds if standby_seconds is None else max(sess.standby_seconds, standby_seconds)
                next_cost = sess.micro_usd_cost if micro_usd_cost is None else max(sess.micro_usd_cost, micro_usd_cost)
                next_media_ready = sess.media_ready_at if sess.media_ready_at is not None else media_ready_at
                next_hb = last_heartbeat_at if last_heartbeat_at is not None else sess.last_heartbeat_at
                next_paused = sess.upstream_paused if upstream_paused is None else bool(upstream_paused)
                next_gw = dict(gateway_state) if gateway_state is not None else dict(sess.gateway_state)
                gw_json = json.dumps(next_gw, separators=(',', ':'), sort_keys=True)
                cur.execute(
                    'UPDATE public.cj_voice_sessions '
                    'SET active_seconds = %s, standby_seconds = %s, micro_usd_cost = %s, '
                    'lease_epoch = lease_epoch + 1, media_ready_at = %s, last_heartbeat_at = %s, '
                    'upstream_paused = %s, gateway_state_json = %s::jsonb, updated_at = %s '
                    f'WHERE session_id = %s RETURNING {_SESSION_SELECT_COLS}',
                    (
                        next_active,
                        next_standby,
                        next_cost,
                        next_media_ready,
                        next_hb,
                        next_paused,
                        gw_json,
                        stamp,
                        clean_sid,
                    ),
                )
                return _row_to_session(cur.fetchone())

    def list_active_sessions(
        self,
        account_id: str | None = None,
        *,
        limit: int = 200,
    ) -> tuple[VoiceSessionRecord, ...]:
        cap = max(1, min(int(limit), 500))
        if account_id is None:
            if self._conn is None:
                return ()
            with self._conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions '
                    "WHERE status = 'active' ORDER BY started_at ASC, session_id ASC LIMIT %s",
                    (cap,),
                )
                rows = cur.fetchall()
            return tuple(_row_to_session(r) for r in rows)
        clean_acc = _validate_account_id(account_id)
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions '
                    "WHERE account_id = %s AND status = 'active' ORDER BY started_at ASC, session_id ASC LIMIT %s",
                    (clean_acc, cap),
                )
                rows = cur.fetchall()
        return tuple(_row_to_session(r) for r in rows)

    def debit_call_usage(
        self,
        *,
        account_id: str,
        session_id: str,
        idempotency_key: str,
        active_seconds: int,
        standby_seconds: int = 0,
        debit_seconds_override: int | None = None,
        micro_usd_cost: int = 0,
        track: VoiceTrack | None = None,
        end_reason: SessionEndReason | None = None,
        finalize_session: bool = False,
        allow_partial_floor: bool = False,
        now: datetime | None = None,
    ) -> VoiceDebitResult:
        clean_acc = _validate_account_id(account_id)
        clean_sid = (session_id or '').strip()
        if not _SAFE_SESSION_ID_RE.fullmatch(clean_sid):
            raise ValueError('invalid session_id format')
        clean_idem = _validate_idempotency_key(idempotency_key)
        if type(micro_usd_cost) is not int or micro_usd_cost < 0:
            raise ValueError('micro_usd_cost must be a non-negative integer')
        if track is not None and track not in ALLOWED_VOICE_TRACKS:
            raise ValueError(f'unsupported track: {track!r}')
        if finalize_session:
            if end_reason is None or end_reason not in ALLOWED_END_REASONS:
                raise ValueError('valid closed end_reason is required when finalize_session=True')
        elif end_reason is not None and end_reason not in ALLOWED_END_REASONS:
            raise ValueError(f'unsupported end_reason: {end_reason!r}')
        total_billable = compute_billable_seconds(
            active_seconds=active_seconds,
            standby_seconds=standby_seconds,
        )
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')

        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                # Fixed lock order: cj_voice_wallets -> cj_voice_sessions -> cj_voice_lots.
                wallet = self._lock_or_create_wallet(cur, clean_acc, stamp)

                cur.execute(
                    f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger WHERE idempotency_key = %s',
                    (clean_idem,),
                )
                existing_row = cur.fetchone()
                if existing_row is not None:
                    existing = _row_to_ledger(existing_row)
                    if existing.account_id != clean_acc or existing.source_type != 'call_debit' or existing.call_session_id != clean_sid:
                        raise VoiceWalletConflictError('idempotency_key conflict on call_debit')
                    cur.execute(
                        f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions WHERE session_id = %s',
                        (clean_sid,),
                    )
                    s_row = cur.fetchone()
                    return VoiceDebitResult(
                        wallet=wallet,
                        ledger_entry=existing,
                        created=False,
                        debited_seconds=-existing.seconds_delta,
                        free_debited=-existing.free_seconds_delta,
                        pass_debited=-existing.pass_seconds_delta,
                        topup_debited=-existing.topup_seconds_delta,
                        wallet_exhausted=wallet.total_seconds_remaining == 0,
                        session=None if s_row is None else _row_to_session(s_row),
                    )

                cur.execute(
                    f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions '
                    'WHERE session_id = %s FOR UPDATE',
                    (clean_sid,),
                )
                s_row = cur.fetchone()
                if s_row is None:
                    raise VoiceSessionNotFoundError(clean_sid)
                sess = _row_to_session(s_row)
                if sess.account_id != clean_acc:
                    raise VoiceSessionNotFoundError(clean_sid)
                if sess.status != 'active':
                    raise VoiceSessionStateError(f'voice session {clean_sid} is already {sess.status}')
                if active_seconds < sess.active_seconds or standby_seconds < sess.standby_seconds or micro_usd_cost < sess.micro_usd_cost:
                    raise VoiceSessionStateError('session counters must be monotonic non-decreasing')
                next_track = sess.track if track is None else track
                if next_track == 'track3_on_device' and micro_usd_cost != 0:
                    raise VoiceWalletComplianceError('track3_on_device must record zero micro_usd_cost')

                if debit_seconds_override is not None:
                    if type(debit_seconds_override) is not int or debit_seconds_override < 0:
                        raise ValueError('debit_seconds_override must be a non-negative integer')
                    delta_requested = debit_seconds_override
                else:
                    delta_requested = max(0, total_billable - sess.billed_seconds)

                remaining_cap = max(0, sess.max_session_seconds - sess.billed_seconds)
                cap_clamped = False
                if delta_requested > remaining_cap:
                    if not allow_partial_floor:
                        raise VoiceSessionCapExceededError(
                            f'voice session debit {delta_requested}s exceeds remaining max_session_seconds cap ({remaining_cap}s)'
                        )
                    delta_requested = remaining_cap
                    cap_clamped = True

                available = wallet.total_seconds_remaining
                if delta_requested > available and not allow_partial_floor:
                    raise InsufficientVoiceBalanceError(
                        f'insufficient voice wallet balance: need {delta_requested}s, available {available}s'
                    )
                target = min(delta_requested, available) if allow_partial_floor else delta_requested

                rem = target
                d_free = min(rem, wallet.free_seconds_remaining)
                rem -= d_free
                d_pass = self._debit_lots_fifo_sql(
                    cur,
                    account_id=clean_acc,
                    bucket='trip_pass',
                    needed=rem,
                    now=stamp,
                )
                rem -= d_pass
                d_topup = self._debit_lots_fifo_sql(
                    cur,
                    account_id=clean_acc,
                    bucket='iap_topup',
                    needed=rem,
                    now=stamp,
                )
                rem -= d_topup
                debited = d_free + d_pass + d_topup

                next_wallet = self._recompute_wallet_from_lots(
                    cur,
                    account_id=clean_acc,
                    free_seconds_remaining=wallet.free_seconds_remaining - d_free,
                    free_trial_granted_at=wallet.free_trial_granted_at,
                    updated_at=stamp,
                    now=stamp,
                    free_expires_at=wallet.free_expires_at,
                )
                candidate = VoiceLedgerEntry(
                    ledger_id=generate_safe_opaque_id('vl', 16),
                    account_id=clean_acc,
                    source_type='call_debit',
                    idempotency_key=clean_idem,
                    apple_transaction_id=None,
                    call_session_id=clean_sid,
                    entitlement_id=None,
                    reversal_of_ledger_id=None,
                    seconds_delta=-debited,
                    free_seconds_delta=-d_free,
                    pass_seconds_delta=-d_pass,
                    topup_seconds_delta=-d_topup,
                    balance_after_seconds=next_wallet.total_seconds_remaining,
                    expires_at=None,
                    created_at=stamp,
                )
                inserted = self._insert_ledger_row(cur, candidate)
                if inserted is None:
                    raise VoiceWalletConflictError('idempotency_key already claimed outside visible scope')

                saved_wallet = self._persist_wallet(cur, next_wallet)
                effective_finalize = finalize_session or cap_clamped
                effective_end_reason: SessionEndReason | None = (
                    end_reason
                    if (effective_finalize and end_reason is not None)
                    else (
                        ('trial_cap_120s' if sess.is_trial_only else 'budget_cap')
                        if effective_finalize
                        else None
                    )
                )
                next_status: VoiceSessionStatus = (
                    'aborted' if (effective_finalize and effective_end_reason == 'client_aborted')
                    else ('settled' if effective_finalize else 'active')
                )
                cur.execute(
                    'UPDATE public.cj_voice_sessions '
                    'SET active_seconds = %s, standby_seconds = %s, billed_seconds = %s, '
                    'track = %s, micro_usd_cost = %s, status = %s, end_reason = %s, '
                    'ended_at = %s, updated_at = %s '
                    f'WHERE session_id = %s RETURNING {_SESSION_SELECT_COLS}',
                    (
                        active_seconds,
                        standby_seconds,
                        sess.billed_seconds + debited,
                        next_track,
                        micro_usd_cost,
                        next_status,
                        effective_end_reason,
                        stamp if effective_finalize else None,
                        stamp,
                        clean_sid,
                    ),
                )
                updated_sess = _row_to_session(cur.fetchone())
                return VoiceDebitResult(
                    wallet=saved_wallet,
                    ledger_entry=inserted,
                    created=True,
                    debited_seconds=debited,
                    free_debited=d_free,
                    pass_debited=d_pass,
                    topup_debited=d_topup,
                    wallet_exhausted=saved_wallet.total_seconds_remaining == 0,
                    session=updated_sess,
                )

    def grant_trip_pass_minutes(
        self,
        *,
        account_id: str,
        sku_id: str,
        entitlement_id: str,
        expires_at: datetime,
        apple_transaction_id: str | None = None,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        catalog: ProductCatalogRegistry | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        clean_acc = _validate_account_id(account_id)
        clean_sku = (sku_id or '').strip()
        active_catalog = catalog if catalog is not None else self._catalog
        minutes = active_catalog.trip_pass_voice_minutes(clean_sku)
        if minutes is None:
            minutes = TRIP_PASS_VOICE_MINUTES.get(clean_sku)
        if minutes is None:
            raise ValueError(f'unsupported Trip Pass sku_id for voice grant: {sku_id!r}')
        seconds = minutes * 60
        exp_utc = _require_aware_utc(expires_at, 'expires_at')
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_tx = _validate_apple_tx_id(apple_transaction_id) if apple_transaction_id else None
        clean_env = (environment or 'Production').strip() or 'Production'
        clean_bundle = (bundle_id or DEFAULT_APPLE_BUNDLE_ID).strip() or DEFAULT_APPLE_BUNDLE_ID
        idem = f'trip_pass_grant:{entitlement_id}'

        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                wallet = self._lock_or_create_wallet(cur, clean_acc, stamp)

                # P0-2 + RT-35: When linked to an Apple transaction, strictly verify authoritative state
                # (blocks revoked tombstones AND RLS-hidden cross-account claims!).
                if clean_tx is not None:
                    cur.execute(
                        'INSERT INTO public.cj_apple_transaction_states ('
                        'environment, bundle_id, apple_transaction_id, account_id, product_id, '
                        "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
                        ") VALUES (%s, %s, %s, %s, %s, 'trip_pass', 'granted', NULL, NULL, %s, %s) "
                        'ON CONFLICT (environment, bundle_id, apple_transaction_id) DO NOTHING '
                        'RETURNING state, account_id',
                        (clean_env, clean_bundle, clean_tx, clean_acc, clean_sku, stamp, stamp),
                    )
                    claimed_tx = cur.fetchone()
                    if claimed_tx is None:
                        cur.execute(
                            'SELECT state, account_id FROM public.cj_apple_transaction_states '
                            'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s FOR UPDATE',
                            (clean_env, clean_bundle, clean_tx),
                        )
                        visible_tx = cur.fetchone()
                        if visible_tx is None:
                            raise VoiceWalletConflictError(
                                'apple_transaction_id already claimed or revoked by another account'
                            )
                        if visible_tx[1] is not None and visible_tx[1] != clean_acc:
                            raise VoiceWalletConflictError('apple_transaction_id belongs to another account')
                        if visible_tx[0] == 'revoked':
                            raise VoiceWalletConflictError('apple_transaction_id is revoked/tombstoned')

                if clean_tx is not None:
                    cur.execute(
                        f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                        'WHERE idempotency_key = %s '
                        "OR (apple_transaction_id = %s AND source_type IN ('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m')) "
                        'LIMIT 1',
                        (idem, clean_tx),
                    )
                else:
                    cur.execute(
                        f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                        'WHERE idempotency_key = %s LIMIT 1',
                        (idem,),
                    )
                existing_row = cur.fetchone()
                if existing_row is not None:
                    existing = _row_to_ledger(existing_row)
                    if existing.account_id != clean_acc or existing.source_type != 'trip_pass_grant':
                        raise VoiceWalletConflictError('trip_pass_grant conflict')
                    return wallet, existing, False

                if exp_utc <= stamp:
                    raise VoiceWalletExpiredGrantError('cannot grant voice minutes for an already-expired Trip Pass')

                candidate = VoiceLedgerEntry(
                    ledger_id=generate_safe_opaque_id('vl', 16),
                    account_id=clean_acc,
                    source_type='trip_pass_grant',
                    idempotency_key=idem,
                    apple_transaction_id=clean_tx,
                    call_session_id=None,
                    entitlement_id=entitlement_id,
                    reversal_of_ledger_id=None,
                    seconds_delta=seconds,
                    free_seconds_delta=0,
                    pass_seconds_delta=seconds,
                    topup_seconds_delta=0,
                    balance_after_seconds=wallet.total_seconds_remaining + seconds,
                    expires_at=exp_utc,
                    created_at=stamp,
                )
                inserted = self._insert_ledger_row(cur, candidate)
                if inserted is None:
                    raise VoiceWalletConflictError('trip_pass_grant already claimed by another account')
                self._insert_lot_row(
                    cur,
                    account_id=clean_acc,
                    bucket='trip_pass',
                    source_type='trip_pass_grant',
                    source_ledger_id=inserted.ledger_id,
                    apple_transaction_id=clean_tx,
                    entitlement_id=entitlement_id,
                    seconds=seconds,
                    expires_at=exp_utc,
                    now=stamp,
                )
                next_w = self._recompute_wallet_from_lots(
                    cur,
                    account_id=clean_acc,
                    free_seconds_remaining=wallet.free_seconds_remaining,
                    free_trial_granted_at=wallet.free_trial_granted_at,
                    updated_at=stamp,
                    now=stamp,
                    free_expires_at=wallet.free_expires_at,
                )
                saved_w = self._persist_wallet(cur, next_w)
                return saved_w, inserted, True

    def is_apple_transaction_tombstoned(
        self,
        apple_transaction_id: str,
        *,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        account_id: str | None = None,
    ) -> bool:
        clean_tx = _validate_apple_tx_id(apple_transaction_id)
        clean_env = environment.strip() or 'Production'
        clean_bundle = bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID
        if account_id is None and self._conn is None:
            return False
        with self._connection(account_id or '') as conn:
            with conn.cursor() as cur:
                cur.execute(
                    'SELECT state FROM public.cj_apple_transaction_states '
                    'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s',
                    (clean_env, clean_bundle, clean_tx),
                )
                row = cur.fetchone()
        return row is not None and row[0] == 'revoked'

    def _upsert_apple_tx_revoked_sql(
        self,
        cur: Any,
        *,
        environment: str,
        bundle_id: str,
        apple_transaction_id: str,
        account_id: str | None,
        product_id: str | None,
        revoked_at: datetime,
        stamp: datetime,
    ) -> None:
        cur.execute(
            'INSERT INTO public.cj_apple_transaction_states ('
            'environment, bundle_id, apple_transaction_id, account_id, product_id, '
            "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
            ") VALUES (%s, %s, %s, %s, %s, 'voice_topup', 'revoked', %s, 'apple_revocation', %s, %s) "
            'ON CONFLICT (environment, bundle_id, apple_transaction_id) DO NOTHING '
            'RETURNING state, account_id',
            (environment, bundle_id, apple_transaction_id, account_id, product_id, revoked_at, stamp, stamp),
        )
        if cur.fetchone() is not None:
            return
        cur.execute(
            'SELECT state, account_id FROM public.cj_apple_transaction_states '
            'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s FOR UPDATE',
            (environment, bundle_id, apple_transaction_id),
        )
        existing_tx = cur.fetchone()
        if existing_tx is None:
            raise VoiceWalletConflictError('apple_transaction_id already claimed or revoked by another account')
        if account_id is not None and existing_tx[1] is not None and existing_tx[1] != account_id:
            raise VoiceWalletConflictError('apple_transaction_id belongs to another account')
        if existing_tx[0] != 'revoked':
            cur.execute(
                'UPDATE public.cj_apple_transaction_states '
                "SET state = 'revoked', "
                'revoked_at = COALESCE(revoked_at, %s), '
                "revocation_reason = COALESCE(revocation_reason, 'apple_revocation'), "
                'updated_at = %s '
                'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s',
                (revoked_at, stamp, environment, bundle_id, apple_transaction_id),
            )

    def _record_tombstone_reversal_with_cursor(
        self,
        cur: Any,
        *,
        wallet: VoiceWalletSnapshot,
        apple_transaction_id: str,
        environment: str,
        bundle_id: str,
        product_id: str | None,
        revoked_at: datetime,
        stamp: datetime,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        self._upsert_apple_tx_revoked_sql(
            cur,
            environment=environment,
            bundle_id=bundle_id,
            apple_transaction_id=apple_transaction_id,
            account_id=wallet.account_id,
            product_id=product_id,
            revoked_at=revoked_at,
            stamp=stamp,
        )
        idem = f'refund_reversal:{apple_transaction_id}'
        cur.execute(
            f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
            "WHERE (apple_transaction_id = %s AND source_type = 'refund_reversal') OR idempotency_key = %s LIMIT 1",
            (apple_transaction_id, idem),
        )
        existing_rev = cur.fetchone()
        if existing_rev is not None:
            return wallet, _row_to_ledger(existing_rev), False

        candidate = VoiceLedgerEntry(
            ledger_id=generate_safe_opaque_id('vl', 16),
            account_id=wallet.account_id,
            source_type='refund_reversal',
            idempotency_key=idem,
            apple_transaction_id=apple_transaction_id,
            call_session_id=None,
            entitlement_id=None,
            reversal_of_ledger_id=None,
            seconds_delta=0,
            free_seconds_delta=0,
            pass_seconds_delta=0,
            topup_seconds_delta=0,
            balance_after_seconds=wallet.total_seconds_remaining,
            expires_at=None,
            created_at=stamp,
        )
        inserted = self._insert_ledger_row(cur, candidate)
        if inserted is None:
            cur.execute(
                f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                'WHERE idempotency_key = %s LIMIT 1',
                (idem,),
            )
            row = cur.fetchone()
            if row is None:
                raise VoiceWalletConflictError('refund_reversal tombstone conflict outside visible scope')
            return wallet, _row_to_ledger(row), False
        return wallet, inserted, True

    def credit_apple_topup_from_verified_jws(
        self,
        *,
        account_id: str,
        verified_tx: VerifiedAppleTransaction,
        now: datetime | None = None,
        catalog: ProductCatalogRegistry | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        clean_acc = _validate_account_id(account_id)
        active_catalog = catalog if catalog is not None else self._catalog
        pack = resolve_voice_pack_sku(verified_tx.product_id, catalog=active_catalog)
        if pack is None:
            raise VoiceWalletComplianceError(f'unknown Voice Pack Apple productId: {verified_tx.product_id!r}')
        clean_tx = _validate_apple_tx_id(verified_tx.transaction_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        idem = f'apple_iap:{clean_tx}'

        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                wallet = self._lock_or_create_wallet(cur, clean_acc, stamp)

                if verified_tx.revocation_date is not None:
                    cur.execute(
                        f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                        "WHERE apple_transaction_id = %s AND source_type IN ('iap_topup', 'iap_topup_30m', 'iap_topup_120m') "
                        'LIMIT 1',
                        (clean_tx,),
                    )
                    orig_row = cur.fetchone()
                    if orig_row is None:
                        return self._record_tombstone_reversal_with_cursor(
                            cur,
                            wallet=wallet,
                            apple_transaction_id=clean_tx,
                            environment=verified_tx.environment,
                            bundle_id=verified_tx.bundle_id,
                            product_id=verified_tx.product_id,
                            revoked_at=verified_tx.revocation_date,
                            stamp=stamp,
                        )
                    self._upsert_apple_tx_revoked_sql(
                        cur,
                        environment=verified_tx.environment,
                        bundle_id=verified_tx.bundle_id,
                        apple_transaction_id=clean_tx,
                        account_id=clean_acc,
                        product_id=verified_tx.product_id,
                        revoked_at=verified_tx.revocation_date,
                        stamp=stamp,
                    )
                    return self._reverse_grant_with_cursor(
                        cur,
                        wallet=wallet,
                        orig=_row_to_ledger(orig_row),
                        idem_key=f'refund_reversal:{clean_tx}',
                        apple_transaction_id=clean_tx,
                        stamp=stamp,
                    )

                # P0-1 + RT-35: Atomically claim the authoritative PK BEFORE any ledger/lot writes!
                # Under FORCE RLS, an existing row owned/revoked by another account or an erased
                # tombstone is invisible to SELECT — ONLY `INSERT ... ON CONFLICT DO NOTHING RETURNING`
                # reliably detects cross-account & concurrent race conflicts!
                cur.execute(
                    'INSERT INTO public.cj_apple_transaction_states ('
                    'environment, bundle_id, apple_transaction_id, account_id, product_id, '
                    "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
                    ") VALUES (%s, %s, %s, %s, %s, 'voice_topup', 'granted', NULL, NULL, %s, %s) "
                    'ON CONFLICT (environment, bundle_id, apple_transaction_id) DO NOTHING '
                    'RETURNING state, account_id',
                    (
                        verified_tx.environment,
                        verified_tx.bundle_id,
                        clean_tx,
                        clean_acc,
                        verified_tx.product_id,
                        stamp,
                        stamp,
                    ),
                )
                claimed_row = cur.fetchone()
                if claimed_row is None:
                    cur.execute(
                        'SELECT state, account_id FROM public.cj_apple_transaction_states '
                        'WHERE environment = %s AND bundle_id = %s AND apple_transaction_id = %s FOR UPDATE',
                        (verified_tx.environment, verified_tx.bundle_id, clean_tx),
                    )
                    visible_row = cur.fetchone()
                    if visible_row is None:
                        # Hidden by RLS: owned/revoked by another account, erased, or concurrent race -> fail-closed!
                        raise VoiceWalletConflictError(
                            'apple_transaction_id already claimed or revoked by another account'
                        )
                    tx_state, tx_owner = visible_row[0], visible_row[1]
                    if tx_owner is not None and tx_owner != clean_acc:
                        raise VoiceWalletConflictError('apple_transaction_id belongs to another account')
                    if tx_state == 'revoked':
                        # Own revoked tombstone or unauthenticated webhook tombstone -> refuse credit cleanly!
                        return wallet, None, False
                    # Same account already granted -> verify idempotent replay against ledger (no double credit!)
                    cur.execute(
                        f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                        'WHERE idempotency_key = %s '
                        "OR (apple_transaction_id = %s AND source_type IN ('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m')) "
                        'LIMIT 1',
                        (idem, clean_tx),
                    )
                    existing_row = cur.fetchone()
                    if existing_row is None:
                        raise VoiceWalletConflictError('apple_transaction_id state conflict during concurrent sync')
                    existing = _row_to_ledger(existing_row)
                    if existing.account_id != clean_acc or existing.source_type != pack.source_type:
                        raise VoiceWalletConflictError('apple_transaction_id already claimed with conflicting SKU')
                    return wallet, existing, False

                # Claimed PK exclusively in this transaction -> insert ledger + never-expiring lot atomically!
                candidate = VoiceLedgerEntry(
                    ledger_id=generate_safe_opaque_id('vl', 16),
                    account_id=clean_acc,
                    source_type=pack.source_type,
                    idempotency_key=idem,
                    apple_transaction_id=clean_tx,
                    call_session_id=None,
                    entitlement_id=None,
                    reversal_of_ledger_id=None,
                    seconds_delta=pack.seconds,
                    free_seconds_delta=0,
                    pass_seconds_delta=0,
                    topup_seconds_delta=pack.seconds,
                    balance_after_seconds=wallet.total_seconds_remaining + pack.seconds,
                    expires_at=None,
                    created_at=stamp,
                )
                inserted = self._insert_ledger_row(cur, candidate)
                if inserted is None:
                    raise VoiceWalletConflictError('apple_transaction_id already claimed by another account')
                self._insert_lot_row(
                    cur,
                    account_id=clean_acc,
                    bucket='iap_topup',
                    source_type=pack.source_type,
                    source_ledger_id=inserted.ledger_id,
                    apple_transaction_id=clean_tx,
                    entitlement_id=None,
                    seconds=pack.seconds,
                    expires_at=None,
                    now=stamp,
                )
                next_w = self._recompute_wallet_from_lots(
                    cur,
                    account_id=clean_acc,
                    free_seconds_remaining=wallet.free_seconds_remaining,
                    free_trial_granted_at=wallet.free_trial_granted_at,
                    updated_at=stamp,
                    now=stamp,
                    free_expires_at=wallet.free_expires_at,
                )
                saved_w = self._persist_wallet(cur, next_w)
                return saved_w, inserted, True

    def _reverse_grant_with_cursor(
        self,
        cur: Any,
        *,
        wallet: VoiceWalletSnapshot,
        orig: VoiceLedgerEntry,
        idem_key: str,
        apple_transaction_id: str | None,
        stamp: datetime,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        cur.execute(
            f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
            'WHERE reversal_of_ledger_id = %s OR idempotency_key = %s LIMIT 1',
            (orig.ledger_id, idem_key),
        )
        existing_rev = cur.fetchone()
        if existing_rev is not None:
            return wallet, _row_to_ledger(existing_rev), False

        if orig.source_type not in CREDIT_GRANT_SOURCE_TYPES:
            raise VoiceWalletConflictError(f'source_type {orig.source_type!r} cannot be refunded')

        cur.execute(
            'SELECT lot_id, remaining_seconds, expires_at, revoked_at '
            'FROM public.cj_voice_lots '
            'WHERE source_ledger_id = %s FOR UPDATE',
            (orig.ledger_id,),
        )
        lot_row = cur.fetchone()
        if lot_row is not None:
            lot_id, lot_rem, lot_exp, lot_revoked = lot_row
            clawback = int(lot_rem) if (lot_revoked is None and (lot_exp is None or lot_exp > stamp)) else 0
            cur.execute(
                'UPDATE public.cj_voice_lots '
                'SET remaining_seconds = 0, revoked_at = COALESCE(revoked_at, %s), updated_at = %s '
                'WHERE lot_id = %s',
                (stamp, stamp, lot_id),
            )
        else:
            clawback = 0

        next_w = self._recompute_wallet_from_lots(
            cur,
            account_id=wallet.account_id,
            free_seconds_remaining=wallet.free_seconds_remaining,
            free_trial_granted_at=wallet.free_trial_granted_at,
            updated_at=stamp,
            now=stamp,
            free_expires_at=wallet.free_expires_at,
        )
        d_pass = -clawback if orig.source_type == 'trip_pass_grant' else 0
        d_topup = -clawback if orig.source_type in IAP_TOPUP_SOURCE_TYPES else 0

        candidate = VoiceLedgerEntry(
            ledger_id=generate_safe_opaque_id('vl', 16),
            account_id=wallet.account_id,
            source_type='refund_reversal',
            idempotency_key=idem_key,
            apple_transaction_id=apple_transaction_id or orig.apple_transaction_id,
            call_session_id=None,
            entitlement_id=orig.entitlement_id,
            reversal_of_ledger_id=orig.ledger_id,
            seconds_delta=-clawback,
            free_seconds_delta=0,
            pass_seconds_delta=d_pass,
            topup_seconds_delta=d_topup,
            balance_after_seconds=next_w.total_seconds_remaining,
            expires_at=None,
            created_at=stamp,
        )
        inserted = self._insert_ledger_row(cur, candidate)
        if inserted is None:
            cur.execute(
                f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                'WHERE reversal_of_ledger_id = %s OR idempotency_key = %s LIMIT 1',
                (orig.ledger_id, idem_key),
            )
            existing_after = cur.fetchone()
            if existing_after is None:
                raise VoiceWalletConflictError('refund_reversal conflict outside visible scope')
            return wallet, _row_to_ledger(existing_after), False
        saved_w = self._persist_wallet(cur, next_w)
        return saved_w, inserted, True

    def process_apple_refund_reversal(
        self,
        *,
        account_id: str,
        apple_transaction_id: str,
        environment: str = 'Production',
        bundle_id: str = DEFAULT_APPLE_BUNDLE_ID,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry, bool]:
        clean_acc = _validate_account_id(account_id)
        clean_tx = _validate_apple_tx_id(apple_transaction_id)
        clean_env = environment.strip() or 'Production'
        clean_bundle = bundle_id.strip() or DEFAULT_APPLE_BUNDLE_ID
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        idem = f'refund_reversal:{clean_tx}'

        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                wallet = self._lock_or_create_wallet(cur, clean_acc, stamp)
                cur.execute(
                    f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                    "WHERE apple_transaction_id = %s AND source_type = 'refund_reversal' LIMIT 1",
                    (clean_tx,),
                )
                existing_rev = cur.fetchone()
                if existing_rev is not None:
                    self._upsert_apple_tx_revoked_sql(
                        cur,
                        environment=clean_env,
                        bundle_id=clean_bundle,
                        apple_transaction_id=clean_tx,
                        account_id=clean_acc,
                        product_id=None,
                        revoked_at=stamp,
                        stamp=stamp,
                    )
                    return wallet, _row_to_ledger(existing_rev), False

                cur.execute(
                    f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                    "WHERE apple_transaction_id = %s AND source_type IN ('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m') "
                    'LIMIT 1',
                    (clean_tx,),
                )
                orig_row = cur.fetchone()
                if orig_row is None:
                    return self._record_tombstone_reversal_with_cursor(
                        cur,
                        wallet=wallet,
                        apple_transaction_id=clean_tx,
                        environment=clean_env,
                        bundle_id=clean_bundle,
                        product_id=None,
                        revoked_at=stamp,
                        stamp=stamp,
                    )
                self._upsert_apple_tx_revoked_sql(
                    cur,
                    environment=clean_env,
                    bundle_id=clean_bundle,
                    apple_transaction_id=clean_tx,
                    account_id=clean_acc,
                    product_id=None,
                    revoked_at=stamp,
                    stamp=stamp,
                )
                return self._reverse_grant_with_cursor(
                    cur,
                    wallet=wallet,
                    orig=_row_to_ledger(orig_row),
                    idem_key=idem,
                    apple_transaction_id=clean_tx,
                    stamp=stamp,
                )

    def revoke_trip_pass_minutes(
        self,
        *,
        account_id: str,
        entitlement_id: str,
        apple_transaction_id: str | None = None,
        now: datetime | None = None,
    ) -> tuple[VoiceWalletSnapshot, VoiceLedgerEntry | None, bool]:
        clean_acc = _validate_account_id(account_id)
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                wallet = self._lock_or_create_wallet(cur, clean_acc, stamp)
                cur.execute(
                    f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                    "WHERE entitlement_id = %s AND source_type = 'trip_pass_grant' LIMIT 1",
                    (entitlement_id,),
                )
                orig_row = cur.fetchone()
                if orig_row is None:
                    return wallet, None, False
                orig = _row_to_ledger(orig_row)
                return self._reverse_grant_with_cursor(
                    cur,
                    wallet=wallet,
                    orig=orig,
                    idem_key=f'refund_reversal:ent:{entitlement_id}',
                    apple_transaction_id=apple_transaction_id or orig.apple_transaction_id,
                    stamp=stamp,
                )

    def list_ledger(
        self,
        account_id: str,
        *,
        limit: int = 50,
    ) -> tuple[VoiceLedgerEntry, ...]:
        clean_acc = _validate_account_id(account_id)
        cap = max(1, min(int(limit), 200))
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_LEDGER_SELECT_COLS} FROM public.cj_voice_ledger '
                    'WHERE account_id = %s AND erased_at IS NULL '
                    'ORDER BY created_at DESC, ledger_id DESC LIMIT %s',
                    (clean_acc, cap),
                )
                rows = cur.fetchall()
        return tuple(_row_to_ledger(r) for r in rows)

    def list_sessions(
        self,
        account_id: str,
        *,
        limit: int = 50,
    ) -> tuple[VoiceSessionRecord, ...]:
        clean_acc = _validate_account_id(account_id)
        cap = max(1, min(int(limit), 200))
        with self._connection(clean_acc) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_SESSION_SELECT_COLS} FROM public.cj_voice_sessions '
                    'WHERE account_id = %s ORDER BY started_at DESC, session_id DESC LIMIT %s',
                    (clean_acc, cap),
                )
                rows = cur.fetchall()
        return tuple(_row_to_session(r) for r in rows)


# ---------------------------------------------------------------------------
# FastAPI HTTP Mounting (Fail-Closed behind CJ_VOICE_WALLET_ENABLED)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VoiceWalletCaller:
    account_id: str
    is_admin: bool = False


@dataclass
class VoiceWalletHttpServices:
    wallet: VoiceWalletPort
    apple_jws_verifier: AppleTransactionJwsVerifier | None = None
    auth_verifier: Callable[[Request], VoiceWalletCaller | None] | None = None
    env_provider: Callable[[], Mapping[str, str]] = lambda: os.environ
    clock: Callable[[], datetime] = _utc_now
    catalog: ProductCatalogRegistry | None = None


class VoicePackAppleIapSyncRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    signed_transaction_info: str = Field(min_length=32, max_length=16384)


class VoiceAppleRefundRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    signed_transaction_info: str | None = Field(default=None, min_length=32, max_length=16384)
    apple_transaction_id: str | None = Field(default=None, min_length=1, max_length=128)
    account_id: str | None = Field(default=None, min_length=1, max_length=256)


def _require_wallet_caller(
    services: VoiceWalletHttpServices,
    request: Request,
) -> VoiceWalletCaller:
    if services.auth_verifier is None:
        raise HTTPException(status_code=401, detail='authentication_required')
    caller = services.auth_verifier(request)
    if caller is None or not caller.account_id:
        raise HTTPException(status_code=401, detail='authentication_required')
    return caller


def _require_wallet_enabled_and_persistent(services: VoiceWalletHttpServices) -> Mapping[str, str]:
    env = services.env_provider()
    if not is_voice_wallet_enabled(env):
        raise HTTPException(status_code=503, detail='voice_wallet_disabled')
    if is_multi_worker_runtime(env) and not getattr(services.wallet, 'is_persistent', False):
        raise HTTPException(status_code=503, detail='persistent_store_required_for_multi_worker')
    return env


def register_voice_wallet_routes(
    app: FastAPI,
    services: VoiceWalletHttpServices,
) -> None:
    """Mount Call Lio Voice Minutes Wallet HTTP routes (fail-closed behind CJ_VOICE_WALLET_ENABLED)."""

    @app.get('/v1/voice/wallet/catalog')
    def get_voice_wallet_catalog() -> dict[str, Any]:
        env = services.env_provider()
        return build_voice_wallet_catalog(catalog=services.catalog, env=env)

    @app.get('/v1/voice/wallet/balance')
    def get_voice_wallet_balance(request: Request) -> dict[str, Any]:
        _require_wallet_enabled_and_persistent(services)
        caller = _require_wallet_caller(services, request)
        now = services.clock()
        snap = services.wallet.get_wallet(caller.account_id, now=now)
        return {'wallet': snap.to_public_dict(now=now)}

    @app.post('/v1/voice/wallet/trial/claim')
    def claim_voice_free_trial(request: Request) -> dict[str, Any]:
        _require_wallet_enabled_and_persistent(services)
        caller = _require_wallet_caller(services, request)
        now = services.clock()
        snap, entry, created = services.wallet.ensure_free_trial(caller.account_id, now=now)
        return {
            'created': created,
            'wallet': snap.to_public_dict(now=now),
            'ledger_entry': entry.to_public_dict() if entry else None,
        }

    @app.post('/v1/voice/wallet/apple-iap/sync')
    def sync_voice_pack_apple_iap(
        request: Request,
        body: VoicePackAppleIapSyncRequest,
    ) -> dict[str, Any]:
        # P2-2: Authenticate caller (401) BEFORE feature-switch gate (503) to align with trip-pass/apple-iap/sync
        caller = _require_wallet_caller(services, request)
        env = _require_wallet_enabled_and_persistent(services)
        active_catalog = services.catalog if services.catalog is not None else ProductCatalogRegistry.from_env(env)
        verifier = services.apple_jws_verifier or X5cAppleStoreKitJwsVerifier.from_env(
            env,
            allowed_product_ids=active_catalog.voice_topup_product_ids,
            catalog=active_catalog,
        )
        if verifier is None:
            raise HTTPException(status_code=503, detail='apple_iap_verifier_not_configured')
        now = services.clock()
        try:
            verified_tx = verifier.verify_signed_transaction(body.signed_transaction_info, now=now)
            snap, entry, created = services.wallet.credit_apple_topup_from_verified_jws(
                account_id=caller.account_id,
                verified_tx=verified_tx,
                catalog=active_catalog,
                now=now,
            )
            tombstoned = services.wallet.is_apple_transaction_tombstoned(
                verified_tx.transaction_id,
                environment=verified_tx.environment,
                bundle_id=verified_tx.bundle_id,
                account_id=caller.account_id,
            )
        except AppleIapVerifierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='apple_iap_verifier_not_configured') from exc
        except AppleIapVerificationError as exc:
            raise HTTPException(status_code=400, detail='invalid_apple_jws_transaction') from exc
        except VoiceWalletConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (VoiceWalletComplianceError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        is_revoked = (verified_tx.revocation_date is not None) or tombstoned
        return {
            'acknowledged': True,
            'delivered': not is_revoked,
            'status': 'revoked' if is_revoked else ('credited' if created else 'already_credited'),
            'created': created,
            'revoked': is_revoked,
            'tombstoned': tombstoned,
            'transaction_id': verified_tx.transaction_id,
            'product_id': verified_tx.product_id,
            'wallet': snap.to_public_dict(now=now),
            'ledger_entry': entry.to_public_dict() if entry else None,
        }

    @app.post('/v1/voice/wallet/apple-iap/refund')
    def refund_voice_pack_apple_iap(
        request: Request,
        body: VoiceAppleRefundRequest,
    ) -> dict[str, Any]:
        env = _require_wallet_enabled_and_persistent(services)
        caller = _require_wallet_caller(services, request)
        now = services.clock()
        active_catalog = services.catalog if services.catalog is not None else ProductCatalogRegistry.from_env(env)

        target_account = caller.account_id
        if body.account_id is not None:
            if caller.is_admin:
                target_account = body.account_id
            elif body.account_id != caller.account_id:
                raise HTTPException(status_code=403, detail='cross_account_refund_forbidden')
        tx_id: str | None = None
        tx_env = 'Production'
        tx_bundle = DEFAULT_APPLE_BUNDLE_ID
        if body.signed_transaction_info is not None:
            verifier = services.apple_jws_verifier or X5cAppleStoreKitJwsVerifier.from_env(
                env,
                allowed_product_ids=active_catalog.voice_topup_product_ids,
                catalog=active_catalog,
            )
            if verifier is None:
                raise HTTPException(status_code=503, detail='apple_iap_verifier_not_configured')
            try:
                verified_tx = verifier.verify_signed_transaction(body.signed_transaction_info, now=now)
            except AppleIapVerifierNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail='apple_iap_verifier_not_configured') from exc
            except AppleIapVerificationError as exc:
                raise HTTPException(status_code=400, detail='invalid_apple_jws_transaction') from exc
            if verified_tx.product_id not in active_catalog.voice_topup_product_ids:
                raise HTTPException(status_code=400, detail='invalid_voice_pack_product_id')
            if verified_tx.revocation_date is None:
                raise HTTPException(status_code=400, detail='apple_jws_missing_revocation_date')
            tx_id = verified_tx.transaction_id
            tx_env = verified_tx.environment
            tx_bundle = verified_tx.bundle_id
        elif caller.is_admin and body.apple_transaction_id:
            tx_id = body.apple_transaction_id
        else:
            raise HTTPException(status_code=403, detail='signed_revocation_jws_or_admin_required')

        try:
            snap, entry, created = services.wallet.process_apple_refund_reversal(
                account_id=target_account,
                apple_transaction_id=tx_id,
                environment=tx_env,
                bundle_id=tx_bundle,
                now=now,
            )
        except VoiceWalletConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (ValueError, SensitiveDataError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            'acknowledged': True,
            'revoked': True,
            'tombstoned': True,
            'created': created,
            'wallet': snap.to_public_dict(now=now),
            'ledger_entry': entry.to_public_dict(),
        }

    @app.get('/v1/voice/wallet/ledger')
    def get_voice_wallet_ledger(request: Request, limit: int = 50) -> dict[str, Any]:
        _require_wallet_enabled_and_persistent(services)
        caller = _require_wallet_caller(services, request)
        entries = services.wallet.list_ledger(caller.account_id, limit=limit)
        return {'entries': [e.to_public_dict() for e in entries]}

    @app.get('/v1/voice/wallet/sessions')
    def get_voice_wallet_sessions(request: Request, limit: int = 50) -> dict[str, Any]:
        _require_wallet_enabled_and_persistent(services)
        caller = _require_wallet_caller(services, request)
        sessions = services.wallet.list_sessions(caller.account_id, limit=limit)
        return {'sessions': [s.to_public_dict() for s in sessions]}


def create_voice_wallet_app(services: VoiceWalletHttpServices) -> FastAPI:
    app = FastAPI(title='G2C Call Lio Voice Wallet API')
    register_voice_wallet_routes(app, services)
    return app
