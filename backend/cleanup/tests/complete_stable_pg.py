"""#3031 real PG: a complete cleanup operation is final under registry drift.

Synthetic receipt-only hooks on the dedicated cleanup role; no domain data is
deleted here. Covers: no write for a complete operation, an already latched
complete operation reads complete without unlatching, unfinished operations
still latch, both orders of the read/audit vs last-confirmation race, and
fault injection on the new read-only read.
"""
import json
import os
import threading
import time
from pathlib import Path

import psycopg

from cj_cleanup.core import Conflict, Denied, digest, encode
from cj_cleanup.coordinator import Coordinator
from cj_cleanup.hooks import Selection, make_receipt
from cj_cleanup.postgres import CommitUnknown, Unavailable
from cj_cleanup.registry import freeze
from cj_cleanup.store import Store

FIRST, SECOND = 'business/feedback', 'business/notes'
INVENTORY = (FIRST, SECOND)


def main():
    config = json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_text())
    subject = digest(b'synthetic complete-stable principal')

    def connect():
        return psycopg.connect(**dict(config, user='cj_local_cleanup'))

    store = Store(connect, subject, lambda stage: None)
    raw = encode(dict(version='complete-stable-1', stores=[dict(id='business', objects=[
        dict(id='feedback', cleanup_protocol='CLEANUP@1.0'), dict(id='notes', cleanup_protocol='CLEANUP@1.0')])]))
    original = freeze(raw, INVENTORY)
    # Three different drifts: a description key, a new unhooked object, whitespace only.
    described = json.loads(raw); described['stores'][0]['objects'][1]['sensitive_fields'] = 'changed description'
    added = json.loads(raw); added['stores'][0]['objects'].append(dict(id='later', cleanup_hook='UNIMPLEMENTED'))
    drifts = (freeze(encode(described), INVENTORY), freeze(encode(added), INVENTORY), freeze(raw + b'\n', INVENTORY))
    plan = {t: {'domain_scope': 'owner', 'selection': {'kind': 'account'}} for t in INVENTORY}
    outcomes, calls, reconciled = {}, [], []

    class Hook:
        def execute(self, request):
            calls.append((request.operation_id, request.target))
            return make_receipt(request, outcomes.get((request.operation_id, request.target), 'confirmed'))

        def reconcile(self, request):
            reconciled.append(request.target)
            return make_receipt(request, outcomes.get((request.operation_id, request.target), 'confirmed'))

    hooks = {t: Hook() for t in INVENTORY}

    def host(registry, cleanup=store):
        return Coordinator(cleanup, lambda: registry, hooks)

    same = host(original)

    def request(operation, target):
        return same.request(operation, target, 'owner', Selection('account'))

    def state(operation):
        """Exact persisted rows (plus the root row version) for one operation."""
        with psycopg.connect(**config) as conn:
            root = conn.execute('SELECT xmin::text,blocked,t::text FROM cj_cleanup_operation t '
                                'WHERE subject_digest=%s AND operation_id=%s', (subject, operation)).fetchone()
            steps = conn.execute('SELECT xmin::text,t::text FROM cj_cleanup_step t WHERE subject_digest=%s AND operation_id=%s '
                                 'ORDER BY target', (subject, operation)).fetchall()
            results = conn.execute('SELECT t::text FROM cj_cleanup_domain_result t WHERE subject_digest=%s AND operation_id=%s '
                                   'ORDER BY invocation_id', (subject, operation)).fetchall()
        return root, steps, results

    def blocked(operation):
        return state(operation)[0][1]

    def finish(operation):
        assert same.create(operation, digest(operation.encode()), 'account', plan)['status'] == 'in_progress'
        for target in INVENTORY:
            same.advance(request(operation, target))
        assert store.query(operation)['status'] == 'complete'

    # 1. Complete: every kind of drift reads complete, writes nothing, never dispatches.
    finish('done')
    before, dispatched = state('done'), len(calls)
    assert before[0][1] is False
    for drift in drifts:
        progress = host(drift).query('done')
        assert progress['status'] == 'complete' and all(s['state'] == 'confirmed' for s in progress['steps'])
        assert host(drift).advance(request('done', SECOND))['status'] == 'complete'
        assert state('done') == before
    assert host(original).query('done')['status'] == 'complete' and state('done') == before and len(calls) == dispatched
    print('PASS complete operation under description/new-object/whitespace drift: complete, blocked=false, rows and row version unchanged, no dispatch')

    # 2. Already latched complete operation (as left by the pre-#3031 audit): reads
    # complete, the stored latch is neither cleared nor rewritten, still no dispatch.
    finish('latched')
    with psycopg.connect(**config) as conn:
        conn.execute('UPDATE cj_cleanup_operation SET blocked=true WHERE subject_digest=%s AND operation_id=%s', (subject, 'latched'))
    before, dispatched = state('latched'), len(calls)
    assert before[0][1] is True
    for coordinator in (host(original), host(drifts[1])):
        assert coordinator.query('latched')['status'] == 'complete'
    assert store.query('latched')['status'] == 'complete'
    try:
        host(original).advance(request('latched', SECOND))
    except Denied:
        pass
    else:
        raise AssertionError('latched operation accepted a new intent')
    assert state('latched') == before and len(calls) == dispatched
    print('PASS already latched complete operation reads complete, blocked stays true (no unlatch, no write), new intent still refused')

    # 3. Unfinished operations keep the latch: no steps, one of two confirmed,
    # an UNKNOWN step, a FAILED step. Changing back never unlatches.
    cases = {'empty': None, 'partial': 'pending', 'unknown-step': 'unknown', 'failed-step': 'failed'}
    for operation, second in cases.items():
        assert same.create(operation, digest(operation.encode()), 'account', plan)['status'] == 'in_progress'
        if second is not None:
            same.advance(request(operation, FIRST))
        if second in ('unknown', 'failed'):
            outcomes[(operation, SECOND)] = second
            assert same.advance(request(operation, SECOND))['status'] == second
        assert blocked(operation) is False
        assert host(drifts[0]).query(operation)['status'] == 'blocked' and blocked(operation) is True
        assert host(original).query(operation)['status'] == 'blocked' and blocked(operation) is True
        dispatched = len(calls)
        try:
            host(original).advance(request(operation, SECOND))
        except Denied:
            pass
        else:
            raise AssertionError('unfinished drifted operation dispatched')
        assert len(calls) == dispatched
    print('PASS unfinished operations (no steps, partial, UNKNOWN, FAILED) still latch blocked under drift, stay latched when changed back, never dispatch')

    # No callback or drift latch for a foreign request, even with the same operation ID.
    other = Store(connect, digest(b'synthetic other'), lambda stage: None)
    same.create('retry', digest(b'retry'), 'account', plan)
    host(original, other).create('retry', digest(b'retry'), 'account', plan)
    original_request = request('retry', FIRST)
    outcomes['retry', FIRST] = 'unknown'
    assert same.advance(original_request)['status'] == 'unknown'
    dispatched = len(calls)
    assert same.advance(original_request)['status'] == 'unknown' and len(calls) == dispatched
    assert same.reconcile(original_request)['status'] == 'unknown' and reconciled == [FIRST]
    for action in (host(drifts[1], other).advance, host(drifts[1], other).reconcile, host(original, other).reconcile):
        try:
            action(original_request)
        except Denied:
            pass
        else:
            raise AssertionError('foreign request accepted')
        assert other.query('retry')['status'] == 'in_progress'
    for invalid in (request('retry', SECOND), same.request('retry', FIRST, 'other', Selection('account'))):
        try:
            same.reconcile(invalid)
        except Conflict:
            pass
        else:
            raise AssertionError('missing or different original intent accepted')
    assert reconciled == [FIRST] and len(calls) == dispatched

    # Model an incomplete restore: a frozen account target disappeared along with its step.
    same.create('short', digest(b'short'), 'account', plan)
    assert same.advance(request('short', FIRST))['status'] == 'in_progress'
    with psycopg.connect(**config) as conn:
        assert conn.execute('UPDATE cj_cleanup_operation SET targets=%s::jsonb WHERE subject_digest=%s AND operation_id=%s',
                            (json.dumps([FIRST]), subject, 'short')).rowcount == 1
    try:
        host(drifts[1]).query('short')
    except Unavailable:
        pass
    else:
        raise AssertionError('truncated frozen account inventory accepted')
    print('PASS foreign retry isolation, original intent required before reconcile, truncated account inventory denied')

    # 4a. Race, driven in two steps: the read sees in_progress, the last
    # confirmation commits, then the audit runs and must not latch.
    def in_flight(operation):
        assert same.create(operation, digest(operation.encode()), 'account', plan)['status'] == 'in_progress'
        same.advance(request(operation, FIRST))
        last = request(operation, SECOND)
        assert store.intent(last)
        assert store.query(operation)['status'] == 'in_progress'
        return last

    last = in_flight('race-steps')

    class FinishAfterRead:
        def __init__(self, inner, then):
            self.inner, self.then, self.reads = inner, then, []

        def query(self, operation):
            value = self.inner.query(operation)
            self.reads.append(value['status'])
            if self.then is not None:
                then, self.then = self.then, None
                then()
            return value

        def __getattr__(self, name):
            return getattr(self.inner, name)

    racing = FinishAfterRead(store, lambda: store.receipt(last, make_receipt(last, 'confirmed')))
    root = state('race-steps')[0]
    assert host(drifts[1], racing).query('race-steps')['status'] == 'complete'
    assert racing.reads == ['in_progress', 'complete']
    assert state('race-steps')[0] == root and root[1] is False
    print('PASS read in_progress, last step confirmed before audit: audit rechecks under lock, no latch, root row unwritten')

    # 4b. The same race with real concurrency: the last receipt holds the root
    # row lock at commit; the drifted query has read in_progress and waits in
    # audit for that lock; after the receipt commits the audit writes nothing.
    last = in_flight('race-lock')
    holding, release = threading.Event(), threading.Event()

    def pause(stage):
        if stage == 'commit':
            holding.set()
            assert release.wait(8)

    errors, answers = [], []

    def run(target, *args):
        try:
            answers.append(target(*args))
        except BaseException as error:  # reported below
            errors.append(error)

    writer = threading.Thread(target=run, args=(Store(connect, subject, pause).receipt, last, make_receipt(last, 'confirmed')))
    writer.start()
    assert holding.wait(8)
    reader = threading.Thread(target=run, args=(host(drifts[0]).query, 'race-lock'))
    reader.start()
    waited = False
    with psycopg.connect(**config, autocommit=True) as watch:
        for _ in range(80):
            waited = watch.execute("SELECT count(*) FROM pg_stat_activity WHERE usename='cj_local_cleanup' "
                                   "AND wait_event_type='Lock'").fetchone()[0] > 0
            if waited:
                break
            time.sleep(0.05)
    release.set()
    writer.join(15)
    reader.join(15)
    assert not errors, errors
    assert waited, 'audit did not wait for the root row lock'
    assert [a['status'] for a in answers if a is not None] == ['complete']
    assert blocked('race-lock') is False and store.query('race-lock')['status'] == 'complete'
    print('PASS concurrent: audit waited on the receipt root lock, then saw every step confirmed and did not latch')

    # 4c. Opposite order: the audit latches first, the last confirmation lands
    # afterwards. Stored blocked stays true; progress is complete; no rewrite.
    last = in_flight('race-latched-first')
    assert host(drifts[2]).query('race-latched-first')['status'] == 'blocked' and blocked('race-latched-first') is True
    store.receipt(last, make_receipt(last, 'confirmed'))
    before = state('race-latched-first')
    assert host(drifts[2]).query('race-latched-first')['status'] == 'complete'
    assert host(original).query('race-latched-first')['status'] == 'complete'
    assert state('race-latched-first') == before and before[0][1] is True
    print('PASS latch before the last confirmation: stored blocked stays true, progress complete, nothing rewritten')

    # 5. Fault injection on the read-only read of a complete operation: the
    # injected error surfaces (never CommitUnknown) and nothing changes.
    class Injected(Exception):
        pass

    for failing in ('transaction', 'commit', 'return'):
        def guard(stage, failing=failing):
            if stage == failing:
                raise Injected(stage)
        before = state('done')
        try:
            host(drifts[0], Store(connect, subject, guard)).query('done')
        except Injected:
            pass
        except CommitUnknown:
            raise AssertionError('read-only progress reported CommitUnknown')
        else:
            raise AssertionError('injected fault ignored at ' + failing)
        assert state('done') == before
    # Unfinished: the read passes, the audit COMMIT fails. Same as before #3031:
    # rolled back, the injected error surfaces, no latch.
    assert same.create('audit-fault', digest(b'audit-fault'), 'account', plan)['status'] == 'in_progress'
    commits = []

    def second_commit(stage):
        if stage == 'commit':
            commits.append(stage)
            if len(commits) == 2:
                raise Injected('audit commit')
    try:
        host(drifts[0], Store(connect, subject, second_commit)).query('audit-fault')
    except Injected:
        pass
    else:
        raise AssertionError('audit fault ignored')
    assert blocked('audit-fault') is False and len(commits) == 2
    assert host(drifts[0]).query('audit-fault')['status'] == 'blocked' and blocked('audit-fault') is True
    print('PASS fault injection: complete read failure surfaces as-is (no CommitUnknown, no write); unfinished audit commit failure rolls back, retry latches')


if __name__ == '__main__':
    main()
