"""F-5 (#2737, F5-a): the six feasibility checks, each with a passing and a failing case, and their words."""
from copy import deepcopy
from datetime import date

import pytest

from cj_feasibility import plan_check as pc
from cj_feasibility.plan_check import CONFLICT, RULES, UNVERIFIED, WARN, FactValues, check_plan
from cj_feasibility.plan_check_text import MODEL, TRAVELER, UNVERIFIED_TRAVELER, model_lines, traveler_lines
from cj_trip import structured_v3, structured_v4

ZONE = dict(state='known', value='Asia/Shanghai')
MONDAY = '2027-03-15'  # day 1 Monday, day 2 Tuesday, day 3 Wednesday
TODAY = date(2027, 3, 1)


def _event(day, clock):
    return dict(day_index=day, time=dict(state='known', value=clock) if clock else dict(state='unknown'),
                timezone=ZONE, utc_offset=dict(state='unknown'))


def _place(name):
    return dict(state='unconfirmed', amap_id=None, name_zh=name, name_en=name + ' EN', name_en_source=None,
                coordinate=None, coordinate_role=None, address=None, source=None)


def _item(item_id, day, name, start, end, kind):
    return dict(id=item_id, text=name, verification='pending', evidence=[],
                schedule=dict(start=_event(day, start), end=_event(day, end)),
                fixed=dict(state='known', value=False), source_category='unknown', source_refs=[],
                kind=kind, place=_place(name), note=None, tip=None, reason_refs=[])


def doc(plan, start_date=MONDAY):
    """plan: list of days; each day a list of (id, name, start, end[, kind])."""
    items = [_item(row[0], d, row[1], row[2], row[3], row[4] if len(row) > 4 else 'sight')
             for d, rows in enumerate(plan, 1) for row in rows]
    days = [dict(day_index=d, theme=f'主题 {d}', area=f'片区 {d}') for d in range(1, len(plan) + 1)]
    calendar = dict(state='undated')
    state = 'not_checked'
    if start_date:
        calendar = dict(state='dated', start_date=start_date)
        for day, value in zip(days, structured_v3.calendar_dates(date.fromisoformat(start_date), len(days))):
            day['date'] = value
        state = 'unknown'
    checks = [dict(kind=k, state=state, day_indices=list(range(1, len(days) + 1)), item_ids=[],
                   reason='not yet checked' if start_date else 'date_not_set', evidence_refs=[])
              for k in ('weather', 'day_opening')]
    document = dict(content_version='structured.4', title='北京', calendar=calendar, days=days, items=items,
                    sources=[], date_checks=checks, legs=[],
                    lodging=dict(area='东城', recommendations=[dict(place=_place('酒店A'), note=None, reason_refs=[]),
                                                                dict(place=_place('酒店B'), note=None, reason_refs=[])]))
    document['legs'] = [dict(day_index=d, from_item_id=a, to_item_id=b, state='unconfirmed', mode=None,
                             duration_seconds=None, distance_m=None, source=None,
                             time_semantics='provider_estimate_at_query_time', future_guaranteed=False)
                        for d, a, b in structured_v4.adjacent_pairs(document)]
    structured_v4.validate_document(document)
    return document


def estimate(document, a, b, mode, seconds):
    for leg in document['legs']:
        if (leg['from_item_id'], leg['to_item_id']) == (a, b):
            leg.update(state='estimated', mode=mode, duration_seconds=seconds, distance_m=1000,
                       source=dict(provider='amap', kind='route', reference='r', sha256='1' * 64))
    structured_v4.validate_document(document)
    return document


def cards(**by_topic):
    """facts callable from {topic: {item_or_leg_key: values}}; a leg is keyed 'from>to'."""
    def facts(topic, subject):
        key = subject.get('id') or f"{subject['from_item_id']}>{subject['to_item_id']}"
        values = by_topic.get(topic, {}).get(key)
        return None if values is None else FactValues(f'test.{topic}.{key}', dict(values))
    return facts


def codes(result, check=None):
    return [(f.code, f.level, f.item_ids) for f in result.findings if check is None or f.check == check]


# 1 ---------------------------------------------------------------------------------------------------------------
def test_overlap_pass_and_fail():
    ok = doc([[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '11:00', '12:00')]])
    assert codes(check_plan(ok, today=TODAY), 'overlap') == []
    bad = doc([[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '10:30', '12:00')]])
    assert codes(check_plan(bad, today=TODAY), 'overlap') == [('overlap', CONFLICT, ('a', 'b'))]
    # Same start with an unknown end: one point inside the other (trip_ops rule).
    point = doc([[('a', '天坛', '09:00', None), ('b', '故宫', '09:00', '10:00')]])
    assert codes(check_plan(point, today=TODAY), 'overlap') == [('overlap', CONFLICT, ('a', 'b'))]
    # Different days never overlap.
    apart = doc([[('a', '天坛', '09:00', '11:00')], [('b', '故宫', '09:00', '11:00')]])
    assert codes(check_plan(apart, today=TODAY), 'overlap') == []


# 2 ---------------------------------------------------------------------------------------------------------------
def test_transfer_fits_or_is_too_tight_with_the_buffer():
    plan = [[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '11:40', '13:00')]]
    fits = estimate(doc(plan), 'a', 'b', 'transit', 30 * 60)  # 30 + 10 buffer = 40 <= 40
    assert codes(check_plan(fits, today=TODAY), 'transfer') == []
    tight = estimate(doc(plan), 'a', 'b', 'transit', 31 * 60)  # 41 > 40
    (finding,) = [f for f in check_plan(tight, today=TODAY).findings if f.check == 'transfer']
    assert (finding.code, finding.level, finding.value('need_minutes'), finding.value('gap_minutes')) == \
        ('transfer_too_tight', CONFLICT, 41, 40)


def test_an_unconfirmed_leg_is_never_zero_seconds_nor_another_mode():
    """#977: a gap of zero with an unconfirmed leg is not a pass; an observation is used only for that leg."""
    document = doc([[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '11:00', '12:00')]])
    assert codes(check_plan(document, today=TODAY), 'transfer') == [('transfer_unverified', UNVERIFIED, ('a', 'b'))]
    seen = check_plan(document, today=TODAY, legs={('a', 'b'): ('walking', 15 * 60)})
    assert codes(seen, 'transfer') == [('transfer_too_tight', CONFLICT, ('a', 'b'))]
    # An observation for another pair does not stand in.
    other = check_plan(document, today=TODAY, legs={('b', 'a'): ('taxi', 60)})
    assert codes(other, 'transfer') == [('transfer_unverified', UNVERIFIED, ('a', 'b'))]
    # The document's own estimate wins over an observation.
    estimate(document, 'a', 'b', 'taxi', 0)
    kept = check_plan(document, today=TODAY, legs={('a', 'b'): ('walking', 3600)})
    assert dict(kept.findings[0].values)['mode'] == 'taxi'


def test_a_taxi_leg_is_called_a_taxi():
    document = estimate(doc([[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '11:05', '12:00')]]), 'a', 'b', 'taxi', 900)
    result = check_plan(document, today=TODAY)
    assert '打车约 15 分钟' in traveler_lines(result, document, 'zh')[0]
    assert 'by taxi' in traveler_lines(result, document, 'en')[0]
    assert 'by taxi' in model_lines(result, lambda i: 'd1.' + str('ab'.index(i) + 1))[0]
    walk = estimate(doc([[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '11:05', '12:00')]]), 'a', 'b', 'walking', 900)
    assert '15 min on foot' in traveler_lines(check_plan(walk, today=TODAY), walk, 'en')[0]


# 3 ---------------------------------------------------------------------------------------------------------------
HOURS = dict(opens='08:30', closes='17:00', last_entry='16:00')


@pytest.mark.parametrize('start,end,expected', [
    ('09:00', '12:00', None),
    ('08:00', '10:00', 'before_opening'),
    ('16:10', '16:50', 'after_last_entry'),
    ('15:00', '17:30', 'after_closing'),
])
def test_opening_hours(start, end, expected):
    document = doc([[('a', '故宫', start, end)]])
    result = check_plan(document, today=TODAY, facts=cards(hours=dict(a=HOURS), closed=dict(a=dict(closed_weekdays=()))))
    assert codes(result, 'hours') == ([] if expected is None else [(expected, CONFLICT, ('a',))])


def test_hours_unknown_or_past_the_hard_deadline_are_unverified():
    """No card, a card without the values (F-1 lists them as unknown), and values_on past the hard deadline ({})."""
    document = doc([[('a', '故宫', '09:00', '10:00'), ('b', '天坛', '10:30', '11:00'), ('c', '颐和园', '12:00', '13:00')]])
    facts = cards(hours=dict(b=dict(opens='08:00'), c={}))
    assert codes(check_plan(document, today=TODAY, facts=facts), 'hours') == [
        ('hours_unverified', UNVERIFIED, (i,)) for i in ('a', 'b', 'c')]
    # A meal is not a sight: no hours finding at all; the hard-coded 09:00-18:00 default is never used.
    meal = doc([[('m', '午饭', '07:00', '08:00', 'meal')]])
    assert codes(check_plan(meal, today=TODAY), 'hours') == []


# 4 ---------------------------------------------------------------------------------------------------------------
BOOKING = dict(requirement='required', window_days=7, release_time='20:00')


def booking(today, start_date=MONDAY, **values):
    document = doc([[('a', '故宫', '09:00', '12:00')]], start_date)
    return codes(check_plan(document, today=today, facts=cards(booking=dict(a=dict(BOOKING, **values)))), 'booking')


def test_booking_lead_time():
    assert booking(date(2027, 3, 1)) == [('booking_opens_later', WARN, ('a',))]
    assert booking(date(2027, 3, 8)) == [('booking_opens_today', WARN, ('a',))]
    assert booking(date(2027, 3, 14)) == [('booking_needed', WARN, ('a',))]
    assert booking(date(2027, 3, 1), start_date=None) == [('booking_required', WARN, ('a',))]
    assert booking(date(2027, 3, 14), min_lead_days=2) == [('booking_too_late', CONFLICT, ('a',))]
    assert booking(date(2027, 3, 13), min_lead_days=2) == [('booking_needed', WARN, ('a',))]
    assert booking(date(2027, 3, 1), requirement='not_required') == []
    assert booking(date(2027, 3, 1), requirement='booking_or_on_site') == [('booking_advised', WARN, ('a',))]
    assert booking(date(2027, 3, 1), window_days=None) == [('booking_unverified', UNVERIFIED, ('a',))]
    assert booking(date(2027, 3, 20)) == []  # the visit is in the past
    document = doc([[('a', '故宫', '09:00', '12:00')]])
    assert codes(check_plan(document, today=TODAY), 'booking') == []  # no booking card: nothing to require


def test_booking_opens_on_the_right_day_and_time():
    document = doc([[('a', '故宫', '09:00', '12:00')]])
    result = check_plan(document, today=TODAY, facts=cards(booking=dict(a=BOOKING), closed=dict(a=dict(closed_weekdays=()))))
    (finding,) = [f for f in result.findings if f.check == 'booking']
    assert finding.value('opens_on') == '2027-03-08'
    line = [x for x in traveler_lines(result, document, 'zh') if '预约' in x][0]
    assert '2027-03-08 20:00 开放预约' in line


# 5 ---------------------------------------------------------------------------------------------------------------
def test_closed_weekday():
    plan = [[('a', '故宫', '09:00', '12:00')], [('b', '天坛', '09:00', '12:00')]]
    facts = cards(closed=dict(a=dict(closed_weekdays=(1,)), b=dict(closed_weekdays=(1,))))
    assert codes(check_plan(doc(plan), today=TODAY, facts=facts), 'closed') == [('closed_on_date', CONFLICT, ('a',))]
    undated = check_plan(doc(plan, None), today=TODAY, facts=facts)
    assert codes(undated, 'closed') == [('closed_weekdays', WARN, ('a',)), ('closed_weekdays', WARN, ('b',))]
    open_daily = cards(closed=dict(a=dict(closed_weekdays=()), b=dict(closed_weekdays=())))
    assert codes(check_plan(doc(plan), today=TODAY, facts=open_daily), 'closed') == []
    assert codes(check_plan(doc(plan), today=TODAY), 'closed') == [
        ('closed_unverified', UNVERIFIED, ('a',)), ('closed_unverified', UNVERIFIED, ('b',))]
    broken = cards(closed=dict(a=dict(closed_weekdays=(0,)), b=dict(closed_weekdays='Monday')))
    assert [c for c, _, _ in codes(check_plan(doc(plan), today=TODAY, facts=broken), 'closed')] == ['closed_unverified'] * 2


# 6 ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('leaves,last,expected', [
    ('22:30', '23:00', None),
    ('23:10', '23:00', ('after_last_service', CONFLICT)),
    ('23:30', '00:30', None),  # a last service after midnight
    ('22:30', None, ('last_service_unverified', UNVERIFIED)),
    ('21:00', None, None),  # before the late line: not flagged
])
def test_last_service(leaves, last, expected):
    document = doc([[('a', '后海', '20:00', leaves, 'free_time'), ('b', '酒店', '23:59', None, 'hotel')]])
    estimate(document, 'a', 'b', 'transit', 60)
    facts = cards(last_service={} if last is None else {'a>b': dict(last_service=last)})
    result = codes(check_plan(document, today=TODAY, facts=facts), 'last_service')
    assert result == ([] if expected is None else [(*expected, ('a', 'b'))])


def test_last_service_only_for_public_transport():
    document = doc([[('a', '后海', '20:00', '23:30', 'free_time'), ('b', '酒店', '23:59', None, 'hotel')]])
    estimate(document, 'a', 'b', 'taxi', 600)
    assert codes(check_plan(document, today=TODAY), 'last_service') == []


# all ---------------------------------------------------------------------------------------------------------------
THREE_DAYS = [
    [('wall', '慕田峪长城', '09:00', '13:00'), ('duck', '烤鸭', '18:00', '19:30', 'meal')],
    [('palace', '故宫', '09:00', '12:00'), ('hutong', '胡同', '14:00', '16:00')],
    [('temple', '天坛', '09:00', '11:00'), ('lunch', '午饭', '12:00', '13:00', 'meal')],
]
ALL_FACTS = cards(closed=dict(wall=dict(closed_weekdays=()), palace=dict(closed_weekdays=(1, 2)),
                              hutong=dict(closed_weekdays=()), temple=dict(closed_weekdays=())),
                  hours=dict(wall=dict(opens='07:30', closes='18:00'), palace=HOURS,
                             hutong=dict(opens='00:00', closes='23:59'), temple=dict(opens='06:00', closes='22:00')))


def test_scope_and_determinism_and_the_document_is_untouched():
    document = doc(THREE_DAYS)
    for a, b in (('wall', 'duck'), ('palace', 'hutong'), ('temple', 'lunch')):
        estimate(document, a, b, 'taxi', 1800)
    before = deepcopy(document)
    full = check_plan(document, today=TODAY, facts=ALL_FACTS)
    assert codes(full) == [('closed_on_date', CONFLICT, ('palace',))]  # day 2 is a Tuesday
    assert check_plan(document, today=TODAY, facts=ALL_FACTS) == full
    assert document == before
    assert codes(check_plan(document, today=TODAY, facts=ALL_FACTS, days={1, 3})) == []
    assert codes(check_plan(document, today=TODAY, facts=ALL_FACTS, items={'palace'})) == codes(full)
    assert full.fact_keys == tuple(sorted(f'test.{t}.{i}' for t in ('closed', 'hours')
                                          for i in ('wall', 'palace', 'hutong', 'temple')))
    assert full.checked == pc.CHECKS


def test_structured3_has_no_kinds_or_legs():
    document = dict(content_version='structured.3', title='三日', calendar=dict(state='undated'),
                    days=[dict(day_index=1)], items=[], sources=[],
                    date_checks=[dict(kind=k, state='not_checked', day_indices=[1], item_ids=[], reason='date_not_set',
                                      evidence_refs=[]) for k in ('weather', 'day_opening')])
    for n, (start, end) in enumerate((('09:00', '11:00'), ('10:00', '12:00'))):
        item = _item(f'i{n}', 1, f'点{n}', start, end, 'sight')
        for key in ('kind', 'place', 'note', 'tip', 'reason_refs'):
            item.pop(key)
        document['items'].append(item)
    structured_v3.validate_document(document)
    result = check_plan(document, today=TODAY)
    assert codes(result) == [('overlap', CONFLICT, ('i0', 'i1'))]
    assert traveler_lines(result, document, 'en') == ('Day 1: 点0 and 点1 overlap in time.',)


def test_rules_are_one_table():
    """Total control 12-09 (reminders 426)."""
    assert pc.RULES == pc.Rules(transfer_buffer_minutes=10, late_departure='22:00', next_day_before='04:00',
                                route_lookups_per_call=6, weather_lookups_per_call=2, lookup_seconds_per_call=6)
    assert pc.CHECKS == ('overlap', 'transfer', 'hours', 'booking', 'closed', 'last_service')


def test_today_must_be_a_date():
    with pytest.raises(TypeError):
        check_plan(doc(THREE_DAYS), today='2027-03-01')


# words ---------------------------------------------------------------------------------------------------------------
def every_code():
    """One document and facts that produce every code at least once."""
    document = doc([
        [('a', '天坛', '09:00', '11:00'), ('b', '故宫', '10:00', '12:00'), ('c', '颐和园', '12:05', '13:00')],
        [('d', '国博', '08:00', '09:00'), ('e', '鸟巢', '16:30', '17:00'), ('f', '景山', '17:30', '18:30'),
         ('g', '后海', '19:00', '22:30', 'free_time'), ('h', '酒店', '23:50', None, 'hotel')],
        [('i', '798', '10:00', '11:00'), ('j', '雍和宫', '13:00', '14:00'), ('k', '北海', '14:30', '15:00'),
         ('l', '簋街', '19:00', '23:10', 'meal'), ('m', '酒店', '23:50', None, 'hotel')],
    ], start_date='2027-03-16')  # Tuesday, Wednesday, Thursday
    estimate(document, 'b', 'c', 'taxi', 900)
    estimate(document, 'g', 'h', 'transit', 600)
    estimate(document, 'l', 'm', 'transit', 600)
    facts = cards(
        hours=dict(d=dict(opens='09:00', closes='17:00'), e=dict(opens='09:00', closes='18:00', last_entry='16:00'),
                   f=dict(opens='09:00', closes='18:00')),
        booking=dict(a=dict(requirement='required', window_days=7, release_time='20:00'),
                     b=dict(requirement='required', window_days=30),
                     i=dict(requirement='required', window_days=None), j=dict(requirement='booking_or_on_site'),
                     k=dict(requirement='required', window_days=7, min_lead_days=30)),
        closed=dict(a=dict(closed_weekdays=(2,)), b=dict(closed_weekdays=())),
        last_service={'l>m': dict(last_service='23:00')})
    undated = doc([[('u', '故宫', '09:00', '10:00')]], None)
    undated_facts = cards(booking=dict(u=dict(requirement='required', window_days=7)),
                          closed=dict(u=dict(closed_weekdays=(1,))), hours=dict(u=HOURS))
    holiday = doc([[('v', '故宫', '09:00', '10:00')]], '2027-10-04')  # a Monday in the National Day break
    holiday_facts = cards(booking=dict(v=dict(requirement='required', window_days=217, release_time='20:00')),
                          closed=dict(v=dict(closed_weekdays=(1,))), hours=dict(v=HOURS))
    return (document, check_plan(document, today=TODAY, facts=facts)), \
        (undated, check_plan(undated, today=TODAY, facts=undated_facts)), \
        (holiday, check_plan(holiday, today=TODAY, facts=holiday_facts))


def test_every_code_has_words_in_both_languages_and_for_the_model():
    assert set(TRAVELER) | set(UNVERIFIED_TRAVELER) == set(MODEL) and not set(TRAVELER) & set(UNVERIFIED_TRAVELER)
    seen = set()
    for document, result in every_code():
        seen |= {f.code for f in result.findings}
        for locale in ('zh', 'en'):
            lines = traveler_lines(result, document, locale)
            kinds = {f.code for f in result.findings if f.level == UNVERIFIED}
            assert len(lines) == len(result.findings) - len(result.unverified) + len(kinds)
            assert all('{' not in line and '}' not in line for line in lines), lines
        handles = {item['id']: f"d{item['schedule']['start']['day_index']}.{n}"
                   for n, item in enumerate(document['items'], 1)}
        lines = model_lines(result, handles.get)
        assert len(lines) == len(result.findings)
        for line in lines:
            assert '{' not in line
    assert seen == set(MODEL), set(MODEL) - seen


def test_unverified_says_so_once_per_kind_after_conflicts_and_warnings():
    (document, result), *_ = every_code()
    zh = traveler_lines(result, document, 'zh')
    shown = len(result.findings) - len(result.unverified)
    assert not any('核实' in line for line in zh[:shown])
    assert all('核实' in line for line in zh[shown:])
    assert zh[shown:] == (
        '这些路段的路程时间还没核实，请留足余量：第2天 国博→鸟巢、第2天 鸟巢→景山、第2天 景山→后海、'
        '第3天 798→雍和宫、第3天 雍和宫→北海、第3天 北海→簋街。',
        '这些地方的开放时间未核实，以官方为准：天坛、故宫、颐和园、798、雍和宫、北海。',
        '这些地方需要预约，提前几天放票未核实，以官方为准：798。',
        '这些地方的闭馆日未核实，以官方为准：颐和园、国博、鸟巢、景山、798、雍和宫、北海。',
        '这些晚间公共交通的末班时间未核实，以官方为准：第2天 后海→酒店。')
    assert zh[0] == '第1天「天坛」和「故宫」时间重叠。'


def test_model_lines_carry_no_internal_ids():
    (document, result), *_ = every_code()
    handles = {'a': 'd1.1', 'b': 'd1.2'}
    lines = model_lines(result, handles.get)
    assert lines and all(line.split(' ')[0] in ('d1.1', 'd1.2') for line in lines)
    ids = {item['id'] for item in document['items']}
    for line in lines:
        assert line.split(' (')[0].split(' ')[-1] in MODEL and not any(f' {i} ' in f' {line} ' for i in ids - {'a', 'b'})


# review of 275052aa8 ------------------------------------------------------------------------------------------------
def test_a_booking_card_without_values_is_unverified_not_silent():
    """values_on past the hard deadline gives {}: the card is there, its requirement is not known."""
    for values in ({}, dict(requirement=None), dict(requirement='sometimes')):
        document = doc([[('a', '故宫', '09:00', '12:00')]])
        result = check_plan(document, today=TODAY, facts=cards(booking=dict(a=values)))
        assert codes(result, 'booking') == [('booking_unverified', UNVERIFIED, ('a',))]
        assert result.fact_keys == ('test.booking.a',)


def test_a_past_day_is_not_booked_whatever_the_lead():
    """A trip edited while under way: day 1 is yesterday."""
    document = doc([[('a', '故宫', '09:00', '12:00')], [('b', '天坛', '09:00', '12:00')]])
    facts = cards(booking=dict(a=dict(BOOKING, min_lead_days=1), b=dict(BOOKING, min_lead_days=1)))
    assert codes(check_plan(document, today=date(2027, 3, 16), facts=facts), 'booking') == [
        ('booking_too_late', CONFLICT, ('b',))]


def test_booking_opens_today_is_not_open_yet():
    assert booking(date(2027, 3, 8)) == [('booking_opens_today', WARN, ('a',))]
    assert booking(date(2027, 3, 8), release_time=None) == [('booking_needed', WARN, ('a',))]
    assert booking(date(2027, 3, 9)) == [('booking_needed', WARN, ('a',))]


def test_a_rechecked_item_is_compared_with_the_untouched_ones():
    document = doc([[('a', '天坛', '09:00', '11:00'), ('b', '故宫', '10:30', '12:00'), ('c', '景山', '13:00', '14:00')]])
    assert codes(check_plan(document, today=TODAY, items={'b'}), 'overlap') == [('overlap', CONFLICT, ('a', 'b'))]
    assert codes(check_plan(document, today=TODAY, items={'c'}), 'overlap') == []
    assert codes(check_plan(document, today=TODAY, days={1}), 'overlap') == [('overlap', CONFLICT, ('a', 'b'))]


def test_an_item_over_two_days_covers_both():
    """trip_ops _span_on: a night train from 20:00 on day 1 to 07:00 on day 2."""
    document = doc([[('t', '夜车', '20:00', None, 'transport'), ('n', '夜景', '21:00', '22:00')],
                    [('m', '早饭', '06:30', '07:30', 'meal'), ('s', '外滩', '08:00', '09:00')]])
    train = document['items'][0]
    train['schedule']['end'] = _event(2, '07:00')
    structured_v4.validate_document(document)
    assert codes(check_plan(document, today=TODAY), 'overlap') == [
        ('overlap', CONFLICT, ('t', 'n')), ('overlap', CONFLICT, ('t', 'm'))]


@pytest.mark.parametrize('start,end,expected', [
    ('19:00', '21:00', None),
    ('23:30', '23:59', None),
    ('01:00', '01:30', None),  # the small hours of the evening before
    ('17:00', '19:00', 'before_opening'),
    ('01:30', '01:50', 'after_last_entry'),
    ('03:00', '04:00', 'before_opening'),
])
def test_opening_past_midnight(start, end, expected):
    document = doc([[('a', '夜市', start, end)]])
    facts = cards(hours=dict(a=dict(opens='18:00', closes='02:00', last_entry='01:00')),
                  closed=dict(a=dict(closed_weekdays=())))
    assert codes(check_plan(document, today=TODAY, facts=facts), 'hours') == (
        [] if expected is None else [(expected, CONFLICT, ('a',))])


@pytest.mark.parametrize('start,end', [('16:00', '16:50'), ('15:00', '17:00'), ('08:30', '09:00')])
def test_hours_boundaries_pass(start, end):
    document = doc([[('a', '故宫', start, end)]])
    assert codes(check_plan(document, today=TODAY, facts=cards(hours=dict(a=HOURS))), 'hours') == []


def test_leaving_the_buffer_before_the_last_service_passes():
    """A-3 #2847: 20 minutes before the last service (stop point 6, coordinator 961; was: leaving at it passes)."""
    facts = cards(last_service={'a>b': dict(last_service='23:00')})
    for leaves, expected in (('22:40', []), ('22:41', [('after_last_service', CONFLICT, ('a', 'b'))])):
        document = doc([[('a', '后海', '20:00', leaves, 'free_time'), ('b', '酒店', '23:59', None, 'hotel')]])
        estimate(document, 'a', 'b', 'transit', 60)
        assert codes(check_plan(document, today=TODAY, facts=facts), 'last_service') == expected


def test_a_closed_weekday_on_a_holiday_is_unverified():
    """2027-10-04 is a Monday in the National Day break: the holiday exception may apply (rich_notices rule)."""
    facts = cards(closed=dict(a=dict(closed_weekdays=(1,))))
    holiday = doc([[('a', '故宫', '09:00', '12:00')]], '2027-10-04')
    result = check_plan(holiday, today=TODAY, facts=facts)
    assert codes(result, 'closed') == [('closed_holiday_unverified', UNVERIFIED, ('a',))]
    assert traveler_lines(result, holiday, 'zh')[-1] == '这些地方逢节假日是否照常闭馆未核实，以官方为准：第1天 故宫。'
    workday = doc([[('a', '故宫', '09:00', '12:00')]], '2027-10-11')
    assert codes(check_plan(workday, today=TODAY, facts=facts), 'closed') == [('closed_on_date', CONFLICT, ('a',))]


def test_a_night_train_as_the_next_item_is_still_checked():
    """Review of b2f9c42: the next item ends tomorrow; its start today is what the transfer needs."""
    def plan():
        document = doc([[('a', '鸟巢', '16:00', '17:00'), ('t', '夜车', '20:00', None, 'transport')], [('m', '早饭', '08:00', '09:00', 'meal')]])
        document['items'][1]['schedule']['end'] = _event(2, '07:00')
        structured_v4.validate_document(document)
        return document
    assert codes(check_plan(plan(), today=TODAY), 'transfer') == [('transfer_unverified', UNVERIFIED, ('a', 't'))]
    tight = estimate(plan(), 'a', 't', 'transit', 180 * 60)
    assert codes(check_plan(tight, today=TODAY), 'transfer') == [('transfer_too_tight', CONFLICT, ('a', 't'))]
    fits = estimate(plan(), 'a', 't', 'transit', 170 * 60)
    assert codes(check_plan(fits, today=TODAY), 'transfer') == []


def test_two_items_over_the_same_days_overlap_once():
    document = doc([[('t', '夜车', '20:00', None, 'transport'), ('h', '卧铺', '21:00', None, 'hotel')], []])
    document['items'][0]['schedule']['end'] = _event(2, '07:00')
    document['items'][1]['schedule']['end'] = _event(2, '06:00')
    structured_v4.validate_document(document)
    assert codes(check_plan(document, today=TODAY), 'overlap') == [('overlap', CONFLICT, ('t', 'h'))]


# A-3 #2847: the buffer before the last service, and an item that runs past midnight --------------------------------
def _late(leaves, *, ends_next_day=False):
    """Day 1: `a` from 20:00 to `leaves` (on day 2 when `ends_next_day`), then the hotel; a transit leg between."""
    document = doc([[('a', '后海', '20:00', leaves, 'free_time'), ('b', '酒店', '23:59', None, 'hotel')], []])
    if ends_next_day:
        next(i for i in document['items'] if i['id'] == 'a')['schedule']['end']['day_index'] = 2
    return estimate(document, 'a', 'b', 'transit', 60)


def test_the_buffer_before_the_last_service_is_twenty_minutes_and_shared():
    assert RULES.last_service_buffer_minutes == 20
    facts = cards(last_service={'a>b': dict(last_service='23:00')})
    assert codes(check_plan(_late('22:40'), today=TODAY, facts=facts), 'last_service') == []
    found = check_plan(_late('22:41'), today=TODAY, facts=facts).findings
    assert [(f.code, f.level, f.item_ids) for f in found if f.check == 'last_service'] == [
        ('after_last_service', CONFLICT, ('a', 'b'))]
    finding = next(f for f in found if f.check == 'last_service')
    assert dict(finding.values) == {'leaves': '22:41', 'last_service': '23:00', 'buffer_minutes': 20}


@pytest.mark.parametrize('leaves,last,expected', [
    ('00:30', None, ('last_service_unverified', UNVERIFIED)),  # past midnight with no data: flagged
    ('00:30', '23:00', ('after_last_service', CONFLICT)),
    ('00:30', '00:40', ('after_last_service', CONFLICT)),  # inside the buffer of a last service after midnight
    ('00:30', '01:00', None),
    ('10:00', None, None),  # ends the next morning: an overnight item, not a late leg
])
def test_an_item_running_past_midnight_leaves_the_next_day(leaves, last, expected):
    facts = cards(last_service={} if last is None else {'a>b': dict(last_service=last)})
    result = codes(check_plan(_late(leaves, ends_next_day=True), today=TODAY, facts=facts), 'last_service')
    assert result == ([] if expected is None else [(*expected, ('a', 'b'))])
    if expected and expected[0] == 'last_service_unverified':
        finding = check_plan(_late(leaves, ends_next_day=True), today=TODAY, facts=facts).findings
        assert next(f for f in finding if f.check == 'last_service').value('leaves') == '00:30'


def test_leaving_counts_only_known_times_and_one_night():
    from cj_feasibility.plan_check import leaving
    document = _late('23:00')
    item = next(i for i in document['items'] if i['id'] == 'a')
    assert leaving(item) == 23 * 3600
    item['schedule']['end']['day_index'] = 2
    assert leaving(item) is None  # 23:00 the next day is not the small hours
    item['schedule']['end']['time'] = dict(state='known', value='03:59')
    assert leaving(item) == 24 * 3600 + 3 * 3600 + 59 * 60
    item['schedule']['end']['time'] = dict(state='unknown')
    assert leaving(item) is None
    item['schedule']['end'].update(day_index=1, time=dict(state='known', value='23:00'))
    item['schedule']['start']['time'] = dict(state='unknown')
    assert leaving(item) is None
