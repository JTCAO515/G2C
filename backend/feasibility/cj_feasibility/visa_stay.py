"""Visa-free stay countdown triggers (A-5 #2849, plan: docs/plan/build100/proactive-reminders.md section 2, #2859).

The countdown is computed on the phone (`LioReminderPlanner.stayTriggers`): the passport country, the arrival day
and the length of stay never leave it. This module is the same rule on the server, for the day a traveler agrees to
share them (R-2a #2669); until then nothing calls it outside tests. Both sides run the shared vectors in
`contracts/reminders/visa-stay-vectors.v1.json` and must give the same records.

Pure: no database, HTTP, model, clock or environment. `rules` is the parsed `arrival_rules.v1.json` document
(`cj_fact.arrival.load_rules`), the same file the App bundles.

Counting (unchanged from #1790, the App's `LioArrivalRules.evaluate`): the arrival day is day 1, so the last allowed
day is arrival + max_stay_days - 1. The National Immigration Administration's Q&A of 2026-12-01 counts the 30 days
from the day after entry, and the 240-hour transit rule runs from 00:00 the day after entry, so this is one day
earlier than the official count: a plan one day over (`stay_at_limit`) is asked about, never called an overstay.

Records (`REMINDER-TRIGGER.1`, kind `visa_stay`, subject key the policy id):

* variants `3` and `1`: 09:00 on the third and on the last day before the last allowed day, when that day is on or
  after the arrival day, on or before the planned last day and before the rules' review day. A transit stay is a card
  only (`fire_at` null): the rules do not carry the transit areas yet. A day whose 09:00 has passed is a card only.
  The record lasts until the end of its own day; `day` is the last allowed day.
* variant `limit`: the plan is one day over the limit as we count it. A question card, no notification, no days left.
* variant `mismatch`: the trip's last item is later than the planned last day. A question card, dismiss only (muting
  it would mute the whole countdown).

Rules on or past their review day (checked_at + review_every_days) give nothing: the same day the booking rules count
as possibly changed.
"""
from datetime import date, datetime, time, timedelta, timezone

VERSION = 'REMINDER-TRIGGER.1'
BEIJING = timezone(timedelta(hours=8))
MORNING_HOUR = 9  # LioReminderPlanner.morningHour
WARNING_DAYS = (3, 1)  # LioReminderPlanner.stayWarningDays

# evaluate's outcomes
VISA_FREE, TRANSIT, VISA_REQUIRED, CHECK_OFFICIAL = 'visa_free', 'transit', 'visa_required', 'check_official'
REASONS = ('not_covered', 'not_verified', 'policy_ended', 'policy_may_end_during_trip', 'overdue_for_review',
           'stay_at_limit')


def _day(text):
    return None if text is None else date.fromisoformat(text)


def review_due(rules):
    """The first day the rules count as possibly changed."""
    return _day(rules['checked_at']) + timedelta(days=rules['review_every_days'])


def planned_last_day(arrival, stay_days):
    """`LioArrivalTrip.lastDay`: stay_days counts calendar days in China, arrival and departure included."""
    return arrival + timedelta(days=max(stay_days, 1) - 1)


def evaluate(rules, country_code, arrival, stay_days, onward, today):
    """The App's `LioArrivalRules.evaluate`, branch for branch.

    Returns (outcome, reason, policy, limit_policy): outcome one of VISA_FREE, TRANSIT, VISA_REQUIRED, CHECK_OFFICIAL;
    reason one of REASONS for CHECK_OFFICIAL; policy the policy for VISA_FREE / TRANSIT; limit_policy the policy the
    plan is one day over for `stay_at_limit`."""
    country = next((c for c in rules['countries'] if c['code'] == country_code), None)
    if country is None:
        return CHECK_OFFICIAL, 'not_covered', None, None
    if today >= review_due(rules):
        return CHECK_OFFICIAL, 'overdue_for_review', None, None
    by_id = {p['id']: p for p in rules['policies']}
    own = [by_id[pid] for pid in country['policies'] if pid in by_id]
    last = planned_last_day(arrival, stay_days)
    ended = may_end = False
    limit = None
    for kind in (VISA_FREE, TRANSIT):
        for policy in own:
            if policy['kind'] != kind:
                continue
            if kind == TRANSIT and not onward:
                continue
            if not 1 <= stay_days <= policy['max_stay_days'] + 1:
                continue
            valid_from, valid_until = _day(policy['valid_from']), _day(policy['valid_until'])
            if valid_from is not None and arrival < valid_from:
                continue
            if valid_until is not None:
                if arrival > valid_until:
                    ended = True
                    continue
                if last > valid_until:
                    may_end = True
                    continue
            if stay_days == policy['max_stay_days'] + 1:
                limit = limit or policy
                continue
            return kind, None, policy, None
    if limit is not None:
        return CHECK_OFFICIAL, 'stay_at_limit', None, limit
    if may_end:
        return CHECK_OFFICIAL, 'policy_may_end_during_trip', None, None
    if ended:
        return CHECK_OFFICIAL, 'policy_ended', None, None
    if country['otherwise'] == 'visa_required':
        return VISA_REQUIRED, None, None, None
    return CHECK_OFFICIAL, 'not_verified', None, None


def _at(day, clock):
    return datetime.combine(day, clock, BEIJING)


def _iso(value):
    return value.isoformat() if value is not None else None


def _sources(policy):
    return [{'title': s['publisher']['zh'], 'url': s['url'], 'checked_at': policy['checked_at']}
            for s in policy['sources']]


def _record(policy, day, variant, fire_at, expires_day, level, facts, proposal):
    return {
        'version': VERSION, 'kind': 'visa_stay',
        'subject': {'trip_id': None, 'item_id': None, 'key': policy['id']},
        'day': day.isoformat(), 'fire_at': _iso(fire_at), 'expires_at': _at(expires_day, time(23, 59, 59)).isoformat(),
        'level': level, 'facts': facts, 'sources': _sources(policy),
        'dedupe_key': f'visa_stay:{policy["id"]}:{day.isoformat()}:{variant}', 'proposal': proposal,
    }


def triggers(rules, country_code, arrival, stay_days, onward, now, trip_last_day=None):
    """The visa_stay records for one traveler as of `now` (an aware datetime), in the order: countdown (3, 1), limit,
    mismatch. `trip_last_day`: the date of the plan's last item, when the plan has dates."""
    if type(now) is not datetime or now.utcoffset() is None:
        raise TypeError('now must be an aware datetime')
    now = now.astimezone(BEIJING)
    today = now.date()
    outcome, _, policy, limit = evaluate(rules, country_code, arrival, stay_days, onward, today)
    planned = planned_last_day(arrival, stay_days)
    out = []
    if outcome in (VISA_FREE, TRANSIT):
        last_allowed = arrival + timedelta(days=policy['max_stay_days'] - 1)
        due = review_due(rules)
        for left in WARNING_DAYS:
            day = last_allowed - timedelta(days=left)
            if not (arrival <= day <= planned and day < due and today <= day):
                continue
            fire = _at(day, time(MORNING_HOUR, 0))
            fire = fire if outcome == VISA_FREE and fire > now else None
            facts = {'policy_id': policy['id'], 'kind': outcome, 'max_days': policy['max_stay_days'],
                     'arrival_day': arrival.isoformat(), 'last_allowed_day': last_allowed.isoformat(),
                     'planned_last_day': planned.isoformat(), 'days_left': left}
            proposal = ['open_official'] + (['set_reminder'] if fire is not None else []) + ['dismiss', 'mute_kind']
            out.append(_record(policy, last_allowed, str(left), fire, day, 'notify', facts, proposal))
    elif limit is not None and today <= planned:
        facts = {'policy_id': limit['id'], 'kind': limit['kind'], 'max_days': limit['max_stay_days'],
                 'arrival_day': arrival.isoformat(), 'planned_last_day': planned.isoformat()}
        out.append(_record(limit, planned, 'limit', None, planned, 'ask', facts,
                           ['open_official', 'dismiss', 'mute_kind']))
    counted = policy or limit
    if counted is not None and trip_last_day is not None and trip_last_day > planned and today <= trip_last_day:
        facts = {'arrival_day': arrival.isoformat(), 'planned_last_day': planned.isoformat(),
                 'trip_last_day': trip_last_day.isoformat()}
        out.append(_record(counted, planned, 'mismatch', None, trip_last_day, 'ask', facts, ['dismiss']))
    return out
