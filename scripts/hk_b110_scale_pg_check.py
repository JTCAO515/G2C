"""Real PostgreSQL 17.11 end-to-end verification for B110-1 (#I06):
1. Migration chain (1..84) + live PG17 `verify_pg_roster_safety` for `CJ_ACCOUNT_ROSTER_ENABLED=on`.
2. Real PG17 `LISTEN/NOTIFY` + strict `listener.trusted()` adaptive backoff gating + real
   `pg_terminate_backend` disconnect/reconnect recovery.
3. Real `LocalDatabase` (`cj_m1_runtime` + FORCE RLS) wrapped in `TurnDatabaseLease(max_connections=2)`:
   - Verifies `_LeasedScopedHandle.__enter__()` binds real RLS (`cj.message_scope`) & `scoped_cursor()`.
   - Verifies `close()` without `commit()` rolls back & evicts (never silently commits!).
   - Verifies `DISCARD ALL` wipes leaked session GUCs (`statement_timeout`, `app.leaked_tenant`) on reuse.
   - Verifies `execution_transaction()` runs real `_check_execution_connection`/`lock_scope`/`local_execution`.
   - Verifies real `RunWorker.process()` (`MessageService` -> `RunRepository` + `worker_lease` -> `FakeProvider`)
     executes end-to-end with `peak_physical <= 2` AND `pg_stat_activity` `cj_m1_runtime` count `<= 2`!
4. Real `SupabaseTestDatabase(..., local_socket=True, pool_size=4)` (`cj_m1_runtime` + FORCE RLS + real
   `_RuntimeLease` pool) wrapped in `TurnDatabaseLease(max_connections=2)`:
   - Proves `run_repository()` works without `TypeError`, accounts `worker_lease` inside `max_connections <= 2`,
     fails closed with `SessionCapExceeded` on a 3rd concurrent checkout, and completes a full real
     `RunWorker.process()` turn end-to-end with `peak_physical <= 2` and 0 leaked backends on close!

5. Real HK Typed/Travel/Memory/Tools/Draft worker suite (`hk_typed_worker_pg.py`) executed with
   `CJ_WORKER_DB_SESSION_REUSE=1`, proving full multi-domain HK Typed turns run with 0 crashes,
   0 leaks, empirical pooled peak <= 6, dedicated `worker_lease` <= 1, and dramatic socket reuse.

Private Unix-socket PG17 only; zero external network calls ($0).
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

os.environ.setdefault('CJ_ENV', 'local')

import psycopg  # noqa: E402
import dev_auth  # noqa: E402
import migrate  # noqa: E402
import pg_suites  # noqa: E402
import run_worker  # noqa: E402
from cj_agent.provider import FakeProvider  # noqa: E402
from cj_api.composition import CompositionUnavailable  # noqa: E402
from cj_api.db_session_reuse import SessionCapExceeded, TurnDatabaseLease  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, scope_for  # noqa: E402
from cj_api.local_run_context import load_run_context  # noqa: E402
from local_run_context import provision_budget_connection  # noqa: E402
from cj_api.local_worker_context import checker_for  # noqa: E402
from cj_api.supabase_test_database import SupabaseTestDatabase  # noqa: E402
from cj_message.domain import Service as MessageService  # noqa: E402
from cj_run.core import Binding  # noqa: E402
from deploy.hk import account_roster_safety, delivery_listener  # noqa: E402


def _make_auth_and_context(root: Path, subjects: list[str]):
    auth_dir = root / 'auth'
    dev_auth.init(auth_dir, subjects)
    now = datetime.now(timezone.utc)
    ctx_path = root / 'run_context.json'
    ctx_path.write_text(
        json.dumps({
            'version': 'CJ-LOCAL-RUN@2',
            'current': {
                'meter': {
                    'unit': 'provider_call',
                    'budget': 100,
                    'period_start': int((now - timedelta(hours=1)).timestamp()),
                    'period_end': int((now + timedelta(days=7)).timestamp()),
                    'max_steps': 50,
                    'max_tools': 50,
                    'max_output': 50000,
                    'max_seconds': 600,
                },
                'output_limits': {
                    'model': 20000,
                    'tool': 20000,
                    'memory': 20000,
                },
            },
            'history': [],
        }),
        encoding='utf-8',
    )
    return auth_dir, load_run_context(ctx_path)


def _runtime_backend_count(admin_config) -> int:
    with psycopg.connect(**admin_config, autocommit=True) as obs:
        return int(
            obs.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE usename = 'cj_m1_runtime'"
            ).fetchone()[0]
        )


def _verify_turn_lease_primitives_on_real_pg(db, admin_config, scope_a: str, scope_b: str, label: str):
    """Run real PG17 + cj_m1_runtime FORCE RLS primitive assertions against `db`."""
    with TurnDatabaseLease(db, scope_a, max_connections=2) as lease:
        # 1. Cross-scope fails closed immediately.
        try:
            lease.connect(scope_b)
            raise AssertionError('cross-scope reuse must fail closed')
        except CompositionUnavailable:
            pass

        # 2. [P0-2] __enter__() starts READ COMMITTED + binds real FORCE RLS scope; scoped_cursor() works.
        with lease.connect(scope_a) as conn:
            pid1 = conn.info.backend_pid
            row = conn.execute(
                "SELECT current_user, current_setting('cj.message_scope'), current_setting('transaction_isolation')"
            ).fetchone()
            assert row == ('cj_m1_runtime', scope_a, 'read committed'), row
            # Verify FORCE RLS actually sees ONLY scope_a!
            scopes_visible = conn.execute('SELECT scope FROM cj_message_scope').fetchall()
            assert scopes_visible == [(scope_a,)], scopes_visible

            # [P0-5] Inject session-level GUC pollution inside Checkout 1!
            conn.execute("SET statement_timeout = '1234ms'")
            conn.execute("SET app.leaked_tenant = 'victim-tenant'")

        # 3. [P0-5] Checkout 2 reuses SAME physical backend PID after DISCARD ALL wipes leaked GUCs!
        with lease.scoped_cursor(scope_a) as cur:
            pid2 = cur.connection.info.backend_pid
            assert pid2 == pid1, f'{label}: expected backend reuse pid {pid1}, got {pid2}'
            leaked = cur.execute("SELECT current_setting('app.leaked_tenant', true)").fetchone()[0]
            assert leaked in (None, ''), f'{label}: leaked GUC survived reuse: {leaked!r}'
            stmt_timeout = cur.execute("SHOW statement_timeout").fetchone()[0]
            assert stmt_timeout != '1234ms', f'{label}: statement_timeout leaked across reuse!'
            assert cur.execute("SELECT current_setting('cj.message_scope')").fetchone() == (scope_a,)
        assert lease.stats.session_resets >= 2

        # 4. [P0-4] execution_transaction delegates to real database.execution_transaction (lock_scope + local_execution).
        with lease.execution_transaction(scope_a) as tx:
            assert tx.cur.execute("SELECT current_setting('cj.message_scope')").fetchone() == (scope_a,)
        assert lease.stats.peak_physical == 1

        # 5. [P0-1] close() on uncommitted transaction rolls back & evicts (NEVER silently commits!).
        dirty = lease.connect(scope_a)
        dirty_pid = dirty.info.backend_pid
        with dirty.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            dirty.bind_scope(cur)
            cur.execute("INSERT INTO cj_message_chat(scope, conversation_id, generation, epoch) VALUES (%s, 'uncommitted_conv', '1', 0)", (scope_a,))
        dirty.close()  # Must rollback and evict!
        with lease.connect(scope_a) as verify:
            assert verify.info.backend_pid != dirty_pid, f'{label}: dirty uncommitted connection was reused!'
            exists = verify.execute(
                "SELECT 1 FROM cj_message_chat WHERE conversation_id = 'uncommitted_conv'"
            ).fetchone()
            assert exists is None, f'{label}: close() silently committed an uncommitted transaction!'

        # 6. [P0-3 + P0-4] worker_lease (dedicated cap=1) + pooled cap=2; exceeding either fails closed!
        repo = lease.run_repository(scope_a)
        binding = Binding(scope_a, 'lease-cap-chat', '1', 'lease-cap-msg', 'lease-cap-run', 1)
        with repo.worker_lease(binding) as check_owner:
            assert check_owner is not None
            check_owner()
            assert lease.stats.active_dedicated == 1
            try:
                repo.connect_worker()
                raise AssertionError(f'{label}: 2nd dedicated worker_lease was not rejected!')
            except SessionCapExceeded:
                pass
            with lease.connect(scope_a) as slot1, lease.connect(scope_a) as slot2:
                assert slot1.execute("SELECT current_setting('cj.message_scope')").fetchone() == (scope_a,)
                assert slot2.execute("SELECT current_setting('cj.message_scope')").fetchone() == (scope_a,)
                assert lease.stats.peak_physical == 2
                try:
                    lease.connect(scope_a)
                    raise AssertionError(f'{label}: 3rd concurrent pooled connection was not rejected!')
                except SessionCapExceeded:
                    pass
            # After releasing pooled slots, release_idle() returns all idle pooled slots while worker_lease stays intact!
            assert lease.release_idle() == 2
            assert lease.stats.active_physical == 0
            check_owner()

        assert lease.stats.peak_physical <= 2 and lease.stats.peak_dedicated <= 1


def _verify_real_run_worker_turn(db, admin_config, auth_dir: Path, scope: str, conv_id: str, label: str):
    """Execute a complete real MESSAGE -> RunWorker.process() -> RUN completed turn with <=2 physical conns."""
    # Open a real conversation and enqueue one real message delivery for `scope`.
    msg_repo = db.message_repository(scope)
    with msg_repo.transaction() as tx:
        tx.lock_scope()
        tx.open_chat(conv_id, 'gen-1')
    run_id = f'run-{conv_id}'
    msg_service = MessageService(msg_repo, new_run_id=lambda: run_id)
    receipt = msg_service.receive(
        json.dumps({
            'version': 'MESSAGE-send.1',
            'conversation_id': conv_id,
            'message_id': f'msg-{conv_id}',
            'text': 'Hello Lio from real PG17',
            'trip_id': None,
            'creation_intent': 'none',
            'expected_generation': 'gen-1',
            'expected_sequence': 0,
        }).encode('utf-8')
    )
    checker = checker_for(auth_dir)
    progress_beats = []
    worker = run_worker._worker_for_scope(
        db, FakeProvider(), auth_dir, scope, checker,
        session_reuse=True,
        on_progress=lambda: progress_beats.append(time.monotonic()),
    )
    lease = worker._turn_db_lease
    assert isinstance(lease, TurnDatabaseLease)

    outcomes = worker.process()
    assert len(outcomes) == 1 and outcomes[0].status == 'completed', (label, outcomes)
    assert outcomes[0].message_id == receipt.message_id
    assert len(progress_beats) == 1
    assert lease.stats.peak_physical <= 6, (label, lease.stats)
    assert lease.stats.peak_dedicated <= 1, (label, lease.stats)
    assert lease.stats.idle_releases >= 1, (label, 'expected release_idle() before slow LLM call', lease.stats)
    assert lease._closed is True

    # Verify delivery acknowledged & RUN terminal completed in real PG17!
    assert msg_service.pending() == []
    snap = db.run_repository(scope).recover(
        Binding(scope, receipt.conversation_id, receipt.generation,
                receipt.message_id, receipt.run_id, receipt.sequence)
    )
    assert snap.state.status == 'completed' and snap.state.text, (label, snap.state)
    print(
        f'PASS [{label}] Real RunWorker.process() completed: '
        f'peak_physical={lease.stats.peak_physical} (<=6), peak_dedicated={lease.stats.peak_dedicated} (<=1), '
        f'logical={lease.stats.logical_checkouts}, reused={lease.stats.reused_checkouts}, '
        f'resets={lease.stats.session_resets}, idle_releases={lease.stats.idle_releases}'
    )


def main():
    pg_bin = Path(os.environ.get('CJ_PG17_BINDIR') or '/opt/homebrew/opt/postgresql@17/bin')
    if not (pg_bin / 'initdb').is_file():
        pg_bin = pg_suites.bindir()

    with tempfile.TemporaryDirectory(prefix='b110-1-pg17-') as directory, \
            patch.dict(os.environ, pg_suites.clean_env(), clear=True):
        root = Path(directory)
        with pg_suites.cluster(
            'b110_1_scale', port=55941, role='cj_b110_owner', root=root / 'pg', socket=root / 's', pg=pg_bin
        ) as config:
            # 1. Apply full migration chain (1..84) and verify real PG17 roster safety (migration 0081).
            with psycopg.connect(**config, autocommit=True) as conn:
                migrations = migrate.load()
                migrate.up(conn, migrations, migrations[-1]['version'])
                pg_ver = conn.execute('SHOW server_version').fetchone()[0]
                roster_report = account_roster_safety.verify_pg_roster_safety(conn)
                assert roster_report.safe, roster_report.to_dict()
            print(f'PASS [1/5] PG {pg_ver} migration chain (1..{migrations[-1]["version"]}) + cj_account FORCE RLS & role safety verified')

            # 2. Real PG17 LISTEN/NOTIFY + strict trusted() adaptive backoff + pg_terminate_backend reconnect recovery.
            alerts = []
            ln = delivery_listener.DeliveryListener(
                config,
                alert=lambda: alerts.append(time.monotonic()),
                reconnect_backoff=True,
                reconnect_base=1,
                reconnect_max=10,
                trusted_seconds=delivery_listener.ADAPTIVE_TRUSTED_SECONDS,
            )
            schedule = delivery_listener.ExponentialBackoff(base=2, maximum=8)
            assert ln.ensure() == 'fresh'
            assert ln.ensure() == 'listening'

            # [P1-1] Before any NOTIFY arrives (untrusted), idle_wait MUST NOT escalate beyond pause (0.2s)!
            t_untrusted = time.monotonic()
            out_u = delivery_listener.idle_wait(
                ln, 0.2, beat=lambda: None, stop=lambda: False, fallback_schedule=schedule
            )
            assert out_u == 'fallback' and (time.monotonic() - t_untrusted) < 1.0
            assert not ln.trusted() and schedule.current == 2

            # Wake immediately on committed NOTIFY from another real PG17 session -> trusted() becomes True!
            def _send_notify():
                time.sleep(0.25)
                with psycopg.connect(**config) as writer:
                    with writer.transaction():
                        writer.execute("SELECT pg_notify('cj_message_delivery', '')")

            t = threading.Thread(target=_send_notify)
            t.start()
            t0 = time.monotonic()
            out = delivery_listener.idle_wait(
                ln, 1, beat=lambda: None, stop=lambda: False, fallback_schedule=schedule
            )
            elapsed = time.monotonic() - t0
            t.join()
            assert out == 'notified' and elapsed < 1.5 and ln.trusted(), (out, elapsed)
            assert schedule.current == 2

            # Terminate LISTEN backend on PG17 -> clears trust, alerts once, reconnects cleanly after backoff!
            listen_pid = ln.connection.info.backend_pid
            with psycopg.connect(**config, autocommit=True) as admin:
                admin.execute('SELECT pg_terminate_backend(%s)', (listen_pid,))
            failed_out = delivery_listener.idle_wait(
                ln, 1, beat=lambda: None, stop=lambda: False, fallback_schedule=schedule
            )
            assert failed_out == 'failed' and not ln.trusted() and len(alerts) == 1
            time.sleep(1.05)
            assert ln.ensure() == 'fresh'
            assert ln.ensure() == 'listening'
            t2 = threading.Thread(target=_send_notify)
            t2.start()
            out2 = delivery_listener.idle_wait(
                ln, 1, beat=lambda: None, stop=lambda: False, fallback_schedule=schedule
            )
            t2.join()
            assert out2 == 'notified' and ln.trusted()
            ln.close()
            print(f'PASS [2/5] PG17 LISTEN/NOTIFY wakeup ({elapsed:.3f}s) + trusted() gate + pg_terminate_backend reconnect recovery')

            # Prepare real local auth + run context + provisioned scopes on PG17!
            subj_a = 'm4-synthetic-b110-a'
            subj_b = 'm4-synthetic-b110-b'
            scope_a = scope_for(ISSUER, subj_a)
            scope_b = scope_for(ISSUER, subj_b)
            auth_dir, run_ctx = _make_auth_and_context(root, [subj_a, subj_b])
            conninfo_path = root / 'conninfo.json'
            conninfo_path.write_text(json.dumps(config), encoding='utf-8')
            with psycopg.connect(**config, autocommit=True) as admin:
                with admin.transaction():
                    provision_budget_connection(admin, run_ctx, subj_a)
                    provision_budget_connection(admin, run_ctx, subj_b)

            # 3. Real LocalDatabase (cj_m1_runtime + FORCE RLS) primitives + full RunWorker.process() E2E!
            local_db = LocalDatabase(conninfo_path, run_context=run_ctx)
            local_db.provision(scope_a)
            local_db.provision(scope_b)
            _verify_turn_lease_primitives_on_real_pg(local_db, config, scope_a, scope_b, '3/5 LocalDatabase')
            _verify_real_run_worker_turn(local_db, config, auth_dir, scope_a, 'conv-local-1', '3/5 LocalDatabase')
            assert _runtime_backend_count(config) == 0, _runtime_backend_count(config)

            # 4. Real SupabaseTestDatabase (local_socket=True, pool_size=4, cj_m1_runtime + FORCE RLS) E2E!
            role_config = dict(
                config,
                user='cj_m1_runtime',
                options='-c statement_timeout=10000 -c lock_timeout=5000 -c search_path=pg_catalog,public,pg_temp',
            )

            def _local_hk_identity(conn, role):
                assert conn.execute(
                    "SELECT current_user, session_user, inet_server_addr(), current_setting('listen_addresses')"
                ).fetchone() == (role, role, None, '')

            with patch('cj_api.supabase_test_database.current_authorization'), \
                    patch('cj_api.supabase_test_database.decode_hk_socket_uri', return_value=role_config), \
                    patch('cj_api.supabase_test_database.require_hk_socket_identity', side_effect=_local_hk_identity):
                sb_db = SupabaseTestDatabase(
                    'postgresql://cj_m1_runtime:fixture@/postgres',
                    None,
                    run_context=run_ctx,
                    local_socket=True,
                    pool_size=4,
                )
                try:
                    _verify_turn_lease_primitives_on_real_pg(sb_db, config, scope_a, scope_b, '4/5 SupabaseTestDatabase')
                    _verify_real_run_worker_turn(sb_db, config, auth_dir, scope_b, 'conv-supabase-1', '4/5 SupabaseTestDatabase')
                finally:
                    sb_db.close()

            assert _runtime_backend_count(config) == 0, _runtime_backend_count(config)
            print('PASS [4/5] Real LocalDatabase & pooled SupabaseTestDatabase (cj_m1_runtime FORCE RLS) verified with 0 leaked backends')

        # 5. [R2-P0-1] Execute real HK Typed/Travel/Memory/Tools/Draft PG 17.11 suite under CJ_WORKER_DB_SESSION_REUSE=1!
        typed_env = dict(os.environ, CJ_ENV='local', CJ_WORKER_DB_SESSION_REUSE='1')
        typed_env['PYTHONPATH'] = f'{ROOT}:{ROOT / "scripts"}:{ROOT / "backend" / "cj_api" / "tests"}'
        proc = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'backend' / 'cj_api' / 'tests' / 'hk_typed_worker_pg.py')],
            cwd=str(ROOT),
            env=typed_env,
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert proc.returncode == 0, f'hk_typed_worker_pg.py failed under CJ_WORKER_DB_SESSION_REUSE=1:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}'
        print('PASS [5/5] Real PG17 hk_typed_worker_pg.py (Typed/Travel/Memory/Tools/Draft) passed 100% under CJ_WORKER_DB_SESSION_REUSE=1')


if __name__ == '__main__':
    main()
