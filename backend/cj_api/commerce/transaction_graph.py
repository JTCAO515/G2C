"""Cross-order Transaction Graph MVP conflict detector (ADR-0018 §5.1 / §5.4).

Detects deterministic cross-order conflicts across flights, hotels, airport transfers, eSIMs,
and SF Express luggage deliveries with zero PII:
  - Rule 1: Flight delay / cross-midnight arrival -> transfer free-wait overrun & hotel
            midnight rollover / early-AM check-in no-show trap.
  - Rule 2: Hotel cancellation or modification -> stale transfer dropoff/date & SF Express
            luggage delivery arriving at/after checkout (or to a cancelled hotel).
  - Rule 3: Data-only eSIM without a +86 mainland mobile -> domestic phone reachability risk
            for transfers, SF luggage delivery, or local bookings with non-+86 fallback guidance.
  - Rule 4: Similar/same hotel name with differing street addresses in the same city, plus
            UNKNOWN timeout order duplicate-purchase guard (must reconcile before rebooking).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from difflib import SequenceMatcher
import hashlib
import math
import re
from typing import Literal, Mapping, Sequence

from ..lio_v4_geo_compiler import normalize_alias_key
from ..lio_v4_geo_resolver import get_geo_catalog
from .ranking import assert_no_commerce_pii

GraphItemKind = Literal[
    'flight',
    'hotel',
    'transfer',
    'esim',
    'luggage_delivery',
    'parcel_export',
    'attraction_ticket',
    'voucher',
    'phone_line',
    'layover_turnback',
]
ConflictSeverity = Literal['critical', 'high', 'medium']

_VALID_GRAPH_ITEM_KINDS: frozenset[str] = frozenset((
    'flight',
    'hotel',
    'transfer',
    'esim',
    'luggage_delivery',
    'parcel_export',
    'attraction_ticket',
    'voucher',
    'phone_line',
    'layover_turnback',
))

_CANCELLED_STATUSES = frozenset(('CANCELLED', 'CANCELED', 'REFUNDED', 'FAILED'))
_HOTEL_SUFFIX_RE = re.compile(
    r'(?i)(?:大酒店|酒店|宾馆|饭店|公寓|民宿|旅馆|分店|店|\bhotels?\b|\binns?\b|\bsuites?\b|\bresorts?\b|\bbranch\b)'
)
_PAREN_BRANCH_RE = re.compile(r'\s*[（(][^）)]*[）)]\s*$')
_PUNCT_SPACE_RE = re.compile(r'[\s\-_.,，。、()（）/\\]+')
_CITY_KEY_RE = re.compile(r'^CN_[0-9]{6}$')
_CITY_NAME_TRAILING_SUFFIX_RE = re.compile(
    r'(?i)(?:,\s*(?:p\.?r\.?c\.?|china|mainland\s+china)|\s+(?:p\.?r\.?c\.?|china|municipality|city|prefecture|sar|shi))$'
)
_DEFAULT_CHECKOUT_HOUR = 12
_MIN_UNBOUND_TRANSFER_PICKUP_OFFSET_SECONDS = -30 * 60
_MAX_UNBOUND_TRANSFER_PICKUP_OFFSET_SECONDS = 4 * 3600
_MAX_NUMBERED_TRANSFER_PICKUP_WINDOW_SECONDS = 6 * 3600
_HUB_CODE_RE = re.compile(r'^[A-Z]{3}$')
_LAYOVER_CONGESTION_NUM = 135
_LAYOVER_CONGESTION_DEN = 100
_LAYOVER_MIN_NET_CITY_WINDOW_MINS = 210
_LAYOVER_MAX_DURATION_MINS = 1440
_LAYOVER_TURNBACK_ALERT_LEAD_MINS = 30
_LAYOVER_INBOUND_EXIT_CHECKED_MINS = 45
_LAYOVER_INBOUND_EXIT_RECLAIM_MINS = 75
_LAYOVER_INBOUND_MATCH_BEFORE_SECONDS = 6 * 3600
_LAYOVER_INBOUND_MATCH_AFTER_SECONDS = 12 * 3600
_LAYOVER_DEFAULT_TRANSFER_MINS: dict[str, int] = {
    'PVG': 38,
    'PKX': 42,
    'PEK': 42,
    'CAN': 45,
    'TFU': 48,
    'HKG': 28,
}
_SUB_ANCHOR_CITY_INDEX: dict[str, str] | None = None


@dataclass(frozen=True)
class GraphEvent:
    """Zero-PII order or itinerary node inside a traveler's Transaction Graph."""

    event_id: str
    trip_id: str
    kind: GraphItemKind
    status: str = 'CONFIRMED'
    city: str | None = None
    city_key: str | None = None
    destination_city: str | None = None
    destination_city_key: str | None = None
    supplier_id: str | None = None
    client_request_id: str | None = None
    idempotency_group: str | None = None
    revision: int = 0
    # Flight fields
    flight_instance_id: str | None = None
    flight_number: str | None = None
    scheduled_arrival_at: datetime | None = None
    estimated_arrival_at: datetime | None = None
    delay_minutes: int | None = None
    local_tz_offset_hours: int = 8
    # Explicit flight-instance bindings on downstream hotel / transfer nodes
    bound_flight_event_id: str | None = None
    bound_flight_instance_id: str | None = None
    # Hotel fields
    hotel_name: str | None = None
    hotel_address: str | None = None
    checkin_date: date | None = None
    checkout_date: date | None = None
    checkout_at: datetime | None = None
    late_arrival_note_present: bool = False
    previous_hotel_name: str | None = None
    previous_hotel_address: str | None = None
    previous_checkin_date: date | None = None
    previous_checkout_at: datetime | None = None
    # Transfer fields
    pickup_scheduled_at: datetime | None = None
    free_wait_minutes: int | None = None
    dropoff_hotel_name: str | None = None
    dropoff_hotel_address: str | None = None
    dropoff_date: date | None = None
    non_cn_contact_channel: str | None = None
    support_24x7_en: str | None = None
    # Connectivity / phone fields
    is_data_only_esim: bool = False
    has_cn_phone: bool = False
    requires_cn_phone_contact: bool | None = None
    # Logistics fields
    promised_delivery_at: datetime | None = None
    receiver_hotel_name: str | None = None
    receiver_hotel_address: str | None = None
    # Layover Transit Flash fields (zero PII)
    hub_code: str | None = None
    terminal_code: str | None = None
    next_departure_at: datetime | None = None
    live_transfer_minutes: int | None = None
    intl_checkin_security_buffer_minutes: int = 150
    luggage_pickup_minutes: int = 20
    bags_checked_through: bool = True
    is_roundtrip_a_cn_a: bool = False
    outbound_flight_number: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, str) or not self.event_id.strip():
            raise ValueError('event_id is required')
        if not isinstance(self.trip_id, str) or not self.trip_id.strip():
            raise ValueError('trip_id is required')
        if self.kind not in _VALID_GRAPH_ITEM_KINDS:
            raise ValueError(f'unsupported graph event kind: {self.kind!r}')
        if not isinstance(self.status, str) or not self.status.strip():
            raise ValueError('status is required')
        if type(self.revision) is not int or self.revision < 0:
            raise ValueError('revision must be a non-negative integer')
        if type(self.local_tz_offset_hours) is not int:
            raise ValueError('local_tz_offset_hours must be an integer')
        if not (-12 <= self.local_tz_offset_hours <= 14):
            raise ValueError('local_tz_offset_hours must be in [-12, 14]')
        if self.delay_minutes is not None and (type(self.delay_minutes) is not int or self.delay_minutes < 0):
            raise ValueError('delay_minutes must be a non-negative integer')
        if self.free_wait_minutes is not None and (type(self.free_wait_minutes) is not int or self.free_wait_minutes < 0):
            raise ValueError('free_wait_minutes must be a non-negative integer')
        if self.live_transfer_minutes is not None and (
            type(self.live_transfer_minutes) is not int or not (15 <= self.live_transfer_minutes <= 150)
        ):
            raise ValueError('live_transfer_minutes must be an integer in [15, 150]')
        if type(self.intl_checkin_security_buffer_minutes) is not int or self.intl_checkin_security_buffer_minutes < 0:
            raise ValueError('intl_checkin_security_buffer_minutes must be a non-negative integer')
        if type(self.luggage_pickup_minutes) is not int or self.luggage_pickup_minutes < 0:
            raise ValueError('luggage_pickup_minutes must be a non-negative integer')
        if self.hub_code is not None:
            norm_hub = self.hub_code.strip().upper() if isinstance(self.hub_code, str) else ''
            if not _HUB_CODE_RE.fullmatch(norm_hub):
                raise ValueError(f'hub_code must be a 3-letter IATA airport code, got {self.hub_code!r}')
            object.__setattr__(self, 'hub_code', norm_hub)
        for ck_field in ('city_key', 'destination_city_key'):
            ck_val = getattr(self, ck_field)
            if ck_val is not None:
                if not isinstance(ck_val, str) or not _CITY_KEY_RE.fullmatch(ck_val.strip().upper()):
                    raise ValueError(f'{ck_field} must match CN_XXXXXX, got {ck_val!r}')
                object.__setattr__(self, ck_field, ck_val.strip().upper())
        object.__setattr__(self, 'status', self.status.strip().upper())
        for dt_field in (
            'scheduled_arrival_at',
            'estimated_arrival_at',
            'checkout_at',
            'previous_checkout_at',
            'pickup_scheduled_at',
            'promised_delivery_at',
            'next_departure_at',
        ):
            val = getattr(self, dt_field)
            if val is not None and (val.tzinfo is None or val.utcoffset() is None):
                raise ValueError(f'{dt_field} must be timezone-aware')

        # Enforce zero PII across ALL string attributes (no passport/DOB/PAN/CVV).
        assert_no_commerce_pii(
            {
                'event_id': self.event_id,
                'trip_id': self.trip_id,
                'kind': self.kind,
                'status': self.status,
                'city': self.city or '',
                'city_key': self.city_key or '',
                'destination_city': self.destination_city or '',
                'destination_city_key': self.destination_city_key or '',
                'supplier_id': self.supplier_id or '',
                'client_request_id': self.client_request_id or '',
                'idempotency_group': self.idempotency_group or '',
                'flight_instance_id': self.flight_instance_id or '',
                'flight_number': self.flight_number or '',
                'bound_flight_event_id': self.bound_flight_event_id or '',
                'bound_flight_instance_id': self.bound_flight_instance_id or '',
                'hotel_name': self.hotel_name or '',
                'hotel_address': self.hotel_address or '',
                'previous_hotel_name': self.previous_hotel_name or '',
                'previous_hotel_address': self.previous_hotel_address or '',
                'dropoff_hotel_name': self.dropoff_hotel_name or '',
                'dropoff_hotel_address': self.dropoff_hotel_address or '',
                'receiver_hotel_name': self.receiver_hotel_name or '',
                'receiver_hotel_address': self.receiver_hotel_address or '',
                'support_24x7_en': self.support_24x7_en or '',
                'non_cn_contact_channel': self.non_cn_contact_channel or '',
                'hub_code': self.hub_code or '',
                'terminal_code': self.terminal_code or '',
                'outbound_flight_number': self.outbound_flight_number or '',
            },
            context='transaction_graph.event',
        )


@dataclass(frozen=True)
class GraphConflict:
    conflict_id: str
    rule_id: str
    code: str
    severity: ConflictSeverity
    affected_event_ids: tuple[str, ...]
    summary_en: str
    summary_zh: str
    suggestion_card: Mapping[str, object]

    def to_dict(self) -> dict[str, object]:
        return {
            'conflict_id': self.conflict_id,
            'rule_id': self.rule_id,
            'code': self.code,
            'severity': self.severity,
            'affected_event_ids': list(self.affected_event_ids),
            'summary_en': self.summary_en,
            'summary_zh': self.summary_zh,
            'suggestion_card': dict(self.suggestion_card),
        }


@dataclass(frozen=True)
class TransactionGraphReport:
    trip_ids: tuple[str, ...]
    conflicts: tuple[GraphConflict, ...]
    allow_new_rebooking: bool
    has_unknown_order: bool

    def to_dict(self) -> dict[str, object]:
        return {
            'trip_ids': list(self.trip_ids),
            'conflict_count': len(self.conflicts),
            'allow_new_rebooking': self.allow_new_rebooking,
            'has_unknown_order': self.has_unknown_order,
            'conflicts': [c.to_dict() for c in self.conflicts],
        }


def _conflict_id(rule_id: str, code: str, event_ids: Sequence[str]) -> str:
    seed = f'{rule_id}:{code}:{",".join(sorted(event_ids))}'.encode('utf-8')
    return 'cg_' + hashlib.sha256(seed).hexdigest()[:16]


def _local_tz(offset_hours: int) -> timezone:
    return timezone(timedelta(hours=offset_hours))


def _norm_text(value: str | None) -> str:
    if not value:
        return ''
    return _PUNCT_SPACE_RE.sub('', value.strip().casefold())


def _norm_hotel_core(value: str | None) -> str:
    if not value:
        return ''
    stripped = _HOTEL_SUFFIX_RE.sub('', value.strip().casefold())
    return _PUNCT_SPACE_RE.sub('', stripped)


def _hotels_similar(name_a: str | None, name_b: str | None) -> bool:
    norm_a = _norm_text(name_a)
    norm_b = _norm_text(name_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    # Detect same-brand Chinese / international chain hotel branches differing only in parenthetical branch suffix
    # (e.g. "全季酒店(上海南京东路店)" vs "全季酒店(上海人民广场店)" or "Hilton Hotel (Pudong)" vs "Hilton Hotel (Hongqiao)"),
    # while rejecting distinct brands that merely share a long parenthetical district/location suffix!
    has_paren_a = bool(name_a and _PAREN_BRANCH_RE.search(name_a))
    has_paren_b = bool(name_b and _PAREN_BRANCH_RE.search(name_b))
    if name_a and name_b and (has_paren_a or has_paren_b):
        brand_a = _norm_hotel_core(_PAREN_BRANCH_RE.sub('', name_a))
        brand_b = _norm_hotel_core(_PAREN_BRANCH_RE.sub('', name_b))
        if len(brand_a) >= 2 and brand_a == brand_b:
            return True
        if has_paren_a and has_paren_b and brand_a and brand_b and brand_a != brand_b:
            if SequenceMatcher(None, brand_a, brand_b).ratio() < 0.72:
                return False
    core_a = _norm_hotel_core(name_a)
    core_b = _norm_hotel_core(name_b)
    if not core_a or not core_b:
        return False
    if core_a == core_b:
        return True
    shorter, longer = (core_a, core_b) if len(core_a) <= len(core_b) else (core_b, core_a)
    if len(shorter) >= 4 and shorter in longer:
        return True
    return SequenceMatcher(None, core_a, core_b).ratio() >= 0.72


def _hotel_matches(ref_name: str | None, ref_addr: str | None, hotel_name: str | None, hotel_addr: str | None) -> bool:
    norm_ref_addr = _norm_text(ref_addr)
    norm_hotel_addr = _norm_text(hotel_addr)
    if norm_ref_addr and norm_hotel_addr:
        return norm_ref_addr == norm_hotel_addr
    if ref_name and hotel_name and _norm_text(ref_name) == _norm_text(hotel_name):
        return True
    return False


def _effective_checkout_at(hotel: GraphEvent) -> datetime | None:
    if hotel.checkout_at is not None:
        return hotel.checkout_at.astimezone(timezone.utc)
    if hotel.checkout_date is not None:
        local_dt = datetime.combine(
            hotel.checkout_date,
            time(hour=_DEFAULT_CHECKOUT_HOUR, minute=0),
            tzinfo=_local_tz(hotel.local_tz_offset_hours),
        )
        return local_dt.astimezone(timezone.utc)
    return None


def _is_active(event: GraphEvent) -> bool:
    return event.status not in _CANCELLED_STATUSES


def _is_cancelled(event: GraphEvent) -> bool:
    return event.status in _CANCELLED_STATUSES


def _get_sub_anchor_city_index() -> dict[str, str]:
    """Lazily map canonical sub-anchors (e.g. 阳朔/Yangshuo -> CN_450300, 顺德 -> CN_440600, 峨眉山 -> CN_511100)."""
    global _SUB_ANCHOR_CITY_INDEX
    if _SUB_ANCHOR_CITY_INDEX is not None:
        return _SUB_ANCHOR_CITY_INDEX
    cat = get_geo_catalog()
    index: dict[str, str] = {}
    for entry in cat.get('sub_anchors', ()):
        ck = str(entry.get('city_key') or '').strip().upper()
        if not _CITY_KEY_RE.fullmatch(ck):
            continue
        names = [entry.get('anchor'), *(entry.get('aliases') or ())]
        for alias in names:
            if not isinstance(alias, str) or not alias.strip():
                continue
            key = normalize_alias_key(alias)
            if key and key not in index:
                index[key] = ck
    _SUB_ANCHOR_CITY_INDEX = index
    return index


def _canonical_city_token(city_key: str | None, city_name: str | None) -> str | None:
    """Resolve an event's city identifier to canonical GB/T 2260 `CN_XXXXXX` when possible."""
    if city_key:
        norm_ck = city_key.strip().upper()
        if _CITY_KEY_RE.fullmatch(norm_ck):
            return norm_ck
    if not city_name or not city_name.strip():
        return None
    raw = city_name.strip()
    if _CITY_KEY_RE.fullmatch(raw.upper()):
        return raw.upper()
    cat = get_geo_catalog()
    alias_index = cat['alias_index']
    sub_anchor_index = _get_sub_anchor_city_index()
    # P1-4: Try direct alias lookup (and sub-anchor parent lookup), then strip common English/romanized
    # administrative suffixes (`, china`, ` city`, ` municipality`, ` prefecture`, ` sar`, ` shi`) iteratively.
    candidate = raw
    for _ in range(4):
        alias_key = normalize_alias_key(candidate)
        if alias_key:
            entries = alias_index.get(alias_key)
            if entries:
                return str(entries[0]['city_key'])
            sub_ck = sub_anchor_index.get(alias_key)
            if sub_ck:
                return sub_ck
        stripped = _CITY_NAME_TRAILING_SUFFIX_RE.sub('', candidate).strip()
        if not stripped or stripped == candidate:
            break
        candidate = stripped
    norm = _norm_text(candidate or raw)
    return f'RAW:{norm}' if norm else None


def _event_city_token(event: GraphEvent) -> str | None:
    if event.kind == 'flight':
        return _canonical_city_token(
            event.destination_city_key or event.city_key,
            event.destination_city or event.city,
        )
    return _canonical_city_token(event.city_key, event.city)


def _cities_compatible(event_a: GraphEvent, event_b: GraphEvent) -> bool:
    """Return False when both events declare cities that canonicalize to different destinations."""
    city_a = _event_city_token(event_a)
    city_b = _event_city_token(event_b)
    if city_a is not None and city_b is not None:
        return city_a == city_b
    return True


def _flight_instance_key(flight: GraphEvent) -> str:
    if flight.flight_instance_id and flight.flight_instance_id.strip():
        return f'inst:{_norm_text(flight.flight_instance_id)}'
    if flight.flight_number and flight.flight_number.strip():
        if flight.scheduled_arrival_at is not None:
            sched_date = flight.scheduled_arrival_at.astimezone(_local_tz(flight.local_tz_offset_hours)).date().isoformat()
            return f'fn:{_norm_text(flight.flight_number)}:{sched_date}'
        return f'fn:{_norm_text(flight.flight_number)}:{_event_city_token(flight) or "any"}'
    return f'ev:{flight.event_id}'


def _resolve_latest_flights(
    trip_events: Sequence[GraphEvent],
) -> tuple[list[GraphEvent], list[tuple[str, GraphEvent, tuple[GraphEvent, ...]]]]:
    """Resolve flight events per flight instance, preventing cancelled-flight ghost resurrection.

    Fixes:
    - Reconciles timestamp-less flight updates (no `flight_instance_id` and `scheduled_arrival_at is None`,
      e.g. a cancellation webhook carrying only `flight_number`) into existing dated groups in the same trip.
    - At `max_rev`, terminal cancelled statuses (`_is_cancelled`) ALWAYS win over active statuses regardless
      of lexicographical `event_id` order.
    - Returns `(active_flights, cancelled_flight_groups)` so Rule 1a can emit orphan-transfer warnings.
    """
    grouped: dict[str, list[GraphEvent]] = {}
    timeless_numbered: list[GraphEvent] = []
    for ev in trip_events:
        if ev.kind != 'flight':
            continue
        if (
            not (ev.flight_instance_id and ev.flight_instance_id.strip())
            and ev.scheduled_arrival_at is None
            and (ev.flight_number and ev.flight_number.strip())
        ):
            timeless_numbered.append(ev)
        else:
            grouped.setdefault(_flight_instance_key(ev), []).append(ev)

    # Reconcile timestamp-less numbered updates into matching dated groups of the same flight_number + compatible city.
    for ev in timeless_numbered:
        fn_norm = _norm_text(ev.flight_number)
        matching_keys: list[str] = []
        for gkey, members in sorted(grouped.items()):
            if not any(m.flight_number and _norm_text(m.flight_number) == fn_norm for m in members):
                continue
            if all(_cities_compatible(ev, m) for m in members):
                matching_keys.append(gkey)
        if len(matching_keys) == 1:
            grouped[matching_keys[0]].append(ev)
        elif len(matching_keys) > 1 and ev.estimated_arrival_at is not None:
            best_key = None
            best_diff = 24 * 3600 + 1
            for gkey in matching_keys:
                scheds = [m.scheduled_arrival_at for m in grouped[gkey] if m.scheduled_arrival_at is not None]
                if not scheds:
                    continue
                diff = min(abs((ev.estimated_arrival_at - s).total_seconds()) for s in scheds)
                if diff < best_diff:
                    best_diff = diff
                    best_key = gkey
            if best_key is not None:
                grouped[best_key].append(ev)
            else:
                grouped.setdefault(_flight_instance_key(ev), []).append(ev)
        elif len(matching_keys) > 1 and (_is_cancelled(ev) or ev.revision > 0):
            merged_any = False
            for gkey in matching_keys:
                if max(m.revision for m in grouped[gkey]) <= ev.revision:
                    grouped[gkey].append(ev)
                    merged_any = True
            if not merged_any:
                grouped.setdefault(_flight_instance_key(ev), []).append(ev)
        else:
            grouped.setdefault(_flight_instance_key(ev), []).append(ev)

    active_latest: list[GraphEvent] = []
    cancelled_groups: list[tuple[str, GraphEvent, tuple[GraphEvent, ...]]] = []
    for inst_key, group in sorted(grouped.items()):
        max_rev = max(e.revision for e in group)
        winners = [e for e in group if e.revision == max_rev]
        cancelled_winners = [e for e in winners if _is_cancelled(e)]
        if cancelled_winners:
            rep = sorted(cancelled_winners, key=lambda e: e.event_id)[-1]
            cancelled_groups.append((inst_key, rep, tuple(group)))
            continue
        if len(winners) > 1:
            winners = [sorted(winners, key=lambda e: e.event_id)[-1]]
        for w in winners:
            if _is_active(w):
                active_latest.append(w)
    return active_latest, cancelled_groups


def _select_latest_active_flights(trip_events: Sequence[GraphEvent]) -> list[GraphEvent]:
    """Keep ONLY the highest-revision active event per flight instance."""
    active, _cancelled = _resolve_latest_flights(trip_events)
    return active


def _flight_reference_scheduled_arrival(flight: GraphEvent, delay_min: int) -> datetime | None:
    if flight.scheduled_arrival_at is not None:
        return flight.scheduled_arrival_at
    if flight.estimated_arrival_at is not None:
        return flight.estimated_arrival_at - timedelta(minutes=max(0, delay_min))
    return None


def _transfer_explicitly_bound_to_flight(trf: GraphEvent) -> bool:
    return bool(trf.bound_flight_event_id or trf.bound_flight_instance_id)


def _transfer_matches_flight_window(flight: GraphEvent, trf: GraphEvent, ref_sched_arr: datetime | None) -> tuple[bool, float]:
    """Check whether `trf` can plausibly pair with `flight` and return `(matches, abs_offset_seconds)`.

    - Explicitly bound transfers (`bound_flight_event_id` / `bound_flight_instance_id`) are always paired to their
      target flight (after `_flight_binding_matches` and `_cities_compatible`).
    - Flight-number-matched transfers allow `abs(pickup - ref_sched_arr) <= 6h` when timestamps are known.
    - Unbound transfers (no explicit binding and no flight_number) enforce the asymmetric pickup window
      `[-30 min, +4 hours]` relative to `ref_sched_arr` (and never blindly match timestamp-less flights when
      `pickup_scheduled_at` is set), preventing morning/evening 660-min and cross-week 12,900-min false alarms.
    """
    explicit = _transfer_explicitly_bound_to_flight(trf)
    number_matched = bool(
        flight.flight_number and trf.flight_number and _norm_text(flight.flight_number) == _norm_text(trf.flight_number)
    )
    if trf.pickup_scheduled_at is not None and ref_sched_arr is not None:
        offset_s = (trf.pickup_scheduled_at - ref_sched_arr).total_seconds()
        if explicit:
            return True, abs(offset_s)
        if number_matched:
            return (abs(offset_s) <= _MAX_NUMBERED_TRANSFER_PICKUP_WINDOW_SECONDS), abs(offset_s)
        in_window = _MIN_UNBOUND_TRANSFER_PICKUP_OFFSET_SECONDS <= offset_s <= _MAX_UNBOUND_TRANSFER_PICKUP_OFFSET_SECONDS
        return in_window, abs(offset_s)
    if trf.pickup_scheduled_at is not None and ref_sched_arr is None:
        # Never blindly pair a timed unbound transfer against a timestamp-less flight.
        return (explicit or number_matched), 0.0
    return True, 0.0


def _flight_binding_matches(flight: GraphEvent, target: GraphEvent) -> bool:
    """Enforce explicit `bound_flight_event_id` / `bound_flight_instance_id` bindings when declared."""
    if target.bound_flight_event_id and target.bound_flight_event_id != flight.event_id:
        return False
    if target.bound_flight_instance_id:
        target_inst = _norm_text(target.bound_flight_instance_id)
        flight_inst = _norm_text(flight.flight_instance_id) if flight.flight_instance_id else ''
        derived_inst = _flight_instance_key(flight)
        if target_inst not in (flight_inst, _norm_text(derived_inst)):
            return False
    return True


def _flight_delay_minutes(flight: GraphEvent) -> int:
    computed = 0
    if flight.scheduled_arrival_at is not None and flight.estimated_arrival_at is not None:
        delta_s = (flight.estimated_arrival_at - flight.scheduled_arrival_at).total_seconds()
        computed = max(0, math.ceil(delta_s / 60.0)) if delta_s > 0 else 0
    explicit = max(0, flight.delay_minutes or 0)
    return max(computed, explicit)


def _check_rule_1_flight_delays_and_midnight(trip_events: Sequence[GraphEvent]) -> list[GraphConflict]:
    conflicts: list[GraphConflict] = []
    flights, cancelled_flight_groups = _resolve_latest_flights(trip_events)
    transfers = [e for e in trip_events if e.kind == 'transfer' and _is_active(e)]
    hotels = [e for e in trip_events if e.kind == 'hotel' and _is_active(e)]

    # Precompute flight timing metadata so unbound transfers pair ONLY to the single closest compatible active flight.
    flight_meta: list[tuple[GraphEvent, int, datetime | None, datetime | None]] = []
    for flight in flights:
        delay_min = _flight_delay_minutes(flight)
        effective_arr = (
            flight.estimated_arrival_at
            if flight.estimated_arrival_at is not None
            else (
                flight.scheduled_arrival_at + timedelta(minutes=delay_min)
                if flight.scheduled_arrival_at is not None
                else None
            )
        )
        ref_sched_arr = _flight_reference_scheduled_arrival(flight, delay_min)
        flight_meta.append((flight, delay_min, effective_arr, ref_sched_arr))

    # For each unbound transfer, determine its single closest compatible active flight (if any).
    best_unbound_flight_for_trf: dict[str, str] = {}
    for trf in transfers:
        if _transfer_explicitly_bound_to_flight(trf) or trf.flight_number:
            continue
        candidates: list[tuple[float, str]] = []
        for flight, _delay_min, _eff, ref_sched_arr in flight_meta:
            if not _flight_binding_matches(flight, trf):
                continue
            if not _cities_compatible(flight, trf):
                continue
            ok, dist = _transfer_matches_flight_window(flight, trf, ref_sched_arr)
            if ok:
                candidates.append((dist, flight.event_id))
        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1]))
            best_unbound_flight_for_trf[trf.event_id] = candidates[0][1]

    for flight, delay_min, effective_arr, ref_sched_arr in flight_meta:
        if effective_arr is None and delay_min <= 0:
            continue

        flight_city = _event_city_token(flight)
        flight_inst = _flight_instance_key(flight)

        # 1a. Flight delay -> transfer free wait overrun (bound to flight instance, destination city & asymmetric window)
        for trf in transfers:
            if not _flight_binding_matches(flight, trf):
                continue
            if not _cities_compatible(flight, trf):
                continue
            if flight.flight_number and trf.flight_number:
                if _norm_text(flight.flight_number) != _norm_text(trf.flight_number):
                    continue
            if not _transfer_explicitly_bound_to_flight(trf) and not trf.flight_number:
                if best_unbound_flight_for_trf.get(trf.event_id) != flight.event_id:
                    continue
            else:
                ok, _dist = _transfer_matches_flight_window(flight, trf, ref_sched_arr)
                if not ok:
                    continue
            free_wait = trf.free_wait_minutes
            if free_wait is None:
                continue
            overrun = 0
            if trf.pickup_scheduled_at is not None and effective_arr is not None:
                diff_seconds = (effective_arr - trf.pickup_scheduled_at).total_seconds()
                free_wait_seconds = free_wait * 60
                if diff_seconds > free_wait_seconds:
                    overrun = math.ceil((diff_seconds - free_wait_seconds) / 60.0)
            elif delay_min > free_wait:
                overrun = delay_min - free_wait

            if overrun > 0:
                ids = (flight.event_id, trf.event_id)
                fallback_note = trf.non_cn_contact_channel or 'in_app_or_dispatch_email'
                card: dict[str, object] = {
                    'title_en': 'Reconfirm delayed airport pickup',
                    'title_zh': '重新确认延误接机时间',
                    'flight_instance_id': flight_inst,
                    'overrun_minutes': overrun,
                    'free_wait_minutes': free_wait,
                    'delay_minutes': delay_min,
                    'recommended_actions': [
                        'Notify transfer dispatch with updated landing time immediately.',
                        'Confirm whether driver waits or a replacement pickup slot is needed.',
                    ],
                    'fallback_channels': [fallback_note],
                    'block_new_order': False,
                    'must_reconcile_first': False,
                }
                if flight_city and flight_city.startswith('CN_'):
                    card['destination_city_key'] = flight_city
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_1_FLIGHT_DELAY_TRANSFER', 'FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED', ids),
                        rule_id='RULE_1_FLIGHT_DELAY_TRANSFER',
                        code='FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED',
                        severity='high',
                        affected_event_ids=ids,
                        summary_en=(
                            f'Flight delay ({delay_min} min) exceeds transfer free wait '
                            f'({free_wait} min) by {overrun} min.'
                        ),
                        summary_zh=(
                            f'航班延误（{delay_min} 分钟）超出接机免费等时（{free_wait} 分钟）约 {overrun} 分钟，'
                            '存在无人接机或加收等待费风险。'
                        ),
                        suggestion_card=card,
                    )
                )

        # 1b. Flight cross-midnight / delayed landing -> hotel room hold & date trap
        # Strictly bound to: (1) specific flight instance, (2) destination canonical city_key,
        # and (3) valid hotel check-in window (NEVER flags already-checked-out prior-city hotels!).
        if effective_arr is None:
            continue
        tz = _local_tz(flight.local_tz_offset_hours)
        eff_local = effective_arr.astimezone(tz)
        sched_local = flight.scheduled_arrival_at.astimezone(tz) if flight.scheduled_arrival_at else None
        pushed_past_midnight = sched_local is not None and eff_local.date() > sched_local.date()
        is_late_window = eff_local.hour >= 23 or eff_local.hour < 6
        prev_night_date = eff_local.date() - timedelta(days=1)

        for hotel in hotels:
            if hotel.checkin_date is None:
                continue
            if not _flight_binding_matches(flight, hotel):
                continue
            if not _cities_compatible(flight, hotel):
                continue

            # Exclude hotels whose stay has ALREADY ended before the flight lands (or before scheduled arrival).
            eff_checkout = _effective_checkout_at(hotel)
            if eff_checkout is not None:
                if effective_arr.astimezone(timezone.utc) >= eff_checkout:
                    continue
                if flight.scheduled_arrival_at is not None and flight.scheduled_arrival_at.astimezone(timezone.utc) >= eff_checkout:
                    continue

            early_am_same_day_trap = (
                hotel.checkin_date == eff_local.date() and eff_local.hour < 6
            )
            # Exempt early-AM same-day trap if the traveler ALREADY holds another active compatible-city hotel
            # covering the prior night (prev_night_date -> eff_local.date()).
            if early_am_same_day_trap:
                has_prior_night_cover = any(
                    other_h.event_id != hotel.event_id
                    and other_h.checkin_date is not None
                    and other_h.checkin_date <= prev_night_date
                    and (other_h.checkout_date is None or other_h.checkout_date >= eff_local.date())
                    and _cities_compatible(flight, other_h)
                    and _cities_compatible(hotel, other_h)
                    and (
                        _effective_checkout_at(other_h) is None
                        or effective_arr.astimezone(timezone.utc) < _effective_checkout_at(other_h)
                    )
                    for other_h in hotels
                )
                if has_prior_night_cover:
                    early_am_same_day_trap = False

            cross_midnight_hold_risk = (
                (pushed_past_midnight and sched_local is not None and hotel.checkin_date == sched_local.date())
                or (
                    hotel.checkin_date == prev_night_date
                    and eff_local.hour < 6
                    and not hotel.late_arrival_note_present
                )
                or (
                    hotel.checkin_date == eff_local.date()
                    and eff_local.hour >= 23
                    and not hotel.late_arrival_note_present
                )
            )

            if early_am_same_day_trap:
                prev_night = prev_night_date.isoformat()
                ids = (flight.event_id, hotel.event_id)
                early_card: dict[str, object] = {
                    'title_en': 'Early-AM landing hotel date trap',
                    'title_zh': '凌晨落地酒店入住日期提醒',
                    'flight_instance_id': flight_inst,
                    'landing_local': eff_local.isoformat(),
                    'booked_checkin_date': hotel.checkin_date.isoformat(),
                    'recommended_checkin_date': prev_night,
                    'recommended_actions': [
                        f'Confirm whether you need room access before afternoon on {hotel.checkin_date.isoformat()}.',
                        f'If yes, add or adjust check-in to {prev_night} with an explicit late_arrival_note.',
                    ],
                    'fallback_channels': [],
                    'block_new_order': False,
                    'must_reconcile_first': False,
                }
                if flight_city and flight_city.startswith('CN_'):
                    early_card['destination_city_key'] = flight_city
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_1_FLIGHT_DELAY_HOTEL', 'HOTEL_EARLY_AM_DATE_TRAP', ids),
                        rule_id='RULE_1_FLIGHT_DELAY_HOTEL',
                        code='HOTEL_EARLY_AM_DATE_TRAP',
                        severity='high',
                        affected_event_ids=ids,
                        summary_en=(
                            f'Flight lands at {eff_local.strftime("%Y-%m-%d %H:%M")} local time, but hotel '
                            f'check-in starts on {hotel.checkin_date.isoformat()} (standard afternoon). '
                            f'Book {prev_night} night with late-arrival hold to check in immediately.'
                        ),
                        summary_zh=(
                            f'航班预计当地时间 {eff_local.strftime("%Y-%m-%d %H:%M")} 抵达，'
                            f'但酒店入住日为 {hotel.checkin_date.isoformat()}（通常下午才可办理）。'
                            f'如需落地即入住，须订前一晚（{prev_night}）并备注跨日留房。'
                        ),
                        suggestion_card=early_card,
                    )
                )
            elif cross_midnight_hold_risk and (is_late_window or pushed_past_midnight):
                ids = (flight.event_id, hotel.event_id)
                if hotel.late_arrival_note_present:
                    summary_en = (
                        f'Arrival at {eff_local.strftime("%Y-%m-%d %H:%M")} local time pushed past midnight; '
                        'reconfirm that the existing late-arrival note covers the updated arrival time.'
                    )
                    summary_zh = (
                        f'预计当地时间 {eff_local.strftime("%Y-%m-%d %H:%M")} 抵达（跨午夜），'
                        '请再次向酒店确认既有晚到备注覆盖最新抵达时间并保留房间。'
                    )
                else:
                    summary_en = (
                        f'Arrival at {eff_local.strftime("%Y-%m-%d %H:%M")} local time risks '
                        'past-midnight no-show cancellation without explicit hotel room-hold confirmation.'
                    )
                    summary_zh = (
                        f'预计当地时间 {eff_local.strftime("%Y-%m-%d %H:%M")} 抵达，'
                        '存在过午夜未到店被酒店判定 no-show 取消的风险，请立即确认跨日留房。'
                    )
                midnight_card: dict[str, object] = {
                    'title_en': 'Protect hotel room past midnight',
                    'title_zh': '立即确认酒店跨午夜留房',
                    'flight_instance_id': flight_inst,
                    'landing_local': eff_local.isoformat(),
                    'booked_checkin_date': hotel.checkin_date.isoformat(),
                    'late_arrival_note_present': hotel.late_arrival_note_present,
                    'recommended_actions': [
                        'Send an explicit late_arrival_note confirming arrival after midnight.',
                        'Keep written hotel confirmation of guaranteed room hold.',
                    ],
                    'fallback_channels': [],
                    'block_new_order': False,
                    'must_reconcile_first': False,
                }
                if flight_city and flight_city.startswith('CN_'):
                    midnight_card['destination_city_key'] = flight_city
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_1_FLIGHT_DELAY_HOTEL', 'FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK', ids),
                        rule_id='RULE_1_FLIGHT_DELAY_HOTEL',
                        code='FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK',
                        severity='high',
                        affected_event_ids=ids,
                        summary_en=summary_en,
                        summary_zh=summary_zh,
                        suggestion_card=midnight_card,
                    )
                )

    # 1c. Cancelled flight -> active airport transfer orphan warning (never silently drop orphaned pickups)
    for inst_key, cancelled_flt, group in cancelled_flight_groups:
        group_event_ids = {e.event_id for e in group}
        group_flight_numbers = {_norm_text(e.flight_number) for e in group if e.flight_number}
        ref_sched = cancelled_flt.scheduled_arrival_at
        if ref_sched is None:
            dated_members = sorted(
                (e for e in group if e.scheduled_arrival_at is not None),
                key=lambda e: (e.revision, e.event_id),
            )
            ref_sched = dated_members[-1].scheduled_arrival_at if dated_members else None
        flt_city = next((_event_city_token(e) for e in (cancelled_flt, *group) if _event_city_token(e) is not None), None)

        for trf in transfers:
            if not all(_cities_compatible(m, trf) for m in group):
                continue
            explicit_match = (
                (trf.bound_flight_event_id in group_event_ids)
                or (
                    bool(trf.bound_flight_instance_id)
                    and any(_flight_binding_matches(m, trf) for m in group)
                )
            )
            if _transfer_explicitly_bound_to_flight(trf) and not explicit_match:
                continue
            number_match = bool(trf.flight_number and _norm_text(trf.flight_number) in group_flight_numbers)
            if trf.flight_number and group_flight_numbers and not number_match and not explicit_match:
                continue
            if not explicit_match:
                if number_match:
                    if trf.pickup_scheduled_at is not None and ref_sched is not None:
                        if abs((trf.pickup_scheduled_at - ref_sched).total_seconds()) > _MAX_NUMBERED_TRANSFER_PICKUP_WINDOW_SECONDS:
                            continue
                else:
                    # Unbound transfer: only flag if it falls in the cancelled flight's arrival window and is not
                    # paired to another active flight in this trip.
                    if trf.event_id in best_unbound_flight_for_trf:
                        continue
                    if trf.pickup_scheduled_at is None or ref_sched is None:
                        continue
                    offset_s = (trf.pickup_scheduled_at - ref_sched).total_seconds()
                    if not (_MIN_UNBOUND_TRANSFER_PICKUP_OFFSET_SECONDS <= offset_s <= _MAX_UNBOUND_TRANSFER_PICKUP_OFFSET_SECONDS):
                        continue

            ids = (cancelled_flt.event_id, trf.event_id)
            fallback_note = trf.non_cn_contact_channel or 'in_app_or_dispatch_email'
            orphan_card: dict[str, object] = {
                'title_en': 'Cancel or reschedule orphaned airport transfer',
                'title_zh': '取消或改期受航班取消影响的接机订单',
                'flight_instance_id': inst_key,
                'flight_status': cancelled_flt.status,
                'recommended_actions': [
                    'Cancel or reschedule the active airport transfer tied to the cancelled flight.',
                    'Update transfer dispatch once your replacement flight number and arrival time are confirmed.',
                ],
                'fallback_channels': [fallback_note],
                'block_new_order': False,
                'must_reconcile_first': False,
            }
            if flt_city and flt_city.startswith('CN_'):
                orphan_card['destination_city_key'] = flt_city
            conflicts.append(
                GraphConflict(
                    conflict_id=_conflict_id('RULE_1_FLIGHT_CANCELLED_TRANSFER', 'FLIGHT_CANCELLED_ORPHAN_TRANSFER', ids),
                    rule_id='RULE_1_FLIGHT_CANCELLED_TRANSFER',
                    code='FLIGHT_CANCELLED_ORPHAN_TRANSFER',
                    severity='high',
                    affected_event_ids=ids,
                    summary_en=(
                        f'Flight {cancelled_flt.flight_number or inst_key} is {cancelled_flt.status}, '
                        'leaving an active airport transfer orphaned.'
                    ),
                    summary_zh=(
                        f'关联航班 {cancelled_flt.flight_number or inst_key} 状态为 {cancelled_flt.status}，'
                        '当前接机订单已成孤儿订单，请及时取消或改期。'
                    ),
                    suggestion_card=orphan_card,
                )
            )
    return conflicts


def _check_rule_2_hotel_changes(trip_events: Sequence[GraphEvent]) -> list[GraphConflict]:
    conflicts: list[GraphConflict] = []
    hotels = [e for e in trip_events if e.kind == 'hotel']
    transfers = [e for e in trip_events if e.kind == 'transfer' and _is_active(e)]
    luggage_orders = [e for e in trip_events if e.kind == 'luggage_delivery' and _is_active(e)]

    for hotel in hotels:
        cancelled = _is_cancelled(hotel)
        modified = (
            hotel.status == 'MODIFIED'
            or hotel.previous_hotel_name is not None
            or hotel.previous_hotel_address is not None
            or hotel.previous_checkin_date is not None
            or hotel.previous_checkout_at is not None
        )

        if cancelled or modified:
            target_name = hotel.hotel_name if cancelled else hotel.previous_hotel_name
            target_addr = hotel.hotel_address if cancelled else hotel.previous_hotel_address
            target_checkin = hotel.checkin_date if cancelled else hotel.previous_checkin_date
            target_checkout = hotel.checkout_date if cancelled else None

            for trf in transfers:
                if not _cities_compatible(hotel, trf):
                    continue
                name_or_addr_match = _hotel_matches(
                    trf.dropoff_hotel_name,
                    trf.dropoff_hotel_address,
                    target_name,
                    target_addr,
                )
                date_match = False
                if trf.dropoff_date is not None and target_checkin is not None:
                    if cancelled and target_checkout is not None:
                        date_match = target_checkin <= trf.dropoff_date < target_checkout
                    elif trf.dropoff_date == target_checkin:
                        date_match = True
                date_only_modified_match = (
                    not cancelled
                    and hotel.previous_checkin_date is not None
                    and hotel.checkin_date != hotel.previous_checkin_date
                    and trf.dropoff_date == hotel.previous_checkin_date
                    and (
                        not trf.dropoff_hotel_name
                        or _hotel_matches(
                            trf.dropoff_hotel_name,
                            trf.dropoff_hotel_address,
                            hotel.hotel_name,
                            hotel.hotel_address,
                        )
                    )
                )
                if name_or_addr_match or (cancelled and date_match and not trf.dropoff_hotel_name) or date_only_modified_match:
                    ids = (hotel.event_id, trf.event_id)
                    reason = 'cancelled hotel' if cancelled else 'previous hotel/date before modification'
                    conflicts.append(
                        GraphConflict(
                            conflict_id=_conflict_id('RULE_2_HOTEL_CHANGE_TRANSFER', 'HOTEL_CHANGE_STALE_TRANSFER', ids),
                            rule_id='RULE_2_HOTEL_CHANGE_TRANSFER',
                            code='HOTEL_CHANGE_STALE_TRANSFER',
                            severity='high',
                            affected_event_ids=ids,
                            summary_en=f'Active transfer still points to {reason}.',
                            summary_zh='关联接送机订单仍指向已取消或修改前的旧酒店/旧日期，请立即核对并更新。',
                            suggestion_card={
                                'title_en': 'Update transfer destination/date',
                                'title_zh': '更新接送机目的地与日期',
                                'recommended_actions': [
                                    'Update the transfer drop-off hotel and exact Chinese address.',
                                    'Verify pickup date matches the active hotel reservation.',
                                ],
                                'fallback_channels': [trf.non_cn_contact_channel] if trf.non_cn_contact_channel else [],
                                'block_new_order': False,
                                'must_reconcile_first': False,
                            },
                        )
                    )

        # SF Express luggage delivery conflicts
        for lug in luggage_orders:
            if not _cities_compatible(hotel, lug):
                continue
            matches_hotel = (
                _hotel_matches(lug.receiver_hotel_name, lug.receiver_hotel_address, hotel.hotel_name, hotel.hotel_address)
                or (
                    not lug.receiver_hotel_name
                    and (_event_city_token(lug) is not None and _event_city_token(lug) == _event_city_token(hotel))
                )
            )
            matches_previous_hotel = (
                not cancelled
                and modified
                and bool(hotel.previous_hotel_name or hotel.previous_hotel_address)
                and _hotel_matches(
                    lug.receiver_hotel_name,
                    lug.receiver_hotel_address,
                    hotel.previous_hotel_name,
                    hotel.previous_hotel_address,
                )
                and not _hotel_matches(
                    lug.receiver_hotel_name,
                    lug.receiver_hotel_address,
                    hotel.hotel_name,
                    hotel.hotel_address,
                )
            )
            if cancelled and matches_hotel:
                ids = (hotel.event_id, lug.event_id)
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_2_HOTEL_CHANGE_LOGISTICS', 'HOTEL_CANCELLED_LUGGAGE_CONFLICT', ids),
                        rule_id='RULE_2_HOTEL_CHANGE_LOGISTICS',
                        code='HOTEL_CANCELLED_LUGGAGE_CONFLICT',
                        severity='critical',
                        affected_event_ids=ids,
                        summary_en='SF luggage delivery targets a cancelled hotel.',
                        summary_zh='顺丰行李直送收件酒店已取消，请立即拦截或改派至新酒店/机场寄存点。',
                        suggestion_card={
                            'title_en': 'Redirect luggage delivery',
                            'title_zh': '改派顺丰行李直送目的地',
                            'recommended_actions': [
                                'Stop or reroute the SF luggage waybill before courier dispatch.',
                                'Confirm the new hotel front desk handover note (no room number).',
                            ],
                            'fallback_channels': [],
                            'block_new_order': True,
                            'must_reconcile_first': False,
                        },
                    )
                )
            elif matches_previous_hotel:
                ids = (hotel.event_id, lug.event_id)
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_2_HOTEL_CHANGE_LOGISTICS', 'HOTEL_CHANGE_STALE_LUGGAGE', ids),
                        rule_id='RULE_2_HOTEL_CHANGE_LOGISTICS',
                        code='HOTEL_CHANGE_STALE_LUGGAGE',
                        severity='critical',
                        affected_event_ids=ids,
                        summary_en='SF luggage delivery still targets the previous hotel before modification.',
                        summary_zh='顺丰行李直送收件酒店仍为修改前的旧酒店，请立即改派至新酒店准确地址。',
                        suggestion_card={
                            'title_en': 'Update luggage delivery hotel',
                            'title_zh': '更新顺丰行李直送收件酒店',
                            'recommended_actions': [
                                'Reroute the SF luggage waybill to the updated hotel address immediately.',
                            ],
                            'fallback_channels': [],
                            'block_new_order': True,
                            'must_reconcile_first': False,
                        },
                    )
                )
            elif not cancelled and matches_hotel and lug.promised_delivery_at is not None:
                eff_checkout = _effective_checkout_at(hotel)
                if eff_checkout is not None and lug.promised_delivery_at.astimezone(timezone.utc) >= eff_checkout:
                    ids = (hotel.event_id, lug.event_id)
                    conflicts.append(
                        GraphConflict(
                            conflict_id=_conflict_id('RULE_2_HOTEL_CHANGE_LOGISTICS', 'LUGGAGE_DELIVERY_AFTER_CHECKOUT', ids),
                            rule_id='RULE_2_HOTEL_CHANGE_LOGISTICS',
                            code='LUGGAGE_DELIVERY_AFTER_CHECKOUT',
                            severity='critical',
                            affected_event_ids=ids,
                            summary_en=(
                                'SF luggage promised delivery is at or after the active hotel checkout time.'
                            ),
                            summary_zh='顺丰行李预计送达时间不早于当前退房时间，存在退房后无法签收风险。',
                            suggestion_card={
                                'title_en': 'Luggage arrives after checkout',
                                'title_zh': '行李送达晚于退房时间预警',
                                'promised_delivery_at': lug.promised_delivery_at.astimezone(timezone.utc).isoformat(),
                                'checkout_at': eff_checkout.isoformat(),
                                'recommended_actions': [
                                    'Reschedule courier delivery earlier than checkout_at, or switch destination to the airport counter.',
                                ],
                                'fallback_channels': [],
                                'block_new_order': True,
                                'must_reconcile_first': False,
                            },
                        )
                    )
    return conflicts


def _check_rule_3_no_cn_phone(trip_events: Sequence[GraphEvent], *, traveler_has_cn_phone: bool | None) -> list[GraphConflict]:
    conflicts: list[GraphConflict] = []
    has_data_only_esim = any(e.kind == 'esim' and _is_active(e) and e.is_data_only_esim for e in trip_events)
    has_cn_phone = bool(traveler_has_cn_phone) or any(e.has_cn_phone for e in trip_events if _is_active(e))
    if has_cn_phone or not has_data_only_esim:
        return conflicts

    dependent_items = [
        e for e in trip_events
        if _is_active(e)
        and e.kind in ('transfer', 'luggage_delivery', 'attraction_ticket', 'voucher')
        and (e.requires_cn_phone_contact is not False)
        and (e.kind in ('transfer', 'luggage_delivery') or e.requires_cn_phone_contact is True)
    ]
    for item in dependent_items:
        esim_ids = tuple(e.event_id for e in trip_events if e.kind == 'esim' and _is_active(e) and e.is_data_only_esim)
        ids = (*esim_ids, item.event_id)
        non_cn_channel = (item.non_cn_contact_channel or '').strip()
        support_en = (item.support_24x7_en or '').strip()
        has_fallback = bool(non_cn_channel or support_en)
        fallback_channels: list[str] = []
        if non_cn_channel:
            fallback_channels.append(non_cn_channel)
        if support_en:
            fallback_channels.append('support_24x7_en')
        if not fallback_channels:
            fallback_channels.extend(('in_app_message', 'meet_and_greet_sign', 'hotel_front_desk_relay', 'email'))

        conflicts.append(
            GraphConflict(
                conflict_id=_conflict_id('RULE_3_NO_CN_PHONE_FALLBACK', 'DATA_ONLY_ESIM_NO_CN_PHONE_RISK', ids),
                rule_id='RULE_3_NO_CN_PHONE_FALLBACK',
                code='DATA_ONLY_ESIM_NO_CN_PHONE_RISK',
                severity='medium' if has_fallback else 'high',
                affected_event_ids=ids,
                summary_en=(
                    f'Trip uses a data-only eSIM without a +86 local number, but {item.kind} may need domestic phone contact.'
                ),
                summary_zh=(
                    f'当前仅配置纯数据 eSIM（无 +86 大陆手机号），{item.kind} 可能需国内电话联络，请备妥无 +86 兜底联络方式。'
                ),
                suggestion_card={
                    'title_en': 'No +86 mobile fallback contact plan',
                    'title_zh': '无 +86 手机号联系兜底方案',
                    'has_non_cn_fallback': has_fallback,
                    'fallback_channels': fallback_channels,
                    'recommended_actions': [
                        'Confirm carrier supports non-+86 contact (meet-and-greet sign, WhatsApp, in-app chat, or email).',
                        'Share hotel front desk phone only with explicit handover note (never room number).',
                    ],
                    'block_new_order': False,
                    'must_reconcile_first': False,
                },
            )
        )
    return conflicts


def _check_rule_4_similar_hotels_and_unknown_orders(trip_events: Sequence[GraphEvent]) -> list[GraphConflict]:
    conflicts: list[GraphConflict] = []

    # 4a. Same / similar hotel name with different addresses in the same city.
    active_hotels = [e for e in trip_events if e.kind == 'hotel' and _is_active(e) and e.hotel_name]
    for idx in range(len(active_hotels)):
        for jdx in range(idx + 1, len(active_hotels)):
            a, b = active_hotels[idx], active_hotels[jdx]
            if not _cities_compatible(a, b):
                continue
            if not (a.hotel_address and b.hotel_address):
                continue
            if _norm_text(a.hotel_address) == _norm_text(b.hotel_address):
                continue
            if _hotels_similar(a.hotel_name, b.hotel_name):
                ids = (a.event_id, b.event_id)
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_4_SIMILAR_HOTEL_ADDRESS', 'SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT', ids),
                        rule_id='RULE_4_SIMILAR_HOTEL_ADDRESS',
                        code='SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT',
                        severity='high',
                        affected_event_ids=ids,
                        summary_en=(
                            f'Similar hotel names ("{a.hotel_name}" vs "{b.hotel_name}") have different addresses; '
                            'verify exact branch before dispatching transfers or luggage.'
                        ),
                        summary_zh=(
                            f'检测到同城同名/近名酒店（"{a.hotel_name}" 与 "{b.hotel_name}"）但地址不同，'
                            '请以完整中文门牌地址为准核对分店，避免打车或寄行李走错。'
                        ),
                        suggestion_card={
                            'title_en': 'Verify hotel branch by exact address',
                            'title_zh': '核对同名/近名酒店准确地址',
                            'addresses': [a.hotel_address, b.hotel_address],
                            'recommended_actions': [
                                'Match booking confirmation address word-for-word before boarding a taxi or shipping luggage.',
                                'Show exact Chinese street address, not just the hotel brand name.',
                            ],
                            'fallback_channels': [],
                            'block_new_order': False,
                            'must_reconcile_first': False,
                        },
                    )
                )

    # 4a-bis. Active hotel vs transfer dropoff hotel with similar name but different address in same city.
    active_transfers = [e for e in trip_events if e.kind == 'transfer' and _is_active(e)]
    for hotel in active_hotels:
        if not hotel.hotel_address:
            continue
        for trf in active_transfers:
            if not _cities_compatible(hotel, trf):
                continue
            if not (trf.dropoff_hotel_name and trf.dropoff_hotel_address):
                continue
            if _norm_text(hotel.hotel_address) == _norm_text(trf.dropoff_hotel_address):
                continue
            if _hotels_similar(hotel.hotel_name, trf.dropoff_hotel_name):
                ids = (hotel.event_id, trf.event_id)
                fallback_channel = (trf.non_cn_contact_channel or '').strip()
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_4_SIMILAR_HOTEL_ADDRESS', 'SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT', ids),
                        rule_id='RULE_4_SIMILAR_HOTEL_ADDRESS',
                        code='SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT',
                        severity='high',
                        affected_event_ids=ids,
                        summary_en=(
                            f'Transfer dropoff "{trf.dropoff_hotel_name}" resembles hotel "{hotel.hotel_name}" '
                            'but addresses do not match.'
                        ),
                        summary_zh=(
                            f'接机送达酒店"{trf.dropoff_hotel_name}"与已订酒店"{hotel.hotel_name}"近名但地址不一致，请核对准确分店。'
                        ),
                        suggestion_card={
                            'title_en': 'Confirm transfer drop-off branch address',
                            'title_zh': '核对接机下车分店地址',
                            'addresses': [hotel.hotel_address, trf.dropoff_hotel_address],
                            'recommended_actions': [
                                'Update the transfer destination to the exact confirmed hotel street address.',
                            ],
                            'fallback_channels': [fallback_channel] if fallback_channel else [],
                            'block_new_order': False,
                            'must_reconcile_first': False,
                        },
                    )
                )

    # 4a-ter. Active hotel vs luggage_delivery receiver hotel with similar name but different address in same city.
    active_luggage = [e for e in trip_events if e.kind == 'luggage_delivery' and _is_active(e)]
    for hotel in active_hotels:
        if not hotel.hotel_address:
            continue
        for lug in active_luggage:
            if not _cities_compatible(hotel, lug):
                continue
            if not (lug.receiver_hotel_name and lug.receiver_hotel_address):
                continue
            if _norm_text(hotel.hotel_address) == _norm_text(lug.receiver_hotel_address):
                continue
            if _hotels_similar(hotel.hotel_name, lug.receiver_hotel_name):
                ids = (hotel.event_id, lug.event_id)
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_4_SIMILAR_HOTEL_ADDRESS', 'SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT', ids),
                        rule_id='RULE_4_SIMILAR_HOTEL_ADDRESS',
                        code='SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT',
                        severity='high',
                        affected_event_ids=ids,
                        summary_en=(
                            f'Luggage receiver "{lug.receiver_hotel_name}" resembles hotel "{hotel.hotel_name}" '
                            'but addresses do not match.'
                        ),
                        summary_zh=(
                            f'行李寄送收件酒店"{lug.receiver_hotel_name}"与已订酒店"{hotel.hotel_name}"近名但地址不一致，请核对准确分店。'
                        ),
                        suggestion_card={
                            'title_en': 'Confirm luggage receiver branch address',
                            'title_zh': '核对行李收件分店地址',
                            'addresses': [hotel.hotel_address, lug.receiver_hotel_address],
                            'recommended_actions': [
                                'Update the luggage waybill destination to the exact confirmed hotel street address.',
                            ],
                            'fallback_channels': [],
                            'block_new_order': False,
                            'must_reconcile_first': False,
                        },
                    )
                )

    # 4b. UNKNOWN timeout order duplicate-purchase guard.
    unknown_orders = [e for e in trip_events if e.status == 'UNKNOWN']
    for unk in unknown_orders:
        ids = (unk.event_id,)
        conflicts.append(
            GraphConflict(
                conflict_id=_conflict_id('RULE_4_UNKNOWN_ORDER_GUARD', 'UNKNOWN_ORDER_RECONCILE_REQUIRED', ids),
                rule_id='RULE_4_UNKNOWN_ORDER_GUARD',
                code='UNKNOWN_ORDER_RECONCILE_REQUIRED',
                severity='critical',
                affected_event_ids=ids,
                summary_en=(
                    'Order is in UNKNOWN timeout state after payment/submission. Do NOT rebook; '
                    'reconcile using the original client_request_id or wait for authoritative webhook.'
                ),
                summary_zh=(
                    '已收到支付或提交结果，当前订单处于 UNKNOWN 核实中，严禁重复下单；'
                    '请先凭原 client_request_id 查单对账或等待供应商 Webhook 终态。'
                ),
                suggestion_card={
                    'title_en': 'Do not rebook while verifying',
                    'title_zh': '核实中请勿重复下单',
                    'order_status': 'UNKNOWN',
                    'client_request_id': unk.client_request_id,
                    'recommended_actions': [
                        'Check existing order status with the original client_request_id.',
                        'Wait for authoritative webhook verdict before submitting any replacement booking.',
                    ],
                    'fallback_channels': [],
                    'block_new_order': True,
                    'must_reconcile_first': True,
                },
            )
        )
        # Check potential duplicate purchase alongside UNKNOWN order.
        for other in trip_events:
            if other.event_id == unk.event_id or _is_cancelled(other):
                continue
            same_group = bool(unk.idempotency_group and unk.idempotency_group == other.idempotency_group)
            dates_overlap = True
            if (
                unk.checkin_date is not None
                and unk.checkout_date is not None
                and other.checkin_date is not None
                and other.checkout_date is not None
            ):
                dates_overlap = unk.checkin_date < other.checkout_date and other.checkin_date < unk.checkout_date
            same_supplier_kind = (
                other.kind == unk.kind
                and bool(unk.supplier_id)
                and other.supplier_id == unk.supplier_id
                and other.status in ('QUOTED', 'PAYMENT_PENDING', 'PAID', 'BOOKING', 'CONFIRMED')
                and _cities_compatible(unk, other)
                and dates_overlap
            )
            if same_group or same_supplier_kind:
                pair_ids = (unk.event_id, other.event_id)
                conflicts.append(
                    GraphConflict(
                        conflict_id=_conflict_id('RULE_4_UNKNOWN_ORDER_GUARD', 'UNKNOWN_ORDER_DUPLICATE_RISK', pair_ids),
                        rule_id='RULE_4_UNKNOWN_ORDER_GUARD',
                        code='UNKNOWN_ORDER_DUPLICATE_RISK',
                        severity='critical',
                        affected_event_ids=pair_ids,
                        summary_en=(
                            'Another active or pending order overlaps an UNKNOWN timeout order; '
                            'high risk of double charge / duplicate booking.'
                        ),
                        summary_zh='检测到与 UNKNOWN 超时订单重叠的新订单/待支付单，存在重复扣款或重复出单高风险。',
                        suggestion_card={
                            'title_en': 'Block duplicate purchase',
                            'title_zh': '拦截疑似重复下单',
                            'recommended_actions': [
                                'Do not pay or submit the overlapping order until the UNKNOWN order resolves.',
                            ],
                            'fallback_channels': [],
                            'block_new_order': True,
                            'must_reconcile_first': True,
                        },
                    )
                )

    return conflicts


def _layover_recommended_tier(net_window_mins: int) -> str | None:
    if net_window_mins < _LAYOVER_MIN_NET_CITY_WINDOW_MINS:
        return None
    if net_window_mins >= 420:
        return '7h'
    if net_window_mins >= 270:
        return '4.5h'
    return '2.5h'


def _check_rule_5_layover_turnback(trip_events: Sequence[GraphEvent]) -> list[GraphConflict]:
    """Rule 5 (#B01 Transit Flash): inbound flight cancel/delay window compression & fail-closed turnback checks."""
    conflicts: list[GraphConflict] = []
    layovers = [e for e in trip_events if e.kind == 'layover_turnback' and _is_active(e)]
    if not layovers:
        return conflicts

    active_flights, cancelled_flight_groups = _resolve_latest_flights(trip_events)

    for node in layovers:
        hub_label = node.hub_code or 'CN'
        terminal_label = node.terminal_code or ''
        hub_display = f'{hub_label} {terminal_label}'.strip()
        is_hkg = node.hub_code == 'HKG'
        outbound_norm = _norm_text(node.outbound_flight_number) if node.outbound_flight_number else ''

        # 5a. Check whether a bound or matching inbound flight was cancelled (fail-closed critical alert).
        cancelled_inbound_rep: GraphEvent | None = None
        for _inst_key, cancelled_rep, group in cancelled_flight_groups:
            if not all(_cities_compatible(m, node) for m in group):
                continue
            group_event_ids = {e.event_id for e in group}
            group_flight_numbers = {_norm_text(e.flight_number) for e in group if e.flight_number}
            if outbound_norm and outbound_norm in group_flight_numbers and not (
                node.bound_flight_event_id in group_event_ids or bool(node.bound_flight_instance_id)
            ):
                continue
            explicit_match = (
                (node.bound_flight_event_id in group_event_ids)
                or (
                    bool(node.bound_flight_instance_id)
                    and any(_flight_binding_matches(m, node) for m in group)
                )
            )
            if (node.bound_flight_event_id or node.bound_flight_instance_id) and not explicit_match:
                continue
            number_match = bool(node.flight_number and _norm_text(node.flight_number) in group_flight_numbers)
            if node.flight_number and group_flight_numbers and not number_match and not explicit_match:
                continue
            if not explicit_match and not number_match:
                dated_members = [m for m in group if m.scheduled_arrival_at is not None]
                if not dated_members or node.scheduled_arrival_at is None:
                    continue
                ref_arr = dated_members[-1].scheduled_arrival_at
                delta_s = (ref_arr - node.scheduled_arrival_at).total_seconds()
                if not (-_LAYOVER_INBOUND_MATCH_BEFORE_SECONDS <= delta_s <= _LAYOVER_INBOUND_MATCH_AFTER_SECONDS):
                    continue
            cancelled_inbound_rep = cancelled_rep
            break

        if cancelled_inbound_rep is not None:
            ids = (cancelled_inbound_rep.event_id, node.event_id)
            conflicts.append(
                GraphConflict(
                    conflict_id=_conflict_id('RULE_5_LAYOVER_TURNBACK', 'LAYOVER_INBOUND_FLIGHT_CANCELLED', ids),
                    rule_id='RULE_5_LAYOVER_TURNBACK',
                    code='LAYOVER_INBOUND_FLIGHT_CANCELLED',
                    severity='critical',
                    affected_event_ids=ids,
                    summary_en=(
                        f'Inbound flight {cancelled_inbound_rep.flight_number or cancelled_inbound_rep.event_id} '
                        f'for {hub_display} layover is {cancelled_inbound_rep.status}; reconfirm connection before planning any city outing.'
                    ),
                    summary_zh=(
                        f'{hub_display} 中转关联的前序抵达航班 {cancelled_inbound_rep.flight_number or cancelled_inbound_rep.event_id} '
                        f'状态为 {cancelled_inbound_rep.status}，请立即改签并取消进城微旅行计划。'
                    ),
                    suggestion_card={
                        'title_en': 'Inbound layover flight cancelled',
                        'title_zh': '前序中转航班已取消',
                        'hub_code': node.hub_code,
                        'terminal_code': node.terminal_code,
                        'flight_status': cancelled_inbound_rep.status,
                        'can_enter_city': False,
                        'recommended_actions': [
                            'Contact the operating airline to rebook your inbound and onward flights immediately.',
                            'Do not book city activities or transfers until replacement arrival & departure times are confirmed.',
                        ],
                        'fallback_channels': ['airline_rebooking_desk', 'airside_lounge'],
                        'border_discretion_notice': 'Temporary entry is subject to on-site airport immigration discretion.',
                        'block_new_order': True,
                        'must_reconcile_first': False,
                    },
                )
            )
            continue

        # 5b. Fail-closed A -> CN -> A roundtrip check on Mainland CN hubs (ineligible for 240h transit).
        if node.is_roundtrip_a_cn_a and not is_hkg:
            ids = (node.event_id,)
            conflicts.append(
                GraphConflict(
                    conflict_id=_conflict_id('RULE_5_LAYOVER_TURNBACK', 'LAYOVER_ROUNDTRIP_A_CN_A_INELIGIBLE', ids),
                    rule_id='RULE_5_LAYOVER_TURNBACK',
                    code='LAYOVER_ROUNDTRIP_A_CN_A_INELIGIBLE',
                    severity='critical',
                    affected_event_ids=ids,
                    summary_en=(
                        f'Itinerary at {hub_display} is roundtrip A->CN->A and does not qualify for '
                        '240-hour third-country transit entry; stay airside for lounge/dining.'
                    ),
                    summary_zh=(
                        f'{hub_display} 中转行程为 A→中国→A 往返，不符合 240 小时第三国过境免签规则；'
                        '强制建议留在航站楼隔离区内休息或使用贵宾厅，最终放行以边检现场裁量为准。'
                    ),
                    suggestion_card={
                        'title_en': 'Stay airside — A->CN->A ineligible for 240h transit',
                        'title_zh': '建议留在航站楼内（往返行程不适用 240h 过境）',
                        'hub_code': node.hub_code,
                        'terminal_code': node.terminal_code,
                        'can_enter_city': False,
                        'recommended_actions': [
                            'Stay airside and use terminal lounges, hourly rest pods, or airside dining.',
                            'Confirm your passport visa-free status with official NIA rules before queuing at immigration.',
                        ],
                        'fallback_channels': ['airside_lounge', 'airside_rest_pod', 'airside_dining'],
                        'border_discretion_notice': 'Temporary entry is subject to on-site airport immigration discretion.',
                        'block_new_order': True,
                        'must_reconcile_first': False,
                    },
                )
            )
            continue

        if node.next_departure_at is None:
            continue

        # Pair inbound flight accurately: respect explicit bindings, exclude outbound_flight_number,
        # and when unbound pick ONLY the single closest arrival flight inside the same-day window before next_departure_at.
        explicit_bound = bool(node.bound_flight_event_id or node.bound_flight_instance_id)
        matched_flight: GraphEvent | None = None
        unbound_candidates: list[tuple[float, str, GraphEvent]] = []
        for flt in active_flights:
            if not _flight_binding_matches(flt, node):
                continue
            if not _cities_compatible(flt, node):
                continue
            flt_norm = _norm_text(flt.flight_number) if flt.flight_number else ''
            if not explicit_bound and outbound_norm and flt_norm == outbound_norm:
                continue
            if node.flight_number and flt.flight_number:
                if _norm_text(node.flight_number) != flt_norm:
                    continue
            if explicit_bound or (node.flight_number and flt.flight_number):
                matched_flight = flt
                break
            # Unbound matching requires arrival timestamp within [-6h, +12h] of node.scheduled_arrival_at
            # and strictly before node.next_departure_at.
            flt_ref_arr = flt.scheduled_arrival_at or flt.estimated_arrival_at
            if flt_ref_arr is None or flt_ref_arr >= node.next_departure_at:
                continue
            if node.scheduled_arrival_at is not None:
                delta_s = (flt_ref_arr - node.scheduled_arrival_at).total_seconds()
                if not (-_LAYOVER_INBOUND_MATCH_BEFORE_SECONDS <= delta_s <= _LAYOVER_INBOUND_MATCH_AFTER_SECONDS):
                    continue
                unbound_candidates.append((abs(delta_s), flt.event_id, flt))
            else:
                gap_s = (node.next_departure_at - flt_ref_arr).total_seconds()
                if 0 < gap_s <= _LAYOVER_MAX_DURATION_MINS * 60:
                    unbound_candidates.append((gap_s, flt.event_id, flt))

        if matched_flight is None and unbound_candidates:
            unbound_candidates.sort(key=lambda item: (item[0], item[1]))
            matched_flight = unbound_candidates[0][2]

        sched_arr = node.scheduled_arrival_at or (matched_flight.scheduled_arrival_at if matched_flight else None)
        flight_delay_min = _flight_delay_minutes(matched_flight) if matched_flight else 0
        node_delay_min = _flight_delay_minutes(node)
        delay_min = max(flight_delay_min, node_delay_min)

        candidate_eff_arrs: list[datetime] = []
        if matched_flight is not None:
            if matched_flight.estimated_arrival_at is not None:
                candidate_eff_arrs.append(matched_flight.estimated_arrival_at)
            elif matched_flight.scheduled_arrival_at is not None:
                candidate_eff_arrs.append(matched_flight.scheduled_arrival_at + timedelta(minutes=flight_delay_min))
        if node.estimated_arrival_at is not None:
            candidate_eff_arrs.append(node.estimated_arrival_at)
        elif sched_arr is not None:
            candidate_eff_arrs.append(sched_arr + timedelta(minutes=delay_min))

        if not candidate_eff_arrs:
            continue
        effective_arr = max(candidate_eff_arrs, key=lambda dt: dt.astimezone(timezone.utc))
        baseline_arr = sched_arr if sched_arr is not None else (effective_arr - timedelta(minutes=delay_min))

        affected_ids = (matched_flight.event_id, node.event_id) if matched_flight else (node.event_id,)

        # 5c. Guard > 24h layover ceiling (Transit Flash applies strictly to <= 24h transits).
        scheduled_layover_mins = int((node.next_departure_at - baseline_arr).total_seconds() // 60)
        if scheduled_layover_mins > _LAYOVER_MAX_DURATION_MINS:
            conflicts.append(
                GraphConflict(
                    conflict_id=_conflict_id('RULE_5_LAYOVER_TURNBACK', 'LAYOVER_EXCEEDS_24H_WINDOW', affected_ids),
                    rule_id='RULE_5_LAYOVER_TURNBACK',
                    code='LAYOVER_EXCEEDS_24H_WINDOW',
                    severity='high',
                    affected_event_ids=affected_ids,
                    summary_en=(
                        f'Connection at {hub_display} spans {scheduled_layover_mins} min (> 24h); '
                        'use standard multi-day Trip planning and check full visa/240h stay rules.'
                    ),
                    summary_zh=(
                        f'{hub_display} 中转间隔 {scheduled_layover_mins} 分钟（超过 24 小时），'
                        '已超出闪电中转适用范围，请切换至标准多日行程规划并核验完整签证/240h 停留期。'
                    ),
                    suggestion_card={
                        'title_en': 'Over 24h — switch to standard Trip planner',
                        'title_zh': '超过 24 小时：请使用标准行程规划',
                        'hub_code': node.hub_code,
                        'terminal_code': node.terminal_code,
                        'scheduled_layover_minutes': scheduled_layover_mins,
                        'can_enter_city': False,
                        'recommended_actions': [
                            'Switch to standard Trip mode and verify multi-day hotel & 240h/visa stay limits.',
                        ],
                        'fallback_channels': ['standard_trip_planner'],
                        'block_new_order': False,
                        'must_reconcile_first': False,
                    },
                )
            )
            continue

        transfer_mins = node.live_transfer_minutes or _LAYOVER_DEFAULT_TRANSFER_MINS.get(node.hub_code or '', 42)
        buffered_return_mins = (transfer_mins * _LAYOVER_CONGESTION_NUM + _LAYOVER_CONGESTION_DEN - 1) // _LAYOVER_CONGESTION_DEN
        total_return_deduction = (
            node.intl_checkin_security_buffer_minutes + buffered_return_mins + node.luggage_pickup_minutes
        )
        latest_turnback_at = node.next_departure_at - timedelta(minutes=total_return_deduction)
        turnback_alert_at = latest_turnback_at - timedelta(minutes=_LAYOVER_TURNBACK_ALERT_LEAD_MINS)
        turnback_feasible = latest_turnback_at > effective_arr

        inbound_exit_mins = (
            _LAYOVER_INBOUND_EXIT_CHECKED_MINS if node.bags_checked_through else _LAYOVER_INBOUND_EXIT_RECLAIM_MINS
        )
        orig_city_arr = baseline_arr + timedelta(minutes=inbound_exit_mins + transfer_mins)
        eff_city_arr = effective_arr + timedelta(minutes=inbound_exit_mins + transfer_mins)

        original_net_mins = max(0, int((latest_turnback_at - orig_city_arr).total_seconds() // 60))
        compressed_net_mins = max(0, int((latest_turnback_at - eff_city_arr).total_seconds() // 60))

        tz = _local_tz(node.local_tz_offset_hours)
        turnback_local_iso = latest_turnback_at.astimezone(tz).isoformat() if turnback_feasible else None
        alert_local_iso = turnback_alert_at.astimezone(tz).isoformat() if turnback_feasible else None

        # 5d. Fail-closed when net spendable city window drops below 3.5h (210 min).
        if compressed_net_mins < _LAYOVER_MIN_NET_CITY_WINDOW_MINS or not turnback_feasible:
            conflicts.append(
                GraphConflict(
                    conflict_id=_conflict_id('RULE_5_LAYOVER_TURNBACK', 'LAYOVER_DELAY_COLLAPSED_CITY_WINDOW', affected_ids),
                    rule_id='RULE_5_LAYOVER_TURNBACK',
                    code='LAYOVER_DELAY_COLLAPSED_CITY_WINDOW',
                    severity='critical',
                    affected_event_ids=affected_ids,
                    summary_en=(
                        f'Layover at {hub_display} leaves only {compressed_net_mins} min net city time '
                        f'(below 210 min / 3.5h safety floor after {delay_min} min delay); stay airside.'
                    ),
                    summary_zh=(
                        f'{hub_display} 中转净进城窗口仅余 {compressed_net_mins} 分钟'
                        f'（延误 {delay_min} 分钟后低于 3.5 小时 / 210 分钟安全红线），强制劝阻进城，请改用航站楼贵宾厅/休息与美食。'
                    ),
                    suggestion_card={
                        'title_en': 'Do not leave airport — net city window below 3.5h',
                        'title_zh': '切勿进城：净进城窗口不足 3.5 小时',
                        'hub_code': node.hub_code,
                        'terminal_code': node.terminal_code,
                        'can_enter_city': False,
                        'delay_minutes': delay_min,
                        'original_net_window_minutes': original_net_mins,
                        'compressed_net_window_minutes': compressed_net_mins,
                        'latest_turnback_at': turnback_local_iso,
                        'turnback_alert_at': alert_local_iso,
                        'recommended_route_tier': None,
                        'recommended_actions': [
                            'Stay airside to avoid missing your onward international flight.',
                            'Use terminal lounges, hourly transit sleep pods, or airside dining instead.',
                        ],
                        'fallback_channels': ['airside_lounge', 'airside_rest_pod', 'airside_dining'],
                        'border_discretion_notice': 'Countdown is an estimate, not a flight-punctuality guarantee; border entry is subject to officer discretion.',
                        'block_new_order': True,
                        'must_reconcile_first': False,
                    },
                )
            )
        # 5e. Inbound delay compresses city window while remaining >= 210 min -> emit tightened plan alert.
        elif delay_min > 0 and compressed_net_mins < original_net_mins:
            tier = _layover_recommended_tier(compressed_net_mins)
            orig_tier = _layover_recommended_tier(original_net_mins)
            conflicts.append(
                GraphConflict(
                    conflict_id=_conflict_id('RULE_5_LAYOVER_TURNBACK', 'LAYOVER_DELAY_COMPRESSED_CITY_WINDOW', affected_ids),
                    rule_id='RULE_5_LAYOVER_TURNBACK',
                    code='LAYOVER_DELAY_COMPRESSED_CITY_WINDOW',
                    severity='high',
                    affected_event_ids=affected_ids,
                    summary_en=(
                        f'Inbound arrival delay ({delay_min} min) compressed {hub_display} city window from '
                        f'{original_net_mins} min to {compressed_net_mins} min; leave city by {turnback_local_iso}.'
                    ),
                    summary_zh=(
                        f'前序航班延误 {delay_min} 分钟，{hub_display} 净进城窗口由 {original_net_mins} 分钟压缩至 '
                        f'{compressed_net_mins} 分钟（建议微路线 {tier}），最晚返程上车红线为 {turnback_local_iso}。'
                    ),
                    suggestion_card={
                        'title_en': 'Layover city window compressed by arrival delay',
                        'title_zh': '前序航班延误已自动压缩进城窗口',
                        'hub_code': node.hub_code,
                        'terminal_code': node.terminal_code,
                        'can_enter_city': True,
                        'delay_minutes': delay_min,
                        'original_net_window_minutes': original_net_mins,
                        'compressed_net_window_minutes': compressed_net_mins,
                        'original_route_tier': orig_tier,
                        'recommended_route_tier': tier,
                        'latest_turnback_at': turnback_local_iso,
                        'turnback_alert_at': alert_local_iso,
                        'recommended_actions': [
                            f'Switch to the {tier} express-corridor micro-route within 15 min of airport rail.',
                            'Keep your terminal Chinese driver card ready and depart before the turnback redline.',
                        ],
                        'fallback_channels': ['terminal_driver_card', 'airport_express_rail'],
                        'border_discretion_notice': 'Countdown is an estimate, not a flight-punctuality guarantee; border entry is subject to officer discretion.',
                        'block_new_order': False,
                        'must_reconcile_first': False,
                    },
                )
            )

    return conflicts


def analyze_transaction_graph(
    events: Sequence[GraphEvent],
    *,
    traveler_has_cn_phone: bool | None = None,
) -> TransactionGraphReport:
    """Analyze traveler orders/events across trips and emit deterministic zero-PII conflict cards."""
    by_trip: dict[str, list[GraphEvent]] = {}
    for event in events:
        by_trip.setdefault(event.trip_id, []).append(event)

    all_conflicts: list[GraphConflict] = []
    has_unknown = any(e.status == 'UNKNOWN' for e in events)
    for trip_id in sorted(by_trip.keys()):
        trip_events = sorted(by_trip[trip_id], key=lambda e: (e.kind, e.event_id))
        all_conflicts.extend(_check_rule_1_flight_delays_and_midnight(trip_events))
        all_conflicts.extend(_check_rule_2_hotel_changes(trip_events))
        all_conflicts.extend(_check_rule_3_no_cn_phone(trip_events, traveler_has_cn_phone=traveler_has_cn_phone))
        all_conflicts.extend(_check_rule_4_similar_hotels_and_unknown_orders(trip_events))
        all_conflicts.extend(_check_rule_5_layover_turnback(trip_events))

    # Deduplicate deterministically and sort by severity then conflict_id.
    sev_rank = {'critical': 0, 'high': 1, 'medium': 2}
    unique: dict[str, GraphConflict] = {c.conflict_id: c for c in all_conflicts}
    ordered = tuple(sorted(unique.values(), key=lambda c: (sev_rank[c.severity], c.rule_id, c.conflict_id)))
    allow_new_rebooking = not any(bool(c.suggestion_card.get('must_reconcile_first')) for c in ordered)

    report = TransactionGraphReport(
        trip_ids=tuple(sorted(by_trip.keys())),
        conflicts=ordered,
        allow_new_rebooking=allow_new_rebooking,
        has_unknown_order=has_unknown,
    )
    assert_no_commerce_pii(report.to_dict(), context='transaction_graph.report')
    return report
