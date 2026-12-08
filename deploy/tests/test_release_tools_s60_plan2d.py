"""#2510: s60 plan2d asks for a start date one week ahead in Beijing time and passes only when the v2 trip reads back.

The fixed 「12月5日」 became next year's date once that day had passed and the intake refused the model's date
(Hong Kong 12-07, LIO_INTAKE_REJECTED code=date_notation). plan2d is the read-back for CJ_LIO_FIXED_PARTIAL_SAVE=all.
"""
import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import pytest

SOURCE = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/s60-lio-smoke.py').read_text()
TRIP = dict(trip_id='trip-secret-id', state='saved', title='北京两日')


def program():
    tree = ast.parse(SOURCE)
    assign = next(node for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == 'PROGRAM')
    return assign.value.value


def plan2d_with(history, row=None, *, capsys, now=None):
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    module = ast.Module(body=[functions['keys'], functions['plan2d']], type_ignores=[])
    sent, calls = [], []
    row = row or dict(status='completed', answer='好的', trip=dict(TRIP), failure=None)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return (now or datetime.now(timezone.utc)).astimezone(tz)

    def send(text, conversation, v=2):
        sent.append((text, conversation, v))
        return dict(conversation_id='c1', message_id='m1')

    def get(route, query):
        calls.append((route, query))
        return history

    namespace = dict(json=json, datetime=Clock, timezone=timezone, send=send,
                     settle=lambda conversation, message, v=2: row, get=get)
    exec(compile(module, 's60-plan2d', 'exec'), namespace)
    code = None
    try:
        namespace['plan2d']()
    except SystemExit as error:
        code = error.code
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    return code, lines, sent, calls


def history(**extra):
    return dict(version='LIO-trip-history.2', conversation_id='c1', history=[], undo_target=None, next_before=None,
                current=dict(trip_id='trip-secret-id', title='北京两日',   # lio_trip_cards._card (v2, not rich)
                             days=[dict(date='2026-12-15', items=[]), dict(date='2026-12-16', items=[])]), **extra)


@pytest.mark.parametrize('now,expected', [
    (datetime(2026, 12, 7, 20, 58, tzinfo=timezone.utc), '12月15日'),     # 12-08 04:58 in Beijing: one week ahead
    (datetime(2026, 12, 7, 15, 59, tzinfo=timezone.utc), '12月14日'),     # still 12-07 in Beijing
    (datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc), '1月4日'),       # across the year end, a future date
])
def test_plan2d_names_a_start_one_week_ahead_in_beijing_time(now, expected, capsys):
    code, _, sent, _ = plan2d_with(history(), capsys=capsys, now=now)
    assert code is None
    (text, conversation, version), = sent
    assert (conversation, version) == (None, 2)
    assert text == '帮我规划一个北京2天的行程，' + expected + '出发，1个人：第一天故宫和景山，第二天颐和园。'


def test_plan2d_passes_when_the_saved_trip_reads_back_on_v2(capsys):
    code, lines, _, calls = plan2d_with(history(), capsys=capsys)
    assert code is None
    assert calls == [('/v2/lio/trip', dict(conversation_id='c1'))]
    assert lines[-1] == dict(kind='trip_save', status='PASS', trip_saved=True, trip_read=True, version='LIO-trip-history.2',
                             current=['days', 'title', 'trip_id'], same_trip=True, days=2, sights=0)
    assert 'trip-secret-id' not in json.dumps(lines) and '北京两日' not in json.dumps(lines)   # structure only


def other_trip():
    value = history()
    value['current'] = dict(value['current'], trip_id='another-trip')
    return value


def no_days():
    value = history()
    value['current'] = dict(value['current'], days=[])
    return value


@pytest.mark.parametrize('reply', [None, {}, [], dict(history(), current=None), dict(history(), version='LIO-trip-history.1'),
                                   dict(history(), version='LIO-trip-history.3'), other_trip(), no_days()])
def test_plan2d_fails_when_the_trip_does_not_read_back(reply, capsys):
    code, lines, _, _ = plan2d_with(reply, capsys=capsys)
    assert code == 3
    assert lines[-1]['status'] == 'FAIL' and lines[-1]['trip_saved'] is True and lines[-1]['trip_read'] is False


@pytest.mark.parametrize('row', [dict(status='completed', answer='请问固定安排的时间？', trip=None, failure=None),
                                 dict(status='failed', answer='', trip=dict(TRIP), failure='x')])
def test_plan2d_does_not_read_back_an_unsaved_plan(row, capsys):
    code, lines, _, calls = plan2d_with(history(), row, capsys=capsys)
    assert code == 3 and calls == []
    assert lines[-1] == dict(kind='trip_save', status='FAIL', trip_saved=False, trip_read=False, version=None,
                             current='NoneType', same_trip=False, days=None, sights=0)
    assert re.fullmatch(r'\d+', str(lines[0]['answer_chars']))


def test_plan2d_counts_the_asked_sights_on_the_card_without_naming_them(capsys):
    value = history()
    value['current']['days'] = [
        dict(date='2026-12-15', items=[dict(item_id='a', label='故宫博物院', start_time=None, end_time=None, fixed=True),
                                       dict(item_id='b', label='故宫午餐', start_time=None, end_time=None, fixed=False)]),
        dict(date='2026-12-16', items=[dict(item_id='c', label='颐和园', start_time='09:00', end_time=None, fixed=True),
                                       'not an item', dict(item_id='d', label=None)]),
        dict(date=None, items=None), 'not a day']
    code, lines, _, _ = plan2d_with(value, capsys=capsys)
    assert code is None and lines[-1]['status'] == 'PASS' and lines[-1]['sights'] == 2   # 故宫 once, 颐和园; 景山 missing
    printed = ''.join(json.dumps(line, ensure_ascii=False) for line in lines)
    assert not [name for name in ('故宫', '颐和园', '景山') if name in printed]   # counts only, never labels
