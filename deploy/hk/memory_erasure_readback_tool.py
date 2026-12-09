"""Read-only counts behind the Hong Kong memory-erasure 503s (P0, R lane note r-p0-memory-erasure-503.md).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like signin_db_tool.py;
standalone (psycopg and the standard library only), because deploy/release-tools/memory-erasure-readback.py passes
it with `python -B -c`. It takes no input: every statement is fixed here, nothing from stdin or argv reaches SQL.

One REPEATABLE READ READ ONLY transaction, statement_timeout 20s. Prints one JSON line of counts, states, cleanup
target names and top-level JSON key names. Never printed: account, scope, subject, item, operation, action or run
identifiers, digests, row content or any JSON value. Scopes are only counted, never listed.

  cleanup   cj_cleanup_operation rows with purpose 'memory' (total, blocked) and their cj_cleanup_step rows by
            (target, state); operations without any step row are counted too
  erasure   cj_memory_erasure_fence rows by kind, cj_memory_erasure_manifest rows, and the cj_memory_item status of
            each manifest item ('missing' when the item row is gone)
  inputs    for the scopes named in the manifest: the stored original model inputs of cj_run_record
            (usage_input_bytes), cj_run_step_usage and cj_run_metered_operation (input_bytes), grouped by their set of
            top-level JSON keys; erased (NULL), oversize, non-JSON and non-object inputs are counted by class
"""
import json
from pathlib import Path
import re
import sys

import psycopg

MAX_INPUT = 4 * 1024 * 1024   # larger inputs are counted as 'oversize' and never fetched
BATCH = 200
# A cleanup target or a top-level key is printed only when it looks like a field name; anything else is '<other>'.
TARGET = re.compile(r'[a-z][a-z0-9_-]{0,40}(/[a-z][a-z0-9_-]{0,60})?')
KEY = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,63}')
STATES = ('in_progress', 'unknown', 'failed', 'confirmed')
ITEM_STATES = ('active', 'candidate', 'disabled', 'withdrawn')

CLEANUP_OPERATIONS = """
SELECT count(*), count(*) FILTER (WHERE blocked),
       count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM cj_cleanup_step s
                                          WHERE (s.subject_digest,s.operation_id)=(o.subject_digest,o.operation_id))),
       count(DISTINCT subject_digest)
FROM cj_cleanup_operation o WHERE purpose='memory'
"""
CLEANUP_STEPS = """
SELECT s.target, s.state, count(*)
FROM cj_cleanup_step s JOIN cj_cleanup_operation o USING (subject_digest, operation_id)
WHERE o.purpose='memory' GROUP BY s.target, s.state ORDER BY s.target, s.state
"""
FENCE = "SELECT kind, count(*) FROM cj_memory_erasure_fence GROUP BY kind ORDER BY kind"
MANIFEST = "SELECT count(*), count(DISTINCT scope) FROM cj_memory_erasure_manifest"
ITEMS = """
SELECT coalesce(i.status, 'missing'), count(*)
FROM cj_memory_erasure_manifest m LEFT JOIN cj_memory_item i ON (i.scope, i.item_id)=(m.scope, m.item_id)
GROUP BY 1 ORDER BY 1
"""
# (table, column): fixed pairs only.
INPUTS = (('cj_run_record', 'usage_input_bytes'), ('cj_run_step_usage', 'input_bytes'),
          ('cj_run_metered_operation', 'input_bytes'))
INPUT_ROWS = """
SELECT CASE WHEN t.{column} IS NULL THEN 'erased' WHEN octet_length(t.{column})>%s THEN 'oversize' ELSE 'read' END,
       CASE WHEN t.{column} IS NOT NULL AND octet_length(t.{column})<=%s THEN t.{column} END
FROM {table} t WHERE t.scope IN (SELECT DISTINCT scope FROM cj_memory_erasure_manifest)
"""


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)   # transaction() below opens the one READ ONLY block
    raise RuntimeError('local database operator unavailable')


def _name(value, pattern):
    return value if isinstance(value, str) and pattern.fullmatch(value) else '<other>'


def _keys(raw):
    """The class of one stored input: its sorted top-level key names, or 'not_json' / 'not_object'."""
    try:
        value = json.loads(bytes(raw).decode('utf-8'))
    except (ValueError, UnicodeError, RecursionError):
        return 'not_json'
    if type(value) is not dict:
        return 'not_object'
    return ','.join(sorted({_name(key, KEY) for key in value}))


def _add(counts, key, n=1):
    counts[key] = counts.get(key, 0) + n


def inputs(db, table, column):
    classes = {}
    with db.cursor(name='c9_' + table) as rows:   # server-side cursor: inputs arrive in batches
        rows.execute(INPUT_ROWS.format(table=table, column=column), (MAX_INPUT, MAX_INPUT))
        while True:
            batch = rows.fetchmany(BATCH)
            if not batch:
                break
            for kind, raw in batch:
                _add(classes, _keys(raw) if kind == 'read' else '<' + kind + '>')
    return dict(sorted(classes.items(), key=lambda pair: (-pair[1], pair[0])))


def readback(db):
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_setting('transaction_read_only')='on'").fetchone()[0] is not True:
            raise RuntimeError('read-only transaction required')
        total, blocked, no_step, subjects = db.execute(CLEANUP_OPERATIONS).fetchone()
        steps = {}
        for target, state, n in db.execute(CLEANUP_STEPS).fetchall():
            _add(steps, _name(target, TARGET) + ' ' + (state if state in STATES else '<other>'), n)
        fence = {(kind if KEY.fullmatch(kind) else '<other>'): n for kind, n in db.execute(FENCE).fetchall()}
        manifest, scopes = db.execute(MANIFEST).fetchone()
        items = {(s if s in ITEM_STATES + ('missing',) else '<other>'): n for s, n in db.execute(ITEMS).fetchall()}
        found = {table + '.' + column: inputs(db, table, column) for table, column in INPUTS}
    return dict(
        cleanup=dict(memory_operations=total, blocked=blocked, without_steps=no_step, subjects=subjects, steps=steps),
        erasure=dict(fence=fence, fence_action=fence.get('action', 0), manifest=manifest, manifest_scopes=scopes,
                     action_equals_manifest=fence.get('action', 0) == manifest, item_status=items),
        inputs=found)


def main():
    try:
        with operator() as db:
            if db.execute("SELECT current_database()='postgres'").fetchone()[0] is not True:
                raise RuntimeError('local PostgreSQL database required')
            print(json.dumps(dict(result='MEMORY_ERASURE_READBACK', **readback(db)), separators=(',', ':'),
                             sort_keys=True))
    except (psycopg.Error, OSError, ValueError, RuntimeError, KeyError) as error:
        # Only the class for database errors: their text can quote a value.
        detail = type(error).__name__ if isinstance(error, psycopg.Error) else str(error)
        print(json.dumps(dict(result='MEMORY_ERASURE_READBACK_FAILED', detail=detail)), file=sys.stderr)
        raise SystemExit(2)


if __name__ == '__main__':
    main()
