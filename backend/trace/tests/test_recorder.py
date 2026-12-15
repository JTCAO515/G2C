"""#2646: switch, capture and writer of the RUN trace, without a database. Synthetic data only."""
import json
import logging
from types import SimpleNamespace

import pytest

import cj_trace
from cj_trace import recorder

SCOPE = 'local:test:alice'
OTHER = 'local:test:bob'
BINDING = SimpleNamespace(scope=SCOPE, run_id='run-1', conversation_id='chat-1', message_id='msg-1')


class Sink:
    def __init__(self):
        self.items = []

    def submit(self, item):
        self.items.append(item)


@pytest.fixture
def sink(monkeypatch):
    monkeypatch.delenv(cj_trace.SWITCH, raising=False)
    monkeypatch.delenv(cj_trace.SUBJECTS, raising=False)
    sink = Sink()
    cj_trace.install(sink, lambda subject: 'local:test:' + subject)
    yield sink
    cj_trace.uninstall()


def on(monkeypatch, subjects='["alice"]', value='1'):
    monkeypatch.setenv(cj_trace.SWITCH, value)
    if subjects is not None:
        monkeypatch.setenv(cj_trace.SUBJECTS, subjects)


def test_nothing_is_traced_unless_installed_switched_on_and_named(sink, monkeypatch):
    assert cj_trace.traced_scope(SCOPE) is False                      # switch absent
    on(monkeypatch, subjects=None)
    assert cj_trace.traced_scope(SCOPE) is False                      # no subject list
    on(monkeypatch, subjects='  ')
    assert cj_trace.traced_scope(SCOPE) is False
    on(monkeypatch)
    assert cj_trace.traced_scope(SCOPE) is True and cj_trace.traced_scope(OTHER) is False
    on(monkeypatch, subjects='all')
    assert cj_trace.traced_scope(OTHER) is True
    on(monkeypatch, value='0', subjects='all')
    assert cj_trace.traced_scope(SCOPE) is False
    cj_trace.uninstall()
    on(monkeypatch, subjects='all')
    assert cj_trace.traced_scope(SCOPE) is False                      # not installed: never


@pytest.mark.parametrize('value,subjects', [('yes', 'all'), ('1 ', 'all'), ('1', '{"alice":1}'), ('1', '["a","a"]'),
                                            ('1', '[""]'), ('1', 'not json')])
def test_invalid_values_mean_off_and_log_without_values(sink, monkeypatch, caplog, value, subjects):
    on(monkeypatch, subjects=subjects, value=value)
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        assert cj_trace.traced_scope(SCOPE) is False
    assert any(r.getMessage().startswith('LIO_TRACE_') for r in caplog.records)
    assert all('alice' not in r.getMessage() and value not in r.getMessage().split()[1:] for r in caplog.records)


def test_begin_is_none_when_off_and_reads_the_step_only_when_traced(sink, monkeypatch):
    class Exploding:
        @property
        def command(self):
            raise AssertionError('step read while not traced')
    assert cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'{}', step=Exploding()) is None
    on(monkeypatch)
    step = SimpleNamespace(command=SimpleNamespace(attempt_id='att-1'))
    call = cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'{"a":1}', step=step)
    assert (call.scope, call.run_id, call.attempt_id, call.raw) == (SCOPE, 'run-1', 'att-1', b'{"a":1}')
    assert cj_trace.begin(BINDING, kind='banana', name='x', raw=b'') is None
    assert cj_trace.begin(SimpleNamespace(scope=SCOPE), kind='tool', name='t', raw=b'') is None   # broken binding


def test_observe_passes_every_chunk_unchanged_and_records_once(sink, monkeypatch):
    on(monkeypatch)
    marker = object()
    call = cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'{"messages":[]}')
    out = list(cj_trace.observe(call, iter(['', marker, 'Hello ', 'there'])))
    assert out == ['', marker, 'Hello ', 'there']
    [item] = sink.items
    assert item['status'] == 'ok' and item['output'] == 'Hello there' and item['chain'] == 'old'
    assert item['input'] == b'{"messages":[]}' and item['meta']['chunks'] == 2
    assert item['meta']['input_sha256'] == __import__('hashlib').sha256(b'{"messages":[]}').hexdigest()


def test_observe_keeps_the_original_exception_and_closes_the_stream(sink, monkeypatch):
    on(monkeypatch)
    closed = []

    def failing():
        try:
            yield 'part'
            raise KeyError('provider')
        finally:
            closed.append('inner')
    call = cj_trace.begin(BINDING, kind='tool', name='tool.lio_poi2.1', raw=b'q')
    stream = cj_trace.observe(call, failing())
    assert next(stream) == 'part'
    with pytest.raises(KeyError):
        next(stream)
    assert closed == ['inner'] and sink.items[0]['status'] == 'error:KeyError'


def test_closing_early_closes_the_inner_stream(sink, monkeypatch):
    on(monkeypatch)
    closed = []

    def endless():
        try:
            while True:
                yield 'x'
        finally:
            closed.append('inner')
    call = cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'')
    stream = cj_trace.observe(call, endless())
    next(stream)
    stream.close()
    assert closed == ['inner'] and sink.items[0]['status'] == 'closed' and sink.items[0]['output'] == 'x'


def test_a_failing_sink_never_reaches_the_run(sink, monkeypatch, caplog):
    on(monkeypatch)

    def boom(item):
        raise RuntimeError('database down')
    sink.submit = boom
    call = cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'')
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        assert list(cj_trace.observe(call, iter(['a']))) == ['a']
        cj_trace.record(BINDING, 'check', 'harness.facts', input={'x': 1})
    assert any('LIO_TRACE_FINISH_FAILED reason=RuntimeError' in r.getMessage() for r in caplog.records)


def test_record_is_one_line_for_checks_and_follows_the_switch(sink, monkeypatch):
    cj_trace.record(BINDING, 'check', 'harness.facts', input={'claims': 1}, output={'ok': False}, status='fail')
    assert sink.items == []
    on(monkeypatch)
    cj_trace.record(BINDING, 'check', 'harness.facts', input={'claims': 1}, output={'ok': False}, status='fail')
    cj_trace.record(BINDING, 'nonsense', 'x')
    [item] = sink.items
    assert (item['kind'], item['name'], item['status'], item['chain']) == ('check', 'harness.facts', 'fail', 'new')


def test_new_chain_by_registration_prefix():
    assert cj_trace.chain_of('model.answer') == 'old'
    assert cj_trace.chain_of('model.harness.answer') == 'new'
    cj_trace.declare_new_chain('tool.b100.')
    assert cj_trace.chain_of('tool.b100.poi') == 'new'


class Connection:
    def __init__(self, log, fail=False, deleted=()):
        self.log, self.fail, self.deleted = log, fail, deleted

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.log.append(('exit', exc[0].__name__ if exc[0] else None))

    def cursor(self):
        return self

    def executemany(self, sql, rows):
        if self.fail:
            raise OSError('connection refused')
        self.log.append(('rows', rows))

    def execute(self, sql):
        self.log.append(('sql', sql))
        return SimpleNamespace(rowcount=self.deleted.pop(0) if self.deleted else 0)


class Database:
    def __init__(self, fail=False, deleted=()):
        self.log, self.fail, self.deleted = [], fail, list(deleted)

    def connect(self, scope):
        self.log.append(('connect', scope))
        return Connection(self.log, self.fail, self.deleted)


def item(scope=SCOPE, **kw):
    base = dict(scope=scope, run_id='run-1', conversation_id='chat-1', message_id='msg-1', chain='old', kind='model',
                name='model.answer', attempt_id='att-1', status='ok', started_at=1765238400.0, duration_ms=12,
                input=json.dumps({'messages': [{'role': 'user', 'content': 'I have asthma. Call 13800138000'}]}).encode(),
                output='{"answer":"ok, x@y.com"}', meta={'chunks': 1})
    base.update(kw)
    return base


def test_writer_redacts_before_insert_and_groups_by_account():
    db = Database()
    sink = cj_trace.PgSink(db)
    sink.write([item(), item(scope=OTHER, output=None, kind='check', input={'passport': 'E1'})])
    assert [entry for entry in db.log if entry[0] == 'connect'] == [('connect', SCOPE), ('connect', OTHER)]
    rows = [entry[1] for entry in db.log if entry[0] == 'rows']
    first = rows[0][0]
    assert first[:9] == (SCOPE, 'run-1', 'chat-1', 'msg-1', 'old', 'model', 'model.answer', 'att-1', 'ok')
    stored_input, stored_output, meta = json.loads(first[15]), json.loads(first[16]), json.loads(first[17])
    assert stored_input == {'messages': [{'role': 'user', 'content': '[health]. Call [phone]'}]}
    assert stored_output == {'answer': 'ok, [email]'}
    assert meta == {'chunks': 1, 'redacted': {'health': 1, 'phone': 1, 'email': 1}}
    assert first[18] == cj_trace.REDACTION_VERSION
    second = rows[1][0]
    assert json.loads(second[15]) == {'passport': '[id]'} and second[16] is None
    assert sink.written == 2 and sink.failed == 0
    assert '13800138000' not in json.dumps(rows, ensure_ascii=False) and 'asthma' not in json.dumps(rows)


def test_writer_bounds_huge_values_and_strips_nul():
    db = Database()
    sink = cj_trace.PgSink(db)
    sink.write([item(input=('a' * 2_000_000).encode(), output='x\u0000y')])
    row = [entry[1] for entry in db.log if entry[0] == 'rows'][0][0]
    assert json.loads(row[15])['truncated'] is True and json.loads(row[17])['truncated'] is True
    assert json.loads(row[16]) == 'xy'
    # JSON whose text holds an escaped backslash before "u0000" stays valid; a NUL inside a value or key goes.
    sink.write([item(input=json.dumps({'a\u0000': 'p\\u0000q', 'b': 'r\u0000s'}).encode(), output=None)])
    row = [entry[1] for entry in db.log if entry[0] == 'rows'][-1][0]
    assert json.loads(row[15]) == {'a': 'p\\u0000q', 'b': 'rs'}


def test_writer_failure_is_counted_and_logged_without_content(caplog):
    sink = cj_trace.PgSink(Database(fail=True))
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        sink.write([item()])
    assert sink.failed == 1 and sink.written == 0
    [line] = [r.getMessage() for r in caplog.records]
    assert line == 'LIO_TRACE_WRITE_FAILED reason=OSError rows=1'


def test_one_bad_row_does_not_drop_the_rest_of_its_batch(caplog):
    class Picky(Database):
        def connect(self, scope):
            connection = super().connect(scope)
            original = connection.executemany

            def executemany(sql, rows):
                if any(row[6] == 'bad' for row in rows):
                    raise ValueError('check violation')
                original(sql, rows)
            connection.executemany = executemany
            return connection
    db = Picky()
    sink = cj_trace.PgSink(db)
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        sink.write([item(name='a'), item(name='bad'), item(name='c')])
    assert [[row[6] for row in entry[1]] for entry in db.log if entry[0] == 'rows'] == [['a'], ['c']]
    assert (sink.written, sink.failed) == (2, 1)
    assert [r.getMessage() for r in caplog.records] == ['LIO_TRACE_WRITE_FAILED reason=ValueError rows=1']


def test_full_queue_drops_instead_of_blocking(caplog):
    sink = cj_trace.PgSink(Database(), capacity=1)
    sink._thread = object()          # no writer thread: the queue stays full
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        sink.submit(item())
        sink.submit(item())
    assert sink.dropped == 1 and any('LIO_TRACE_DROPPED count=1' in r.getMessage() for r in caplog.records)


def test_queue_is_bounded_by_bytes_too():
    sink = cj_trace.PgSink(Database(), max_bytes=1000)
    sink._thread = object()
    sink.submit(item(input=b'x' * 600, output=None))
    sink.submit(item(input=b'x' * 600, output=None))       # would pass 1000 bytes: dropped
    assert sink.dropped == 1 and sink.queue.qsize() == 1 and sink.queued_bytes == 600
    sink.step()                                             # the writer takes it: the budget is free again
    assert sink.queued_bytes == 0 and sink.written == 1
    sink.submit(item(input=b'x' * 600, output=None))
    assert sink.dropped == 1 and sink.queue.qsize() == 1


def test_the_writer_step_purges_when_due_without_the_worker_loop():
    now = [1000.0]
    db = Database(deleted=[3])
    sink = cj_trace.PgSink(db, clock=lambda: now[0], purge_scope=SCOPE)
    sink.step()
    sink.step()                                              # within the hour: no second purge
    assert [e for e in db.log if e[0] == 'sql'] == [('sql', recorder.PURGE)]
    assert [e for e in db.log if e[0] == 'connect'] == [('connect', SCOPE)]
    assert cj_trace.PgSink(Database()).purge_scope is None   # no scope given: the step never purges


def test_a_call_never_shows_its_raw_input():
    call = recorder.Call(SCOPE, 'run-1', 'chat-1', 'msg-1', 'model', 'model.answer', None, b'13800138000 asthma')
    call.chunks.append('x@y.com')
    assert '13800138000' not in repr(call) and 'x@y.com' not in repr(call)


def test_maintain_purges_hourly_in_bounded_batches():
    now = [1000.0]
    db = Database(deleted=[1000, 7])
    sink = cj_trace.PgSink(db, clock=lambda: now[0])
    assert sink.maintain(SCOPE) == 1007
    assert [e for e in db.log if e[0] == 'sql'] == [('sql', recorder.PURGE)] * 2
    assert sink.maintain(SCOPE) is None                 # within the hour
    now[0] += recorder.PURGE_INTERVAL_SECONDS
    assert sink.maintain(SCOPE) == 0


def test_maintain_never_raises(caplog):
    class Broken:
        def connect(self, scope):
            raise OSError('no database')
    sink = cj_trace.PgSink(Broken())
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        assert sink.maintain(SCOPE) is None
    assert any('LIO_TRACE_PURGE_FAILED reason=OSError' in r.getMessage() for r in caplog.records)


def test_erase_scope_deletes_the_bound_accounts_rows():
    calls = []
    cursor = SimpleNamespace(execute=lambda sql: calls.append(sql), rowcount=3)
    assert cj_trace.erase_scope(cursor) == 3 and calls == [recorder.ERASE]


def test_token_counts_go_to_their_columns_and_bad_values_are_dropped(sink, monkeypatch):
    monkeypatch.setenv(cj_trace.SWITCH, '1')
    monkeypatch.setenv(cj_trace.SUBJECTS, json.dumps(['alice']))
    call = cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'{}')
    cj_trace.attach_usage(call, input_tokens=1200, cached_tokens=1024, output_tokens=80, reasoning_tokens=40,
                          bogus=1)
    cj_trace.attach_usage(None, input_tokens=1)                       # untraced: nothing happens
    list(cj_trace.observe(call, iter(['ok'])))
    cj_trace.record(BINDING, 'note', 'harness.context', usage={'input_tokens': -1, 'output_tokens': True})
    traced, note = sink.items
    assert traced['usage'] == {'input_tokens': 1200, 'cached_tokens': 1024, 'output_tokens': 80,
                               'reasoning_tokens': 40}
    assert recorder._prepare(traced)[11:15] == (1200, 80, 1024, 40)
    assert recorder._prepare(note)[11:15] == (None, None, None, None)


# --- #2731: rows of a RUN that began before a memory erasure are dropped ---------------------------------------------

class GuardedConnection(Connection):
    """Answers the two guard queries: `has_scope` (the memory-scope row exists) and `newest` (newest erasure epoch)."""
    def __init__(self, log, *, has_scope=True, newest=0, fail_guard=False):
        super().__init__(log)
        self.has_scope, self.newest, self.fail_guard, self.last = has_scope, newest, fail_guard, None

    def execute(self, sql, parameters=None):
        if sql == recorder.LOCK_WAIT:
            return self
        self.log.append(('guard', sql, parameters))
        if self.fail_guard:
            raise OSError('guard unavailable')
        self.last = sql
        return self

    def fetchone(self):
        if self.last == recorder.LOCK_MEMORY_SCOPE:
            return (1,) if self.has_scope else None
        return (self.newest,)


class GuardedDatabase:
    def __init__(self, **kwargs):
        self.log, self.kwargs = [], kwargs

    def connect(self, scope):
        return GuardedConnection(self.log, **self.kwargs)


def written(db):
    return [row for entry in db.log if entry[0] == 'rows' for row in entry[1]]


def test_a_floor_is_kept_per_account_and_travels_with_every_queued_row(sink, monkeypatch):
    on(monkeypatch)
    cj_trace.run_floor(BINDING, 4)
    assert cj_trace.floor_of('run-1', SCOPE) == 4
    assert cj_trace.floor_of('run-1', OTHER) is None                   # a run id is only unique within an account
    call = cj_trace.begin(BINDING, kind='model', name='model.answer', raw=b'{}')
    list(cj_trace.observe(call, iter(['ok'])))
    cj_trace.record(BINDING, 'note', 'harness.context', input={})
    assert [item['floor'] for item in sink.items] == [4, 4]
    cj_trace.record(SimpleNamespace(**dict(vars(BINDING), run_id='run-no-floor')), 'note', 'harness.context', input={})
    assert sink.items[-1]['floor'] is None


def test_rows_older_than_an_erasure_are_dropped_and_counted(caplog):
    db = GuardedDatabase(newest=3)
    sink = cj_trace.PgSink(db)
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        sink.write([item(name='old', floor=2), item(name='same', floor=3), item(name='newer', floor=5),
                    item(name='plain')])
    assert [row[6] for row in written(db)] == ['same', 'newer', 'plain']
    assert (sink.written, sink.stale, sink.failed) == (3, 1, 0)
    assert any('LIO_TRACE_STALE_DROPPED rows=1' in r.getMessage() for r in caplog.records)
    shared = [entry for entry in db.log if entry[0] == 'guard']
    assert shared[0][1] == recorder.LOCK_MEMORY_SCOPE and shared[0][2] == (SCOPE,)   # the lock comes first
    assert shared[1][1] == recorder.NEWEST_ERASURE and len(shared[1][2][0]) == 64
    assert 'FOR SHARE' in recorder.LOCK_MEMORY_SCOPE


def test_a_batch_without_any_floor_asks_nothing_and_a_missing_scope_row_checks_nothing():
    db = GuardedDatabase()
    sink = cj_trace.PgSink(db)
    sink.write([item(), item(name='b')])
    assert not [entry for entry in db.log if entry[0] == 'guard'] and sink.stale == 0
    db = GuardedDatabase(has_scope=False, newest=9)
    sink = cj_trace.PgSink(db)
    sink.write([item(floor=1)])
    assert written(db) == [] and sink.stale == 1          # the newest epoch is read whether or not a scope row exists


def test_a_retried_row_keeps_its_floor():
    class FailsOnce(GuardedDatabase):
        calls = 0

        def connect(self, scope):
            connection = super().connect(scope)
            FailsOnce.calls += 1
            if FailsOnce.calls == 1:
                connection.executemany = lambda sql, rows: (_ for _ in ()).throw(OSError('batch refused'))
            return connection
    db = FailsOnce(newest=3)
    sink = cj_trace.PgSink(db)
    sink.write([item(name='old', floor=1), item(name='new', floor=3)])
    assert [row[6] for row in written(db)] == ['new'] and sink.stale == 1


def test_a_failing_guard_writes_nothing_and_counts_a_failure(caplog):
    db = GuardedDatabase(fail_guard=True)
    sink = cj_trace.PgSink(db)
    with caplog.at_level(logging.WARNING, logger='cj_usage.audit'):
        sink.write([item(floor=1)])
    assert written(db) == [] and (sink.written, sink.failed) == (0, 1)
    assert any('LIO_TRACE_WRITE_FAILED reason=OSError' in r.getMessage() for r in caplog.records)


# --- #2731 follow-up: the floor table is keyed by (account, run id); a call keeps the floor it began with --------------

def test_two_accounts_with_the_same_run_id_keep_their_own_floors(sink, monkeypatch):
    monkeypatch.setenv(cj_trace.SWITCH, '1')
    monkeypatch.setenv(cj_trace.SUBJECTS, json.dumps(['alice', 'bob']))
    mine = SimpleNamespace(scope=SCOPE, run_id='run-shared', conversation_id='c', message_id='m')
    theirs = SimpleNamespace(scope=OTHER, run_id='run-shared', conversation_id='c', message_id='m')
    cj_trace.run_floor(mine, 7)
    cj_trace.run_floor(theirs, 2)                  # used to overwrite the first account's floor
    assert cj_trace.floor_of('run-shared', SCOPE) == 7 and cj_trace.floor_of('run-shared', OTHER) == 2
    cj_trace.record(mine, 'note', 'harness.context', input={})
    cj_trace.record(theirs, 'note', 'harness.context', input={})
    assert [(item['scope'], item['floor']) for item in sink.items] == [(SCOPE, 7), (OTHER, 2)]
    cj_trace.run_floor(theirs, 1)                  # a smaller read of the other account changes nothing of ours
    assert cj_trace.floor_of('run-shared', SCOPE) == 7 and cj_trace.floor_of('run-shared', OTHER) == 2


def test_a_call_keeps_the_floor_it_began_with_when_a_later_round_raises_it(sink, monkeypatch):
    on(monkeypatch)
    turn = SimpleNamespace(scope=SCOPE, run_id='run-overlap', conversation_id='c', message_id='m')
    cj_trace.run_floor(turn, 3)
    first = cj_trace.begin(turn, kind='model', name='model.answer', raw=b'{}')
    cj_trace.run_floor(turn, 9)                    # the same RUN again (a later round), while the first call is open
    second = cj_trace.begin(turn, kind='model', name='model.answer', raw=b'{}')
    list(cj_trace.observe(first, iter(['ok'])))   # ends after the floor went up: must not pick up 9
    list(cj_trace.observe(second, iter(['ok'])))
    assert [item['floor'] for item in sink.items] == [3, 9]
