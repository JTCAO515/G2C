"""Read-only counts behind the Hong Kong memory-erasure 503s (P0, R lane note r-p0-memory-erasure-503.md).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like signin_db_tool.py;
standalone (psycopg and the standard library only), because deploy/release-tools/memory-erasure-readback.py sends
its source on stdin to `python -B -`. It takes no input: every statement is fixed here, nothing from argv reaches SQL.

One REPEATABLE READ READ ONLY transaction as the superuser operator (the tables are FORCE RLS: anyone else would read
zero rows), statement_timeout 20s per statement and a 90 s limit on the whole read checked between batches; it holds
AccessShareLock while it runs, so not during a deployment or migration. Prints one JSON line of counts, states, cleanup
target names and top-level JSON key names. Never printed: account, scope, subject, item, operation, action or run
identifiers, digests, row content or any JSON value. Scopes are only counted, never listed.

  cleanup   cj_cleanup_operation rows with purpose 'memory' (total, blocked) and their cj_cleanup_step rows by
            (target, state); operations without any step row are counted too
  erasure   cj_memory_erasure_fence rows by kind, cj_memory_erasure_manifest rows, and the cj_memory_item status of
            each manifest item ('missing' when the item row is gone)
  inputs    for the scopes named in the manifest: the stored original model inputs of cj_run_record
            (usage_input_bytes), cj_run_step_usage and cj_run_metered_operation (input_bytes; per operation kind),
            grouped by their set of top-level JSON keys. Like the cleanup plan (memory_payload_plan.read_plan) a run
            without a usage command is not an input: counted as <no_usage>. Erased (input NULL under a command),
            oversize, non-JSON and non-object inputs are counted by class
"""
import json
from pathlib import Path
import re
import sys
import time

import psycopg

MAX_INPUT = 1024 * 1024   # larger inputs are counted as 'oversize' and never fetched
BATCH = 20                # at most 20 MiB of inputs in hand: the PG container's limit is 768 MiB, shared with PG
DEADLINE = 90             # seconds for the whole read
# A cleanup target or a top-level key is printed only when it looks like a field name; anything else is '<other>'.
TARGET = re.compile(r'[a-z][a-z0-9_-]{0,40}(/[a-z][a-z0-9_-]{0,60})?')
KEY = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,39}')
HEXLIKE = re.compile(r'[0-9A-Fa-f_]{16,}|.*[0-9]{6,}.*')   # digests and ids are '<other>' even when KEY matches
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
# (table, input column, command column, kind expression): fixed only. The command columns are the ones read_plan
# requires; cj_run_metered_operation.kind is one of model/tool/memory (0017), read_plan compares only 'model'.
INPUTS = (('cj_run_record', 'usage_input_bytes', 'usage_command_bytes', "''"),
          ('cj_run_step_usage', 'input_bytes', 'command_bytes', "''"),
          ('cj_run_metered_operation', 'input_bytes', 'command_bytes', 't.kind'))
INPUT_ROWS = """
SELECT {kind},
       CASE WHEN t.{command} IS NULL THEN 'no_usage' WHEN t.{column} IS NULL THEN 'erased'
            WHEN octet_length(t.{column})>%s THEN 'oversize' ELSE 'read' END,
       CASE WHEN t.{command} IS NOT NULL AND octet_length(t.{column})<=%s THEN t.{column} END
FROM {table} t WHERE t.scope IN (SELECT DISTINCT scope FROM cj_memory_erasure_manifest)
"""
OPERATION_KINDS = ('', 'model', 'tool', 'memory')


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)   # transaction() below opens the one READ ONLY block
    raise RuntimeError('local database operator unavailable')


def _name(value, pattern):
    ok = isinstance(value, str) and pattern.fullmatch(value) and not (pattern is KEY and HEXLIKE.fullmatch(value))
    return value if ok else '<other>'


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


def inputs(db, table, column, command, kind, deadline):
    classes = {}
    with db.cursor(name='c9_' + table) as rows:   # server-side cursor: inputs arrive in batches
        rows.execute(INPUT_ROWS.format(table=table, column=column, command=command, kind=kind), (MAX_INPUT, MAX_INPUT))
        while True:
            if time.monotonic() > deadline:
                raise RuntimeError('read took longer than %d s' % DEADLINE)
            batch = rows.fetchmany(BATCH)
            if not batch:
                break
            for operation, state, raw in batch:
                label = _keys(raw) if state == 'read' else '<' + state + '>'
                if operation:
                    label = (operation if operation in OPERATION_KINDS else '<other>') + ':' + label
                _add(classes, label)
    return dict(sorted(classes.items(), key=lambda pair: (-pair[1], pair[0])))


def readback(db):
    deadline = time.monotonic() + DEADLINE
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_setting('transaction_read_only')='on'").fetchone()[0] is not True:
            raise RuntimeError('read-only transaction required')
        if db.execute("SELECT current_setting('is_superuser')='on'").fetchone()[0] is not True:
            raise RuntimeError('local PostgreSQL operator required')   # FORCE RLS would show zero rows
        total, blocked, no_step, subjects = db.execute(CLEANUP_OPERATIONS).fetchone()
        steps = {}
        for target, state, n in db.execute(CLEANUP_STEPS).fetchall():
            _add(steps, _name(target, TARGET) + ' ' + (state if state in STATES else '<other>'), n)
        fence = {(kind if KEY.fullmatch(kind) else '<other>'): n for kind, n in db.execute(FENCE).fetchall()}
        manifest, scopes = db.execute(MANIFEST).fetchone()
        items = {(s if s in ITEM_STATES + ('missing',) else '<other>'): n for s, n in db.execute(ITEMS).fetchall()}
        found = {table + '.' + column: inputs(db, table, column, command, kind, deadline)
                 for table, column, command, kind in INPUTS}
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
