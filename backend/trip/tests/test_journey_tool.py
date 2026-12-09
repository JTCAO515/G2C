"""Lio's edit_trip tool definition and result wording (#2644 P4-f); the PG path is in journey_ops_pg.py."""
import json
import re

import pytest

from cj_trip.journey import facts_lines
from cj_trip.journey_ops import WriteResult
from cj_trip.journey_tool import EDIT_TRIP_TOOL, LIO_OPS, NAME, parse_arguments, tool_result

CONTRACT_OPS = {'create_trip', 'move_item', 'remove_item', 'add_item', 'replace_item', 'set_time', 'reorder_day',
                'add_day', 'remove_day', 'set_dates', 'rename_trip', 'wish_add', 'wish_remove', 'wish_to_day',
                'set_fact', 'fixed_item_upsert', 'fixed_item_remove'}
known = lambda value: dict(state='known', value=value)
missing = dict(state='missing')


def test_the_tool_offers_exactly_the_contract_ops():
    assert set(LIO_OPS) == CONTRACT_OPS and list(LIO_OPS) == sorted(LIO_OPS)
    function = EDIT_TRIP_TOOL['function']
    assert function['name'] == NAME == 'edit_trip'
    assert function['parameters']['properties']['ops']['items']['properties']['op']['enum'] == list(LIO_OPS)
    assert 'confirm' in function['description'] and json.loads(json.dumps(EDIT_TRIP_TOOL)) == EDIT_TRIP_TOOL


def test_arguments_are_exactly_an_ops_list():
    assert parse_arguments('{"ops": [{"op": "rename_trip", "title": "x"}]}') == [dict(op='rename_trip', title='x')]
    for raw in ('[]', '{"ops": {}}', '{"ops": [], "x": 1}', '{}', 'nope'):
        with pytest.raises(ValueError):
            parse_arguments(raw)


def test_the_model_gets_state_words_and_code_lines_but_no_reference_or_id():
    diff = (dict(op=0, kind='rename_trip', item=None, before='北京', after='北京五日'),)
    proposed = json.loads(tool_result(WriteResult('trip-ops-' + 'a' * 32, 'proposed', diff=diff,
                                                  proposal_ref='p-' + 'b' * 32)))
    assert proposed['state'] == 'proposed' and proposed['diff_lines'] == ['- 标题：北京 → 北京五日']
    assert '不能说已经改好' in proposed['summary']
    text = tool_result(WriteResult('trip-ops-' + 'a' * 32, 'proposed', diff=diff, proposal_ref='p-' + 'b' * 32))
    assert not re.search(r'p-b{32}|trip-ops-|a{32}', text)
    refused = json.loads(tool_result(WriteResult('trip-ops-x', 'not_saved', 'stale', detail=dict(index=2))))
    assert refused['state'] == 'not_saved' and '重新提' in refused['reason'] and refused['op'] == 2
    assert json.loads(tool_result(WriteResult('trip-ops-x', 'not_saved', 'new_reason')))['reason']
    assert json.loads(tool_result(WriteResult('trip-ops-x', 'odd')))['state'] == 'unknown'


def test_facts_lines_say_unknown_and_never_show_ids():
    empty = facts_lines({})
    assert empty == ('抵达：未知', '离开：未知', '人数：未知', '节奏：未知', '已定的安排（住宿、城际交通等）：没看到记录')
    assert facts_lines(None) == empty
    event = lambda date: dict(date=known(date), time=missing, timezone=missing, place=missing)
    hotel = dict(item_id='hotel-secret-1', kind='hotel', description='王府井的酒店', applies_to=['party'],
                 locked=known(True), start=event('2027-03-01'), end=event('2027-03-04'),
                 booking_status=known('booked'))
    ride = dict(hotel, item_id='t-2', kind='transport', description='去上海的高铁', start=event('2027-03-04'),
                end=dict(date=missing, time=missing, timezone=missing, place=missing),
                booking_status=dict(state='unknown'))
    lines = facts_lines(dict(party_size=known(2), arrival=event('2027-03-01'), fixed_items=[hotel, ride]))
    assert lines == ('抵达：2027-03-01', '离开：未知', '人数：2', '节奏：未知', '已定的安排：',
                     '- 住宿「王府井的酒店」，时间 2027-03-01 到 2027-03-04，已订',
                     '- 城际交通「去上海的高铁」，时间 2027-03-04，是否已订未知')
    assert 'hotel-secret-1' not in '\n'.join(lines)
    assert lines == facts_lines(dict(party_size=known(2), arrival=event('2027-03-01'), fixed_items=[hotel, ride]))
