"""F5-b (#2737): the feasibility check of a Lio proposal (scope and notes); the PG path is in journey_ops_pg.py."""
import json
from datetime import date
from pathlib import Path

from cj_feasibility.plan_check import FactValues
from cj_trip.journey_ops import check_scope, plan_feasibility

ROOT = Path(__file__).resolve().parents[3]
DOC = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_bytes())['cases']['matched']['content']
TODAY = date(2027, 3, 1)
where = lambda day: dict(day=day, time='09:00', name='x')


def test_scope_is_the_touched_items_and_the_days_they_left_or_joined():
    assert check_scope([]) == (set(), set())
    assert check_scope([dict(kind='rename_trip', before='a', after='b'), dict(kind='wish_add', item='w-1'),
                        dict(kind='set_fact', item='pace')]) == (set(), set())
    moved = dict(kind='move_item', item='i-1', before=where(1), after=where(3))
    removed = dict(kind='remove_item', item='i-2', before=where(2), after=None)
    to_day = dict(kind='wish_to_day', item='w-1', before=dict(wish='w-1', day=None), after=dict(wish='w-1', day=4))
    assert check_scope([moved, removed, to_day]) == ({1, 2, 3, 4}, {'i-1'})
    for kind in ('add_day', 'remove_day', 'set_dates'):
        assert check_scope([moved, dict(kind=kind, day=2, before=None, after=None)]) == (None, None)


def closed_all_week(topic, subject):
    return FactValues('test.closed', dict(closed_weekdays=(1, 2, 3, 4, 5, 6, 7))) if topic == 'closed' else None


def test_a_proposal_is_checked_on_what_it_changed_and_the_notes_carry_no_ids():
    item = DOC['items'][0]
    day = item['schedule']['start']['day_index']
    moved = [dict(kind='set_time', item=item['id'], before=where(day), after=where(day))]
    checked = plan_feasibility(DOC, moved, today=TODAY, facts=closed_all_week)
    assert checked['state'] == 'checked' and checked['fact_keys'] in ((), ('test.closed',))
    assert {f.day_index for f in checked['findings']} == {day}
    assert checked == plan_feasibility(DOC, moved, today=TODAY, facts=closed_all_week)   # same input, same result
    whole = plan_feasibility(DOC, [], today=TODAY, facts=closed_all_week, whole=True)
    assert len(whole['findings']) >= len(checked['findings'])
    assert plan_feasibility(DOC, [dict(kind='rename_trip', before='a', after='b')], today=TODAY) is None
    for notes in (checked['notes']['zh'], checked['notes']['en']):
        text = '\n'.join(notes)
        assert all(i['id'] not in text for i in DOC['items'])
    unknown = plan_feasibility(DOC, moved, today=TODAY)          # no fact cards: told unverified, never a pass
    assert unknown['state'] == 'checked' and all(f.level != 'conflict' or f.check in ('overlap', 'transfer')
                                                 for f in unknown['findings'])


def test_a_failing_check_keeps_the_proposal_and_says_unchecked():
    broken = plan_feasibility(DOC, [], today='2027-03-01', whole=True)   # check_plan refuses a non-date today
    assert broken == dict(state='unchecked', error='TypeError')
