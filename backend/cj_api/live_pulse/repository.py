"""Live Pulse rate limiter (RAM-only), in-memory test repository, and PG17 repository (#2969).

Zero-PII invariants:
- Rate limiter stores ONLY hashed account/IP keys & timestamps in process memory (never persisted).
- Impossible cross-city velocity detector uses coarse region clusters (exempting JJJ / YRD / GBA / CY
  same-day corridors) and downgrades >3 non-adjacent regions within 6h to `trust_tier = 1`.
- PG17 repository binds `cj.message_scope` or `cj.live_pulse_public_export = '1'` inside explicit
  transactions and relies on 0086 triggers/CHECKs/FORCE RLS as the authoritative security boundary.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hmac
import secrets
import threading
from typing import Any, Protocol
from uuid import UUID

from .aggregator import (
    EventSample,
    SummarySnapshot,
    aggregate_events,
)
from .anomaly import AnomalyCandidate, detect_anomalies
from .crypto import (
    UNDO_TTL_SECONDS,
    compute_dedupe_hmac,
    compute_device_fp_hmac,
    generate_account_salt,
    generate_anomaly_id,
    generate_event_id,
    generate_undo_token,
    hash_ip_subnet,
    hash_undo_token,
    quantize_bucket,
)
from .taxonomy import (
    SIGNAL_ALLOWED_CATEGORIES,
    SIGNAL_SPECS,
    AnomalyRuleCode,
    AnomalySeverity,
    BadgeState,
    CanonicalPlaceIndex,
    CanonicalPlaceMeta,
    EventStatus,
    OpsAction,
    SignalType,
    SignalValue,
    TriggerSurface,
    default_place_index,
    place_ref_for,
    validate_place_id,
    validate_signal_pair,
)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LivePulseError(Exception):
    def __init__(self, code: str, status_code: int = 400, *, retry_after: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.retry_after = retry_after


# ---------------------------------------------------------------------------
# RAM-Only Sliding-Window Rate Limiter & Impossible-Velocity Guard
# ---------------------------------------------------------------------------

# Coarse regional clusters: cities within the same cluster represent realistic same-day HSR/commuter corridors.
_CORRIDOR_CLUSTERS: dict[str, str] = {
    # Jing-Jin-Ji
    'beijing': 'cluster_jjj', 'tianjin': 'cluster_jjj', 'chengde': 'cluster_jjj',
    # Yangtze River Delta
    'shanghai': 'cluster_yrd', 'suzhou': 'cluster_yrd', 'hangzhou': 'cluster_yrd',
    'nanjing': 'cluster_yrd', 'wuxi': 'cluster_yrd', 'ningbo': 'cluster_yrd',
    'jiaxing': 'cluster_yrd', 'shaoxing': 'cluster_yrd', 'changzhou': 'cluster_yrd',
    'nantong': 'cluster_yrd', 'yangzhou': 'cluster_yrd', 'zhenjiang': 'cluster_yrd',
    'yiwu': 'cluster_yrd', 'wenzhou': 'cluster_yrd', 'hefei': 'cluster_yrd',
    # Greater Bay Area
    'guangzhou': 'cluster_gba', 'shenzhen': 'cluster_gba', 'foshan': 'cluster_gba',
    'zhuhai': 'cluster_gba', 'hongkong': 'cluster_gba', 'macau': 'cluster_gba',
    # Chengdu-Chongqing
    'chengdu': 'cluster_cy', 'chongqing': 'cluster_cy', 'dujiangyan': 'cluster_cy',
    'leshan': 'cluster_cy', 'langzhong': 'cluster_cy',
    # Chaoshan / Minnan
    'xiamen': 'cluster_minnan', 'quanzhou': 'cluster_minnan', 'chaozhou': 'cluster_minnan',
    'shantou': 'cluster_minnan', 'fuzhou': 'cluster_minnan',
    # Guilin / Yangshuo
    'guilin': 'cluster_guilin', 'yangshuo': 'cluster_guilin',
    # Yunnan northwest
    'lijiang': 'cluster_yn_nw', 'dali': 'cluster_yn_nw', 'shangrila': 'cluster_yn_nw',
    # Shandong peninsula
    'qingdao': 'cluster_sd', 'yantai': 'cluster_sd', 'weihai': 'cluster_sd',
    'weifang': 'cluster_sd', 'jinan': 'cluster_sd', 'taian': 'cluster_sd', 'qufu': 'cluster_sd',
    # Shaanxi Guanzhong
    'xian': 'cluster_sn', 'weinan': 'cluster_sn',
    # Shanxi
    'taiyuan': 'cluster_sx', 'pingyao': 'cluster_sx', 'datong': 'cluster_sx',
    # Hainan
    'sanya': 'cluster_hi', 'haikou': 'cluster_hi',
    # Hexi Corridor
    'lanzhou': 'cluster_gs', 'zhangye': 'cluster_gs', 'jiayuguan': 'cluster_gs', 'dunhuang': 'cluster_gs',
    # Xinjiang
    'urumqi': 'cluster_xj', 'turpan': 'cluster_xj', 'altay': 'cluster_xj',
    'yining': 'cluster_xj', 'kashgar': 'cluster_xj',
    # Tibet
    'lhasa': 'cluster_xz', 'shigatse': 'cluster_xz',
    # Hunan / Guizhou west
    'zhangjiajie': 'cluster_hn_w', 'fenghuang': 'cluster_hn_w', 'changsha': 'cluster_hn_w',
    'guiyang': 'cluster_gz', 'anshun': 'cluster_gz', 'zunyi': 'cluster_gz',
}


def region_cluster_for_city(city_slug: str) -> str:
    return _CORRIDOR_CLUSTERS.get(city_slug, f'region_{city_slug}')


class LivePulseRateLimiter:
    """Process-local RAM-only rate limiter & impossible-velocity downgrader (zero persistence)."""

    def __init__(
        self,
        *,
        account_hourly_limit: int = 12,
        account_daily_limit: int = 30,
        ip_hourly_limit: int = 40,
        velocity_window_hours: int = 6,
        velocity_max_regions: int = 3,
        max_tracked_keys: int = 10_000,
    ) -> None:
        self._account_hourly_limit = account_hourly_limit
        self._account_daily_limit = account_daily_limit
        self._ip_hourly_limit = ip_hourly_limit
        self._velocity_window = timedelta(hours=velocity_window_hours)
        self._velocity_max_regions = velocity_max_regions
        self._max_tracked_keys = max_tracked_keys
        self._ip_salt = secrets.token_bytes(32)
        self._lock = threading.Lock()
        self._account_times: dict[str, deque[datetime]] = {}
        self._account_regions: dict[str, deque[tuple[datetime, str]]] = {}
        self._ip_times: dict[str, deque[datetime]] = {}

    def _evict_if_full(self, store: dict[str, Any]) -> None:
        if len(store) >= self._max_tracked_keys:
            oldest = next(iter(store))
            store.pop(oldest, None)

    def check_and_record(
        self,
        *,
        account_key: str,
        city_slug: str,
        ip_addr: str | None,
        now_utc: datetime,
    ) -> bool:
        """Enforce account & IP limits (raises 429 on exceed) and return True if impossible velocity detected."""
        now = now_utc.astimezone(timezone.utc)
        cutoff_1h = now - timedelta(hours=1)
        cutoff_24h = now - timedelta(hours=24)
        cutoff_vel = now - self._velocity_window

        with self._lock:
            # 1. Account 1h / 24h limits
            dq = self._account_times.get(account_key)
            if dq is None:
                self._evict_if_full(self._account_times)
                dq = deque()
                self._account_times[account_key] = dq
            while dq and dq[0] <= cutoff_24h:
                dq.popleft()
            recent_1h = sum(1 for ts in dq if ts > cutoff_1h)
            if recent_1h >= self._account_hourly_limit:
                oldest_1h = next(ts for ts in dq if ts > cutoff_1h)
                retry_after = max(1, int((oldest_1h + timedelta(hours=1) - now).total_seconds()))
                raise LivePulseError('account_hourly_rate_limited', 429, retry_after=retry_after)
            if len(dq) >= self._account_daily_limit:
                retry_after = max(1, int((dq[0] + timedelta(hours=24) - now).total_seconds()))
                raise LivePulseError('account_daily_rate_limited', 429, retry_after=retry_after)

            # 2. IP subnet /24 (IPv4) or /48 (IPv6) hourly limit
            ip_dq = None
            if ip_addr:
                ip_key = hash_ip_subnet(ip_addr, self._ip_salt)
                ip_dq = self._ip_times.get(ip_key)
                if ip_dq is None:
                    self._evict_if_full(self._ip_times)
                    ip_dq = deque()
                    self._ip_times[ip_key] = ip_dq
                while ip_dq and ip_dq[0] <= cutoff_1h:
                    ip_dq.popleft()
                if len(ip_dq) >= self._ip_hourly_limit:
                    retry_after = max(1, int((ip_dq[0] + timedelta(hours=1) - now).total_seconds()))
                    raise LivePulseError('ip_rate_limited', 429, retry_after=retry_after)

            # 3. Record timestamps after passing all limits
            dq.append(now)
            if ip_dq is not None:
                ip_dq.append(now)

            # 4. Impossible cross-city displacement check (> 3 distinct regions in 6h -> downgrade to tier 1)
            reg_dq = self._account_regions.get(account_key)
            if reg_dq is None:
                self._evict_if_full(self._account_regions)
                reg_dq = deque()
                self._account_regions[account_key] = reg_dq
            while reg_dq and reg_dq[0][0] <= cutoff_vel:
                reg_dq.popleft()
            region = region_cluster_for_city(city_slug)
            reg_dq.append((now, region))
            distinct_regions = {r for _, r in reg_dq}
            return len(distinct_regions) > self._velocity_max_regions


# ---------------------------------------------------------------------------
# DTOs & Repository Protocol
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VoteResult:
    outcome: str  # 'recorded' | 'idempotent_noop'
    event_id: str | None
    place_id: str
    signal_type: SignalType
    signal_value: SignalValue
    time_bucket_utc: datetime
    expires_at: datetime
    undo_token: str | None
    undo_expires_in_seconds: int
    summary: SummarySnapshot


@dataclass(frozen=True)
class AnomalyRecord:
    anomaly_id: str
    place_id: str
    city_slug: str
    signal_type: SignalType
    rule_code: AnomalyRuleCode
    severity: AnomalySeverity
    status: str
    metrics: dict[str, int | float | bool]
    detected_at: datetime
    resolved_at: datetime | None = None
    resolved_by_staff: str | None = None
    resolution_note: str | None = None


@dataclass(frozen=True)
class AuditRecord:
    audit_id: int
    staff_username: str
    action: OpsAction
    place_id: str
    signal_type: SignalType
    anomaly_id: str | None
    reason: str
    official_notice_url: str | None
    created_at: datetime


class LivePulseRepository(Protocol):
    place_index: CanonicalPlaceIndex

    def submit_vote(
        self,
        *,
        scope: str,
        place_id: str,
        signal_type: SignalType,
        signal_value: SignalValue,
        trigger_surface: TriggerSurface,
        trust_tier: int,
        device_token: str,
        client_queued_age_seconds: int = 0,
        now_utc: datetime | None = None,
    ) -> VoteResult: ...

    def undo_vote(
        self,
        *,
        scope: str,
        event_id: str,
        undo_token: str,
        now_utc: datetime | None = None,
    ) -> SummarySnapshot: ...

    def rotate_identity_salt(
        self,
        *,
        scope: str,
        now_utc: datetime | None = None,
    ) -> datetime: ...

    def get_summaries(
        self,
        *,
        scope: str,
        place_ids: Sequence[str] = (),
        place_refs: Sequence[UUID] = (),
        now_utc: datetime | None = None,
    ) -> dict[str, list[SummarySnapshot]]: ...

    def export_public_k5(
        self,
        *,
        now_utc: datetime | None = None,
    ) -> list[SummarySnapshot]: ...

    def list_open_anomalies(self, *, limit: int = 50) -> list[AnomalyRecord]: ...

    def place_detail(self, *, place_id: str, now_utc: datetime | None = None) -> dict[str, Any]: ...

    def resolve_anomaly(
        self,
        *,
        staff: str,
        anomaly_id: str,
        action: OpsAction,
        reason: str,
        quarantine_window_hours: int | None = None,
        shield_hours: int | None = None,
        override_value: SignalValue | None = None,
        override_hours: int | None = None,
        official_notice_url: str | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]: ...

    def audit_tail(self, *, limit: int = 50) -> list[AuditRecord]: ...


# ---------------------------------------------------------------------------
# In-Memory Reference Repository (exact DB invariant parity for unit & API tests)
# ---------------------------------------------------------------------------


@dataclass
class _StoredEvent:
    event_id: str
    place_id: str
    city_slug: str
    signal_type: SignalType
    signal_value: SignalValue
    trust_tier: int
    trigger_surface: TriggerSurface
    bucket_granularity: str
    time_bucket_utc: datetime
    expires_at: datetime
    cooldown_epoch: int
    dedupe_hmac: bytes
    device_fp_hmac: bytes
    device_day_bucket: Any
    undo_token_hash: bytes | None
    undo_expires_at: datetime | None
    status: EventStatus = EventStatus.ACTIVE

    def to_sample(self) -> EventSample:
        return EventSample(
            event_id=self.event_id,
            place_id=self.place_id,
            city_slug=self.city_slug,
            signal_type=self.signal_type,
            signal_value=self.signal_value,
            trust_tier=self.trust_tier,
            time_bucket_utc=self.time_bucket_utc,
            expires_at=self.expires_at,
            dedupe_hmac=self.dedupe_hmac,
            device_fp_hmac=self.device_fp_hmac,
            status=self.status,
        )


@dataclass
class _AdminOverrideState:
    override_value: SignalValue | None = None
    override_expires_at: datetime | None = None
    shield_until: datetime | None = None


class InMemoryLivePulseRepository:
    """Thread-safe in-memory repository enforcing all 0086 DB constraints & anti-spam locks."""

    def __init__(
        self,
        *,
        place_index: CanonicalPlaceIndex | None = None,
        dedupe_pepper: bytes | None = None,
        device_pepper: bytes | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.place_index = place_index if place_index is not None else default_place_index()
        self._dedupe_pepper = dedupe_pepper or secrets.token_bytes(32)
        self._device_pepper = device_pepper or secrets.token_bytes(32)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.RLock()
        self._salts: dict[str, tuple[bytes, datetime]] = {}
        self._events: dict[str, _StoredEvent] = {}
        self._summaries: dict[tuple[str, SignalType], SummarySnapshot] = {}
        self._overrides: dict[tuple[str, SignalType], _AdminOverrideState] = {}
        self._anomalies: dict[str, AnomalyRecord] = {}
        self._audit: list[AuditRecord] = []

    def _now(self, override: datetime | None) -> datetime:
        dt = override if override is not None else self._clock()
        return dt.astimezone(timezone.utc)

    def _validate_place_and_signal(
        self,
        place_id: str,
        signal_type: SignalType,
        signal_value: SignalValue,
        client_queued_age_seconds: int,
    ) -> CanonicalPlaceMeta:
        try:
            validate_place_id(place_id)
        except ValueError as exc:
            raise LivePulseError(str(exc), 422) from exc
        meta = self.place_index.get(place_id)
        if meta is None:
            raise LivePulseError('unknown_place_id', 422)
        try:
            st, sv = validate_signal_pair(signal_type, signal_value)
        except ValueError as exc:
            raise LivePulseError(str(exc), 422) from exc
        if meta.category not in SIGNAL_ALLOWED_CATEGORIES[st]:
            raise LivePulseError('signal_category_mismatch', 422)
        spec = SIGNAL_SPECS[st]
        if client_queued_age_seconds < 0 or client_queued_age_seconds > spec.max_offline_age_seconds:
            raise LivePulseError('offline_event_too_stale', 422)
        return meta

    def _get_or_create_salt(self, scope: str, now: datetime) -> bytes:
        existing = self._salts.get(scope)
        if existing is not None:
            return existing[0]
        salt = generate_account_salt()
        self._salts[scope] = (salt, now)
        return salt

    def _recompute_summary(
        self,
        meta: CanonicalPlaceMeta,
        signal_type: SignalType,
        now: datetime,
        *,
        run_anomaly_probe: bool = True,
    ) -> SummarySnapshot:
        key = (meta.place_id, signal_type)
        prior = self._summaries.get(key)
        ov = self._overrides.get(key, _AdminOverrideState())
        sig_events = [
            e.to_sample() for e in self._events.values()
            if e.place_id == meta.place_id and e.signal_type is signal_type
        ]
        freeze_prior = False

        if run_anomaly_probe:
            all_place_1h = [
                e.to_sample() for e in self._events.values()
                if e.place_id == meta.place_id and e.status is EventStatus.ACTIVE
            ]
            detected = detect_anomalies(
                place_id=meta.place_id,
                city_slug=meta.city_slug,
                signal_type=signal_type,
                events_for_signal=sig_events,
                all_place_events_1h=all_place_1h,
                prior_summary=prior,
                now_utc=now,
                is_critical_venue=meta.official_only,
            )
            for cand in detected:
                if cand.freeze_prior_badge:
                    freeze_prior = True
                if cand.auto_quarantine_tier1:
                    cutoff_1h = now - timedelta(hours=1)
                    for stored in self._events.values():
                        if (
                            stored.place_id == meta.place_id
                            and stored.status is EventStatus.ACTIVE
                            and stored.trust_tier == 1
                            and stored.time_bucket_utc >= cutoff_1h
                        ):
                            stored.status = EventStatus.QUARANTINED
                    sig_events = [
                        e.to_sample() for e in self._events.values()
                        if e.place_id == meta.place_id and e.signal_type is signal_type
                    ]
                self._upsert_open_anomaly(cand, now)

        summary = aggregate_events(
            place_id=meta.place_id,
            city_slug=meta.city_slug,
            signal_type=signal_type,
            events=sig_events,
            now_utc=now,
            admin_override_value=ov.override_value,
            admin_override_expires_at=ov.override_expires_at,
            admin_shield_until=ov.shield_until,
            freeze_prior_summary=prior if freeze_prior else None,
        )
        self._summaries[key] = summary
        return summary

    def _upsert_open_anomaly(self, cand: AnomalyCandidate, now: datetime) -> None:
        for existing in self._anomalies.values():
            if (
                existing.status == 'open'
                and existing.place_id == cand.place_id
                and existing.signal_type is cand.signal_type
                and existing.rule_code is cand.rule_code
            ):
                return
        aid = generate_anomaly_id()
        self._anomalies[aid] = AnomalyRecord(
            anomaly_id=aid,
            place_id=cand.place_id,
            city_slug=cand.city_slug,
            signal_type=cand.signal_type,
            rule_code=cand.rule_code,
            severity=cand.severity,
            status='open',
            metrics=dict(cand.metrics),
            detected_at=now,
        )

    def submit_vote(
        self,
        *,
        scope: str,
        place_id: str,
        signal_type: SignalType,
        signal_value: SignalValue,
        trigger_surface: TriggerSurface,
        trust_tier: int,
        device_token: str,
        client_queued_age_seconds: int = 0,
        now_utc: datetime | None = None,
    ) -> VoteResult:
        if trust_tier not in (1, 2, 3):
            raise LivePulseError('invalid_trust_tier', 400)
        now = self._now(now_utc)
        meta = self._validate_place_and_signal(place_id, signal_type, signal_value, client_queued_age_seconds)
        quant = quantize_bucket(signal_type, now, client_queued_age_seconds)

        with self._lock:
            salt = self._get_or_create_salt(scope, now)
            dedupe = compute_dedupe_hmac(self._dedupe_pepper, salt, meta.place_id, signal_type, quant.cooldown_epoch)
            effective_device = device_token.strip() if device_token and device_token.strip() else scope
            dev_fp = compute_device_fp_hmac(
                self._device_pepper, quant.device_day_bucket, effective_device, meta.place_id, signal_type
            )

            # Layer 1 check: account cooldown uniqueness
            for existing in self._events.values():
                if (
                    existing.status is EventStatus.ACTIVE
                    and existing.place_id == meta.place_id
                    and existing.signal_type is signal_type
                    and existing.cooldown_epoch == quant.cooldown_epoch
                    and hmac.compare_digest(existing.dedupe_hmac, dedupe)
                ):
                    if existing.signal_value is signal_value:
                        summary = self._recompute_summary(meta, signal_type, now, run_anomaly_probe=False)
                        return VoteResult(
                            outcome='idempotent_noop',
                            event_id=existing.event_id,
                            place_id=meta.place_id,
                            signal_type=signal_type,
                            signal_value=signal_value,
                            time_bucket_utc=existing.time_bucket_utc,
                            expires_at=existing.expires_at,
                            undo_token=None,
                            undo_expires_in_seconds=0,
                            summary=summary,
                        )
                    raise LivePulseError('cooldown_active', 409)

            # Layer 2 check: cross-account same-device daily uniqueness
            for existing in self._events.values():
                if (
                    existing.status is EventStatus.ACTIVE
                    and existing.place_id == meta.place_id
                    and existing.signal_type is signal_type
                    and existing.device_day_bucket == quant.device_day_bucket
                    and hmac.compare_digest(existing.device_fp_hmac, dev_fp)
                ):
                    raise LivePulseError('device_daily_limit_reached', 409)

            event_id = generate_event_id()
            undo_token, undo_hash = generate_undo_token()
            self._events[event_id] = _StoredEvent(
                event_id=event_id,
                place_id=meta.place_id,
                city_slug=meta.city_slug,
                signal_type=signal_type,
                signal_value=signal_value,
                trust_tier=trust_tier,
                trigger_surface=trigger_surface,
                bucket_granularity=quant.bucket_granularity,
                time_bucket_utc=quant.time_bucket_utc,
                expires_at=quant.expires_at,
                cooldown_epoch=quant.cooldown_epoch,
                dedupe_hmac=dedupe,
                device_fp_hmac=dev_fp,
                device_day_bucket=quant.device_day_bucket,
                undo_token_hash=undo_hash,
                undo_expires_at=quant.undo_expires_at,
                status=EventStatus.ACTIVE,
            )
            summary = self._recompute_summary(meta, signal_type, now, run_anomaly_probe=True)
            return VoteResult(
                outcome='recorded',
                event_id=event_id,
                place_id=meta.place_id,
                signal_type=signal_type,
                signal_value=signal_value,
                time_bucket_utc=quant.time_bucket_utc,
                expires_at=quant.expires_at,
                undo_token=undo_token,
                undo_expires_in_seconds=UNDO_TTL_SECONDS,
                summary=summary,
            )

    def undo_vote(
        self,
        *,
        scope: str,
        event_id: str,
        undo_token: str,
        now_utc: datetime | None = None,
    ) -> SummarySnapshot:
        now = self._now(now_utc)
        try:
            token_hash = hash_undo_token(undo_token)
        except ValueError as exc:
            raise LivePulseError('invalid_undo_token', 400) from exc

        with self._lock:
            ev = self._events.get(event_id)
            if ev is None or ev.status is not EventStatus.ACTIVE or ev.undo_token_hash is None:
                raise LivePulseError('undo_not_found', 404)
            if ev.undo_expires_at is None or ev.undo_expires_at <= now:
                raise LivePulseError('undo_window_expired', 410)
            if not hmac.compare_digest(ev.undo_token_hash, token_hash):
                raise LivePulseError('undo_token_mismatch', 403)
            ev.status = EventStatus.UNDONE
            ev.undo_token_hash = None
            meta = self.place_index.get(ev.place_id)
            assert meta is not None
            return self._recompute_summary(meta, ev.signal_type, now, run_anomaly_probe=False)

    def rotate_identity_salt(
        self,
        *,
        scope: str,
        now_utc: datetime | None = None,
    ) -> datetime:
        now = self._now(now_utc)
        with self._lock:
            self._salts[scope] = (generate_account_salt(), now)
            return now

    def get_summaries(
        self,
        *,
        scope: str,
        place_ids: Sequence[str] = (),
        place_refs: Sequence[UUID] = (),
        now_utc: datetime | None = None,
    ) -> dict[str, list[SummarySnapshot]]:
        now = self._now(now_utc)
        resolved_ids: list[str] = []
        seen: set[str] = set()
        for pid in place_ids:
            if pid not in seen and pid in self.place_index:
                seen.add(pid)
                resolved_ids.append(pid)
        for ref in place_refs:
            meta = self.place_index.get_by_ref(ref)
            if meta is not None and meta.place_id not in seen:
                seen.add(meta.place_id)
                resolved_ids.append(meta.place_id)

        out: dict[str, list[SummarySnapshot]] = {}
        with self._lock:
            for pid in resolved_ids:
                active: list[SummarySnapshot] = []
                for st in SignalType:
                    snap = self._summaries.get((pid, st))
                    if snap is not None and snap.is_active_at(now):
                        active.append(snap)
                out[pid] = active
        return out

    def export_public_k5(self, *, now_utc: datetime | None = None) -> list[SummarySnapshot]:
        now = self._now(now_utc)
        with self._lock:
            return [
                snap for snap in sorted(
                    self._summaries.values(),
                    key=lambda s: (s.city_slug, s.place_id, s.signal_type.value),
                )
                if snap.independent_n_90d >= 5 and snap.is_active_at(now)
            ]

    def list_open_anomalies(self, *, limit: int = 50) -> list[AnomalyRecord]:
        severity_rank = {AnomalySeverity.P0: 0, AnomalySeverity.P1: 1, AnomalySeverity.P2: 2}
        with self._lock:
            items = [a for a in self._anomalies.values() if a.status == 'open']
            items.sort(key=lambda a: (severity_rank[a.severity], -a.detected_at.timestamp()))
            return items[:max(1, min(limit, 200))]

    def place_detail(self, *, place_id: str, now_utc: datetime | None = None) -> dict[str, Any]:
        validate_place_id(place_id)
        now = self._now(now_utc)
        with self._lock:
            summaries = [
                self._summaries[(place_id, st)]
                for st in SignalType
                if (place_id, st) in self._summaries
            ]
            # Strictly non-PII, non-hash aggregate tier & bucket distribution
            tier_counts = {1: 0, 2: 0, 3: 0}
            active_events = 0
            quarantined_events = 0
            for ev in self._events.values():
                if ev.place_id != place_id:
                    continue
                if ev.status is EventStatus.ACTIVE and ev.expires_at > now:
                    active_events += 1
                    tier_counts[ev.trust_tier] = tier_counts.get(ev.trust_tier, 0) + 1
                elif ev.status is EventStatus.QUARANTINED:
                    quarantined_events += 1
            anomalies = [a for a in self._anomalies.values() if a.place_id == place_id]
            return {
                'place_id': place_id,
                'place_ref': str(place_ref_for(place_id)),
                'active_event_count': active_events,
                'quarantined_event_count': quarantined_events,
                'tier_distribution': {'tier_1': tier_counts[1], 'tier_2': tier_counts[2], 'tier_3': tier_counts[3]},
                'summaries': [
                    {
                        'signal_type': s.signal_type.value,
                        'badge_state': s.badge_state.value,
                        'dominant_value': s.dominant_value.value if s.dominant_value else None,
                        'independent_n': s.independent_n,
                        'consensus_ratio_bps': s.consensus_ratio_bps,
                        'wilson_lower_bps': s.wilson_lower_bps,
                    }
                    for s in summaries
                ],
                'open_anomaly_ids': [a.anomaly_id for a in anomalies if a.status == 'open'],
            }

    def resolve_anomaly(
        self,
        *,
        staff: str,
        anomaly_id: str,
        action: OpsAction,
        reason: str,
        quarantine_window_hours: int | None = None,
        shield_hours: int | None = None,
        override_value: SignalValue | None = None,
        override_hours: int | None = None,
        official_notice_url: str | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        now = self._now(now_utc)
        with self._lock:
            rec = self._anomalies.get(anomaly_id)
            if rec is None:
                raise LivePulseError('anomaly_not_found', 404)
            if rec.status != 'open':
                raise LivePulseError('anomaly_already_resolved', 409)

            meta = self.place_index.get(rec.place_id)
            if meta is None:
                raise LivePulseError('unknown_place_id', 422)

            key = (rec.place_id, rec.signal_type)
            ov = self._overrides.setdefault(key, _AdminOverrideState())
            quarantined_count = 0

            if action is OpsAction.CONFIRM_ALERT:
                if override_value is not None:
                    validate_signal_pair(rec.signal_type, override_value)
                    hours = override_hours if override_hours is not None else 24
                    ov.override_value = override_value
                    ov.override_expires_at = now + timedelta(hours=max(1, min(hours, 168)))
                new_status = 'confirmed_alert'
            elif action is OpsAction.DISMISS_AND_QUARANTINE:
                q_hours = quarantine_window_hours if quarantine_window_hours is not None else 2
                cutoff = now - timedelta(hours=max(1, min(q_hours, 72)))
                for ev in self._events.values():
                    if (
                        ev.place_id == rec.place_id
                        and ev.signal_type is rec.signal_type
                        and ev.status is EventStatus.ACTIVE
                        and ev.time_bucket_utc >= cutoff
                    ):
                        ev.status = EventStatus.QUARANTINED
                        quarantined_count += 1
                if shield_hours:
                    ov.shield_until = now + timedelta(hours=max(1, min(shield_hours, 168)))
                new_status = 'dismissed_quarantined'
            elif action is OpsAction.CLEAR_OVERRIDE:
                ov.override_value = None
                ov.override_expires_at = None
                new_status = 'resolved_expired'
            elif action is OpsAction.LOCK_PLACE_COOLDOWN:
                hours = shield_hours if shield_hours is not None else 24
                ov.shield_until = now + timedelta(hours=max(1, min(hours, 168)))
                new_status = 'confirmed_alert'
            else:
                raise LivePulseError('invalid_action', 400)

            self._anomalies[anomaly_id] = AnomalyRecord(
                anomaly_id=rec.anomaly_id,
                place_id=rec.place_id,
                city_slug=rec.city_slug,
                signal_type=rec.signal_type,
                rule_code=rec.rule_code,
                severity=rec.severity,
                status=new_status,
                metrics=rec.metrics,
                detected_at=rec.detected_at,
                resolved_at=now,
                resolved_by_staff=staff,
                resolution_note=reason,
            )
            audit = AuditRecord(
                audit_id=len(self._audit) + 1,
                staff_username=staff,
                action=action,
                place_id=rec.place_id,
                signal_type=rec.signal_type,
                anomaly_id=anomaly_id,
                reason=reason,
                official_notice_url=official_notice_url,
                created_at=now,
            )
            self._audit.append(audit)
            summary = self._recompute_summary(meta, rec.signal_type, now, run_anomaly_probe=False)
            return {
                'anomaly_id': anomaly_id,
                'status': new_status,
                'audit_id': audit.audit_id,
                'quarantined_events': quarantined_count,
                'badge_state': summary.badge_state.value,
                'dominant_value': summary.dominant_value.value if summary.dominant_value else None,
            }

    def audit_tail(self, *, limit: int = 50) -> list[AuditRecord]:
        with self._lock:
            n = max(1, min(limit, 200))
            return list(reversed(self._audit[-n:]))


# ---------------------------------------------------------------------------
# PostgreSQL 17 Repository (binds cj.message_scope / FORCE RLS against 0086)
# ---------------------------------------------------------------------------


class PgLivePulseRepository:
    """PostgreSQL 17 repository backed by migration `0086_live_pulse.sql` under FORCE RLS."""

    def __init__(
        self,
        *,
        connect_runtime: Callable[[str], Any],
        connect_public_export: Callable[[], Any] | None = None,
        place_index: CanonicalPlaceIndex | None = None,
        dedupe_pepper: bytes | None = None,
        device_pepper: bytes | None = None,
    ) -> None:
        self._connect_runtime = connect_runtime
        self._connect_public_export = connect_public_export
        self.place_index = place_index if place_index is not None else default_place_index()
        self._dedupe_pepper = dedupe_pepper or secrets.token_bytes(32)
        self._device_pepper = device_pepper or secrets.token_bytes(32)

    def _validate_place_and_signal(
        self,
        place_id: str,
        signal_type: SignalType,
        signal_value: SignalValue,
        client_queued_age_seconds: int,
    ) -> CanonicalPlaceMeta:
        try:
            validate_place_id(place_id)
        except ValueError as exc:
            raise LivePulseError(str(exc), 422) from exc
        meta = self.place_index.get(place_id)
        if meta is None:
            raise LivePulseError('unknown_place_id', 422)
        try:
            st, _ = validate_signal_pair(signal_type, signal_value)
        except ValueError as exc:
            raise LivePulseError(str(exc), 422) from exc
        if meta.category not in SIGNAL_ALLOWED_CATEGORIES[st]:
            raise LivePulseError('signal_category_mismatch', 422)
        spec = SIGNAL_SPECS[st]
        if client_queued_age_seconds < 0 or client_queued_age_seconds > spec.max_offline_age_seconds:
            raise LivePulseError('offline_event_too_stale', 422)
        return meta

    def _fetch_or_create_salt(self, cur: Any, scope: str) -> bytes:
        row = cur.execute(
            'SELECT salt_bytes FROM public.cj_live_pulse_account_salt WHERE scope = %s',
            (scope,),
        ).fetchone()
        if row is not None:
            return bytes(row[0])
        salt = generate_account_salt()
        cur.execute(
            'INSERT INTO public.cj_live_pulse_account_salt(scope, salt_bytes) VALUES (%s, %s) '
            'ON CONFLICT (scope) DO NOTHING',
            (scope, salt),
        )
        row = cur.execute(
            'SELECT salt_bytes FROM public.cj_live_pulse_account_salt WHERE scope = %s',
            (scope,),
        ).fetchone()
        return bytes(row[0])

    def _recompute_pg_summary(
        self,
        cur: Any,
        meta: CanonicalPlaceMeta,
        signal_type: SignalType,
        now: datetime,
    ) -> SummarySnapshot:
        import json as _json

        rows = cur.execute(
            'SELECT event_id, signal_value, trust_tier, time_bucket_utc, expires_at, dedupe_hmac, device_fp_hmac '
            "FROM public.cj_live_pulse_events WHERE place_id = %s AND signal_type = %s AND status = 'active'",
            (meta.place_id, signal_type.value),
        ).fetchall()
        samples = [
            EventSample(
                event_id=r[0],
                place_id=meta.place_id,
                city_slug=meta.city_slug,
                signal_type=signal_type,
                signal_value=SignalValue(r[1]),
                trust_tier=int(r[2]),
                time_bucket_utc=r[3],
                expires_at=r[4],
                dedupe_hmac=bytes(r[5]),
                device_fp_hmac=bytes(r[6]),
                status=EventStatus.ACTIVE,
            )
            for r in rows
        ]
        ov_row = cur.execute(
            'SELECT admin_override_value, admin_override_expires_at, admin_shield_until '
            'FROM public.cj_live_pulse_summary WHERE place_id = %s AND signal_type = %s',
            (meta.place_id, signal_type.value),
        ).fetchone()
        ov_val = SignalValue(ov_row[0]) if ov_row and ov_row[0] else None
        ov_exp = ov_row[1] if ov_row else None
        shield = ov_row[2] if ov_row else None

        summary = aggregate_events(
            place_id=meta.place_id,
            city_slug=meta.city_slug,
            signal_type=signal_type,
            events=samples,
            now_utc=now,
            admin_override_value=ov_val,
            admin_override_expires_at=ov_exp,
            admin_shield_until=shield,
        )
        cur.execute(
            'INSERT INTO public.cj_live_pulse_summary ('
            'place_id, signal_type, place_ref, city_slug, badge_state, dominant_value, '
            'value_weights_json, weighted_total, consensus_ratio_bps, wilson_lower_bps, '
            'independent_n, independent_n_7d, independent_n_90d, last_bucket_utc, summary_expires_at'
            ') VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s) '
            'ON CONFLICT (place_id, signal_type) DO UPDATE SET '
            'badge_state = EXCLUDED.badge_state, '
            'dominant_value = EXCLUDED.dominant_value, '
            'value_weights_json = EXCLUDED.value_weights_json, '
            'weighted_total = EXCLUDED.weighted_total, '
            'consensus_ratio_bps = EXCLUDED.consensus_ratio_bps, '
            'wilson_lower_bps = EXCLUDED.wilson_lower_bps, '
            'independent_n = EXCLUDED.independent_n, '
            'independent_n_7d = EXCLUDED.independent_n_7d, '
            'independent_n_90d = EXCLUDED.independent_n_90d, '
            'last_bucket_utc = EXCLUDED.last_bucket_utc, '
            'summary_expires_at = EXCLUDED.summary_expires_at',
            (
                summary.place_id,
                summary.signal_type.value,
                str(summary.place_ref),
                summary.city_slug,
                summary.badge_state.value,
                summary.dominant_value.value if summary.dominant_value else None,
                _json.dumps(summary.value_weights, separators=(',', ':')),
                summary.weighted_total,
                summary.consensus_ratio_bps,
                summary.wilson_lower_bps,
                summary.independent_n,
                summary.independent_n_7d,
                summary.independent_n_90d,
                summary.last_bucket_utc,
                summary.summary_expires_at,
            ),
        )
        return summary

    def submit_vote(
        self,
        *,
        scope: str,
        place_id: str,
        signal_type: SignalType,
        signal_value: SignalValue,
        trigger_surface: TriggerSurface,
        trust_tier: int,
        device_token: str,
        client_queued_age_seconds: int = 0,
        now_utc: datetime | None = None,
    ) -> VoteResult:
        if trust_tier not in (1, 2, 3):
            raise LivePulseError('invalid_trust_tier', 400)
        meta = self._validate_place_and_signal(place_id, signal_type, signal_value, client_queued_age_seconds)
        import psycopg

        with self._connect_runtime(scope) as conn:
            with conn.cursor() as cur:
                db_now = cur.execute('SELECT pg_catalog.clock_timestamp()').fetchone()[0]
                quant = quantize_bucket(signal_type, db_now, client_queued_age_seconds)
                salt = self._fetch_or_create_salt(cur, scope)
                dedupe = compute_dedupe_hmac(self._dedupe_pepper, salt, meta.place_id, signal_type, quant.cooldown_epoch)
                effective_device = device_token.strip() if device_token and device_token.strip() else scope
                dev_fp = compute_device_fp_hmac(
                    self._device_pepper, quant.device_day_bucket, effective_device, meta.place_id, signal_type
                )
                if client_queued_age_seconds > 0:
                    cur.execute(
                        "SELECT pg_catalog.set_config('cj.lp_backdate_secs', %s, true)",
                        (str(client_queued_age_seconds),),
                    )
                event_id = generate_event_id()
                undo_token, undo_hash = generate_undo_token()
                try:
                    row = cur.execute(
                        'INSERT INTO public.cj_live_pulse_events ('
                        'event_id, place_id, city_slug, signal_type, signal_value, trust_tier, '
                        'trigger_surface, bucket_granularity, time_bucket_utc, expires_at, cooldown_epoch, '
                        'dedupe_hmac, device_fp_hmac, device_day_bucket, undo_token_hash, undo_expires_at, status'
                        ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active') "
                        'RETURNING time_bucket_utc, expires_at',
                        (
                            event_id,
                            meta.place_id,
                            meta.city_slug,
                            signal_type.value,
                            signal_value.value,
                            trust_tier,
                            trigger_surface.value,
                            quant.bucket_granularity,
                            quant.time_bucket_utc,
                            quant.expires_at,
                            quant.cooldown_epoch,
                            dedupe,
                            dev_fp,
                            quant.device_day_bucket,
                            undo_hash,
                            quant.undo_expires_at,
                        ),
                    ).fetchone()
                except psycopg.errors.UniqueViolation as exc:
                    conn.rollback()
                    cname = getattr(getattr(exc, 'diag', None), 'constraint_name', '') or ''
                    if 'device_day' in cname:
                        raise LivePulseError('device_daily_limit_reached', 409) from exc
                    raise LivePulseError('cooldown_active', 409) from exc
                summary = self._recompute_pg_summary(cur, meta, signal_type, db_now)
                return VoteResult(
                    outcome='recorded',
                    event_id=event_id,
                    place_id=meta.place_id,
                    signal_type=signal_type,
                    signal_value=signal_value,
                    time_bucket_utc=row[0],
                    expires_at=row[1],
                    undo_token=undo_token,
                    undo_expires_in_seconds=UNDO_TTL_SECONDS,
                    summary=summary,
                )

    def undo_vote(
        self,
        *,
        scope: str,
        event_id: str,
        undo_token: str,
        now_utc: datetime | None = None,
    ) -> SummarySnapshot:
        try:
            token_hash = hash_undo_token(undo_token)
        except ValueError as exc:
            raise LivePulseError('invalid_undo_token', 400) from exc

        with self._connect_runtime(scope) as conn:
            with conn.cursor() as cur:
                db_now = cur.execute('SELECT pg_catalog.clock_timestamp()').fetchone()[0]
                row = cur.execute(
                    'SELECT place_id, signal_type, undo_token_hash, undo_expires_at, status '
                    'FROM public.cj_live_pulse_events WHERE event_id = %s FOR UPDATE',
                    (event_id,),
                ).fetchone()
                if row is None or row[4] != 'active' or row[2] is None:
                    raise LivePulseError('undo_not_found', 404)
                if row[3] is None or row[3] <= db_now:
                    raise LivePulseError('undo_window_expired', 410)
                if not hmac.compare_digest(bytes(row[2]), token_hash):
                    raise LivePulseError('undo_token_mismatch', 403)
                cur.execute(
                    "UPDATE public.cj_live_pulse_events SET status = 'undone', undo_token_hash = NULL "
                    'WHERE event_id = %s',
                    (event_id,),
                )
                meta = self.place_index.get(row[0])
                assert meta is not None
                return self._recompute_pg_summary(cur, meta, SignalType(row[1]), db_now)

    def rotate_identity_salt(self, *, scope: str, now_utc: datetime | None = None) -> datetime:
        salt = generate_account_salt()
        with self._connect_runtime(scope) as conn:
            with conn.cursor() as cur:
                row = cur.execute(
                    'INSERT INTO public.cj_live_pulse_account_salt(scope, salt_bytes) VALUES (%s, %s) '
                    'ON CONFLICT (scope) DO UPDATE SET salt_bytes = EXCLUDED.salt_bytes '
                    'RETURNING rotated_at',
                    (scope, salt),
                ).fetchone()
                return row[0]

    def get_summaries(
        self,
        *,
        scope: str,
        place_ids: Sequence[str] = (),
        place_refs: Sequence[UUID] = (),
        now_utc: datetime | None = None,
    ) -> dict[str, list[SummarySnapshot]]:
        ids = [pid for pid in place_ids if pid in self.place_index]
        for ref in place_refs:
            meta = self.place_index.get_by_ref(ref)
            if meta is not None and meta.place_id not in ids:
                ids.append(meta.place_id)
        out: dict[str, list[SummarySnapshot]] = {pid: [] for pid in ids}
        if not ids:
            return out
        with self._connect_runtime(scope) as conn:
            with conn.cursor() as cur:
                rows = cur.execute(
                    'SELECT place_id, place_ref, city_slug, signal_type, badge_state, dominant_value, '
                    'consensus_ratio_bps, wilson_lower_bps, independent_n, independent_n_7d, '
                    'independent_n_90d, last_bucket_utc, summary_expires_at '
                    'FROM public.cj_live_pulse_active_signals_view '
                    'WHERE place_id = ANY(%s)',
                    (ids,),
                ).fetchall()
                for r in rows:
                    snap = SummarySnapshot(
                        place_id=r[0],
                        place_ref=r[1] if isinstance(r[1], UUID) else UUID(str(r[1])),
                        city_slug=r[2],
                        signal_type=SignalType(r[3]),
                        badge_state=BadgeState(r[4]),
                        dominant_value=SignalValue(r[5]) if r[5] else None,
                        value_weights={},
                        weighted_total=0.0,
                        consensus_ratio_bps=int(r[6]),
                        wilson_lower_bps=int(r[7]),
                        independent_n=int(r[8]),
                        independent_n_7d=int(r[9]),
                        independent_n_90d=int(r[10]),
                        last_bucket_utc=r[11],
                        summary_expires_at=r[12],
                    )
                    out.setdefault(snap.place_id, []).append(snap)
        return out

    def export_public_k5(self, *, now_utc: datetime | None = None) -> list[SummarySnapshot]:
        if self._connect_public_export is None:
            raise LivePulseError('public_export_unconfigured', 503)
        out: list[SummarySnapshot] = []
        with self._connect_public_export() as conn:
            with conn.cursor() as cur:
                cur.execute('SET TRANSACTION READ ONLY')
                cur.execute("SELECT pg_catalog.set_config('cj.live_pulse_public_export', '1', true)")
                rows = cur.execute(
                    'SELECT place_id, city_slug, signal_type, badge_state, dominant_value, '
                    'consensus_ratio_bps, independent_n_90d, verified_this_week, last_observed_day '
                    'FROM public.cj_live_pulse_public_k5_view '
                    'ORDER BY city_slug, place_id, signal_type'
                ).fetchall()
                for r in rows:
                    obs_day = r[8]
                    bucket_dt = (
                        datetime(obs_day.year, obs_day.month, obs_day.day, tzinfo=timezone.utc)
                        if obs_day is not None else None
                    )
                    out.append(SummarySnapshot(
                        place_id=r[0],
                        place_ref=place_ref_for(r[0]),
                        city_slug=r[1],
                        signal_type=SignalType(r[2]),
                        badge_state=BadgeState(r[3]),
                        dominant_value=SignalValue(r[4]) if r[4] else None,
                        value_weights={},
                        weighted_total=0.0,
                        consensus_ratio_bps=int(r[5]),
                        wilson_lower_bps=0,
                        independent_n=int(r[6]),
                        independent_n_7d=3 if r[7] else 0,
                        independent_n_90d=int(r[6]),
                        last_bucket_utc=bucket_dt,
                        summary_expires_at=None,
                    ))
        return out
