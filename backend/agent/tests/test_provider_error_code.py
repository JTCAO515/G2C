"""#2799: a rejected model response leaves the supplier's error code in the worker log, and nothing else of it.

On 2026-12-09 the DashScope account was in arrears; the log said only http_status=400 and the cause had to be found
from another machine. The code alone is read (never the body or its message), on its own audit line, and the same
code on several calls in a row prints one ALERT."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import logging

import httpx
import pytest

from cj_agent import provider
from cj_agent.provider import (
    M4_BASE, M4_MODEL, PROVIDER_CODE_ALERT_AFTER, PROVIDER_CODE_ALERT_EVERY, PROVIDER_ERROR_BODY_BOUND, DashScopeConfig,
    MeteredDashScopeProvider, ProviderUnknown, _M4Rejection, _m4_wire, _provider_code_seen, provider_error_code)
from cj_usage.authorization_budget import AuthorizationBudget

KEY = 'sk-synthetic-not-real'
MESSAGE = 'Access denied, please make sure your account 1234567890 is in good standing.'
ARREARS = dict(error=dict(code='Arrearage', message=MESSAGE, type='Arrearage'), request_id='req-synthetic-1')
ATTEMPT = 'original-answer'
QUESTION = [{'role': 'user', 'content': '北京有什么可看的？'}]


@pytest.fixture(autouse=True)
def fresh_streak():
    provider._provider_code_streak.clear()
    yield
    provider._provider_code_streak.clear()


@pytest.mark.parametrize('body,expected', [
    (ARREARS, 'Arrearage'),                                                    # DashScope compatible mode, DeepSeek
    (dict(code='InvalidApiKey', message=MESSAGE, request_id='r'), 'InvalidApiKey'),   # DashScope native
    (dict(error=dict(code='invalid_request_error', message=MESSAGE), code='Outer'), 'invalid_request_error'),
    (dict(error=dict(code='Throttling.RateQuota', message=MESSAGE)), 'Throttling.RateQuota'),
    (dict(error=dict(message=MESSAGE, type='x')), '-'),
    (dict(error=MESSAGE), '-'),
    (dict(error=dict(code=None), code=None), '-'),
    ([ARREARS], '-'),
    ('Arrearage', '-'),
    (dict(error=dict(code='A' * 65)), '<other>'),
    (dict(error=dict(code='A' * 64)), 'A' * 64),
    (dict(error=dict(code='Access denied')), '<other>'),
    (dict(error=dict(code='欠费')), '<other>'),
    (dict(error=dict(code='Arrearage\nALERT fake')), '<other>'),
    (dict(error=dict(code='9lives')), '<other>'),
    (dict(error=dict(code='')), '<other>'),
    (dict(error=dict(code=400)), '<other>'),
    (dict(error=dict(code=['Arrearage'])), '<other>'),
    # What is shaped like a credential is not a code, whoever put it there (review of #2925).
    (dict(error=dict(code='sk-' + 'a' * 32)), '<other>'),
    (dict(error=dict(code='SK_live_0123456789abcdef')), '<other>'),
    (dict(code='ak-0123456789abcdef'), '<other>'),
    (dict(error=dict(code='InvalidApiKey')), 'InvalidApiKey'),
    (dict(error=dict(code='skill_not_found')), 'skill_not_found'),
])
def test_the_code_alone_and_only_when_it_looks_like_one(body, expected):
    assert provider_error_code(json.dumps(body, ensure_ascii=False).encode()) == expected


@pytest.mark.parametrize('raw', [b'', b'<html>Bad Gateway</html>', b'{"error":', b'\xff\xfe', b'[' * 5000, b'null', b'7'])
def test_a_body_that_is_not_a_json_object_has_no_code(raw):
    assert provider_error_code(raw) == '-'


def rejected(tmp_path, status, content, caplog, *, headers=None):
    budget = AuthorizationBudget(tmp_path, clock=lambda: datetime(2026, 11, 4, tzinfo=timezone.utc))
    model = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, KEY), budget, transport=httpx.MockTransport(
        lambda request: httpx.Response(status, content=content, headers=headers or {'content-type': 'application/json'})))
    with caplog.at_level(logging.INFO), pytest.raises(ProviderUnknown) as raised:
        list(model.invoke(QUESTION, 'Return JSON with the requested answer.', ATTEMPT, receipt={}, guard=lambda: True))
    lines = [record.getMessage() for record in caplog.records if record.name == 'cj_provider.audit']
    return raised.value, lines, budget


def test_a_rejected_call_logs_the_code_on_its_own_line_and_nothing_of_the_body(tmp_path, caplog, capsys):
    error, lines, budget = rejected(tmp_path, 400, json.dumps(ARREARS).encode(), caplog)
    sha = hashlib.sha256(ATTEMPT.encode()).hexdigest()
    # The line everything parses is what it was, to the last field.
    assert lines[0] == (f'M4_MODEL_UNKNOWN attempt_sha256={sha} phase=transport http_status=400 done=False finished=False usage=False '
                        'content_chars=0 tool_count=0 reason=provider_rejected choice_rejection=none finish_reason=unseen '
                        'argument_chars_before_rejection=0')
    assert lines[1:] == [f'M4_MODEL_PROVIDER_CODE attempt_sha256={sha} http_status=400 provider_code=Arrearage']
    # The exception, the journal and the outcome are what they were.
    assert type(error) is ProviderUnknown and error.args == ('M4 model response rejected; billing unknown',)
    assert [row['state'] for row in budget.inspect()] == ['INTENT']
    everything = caplog.text + capsys.readouterr().err + repr(error)
    for secret in ('Access denied', '1234567890', 'good standing', 'req-synthetic-1', KEY):
        assert secret not in everything


@pytest.mark.parametrize('status,content,expected', [
    (401, json.dumps(dict(code='InvalidApiKey', message=MESSAGE)).encode(), 'InvalidApiKey'),
    (429, json.dumps(dict(error=dict(code='Throttling', message=MESSAGE))).encode(), 'Throttling'),
    (502, b'<html>Bad Gateway</html>', '-'),
    (400, json.dumps(dict(error=dict(code='Access denied ' + MESSAGE))).encode(), '<other>'),
    (400, json.dumps(dict(error=dict(code='Arrearage', message='x' * PROVIDER_ERROR_BODY_BOUND))).encode(), '-'),
    (500, b'', '-'),
])
def test_other_rejections(tmp_path, caplog, status, content, expected):
    _, lines, _ = rejected(tmp_path, status, content, caplog)
    assert lines[-1].endswith(f' http_status={status} provider_code={expected}')
    assert 'Access denied' not in caplog.text and 'x' * 200 not in caplog.text


def test_a_call_that_is_not_rejected_by_status_has_no_code_line(tmp_path, caplog):
    # A 200 whose stream is unusable is unknown as before, with no code line.
    _, lines, _ = rejected(tmp_path, 200, b'data: not json\n\n', caplog, headers={'content-type': 'text/event-stream'})
    assert len(lines) == 1 and lines[0].startswith('M4_MODEL_UNKNOWN ') and 'PROVIDER_CODE' not in caplog.text


def test_the_same_code_in_a_row_alerts_at_the_third_and_then_every_fiftieth(capsys):
    def alerts(*codes):
        for code in codes:
            _provider_code_seen(code)
        return capsys.readouterr().err.splitlines()
    assert alerts('Arrearage', 'Arrearage') == []
    assert alerts('Arrearage') == ['ALERT model_provider_Arrearage']
    assert alerts(*['Arrearage'] * (PROVIDER_CODE_ALERT_EVERY - 1)) == []
    assert alerts('Arrearage') == ['ALERT model_provider_Arrearage']
    # Any other outcome ends the run: a success (no code), another code, or something that is not a code.
    for breaker in (None, '-', '<other>', 'Throttling'):
        _provider_code_seen(None)
        assert alerts('Arrearage', 'Arrearage', breaker, 'Arrearage') == []
    assert alerts('Arrearage', 'Arrearage') == ['ALERT model_provider_Arrearage']
    _provider_code_seen(None)
    assert alerts('InvalidApiKey', 'InvalidApiKey', 'InvalidApiKey') == ['ALERT model_provider_InvalidApiKey']
    assert PROVIDER_CODE_ALERT_AFTER == 3


def test_three_rejected_calls_in_a_row_alert_and_a_good_call_between_them_does_not(tmp_path, caplog, capsys):
    for index in range(2):
        rejected(tmp_path / str(index), 400, json.dumps(ARREARS).encode(), caplog)
    assert 'ALERT' not in capsys.readouterr().err
    rejected(tmp_path / 'third', 400, json.dumps(ARREARS).encode(), caplog)
    assert capsys.readouterr().err.splitlines() == ['ALERT model_provider_Arrearage']
    assert list(provider._provider_code_streak.values()) == [['Arrearage', 3]]
    # A call that ends any other way resets it.
    rejected(tmp_path / 'other', 200, b'data: not json\n\n', caplog, headers={'content-type': 'text/event-stream'})
    assert provider._provider_code_streak == {}


def test_each_supplier_is_counted_on_its_own(capsys):
    """Review of #2925: with one count for all, DeepSeek answering between DashScope's rejections kept the arrears
    alert from ever being printed."""
    for _ in range(2):
        _provider_code_seen('Arrearage', 'dashscope')
        _provider_code_seen(None, 'deepseek')
    assert capsys.readouterr().err == ''
    _provider_code_seen('Arrearage', 'dashscope')
    assert capsys.readouterr().err.splitlines() == ['ALERT model_provider_Arrearage']
    # The same supplier answering ends its own count; the other supplier's count is its own.
    _provider_code_seen(None, 'dashscope')
    for _ in range(2):
        _provider_code_seen('Arrearage', 'dashscope')
        _provider_code_seen('insufficient_quota', 'deepseek')
    assert capsys.readouterr().err == ''
    _provider_code_seen('insufficient_quota', 'deepseek')
    assert capsys.readouterr().err.splitlines() == ['ALERT model_provider_insufficient_quota']


def test_an_alert_that_cannot_be_written_changes_nothing_of_the_call(tmp_path, caplog, monkeypatch):
    """Review of #2925: the alert was printed first in the finally block and unguarded; a closed stderr replaced the
    rejection and dropped the M4_MODEL_UNKNOWN line."""
    class Closed:
        def write(self, text):
            raise ValueError('I/O operation on closed file')

        def flush(self):
            raise ValueError('I/O operation on closed file')
    for index in range(2):
        rejected(tmp_path / str(index), 400, json.dumps(ARREARS).encode(), caplog)
    caplog.clear()
    monkeypatch.setattr(provider.sys, 'stderr', Closed())
    error, lines, budget = rejected(tmp_path / 'third', 400, json.dumps(ARREARS).encode(), caplog)
    assert type(error) is ProviderUnknown and error.args == ('M4 model response rejected; billing unknown',)
    assert [line.split()[0] for line in lines] == ['M4_MODEL_UNKNOWN', 'M4_MODEL_PROVIDER_CODE']
    assert [row['state'] for row in budget.inspect()] == ['INTENT']


def test_the_configured_key_is_never_logged_as_a_code(tmp_path, caplog, capsys):
    """Whatever form the installed key has, a supplier echoing it where the code belongs gets `<other>`."""
    assert provider_error_code(json.dumps(dict(error=dict(code=KEY))).encode()) in (KEY, '<other>')
    # ...nor its body without the prefix, nor a long piece of it, nor either in another letter case or inside more.
    body = KEY.split('-', 1)[1]
    long_key = 'dsk-' + 'Abc0123456789defXYZ' * 2
    for key, code in ((KEY, body), (KEY, body.upper()), (KEY, 'Bad.' + KEY), (KEY, 'x' + body + 'y'),
                      (long_key, long_key[4:24]), (long_key, long_key.upper()), (long_key, 'E.' + long_key[10:30].lower())):
        assert provider._carries_key(code, key), (key, code)
    for key, code in ((KEY, 'Arrearage'), (KEY, 'InvalidApiKey'), (long_key, 'Throttling.RateQuota'), ('', 'Arrearage'),
                      (None, 'Arrearage'), ('k', 'invalid_api_key'), ('sk-ab', 'ab_not_found')):
        assert not provider._carries_key(code, key), (key, code)
    for _ in range(3):
        error, lines, _ = rejected(tmp_path / str(_), 401, json.dumps(dict(error=dict(code=KEY, message=MESSAGE))).encode(), caplog)
    assert lines[-1].endswith('http_status=401 provider_code=<other>')
    assert KEY not in caplog.text + capsys.readouterr().err + repr(error)


class Reader:
    def __init__(self, *chunks, hang=False, stall=0.0):
        self.chunks, self.hang, self.stall = list(chunks), hang, stall

    async def read(self, size):
        if self.chunks:
            return self.chunks.pop(0)
        if self.stall:
            import time
            time.sleep(self.stall)  # the event loop itself is held, as under load: no timer fires meanwhile
        if self.hang:
            await asyncio.sleep(3600)
        return b''


class Writer:
    def __init__(self):
        self.transport = self
        self.aborted = False

    def write(self, data):
        pass

    async def drain(self):
        pass

    def abort(self):
        self.aborted = True


def wire(monkeypatch, *chunks, hang=False, timeout_seconds=30.0, stall=0.0):
    """Drive the real socket path against a canned HTTP response."""
    writer = Writer()

    async def connect(host, port, **options):
        return Reader(*chunks, hang=hang, stall=stall), writer
    monkeypatch.setattr(asyncio, 'open_connection', connect)
    observation = {}

    async def drain():
        async for _ in _m4_wire(DashScopeConfig(M4_BASE, M4_MODEL, KEY, timeout_seconds=timeout_seconds), b'{}', lambda: True, observation):
            pass
    with pytest.raises(_M4Rejection) as raised:
        asyncio.run(drain())
    assert writer.aborted
    return raised.value, observation


def http(status, body, *, length=True):
    head = f'HTTP/1.1 {status} Rejected\r\nContent-Type: application/json\r\n'
    head += f'Content-Length: {len(body)}\r\n\r\n' if length else 'Connection: close\r\n\r\n'
    return head.encode() + body


def test_the_real_wire_reads_the_code_of_a_rejected_response(monkeypatch):
    body = json.dumps(ARREARS).encode()
    for chunks in ((http(400, body),), (http(400, body)[:60], http(400, body)[60:]), (http(400, body, length=False),)):
        error, observation = wire(monkeypatch, *chunks)
        assert (error.reason, error.args) == ('wire_status', ('M4 model response rejected; billing unknown',))
        assert (observation['http_status'], observation['provider_code']) == (400, 'Arrearage')


def test_the_real_wire_keeps_its_rejection_whatever_the_body_does(monkeypatch):
    monkeypatch.setattr(provider, 'PROVIDER_ERROR_BODY_SECONDS', 0.05)
    big = json.dumps(dict(error=dict(code='Arrearage', message='x' * (PROVIDER_ERROR_BODY_BOUND + 1)))).encode()
    cases = (
        ((http(400, big),), False),                                        # larger than the bound
        ((http(400, json.dumps(ARREARS).encode())[:80],), True),           # the body never arrives
        ((http(400, json.dumps(ARREARS).encode())[:80],), False),          # the connection closes mid-body
        ((b'HTTP/1.1 502 Bad Gateway\r\nContent-Length: 4\r\n\r\noops',), False),
    )
    for chunks, hang in cases:
        error, observation = wire(monkeypatch, *chunks, hang=hang)
        assert error.reason == 'wire_status', (chunks[0][:20], hang)
        assert observation['provider_code'] == '-'


def test_the_real_wire_does_not_wait_past_the_calls_own_deadline(monkeypatch):
    # Almost no time left when the rejection arrives: the body is not read at all and the reason is still the status.
    error, observation = wire(monkeypatch, http(400, json.dumps(ARREARS).encode())[:80], hang=True, timeout_seconds=0.04)
    assert error.reason in ('wire_status', 'wire_timeout')
    assert observation.get('provider_code', '-') == '-'


def test_reading_the_body_stops_at_the_calls_own_deadline_and_the_rejection_stands(monkeypatch):
    """Review of #2925: a deadline shorter than the body window, with a body that never finishes. The read ends
    before the deadline (not after PROVIDER_ERROR_BODY_SECONDS), and what is raised is still the status rejection."""
    import time
    assert provider.PROVIDER_ERROR_BODY_SECONDS > 0.5
    started = time.monotonic()
    error, observation = wire(monkeypatch, http(400, json.dumps(ARREARS).encode())[:80], hang=True, timeout_seconds=0.5)
    elapsed = time.monotonic() - started
    assert error.reason == 'wire_status'
    assert observation['provider_code'] == '-'
    # Cut by the call's deadline (0.5 s), not by the body window: well under the window, with room for a slow machine.
    assert elapsed < 1.0 < provider.PROVIDER_ERROR_BODY_SECONDS, elapsed


def test_a_read_carried_past_the_deadline_is_still_the_rejection_it_was(monkeypatch):
    """Review of #2925: with the event loop held while the body is read, the call's deadline passes before the body
    window can end the read, and the timeout took the place of the status rejection (wire_timeout for wire_status)."""
    for stall in (0.15, 0.7):
        error, observation = wire(monkeypatch, http(400, json.dumps(ARREARS).encode())[:80], hang=True,
                                  timeout_seconds=0.5, stall=stall)
        assert (error.reason, error.args) == ('wire_status', ('M4 model response rejected; billing unknown',)), stall
        assert observation['http_status'] == 400 and observation.get('provider_code', '-') == '-'
    # A deadline that passes before any status is seen is the timeout it always was.
    writer_only = wire(monkeypatch, b'HTTP/1.1 4', hang=True, timeout_seconds=0.2)
    assert writer_only[0].reason == 'wire_timeout'


def test_an_accepted_response_is_read_as_before(monkeypatch):
    sse = b'data: {"id":"x"}\n\ndata: [DONE]\n\n'
    head = b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: ' + str(len(sse)).encode() + b'\r\n\r\n'
    writer = Writer()

    async def connect(host, port, **options):
        return Reader(head + sse), writer
    monkeypatch.setattr(asyncio, 'open_connection', connect)
    observation = {}

    async def drain():
        return [chunk async for chunk in _m4_wire(DashScopeConfig(M4_BASE, M4_MODEL, KEY), b'{}', lambda: True, observation)]
    chunks = asyncio.run(drain())
    assert b''.join(chunk for chunk in chunks if isinstance(chunk, bytes)) == sse
    assert observation['http_status'] == 200 and 'provider_code' not in observation
