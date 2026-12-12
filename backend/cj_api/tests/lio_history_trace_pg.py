"""#2645: compare the new chain's turn notes and the operator totals on a fresh private PG.

From the repository root: CJ_ENV=local PYTHONPATH=. uv run --locked python -B backend/cj_api/tests/lio_history_trace_pg.py
Uses the signed worker fixture's canned usage, never a provider. No direct insertion of token counts.
"""
import json
import os
from unittest.mock import patch

import psycopg

import cj_trace
from cj_trace import view
from cj_api.local_app import ISSUER, scope_for
from backend.trace.tests.trace_pg import Sink
import lio_harness_pg as fixture
from lio_harness_pg import check_harness


def check_trace(api, headers, database, auth, subject, scope, memory, root):
    sink = Sink(database)
    subjects = [fixture.SUBJECT + tag for tag in ('answered', 'lookup', 'masked')]
    cj_trace.install(sink, lambda name: scope_for(ISSUER, name))
    try:
        with patch.dict(os.environ, {cj_trace.SWITCH: '1', cj_trace.SUBJECTS: json.dumps(subjects)}):
            check_harness(api, headers, database, auth, subject, scope, memory, root)
        sink.drain()
        assert not sink.failed and not sink.dropped
    finally:
        cj_trace.uninstall()

    with psycopg.connect(**json.loads((root / 'connection.json').read_text())) as conn, view.reader(conn) as cursor:
        expected = {'harness-answered': 1, 'harness-lookup': 2, 'harness-masked': 1, 'harness-masked-again': 1}
        for total in view.runs(cursor):
            rows = view.run(cursor, total['run_id'])
            note, = [row['input'] for row in rows if row['name'] == 'harness.turn']
            mid = note['message_id']
            count = expected.pop(mid)
            assert note['run_id'] == total['run_id']
            assert note['stretch']['turns'] == int(mid == 'harness-masked-again')
            assert [section['number'] for section in note['sections']] == ['1', '2', '3', '4', '5a', '5', '6', '7']
            calls = [call for call in note['calls'] if call['kind'] == 'model']
            assert len([row for row in rows if row['kind'] == 'model']) == count
            assert [call['key'] for call in calls] == [f'model.tool_turn.{i}' for i in range(count)]
            assert [(call['prompt_tokens'], call['cache_hit_tokens'], call['cache_miss_tokens'])
                    for call in calls] == [(100, 64, 36)] * count
            # Report the separate operator view without turning a missing column into a zero or a note-derived hit.
            observed = (total['input_tokens'], total['cached_tokens'])
            derived = (sum(c['prompt_tokens'] for c in calls), sum(c['cache_hit_tokens'] for c in calls))
            print(mid, 'note input/cached', derived, 'operator', observed,
                  'MISSING' if None in observed else 'MATCH' if observed == derived else 'MISMATCH')
            if None not in observed:
                assert observed == derived, mid
        assert not expected, expected


if __name__ == '__main__':
    with patch.object(fixture, 'check_harness', check_trace):
        fixture.main()
