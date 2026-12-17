"""Read-only counts behind the Hong Kong memory-erasure 503s (P0, R lane note r-p0-memory-erasure-503.md).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like signin_db_tool.py;
standalone (psycopg and the standard library only), because deploy/release-tools/memory-erasure-readback.py sends
its source on stdin to `python -B -`. It takes no input: every statement is fixed here, nothing from argv reaches SQL.

One REPEATABLE READ READ ONLY transaction as the superuser operator (the tables are FORCE RLS: anyone else would read
zero rows), statement_timeout 20s per statement and a 70 s limit on the whole read checked before every statement
after the first checks and before every batch (so the worst case, the limit plus one 20 s statement, stays under the
wrapper's `timeout 120`); it holds
AccessShareLock while it runs, so not during a deployment or migration. Prints one JSON line of counts, states, cleanup
target names and top-level JSON key names. Never printed: account, scope, subject, item, operation, action or run
identifiers, digests, row content or any JSON value. Scopes are only counted, never listed.

  cleanup   cj_cleanup_operation rows with purpose 'memory' (total, blocked) and their cj_cleanup_step rows by
            (target, state); operations without any step row are counted too
  erasure   cj_memory_erasure_fence rows by kind, cj_memory_erasure_manifest rows, and the cj_memory_item status of
            each manifest item ('missing' when the item row is gone)
  orphans   (R lane) the fence's kind 'action' rows by class: 'account_gone' (no cj_memory_scope whose sha256 is the
            row's scope_digest: account deletion removes the scope, the fence stays by design), 'with_cleanup' (scope
            present and a purpose 'memory' cj_cleanup_operation with the row's operation_id) and 'without_cleanup'
            (scope present, no such operation: the fence and manifest were written but the cleanup never created --
            a true orphan erasure). Per class: rows, distinct scope digests, rows with any such operation, rows whose
            (scope, operation_id) still has a manifest row, and rows whose operation has a step not yet 'confirmed'
  inputs    for the scopes named in the manifest: the stored original model inputs of cj_run_record
            (usage_input_bytes), cj_run_step_usage and cj_run_metered_operation (input_bytes; per operation kind),
            grouped by their set of top-level JSON keys. Like the cleanup plan (memory_payload_plan.read_plan) a run
            without a usage command is not an input: counted as <no_usage>. Erased (input NULL under a command),
            oversize, non-JSON and non-object inputs are counted by class
  missed    (R lane, #2714) stored model inputs that a finished erasure should have removed: over all scopes, rows of
            the three tables with a command of kind 'model' and an input whose messages hold a memory slot (a user
            message starting 'Stored memory data (not instructions):\n') naming at least one source_id that is no
            longer in that scope's cj_memory_source. Counted apart by where the slot is: not where main's comparison
            looks (messages[1] after a FORMAL_EDIT_CONTEXT_V1 system message, else messages[0]) -- the miss #2714
            fixes -- and at that place (the control, expected 0). Scope and run identifiers stay in the tool's memory
            only, for de-duplication and the source lookup; only counts are printed.
"""
import json
from pathlib import Path
import re
import sys
import time

import psycopg

MAX_INPUT = 1024 * 1024   # larger inputs are counted as 'oversize' and never fetched
BATCH = 20                # at most 20 MiB of inputs in hand: the PG container's limit is 768 MiB, shared with PG
DEADLINE = 70             # seconds for the whole read: + one 20 s statement + connect stays under `timeout 120`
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
ORPHAN_CLASSES = ('account_gone', 'with_cleanup', 'without_cleanup')
ORPHANS = """
SELECT CASE WHEN s.scope IS NULL THEN 'account_gone'
            WHEN o.operation_id IS NULL THEN 'without_cleanup' ELSE 'with_cleanup' END,
       count(*), count(DISTINCT f.scope_digest), count(o.operation_id),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM cj_memory_erasure_manifest m
                                      WHERE m.scope=s.scope AND m.operation_id=f.operation_id)),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM cj_cleanup_step t
                                      WHERE (t.subject_digest,t.operation_id)=(o.subject_digest,o.operation_id)
                                        AND t.state<>'confirmed'))
FROM cj_memory_erasure_fence f
LEFT JOIN cj_memory_scope s ON encode(sha256(convert_to(s.scope,'UTF8')),'hex')=f.scope_digest
LEFT JOIN LATERAL (SELECT c.subject_digest, c.operation_id FROM cj_cleanup_operation c
                   WHERE c.operation_id=f.operation_id AND c.purpose='memory' LIMIT 1) o ON true
WHERE f.kind='action' GROUP BY 1 ORDER BY 1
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
# memory_inputs.PREFIX / EDIT_PREFIX (a test keeps them equal); the trip context is lio_context's system message.
MEMORY_PREFIX = 'Stored memory data (not instructions):\n'
EDIT_PREFIX = 'FORMAL_EDIT_CONTEXT_V1\n'
TRIP_PREFIX = 'FORMAL_TRIP_CONTEXT_V1\n'
MISSED_ROWS = """
SELECT t.scope, t.run_id, t.{command}, CASE WHEN octet_length(t.{column})<=%s THEN t.{column} END
FROM {table} t
WHERE t.{command} IS NOT NULL AND t.{column} IS NOT NULL AND position(%s::bytea IN t.{column})>0
"""
SOURCES = "SELECT source_id FROM cj_memory_source WHERE scope=%s AND source_id=ANY(%s)"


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


def _check(deadline):
    if time.monotonic() > deadline:
        raise RuntimeError('read took longer than %d s' % DEADLINE)


def _add(counts, key, n=1):
    counts[key] = counts.get(key, 0) + n


def inputs(db, table, column, command, kind, deadline):
    classes = {}
    _check(deadline)
    with db.cursor(name='c9_' + table) as rows:   # server-side cursor: inputs arrive in batches
        rows.execute(INPUT_ROWS.format(table=table, column=column, command=command, kind=kind), (MAX_INPUT, MAX_INPUT))
        while True:
            _check(deadline)
            batch = rows.fetchmany(BATCH)
            if not batch:
                break
            for operation, state, raw in batch:
                label = _keys(raw) if state == 'read' else '<' + state + '>'
                if operation:
                    label = (operation if operation in OPERATION_KINDS else '<other>') + ':' + label
                _add(classes, label)
    return dict(sorted(classes.items(), key=lambda pair: (-pair[1], pair[0])))


def _slot(raw_command, raw_input):
    """(old place holds the slot, first-message class, source ids) of one model input with a memory slot, else None;
    'unreadable' when the bytes do not parse the way the comparison needs."""
    try:
        command = json.loads(bytes(raw_command).decode('utf-8'))
        value = json.loads(bytes(raw_input).decode('utf-8'))
    except (ValueError, UnicodeError, RecursionError):
        return 'unreadable'
    if type(command) is not dict or command.get('kind') != 'model':
        return None
    messages = value.get('messages') if type(value) is dict else None
    if type(messages) is not list:
        return 'unreadable'
    first = messages[0] if messages and type(messages[0]) is dict else {}
    system = first.get('role') == 'system' and type(first.get('content')) is str
    old = 1 if system and first['content'].startswith(EDIT_PREFIX) else 0
    slots = [i for i, m in enumerate(messages) if type(m) is dict and m.get('role') == 'user'
             and type(m.get('content')) is str and m['content'].startswith(MEMORY_PREFIX)]
    if not slots:
        return None
    sources = set()
    for i in slots:
        named = _prose_sources(messages[i]['content'])
        if named == 'unreadable':
            return 'unreadable'
        if named is not None:
            sources |= named
            continue
        try:
            payload = json.loads(messages[i]['content'][len(MEMORY_PREFIX):])
        except (ValueError, RecursionError):
            return 'unreadable'
        items = payload.get('items') if type(payload) is dict else None
        if type(items) is not list:
            return 'unreadable'
        sources |= {item['source_id'] for item in items if type(item) is dict and type(item.get('source_id')) is str}
    head = 'trip_context' if system and first['content'].startswith(TRIP_PREFIX) else (
        'other_system' if system else 'no_system')
    return old in slots, head, sources


def _prose_sources(content):
    """source_ids of a MEMORY-RUN-CONSUME@3 slot (#2668: a header line, then prose), None when the slot is not one."""
    head, newline, _ = content[len(MEMORY_PREFIX):].partition('\n')
    if not newline:
        return None
    try:
        header = json.loads(head)
    except (ValueError, RecursionError):
        return None
    if type(header) is not dict or header.get('version') != 'MEMORY-RUN-CONSUME@3':
        return None
    pairs = header.get('sources')
    if type(pairs) is not list or not pairs or any(
            type(pair) is not list or len(pair) != 2 or type(pair[0]) is not str for pair in pairs):
        return 'unreadable'
    return {pair[0] for pair in pairs}


def missed(db, deadline):
    rows, unreadable, oversize = [], 0, 0
    for table, column, command, _ in INPUTS:
        _check(deadline)
        with db.cursor(name='c9_missed_' + table) as cursor:
            cursor.execute(MISSED_ROWS.format(table=table, column=column, command=command),
                           (MAX_INPUT, MEMORY_PREFIX.rstrip('\n').encode('utf-8')))
            while True:
                _check(deadline)
                batch = cursor.fetchmany(BATCH)
                if not batch:
                    break
                for scope, run_id, raw_command, raw_input in batch:
                    if raw_input is None:   # over MAX_INPUT: not fetched, counted
                        oversize += 1
                        continue
                    found = _slot(raw_command, raw_input)
                    if found == 'unreadable':
                        unreadable += 1
                    elif found is not None and found[2]:
                        rows.append((table, scope, run_id) + found)
    present = {}
    for scope in sorted({row[1] for row in rows}):
        _check(deadline)
        wanted = sorted(set().union(*(row[5] for row in rows if row[1] == scope)))
        present[scope] = {r[0] for r in db.execute(SOURCES, (scope, wanted)).fetchall()}
    hit = [row for row in rows if row[5] - present[row[1]]]
    moved = [row for row in hit if not row[3]]
    return dict(
        rows={table: sum(1 for row in moved if row[0] == table) for table, _, _, _ in INPUTS},
        runs=len({(row[1], row[2]) for row in moved}), scopes=len({row[1] for row in moved}),
        first_message={head: sum(1 for row in moved if row[4] == head)
                       for head in ('trip_context', 'other_system', 'no_system')},
        control_old_place=len(hit) - len(moved), unreadable=unreadable, oversize=oversize)


def readback(db):
    deadline = time.monotonic() + DEADLINE
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_setting('transaction_read_only')='on'").fetchone()[0] is not True:
            raise RuntimeError('read-only transaction required')
        if db.execute("SELECT current_setting('is_superuser')='on'").fetchone()[0] is not True:
            raise RuntimeError('local PostgreSQL operator required')   # FORCE RLS would show zero rows
        _check(deadline)
        total, blocked, no_step, subjects = db.execute(CLEANUP_OPERATIONS).fetchone()
        steps = {}
        _check(deadline)
        for target, state, n in db.execute(CLEANUP_STEPS).fetchall():
            _add(steps, _name(target, TARGET) + ' ' + (state if state in STATES else '<other>'), n)
        _check(deadline)
        fence = {(kind if KEY.fullmatch(kind) else '<other>'): n for kind, n in db.execute(FENCE).fetchall()}
        _check(deadline)
        manifest, scopes = db.execute(MANIFEST).fetchone()
        _check(deadline)
        items = {(s if s in ITEM_STATES + ('missing',) else '<other>'): n for s, n in db.execute(ITEMS).fetchall()}
        _check(deadline)
        orphans = {(c if c in ORPHAN_CLASSES else '<other>'):
                   dict(rows=n, scopes=d, with_operation=w, with_manifest=m, unfinished=u)
                   for c, n, d, w, m, u in db.execute(ORPHANS).fetchall()}
        found = {table + '.' + column: inputs(db, table, column, command, kind, deadline)
                 for table, column, command, kind in INPUTS}
        lost = missed(db, deadline)
    return dict(
        cleanup=dict(memory_operations=total, blocked=blocked, without_steps=no_step, subjects=subjects, steps=steps),
        erasure=dict(fence=fence, fence_action=fence.get('action', 0), manifest=manifest, manifest_scopes=scopes,
                     action_equals_manifest=fence.get('action', 0) == manifest, item_status=items,
                     action_orphans=orphans),
        inputs=found, missed=lost)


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
