"""Trip feasibility check (F-5 #2737, F5-a): six deterministic checks on one Trip content before the traveler sees it.

Pure: no database, HTTP, model, clock or environment. The caller gives the Trip content (structured.3 / structured.4,
read only), today's date in Beijing, and the facts. Design: issue #2737 (F-5 design comment), approved 12-09.

Checks (`CHECKS`, in this order):

1. `overlap`       timed items of one day do not intersect (an item with an unknown end is a point at its start; an
                   item over several days covers the rest of its first day, whole middle days and its last day up to
                   its end, as in trip_ops).
2. `transfer`      adjacent timed items leave room for their own leg's duration plus `RULES.transfer_buffer_minutes`.
                   Only that leg's own mode and duration count; an `unconfirmed` leg is never taken as 0 seconds and
                   never replaced by another mode's time (#977). A taxi leg is a real taxi estimate, and the text says
                   taxi.
3. `hours`         a sight starts no earlier than it opens, no later than its last entry, and ends by closing time
                   (a closing time at or before the opening time is after midnight).
4. `booking`       a sight that needs booking: when its booking window opens, whether it is open now, and whether the
                   visit is too close to book at all (`min_lead_days`).
5. `closed`        a dated sight does not fall on its closed weekday; an undated trip is told the closed weekdays. On a
                   named holiday break (or a date the holiday calendar does not cover) a closed weekday is unverified:
                   whether the public-holiday exception applies is not known (`cj_trip.rich_calendar`, the same rule
                   as the rich notices).
6. `last_service`  a transit leg leaves at least `RULES.last_service_buffer_minutes` before the line's last service;
                   late transit with no data is flagged. A leg leaves when its first item ends, also when that item
                   runs past midnight into the small hours (before `RULES.next_day_before`, A-3 #2847).

Every finding has one level:

* `conflict`   the plan cannot work as written;
* `warn`       it can, but the traveler should know (book now, closed on Mondays when undated, ...);
* `unverified` it could not be checked: no fact card, a value the data does not give (F-1 lists it as unknown), or a
               card past its hard deadline. Never a pass and never a failure; the traveler is told "not verified, check
               the official source".

Facts come through one callable, `facts(topic, subject) -> FactValues | None`, topic one of `hours`, `booking`,
`closed` (subject: the item) and `last_service` (subject: the leg). The caller resolves the card (F-2
`card_for_place`) and its values (F-1 `card.values_on(card, today)`, empty past the hard deadline). Value keys and
types follow F-1 `card_keys.VALUE_KEYS`: `requirement` ('required' | 'booking_or_on_site' | 'not_required'),
`window_days` int, `release_time` 'HH:MM', `min_lead_days` int, `closed_weekdays` tuple of ISO weekdays (1 = Monday;
empty = no fixed closed day), `opens` / `closes` / `last_entry` / `last_service` 'HH:MM'.

Not here (later steps of #2737): calling it from P4's `propose_ops` (F5-b, P4's own PR), the tool result and the
bounded lookups of `edit_trip` (F5-c; the limits are in `RULES` already), weather and the #976 fields (F5-d).
`booking_or_on_site` only advises booking (the data gives it no window yet). A sight over several days is not checked
against opening hours. An item that ends before it starts on one day (refused by trip_ops, possible in old
structured.3 documents) is taken as written. The holiday calendar (chinese-calendar) covers a year at a time: dates
past it make a closed weekday unverified until the library is upgraded.
"""
from dataclasses import dataclass
from datetime import date, timedelta
import math

from cj_trip.rich_calendar import classify, statutory_exception

CHECKS = ('overlap', 'transfer', 'hours', 'booking', 'closed', 'last_service')
CONFLICT, WARN, UNVERIFIED = 'conflict', 'warn', 'unverified'
DAY = 24 * 3600
LEVELS = (CONFLICT, WARN, UNVERIFIED)


@dataclass(frozen=True)
class Rules:
    """Every number the checks use, in one table (total control 12-09, reminders 426)."""
    transfer_buffer_minutes: int = 10
    late_departure: str = '22:00'  # transit leaving at or after this with no last-service data is flagged
    # A-3 #2847: a transit leg must leave this long before the last service (shared by the reminder, plan section 2).
    last_service_buffer_minutes: int = 20
    next_day_before: str = '04:00'  # a last service earlier than this is after midnight
    route_lookups_per_call: int = 6  # F5-c: route lookups inside one edit_trip call
    weather_lookups_per_call: int = 2  # F5-c / F5-d
    lookup_seconds_per_call: int = 6  # F5-c: wall time for all lookups of one call


RULES = Rules()


@dataclass(frozen=True)
class FactValues:
    key: str  # F-1 topic key, e.g. attraction.booking.beijing-palace-museum
    values: dict


@dataclass(frozen=True)
class Finding:
    check: str
    code: str
    level: str
    day_index: int
    item_ids: tuple
    values: tuple = ()  # sorted (name, value) pairs for the templates
    fact_key: str | None = None

    def value(self, name):
        return dict(self.values).get(name)


@dataclass(frozen=True)
class PlanCheck:
    findings: tuple
    checked: tuple
    fact_keys: tuple  # every fact card consulted, passed or not (for the trace and F-4's source check)

    @property
    def conflicts(self):
        return tuple(f for f in self.findings if f.level == CONFLICT)

    @property
    def unverified(self):
        return tuple(f for f in self.findings if f.level == UNVERIFIED)


# ----------------------------------------------------------------------------------------------------------------
def _clock(text):
    """'HH:MM' or 'HH:MM:SS' -> seconds, else None."""
    if type(text) is not str:
        return None
    parts = text.split(':')
    if len(parts) not in (2, 3) or not all(p.isdigit() and len(p) == 2 for p in parts):
        return None
    hours, minutes, seconds = int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) == 3 else 0
    if hours > 23 or minutes > 59 or seconds > 59:
        return None
    return hours * 3600 + minutes * 60 + seconds


def _known(observation):
    if type(observation) is dict and observation.get('state') == 'known':
        return observation.get('value')
    return None


def _span(item):
    """(day, start, end) for an item that starts and ends on one day with a known start; end None when unknown."""
    schedule = item['schedule']
    day = schedule['start']['day_index']
    if schedule['end']['day_index'] != day:
        return None
    start = _clock(_known(schedule['start']['time']))
    if start is None:
        return None
    return day, start, _clock(_known(schedule['end']['time']))


def leaving(item, rules=None):
    """Seconds after the midnight of the item's start day at which it ends, the moment a leg from it leaves; None when
    not known. An item ending the next day counts only before `next_day_before` (a late show, not an overnight stay)."""
    rules = RULES if rules is None else rules
    schedule = item['schedule']
    first, last = schedule['start']['day_index'], schedule['end']['day_index']
    if _clock(_known(schedule['start']['time'])) is None:
        return None
    end = _clock(_known(schedule['end']['time']))
    if end is None:
        return None
    if last == first:
        return end
    if last == first + 1 and end < _clock(rules.next_day_before):
        return DAY + end
    return None


def _spans(item):
    """(day, start, end) for every day the item has a known time on (trip_ops `_span_on`)."""
    schedule = item['schedule']
    first, last = schedule['start']['day_index'], schedule['end']['day_index']
    if first == last:
        span = _span(item)
        return () if span is None else (span,)
    start = _clock(_known(schedule['start']['time']))
    if start is None:
        return ()
    end = _clock(_known(schedule['end']['time']))
    out = [(first, start, DAY)]
    out.extend((day, 0, DAY) for day in range(first + 1, last))
    if end is not None:
        out.append((last, 0, end))
    return tuple(out)


def _intersect(a, b):
    """Same rule as trip_ops: equal starts intersect; an unknown end makes the item a point at its start."""
    if a[1] == b[1]:
        return True
    return (a[2] is not None and a[1] < b[1] < a[2]) or (b[2] is not None and b[1] < a[1] < b[2])


def _sight(item):
    return item.get('kind') == 'sight'


def dated_days(document):
    """Known trip dates only. An undated or unreadable day cannot support a dated finding or reminder."""
    if document.get('calendar', {}).get('state') != 'dated':
        return {}
    out = {}
    for day in document['days']:
        try:
            out[day['day_index']] = date.fromisoformat(day['date'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _pairs(document):
    """(day, a, b) for adjacent items of each day, in content order."""
    out = []
    for day in document['days']:
        index = day['day_index']
        ids = [item for item in document['items'] if item['schedule']['start']['day_index'] == index]
        out.extend((index, a, b) for a, b in zip(ids, ids[1:]))
    return out


def _values(found):
    return {} if found is None else dict(found.values)


def _pack(**values):
    return tuple(sorted((k, v) for k, v in values.items() if v is not None))


def _hhmm(seconds):
    seconds %= DAY
    return f'{seconds // 3600:02d}:{seconds % 3600 // 60:02d}'


# ----------------------------------------------------------------------------------------------------------------
def _overlap(document, items, ctx):
    """Every pair of the day is compared when either item is in scope: a re-checked item against an untouched one.

    Two items over the same days are reported once, on the first day they meet."""
    out, seen = [], set()
    wanted = {item['id'] for item in items}
    spans = [(item, span) for item in document['items'] for span in _spans(item)]
    for i, (a, sa) in enumerate(spans):
        for b, sb in spans[i + 1:]:
            if a['id'] == b['id'] or sa[0] != sb[0] or (a['id'] not in wanted and b['id'] not in wanted):
                continue
            if _intersect(sa, sb) and (a['id'], b['id']) not in seen:
                seen.add((a['id'], b['id']))
                out.append(Finding('overlap', 'overlap', CONFLICT, sa[0], (a['id'], b['id']),
                                   _pack(first_start=_hhmm(sa[1]), second_start=_hhmm(sb[1]))))
    return out


def _transfer(document, items, ctx):
    out = []
    legs = {(leg['from_item_id'], leg['to_item_id']): leg for leg in document.get('legs', ())}
    wanted = {item['id'] for item in items}
    for day, a, b in _pairs(document):
        if a['id'] not in wanted and b['id'] not in wanted:
            continue
        # The next item only needs its start that day (a night train may end tomorrow). A first item that runs
        # into the next day overlaps what follows it, which the overlap check reports.
        sa, start = _span(a), _clock(_known(b['schedule']['start']['time']))
        if sa is None or start is None or sa[2] is None or start < sa[2]:
            continue  # no gap to measure (unknown times), or an overlap the first check reports
        gap = start - sa[2]
        leg = legs.get((a['id'], b['id']))
        seen = ctx.legs.get((a['id'], b['id']))
        if leg is not None and leg.get('state') == 'estimated':
            mode, seconds = leg['mode'], leg['duration_seconds']
        elif seen is not None:
            mode, seconds = seen
        else:
            out.append(Finding('transfer', 'transfer_unverified', UNVERIFIED, day, (a['id'], b['id']),
                               _pack(gap_minutes=gap // 60)))
            continue
        need = seconds + ctx.rules.transfer_buffer_minutes * 60
        if gap < need:
            out.append(Finding('transfer', 'transfer_too_tight', CONFLICT, day, (a['id'], b['id']),
                               _pack(mode=mode, travel_minutes=math.ceil(seconds / 60),
                                     need_minutes=math.ceil(need / 60), gap_minutes=gap // 60)))
    return out


def _hours(document, items, ctx):
    out = []
    for item in items:
        span = _span(item)
        if not _sight(item) or span is None:
            continue
        day, start, end = span
        found = ctx.facts('hours', item)
        values = _values(found)
        opens, closes, last = (_clock(values.get(k)) for k in ('opens', 'closes', 'last_entry'))
        key = found.key if found else None
        if opens is None or closes is None:
            out.append(Finding('hours', 'hours_unverified', UNVERIFIED, day, (item['id'],), fact_key=key))
            continue
        shown = _pack(opens=_hhmm(opens), closes=_hhmm(closes), last_entry=None if last is None else _hhmm(last),
                      start=_hhmm(start), end=None if end is None else _hhmm(end))
        if closes <= opens:  # open past midnight: the small-hours part belongs to the evening before
            closes += DAY
            if last is not None and last < opens:
                last += DAY
            if start < opens and start + DAY <= closes:
                start += DAY
                end = None if end is None else end + DAY
        if start < opens:
            code = 'before_opening'
        elif last is not None and start > last:
            code = 'after_last_entry'
        elif start >= closes or (end is not None and end > closes):
            code = 'after_closing'
        else:
            continue
        out.append(Finding('hours', code, CONFLICT, day, (item['id'],), shown, key))
    return out


def _booking(document, items, ctx):
    out = []
    for item in items:
        if not _sight(item):
            continue
        found = ctx.facts('booking', item)
        if found is None:
            continue  # no booking card: nothing known to require booking
        values = _values(found)
        requirement = values.get('requirement')
        day = item['schedule']['start']['day_index']
        visit = ctx.dates.get(day)
        if requirement == 'not_required' or (visit is not None and visit < ctx.today):
            continue  # nothing to book, or a day already past (a trip edited while under way)
        if requirement not in ('required', 'booking_or_on_site'):
            # A card without the requirement: unknown data or past its hard deadline (values_on gives {}).
            out.append(Finding('booking', 'booking_unverified', UNVERIFIED, day, (item['id'],), fact_key=found.key))
            continue
        window, release, lead = values.get('window_days'), values.get('release_time'), values.get('min_lead_days')
        if requirement == 'booking_or_on_site':
            out.append(Finding('booking', 'booking_advised', WARN, day, (item['id'],),
                               _pack(window_days=window), found.key))
            continue
        if visit is not None and type(lead) is int and (visit - ctx.today).days < lead:
            out.append(Finding('booking', 'booking_too_late', CONFLICT, day, (item['id'],),
                               _pack(min_lead_days=lead, visit_date=visit.isoformat()), found.key))
            continue
        if type(window) is not int:
            out.append(Finding('booking', 'booking_unverified', UNVERIFIED, day, (item['id'],), fact_key=found.key))
            continue
        if visit is None:
            out.append(Finding('booking', 'booking_required', WARN, day, (item['id'],),
                               _pack(window_days=window, release_time=release), found.key))
            continue
        opens = visit - timedelta(days=window)
        if ctx.today < opens:
            out.append(Finding('booking', 'booking_opens_later', WARN, day, (item['id'],),
                               _pack(opens_on=opens.isoformat(), release_time=release, window_days=window), found.key))
        elif ctx.today == opens and _clock(release) is not None:
            # No clock here: on the opening day booking may not be open yet.
            out.append(Finding('booking', 'booking_opens_today', WARN, day, (item['id'],),
                               _pack(release_time=release, window_days=window), found.key))
        else:
            out.append(Finding('booking', 'booking_needed', WARN, day, (item['id'],),
                               _pack(window_days=window), found.key))
    return out


_WEEKDAYS = range(1, 8)


def _closed(document, items, ctx):
    out = []
    for item in items:
        if not _sight(item):
            continue
        day = item['schedule']['start']['day_index']
        found = ctx.facts('closed', item)
        closed = _values(found).get('closed_weekdays')
        if type(closed) not in (tuple, list) or any(d not in _WEEKDAYS for d in closed):
            out.append(Finding('closed', 'closed_unverified', UNVERIFIED, day, (item['id'],),
                               fact_key=found.key if found else None))
            continue
        if not closed:
            continue
        visit = ctx.dates.get(day)
        weekdays = tuple(sorted(set(closed)))
        if visit is None:
            out.append(Finding('closed', 'closed_weekdays', WARN, day, (item['id'],),
                               _pack(closed_weekdays=weekdays), found.key))
        elif visit.isoweekday() in weekdays:
            shown = _pack(visit_date=visit.isoformat(), weekday=visit.isoweekday())
            if statutory_exception(classify(visit)) is None:
                out.append(Finding('closed', 'closed_holiday_unverified', UNVERIFIED, day, (item['id'],), shown,
                                   found.key))
            else:
                out.append(Finding('closed', 'closed_on_date', CONFLICT, day, (item['id'],), shown, found.key))
    return out


def _last_service(document, items, ctx):
    out = []
    wanted = {item['id'] for item in items}
    by_id = {item['id']: item for item in document['items']}
    late = _clock(ctx.rules.late_departure)
    for leg in document.get('legs', ()):
        if leg.get('state') != 'estimated' or leg.get('mode') != 'transit':
            continue
        a, b = by_id.get(leg['from_item_id']), by_id.get(leg['to_item_id'])
        if a is None or b is None or (a['id'] not in wanted and b['id'] not in wanted):
            continue
        leaves = leaving(a, ctx.rules)
        if leaves is None:
            continue
        found = ctx.facts('last_service', leg)
        last = _clock(_values(found).get('last_service'))
        if last is None:
            if leaves >= late:
                out.append(Finding('last_service', 'last_service_unverified', UNVERIFIED, leg['day_index'],
                                   (a['id'], b['id']), _pack(leaves=_hhmm(leaves)),
                                   found.key if found else None))
            continue
        if last < _clock(ctx.rules.next_day_before):
            last += DAY
        buffer = ctx.rules.last_service_buffer_minutes
        if leaves + buffer * 60 > last:
            out.append(Finding('last_service', 'after_last_service', CONFLICT, leg['day_index'], (a['id'], b['id']),
                               _pack(leaves=_hhmm(leaves), last_service=_hhmm(last), buffer_minutes=buffer),
                               found.key))
    return out


_RUN = dict(overlap=_overlap, transfer=_transfer, hours=_hours, booking=_booking, closed=_closed,
            last_service=_last_service)


@dataclass(frozen=True)
class _Context:
    today: date
    facts: object
    dates: dict
    legs: dict
    rules: Rules


def _no_facts(topic, subject):
    return None


def check_plan(document, *, today, facts=None, legs=None, days=None, items=None, rules=RULES):
    """Run the six checks on `document` (never changed).

    today: Beijing calendar date. facts: `(topic, subject) -> FactValues | None`. legs: extra route observations for
    unconfirmed legs, `{(from_id, to_id): (mode, duration_seconds)}` (F5-c; a document `estimated` leg always wins).
    days / items: re-check only these day indices / item ids (an item is in scope when either rule takes it)."""
    if type(today) is not date:
        raise TypeError('today must be a date')
    chosen = [item for item in document['items']
              if (days is None and items is None)
              or (days is not None and item['schedule']['start']['day_index'] in days)
              or (items is not None and item['id'] in items)]
    consulted = set()
    source = facts or _no_facts

    def recorded(topic, subject):
        found = source(topic, subject)
        if found is not None:
            consulted.add(found.key)
        return found
    ctx = _Context(today, recorded, dated_days(document), dict(legs or {}), rules)
    findings = []
    for check in CHECKS:
        findings.extend(_RUN[check](document, chosen, ctx))
    order = {check: n for n, check in enumerate(CHECKS)}
    findings.sort(key=lambda f: (f.day_index, order[f.check], f.item_ids, f.code))
    return PlanCheck(tuple(findings), CHECKS, tuple(sorted(consulted)))
