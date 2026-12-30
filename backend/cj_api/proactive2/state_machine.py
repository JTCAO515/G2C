"""Sub-day micro-state machine, event lifecycle, quiet hours, frequency caps & one-tap mute.

All clock calculations use `Asia/Shanghai` (UTC+8, no DST) unless a user explicitly configures
an alternate quiet-hours timezone. Strictly deterministic and side-effect free.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal, Mapping
from zoneinfo import ZoneInfo

from .registry import ALL_SCENARIO_IDS, PriorityLevel, ReminderLevel, SCENARIO_REGISTRY, ScenarioID

BEIJING_TZ = ZoneInfo('Asia/Shanghai')

MicroState = Literal[
    'pre_trip_ticket_window',
    'pre_visit_48h_audit',
    'inbound_delay_midnight',
    'landing_first_hour',
    'in_trip_active_day',
    'pre_hsr_t45',
    'checkout_eve_20',
    'transit_240h_exit_window',
    'departure_t12',
    'idle',
]

EventState = Literal[
    'CANDIDATE',
    'SUPPRESSED_MUTED',
    'SUPPRESSED_QUIET',
    'SUPPRESSED_CAP',
    'DISPATCH_PENDING',
    'DISPATCHED',
    'FAILED_RETRYABLE',
    'DEAD_LETTER',
    'ACTIONED',
    'DISMISSED',
    'EXPIRED',
]

DeliveryChannel = Literal[
    'apns_alert',
    'apns_live_start',
    'apns_live_update',
    'apns_live_end',
    'in_app_only',
]

VALID_STATE_TRANSITIONS: Mapping[EventState, frozenset[EventState]] = {
    'CANDIDATE': frozenset(('SUPPRESSED_MUTED', 'SUPPRESSED_QUIET', 'SUPPRESSED_CAP', 'DISPATCH_PENDING', 'EXPIRED')),
    'SUPPRESSED_QUIET': frozenset(('DISPATCH_PENDING', 'EXPIRED', 'SUPPRESSED_MUTED')),
    'SUPPRESSED_MUTED': frozenset(),
    'SUPPRESSED_CAP': frozenset(('EXPIRED',)),
    'DISPATCH_PENDING': frozenset((
        'DISPATCHED', 'FAILED_RETRYABLE', 'DEAD_LETTER', 'EXPIRED',
        'SUPPRESSED_MUTED', 'SUPPRESSED_QUIET', 'SUPPRESSED_CAP',
    )),
    'FAILED_RETRYABLE': frozenset(('DISPATCH_PENDING', 'DEAD_LETTER', 'EXPIRED')),
    'DISPATCHED': frozenset(('ACTIONED', 'DISMISSED', 'EXPIRED')),
    'DEAD_LETTER': frozenset(),
    'ACTIONED': frozenset(),
    'DISMISSED': frozenset(),
    'EXPIRED': frozenset(),
}

DAILY_HARD_CAP_ALL = 6
DAILY_CAP_P2_P3 = 4
DAILY_CAP_P3 = 1
HOURLY_CAP_P2_P3 = 1
NEGATIVE_FEEDBACK_DISMISS_THRESHOLD = 2
NEGATIVE_FEEDBACK_COOLDOWN_HOURS = 72
MAX_RETRY_ATTEMPTS = 3


class InvalidTransitionError(ValueError):
    """Raised when an event attempts an illegal lifecycle transition."""


def ensure_beijing_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=BEIJING_TZ)
    return dt.astimezone(BEIJING_TZ)


def assert_valid_transition(current: EventState, target: EventState) -> None:
    if target not in VALID_STATE_TRANSITIONS[current]:
        raise InvalidTransitionError(f'illegal proactive event transition: {current} -> {target}')


@dataclass(frozen=True)
class SubDayContext:
    """Normalized sub-day context used to derive active Proactive 2.0 micro-states."""

    now: datetime
    trip_phase: Literal['before_trip', 'arrival_day', 'in_china', 'departure_day', 'ended']
    has_ticket_window_24h: bool = False
    has_visit_48h_audit: bool = False
    has_midnight_flight_delay: bool = False
    minutes_since_landing: int | None = None
    minutes_to_hsr_departure: int | None = None
    is_checkout_tomorrow: bool = False
    transit_240h_remaining_hours: float | None = None
    hours_to_international_departure: float | None = None
    has_outdoor_stop_within_2h: bool = False
    has_active_esim: bool = False


def derive_micro_states(ctx: SubDayContext) -> tuple[MicroState, ...]:
    """Deterministically derive all active sub-day micro-states in `Asia/Shanghai`."""
    if ctx.trip_phase == 'ended':
        return ('idle',)

    now_bj = ensure_beijing_dt(ctx.now)
    states: list[MicroState] = []

    if ctx.has_ticket_window_24h:
        states.append('pre_trip_ticket_window')
    if ctx.has_visit_48h_audit:
        states.append('pre_visit_48h_audit')
    if ctx.has_midnight_flight_delay:
        states.append('inbound_delay_midnight')
    if (
        ctx.trip_phase in ('arrival_day', 'in_china')
        and ctx.minutes_since_landing is not None
        and 0 <= ctx.minutes_since_landing <= 60
    ):
        states.append('landing_first_hour')
    if (
        ctx.minutes_to_hsr_departure is not None
        and 5 <= ctx.minutes_to_hsr_departure <= 50
    ):
        states.append('pre_hsr_t45')
    if (
        ctx.trip_phase in ('arrival_day', 'in_china')
        and ctx.is_checkout_tomorrow
        and (now_bj.hour, now_bj.minute) >= (20, 0)
        and (now_bj.hour, now_bj.minute) < (22, 0)
    ):
        states.append('checkout_eve_20')
    if (
        ctx.transit_240h_remaining_hours is not None
        and 0 < ctx.transit_240h_remaining_hours <= 24.5
    ):
        states.append('transit_240h_exit_window')
    if (
        ctx.hours_to_international_departure is not None
        and 10.0 <= ctx.hours_to_international_departure <= 14.0
    ):
        states.append('departure_t12')
    if (
        ctx.trip_phase in ('arrival_day', 'in_china', 'departure_day')
        and (7, 30) <= (now_bj.hour, now_bj.minute) <= (21, 0)
        and (ctx.has_outdoor_stop_within_2h or ctx.has_active_esim)
    ):
        states.append('in_trip_active_day')

    return tuple(states) if states else ('idle',)


@dataclass(frozen=True)
class UserProactivePreferences:
    """Per-account Proactive 2.0 preference snapshot (fail-closed defaults)."""

    scope: str
    remote_push_enabled: bool = False
    live_activity_push_enabled: bool = False
    all_push_paused: bool = False
    quiet_start_min: int = 22 * 60   # 22:00
    quiet_end_min: int = 7 * 60 + 30  # 07:30
    quiet_tz: str = 'Asia/Shanghai'
    scenario_levels: Mapping[ScenarioID, ReminderLevel] = field(default_factory=dict)
    muted_scenarios: frozenset[ScenarioID] = frozenset()

    def level_for(self, scenario_id: ScenarioID) -> ReminderLevel:
        if scenario_id in self.muted_scenarios:
            return 'off'
        if scenario_id in self.scenario_levels:
            return self.scenario_levels[scenario_id]
        return SCENARIO_REGISTRY[scenario_id].default_level

    def is_muted(self, scenario_id: ScenarioID) -> bool:
        return self.level_for(scenario_id) == 'off'

    def allows_remote_push(self, scenario_id: ScenarioID) -> bool:
        if self.all_push_paused or not self.remote_push_enabled:
            return False
        return self.level_for(scenario_id) == 'inAppAndNotify'

    def allows_live_activity_push(self, scenario_id: ScenarioID) -> bool:
        if self.all_push_paused or not self.live_activity_push_enabled:
            return False
        return self.level_for(scenario_id) == 'inAppAndNotify'

    def with_muted_scenario(self, scenario_id: ScenarioID) -> 'UserProactivePreferences':
        next_levels = dict(self.scenario_levels)
        next_levels[scenario_id] = 'off'
        return UserProactivePreferences(
            scope=self.scope,
            remote_push_enabled=self.remote_push_enabled,
            live_activity_push_enabled=self.live_activity_push_enabled,
            all_push_paused=self.all_push_paused,
            quiet_start_min=self.quiet_start_min,
            quiet_end_min=self.quiet_end_min,
            quiet_tz=self.quiet_tz,
            scenario_levels=next_levels,
            muted_scenarios=self.muted_scenarios | {scenario_id},
        )

    def muted_header_tokens(self) -> tuple[str, ...]:
        """Return deterministic `X-Lio-Muted-Reminders` tokens for muted scenarios."""
        return tuple(
            SCENARIO_REGISTRY[sid].kind
            for sid in ALL_SCENARIO_IDS
            if self.is_muted(sid)
        )


def _resolve_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return BEIJING_TZ


def is_in_quiet_hours(now: datetime, prefs: UserProactivePreferences) -> bool:
    """Return True if `now` falls inside the user's configured quiet window."""
    local_dt = ensure_beijing_dt(now).astimezone(_resolve_tz(prefs.quiet_tz))
    minute_of_day = local_dt.hour * 60 + local_dt.minute
    start, end = prefs.quiet_start_min, prefs.quiet_end_min
    if start == end:
        return False
    if start < end:
        return start <= minute_of_day < end
    # Overnight window (e.g., 22:00..07:30)
    return minute_of_day >= start or minute_of_day < end


def next_quiet_end(now: datetime, prefs: UserProactivePreferences) -> datetime:
    """Return the next timestamp in `Asia/Shanghai` when quiet hours end."""
    tz = _resolve_tz(prefs.quiet_tz)
    local_dt = ensure_beijing_dt(now).astimezone(tz)
    end_h, end_m = divmod(prefs.quiet_end_min, 60)
    candidate = local_dt.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if candidate <= local_dt:
        candidate = candidate + timedelta(days=1)
    return candidate.astimezone(BEIJING_TZ)


@dataclass(frozen=True)
class DispatchHistoryRecord:
    scenario_id: ScenarioID
    priority: PriorityLevel
    dedupe_key: str
    dispatched_at: datetime
    delivery_channel: DeliveryChannel = 'apns_alert'
    feedback_action: Literal['actioned', 'dismissed', 'muted_kind'] | None = None
    feedback_at: datetime | None = None


@dataclass(frozen=True)
class GateDecision:
    state: EventState
    delivery_channel: DeliveryChannel
    scheduled_at: datetime
    reason: str
    suggest_in_app_downgrade: bool = False


def evaluate_delivery_gate(
    *,
    scenario_id: ScenarioID,
    priority: PriorityLevel,
    dedupe_key: str,
    requested_channel: DeliveryChannel,
    now: datetime,
    expires_at: datetime,
    prefs: UserProactivePreferences,
    history: tuple[DispatchHistoryRecord, ...] = (),
    bypass_quiet_override: bool | None = None,
) -> GateDecision:
    """Apply mute, quiet hours, daily/hourly frequency caps, deduplication & 72h dismiss cooldown."""
    now_bj = ensure_beijing_dt(now)
    exp_bj = ensure_beijing_dt(expires_at)
    spec = SCENARIO_REGISTRY[scenario_id]

    if now_bj >= exp_bj:
        return GateDecision(state='EXPIRED', delivery_channel='in_app_only', scheduled_at=now_bj, reason='already_expired')

    # Idempotency check across prior events for same dedupe_key
    if any(rec.dedupe_key == dedupe_key for rec in history):
        return GateDecision(state='SUPPRESSED_CAP', delivery_channel='in_app_only', scheduled_at=now_bj, reason='duplicate_dedupe_key')

    # 1. Mute / preference gate (P0 crisis is never paywalled, still respects explicit off for non-P0)
    if priority != 'P0' and prefs.is_muted(scenario_id):
        return GateDecision(state='SUPPRESSED_MUTED', delivery_channel='in_app_only', scheduled_at=now_bj, reason='scenario_muted')

    level = prefs.level_for(scenario_id)
    if requested_channel == 'in_app_only' or level == 'inApp':
        return GateDecision(state='DISPATCH_PENDING', delivery_channel='in_app_only', scheduled_at=now_bj, reason='in_app_only_level')

    is_live_channel = requested_channel in ('apns_live_start', 'apns_live_update', 'apns_live_end')
    if is_live_channel:
        if not prefs.allows_live_activity_push(scenario_id):
            return GateDecision(state='DISPATCH_PENDING', delivery_channel='in_app_only', scheduled_at=now_bj, reason='live_push_not_opted_in')
    elif requested_channel == 'apns_alert':
        if not prefs.allows_remote_push(scenario_id):
            return GateDecision(state='DISPATCH_PENDING', delivery_channel='in_app_only', scheduled_at=now_bj, reason='remote_push_not_opted_in')

    # 2. Negative feedback 72h cooldown for P2/P3 (breaks on any non-dismissed record, including None)
    suggest_downgrade = False
    if priority in ('P2', 'P3'):
        same_scenario = sorted(
            (r for r in history if r.scenario_id == scenario_id),
            key=lambda r: ensure_beijing_dt(r.dispatched_at),
            reverse=True,
        )
        consecutive_dismisses = 0
        latest_dismiss_at: datetime | None = None
        for rec in same_scenario:
            if rec.feedback_action == 'dismissed':
                consecutive_dismisses += 1
                if latest_dismiss_at is None:
                    latest_dismiss_at = ensure_beijing_dt(rec.feedback_at or rec.dispatched_at)
            else:
                break
        if consecutive_dismisses >= NEGATIVE_FEEDBACK_DISMISS_THRESHOLD and latest_dismiss_at is not None:
            cooldown_until = latest_dismiss_at + timedelta(hours=NEGATIVE_FEEDBACK_COOLDOWN_HOURS)
            if now_bj < cooldown_until:
                return GateDecision(
                    state='SUPPRESSED_CAP',
                    delivery_channel='in_app_only',
                    scheduled_at=now_bj,
                    reason='negative_feedback_72h_cooldown',
                    suggest_in_app_downgrade=True,
                )
            suggest_downgrade = True

    # 3. Quiet hours check
    bypass_quiet = spec.bypass_quiet_hours if bypass_quiet_override is None else bypass_quiet_override
    if priority != 'P0' and not bypass_quiet and is_in_quiet_hours(now_bj, prefs):
        deferred = next_quiet_end(now_bj, prefs)
        if deferred >= exp_bj:
            return GateDecision(
                state='EXPIRED',
                delivery_channel='in_app_only',
                scheduled_at=deferred,
                reason='quiet_deferral_past_expiry',
                suggest_in_app_downgrade=suggest_downgrade,
            )
        return GateDecision(
            state='SUPPRESSED_QUIET',
            delivery_channel=requested_channel,
            scheduled_at=deferred,
            reason='deferred_until_quiet_end',
            suggest_in_app_downgrade=suggest_downgrade,
        )

    # 4. Daily & rolling 60m frequency caps (remote push channels only; P0 crisis exempt from daily cap)
    remote_history = [r for r in history if r.delivery_channel != 'in_app_only']
    today_bj = now_bj.date()
    today_pushes = [r for r in remote_history if ensure_beijing_dt(r.dispatched_at).date() == today_bj]
    if priority != 'P0' and len(today_pushes) >= DAILY_HARD_CAP_ALL:
        return GateDecision(
            state='SUPPRESSED_CAP',
            delivery_channel='in_app_only',
            scheduled_at=now_bj,
            reason='daily_hard_cap_6_reached',
            suggest_in_app_downgrade=suggest_downgrade,
        )

    if priority in ('P2', 'P3'):
        today_p23 = [r for r in today_pushes if r.priority in ('P2', 'P3')]
        if len(today_p23) >= DAILY_CAP_P2_P3:
            return GateDecision(
                state='SUPPRESSED_CAP',
                delivery_channel='in_app_only',
                scheduled_at=now_bj,
                reason='daily_p2_p3_cap_4_reached',
                suggest_in_app_downgrade=suggest_downgrade,
            )
        if priority == 'P3':
            today_p3 = [r for r in today_pushes if r.priority == 'P3']
            if len(today_p3) >= DAILY_CAP_P3:
                return GateDecision(
                    state='SUPPRESSED_CAP',
                    delivery_channel='in_app_only',
                    scheduled_at=now_bj,
                    reason='daily_p3_cap_1_reached',
                    suggest_in_app_downgrade=suggest_downgrade,
                )
        one_hour_ago = now_bj - timedelta(minutes=60)
        recent_p23 = [
            r for r in remote_history
            if r.priority in ('P2', 'P3') and ensure_beijing_dt(r.dispatched_at) > one_hour_ago
        ]
        if len(recent_p23) >= HOURLY_CAP_P2_P3:
            return GateDecision(
                state='SUPPRESSED_CAP',
                delivery_channel='in_app_only',
                scheduled_at=now_bj,
                reason='hourly_p2_p3_cap_1_reached',
                suggest_in_app_downgrade=suggest_downgrade,
            )

    return GateDecision(
        state='DISPATCH_PENDING',
        delivery_channel=requested_channel,
        scheduled_at=now_bj,
        reason='approved_for_dispatch',
        suggest_in_app_downgrade=suggest_downgrade,
    )
