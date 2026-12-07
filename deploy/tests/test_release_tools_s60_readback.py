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
