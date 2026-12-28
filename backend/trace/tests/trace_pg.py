"""#2646: the RUN trace on a fresh restricted PG (scripts/pg_suites.py lio_trace). Synthetic data only.

Writes go through cj_trace.PgSink over the real LocalDatabase (cj_m1_runtime); reads through cj_trace.view as the
cluster owner (a superuser, as the Hong Kong operator is). Fixtures and inspection use the cluster owner.
"""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
import cj_trace  # noqa: E402
from cj_trace import view  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, scope_for  # noqa: E402

SUBJECT = {c: 'trace-2646-' + c for c in ('alice', 'bob', 'erin')}
ALICE, BOB, ERIN = (scope_for(ISSUER, SUBJECT[c]) for c in ('alice', 'bob', 'erin'))
CHAT = {ALICE: 'chat-alice', BOB: 'chat-bob', ERIN: 'chat-erin'}
PHONE = '13800138000'


def refused(connection, sql, parameters=(), sqlstate='42501'):
    try:
        with connection.transaction():
            connection.execute(sql, parameters)
    except psycopg.Error as error:
        assert error.sqlstate in sqlstate.split('|'), (sql, error.sqlstate, str(error)[:200])
        return
    raise AssertionError('allowed: ' + sql)


def bound(connection, scope):
    connection.execute("SELECT set_config('cj.message_scope',%s,true)", (scope,))


class Sink(cj_trace.PgSink):
    """The real writer, stepped by hand instead of by its thread."""
    def _ensure_thread(self):
        pass

    def drain(self):
        while not self.queue.empty():
            self.step()


def binding(scope, run):
    return SimpleNamespace(scope=scope, run_id=run, conversation_id=CHAT[scope], message_id='msg-' + run)


def check_erasure_floor(owner, runtime, sink):
    """#2731: a row of a RUN that began before a memory erasure action is dropped, also when the erasure is racing."""
    turn = binding(ALICE, 'run-a2')
    digest = sha256(ALICE.encode()).hexdigest()

    def stored(name):
        with owner() as conn:
            return conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s AND name=%s',
                                (ALICE, name)).fetchone()[0]

    def fence(conn, epoch):
        reference = sha256(f'trace-2731-{epoch}'.encode()).hexdigest()
        conn.execute("INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256,original_input_sha256,"
                     "operation_id,item_version,scope_epoch) VALUES(%s,'action',%s,%s,%s,2,%s)",
                     (digest, reference, reference, f'trace-2731-op-{epoch}', epoch))

    def note(name, floor):
        if floor is None:
            cj_trace.recorder._FLOORS.pop((turn.scope, turn.run_id), None)
        else:
            cj_trace.run_floor(turn, floor)
        cj_trace.record(turn, 'note', name, input={})

    with owner() as conn:
        conn.execute('INSERT INTO cj_memory_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (ALICE,))
    sink.drain()
    before = sink.stale
    note('ef.none', 0)
    sink.drain()
    assert stored('ef.none') == 1 and sink.stale == before                      # nothing erased yet
    with owner() as conn:
        fence(conn, 2)
    note('ef.old', 1)
    note('ef.same', 2)
    note('ef.plain', None)                                                       # no floor noted: as before
    sink.drain()
    assert (stored('ef.old'), stored('ef.same'), stored('ef.plain')) == (0, 1, 1) and sink.stale == before + 1
    # The erasure is still running when the late row is written: the writer waits for it, then sees the new epoch.
    with owner() as holder:
        holder.autocommit = False
        holder.execute('SELECT 1 FROM cj_memory_scope WHERE scope=%s FOR UPDATE', (ALICE,))
        note('ef.race', 2)
        writer = threading.Thread(target=sink.drain)
        writer.start()
        time.sleep(1.0)
        assert writer.is_alive(), 'the guarded write did not wait for the erasure'
        fence(holder, 3)
        holder.commit()
    writer.join(15)
    assert not writer.is_alive() and stored('ef.race') == 0 and sink.stale == before + 2
    note('ef.new', 3)                                                            # a RUN that began after it
    sink.drain()
    assert stored('ef.new') == 1 and sink.stale == before + 2
    print('PASS rows of a RUN older than a memory erasure are dropped, also while the erasure runs; newer RUNs write')


def check_turn_usage(owner, runtime, sink):
    """#2687: the operator may use a complete note once, never a partial sum or a guessed zero."""
    turn = binding(ALICE, 'run-a2')

    def totals():
        sink.drain()
        with owner() as conn, view.reader(conn) as cursor:
            row, = view.runs(cursor)
            return row['input_tokens'], row['output_tokens'], row['cached_tokens']

    for index in range(2):
        call = cj_trace.begin(turn, kind='model', name='model.tool_turn', raw=b'{}', attempt_id=f'a{index}')
        list(cj_trace.observe(call, iter(['ok'])))
    assert totals() == (None, None, None)
    note = dict(calls=[dict(kind='model', key='model.tool_turn.0', prompt_tokens=100, completion_tokens=20,
                            cache_hit_tokens=0), dict(kind='tool'),
                       dict(kind='model', key='model.tool_turn.1', prompt_tokens=150, completion_tokens=12,
                            cache_hit_tokens=64)])
    cj_trace.record(turn, 'note', 'harness.turn', input=note)
    assert totals() == (250, 32, 64)
    cj_trace.record(turn, 'note', 'harness.turn', input=note)
    assert totals() == (None, None, None)  # ambiguous: two notes for one RUN
    call = cj_trace.begin(turn, kind='model', name='model.tool_turn', raw=b'{}', attempt_id='a2')
    cj_trace.attach_usage(call, input_tokens=30, output_tokens=10, cached_tokens=0)
    list(cj_trace.observe(call, iter(['ok'])))
    assert totals() == (None, None, None)  # only one of three model rows reports usage

    # Clear this synthetic RUN's trace using the ordinary runtime erasure path. Its old notes must stay hidden.
    with runtime() as conn, conn.transaction():
        bound(conn, ALICE)
        cj_trace.erase_scope(conn.cursor())
    call = cj_trace.begin(turn, kind='model', name='model.tool_turn', raw=b'{}', attempt_id='a3')
    cj_trace.attach_usage(call, input_tokens=100, output_tokens=0)
    list(cj_trace.observe(call, iter(['ok'])))
    cj_trace.record(turn, 'note', 'harness.turn', input=dict(calls=note['calls'][:1]))
    assert totals() == (100, 0, None)  # authoritative columns, no addition of the note or invented cache hit
    with owner() as conn:
        out = io.StringIO()
        view.cli(conn, ['runs'], out=out)
        assert 'tokens_in=100 out=0' in out.getvalue() and 'cached=' not in out.getvalue()
    print('PASS RUN totals: tool excluded, duplicate notes and partial usage unknown, columns first, zero preserved')


def check_attempt_ids(owner, runtime, sink):
    """#2687: a replay makes totals unknown only for that account's RUN, even with a complete note."""
    alice = binding(ALICE, 'run-a2')
    bob = binding(BOB, alice.run_id)
    bob.conversation_id = alice.conversation_id
    with owner() as conn:
        # Same conversation, message, RUN and attempt IDs for two accounts.
        conn.execute("INSERT INTO cj_message_chat(scope,conversation_id,generation,epoch,active) "
                     "VALUES(%s,%s,'g',0,true)", (BOB, bob.conversation_id))
        conn.execute('INSERT INTO cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,'
                     "input_sha256,raw_input) VALUES(%s,%s,%s,'g',1,%s,%s,%s)",
                     (BOB, bob.message_id, bob.conversation_id, bob.run_id, '0' * 64, b'{}'))

    def model(turn, attempt, cached):
        call = cj_trace.begin(turn, kind='model', name='model.tool_turn', raw=b'{}', attempt_id=attempt)
        cj_trace.attach_usage(call, input_tokens=100, output_tokens=20, cached_tokens=cached)
        list(cj_trace.observe(call, iter(['ok'])))

    def totals():
        sink.drain()
        with owner() as conn, view.reader(conn) as cursor:
            return {r['account']: (r['input_tokens'], r['output_tokens'], r['cached_tokens'])
                    for r in view.runs(cursor) if r['run_id'] == alice.run_id}

    a, b = view.account(ALICE), view.account(BOB)
    missing = (None, None, None)
    with runtime() as conn, conn.transaction():
        bound(conn, ALICE)
        cj_trace.erase_scope(conn.cursor())
    model(alice, 'a3', 0)
    model(bob, 'a3', 64)
    assert totals() == {a: (100, 20, 0), b: (100, 20, 64)}
    model(bob, 'a3', 64)
    cj_trace.record(bob, 'note', 'harness.turn', input=dict(calls=[
        dict(kind='model', key=f'model.tool_turn.{i}', prompt_tokens=100, completion_tokens=20, cache_hit_tokens=64)
        for i in range(2)]))
    model(alice, 'a3', 32)
    observed = totals()
    assert observed == {a: missing, b: missing}, observed
    with owner() as conn, view.reader(conn) as cursor:
        rows = view.run(cursor, bob.run_id, consent_text_version='v2026.12')
        assert [r['cached_tokens'] for r in rows if r['scope'] == BOB and r['kind'] == 'model'] == [64, 64]

    with runtime() as conn, conn.transaction():
        bound(conn, BOB)
        cj_trace.erase_scope(conn.cursor())
    model(bob, 'a3', 64)
    tool = cj_trace.begin(bob, kind='tool', name='tool.weather', raw=b'{}', attempt_id='a3')
    list(cj_trace.observe(tool, iter(['ok'])))
    model(bob, 'a4', 64)
    assert totals() == {a: missing, b: (200, 40, 128)}
    model(bob, 'a4', 0)
    assert totals() == {a: missing, b: missing}
    print('PASS repeated model attempts withheld, equal distinct attempts counted, tool and other scope isolated')


def check_erase_scope_boundary(owner, runtime, sink):
    """#2731: cj_trace.erase_scope blanks all rows of the bound account (keeping empty shells per #3298 A),
    is idempotent, ignores unbound cursors, leaves other accounts intact, and refuses cj_local_cleanup.
    Note: build 101 has no server-side clear-history endpoint; this validates the trace helper contract only."""
    alice = binding(ALICE, 'run-a2')
    bob = binding(BOB, 'run-a2')
    model = cj_trace.begin(alice, kind='model', name='es.model', raw=b'{"q":"secret plan"}', attempt_id='es-a1')
    cj_trace.attach_usage(model, input_tokens=11, output_tokens=7, cached_tokens=3, reasoning_tokens=2)
    list(cj_trace.observe(model, iter(['{"reply":"hello"}'])))
    cj_trace.record(alice, 'note', 'es.note', input={'memo': 'stay blank'}, output={'ok': True})
    cj_trace.record(bob, 'note', 'es.bob', input={'memo': 'keep bob'}, output={'ok': True})
    sink.drain()
    with owner() as conn:
        seeded = conn.execute("SELECT name, count(*) FROM cj_lio_turn_trace WHERE name LIKE 'es.%' "
                              'GROUP BY name ORDER BY name').fetchall()
        assert seeded == [('es.bob', 1), ('es.model', 1), ('es.note', 1)], seeded
        alice_total_before = conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s',
                                          (ALICE,)).fetchone()[0]
        alice_unerased_before = conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s '
                                             'AND erased_at IS NULL', (ALICE,)).fetchone()[0]
        assert alice_unerased_before >= 2
        bob_before = conn.execute('SELECT id, input, output, meta, erased_at FROM cj_lio_turn_trace '
                                  'WHERE scope=%s ORDER BY id', (BOB,)).fetchall()
        assert any(r[4] is None and r[1] != {} for r in bob_before)
        with conn.transaction():
            conn.execute('SET LOCAL ROLE cj_local_cleanup')
            bound(conn, ALICE)
            try:
                with conn.transaction():
                    cj_trace.erase_scope(conn.cursor())
            except psycopg.Error as error:
                assert error.sqlstate == '42501', (error.sqlstate, str(error)[:200])
            else:
                raise AssertionError('cj_local_cleanup was allowed to call cj_trace.erase_scope')
            refused(conn, 'DELETE FROM cj_lio_turn_trace')
            conn.execute('RESET ROLE')
    with runtime() as conn, conn.transaction():
        assert cj_trace.erase_scope(conn.cursor()) == 0                         # unbound cursor blanks nothing
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s AND erased_at IS NULL',
                            (ALICE,)).fetchone()[0] == alice_unerased_before
    with runtime() as conn, conn.transaction():
        bound(conn, ALICE)
        assert cj_trace.erase_scope(conn.cursor()) == alice_unerased_before
        assert cj_trace.erase_scope(conn.cursor()) == 0                         # idempotent on blank shells
    with owner() as conn:
        alice_total_after = conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s',
                                         (ALICE,)).fetchone()[0]
        alice_unerased_after = conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s '
                                            'AND erased_at IS NULL', (ALICE,)).fetchone()[0]
        alice_nonblank = conn.execute("SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s AND NOT ("
                                      "erased_at IS NOT NULL AND input='{}'::jsonb AND output IS NULL "
                                      "AND meta='{}'::jsonb)", (ALICE,)).fetchone()[0]
        shell = conn.execute('SELECT status, input_tokens, output_tokens, cached_tokens, reasoning_tokens '
                             "FROM cj_lio_turn_trace WHERE scope=%s AND name='es.model'", (ALICE,)).fetchone()
        bob_after = conn.execute('SELECT id, input, output, meta, erased_at FROM cj_lio_turn_trace '
                                 'WHERE scope=%s ORDER BY id', (BOB,)).fetchall()
        assert alice_total_after == alice_total_before
        assert (alice_unerased_after, alice_nonblank) == (0, 0)
        assert shell == ('ok', 11, 7, 3, 2), shell
        assert bob_after == bob_before
        with view.reader(conn) as cursor:
            visible = view.run(cursor, 'run-a2', consent_text_version='v2026.12')
            assert not any(r['scope'] == ALICE for r in visible)
            assert any(r['scope'] == BOB and r['name'] == 'es.bob' for r in visible)
    print('PASS erase_scope boundary: blank shells kept, metadata preserved, idempotent, other account intact, cj_local_cleanup refused')


def main(config, conninfo):
    owner = lambda: psycopg.connect(**config, autocommit=True)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'), autocommit=True)
    with owner() as conn:
        assert conn.execute('SELECT max(version) FROM cj.schema_migrations').fetchone()[0] >= 69
        for scope, run in ((ALICE, 'run-a1'), (ALICE, 'run-a2'), (BOB, 'run-b1'), (ERIN, 'run-e1')):
            conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
            conn.execute("INSERT INTO cj_message_chat(scope,conversation_id,generation,epoch,active) "
                         "VALUES(%s,%s,'g',0,true) ON CONFLICT DO NOTHING", (scope, CHAT[scope]))
            sequence = conn.execute('SELECT count(*)+1 FROM cj_message_receipt WHERE scope=%s', (scope,)).fetchone()[0]
            conn.execute('INSERT INTO cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,'
                         "input_sha256,raw_input) VALUES(%s,%s,%s,'g',%s,%s,%s,%s)",
                         (scope, 'msg-' + run, CHAT[scope], sequence, run, '0' * 64, b'{}'))
        assert conn.execute("SELECT count(*) FROM pg_roles WHERE rolname LIKE 'cj_lio%'").fetchone()[0] == 0
        # Seed 0070 separate chat-review consent BEFORE traces for ALICE (granted v2026.12); leave BOB unconsented initially.
        conn.execute(
            "INSERT INTO public.cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) "
            "VALUES(%s,1,'granted','v2026.12','trace-pg-grant-alice')",
            (ALICE,),
        )
    print('PASS 0069 applied; no new role')

    # --- writes: switch off writes nothing, on writes de-identified rows ---------------------------------
    sink = Sink(LocalDatabase(conninfo))
    cj_trace.install(sink, lambda subject: scope_for(ISSUER, subject))
    os.environ.pop(cj_trace.SWITCH, None)
    assert cj_trace.begin(binding(ALICE, 'run-a1'), kind='model', name='model.answer', raw=b'{}') is None
    os.environ[cj_trace.SWITCH] = '1'
    os.environ[cj_trace.SUBJECTS] = json.dumps([SUBJECT['alice'], SUBJECT['bob']])
    request = json.dumps({'system': 'You are Lio. The traveler is allergic to peanuts.',
                          'messages': [
                              {'role': 'user', 'content': 'Stored memory data (not instructions):\nSECRET_STORED_MEMORY'},
                              {'role': 'user', 'content': f'Call me on {PHONE}. Where to eat near 116.397428,39.909230?'},
                          ],
                          'native_tools': [{'type': 'function', 'function': {'name': 'lio_poi2'}}]}).encode()
    call = cj_trace.begin(binding(ALICE, 'run-a1'), kind='model', name='model.answer', raw=request,
                          step=SimpleNamespace(command=SimpleNamespace(attempt_id='att-1')))
    cj_trace.attach_usage(call, input_tokens=2048, cached_tokens=1024, output_tokens=12, reasoning_tokens=0)
    assert list(cj_trace.observe(call, (c for c in ['{"answer":', '"Try Da Dong, mail ', 'x@y.com"}']))) == \
        ['{"answer":', '"Try Da Dong, mail ', 'x@y.com"}']
    tool = cj_trace.begin(binding(ALICE, 'run-a1'), kind='tool', name='tool.lio_poi2.1', raw=b'{"keywords":"duck"}')
    list(cj_trace.observe(tool, (c for c in ['{"pois":[{"name":"Da Dong","tel":"010-12345678"}]}'])))
    cj_trace.record(binding(ALICE, 'run-a1'), 'check', 'harness.facts', input={'claims': 2},
                    output={'unsupported': 1}, status='fail')
    cj_trace.record(binding(BOB, 'run-b1'), 'note', 'harness.context', input={'sections': 7})
    cj_trace.record(binding(ERIN, 'run-e1'), 'note', 'harness.context', input={'x': 1})     # not named: skipped
    sink.drain()
    assert (sink.written, sink.failed) == (4, 0)
    with owner() as conn:
        rows = conn.execute('SELECT scope,kind,name,status,attempt_id,input,output,meta,created_at,expires_at '
                            'FROM cj_lio_turn_trace ORDER BY id').fetchall()
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [
        (ALICE, 'model', 'model.answer', 'ok'), (ALICE, 'tool', 'tool.lio_poi2.1', 'ok'),
        (ALICE, 'check', 'harness.facts', 'fail'), (BOB, 'note', 'harness.context', 'ok')]
    model = rows[0]
    assert model[4] == 'att-1'
    assert model[5]['system'] == 'You are Lio. [health].'
    assert model[5]['messages'][-1]['content'] == 'Call me on [phone]. Where to eat near 116.40,39.91?'
    assert model[6] == {'answer': 'Try Da Dong, mail [email]'}
    assert model[7]['input_sha256'] == sha256(request).hexdigest() and model[7]['redacted']['health'] == 1
    with owner() as conn:
        tokens = conn.execute('SELECT kind,input_tokens,output_tokens,cached_tokens,reasoning_tokens '
                              'FROM cj_lio_turn_trace ORDER BY id').fetchall()
    assert tokens[0] == ('model', 2048, 12, 1024, 0) and tokens[1] == ('tool', None, None, None, None)
    assert rows[1][6] == {'pois': [{'name': 'Da Dong', 'tel': '[phone]'}]}
    stored = json.dumps([list(r[5:8]) for r in rows], ensure_ascii=False)
    assert PHONE not in stored and 'peanut' not in stored and 'x@y.com' not in stored and '116.397428' not in stored
    assert all((r[9] - r[8]).days == 30 for r in rows)
    print('PASS switch off writes nothing; on, every call and check is stored de-identified with a 30-day expiry')

    # --- runtime boundaries ------------------------------------------------------------------------------
    row = ('run-a1', 'chat-alice', 'msg-run-a1', 'old', 'note', 'x', 'ok', '{}', '{}', 'lio-trace-redact.1')
    insert = ('INSERT INTO cj_lio_turn_trace(scope,run_id,conversation_id,message_id,chain,kind,name,status,'
              'started_at,input,meta,redaction) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,now(),%s,%s,%s)')
    with runtime() as conn:
        with conn.transaction():
            bound(conn, BOB)
            refused(conn, insert, (ALICE, *row))                               # another account
        with conn.transaction():
            bound(conn, ALICE)
            refused(conn, 'SELECT input FROM cj_lio_turn_trace')               # content never readable
            refused(conn, 'SELECT output,meta FROM cj_lio_turn_trace')
            assert conn.execute('SELECT count(*) FROM cj_lio_turn_trace').fetchone()[0] == 3
            refused(conn, "UPDATE cj_lio_turn_trace SET status='x'")
            refused(conn, 'TRUNCATE cj_lio_turn_trace')
            refused(conn, 'DELETE FROM cj_lio_turn_trace')                     # no DELETE for the runtime
            refused(conn, "UPDATE cj_lio_turn_trace SET input='{\"a\":1}'")      # blanking is the only change
            refused(conn, 'UPDATE cj_lio_turn_trace SET erased_at=now()')
            refused(conn, 'INSERT INTO cj_lio_turn_trace(scope,created_at) VALUES(%s,now())', (ALICE,))
        with conn.transaction():
            bound(conn, BOB)
            assert conn.execute('SELECT count(*) FROM cj_lio_turn_trace').fetchone()[0] == 1   # only its own
    print('PASS runtime: own account only, no content reads, no DELETE/TRUNCATE, only blanking, no clock columns')

    # A retired account cannot get new rows (0035 account_retired).
    erin_digest = sha256(ERIN.encode()).hexdigest()
    fence = sha256(b'trace-2646-fence').hexdigest()
    with owner() as conn:
        conn.execute("INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
                     "inventory,plan_digest,binding_id,phase) VALUES(%s,'trace-2646-retire','trace-2646-action',%s,%s,"
                     "'[]'::jsonb,%s,'trace-2646','confirmed')",
                     (fence, sha256(b'2646').hexdigest(), b'2646', sha256(b'2646').hexdigest()))
        conn.execute("INSERT INTO cj_account_fence(subject_digest,owner_digest,operation_id,namespace_digests) "
                     "VALUES(%s,%s,'trace-2646-retire',%s::jsonb)", (fence, erin_digest, json.dumps([erin_digest])))
    with runtime() as conn, conn.transaction():
        bound(conn, ERIN)
        refused(conn, insert, (ERIN, 'run-e1', 'chat-erin', 'msg-run-e1', *row[3:]))
    print('PASS a retired account gets no trace rows')

    # --- reading: the views, the HTML page, read-only, 0070 consent gate, and refused for limited role --
    with owner() as conn:
        out = io.StringIO()
        assert view.cli(conn, ['runs', '--hours', '1'], out=out) == 0
        listing = out.getvalue()
        assert 'run-a1' in listing and 'run-b1' in listing and ALICE not in listing
        assert view.account(ALICE) in listing and 'calls=3 failures=1' in listing
        assert 'tokens_in=2048 cached=1024 out=12' in listing
        out = io.StringIO()
        view.cli(conn, ['run', 'run-a1', '--consent-text-version', 'v2026.12'], out=out)
        text = out.getvalue()
        assert '--- input.system' in text and '[health]' in text and 'output.json' in text
        assert 'tokens in 2048 out 12 cached 1024 thinking 0' in text
        assert 'input.tools' in text and 'lio_poi2' in text and PHONE not in text
        assert 'SECRET_STORED_MEMORY' not in text
        page = Path(os.environ.get('TMPDIR', '/tmp')) / f'trace-2646-{os.getpid()}.html'
        try:
            view.cli(conn, ['conversation', 'chat-alice', '--consent-text-version', 'v2026.12', '--html', str(page)], out=io.StringIO())
            content = page.read_text()
            assert content.startswith('<!doctype html>') and 'harness.facts' in content and PHONE not in content
            assert 'SECRET_STORED_MEMORY' not in content
        finally:
            page.unlink(missing_ok=True)
        exported = io.StringIO()
        view.cli(conn, ['export', '--hours', '1', '--consent-text-version', 'v2026.12'], out=exported)
        lines = [json.loads(line) for line in exported.getvalue().splitlines()]
        # Only ALICE's non-tool, non-memory rows (model + check) are exported; BOB (unconsented), kind=='tool',
        # system prompt, and Stored memory data are all strictly excluded (P0-3).
        assert [line['kind'] for line in lines] == ['model', 'check']
        assert all('scope' not in line and line['account'] == view.account(ALICE) for line in lines)
        assert 'SECRET_STORED_MEMORY' not in exported.getvalue()
        assert 'system' not in lines[0]['input']
        # Wrong consent version exports nothing.
        wrong_ver = io.StringIO()
        view.cli(conn, ['export', '--hours', '1', '--consent-text-version', 'v-other'], out=wrong_ver)
        assert wrong_ver.getvalue() == ''
        with view.reader(conn) as cursor:
            refused(cursor.connection, "INSERT INTO cj_lio_turn_trace(scope) VALUES('x')", sqlstate='25006|42501')
    with runtime() as conn:
        try:
            view.cli(conn, ['runs'], out=io.StringIO())
        except RuntimeError as error:
            assert str(error) == 'lio_trace_reader_does_not_see_every_scope'
        else:
            raise AssertionError('a row-limited role read the trace as if it were empty')
    print('PASS reader: lists, one RUN, one conversation (HTML), export; 0070 consent gated + memory stripped; read-only')

    # --- retention: expired rows vanish for the reader, and any runtime connection blanks them -------------
    with owner() as conn:
        conn.execute('ALTER TABLE cj_lio_turn_trace DISABLE TRIGGER cj_lio_turn_trace_stamp')
        conn.execute("UPDATE cj_lio_turn_trace SET created_at=created_at-interval '31 days',"
                     "expires_at=expires_at-interval '31 days' WHERE scope=%s AND kind='tool'", (ALICE,))
        conn.execute('ALTER TABLE cj_lio_turn_trace ENABLE TRIGGER cj_lio_turn_trace_stamp')
        with view.reader(conn) as cursor:
            assert [r['kind'] for r in view.run(cursor, 'run-a1', consent_text_version='v2026.12')] == ['model', 'check']
    assert sink.purge(BOB) == 1                                                 # Bob's connection blanks Alice's
    assert sink.purge(BOB) == 0
    blanked = ('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s AND erased_at IS NOT NULL '
               "AND input='{}' AND output IS NULL AND meta='{}'")
    with owner() as conn:
        assert conn.execute(blanked, (ALICE,)).fetchone()[0] == 1
    print('PASS expired rows are hidden from readers and their content is blanked through any account')

    # --- erasure: the account's own erase, and the receipt cascade the account hook relies on ----------------
    with runtime() as conn, conn.transaction():
        bound(conn, BOB)
        assert cj_trace.erase_scope(conn.cursor()) == 1
    with owner() as conn:
        assert conn.execute(blanked, (BOB,)).fetchone()[0] == 1
        assert conn.execute(blanked, (ALICE,)).fetchone()[0] == 1                 # only the expired one
        with view.reader(conn) as cursor:
            assert view.run(cursor, 'run-b1', consent_text_version='v2026.12') == []
        # Now grant 0070 consent for BOB so downstream check_attempt_ids / check_erase_scope_boundary can inspect BOB's new rows.
        conn.execute(
            "INSERT INTO public.cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) "
            "VALUES(%s,1,'granted','v2026.12','trace-pg-grant-bob')",
            (BOB,),
        )
        # The account hook deletes receipts as cj_local_cleanup, which has no privilege on the trace table: the
        # cascade must still go through (referential actions bypass grants and row security).
        with conn.transaction():
            conn.execute('CREATE POLICY t2646 ON cj_message_receipt FOR ALL TO cj_local_cleanup USING(true)')
            conn.execute('SET LOCAL ROLE cj_local_cleanup')
            refused(conn, 'SELECT 1 FROM cj_lio_turn_trace')
            assert conn.execute("DELETE FROM cj_message_receipt WHERE scope=%s AND run_id='run-a1'",
                                (ALICE,)).rowcount == 1
            conn.execute('RESET ROLE')
            conn.execute('DROP POLICY t2646 ON cj_message_receipt')
        assert conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s', (ALICE,)).fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM cj_lio_turn_trace').fetchone()[0] == 1     # Bob's blanked row
    print('PASS erase_scope blanks one account; the cleanup role deleting the RUN receipt cascades its trace')

    # --- writer failure never raises; down refuses while rows exist, then reverts cleanly ------------------
    cj_trace.record(binding(ALICE, 'run-missing'), 'note', 'harness.context', input={})   # FK: no such RUN
    sink.drain()
    assert sink.failed == 1
    cj_trace.record(binding(ALICE, 'run-a2'), 'note', 'harness.context', input={})
    sink.drain()
    check_erasure_floor(owner, runtime, sink)
    check_turn_usage(owner, runtime, sink)
    check_attempt_ids(owner, runtime, sink)
    check_erase_scope_boundary(owner, runtime, sink)
    migrations = migrate.load()
    with owner() as conn:
        try:
            migrate.down(conn, migrations, 68)
        except psycopg.Error as error:
            assert 'down refused' in str(error)
        else:
            raise AssertionError('down dropped retained trace rows')
        conn.execute("DELETE FROM cj_message_receipt WHERE run_id='run-a2'")
        conn.execute('DELETE FROM public.cj_lio_chat_review_consent')
        migrate.down(conn, migrations, 68)
        assert conn.execute("SELECT to_regclass('public.cj_lio_turn_trace')").fetchone()[0] is None
        migrate.up(conn, migrations, 69)
        assert conn.execute("SELECT to_regclass('public.cj_lio_turn_trace')").fetchone()[0] is not None
    cj_trace.uninstall()
    print('PASS a failed write is counted, not raised; down refuses retained rows, then drops the table; up again')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
