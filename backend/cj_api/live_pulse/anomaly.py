"""Deterministic 4-rule anti-brigade & operational closure anomaly detector for Live Pulse (#2969).

Every anomaly emits strictly numeric/boolean `metrics_json` (zero PII, zero user IDs, zero free text),
matching the PostgreSQL CHECK function `public.cj_lp_valid_anomaly_metrics`.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import threading

from .aggregator import EventSample, SummarySnapshot, _independent_count, aggregate_events
from .crypto import bucket_floor_utc
from .taxonomy import (
    SIGNAL_SPECS,
    AnomalyRuleCode,
    AnomalySeverity,
    BadgeState,
    EventStatus,
    SignalType,
    SignalValue,
)

BURST_WINDOW_MINUTES = 30
BURST_MIN_COUNT = 5
POLARITY_FLIP_WINDOW_HOURS = 2
POLARITY_FLIP_MIN_PRIOR_N = 5
POLARITY_FLIP_MIN_NEGATIVES = 3
LOW_TRUST_WINDOW_HOURS = 1
LOW_TRUST_MIN_COUNT = 4
CLOSURE_WINDOW_HOURS = 6
CLOSURE_MIN_TIER3_INDEPENDENT = 2
TRACKER_RETENTION_HOURS = 7


@dataclass(frozen=True)
class RecentObservation:
    """Zero-PII RAM-only observation timestamp for short-window anomaly rules (never persisted to DB).

    Carries zero user IDs, zero account scopes, zero device tokens, zero HMACs, and zero IPs.
    """
    observed_utc: datetime
    place_id: str
    signal_type: SignalType
    signal_value: SignalValue
    trust_tier: int


class LivePulseAnomalyWindowTracker:
    """Bounded, thread-safe, process-local RAM-only sliding window for coarse-bucket anomaly detection.

    Because persisted `cj_live_pulse_events` quantize `1d` / `1h` signals to protect traveler privacy,
    short-window anti-brigade rules (`30m` / `1h` / `2h`) evaluate against volatile RAM arrival counts
    without ever storing exact arrival timestamps or user identifiers on disk.
    """

    def __init__(
        self,
        *,
        retention_hours: int = TRACKER_RETENTION_HOURS,
        max_places: int = 10_000,
        max_per_place: int = 512,
    ) -> None:
        self._retention = timedelta(hours=max(1, retention_hours))
        self._max_places = max_places
        self._max_per_place = max_per_place
        self._lock = threading.Lock()
        self._by_place: dict[str, deque[RecentObservation]] = {}

    def record(
        self,
        *,
        now_utc: datetime,
        place_id: str,
        signal_type: SignalType,
        signal_value: SignalValue,
        trust_tier: int,
    ) -> None:
        now = now_utc.astimezone(timezone.utc)
        cutoff = now - self._retention
        obs = RecentObservation(
            observed_utc=now,
            place_id=place_id,
            signal_type=signal_type,
            signal_value=signal_value,
            trust_tier=int(trust_tier),
        )
        with self._lock:
            dq = self._by_place.get(place_id)
            if dq is None:
                if len(self._by_place) >= self._max_places:
                    oldest_key = next(iter(self._by_place))
                    self._by_place.pop(oldest_key, None)
                dq = deque()
                self._by_place[place_id] = dq
            while dq and dq[0].observed_utc < cutoff:
                dq.popleft()
            dq.append(obs)
            while len(dq) > self._max_per_place:
                dq.popleft()

    def recent_for_place(self, place_id: str, now_utc: datetime) -> list[RecentObservation]:
        now = now_utc.astimezone(timezone.utc)
        cutoff = now - self._retention
        with self._lock:
            dq = self._by_place.get(place_id)
            if dq is None:
                return []
            while dq and dq[0].observed_utc < cutoff:
                dq.popleft()
            return list(dq)


@dataclass(frozen=True)
class AnomalyCandidate:
    place_id: str
    city_slug: str
    signal_type: SignalType
    rule_code: AnomalyRuleCode
    severity: AnomalySeverity
    metrics: dict[str, int | float | bool]
    freeze_prior_badge: bool = False
    freeze_mode: str = 'caution_mixed'
    auto_quarantine_tier1: bool = False


def _hourly_baseline_7d(
    events: Sequence[EventSample],
    *,
    now: datetime,
    cutoff_recent: datetime,
) -> tuple[float, float]:
    """Compute 7-day hourly mean and stddev prior to `cutoff_recent` (168 hourly buckets)."""
    window_start = now - timedelta(days=7)
    hourly_counts: dict[int, int] = {}
    for ev in events:
        if ev.status is not EventStatus.ACTIVE:
            continue
        ts = ev.time_bucket_utc.astimezone(timezone.utc)
        if window_start <= ts < cutoff_recent:
            hour_key = int(ts.timestamp()) // 3600
            hourly_counts[hour_key] = hourly_counts.get(hour_key, 0) + 1
    total_hours = 168
    total = sum(hourly_counts.values())
    mean = total / float(total_hours)
    sum_sq = sum((c - mean) ** 2 for c in hourly_counts.values()) + (total_hours - len(hourly_counts)) * (mean ** 2)
    stddev = math.sqrt(sum_sq / float(total_hours))
    return mean, stddev


def detect_anomalies(
    *,
    place_id: str,
    city_slug: str,
    signal_type: SignalType,
    events_for_signal: Sequence[EventSample],
    all_place_events_1h: Sequence[EventSample],
    prior_summary: SummarySnapshot | None,
    now_utc: datetime,
    is_critical_venue: bool = False,
    recent_observations: Sequence[RecentObservation] | None = None,
) -> list[AnomalyCandidate]:
    """Run all 4 deterministic Spec §4.5 anomaly detection rules for a `(place_id, signal_type)`."""
    if now_utc.tzinfo is None:
        raise ValueError('timezone-aware UTC datetime required')
    now = now_utc.astimezone(timezone.utc)
    spec = SIGNAL_SPECS[signal_type]
    active_signal = [
        e for e in events_for_signal
        if e.place_id == place_id and e.signal_type is signal_type and e.status is EventStatus.ACTIVE
    ]
    obs_for_place: list[RecentObservation] | None = (
        [o for o in recent_observations if o.place_id == place_id]
        if recent_observations is not None
        else None
    )
    findings: list[AnomalyCandidate] = []

    # Rule 1 (P0): CRITICAL_CLOSURE_ALERT — official-exclusive / top venues with >=2 tier=3 closures in 6h.
    if is_critical_venue and signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED:
        cutoff_6h = now - timedelta(hours=CLOSURE_WINDOW_HOURS)
        t3_closures = [
            e for e in active_signal
            if e.signal_value is SignalValue.UNEXPECTEDLY_CLOSED
            and e.trust_tier == 3
            and (e.time_bucket_utc.astimezone(timezone.utc) + timedelta(minutes=15)) > cutoff_6h
            and e.expires_at > now
        ]
        n_t3 = _independent_count(t3_closures)
        if n_t3 >= CLOSURE_MIN_TIER3_INDEPENDENT:
            findings.append(AnomalyCandidate(
                place_id=place_id,
                city_slug=city_slug,
                signal_type=signal_type,
                rule_code=AnomalyRuleCode.CRITICAL_CLOSURE_ALERT,
                severity=AnomalySeverity.P0,
                metrics={
                    'tier3_closure_n': n_t3,
                    'window_hours': CLOSURE_WINDOW_HOURS,
                    'is_critical_venue': True,
                },
            ))

    # Rule 2 (P1): POLARITY_FLIP_SHOCK — previously verified consensus (N>=5) hit by >=3 opposing negatives in 2h.
    if spec.negative_values and spec.positive_values:
        cutoff_2h = now - timedelta(hours=POLARITY_FLIP_WINDOW_HOURS)
        if obs_for_place is not None:
            recent_neg_count = sum(
                1 for o in obs_for_place
                if o.signal_type is signal_type
                and o.signal_value in spec.negative_values
                and o.observed_utc.astimezone(timezone.utc) >= cutoff_2h
            )
        else:
            recent_neg_count = sum(
                1 for e in active_signal
                if e.signal_value in spec.negative_values
                and e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_2h
                and e.expires_at > now
            )
        if recent_neg_count >= POLARITY_FLIP_MIN_NEGATIVES:
            baseline_n: int | None = None
            if (
                prior_summary is not None
                and prior_summary.badge_state is BadgeState.VERIFIED_CONSENSUS
                and prior_summary.independent_n >= POLARITY_FLIP_MIN_PRIOR_N
                and prior_summary.dominant_value is not None
                and prior_summary.dominant_value in spec.positive_values
            ):
                baseline_n = prior_summary.independent_n
            else:
                # Re-evaluate pre-shock baseline excluding opposing negative shock buckets so N=5..8
                # places whose badge already dipped to MIXED_SIGNAL on negative vote #2 still fire on #3.
                neg_bucket_cutoff = bucket_floor_utc(signal_type, cutoff_2h)
                pre_shock_events = [
                    e for e in active_signal
                    if not (
                        e.signal_value in spec.negative_values
                        and e.time_bucket_utc.astimezone(timezone.utc) >= neg_bucket_cutoff
                    )
                ]
                pre_shock = aggregate_events(
                    place_id=place_id,
                    city_slug=city_slug,
                    signal_type=signal_type,
                    events=pre_shock_events,
                    now_utc=now,
                )
                if (
                    pre_shock.badge_state is BadgeState.VERIFIED_CONSENSUS
                    and pre_shock.independent_n >= POLARITY_FLIP_MIN_PRIOR_N
                    and pre_shock.dominant_value is not None
                    and pre_shock.dominant_value in spec.positive_values
                ):
                    baseline_n = pre_shock.independent_n

            if baseline_n is not None:
                findings.append(AnomalyCandidate(
                    place_id=place_id,
                    city_slug=city_slug,
                    signal_type=signal_type,
                    rule_code=AnomalyRuleCode.POLARITY_FLIP_SHOCK,
                    severity=AnomalySeverity.P1,
                    metrics={
                        'prior_independent_n': baseline_n,
                        'recent_negative_count': recent_neg_count,
                        'window_hours': POLARITY_FLIP_WINDOW_HOURS,
                    },
                    freeze_prior_badge=True,
                ))

    # Rule 3 (P1): BURST_VOLUME_SPIKE — >=5 votes in 30m exceeding 7d baseline mu_h + 4*sigma_h (or mu_h < 0.5).
    cutoff_30m = now - timedelta(minutes=BURST_WINDOW_MINUTES)
    if obs_for_place is not None:
        recent_30m_tiers = [
            o.trust_tier for o in obs_for_place
            if o.signal_type is signal_type
            and o.observed_utc.astimezone(timezone.utc) >= cutoff_30m
        ]
        baseline_cutoff = bucket_floor_utc(signal_type, cutoff_30m)
    else:
        recent_30m_tiers = [
            e.trust_tier for e in active_signal
            if e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_30m
        ]
        baseline_cutoff = cutoff_30m
    if len(recent_30m_tiers) >= BURST_MIN_COUNT:
        mean_h, std_h = _hourly_baseline_7d(active_signal, now=now, cutoff_recent=baseline_cutoff)
        threshold = mean_h + 4.0 * std_h
        if mean_h < 0.5 or len(recent_30m_tiers) > threshold:
            findings.append(AnomalyCandidate(
                place_id=place_id,
                city_slug=city_slug,
                signal_type=signal_type,
                rule_code=AnomalyRuleCode.BURST_VOLUME_SPIKE,
                severity=AnomalySeverity.P1,
                metrics={
                    'count_30m': len(recent_30m_tiers),
                    'baseline_mean_h': round(mean_h, 3),
                    'baseline_std_h': round(std_h, 3),
                    'tier1_count_30m': sum(1 for t in recent_30m_tiers if t == 1),
                    'tier2_count_30m': sum(1 for t in recent_30m_tiers if t == 2),
                    'tier3_count_30m': sum(1 for t in recent_30m_tiers if t == 3),
                },
                freeze_prior_badge=prior_summary is not None,
                freeze_mode='hold_prior',
            ))

    # Rule 4 (P2): LOW_TRUST_COHORT_WAVE — >=4 tier=1 votes on the same place within 1h.
    cutoff_1h = now - timedelta(hours=LOW_TRUST_WINDOW_HOURS)
    if obs_for_place is not None:
        low_trust_count = sum(
            1 for o in obs_for_place
            if o.trust_tier == 1
            and o.observed_utc.astimezone(timezone.utc) >= cutoff_1h
        )
    else:
        low_trust_count = sum(
            1 for e in all_place_events_1h
            if e.place_id == place_id
            and e.status is EventStatus.ACTIVE
            and e.trust_tier == 1
            and e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_1h
        )
    if low_trust_count >= LOW_TRUST_MIN_COUNT:
        findings.append(AnomalyCandidate(
            place_id=place_id,
            city_slug=city_slug,
            signal_type=signal_type,
            rule_code=AnomalyRuleCode.LOW_TRUST_COHORT_WAVE,
            severity=AnomalySeverity.P2,
            metrics={
                'tier1_count_1h': low_trust_count,
                'window_hours': LOW_TRUST_WINDOW_HOURS,
                'auto_quarantined': True,
            },
            auto_quarantine_tier1=True,
        ))

    return findings
