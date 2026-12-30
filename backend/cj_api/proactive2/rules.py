"""Deterministic 10-scenario (S01..S10) Proactive 2.0 rule evaluators.

Every evaluator is a pure function with zero LLM calls, zero external paid API calls, strict
Zero-PII payload validation, ADR-0018 zero-commission neutral ranking & official-only enforcement,
and explicit `None` (`null`) for unverified real-time rates/policies.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal, Mapping, Sequence

from .pii_guard import (
    Proactive2ComplianceError,
    assert_zero_pii_payload,
    generate_activity_id,
    validate_deep_link,
    validate_gate_code,
    validate_platform_color,
    validate_transit_code,
)
from .registry import (
    PROACTIVE2_SCHEMA_VERSION,
    PriorityLevel,
    SCENARIO_REGISTRY,
    ScenarioID,
    format_hsr_live_activity_copy,
    load_verified_attraction_rules,
    normalize_proactive_locale,
)
from .state_machine import BEIJING_TZ, DeliveryChannel, ensure_beijing_dt

_SEVERE_ALERT_COLORS = frozenset(('yellow', 'amber', 'orange', 'red', 'purple', 'black'))
_SEVERE_ALERT_CODES = frozenset(('1001', '1003', '1009', '1014', '1015'))
_SEVERE_RAIN_CONDITIONS = frozenset(('heavy rain', 'rainstorm', 'thunderstorm', '暴雨', '大雨', '雷阵雨'))
_OUTDOOR_SUBCATEGORIES = frozenset(('park', 'nature', 'outdoor_landmark', 'historic_street', 'great_wall', 'garden'))
_INDOOR_SUBCATEGORIES = frozenset(('museum', 'mall', 'art_gallery', 'tea_house', 'indoor_experience'))
_FORBIDDEN_RANKING_FIELDS = frozenset(('commission', 'commission_rate', 'affiliate_fee', 'rebate', 'kickback', 'sponsored_boost'))
_WEEKDAY_NAMES = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


@dataclass(frozen=True)
class ProactiveCandidate:
    """Normalized Zero-PII candidate produced by one of the 10 scenario rule evaluators."""

    scenario_id: ScenarioID
    kind: str
    dedupe_key: str
    priority: PriorityLevel
    delivery_channel: DeliveryChannel
    bypass_quiet_hours: bool
    scheduled_at: datetime
    expires_at: datetime
    deep_link: str
    payload: Mapping[str, Any]
    offline_ready: bool = True
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_deep_link(self.deep_link)
        assert_zero_pii_payload(self.payload, context=f'{self.scenario_id}.payload')


# ---------------------------------------------------------------------------
# S01: Flight delay past midnight -> Late-arrival hotel room-hold card
# ---------------------------------------------------------------------------

def extract_estimated_arrival_cst(raw_flight: Mapping[str, Any]) -> datetime | None:
    """Extract `estimated_arrival` from VariFlight raw payload aliases without fabricating timestamps."""
    for key in ('estimated_arrival', 'FlightArrtimeReadyDate', 'FlightArrtimePlanDate', 'estimated_arrival_cst'):
        val = raw_flight.get(key)
        if isinstance(val, datetime):
            return ensure_beijing_dt(val)
        if isinstance(val, str) and val.strip():
            text = val.strip().replace(' ', 'T')
            try:
                parsed = datetime.fromisoformat(text)
            except ValueError:
                continue
            return ensure_beijing_dt(parsed)
    return None


def evaluate_s01_flight_delay_midnight(
    *,
    flight_code: str,
    planned_arrival: datetime,
    estimated_arrival: datetime | None,
    has_saved_hotel_tonight: bool,
    now: datetime,
    airport_to_hotel_buffer_min: int = 75,
) -> ProactiveCandidate | None:
    if not has_saved_hotel_tonight or estimated_arrival is None:
        return None
    code = validate_transit_code(flight_code)
    if code is None:
        return None

    planned_bj = ensure_beijing_dt(planned_arrival)
    est_bj = ensure_beijing_dt(estimated_arrival)
    now_bj = ensure_beijing_dt(now)
    delay_min = int((est_bj - planned_bj).total_seconds() // 60)
    if delay_min <= 0:
        return None

    arrival_day = planned_bj.date()
    midnight_cutoff = datetime.combine(arrival_day, time(23, 30), tzinfo=BEIJING_TZ)
    next_day_0600 = datetime.combine(arrival_day + timedelta(days=1), time(6, 0), tzinfo=BEIJING_TZ)
    next_day_0000 = datetime.combine(arrival_day + timedelta(days=1), time(0, 0), tzinfo=BEIJING_TZ)
    if now_bj >= next_day_0600:
        return None
    est_hotel_arrival = est_bj + timedelta(minutes=airport_to_hotel_buffer_min)

    planned_before_2300 = (planned_bj.hour, planned_bj.minute) <= (23, 0)
    crosses_2330 = planned_before_2300 and (midnight_cutoff <= est_bj < next_day_0600)
    heavy_delay_past_midnight = delay_min >= 90 and est_hotel_arrival >= next_day_0000
    if not (crosses_2330 or heavy_delay_past_midnight):
        return None

    dedupe_key = f'flight_delay_midnight:{code}:{arrival_day.isoformat()}'
    deep_link = SCENARIO_REGISTRY['S01'].deep_link
    expires_at = next_day_0600
    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S01',
        'kind': 'flight_delay_midnight',
        'dedupe_key': dedupe_key,
        'priority': 'P1',
        'deep_link': deep_link,
        'flight_code': code,
        'estimated_arrival_cst': est_bj.isoformat(),
        'delay_minutes': delay_min,
        'free_late_hold_guaranteed': None,
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S01',
        kind='flight_delay_midnight',
        dedupe_key=dedupe_key,
        priority='P1',
        delivery_channel='apns_alert',
        bypass_quiet_hours=True,
        scheduled_at=now_bj,
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S02: Next-2h severe rain / extreme heat -> neutral same-district indoor swap
# ---------------------------------------------------------------------------

def rank_neutral_indoor_alternatives(
    candidates: Sequence[Mapping[str, Any]],
    *,
    city_id: str,
    district_zh: str | None,
    visit_weekday: str,
    max_results: int = 3,
) -> tuple[dict[str, Any], ...]:
    """Neutrally rank verified same-district indoor backups with ZERO commission bias (ADR-0018)."""
    results: list[tuple[tuple[int, int, float, str], dict[str, Any]]] = []
    for item in candidates:
        # Fail-closed ADR-0018 assertion: ranking inputs MUST NEVER carry commission/affiliate weights.
        for key in item:
            if str(key).strip().lower() in _FORBIDDEN_RANKING_FIELDS:
                raise Proactive2ComplianceError(f'ADR-0018 violation: forbidden commission field {key!r} in S02 ranking')
        if str(item.get('city_id', '')).lower() != city_id.lower():
            continue
        sub = str(item.get('subcategory', '')).lower()
        if sub not in _INDOOR_SUBCATEGORIES:
            continue
        closed_days = {str(d).lower() for d in (item.get('closed_weekdays') or ())}
        if visit_weekday.lower() in closed_days:
            continue
        same_district = 0 if (district_zh and item.get('district_zh') == district_zh) else 1
        official_priority = 0 if item.get('partner_links') is False else 1
        distance_km = float(item.get('distance_km', 99.0))
        place_id = str(item.get('place_id', ''))
        projected = {
            'place_id': place_id,
            'name_zh': str(item.get('name_zh', '')),
            'name_en': str(item.get('name_en', '')),
            'subcategory': sub,
            'district_zh': item.get('district_zh'),
            'distance_km': round(distance_km, 2),
            'official_only': bool(item.get('partner_links') is False),
            'live_price_cny': None,
        }
        results.append(((same_district, official_priority, distance_km, place_id), projected))

    results.sort(key=lambda pair: pair[0])
    return tuple(entry for _, entry in results[:max_results])


def evaluate_s02_weather_indoor_swap(
    *,
    city_id: str,
    stop_item_id: str,
    stop_subcategory: str,
    stop_starts_at: datetime,
    now: datetime,
    district_zh: str | None,
    weather_alerts: Sequence[Mapping[str, Any]] = (),
    hourly_next_2h: Sequence[Mapping[str, Any]] = (),
    indoor_pool: Sequence[Mapping[str, Any]] = (),
    qweather_monthly_used: int = 0,
    qweather_monthly_cap: int = 40000,
) -> ProactiveCandidate | None:
    if qweather_monthly_used >= qweather_monthly_cap:
        return None
    if stop_subcategory.lower() not in _OUTDOOR_SUBCATEGORIES:
        return None

    now_bj = ensure_beijing_dt(now)
    stop_bj = ensure_beijing_dt(stop_starts_at)
    horizon_min = (stop_bj - now_bj).total_seconds() / 60.0
    if not (0 <= horizon_min <= 120):
        return None

    hazard: str | None = None
    alert_color: str | None = None
    for alert in weather_alerts:
        color = str(alert.get('color', '')).lower()
        code = str(alert.get('type_code', ''))
        if color in _SEVERE_ALERT_COLORS and (not code or code in _SEVERE_ALERT_CODES):
            hazard = str(alert.get('hazard', 'severe_weather')).lower()
            alert_color = color
            break

    if hazard is None:
        for slot in hourly_next_2h:
            precip = float(slot.get('precipitation_percent', 0))
            cond = str(slot.get('condition', '')).lower()
            temp_c = float(slot.get('temperature_c', 20))
            feels_c = float(slot.get('feels_like_c', temp_c))
            if precip >= 75 and any(tok in cond for tok in _SEVERE_RAIN_CONDITIONS):
                hazard = 'rainstorm'
                alert_color = 'yellow'
                break
            if temp_c >= 37 or feels_c >= 40:
                hazard = 'extreme_heat'
                alert_color = 'orange'
                break

    if hazard is None:
        return None

    weekday_name = _WEEKDAY_NAMES[stop_bj.weekday()]
    alternatives = rank_neutral_indoor_alternatives(
        indoor_pool,
        city_id=city_id,
        district_zh=district_zh,
        visit_weekday=weekday_name,
        max_results=3,
    )
    if not alternatives:
        return None

    day_str = stop_bj.date().isoformat()
    dedupe_key = f'weather_indoor_swap:{city_id.lower()}:{stop_item_id}:{day_str}:{hazard}'
    deep_link = SCENARIO_REGISTRY['S02'].deep_link
    expires_at = stop_bj + timedelta(hours=2)
    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S02',
        'kind': 'weather_indoor_swap',
        'dedupe_key': dedupe_key,
        'priority': 'P2',
        'deep_link': deep_link,
        'city_id': city_id.lower(),
        'hazard': hazard,
        'alert_color': alert_color,
        'horizon_hours': 2,
        'alternatives_count': len(alternatives),
        'requires_trip_diff_confirmation': True,
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S02',
        kind='weather_indoor_swap',
        dedupe_key=dedupe_key,
        priority='P2',
        delivery_channel='apns_alert',
        bypass_quiet_hours=False,
        scheduled_at=now_bj,
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
        metadata={'alternatives': alternatives},
    )


# ---------------------------------------------------------------------------
# S03: Top venue ticket drop T-15m -> iOS 26 AlarmKit (100% free, official direct)
# ---------------------------------------------------------------------------

def evaluate_s03_ticket_drop_alarm15(
    *,
    venue_rule_id: str,
    visit_day: date,
    now: datetime,
    lead_minutes: int = 15,
    review_days: int = 30,
) -> ProactiveCandidate | None:
    rules = {r['id']: r for r in load_verified_attraction_rules()}
    rule = rules.get(venue_rule_id)
    if rule is None:
        return None
    if rule.get('requirement') not in ('required', 'booking_or_on_site'):
        return None
    window_days = rule.get('window_days')
    release_time = rule.get('release_time')
    if not isinstance(window_days, int) or not isinstance(release_time, str) or ':' not in release_time:
        return None

    hour_str, min_str = release_time.split(':', 1)
    release_day = visit_day - timedelta(days=window_days)
    opens_at = datetime(
        release_day.year, release_day.month, release_day.day,
        int(hour_str), int(min_str), tzinfo=BEIJING_TZ,
    )
    fire_at = opens_at - timedelta(minutes=lead_minutes)

    checked_on_raw = rule.get('checked_on')
    if isinstance(checked_on_raw, str):
        review_due = date.fromisoformat(checked_on_raw) + timedelta(days=review_days)
        if fire_at.date() >= review_due:
            return None

    now_bj = ensure_beijing_dt(now)
    if now_bj >= opens_at:
        return None

    official_url = (rule.get('official_channel') or {}).get('url')
    if not isinstance(official_url, str) or not official_url.startswith('https://'):
        return None

    partner_links = bool(rule.get('partner_links', False))
    official_only = bool(rule.get('official_only', False))
    if official_only and partner_links:
        raise Proactive2ComplianceError(f'ADR-0018 violation: official_only venue {venue_rule_id} has partner_links=True')

    dedupe_key = f'booking_release_alarm15:{venue_rule_id}:{visit_day.isoformat()}'
    deep_link = SCENARIO_REGISTRY['S03'].deep_link
    payload = {
        'schema': 'PROACTIVE-ALARM.2',
        'scenario_id': 'S03',
        'alarm_kind': 'official_venue_ticket_drop_15m',
        'dedupe_key': dedupe_key,
        'priority': 'P1',
        'venue_rule_id': venue_rule_id,
        'opens_at_cst': opens_at.isoformat(),
        'fire_at_cst': fire_at.isoformat(),
        'lead_minutes': lead_minutes,
        'service_fee_cny': 0,
        'official_only': official_only,
        'partner_links': partner_links,
        'official_url': official_url,
        'deep_link': deep_link,
    }
    return ProactiveCandidate(
        scenario_id='S03',
        kind='official_venue_ticket_drop_15m',
        dedupe_key=dedupe_key,
        priority='P1',
        delivery_channel='in_app_only',  # Scheduled locally via iOS 26 AlarmKit / Time-Sensitive fallback
        bypass_quiet_hours=True,
        scheduled_at=fire_at,
        expires_at=opens_at,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S04: Checkout eve 20:00 CST -> SF Express luggage delivery guide
# ---------------------------------------------------------------------------

def evaluate_s04_checkout_eve_luggage(
    *,
    city_id: str,
    checkout_day: date,
    now: datetime,
    promised_delivery_at: datetime | None,
    cutoff_at: datetime | None,
    has_existing_luggage_order: bool = False,
    next_hub_kind: Literal['airport', 'hsr', 'airport_or_hsr'] = 'airport_or_hsr',
) -> ProactiveCandidate | None:
    if has_existing_luggage_order:
        return None
    now_bj = ensure_beijing_dt(now)
    eve_day = checkout_day - timedelta(days=1)
    if now_bj.date() != eve_day:
        return None
    if (now_bj.hour, now_bj.minute) < (20, 0) or (now_bj.hour, now_bj.minute) >= (22, 0):
        return None
    if promised_delivery_at is not None and cutoff_at is not None:
        if ensure_beijing_dt(promised_delivery_at) >= ensure_beijing_dt(cutoff_at):
            return None

    # After 21:30 CST, stay strictly in-app only (no audible push).
    channel: DeliveryChannel = 'in_app_only' if (now_bj.hour, now_bj.minute) >= (21, 30) else 'apns_alert'
    dedupe_key = f'checkout_luggage:{city_id.lower()}:{checkout_day.isoformat()}'
    deep_link = SCENARIO_REGISTRY['S04'].deep_link
    expires_at = datetime.combine(checkout_day, time(11, 30), tzinfo=BEIJING_TZ)
    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S04',
        'kind': 'checkout_eve_luggage',
        'dedupe_key': dedupe_key,
        'priority': 'P3',
        'deep_link': deep_link,
        'checkout_date': checkout_day.isoformat(),
        'next_hub_kind': next_hub_kind,
        'domestic_luggage_flat_fee_cny': None,
        'qingzhuangxing_fee_cny': None,
        'neutral_alternatives': ['sf_express_l3', 'hotel_front_desk_showcard', 'railway_12306_qingzhuangxing'],
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S04',
        kind='checkout_eve_luggage',
        dedupe_key=dedupe_key,
        priority='P3',
        delivery_channel=channel,
        bypass_quiet_hours=False,
        scheduled_at=now_bj,
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S05: 240h transit visa-free exit T-24h / T-6h countdown (Track A local-only)
# ---------------------------------------------------------------------------

def evaluate_s05_transit_240h_exit(
    *,
    arrival_day: date,
    now: datetime,
    stamped_exit_day: date | None = None,
    departure_flight_at: datetime | None = None,
    rules_review_due: date = date(2027, 1, 29),
) -> ProactiveCandidate | None:
    now_bj = ensure_beijing_dt(now)
    if now_bj.date() >= rules_review_due:
        return None

    # NIA 240h rule: 10 full calendar days starting from 00:00 the day after entry (`arrival + 10d`);
    # conservative uncalibrated default stays `arrival + 9d` (Day-1 inclusive), while an explicit
    # immigration stamp date up to `arrival + 10d` is honored verbatim.
    conservative_last_day = arrival_day + timedelta(days=9)
    statutory_max_day = arrival_day + timedelta(days=10)
    if stamped_exit_day is not None:
        effective_exit_day = min(statutory_max_day, stamped_exit_day)
    else:
        effective_exit_day = conservative_last_day
    statutory_deadline = datetime.combine(effective_exit_day, time(23, 59), tzinfo=BEIJING_TZ)
    flight_exceeds_statutory = False
    if departure_flight_at is not None:
        flight_bj = ensure_beijing_dt(departure_flight_at)
        flight_exceeds_statutory = flight_bj > statutory_deadline
        deadline_bj = min(statutory_deadline, flight_bj)
    else:
        deadline_bj = statutory_deadline
    remaining_hours = (deadline_bj - now_bj).total_seconds() / 3600.0
    if remaining_hours <= 0 or remaining_hours > 24.5:
        return None

    if remaining_hours <= 6.5:
        stage = 't_minus_6h'
        stage_tag = '6h'
        bypass_quiet = True
    else:
        stage = 't_minus_24h'
        stage_tag = '24h'
        bypass_quiet = False

    dedupe_key = f'transit240h_exit:{effective_exit_day.isoformat()}:{stage_tag}'
    deep_link = SCENARIO_REGISTRY['S05'].deep_link
    payload = {
        'schema': 'PROACTIVE-LOCAL.2',
        'scenario_id': 'S05',
        'kind': 'transit_240h_exit',
        'stage': stage,
        'dedupe_key': dedupe_key,
        'priority': 'P1',
        'deep_link': deep_link,
        'policy_id': 'transit-240h',
        'exit_deadline_cst': deadline_bj.isoformat(),
        'statutory_deadline_cst': statutory_deadline.isoformat(),
        'flight_exceeds_statutory_deadline': flight_exceeds_statutory,
        'remaining_hours': max(1, int(round(remaining_hours))),
        'entry_stamp_supersedes': True,
        'nia_hotline': '12367',
    }
    return ProactiveCandidate(
        scenario_id='S05',
        kind='transit_240h_exit',
        dedupe_key=dedupe_key,
        priority='P1',
        delivery_channel='in_app_only',  # Pure Track A on-device; never uploads nationality/entry day
        bypass_quiet_hours=bypass_quiet,
        scheduled_at=now_bj,
        expires_at=deadline_bj,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S06: HSR departure T-45m -> 5-color platform Live Activity Push-to-Start
# ---------------------------------------------------------------------------

def evaluate_s06_hsr_t45_live_activity(
    *,
    train_code: str,
    departure_at: datetime,
    now: datetime,
    gate_code: str | None = None,
    platform_color: str | None = None,
    locale: str = 'en',
) -> ProactiveCandidate | None:
    code = validate_transit_code(train_code)
    if code is None or code[0] not in ('G', 'D', 'C'):
        return None

    dep_bj = ensure_beijing_dt(departure_at)
    now_bj = ensure_beijing_dt(now)
    minutes_to_dep = (dep_bj - now_bj).total_seconds() / 60.0
    if not (5 <= minutes_to_dep <= 50):
        return None

    safe_gate = validate_gate_code(gate_code)
    safe_color = validate_platform_color(platform_color)
    loc = normalize_proactive_locale(locale)

    gate_close_bj = dep_bj - timedelta(minutes=5)
    stale_bj = dep_bj + timedelta(minutes=10)
    remaining_to_close = max(0, int((gate_close_bj - now_bj).total_seconds() // 60))
    progress = max(0.0, min(1.0, round(1.0 - (minutes_to_dep / 45.0), 2)))

    dedupe_key = f'hsr_boarding_t45:{code}:{dep_bj.date().isoformat()}:{dep_bj.strftime("%H%M")}'
    deep_link = SCENARIO_REGISTRY['S06'].deep_link
    activity_id = generate_activity_id('hsr')

    primary_title, secondary_subtitle = format_hsr_live_activity_copy(
        train_code=code,
        gate_code=safe_gate,
        platform_color=safe_color,
        locale=loc,
    )

    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S06',
        'kind': 'hsr_boarding_t45',
        'dedupe_key': dedupe_key,
        'priority': 'P1',
        'deep_link': deep_link,
        'activity_id': activity_id,
        'content_state': {
            'kind': 'transit_countdown',
            'primaryTitle': primary_title,
            'secondarySubtitle': secondary_subtitle,
            'transitCode': code,
            'progress': progress,
            'countdownTargetEpoch': int(gate_close_bj.timestamp()),
            'countdownLabel': f'{remaining_to_close}m',
            'remainingStayDays': 0,
            'isStayOverdue': False,
            'overdueDays': 0,
            'languageCode': loc,
            'deepLinkPath': deep_link,
            'updatedAtEpoch': int(now_bj.timestamp()),
            'platformColor': safe_color,
            'gateCode': safe_gate,
            'manualLaneHint': True,
            'proactiveRouteKey': 'hsr_boarding',
        },
        'stale_date': int(stale_bj.timestamp()),
        'dismissal_date': int(stale_bj.timestamp()),
    }
    return ProactiveCandidate(
        scenario_id='S06',
        kind='hsr_boarding_t45',
        dedupe_key=dedupe_key,
        priority='P1',
        delivery_channel='apns_live_start',
        bypass_quiet_hours=True,
        scheduled_at=now_bj,
        expires_at=stale_bj,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S07: eSIM low-data warning/critical + 1.8s captive-portal offline switch
# ---------------------------------------------------------------------------

def evaluate_s07_esim_low_data(
    *,
    order_id: str,
    esim_status: str,
    remaining_mb: float,
    total_mb: float | None,
    now: datetime,
) -> ProactiveCandidate | None:
    status_up = esim_status.strip().upper()
    if status_up not in ('IN_USE', 'USED_UP'):
        return None
    if remaining_mb < 0:
        return None

    pct = (remaining_mb / total_mb * 100.0) if (total_mb is not None and total_mb > 0) else None
    is_critical = status_up == 'USED_UP' or remaining_mb <= 50.0 or (pct is not None and pct <= 5.0)
    is_warn = remaining_mb <= 300.0 or (pct is not None and pct <= 20.0)
    if not (is_critical or is_warn):
        return None

    tier = 'crit5' if is_critical else 'warn20'
    tier_label = 'critical_5pct' if is_critical else 'warn_20pct'
    priority: PriorityLevel = 'P1' if is_critical else 'P2'
    now_bj = ensure_beijing_dt(now)
    expires_at = now_bj + timedelta(hours=12)
    dedupe_key = f'esim_low_data:{order_id}:{tier}'
    deep_link = SCENARIO_REGISTRY['S07'].deep_link

    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S07',
        'kind': 'esim_low_data',
        'dedupe_key': dedupe_key,
        'priority': priority,
        'deep_link': deep_link,
        'order_id': order_id,
        'remaining_mb': int(round(remaining_mb)),
        'threshold_tier': tier_label,
        'trigger_offline_vault_refresh': is_critical,
        'captive_timeout_ms': 1800,
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S07',
        kind='esim_low_data',
        dedupe_key=dedupe_key,
        priority=priority,
        delivery_channel='apns_alert',
        bypass_quiet_hours=False,
        scheduled_at=now_bj,
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S08: T-48h venue closure / temporary crowd-limit calendar red-flag
# ---------------------------------------------------------------------------

def evaluate_s08_venue_conflict_48h(
    *,
    venue_rule_id: str,
    visit_day: date,
    now: datetime,
    is_public_holiday: bool = False,
    advisories: Sequence[Mapping[str, Any]] = (),
    trip_days: Sequence[date] = (),
    review_days: int = 30,
) -> ProactiveCandidate | None:
    now_bj = ensure_beijing_dt(now)
    days_ahead = (visit_day - now_bj.date()).days
    if not (1 <= days_ahead <= 3):
        return None

    rules = {r['id']: r for r in load_verified_attraction_rules()}
    rule = rules.get(venue_rule_id)

    conflict_type: str | None = None
    source_urls: list[str] = []
    closed_weekdays: set[str] = set()

    # 1. Collect active unexpired valid advisories (skip malformed advisories without valid https:// URLs)
    valid_advisories: list[tuple[datetime, datetime, str, list[str]]] = []
    for adv in advisories:
        if adv.get('venue_rule_id') != venue_rule_id:
            continue
        exp_on = adv.get('expires_on')
        exp_date = date.fromisoformat(exp_on) if isinstance(exp_on, str) else exp_on
        if not isinstance(exp_date, date) or now_bj.date() >= exp_date:
            continue
        adv_urls = [u for u in (adv.get('source_urls') or ()) if isinstance(u, str) and u.startswith('https://')]
        if not adv_urls:
            continue
        eff_from = ensure_beijing_dt(
            datetime.fromisoformat(adv['effective_from']) if isinstance(adv['effective_from'], str) else adv['effective_from']
        )
        eff_until = ensure_beijing_dt(
            datetime.fromisoformat(adv['effective_until']) if isinstance(adv['effective_until'], str) else adv['effective_until']
        )
        adv_type = str(adv.get('advisory_type', 'temp_closure'))
        valid_advisories.append((eff_from, eff_until, adv_type, adv_urls))

    visit_noon = datetime.combine(visit_day, time(12, 0), tzinfo=BEIJING_TZ)
    for eff_from, eff_until, adv_type, adv_urls in valid_advisories:
        if eff_from <= visit_noon <= eff_until:
            conflict_type = adv_type
            source_urls = adv_urls
            break

    # 2. Check routine weekday closure rule (respecting Monday vs Tuesday venues & public holidays)
    if rule is not None:
        closed_weekdays = {str(d).lower() for d in (rule.get('closed_weekdays') or ())}
        checked_on_raw = rule.get('checked_on')
        fresh = True
        if isinstance(checked_on_raw, str):
            review_due = date.fromisoformat(checked_on_raw) + timedelta(days=review_days)
            fresh = visit_day < review_due
        if conflict_type is None and fresh:
            weekday = _WEEKDAY_NAMES[visit_day.weekday()]
            if weekday in closed_weekdays:
                open_on_holiday = rule.get('open_on_public_holidays')
                # Fail-closed on public holidays unless rule explicitly verified closed even on holidays.
                if not is_public_holiday or open_on_holiday is False:
                    conflict_type = f'{weekday}_closed'
                    source_urls = [u for u in (rule.get('sources') or ()) if isinstance(u, str) and u.startswith('https://')]

    if conflict_type is None or not source_urls:
        return None

    def _covered_by_advisory(day: date) -> bool:
        day_noon = datetime.combine(day, time(12, 0), tzinfo=BEIJING_TZ)
        return any(eff_from <= day_noon <= eff_until for eff_from, eff_until, _, _ in valid_advisories)

    open_swap_days = [
        d.isoformat()
        for d in sorted(set(trip_days))
        if d != visit_day
        and d >= now_bj.date()
        and _WEEKDAY_NAMES[d.weekday()] not in closed_weekdays
        and not _covered_by_advisory(d)
    ]

    dedupe_key = f'venue_conflict_48h:{venue_rule_id}:{visit_day.isoformat()}:{conflict_type}'
    deep_link = SCENARIO_REGISTRY['S08'].deep_link
    expires_at = datetime.combine(visit_day, time(17, 0), tzinfo=BEIJING_TZ)
    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S08',
        'kind': 'venue_conflict_48h',
        'dedupe_key': dedupe_key,
        'priority': 'P2',
        'deep_link': deep_link,
        'venue_rule_id': venue_rule_id,
        'visit_day': visit_day.isoformat(),
        'conflict_type': conflict_type,
        'calendar_red_flag': True,
        'open_swap_days': open_swap_days[:3],
        'official_only': bool(rule and rule.get('partner_links') is False),
        'requires_trip_diff_confirmation': True,
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S08',
        kind='venue_conflict_48h',
        dedupe_key=dedupe_key,
        priority='P2',
        delivery_channel='apns_alert',
        bypass_quiet_hours=False,
        scheduled_at=now_bj,
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
        metadata={'source_urls': tuple(source_urls)},
    )


# ---------------------------------------------------------------------------
# S09: Departure T-12h -> Tax refund customs-before-bag-drop checklist
# ---------------------------------------------------------------------------

def compute_s09_fire_time_cst(departure_at: datetime) -> datetime:
    """Compute S09 fire time: T-12h, shifted to 20:30 CST the night before if inside 22:00-07:30."""
    dep_bj = ensure_beijing_dt(departure_at)
    raw_fire = dep_bj - timedelta(hours=12)
    m = raw_fire.hour * 60 + raw_fire.minute
    if m >= 22 * 60:
        return raw_fire.replace(hour=20, minute=30, second=0, microsecond=0)
    if m < 7 * 60 + 30:
        prev_day = raw_fire.date() - timedelta(days=1)
        return datetime.combine(prev_day, time(20, 30), tzinfo=BEIJING_TZ)
    return raw_fire


def evaluate_s09_departure_tax_refund(
    *,
    departure_at: datetime,
    now: datetime,
    has_local_receipts: bool = False,
    has_instant_refund_preauth: bool = False,
) -> ProactiveCandidate | None:
    dep_bj = ensure_beijing_dt(departure_at)
    now_bj = ensure_beijing_dt(now)
    if now_bj >= dep_bj:
        return None
    fire_at = compute_s09_fire_time_cst(dep_bj)
    if now_bj < fire_at - timedelta(minutes=30):
        return None

    dedupe_key = f'tax_refund_exit_12h:{dep_bj.date().isoformat()}'
    deep_link = SCENARIO_REGISTRY['S09'].deep_link
    expires_at = dep_bj
    payload = {
        'schema': PROACTIVE2_SCHEMA_VERSION,
        'scenario_id': 'S09',
        'kind': 'tax_refund_exit_12h',
        'dedupe_key': dedupe_key,
        'priority': 'P1',
        'deep_link': deep_link,
        'departure_day': dep_bj.date().isoformat(),
        'customs_before_checkin_required': True,
        'min_spend_cny': 200,
        'random_spot_check_threshold_cny': 10000,
        'instant_refund_exit_window_days': 28,
        'has_local_receipts': has_local_receipts,
        'has_instant_refund_preauth': has_instant_refund_preauth,
        'preauth_release_bank_days': None,
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S09',
        kind='tax_refund_exit_12h',
        dedupe_key=dedupe_key,
        priority='P1',
        delivery_channel='apns_alert',
        bypass_quiet_hours=False,
        scheduled_at=max(now_bj, fire_at),
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# S10: Landing first hour -> 24h accommodation registration & ¥200 foreign card rule
# ---------------------------------------------------------------------------

def evaluate_s10_landing_first_hour(
    *,
    arrival_day: date,
    minutes_since_landing: int,
    now: datetime,
    already_completed: bool = False,
) -> ProactiveCandidate | None:
    if already_completed or not (10 <= minutes_since_landing <= 60):
        return None
    now_bj = ensure_beijing_dt(now)
    dedupe_key = f'landing_first_hour_guide:{arrival_day.isoformat()}'
    deep_link = SCENARIO_REGISTRY['S10'].deep_link
    expires_at = datetime.combine(arrival_day + timedelta(days=1), time(23, 59, 59), tzinfo=BEIJING_TZ)

    # Overnight landing (22:30-06:30): pin silently in-app and defer audible nudge to 08:30 next morning.
    m = now_bj.hour * 60 + now_bj.minute
    is_overnight = m >= (22 * 60 + 30) or m < (6 * 60 + 30)
    payload = {
        'schema': 'PROACTIVE-LOCAL.2',
        'scenario_id': 'S10',
        'kind': 'landing_first_hour_guide',
        'dedupe_key': dedupe_key,
        'priority': 'P2',
        'deep_link': deep_link,
        'arrival_day': arrival_day.isoformat(),
        'registration_deadline_hours': 24,
        'accommodation_registration_fee_cny': 0,
        'statutory_max_fine_cny': 2000,
        'foreign_card_fee_free_cny': 200,
        'foreign_card_over_threshold_fee_pct': 3,
        'official_registration_url': 'https://s.nia.gov.cn',
        'silent_overnight_pin': is_overnight,
        'expires_at': expires_at.isoformat(),
    }
    return ProactiveCandidate(
        scenario_id='S10',
        kind='landing_first_hour_guide',
        dedupe_key=dedupe_key,
        priority='P2',
        delivery_channel='in_app_only',  # Pure Track A on-device
        bypass_quiet_hours=False,
        scheduled_at=now_bj,
        expires_at=expires_at,
        deep_link=deep_link,
        payload=payload,
    )
