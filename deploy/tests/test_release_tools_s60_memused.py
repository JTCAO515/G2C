"""s-step68 step 4: s60 memused, the readback of CJ_LIO_MEMORY_USED=on and the M-3 spot check on @88.

An undated v2 plan whose rich.1 row names the memories it was given; one is paused and the same row read again (its title
gone, the others kept). The seat's memories end as they began: an existing one is paused and resumed; when none is usable,
memplan's paused pace memory is resumed and paused again, or a new one is written and left paused. Nothing is deleted, no
health or religion memory is written, and only counts and booleans are printed."""
import ast
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode
import uuid

import pytest

SOURCE = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/s60-lio-smoke.py').read_text()
SLOW = '我喜欢慢节奏的旅行'
RICH = 'LIO-answer-rich.1'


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


def sensitive(text):
    return '过敏' in text or '礼拜' in text


class Seat:
    """@88's memories, one plan row and the clock. The row's used ids are the active, non-sensitive memories at send time
    (at most three, the guard's rule); a rich.1 read titles only those still active (R-8). fail_manage: 'clean' (refused)
    or 'lost' (landed, answer lost) for the given operation. switch_off: the row carries no used ids."""

    def __init__(self, items, *, status='completed', fail_manage=None, fail_save=None, switch_off=False,
                 settle_timeout=False, left=500, guard=True):
        self.items = list(items)
        self.status, self.fail_manage, self.fail_save = status, fail_manage or {}, fail_save
        self.switch_off, self.settle_timeout, self.clock, self.guard = switch_off, settle_timeout, left, guard
        self.posts, self.sent, self.row_ids, self.reads = [], [], None, 0

    def left(self):
        return self.clock

    def find(self, item_id):
        return [row for row in self.items if row['command']['item_id'] == item_id]

    def request(self, token, route, *, document=None, timeout=5):
        assert token == 'seat-credential' and 0 < timeout <= 25
        if document is None:
            path, _, raw = route.partition('?')
            return self.get(path, {key: int(value) if key == 'limit' else value for key, value in parse_qsl(raw)}), None
        return self.post(route, document), None

    def checked_get(self, route, query):   # PROGRAM's get(): wants 20 s left
        assert self.left() > 20
        return self.get(route, query)

    def checked_post(self, route, body):   # PROGRAM's post(): wants 60 s left
        assert self.left() > 60
        return self.post(route, body)

    def get(self, route, query):
        if route == '/v2/lio/timeline':
            assert query == dict(conversation_id='c1', accepts=RICH)
            self.reads += 1
            live = {row['command']['item_id'] for row in self.items if row['status'] == 'active'}
            used = [dict(item_id=i, title='标题') for i in self.row_ids or [] if i in live]
            rich = dict(version='LIO-answer-rich.1', memory=dict(used=used, used_total=len(used))) if used else None
            row = dict(message_id='m1', status=self.status, answer='按你喜欢的节奏，每天两三个点。', layout='split')
            if rich:
                row['rich'] = rich
            return dict(messages=[dict(message_id='m0', status='completed', answer='x'), row])
        assert route == '/v2/memories' and query['limit'] == 100 and set(query) <= {'limit', 'after'}
        rows = sorted(self.items, key=lambda value: value['command']['item_id'])
        if 'after' in query:
            rows = [row for row in rows if row['command']['item_id'] > query['after']]
        return dict(request_id='r', items=json.loads(json.dumps(rows[:100])))

    def post(self, route, body):
        self.posts.append((route, body))
        if route == '/v2/memories':
            if self.fail_save == 'clean':
                raise SmokeResult('FAIL', 'http_503')
            self.items.append(item(body['item_id'], body['slot'], body['text']))
            if self.fail_save == 'lost':
                raise SmokeResult('UNKNOWN', 'http_timeout')
            return dict(ok=True)
        assert route == '/v2/memory-management-actions' and body['version'] == 'MEMORY-management.2'
        assert body['action_id'].startswith('s68-memused-')
        failure = self.fail_manage.get(body['operation'])
        if failure == 'clean':
            raise SmokeResult('FAIL', 'http_409')
        (row,) = self.find(body['item_id'])
        assert (body['expected_version'], body['expected_source_version']) == (row['version'], row['command']['source_version'])
        assert row['status'] == ('active' if body['operation'] == 'pause' else 'disabled')
        row.update(status='disabled' if body['operation'] == 'pause' else 'active', version=row['version'] + 1)
        if failure == 'lost':
            raise SmokeResult('UNKNOWN', 'http_timeout')
        return dict(ok=True)

    def send(self, text, conversation, v=2):
        self.sent.append((text, conversation, v))
        given = [row['command']['item_id'] for row in sorted(self.items, key=lambda r: r['command']['item_id'])
                 if row['status'] == 'active' and not (self.guard and sensitive(row['command']['text']))]
        self.row_ids = [] if self.switch_off else given[:3]
        return dict(conversation_id='c1', message_id='m1')

    def settle(self, conversation, message, v=2):
        if self.settle_timeout:
            self.clock = 35
            raise AssertionError('timeline did not settle')
        return dict(status=self.status)


def run(seat, capsys, *, raises=None):
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    module = ast.Module(body=[functions['late'], functions['memories'], functions['memused']], type_ignores=[])
    namespace = dict(json=json, uuid4=uuid.uuid4, get=seat.checked_get, post=seat.checked_post, send=seat.send,
                     settle=seat.settle, SmokeResult=SmokeResult, request=seat.request, left=seat.left,
                     urlencode=urlencode, packet=dict(credential='seat-credential'))
    import sys, types
    module_name = 'cj_api.lio_memory_preferences'
    saved = sys.modules.get(module_name)
    sys.modules[module_name] = types.SimpleNamespace(sensitive=sensitive)
    try:
        exec(compile(module, 's60-memused', 'exec'), namespace)
        code = None
        try:
            if raises is None:
                namespace['memused']()
            else:
                with pytest.raises(raises):
                    namespace['memused']()
        except SystemExit as error:
            code = error.code
    finally:
        if saved is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = saved
    out = capsys.readouterr().out
    return code, [json.loads(line) for line in out.splitlines()], out


def statuses(seat):
    return {row['command']['item_id']: row['status'] for row in seat.items}


PASS = dict(kind='memused', status='PASS', completed=True, answer_chars=15, used_before=2,
            sensitive_in_used='not_applicable', target_gone=True, used_after=1, others_kept=True)


def test_an_existing_memory_is_paused_for_the_check_and_resumed(capsys):
    seat = Seat([item('m-food', 'diet.spicy', '我不吃辣'), item('m-pace', 'travel.pace', '我喜欢慢慢逛'),
                 item('m-old', 'travel.pace', SLOW, status='disabled')])
    start = statuses(seat)
    code, lines, out = run(seat, capsys)
    assert code is None and statuses(seat) == start
    assert seat.sent == [('帮我规划北京两天', None, 2)] and seat.reads == 2
    assert [(body['operation'], body['item_id']) for _, body in seat.posts] == [('pause', 'm-food'), ('resume', 'm-food')]
    assert lines == [dict(kind='memused_state', seed='none', target='existing', seat_memory='restored', sensitive_held=0),
                     PASS]
    assert 'm-food' not in out and '标题' not in out and '不吃辣' not in out   # counts and booleans only


def test_without_a_usable_memory_memplans_paused_pace_is_resumed_and_paused_again(capsys):
    seat = Seat([item('s68-memplan-aa', 'travel.pace', SLOW, status='disabled'),
                 item('s68-memplan-bb', 'travel.pace', SLOW, status='disabled'),
                 item('m-gone', 'diet.spicy', '我不吃辣', status='disabled')])
    start = statuses(seat)
    code, lines, _ = run(seat, capsys)
    assert code is None and statuses(seat) == start
    assert [(body['operation'], body['item_id']) for _, body in seat.posts] == [('resume', 's68-memplan-bb'),
                                                                               ('pause', 's68-memplan-bb')]
    assert all(route != '/v2/memories' for route, _ in seat.posts)   # nothing written
    assert lines[0] == dict(kind='memused_state', seed='resumed', target='seed', seat_memory='restored', sensitive_held=0)
    assert lines[1] == dict(PASS, used_before=1, used_after=0)


def test_with_nothing_to_resume_a_pace_memory_is_written_and_left_paused(capsys):
    seat = Seat([])
    code, lines, _ = run(seat, capsys)
    assert code is None
    (save, body), (pause, pause_body) = seat.posts
    assert save == '/v2/memories' and body['item_id'].startswith('s68-memused-') and body['text'] == SLOW
    assert body['slot'] == 'travel.pace' and body['subject'] == 'self' and body['version'] == 'MEMORY-manual.2'
    assert pause_body['operation'] == 'pause' and pause_body['item_id'] == body['item_id']   # and never resumed after
    assert statuses(seat) == {body['item_id']: 'disabled'}
    assert lines[0] == dict(kind='memused_state', seed='created', target='seed', seat_memory='created_then_paused',
                            sensitive_held=0)
    assert lines[1]['status'] == 'PASS'


def test_with_several_used_titles_one_is_paused_and_the_others_stay(capsys):
    # an existing usable pace memory means no seed; the target is the first used id and the others keep their titles
    seat = Seat([item('m-a', 'diet.spicy', '我不吃辣'), item('m-b', 'travel.pace', SLOW), item('m-c', 'stay.type', '我住青旅')])
    code, lines, _ = run(seat, capsys)
    assert code is None and lines[1] == dict(PASS, used_before=3, used_after=2)


def test_a_sensitive_memory_held_is_kept_out_of_used(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛'), item('m-allergy', 'diet.taste', '我对花生过敏')])
    code, lines, out = run(seat, capsys)
    assert code is None and lines[0]['sensitive_held'] == 1 and lines[1]['sensitive_in_used'] == 0
    assert lines[1]['used_before'] == 1 and '花生' not in out
    assert statuses(seat) == {'m-pace': 'active', 'm-allergy': 'active'}
    # the guard failing would put it in `used`: FAIL, and the sensitive memory itself is never the one touched
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛'), item('a-allergy', 'diet.taste', '我对花生过敏')], guard=False)
    code, lines, _ = run(seat, capsys)
    assert code == 3 and lines[1]['sensitive_in_used'] == 1 and lines[1]['status'] == 'FAIL'
    assert all(body['item_id'] != 'a-allergy' for _, body in seat.posts) and lines[1]['target_gone'] is True
    assert statuses(seat) == {'m-pace': 'active', 'a-allergy': 'active'}


def test_only_a_sensitive_pace_is_active_nothing_is_touched(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '礼拜天要慢一点')])
    code, lines, _ = run(seat, capsys)
    assert code == 3 and seat.posts == [] and seat.sent == []
    assert lines == [dict(kind='memused_state', seed='slot_holds_another_pace', target='none', seat_memory='unchanged',
                          sensitive_held=1), dict(kind='memused', status='FAIL')]


def test_with_the_switch_off_no_title_shows_and_nothing_is_paused(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛')], switch_off=True)
    code, lines, _ = run(seat, capsys)
    assert code == 3 and seat.posts == []
    assert lines[1] == dict(kind='memused', status='FAIL', completed=True, answer_chars=15, used_before=0,
                            sensitive_in_used='not_applicable')
    # a seed is still put back
    seat = Seat([item('s68-memplan-aa', 'travel.pace', SLOW, status='disabled')], switch_off=True)
    code, lines, _ = run(seat, capsys)
    assert code == 3 and statuses(seat) == {'s68-memplan-aa': 'disabled'}
    assert lines[0]['seat_memory'] == 'restored'


def test_a_lost_pause_answer_is_read_back_and_the_check_still_runs(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛')], fail_manage=dict(pause='lost'))
    code, lines, _ = run(seat, capsys)
    assert code is None and statuses(seat) == {'m-pace': 'active'} and lines[0]['seat_memory'] == 'restored'


def test_a_refused_pause_fails_the_check_and_changes_nothing(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛')], fail_manage=dict(pause='clean'))
    code, lines, _ = run(seat, capsys)
    assert code == 3 and statuses(seat) == {'m-pace': 'active'}
    assert lines[0]['seat_memory'] == 'restored' and lines[1]['target_gone'] is False


def test_a_refused_resume_is_reported_as_not_restored(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛')], fail_manage=dict(resume='clean'))
    code, lines, _ = run(seat, capsys)
    assert code == 3 and statuses(seat) == {'m-pace': 'disabled'}
    assert lines[0] == dict(kind='memused_state', seed='none', target='existing', seat_memory='not_restored',
                            sensitive_held=0)
    assert lines[1]['target_gone'] is True and lines[1]['status'] == 'FAIL'


def test_a_refused_seed_resume_asks_no_plan(capsys):
    seat = Seat([item('s68-memplan-aa', 'travel.pace', SLOW, status='disabled')], fail_manage=dict(resume='clean'))
    _, lines, _ = run(seat, capsys, raises=AssertionError)
    assert seat.sent == [] and statuses(seat) == {'s68-memplan-aa': 'disabled'}
    assert lines == [dict(kind='memused_state', seed='resumed', target='none', seat_memory='restored', sensitive_held=0)]


def test_a_written_seed_whose_answer_was_lost_is_found_and_paused(capsys):
    seat = Seat([], fail_save='lost')
    _, lines, _ = run(seat, capsys, raises=SmokeResult)
    assert seat.sent == [] and list(statuses(seat).values()) == ['disabled']
    assert lines == [dict(kind='memused_state', seed='created', target='none', seat_memory='created_then_paused',
                          sensitive_held=0)]


def test_a_refused_seed_write_leaves_nothing_and_says_it_was_not_found(capsys):
    seat = Seat([], fail_save='clean')
    _, lines, _ = run(seat, capsys, raises=SmokeResult)
    assert seat.items == [] and lines[0]['seat_memory'] == 'created_not_found'


def test_a_usable_memory_is_an_active_pace_one_only(capsys):
    # active memories in other slots may lie outside the run policy's selection: the pace seed is still put in place
    seat = Seat([item('m-food', 'diet.spicy', '我不吃辣'), item('s68-memplan-aa', 'travel.pace', SLOW, status='disabled')])
    code, lines, _ = run(seat, capsys)
    assert code is None and statuses(seat) == {'m-food': 'active', 's68-memplan-aa': 'disabled'}
    assert lines[0] == dict(kind='memused_state', seed='resumed', target='seed', seat_memory='restored', sensitive_held=0)


def test_a_plan_that_uses_up_the_window_still_puts_the_seed_back(capsys):
    seat = Seat([item('s68-memplan-aa', 'travel.pace', SLOW, status='disabled')], settle_timeout=True)
    _, lines, _ = run(seat, capsys, raises=AssertionError)
    assert statuses(seat) == {'s68-memplan-aa': 'disabled'}
    assert lines == [dict(kind='memused_state', seed='resumed', target='none', seat_memory='restored', sensitive_held=0)]


def test_with_no_time_left_for_the_cleanup_it_asks_for_a_hand_check(capsys):
    seat = Seat([item('m-pace', 'travel.pace', '我喜欢慢慢逛')])
    real = seat.get
    def get(route, query):
        if route == '/v2/lio/timeline' and seat.reads == 1:
            seat.clock = 5   # the pause landed; the whole window spent before the second read
        return real(route, query)
    seat.get = get
    code, lines, _ = run(seat, capsys)
    assert code == 3 and statuses(seat) == {'m-pace': 'disabled'}
    assert lines[0] == dict(kind='memused_state', seed='none', target='existing', seat_memory='unknown_check_by_hand',
                            sensitive_held=0)
    assert lines[1]['status'] == 'FAIL' and lines[1]['target_gone'] is True   # the check passed; the seat is not back


def test_memused_is_a_feature_of_the_runner():
    assert "memused=memused" in program()
    assert "'status','memplan','memused')" in SOURCE
