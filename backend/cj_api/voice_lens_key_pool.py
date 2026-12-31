"""Multi-key health state machine & instant arrears-skip pool for Voice Lens 2.0.

Build 114-C (#2969) ProviderKeyPool invariants:
  - Strict ADR-0020 allowlist validation on every key slot (no non-allowlisted providers/models).
  - Strict regional physical isolation: ``overseas`` (``ap-southeast-1`` / ``gemini_live``) and
    ``cn_mainland`` (``cn-beijing``) pools NEVER cross-fallback.
  - Fail-fast arrears skipping (< 50 ms): HTTP 402, DashScope ``Arrearage`` /
    ``AllocationQuota.FreeTierOnly`` / ``QuotaExceeded`` / ``AccountSuspended`` /
    ``AccessDenied.Unpurchased`` / ``InsufficientBalance``, or Gemini ``BILLING_NOT_ENABLED`` /
    ``PERMISSION_DENIED`` immediately quarantines that key for 30 minutes (1,800s) and selects
    the next ``HEALTHY`` key in the same call path.
  - Zero raw API key logging: logs, exceptions, and diagnostics expose ONLY ``alias`` and an
    8-hex truncated SHA-256 fingerprint.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import logging
import threading
import time
from typing import Callable, Literal, Mapping, Sequence

from cj_strict_json import reject_duplicates

from .voice_lens_config import (
    GEMINI_LIVE_INTERACTIONS_CREATE_URL,
    GEMINI_LIVE_INTERACTIONS_WS_URL,
    GEMINI_LIVE_WS_URL,
    PROVIDER_DASHSCOPE_CN,
    PROVIDER_DASHSCOPE_SG,
    PROVIDER_GEMINI_LIVE,
    PROVIDER_IOS_ON_DEVICE,
    QWEN_AUDIO_4_LIVE_MODEL,
    VoiceLensComplianceError,
    assert_provider_allowed,
    build_qwen_live_ws_url,
    build_qwen_realtime_ws_url,
    build_qwen_webrtc_token_url,
)

PoolRegion = Literal['overseas', 'cn_mainland']
POOL_REGIONS: frozenset[str] = frozenset(('overseas', 'cn_mainland'))

DEFAULT_ARREARS_QUARANTINE_SECONDS = 1_800.0
DEFAULT_RATE_LIMIT_BACKOFF_SECONDS: tuple[float, ...] = (30.0, 60.0, 120.0)
DEFAULT_CONSECUTIVE_5XX_TO_OPEN = 3
DEFAULT_OPEN_5XX_SECONDS = 45.0
DEFAULT_SLOW_HANDSHAKE_MS = 1_500.0

ARREARS_ERROR_MARKERS: tuple[str, ...] = (
    'arrearage',
    'allocationquota.freetieronly',
    'freetieronly',
    'quotaexceeded',
    'accountsuspended',
    'accessdenied.unpurchased',
    'insufficientbalance',
    'billing_not_enabled',
    'billing not enabled',
    'permission_denied',
)
AUTH_ERROR_MARKERS: tuple[str, ...] = (
    'invalidapikey',
    'api_key_invalid',
    'invalid_api_key',
    'unauthenticated',
)
RATE_LIMIT_MARKERS: tuple[str, ...] = (
    'throttling',
    'resource_exhausted',
    'rate_limit_exceeded',
    'too_many_requests',
)

_AUDIT = logging.getLogger('cj_usage.audit')


class KeyHealthState(str, Enum):
    HEALTHY = 'HEALTHY'
    COOLDOWN_429 = 'COOLDOWN_429'
    COOLDOWN_5XX = 'COOLDOWN_5XX'
    QUARANTINED_ARREARS = 'QUARANTINED_ARREARS'
    DEAD_AUTH = 'DEAD_AUTH'
    HALF_OPEN = 'HALF_OPEN'


class KeyPoolExhaustedError(RuntimeError):
    """Raised when every key slot in a pool is quarantined, dead, cooling down, or at concurrency cap."""


class CrossRegionFallbackError(VoiceLensComplianceError):
    """Raised if caller attempts to mix overseas and cn_mainland compliance pools."""


def key_fingerprint(raw_key: str) -> str:
    """Return an irreversible 8-character SHA-256 fingerprint for safe logging."""
    return hashlib.sha256(raw_key.encode('utf-8')).hexdigest()[:8]


@dataclass(frozen=True)
class KeySlotConfig:
    alias: str
    provider: str
    api_key: str
    pool_region: PoolRegion
    priority: int = 1
    max_concurrent: int = 20
    region: str = 'ap-southeast-1'
    workspace: str | None = None

    def __post_init__(self) -> None:
        if type(self.alias) is not str or not self.alias.strip() or len(self.alias.strip()) > 64:
            raise ValueError('key alias must be a non-empty string <= 64 chars')
        if type(self.api_key) is not str or not self.api_key.strip():
            raise ValueError('api_key must be non-empty')
        if self.pool_region not in POOL_REGIONS:
            raise CrossRegionFallbackError('unsupported pool_region')
        assert_provider_allowed(self.provider)
        if self.provider == PROVIDER_IOS_ON_DEVICE:
            raise VoiceLensComplianceError('ios_on_device_cannot_hold_cloud_key')
        if self.pool_region == 'cn_mainland':
            if self.provider != PROVIDER_DASHSCOPE_CN or self.region != 'cn-beijing':
                raise CrossRegionFallbackError('cn_mainland pool accepts only dashscope_cn in cn-beijing')
        else:
            if self.provider == PROVIDER_DASHSCOPE_CN or self.region == 'cn-beijing':
                raise CrossRegionFallbackError('overseas pool cannot include cn-beijing dashscope_cn keys')
            if self.provider == PROVIDER_DASHSCOPE_SG and self.region != 'ap-southeast-1':
                raise VoiceLensComplianceError('dashscope_sg key slot must use region ap-southeast-1')
        if type(self.priority) is not int or self.priority < 1:
            raise ValueError('priority must be an int >= 1')
        if type(self.max_concurrent) is not int or self.max_concurrent < 1:
            raise ValueError('max_concurrent must be an int >= 1')

    @property
    def fingerprint(self) -> str:
        return key_fingerprint(self.api_key)

    def endpoint_url(self, *, model: str) -> str:
        assert_provider_allowed(self.provider, model=model)
        if self.provider == PROVIDER_GEMINI_LIVE:
            return GEMINI_LIVE_WS_URL
        if model == QWEN_AUDIO_4_LIVE_MODEL:
            return build_qwen_live_ws_url(region=self.region, workspace=self.workspace, model=model)
        return build_qwen_realtime_ws_url(region=self.region, workspace=self.workspace, model=model)

    def live_endpoint_url(self, *, model: str = QWEN_AUDIO_4_LIVE_MODEL) -> str:
        assert_provider_allowed(self.provider, model=model)
        if self.provider == PROVIDER_GEMINI_LIVE:
            return GEMINI_LIVE_INTERACTIONS_WS_URL
        return build_qwen_live_ws_url(region=self.region, workspace=self.workspace, model=model)

    def webrtc_token_url(self) -> str:
        if self.provider == PROVIDER_GEMINI_LIVE:
            assert_provider_allowed(self.provider, host='generativelanguage.googleapis.com')
            return GEMINI_LIVE_INTERACTIONS_CREATE_URL
        return build_qwen_webrtc_token_url(region=self.region, workspace=self.workspace)

    def __repr__(self) -> str:
        return (
            f'KeySlotConfig(alias={self.alias!r}, provider={self.provider!r}, '
            f'pool_region={self.pool_region!r}, fp={self.fingerprint!r}, priority={self.priority})'
        )


@dataclass(frozen=True)
class KeyFailureVerdict:
    target_state: KeyHealthState
    reason: str
    skip_immediately: bool
    is_ops_alert: bool


def classify_provider_failure(
    *,
    http_status: int | None = None,
    ws_close_code: int | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    handshake_ms: float | None = None,
) -> KeyFailureVerdict:
    """Classify an upstream provider failure deterministically for instant key skipping."""
    combined = f'{error_code or ""} {error_message or ""}'.strip().lower()

    if http_status == 401 or any(marker in combined for marker in AUTH_ERROR_MARKERS):
        return KeyFailureVerdict(
            target_state=KeyHealthState.DEAD_AUTH,
            reason='auth_invalid_key',
            skip_immediately=True,
            is_ops_alert=True,
        )

    if http_status == 402 or any(marker in combined for marker in ARREARS_ERROR_MARKERS):
        return KeyFailureVerdict(
            target_state=KeyHealthState.QUARANTINED_ARREARS,
            reason='arrears_or_billing_blocked',
            skip_immediately=True,
            is_ops_alert=True,
        )

    if ws_close_code == 1008:
        if any(tok in combined for tok in ('billing', 'quota', 'arrear', 'payment', 'balance')):
            return KeyFailureVerdict(
                target_state=KeyHealthState.QUARANTINED_ARREARS,
                reason='ws_1008_billing_or_quota',
                skip_immediately=True,
                is_ops_alert=True,
            )
        return KeyFailureVerdict(
            target_state=KeyHealthState.COOLDOWN_429,
            reason='ws_1008_policy_cooldown',
            skip_immediately=True,
            is_ops_alert=False,
        )

    if http_status == 429 or any(marker in combined for marker in RATE_LIMIT_MARKERS):
        return KeyFailureVerdict(
            target_state=KeyHealthState.COOLDOWN_429,
            reason='rate_limited_429',
            skip_immediately=True,
            is_ops_alert=False,
        )

    if (
        (http_status is not None and 500 <= http_status <= 599)
        or ws_close_code == 1011
        or (handshake_ms is not None and handshake_ms > DEFAULT_SLOW_HANDSHAKE_MS)
    ):
        return KeyFailureVerdict(
            target_state=KeyHealthState.COOLDOWN_5XX,
            reason='upstream_5xx_or_slow_handshake',
            skip_immediately=True,
            is_ops_alert=False,
        )

    return KeyFailureVerdict(
        target_state=KeyHealthState.COOLDOWN_5XX,
        reason='transient_transport_failure',
        skip_immediately=True,
        is_ops_alert=False,
    )


@dataclass
class _KeySlotRuntime:
    config: KeySlotConfig
    state: KeyHealthState = KeyHealthState.HEALTHY
    cooldown_until: float = 0.0
    rate_limit_strikes: int = 0
    consecutive_5xx: int = 0
    active_streams: int = 0
    probe_in_flight: bool = False
    last_failure_reason: str | None = None
    skip_count: int = 0


@dataclass(frozen=True)
class KeyLease:
    alias: str
    provider: str
    pool_region: PoolRegion
    fingerprint: str
    api_key: str
    region: str
    workspace: str | None
    is_half_open_probe: bool
    acquire_ms: float

    def endpoint_url(self, *, model: str) -> str:
        assert_provider_allowed(self.provider, model=model)
        if self.provider == PROVIDER_GEMINI_LIVE:
            return GEMINI_LIVE_WS_URL
        if model == QWEN_AUDIO_4_LIVE_MODEL:
            return build_qwen_live_ws_url(region=self.region, workspace=self.workspace, model=model)
        return build_qwen_realtime_ws_url(region=self.region, workspace=self.workspace, model=model)

    def live_endpoint_url(self, *, model: str = QWEN_AUDIO_4_LIVE_MODEL) -> str:
        assert_provider_allowed(self.provider, model=model)
        if self.provider == PROVIDER_GEMINI_LIVE:
            return GEMINI_LIVE_INTERACTIONS_WS_URL
        return build_qwen_live_ws_url(region=self.region, workspace=self.workspace, model=model)

    def webrtc_token_url(self) -> str:
        if self.provider == PROVIDER_GEMINI_LIVE:
            assert_provider_allowed(self.provider, host='generativelanguage.googleapis.com')
            return GEMINI_LIVE_INTERACTIONS_CREATE_URL
        return build_qwen_webrtc_token_url(region=self.region, workspace=self.workspace)

    def __repr__(self) -> str:
        return (
            f'KeyLease(alias={self.alias!r}, provider={self.provider!r}, '
            f'fp={self.fingerprint!r}, probe={self.is_half_open_probe})'
        )


class ProviderKeyPool:
    """Thread-safe multi-key health state machine with instant arrears skip and ops-alert hooks."""

    def __init__(
        self,
        *,
        provider: str,
        pool_region: PoolRegion,
        slots: Sequence[KeySlotConfig],
        clock: Callable[[], float] = time.monotonic,
        arrears_quarantine_seconds: float = DEFAULT_ARREARS_QUARANTINE_SECONDS,
        rate_limit_backoff_seconds: tuple[float, ...] = DEFAULT_RATE_LIMIT_BACKOFF_SECONDS,
        consecutive_5xx_to_open: int = DEFAULT_CONSECUTIVE_5XX_TO_OPEN,
        open_5xx_seconds: float = DEFAULT_OPEN_5XX_SECONDS,
        on_ops_alert: Callable[[dict[str, object]], None] | None = None,
    ) -> None:
        assert_provider_allowed(provider)
        if pool_region not in POOL_REGIONS:
            raise CrossRegionFallbackError('invalid pool_region')
        self.provider = provider
        self.pool_region: PoolRegion = pool_region
        self._clock = clock
        self._arrears_quarantine_seconds = float(arrears_quarantine_seconds)
        self._rate_limit_backoff = tuple(float(s) for s in rate_limit_backoff_seconds)
        self._consecutive_5xx_to_open = max(1, int(consecutive_5xx_to_open))
        self._open_5xx_seconds = float(open_5xx_seconds)
        self._on_ops_alert = on_ops_alert
        self._lock = threading.Lock()
        self._slots: dict[str, _KeySlotRuntime] = {}
        self._order: list[str] = []
        self._load_slots_locked(slots)

    def _load_slots_locked(self, slots: Sequence[KeySlotConfig]) -> None:
        seen: set[str] = set()
        ordered = sorted(slots, key=lambda item: (item.priority, item.alias))
        new_slots: dict[str, _KeySlotRuntime] = {}
        new_order: list[str] = []
        for cfg in ordered:
            if cfg.provider != self.provider:
                raise VoiceLensComplianceError('slot provider mismatch with pool')
            if cfg.pool_region != self.pool_region:
                raise CrossRegionFallbackError('slot pool_region mismatch with pool')
            if cfg.alias in seen:
                raise ValueError(f'duplicate key alias: {cfg.alias}')
            seen.add(cfg.alias)
            new_slots[cfg.alias] = _KeySlotRuntime(config=cfg)
            new_order.append(cfg.alias)
        self._slots = new_slots
        self._order = new_order

    @classmethod
    def from_json(
        cls,
        raw_json: str,
        *,
        provider: str,
        pool_region: PoolRegion,
        clock: Callable[[], float] = time.monotonic,
        on_ops_alert: Callable[[dict[str, object]], None] | None = None,
    ) -> 'ProviderKeyPool':
        """Parse a strict JSON array of key slots (rejects duplicates & non-allowlisted providers)."""
        parsed = json.loads(raw_json, object_pairs_hook=reject_duplicates(ValueError, 'duplicate key'))
        if type(parsed) is not list:
            raise ValueError('key pool JSON must be a list')
        slots: list[KeySlotConfig] = []
        for idx, item in enumerate(parsed):
            if type(item) is not dict:
                raise ValueError(f'key slot {idx} must be an object')
            item_provider = item.get('provider', provider)
            if item_provider != provider:
                raise VoiceLensComplianceError('key slot provider must match pool provider')
            default_region = 'cn-beijing' if pool_region == 'cn_mainland' else 'ap-southeast-1'
            slots.append(
                KeySlotConfig(
                    alias=str(item['alias']),
                    provider=provider,
                    api_key=str(item['key']),
                    pool_region=pool_region,
                    priority=int(item.get('priority', idx + 1)),
                    max_concurrent=int(item.get('max_concurrent', 20)),
                    region=str(item.get('region', default_region)),
                    workspace=(str(item['workspace']) if item.get('workspace') else None),
                )
            )
        return cls(
            provider=provider,
            pool_region=pool_region,
            slots=slots,
            clock=clock,
            on_ops_alert=on_ops_alert,
        )

    def _refresh_state_locked(self, rt: _KeySlotRuntime, now: float) -> None:
        if rt.state in (
            KeyHealthState.COOLDOWN_429,
            KeyHealthState.COOLDOWN_5XX,
            KeyHealthState.QUARANTINED_ARREARS,
        ) and now >= rt.cooldown_until:
            rt.state = KeyHealthState.HALF_OPEN
            rt.probe_in_flight = False

    def acquire(self, *, exclude_aliases: frozenset[str] = frozenset()) -> KeyLease:
        """Acquire the highest-priority healthy (or eligible half-open probe) key slot."""
        t0 = time.perf_counter()
        with self._lock:
            now = float(self._clock())
            # Pass 1: prefer HEALTHY keys in priority order
            for alias in self._order:
                if alias in exclude_aliases:
                    continue
                rt = self._slots[alias]
                self._refresh_state_locked(rt, now)
                if rt.state is KeyHealthState.HEALTHY and rt.active_streams < rt.config.max_concurrent:
                    rt.active_streams += 1
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    return KeyLease(
                        alias=rt.config.alias,
                        provider=rt.config.provider,
                        pool_region=rt.config.pool_region,
                        fingerprint=rt.config.fingerprint,
                        api_key=rt.config.api_key,
                        region=rt.config.region,
                        workspace=rt.config.workspace,
                        is_half_open_probe=False,
                        acquire_ms=elapsed_ms,
                    )
            # Pass 2: allow single mutex-gated probe on HALF_OPEN key
            for alias in self._order:
                if alias in exclude_aliases:
                    continue
                rt = self._slots[alias]
                self._refresh_state_locked(rt, now)
                if (
                    rt.state is KeyHealthState.HALF_OPEN
                    and not rt.probe_in_flight
                    and rt.active_streams < rt.config.max_concurrent
                ):
                    rt.probe_in_flight = True
                    rt.active_streams += 1
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    return KeyLease(
                        alias=rt.config.alias,
                        provider=rt.config.provider,
                        pool_region=rt.config.pool_region,
                        fingerprint=rt.config.fingerprint,
                        api_key=rt.config.api_key,
                        region=rt.config.region,
                        workspace=rt.config.workspace,
                        is_half_open_probe=True,
                        acquire_ms=elapsed_ms,
                    )
        raise KeyPoolExhaustedError(f'no_healthy_key_in_pool:{self.provider}:{self.pool_region}')

    def release(self, alias: str) -> None:
        with self._lock:
            rt = self._slots.get(alias)
            if rt is None:
                return
            if rt.active_streams > 0:
                rt.active_streams -= 1
            if rt.state is KeyHealthState.HALF_OPEN:
                rt.probe_in_flight = False

    def report_success(self, alias: str) -> None:
        with self._lock:
            rt = self._slots.get(alias)
            if rt is None:
                return
            rt.state = KeyHealthState.HEALTHY
            rt.cooldown_until = 0.0
            rt.rate_limit_strikes = 0
            rt.consecutive_5xx = 0
            rt.probe_in_flight = False
            rt.last_failure_reason = None

    def report_failure(
        self,
        alias: str,
        *,
        http_status: int | None = None,
        ws_close_code: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        handshake_ms: float | None = None,
    ) -> KeyFailureVerdict:
        """Transition a failed key slot immediately so callers can skip to the next key in <50ms."""
        verdict = classify_provider_failure(
            http_status=http_status,
            ws_close_code=ws_close_code,
            error_code=error_code,
            error_message=error_message,
            handshake_ms=handshake_ms,
        )
        alert_payload: dict[str, object] | None = None
        with self._lock:
            rt = self._slots.get(alias)
            if rt is None:
                return verdict
            now = float(self._clock())
            rt.probe_in_flight = False
            rt.last_failure_reason = verdict.reason
            rt.skip_count += 1

            if verdict.target_state is KeyHealthState.DEAD_AUTH:
                rt.state = KeyHealthState.DEAD_AUTH
                rt.cooldown_until = float('inf')
            elif verdict.target_state is KeyHealthState.QUARANTINED_ARREARS:
                rt.state = KeyHealthState.QUARANTINED_ARREARS
                rt.cooldown_until = now + self._arrears_quarantine_seconds
            elif verdict.target_state is KeyHealthState.COOLDOWN_429:
                rt.state = KeyHealthState.COOLDOWN_429
                idx = min(rt.rate_limit_strikes, len(self._rate_limit_backoff) - 1)
                rt.rate_limit_strikes += 1
                rt.cooldown_until = now + self._rate_limit_backoff[idx]
            else:
                was_half_open = rt.state is KeyHealthState.HALF_OPEN
                rt.consecutive_5xx += 1
                if was_half_open or rt.consecutive_5xx >= self._consecutive_5xx_to_open:
                    rt.state = KeyHealthState.COOLDOWN_5XX
                    rt.cooldown_until = now + self._open_5xx_seconds
                    rt.consecutive_5xx = 0

            _AUDIT.warning(
                'VOICE_LENS_KEY_STATE_CHANGE provider=%s region=%s alias=%s fp=%s state=%s reason=%s',
                self.provider,
                self.pool_region,
                rt.config.alias,
                rt.config.fingerprint,
                rt.state.value,
                verdict.reason,
            )
            if verdict.is_ops_alert:
                alert_payload = {
                    'event': 'provider_key_quarantined',
                    'provider': self.provider,
                    'pool_region': self.pool_region,
                    'key_alias': rt.config.alias,
                    'key_fingerprint': rt.config.fingerprint,
                    'state': rt.state.value,
                    'reason': verdict.reason,
                }
        if alert_payload is not None and self._on_ops_alert is not None:
            self._on_ops_alert(alert_payload)
        return verdict

    def hot_reload(self, slots: Sequence[KeySlotConfig]) -> None:
        """Atomically reload key slots, clearing DEAD_AUTH / QUARANTINED_ARREARS after admin rotation."""
        with self._lock:
            self._load_slots_locked(slots)

    def has_available_slot(self) -> bool:
        with self._lock:
            now = float(self._clock())
            for alias in self._order:
                rt = self._slots[alias]
                self._refresh_state_locked(rt, now)
                if rt.state is KeyHealthState.HEALTHY and rt.active_streams < rt.config.max_concurrent:
                    return True
                if (
                    rt.state is KeyHealthState.HALF_OPEN
                    and not rt.probe_in_flight
                    and rt.active_streams < rt.config.max_concurrent
                ):
                    return True
            return False

    def health_snapshot(self) -> list[dict[str, object]]:
        """Return PII-safe, zero-plaintext-key diagnostic health view of all slots."""
        with self._lock:
            now = float(self._clock())
            out: list[dict[str, object]] = []
            for alias in self._order:
                rt = self._slots[alias]
                self._refresh_state_locked(rt, now)
                remaining = 0.0
                if rt.state in (
                    KeyHealthState.COOLDOWN_429,
                    KeyHealthState.COOLDOWN_5XX,
                    KeyHealthState.QUARANTINED_ARREARS,
                ):
                    remaining = max(0.0, rt.cooldown_until - now)
                out.append({
                    'alias': rt.config.alias,
                    'provider': rt.config.provider,
                    'pool_region': rt.config.pool_region,
                    'fingerprint': rt.config.fingerprint,
                    'priority': rt.config.priority,
                    'state': rt.state.value,
                    'active_streams': rt.active_streams,
                    'max_concurrent': rt.config.max_concurrent,
                    'cooldown_remaining_seconds': round(remaining, 2),
                    'skip_count': rt.skip_count,
                    'last_failure_reason': rt.last_failure_reason,
                })
            return out
