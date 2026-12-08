"""#2486: a notified worker finds pending deliveries without checking every account one after another."""
from contextlib import contextmanager
import contextvars
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import run_worker  # noqa: E402
from cj_agent.provider import FakeProvider  # noqa: E402
from cj_api.local_app import ISSUER, scope_for  # noqa: E402

SUBJECTS = [f'subject-{index:03d}' for index in range(200)]
SCOPE = {subject: scope_for(ISSUER, subject) for subject in SUBJECTS}
CALLER = contextvars.ContextVar('caller', default=None)


class Database:
    """Counts the delivery checks, how many run at once, and which context each one sees."""
    run_context = object()

    def __init__(self, pending=(), pool_max_size=None, delay=0.0, fail=()):
        self.pending, self.pool_max_size, self.delay = {SCOPE[s] for s in pending}, pool_max_size, delay
        self.fail = {SCOPE[s] for s in fail}
        self.lock = threading.Lock()
        self.active = self.peak = 0
        self.checked, self.callers = [], set()

    @contextmanager
    def connect(self, scope):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            yield Connection(self, scope)
        finally:
            with self.lock:
                self.active -= 1


class Connection:
    def __init__(self, database, scope):
        self.database, self.scope = database, scope

    def execute(self, query):
        assert query == run_worker.PENDING_QUERY
        database = self.database
        with database.lock:
            database.checked.append(self.scope)
            database.callers.add(CALLER.get())
        if self.scope in database.fail:
            raise run_worker.psycopg.OperationalError('connection lost')
        time.sleep(database.delay)
        return self

    def fetchone(self):
        return (1,) if self.scope in self.database.pending else None


class DeliveryScanTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.auth = directory.name
        (Path(self.auth) / 'invited.json').write_text(json.dumps(SUBJECTS))

    def expected(self, *subjects):
        return [SCOPE[s] for s in sorted(subjects)]

    def test_without_a_pool_the_check_is_the_old_one_account_at_a_time(self):
        database = Database(pending=['subject-150', 'subject-007'])
        self.assertEqual(run_worker.DeliveryScan().pending(database, self.auth),
                         run_worker.scopes(Database(pending=['subject-150', 'subject-007']), self.auth))
        self.assertEqual(database.peak, 1)
        self.assertEqual(database.checked, [SCOPE[s] for s in SUBJECTS])

    def test_with_a_pool_six_accounts_are_checked_at_once_in_the_same_order(self):
        database = Database(pending=['subject-150', 'subject-007', 'subject-199'], pool_max_size=42, delay=0.002)
        self.assertEqual(run_worker.DeliveryScan().pending(database, self.auth),
                         self.expected('subject-150', 'subject-007', 'subject-199'))
        self.assertLessEqual(database.peak, run_worker.SCAN_CONNECTIONS)
        self.assertGreater(database.peak, 1)
        self.assertEqual(sorted(database.checked), sorted(SCOPE.values()))  # every account once, none twice

    def test_a_small_pool_bounds_the_connections_held_at_once(self):
        database = Database(pending=['subject-001'], pool_max_size=3, delay=0.002)
        self.assertEqual(run_worker.DeliveryScan().pending(database, self.auth), self.expected('subject-001'))
        self.assertLessEqual(database.peak, 3)

    def test_each_parallel_check_runs_in_the_callers_context(self):
        database = Database(pool_max_size=42)
        token = CALLER.set('pass')
        try:
            run_worker.DeliveryScan().pending(database, self.auth)
        finally:
            CALLER.reset(token)
        self.assertEqual(database.callers, {'pass'})

    def test_a_database_failure_is_still_raised(self):
        with self.assertRaises(run_worker.psycopg.OperationalError):
            run_worker.DeliveryScan().pending(Database(pool_max_size=42, fail=['subject-100']), self.auth)

    def test_the_first_failure_stops_the_checks_not_started_yet(self):
        # An outage must be reported about as soon as the one-at-a-time loop did, not after every account timed out.
        database = Database(pool_max_size=42, delay=0.01, fail=['subject-000'])
        with self.assertRaises(run_worker.psycopg.OperationalError):
            run_worker.DeliveryScan().pending(database, self.auth)
        time.sleep(0.05)   # checks already running finish on their own
        self.assertLess(len(database.checked), 50)

    def test_after_a_notification_the_first_pickup_does_not_wait_for_the_full_check(self):
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-120'], pool_max_size=42), self.auth)   # subject-120 was active
        scan.woken()
        database = Database(pending=['subject-120'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-120'))
        self.assertEqual(database.checked, [SCOPE['subject-120']])                    # nobody else was checked
        # The next pass is a full check again: one notified pass never skips anyone twice.
        database = Database(pending=['subject-120', 'subject-030'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-120', 'subject-030'))
        self.assertEqual(len(database.checked), len(SUBJECTS))

    def test_a_recent_delivery_never_picked_up_does_not_keep_others_waiting(self):
        # The recent account's delivery stays pending (filtered out, failing or in an inactive conversation), so the
        # pass has no outcome and the worker waits again; another notification must not skip everybody else again.
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-010'], pool_max_size=42), self.auth)
        scan.woken()
        self.assertEqual(scan.pending(Database(pending=['subject-010'], pool_max_size=42), self.auth),
                         self.expected('subject-010'))
        self.assertTrue(scan.full_next)   # the entrypoint then sleeps instead of waiting for a notification
        scan.woken()
        database = Database(pending=['subject-010', 'subject-150'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-010', 'subject-150'))
        self.assertEqual(len(database.checked), len(SUBJECTS))
        self.assertFalse(scan.full_next)
        # A later notification may take the short path again, never twice in a row.
        scan.woken()
        database = Database(pending=['subject-150'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-150'))
        self.assertEqual(len(database.checked), 2)

    def test_a_notification_for_someone_else_falls_through_to_the_full_check(self):
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-120'], pool_max_size=42), self.auth)
        scan.woken()
        database = Database(pending=['subject-030'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-030'))
        self.assertEqual(database.checked.count(SCOPE['subject-120']), 2)
        self.assertEqual(len(database.checked), len(SUBJECTS) + 1)

    def test_without_a_notification_every_pass_is_a_full_check(self):
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-120'], pool_max_size=42), self.auth)
        database = Database(pending=['subject-120'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-120'))
        self.assertEqual(len(database.checked), len(SUBJECTS))

    def test_after_a_quiet_wait_the_safety_net_pass_checks_one_account_at_a_time(self):
        # #2239: the pass after a wait that ended without a notification is only the safety net for a lost one; on an
        # idle worker it runs every couple of seconds, so it must not open a thread pool and six connections each time.
        scan = run_worker.DeliveryScan()
        scan.quiet()
        database = Database(pending=['subject-150', 'subject-007'], pool_max_size=42, delay=0.001)
        with mock.patch.object(run_worker, 'ThreadPoolExecutor', side_effect=AssertionError('pool opened')):
            self.assertEqual(scan.pending(database, self.auth), self.expected('subject-150', 'subject-007'))
        self.assertEqual(database.peak, 1)
        self.assertEqual(database.checked, [SCOPE[s] for s in SUBJECTS])   # everybody, in order, once
        # Only that one pass: the next one (after work, say) is parallel again.
        database = Database(pending=['subject-150'], pool_max_size=42, delay=0.002)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-150'))
        self.assertGreater(database.peak, 1)

    def test_a_notification_after_a_quiet_wait_keeps_the_parallel_check(self):
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-120'], pool_max_size=42), self.auth)
        scan.quiet()
        scan.woken()
        database = Database(pending=['subject-030'], pool_max_size=42, delay=0.002)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-030'))
        self.assertGreater(database.peak, 1)

    def test_a_quiet_wait_clears_an_unused_notification(self):
        # woken() then quiet() (a later wait ended without one) must not take the recent-accounts-first path.
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-120'], pool_max_size=42), self.auth)
        scan.woken()
        scan.quiet()
        database = Database(pending=['subject-120', 'subject-030'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-030', 'subject-120'))
        self.assertEqual(len(database.checked), len(SUBJECTS))

    def test_an_account_no_longer_invited_is_not_checked_first(self):
        scan = run_worker.DeliveryScan()
        scan.pending(Database(pending=['subject-120'], pool_max_size=42), self.auth)
        (Path(self.auth) / 'invited.json').write_text(json.dumps([s for s in SUBJECTS if s != 'subject-120']))
        scan.woken()
        database = Database(pending=['subject-120', 'subject-030'], pool_max_size=42)
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-030'))
        self.assertNotIn(SCOPE['subject-120'], database.checked)

    def test_recent_accounts_are_bounded_and_newest_first(self):
        scan = run_worker.DeliveryScan(keep=2)
        for subject in ('subject-001', 'subject-002', 'subject-003'):
            scan.pending(Database(pending=[subject]), self.auth)
        scan.woken()
        database = Database(pending=['subject-001', 'subject-003'])
        self.assertEqual(scan.pending(database, self.auth), self.expected('subject-003'))   # 001 was forgotten
        self.assertEqual(database.checked, self.expected('subject-002', 'subject-003'))


class RunOnceTest(unittest.TestCase):
    def test_run_once_uses_the_delivery_scan_only_when_given_one(self):
        class Scan:
            def pending(self, database, auth_dir):
                return []
        with mock.patch.object(run_worker, 'scopes', side_effect=AssertionError('old scan used')):
            self.assertEqual(run_worker.run_once(Database(), FakeProvider(), '/unused', delivery_scan=Scan()), [])
        with mock.patch.object(run_worker, 'scopes', return_value=[]) as scopes:
            self.assertEqual(run_worker.run_once(Database(), FakeProvider(), '/unused'), [])
        scopes.assert_called_once()


if __name__ == '__main__':
    unittest.main()
