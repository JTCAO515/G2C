"""#3031: a finished cleanup operation is not audited again and never reads blocked.

Unit level only (no PG): Coordinator call order, the all-confirmed predicate,
Store.audit's in-lock recheck and Store.read_progress precedence. The real
PostgreSQL proofs are foundation_pg.py, complete_stable_pg.py and the API PG
suites.
"""
from contextlib import contextmanager
from types import SimpleNamespace
import unittest

from cj_cleanup.coordinator import Coordinator
from cj_cleanup.core import Conflict, Denied
from cj_cleanup.postgres import Unavailable
from cj_cleanup.store import Store, all_confirmed

A, B, C = 'business/a', 'business/b', 'business/c'


class AllConfirmed(unittest.TestCase):
    def test_every_target_confirmed(self):
        self.assertTrue(all_confirmed({A: 'confirmed', B: 'confirmed'}, (A, B)))

    def test_empty_steps_or_targets_never_complete(self):
        self.assertFalse(all_confirmed({}, (A, B)))
        self.assertFalse(all_confirmed({}, ()))
        self.assertFalse(all_confirmed({A: 'confirmed'}, ()))

    def test_partial_steps_never_complete(self):
        self.assertFalse(all_confirmed({A: 'confirmed'}, (A, B)))
        self.assertFalse(all_confirmed({A: 'confirmed', B: 'in_progress'}, (A, B)))
        for state in ('in_progress', 'unknown', 'failed'):
            self.assertFalse(all_confirmed({A: 'confirmed', B: state}, (A, B)), state)

    def test_foreign_or_duplicate_targets_never_complete(self):
        self.assertFalse(all_confirmed({A: 'confirmed', C: 'confirmed'}, (A, B)))
        self.assertFalse(all_confirmed({A: 'confirmed', B: 'confirmed', C: 'confirmed'}, (A, B)))
        self.assertFalse(all_confirmed({A: 'confirmed'}, (A, A)))


class FakeStore:
    """Records the order of Store calls made by Coordinator."""
    subject_digest = 'a' * 64

    def __init__(self, statuses):
        self.statuses, self.calls = list(statuses), []

    def query(self, operation_id):
        self.calls.append('query')
        return dict(operation_id=operation_id, status=self.statuses.pop(0), steps=())

    def audit(self, operation_id, current):
        self.calls.append(('audit', current))


class CoordinatorQuery(unittest.TestCase):
    def registry(self):
        self.registry_reads += 1
        return 'current-registry'

    def setUp(self):
        self.registry_reads = 0

    def test_complete_is_read_only(self):
        store = FakeStore(['complete'])
        self.assertEqual(Coordinator(store, self.registry, {}).query('op')['status'], 'complete')
        self.assertEqual(store.calls, ['query'])
        self.assertEqual(self.registry_reads, 0)

    def test_unfinished_is_still_audited(self):
        for first, final in (('in_progress', 'blocked'), ('unknown', 'unknown'), ('failed', 'failed'),
                             ('blocked', 'blocked'), ('in_progress', 'in_progress')):
            self.registry_reads = 0
            store = FakeStore([first, final])
            self.assertEqual(Coordinator(store, self.registry, {}).query('op')['status'], final)
            self.assertEqual(store.calls, ['query', ('audit', 'current-registry'), 'query'], first)
            self.assertEqual(self.registry_reads, 1)

    def test_completed_between_read_and_audit_reports_final_read(self):
        # The audit itself is the one that sees the completion (see Store tests).
        store = FakeStore(['in_progress', 'complete'])
        self.assertEqual(Coordinator(store, self.registry, {}).query('op')['status'], 'complete')
        self.assertEqual(store.calls, ['query', ('audit', 'current-registry'), 'query'])

    def test_advance_on_unfinished_blocked_still_denied(self):
        store = FakeStore(['in_progress', 'blocked'])
        request = SimpleNamespace(operation_id='op', target=A, subject_digest=store.subject_digest)
        with self.assertRaises(Denied):
            Coordinator(store, self.registry, {A: object()}).advance(request)


class Cursor:
    def __init__(self, steps):
        self.steps, self.sql, self._rows = steps, [], None

    def execute(self, sql, values=()):
        self.sql.append(sql)
        if sql.startswith('SELECT target,state FROM cj_cleanup_step'):
            self._rows = list(self.steps.items())
        elif sql.startswith('UPDATE cj_cleanup_operation SET blocked=true'):
            self._rows = None
        else:
            raise AssertionError('unexpected SQL ' + sql)

    def fetchall(self):
        return self._rows


def manifest(raw, gaps=()):
    return SimpleNamespace(raw=raw, inventory=(A, B), versions=('CLEANUP@1.0',), gaps=gaps)


class StoreUnit(unittest.TestCase):
    def store(self, steps, *, blocked=False, raw=b'stored', targets=(A, B), gaps=(), plan=None):
        store = Store(lambda: None, '0' * 64, lambda stage: None)
        cursor = Cursor(steps)
        loads = []

        def load(cur, operation_id, *, lock=False):
            loads.append(lock)
            return 'account', manifest(raw, gaps), blocked, plan, targets

        @contextmanager
        def transaction(operation_id, *, writing=True):
            yield cursor

        store._load, store.transaction = load, transaction
        return store, cursor, loads

    def updates(self, cursor):
        return [s for s in cursor.sql if s.startswith('UPDATE')]

    def test_audit_skips_all_confirmed_under_lock(self):
        store, cursor, loads = self.store({A: 'confirmed', B: 'confirmed'})
        store.audit('op', manifest(b'drifted'))
        self.assertEqual(self.updates(cursor), [])
        self.assertEqual(loads, [True])

    def test_audit_still_latches_unfinished(self):
        for steps in ({}, {A: 'confirmed'}, {A: 'confirmed', B: 'in_progress'}, {A: 'confirmed', B: 'unknown'},
                      {A: 'confirmed', B: 'failed'}):
            store, cursor, loads = self.store(steps)
            store.audit('op', manifest(b'drifted'))
            self.assertEqual(len(self.updates(cursor)), 1, steps)
            self.assertEqual(loads, [True])

    def test_audit_same_registry_reads_and_writes_nothing_more(self):
        store, cursor, _ = self.store({})
        store.audit('op', manifest(b'stored'))
        self.assertEqual(cursor.sql, [])

    def test_progress_all_confirmed_precedes_stored_blocked(self):
        store, cursor, loads = self.store({A: 'confirmed', B: 'confirmed'}, blocked=True)
        self.assertEqual(store.read_progress(cursor, 'op')['status'], 'complete')
        self.assertEqual(self.updates(cursor), [])
        self.assertEqual(loads, [False])

    def test_only_the_complete_original_scope_can_be_final(self):
        for blocked in (False, True):
            for evidence in ({'gaps': (C,)}, {'plan': {A: {}, B: {}, C: {}}}):
                store, cursor, _ = self.store({A: 'confirmed', B: 'confirmed'}, blocked=blocked, **evidence)
                with self.subTest(blocked=blocked, evidence=evidence), self.assertRaises(Unavailable):
                    store.read_progress(cursor, 'op')
                self.assertEqual(self.updates(cursor), [])
        store, cursor, _ = self.store({}, blocked=True, gaps=(C,))
        self.assertEqual(store.read_progress(cursor, 'op')['status'], 'blocked')

    def test_retained_request_body_must_match_before_reconciliation(self):
        from unittest.mock import Mock
        store, _, _ = self.store({})
        request = SimpleNamespace(operation_id='op', target=A, invocation_id='call',
                                  digest='digest', original_utf8=b'original')
        cursor = Mock()
        for body in (None, b'original'):
            cursor.fetchone.return_value = ('call', 'digest', body)
            self.assertTrue(store._original_invocation(cursor, request))
        cursor.fetchone.return_value = ('call', 'digest', b'inconsistent')
        with self.assertRaises(Conflict):
            store._original_invocation(cursor, request)

    def test_progress_unfinished_blocked_unchanged(self):
        for steps in ({}, {A: 'confirmed'}, {A: 'confirmed', B: 'unknown'}, {A: 'confirmed', B: 'failed'},
                      {A: 'in_progress', B: 'confirmed'}):
            store, cursor, _ = self.store(steps, blocked=True)
            self.assertEqual(store.read_progress(cursor, 'op')['status'], 'blocked', steps)

    def test_progress_unblocked_order_unchanged(self):
        cases = (({}, 'in_progress'), ({A: 'confirmed'}, 'in_progress'), ({A: 'confirmed', B: 'unknown'}, 'unknown'),
                 ({A: 'failed', B: 'unknown'}, 'unknown'), ({A: 'confirmed', B: 'failed'}, 'failed'),
                 ({A: 'confirmed', B: 'confirmed'}, 'complete'))
        for steps, expected in cases:
            store, cursor, _ = self.store(steps)
            self.assertEqual(store.read_progress(cursor, 'op')['status'], expected, steps)

    def test_progress_foreign_step_unavailable(self):
        store, cursor, _ = self.store({A: 'confirmed', B: 'confirmed', C: 'confirmed'}, blocked=True)
        with self.assertRaises(Unavailable):
            store.read_progress(cursor, 'op')


if __name__ == '__main__':
    unittest.main()
