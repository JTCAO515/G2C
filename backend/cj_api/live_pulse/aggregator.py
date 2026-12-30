"""Anti-spam exponential time-decay confidence engine, 90% Wilson lower-bound state machine,
and ADR-0018 neutral usability ranking integration for Live Pulse (#2969 / #KB42).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Any
from uuid import UUID

from ..lio_v4.answer_block_v2 import (
    NeutralPlaceCandidate,
    project_neutral_place_candidate,
)
from .taxonomy import (
    SIGNAL_SPECS,
    BadgeState,
    EventStatus,
    SignalType,
    SignalValue,
    place_ref_for,
)

TRUST_TIER_WEIGHTS: dict[int, float] = {
    1: 0.25,
    2: 1.0,
    3: 2.0,
}

WILSON_Z_90: float = 1.645
CONSENSUS_MIN_INDEPENDENT_N: int = 3
SHIELD_MIN_INDEPENDENT_N: int = 6
CONSENSUS_MIN_WEIGHTED_TOTAL: float = 2.5
CONSENSUS_MIN_RATIO_BPS: int = 7500
CONSENSUS_MIN_WILSON_BPS: int = 4200
PUBLIC_EXPORT_MIN_K: int = 5

USABILITY_DELTA_MIN_BPS: int = -400
USABILITY_DELTA_MAX_BPS: int = 300


@dataclass(frozen=True)
class EventSample:
    """Minimal zero-PII event projection used by the aggregation engine."""
    event_id: str
    place_id: str
    city_slug: str
    signal_type: SignalType
    signal_value: SignalValue
    trust_tier: int
    time_bucket_utc: datetime
    expires_at: datetime
    dedupe_hmac: bytes
    device_fp_hmac: bytes
    status: EventStatus = EventStatus.ACTIVE


@dataclass(frozen=True)
class SummarySnapshot:
    """Aggregated confidence & fail-closed badge snapshot for `(place_id, signal_type)`."""
    place_id: str
    place_ref: UUID
    city_slug: str
    signal_type: SignalType
    badge_state: BadgeState
    dominant_value: SignalValue | None
    value_weights: dict[str, float]
    weighted_total: float
    consensus_ratio_bps: int
    wilson_lower_bps: int
    independent_n: int
    independent_n_7d: int
    independent_n_90d: int
    last_bucket_utc: datetime | None
    summary_expires_at: datetime | None
    admin_override_value: SignalValue | None = None
    admin_override_expires_at: datetime | None = None
    admin_shield_until: datetime | None = None

    @property
    def verified_this_week(self) -> bool:
        return (
            self.badge_state is BadgeState.VERIFIED_CONSENSUS
            and self.independent_n_7d >= CONSENSUS_MIN_INDEPENDENT_N
        )

    def is_active_at(self, now_utc: datetime) -> bool:
        now = now_utc.astimezone(timezone.utc)
        if self.badge_state is BadgeState.INSUFFICIENT_DATA:
            return False
        if self.badge_state is BadgeState.ADMIN_OVERRIDE_LOCKED:
            return (
                self.admin_override_value is not None
                and self.admin_override_expires_at is not None
                and self.admin_override_expires_at > now
            )
        return self.summary_expires_at is not None and self.summary_expires_at > now


def wilson_lower_bound(successes: int, trials: int, z: float = WILSON_Z_90) -> float:
    """Compute one-sided Wilson score lower bound (90% default, z=1.645)."""
    if trials <= 0 or successes <= 0:
        return 0.0
    if successes > trials:
        successes = trials
    n = float(trials)
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = p + z2 / (2.0 * n)
    margin = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)
    return max(0.0, min(1.0, (center - margin) / denom))


def time_decay_weight(
    age_seconds: float,
    half_life_seconds: int,
    hard_ttl_seconds: int,
) -> float:
    """Exponential decay `2^(-dt / t_half)` with exact hard-TTL cutoff to `0.0`."""
    if age_seconds > hard_ttl_seconds:
        return 0.0
    dt = max(0.0, age_seconds)
    return math.pow(2.0, -dt / float(half_life_seconds))


def _bucket_midpoint(granularity: str, bucket_utc: datetime) -> datetime:
    if granularity == '15m':
        return bucket_utc + timedelta(minutes=7, seconds=30)
    if granularity == '1h':
        return bucket_utc + timedelta(minutes=30)
    return bucket_utc + timedelta(hours=12)


def _independent_count(events: Sequence[EventSample]) -> int:
    """Count distinct active `tier >= 2` travelers as min(distinct dedupe_hmac, distinct device_fp_hmac)."""
    if not events:
        return 0
    dedupes = {e.dedupe_hmac for e in events}
    devices = {e.device_fp_hmac for e in events}
    return min(len(dedupes), len(devices))


def aggregate_events(
    *,
    place_id: str,
    city_slug: str,
    signal_type: SignalType,
    events: Sequence[EventSample],
    now_utc: datetime,
    admin_override_value: SignalValue | None = None,
    admin_override_expires_at: datetime | None = None,
    admin_shield_until: datetime | None = None,
    freeze_prior_summary: SummarySnapshot | None = None,
    freeze_mode: str = 'caution_mixed',
) -> SummarySnapshot:
    """Deterministically aggregate active unexpired events into a Fail-Closed `SummarySnapshot`."""
    if now_utc.tzinfo is None:
        raise ValueError('timezone-aware UTC datetime required')
    now = now_utc.astimezone(timezone.utc)
    spec = SIGNAL_SPECS[signal_type]
    place_ref = place_ref_for(place_id)

    # Filter strictly to active, non-expired events for this exact (place_id, signal_type).
    valid: list[EventSample] = [
        e for e in events
        if e.place_id == place_id
        and e.signal_type is signal_type
        and e.status is EventStatus.ACTIVE
        and e.expires_at > now
    ]

    # Compute decayed weights per closed signal value and keep ONLY non-decayed live events
    # (so e.g. 72h-expired `gate_friction` never pollutes 45d `passport_gate_smooth` N_ind / Wilson).
    value_weights: dict[SignalValue, float] = {}
    live_events: list[EventSample] = []
    last_bucket: datetime | None = None
    max_expires: datetime | None = None

    for ev in valid:
        is_alert_val = ev.signal_value in spec.alert_values
        half_life = (
            spec.alert_half_life_seconds
            if (is_alert_val and spec.alert_half_life_seconds is not None)
            else spec.half_life_seconds
        )
        hard_ttl = (
            spec.alert_ttl_seconds
            if (is_alert_val and spec.alert_ttl_seconds is not None)
            else spec.hard_ttl_seconds
        )
        tb = ev.time_bucket_utc.astimezone(timezone.utc)
        midpoint = _bucket_midpoint(spec.bucket_granularity, tb)
        age = max(0.0, (now - midpoint).total_seconds())
        w_time = time_decay_weight(age, half_life, hard_ttl)
        if w_time <= 0.0:
            continue
        w_trust = TRUST_TIER_WEIGHTS.get(ev.trust_tier, 0.0)
        weight = w_trust * w_time
        if weight <= 0.0:
            continue
        live_events.append(ev)
        value_weights[ev.signal_value] = value_weights.get(ev.signal_value, 0.0) + weight
        if last_bucket is None or tb > last_bucket:
            last_bucket = tb
        effective_exp = min(ev.expires_at.astimezone(timezone.utc), tb + timedelta(seconds=hard_ttl))
        if max_expires is None or effective_exp > max_expires:
            max_expires = effective_exp

    # Independent traveler counts (strictly non-decayed events with trust_tier >= 2; tier=1 NEVER affects N_ind).
    shield_active = admin_shield_until is not None and admin_shield_until > now
    min_tier_for_consensus = 3 if shield_active else 2
    trusted_all = [e for e in live_events if e.trust_tier >= min_tier_for_consensus]
    trusted_std = [e for e in live_events if e.trust_tier >= 2]
    ind_n = _independent_count(trusted_all)
    ind_n_7d = _independent_count([e for e in trusted_std if (now - e.time_bucket_utc.astimezone(timezone.utc)) <= timedelta(days=7)])
    ind_n_90d = _independent_count([e for e in trusted_std if (now - e.time_bucket_utc.astimezone(timezone.utc)) <= timedelta(days=90)])

    # Active admin override takes top precedence.
    if admin_override_value is not None and admin_override_expires_at is not None and admin_override_expires_at > now:
        rounded = {k.value: round(v, 3) for k, v in sorted(value_weights.items(), key=lambda kv: kv[0].value)}
        total_w = round(sum(value_weights.values()), 3)
        return SummarySnapshot(
            place_id=place_id,
            place_ref=place_ref,
            city_slug=city_slug,
            signal_type=signal_type,
            badge_state=BadgeState.ADMIN_OVERRIDE_LOCKED,
            dominant_value=admin_override_value,
            value_weights=rounded,
            weighted_total=total_w,
            consensus_ratio_bps=10000,
            wilson_lower_bps=10000,
            independent_n=ind_n,
            independent_n_7d=ind_n_7d,
            independent_n_90d=ind_n_90d,
            last_bucket_utc=last_bucket,
            summary_expires_at=admin_override_expires_at,
            admin_override_value=admin_override_value,
            admin_override_expires_at=admin_override_expires_at,
            admin_shield_until=admin_shield_until,
        )

    total_weight = sum(value_weights.values())
    if total_weight <= 0.0 or not value_weights:
        return SummarySnapshot(
            place_id=place_id,
            place_ref=place_ref,
            city_slug=city_slug,
            signal_type=signal_type,
            badge_state=BadgeState.INSUFFICIENT_DATA,
            dominant_value=None,
            value_weights={},
            weighted_total=0.0,
            consensus_ratio_bps=0,
            wilson_lower_bps=0,
            independent_n=0,
            independent_n_7d=0,
            independent_n_90d=0,
            last_bucket_utc=None,
            summary_expires_at=None,
            admin_shield_until=admin_shield_until,
        )

    # Deterministic tie-break by value name after descending weight.
    dominant_value = sorted(value_weights.items(), key=lambda kv: (-kv[1], kv[0].value))[0][0]
    ratio = value_weights[dominant_value] / total_weight
    consensus_ratio_bps = max(0, min(10000, int(round(ratio * 10000))))

    supporting_trusted = [e for e in trusted_all if e.signal_value is dominant_value]
    k_support = _independent_count(supporting_trusted)
    wilson_lb = wilson_lower_bound(k_support, ind_n)
    wilson_lower_bps = max(0, min(10000, int(round(wilson_lb * 10000))))

    rounded_weights = {k.value: round(v, 3) for k, v in sorted(value_weights.items(), key=lambda kv: kv[0].value)}
    weighted_total = round(total_weight, 3)

    # State 2: High-severity operational caution alert (venue_unexpectedly_closed / gate_friction).
    if spec.alert_values:
        alert_weight = sum(value_weights.get(av, 0.0) for av in spec.alert_values)
        alert_share = alert_weight / total_weight
        recent_6h_t3_alert = [
            e for e in live_events
            if e.signal_value in spec.alert_values
            and e.trust_tier == 3
            and (now - e.time_bucket_utc.astimezone(timezone.utc)) <= timedelta(hours=6)
        ]
        all_t2_alert = [e for e in live_events if e.signal_value in spec.alert_values and e.trust_tier >= 2]
        if (
            (_independent_count(recent_6h_t3_alert) >= 2 or _independent_count(all_t2_alert) >= 3)
            and alert_share >= 0.50
        ):
            alert_dom = sorted(spec.alert_values, key=lambda av: (-value_weights.get(av, 0.0), av.value))[0]
            alert_ratio_bps = max(0, min(10000, int(round(alert_share * 10000))))
            return SummarySnapshot(
                place_id=place_id,
                place_ref=place_ref,
                city_slug=city_slug,
                signal_type=signal_type,
                badge_state=BadgeState.ALERT_CAUTION,
                dominant_value=alert_dom,
                value_weights=rounded_weights,
                weighted_total=weighted_total,
                consensus_ratio_bps=alert_ratio_bps,
                wilson_lower_bps=wilson_lower_bps,
                independent_n=ind_n,
                independent_n_7d=ind_n_7d,
                independent_n_90d=ind_n_90d,
                last_bucket_utc=last_bucket,
                summary_expires_at=max_expires,
                admin_shield_until=admin_shield_until,
            )

    min_n = SHIELD_MIN_INDEPENDENT_N if shield_active else CONSENSUS_MIN_INDEPENDENT_N

    # Anomaly freeze guard (Spec §4.5):
    # - `caution_mixed` (POLARITY_FLIP_SHOCK): freeze previously verified positive badge at MIXED_SIGNAL
    #   holding the prior dominant value so opposing bursts cannot flip a venue negative before ops review.
    # - `hold_prior` (BURST_VOLUME_SPIKE): freeze state transitions (hold prior VERIFIED_CONSENSUS when
    #   still above DB consensus floor, else hold at MIXED_SIGNAL with prior value; block promotions from
    #   INSUFFICIENT_DATA while ops reviews the burst).
    if freeze_prior_summary is not None:
        if (
            freeze_mode == 'caution_mixed'
            and freeze_prior_summary.badge_state in (BadgeState.VERIFIED_CONSENSUS, BadgeState.MIXED_SIGNAL)
            and freeze_prior_summary.dominant_value is not None
        ):
            return SummarySnapshot(
                place_id=place_id,
                place_ref=place_ref,
                city_slug=city_slug,
                signal_type=signal_type,
                badge_state=BadgeState.MIXED_SIGNAL,
                dominant_value=freeze_prior_summary.dominant_value,
                value_weights=rounded_weights,
                weighted_total=weighted_total,
                consensus_ratio_bps=consensus_ratio_bps,
                wilson_lower_bps=wilson_lower_bps,
                independent_n=ind_n,
                independent_n_7d=ind_n_7d,
                independent_n_90d=ind_n_90d,
                last_bucket_utc=last_bucket,
                summary_expires_at=max_expires,
                admin_shield_until=admin_shield_until,
            )
        if freeze_mode == 'hold_prior':
            if freeze_prior_summary.badge_state is BadgeState.VERIFIED_CONSENSUS:
                still_verified = (
                    dominant_value is freeze_prior_summary.dominant_value
                    and ind_n >= min_n
                    and weighted_total >= CONSENSUS_MIN_WEIGHTED_TOTAL
                    and consensus_ratio_bps >= CONSENSUS_MIN_RATIO_BPS
                    and wilson_lower_bps >= CONSENSUS_MIN_WILSON_BPS
                )
                held_state = BadgeState.VERIFIED_CONSENSUS if still_verified else BadgeState.MIXED_SIGNAL
                return SummarySnapshot(
                    place_id=place_id,
                    place_ref=place_ref,
                    city_slug=city_slug,
                    signal_type=signal_type,
                    badge_state=held_state,
                    dominant_value=freeze_prior_summary.dominant_value,
                    value_weights=rounded_weights,
                    weighted_total=weighted_total,
                    consensus_ratio_bps=consensus_ratio_bps,
                    wilson_lower_bps=wilson_lower_bps,
                    independent_n=ind_n,
                    independent_n_7d=ind_n_7d,
                    independent_n_90d=ind_n_90d,
                    last_bucket_utc=last_bucket,
                    summary_expires_at=max_expires,
                    admin_shield_until=admin_shield_until,
                )
            if freeze_prior_summary.badge_state is BadgeState.INSUFFICIENT_DATA:
                return SummarySnapshot(
                    place_id=place_id,
                    place_ref=place_ref,
                    city_slug=city_slug,
                    signal_type=signal_type,
                    badge_state=BadgeState.INSUFFICIENT_DATA,
                    dominant_value=None,
                    value_weights=rounded_weights,
                    weighted_total=weighted_total,
                    consensus_ratio_bps=consensus_ratio_bps,
                    wilson_lower_bps=wilson_lower_bps,
                    independent_n=ind_n,
                    independent_n_7d=ind_n_7d,
                    independent_n_90d=ind_n_90d,
                    last_bucket_utc=last_bucket,
                    summary_expires_at=max_expires,
                    admin_shield_until=admin_shield_until,
                )
            if freeze_prior_summary.badge_state is BadgeState.MIXED_SIGNAL:
                return SummarySnapshot(
                    place_id=place_id,
                    place_ref=place_ref,
                    city_slug=city_slug,
                    signal_type=signal_type,
                    badge_state=BadgeState.MIXED_SIGNAL,
                    dominant_value=freeze_prior_summary.dominant_value,
                    value_weights=rounded_weights,
                    weighted_total=weighted_total,
                    consensus_ratio_bps=consensus_ratio_bps,
                    wilson_lower_bps=wilson_lower_bps,
                    independent_n=ind_n,
                    independent_n_7d=ind_n_7d,
                    independent_n_90d=ind_n_90d,
                    last_bucket_utc=last_bucket,
                    summary_expires_at=max_expires,
                    admin_shield_until=admin_shield_until,
                )

    # State 3: Verified consensus (strict fail-closed gate: N>=3 [or 6 under shield], W>=2.5, R>=75%, Wilson>=42%).
    if (
        ind_n >= min_n
        and weighted_total >= CONSENSUS_MIN_WEIGHTED_TOTAL
        and consensus_ratio_bps >= CONSENSUS_MIN_RATIO_BPS
        and wilson_lower_bps >= CONSENSUS_MIN_WILSON_BPS
    ):
        return SummarySnapshot(
            place_id=place_id,
            place_ref=place_ref,
            city_slug=city_slug,
            signal_type=signal_type,
            badge_state=BadgeState.VERIFIED_CONSENSUS,
            dominant_value=dominant_value,
            value_weights=rounded_weights,
            weighted_total=weighted_total,
            consensus_ratio_bps=consensus_ratio_bps,
            wilson_lower_bps=wilson_lower_bps,
            independent_n=ind_n,
            independent_n_7d=ind_n_7d,
            independent_n_90d=ind_n_90d,
            last_bucket_utc=last_bucket,
            summary_expires_at=max_expires,
            admin_shield_until=admin_shield_until,
        )

    # State 4: Mixed signal (enough independent samples, but below consensus/Wilson floor).
    if ind_n >= CONSENSUS_MIN_INDEPENDENT_N:
        return SummarySnapshot(
            place_id=place_id,
            place_ref=place_ref,
            city_slug=city_slug,
            signal_type=signal_type,
            badge_state=BadgeState.MIXED_SIGNAL,
            dominant_value=dominant_value,
            value_weights=rounded_weights,
            weighted_total=weighted_total,
            consensus_ratio_bps=consensus_ratio_bps,
            wilson_lower_bps=wilson_lower_bps,
            independent_n=ind_n,
            independent_n_7d=ind_n_7d,
            independent_n_90d=ind_n_90d,
            last_bucket_utc=last_bucket,
            summary_expires_at=max_expires,
            admin_shield_until=admin_shield_until,
        )

    # State 5: Default Fail-Closed insufficient_data (never falsely badges 1-2 votes).
    return SummarySnapshot(
        place_id=place_id,
        place_ref=place_ref,
        city_slug=city_slug,
        signal_type=signal_type,
        badge_state=BadgeState.INSUFFICIENT_DATA,
        dominant_value=None,
        value_weights=rounded_weights,
        weighted_total=weighted_total,
        consensus_ratio_bps=consensus_ratio_bps,
        wilson_lower_bps=wilson_lower_bps,
        independent_n=ind_n,
        independent_n_7d=ind_n_7d,
        independent_n_90d=ind_n_90d,
        last_bucket_utc=last_bucket,
        summary_expires_at=max_expires,
        admin_shield_until=admin_shield_until,
    )


# ---------------------------------------------------------------------------
# ADR-0018 Commercial-Neutral Live Usability Weighting (clamped [-400, +300] bps)
# ---------------------------------------------------------------------------

def compute_live_usability_adjustment(
    summaries: Sequence[SummarySnapshot],
    *,
    category: str = 'attraction',
    locale: str = 'en',
    immediate_visit: bool = False,
    now_utc: datetime | None = None,
) -> tuple[bool, int]:
    """Compute `(live_closed_alert, live_usability_delta_bps)` strictly from real traveler usability.

    Invariants (Spec §5.2):
    - Zero commission, margin, or partner-priority inputs.
    - `insufficient_data` and expired signals contribute exact `(False, 0)`.
    - `wifi_or_signal_dead_zone` NEVER penalizes rank (`0` bps — only shows offline ShowCard hint).
    - `queue_band` ONLY adjusts rank for `immediate_visit=True` (never future-day itineraries).
    - Delta is strictly clamped to `[-400, +300]` bps.
    """
    now = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    lang = locale.split('-', 1)[0].lower() if isinstance(locale, str) else 'en'
    closed_alert = False
    delta = 0

    for summary in summaries:
        if not summary.is_active_at(now):
            continue
        state = summary.badge_state
        val = summary.dominant_value
        if val is None:
            continue

        if summary.signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED:
            if (
                state in (BadgeState.ALERT_CAUTION, BadgeState.ADMIN_OVERRIDE_LOCKED)
                and val is SignalValue.UNEXPECTEDLY_CLOSED
            ):
                closed_alert = True

        elif summary.signal_type is SignalType.FOREIGN_CARD_OK and state is BadgeState.VERIFIED_CONSENSUS:
            if category in ('food', 'shopping', 'experience', 'hotel'):
                if val is SignalValue.CARD_OK:
                    delta += 150
                elif val is SignalValue.ALIPAY_WECHAT_ONLY and category in ('food', 'shopping'):
                    delta += 40
                elif val is SignalValue.CARD_FAILED and category in ('food', 'shopping'):
                    delta -= 100

        elif summary.signal_type is SignalType.ENGLISH_MENU_AVAILABLE and state is BadgeState.VERIFIED_CONSENSUS:
            if category == 'food' and lang != 'zh' and val is SignalValue.AVAILABLE:
                delta += 100

        elif summary.signal_type is SignalType.PASSPORT_GATE_SMOOTH:
            if category in ('attraction', 'hub'):
                if state is BadgeState.VERIFIED_CONSENSUS and val is SignalValue.DIRECT_SCAN_OK:
                    delta += 100
                elif immediate_visit and state is BadgeState.ALERT_CAUTION and val is SignalValue.GATE_FRICTION:
                    delta -= 150

        elif summary.signal_type is SignalType.QUEUE_BAND and immediate_visit and state is BadgeState.VERIFIED_CONSENSUS:
            if val is SignalValue.LT_15M:
                delta += 50
            elif val is SignalValue.GT_45M:
                delta -= 200

        # wifi_or_signal_dead_zone intentionally contributes 0 bps (never down-ranks venues).

    clamped = max(USABILITY_DELTA_MIN_BPS, min(USABILITY_DELTA_MAX_BPS, delta))
    return closed_alert, clamped


def rank_places_with_live_pulse(
    candidates: Sequence[NeutralPlaceCandidate | Mapping[str, Any]],
    summaries_by_place: Mapping[str, Sequence[SummarySnapshot]],
    *,
    category_by_place: Mapping[str, str] | None = None,
    locale: str = 'en',
    immediate_visit: bool = False,
    now_utc: datetime | None = None,
) -> tuple[NeutralPlaceCandidate, ...]:
    """Deterministic traveler-centric ranking with Live Pulse usability adjustments & zero revenue bias.

    Preserves all 3 Spec §5.2 invariants:
    1. Official-only priority (`is_official`) strictly outranks commercial alternatives.
    2. 100% invariant under arbitrary commission/margin/partner-priority permutations.
    3. Zero perturbation on `insufficient_data` or expired signals.
    """
    projected = [project_neutral_place_candidate(c)[0] for c in candidates]
    cats = category_by_place or {}

    def _sort_key(cand: NeutralPlaceCandidate) -> tuple[int, int, int, int, int, int, str]:
        closed_alert, delta_bps = compute_live_usability_adjustment(
            summaries_by_place.get(cand.place_id, ()),
            category=cats.get(cand.place_id, 'attraction'),
            locale=locale,
            immediate_visit=immediate_visit,
            now_utc=now_utc,
        )
        effective_available = cand.available and not closed_alert
        effective_fit = cand.traveler_fit_bps + delta_bps
        return (
            0 if cand.matches_intent else 1,
            0 if effective_available else 1,
            0 if cand.is_official else 1,
            0 if cand.verified else 1,
            -effective_fit,
            cand.distance_meters,
            cand.place_id,
        )

    return tuple(sorted(projected, key=_sort_key))
