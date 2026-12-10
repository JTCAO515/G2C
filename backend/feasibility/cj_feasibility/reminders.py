"""Proactive reminder triggers (A-2 #2846, plan: docs/plan/build100/proactive-reminders.md, #2859).

Pure: no database, HTTP, model, clock or environment. The caller gives the trip, the facts, the current instant and
the kinds the traveler has on; the result is a tuple of `Trigger`, each one `REMINDER-TRIGGER.1` record. Code decides
whether and when a reminder fires; a model only words a trigger that already exists (A-7).

Kinds computed here:

* `booking_release`: a dated sight whose booking rule needs booking (`required` or `booking_or_on_site`) and states
  how many days ahead booking opens (`window_days`). The rule is the App's `LioAttractionReminder.plan` (#1588), so a
  sight booked from the booking page on the phone and the same sight in a trip give the same moment and the same
  notification: ten minutes before the stated release time on the first bookable day, else 09:00 that day. Both sides
  run the shared vectors in `contracts/reminders/booking-release-vectors.v1.json`. Once the reminder moment has passed the
  trigger is a card only (`fire_at` null): tickets open within minutes (`opens_at` later than now) or booking is open.
* `closed_day`: `plan_check`'s own closed check gives `closed_on_date` for a dated sight on a day not yet past. Not a
  separate rule: a day `plan_check` cannot settle (`closed_holiday_unverified`: a named holiday break, or a date past
  the holiday library) gives nothing. The booking rules' `open_on_public_holidays` is not read: where it is true the
  venue opens on public holidays, so the closure is cleared and there is nothing to say either; false does not say the
  venue closes on public holidays (the field has no "not stated": the Mao Mausoleum's source says "节假日另行通知",
  the Tiananmen Rostrum's says nothing), so it cannot make the day a closure.
  `fire_at` is 18:00 the day before, used only if the traveler asks for a reminder on the card (`set_reminder`); null
  when that moment has passed or falls on or after the fact's review day. `weekday` is ISO (1 = Monday), unlike the
  App's `Calendar.weekday` (1 = Sunday).
* `last_service` (A-3 #2847): `plan_check`'s own last-service check, on a dated trip day not yet past. Two records:
  - `after_last_service` (a fact card gives the last service and the leg leaves later than it less the buffer
    `plan_check.RULES.last_service_buffer_minutes`): key the card's key, `fire_at` 16:00 that day if the traveler asks
    for it on the card (null once past, or on or after the card's review day, as for closed days), level `ask`.
  - `last_service_unverified` (no usable card, the leg leaves at or after `RULES.late_departure`): a card only, variant
    `unverified`, key `<from item>><to item>` (the leg; there is no data file), no source, no time of the last service.
    Today no card exists (#2982), so every late transit leg gives this one and nothing more.
  A leg leaves when its first item ends, also past midnight (before `RULES.next_day_before`); `expires_at` is that
  moment. Facts: day, line (the card's `line`, else null), last_departure (null when unverified), planned_departure,
  buffer_minutes.

* `weather_alert` (A-4 #2848): an official weather alert in force on a trip day from today to two days ahead, at a
  place of that day's items. Only colour yellow or above (yellow, amber, orange, red, purple, black: blue and the
  rest, or no colour, give nothing) and only the ten kinds of the plan (`ALERT_EVENTS`, QWeather's China event codes).
  The newest word decides: an alert an update or a cancellation names (`supersedes`) is dropped first, and a
  cancellation that names it is spent; then, per sender and kind, only the newest message in force on the day is
  weighed, so a sender's yellow updated to blue, or cancelled, gives nothing, while another sender's word on the same
  kind leaves it standing. Of what stands, one card per kind: the most severe colour. A cancellation, an alert without
  an expiry, or one that ends before the day gives nothing. Ordinary rain or cold
  gives nothing (#974). The alerts come through `alerts(point) -> tuple[Alert] | None` for the points
  `weather_points` lists (the caller queries them before calling `triggers`); None is "no data" and gives nothing.
  A card only (`fire_at` null, level `ask`): weather is not scheduled as a notification (section 4 of the plan).

Facts come through one callable, `facts(topic, item) -> Fact | None`, topic `booking`, `closed` or `last_service`
(the subject of `last_service` is the leg). The caller resolves
the rule or place record. A fact on or past its `review_due` day is not used: no reminder repeats a value that may
have changed (the App withholds a booking rule the same way). No fact, no reminder.

Times are Beijing time (UTC+08:00, no daylight saving). `now` must carry a timezone; the "today" of the plan is its
Beijing date.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import re

from .plan_check import RULES, FactValues, check_plan, leaving

VERSION = 'REMINDER-TRIGGER.1'
BEIJING = timezone(timedelta(hours=8))
# Every kind of the plan's table, in the order notifications are kept when over the limit (section 5), then the rest.
KINDS = ('visa_stay', 'closed_day', 'last_service', 'booking_release', 'train_check', 'leave', 'weather_alert',
         'flight_change')
COMPUTED = ('booking_release', 'closed_day', 'last_service', 'weather_alert')
LEAD_MINUTES = 10  # LioAttractionReminder.leadMinutes
MORNING_HOUR = 9  # LioAttractionReminder.morningHour
CLOSED_EVENING_HOUR = 18
LAST_SERVICE_HOUR = 16  # plan section 2: a conflict with the last service may be a notification at 16:00 that day
NOTIFY, ASK, PROPOSE = 'notify', 'ask', 'propose'
ACTIONS = ('open_official', 'set_reminder', 'review_change', 'dismiss', 'mute_kind')
ALLOWED = {
    'booking_release': ('open_official', 'set_reminder', 'dismiss', 'mute_kind'),
    'closed_day': ('review_change', 'set_reminder', 'open_official', 'dismiss', 'mute_kind'),
    'weather_alert': ('review_change', 'open_official', 'dismiss', 'mute_kind'),
    'last_service': ('review_change', 'set_reminder', 'dismiss', 'mute_kind'),
}
WEATHER_DAYS = 3  # today and the next two days
MAX_POINTS = 6  # places queried for one trip read, in day then content order
ALERT_COLORS = ('yellow', 'amber', 'orange', 'red', 'purple', 'black')
# QWeather's China event codes (dev.qweather.com/docs/api/warning/alert-events/) of the plan's ten kinds.
ALERT_EVENTS = {'1001': 'typhoon', '1003': 'rainstorm', '1004': 'snowstorm', '1005': 'cold_wave', '1006': 'gale',
                '1007': 'sandstorm', '1009': 'high_temperature', '1014': 'lightning', '1015': 'hail', '1017': 'fog',
                '1051': 'sand_dust'}
ALERT_SOURCE_URL = 'https://www.qweather.com/'


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    checked_at: str  # yyyy-mm-dd

    def record(self):
        return {'title': self.title, 'url': self.url, 'checked_at': self.checked_at}


@dataclass(frozen=True)
class Fact:
    key: str  # the data file's own id: a booking rule id (beijing.palace-museum) or a place id (pl_bj_cstm)
    values: dict  # plan_check value keys: requirement, window_days, release_time, closed_weekdays
    sources: tuple  # Source, at least one
    review_due: date  # first Beijing day on which the fact counts as possibly changed
    official_url: str | None = None


@dataclass(frozen=True)
class Alert:
    """One official alert as the weather provider gave it. Times are aware datetimes or None."""
    id: str
    event_code: str
    event_name: str
    color: str | None
    message_type: str | None  # alert, update, cancel
    sender: str | None
    headline: str
    issued_at: datetime
    starts_at: datetime | None  # onset, else effective
    expires_at: datetime | None
    supersedes: tuple = ()  # the ids of the alerts this update or cancellation replaces


@dataclass(frozen=True)
class Trigger:
    kind: str
    trip_id: str
    item_id: str
    key: str
    day: date
    fire_at: datetime | None
    expires_at: datetime
    level: str
    facts: tuple  # sorted (name, value) pairs
    sources: tuple
    proposal: tuple
    variant: str | None = None

    @property
    def dedupe_key(self):
        base = f'{self.kind}:{self.key}:{self.day.isoformat()}'
        return base if self.variant is None else f'{base}:{self.variant}'

    def record(self):
        return {
            'version': VERSION, 'kind': self.kind,
            'subject': {'trip_id': self.trip_id, 'item_id': self.item_id, 'key': self.key},
            'day': self.day.isoformat(),
            'fire_at': None if self.fire_at is None else self.fire_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'level': self.level, 'facts': dict(self.facts),
            'sources': [s.record() for s in self.sources],
            'dedupe_key': self.dedupe_key, 'proposal': list(self.proposal),
        }


# ----------------------------------------------------------------------------------------------------------------
# Booking release: the App's LioAttractionReminder.plan, one to one.

@dataclass(frozen=True)
class Plan:
    """`name` is one of exact, first_day, opens_soon, already_open, unknown_window, not_needed, past_visit, stale."""
    name: str
    first_day: date | None = None
    opens: datetime | None = None
    fire: datetime | None = None


_HHMM = re.compile(r'[0-9]{2}:[0-9]{2}')


def _clock(text):
    if type(text) is not str or _HHMM.fullmatch(text) is None:
        return None
    hour, minute = int(text[:2]), int(text[3:])
    return time(hour, minute) if hour < 24 and minute < 60 else None


def _at(day, clock):
    return datetime.combine(day, clock, BEIJING)


def _midnight(day):
    return _at(day, time(0, 0))


def booking_plan(values, review_due, visit, now):
    """The App's plan for one rule and visit day. `values`: requirement, window_days, release_time; `review_due`: the
    rule's first possibly-changed Beijing day; `visit`: a date; `now`: an aware datetime."""
    now = now.astimezone(BEIJING)
    if visit < now.date():
        return Plan('past_visit')
    stale_from = _midnight(review_due)
    if now >= stale_from:
        return Plan('stale')
    requirement = values.get('requirement')
    if requirement == 'not_required':
        return Plan('not_needed')
    if requirement not in ('required', 'booking_or_on_site'):
        return Plan('unknown_window')
    window = values.get('window_days')
    if type(window) is not int:
        return Plan('unknown_window')
    first_day = visit - timedelta(days=window)
    release = values.get('release_time')
    if release is not None:
        clock = _clock(release)
        if clock is None:
            return Plan('unknown_window')
        opens = _at(first_day, clock)
        fire = opens - timedelta(minutes=LEAD_MINUTES)
        if opens <= now:
            return Plan('already_open', first_day, opens)
        if fire <= now:
            return Plan('opens_soon', first_day, opens)
        return Plan('stale') if fire >= stale_from else Plan('exact', first_day, opens, fire)
    fire = _at(first_day, time(MORNING_HOUR, 0))
    if fire <= now:
        return Plan('already_open', first_day)
    # A reminder must not fire after the rule is due for review: it would repeat a number that may have changed.
    return Plan('stale') if fire >= stale_from else Plan('first_day', first_day, None, fire)


# ----------------------------------------------------------------------------------------------------------------
def _dates(document):
    if document.get('calendar', {}).get('state') != 'dated':
        return {}
    out = {}
    for day in document['days']:
        try:
            out[day['day_index']] = date.fromisoformat(day['date'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _end_of(day):
    return _at(day, time(23, 59, 59))


def _usable(fact, today):
    return fact is not None and type(fact) is Fact and fact.sources and today < fact.review_due


def _proposal(kind, *, can_remind, official):
    return tuple(a for a in ALLOWED[kind]
                 if (a != 'set_reminder' or can_remind) and (a != 'open_official' or official))


def _booking(trip_id, document, facts, now, dates):
    out = []
    for item in document['items']:
        if item.get('kind') != 'sight':
            continue
        visit = dates.get(item['schedule']['start']['day_index'])
        if visit is None:
            continue
        fact = facts('booking', item)
        if not _usable(fact, now.date()):
            continue
        plan = booking_plan(fact.values, fact.review_due, visit, now)
        if plan.name not in ('exact', 'first_day', 'opens_soon', 'already_open'):
            continue
        out.append(Trigger(
            'booking_release', trip_id, item['id'], fact.key, visit, plan.fire, _end_of(visit), NOTIFY,
            tuple(sorted({'visit_day': visit.isoformat(), 'window_days': fact.values['window_days'],
                          'first_day': plan.first_day.isoformat(),
                          'opens_at': None if plan.opens is None else plan.opens.isoformat()}.items())),
            tuple(fact.sources),
            _proposal('booking_release', can_remind=plan.fire is not None, official=fact.official_url is not None)))
    return out


def _closed(trip_id, document, facts, now, dates):
    today = now.date()
    seen = {}

    def adapted(topic, subject):
        if topic != 'closed':
            return None
        fact = facts('closed', subject)
        if not _usable(fact, today):
            return None
        seen[subject['id']] = fact
        return FactValues(fact.key, dict(fact.values))

    found = check_plan(document, today=today, facts=adapted)
    out = []
    for finding in found.findings:
        if finding.code != 'closed_on_date':
            continue
        item_id = finding.item_ids[0]
        visit = date.fromisoformat(finding.value('visit_date'))
        if visit < today:
            continue
        fact = seen[item_id]
        fire = _at(visit - timedelta(days=1), time(CLOSED_EVENING_HOUR, 0))
        # A reminder must not fire on or after the fact's review day, as for booking releases.
        fire = fire if now < fire < _midnight(fact.review_due) else None
        out.append(Trigger(
            'closed_day', trip_id, item_id, fact.key, visit, fire, _end_of(visit), ASK,
            tuple(sorted({'visit_day': visit.isoformat(), 'weekday': visit.isoweekday()}.items())),
            tuple(fact.sources),
            _proposal('closed_day', can_remind=fire is not None, official=fact.official_url is not None)))
    return out


# ----------------------------------------------------------------------------------------------------------------
# Weather alerts.

def _point(item):
    """The item's place rounded to 0.1 degree (about 11 km, finer than any alert area): 'lat,lng'; None without one."""
    place = item.get('place') if type(item.get('place')) is dict else None
    coordinate = None if place is None else place.get('coordinate')
    if type(coordinate) is not dict:
        return None
    try:
        lat, lng = float(coordinate['latitude']), float(coordinate['longitude'])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return f'{lat:.1f},{lng:.1f}'


def _weather_slots(document, now):
    """{(day, point): first item id}, for the days from today to WEATHER_DAYS - 1 ahead, in day then content order."""
    dates = _dates(document)
    today = now.astimezone(BEIJING).date()
    slots = {}
    for item in document.get('items', ()):
        try:
            day = dates.get(item['schedule']['start']['day_index'])
        except (KeyError, TypeError):
            continue
        point = _point(item)
        if day is None or point is None or not today <= day < today + timedelta(days=WEATHER_DAYS):
            continue
        slots.setdefault((day, point), item['id'])
    return dict(sorted(slots.items(), key=lambda pair: pair[0][0]))


def weather_points(document, now):
    """The points `alerts` will be asked for: at most MAX_POINTS, nearest day first."""
    points = []
    for _, point in _weather_slots(document, now):
        if point not in points:
            points.append(point)
    return tuple(points[:MAX_POINTS])


def _weather(trip_id, document, alerts, now):
    if alerts is None:
        return []
    allowed = set(weather_points(document, now))
    out = []
    for (day, point), item_id in _weather_slots(document, now).items():
        if point not in allowed:
            continue
        found = alerts(point)
        if not found:
            continue
        found = [alert for alert in found if type(alert) is Alert]
        replaced = {old for alert in found for old in alert.supersedes}
        newest = {}   # (sender, kind) -> the newest word of that sender on that kind for the day
        for alert in sorted(found, key=lambda a: (a.issued_at, a.id), reverse=True):
            if alert.id in replaced or (alert.message_type == 'cancel' and alert.supersedes):
                continue   # a cancellation that names what it cancels has done its work by removing it
            group = (alert.sender, alert.event_code)
            if group in newest:
                continue
            start = alert.starts_at or alert.issued_at
            # A cancellation naming nothing is the newest word of its sender on its kind, whatever its own validity.
            if alert.message_type != 'cancel' and not (
                    start <= _end_of(day) and (alert.expires_at is None or alert.expires_at > _midnight(day))):
                continue
            newest[group] = alert
        card = {}   # kind -> the most severe standing alert of any sender, newest first among equals
        for alert in sorted(newest.values(), key=lambda a: (a.issued_at, a.id), reverse=True):
            if (alert.message_type == 'cancel' or alert.color not in ALERT_COLORS
                    or alert.event_code not in ALERT_EVENTS or alert.expires_at is None or alert.expires_at <= now):
                continue
            kept = card.get(alert.event_code)
            if kept is None or ALERT_COLORS.index(alert.color) > ALERT_COLORS.index(kept.color):
                card[alert.event_code] = alert
        for alert in card.values():
            out.append(Trigger(
                'weather_alert', trip_id, item_id, f'{alert.event_code}@{point}', day, None,
                min(alert.expires_at.astimezone(BEIJING), _end_of(day)), ASK,
                tuple(sorted({'visit_day': day.isoformat(), 'event': ALERT_EVENTS[alert.event_code],
                              'event_code': alert.event_code, 'event_name': alert.event_name, 'color': alert.color,
                              'headline': alert.headline, 'alert_id': alert.id,
                              'issued_at': alert.issued_at.astimezone(BEIJING).isoformat(),
                              'expires_at': alert.expires_at.astimezone(BEIJING).isoformat()}.items())),
                (Source(alert.sender or 'QWeather', ALERT_SOURCE_URL,
                        alert.issued_at.astimezone(BEIJING).date().isoformat()),),
                _proposal('weather_alert', can_remind=False, official=False)))
    return out


def _last_service(trip_id, document, facts, now, dates):
    today = now.date()
    seen = {}

    def adapted(topic, subject):
        if topic != 'last_service':
            return None
        fact = facts('last_service', subject)
        if not _usable(fact, today):
            return None
        seen[(subject['from_item_id'], subject['to_item_id'])] = fact
        return FactValues(fact.key, dict(fact.values))

    found = check_plan(document, today=today, facts=adapted)
    items = {item['id']: item for item in document['items']}
    buffer = RULES.last_service_buffer_minutes
    out = []
    for finding in found.findings:
        if finding.code not in ('after_last_service', 'last_service_unverified'):
            continue
        visit = dates.get(finding.day_index)
        if visit is None or visit < today:
            continue
        a, b = finding.item_ids
        departs = _midnight(visit) + timedelta(seconds=leaving(items[a]))
        if departs <= now:
            continue
        if finding.code == 'last_service_unverified':
            out.append(Trigger(
                'last_service', trip_id, a, f'{a}>{b}', visit, None, departs, ASK,
                tuple(sorted({'day': visit.isoformat(), 'line': None, 'last_departure': None,
                              'planned_departure': finding.value('leaves'), 'buffer_minutes': buffer}.items())),
                (), _proposal('last_service', can_remind=False, official=False), 'unverified'))
            continue
        fact = seen[(a, b)]
        fire = _at(visit, time(LAST_SERVICE_HOUR, 0))
        fire = fire if now < fire < min(departs, _midnight(fact.review_due)) else None
        line = fact.values.get('line')
        out.append(Trigger(
            'last_service', trip_id, a, fact.key, visit, fire, departs, ASK,
            tuple(sorted({'day': visit.isoformat(), 'line': line if type(line) is str else None,
                          'last_departure': finding.value('last_service'),
                          'planned_departure': finding.value('leaves'), 'buffer_minutes': buffer}.items())),
            tuple(fact.sources), _proposal('last_service', can_remind=fire is not None, official=False)))
    return out


_RUN = {'booking_release': _booking, 'closed_day': _closed, 'last_service': _last_service}


def triggers(trip, facts, now, enabled_kinds, *, alerts=None):
    """Triggers for one trip, never changing it.

    trip: {'trip_id': ..., 'content': structured.3 / structured.4 document}. facts: `(topic, item) -> Fact | None`.
    alerts: `(point) -> tuple[Alert] | None` for `weather_points(content, now)`; None gives no weather alert.
    now: an aware datetime. enabled_kinds: the kinds the traveler has on (any of `KINDS`); a kind left out gives
    nothing, and kinds computed elsewhere give nothing here. One trigger per dedupe key, the first item in content
    order winning; sorted by day, kind, key."""
    if type(now) is not datetime or now.tzinfo is None or now.utcoffset() is None:
        raise TypeError('now must be an aware datetime')
    enabled = tuple(enabled_kinds)
    unknown = [kind for kind in enabled if kind not in KINDS]
    if unknown:
        raise ValueError(f'unknown reminder kinds: {sorted(unknown)}')
    now = now.astimezone(BEIJING)
    document = trip['content']
    dates = _dates(document)
    out, keys = [], set()
    for kind in COMPUTED:
        if kind not in enabled:
            continue
        found = (_weather(trip['trip_id'], document, alerts, now) if kind == 'weather_alert'
                 else _RUN[kind](trip['trip_id'], document, facts, now, dates))
        for trigger in found:
            if trigger.dedupe_key not in keys:
                keys.add(trigger.dedupe_key)
                out.append(trigger)
    order = {kind: n for n, kind in enumerate(KINDS)}
    out.sort(key=lambda t: (t.day, order[t.kind], t.key, t.item_id))
    return tuple(out)
