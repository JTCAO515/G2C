"""B110-1 (#I06): Single-turn Lio DB session reuse & S02 worker concurrency/heartbeat regression tests."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from psycopg.pq import TransactionStatus

from cj_api.composition import CompositionUnavailable
from cj_api.db_session_reuse import (
    DEFAULT_MAX_TURN_CONNECTIONS,
    SessionCapExceeded,
    TurnDatabaseLease,
    session_reuse_enabled,
)
from cj_api.worker_concurrency import (
    PEAK_CONNECTIONS,
    REUSED_PEAK_CONNECTIONS,
    effective_concurrency,
    effective_peak_connections,
    run_scopes,
)

SCOPE_A = 'local:https://local.g2c.invalid:m4-synthetic-demo-00000000000a'
SCOPE_B = 'local:https://local.g2c.invalid:m4-synthetic-demo-00000000000b'


class _CountingCursor:
    def __init__(self, conn):
        self._conn = conn
        self._last_sql = ''

    def execute(self, sql, params=None):
        self._last_sql = str(sql)
        self._conn.executed.append(self._last_sql)
        if not self._conn.autocommit:
            self._conn.info.transaction_status = TransactionStatus.INTRANS
        if self._last_sql.startswith('SET statement_timeout'):
            self._conn.session_gucs['statement_timeout'] = '1234ms'
        elif self._last_sql.startswith('SET app.leaked_tenant'):
            self._conn.session_gucs['app.leaked_tenant'] = 'victim'
        elif self._last_sql == 'DISCARD ALL':
            self._conn.session_gucs.clear()
        return self

    def fetchone(self):
        if 'current_setting' in self._last_sql:
            return (None, None, None, None, None, None, None, None)
        return (1,)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _CountingConn:
    def __init__(self, db, scope, usage_profile=None, dedicated=False):
        self._db = db
        self._scope = scope
        self.usage_profile = usage_profile
        self.dedicated = dedicated
        self.closed = False
        self.autocommit = False
        self.info = SimpleNamespace(transaction_status=TransactionStatus.IDLE)
        self.executed = []
        self.session_gucs = {}
        self.committed = 0
        self.rolled_back = 0
        self.bind_calls = 0
        self.fail_on_commit = False

    def cursor(self):
        return _CountingCursor(self)

    def execute(self, sql, params=None):
        return _CountingCursor(self).execute(sql, params)

    def bind_scope(self, cursor):
        if self.info.transaction_status != TransactionStatus.INTRANS:
            raise CompositionUnavailable('active transaction required for scope binding')
        self.bind_calls += 1
        self.executed.append('BIND_SCOPE:' + self._scope)

    @contextmanager
    def transaction(self):
        self.info.transaction_status = TransactionStatus.INTRANS
        try:
            yield self
        except BaseException:
            self.rollback()
            raise
        else:
            self.commit()

    def commit(self):
        if self.fail_on_commit:
            raise RuntimeError('injected commit error')
        self.committed += 1
        self.info.transaction_status = TransactionStatus.IDLE

    def rollback(self):
        self.rolled_back += 1
        self.info.transaction_status = TransactionStatus.IDLE

    def close(self):
        if not self.closed:
            self.closed = True
            self._db._on_close(self)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.rollback()
        else:
            self.commit()
        self.close()
        return False


class _CountingDatabase:
    """Explicitly counts physical connections open simultaneously and total physical opens."""

    def __init__(self, *, supabase_signature=False, connect_hook=None):
        self.active_open = 0
        self.peak_open = 0
        self.total_opens = 0
        self.created = []
        self.edit_results = False
        self.run_context = SimpleNamespace(version='CJ-LOCAL-RUN@2', current=SimpleNamespace(meter=None))
        self.travel_context = False
        self.trip_context = False
        self.needs_context = False
        self.edit_configuration = None
        self.account_roster = False
        self.pool_max_size = 8
        self.execution_checks = 0
        self.execution_tx_calls = 0
        self._connect_hook = connect_hook
        self._lock = threading.Lock()
        if supabase_signature:
            # Mirror SupabaseTestDatabase.run_repository(scope, *, usage_profile=None) — NO connect_worker kwarg!
            self.run_repository = self._supabase_run_repository

    def _open_runtime_connection(self):
        raise AssertionError('unwrapped _open_runtime_connection must NEVER be reachable via TurnDatabaseLease')

    def _check_execution_connection(self, cursor):
        self.execution_checks += 1

    def connect(self, scope, *, usage_profile=None, dedicated=False):
        if self._connect_hook is not None:
            self._connect_hook(scope, dedicated)
        with self._lock:
            self.active_open += 1
            self.total_opens += 1
            if self.active_open > self.peak_open:
                self.peak_open = self.active_open
            conn = _CountingConn(self, scope, usage_profile=usage_profile, dedicated=dedicated)
            self.created.append(conn)
        return conn

    def _on_close(self, conn):
        with self._lock:
            self.active_open -= 1

    @contextmanager
    def scoped_cursor(self, scope, *, connection=None):
        if connection is None:
            with self.connect(scope) as owned, owned.cursor() as cur:
                yield cur
            return
        if connection._scope != scope or connection.closed or connection.info.transaction_status != TransactionStatus.IDLE:
            raise CompositionUnavailable('idle connection for the original scope required')
        with connection.transaction(), connection.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            connection.bind_scope(cur)
            self._check_execution_connection(cur)
            yield cur

    @contextmanager
    def execution_transaction(self, scope, binding=None, *, connection=None):
        self.execution_tx_calls += 1
        if connection is not None and (
            connection._scope != scope or connection.closed or connection.info.transaction_status != TransactionStatus.IDLE
        ):
            raise CompositionUnavailable('idle execution connection for the original scope required')
        conn = self.connect(scope) if connection is None else connection
        try:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                conn.bind_scope(cur)
                self._check_execution_connection(cur)
                yield SimpleNamespace(cur=cur, verified_execution_tx=True)
        finally:
            if connection is None:
                conn.close()

    def _supabase_run_repository(self, scope, *, usage_profile=None):
        @contextmanager
        def _tx(*args, **kwargs):
            with self.connect(scope) as conn, conn.cursor() as cur:
                yield SimpleNamespace(cur=cur)
        return SimpleNamespace(scope=scope, connect=lambda: self.connect(scope), connect_worker=None, transaction=_tx)

    def run_repository(self, scope, *, usage_profile=None, connect_worker=None):
        return self._supabase_run_repository(scope, usage_profile=usage_profile)

    def message_repository(self, scope):
        return SimpleNamespace(scope=scope, connect=lambda: self.connect(scope))

    def trip_repository(self, scope):
        return SimpleNamespace(scope=scope, connect=lambda: self.connect(scope))


class SingleTurnDbSessionReuseTests(unittest.TestCase):
    def test_p0_1_close_with_uncommitted_tx_rolls_back_and_evicts_never_commits(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            handle = lease.connect(SCOPE_A)
            raw = db.created[0]
            handle.execute("INSERT INTO probe VALUES ('must_rollback')")
            self.assertEqual(raw.info.transaction_status, TransactionStatus.INTRANS)
            # Calling close() without commit() MUST rollback & evict, NEVER commit!
            handle.close()
            self.assertEqual(raw.committed, 0)
            self.assertEqual(raw.rolled_back, 1)
            self.assertTrue(raw.closed)
            self.assertEqual(lease.stats.evictions, 1)
            self.assertEqual(db.active_open, 0)

    def test_p0_2_enter_starts_read_committed_and_binds_scope_and_scoped_cursor_works(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            with lease.connect(SCOPE_A) as conn:
                raw = db.created[0]
                self.assertIn('SET TRANSACTION ISOLATION LEVEL READ COMMITTED', raw.executed)
                self.assertEqual(raw.bind_calls, 1)
                conn.execute('SELECT 1')
            self.assertEqual(raw.committed, 1)
            self.assertIn('DISCARD ALL', raw.executed)
            self.assertEqual(lease.stats.session_resets, 1)

            # scoped_cursor(scope) without external connection starts tx, binds scope, and checks execution role!
            with lease.scoped_cursor(SCOPE_A) as cur:
                cur.execute('SELECT 2')
            self.assertEqual(raw.bind_calls, 2)
            self.assertEqual(db.execution_checks, 1)
            self.assertEqual(db.total_opens, 1)

            # scoped_cursor(scope, connection=preflight) delegates cleanly to underlying database!
            with closing(lease.connect(SCOPE_A)) as preflight:
                with lease.scoped_cursor(SCOPE_A, connection=preflight) as cur:
                    cur.execute('SELECT 3')
            self.assertEqual(db.execution_checks, 2)
            self.assertEqual(db.peak_open, 1)

    def test_p0_3_run_repository_supports_supabase_signature_and_accounts_worker_lease_in_cap(self):
        db = _CountingDatabase(supabase_signature=True)
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2, max_dedicated=1) as lease:
            # Must NOT raise TypeError even though SupabaseTestDatabase.run_repository omits connect_worker!
            repo = lease.run_repository(SCOPE_A)
            # Worker lease opens dedicated slot (capped at 1); 2nd dedicated fails closed!
            worker_conn = repo.connect_worker()
            self.assertEqual(lease.stats.active_dedicated, 1)
            self.assertEqual(lease.stats.peak_dedicated, 1)
            self.assertTrue(db.created[0].dedicated)
            with self.assertRaises(SessionCapExceeded):
                repo.connect_worker()
            # Pooled slots remain strictly capped at <= 2 (Slot 1 + Slot 2); 3rd pooled fails closed!
            with lease.connect(SCOPE_A), lease.connect(SCOPE_A):
                self.assertEqual(lease.stats.peak_physical, 2)
                self.assertEqual(lease.stats.peak_total, 3)
                with self.assertRaises(SessionCapExceeded):
                    lease.connect(SCOPE_A)
            # Closing dedicated worker_lease ALWAYS destroys it (never returned to reusable pool).
            worker_conn.close()
            self.assertTrue(db.created[0].closed)
            self.assertEqual(lease.stats.active_dedicated, 0)
            self.assertEqual(lease.stats.dedicated_checkouts, 1)
        self.assertEqual(db.active_open, 0)

    def test_p0_4_no_savepoint_downgrade_and_execution_transaction_always_delegates_security_checks(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            # execution_transaction MUST delegate to underlying database.execution_transaction (never _MinimalTx).
            with lease.execution_transaction(SCOPE_A) as tx:
                self.assertTrue(getattr(tx, 'verified_execution_tx', False))
            self.assertEqual(db.execution_tx_calls, 1)
            self.assertEqual(db.execution_checks, 1)

            # Attempting 3 simultaneous active checkouts ALWAYS raises SessionCapExceeded (zero SAVEPOINT downgrade!).
            with lease.connect(SCOPE_A), lease.connect(SCOPE_A):
                with self.assertRaises(SessionCapExceeded):
                    lease.connect(SCOPE_A)
                self.assertEqual(db.peak_open, 2)

    def test_p0_5_discard_all_wipes_leaked_gucs_and_no_getattr_escape_and_connect_outside_lock(self):
        # 1. Verify DISCARD ALL wipes session-level GUCs between sequential reuses.
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            with lease.connect(SCOPE_A) as c1:
                c1.execute("SET statement_timeout = '1234ms'")
                c1.execute("SET app.leaked_tenant = 'victim'")
            raw = db.created[0]
            self.assertEqual(raw.session_gucs, {})
            self.assertIn('DISCARD ALL', raw.executed)
            self.assertIn('SET search_path TO pg_catalog, public, pg_temp', raw.executed)

            # 2. Verify __getattr__ escape hatch is gone (cannot reach _open_runtime_connection!).
            self.assertFalse(hasattr(lease, '_open_runtime_connection'))
            with self.assertRaises(AttributeError):
                getattr(lease, '_open_runtime_connection')
            with lease.connect(SCOPE_A) as c2:
                self.assertFalse(hasattr(c2, 'nonexistent_underlying_escape'))

            # 3. Verify commit failure propagates AND evicts the poisoned connection.
            with self.assertRaisesRegex(RuntimeError, 'injected commit error'):
                with lease.connect(SCOPE_A) as c3:
                    c3._unwrap_physical().fail_on_commit = True
            self.assertTrue(raw.closed)
            self.assertEqual(db.active_open, 0)

        # 4. Verify self._database.connect() runs OUTSIDE self._lock (another thread can call release_idle() concurrently!).
        entered_connect = threading.Event()
        allow_connect_finish = threading.Event()

        def slow_connect(scope, dedicated):
            entered_connect.set()
            assert allow_connect_finish.wait(timeout=2.0), 'connect deadlocked waiting for lock!'

        db2 = _CountingDatabase(connect_hook=slow_connect)
        with TurnDatabaseLease(db2, SCOPE_A, max_connections=2) as lease2:
            err = []

            def opener():
                try:
                    with lease2.connect(SCOPE_A):
                        pass
                except BaseException as exc:
                    err.append(exc)

            t = threading.Thread(target=opener)
            t.start()
            self.assertTrue(entered_connect.wait(timeout=2.0))
            # If connect() held self._lock, release_idle() here would DEADLOCK!
            self.assertEqual(lease2.release_idle(), 0)
            allow_connect_finish.set()
            t.join(timeout=2.0)
            self.assertFalse(t.is_alive())
            self.assertEqual(err, [])

    def test_cross_scope_access_fails_closed(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            with self.assertRaisesRegex(CompositionUnavailable, 'cross_scope_session_reuse_forbidden'):
                lease.connect(SCOPE_B)
            self.assertEqual(db.total_opens, 0)

    def test_worker_concurrency_uses_honest_reused_peak_6_and_s02_completion_driven_refill(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CJ_WORKER_DB_SESSION_REUSE', None)
            self.assertFalse(session_reuse_enabled())
            self.assertEqual(effective_peak_connections(), PEAK_CONNECTIONS)
            self.assertEqual(PEAK_CONNECTIONS, 7)
            self.assertEqual(effective_concurrency(4, 8), 1)

        with mock.patch.dict(os.environ, {'CJ_WORKER_DB_SESSION_REUSE': '1', 'CJ_WORKER_SCOPE_CONCURRENCY': '2'}):
            self.assertTrue(session_reuse_enabled())
            self.assertEqual(DEFAULT_MAX_TURN_CONNECTIONS, 6)
            self.assertEqual(effective_peak_connections(), REUSED_PEAK_CONNECTIONS)
            self.assertEqual(REUSED_PEAK_CONNECTIONS, 6)
            # Honest concurrency sizing against real HK Typed peak=6 (never oversubscribed!):
            self.assertEqual(effective_concurrency(4, 8), 1)
            self.assertEqual(effective_concurrency(4, 12), 2)
            self.assertEqual(effective_concurrency(4, 24), 4)
            self.assertEqual(effective_concurrency(16, 96), 16)

            # [P1-2 S02] Prove completion-driven refill: slow scope S1 holds slot 1 while fast S2 finishes
            # and immediately refills slot 2 with newly discovered S3 BEFORE S1 completes!
            s1_release = threading.Event()
            s3_started_while_s1_active = threading.Event()
            s1_active = threading.Event()
            progress_ticks = []
            refill_calls = []

            def run_scope(scope):
                if scope == 'S1':
                    s1_active.set()
                    assert s1_release.wait(timeout=3.0)
                    return ['out-S1']
                if scope == 'S2':
                    assert s1_active.wait(timeout=2.0)
                    return ['out-S2']
                if scope == 'S3':
                    if s1_active.is_set() and not s1_release.is_set():
                        s3_started_while_s1_active.set()
                    s1_release.set()
                    return ['out-S3']
                return [f'out-{scope}']

            def next_scopes(active):
                refill_calls.append(set(active))
                if 'S1' in active and len(refill_calls) == 1:
                    return ['S1', 'S3']
                return []

            results, failure = run_scopes(
                ['S1', 'S2'],
                run_scope,
                pool_size=12,
                on_progress=lambda: progress_ticks.append(time.monotonic()),
                next_scopes=next_scopes,
            )
            self.assertIsNone(failure)
            self.assertTrue(s3_started_while_s1_active.is_set(), 'S3 did not refill freed slot while S1 was running!')
            self.assertEqual(results, ['out-S1', 'out-S2', 'out-S3'])
            self.assertEqual(len(progress_ticks), 3)

    def test_r2_p1_1_run_once_wires_s02_completion_refill_for_newly_arriving_fast_scope(self):
        """[R2-P1-1] Verify production scripts/run_worker.py:run_once wires next_scopes refill so a newly
        arriving fast account completes in a freed slot BEFORE a slow account finishes, while honoring
        the S02_MAX_REFILL_DISPATCHES cap so entrypoint's _runtime_gate / SIGHUP are never starved."""
        root = Path(__file__).resolve().parents[3]
        scripts_dir = str(root / 'scripts')
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from cj_agent.provider import FakeProvider

        with mock.patch.dict(
            os.environ,
            {'CJ_ENV': 'local', 'CJ_WORKER_DB_SESSION_REUSE': '1', 'CJ_WORKER_SCOPE_CONCURRENCY': '2'},
        ):
            import run_worker

            scope_c = 'local:https://local.g2c.invalid:m4-synthetic-demo-00000000000c'
            scope_d = 'local:https://local.g2c.invalid:m4-synthetic-demo-00000000000d'
            db = _CountingDatabase()
            db.pool_max_size = 12  # 12 // 6 == 2 concurrent workers!

            s1_active = threading.Event()
            s1_release = threading.Event()
            s3_ran_while_s1_busy = threading.Event()
            scan_calls = []

            def fake_scopes(_db, _auth_dir, **kw):
                scan_calls.append(len(scan_calls) + 1)
                if len(scan_calls) == 1:
                    return [SCOPE_A, SCOPE_B]
                # Newly arriving scopes C and D; S02_MAX_REFILL_DISPATCHES=1 admits C and caps D!
                return [SCOPE_A, scope_c, scope_d]

            def fake_worker_for_scope(_db, _model, _auth_dir, scope, _checker, **kw):
                def _proc(limit=20):
                    if scope == SCOPE_A:
                        s1_active.set()
                        assert s1_release.wait(timeout=3.0)
                        return ['res-A']
                    if scope == SCOPE_B:
                        assert s1_active.wait(timeout=2.0)
                        return ['res-B']
                    if scope == scope_c:
                        if s1_active.is_set() and not s1_release.is_set():
                            s3_ran_while_s1_busy.set()
                        s1_release.set()
                        return ['res-C']
                    return [f'res-{scope}']
                return SimpleNamespace(process=_proc)

            with mock.patch.object(run_worker, 'S02_REFILL_MIN_INTERVAL_SECONDS', 0.0), \
                    mock.patch.object(run_worker, 'S02_MAX_REFILL_DISPATCHES', 1), \
                    mock.patch.object(run_worker, 'scopes', side_effect=fake_scopes), \
                    mock.patch.object(run_worker, 'checker_for', return_value=object()), \
                    mock.patch.object(run_worker, '_worker_for_scope', side_effect=fake_worker_for_scope):
                outcomes = run_worker.run_once(db, FakeProvider(), '/unused')

            self.assertTrue(s3_ran_while_s1_busy.is_set(), 'run_once did not refill freed slot with newly arrived scope C!')
            self.assertEqual(outcomes, ['res-A', 'res-B', 'res-C'])
            self.assertNotIn(f'res-{scope_d}', outcomes)

    def test_p1_2_run_worker_calls_on_progress_after_every_message_and_releases_idle_before_llm(self):
        root = Path(__file__).resolve().parents[3]
        scripts_dir = str(root / 'scripts')
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from cj_agent.worker import Outcome

        with mock.patch.dict(os.environ, {'CJ_ENV': 'local', 'CJ_WORKER_DB_SESSION_REUSE': '1'}):
            import run_worker

            db = _CountingDatabase()
            progress_count = []
            receipts = [
                SimpleNamespace(message_id='m1', conversation_id='c1', run_id='r1'),
                SimpleNamespace(message_id='m2', conversation_id='c2', run_id='r2'),
                SimpleNamespace(message_id='m3', conversation_id='c3', run_id='r3'),
            ]
            with mock.patch.object(run_worker, 'edit_profile', return_value=False), \
                    mock.patch.object(run_worker, 'travel_profile', return_value=False), \
                    mock.patch.object(run_worker, '_require_memory_configuration', return_value=None), \
                    mock.patch.object(run_worker, 'needs_lease_for', return_value=None), \
                    mock.patch.object(run_worker, 'MessageService', return_value=SimpleNamespace(pending=lambda limit=20: receipts)):
                worker = run_worker._worker_for_scope(
                    db, object(), '/unused', SCOPE_A, object(),
                    session_reuse=True,
                    on_progress=lambda: progress_count.append(1),
                )
                worker._one = lambda r: Outcome(r.message_id, r.run_id, 'completed')
                outcomes = worker.process()
            self.assertEqual(len(outcomes), 3)
            self.assertEqual(len(progress_count), 3)

    def test_run_worker_for_scope_closes_turn_lease_on_init_error_and_wires_idle_releasing_budget_exit(self):
        root = Path(__file__).resolve().parents[3]
        scripts_dir = str(root / 'scripts')
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        with mock.patch.dict(os.environ, {'CJ_ENV': 'local', 'CJ_WORKER_DB_SESSION_REUSE': '1'}):
            import run_worker

            # 1. Init error MUST close turn_lease so zero connections leak!
            db_fail = _CountingDatabase()
            with self.assertRaises(CompositionUnavailable):
                run_worker._worker_for_scope(
                    db_fail, object(), '/unused', SCOPE_A, object(),
                    draft_profile='invalid-profile', session_reuse=True,
                )
            self.assertEqual(db_fail.active_open, 0)

            # 2. Normal init wraps budget_exit with _IdleReleasingBudgetExit and closes on process() exit!
            db = _CountingDatabase()
            with mock.patch.object(run_worker, 'edit_profile', return_value=False), \
                    mock.patch.object(run_worker, 'travel_profile', return_value=False), \
                    mock.patch.object(run_worker, '_require_memory_configuration', return_value=None), \
                    mock.patch.object(run_worker, 'needs_lease_for', return_value=None), \
                    mock.patch.object(run_worker, 'MessageService', return_value=SimpleNamespace(pending=lambda limit=20: [])):
                worker = run_worker._worker_for_scope(db, object(), '/unused', SCOPE_A, object(), session_reuse=True)
                self.assertIsInstance(worker._turn_db_lease, TurnDatabaseLease)
                self.assertIsInstance(worker.budget_exit, run_worker._IdleReleasingBudgetExit)
                self.assertEqual(worker.process(), [])
                self.assertTrue(worker._turn_db_lease._closed)
                self.assertEqual(db.active_open, 0)
                self.assertLessEqual(db.peak_open, DEFAULT_MAX_TURN_CONNECTIONS)


if __name__ == '__main__':
    unittest.main()
