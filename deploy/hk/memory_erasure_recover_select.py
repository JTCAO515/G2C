"""A segment of the memory-erasure recovery (R lane #3029, plan coord/notes/r-recovery-5-erasures-plan.md 2.1).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like
memory_erasure_readback_tool.py; standalone (psycopg and the standard library only). It takes no input: every statement
is fixed here. One REPEATABLE READ READ ONLY transaction as the superuser operator (the tables are FORCE RLS: only it
can count across subjects), statement_timeout 20s per statement.

Its only output is ONE line of Python, `SELECTION = '<json>'`, that deploy/release-tools/memory-erasure-recover.py
pipes straight into the B segment (deploy/hk/memory_erasure_recover_tool.py) in g2c-beta-api-1. The JSON carries, for
every purpose 'memory' cleanup operation, its subject digest and operation id (needed by B to open that subject's
rows under the cleanup login's RLS) -- these never reach a terminal: B prints only labels and counts. It also carries:

  global      cj_cleanup_operation rows and blocked rows per purpose; cj_cleanup_step rows per (purpose, state)
  per memory operation
              blocked; step states by target; result rows by target; 'candidate' = blocked, or a step not
              'confirmed', or fewer than 8 steps (plan 2.2); 'complete' = 8 steps all confirmed
  per candidate with a plan and a manifest (what the five item targets would write, counted only)
              memory-derived: cj_memory_history_candidate_action / _origin / _job rows the hook deletes;
              business/memory-management-actions: cj_memory_management_action rows;
              business/trip-authoritative: cj_trip_scoped_result rows, proposals not accepted, and the rows of the
              nine child tables of those proposals (the whole derived Trip scope, as the traveller confirmed);
              business/memory-authoritative: cj_memory_operation, cj_memory_item, cj_memory_source and
              cj_memory_erasure_manifest rows; from 0071 also item spans removed and deletion records completed;
              business/cleanup-metadata: the plan_bytes row and the 8 step rows
  events      per candidate scope, effect_committed run events starting 'lio_memory_given:' / 'lio_context_given:'
              (information only: item erasure keeps them by design, see the registry's retention_details)
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

import psycopg

ORDER = ('business/message', 'checkpoints/run', 'business/usage', 'memory-derived',
         'business/memory-management-actions', 'business/trip-authoritative', 'business/memory-authoritative',
         'business/cleanup-metadata')
# item_cleanup.TripDerivedItemHook.erase deletes these for the scope's proposals not accepted (a test keeps them equal)
TRIP_CHILDREN = ('cj_trip_scoped_action', 'cj_trip_needs_edit', 'cj_trip_manual_intent', 'cj_trip_needs_action',
                 'cj_trip_needs_plan_context', 'cj_trip_scoped_basis', 'cj_trip_manual_basis', 'cj_trip_needs_basis',
                 'cj_trip_receipt')

OPERATIONS = """
SELECT purpose, count(*), count(*) FILTER (WHERE blocked) FROM cj_cleanup_operation GROUP BY purpose ORDER BY purpose
"""
STEPS = """
SELECT o.purpose, s.state, count(*)
FROM cj_cleanup_step s JOIN cj_cleanup_operation o USING (subject_digest, operation_id)
GROUP BY o.purpose, s.state ORDER BY 1, 2
"""
MEMORY = """
SELECT o.subject_digest, o.operation_id, o.blocked, o.plan_bytes,
       coalesce((SELECT json_object_agg(s.target, s.state) FROM cj_cleanup_step s
                 WHERE (s.subject_digest, s.operation_id)=(o.subject_digest, o.operation_id)), '{}'::json),
       coalesce((SELECT json_object_agg(s.target, EXISTS(SELECT 1 FROM cj_cleanup_domain_result r
                     WHERE (r.subject_digest, r.operation_id, r.invocation_id)=(s.subject_digest, s.operation_id,
                                                                                 s.invocation_id)))
                 FROM cj_cleanup_step s WHERE (s.subject_digest, s.operation_id)=(o.subject_digest, o.operation_id)),
                '{}'::json)
FROM cj_cleanup_operation o WHERE o.purpose='memory' ORDER BY o.subject_digest, o.operation_id
"""
MANIFEST = "SELECT association FROM cj_memory_erasure_manifest WHERE scope=%s AND operation_id=%s"
COUNT_CANDIDATE_ACTION = "SELECT count(*) FROM cj_memory_history_candidate_action WHERE scope=%s AND candidate_id=%s"
COUNT_ORIGIN = "SELECT count(*) FROM cj_memory_history_origin WHERE scope=%s AND (item_id=%s OR source_id=ANY(%s))"
COUNT_JOB = ("SELECT count(*) FROM cj_memory_history_job WHERE scope=%s AND job_id=%s AND attempt_id=%s "
             "AND encode(sha256(original_input),'hex')=%s")
COUNT_MANAGEMENT = "SELECT count(*) FROM cj_memory_management_action WHERE scope=%s AND item_id=%s"
COUNT_SCOPED_RESULT = "SELECT count(*) FROM cj_trip_scoped_result WHERE scope=%s"
OPEN_PROPOSALS = "SELECT proposal_id FROM cj_trip_proposal WHERE scope=%s AND status<>'accepted'"
COUNT_CHILD = "SELECT count(*) FROM {table} WHERE scope=%s AND proposal_id=ANY(%s)"
COUNT_OPERATION = "SELECT count(*) FROM cj_memory_operation WHERE scope=%s AND item_id=%s"
COUNT_ITEM = "SELECT count(*) FROM cj_memory_item WHERE scope=%s AND item_id=%s"
COUNT_SOURCE = "SELECT count(*) FROM cj_memory_source WHERE scope=%s AND source_id=ANY(%s)"
COUNT_MANIFEST = "SELECT count(*) FROM cj_memory_erasure_manifest WHERE scope=%s AND operation_id=%s"
HAS_SPANS = "SELECT to_regclass('cj_memory_item_span') IS NOT NULL"
COUNT_SPANS = "SELECT count(*) FROM cj_memory_item_span WHERE scope=%s AND item_id=%s"
COUNT_COMPLETION = "SELECT count(*) FROM cj_memory_deletion_record WHERE scope=%s AND operation_id=%s AND item_sha256=%s"
EVENTS = """
SELECT count(*) FILTER (WHERE value LIKE 'lio\\_memory\\_given:%%'), count(*) FILTER (WHERE value LIKE 'lio\\_context\\_given:%%')
FROM cj_run_event WHERE scope=%s AND kind='effect_committed'
"""


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)   # select() below opens the one READ ONLY block
    raise RuntimeError('local database operator unavailable')


def _one(db, sql, args):
    return db.execute(sql, args).fetchone()[0]


def _counts(db, plan, operation_id):
    """Rows the five item hooks would affect for one operation (None when there is no plan or manifest)."""
    if plan is None:
        return None
    try:
        value = json.loads(bytes(plan).decode('utf-8'))
        scope = value['business/message']['domain_scope']
        trip = value['business/trip-authoritative']['domain_scope']
        item = value['business/message']['selection']['item_id']
    except (ValueError, UnicodeError, KeyError, TypeError):
        raise RuntimeError('cleanup plan unreadable') from None
    row = db.execute(MANIFEST, (scope, operation_id)).fetchone()
    if row is None:
        return None
    try:
        association = json.loads(bytes(row[0]).decode('utf-8'))
        sources = [ref['source_id'] for ref in association['source_refs']]
        jobs = [(ref['job_id'], ref['attempt_id'], ref['original_input_sha256']) for ref in association['job_refs']]
    except (ValueError, UnicodeError, KeyError, TypeError):
        raise RuntimeError('manifest association unreadable') from None
    proposals = [r[0] for r in db.execute(OPEN_PROPOSALS, (trip,)).fetchall()]
    counts = {
        'memory-derived': dict(
            cj_memory_history_candidate_action=_one(db, COUNT_CANDIDATE_ACTION, (scope, item)),
            cj_memory_history_origin=_one(db, COUNT_ORIGIN, (scope, item, sources)),
            cj_memory_history_job=sum(_one(db, COUNT_JOB, (scope, *job)) for job in jobs)),
        'business/memory-management-actions': dict(cj_memory_management_action=_one(db, COUNT_MANAGEMENT,
                                                                                    (scope, item))),
        'business/trip-authoritative': dict(
            cj_trip_scoped_result=_one(db, COUNT_SCOPED_RESULT, (trip,)), cj_trip_proposal=len(proposals),
            **{table: _one(db, COUNT_CHILD.format(table=table), (trip, proposals)) for table in TRIP_CHILDREN}),
        'business/memory-authoritative': dict(
            cj_memory_operation=_one(db, COUNT_OPERATION, (scope, item)),
            cj_memory_item=_one(db, COUNT_ITEM, (scope, item)),
            cj_memory_source=_one(db, COUNT_SOURCE, (scope, sources)),
            cj_memory_erasure_manifest=_one(db, COUNT_MANIFEST, (scope, operation_id))),
        'business/cleanup-metadata': dict(plan_bytes=1, step_request_bytes=len(ORDER)),
    }
    # Match finish_deletion's schema boundary and predicates. Only the hook decides whether zero rows are allowed.
    if _one(db, HAS_SPANS, ()):
        authority = counts['business/memory-authoritative']
        authority['cj_memory_item_span'] = _one(db, COUNT_SPANS, (scope, item))
        authority['cj_memory_deletion_record:complete'] = _one(
            db, COUNT_COMPLETION, (scope, operation_id, sha256(item.encode('utf-8')).hexdigest()))
    given, context = db.execute(EVENTS, (scope,)).fetchone()
    return counts, dict(lio_memory_given=given, lio_context_given=context)


def select(db):
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_setting('transaction_read_only')='on'").fetchone()[0] is not True:
            raise RuntimeError('read-only transaction required')
        if db.execute("SELECT current_setting('is_superuser')='on'").fetchone()[0] is not True:
            raise RuntimeError('local PostgreSQL operator required')   # FORCE RLS would show zero rows
        operations = {purpose: dict(total=n, blocked=b) for purpose, n, b in db.execute(OPERATIONS).fetchall()}
        steps = {purpose + ' ' + state: n for purpose, state, n in db.execute(STEPS).fetchall()}
        rows = []
        for subject, operation_id, blocked, plan, states, results in db.execute(MEMORY).fetchall():
            complete = len(states) == len(ORDER) and set(states) == set(ORDER) and all(
                s == 'confirmed' for s in states.values())
            candidate = bool(blocked) or len(states) < len(ORDER) or any(s != 'confirmed' for s in states.values())
            row = dict(subject_digest=subject, operation_id=operation_id, blocked=bool(blocked), states=states,
                       results={t: bool(v) for t, v in results.items()}, candidate=candidate, complete=complete)
            if candidate:
                found = _counts(db, plan, operation_id)
                if found is not None:
                    row['counts'], row['events'] = found
            rows.append(row)
    return {'result': 'MEMORY_ERASURE_RECOVER_SELECT', 'global': dict(operations=operations, steps=steps),
            'operations': rows}


def main():
    try:
        with operator() as db:
            if db.execute("SELECT current_database()='postgres'").fetchone()[0] is not True:
                raise RuntimeError('local PostgreSQL database required')
            value = select(db)
    except (psycopg.Error, OSError, ValueError, RuntimeError, KeyError) as error:
        # Only the class, except this file's own fixed RuntimeError texts: a database, key or file error's text can
        # quote a value. Nothing goes to stdout: the B segment then finds no SELECTION and refuses.
        detail = str(error) if type(error) is RuntimeError else type(error).__name__
        print(json.dumps(dict(result='MEMORY_ERASURE_RECOVER_SELECT_FAILED', detail=detail)), file=sys.stderr)
        raise SystemExit(2)
    print('SELECTION = ' + repr(json.dumps(value, separators=(',', ':'), sort_keys=True)))


if __name__ == '__main__':
    main()
