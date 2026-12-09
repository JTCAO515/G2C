"""TRIP-ops.1 draft engine (#2644 P4-b): pure op application on structured.3 / structured.4."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from cj_trip import structured_v3, structured_v4
from cj_trip.domain import packed
from cj_trip.trip_ops import OpRejected, apply_ops, unchanged_outside, validate_ops

ROOT = Path(__file__).resolve().parents[3]
ZONE = dict(state='known', value='Asia/Shanghai')


def _event(day, clock):
    return dict(day_index=day, time=dict(state='known', value=clock) if clock else dict(state='unknown'),
                timezone=ZONE, utc_offset=dict(state='unknown'))


def _place(name):
    return dict(state='unconfirmed', amap_id=None, name_zh=name, name_en=name + ' EN', name_en_source=None,
                coordinate=None, coordinate_role=None, address=None, source=None)


def _item(item_id, day, name, start=None, end=None, kind='sight', fixed=False, v4=True):
    item = dict(id=item_id, text=name, verification='pending', evidence=[],
                schedule=dict(start=_event(day, start), end=_event(day, end)),
                fixed=dict(state='known', value=fixed), source_category='unknown', source_refs=[])
    if v4:
        item.update(kind=kind, place=_place(name), note=None, tip=None, reason_refs=[])
    return item


def _leg(day, a, b, estimated=False):
    leg = dict(day_index=day, from_item_id=a, to_item_id=b, state='unconfirmed', mode=None,
               duration_seconds=None, distance_m=None, source=None,
               time_semantics='provider_estimate_at_query_time', future_guaranteed=False)
    return leg


def _checks(days, dated):
    if dated:
        return [dict(kind=k, state='unknown', day_indices=list(range(1, days + 1)), item_ids=[],
                     reason='not yet checked', evidence_refs=[]) for k in ('weather', 'day_opening')]
    return [dict(kind=k, state='not_checked', day_indices=list(range(1, days + 1)), item_ids=[],
                 reason='date_not_set', evidence_refs=[]) for k in ('weather', 'day_opening')]


def doc4(plan, start_date=None):
    """plan: list of days; each day a list of (id, name, start, end[, fixed])."""
    items = [_item(row[0], d, row[1], row[2], row[3], fixed=len(row) > 4 and row[4])
             for d, rows in enumerate(plan, 1) for row in rows]
    days = []
    for d in range(1, len(plan) + 1):
        day = dict(day_index=d, theme=f'主题 {d}', area=f'片区 {d}')
        days.append(day)
    calendar = dict(state='undated')
    if start_date:
        calendar = dict(state='dated', start_date=start_date)
        dates = structured_v3.calendar_dates(__import__('datetime').date.fromisoformat(start_date), len(days))
        for day, value in zip(days, dates):
            day['date'] = value
    document = dict(content_version='structured.4', title='北京三日', calendar=calendar, days=days,
                    items=items, sources=[], date_checks=_checks(len(days), bool(start_date)), legs=[],
                    lodging=dict(area='东城', recommendations=[dict(place=_place('酒店A'), note=None, reason_refs=[]),
                                                                dict(place=_place('酒店B'), note=None, reason_refs=[])]))
    document['legs'] = [_leg(d, a, b) for d, a, b in structured_v4.adjacent_pairs(document)]
    structured_v4.validate_document(document)
    return document


def doc3(plan):
    items = [_item(row[0], d, row[1], row[2], row[3], v4=False) for d, rows in enumerate(plan, 1) for row in rows]
    document = dict(content_version='structured.3', title='三日', calendar=dict(state='undated'),
                    days=[dict(day_index=d) for d in range(1, len(plan) + 1)], items=items, sources=[],
                    date_checks=_checks(len(plan), False))
    structured_v3.validate_document(document)
    return document


BEIJING = [
    [('wall', '慕田峪长城', '09:00', '13:00'), ('duck', '烤鸭', '18:00', '19:30')],
    [('palace', '故宫', '09:00', '12:00'), ('hutong', '胡同', '14:00', '16:00')],
    [('temple', '天坛', '09:00', '11:00'), ('lunch', '午饭', '12:00', '13:00')],
]


def ids_on(document, day):
    return [i['id'] for i in document['items'] if i['schedule']['start']['day_index'] == day]


def test_move_great_wall_to_day_three_is_a_move_not_an_append():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='move_item', item='wall', to_day=3)])
    after = result.document
    assert [i['id'] for i in after['items']].count('wall') == 1
    assert ids_on(after, 1) == ['duck']
    # 09:00-13:00 overlaps 天坛 09:00-11:00 and 午饭: the kept time is cleared, nothing overlaps.
    assert ids_on(after, 3)[0] == 'wall'
    wall = next(i for i in after['items'] if i['id'] == 'wall')
    assert wall['schedule']['start']['time'] == dict(state='unknown')
    assert result.diff[0]['time_cleared'] is True
    assert result.diff[0]['before']['day'] == 1 and result.diff[0]['after']['day'] == 3
    assert unchanged_outside(before, after, result)
    assert before == doc4(BEIJING)  # input untouched


def test_move_keeps_time_when_it_fits_and_order_agrees():
    before = doc4([[('a', 'A', '09:00', '10:00')], [('b', 'B', '08:00', '09:00'), ('c', 'C', '15:00', '16:00')]])
    result = apply_ops(before, [dict(op='move_item', item='a', to_day=2, after_item='b')])
    a = next(i for i in result.document['items'] if i['id'] == 'a')
    assert a['schedule']['start']['time'] == dict(state='known', value='09:00')
    assert result.diff[0]['time_cleared'] is False
    assert ids_on(result.document, 2) == ['b', 'a', 'c']


def test_kept_time_against_order_is_cleared():
    before = doc4([[('a', 'A', '17:00', '18:00')], [('b', 'B', '08:00', '09:00'), ('c', 'C', '15:00', '16:00')]])
    result = apply_ops(before, [dict(op='move_item', item='a', to_day=2, after_item='b')])
    a = next(i for i in result.document['items'] if i['id'] == 'a')
    assert a['schedule']['start']['time'] == dict(state='unknown')


def test_explicit_time_overlap_and_order_are_refused():
    before = doc4(BEIJING)
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='set_time', item='duck', start='12:00', end='14:00')])
    assert error.value.code == 'overlap' and error.value.index == 0
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='set_time', item='duck', start='08:00', end='08:30')])
    assert error.value.code == 'order'
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='add_item', day=2, text='景山', start='11:00', end='12:30', after_item='palace')])
    assert error.value.code == 'overlap'


def test_set_time_can_clear_and_rejects_reversed_span():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='set_time', item='duck', start=None)])
    duck = next(i for i in result.document['items'] if i['id'] == 'duck')
    assert duck['schedule']['end']['time'] == dict(state='unknown')
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='set_time', item='duck', start='19:00', end='18:00')])
    assert error.value.code == 'invalid'


def test_untouched_existing_overlap_does_not_block_other_edits():
    before = doc4([[('a', 'A', '09:00', '12:00'), ('b', 'B', '10:00', '11:00')], [('c', 'C', '09:00', '10:00')]])
    result = apply_ops(before, [dict(op='set_time', item='c', start='10:00', end='11:00')])
    assert unchanged_outside(before, result.document, result)


def test_fixed_and_protected_items_cannot_move_or_go():
    before = doc4([[('a', 'A', '09:00', '10:00', True), ('b', 'B', '11:00', '12:00')]])
    for op in (dict(op='move_item', item='a', to_day=1), dict(op='remove_item', item='a'),
               dict(op='set_time', item='a', start='08:00'), dict(op='replace_item', item='a', text='X')):
        with pytest.raises(OpRejected) as error:
            apply_ops(before, [op])
        assert error.value.code == 'fixed'
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='remove_item', item='b')], protected_ids={'b'})
    assert error.value.code == 'fixed'


def test_remove_last_item_and_unknown_references_are_refused():
    before = doc4([[('a', 'A', None, None)]])
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='remove_item', item='a')])
    assert error.value.code == 'empty_trip'
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='move_item', item='nope', to_day=1)])
    assert error.value.code == 'unknown_item'
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='move_item', item='a', to_day=4)])
    assert error.value.code == 'unknown_day'


def test_whole_list_is_atomic():
    before = doc4(BEIJING)
    snapshot = packed(before)
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='remove_item', item='duck'), dict(op='move_item', item='duck', to_day=2)])
    assert error.value.index == 1
    assert packed(before) == snapshot


def test_add_item_places_and_provenance():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='add_item', day=2, text='景山公园', after_item='palace', kind='sight')])
    new_id = next(iter(result.added))
    assert ids_on(result.document, 2) == ['palace', new_id, 'hutong']
    added = next(i for i in result.document['items'] if i['id'] == new_id)
    assert added['place']['state'] == 'unconfirmed' and added['source_category'] == 'unknown'
    matched = dict(state='matched', amap_id='B000A8UIN8', name_zh='景山公园', name_en='Jingshan Park',
                   name_en_source=None,
                   coordinate=dict(raw='116.396,39.925', longitude='116.396', latitude='39.925', crs='GCJ-02'),
                   coordinate_role='poi_center', address='景山西街44号',
                   source=dict(provider='amap', kind='place', reference='ref-1', sha256='0' * 64))
    op = dict(op='add_item', day=2, text='景山公园', place=matched)
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [op])
    assert error.value.code == 'place'
    seen = []
    result = apply_ops(before, [op], verify_place=lambda place: seen.append(place) or True)
    assert seen and next(iter(result.added))


def test_new_ids_are_deterministic_and_unique():
    before = doc4(BEIJING)
    ops = [dict(op='add_item', day=1, text='X'), dict(op='add_item', day=1, text='Y')]
    first, second = apply_ops(before, ops), apply_ops(before, ops)
    assert first.document == second.document and len(first.added) == 2


def test_replace_keeps_slot_with_a_new_identity():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='replace_item', item='lunch', text='素食午饭', kind='meal')])
    (new_id,) = result.added
    assert result.removed == {'lunch'} and ids_on(result.document, 3) == ['temple', new_id]
    new = next(i for i in result.document['items'] if i['id'] == new_id)
    old = next(i for i in before['items'] if i['id'] == 'lunch')
    assert new['schedule'] == old['schedule'] and new['kind'] == 'meal'


def test_reorder_day_clears_times_that_contradict_the_new_order():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='reorder_day', day=2, items=['hutong', 'palace'])])
    assert ids_on(result.document, 2) == ['hutong', 'palace']
    cleared = [i for i in result.document['items'] if i['id'] in ('hutong', 'palace')
               and i['schedule']['start']['time'] == dict(state='unknown')]
    assert cleared
    with pytest.raises(OpRejected):
        apply_ops(before, [dict(op='reorder_day', day=2, items=['hutong'])])


def test_legs_follow_new_adjacency_and_keep_unchanged_estimates():
    before = doc4(BEIJING)
    estimate = dict(state='estimated', mode='taxi', duration_seconds=900, distance_m=5000,
                    source=dict(provider='amap', kind='route', reference='r', sha256='1' * 64))
    for leg in before['legs']:
        if (leg['from_item_id'], leg['to_item_id']) == ('temple', 'lunch'):
            leg.update(estimate)
    before['items'] = [i for i in before['items']]
    result = apply_ops(before, [dict(op='move_item', item='duck', to_day=2, after_item='hutong'),
                                dict(op='add_day', after_day=0)])
    pairs = {(l['from_item_id'], l['to_item_id']): l for l in result.document['legs']}
    assert pairs[('temple', 'lunch')]['state'] == 'estimated' and pairs[('temple', 'lunch')]['day_index'] == 4
    assert pairs[('hutong', 'duck')]['state'] == 'unconfirmed'
    assert [(l['day_index'], l['from_item_id'], l['to_item_id']) for l in result.document['legs']] == \
        structured_v4.adjacent_pairs(result.document)


def test_add_and_remove_day_shift_items_and_dates():
    before = doc4(BEIJING, start_date='2027-03-12')
    result = apply_ops(before, [dict(op='add_day', after_day=1, theme='休息', area='酒店附近')])
    after = result.document
    assert [d['date'] for d in after['days']] == ['2027-03-12', '2027-03-13', '2027-03-14', '2027-03-15']
    assert ids_on(after, 2) == [] and ids_on(after, 3) == ['palace', 'hutong']
    assert unchanged_outside(before, after, result)
    assert all(c['state'] == 'unknown' and c['day_indices'] == [1, 2, 3, 4] for c in after['date_checks'])
    back = apply_ops(after, [dict(op='remove_day', day=2)])
    assert back.document['days'] == before['days'] and back.document['items'] == before['items']
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='remove_day', day=2)])
    assert error.value.code == 'not_empty'


def test_set_dates_turns_undated_into_dated():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='set_dates', start_date='2027-02-28')])
    after = result.document
    assert after['calendar'] == dict(state='dated', start_date='2027-02-28')
    assert [d['date'] for d in after['days']] == ['2027-02-28', '2027-03-01', '2027-03-02']
    assert all(c['state'] == 'unknown' for c in after['date_checks'])
    assert after['items'] == before['items']


def test_rename_keeps_checks_and_content():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='rename_trip', title='北京慢游')])
    assert result.document['date_checks'] == before['date_checks']
    assert {k: v for k, v in result.document.items() if k != 'title'} == \
        {k: v for k, v in before.items() if k != 'title'}


def test_structured3_supports_moves_but_not_rich_fields():
    before = doc3([[('a', 'A', '09:00', '10:00')], [('b', 'B', '09:00', '10:00')]])
    result = apply_ops(before, [dict(op='move_item', item='a', to_day=2, after_item='b')])
    assert ids_on(result.document, 2) == ['b', 'a']
    with pytest.raises(OpRejected) as error:
        apply_ops(before, [dict(op='add_item', day=1, text='X', kind='meal')])
    assert error.value.code == 'unsupported'


def test_frozen_example_documents_accept_ops():
    examples = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_text())
    docs = []

    def walk(value):
        if isinstance(value, dict):
            if value.get('content_version') == 'structured.4' and 'legs' in value:
                docs.append(value)
            else:
                for child in value.values():
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(examples['cases'])
    assert docs
    document = deepcopy(docs[0])
    last = document['items'][-1]
    result = apply_ops(document, [dict(op='move_item', item=last['id'], to_day=1)])
    structured_v4.validate_document(result.document)


@pytest.mark.parametrize('ops', [
    [], [dict(op='fly')], [dict(op='remove_item', item='a', extra=1)], [dict(op='move_item', item='a', to_day=0)],
    [dict(op='set_time', item='a', start='9:00')], [dict(op='set_time', item='a', start=None, end='10:00')],
    [dict(op='add_item', day=1, text=' ')], [dict(op='reorder_day', day=1, items=['a', 'a'])],
    [dict(op='set_dates', start_date='2027-02-30')], [dict(op='remove_item', item='a')] * 51,
])
def test_op_shape_is_strict(ops):
    with pytest.raises(OpRejected):
        validate_ops(ops)


def test_too_many_new_items_refused():
    before = doc4([[('a', 'A', None, None)]] + [[] for _ in range(1)])
    ops = [dict(op='add_item', day=2, text=f'P{n}') for n in range(31)]
    with pytest.raises(OpRejected) as error:
        apply_ops(before, ops)
    assert error.value.code == 'too_large'
