"""#2645: compare the new chain's turn notes and the operator totals on a fresh private PG.

From the repository root: CJ_ENV=local PYTHONPATH=. uv run --locked python -B backend/cj_api/tests/lio_history_trace_pg.py
Uses the signed worker fixture's canned usage and cj_trace recorders, never a provider. No direct SQL insertion of token
counts. Also covers the #2645 review P2 gap: when one column is missing (NULL), peer columns are still checked strictly
and missing values are never conflated with zero or reconstructed from cache_miss_tokens or a partial note.
"""
from contextlib import contextmanager
import io
import json
import os
from unittest.mock import patch

import psycopg

import cj_trace
from cj_trace import redact_value, view
from cj_api.local_app import ISSUER, scope_for
from backend.trace.tests.trace_pg import Sink
import lio_harness_pg as fixture
from lio_harness_pg import check_harness

COLUMNS = ('input_tokens', 'output_tokens', 'cached_tokens')
NOTE_KEYS = ('prompt_tokens', 'completion_tokens', 'cache_hit_tokens')
_REAL_PATCH = patch


def derive_note_usage(calls):
    """Sum (prompt_tokens, completion_tokens, cache_hit_tokens) without turning None into 0 or reading cache_miss."""
    if not calls:
        return (None, None, None)
    totals = []
    for key in NOTE_KEYS:
        values = [call.get(key) for call in calls]
        if all(type(value) is int and value >= 0 for value in values):
            totals.append(sum(values))
        else:
            totals.append(None)
    return tuple(totals)


def check_column_pair(label, observed, expected):
    """Assert every column independently, even when a peer column is None (never conflate None with 0 or bool)."""
    assert len(observed) == len(expected) == 3, (label, observed, expected)
    statuses = {}
    for name, got, want in zip(COLUMNS, observed, expected):
        assert type(got) is type(want) and got == want, f'{label}: {name} got {got!r}, expected {want!r}'
        statuses[name] = 'MISSING' if got is None else 'MATCH'
    return statuses


def check_usage_helper_self_test():
    """Verify check_column_pair catches peer mismatches and None/0 confusion when any column is missing."""
    passing = (
        ((100, 20, 64), (100, 20, 64)),
        ((100, 20, None), (100, 20, None)),
        ((None, 20, 64), (None, 20, 64)),
        ((None, None, None), (None, None, None)),
        ((100, 20, 0), (100, 20, 0)),
    )
    for observed, expected in passing:
        check_column_pair('self-pass', observed, expected)
    failing = (
        ((None, 20, 99), (None, 20, 64)),    # input missing: cached mismatch must still fail
        ((99, 20, None), (100, 20, None)),   # cached missing: input mismatch must still fail
        ((100, 99, None), (100, 20, None)),  # cached missing: output mismatch must still fail
        ((100, 20, 0), (100, 20, None)),     # missing cached must not match 0
        ((100, 20, None), (100, 20, 0)),     # zero cached must not match missing
        ((0, 20, 64), (None, 20, 64)),       # missing input must not match 0
        ((None, 20, 64), (0, 20, 64)),       # zero input must not match missing
        ((100, 20, False), (100, 20, 0)),    # bool must not match int 0
    )
    for observed, expected in failing:
        try:
            check_column_pair('self-fail', observed, expected)
        except AssertionError:
            continue
        raise AssertionError(f'check_column_pair accepted mismatched columns: {observed!r} vs {expected!r}')
    print('PASS column assertion helper self-test: peer columns checked on single/double missing, None != 0',
          flush=True)


def _rewrite_wire_usage(wire_fn, usage_by_id):
    async def wrapped(config, raw, guard, observation, *, send_under_fence=None):
        async for chunk in wire_fn(config, raw, guard, observation, send_under_fence=send_under_fence):
            if isinstance(chunk, bytes) and chunk.startswith(b'data: {') and chunk.endswith(b'\n\ndata: [DONE]\n\n'):
                body = json.loads(chunk[len(b'data: '):-len(b'\n\ndata: [DONE]\n\n')])
                if body.get('id') in usage_by_id:
                    body['usage'] = usage_by_id[body['id']]
                    chunk = ('data: ' + json.dumps(body, ensure_ascii=False) + '\n\ndata: [DONE]\n\n').encode('utf-8')
            yield chunk
    return wrapped


@contextmanager
def _patched_fixture_wire(usage_by_id):
    def patch_hook(target, *args, **kwargs):
        if target == 'cj_agent.provider._m4_wire' and args:
            return _REAL_PATCH(target, _rewrite_wire_usage(args[0], usage_by_id), *args[1:], **kwargs)
        return _REAL_PATCH(target, *args, **kwargs)
    patch_hook.dict = _REAL_PATCH.dict
    patch_hook.object = _REAL_PATCH.object

    with _REAL_PATCH.object(fixture, 'patch', patch_hook):
        yield


def _usage_tuple(total):
    return (total['input_tokens'], total['output_tokens'], total['cached_tokens'])


def check_single_column_missing_matrix(database, root, sink):
    """Exercise single-column and double-column missing cases through cj_trace recorders + PgSink (no token SQL INSERT)."""
    subject = 'trace-2645-matrix'
    scope = scope_for(ISSUER, subject)
    chat = 'chat-2645-matrix'
    cases = (
        # run_id, model_usages (tuple of dicts or None for no attach_usage), note_calls (or None), include_tool, expected
        ('run-2645-col-input-only', ({'input_tokens': 120, 'output_tokens': 15},), None, False, (120, 15, None)),
        ('run-2645-col-cached-only', ({'output_tokens': 15, 'cached_tokens': 48},), None, False, (None, 15, 48)),
        ('run-2645-col-both-missing', (None,), None, False, (None, None, None)),
        ('run-2645-col-partial-no-backfill', ({'output_tokens': 15},),
         [{'kind': 'model', 'key': 'model.tool_turn.0', 'prompt_tokens': 100, 'completion_tokens': 20,
           'cache_hit_tokens': 64}], False, (None, 15, None)),
        ('run-2645-col-tool-input-missing', ({'input_tokens': 100, 'output_tokens': 20, 'cached_tokens': 64},
                                             {'output_tokens': 20, 'cached_tokens': 12}), None, True, (None, 40, 76)),
        ('run-2645-col-tool-cached-missing', ({'input_tokens': 100, 'output_tokens': 20, 'cached_tokens': 64},
                                              {'input_tokens': 137, 'output_tokens': 20}), None, True, (237, 40, None)),
        ('run-2645-note-cached-missing', (None,),
         [{'kind': 'model', 'key': 'model.tool_turn.0', 'prompt_tokens': 100, 'completion_tokens': 20,
           'cache_hit_tokens': None, 'cache_miss_tokens': 36}], False, (100, 20, None)),
        ('run-2645-note-input-missing', (None,),
         [{'kind': 'model', 'key': 'model.tool_turn.0', 'prompt_tokens': None, 'completion_tokens': 20,
           'cache_hit_tokens': 64}], False, (None, None, None)),
        ('run-2645-note-both-missing', (None,),
         [{'kind': 'model', 'key': 'model.tool_turn.0', 'prompt_tokens': None, 'completion_tokens': 0,
           'cache_hit_tokens': None}], False, (None, None, None)),
        ('run-2645-note-cached-zero', (None,),
         [{'kind': 'model', 'key': 'model.tool_turn.0', 'prompt_tokens': 81, 'completion_tokens': 20,
           'cache_hit_tokens': 0, 'cache_miss_tokens': 81}], False, (81, 20, 0)),
    )
    conninfo = json.loads((root / 'connection.json').read_text())
    with psycopg.connect(**conninfo, autocommit=True) as conn:
        conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
        conn.execute("INSERT INTO cj_message_chat(scope,conversation_id,generation,epoch,active) "
                     "VALUES(%s,%s,'g',0,true) ON CONFLICT DO NOTHING", (scope, chat))
        for seq, (run_id, _, _, _, _) in enumerate(cases, start=1):
            conn.execute('INSERT INTO cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,'
                         "input_sha256,raw_input) VALUES(%s,%s,%s,'g',%s,%s,%s,%s)",
                         (scope, 'msg-' + run_id, chat, seq, run_id, '0' * 64, b'{}'))

    cj_trace.install(sink, lambda name: scope_for(ISSUER, name))
    try:
        with _REAL_PATCH.dict(os.environ, {cj_trace.SWITCH: '1', cj_trace.SUBJECTS: json.dumps([subject])}):
            for run_id, model_usages, note_calls, include_tool, _ in cases:
                turn = type('TurnBinding', (), dict(scope=scope, run_id=run_id, conversation_id=chat,
                                                    message_id='msg-' + run_id))()
                for index, usage in enumerate(model_usages):
                    call = cj_trace.begin(turn, kind='model', name='model.tool_turn', raw=b'{}',
                                          attempt_id=f'{run_id}-a{index}')
                    if usage is not None:
                        cj_trace.attach_usage(call, **usage)
                    list(cj_trace.observe(call, iter(['ok'])))
                if include_tool:
                    tool = cj_trace.begin(turn, kind='tool', name='tool.visitor_fact', raw=b'{}',
                                          attempt_id=f'{run_id}-t0')
                    list(cj_trace.observe(tool, iter(['ok'])))
                if note_calls is not None:
                    cj_trace.record(turn, 'note', 'harness.turn', input=dict(run_id=run_id, calls=note_calls))
        sink.drain()
        assert not sink.failed and not sink.dropped, (sink.failed, sink.dropped)
    finally:
        cj_trace.uninstall()

    with psycopg.connect(**conninfo) as conn:
        with view.reader(conn) as cursor:
            by_run = {row['run_id']: row for row in view.runs(cursor, limit=200)}
        for run_id, _, _, _, expected in cases:
            assert run_id in by_run, f'missing matrix run {run_id}'
            observed = _usage_tuple(by_run[run_id])
            statuses = check_column_pair(run_id, observed, expected)
            print(run_id, 'operator', observed, 'expected', expected, statuses, flush=True)
        out = io.StringIO()
        assert view.cli(conn, ['runs', '--limit', '200'], out=out) == 0
        lines = out.getvalue().splitlines()
        input_line = next(line for line in lines if '  run-2645-col-input-only  ' in line)
        assert 'tokens_in=120 out=15' in input_line and 'cached=' not in input_line, input_line
        cached_line = next(line for line in lines if '  run-2645-col-cached-only  ' in line)
        assert 'cached=48 out=15' in cached_line and 'tokens_in=' not in cached_line, cached_line
        both_line = next(line for line in lines if '  run-2645-col-both-missing  ' in line)
        assert all(flag not in both_line for flag in ('tokens_in=', 'cached=', 'out=')), both_line
    print(f'PASS single/double missing column matrix: {len(cases)}/{len(cases)} RUNs matched per column', flush=True)


def check_trace(api, headers, database, auth, subject, scope, memory, root, *,
                wire_usage=None, expected_calls=None, run_column_matrix=True):
    check_usage_helper_self_test()
    sink = Sink(database)
    subjects = [fixture.SUBJECT + tag for tag in ('answered', 'lookup', 'masked')]
    # Seed 0070 separate chat-review consent BEFORE harness runs so view.run() satisfies P0-01 consent gate.
    with psycopg.connect(**json.loads((root / 'connection.json').read_text())) as conn:
        for idx, name in enumerate(subjects, 1):
            sc = scope_for(ISSUER, name)
            conn.execute("INSERT INTO public.cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING", (sc,))
            conn.execute(
                "INSERT INTO public.cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) "
                "VALUES(%s,1,'granted','v2026.12',%s) ON CONFLICT DO NOTHING",
                (sc, f'lio-history-trace-grant-{idx}'),
            )
    cj_trace.install(sink, lambda name: scope_for(ISSUER, name))
    try:
        with _REAL_PATCH.dict(os.environ, {cj_trace.SWITCH: '1', cj_trace.SUBJECTS: json.dumps(subjects)}):
            if wire_usage is None:
                check_harness(api, headers, database, auth, subject, scope, memory, root)
            else:
                with _patched_fixture_wire(wire_usage):
                    check_harness(api, headers, database, auth, subject, scope, memory, root)
        sink.drain()
        assert not sink.failed and not sink.dropped
    finally:
        cj_trace.uninstall()

    default_calls = {
        'harness-answered': [(100, 20, 64, 36)],
        'harness-lookup': [(100, 20, 64, 36), (100, 20, 64, 36)],
        'harness-masked': [(100, 20, 64, 36)],
        'harness-masked-again': [(100, 20, 64, 36)],
    }
    expected = dict(default_calls if expected_calls is None else expected_calls)
    with psycopg.connect(**json.loads((root / 'connection.json').read_text())) as conn, view.reader(conn) as cursor:
        for total in view.runs(cursor):
            if not total['run_id'] or total['run_id'].startswith('run-2645-'):
                continue
            rows = view.run(cursor, total['run_id'], consent_text_version='v2026.12')
            note, = [row['input'] for row in rows if row['name'] == 'harness.turn']
            mid = note['message_id']
            want_calls = expected.pop(mid)
            count = len(want_calls)
            assert note['run_id'] == redact_value(total['run_id']), (note['run_id'], total['run_id'])
            assert note['stretch']['turns'] == int(mid == 'harness-masked-again')
            assert [section['number'] for section in note['sections']] == ['1', '2', '3', '4', '5a', '5', '6', '7']
            calls = [call for call in note['calls'] if call['kind'] == 'model']
            assert len([row for row in rows if row['kind'] == 'model']) == count
            assert [call['key'] for call in calls] == [f'model.tool_turn.{i}' for i in range(count)]
            assert [(call['prompt_tokens'], call['completion_tokens'], call['cache_hit_tokens'],
                     call['cache_miss_tokens']) for call in calls] == want_calls, (mid, calls, want_calls)
            # Check every column independently even when cached_tokens (or another column) is None.
            observed = _usage_tuple(total)
            derived = derive_note_usage(calls)
            statuses = check_column_pair(mid, observed, derived)
            label = 'MISSING' if all(s == 'MISSING' for s in statuses.values()) else (
                'PARTIAL' if 'MISSING' in statuses.values() else 'MATCH')
            print(mid, 'note in/out/cached', derived, 'operator', observed, label, statuses, flush=True)
        assert not expected, expected

    if run_column_matrix:
        check_single_column_missing_matrix(database, root, sink)


def run_missing_wire_case():
    """Reproduce the 2026-12-12 review receipts: explicit 0 hit, tool call with missing hit, consecutive NULL/0."""
    wire_usage = {
        'harness-answered-1': dict(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                   prompt_tokens_details=dict(cached_tokens=0)),
        'harness-lookup-1': dict(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                 prompt_tokens_details=dict(cached_tokens=64)),
        'harness-lookup-2': dict(prompt_tokens=137, completion_tokens=20, total_tokens=157),
        'harness-masked-1': dict(prompt_tokens=81, completion_tokens=20, total_tokens=101),
        # lio_harness_pg reuses mid='harness-masked' and appends to packets for the follow-up turn.
        'harness-masked-2': dict(prompt_tokens=81, completion_tokens=20, total_tokens=101,
                                 prompt_tokens_details=dict(cached_tokens=0)),
    }
    expected_calls = {
        'harness-answered': [(100, 20, 0, 100)],
        'harness-lookup': [(100, 20, 64, 36), (137, 20, None, None)],
        'harness-masked': [(81, 20, None, None)],
        'harness-masked-again': [(81, 20, 0, 81)],
    }

    def check_missing(api, headers, database, auth, subject, scope, memory, root):
        return check_trace(api, headers, database, auth, subject, scope, memory, root,
                           wire_usage=wire_usage, expected_calls=expected_calls, run_column_matrix=False)

    with patch.object(fixture, 'check_harness', check_missing):
        fixture.main()


if __name__ == '__main__':
    with patch.object(fixture, 'check_harness', check_trace):
        fixture.main()
    run_missing_wire_case()
