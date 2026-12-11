"""A-2 (#2846): booking release and closed day triggers, REMINDER-TRIGGER.1 records, and the vectors shared with the
App's LioAttractionReminder (contracts/reminders/booking-release-vectors.v1.json)."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from cj_feasibility import reminders as rm
from cj_feasibility.reminders import BEIJING, Fact, Source, booking_plan, triggers
from test_plan_check import doc

VECTORS = Path(__file__).resolve().parents[3] / 'contracts' / 'reminders' / 'booking-release-vectors.v1.json'
ALL = rm.KINDS
SOURCE = (Source('故宫博物院官方购票', 'https://ticket.dpm.org.cn/', '2026-12-07'),)


def bj(text):
    return datetime.fromisoformat(text).replace(tzinfo=BEIJING) if '+' not in text else datetime.fromisoformat(text)


def booking_fact(key='beijing.palace-museum', checked='2026-12-07', official=True, **values):
    values = {'requirement': 'required', 'window_days': 7, 'release_time': '20:00', **values}
    return Fact(key, values, SOURCE, date.fromisoformat(checked) + timedelta(days=30),
                'https://ticket.dpm.org.cn/' if official else None)


def closed_fact(weekdays=(1,), key='pl_bj_cstm', checked='2026-12-07'):
    return Fact(key, {'closed_weekdays': tuple(weekdays)}, SOURCE, date.fromisoformat(checked) + timedelta(days=30),
                'https://cstm.org.cn/')


def facts_for(booking=None, closed=None):
    """facts callable from {item id: Fact} per topic."""
    def facts(topic, item):
        return {'booking': booking or {}, 'closed': closed or {}}.get(topic, {}).get(item['id'])
    return facts


def trip(plan, start='2026-12-14'):
    return {'trip_id': 'trip-1', 'content': doc(plan, start)}


# 2026-12-14 is a Monday: day 1 Monday, day 2 Tuesday, ...
WEEK = [[('a', '故宫', '09:00', '12:00')], [('b', '国博', '09:00', '12:00')], [('c', '天坛', '09:00', '12:00')],
        [('d', '颐和园', '09:00', '12:00')], [('e', '景山', '09:00', '12:00')], [('f', '北海', '09:00', '12:00')],
        [('g', '雍和宫', '09:00', '12:00')]]


# --- shared vectors ------------------------------------------------------------------------------------------------
def _cases():
    return json.loads(VECTORS.read_text('utf-8'))['cases']


@pytest.mark.parametrize('case', _cases(), ids=lambda c: c['name'])
def test_shared_vectors(case):
    vectors = json.loads(VECTORS.read_text('utf-8'))
    rule = case['rule']
    due = date.fromisoformat(rule['checked_on']) + timedelta(days=vectors['review_days'])
    now = datetime.fromisoformat(case['now'].replace('Z', '+00:00'))
    plan = booking_plan(rule, due, date.fromisoformat(case['visit']), now)
    expect = case['expect']
    assert plan.name == expect['plan']
    assert (plan.first_day.isoformat() if plan.first_day else None) == expect.get('first_day')
    assert plan.opens == (datetime.fromisoformat(expect['opens']) if 'opens' in expect else None)
    assert plan.fire == (datetime.fromisoformat(expect['fire']) if 'fire' in expect else None)


def test_vectors_cover_every_plan_and_the_review_period_matches_the_app():
    vectors = json.loads(VECTORS.read_text('utf-8'))
    assert vectors['review_days'] == 30  # LioAttractionBookingRule.reviewDays
    assert {c['expect']['plan'] for c in vectors['cases']} == {
        'exact', 'first_day', 'opens_soon', 'already_open', 'unknown_window', 'not_needed', 'past_visit', 'stale'}
    assert len({c['name'] for c in vectors['cases']}) == len(vectors['cases'])


# --- booking release -----------------------------------------------------------------------------------------------
def test_booking_release_fires_ten_minutes_before_release_and_records_the_facts():
    found = triggers(trip(WEEK), facts_for(booking={'f': booking_fact()}), bj('2026-12-10T09:00:00'), ALL)
    assert len(found) == 1
    record = found[0].record()
    assert record == {
        'version': 'REMINDER-TRIGGER.1', 'kind': 'booking_release',
        'subject': {'trip_id': 'trip-1', 'item_id': 'f', 'key': 'beijing.palace-museum'},
        'day': '2026-12-19', 'fire_at': '2026-12-12T19:50:00+08:00', 'expires_at': '2026-12-19T23:59:59+08:00',
        'level': 'notify',
        'facts': {'visit_day': '2026-12-19', 'window_days': 7, 'first_day': '2026-12-12',
                  'opens_at': '2026-12-12T20:00:00+08:00'},
        'sources': [{'title': '故宫博物院官方购票', 'url': 'https://ticket.dpm.org.cn/', 'checked_at': '2026-12-07'}],
        'dedupe_key': 'booking_release:beijing.palace-museum:2026-12-19',
        'proposal': ['open_official', 'set_reminder', 'dismiss', 'mute_kind'],
    }


def test_booking_release_without_release_time_fires_at_nine():
    fact = booking_fact(key='beijing.mao-mausoleum', window_days=6, release_time=None)
    (found,) = triggers(trip(WEEK), facts_for(booking={'g': fact}), bj('2026-12-10T09:00:00'), ALL)
    assert found.fire_at == bj('2026-12-14T09:00:00')
    assert found.record()['facts']['opens_at'] is None


def test_booking_open_or_opening_within_minutes_is_a_card_without_a_notification():
    facts = facts_for(booking={'f': booking_fact()})
    (soon,) = triggers(trip(WEEK), facts, bj('2026-12-12T19:55:00'), ALL)
    (open_,) = triggers(trip(WEEK), facts, bj('2026-12-13T08:00:00'), ALL)
    for found in (soon, open_):
        assert found.fire_at is None
        assert found.proposal == ('open_official', 'dismiss', 'mute_kind')
    assert soon.record()['facts']['opens_at'] == '2026-12-12T20:00:00+08:00'


@pytest.mark.parametrize('fact', [
    None,
    booking_fact(requirement='not_required'),
    booking_fact(requirement=None),
    booking_fact(window_days=None),
    booking_fact(checked='2026-11-09'),  # due 2026-12-09: past its review period
    booking_fact(checked='2026-11-12'),  # due 2026-12-12: the reminder would fire on the review day
], ids=['no fact', 'not required', 'requirement unknown', 'no window', 'past review', 'fires after review'])
def test_booking_gives_nothing_without_usable_data(fact):
    assert triggers(trip(WEEK), facts_for(booking={'f': fact}), bj('2026-12-10T09:00:00'), ALL) == ()


def test_booking_needs_a_dated_sight_on_a_day_not_past():
    facts = facts_for(booking={'a': booking_fact(), 'f': booking_fact()})
    undated = {'trip_id': 'trip-1', 'content': doc(WEEK, None)}
    assert triggers(undated, facts, bj('2026-12-10T09:00:00'), ALL) == ()
    found = triggers(trip(WEEK), facts, bj('2026-12-15T09:00:00'), ALL)
    assert [t.item_id for t in found] == ['f']  # day 1 (14 Dec) is past
    food = trip([[('a', '故宫', '09:00', '12:00', 'meal')]])
    assert triggers(food, facts, bj('2026-12-10T09:00:00'), ALL) == ()


def test_booking_without_an_official_url_offers_no_official_page():
    (found,) = triggers(trip(WEEK), facts_for(booking={'f': booking_fact(official=False)}),
                        bj('2026-12-10T09:00:00'), ALL)
    assert found.proposal == ('set_reminder', 'dismiss', 'mute_kind')


def test_same_sight_twice_on_one_day_is_one_trigger():
    plan = [[('a', '故宫', '09:00', '10:00'), ('b', '故宫', '15:00', '16:00')]]
    facts = facts_for(booking={'a': booking_fact(), 'b': booking_fact()})
    found = triggers(trip(plan, '2026-12-19'), facts, bj('2026-12-10T09:00:00'), ALL)
    assert [(t.item_id, t.dedupe_key) for t in found] == [('a', 'booking_release:beijing.palace-museum:2026-12-19')]


# --- closed day ----------------------------------------------------------------------------------------------------
def test_closed_day_asks_and_offers_a_reminder_the_evening_before():
    facts = facts_for(closed={'a': closed_fact((1,)), 'b': closed_fact((1,), key='pl_bj_other')})
    (found,) = triggers(trip(WEEK), facts, bj('2026-12-10T09:00:00'), ALL)
    record = found.record()
    assert record['kind'] == 'closed_day' and record['level'] == 'ask'
    assert record['subject'] == {'trip_id': 'trip-1', 'item_id': 'a', 'key': 'pl_bj_cstm'}
    assert record['day'] == '2026-12-14' and record['facts'] == {'visit_day': '2026-12-14', 'weekday': 1}
    assert record['fire_at'] == '2026-12-13T18:00:00+08:00'
    assert record['expires_at'] == '2026-12-14T23:59:59+08:00'
    assert record['dedupe_key'] == 'closed_day:pl_bj_cstm:2026-12-14'
    assert record['proposal'] == ['review_change', 'set_reminder', 'open_official', 'dismiss', 'mute_kind']


def test_closed_day_reminder_never_fires_on_or_after_the_review_day():
    # Review day 2026-12-13: the 18:00 reminder that day would repeat a closure that may have changed.
    (found,) = triggers(trip(WEEK), facts_for(closed={'a': closed_fact(checked='2026-11-13')}),
                        bj('2026-12-10T09:00:00'), ALL)
    assert found.fire_at is None and 'set_reminder' not in found.proposal
    # Review day 2026-12-14: the reminder the evening before is kept.
    (kept,) = triggers(trip(WEEK), facts_for(closed={'a': closed_fact(checked='2026-11-14')}),
                       bj('2026-12-10T09:00:00'), ALL)
    assert kept.fire_at == bj('2026-12-13T18:00:00')


def test_closed_day_after_the_evening_before_is_a_card_only():
    (found,) = triggers(trip(WEEK), facts_for(closed={'a': closed_fact()}), bj('2026-12-13T18:00:00'), ALL)
    assert found.fire_at is None and 'set_reminder' not in found.proposal
    (today,) = triggers(trip(WEEK), facts_for(closed={'a': closed_fact()}), bj('2026-12-14T08:00:00'), ALL)
    assert today.day == date(2026, 12, 14)
    assert triggers(trip(WEEK), facts_for(closed={'a': closed_fact()}), bj('2026-12-15T08:00:00'), ALL) == ()


@pytest.mark.parametrize('fact', [None, closed_fact(()), closed_fact((2,)), closed_fact(checked='2026-11-10'),
                                  closed_fact((8,))],
                         ids=['no fact', 'no closed day', 'other weekday', 'past review', 'malformed'])
def test_closed_day_gives_nothing_without_a_closure(fact):
    assert triggers(trip(WEEK), facts_for(closed={'a': fact}), bj('2026-12-10T09:00:00'), ALL) == ()


def test_closed_weekday_on_a_holiday_break_or_past_the_holiday_library_gives_nothing():
    # 2027-10-04 is a Monday inside the National Day break; 2029-03-12 is a Monday past chinese-calendar's years.
    # Neither is a known closure, so neither reminds, whatever open_on_public_holidays says (not read, see module).
    for start in ('2027-10-04', '2029-03-12'):
        assert triggers(trip(WEEK, start), facts_for(closed={'a': closed_fact()}), bj('2026-12-10T09:00:00'),
                        ALL) == ()
    # The Monday after the break is an ordinary Monday again.
    (found,) = triggers(trip(WEEK, '2027-10-11'), facts_for(closed={'a': closed_fact()}),
                        bj('2026-12-10T09:00:00'), ALL)
    assert found.day == date(2027, 10, 11)


def test_undated_trip_gives_no_closed_day():
    undated = {'trip_id': 'trip-1', 'content': doc(WEEK, None)}
    assert triggers(undated, facts_for(closed={'a': closed_fact()}), bj('2026-12-10T09:00:00'), ALL) == ()


# --- kinds, order and inputs ---------------------------------------------------------------------------------------
def test_each_kind_can_be_turned_off():
    facts = facts_for(booking={'f': booking_fact()}, closed={'a': closed_fact()})
    now = bj('2026-12-10T09:00:00')
    assert [t.kind for t in triggers(trip(WEEK), facts, now, ALL)] == ['closed_day', 'booking_release']
    assert [t.kind for t in triggers(trip(WEEK), facts, now, ['booking_release'])] == ['booking_release']
    assert [t.kind for t in triggers(trip(WEEK), facts, now, ['closed_day', 'weather_alert'])] == ['closed_day']
    assert triggers(trip(WEEK), facts, now, []) == ()


def test_now_in_another_zone_is_converted_to_beijing():
    facts = facts_for(booking={'f': booking_fact()})
    utc = datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc)
    assert triggers(trip(WEEK), facts, utc, ALL) == triggers(trip(WEEK), facts, bj('2026-12-10T09:00:00'), ALL)
    # "Today" is the Beijing date: 16:30Z on 14 Dec is already 15 Dec in Beijing, so the Monday visit is past.
    closed = facts_for(closed={'a': closed_fact()})
    assert triggers(trip(WEEK), closed, datetime(2026, 12, 14, 16, 30, tzinfo=timezone.utc), ALL) == ()
    (today,) = triggers(trip(WEEK), closed, datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc), ALL)
    assert today.day == date(2026, 12, 14) and today.fire_at is None


@pytest.mark.parametrize('clock', ['２０:００', '²0:00', '20:0', '24:00', '20-00'])
def test_release_time_must_be_plain_ascii_hh_mm(clock):
    found = triggers(trip(WEEK), facts_for(booking={'f': booking_fact(release_time=clock)}), bj('2026-12-10T09:00:00'),
                     ALL)
    assert found == ()


def test_bad_inputs_are_refused():
    with pytest.raises(ValueError):
        triggers(trip(WEEK), facts_for(), bj('2026-12-10T09:00:00'), ['booking'])
    with pytest.raises(TypeError):
        triggers(trip(WEEK), facts_for(), datetime(2026, 12, 10, 9), ALL)
    with pytest.raises(TypeError):
        triggers(trip(WEEK), facts_for(), date(2026, 12, 10), ALL)


def test_trip_is_not_changed():
    value = trip(WEEK)
    before = json.dumps(value, sort_keys=True)
    triggers(value, facts_for(booking={'f': booking_fact()}, closed={'a': closed_fact()}), bj('2026-12-10T09:00:00'),
             ALL)
    assert json.dumps(value, sort_keys=True) == before


# --- last service (A-3 #2847) --------------------------------------------------------------------------------------
from test_plan_check import estimate  # noqa: E402

METRO = (Source('北京地铁', 'https://www.bjsubway.com/', '2026-12-07'),)


def late_trip(leaves='22:30', *, ends_next_day=False, start='2026-12-14'):
    """Day 1 (Monday 12-14): `a` from 20:00 to `leaves`, a transit leg to the hotel."""
    document = doc([[('a', '后海', '20:00', leaves, 'free_time'), ('b', '酒店', '23:59', None, 'hotel')], []], start)
    if ends_next_day:
        next(i for i in document['items'] if i['id'] == 'a')['schedule']['end']['day_index'] = 2
    return {'trip_id': 'trip-1', 'content': estimate(document, 'a', 'b', 'transit', 600)}


def last_card(last='23:00', checked='2026-12-07', **values):
    fact = Fact('beijing.metro.line-1.last', {'last_service': last, **values}, METRO,
                date.fromisoformat(checked) + timedelta(days=30), None)

    def facts(topic, subject):
        return fact if topic == 'last_service' and subject.get('from_item_id') == 'a' else None
    return facts


def test_late_transit_with_no_data_is_a_card_saying_unverified_and_no_time():
    """Today: no last-service card exists anywhere (#2982), so this is the only last_service record served."""
    (t,) = triggers(late_trip('22:30'), lambda topic, item: None, bj('2026-12-14T09:00:00'), ALL)
    assert t.record() == {
        'version': 'REMINDER-TRIGGER.1', 'kind': 'last_service',
        'subject': {'trip_id': 'trip-1', 'item_id': 'a', 'key': 'a>b'}, 'day': '2026-12-14', 'fire_at': None,
        'expires_at': '2026-12-14T22:30:00+08:00', 'level': 'ask',
        'facts': {'day': '2026-12-14', 'line': None, 'last_departure': None, 'planned_departure': '22:30',
                  'buffer_minutes': 20},
        'sources': [], 'dedupe_key': 'last_service:a>b:2026-12-14:unverified',
        'proposal': ['review_change', 'dismiss', 'mute_kind']}


def test_missing_the_last_service_asks_and_may_remind_at_four():
    (t,) = triggers(late_trip('22:50'), last_card(line='1号线'), bj('2026-12-14T09:00:00'), ALL)
    record = t.record()
    assert (record['fire_at'], record['level'], record['subject']['key']) == (
        '2026-12-14T16:00:00+08:00', 'ask', 'beijing.metro.line-1.last')
    assert record['facts'] == {'day': '2026-12-14', 'line': '1号线', 'last_departure': '23:00',
                               'planned_departure': '22:50', 'buffer_minutes': 20}
    assert record['sources'] == [{'title': '北京地铁', 'url': 'https://www.bjsubway.com/', 'checked_at': '2026-12-07'}]
    assert record['proposal'] == ['review_change', 'set_reminder', 'dismiss', 'mute_kind']
    assert record['dedupe_key'] == 'last_service:beijing.metro.line-1.last:2026-12-14'


def test_in_time_for_the_last_service_gives_nothing():
    assert triggers(late_trip('22:40'), last_card(), bj('2026-12-14T09:00:00'), ALL) == ()   # 20 minutes to spare
    assert triggers(late_trip('21:30'), lambda topic, item: None, bj('2026-12-14T09:00:00'), ALL) == ()  # not late


def test_after_four_the_card_stays_without_a_notification_until_departure():
    (t,) = triggers(late_trip('22:50'), last_card(), bj('2026-12-14T17:00:00'), ALL)
    assert (t.fire_at, 'set_reminder' in t.proposal) == (None, False)
    assert triggers(late_trip('22:50'), last_card(), bj('2026-12-14T22:50:00'), ALL) == ()   # gone once departed
    assert triggers(late_trip('22:50'), last_card(), bj('2026-12-15T09:00:00'), ALL) == ()   # a day past


def test_a_card_past_review_is_not_used_and_the_leg_is_unverified():
    (t,) = triggers(late_trip('22:50'), last_card(checked='2026-11-01'), bj('2026-12-14T09:00:00'), ALL)
    assert (t.variant, t.key, dict(t.facts)['last_departure'], t.sources) == ('unverified', 'a>b', None, ())


def test_a_reminder_never_fires_on_or_after_the_cards_review_day():
    (t,) = triggers(late_trip('22:50', start='2027-01-06'), last_card(checked='2026-12-07'),
                    bj('2027-01-05T09:00:00'), ALL)   # review day 2027-01-06 = the trip day
    assert t.fire_at is None and t.variant is None


def test_an_item_past_midnight_leaves_the_next_morning():
    (t,) = triggers(late_trip('00:30', ends_next_day=True), lambda topic, item: None, bj('2026-12-14T09:00:00'), ALL)
    assert (t.day.isoformat(), dict(t.facts)['planned_departure'], t.expires_at.isoformat()) == (
        '2026-12-14', '00:30', '2026-12-15T00:30:00+08:00')
    (t,) = triggers(late_trip('00:30', ends_next_day=True), last_card(), bj('2026-12-14T09:00:00'), ALL)
    assert (t.variant, dict(t.facts)['last_departure']) == (None, '23:00')


def test_last_service_can_be_turned_off_and_needs_a_dated_trip():
    assert triggers(late_trip('22:30'), lambda topic, item: None, bj('2026-12-14T09:00:00'),
                    [k for k in ALL if k != 'last_service']) == ()
    undated = late_trip('22:30', start=None)
    assert triggers(undated, lambda topic, item: None, bj('2026-12-14T09:00:00'), ALL) == ()
