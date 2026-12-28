"""Real PostgreSQL 17 verification for B110-1 (#I06):
1. LISTEN/NOTIFY + exponential fallback backoff + real PG17 disconnect/reconnect (`pg_terminate_backend`).
2. Single-turn `TurnDatabaseLease` proving peak physical PG17 connections <= 2 across nested transactions,
   SAVEPOINT rollback isolation, cross-scope rejection, and 0 idle connections after `release_idle()`.
3. Live PG17 schema-84 `verify_pg_roster_safety` assertion for `CJ_ACCOUNT_ROSTER_ENABLED=on`.

Private Unix-socket PG17 only; zero external network calls ($0).
"""
from contextlib import ExitStack
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import psycopg  # noqa: E402
import migrate  # noqa: E402
import pg_suites  # noqa: E402
from cj_api.composition import CompositionUnavailable  # noqa: E402
from cj_api.db_session_reuse import TurnDatabaseLease  # noqa: E402
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from deploy.hk import account_roster_safety, delivery_listener  # noqa: E402


class _RealPgAdapter:
    """Thin real-PG17 connection opener that counts active & peak physical connections."""

    def __init__(self, conninfo):
        self._conninfo = dict(conninfo)
        self.active = 0
        self.peak = 0
        self.opens = 0
        self._lock = threading.Lock()

    def connect(self, scope, *, usage_profile=None, dedicated=False):
        raw = psycopg.connect(**self._conninfo, autocommit=False)
        adapter = self

        class _Wrapped:
            def __init__(self, inner):
                self._inner = inner
                self._closed_counted = False

            def bind_scope(self, cur):
                cur.execute("SELECT set_config('app.scope', %s, true)", (scope,))

            def close(self):
                if not self._closed_counted:
                    self._closed_counted = True
                    with adapter._lock:
                        adapter.active -= 1
                self._inner.close()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                if exc_type is not None:
                    self._inner.rollback()
                else:
                    self._inner.commit()
                self.close()
                return False

            def __getattr__(self, name):
                return getattr(self._inner, name)

        with self._lock:
            self.active += 1
            self.opens += 1
            if self.active > self.peak:
                self.peak = self.active
        return _Wrapped(raw)


def main():
    pg_bin = Path(os.environ.get('CJ_PG17_BINDIR') or '/opt/homebrew/opt/postgresql@17/bin')
    if not (pg_bin / 'initdb').is_file():
        pg_bin = pg_suites.bindir()

    with tempfile.TemporaryDirectory(prefix='b110-1-pg17-') as directory:
        root = Path(directory)
        with pg_suites.cluster(
            'b110_1_scale', port=55941, role='cj_b110_owner', root=root / 'pg', socket=root / 's', pg=pg_bin
        ) as config:
            # 1. Apply full migration chain (1..84) and verify real PG17 roster safety (migration 0081).
            with psycopg.connect(**config, autocommit=True) as conn:
                migrations = migrate.load()
                migrate.up(conn, migrations, migrations[-1]['version'])
                pg_ver = conn.execute("SHOW server_version").fetchone()[0]
                roster_report = account_roster_safety.verify_pg_roster_safety(conn)
                assert roster_report.safe, roster_report.to_dict()
                # Create a temporary test table for SAVEPOINT rollback verification.
                conn.execute('CREATE TABLE IF NOT EXISTS _b110_reuse_probe (id INT PRIMARY KEY, label TEXT)')
            print(f'PASS [1/3] PG {pg_ver} migration chain + cj_account FORCE RLS & role safety verified')

            # 2. Real PG17 LISTEN/NOTIFY + exponential fallback + backend disconnect/reconnect recovery.
            alerts = []
            ln = delivery_listener.DeliveryListener(
                config,
                alert=lambda: alerts.append(time.monotonic()),
                reconnect_backoff=True,
                reconnect_base=1,
                reconnect_max=10,
            )
            schedule = delivery_listener.ExponentialBackoff(base=1, maximum=8)
            assert ln.ensure() == 'fresh'
            assert ln.ensure() == 'listening'

            # Wake immediately on committed NOTIFY from another real PG17 session.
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
            assert out == 'notified' and elapsed < 1.5, (out, elapsed)
            assert schedule.current == 1

            # Terminate the LISTEN backend on PG17 to simulate real connection drop -> fail-closed reconnect!
            listen_pid = ln.connection.info.backend_pid
            with psycopg.connect(**config, autocommit=True) as admin:
                admin.execute('SELECT pg_terminate_backend(%s)', (listen_pid,))
            failed_out = delivery_listener.idle_wait(
                ln, 1, beat=lambda: None, stop=lambda: False, fallback_schedule=schedule
            )
            assert failed_out == 'failed', failed_out
            assert len(alerts) == 1
            # Wait out base reconnect backoff (1s) and confirm clean reconnect + fresh catch-up + next NOTIFY works.
            time.sleep(1.05)
            assert ln.ensure() == 'fresh'
            assert ln.ensure() == 'listening'
            t2 = threading.Thread(target=_send_notify)
            t2.start()
            out2 = delivery_listener.idle_wait(
                ln, 1, beat=lambda: None, stop=lambda: False, fallback_schedule=schedule
            )
            t2.join()
            assert out2 == 'notified', out2
            ln.close()
            print(f'PASS [2/3] PG17 LISTEN/NOTIFY wakeup ({elapsed:.3f}s) + pg_terminate_backend reconnect recovery')

            # 3. Real PG17 single-turn TurnDatabaseLease peak physical connections <= 2 + SAVEPOINT rollback.
            scope_a = scope_for(ISSUER, 'm4-synthetic-demo-0000000000aa')
            scope_b = scope_for(ISSUER, 'm4-synthetic-demo-0000000000bb')
            runtime_conninfo = dict(config, application_name='b110_1_turn_lease')
            adapter = _RealPgAdapter(runtime_conninfo)

            def _pg_active_backends():
                with psycopg.connect(**config, autocommit=True) as obs:
                    return obs.execute(
                        "SELECT count(*) FROM pg_stat_activity WHERE application_name = 'b110_1_turn_lease'"
                    ).fetchone()[0]

            with TurnDatabaseLease(adapter, scope_a, max_connections=2) as lease:
                # Cross-scope check fails closed immediately.
                try:
                    lease.connect(scope_b)
                    raise AssertionError('cross-scope reuse must fail closed')
                except CompositionUnavailable:
                    pass

                # Sequential reads reuse Slot 1 (peak=1).
                for i in range(4):
                    with lease.connect(scope_a) as conn:
                        with conn.cursor() as cur:
                            conn.bind_scope(cur)
                            assert cur.execute("SELECT current_setting('app.scope')").fetchone() == (scope_a,)
                assert adapter.peak == 1 and _pg_active_backends() == 1

                # Release idle before LLM wait -> real PG backend count drops to 0!
                lease.release_idle()
                assert adapter.active == 0 and _pg_active_backends() == 0

                # Nested 5-deep publication step uses <= 2 real PG17 backends via Slot 1 + Slot 2 + SAVEPOINT!
                with ExitStack() as stack:
                    c1 = stack.enter_context(lease.connect(scope_a))
                    c1.execute("INSERT INTO _b110_reuse_probe VALUES (1, 'outer_slot1')")
                    c2 = stack.enter_context(lease.connect(scope_a))
                    c2.execute("INSERT INTO _b110_reuse_probe VALUES (2, 'outer_slot2')")
                    c3 = stack.enter_context(lease.connect(scope_a))
                    c3.execute("INSERT INTO _b110_reuse_probe VALUES (3, 'sp_ok')")
                    # 4th nested checkout fails & rolls back ONLY its savepoint; id=2 and id=3 remain intact!
                    try:
                        with lease.connect(scope_a) as c4:
                            with c4.cursor() as cur:
                                cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                                cur.execute("INSERT INTO _b110_reuse_probe VALUES (4, 'sp_rolled_back')")
                                raise RuntimeError('abort inner savepoint')
                    except RuntimeError:
                        pass
                    c5 = stack.enter_context(lease.connect(scope_a))
                    assert c5.execute('SELECT count(*) FROM _b110_reuse_probe WHERE id IN (2, 3)').fetchone() == (2,)
                    assert _pg_active_backends() <= 2
                    assert adapter.peak <= 2
                    assert lease.stats.peak_physical <= 2

            assert adapter.active == 0 and _pg_active_backends() == 0
            with psycopg.connect(**config, autocommit=True) as verify_conn:
                rows = verify_conn.execute('SELECT id, label FROM _b110_reuse_probe ORDER BY id').fetchall()
                assert rows == [(1, 'outer_slot1'), (2, 'outer_slot2'), (3, 'sp_ok')], rows
            print(
                f'PASS [3/3] PG17 TurnDatabaseLease peak_physical={lease.stats.peak_physical} (<=2), '
                f'logical_checkouts={lease.stats.logical_checkouts}, savepoints={lease.stats.savepoint_checkouts}, '
                f'verified committed rows={rows}'
            )


if __name__ == '__main__':
    main()
