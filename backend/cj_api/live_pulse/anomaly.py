"""Deterministic 4-rule anti-brigade & operational closure anomaly detector for Live Pulse (#2969).

Every anomaly emits strictly numeric/boolean `metrics_json` (zero PII, zero user IDs, zero free text),
matching the PostgreSQL CHECK function `public.cj_lp_valid_anomaly_metrics`.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math

from .aggregator import EventSample, SummarySnapshot, _independent_count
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


@dataclass(frozen=True)
class AnomalyCandidate:
    place_id: str
    city_slug: str
    signal_type: SignalType
    rule_code: AnomalyRuleCode
    severity: AnomalySeverity
    metrics: dict[str, int | float | bool]
    freeze_prior_badge: bool = False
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
    findings: list[AnomalyCandidate] = []

    # Rule 1 (P0): CRITICAL_CLOSURE_ALERT — official-exclusive / top venues with >=2 tier=3 closures in 6h.
    if is_critical_venue and signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED:
        cutoff_6h = now - timedelta(hours=CLOSURE_WINDOW_HOURS)
        t3_closures = [
            e for e in active_signal
            if e.signal_value is SignalValue.UNEXPECTEDLY_CLOSED
            and e.trust_tier == 3
            and e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_6h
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
    if (
        prior_summary is not None
        and prior_summary.badge_state is BadgeState.VERIFIED_CONSENSUS
        and prior_summary.independent_n >= POLARITY_FLIP_MIN_PRIOR_N
        and prior_summary.dominant_value is not None
        and prior_summary.dominant_value in spec.positive_values
        and spec.negative_values
    ):
        cutoff_2h = now - timedelta(hours=POLARITY_FLIP_WINDOW_HOURS)
        recent_neg = [
            e for e in active_signal
            if e.signal_value in spec.negative_values
            and e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_2h
            and e.expires_at > now
        ]
        if len(recent_neg) >= POLARITY_FLIP_MIN_NEGATIVES:
            findings.append(AnomalyCandidate(
                place_id=place_id,
                city_slug=city_slug,
                signal_type=signal_type,
                rule_code=AnomalyRuleCode.POLARITY_FLIP_SHOCK,
                severity=AnomalySeverity.P1,
                metrics={
                    'prior_independent_n': prior_summary.independent_n,
                    'recent_negative_count': len(recent_neg),
                    'window_hours': POLARITY_FLIP_WINDOW_HOURS,
                },
                freeze_prior_badge=True,
            ))

    # Rule 3 (P1): BURST_VOLUME_SPIKE — >=5 votes in 30m exceeding 7d baseline mu_h + 4*sigma_h (or mu_h < 0.5).
    cutoff_30m = now - timedelta(minutes=BURST_WINDOW_MINUTES)
    recent_30m = [
        e for e in active_signal
        if e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_30m
    ]
    if len(recent_30m) >= BURST_MIN_COUNT:
        mean_h, std_h = _hourly_baseline_7d(active_signal, now=now, cutoff_recent=cutoff_30m)
        threshold = mean_h + 4.0 * std_h
        if mean_h < 0.5 or len(recent_30m) > threshold:
            findings.append(AnomalyCandidate(
                place_id=place_id,
                city_slug=city_slug,
                signal_type=signal_type,
                rule_code=AnomalyRuleCode.BURST_VOLUME_SPIKE,
                severity=AnomalySeverity.P1,
                metrics={
                    'count_30m': len(recent_30m),
                    'baseline_mean_h': round(mean_h, 3),
                    'baseline_std_h': round(std_h, 3),
                    'tier1_count_30m': sum(1 for e in recent_30m if e.trust_tier == 1),
                    'tier2_count_30m': sum(1 for e in recent_30m if e.trust_tier == 2),
                    'tier3_count_30m': sum(1 for e in recent_30m if e.trust_tier == 3),
                },
                freeze_prior_badge=prior_summary is not None,
            ))

    # Rule 4 (P2): LOW_TRUST_COHORT_WAVE — >=4 tier=1 votes on the same place within 1h.
    cutoff_1h = now - timedelta(hours=LOW_TRUST_WINDOW_HOURS)
    low_trust_1h = [
        e for e in all_place_events_1h
        if e.place_id == place_id
        and e.status is EventStatus.ACTIVE
        and e.trust_tier == 1
        and e.time_bucket_utc.astimezone(timezone.utc) >= cutoff_1h
    ]
    if len(low_trust_1h) >= LOW_TRUST_MIN_COUNT:
        findings.append(AnomalyCandidate(
            place_id=place_id,
            city_slug=city_slug,
            signal_type=signal_type,
            rule_code=AnomalyRuleCode.LOW_TRUST_COHORT_WAVE,
            severity=AnomalySeverity.P2,
            metrics={
                'tier1_count_1h': len(low_trust_1h),
                'window_hours': LOW_TRUST_WINDOW_HOURS,
                'auto_quarantined': True,
            },
            auto_quarantine_tier1=True,
        ))

    return findings
