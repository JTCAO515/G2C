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
    assert "'plan3plain','status','memplan','memused')" in SOURCE and 'compact(dict(feature=feature,ends_at=envelope[\'ends_at\'],**extra,**grant))' in SOURCE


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


# s-step68 step 2 (api: CJ_LIO_ANSWER_RICH=on, automatic save off; switch retired in #2657 batch 1): richpre before the switch, richpost after it.
# pre keeps only the sha256 and length of @88's v2 timeline read without accepts; post reads it again and compares the bytes.
# Both phases check the accepts answers (rich.1 200; rich.2, a comma list and a repeated parameter 400) and that the rich.1
# page carries no trip_receipt key anywhere.
from hashlib import sha256
from urllib.parse import urlencode
from uuid import uuid4

RICH1 = 'LIO-answer-rich.1'
ANSWER = '秘密回答正文'
ROW = dict(message_id='m1', status='completed', text='外国游客怎么用支付宝', answer=ANSWER, sources=[])
QUERIES = ['?accepts=LIO-answer-rich.1', '?accepts=LIO-answer-rich.2', '?accepts=LIO-answer-followups.1%2CLIO-answer-rich.1',
           '?accepts=LIO-answer-rich.1&accepts=LIO-answer-rich.1']


def page(rows):
    return json.dumps(dict(version='LIO-timeline.2', conversation_id=OWN, messages=rows, next_before=None),
                      ensure_ascii=False).encode()


def rich_with(capsys, phase, plain, *, codes=None, rich_page=None, expect=None, slept=None):
    import types
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    calls, sent = [], []
    plain = list(plain)
    slept = [] if slept is None else slept
    codes = dict({QUERIES[0]: 200}, **(codes or {}))

    def timeline_raw(query):
        calls.append(query)
        if query == '':
            item = plain.pop(0) if len(plain) > 1 else plain[0]   # the last read repeats
            return item if isinstance(item, tuple) else (200, item)
        code = codes.get(query, 400)
        return code, (rich_page if rich_page is not None else page([dict(ROW)])) if code == 200 else b''

    def post(route, body):
        sent.append((route, body))
        return dict(version='LIO-message-receipt.2', conversation_id=OWN, message_id=body['message_id'])

    namespace = dict(json=json, sha256=sha256, urlencode=urlencode, uuid4=uuid4, timeline_raw=timeline_raw, post=post,
                     time=types.SimpleNamespace(sleep=slept.append),
                     settle=lambda conversation, message, v=2: sent.append(('settle', conversation, message, v)) or dict(ROW),
                     packet=dict(credential='bearer-secret', **({} if expect is None else dict(expect=expect))))
    exec(compile(ast.Module(body=[functions['has_key'], functions['rich']], type_ignores=[]), 's60-rich', 'exec'), namespace)
    code = None
    try:
        namespace['rich'](phase)
    except SystemExit as exit_:
        code = exit_.code
    out = capsys.readouterr().out
    assert ANSWER not in out and 'bearer-secret' not in out and OWN not in out and 'cccc' not in out
    return code, [json.loads(line) for line in out.splitlines()], calls, sent


def test_richpre_seeds_the_empty_default_conversation_once_and_keeps_only_the_digest(capsys):
    full = page([dict(ROW)])
    slept = []
    code, rows, calls, sent = rich_with(capsys, 'pre', [page([]), full, full], slept=slept)
    assert code is None and rows[-1] == dict(kind='rich_pre', status='PASS', seeded=True, stable=True, rows=1,
                                             rows_with_memory=0, sha256=sha256(full).hexdigest(), bytes=len(full))
    assert slept == [15]
    # one ordinary question to the default conversation: neither conversation field, then wait for it to settle
    (route, body), settled = sent
    assert route == '/v2/lio/messages' and set(body) == {'version', 'message_id', 'text', 'locale'}
    assert body['version'] == 'LIO-message.2' and settled == ('settle', OWN, body['message_id'], 2)
    assert calls == ['', '', ''] + QUERIES
    assert dict(kind='rich_accepts', status='PASS', codes={'rich.1': 200, 'rich.2': 400, 'comma': 400, 'repeated': 400}) in rows
    assert dict(kind='rich_receipt', status='PASS', trip_receipt=False, rows_with_rich=0) in rows


def test_richpre_does_not_send_when_the_default_conversation_already_has_rows(capsys):
    full = page([dict(ROW), dict(ROW, message_id='m2', status='failed', answer=None)])
    code, rows, calls, sent = rich_with(capsys, 'pre', [full])
    assert code is None and sent == [] and calls == ['', ''] + QUERIES
    assert rows[-1] == dict(kind='rich_pre', status='PASS', seeded=False, stable=True, rows=2, rows_with_memory=0,
                            sha256=sha256(full).hexdigest(), bytes=len(full))


@pytest.mark.parametrize('plain', [
    [page([dict(ROW, status='answering')])], [page([dict(ROW, status='sending')])], [page([]), page([])],
    [(400, b'')], [(503, b'')], [(200, b'[]')]])
def test_richpre_fails_without_a_settled_row_to_compare(capsys, plain):
    code, rows, _, _ = rich_with(capsys, 'pre', plain)
    assert code == 3 and rows[-1]['kind'] == 'rich_pre' and rows[-1]['status'] == 'FAIL'


@pytest.mark.parametrize('codes', [{QUERIES[0]: 400}, {QUERIES[1]: 200}, {QUERIES[2]: 200}, {QUERIES[3]: 200}, {QUERIES[1]: 500}])
@pytest.mark.parametrize('phase', ['pre', 'post'])
def test_rich_fails_unless_rich1_is_200_and_the_other_three_are_400(capsys, codes, phase):
    full = page([dict(ROW)])
    expect = dict(sha256=sha256(full).hexdigest(), bytes=len(full))
    code, rows, _, _ = rich_with(capsys, phase, [full], codes=codes, expect=expect)
    assert code == 3 and rows[-1]['status'] == 'FAIL'
    assert next(row for row in rows if row['kind'] == 'rich_accepts')['status'] == 'FAIL'


@pytest.mark.parametrize('rich', [
    dict(version=RICH1, trip_receipt=dict(state='saved')),
    dict(version=RICH1, cards=[dict(kind='x', data=dict(trip_receipt=None))])])
@pytest.mark.parametrize('phase', ['pre', 'post'])
def test_rich_fails_when_the_rich1_page_carries_trip_receipt_anywhere(capsys, rich, phase):
    full = page([dict(ROW)])
    expect = dict(sha256=sha256(full).hexdigest(), bytes=len(full))
    code, rows, _, _ = rich_with(capsys, phase, [full], rich_page=page([dict(ROW, rich=rich)]), expect=expect)
    assert code == 3 and rows[-1]['status'] == 'FAIL'
    assert dict(kind='rich_receipt', status='FAIL', trip_receipt=True, rows_with_rich=1) in rows


def test_rich_does_not_mistake_the_words_in_an_answer_for_the_key(capsys):
    full = page([dict(ROW)])
    code, rows, _, _ = rich_with(capsys, 'pre', [full], rich_page=page([dict(ROW, answer='trip_receipt 是字段名')]))
    assert code is None and rows[-1]['status'] == 'PASS'


def test_richpost_passes_on_the_same_bytes_with_rich_on_and_sends_nothing(capsys):
    full = page([dict(ROW)])
    rich_page = page([dict(ROW, rich=dict(version=RICH1, entities=[dict(id='e1')]))])
    slept = []
    code, rows, calls, sent = rich_with(capsys, 'post', [full], rich_page=rich_page, slept=slept,
                                        expect=dict(sha256=sha256(full).hexdigest(), bytes=len(full)))
    assert code is None and sent == [] and calls == [''] + QUERIES and slept == []
    assert rows[-1] == dict(kind='rich_post', status='PASS', same_bytes=True, rows=1, rows_with_memory=0,
                            sha256=sha256(full).hexdigest(), bytes=len(full))
    assert dict(kind='rich_receipt', status='PASS', trip_receipt=False, rows_with_rich=1) in rows


@pytest.mark.parametrize('after', [
    page([dict(ROW, answer='秘密回答正文。')]), page([dict(ROW, answer='秘密回答正文', followups=dict(chips=[]))]),
    page([dict(ROW, answer='秘密回答正X')])])
def test_richpost_fails_when_one_byte_differs(capsys, after):
    before = page([dict(ROW)])
    code, rows, _, _ = rich_with(capsys, 'post', [after], expect=dict(sha256=sha256(before).hexdigest(), bytes=len(before)))
    assert code == 3 and rows[-1]['kind'] == 'rich_post' and rows[-1]['status'] == 'FAIL' and rows[-1]['same_bytes'] is False


@pytest.mark.parametrize('second', [page([dict(ROW, memory=dict(tags=[dict(id='t1')]))]), (503, b'')])
def test_richpre_fails_when_a_second_read_15_seconds_later_differs(capsys, second):
    # the memory jobs may still be writing a row's `memory` part just after the answer settled
    code, rows, _, _ = rich_with(capsys, 'pre', [page([dict(ROW)]), second])
    assert code == 3 and rows[-1]['kind'] == 'rich_pre' and rows[-1]['status'] == 'FAIL' and rows[-1]['stable'] is False


def test_rich_counts_rows_that_carry_memory_without_printing_it(capsys):
    full = page([dict(ROW, memory=dict(tags=[dict(id='secret-tag')])), dict(ROW, message_id='m2')])
    code, rows, _, _ = rich_with(capsys, 'pre', [full])
    assert code is None and rows[-1]['rows_with_memory'] == 1 and 'secret-tag' not in json.dumps(rows)


def test_richpost_never_sends_even_when_the_default_conversation_is_empty(capsys):
    empty = page([])
    code, rows, _, sent = rich_with(capsys, 'post', [empty], expect=dict(sha256=sha256(b'x').hexdigest(), bytes=1))
    assert sent == [] and code == 3 and rows[-1]['status'] == 'FAIL'


def test_richpost_fails_when_the_plain_read_is_not_200(capsys):
    code, rows, _, _ = rich_with(capsys, 'post', [(503, b'')], expect=dict(sha256=sha256(b'').hexdigest(), bytes=0))
    assert code == 3 and rows[-1]['status'] == 'FAIL'


def test_timeline_raw_returns_the_exact_bytes_and_every_status_without_following_redirects(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import deploy.hk.server_smoke as server_smoke
    from deploy.hk.server_smoke import SmokeResult
    seen = []
    body = '{"b": "字节",  "a": 1}'.encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get('Authorization')))
            code = 200 if self.path.endswith('ok') else 302 if self.path.endswith('moved') else 400
            self.send_response(code)
            if code == 302:
                self.send_header('Location', '/v2/lio/timeline?ok')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(server_smoke, 'ORIGIN', 'http://127.0.0.1:%d' % server.server_port)
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    namespace = dict(left=lambda: 500, packet=dict(credential='bearer-secret'), SmokeResult=SmokeResult)
    exec(compile(ast.Module(body=[functions['timeline_raw']], type_ignores=[]), 's60-raw', 'exec'), namespace)
    try:
        assert namespace['timeline_raw']('?ok') == (200, body)
        assert namespace['timeline_raw']('?bad') == (400, b'')
        assert namespace['timeline_raw']('?moved') == (302, b'')
    finally:
        server.shutdown()
    assert seen == [(f'/v2/lio/timeline?{q}', 'Bearer bearer-secret') for q in ('ok', 'bad', 'moved')]
    monkeypatch.setattr(server_smoke, 'ORIGIN', 'http://127.0.0.1:%d' % server.server_port)
    server.server_close()
    with pytest.raises(SmokeResult):
        namespace['timeline_raw']('?ok')


def test_timeline_raw_turns_a_short_body_into_a_transport_failure(monkeypatch):
    import socket
    import threading
    import deploy.hk.server_smoke as server_smoke
    from deploy.hk.server_smoke import SmokeResult
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)

    def serve():
        connection, _ = listener.accept()
        connection.recv(65536)
        connection.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nshort')
        connection.close()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(server_smoke, 'ORIGIN', 'http://127.0.0.1:%d' % listener.getsockname()[1])
    functions = {node.name: node for node in ast.parse(program()).body if isinstance(node, ast.FunctionDef)}
    namespace = dict(left=lambda: 500, packet=dict(credential='bearer-secret'), SmokeResult=SmokeResult)
    exec(compile(ast.Module(body=[functions['timeline_raw']], type_ignores=[]), 's60-raw', 'exec'), namespace)
    try:
        with pytest.raises(SmokeResult):
            namespace['timeline_raw']('')
    finally:
        listener.close()


def smoke_module():
    import runpy
    return runpy.run_path(str(Path(__file__).resolve().parents[2] / 'deploy/release-tools/s60-lio-smoke.py'))


def test_richpost_takes_the_digest_only_from_a_passing_richpre_evidence_file():
    digest = smoke_module()['pre_digest']
    good = dict(kind='rich_pre', status='PASS', seeded=False, rows=1, sha256='a' * 64, bytes=120)
    lines = [json.dumps(dict(kind='rich_accepts', status='PASS')), json.dumps(good)]
    assert digest(('\n'.join(lines) + '\n').encode()) == dict(sha256='a' * 64, bytes=120)
    for bad in (dict(good, status='FAIL'), dict(good, kind='rich_post'), dict(good, sha256='A' * 64), dict(good, sha256='a' * 63),
                dict(good, bytes=0), dict(good, bytes='120'), dict(good, bytes=True)):
        with pytest.raises((KeyError, ValueError)):
            digest((json.dumps(bad) + '\n').encode())
    with pytest.raises((KeyError, ValueError, IndexError)):
        digest(b'')


def test_pre_digest_does_not_rest_on_assert_statements():
    tree = ast.parse(SOURCE)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'pre_digest')
    assert not any(isinstance(node, ast.Assert) for node in ast.walk(function))   # python -O would drop them


def test_richpost_reads_the_last_richpre_attempt_of_the_run(tmp_path):
    latest = smoke_module()['latest_pre']
    run = 'b-smoke-20261118-76'
    with pytest.raises(ValueError):
        latest(tmp_path, run)
    for name in ('richpre', 'richpre3', 'richpre2'):
        (tmp_path / (run + '-s60lio12-' + name + '.stdout')).write_bytes(b'')
    (tmp_path / ('b-smoke-20261118-77-s60lio12-richpre5.stdout')).write_bytes(b'')   # another run
    assert latest(tmp_path, run) == tmp_path / (run + '-s60lio12-richpre3.stdout')


def test_rich_modes_take_no_argument_and_keep_the_pinned_checks():
    assert "rich=feature if re.fullmatch(r'rich(pre|post)[2-5]?',feature) else None" in SOURCE
    assert "if rich:feature=rich" in SOURCE
    assert "if feature.startswith('richpost'):extra['expect']=pre_digest(private(latest_pre(STATE,run)))" in SOURCE
    assert "richpre=lambda:rich('pre'),richpost=lambda:rich('post')" in SOURCE
    assert "if feature.startswith('rich'):feature=feature.rstrip('2345')" in SOURCE
    readme = (Path(__file__).resolve().parents[2] / 'deploy/release-tools/README.md').read_text()
    assert '`s60-lio-smoke.py $R richpre`' in readme and '`s60-lio-smoke.py $R richpost`' in readme
    assert '`richpost2`' in readme


def test_richpost_refuses_when_the_last_richpre_attempt_left_no_output(tmp_path):
    # an attempt whose ssh died before its stdout was saved must not fall back to an earlier pre
    latest = smoke_module()['latest_pre']
    run = 'b-smoke-20261118-76'
    (tmp_path / (run + '-s60lio12-richpre.stdout')).write_bytes(b'')
    (tmp_path / (run + '-s60lio12-richpre2-intent.json')).write_bytes(b'{}')
    with pytest.raises(ValueError):
        latest(tmp_path, run)
    (tmp_path / (run + '-s60lio12-richpre2.stdout')).write_bytes(b'')
    assert latest(tmp_path, run) == tmp_path / (run + '-s60lio12-richpre2.stdout')


def test_richpre_is_refused_once_any_richpost_of_the_run_exists(tmp_path):
    # a pre after a post would read bytes from after the switch, and post would then compare after with after
    no_pre_after_post = smoke_module()['no_pre_after_post']
    run = 'b-smoke-20261118-76'
    no_pre_after_post(tmp_path, run)
    (tmp_path / ('b-smoke-20261118-77-s60lio12-richpost.stdout')).write_bytes(b'')   # another run
    no_pre_after_post(tmp_path, run)
    (tmp_path / (run + '-s60lio12-richpost2-intent.json')).write_bytes(b'{}')
    with pytest.raises(ValueError):
        no_pre_after_post(tmp_path, run)


def test_main_checks_the_pre_post_order_before_logging_in():
    assert "if feature.startswith('richpre'):no_pre_after_post(STATE,run)" in SOURCE
    assert SOURCE.index("no_pre_after_post(STATE,run)") < SOURCE.index("grant=login(")
    assert SOURCE.index("pre_digest(private(latest_pre(STATE,run)))") < SOURCE.index("grant=login(")
