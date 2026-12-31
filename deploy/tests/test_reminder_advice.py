"""A-7 #2851: model-written closing advice on trip reminder cards. The worker writes and caches it, the api only reads
the cache. No network, no key: the model is a stub and the journal is a temporary file."""
import asyncio
from contextlib import contextmanager
from datetime import datetime
import io
import json
from pathlib import Path
import shutil
import socket
import tempfile
import threading
import time
from http.client import HTTPConnection
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from cj_api import lio_reminder_text as worker
from cj_feasibility import reminder_text as rt, reminder_text_writer as writer
from cj_trip import local_reminder_read as read
from cj_usage import reminder_budget
from cj_usage.authorization_budget import AuthorizationBudget, CNY_SCALE, authorization_usage
from cj_usage.metered_exit import BudgetUnknown
from deploy.hk import configuration, hot_switches, reminder_advice_relay as relay
from scripts.m4_budget_transfer import attempts

ROOT = Path(__file__).resolve().parents[2]
CARDS = {c['id']: c for c in json.loads((ROOT / 'eval/callsites/reminder_text_cases.v1.json').read_text('utf-8'))['cases']}
CARD = CARDS['closed-1-zh']
NOW = datetime.fromisoformat(CARD['now'])
LEDGER_NOW = datetime.fromisoformat('2026-11-26T10:00:00+08:00')  # inside the Mac test journal's own window
GOOD = '请以官方为准。'
ON = {'CJ_LIO_TRIP_REMINDER_TEXT': '1', 'CJ_LIO_TRIP_REMINDER_MODEL': '1'}


def item(card=CARD):
    return (card['record'], card['language'], card['name'])


class Model:
    def __init__(self, advice=GOOD, error=None):
        self.advice, self.error, self.requests = advice, error, []

    def generate(self, request, reserve):
        reserve()
        self.requests.append(request)
        if self.error:
            raise self.error
        return f'id-{len(self.requests)}', dict(prompt_tokens=300, completion_tokens=20, total_tokens=320), json.dumps(
            {'advice': self.advice}, ensure_ascii=False)


@pytest.fixture
def budget(tmp_path):
    return reminder_budget.ReminderBudget(
        AuthorizationBudget(tmp_path / 'journal', clock=lambda: LEDGER_NOW))


def service(tmp_path, budget, model, clock=lambda: 0.0):
    return worker.ReminderAdvice(worker.AdviceCache(tmp_path / 'advice.sqlite'), model, budget, read.known_names,
                                 clock=clock, now=lambda: NOW)


def rows(budget):
    with budget.authorization.connect() as db:
        return db.execute("SELECT id,state,receipt FROM attempt WHERE id GLOB 'reminder.1:*'").fetchall()


# --- the worker ---

def test_same_facts_different_names_share_one_call_and_one_ledger_row(tmp_path, budget):
    model = Model()
    subject = service(tmp_path, budget, model)
    record, language, name = item()
    other = record, language, 'Different stop'
    assert worker.card_key(*other) == worker.card_key(*item()) == worker.card_key(record, language, None)
    assert subject.lookup([item(), other]) == [None, None]
    assert not subject.work_once() and not rows(budget)
    subject.enqueue([item(), other])
    assert subject.work_once() and not subject.work_once()
    assert subject.lookup([other, item()]) == [GOOD, GOOD]
    subject.enqueue([other])
    assert not subject.work_once()
    assert len(model.requests) == len(rows(budget)) == 1
    attempt, state, _ = rows(budget)[0]
    assert state == 'RECEIVED'
    assert attempt.endswith(':' + worker.card_key(record, language, None))
    assert json.loads(model.requests[0]['messages'][0]['content'])['item_name'] is None


def test_private_relay_cannot_enqueue_on_a_cache_read(tmp_path, budget):
    model = Model()
    subject = service(tmp_path, budget, model)
    cards = [list(item())]
    assert json.loads(relay.answer(framed(cards), subject)) == [None]
    assert not subject.work_once() and not rows(budget)
    for invalid in [{'enqueue': cards, 'extra': True}, {'enqueue': []}, {'enqueue': [['x']]}]:
        assert relay.answer(framed(invalid), subject) is None
    assert not subject.work_once() and not rows(budget)
    assert json.loads(relay.answer(framed({'enqueue': cards}), subject)) == [None]
    assert subject.work_once() and len(model.requests) == len(rows(budget)) == 1


def test_a_miss_answers_nothing_and_the_next_read_finds_the_written_advice(tmp_path, budget):
    model = Model()
    subject = service(tmp_path, budget, model)
    assert subject.lookup([item()]) == [None] and not model.requests  # no model call inside a lookup
    assert not subject.work_once()
    subject.enqueue([item()])
    assert subject.work_once() is True and len(model.requests) == 1
    assert subject.lookup([item()]) == [GOOD]
    assert subject.work_once() is False and len(model.requests) == 1


@pytest.mark.parametrize('advice', ['已经帮你改到周二了。', '改去南锣鼓巷看看。', '等到早晨再走。', '点右上角的退票按钮。'])
def test_words_the_check_refuses_are_paid_for_once_and_never_kept(tmp_path, budget, advice):
    model = Model(advice)
    subject = service(tmp_path, budget, model)
    subject.enqueue([item()])
    subject.work_once()
    assert subject.lookup([item()]) == [None]
    assert subject.work_once() is False and len(model.requests) == 1


@pytest.mark.parametrize('error', [OSError('timed out'), ValueError('unusable reply')])
def test_a_failed_call_stays_reserved_and_is_not_retried(tmp_path, budget, error):
    model = Model(error=error)
    subject = service(tmp_path, budget, model)
    subject.enqueue([item()])
    subject.work_once()
    assert [state for _, state, _ in rows(budget)] == ['INTENT']
    assert subject.lookup([item()]) == [None]
    subject.enqueue([item()])
    assert subject.work_once() is False


def card_on_day(n):
    # Distinct paid calls must differ in a fact the supplier sees, not just the local label.
    record = CARD['record']
    return (dict(record, facts=dict(record['facts'], visit_day=f'2026-12-{n + 1:02d}')), CARD['language'], CARD['name'])


def test_a_supplier_that_keeps_failing_stops_the_calls(tmp_path, budget, capsys):
    model, ticks = Model(error=ValueError('unusable reply')), [0.0]
    subject = service(tmp_path, budget, model, clock=lambda: ticks[0])
    subject.enqueue([card_on_day(n) for n in range(8)])
    while subject.work_once():
        pass
    assert len(model.requests) == worker.FAILURES_TO_PAUSE == len(rows(budget))
    assert 'ALERT reminder_advice_supplier_failing error_type=ValueError' in capsys.readouterr().err
    subject.enqueue([card_on_day(20)])
    ticks[0] = worker.FAILURE_PAUSE_SECONDS - 1
    assert subject.work_once() is False
    ticks[0] = worker.FAILURE_PAUSE_SECONDS + 1
    assert subject.work_once() is True and len(model.requests) == worker.FAILURES_TO_PAUSE + 1


def test_a_reply_that_arrives_resets_the_failure_count(tmp_path, budget):
    model = Model()
    subject = service(tmp_path, budget, model)
    for n, error in enumerate([ValueError(), ValueError(), None, ValueError(), ValueError()]):
        model.error = error
        subject.enqueue([card_on_day(n)])
        assert subject.work_once() is True
    assert len(model.requests) == 5


def test_nothing_is_sent_when_the_ledger_refuses_and_the_worker_pauses(tmp_path, budget, monkeypatch):
    monkeypatch.setattr(reminder_budget, 'DAILY_CALLS', 0)
    model, ticks = Model(), [0.0]
    subject = service(tmp_path, budget, model, clock=lambda: ticks[0])
    subject.enqueue([item(), item(CARDS['weather-1-zh'])])
    assert subject.work_once() is True and not model.requests and not rows(budget)
    assert subject.work_once() is False
    monkeypatch.setattr(reminder_budget, 'DAILY_CALLS', 5)
    subject.enqueue([item()])
    assert subject.work_once() is False  # still inside the pause
    ticks[0] = worker.PAUSE_SECONDS + 1
    assert subject.work_once() is True and len(model.requests) == 1


def test_a_settlement_that_fails_shows_nothing_and_pauses(tmp_path, budget, monkeypatch):
    def broken(*args):
        raise BudgetUnknown('receipt unavailable')
    monkeypatch.setattr(budget, 'finish', broken)
    subject = service(tmp_path, budget, Model())
    subject.enqueue([item()])
    subject.work_once()
    assert subject.lookup([item()]) == [None]
    subject.enqueue([item()])
    assert subject.work_once() is False


def test_the_cache_holds_the_advice_and_nothing_about_the_trip(tmp_path, budget):
    subject = service(tmp_path, budget, Model())
    subject.enqueue([item()])
    subject.work_once()
    stored = (tmp_path / 'advice.sqlite').read_bytes()
    for private in (CARD['name'], CARD['record']['subject']['trip_id'], CARD['record']['subject']['item_id'],
                    CARD['record']['dedupe_key']):
        assert private.encode() not in stored
    assert GOOD.encode() in stored


def test_kept_and_refused_answers_expire(tmp_path):
    now = [1_000_000.0]
    cache = worker.AdviceCache(tmp_path / 'c.sqlite', clock=lambda: now[0])
    cache.put('a', GOOD)
    cache.put('b', None)
    now[0] += worker.REFUSED_SECONDS + 1
    assert cache.get('a') == (True, GOOD) and cache.get('b') == (False, None)
    now[0] += worker.KEPT_SECONDS
    assert cache.get('a') == (False, None)


def test_the_cache_keeps_only_the_newest_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, 'MAX_ROWS', 2)
    cache = worker.AdviceCache(tmp_path / 'c.sqlite')
    for key in 'abc':
        cache.put(key, GOOD)
    assert [cache.get(key)[0] for key in 'abc'] == [False, True, True]


def test_what_is_sent_is_the_writers_whitelist_and_this_cards_sentences():
    record, language, name = item()
    request = worker.model_request(record, language, name)
    assert request['messages'] == writer.request(record, language, name=name)['messages']
    sent = json.dumps(request, ensure_ascii=False)
    for private in ('trip-1', 'item-1', 'https://', record['dedupe_key']):
        assert private not in sent
    assert '能换个日子就换' in request['system'] and '带好雨具' not in request['system']


def test_the_key_changes_with_what_is_sent_and_not_with_the_trip():
    record, language, name = item()
    other_trip = dict(record, subject=dict(record['subject'], trip_id='trip-9', item_id='item-9'))
    assert worker.card_key(other_trip, language, name) == worker.card_key(record, language, name)
    assert worker.card_key(record, language, '国家博物馆') == worker.card_key(record, language, name)
    assert worker.card_key(*card_on_day(1)) != worker.card_key(record, language, name)
    assert worker.card_key(dict(record, kind='visa_stay'), language, name) is None
    assert worker.card_key({'kind': 'closed_day'}, language, name) is None


# --- the DashScope Qwen call ---

class Connection:
    def __init__(self, status=200, reply=None, events=None):
        self.status, self.reply, self.events = status, reply, events if events is not None else []

    def connect(self):
        self.events.append('connect')

    def request(self, method, target, body, headers):
        self.events.append('request')
        self.sent = (method, target, json.loads(body), headers)

    def getresponse(self):
        data = json.dumps(self.reply).encode()
        return SimpleNamespace(status=self.status, read=lambda n: data[:n])

    def close(self):
        self.events.append('close')


REPLY = dict(id='abc', model='qwen3.8-flash',
             choices=[dict(message=dict(content='{"advice": "x"}'), finish_reason='stop')],
             usage=dict(prompt_tokens=10, completion_tokens=2, total_tokens=12))


@pytest.mark.parametrize('case_id', ['booking-1', 'closed-1', 'last-unverified-1', 'weather-1'])
@pytest.mark.parametrize('language,name', [
    ('zh', '美籍旅客乘G1234'), ('en', 'US citizen on flight CA1234'), ('zh', 'https://x.test'),
])
def test_worker_never_sends_the_item_name(tmp_path, budget, caplog, capsys, case_id, language, name):
    record = CARDS[f'{case_id}-{language}']['record']
    connection = Connection(reply=REPLY)
    model = worker.DashScopeAdvice('secret', connection=lambda: connection)
    subject = service(tmp_path, budget, model)
    assert subject.lookup([(record, language, name)]) == [None]
    subject.enqueue([(record, language, name)])
    assert subject.work_once()

    # Capture the downstream HTTP request, including the system message. The local cache
    # ignores names, and the template still shows the original stop.
    body = connection.sent[2]
    payload = json.loads(body['messages'][1]['content'])
    assert payload['item_name'] is None
    assert body['messages'][1:] == writer.request(record, language)['messages']
    assert name not in json.dumps(body, ensure_ascii=False)
    captured = capsys.readouterr()
    assert name not in caplog.text + captured.out + captured.err
    assert name.encode() not in (tmp_path / 'advice.sqlite').read_bytes()
    assert name not in str(rows(budget))
    if record['kind'] == 'last_service':
        assert name in rt.template(record, language, name=name, now=NOW).body


def test_the_call_is_reserved_after_connecting_and_before_sending():
    connection = Connection(reply=REPLY)
    client = worker.DashScopeAdvice('secret', connection=lambda: connection)
    assert (client.region, client.host) == ('cn-beijing', 'dashscope.aliyuncs.com')
    out = client.generate(worker.model_request(*item()), lambda: connection.events.append('reserve'))
    assert connection.events[:3] == ['connect', 'reserve', 'request']
    assert out == ('abc', dict(prompt_tokens=10, completion_tokens=2, total_tokens=12), '{"advice": "x"}')
    method, target, body, headers = connection.sent
    assert (method, target, body['model'], body['enable_thinking']) == (
        'POST', '/compatible-mode/v1/chat/completions', 'qwen3.8-flash', False)
    assert 'thinking' not in body
    assert body['response_format'] == {'type': 'json_object'} and body['stream'] is False and 'tools' not in body


def test_dashscope_region_routing_and_fail_closed_validation(tmp_path, monkeypatch):
    # Default cn-beijing vs Singapore ap-southeast-1 (aligned with voice_lens_config ADR-0020 allowlist).
    monkeypatch.delenv('CJ_DASHSCOPE_REGION', raising=False)
    assert worker.HOST == 'dashscope.aliyuncs.com'
    assert worker.TARGET == '/compatible-mode/v1/chat/completions'
    assert (reminder_budget.MODEL, reminder_budget.REGION, reminder_budget.ENDPOINT) == (
        'qwen3.8-flash', 'cn-beijing', 'https://dashscope.aliyuncs.com/compatible-mode/v1')
    cn_client = worker.DashScopeAdvice('secret')
    assert (cn_client.region, cn_client.host) == ('cn-beijing', 'dashscope.aliyuncs.com')

    monkeypatch.setenv('CJ_DASHSCOPE_REGION', 'ap-southeast-1')
    sg_client = worker.DashScopeAdvice('secret')
    assert (sg_client.region, sg_client.host) == ('ap-southeast-1', 'dashscope-intl.aliyuncs.com')
    sg_budget = reminder_budget.ReminderBudget(AuthorizationBudget(tmp_path / 'sg-journal', clock=lambda: LEDGER_NOW))
    assert (sg_budget.region, sg_budget.endpoint) == (
        'ap-southeast-1', 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1')
    attempt = sg_budget.begin('b' * 64)
    sg_budget.finish(attempt, 'sg-supplier-1', dict(prompt_tokens=300, completion_tokens=20, total_tokens=320))
    with sg_budget.authorization.connect() as db:
        _, estimates, _ = authorization_usage(db)
        row = db.execute("SELECT receipt FROM attempt WHERE id=?", (attempt,)).fetchone()
    parsed = json.loads(row[0])
    assert (parsed['model_id'], parsed['region'], parsed['endpoint']) == (
        'qwen3.8-flash', 'ap-southeast-1', 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1')
    assert estimates['model'] >= 300 * 12 + 20 * 34

    for bad_region in ('', 'cn-mainland', 'us-east-1', ' cn-beijing ', 'AP-SOUTHEAST-1', 'api.deepseek.com'):
        monkeypatch.setenv('CJ_DASHSCOPE_REGION', bad_region)
        with pytest.raises(ValueError, match='CJ_DASHSCOPE_REGION'):
            worker.DashScopeAdvice('secret')
        with pytest.raises(ValueError, match='CJ_DASHSCOPE_REGION'):
            reminder_budget.ReminderBudget(AuthorizationBudget(tmp_path / 'bad-journal', clock=lambda: LEDGER_NOW))


def test_a_refused_reservation_sends_nothing():
    connection = Connection(reply=REPLY)

    def refuse():
        raise reminder_budget.ReminderLimit('no')
    with pytest.raises(reminder_budget.ReminderLimit):
        worker.DashScopeAdvice('secret', connection=lambda: connection).generate(worker.model_request(*item()), refuse)
    assert 'request' not in connection.events


@pytest.mark.parametrize('status,reply', [
    (500, REPLY), (200, {}), (200, dict(REPLY, choices=[])), (200, dict(REPLY, usage={})),
    (200, dict(REPLY, model='deepseek-flash')),
    (200, dict(REPLY, choices=[dict(message=dict(content=None))])),
    (200, dict(REPLY, choices=[dict(message=dict(content='my key is secret'))])),
])
def test_an_unusable_reply_raises(status, reply):
    connection = Connection(status=status, reply=reply)
    with pytest.raises(ValueError):
        worker.DashScopeAdvice('secret', connection=lambda: connection).generate(worker.model_request(*item()),
                                                                                lambda: None)


@pytest.mark.parametrize('dribble', [True, False])
def test_the_total_deadline_ends_a_reply_that_never_finishes(dribble):
    ours, theirs = socket.socketpair()
    done = threading.Event()

    def serve():
        try:
            theirs.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n')
            while not done.wait(0.05):
                if dribble:
                    theirs.sendall(b' ')
        except OSError:
            pass

    class Stuck(HTTPConnection):
        def connect(self):
            self.sock = ours
            self.sock.settimeout(worker.SOCKET_TIMEOUT)

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    started = time.monotonic()
    try:
        with pytest.raises((ValueError, OSError)):
            worker.DashScopeAdvice('secret', connection=lambda: Stuck('unused'), total_timeout=0.5).generate(
                worker.model_request(*item()), lambda: None)
        assert time.monotonic() - started < 4
    finally:
        done.set()
        server.join(timeout=2)
        theirs.close()


def test_a_reservation_that_outlasts_the_deadline_sends_nothing():
    connection = Connection(reply=REPLY)
    client = worker.DashScopeAdvice('secret', connection=lambda: connection, total_timeout=0.05)
    with pytest.raises(ValueError):
        client.generate(worker.model_request(*item()), lambda: time.sleep(0.4))
    assert 'request' not in connection.events


# --- metering ---

def test_a_call_is_one_priced_row_in_the_shared_journal(budget):
    attempt = budget.begin('a' * 64)
    with budget.authorization.connect() as db:
        _, _, held = authorization_usage(db)
    budget.finish(attempt, 'supplier-1', dict(prompt_tokens=300, completion_tokens=20, total_tokens=320))
    with budget.authorization.connect() as db:
        counts, estimates, holds = authorization_usage(db)
        assert attempts(db)[0] >= 1
    assert counts['model'] >= 1 and holds['model'] < held['model']
    ((_, state, receipt),) = rows(budget)
    assert state == 'RECEIVED' and json.loads(receipt)['service'] == 'reminder.1'


def test_the_same_card_is_reserved_once_a_day(budget):
    budget.begin('a' * 64)
    with pytest.raises(reminder_budget.ReminderDuplicate):
        budget.begin('a' * 64)


def test_the_daily_allowance(budget, monkeypatch):
    monkeypatch.setattr(reminder_budget, 'DAILY_CALLS', 2)
    budget.begin('a' * 64)
    budget.begin('b' * 64)
    with pytest.raises(reminder_budget.ReminderLimit):
        budget.begin('c' * 64)
    assert len(rows(budget)) == 2


def test_the_shared_model_stop_line(budget, monkeypatch):
    monkeypatch.setattr(reminder_budget, 'MODEL_STOP_CNY', 0)
    with pytest.raises(reminder_budget.ReminderLimit):
        budget.begin('a' * 64)
    assert not rows(budget)


def test_unsettled_calls_count_their_full_hold_against_the_services_own_ceiling(budget, monkeypatch):
    monkeypatch.setattr(reminder_budget, 'SUBLIMIT', 2 * CNY_SCALE)
    budget.begin('a' * 64)
    budget.finish(budget.begin('b' * 64), 'supplier-b', dict(prompt_tokens=300, completion_tokens=20, total_tokens=320))
    with pytest.raises(reminder_budget.ReminderLimit):
        budget.begin('c' * 64)
    assert len(rows(budget)) == 2


def test_an_expired_authorization_reserves_nothing(tmp_path):
    expired = reminder_budget.ReminderBudget(
        AuthorizationBudget(tmp_path / 'expired', clock=lambda: datetime.fromisoformat('2028-01-02T10:00:00+08:00')))
    with pytest.raises(BudgetUnknown):
        expired.begin('a' * 64)


# --- the socket protocol ---

def framed(value):
    raw = json.dumps(value, ensure_ascii=False).encode()
    return io.BytesIO(len(raw).to_bytes(4, 'big') + raw)


def test_the_relay_answers_one_entry_per_card():
    seen = []
    stub = SimpleNamespace(lookup=lambda items: seen.append(items) or [GOOD])
    assert json.loads(relay.answer(framed([list(item())]), stub)) == [GOOD]
    assert seen == [[item()]]


@pytest.mark.parametrize('value', [[], {}, [[1, 2, 3]], [[{}, 'zh']], [[{}, 'zh', 7]], [[{}, 'zh', None]] * 41])
def test_the_relay_refuses_other_shapes(value):
    stub = SimpleNamespace(lookup=lambda items: pytest.fail('must not be asked'))
    assert relay.answer(framed(value), stub) is None


def test_no_socket_means_template(tmp_path):
    assert relay.lookup([item()], path=tmp_path / 'nobody.sock') == [None]


def test_released_misses_over_a_real_socket(tmp_path, budget):
    model = Model()
    subject = service(tmp_path, budget, model)
    with tempfile.TemporaryDirectory(prefix='ra') as folder:
        path = Path(folder) / 's.sock'
        with relay.advice_socket(subject, path=path):
            app = SimpleNamespace(state=SimpleNamespace())
            relay.register_reminder_advice(app, source=lambda cards, **kw: relay.lookup(cards, path=path, **kw))
            assert app.state.reminder_advice([item()]) == [None]
            assert not subject.work_once() and not rows(budget)
            app.state.reminder_advice_enqueue([item()])
            assert subject.work_once() and len(model.requests) == len(rows(budget)) == 1
            assert app.state.reminder_advice([item()]) == [GOOD]


def test_over_a_real_socket():
    root = Path(tempfile.mkdtemp(prefix='ra'))
    try:
        root.chmod(0o700)
        stub = SimpleNamespace(lookup=lambda items: [GOOD] * len(items))
        try:
            with relay.advice_socket(stub, path=root / 's.sock'):
                assert relay.lookup([item(), item()], path=root / 's.sock') == [GOOD, GOOD]
        except PermissionError:
            pytest.skip('this sandbox does not allow binding a unix socket')
    finally:
        shutil.rmtree(root)


# --- the switches ---

def test_registered_for_both_processes_and_hot():
    name = 'CJ_LIO_TRIP_REMINDER_MODEL'
    assert name == read.MODEL_SWITCH
    assert name in configuration.LIO_SWITCHES and name not in configuration.COMMON_ENV_NAMES
    assert name in hot_switches.HOT['api'] and name in hot_switches.HOT['worker']


@pytest.mark.parametrize('environ,expected', [
    ({}, False), ({'CJ_LIO_TRIP_REMINDER_MODEL': '1'}, False), ({'CJ_LIO_TRIP_REMINDER_TEXT': '1'}, False),
    (dict(ON, CJ_LIO_TRIP_REMINDER_MODEL='true'), False), (ON, True),
])
def test_both_switches_must_be_exactly_one(environ, expected):
    assert read.model_enabled(environ) is expected


def test_off_the_worker_builds_nothing():
    def never(*args):
        raise AssertionError('built while off')
    with relay.active_reminder_advice(None, environ={}, factory=never, serve=never):
        pass


def test_a_worker_that_cannot_build_the_service_still_starts(capsys):
    def broken(guard):
        raise KeyError('CJ_MODEL_API_KEY')
    with relay.active_reminder_advice(None, environ=ON, factory=broken):
        ran = True
    assert ran and 'ALERT reminder_advice_unavailable error_type=KeyError' in capsys.readouterr().err


def test_relay_build_uses_cj_model_api_key_and_dashscope_region(tmp_path, monkeypatch):
    from cj_usage import authorization_budget as ab
    journal_root = tmp_path / 'hk-journal'
    mac = AuthorizationBudget(journal_root, clock=lambda: LEDGER_NOW)
    with mac.connect() as db:
        db.execute('UPDATE producer SET identity=?', (ab.HK_PRODUCER,))
        count, digest = ab.journal_state(db)
    anchor = tmp_path / 'adoption.json'
    anchor.write_text(json.dumps(dict(
        state='ADOPTED', ledger_id=mac.ledger_id, attempt_count=count, attempts_sha256=digest)))
    monkeypatch.setattr(ab, 'HK_JOURNAL_ROOT', journal_root)
    monkeypatch.setattr(ab, 'HK_ANCHOR', anchor)
    monkeypatch.setenv('CJ_M4_BUDGET_PRODUCER', ab.HK_PRODUCER)
    monkeypatch.delenv('CJ_DEEPSEEK_API_KEY', raising=False)
    monkeypatch.setenv('CJ_MODEL_API_KEY', 'sk-synthetic-dashscope-reminder-key')
    monkeypatch.setenv('CJ_DASHSCOPE_REGION', 'ap-southeast-1')

    built = relay.build(lambda: None)
    assert isinstance(built._model, worker.DashScopeAdvice)
    assert (built._model.region, built._model.host) == ('ap-southeast-1', 'dashscope-intl.aliyuncs.com')
    assert (built._budget.region, built._budget.endpoint) == (
        'ap-southeast-1', 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1')


def test_on_the_worker_serves_and_stops():
    events = []
    stub = SimpleNamespace(start=lambda: events.append('start'), stop=lambda: events.append('stop'))

    @contextmanager
    def serve(service):
        events.append('open')
        yield
        events.append('closed')
    with relay.active_reminder_advice(None, environ=ON, factory=lambda guard: stub, serve=serve):
        events.append('running')
    assert events == ['open', 'start', 'running', 'stop', 'closed']


# --- the api read ---

def reply_bytes(cards, language='zh'):
    triggers = [dict(c['record'], text=read.words(c['record'], {'items': [{'id': 'item-1', 'text': c['name']}]},
                                                  language, NOW)) for c in cards]
    return json.dumps(dict(version=read.VERSION_2, triggers=triggers), ensure_ascii=False).encode()


def test_cached_free_text_cannot_reach_the_card(tmp_path, budget):
    subject = service(tmp_path, budget, Model())
    cache = worker.AdviceCache(tmp_path / 'advice.sqlite')
    cache.put(worker.card_key(*item()), '美籍旅客乘G1234')
    raw = reply_bytes([CARD])
    assert read.with_model_words(raw, [CARD['name']], subject.lookup, 'zh', NOW) == raw
    assert not subject.work_once() and not rows(budget)


def test_cached_advice_replaces_only_the_closing_words():
    raw = reply_bytes([CARD])
    out = json.loads(read.with_model_words(raw, [CARD['name']], lambda items: [GOOD], 'zh', NOW))
    before, after = json.loads(raw)['triggers'][0], out['triggers'][0]
    assert after['text']['body'].endswith(GOOD) and after['text'] != before['text']
    assert after['text']['title'] == before['text']['title']
    assert {k: v for k, v in after.items() if k != 'text'} == {k: v for k, v in before.items() if k != 'text'}


@pytest.mark.parametrize('advice', [None, '', '已经帮你改到周二了。', '改去南锣鼓巷看看。', '带好雨具。'])
def test_no_advice_or_advice_that_fails_the_check_leaves_the_reply_as_it_was(advice):
    raw = reply_bytes([CARD])
    assert read.with_model_words(raw, [CARD['name']], lambda items: [advice], 'zh', NOW) == raw


def test_a_source_that_raises_leaves_the_reply_as_it_was():
    raw = reply_bytes([CARD])
    assert read.with_model_words(raw, [CARD['name']], lambda items: 1 / 0, 'zh', NOW) == raw


def test_only_cards_with_words_are_asked_about():
    reply = dict(triggers=[dict(kind='visa_stay', text={'body': 'x'}), dict(kind='closed_day', text=None)])
    raw = json.dumps(reply).encode()
    assert read.with_model_words(raw, [None, None], lambda items: pytest.fail('asked'), 'zh', NOW) == raw


def route(monkeypatch, environ, source):
    """GET the .2 read over a boundary stub whose trip has one item."""
    from fastapi.testclient import TestClient
    from cj_feasibility import reminders
    for name in ('CJ_LIO_TRIP_REMINDER_TEXT', 'CJ_LIO_TRIP_REMINDER_MODEL'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('CJ_LIO_TRIP_REMINDERS', '1')
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    record = CARD['record']
    monkeypatch.setattr(reminders, 'triggers', lambda *a, **k: [SimpleNamespace(record=lambda: dict(record))])
    monkeypatch.setattr(read, '_token', lambda request: 'token')
    monkeypatch.setattr(read, 'identifier', lambda value: value)
    inside = []
    trip = SimpleNamespace(trip_id='trip-1', version=3, content=json.dumps(
        dict(content_version='structured.4', items=[dict(id='item-1', text=CARD['name'])])))

    class Boundary:
        def with_operation(self, token, encode):
            inside.append(True)
            try:
                return encode(SimpleNamespace(detail=lambda trip_id: trip))
            finally:
                inside.pop()

    app = FastAPI()

    @app.middleware('http')
    async def request_id(request, call_next):
        request.state.request_id = 'r'
        return await call_next(request)

    def watched(items):
        assert not inside, 'the worker is asked only after the database work'
        return source(items)
    app.state.reminder_advice = watched
    read._routes(app, Boundary(), max_response_bytes=1_000_000, clock=lambda: NOW)
    response = TestClient(app).get(read.PATH, params=dict(trip_id='trip-1', kinds='closed_day', version=read.VERSION_2,
                                                           language='zh'))
    assert response.status_code == 200
    return response.json()


def test_the_read_shows_cached_advice_with_both_switches_on(monkeypatch):
    body = route(monkeypatch, ON, lambda items: [GOOD])
    assert body['triggers'][0]['text']['body'].endswith(GOOD)


def test_the_read_never_asks_with_the_model_switch_off(monkeypatch):
    body = route(monkeypatch, {'CJ_LIO_TRIP_REMINDER_TEXT': '1'}, lambda items: pytest.fail('asked while off'))
    assert body['version'] == read.VERSION_2 and not body['triggers'][0]['text']['body'].endswith(GOOD)


def test_the_read_answers_point_one_with_the_words_switch_off(monkeypatch):
    body = route(monkeypatch, {'CJ_LIO_TRIP_REMINDER_MODEL': '1'}, lambda items: pytest.fail('asked while off'))
    assert body['version'] == read.VERSION and 'text' not in body['triggers'][0]


@pytest.mark.parametrize('field', ['headline', 'event_name', 'source'])
@pytest.mark.parametrize('link', ['https://weather.invalid/alert', 'ＨＴＴＰＳ：／／weather.invalid/alert'])
def test_weather_links_are_never_queued_or_charged(tmp_path, budget, field, link):
    record, language, name = item(CARDS['weather-1-zh'])
    if field == 'source':
        record = dict(record, sources=[dict(record['sources'][0], title=link)])
    else:
        record = dict(record, facts=dict(record['facts'], **{field: link}))
    model = Model()
    subject = service(tmp_path, budget, model)
    assert subject.lookup([(record, language, name)]) == [None]
    subject.enqueue([(record, language, name)])
    assert not subject.work_once()
    assert not model.requests and not rows(budget)


# #3385 review: row 1f says no full address reaches the model, in any spelling.
ADDRESSES = ['bit.ly/x', 'x.co/y', 'g2c.app/x', '气象.中国', 'example·com', 'example・com', 'example\u200b.com',
             'weather\u200b.invalid/alert', 'exam\u2060ple.com', 'example . com', 'example。com', 'example．com',
             'example点com', 'example 点 com', '8.8.8.8', 'alerts@example', 'h\u200bttps：／／weather.invalid',
             '详见 qweather.com', '请访问 nmc。cn 查看', 'example[.]com', 'example(dot)com', 'example [点] cn',
             '详情见 bit.ly/3abc', 'example\U000e0100.com', 'example\U0001bca0.com', 'example\U0001d173.com',
             '8。8。8。8', '8｡8｡8｡8', '[2001:db8::1]', 'example【点】com', 'example（.）com', 'example點com',
             'weather.invalid/预警', '8.8.8/1', '10.1:8080/2', '0x08.0x08.0x08.0x08/1', '0010.8.8.8/1',
             'x-.中国/预警', 'x_.中国/预警', {'x': 'https://bit.ly/3abc'}, '8%2e8%2e8%2e8/1', '8%2E8%2E8%2E8/预警',
             '8.8.8%2e8/1', '8%2e8%2e8/1', 'example%2e中国/预警', 'a!.中国/预警', 'a~.中国/预警', 'a+.中国/1',
             'x\u2010.中国/预警', '详见8.8.8/1', '见x-.中国/预警', 'Ⅳ级8.8.8/1', '12.11/12.12', 'example\u2024com/x']


@pytest.mark.parametrize('field', ['headline', 'event_name', 'source'])
@pytest.mark.parametrize('address', ADDRESSES)
def test_weather_text_that_looks_like_an_address_is_never_queued_or_charged(tmp_path, budget, field, address):
    record, language, name = item(CARDS['weather-1-zh'])
    if field == 'source':
        record = dict(record, sources=[dict(record['sources'][0], title=address)])
    else:
        record = dict(record, facts=dict(record['facts'], **{field: address}))
    assert worker.card_key(record, language, name) is None
    model = Model()
    subject = service(tmp_path, budget, model)
    assert subject.lookup([(record, language, name)]) == [None]
    subject.enqueue([(record, language, name)])
    assert not subject.work_once()
    assert not model.requests and not rows(budget)


def test_random_text_with_any_dot_slash_or_colon_outside_the_safe_formats_is_held():
    # 总控 12-18: weather text may carry a dot, slash, colon, @ or bracket only inside a listed safe format.
    import random
    marks = list('./:@[]\\%') + ['。', '．', '｡', '·', '・', '•', '‧', '․', '／', '＼', '：', '＠', '［', '］', '﹒', '٫', '܁']
    parts = list('abcxyz019') + ['中', '国', '气象', '预警', 'com', 'cn', '8', '级', ' ', '\u200b', '-', '_']
    pick = random.Random(3385)
    for _ in range(3000):
        text = ''.join(pick.choice(parts) for _ in range(pick.randrange(0, 6)))
        text += pick.choice(marks) + ''.join(pick.choice(parts + marks) for _ in range(pick.randrange(0, 6)))
        if '：' in text and not any(m in text for m in marks if m != '：'):
            continue  # a full-width colon alone is Chinese punctuation
        assert worker._looks_like_address(text), repr(text)


@pytest.mark.parametrize('case_id', sorted(c for c in CARDS if c.startswith('weather-')))
def test_official_weather_wording_still_gets_model_advice(case_id):
    record, language, name = item(CARDS[case_id])
    assert worker.card_key(record, language, name) is not None
    for headline in ('QWeather', '北京市气象台发布暴雨蓝色预警[Ⅳ级/一般]', '最低气温将降至-5℃', '气温降至零下8°C',
                     'Yuanshi County Meteorological Observatory issues a blue warning for strong winds [Level IV/General]'):
        assert worker.card_key(dict(record, facts=dict(record['facts'], headline=headline)), language, name) is not None, headline
    # No official alert in hand uses these formats, so the safe list does not take them yet and the card keeps the
    # template (总控 12-18 批准改为模板句；无官方实例，按白名单不收).
    for headline in ('降雨量可达2.5毫米，阵风8级', '能见度小于0.5公里', 'Gusts up to 8.5 metres per second', '阵风8/9级',
                     'PM2.5浓度超过150微克/立方米', '2026.12.11 08:00 发布', 'Rainstorm warning. Stay indoors',
                     '温度降至-2.5℃'):
        assert worker.card_key(dict(record, facts=dict(record['facts'], headline=headline)), language, name) is None, headline
    issuer = dict(record, sources=[dict(record['sources'][0], title='阿坝·藏族羌族自治州气象台')])
    assert worker.card_key(issuer, language, name) is None


@pytest.mark.parametrize('reply', [
    dict(REPLY, usage=dict(REPLY['usage'], total_tokens=2)),
    dict(REPLY, choices=[dict(REPLY['choices'][0], finish_reason='length')]),
])
def test_incomplete_or_inconsistent_model_receipts_are_not_cached_as_success(tmp_path, budget, reply):
    choice = dict(reply['choices'][0], message=dict(content=json.dumps({'advice': GOOD})))
    conn = Connection(reply=dict(reply, choices=[choice]))
    subject = service(tmp_path, budget, worker.DashScopeAdvice('fixture-only', connection=lambda: conn))
    assert subject.lookup([item()]) == [None]
    subject.enqueue([item()])
    assert subject.work_once()
    assert subject.lookup([item()]) == [None]
    assert not subject.work_once()
    row, = rows(budget)
    assert row[1] == ('INTENT' if reply['usage']['total_tokens'] == 2 else 'RECEIVED')


def test_ambiguous_advice_object_is_not_valid():
    assert writer.parse('{"advice":"please book","advice":"Check the official rules."}') is None


def test_a_short_cache_reply_cannot_rewrite_a_prefix():
    raw = reply_bytes([CARD, CARD])
    assert read.with_model_words(raw, [CARD['name']] * 2, lambda items: [GOOD], 'zh', NOW) == raw


def test_a_truncated_response_frame_is_not_advice(monkeypatch):
    raw = json.dumps([GOOD]).encode()
    class BrokenFrame:
        def __enter__(self): return self
        def __exit__(self, *exc): pass
        def settimeout(self, seconds): pass
        def connect(self, path): pass
        def sendall(self, payload): pass
        def makefile(self, mode):
            return io.BytesIO((len(raw) + 1).to_bytes(4, 'big') + raw)
    monkeypatch.setattr(relay, 'socket', SimpleNamespace(socket=lambda *args: BrokenFrame(), AF_UNIX=1, SOCK_STREAM=1))
    assert relay.lookup([item()]) == [None]


def test_unfinished_generations_are_metered_and_pause_the_supplier(tmp_path, budget, capsys):
    conn = Connection()
    subject = service(tmp_path, budget, worker.DashScopeAdvice('fixture-only', connection=lambda: conn))
    count = worker.FAILURES_TO_PAUSE
    subject.enqueue([card_on_day(i) for i in range(count + 1)])
    for i in range(count):
        conn.reply = dict(REPLY, id=f'cut-{i}', choices=[dict(REPLY['choices'][0], finish_reason='length')])
        assert subject.work_once()
    assert not subject.work_once()
    assert [r[1] for r in rows(budget)] == ['RECEIVED'] * count
    assert 'ALERT reminder_advice_supplier_failing' in capsys.readouterr().err
