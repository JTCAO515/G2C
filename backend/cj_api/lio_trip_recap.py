"""R-3a (#2671): Pure recomputable trip recap with companion isolation and unseen deferral.

Rules enforced from Issue #2671 and `memory-plan-v3.md` section 6:
1. Count range: emit 2 to 4 recap items per ended trip; if fewer than 2 countable fact types
   qualify, return an empty tuple `()` (never pad or fabricate). More than 4 truncate to Top 4.
2. Recomputable counts (L1-1): every `RecapItem` carries `numerator`, `denominator`, `event_ids`,
   `matched_event_ids`, and deterministic Chinese/English templates whose numbers are strictly
   `(numerator, denominator)`. `recompute_and_verify(recap, events)` recomputes every count,
   ID set, template string, companion flag, and `auto_promote_long_term=False` from scratch.
3. Privacy gate: events touching health, medical, allergy, religion, dietary restrictions,
   mobility limitations, or identifiers are excluded and never counted in recap.
4. Companion isolation: whenever `has_companions=True` (trip-level or event-level), the recap
   and every item explicitly label companion context; `auto_promote_long_term` is ALWAYS `False`.
5. Unseen deferral: `pending_recap_for_next_trip(recap, seen_at)` returns the pending prompt when
   the recap has items and has not yet been seen, and returns `None` once `seen_at` is set.
"""
from dataclasses import dataclass
from datetime import datetime
import re
from typing import Mapping, Sequence

from .lio_memory_observations import is_blocked_text

MIN_RECAP_ITEMS = 2
MAX_RECAP_ITEMS = 4
STATUS_PENDING = 'pending_confirmation'
STATUS_PENDING_SHOW = 'pending_show'

_DIGITS_RE = re.compile(r'\d+')
_OPAQUE_FIELDS = frozenset({'event_id', 'trip_id', 'timestamp', 'seen_at', 'day_key'})

COMPANION_LABEL_ZH = '这是带同行人出行时的情况，默认不升成本人长期偏好'
COMPANION_LABEL_EN = 'Observed while traveling with companions; not promoted to personal long-term preferences by default'


@dataclass(frozen=True)
class RecapEvent:
    """Structured event record eligible for deterministic trip recap counting."""
    event_id: str
    kind: str                       # meal | day_plan | price_choice | attraction_visit | activity_choice | place_action | tool_request
    category: str = ''
    action: str = ''
    trip_id: str | None = None
    afternoon_free: bool = False
    guide_requested: bool = False
    has_companions: bool = False
    metadata: Mapping | None = None
    timestamp: str | None = None


@dataclass(frozen=True)
class RecapItem:
    """One strictly recomputable counting statement inside a trip recap."""
    fact_type: str
    numerator: int
    denominator: int
    event_ids: tuple                # sorted unique IDs of denominator events
    matched_event_ids: tuple        # sorted unique IDs of numerator events
    text_zh: str
    text_en: str
    has_companions: bool
    companion_label_zh: str = ''
    companion_label_en: str = ''
    auto_promote_long_term: bool = False
    status: str = STATUS_PENDING

    def __post_init__(self):
        if self.auto_promote_long_term is not False:
            raise ValueError('auto_promote_long_term must always be False')
        if self.status != STATUS_PENDING:
            raise ValueError('recap items must stay pending_confirmation')
        if self.denominator < 1 or self.numerator < 0 or self.numerator > self.denominator:
            raise ValueError('invalid recap fraction')
        if len(self.event_ids) != self.denominator:
            raise ValueError('event_ids length must match denominator')
        if len(self.matched_event_ids) != self.numerator:
            raise ValueError('matched_event_ids length must match numerator')
        if not set(self.matched_event_ids) <= set(self.event_ids):
            raise ValueError('matched_event_ids must be a subset of event_ids')


@dataclass(frozen=True)
class TripRecap:
    """Trip-end recap with 0 or 2..4 verified counting statements."""
    trip_id: str
    items: tuple
    has_companions: bool
    companion_notice_zh: str = ''
    companion_notice_en: str = ''
    auto_promote_long_term: bool = False
    seen_at: str | None = None
    excluded_private_count: int = 0

    def __post_init__(self):
        if self.auto_promote_long_term is not False:
            raise ValueError('auto_promote_long_term must always be False')
        if len(self.items) not in (0, 2, 3, 4):
            raise ValueError('trip recap must contain either 0 or 2..4 items')


@dataclass(frozen=True)
class RecapVerification:
    """Result of recomputing and verifying every number in a trip recap against raw events."""
    ok: bool
    mismatches: tuple = ()


@dataclass(frozen=True)
class PendingRecapPrompt:
    """Deferred unseen recap surfaced the next time the traveller creates a trip."""
    status: str
    trip_id: str
    recap: TripRecap
    has_companions: bool
    auto_promote_long_term: bool = False

    def __post_init__(self):
        if self.auto_promote_long_term is not False:
            raise ValueError('auto_promote_long_term must always be False')

    def to_dict(self):
        return {
            'status': self.status,
            'trip_id': self.trip_id,
            'has_companions': self.has_companions,
            'auto_promote_long_term': False,
            'item_count': len(self.recap.items),
        }


# Each spec: (fact_type, denominator_fn, numerator_fn, zh_template, en_template)
_FACT_SPECS = (
    (
        'meals_local_spot',
        lambda e: e.kind in ('meal', 'meal_choice', 'dining_choice'),
        lambda e: e.category in ('local_spot', 'local_neighborhood', 'local_bistro'),
        '{denom} 次吃饭里 {num} 次是本地小馆',
        '{num} of {denom} meals were at local neighborhood spots',
    ),
    (
        'afternoons_unscheduled',
        lambda e: e.kind in ('day_plan', 'afternoon_schedule'),
        lambda e: e.afternoon_free is True or e.category == 'unscheduled_afternoon',
        '{denom} 天里 {num} 天下午没有排活动',
        '{num} of {denom} days had no afternoon activities scheduled',
    ),
    (
        'price_option_selected',
        lambda e: e.kind in ('price_choice', 'option_choice', 'hotel_choice'),
        lambda e: e.category in ('budget', 'value', 'lower_price'),
        '{denom} 次选方案里 {num} 次选了更省钱的选项',
        '{num} of {denom} option choices picked the lower-price option',
    ),
    (
        'guides_requested',
        lambda e: e.kind in ('attraction_visit', 'venue_action'),
        lambda e: e.guide_requested is True or e.category == 'guide_requested',
        '{denom} 次景点操作里 {num} 次要了导览',
        '{num} of {denom} attraction actions requested a guide',
    ),
    (
        'museum_art_choices',
        lambda e: e.kind in ('activity_choice', 'attraction_choice'),
        lambda e: e.category in ('museum', 'art', 'history', 'architecture'),
        '{denom} 次活动选择里 {num} 次是博物馆或艺术类',
        '{num} of {denom} activity choices were museums, art, history, or architecture',
    ),
    (
        'photo_spots_saved',
        lambda e: e.kind in ('place_action', 'card_action'),
        lambda e: e.action == 'save' and e.category == 'photo_spot',
        '{denom} 次地点操作里 {num} 次收藏了拍照点',
        '{num} of {denom} place actions saved a photo spot',
    ),
    (
        'currency_conversions',
        lambda e: e.kind in ('tool_request', 'price_check'),
        lambda e: e.category == 'currency_conversion',
        '{denom} 次查价里 {num} 次换算了币种',
        '{num} of {denom} price checks converted currency',
    ),
)
_SPEC_BY_TYPE = {spec[0]: spec for spec in _FACT_SPECS}


def _is_private_text(text):
    """Delegate directly to `lio_memory_observations.is_blocked_text()` so recap enforces the exact same gate."""
    return is_blocked_text(text)


def _scan_recap_payload(value):
    if value is None or type(value) is bool or type(value) in (int, float):
        return False
    if type(value) is str:
        return _is_private_text(value)
    if isinstance(value, Mapping):
        for k, v in value.items():
            if type(k) is not str:
                return True
            if k == 'has_companions':
                if type(v) is not bool:
                    return True
                continue
            if k in _OPAQUE_FIELDS:
                if v is not None and type(v) is not str:
                    return True
                continue
            if _is_private_text(k) or _scan_recap_payload(v):
                return True
        return False
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_scan_recap_payload(item) for item in value)
    return True


def _coerce_event(raw):
    if isinstance(raw, RecapEvent):
        if type(raw.event_id) is not str or not raw.event_id.strip():
            return None, True
        if type(raw.kind) is not str or not raw.kind.strip():
            return None, True
        if (type(raw.category) is not str or type(raw.action) is not str
                or (raw.trip_id is not None and type(raw.trip_id) is not str)
                or type(raw.afternoon_free) is not bool or type(raw.guide_requested) is not bool
                or type(raw.has_companions) is not bool
                or (raw.metadata is not None and not isinstance(raw.metadata, Mapping))
                or (raw.timestamp is not None and type(raw.timestamp) is not str)):
            return None, True
        if (_is_private_text(raw.kind) or _is_private_text(raw.category) or _is_private_text(raw.action)
                or _scan_recap_payload(raw.metadata)):
            return None, True
        return (
            RecapEvent(
                event_id=raw.event_id.strip(),
                kind=raw.kind.strip().casefold(),
                category=raw.category.strip().casefold(),
                action=raw.action.strip().casefold(),
                trip_id=raw.trip_id,
                afternoon_free=raw.afternoon_free,
                guide_requested=raw.guide_requested,
                has_companions=raw.has_companions,
                metadata=raw.metadata,
                timestamp=raw.timestamp,
            ),
            False,
        )
    if not isinstance(raw, Mapping):
        return None, True
    event_id = raw.get('event_id')
    kind = raw.get('kind')
    if type(event_id) is not str or not event_id.strip() or type(kind) is not str or not kind.strip():
        return None, True
    category = raw.get('category', '')
    action = raw.get('action', '')
    trip_id = raw.get('trip_id')
    afternoon_free = raw.get('afternoon_free', False)
    guide_requested = raw.get('guide_requested', False)
    has_companions = raw.get('has_companions', False)
    metadata = raw.get('metadata')
    timestamp = raw.get('timestamp')
    if (category is None):
        category = ''
    if (action is None):
        action = ''
    if (type(category) is not str or type(action) is not str
            or (trip_id is not None and type(trip_id) is not str)
            or type(afternoon_free) is not bool or type(guide_requested) is not bool
            or type(has_companions) is not bool
            or (metadata is not None and not isinstance(metadata, Mapping))
            or (timestamp is not None and type(timestamp) is not str)):
        return None, True
    if _scan_recap_payload(raw):
        return None, True
    return (
        RecapEvent(
            event_id=event_id.strip(),
            kind=kind.strip().casefold(),
            category=category.strip().casefold(),
            action=action.strip().casefold(),
            trip_id=trip_id,
            afternoon_free=afternoon_free,
            guide_requested=guide_requested,
            has_companions=has_companions,
            metadata=metadata,
            timestamp=timestamp,
        ),
        False,
    )


def _prepare_events(events, trip_id=None):
    """Deduplicate by `event_id`, scope to `trip_id` if given, and drop private/malformed events."""
    seen = {}
    excluded = 0
    companions_in_events = False
    for raw in events:
        if isinstance(raw, Mapping) and raw.get('has_companions') is True:
            # Companion presence flag is retained even if a private event itself is dropped.
            if trip_id is None or raw.get('trip_id') in (None, trip_id):
                companions_in_events = True
        elif isinstance(raw, RecapEvent) and raw.has_companions is True:
            if trip_id is None or raw.trip_id in (None, trip_id):
                companions_in_events = True
        ev, dropped = _coerce_event(raw)
        if dropped or ev is None:
            excluded += 1
            continue
        if trip_id is not None and ev.trip_id not in (None, trip_id):
            continue
        if ev.event_id in seen:
            continue
        seen[ev.event_id] = ev
        if ev.has_companions:
            companions_in_events = True
    return tuple(seen[k] for k in sorted(seen)), companions_in_events, excluded


def _compute_fact_buckets(prepared_events, *, trip_companions):
    computed = {}
    for fact_type, denom_fn, num_fn, zh_tpl, en_tpl in _FACT_SPECS:
        denom_ids = sorted(ev.event_id for ev in prepared_events if denom_fn(ev))
        num_ids = sorted(ev.event_id for ev in prepared_events if denom_fn(ev) and num_fn(ev))
        if not denom_ids or not num_ids:
            continue
        denom = len(denom_ids)
        num = len(num_ids)
        computed[fact_type] = RecapItem(
            fact_type=fact_type,
            numerator=num,
            denominator=denom,
            event_ids=tuple(denom_ids),
            matched_event_ids=tuple(num_ids),
            text_zh=zh_tpl.format(denom=denom, num=num),
            text_en=en_tpl.format(denom=denom, num=num),
            has_companions=trip_companions,
            companion_label_zh=COMPANION_LABEL_ZH if trip_companions else '',
            companion_label_en=COMPANION_LABEL_EN if trip_companions else '',
            auto_promote_long_term=False,
            status=STATUS_PENDING,
        )
    return computed


def build_trip_recap(
    trip_id: str,
    events: Sequence,
    *,
    has_companions: bool = False,
    seen_at: str | None = None,
) -> TripRecap:
    """Generate 0 or 2..4 strictly recomputable recap items for a finished trip."""
    if type(trip_id) is not str or not trip_id.strip():
        raise ValueError('trip_id must be a non-empty string')
    if type(has_companions) is not bool:
        raise ValueError('has_companions must be a bool')
    prepared, companions_in_events, excluded = _prepare_events(events, trip_id=trip_id)
    trip_companions = bool(has_companions or companions_in_events)
    computed = _compute_fact_buckets(prepared, trip_companions=trip_companions)

    # Fewer than 2 distinct countable categories -> return empty tuple, never pad or invent.
    if len(computed) < MIN_RECAP_ITEMS:
        return TripRecap(
            trip_id=trip_id,
            items=(),
            has_companions=trip_companions,
            companion_notice_zh=COMPANION_LABEL_ZH if trip_companions else '',
            companion_notice_en=COMPANION_LABEL_EN if trip_companions else '',
            auto_promote_long_term=False,
            seen_at=seen_at,
            excluded_private_count=excluded,
        )

    ranked = sorted(
        computed.values(),
        key=lambda item: (-item.denominator, -item.numerator, item.fact_type),
    )[:MAX_RECAP_ITEMS]

    return TripRecap(
        trip_id=trip_id,
        items=tuple(ranked),
        has_companions=trip_companions,
        companion_notice_zh=COMPANION_LABEL_ZH if trip_companions else '',
        companion_notice_en=COMPANION_LABEL_EN if trip_companions else '',
        auto_promote_long_term=False,
        seen_at=seen_at,
        excluded_private_count=excluded,
    )


def recompute_and_verify(recap: TripRecap, events: Sequence) -> RecapVerification:
    """Independently recompute every count, ID set, text number, and invariant from raw events."""
    mismatches = []
    if not isinstance(recap, TripRecap):
        return RecapVerification(False, ('invalid_recap_type',))
    if recap.auto_promote_long_term is not False:
        mismatches.append('recap_auto_promote_must_be_false')
    if len(recap.items) not in (0, 2, 3, 4):
        mismatches.append('invalid_item_count')

    prepared, companions_in_events, _ = _prepare_events(events, trip_id=recap.trip_id)
    expected_companions = bool(recap.has_companions or companions_in_events)
    if companions_in_events and not recap.has_companions:
        mismatches.append('missing_companion_flag')
    expected_map = _compute_fact_buckets(prepared, trip_companions=expected_companions)
    if len(expected_map) < MIN_RECAP_ITEMS:
        expected_ranked = ()
    else:
        expected_ranked = tuple(
            sorted(
                expected_map.values(),
                key=lambda item: (-item.denominator, -item.numerator, item.fact_type),
            )[:MAX_RECAP_ITEMS]
        )
    expected_notice_zh = COMPANION_LABEL_ZH if expected_companions else ''
    expected_notice_en = COMPANION_LABEL_EN if expected_companions else ''
    if recap.companion_notice_zh != expected_notice_zh:
        mismatches.append('companion_notice_zh_mismatch')
    if recap.companion_notice_en != expected_notice_en:
        mismatches.append('companion_notice_en_mismatch')
    if len(recap.items) != len(expected_ranked):
        mismatches.append(f'item_count_mismatch:{len(recap.items)}!={len(expected_ranked)}')
    expected_order = tuple(item.fact_type for item in expected_ranked)
    actual_order = tuple(item.fact_type for item in recap.items if isinstance(item, RecapItem))
    if len(recap.items) == len(expected_ranked) and actual_order != expected_order:
        mismatches.append('item_order_mismatch')
    expected_types = set(expected_order)

    seen_types = set()
    for item in recap.items:
        if not isinstance(item, RecapItem):
            mismatches.append('invalid_item_type')
            continue
        if item.fact_type in seen_types:
            mismatches.append(f'duplicate_fact_type:{item.fact_type}')
            continue
        seen_types.add(item.fact_type)
        if item.auto_promote_long_term is not False:
            mismatches.append(f'item_auto_promote_true:{item.fact_type}')
        if type(item.status) is not str or item.status != STATUS_PENDING:
            mismatches.append(f'invalid_item_status:{item.fact_type}')
        if item.has_companions != recap.has_companions:
            mismatches.append(f'companion_flag_mismatch:{item.fact_type}')
        if recap.has_companions and (
            item.companion_label_zh != COMPANION_LABEL_ZH or item.companion_label_en != COMPANION_LABEL_EN
        ):
            mismatches.append(f'companion_label_mismatch:{item.fact_type}')
        if not recap.has_companions and (item.companion_label_zh or item.companion_label_en):
            mismatches.append(f'unexpected_companion_label:{item.fact_type}')
        if item.fact_type not in _SPEC_BY_TYPE:
            mismatches.append(f'unknown_fact_type:{item.fact_type}')
            continue
        expected = expected_map.get(item.fact_type)
        if expected is None:
            mismatches.append(f'fact_not_recomputable:{item.fact_type}')
            continue
        if item.fact_type not in expected_types:
            mismatches.append(f'item_not_in_top_ranked:{item.fact_type}')
        if item.numerator != expected.numerator:
            mismatches.append(f'numerator_mismatch:{item.fact_type}:{item.numerator}!={expected.numerator}')
        if item.denominator != expected.denominator:
            mismatches.append(f'denominator_mismatch:{item.fact_type}:{item.denominator}!={expected.denominator}')
        if tuple(sorted(item.event_ids)) != expected.event_ids:
            mismatches.append(f'event_ids_mismatch:{item.fact_type}')
        if tuple(sorted(item.matched_event_ids)) != expected.matched_event_ids:
            mismatches.append(f'matched_event_ids_mismatch:{item.fact_type}')
        if item.text_zh != expected.text_zh:
            mismatches.append(f'text_zh_mismatch:{item.fact_type}')
        if item.text_en != expected.text_en:
            mismatches.append(f'text_en_mismatch:{item.fact_type}')
        # Verify every number rendered inside both templates equals numerator or denominator.
        allowed_numbers = {str(expected.numerator), str(expected.denominator)}
        for lang, rendered in (('zh', item.text_zh), ('en', item.text_en)):
            nums = _DIGITS_RE.findall(rendered)
            if any(n not in allowed_numbers for n in nums):
                mismatches.append(f'unverified_number_{lang}:{item.fact_type}')

    return RecapVerification(ok=not mismatches, mismatches=tuple(mismatches))


def mark_recap_seen(recap: TripRecap, seen_at) -> TripRecap:
    """Return a copy of `recap` marked seen at `seen_at` (ISO string or datetime)."""
    if isinstance(seen_at, datetime):
        stamp = seen_at.isoformat()
    elif type(seen_at) is str and seen_at.strip():
        stamp = seen_at.strip()
    else:
        raise ValueError('seen_at must be a non-empty string or datetime')
    return TripRecap(
        trip_id=recap.trip_id,
        items=recap.items,
        has_companions=recap.has_companions,
        companion_notice_zh=recap.companion_notice_zh,
        companion_notice_en=recap.companion_notice_en,
        auto_promote_long_term=False,
        seen_at=stamp,
        excluded_private_count=recap.excluded_private_count,
    )


def _has_seen_at(value) -> bool:
    if isinstance(value, datetime):
        return True
    return type(value) is str and bool(value.strip())


def pending_recap_for_next_trip(recap: TripRecap | None, seen_at=None) -> PendingRecapPrompt | None:
    """Carry over an unseen recap to the next trip creation; clear once either `seen_at` is non-empty."""
    if recap is None or not isinstance(recap, TripRecap) or not recap.items:
        return None
    if _has_seen_at(recap.seen_at) or _has_seen_at(seen_at):
        return None
    return PendingRecapPrompt(
        status=STATUS_PENDING_SHOW,
        trip_id=recap.trip_id,
        recap=recap,
        has_companions=recap.has_companions,
        auto_promote_long_term=False,
    )
