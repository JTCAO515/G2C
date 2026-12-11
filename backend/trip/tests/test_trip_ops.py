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


def _leg(day, a, b):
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
    times = {i['id']: i['schedule']['start']['time'] for i in result.document['items']}
    # 胡同 14:00 now comes before 故宫 09:00: its kept time is cleared, 故宫 keeps 09:00.
    assert times['hutong'] == dict(state='unknown') and times['palace'] == dict(state='known', value='09:00')
    assert [d['time_cleared'] for d in result.diff] == [True, False]
    with pytest.raises(OpRejected):
        apply_ops(before, [dict(op='reorder_day', day=2, items=['hutong'])])


def test_legs_follow_new_adjacency_and_keep_unchanged_estimates():
    before = doc4(BEIJING)
    estimate = dict(state='estimated', mode='taxi', duration_seconds=900, distance_m=5000,
                    source=dict(provider='amap', kind='route', reference='r', sha256='1' * 64))
    for leg in before['legs']:
        if (leg['from_item_id'], leg['to_item_id']) == ('temple', 'lunch'):
            leg.update(estimate)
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


def _item_of(document, item_id):
    return next(i for i in document['items'] if i['id'] == item_id)


def _rejected(before, ops, code, **kwargs):
    with pytest.raises(OpRejected) as error:
        apply_ops(before, ops, **kwargs)
    assert error.value.code == code, error.value
    return error.value


def test_item_without_end_is_a_point_that_cannot_sit_inside_another_span():
    before = doc4(BEIJING)
    # 烤鸭 12:00 (no end) would start inside 长城 09:00-13:00.
    _rejected(before, [dict(op='set_time', item='duck', start='12:00')], 'overlap')
    _rejected(before, [dict(op='add_item', day=2, text='景山', after_item='palace', start='10:00')], 'overlap')
    # A kept point time inside another span is cleared, not kept.
    pointy = doc4([[('a', 'A', '10:00', None)], [('b', 'B', '09:00', '12:00')]])
    result = apply_ops(pointy, [dict(op='move_item', item='a', to_day=2, after_item='b')])
    assert _item_of(result.document, 'a')['schedule']['start']['time'] == dict(state='unknown')
    # A point after the span is fine.
    result = apply_ops(before, [dict(op='set_time', item='duck', start='13:00')])
    assert _item_of(result.document, 'duck')['schedule']['start']['time']['value'] == '13:00'


def test_day_shifts_and_redating_never_move_fixed_items():
    plan = [[('flight', '抵达航班', '08:00', '10:00', True), ('x', 'X', '12:00', '13:00')], [], [('y', 'Y', None, None)]]
    dated = doc4(plan, start_date='2027-03-12')
    _rejected(dated, [dict(op='add_day', after_day=0)], 'fixed')
    _rejected(dated, [dict(op='add_day', after_day=0)], 'fixed', protected_ids={'x'})
    _rejected(dated, [dict(op='set_dates', start_date='2027-03-13')], 'fixed')
    moved = doc4([[('x', 'X', None, None)], [], [('flight', '离开航班', '18:00', '20:00', True)]], start_date='2027-03-12')
    _rejected(moved, [dict(op='remove_day', day=2)], 'fixed')
    _rejected(doc4([[('x', 'X', None, None)], [], [('y', 'Y', None, None)]]), [dict(op='remove_day', day=2)],
              'fixed', protected_ids={'y'})
    # Shifts after the fixed item, the same dates, and undated -> dated are fine.
    assert apply_ops(dated, [dict(op='add_day', after_day=1)]).document['days'][0]['date'] == '2027-03-12'
    assert apply_ops(dated, [dict(op='set_dates', start_date='2027-03-12')])
    undated = apply_ops(doc4(plan), [dict(op='set_dates', start_date='2027-03-12')]).document
    assert _item_of(undated, 'flight')['schedule'] == _item_of(doc4(plan), 'flight')['schedule']


def _night_train():
    document = doc4([[('train', '夜车', '22:00', None)], [('z', 'Z', '09:00', '10:00')], [('w', 'W', None, None)]])
    train = _item_of(document, 'train')
    train['schedule']['end'] = dict(train['schedule']['end'], day_index=2, time=dict(state='known', value='07:00'))
    structured_v4.validate_document(document)
    return document


def test_multi_day_items_are_not_split_or_pushed_past_the_end():
    before = _night_train()
    _rejected(before, [dict(op='add_day', after_day=1)], 'not_empty')
    _rejected(before, [dict(op='remove_day', day=2)], 'not_empty')
    _rejected(before, [dict(op='move_item', item='train', to_day=3)], 'unknown_day')
    result = apply_ops(before, [dict(op='add_day', after_day=0)])
    train = _item_of(result.document, 'train')
    assert (train['schedule']['start']['day_index'], train['schedule']['end']['day_index']) == (2, 3)


def test_place_provenance_claims_need_verification():
    before = doc4(BEIJING)
    place = _place('景山公园')
    place['name_en_source'] = dict(provider='wikidata', kind='name', reference='fake', sha256='2' * 64)
    _rejected(before, [dict(op='add_item', day=2, text='景山公园', place=place)], 'place')
    _rejected(before, [dict(op='replace_item', item='lunch', text='景山公园', place=place)], 'place')
    _rejected(before, [dict(op='add_item', day=2, text='景山公园', place=place)], 'place',
              verify_place=lambda p: False)
    result = apply_ops(before, [dict(op='add_item', day=2, text='景山公园', place=place)], verify_place=lambda p: True)
    assert next(iter(result.added))


def test_date_checks_reset_when_items_change_even_by_removal_only():
    before = doc4(BEIJING, start_date='2027-03-15')
    for check in before['date_checks']:
        check.update(state='conflict', day_indices=[1, 2], item_ids=['palace', 'wall'],
                     reason='周一闭馆 / 天气', evidence_refs=['amap:check:1'])
    structured_v4.validate_document(before)
    for ops in ([dict(op='remove_item', item='palace')], [dict(op='move_item', item='wall', to_day=3)],
                [dict(op='set_time', item='duck', start='19:00')]):
        checks = apply_ops(before, ops).document['date_checks']
        assert all(c['state'] == 'unknown' and c['reason'] == 'changed_after_check' and c['item_ids'] == []
                   for c in checks), ops
    undated = doc4(BEIJING)
    checks = apply_ops(undated, [dict(op='remove_item', item='palace')]).document['date_checks']
    assert all(c['state'] == 'not_checked' and c['reason'] == 'date_not_set' for c in checks)


def test_removing_a_sourced_item_drops_its_unused_source():
    import base64
    from hashlib import sha256
    before = doc4(BEIJING)
    snapshot = packed(dict(display_text='故宫', record=dict(
        source=dict(request_ref='query-1', evidence='synthetic'), query={}, place=dict(name_zh='故宫'))))
    before['sources'] = [dict(id='source-1', kind='place', reference='query-1', text='故宫',
                              snapshot_utf8_base64=base64.b64encode(snapshot).decode(),
                              snapshot_sha256=sha256(snapshot).hexdigest(), evidence_level='synthetic')]
    _item_of(before, 'palace').update(source_category='queried', source_refs=['source-1'])
    structured_v4.validate_document(before)
    kept = apply_ops(before, [dict(op='move_item', item='wall', to_day=2)]).document
    assert kept['sources'] == before['sources']
    for ops in ([dict(op='remove_item', item='palace')], [dict(op='replace_item', item='palace', text='景山')]):
        assert apply_ops(before, ops).document['sources'] == []


def test_result_shares_no_object_with_input_or_ops():
    before = doc4(BEIJING)
    for leg in before['legs']:
        if (leg['from_item_id'], leg['to_item_id']) == ('temple', 'lunch'):
            leg.update(state='estimated', mode='taxi', duration_seconds=900, distance_m=5000,
                       source=dict(provider='amap', kind='route', reference='r', sha256='1' * 64))
    snapshot = packed(before)
    place = _place('景山公园')
    op = dict(op='add_item', day=2, text='景山公园', place=place)
    result = apply_ops(before, [op])
    kept = next(l for l in result.document['legs'] if l['from_item_id'] == 'temple')
    kept['source']['reference'] = 'changed'
    _item_of(result.document, next(iter(result.added)))['place']['name_zh'] = 'changed'
    assert packed(before) == snapshot and place['name_zh'] == '景山公园'


def test_errors_inside_an_op_become_refusals():
    error = _rejected(doc4(BEIJING, start_date='2027-03-12'), [dict(op='rename_trip', title='X'),
                                                                 dict(op='set_dates', start_date='9999-12-30')],
                      'invalid')
    assert error.index == 1
    with pytest.raises(TypeError):
        apply_ops(doc4(BEIJING), [dict(op='rename_trip', title='X')], protected_ids='wall')


def test_unchanged_outside_detects_a_lost_untouched_item():
    before = doc4(BEIJING)
    result = apply_ops(before, [dict(op='rename_trip', title='X')])
    tampered = deepcopy(result.document)
    tampered['items'] = [i for i in tampered['items'] if i['id'] != 'temple']
    assert unchanged_outside(before, result.document, result)
    assert not unchanged_outside(before, tampered, result)
    swapped = deepcopy(result.document)
    swapped['items'][0], swapped['items'][1] = swapped['items'][1], swapped['items'][0]
    assert not unchanged_outside(before, swapped, result)


def test_explicit_time_is_not_silently_cleared_by_a_later_op():
    before = doc4([[('a', 'A', '09:00', '10:00'), ('b', 'B', None, None)]])
    _rejected(before, [dict(op='set_time', item='b', start='11:00', end='12:00'),
                       dict(op='reorder_day', day=1, items=['b', 'a'])], 'order')


def test_replaced_item_does_not_keep_an_overlapping_time():
    before = doc4([[('a', 'A', '09:00', '12:00'), ('b', 'B', '10:00', '11:00')]])
    result = apply_ops(before, [dict(op='replace_item', item='b', text='C')])
    (new_id,) = result.added
    assert _item_of(result.document, new_id)['schedule']['start']['time'] == dict(state='unknown')


def test_too_many_new_days_refused():
    _rejected(doc4(BEIJING), [dict(op='add_day', after_day=3)] * 8, 'too_large')
    assert apply_ops(doc4(BEIJING), [dict(op='add_day', after_day=3)] * 7)


def test_structured3_days_and_dates():
    before = doc3([[('a', 'A', '09:00', '10:00')], [('b', 'B', None, None)]])
    after = apply_ops(before, [dict(op='add_day', after_day=2), dict(op='set_dates', start_date='2027-05-01')]).document
    assert [d['date'] for d in after['days']] == ['2027-05-01', '2027-05-02', '2027-05-03']
    structured_v3.validate_document(after)
    _rejected(before, [dict(op='add_day', after_day=1, theme='X')], 'unsupported')


def test_protected_ids_may_be_any_iterable():
    before = doc4([[('x', 'X', None, None)], [('y', 'Y', None, None)]])
    _rejected(before, [dict(op='move_item', item='x', to_day=2)], 'fixed', protected_ids=iter(['x']))
    _rejected(before, [dict(op='add_day', after_day=0)], 'fixed', protected_ids=(i for i in ['x']))


def test_multi_day_items_take_part_in_overlap_checks():
    before = _night_train()   # 夜车 day 1 22:00 -> day 2 07:00
    _rejected(before, [dict(op='add_item', day=1, text='夜宵', start='23:00')], 'overlap')
    _rejected(before, [dict(op='add_item', day=2, text='早饭', start='06:00', end='06:30')], 'overlap')
    _rejected(before, [dict(op='set_time', item='z', start='06:00', end='06:30')], 'overlap')
    result = apply_ops(before, [dict(op='set_time', item='z', start='08:00', end='09:00')])
    assert _item_of(result.document, 'z')['schedule']['start']['time']['value'] == '08:00'
    # A kept time inside the night train's span on its arrival day is cleared when moved there.
    early = _night_train()
    w = _item_of(early, 'w')
    w['schedule']['start']['time'] = dict(state='known', value='06:00')
    w['schedule']['end']['time'] = dict(state='known', value='06:30')
    structured_v4.validate_document(early)
    result = apply_ops(early, [dict(op='move_item', item='w', to_day=2)])
    assert _item_of(result.document, 'w')['schedule']['start']['time'] == dict(state='unknown')
    assert result.diff[0]['time_cleared'] is True


def test_set_dates_on_a_dated_trip_without_fixed_items_and_same_date():
    before = doc4(BEIJING, start_date='2027-03-12')
    after = apply_ops(before, [dict(op='set_dates', start_date='2027-04-01')]).document
    assert [d['date'] for d in after['days']] == ['2027-04-01', '2027-04-02', '2027-04-03']
    assert all(c['reason'] == 'changed_after_check' for c in after['date_checks'])
    same = apply_ops(before, [dict(op='set_dates', start_date='2027-03-12')]).document
    assert same == before


def test_after_item_removed_earlier_in_the_same_list_is_unknown():
    error = _rejected(doc4(BEIJING), [dict(op='remove_item', item='palace'),
                                      dict(op='add_item', day=2, text='X', after_item='palace')], 'unknown_item')
    assert error.index == 1


# ---------------------------------------------------------------- create_trip (P4-d)
def _hotel(name):
    return dict(place=dict(state='unconfirmed', amap_id=None, name_zh=name, name_en=name, name_en_source=None,
                           coordinate=None, coordinate_role=None, address=None, source=None))


def _create(**changes):
    op = dict(op='create_trip', title='北京两日', days=[dict(theme='故宫', area='东城'), dict(theme='长城', area='延庆')],
              items=[dict(day=2, text='八达岭长城', start='09:00', end='12:00'), dict(day=1, text='故宫'),
                     dict(day=1, text='景山', start='15:00')],
              lodging=dict(area='东城', recommendations=[_hotel('甲'), _hotel('乙')]))
    op.update(changes)
    return op


def test_create_document_builds_structured4_in_day_order():
    from cj_trip.trip_ops import create_document
    applied = create_document(_create(start_date='2027-03-12'))
    document = applied.document
    assert document['content_version'] == 'structured.4' and document['calendar']['start_date'] == '2027-03-12'
    assert [(i['schedule']['start']['day_index'], i['text']) for i in document['items']] == [
        (1, '故宫'), (1, '景山'), (2, '八达岭长城')]
    assert [e['kind'] for e in applied.diff] == ['add_item'] * 3 and applied.added == applied.touched
    assert {c['kind'] for c in document['date_checks']} == {'weather', 'day_opening'}


def test_create_document_refusals():
    from cj_trip.trip_ops import create_document
    for op, code in ((_create(lodging=dict(area='东城', recommendations=[_hotel('甲')])), 'invalid'),
                     (_create(items=[dict(day=3, text='x')]), 'unknown_day'),
                     (_create(items=[dict(day=1, text='a', start='10:00', end='12:00'),
                                     dict(day=1, text='b', start='11:00')]), 'overlap'),
                     (_create(extra=1), 'invalid'),
                     (dict(_create(), op='add_item'), 'unsupported')):
        with pytest.raises(OpRejected) as error:
            create_document(op)
        assert error.value.code == code, (op, error.value)
