"""Regression & concurrency tests for WP-06 RT-28 (#3653):
Two-phase HELD/SETTLED transactional daily USD budget reservation inside
AuthorizationBudget (`adoption.lock` + SQLite `BEGIN IMMEDIATE`).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock

from cj_api.public_launch_guard import (
    SWITCH_GUARD_ENABLED,
    SWITCH_LLM_COST_BREAKER_FORCE_OPEN,
    SWITCH_LLM_DAILY_BUDGET_USD,
    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO,
)
from cj_api.public_launch_runtime import (
    DEFAULT_MODEL_HOLD_MICRO_USD,
    FileCostLedgerStore,
    PublicLaunchGuardRuntime,
)
from cj_usage import authorization_budget as ab
from cj_usage import sublimits
from cj_usage.authorization_budget import AuthorizationBudget, DEADLINE
from cj_usage.metered_exit import BudgetUnknown


class _MutableWallClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def set(self, dt: datetime) -> None:
        self.now = dt


def _qwen4_max_sg_receipt(tag: str, *, prompt: int = 6_000, completion: int = 1_000) -> dict:
    """Receipt priced at exact 14,515 micro-USD (Codex RT-28 6k/1k Singapore qwen4-max)."""
    return {
        'model_id': 'qwen4-max',
        'region': 'ap-southeast-1',
        'endpoint': ab.DASHSCOPE_SINGAPORE_ENDPOINT,
        'receipt_sha256': sha256(tag.encode('utf-8')).hexdigest(),
        'usage': {
            'prompt_tokens': prompt,
            'completion_tokens': completion,
            'total_tokens': prompt + completion,
        },
    }


class TestRT28DailyBudgetAtomicReservation(unittest.TestCase):
    def tearDown(self) -> None:
        PublicLaunchGuardRuntime.uninstall_worker_hooks()

    def test_codex_repro_0999_spent_blocks_both_concurrent_requests_never_breaches_1000(self) -> None:
        """With $0.999 already spent out of $1.00, 2 concurrent requests must BOTH be blocked at begin()."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc))
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '1.00',
                    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '0.8',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                },
                cost_ledger_path=ledger_path,
                wall_clock=wall,
            )
            # Seed $0.999 spent (999,000 micro-USD out of 1,000,000) before the two concurrent attempts.
            _, _, breaker = runtime._guards()
            breaker.record_cost_micro_usd(999_000)
            runtime.install_worker_hooks()

            barrier = threading.Barrier(2)
            outcomes: list[str] = []
            lock = threading.Lock()

            def worker(idx: int) -> None:
                barrier.wait()
                try:
                    budget.begin(f'codex-race-{idx}', 'model', f'req-{idx}'.encode())
                    budget.finish(f'codex-race-{idx}', _qwen4_max_sg_receipt(f'codex-race-{idx}'))
                    status = 'allowed'
                except BudgetUnknown as exc:
                    status = f'blocked:{exc}'
                with lock:
                    outcomes.append(status)

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(worker, range(2)))

            self.assertEqual(outcomes.count('allowed'), 0, outcomes)
            self.assertEqual(sum(o.startswith('blocked:service_budget_paused') for o in outcomes), 2, outcomes)
            # Spend remains strictly $0.999 — never penetrates to $1.028030!
            state = FileCostLedgerStore(ledger_path).get_state('2026-12-26')
            self.assertEqual(state.spent_micro_usd, 999_000)
            self.assertEqual(budget.inspect(), [])

    def test_concurrent_0999_daily_budget_double_request_strictly_blocks_1_allows_1(self) -> None:
        """Multi-threaded concurrent double request under $0.999 cap strictly allows 1 and blocks 1."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc))
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            # $0.999 daily cap, $0.60 conservative hold per request -> 1 fits ($0.60 <= $0.999), 2 do not ($1.20 > $0.999).
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '0.999',
                    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '0.8',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                },
                cost_ledger_path=ledger_path,
                wall_clock=wall,
                model_hold_micro_usd=600_000,
            )
            runtime.install_worker_hooks()

            barrier = threading.Barrier(2)
            allowed_attempts: list[str] = []
            blocked_errors: list[str] = []
            lock = threading.Lock()

            def worker(idx: int) -> None:
                attempt_id = f'race-0999-{idx}'
                barrier.wait()
                try:
                    budget.begin(attempt_id, 'model', f'payload-{idx}'.encode())
                    with lock:
                        allowed_attempts.append(attempt_id)
                except BudgetUnknown as exc:
                    with lock:
                        blocked_errors.append(str(exc))

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(worker, range(2)))

            self.assertEqual(len(allowed_attempts), 1, (allowed_attempts, blocked_errors))
            self.assertEqual(blocked_errors, ['service_budget_paused'])
            day_sql = budget.daily_budget_state('2026-12-26')
            self.assertEqual(day_sql['held_micro_usd'], 600_000)
            self.assertEqual(day_sql['held_count'], 1)
            self.assertEqual(day_sql['spent_micro_usd'], 0)

            # Once the 1 allowed request settles at actual $0.014515, the unused hold is released and next call fits.
            budget.finish(allowed_attempts[0], _qwen4_max_sg_receipt(allowed_attempts[0]))
            day_sql_after = budget.daily_budget_state('2026-12-26')
            self.assertEqual(day_sql_after['held_micro_usd'], 0)
            self.assertEqual(day_sql_after['spent_micro_usd'], 14_515)
            self.assertEqual(day_sql_after['settled_count'], 1)

    def test_concurrent_default_hold_8_threads_exact_capacity_cap(self) -> None:
        """With $0.50 daily cap and default 142,858 hold, 8 concurrent threads allow strictly 3 (428,574 <= 500,000)."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 14, 0, 0, tzinfo=timezone.utc))
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '0.50',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                },
                cost_ledger_path=ledger_path,
                wall_clock=wall,
            )
            runtime.install_worker_hooks()

            barrier = threading.Barrier(8)
            results: list[bool] = []
            lock = threading.Lock()

            def worker(idx: int) -> None:
                barrier.wait()
                ok = False
                try:
                    budget.begin(f'burst-{idx}', 'model', f'req-{idx}'.encode())
                    ok = True
                except BudgetUnknown:
                    ok = False
                with lock:
                    results.append(ok)

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(worker, range(8)))

            self.assertEqual(results.count(True), 3, results)
            self.assertEqual(results.count(False), 5, results)
            day_sql = budget.daily_budget_state('2026-12-26')
            self.assertEqual(day_sql['held_micro_usd'], 3 * DEFAULT_MODEL_HOLD_MICRO_USD)
            self.assertLessEqual(day_sql['held_micro_usd'], 500_000)

    def test_cross_utc_midnight_idempotent_settlement_and_release_by_auth_day_key(self) -> None:
        """Attempts authorized before UTC midnight settle/release strictly against original auth_day_key."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 25, 23, 59, 55, tzinfo=timezone.utc))
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '5.00',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                },
                cost_ledger_path=ledger_path,
                wall_clock=wall,
            )
            runtime.install_worker_hooks()

            budget.begin('midnight-settle', 'model', b'before-midnight-1')
            budget.begin('midnight-release', 'model', b'before-midnight-2')
            before = budget.daily_budget_state('2026-12-25')
            self.assertEqual(before['held_micro_usd'], 2 * DEFAULT_MODEL_HOLD_MICRO_USD)
            self.assertEqual(before['held_count'], 2)

            # Advance wall clock across UTC midnight into 2026-12-26.
            wall.set(datetime(2026, 12, 26, 0, 0, 5, tzinfo=timezone.utc))

            # Settle 'midnight-settle': MUST settle against 2026-12-25, leaving 2026-12-26 at 0!
            budget.finish('midnight-settle', _qwen4_max_sg_receipt('midnight-settle'))
            day25 = budget.daily_budget_state('2026-12-25')
            day26 = budget.daily_budget_state('2026-12-26')
            self.assertEqual(day25['spent_micro_usd'], 14_515)
            self.assertEqual(day25['held_micro_usd'], DEFAULT_MODEL_HOLD_MICRO_USD)
            self.assertEqual(day26['spent_micro_usd'], 0)
            self.assertEqual(day26['held_micro_usd'], 0)

            # Repeat settlement on already-settled (auth_day_key, attempt_id) is strictly idempotent (no-op).
            self.assertFalse(budget.settle_daily_budget_hold('2026-12-25', 'midnight-settle', 14_515))
            self.assertEqual(budget.daily_budget_state('2026-12-25')['spent_micro_usd'], 14_515)

            # Release with wrong day_key is rejected (no-op); release with original auth_day_key succeeds ONCE.
            self.assertFalse(budget.release_daily_budget_hold('2026-12-26', 'midnight-release'))
            self.assertTrue(budget.release_daily_budget_hold('2026-12-25', 'midnight-release'))
            self.assertFalse(budget.release_daily_budget_hold('2026-12-25', 'midnight-release'))
            # Cannot release an already-settled attempt.
            self.assertFalse(budget.release_daily_budget_hold('2026-12-25', 'midnight-settle'))

            day25_final = budget.daily_budget_state('2026-12-25')
            self.assertEqual(day25_final['spent_micro_usd'], 14_515)
            self.assertEqual(day25_final['held_micro_usd'], 0)
            self.assertEqual(day25_final['released_count'], 1)
            self.assertEqual(budget.daily_budget_state('2026-12-26')['spent_micro_usd'], 0)

            # Exported JSON ledger also preserves 2026-12-26 untouched.
            store = FileCostLedgerStore(ledger_path)
            self.assertEqual(store.get_state('2026-12-25').spent_micro_usd, 14_515)
            self.assertEqual(store.get_state('2026-12-25').held_micro_usd, 0)
            self.assertEqual(store.get_state('2026-12-26').spent_micro_usd, 0)

    def test_unknown_attempt_retains_hold_across_worker_restart_until_explicit_release(self) -> None:
        """An UNKNOWN attempt (begin without finish) holds its full conservative reserve across restarts."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc))
            env = {
                SWITCH_GUARD_ENABLED: 'on',
                SWITCH_LLM_DAILY_BUDGET_USD: '0.25',
                SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
            }

            budget1 = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            rt1 = PublicLaunchGuardRuntime(env=env, cost_ledger_path=ledger_path, wall_clock=wall)
            rt1.install_worker_hooks()

            # Attempt 1 reserves 142,858 micro-USD and never calls finish() -> UNKNOWN!
            budget1.begin('unknown-attempt-1', 'model', b'lost-in-flight')
            PublicLaunchGuardRuntime.uninstall_worker_hooks()

            # Simulate fresh worker process restart over same journal + JSON file.
            budget2 = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            rt2 = PublicLaunchGuardRuntime(env=env, cost_ledger_path=ledger_path, wall_clock=wall)
            rt2.install_worker_hooks()

            # Second request needs another 142,858 (total 285,716 > 250,000) -> MUST be blocked!
            with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                budget2.begin('attempt-after-restart', 'model', b'second-call')

            # API/breaker check with estimated hold also sees the HELD exposure!
            self.assertFalse(rt2.check_llm_budget(estimated_micro_usd=DEFAULT_MODEL_HOLD_MICRO_USD).allowed)

            # Explicit operator/reconciliation release frees the hold so a new attempt can proceed.
            self.assertTrue(budget2.release_daily_budget_hold('2026-12-26', 'unknown-attempt-1'))
            budget2.begin('attempt-after-release', 'model', b'third-call')
            self.assertEqual(budget2.daily_budget_state('2026-12-26')['held_count'], 1)

    def test_sqlite_and_export_failures_fail_closed_and_latch_runtime(self) -> None:
        """Any SQLite error or JSON export error latches fail-closed; never swallows errors to allow calls."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc))
            env = {
                SWITCH_GUARD_ENABLED: 'on',
                SWITCH_LLM_DAILY_BUDGET_USD: '20.00',
                SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
            }
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(env=env, cost_ledger_path=ledger_path, wall_clock=wall)
            runtime.install_worker_hooks()

            # (a) SQLite OperationalError during begin() -> raises BudgetUnknown AND trips fail-closed latch!
            with mock.patch.object(budget, 'connect', side_effect=sqlite3.OperationalError('disk I/O error')):
                with self.assertRaisesRegex(BudgetUnknown, 'M4 authorization storage unavailable'):
                    budget.begin('sqlite-fail-1', 'model', b'payload')
            self.assertTrue(runtime.is_ledger_fault_latched())
            self.assertFalse(runtime.check_llm_budget().allowed)
            # Even after SQLite recovers, the latched process stays fail-closed (never silently resumes).
            with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                budget.begin('after-sqlite-fault', 'model', b'payload')

            # (b) Export failure on finish() (corrupt JSON on disk) preserves evidence AND latches fail-closed.
            runtime2 = PublicLaunchGuardRuntime(env=env, cost_ledger_path=ledger_path, wall_clock=wall)
            runtime2.install_worker_hooks()
            budget.begin('export-fail-1', 'model', b'payload-ok')
            ledger_path.write_text('{corrupt-evidence', encoding='utf-8')
            with self.assertLogs('cj_usage.audit', level='WARNING'):
                budget.finish('export-fail-1', _qwen4_max_sg_receipt('export-fail-1'))
            # Corrupt evidence untouched on disk, and runtime2 latched fail-closed!
            self.assertEqual(ledger_path.read_text(encoding='utf-8'), '{corrupt-evidence')
            self.assertTrue(runtime2.is_ledger_fault_latched())
            with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                budget.begin('export-fail-2', 'model', b'must-block')

    def test_hk_producer_adoption_lock_and_sublimits_remain_compatible(self) -> None:
        """Transactional daily budget table inside m4-outflows.sqlite keeps HK adoption.json & sublimits 100% valid."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            now_dt = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
            wall = _MutableWallClock(now_dt)

            with mock.patch.dict('os.environ', {}, clear=False):
                import os
                os.environ.pop('CJ_M4_BUDGET_PRODUCER', None)
                mac = AuthorizationBudget(tmp_path / 'journal', clock=lambda: now_dt)
                owner_a = sublimits.scope_hash('owner-A')
                with mac.connect() as db:
                    db.execute('UPDATE producer SET identity=?', (ab.HK_PRODUCER,))
                    count, digest = ab.journal_state(db)
                    S = ab.CNY_SCALE
                    lim = lambda cap: dict(
                        cap=cap, active_cap=cap, model_cap=None, tool_cap=None,
                        max_calls=None, model_calls=None, tool_calls=None,
                    )
                    grants = dict(A=lim(None), B=lim(None), L=lim(50 * S), C=lim(100 * S), E=lim(50 * S), F=lim(15 * S))
                    db.execute('CREATE TABLE sublimit(line TEXT PRIMARY KEY,policy TEXT NOT NULL)')
                    db.execute('CREATE TABLE scope_sublimit(scope_hash TEXT PRIMARY KEY,line TEXT NOT NULL REFERENCES sublimit(line))')
                    db.execute('CREATE TABLE attempt_sublimit(attempt_id TEXT PRIMARY KEY REFERENCES attempt(id),line TEXT NOT NULL REFERENCES sublimit(line))')
                    db.executemany('INSERT INTO sublimit VALUES(?,?)', sorted((k, sublimits.policy(v)) for k, v in grants.items()))
                    db.execute('INSERT INTO scope_sublimit VALUES(?,?)', (owner_a, 'A'))
                    anchor_data = dict(
                        state=sublimits.ADOPTED,
                        ledger_id=mac.ledger_id,
                        attempt_count=count,
                        attempts_sha256=digest,
                        sublimits_sha256=sublimits.snapshot(db),
                    )

                control = tmp_path / 'control'
                control.mkdir()
                anchor = control / 'adoption.json'
                anchor.write_text(json.dumps(anchor_data), encoding='utf-8')
                ledger_path = control / 'public-launch-daily-llm-cost.json'

                with (
                    mock.patch.object(ab, 'HK_JOURNAL_ROOT', mac.root),
                    mock.patch.object(ab, 'HK_ANCHOR', anchor),
                    mock.patch.dict('os.environ', {'CJ_M4_BUDGET_PRODUCER': ab.HK_PRODUCER}),
                ):
                    hk_budget = AuthorizationBudget(
                        mac.root, clock=lambda: now_dt, authorization_guard=lambda: None, demo=True,
                    )
                    runtime = PublicLaunchGuardRuntime(
                        env={
                            SWITCH_GUARD_ENABLED: 'on',
                            SWITCH_LLM_DAILY_BUDGET_USD: '0.20',
                            SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                        },
                        cost_ledger_path=ledger_path,
                        wall_clock=wall,
                    )
                    runtime.install_worker_hooks()

                    a1 = sublimits.operation_id('owner-A')
                    a2 = sublimits.operation_id('owner-A')
                    hk_budget.begin(a1, 'model', b'hk-1')
                    with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                        hk_budget.begin(a2, 'model', b'hk-2')
                    hk_budget.finish(a1, _qwen4_max_sg_receipt('hk-1'))

                    # Re-opening HK budget verifies adoption.json & sublimits integrity cleanly!
                    hk_reopened = AuthorizationBudget(
                        mac.root, clock=lambda: now_dt, authorization_guard=lambda: None, demo=True,
                    )
                    self.assertEqual(hk_reopened.daily_budget_state('2026-12-26')['spent_micro_usd'], 14_515)
                    self.assertTrue((control / 'adoption.lock').exists())

    def test_p1_1_concurrent_interleaved_finish_and_begin_zero_double_count_zero_zombie_held(self) -> None:
        """P1-1: Slow interleaved concurrent begin()/finish() must keep SQLite & JSON 100% consistent (no double-count, no zombie held)."""
        import time

        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 15, 0, 0, tzinfo=timezone.utc))
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '0.35',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                },
                cost_ledger_path=ledger_path,
                wall_clock=wall,
            )
            orig_sync = runtime.cost_store.sync_day_state

            def slow_sync(*args, **kwargs):
                # Deliberately widen export window to expose any out-of-lock interleaving race.
                time.sleep(0.02)
                return orig_sync(*args, **kwargs)

            runtime.cost_store.sync_day_state = slow_sync  # type: ignore[method-assign]
            runtime.install_worker_hooks()

            # 2 concurrent begin() calls (2 * 142,858 = 285,716 <= 350,000)
            b_begin = threading.Barrier(2)

            def do_begin(idx: int) -> None:
                b_begin.wait()
                budget.begin(f'interleave-{idx}', 'model', f'req-{idx}'.encode())

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(do_begin, range(2)))

            sql_after_begin = budget.daily_budget_state('2026-12-26')
            json_after_begin = FileCostLedgerStore(ledger_path).get_state('2026-12-26')
            self.assertEqual(sql_after_begin['held_micro_usd'], 2 * DEFAULT_MODEL_HOLD_MICRO_USD)
            self.assertEqual(json_after_begin.held_micro_usd, 2 * DEFAULT_MODEL_HOLD_MICRO_USD)
            self.assertEqual(json_after_begin.spent_micro_usd, 0)

            # 2 concurrent finish() calls (each settles at exact 14,515 micro-USD -> total MUST be 29,030, held MUST be 0).
            b_finish = threading.Barrier(2)

            def do_finish(idx: int) -> None:
                b_finish.wait()
                budget.finish(f'interleave-{idx}', _qwen4_max_sg_receipt(f'interleave-{idx}'))

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(do_finish, range(2)))

            sql_after_finish = budget.daily_budget_state('2026-12-26')
            json_after_finish = FileCostLedgerStore(ledger_path).get_state('2026-12-26')
            self.assertEqual(sql_after_finish['spent_micro_usd'], 29_030)
            self.assertEqual(sql_after_finish['held_micro_usd'], 0)
            # Zero +50% double counting and zero zombie held overwrite!
            self.assertEqual(json_after_finish.spent_micro_usd, 29_030)
            self.assertEqual(json_after_finish.held_micro_usd, 0)

            # A subsequent begin() sees exact un-poisoned headroom ($0.35 - $0.02903 = $0.32097 >= $0.142858).
            budget.begin('interleave-3', 'model', b'req-3')
            self.assertEqual(FileCostLedgerStore(ledger_path).get_state('2026-12-26').held_micro_usd, DEFAULT_MODEL_HOLD_MICRO_USD)

    def test_p1_2_begin_export_failure_blocks_current_outbound_dispatch_and_retains_hold(self) -> None:
        """P1-2: Export failure during begin() MUST both latch fail-closed AND raise BudgetUnknown to block current dispatch."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 16, 0, 0, tzinfo=timezone.utc))
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(
                env={
                    SWITCH_GUARD_ENABLED: 'on',
                    SWITCH_LLM_DAILY_BUDGET_USD: '10.00',
                    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
                },
                cost_ledger_path=ledger_path,
                wall_clock=wall,
            )
            runtime.install_worker_hooks()

            with mock.patch.object(runtime.cost_store, 'sync_day_state', side_effect=OSError('disk full')):
                with self.assertLogs('cj_usage.audit', level='WARNING'):
                    with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                        budget.begin('reserve-export-fail', 'model', b'must-not-dispatch')

            # Process latch tripped AND SQLite HELD row retained!
            self.assertTrue(runtime.is_ledger_fault_latched())
            day_sql = budget.daily_budget_state('2026-12-26')
            self.assertEqual(day_sql['held_count'], 1)
            self.assertEqual(day_sql['held_micro_usd'], DEFAULT_MODEL_HOLD_MICRO_USD)
            # Subsequent begin() is also blocked fail-closed.
            with self.assertRaisesRegex(BudgetUnknown, 'service_budget_paused'):
                budget.begin('after-reserve-export-fail', 'model', b'blocked')

    def test_p2_1_hot_toggle_guard_off_still_settles_existing_held_row(self) -> None:
        """P2-1: Hot-toggling guard=off before finish() still settles pre-existing HELD rows so no zombie hold leaks."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / 'daily-cost.json'
            journal_dir = Path(tmp) / 'journal'
            wall = _MutableWallClock(datetime(2026, 12, 26, 17, 0, 0, tzinfo=timezone.utc))
            env = {
                SWITCH_GUARD_ENABLED: 'on',
                SWITCH_LLM_DAILY_BUDGET_USD: '0.25',
                SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
            }
            budget = AuthorizationBudget(journal_dir, clock=lambda: DEADLINE - timedelta(days=1))
            runtime = PublicLaunchGuardRuntime(env=env, cost_ledger_path=ledger_path, wall_clock=wall)
            runtime.install_worker_hooks()

            # Reserve while guard=on (holds 142,858 out of 250,000).
            budget.begin('hot-off-1', 'model', b'p1')
            self.assertEqual(budget.daily_budget_state('2026-12-26')['held_micro_usd'], DEFAULT_MODEL_HOLD_MICRO_USD)

            # Hot-toggle guard=off before finish().
            env[SWITCH_GUARD_ENABLED] = 'off'
            budget.finish('hot-off-1', _qwen4_max_sg_receipt('hot-off-1'))

            # Pre-existing HELD row was settled cleanly (held=0, spent=14,515) in both SQLite and JSON!
            sql_state = budget.daily_budget_state('2026-12-26')
            self.assertEqual(sql_state['held_count'], 0)
            self.assertEqual(sql_state['held_micro_usd'], 0)
            self.assertEqual(sql_state['spent_micro_usd'], 14_515)
            json_state = FileCostLedgerStore(ledger_path).get_state('2026-12-26')
            self.assertEqual(json_state.held_micro_usd, 0)
            self.assertEqual(json_state.spent_micro_usd, 14_515)

            # Re-enable guard=on: a new attempt fits because no zombie HELD row remains!
            env[SWITCH_GUARD_ENABLED] = 'on'
            budget.begin('hot-off-2', 'model', b'p2')
            self.assertEqual(budget.daily_budget_state('2026-12-26')['held_count'], 1)


if __name__ == '__main__':
    unittest.main()
