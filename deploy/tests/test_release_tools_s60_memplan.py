"""s-step68 step 3: s60 memplan, the M-5 spot check on @88 (CJ_LIO_PLAN_MEMORY=on).

The seat's memories end as they began: an existing slow-pace memory is only read, one the check adds is paused after the
plan; no health or religion memory is ever written; only counts and booleans are printed."""
import ast
import json
from pathlib import Path
import uuid

import pytest

SOURCE = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/s60-lio-smoke.py').read_text()


class SmokeResult(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


def program():
    tree = ast.parse(SOURCE)
    assign = next(node for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == 'PROGRAM')
    return assign.value.value


def item(item_id, slot, text, status='active', version=1, source_version=1):
    return dict(command=dict(operation_id='op', item_id=item_id, subject='self', slot=slot, kind='preference', text=text,
                             extent='long_term', occurred_at='date unknown', source_id='src', source_version=source_version,
                             context=None),
                version=version, status=status, recorded_at='2026-12-08T00:00:00Z')


class Seat:
    def __init__(self, items, answer='按你喜欢的慢节奏，每天只安排两三个点。', *, trip=None, status='completed',
                 fail_save=False, fail_pause=False, page_size=100):
        self.items = list(items)
        self.answer, self.trip, self.status = answer, trip, status
        self.fail_save, self.fail_pause, self.page_size = fail_save, fail_pause, page_size
        self.posts, self.sent = [], []

    def get(self, route, query):
        assert route == '/v2/memories' and query['limit'] == 100 and set(query) <= {'limit', 'after'}
        rows = sorted(self.items, key=lambda value: value['command']['item_id'])
        if 'after' in query:
            rows = [row for row in rows if row['command']['item_id'] > query['after']]
        return dict(request_id='r', items=json.loads(json.dumps(rows[:self.page_size])))

    def post(self, route, body):
        self.posts.append((route, body))
        if route == '/v2/memories':
            if self.fail_save:
                raise SmokeResult('UNKNOWN', 'http_timeout')
            self.items.append(item(body['item_id'], body['slot'], body['text']))
        elif route == '/v2/memory-management-actions':
            if self.fail_pause:
                raise SmokeResult('FAIL', 'http_409')
            (row,) = [row for row in self.items if row['command']['item_id'] == body['item_id']]
            assert (body['expected_version'], body['expected_source_version']) == (row['version'], row['command']['source_version'])
            row.update(status='disabled' if body['operation'] == 'pause' else 'active', version=row['version'] + 1)
        return dict(ok=True)

    def send(self, text, conversation, v=2):
        self.sent.append((text, conversation, v))
        return dict(conversation_id='c1', message_id='m1')

    def settle(self, conversation, message, v=2):
        return dict(status=self.status, answer=self.answer, trip=self.trip)


def run(seat, capsys):
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    module = ast.Module(body=[functions['memories'], functions['memplan']], type_ignores=[])
    namespace = dict(json=json, uuid4=uuid.uuid4, get=seat.get, post=seat.post, send=seat.send, settle=seat.settle,
                     SmokeResult=SmokeResult)
    exec(compile(module, 's60-memplan', 'exec'), namespace)
    code = None
    try:
        namespace['memplan']()
    except SystemExit as error:
        code = error.code
    out = capsys.readouterr().out
    return code, [json.loads(line) for line in out.splitlines()], out


SLOW = '我喜欢慢节奏的旅行'


def test_an_existing_slow_pace_memory_is_only_read(capsys):
    seat = Seat([item('m-pace', 'travel.pace', SLOW), item('m-food', 'diet.spicy', '我不吃辣')])
    code, lines, out = run(seat, capsys)
    assert code is None and seat.posts == []
    assert seat.sent == [('帮我规划北京两天', None, 2)]
    assert lines == [dict(kind='memplan_state', pace_memory='existing', seat_memory='unchanged', sensitive_held=0),
                     dict(kind='memplan', status='PASS', completed=True, trip_saved=False, mentions_pace=True,
                          answer_chars=len(seat.answer), sensitive_absent='not_applicable')]
    assert '慢节奏' not in out and '不吃辣' not in out   # counts and booleans only


def test_a_missing_slow_pace_memory_is_added_then_paused(capsys):
    seat = Seat([item('m-food', 'diet.spicy', '我不吃辣'), item('m-old', 'travel.pace', SLOW, status='disabled')])
    code, lines, _ = run(seat, capsys)
    assert code is None
    (save, save_body), (pause, pause_body) = seat.posts
    assert save == '/v2/memories' and pause == '/v2/memory-management-actions'
    assert save_body == dict(version='MEMORY-manual.2', operation_id=save_body['operation_id'], item_id=save_body['item_id'],
                             subject='self', slot='travel.pace', kind='preference', text=SLOW, extent='long_term',
                             occurred_at='date unknown', context=None)
    assert save_body['item_id'].startswith('s68-memplan-')
    assert pause_body['operation'] == 'pause' and pause_body['item_id'] == save_body['item_id']
    assert pause_body['version'] == 'MEMORY-management.2' and pause_body['expected_version'] == 1
    added = [row for row in seat.items if row['command']['item_id'] == save_body['item_id']]
    assert [row['status'] for row in added] == ['disabled']
    assert lines[0] == dict(kind='memplan_state', pace_memory='created', seat_memory='added_then_paused', sensitive_held=0)
    assert lines[1]['status'] == 'PASS'


def test_another_pace_already_remembered_is_never_overwritten(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢快节奏的旅行')])
    code, lines, _ = run(seat, capsys)
    assert code == 3 and seat.posts == [] and seat.sent == []
    assert lines[0] == dict(kind='memplan_state', pace_memory='slot_holds_another_pace', seat_memory='unchanged',
                            sensitive_held=0)
    assert lines[1] == dict(kind='memplan', status='FAIL', sensitive_absent='not_applicable')


@pytest.mark.parametrize('seat_args,expect', [
    (dict(answer='北京两天：故宫、天坛、颐和园。'), dict(mentions_pace=False)),
    (dict(trip=dict(trip_id='t')), dict(trip_saved=True)),
    (dict(status='failed', answer=''), dict(completed=False)),
])
def test_the_plan_must_say_the_pace_and_stay_unsaved(seat_args, expect, capsys):
    seat = Seat([item('m-pace', 'travel.pace', SLOW)], **seat_args)
    code, lines, _ = run(seat, capsys)
    assert code == 3 and lines[1]['status'] == 'FAIL'
    assert {key: lines[1][key] for key in expect} == expect


def test_the_health_check_runs_only_when_the_seat_already_holds_such_a_memory(capsys):
    held = [item('m-pace', 'travel.pace', SLOW), item('m-legacy', 'diet.taste', '我对花生过敏')]
    seat = Seat(held)
    code, lines, out = run(seat, capsys)
    assert code is None and lines[0]['sensitive_held'] == 1 and lines[1]['sensitive_absent'] is True
    assert '花生' not in out
    seat = Seat(held, answer='按你喜欢的慢节奏安排，另外注意花生过敏。')
    code, lines, _ = run(seat, capsys)
    assert code == 3 and lines[1]['sensitive_absent'] is False
    # a paused sensitive memory is not held
    seat = Seat([held[0], item('m-legacy', 'diet.taste', '我对花生过敏', status='disabled')])
    code, lines, _ = run(seat, capsys)
    assert code is None and lines[0]['sensitive_held'] == 0
    # nothing sensitive is ever written by the check
    assert all(route != '/v2/memories' for route, _ in seat.posts)


def test_a_lost_save_answer_still_pauses_what_landed_and_says_so(capsys):
    seat = Seat([], fail_save=True)
    with pytest.raises(SmokeResult):
        run(seat, capsys)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines == [dict(kind='memplan_state', pace_memory='created', seat_memory='not_added', sensitive_held=0)]


def test_a_failed_pause_is_reported_for_a_hand_check(capsys):
    seat = Seat([], fail_pause=True)
    code, lines, _ = run(seat, capsys)
    assert code == 3
    assert lines[0] == dict(kind='memplan_state', pace_memory='created', seat_memory='unknown_check_by_hand', sensitive_held=0)
    assert lines[1]['status'] == 'FAIL' and lines[1]['mentions_pace'] is True


def test_memories_are_read_page_by_page():
    rows = [item('m-%03d' % n, 'diet.taste', '我喜欢川菜') for n in range(250)]
    seat = Seat(rows)
    calls = []
    def get(route, query):
        calls.append(dict(query))
        return seat.get(route, query)
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    namespace = dict(get=get)
    exec(compile(ast.Module(body=[functions['memories']], type_ignores=[]), 's60-memories', 'exec'), namespace)
    assert [row['command']['item_id'] for row in namespace['memories']()] == ['m-%03d' % n for n in range(250)]
    assert calls == [dict(limit=100), dict(limit=100, after='m-099'), dict(limit=100, after='m-199')]
    seat.items = [item('m-%04d' % n, 'diet.taste', '我喜欢川菜') for n in range(2000)]
    with pytest.raises(AssertionError):
        namespace['memories']()
