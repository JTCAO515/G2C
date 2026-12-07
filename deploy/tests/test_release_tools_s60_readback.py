"""#1726: the release smoke plan3 passes only when the saved plan reads back on its own route.

deploy/release-tools/s60-lio-smoke.py runs its PROGRAM on the Hong Kong host, so this extracts the plan3
function from that string and runs it against stub send/settle/get, checking the PASS/FAIL line and that
the printed rows carry structure only.
"""
import ast
import json
from pathlib import Path

import pytest

SOURCE = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/s60-lio-smoke.py').read_text()
TRIP = dict(trip_id='trip-secret-id', state='saved', title='北京两日')


def program():
    tree = ast.parse(SOURCE)
    assign = next(node for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == 'PROGRAM')
    return assign.value.value


def plan3_with(history, row=None, capsys=None):
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    module = ast.Module(body=[functions['keys'], functions['plan3']], type_ignores=[])
    calls = []
    row = row or dict(status='completed', answer='好的', trip=dict(TRIP), failure=None)

    def get(route, query):
        calls.append((route, query))
        return history

    namespace = dict(json=json, send=lambda text, conversation, v=2: dict(conversation_id='c1', message_id='m1'),
                     settle=lambda conversation, message, v=2: row, get=get)
    exec(compile(module, 's60-plan3', 'exec'), namespace)
    code = None
    try:
        namespace['plan3']()
    except SystemExit as error:
        code = error.code
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    return code, lines, calls


def current(**extra):
    return dict(version='LIO-trip-card.2', trip_id='trip-secret-id', days=[dict(items=[]), dict(items=[])], **extra)


def test_plan3_passes_when_the_saved_trip_reads_back(capsys):
    code, lines, calls = plan3_with(dict(version='LIO-trip-history.3', current=current()), capsys=capsys)
    assert code is None
    assert calls == [('/v3/lio/trip', dict(conversation_id='c1'))]
    assert lines[-1] == dict(kind='plan3', status='PASS', trip_saved=True, trip_read=True)
    readback = next(line for line in lines if line['kind'] == 'trip_readback')
    assert readback == dict(kind='trip_readback', version='LIO-trip-history.3', current=sorted(current()),
                            same_trip=True, days=2)
    assert 'trip-secret-id' not in json.dumps(lines) and '北京' not in json.dumps(lines)


@pytest.mark.parametrize('history', [
    dict(version='LIO-trip-history.3', current=None),
    dict(version='LIO-trip-history.3', current=dict(current(), trip_id='another-trip')),
    dict(version='LIO-trip-history.3', current=dict(current(), days=[])),
    dict(version='LIO-trip-history.2', current=current()),
    [],
])
def test_plan3_fails_when_the_readback_is_missing_or_another_trip(history, capsys):
    code, lines, _ = plan3_with(history, capsys=capsys)
    assert code == 3
    assert lines[-1]['status'] == 'FAIL' and lines[-1]['trip_saved'] is True and lines[-1]['trip_read'] is False


def test_plan3_fails_when_the_timeline_trip_names_no_trip_id(capsys):
    row = dict(status='completed', answer='好的', trip=dict(state='saved'), failure=None)
    code, lines, _ = plan3_with(dict(version='LIO-trip-history.3', current=current()), row=row, capsys=capsys)
    assert code == 3 and lines[-1]['trip_read'] is False


def test_plan3_does_not_read_back_an_unsaved_plan(capsys):
    row = dict(status='completed', answer='好的', trip=None, failure=None)
    code, lines, calls = plan3_with(dict(version='LIO-trip-history.3', current=current()), row=row, capsys=capsys)
    assert code == 3 and calls == []
    assert lines[-1] == dict(kind='plan3', status='FAIL', trip_saved=False, trip_read=False)


def test_readme_makes_plan3_a_required_release_step():
    readme = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/README.md').read_text()
    assert '| 12 规划、保存、读回（**必跑**，#1726） | `s60-lio-smoke.py $R plan3` |' in readme


def status_with(monkeypatch, capsys, result=True, error=None, left=500):
    """#2230: run the PROGRAM's status() with a stub lio_status_smoke; returns (exit code, printed rows, run arguments)."""
    import sys
    import types
    import deploy.hk
    seen = {}

    def run(get, token, foreign, *, out):
        seen.update(get=get, token=token, foreign=foreign)
        if error is not None:
            raise error
        out('PASS own_default status=200 shape={"conversation_id":"str"}')
        out('FAIL burst requests=80')
        return result

    fake = types.SimpleNamespace(run=run, http_get=lambda origin: ('get', origin))
    monkeypatch.setitem(sys.modules, 'deploy.hk.lio_status_smoke', fake)
    monkeypatch.setattr(deploy.hk, 'lio_status_smoke', fake, raising=False)
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    namespace = dict(json=json, left=lambda: left, packet=dict(credential='bearer-secret', foreign='lio-dialogue-' + 'a' * 32))
    exec(compile(ast.Module(body=[functions['status']], type_ignores=[]), 's60-status', 'exec'), namespace)
    code = None
    try:
        namespace['status']()
    except SystemExit as exit_:
        code = exit_.code
    return code, [json.loads(line) for line in capsys.readouterr().out.splitlines()], seen


def test_status_runs_the_probe_smoke_with_the_seat_credential(monkeypatch, capsys):
    code, rows, seen = status_with(monkeypatch, capsys)
    assert code is None and rows[-1] == dict(kind='status', status='PASS')
    assert seen == dict(get=('get', 'https://api-beta.go2china.space'), token='bearer-secret', foreign='lio-dialogue-' + 'a' * 32)
    assert [row['kind'] for row in rows[:-1]] == ['status_check', 'status_check']
    assert 'bearer-secret' not in json.dumps(rows) and 'aaaa' not in json.dumps(rows)


def test_status_fails_on_a_failed_check_or_an_error_type_only(monkeypatch, capsys):
    code, rows, _ = status_with(monkeypatch, capsys, result=False)
    assert code == 3 and rows[-1] == dict(kind='status', status='FAIL')
    code, rows, _ = status_with(monkeypatch, capsys, error=ConnectionRefusedError('GET /v4/lio/timeline/status?conversation_id=x'))
    assert code == 2 and rows == [dict(kind='status', status='FAIL', reason='ConnectionRefusedError')]


def test_status_takes_exactly_one_well_formed_foreign_identifier():
    assert "assert len(rest)==(feature=='status') and all(re.fullmatch(r'lio-dialogue-[0-9a-f]{32}',value) for value in rest)" in SOURCE
    assert "'plan3plain','status')" in SOURCE and 'compact(dict(feature=feature,ends_at=envelope[\'ends_at\'],**extra,**grant))' in SOURCE


def test_status_stops_with_a_reason_when_the_window_is_nearly_spent(monkeypatch, capsys):
    code, rows, seen = status_with(monkeypatch, capsys, left=60)
    assert code == 2 and rows == [dict(kind='status', status='FAIL', reason='AssertionError')] and seen == {}


# #2230 plan3status: every smoke starts a new conversation, so the seat's default conversation stays empty and the probe's
# own_explicit has nothing to read (12-08 step 16: own_default 200 with conversation_id null, own_explicit FAIL). plan3status
# plans first and reads the conversation it planned in.
OWN = 'lio-dialogue-' + 'c' * 32


def test_plan3_returns_the_conversation_it_planned_in(capsys):
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    namespace = dict(json=json, send=lambda text, conversation, v=2: dict(conversation_id=OWN, message_id='m1'),
                     settle=lambda conversation, message, v=2: dict(status='completed', answer='好的', trip=dict(TRIP), failure=None),
                     get=lambda route, query: dict(version='LIO-trip-history.3', current=current()))
    exec(compile(ast.Module(body=[functions['keys'], functions['plan3']], type_ignores=[]), 's60-plan3', 'exec'), namespace)
    assert namespace['plan3']() == OWN
    assert OWN not in capsys.readouterr().out


def planned_status(monkeypatch, capsys, probe_lines, *, planned=(200, OWN), result=False):
    import sys
    import types
    import deploy.hk
    calls = []

    def get(query, token):
        calls.append((query, token))
        status, cid = planned
        body = json.dumps(dict(version='LIO-timeline-status.1', conversation_id=cid, latest=None)).encode()
        return status, body, {'cache-control': 'no-store'}

    def run(get_, token, foreign, *, out):
        assert get_ is get and token == 'bearer-secret' and foreign == 'lio-dialogue-' + 'a' * 32
        calls.append(('run',))
        for line in probe_lines:
            out(line)
        return result

    def own_ok(status, body, headers):
        value = json.loads(body)
        return status == 200 and headers.get('cache-control') == 'no-store' and set(value) == {'conversation_id', 'latest', 'version'}

    fake = types.SimpleNamespace(run=run, http_get=lambda origin: get, _json=lambda body: json.loads(body), _own_ok=own_ok,
                                 _shape=lambda value: sorted(value) if isinstance(value, dict) else type(value).__name__)
    monkeypatch.setitem(sys.modules, 'deploy.hk.lio_status_smoke', fake)
    monkeypatch.setattr(deploy.hk, 'lio_status_smoke', fake, raising=False)
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    namespace = dict(json=json, left=lambda: 500, packet=dict(credential='bearer-secret', foreign='lio-dialogue-' + 'a' * 32))
    exec(compile(ast.Module(body=[functions['status']], type_ignores=[]), 's60-status', 'exec'), namespace)
    code = None
    try:
        namespace['status'](OWN)
    except SystemExit as exit_:
        code = exit_.code
    out = capsys.readouterr().out
    assert OWN not in out and 'cccc' not in out and 'bearer-secret' not in out
    return code, [json.loads(line) for line in out.splitlines()], calls


EMPTY_DEFAULT = ['PASS no_token status=401', 'PASS own_default status=200 shape={"conversation_id":"NoneType"}',
                 'FAIL own_explicit reason="no conversation yet: send one Lio message with this account first"',
                 'PASS foreign status=400', 'PASS burst requests=80']


def test_plan3status_reads_the_planned_conversation_in_place_of_the_empty_default(monkeypatch, capsys):
    code, rows, calls = planned_status(monkeypatch, capsys, EMPTY_DEFAULT)
    assert code is None and rows[-1] == dict(kind='status', status='PASS')
    assert calls[0] == ('?conversation_id=' + OWN, 'bearer-secret') and calls[1] == ('run',)  # before the burst empties the bucket
    assert rows[0]['kind'] == 'status_check' and rows[0]['line'].startswith('PASS own_planned status=200 ')
    assert 'same_conversation=true' in rows[0]['line']
    assert [row['line'] for row in rows[1:-1]] == EMPTY_DEFAULT  # the probe's own lines are shown unchanged


@pytest.mark.parametrize('planned', [(200, 'lio-dialogue-' + 'd' * 32), (400, OWN), (404, None)])
def test_plan3status_fails_when_the_planned_conversation_does_not_read_back(monkeypatch, capsys, planned):
    code, rows, _ = planned_status(monkeypatch, capsys, EMPTY_DEFAULT, planned=planned)
    assert code == 3 and rows[-1] == dict(kind='status', status='FAIL') and rows[0]['line'].startswith('FAIL own_planned ')


@pytest.mark.parametrize('failed', [
    'FAIL no_token status=200', 'FAIL own_default status=200 shape={}', 'FAIL foreign status=200', 'FAIL burst requests=80',
    'FAIL own_explicit reason="the server returned a malformed conversation identifier"'])
def test_plan3status_excuses_only_the_empty_default_never_another_failure(monkeypatch, capsys, failed):
    name = failed.split()[1]
    lines = [failed if line.split()[1] == name else line for line in EMPTY_DEFAULT]
    code, rows, _ = planned_status(monkeypatch, capsys, lines)
    assert code == 3 and rows[-1] == dict(kind='status', status='FAIL')


def test_plan3status_keeps_a_passing_default_read_when_the_default_has_a_conversation(monkeypatch, capsys):
    lines = [line if not line.startswith('FAIL own_explicit') else 'PASS own_explicit status=200 same_conversation=true'
             for line in EMPTY_DEFAULT]
    code, rows, _ = planned_status(monkeypatch, capsys, lines, result=True)
    assert code is None and rows[-1] == dict(kind='status', status='PASS')


def test_plan3status_is_status_after_plan3_with_the_same_one_foreign_argument():
    assert "plan_first=feature=='plan3status'" in SOURCE and "if plan_first:feature='status'" in SOURCE
    assert "extra['plan_first']=True" in SOURCE
    assert "status=lambda:status(plan3() if packet.get('plan_first') else None)" in SOURCE
    readme = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/README.md').read_text()
    assert '`s60-lio-smoke.py $R plan3status lio-dialogue-<' in readme
