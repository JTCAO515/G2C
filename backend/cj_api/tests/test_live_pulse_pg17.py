"""Real PostgreSQL 17 integration, RLS, CHECK, trigger & rollback tests for migration 0086_live_pulse.sql."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

import psycopg

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / 'scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api.live_pulse import (  # noqa: E402
    AnomalyRuleCode,
    BadgeState,
    OpsAction,
    PgLivePulseRepository,
    SignalType,
    SignalValue,
    TriggerSurface,
    place_ref_for,
)
from cj_api.live_pulse.repository import LivePulseError  # noqa: E402


def _pg17_bindir() -> Path | None:
    explicit = os.environ.get('CJ_PG_BINDIR')
    if explicit and (Path(explicit) / 'initdb').is_file():
        return Path(explicit)
    brew17 = Path('/opt/homebrew/opt/postgresql@17/bin')
    if (brew17 / 'initdb').is_file():
        return brew17
    try:
        candidate = pg_suites.bindir()
        if (candidate / 'initdb').is_file():
            return candidate
    except Exception:
        return None
    return None


class TestLivePulseMigration0086Static(unittest.TestCase):
    def test_0086_has_zero_security_definer_and_strict_search_path(self) -> None:
        sql = (REPO_ROOT / 'backend/migrations/0086_live_pulse.sql').read_text(encoding='utf-8')
        code_only = re.sub(r'--[^\n]*', '', sql)
        self.assertNotIn('SECURITY DEFINER', code_only.upper())
        self.assertNotIn('CREATE ROLE', code_only.upper())
        created_fns = re.findall(r'(?is)\bCREATE\s+FUNCTION\s+public\.([a-z0-9_]+)\s*\(', code_only)
        self.assertEqual(len(created_fns), 10)
        search_paths = re.findall(r"(?is)SECURITY\s+INVOKER\s+SET\s+search_path\s*=\s*''", code_only)
        self.assertEqual(len(search_paths), len(created_fns))
        self.assertIn('WITH (security_invoker = true)', code_only)


class TestLivePulsePg17RLSAndRepository(unittest.TestCase):
    @unittest.skipUnless(_pg17_bindir() is not None, 'PostgreSQL initdb binary unavailable')
    def test_full_pg17_rls_checks_cascade_k5_and_down_refusal(self) -> None:
        pg_bin = _pg17_bindir()
        assert pg_bin is not None
        migrations = migrate.load()
        self.assertGreaterEqual(migrations[-1]['version'], 86)
        self.assertTrue(any(m['version'] == 86 and m['name'] == 'live_pulse' for m in migrations))

        with tempfile.TemporaryDirectory(prefix='cj-lp-0086-') as tmpdir, pg_suites.cluster(
            'live_pulse_0086',
            port=55946,
            role='cj_lp_owner',
            socket=f'{tmpdir}/s',
            root=f'{tmpdir}/c',
            pg=pg_bin,
        ) as config:
            owner_conn = lambda: psycopg.connect(**config)  # noqa: E731
            runtime_conn = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))  # noqa: E731
            metrics_ro_conn = lambda: psycopg.connect(**dict(config, user='cj_ops_metrics_ro'))  # noqa: E731
            feedback_ro_conn = lambda: psycopg.connect(**dict(config, user='cj_ops_feedback_ro'))  # noqa: E731
            cleanup_conn = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))  # noqa: E731

            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.up(conn, migrations, 86)

            # 1. Verify ENABLE + FORCE RLS on all 5 Live Pulse tables
            lp_tables = (
                'cj_live_pulse_account_salt',
                'cj_live_pulse_events',
                'cj_live_pulse_summary',
                'cj_live_pulse_anomalies',
                'cj_live_pulse_admin_audit',
            )
            with owner_conn() as conn:
                rows = conn.execute(
                    'SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity '
                    'FROM pg_catalog.pg_class c '
                    'JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace '
                    "WHERE n.nspname = 'public' AND c.relname = ANY(%s) ORDER BY c.relname",
                    (list(lp_tables),),
                ).fetchall()
                self.assertEqual(len(rows), 5)
                for name, rls, force_rls in rows:
                    self.assertTrue(rls and force_rls, f'{name} missing FORCE RLS')

                # Seed 8 test scopes in cj_message_scope for runtime tests
                for i in range(8):
                    conn.execute(
                        'INSERT INTO public.cj_message_scope(scope) VALUES (%s) ON CONFLICT DO NOTHING',
                        (f'local:https://local.g2c.invalid:lp-user-{i}',),
                    )
                conn.commit()

            # 2. Training/metrics/feedback roles have ZERO access to Live Pulse tables (ADR-0020 isolation)
            for ro_fn, label in ((metrics_ro_conn, 'cj_ops_metrics_ro'), (feedback_ro_conn, 'cj_ops_feedback_ro')):
                for tbl in lp_tables:
                    with ro_fn() as conn:
                        with self.assertRaises(psycopg.errors.InsufficientPrivilege, msg=f'{label} read {tbl}'):
                            conn.execute(f'SELECT 1 FROM public.{tbl} LIMIT 1')

            # 3. Runtime cannot read or write cj_live_pulse_admin_audit
            with runtime_conn() as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('SELECT 1 FROM public.cj_live_pulse_admin_audit LIMIT 1')

            # 4. Helper for scope-bound runtime connection
            def connect_scoped(scope: str):
                conn = runtime_conn()
                conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
                return conn

            repo = PgLivePulseRepository(
                connect_runtime=connect_scoped,
                connect_public_export=runtime_conn,
                connect_ops=owner_conn,
                dedupe_pepper=b'k' * 32,
                device_pepper=b'd' * 32,
            )
            repo_no_ops = PgLivePulseRepository(
                connect_runtime=connect_scoped,
                dedupe_pepper=b'k' * 32,
                device_pepper=b'd' * 32,
            )
            with self.assertRaises(LivePulseError) as no_ops_ctx:
                repo_no_ops.list_open_anomalies()
            self.assertEqual(no_ops_ctx.exception.status_code, 503)

            # 5. DB CHECK refuses amap_id, mismatched signal/value, and N=2 verified_consensus
            with connect_scoped('local:https://local.g2c.invalid:lp-user-0') as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        'INSERT INTO public.cj_live_pulse_events('
                        'event_id, place_id, city_slug, signal_type, signal_value, trust_tier, '
                        'trigger_surface, bucket_granularity, time_bucket_utc, expires_at, cooldown_epoch, '
                        'dedupe_hmac, device_fp_hmac, device_day_bucket, status) '
                        "VALUES ('lpv_" + '1' * 32 + "', 'pl_bj_amap_gate', 'beijing', 'queue_band', 'lt_15m', 2, "
                        "'place_page_strip', '15m', now(), now()+interval '3h', 1, "
                        "decode('" + 'aa' * 32 + "', 'hex'), decode('" + 'bb' * 32 + "', 'hex'), current_date, 'active')"
                    )
                conn.rollback()

            with connect_scoped('local:https://local.g2c.invalid:lp-user-0') as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        'INSERT INTO public.cj_live_pulse_summary('
                        'place_id, signal_type, place_ref, city_slug, badge_state, dominant_value, '
                        'independent_n, consensus_ratio_bps, wilson_lower_bps) '
                        "VALUES ('pl_bj_gugong', 'queue_band', %s, 'beijing', 'verified_consensus', 'lt_15m', 2, 10000, 5000)",
                        (str(place_ref_for('pl_bj_gugong')),),
                    )
                conn.rollback()

            # 6. End-to-end PG17 repository flow: 5 independent travelers -> verified_consensus & k>=5 export
            for i in range(5):
                res = repo.submit_vote(
                    scope=f'local:https://local.g2c.invalid:lp-user-{i}',
                    place_id='pl_bj_gugong',
                    signal_type=SignalType.PASSPORT_GATE_SMOOTH,
                    signal_value=SignalValue.DIRECT_SCAN_OK,
                    trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                    trust_tier=2,
                    device_token=f'pg-dev-{i}',
                )
                self.assertEqual(res.outcome, 'recorded')
                if i < 2:
                    self.assertEqual(res.summary.badge_state, BadgeState.INSUFFICIENT_DATA)
                else:
                    self.assertEqual(res.summary.badge_state, BadgeState.VERIFIED_CONSENSUS)
                if i == 3:
                    # At N=4 (<5), public k>=5 RLS + view must return empty!
                    self.assertEqual(repo.export_public_k5(), [])

            # P1-5: Identical repeat vote returns 200 idempotent_noop; conflicting value returns 409 cooldown_active
            repeat_res = repo.submit_vote(
                scope='local:https://local.g2c.invalid:lp-user-0',
                place_id='pl_bj_gugong',
                signal_type=SignalType.PASSPORT_GATE_SMOOTH,
                signal_value=SignalValue.DIRECT_SCAN_OK,
                trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                trust_tier=2,
                device_token='pg-dev-0',
            )
            self.assertEqual(repeat_res.outcome, 'idempotent_noop')
            self.assertIsNone(repeat_res.undo_token)
            with self.assertRaises(LivePulseError) as cool_ctx:
                repo.submit_vote(
                    scope='local:https://local.g2c.invalid:lp-user-0',
                    place_id='pl_bj_gugong',
                    signal_type=SignalType.PASSPORT_GATE_SMOOTH,
                    signal_value=SignalValue.GATE_FRICTION,
                    trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                    trust_tier=2,
                    device_token='pg-dev-0',
                )
            self.assertEqual(cool_ctx.exception.status_code, 409)
            self.assertEqual(cool_ctx.exception.code, 'cooldown_active')

            # Same device with user-5 must hit DB partial unique index -> 409 device_daily_limit_reached
            with self.assertRaises(LivePulseError) as conflict_ctx:
                repo.submit_vote(
                    scope='local:https://local.g2c.invalid:lp-user-5',
                    place_id='pl_bj_gugong',
                    signal_type=SignalType.PASSPORT_GATE_SMOOTH,
                    signal_value=SignalValue.DIRECT_SCAN_OK,
                    trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                    trust_tier=2,
                    device_token='pg-dev-0',
                )
            self.assertEqual(conflict_ctx.exception.status_code, 409)
            self.assertEqual(conflict_ctx.exception.code, 'device_daily_limit_reached')

            # At N=5, public k>=5 export succeeds through PG17 FORCE RLS + security_invoker view
            exported = repo.export_public_k5()
            self.assertEqual(len(exported), 1)
            self.assertEqual(exported[0].place_id, 'pl_bj_gugong')
            self.assertEqual(exported[0].independent_n_90d, 5)

            # Account salt cross-scope RLS isolation & rotation
            with connect_scoped('local:https://local.g2c.invalid:lp-user-0') as conn:
                visible = conn.execute('SELECT scope FROM public.cj_live_pulse_account_salt').fetchall()
                self.assertEqual(visible, [('local:https://local.g2c.invalid:lp-user-0',)])
            rotated_at = repo.rotate_identity_salt(scope='local:https://local.g2c.invalid:lp-user-0')
            self.assertIsNotNone(rotated_at)

            # Runtime undo transitions active -> undone, and summary updates
            u_vote = repo.submit_vote(
                scope='local:https://local.g2c.invalid:lp-user-5',
                place_id='pl_bj_gugong',
                signal_type=SignalType.QUEUE_BAND,
                signal_value=SignalValue.LT_15M,
                trigger_surface=TriggerSurface.SHOW_CARD_DISMISS,
                trust_tier=2,
                device_token='pg-dev-5',
            )
            assert u_vote.event_id is not None and u_vote.undo_token is not None
            after_undo = repo.undo_vote(
                scope='local:https://local.g2c.invalid:lp-user-5',
                event_id=u_vote.event_id,
                undo_token=u_vote.undo_token,
            )
            self.assertEqual(after_undo.badge_state, BadgeState.INSUFFICIENT_DATA)

            # P2-11: Session TZ 'Asia/Kolkata' (+05:30) still quantizes 15m bucket strictly in UTC
            with connect_scoped('local:https://local.g2c.invalid:lp-user-6') as conn:
                conn.execute("SET TIME ZONE 'Asia/Kolkata'")
                tb_kolkata = conn.execute(
                    'INSERT INTO public.cj_live_pulse_events('
                    'event_id, place_id, city_slug, signal_type, signal_value, trust_tier, '
                    'trigger_surface, bucket_granularity, time_bucket_utc, expires_at, cooldown_epoch, '
                    'dedupe_hmac, device_fp_hmac, device_day_bucket, status) '
                    "VALUES ('lpv_" + '9' * 32 + "', 'pl_bj_gugong', 'beijing', 'queue_band', 'lt_15m', 2, "
                    "'place_page_strip', '15m', now(), now()+interval '3h', 99999, "
                    "decode('" + 'cc' * 32 + "', 'hex'), decode('" + 'dd' * 32 + "', 'hex'), current_date, 'active') "
                    "RETURNING time_bucket_utc AT TIME ZONE 'UTC'"
                ).fetchone()[0]
                self.assertEqual(tb_kolkata.minute % 15, 0)
                self.assertEqual(tb_kolkata.second, 0)
                conn.rollback()

            # P1-5 + P0-1 + P0-2: Critical closure alert inserts anomaly in PG17, operator locks
            # admin_override_locked, runtime forging/overwriting fails with 42501, yet normal user
            # voting succeeds without 42501 while preserving admin_override_locked!
            for idx in (0, 1):
                repo.submit_vote(
                    scope=f'local:https://local.g2c.invalid:lp-user-{idx}',
                    place_id='pl_bj_gugong',
                    signal_type=SignalType.VENUE_UNEXPECTEDLY_CLOSED,
                    signal_value=SignalValue.UNEXPECTEDLY_CLOSED,
                    trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                    trust_tier=3,
                    device_token=f'closure-dev-{idx}',
                )
            open_anoms = repo.list_open_anomalies()
            crit_anoms = [a for a in open_anoms if a.rule_code is AnomalyRuleCode.CRITICAL_CLOSURE_ALERT]
            self.assertEqual(len(crit_anoms), 1)
            detail = repo.place_detail(place_id='pl_bj_gugong')
            self.assertIn(crit_anoms[0].anomaly_id, detail['open_anomaly_ids'])

            # Operator resolves anomaly and locks admin_override_locked
            res_ops = repo.resolve_anomaly(
                staff='jt_admin',
                anomaly_id=crit_anoms[0].anomaly_id,
                action=OpsAction.CONFIRM_ALERT,
                reason='Confirmed Palace Museum official maintenance closure.',
                override_value=SignalValue.UNEXPECTEDLY_CLOSED,
                override_hours=24,
                official_notice_url='https://www.dpm.org.cn/notice/20261230',
            )
            self.assertEqual(res_ops['badge_state'], 'admin_override_locked')
            self.assertEqual(len(repo.audit_tail()), 1)

            # P0-1 (a): cj_m1_runtime cannot INSERT or UPDATE to forge admin_override_locked or overwrite active lock
            with connect_scoped('local:https://local.g2c.invalid:lp-user-2') as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'INSERT INTO public.cj_live_pulse_summary('
                        'place_id, signal_type, place_ref, city_slug, badge_state, dominant_value) '
                        "VALUES ('pl_bj_tiantan', 'queue_band', %s, 'beijing', 'admin_override_locked', 'lt_15m')",
                        (str(place_ref_for('pl_bj_tiantan')),),
                    )
                conn.rollback()
            with connect_scoped('local:https://local.g2c.invalid:lp-user-2') as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        "UPDATE public.cj_live_pulse_summary SET badge_state = 'admin_override_locked' "
                        "WHERE place_id = 'pl_bj_gugong' AND signal_type = 'passport_gate_smooth'"
                    )
                conn.rollback()
            with connect_scoped('local:https://local.g2c.invalid:lp-user-2') as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        "UPDATE public.cj_live_pulse_summary SET badge_state = 'verified_consensus', "
                        "dominant_value = 'open_confirmed' "
                        "WHERE place_id = 'pl_bj_gugong' AND signal_type = 'venue_unexpectedly_closed'"
                    )
                conn.rollback()

            # P0-1 (b): Normal user vote on override-locked signal succeeds (no 42501!) and preserves lock
            v_under_lock = repo.submit_vote(
                scope='local:https://local.g2c.invalid:lp-user-6',
                place_id='pl_bj_gugong',
                signal_type=SignalType.VENUE_UNEXPECTEDLY_CLOSED,
                signal_value=SignalValue.OPEN_CONFIRMED,
                trigger_surface=TriggerSurface.PLACE_PAGE_STRIP,
                trust_tier=2,
                device_token='closure-dev-6',
            )
            self.assertEqual(v_under_lock.outcome, 'recorded')
            self.assertEqual(v_under_lock.summary.badge_state, BadgeState.ADMIN_OVERRIDE_LOCKED)
            self.assertEqual(v_under_lock.summary.dominant_value, SignalValue.UNEXPECTEDLY_CLOSED)

            # P0-2: View projects admin_override_value when active, and hides expired admin_override_locked
            # even when summary_expires_at is far in the future!
            with owner_conn() as conn:
                # Active override with differing dominant_value -> view must project admin_override_value
                conn.execute(
                    "UPDATE public.cj_live_pulse_summary "
                    "SET dominant_value = 'open_confirmed', "
                    "    independent_n_90d = 6, "
                    "    summary_expires_at = clock_timestamp() + interval '30 days' "
                    "WHERE place_id = 'pl_bj_gugong' AND signal_type = 'venue_unexpectedly_closed'"
                )
                conn.commit()
            active_snaps = repo.get_summaries(
                scope='local:https://local.g2c.invalid:lp-user-0',
                place_ids=['pl_bj_gugong'],
            )['pl_bj_gugong']
            closure_snap = [s for s in active_snaps if s.signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED][0]
            self.assertEqual(closure_snap.dominant_value, SignalValue.UNEXPECTEDLY_CLOSED)
            self.assertTrue(closure_snap.is_active_at(datetime.now(timezone.utc)))
            k5_with_override = [s for s in repo.export_public_k5() if s.signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED]
            self.assertEqual(len(k5_with_override), 1)
            self.assertEqual(k5_with_override[0].dominant_value, SignalValue.UNEXPECTEDLY_CLOSED)

            # Expire admin_override_expires_at while keeping summary_expires_at +30d -> hidden in BOTH views!
            with owner_conn() as conn:
                conn.execute(
                    "UPDATE public.cj_live_pulse_summary "
                    "SET admin_override_expires_at = clock_timestamp() - interval '1 hour', "
                    "    summary_expires_at = clock_timestamp() + interval '30 days' "
                    "WHERE place_id = 'pl_bj_gugong' AND signal_type = 'venue_unexpectedly_closed'"
                )
                conn.commit()
            active_after_exp = repo.get_summaries(
                scope='local:https://local.g2c.invalid:lp-user-0',
                place_ids=['pl_bj_gugong'],
            )['pl_bj_gugong']
            self.assertEqual(
                [s for s in active_after_exp if s.signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED],
                [],
            )
            self.assertEqual(
                [s for s in repo.export_public_k5() if s.signal_type is SignalType.VENUE_UNEXPECTEDLY_CLOSED],
                [],
            )

            # P1-2: cj_local_cleanup DELETE on cj_live_pulse_anomalies succeeds (requires lp_anomalies_cleanup_read)
            with owner_conn() as conn:
                conn.execute(
                    'INSERT INTO public.cj_live_pulse_anomalies('
                    'anomaly_id, place_id, city_slug, signal_type, rule_code, severity, status, '
                    'metrics_json, resolved_at, resolved_by_staff, resolution_note) '
                    "VALUES ('lpa_" + '7' * 32 + "', 'pl_bj_gugong', 'beijing', 'queue_band', "
                    "'BURST_VOLUME_SPIKE', 'P1', 'dismissed_quarantined', '{\"count_30m\":6}'::jsonb, "
                    "clock_timestamp() - interval '190 days', 'jt_admin', 'Aged retention test')"
                )
                conn.commit()
            with cleanup_conn() as conn:
                conn.execute("SELECT pg_catalog.set_config('cj.cleanup_purpose', 'live_pulse_retention', true)")
                cur_del = conn.execute("DELETE FROM public.cj_live_pulse_anomalies WHERE status <> 'open'")
                self.assertEqual(cur_del.rowcount, 1)
                conn.commit()

            # Append-only guard on cj_live_pulse_admin_audit refuses UPDATE/DELETE even for owner
            with owner_conn() as conn:
                aid = conn.execute(
                    'INSERT INTO public.cj_live_pulse_admin_audit('
                    'staff_username, action, place_id, signal_type, reason) '
                    "VALUES ('jt_admin', 'lock_place_cooldown', 'pl_bj_gugong', 'queue_band', 'Brigade guard') "
                    'RETURNING audit_id'
                ).fetchone()[0]
                conn.commit()
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('UPDATE public.cj_live_pulse_admin_audit SET reason = %s WHERE audit_id = %s', ('tamper', aid))
                conn.rollback()
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('DELETE FROM public.cj_live_pulse_admin_audit WHERE audit_id = %s', (aid,))
                conn.rollback()

            # Non-empty 0086 down must refuse rollback
            with psycopg.connect(**config, autocommit=True) as conn:
                with self.assertRaises(psycopg.errors.RaiseException):
                    migrate.down(conn, migrations, 85)

            # Cascade delete of cj_message_scope physically erases cj_live_pulse_account_salt
            with owner_conn() as conn:
                conn.execute(
                    'DELETE FROM public.cj_message_scope WHERE scope = %s',
                    ('local:https://local.g2c.invalid:lp-user-0',),
                )
                left = conn.execute(
                    'SELECT count(*) FROM public.cj_live_pulse_account_salt WHERE scope = %s',
                    ('local:https://local.g2c.invalid:lp-user-0',),
                ).fetchone()[0]
                self.assertEqual(left, 0)
                conn.commit()

            # Cleanup clear works via cj_local_cleanup with purpose='live_pulse_clear'
            with cleanup_conn() as conn:
                conn.execute("SELECT pg_catalog.set_config('cj.cleanup_purpose', 'live_pulse_clear', true)")
                conn.execute('DELETE FROM public.cj_live_pulse_events')
                conn.execute('DELETE FROM public.cj_live_pulse_summary')
                cur_anom_clear = conn.execute('DELETE FROM public.cj_live_pulse_anomalies')
                self.assertGreaterEqual(cur_anom_clear.rowcount, 1)
                conn.commit()


if __name__ == '__main__':
    unittest.main()
