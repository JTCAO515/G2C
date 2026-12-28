"""B110-1 (#I06): Single-turn Lio DB session reuse unit tests proving peak connections <= 2 (down from 7)."""
from contextlib import ExitStack, contextmanager
import os
import sys
from pathlib import Path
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
)

SCOPE_A = 'local:https://local.g2c.invalid:m4-synthetic-demo-00000000000a'
SCOPE_B = 'local:https://local.g2c.invalid:m4-synthetic-demo-00000000000b'


class _CountingCursor:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=None):
        self._conn.executed.append(sql)
        if sql.startswith('SAVEPOINT '):
            self._conn.savepoints.append(sql.split()[1])
        elif sql.startswith('ROLLBACK TO SAVEPOINT '):
            self._conn.rolled_back_savepoints.append(sql.split()[3])
        elif sql.startswith('RELEASE SAVEPOINT '):
            self._conn.released_savepoints.append(sql.split()[2])
        else:
            self._conn.info.transaction_status = TransactionStatus.INTRANS
        return self

    def fetchone(self):
        return (1,)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _CountingConn:
    def __init__(self, db, scope, usage_profile=None):
        self._db = db
        self._scope = scope
        self.usage_profile = usage_profile
        self.closed = False
        self.info = SimpleNamespace(transaction_status=TransactionStatus.IDLE)
        self.executed = []
        self.savepoints = []
        self.rolled_back_savepoints = []
        self.released_savepoints = []
        self.fail_on_commit = False

    def cursor(self):
        return _CountingCursor(self)

    def execute(self, sql, params=None):
        return _CountingCursor(self).execute(sql, params)

    def bind_scope(self, cursor):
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
        self.info.transaction_status = TransactionStatus.IDLE

    def rollback(self):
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

    def __init__(self):
        self.active_open = 0
        self.peak_open = 0
        self.total_opens = 0
        self.created = []
        self.edit_results = False
        self.run_context = SimpleNamespace(version='CJ-LOCAL-RUN@2', current=SimpleNamespace(meter=None))
        self.travel_context = False
        self.trip_context = False
        self.edit_configuration = None

    def connect(self, scope, *, usage_profile=None, dedicated=False):
        self.active_open += 1
        self.total_opens += 1
        if self.active_open > self.peak_open:
            self.peak_open = self.active_open
        conn = _CountingConn(self, scope, usage_profile=usage_profile)
        self.created.append(conn)
        return conn

    def _on_close(self, conn):
        self.active_open -= 1


def _simulate_full_lio_turn(db, scope, *, release_before_llm=None):
    """Simulate a full Lio turn whose legacy un-reused path holds 7 simultaneous DB connections:
    1. Preflight + message read + scope epoch (sequential)
    2. Pre-LLM idle release (LLM HTTP streaming holds 0 DB connections)
    3. Nested publication step mirroring RunWorker._step:
       runs tx (1) + message_context (2) + runs.valid (3) + memory_run.hold (4) +
       needs_lease (5) + budget_exit (6) + trip_publish (7)
    """
    # Phase 1: sequential preflight & context reads
    for step in ('preflight', 'message_query', 'scope_epoch', 'erasure_floor'):
        with db.connect(scope) as conn:
            conn.execute(f'SELECT {step}')

    # Phase 2: slow LLM streaming window — idle connections released back to pool
    if release_before_llm is not None:
        release_before_llm()

    # Phase 3: deeply nested publication step (7 concurrent logical checkouts!)
    with ExitStack() as stack:
        c1 = stack.enter_context(db.connect(scope))
        c1.execute('SELECT run_lock')
        c2 = stack.enter_context(db.connect(scope))
        c2.execute('SELECT message_context_hold')
        c3 = stack.enter_context(db.connect(scope))
        c3.execute('SELECT runs_valid_check')
        c4 = stack.enter_context(db.connect(scope))
        c4.execute('SELECT memory_run_hold')
        c5 = stack.enter_context(db.connect(scope))
        c5.execute('SELECT needs_lease_hold')
        c6 = stack.enter_context(db.connect(scope))
        c6.execute('SELECT budget_exit_check')
        c7 = stack.enter_context(db.connect(scope))
        c7.execute('SELECT trip_publish_write')

    # Phase 4: final acknowledgement
    with db.connect(scope) as conn:
        conn.execute('UPDATE cj_message_delivery SET acknowledged=true')


class SingleTurnDbSessionReuseTests(unittest.TestCase):
    def test_single_lio_turn_peak_connections_compressed_from_7_to_at_most_2(self):
        # Baseline without reuse reproduces the 7-connection peak.
        legacy_db = _CountingDatabase()
        _simulate_full_lio_turn(legacy_db, SCOPE_A)
        self.assertEqual(legacy_db.peak_open, 7)
        self.assertEqual(legacy_db.total_opens, 12)
        self.assertEqual(legacy_db.active_open, 0)

        # With TurnDatabaseLease: exact same 12 logical operations peak at <= 2 physical DB connections!
        reused_db = _CountingDatabase()
        active_during_llm = []
        with TurnDatabaseLease(reused_db, SCOPE_A, max_connections=DEFAULT_MAX_TURN_CONNECTIONS) as lease:
            def _before_llm():
                lease.release_idle()
                active_during_llm.append(reused_db.active_open)

            _simulate_full_lio_turn(lease, SCOPE_A, release_before_llm=_before_llm)
            self.assertLessEqual(reused_db.peak_open, 2)
            self.assertLessEqual(lease.stats.peak_physical, 2)
            self.assertEqual(lease.stats.logical_checkouts, 12)
            self.assertGreaterEqual(lease.stats.savepoint_checkouts, 5)
            self.assertGreaterEqual(lease.stats.reused_checkouts, 3)

        # Zero DB connections held during slow LLM I/O and zero leaked after turn exit.
        self.assertEqual(active_during_llm, [0])
        self.assertEqual(reused_db.active_open, 0)
        self.assertLessEqual(reused_db.peak_open, 2)

    def test_sequential_only_turn_uses_single_physical_connection(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            for idx in range(10):
                with lease.connect(SCOPE_A) as conn:
                    conn.execute(f'SELECT {idx}')
            self.assertEqual(db.peak_open, 1)
            self.assertEqual(db.total_opens, 1)
            self.assertEqual(lease.stats.reused_checkouts, 9)
        self.assertEqual(db.active_open, 0)

    def test_cross_scope_access_fails_closed(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            with self.assertRaisesRegex(CompositionUnavailable, 'cross_scope_session_reuse_forbidden'):
                lease.connect(SCOPE_B)
            self.assertEqual(db.total_opens, 0)

    def test_savepoint_rollback_and_incompatible_isolation_level_fail_closed(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            with lease.connect(SCOPE_A) as slot1:
                slot1.execute('SELECT outer1')
                with lease.connect(SCOPE_A) as slot2:
                    slot2.execute('SELECT outer2')
                    # 3rd checkout uses SAVEPOINT on slot2; READ COMMITTED SET is safely ignored.
                    with lease.connect(SCOPE_A) as sp_ok:
                        with sp_ok.cursor() as cur:
                            cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                            cur.execute('SELECT inside_sp')
                    # Incompatible isolation level fails closed and rolls back ONLY the savepoint.
                    with self.assertRaisesRegex(CompositionUnavailable, 'incompatible_isolation_level_inside_savepoint'):
                        with lease.connect(SCOPE_A) as sp_bad:
                            with sp_bad.cursor() as cur:
                                cur.execute('SET TRANSACTION ISOLATION LEVEL SERIALIZABLE')
                    self.assertEqual(len(slot2.rolled_back_savepoints), 1)
                    self.assertEqual(db.peak_open, 2)
        self.assertEqual(db.active_open, 0)

    def test_non_idle_or_broken_connection_is_evicted_and_never_reused(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2) as lease:
            with lease.connect(SCOPE_A) as conn:
                conn.execute('SELECT 1')
                conn._slot.conn.fail_on_commit = True
            # Commit error evicted the broken connection cleanly.
            self.assertEqual(lease.stats.evictions, 1)
            self.assertEqual(db.active_open, 0)
            with lease.connect(SCOPE_A) as fresh:
                fresh.execute('SELECT 2')
            self.assertEqual(db.peak_open, 1)
        self.assertEqual(db.active_open, 0)

    def test_cap_exceeded_without_savepoint_fails_closed(self):
        db = _CountingDatabase()
        with TurnDatabaseLease(db, SCOPE_A, max_connections=2, allow_savepoint=False) as lease:
            with lease.connect(SCOPE_A), lease.connect(SCOPE_A):
                with self.assertRaises(SessionCapExceeded):
                    lease.connect(SCOPE_A)
                self.assertEqual(db.peak_open, 2)

    def test_worker_concurrency_uses_reused_peak_2_when_enabled_and_preserves_7_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CJ_WORKER_DB_SESSION_REUSE', None)
            self.assertFalse(session_reuse_enabled())
            self.assertEqual(effective_peak_connections(), PEAK_CONNECTIONS)
            self.assertEqual(PEAK_CONNECTIONS, 7)
            self.assertEqual(effective_concurrency(4, 8), 1)

        with mock.patch.dict(os.environ, {'CJ_WORKER_DB_SESSION_REUSE': '1'}):
            self.assertTrue(session_reuse_enabled())
            self.assertEqual(effective_peak_connections(), REUSED_PEAK_CONNECTIONS)
            self.assertEqual(REUSED_PEAK_CONNECTIONS, 2)
            # 2C8G pool=8 -> 4 concurrent scopes; 2C8G pool=16 -> 4; 4C16G pool=64 -> 16!
            self.assertEqual(effective_concurrency(4, 8), 4)
            self.assertEqual(effective_concurrency(8, 16), 8)
            self.assertEqual(effective_concurrency(16, 64), 16)

        for bad in ('', 'yes', 'true', '2'):
            with mock.patch.dict(os.environ, {'CJ_WORKER_DB_SESSION_REUSE': bad}):
                with self.assertRaises(ValueError):
                    session_reuse_enabled()

    def test_run_worker_for_scope_attaches_turn_db_lease_and_closes_on_process_exit(self):
        root = Path(__file__).resolve().parents[3]
        scripts_dir = str(root / 'scripts')
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        with mock.patch.dict(os.environ, {'CJ_ENV': 'local', 'CJ_WORKER_DB_SESSION_REUSE': '1'}):
            import run_worker

            db = _CountingDatabase()
            db.require_execution = lambda scope, binding=None, connection=None: None
            db.scoped_cursor = lambda scope, connection=None: _CountingCursor(db.connect(scope))
            db.message_repository = lambda scope: SimpleNamespace(
                scope=scope, connect=lambda: db.connect(scope), pending=lambda limit=20: []
            )
            db.run_repository = lambda scope, **kw: SimpleNamespace(scope=scope, connect=lambda: db.connect(scope))
            db.trip_repository = lambda scope: SimpleNamespace(scope=scope, connect=lambda: db.connect(scope))

            with mock.patch.object(run_worker, 'edit_profile', return_value=False), \
                    mock.patch.object(run_worker, 'travel_profile', return_value=False), \
                    mock.patch.object(run_worker, '_require_memory_configuration', return_value=None), \
                    mock.patch.object(run_worker, 'needs_lease_for', return_value=None), \
                    mock.patch.object(run_worker, 'MessageService', return_value=SimpleNamespace(pending=lambda limit=20: [])):
                worker = run_worker._worker_for_scope(db, object(), '/unused', SCOPE_A, object(), session_reuse=True)
                self.assertIsInstance(worker._turn_db_lease, TurnDatabaseLease)
                self.assertEqual(worker.process(), [])
                self.assertTrue(worker._turn_db_lease._closed)
                self.assertEqual(db.active_open, 0)
                self.assertLessEqual(db.peak_open, 2)


if __name__ == '__main__':
    unittest.main()
