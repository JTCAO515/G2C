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
