"""Lio's edit_trip tool definition and result wording (#2644 P4-f); the PG path is in journey_ops_pg.py."""
import ast
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace

import jsonschema
import pytest

from cj_trip.journey import facts_lines
from cj_trip.journey_ops import JourneyOps, WriteResult
from cj_trip.journey_ops import FACT_FIELDS, FACT_OPS, LIO_OPS as ENGINE_LIO_OPS, WISH_ARGS
from cj_trip.journey_tool import EDIT_TRIP_TOOL, LIO_OPS, NAME, parse_arguments, tool_result
from cj_trip.trip_ops import _ARGS, _CREATE_ITEM, CREATE_FIELDS

CONTRACT_OPS = {'create_trip', 'move_item', 'remove_item', 'add_item', 'replace_item', 'set_time', 'reorder_day',
                'add_day', 'remove_day', 'set_dates', 'rename_trip', 'wish_add', 'wish_remove', 'wish_to_day',
                'set_fact', 'fixed_item_upsert', 'fixed_item_remove'}
known = lambda value: dict(state='known', value=value)
missing = dict(state='missing')


def test_the_tool_offers_the_contract_ops_but_the_fixed_items():
    assert set(LIO_OPS) == CONTRACT_OPS - {'fixed_item_upsert', 'fixed_item_remove'} and list(LIO_OPS) == sorted(LIO_OPS)
    function = EDIT_TRIP_TOOL['function']
    assert function['name'] == NAME == 'edit_trip'
    assert 'confirm' in function['description'] and json.loads(json.dumps(EDIT_TRIP_TOOL)) == EDIT_TRIP_TOOL


def test_each_op_has_exactly_the_fields_the_engine_accepts():
    branches = EDIT_TRIP_TOOL['function']['parameters']['properties']['ops']['items']['oneOf']
    by_op = {}
    for branch in branches:
        assert branch['additionalProperties'] is False
        by_op.setdefault(branch['properties']['op']['const'], []).append(branch)
    assert set(by_op) == set(LIO_OPS)
    tables = dict(_ARGS, **WISH_ARGS, create_trip=CREATE_FIELDS, set_fact=({'op', 'field', 'value'}, set()))
    for op, forms in by_op.items():
        need, extra = tables[op]
        for form in forms:
            assert set(form['required']) == need and set(form['properties']) == need | extra, op
    assert sorted(f['properties']['field']['const'] for f in by_op['set_fact']) == sorted(FACT_FIELDS)
    item = by_op['create_trip'][0]['properties']['items']['items']
    assert set(item['required']) == _CREATE_ITEM[0] and set(item['properties']) == _CREATE_ITEM[0] | _CREATE_ITEM[1]


def test_the_schema_takes_good_ops_and_refuses_bad_ones():
    schema = EDIT_TRIP_TOOL['function']['parameters']
    good = [dict(op='move_item', item='d1.2', to_day=2, after_item=None), dict(op='set_time', item='d2.1', start='09:30'),
            dict(op='add_item', day=1, text='景山', place='B000A8UIN8', start='13:00', end=None),
            dict(op='wish_to_day', wish='w1', day=2), dict(op='set_fact', field='party_size', value=known(2)),
            dict(op='set_fact', field='arrival', value=dict(date=known('2027-03-01'), time=missing, timezone=missing,
                                                            place=dict(state='uncertain', note='也许首都机场'))),
            dict(op='create_trip', title='北京', days=[dict(theme='故宫', area='东城')],
                 items=[dict(day=1, text='故宫', start='09:00')],
                 lodging=dict(area='东城', recommendations=[dict(place='B0H1'), dict(place='B0H2', note=None)]))]
    jsonschema.validate(dict(ops=good), schema)
    for bad in (dict(op='move_item', item='item-9', to_day=2), dict(op='move_item', item='d1.2'),
                dict(op='set_time', item='d1.1', start='9:30'), dict(op='add_item', day=1, text='x', extra=1),
                dict(op='fixed_item_remove', item_id='h-1'), dict(op='set_fact', field='budget', value=known(1)),
                dict(op='set_fact', field='party_size', value=known('2')), dict(op='wish_remove', wish='w-abc'),
                dict(op='wish_add', text='长' * 201)):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(dict(ops=[bad]), schema)


def test_arguments_are_exactly_an_ops_list():
    assert parse_arguments('{"ops": [{"op": "rename_trip", "title": "x"}]}') == [dict(op='rename_trip', title='x')]
    for raw in ('[]', '{"ops": {}}', '{"ops": [], "x": 1}', '{}', 'nope',
                '{"ops": [], "ask_to_replace_confirmed": true}'):
        with pytest.raises(ValueError):
            parse_arguments(raw)


def test_tool_schema_allows_optional_boolean_ask_to_replace_confirmed():
    schema = EDIT_TRIP_TOOL['function']['parameters']
    assert schema['required'] == ['ops'] and schema['additionalProperties'] is False
    op = [dict(op='rename_trip', title='x')]
    jsonschema.validate(dict(ops=op, ask_to_replace_confirmed=True), schema)
    jsonschema.validate(dict(ops=op, ask_to_replace_confirmed=False), schema)
    for bad in (1, 'true', None):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(dict(ops=op, ask_to_replace_confirmed=bad), schema)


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


def _code_files(root):
    """Every non-test .py file of the repository (hidden directories such as .venv and .claude skipped)."""
    for directory, names, files in os.walk(root):
        names[:] = [n for n in names if not n.startswith('.') and n not in ('node_modules', 'tests')]
        for name in files:
            if name.endswith('.py') and not name.startswith('test_'):
                yield Path(directory) / name


def test_no_code_but_tests_lets_lio_propose_the_fixed_items():
    """#2827, stop point 6 (reminders 455): outside tests nothing can give Lio the NEEDS fixed items. No other code
    file names ``lio_ops`` at all; in journey_ops.py the default is LIO_OPS, no call passes ``lio_ops=``, and the
    attribute is set once, from the checked parameter. Opening the fixed items to Lio means changing this test
    first, as a stop point."""
    root = Path(__file__).resolve().parents[3]
    engine = root / 'backend/trip/cj_trip/journey_ops.py'
    assert FACT_OPS - ENGINE_LIO_OPS == {'fixed_item_upsert', 'fixed_item_remove'}
    assert tuple(sorted(ENGINE_LIO_OPS)) == LIO_OPS
    others = [str(path.relative_to(root)) for path in _code_files(root) if path != engine
              and re.search(r'\blio_ops\b', path.read_text(encoding='utf-8', errors='replace'))]
    assert others == [], others
    tree = ast.parse(engine.read_text(encoding='utf-8'))
    init = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == '__init__'
                and any(a.arg == 'lio_ops' for a in node.args.kwonlyargs))
    default = init.args.kw_defaults[[a.arg for a in init.args.kwonlyargs].index('lio_ops')]
    assert isinstance(default, ast.Name) and default.id == 'LIO_OPS'
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.keyword) and n.arg == 'lio_ops']
    sets = [n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign))
            and any(isinstance(t, ast.Attribute) and t.attr == 'lio_ops'
                    for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    assert [ast.unparse(n) for n in sets] == ['self.lio_ops = lio_ops']
    assert 'setattr' not in engine.read_text(encoding='utf-8') and '__kwdefaults__' not in engine.read_text()


def test_lio_ops_must_be_a_frozen_subset_of_the_journey_ops():
    store = SimpleNamespace(repository=SimpleNamespace(confirm=None), scope='s')
    key = b'k' * 32
    assert JourneyOps(store, key=key).lio_ops == ENGINE_LIO_OPS
    assert JourneyOps(store, key=key, lio_ops=ENGINE_LIO_OPS | FACT_OPS).lio_ops == ENGINE_LIO_OPS | FACT_OPS
    for bad in (set(ENGINE_LIO_OPS), frozenset({'drop_table'}), ENGINE_LIO_OPS | {'x'}, None, list(FACT_OPS)):
        with pytest.raises(ValueError):
            JourneyOps(store, key=key, lio_ops=bad)
