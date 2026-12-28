"""Build 109 (G2C v4 Focus-First Architecture, Phase 1-A): PG 17.11 isolated cluster verification.

Exercises migrations 0082, 0083, and 0084 on fresh private Unix-socket PG17 clusters via
scripts/pg_suites.py:
  1. Three-batch independent migration lifecycle (up 81->82->83->84, down 84->83->82->81, up 82->84),
     non-empty & REPEATABLE READ down refusals, zero new SECURITY DEFINER, SET search_path='' audit.
  2. Strict schema constraints across all 5 core tables (cj_dialogue_episode, cj_focus_frame,
     cj_decision_slot, cj_turn_binding, cj_turn_event) plus Batch 2/3 tables, DB clock stamping
     (P2-1), composite payload_ref/item_ref FKs (P2-2), and multi-dimensional array safety (P1-2).
  3. Adversarial cases:
       #07: immutable decision slots (delete-1-never-renumbers-2; runtime UPDATE/DELETE refused)
       #08: dual-target revocation preserving independent B
       #09: rank_root_ids overlap invalidating hotel-centered ranking of B
       #10: provenance_complete=false fail-closed across 999/1000/1001/10000 chain sizes
       #11: MVCC write-skew concurrency probes A & B (zero ghost payloads/rows)
       #12: nullable memory_epoch (NULL != 0 when cj_memory_scope absent)
       #14: request_id uniqueness + 32-byte HMAC request_mac conflict detection
       #16: contiguous turn_event sequence + partial unique index rejecting double end/stop +
            pre-lock auth preventing cross-tenant lock-wait side-channel (P1-1)
       #19: irreversible revocation (cj_v4_revoked_root & 0044 cj_memory_erasure_fence),
            write-time 0044 erasure-fence refusal, restricted-role slot_visible fail-closed,
            late-writer refusal without cleanup switch, and new root after re-consent
       #22: cross-account V->U denial, pool-reuse unbound/mismatched double-GUC denial,
            account_retired fence denial, cross-account cj_local_cleanup attack denial (frozen
            plan_bytes + step digest + account fence), and zero access for ops/signin/PUBLIC roles
       #23: real pg_dump/pg_restore rehearsal + deployment_instance rotation auto-fail-closed +
            missing fence / tampered pin / weakened RLS / column-level grant escalation /
            BYPASSRLS / dropped or rogue pg_policies fail-closed + deploy/recovery.py monotonicity
  4. Real TripAuthorityAccountHook end-to-end integration with kind='plan' episode + 7 v4 tables.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
import pg_suites  # noqa: E402
from cj_agent.draft import trip_scope_for  # noqa: E402
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from cj_cleanup import hooks_v1_1  # noqa: E402
from cj_cleanup.core import encode as cleanup_encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze as freeze_registry  # noqa: E402
from cj_cleanup.store import Store as CleanupStore  # noqa: E402
from cj_memory_withdrawal.account_cleanup import TripAuthorityAccountHook  # noqa: E402
from deploy import recovery  # noqa: E402
from deploy.hk import demo_schema, memory_erasure_recover_tool as recover_tool  # noqa: E402

NOW = datetime.now(timezone.utc)
LATER = NOW + timedelta(hours=2)
USER_U = scope_for(ISSUER, 'm4-synthetic-demo-v4user00000u')
USER_V = scope_for(ISSUER, 'm4-synthetic-demo-v4user00000v')
USER_W = scope_for(ISSUER, 'm4-synthetic-demo-v4user00000w')
USER_RACE = scope_for(ISSUER, 'm4-synthetic-demo-v4user000rac')
USER_HOOK = scope_for(ISSUER, 'm4-synthetic-demo-v4user00hook')
USER_ATK = scope_for(ISSUER, 'm4-synthetic-demo-v4user000atk')
TRIP_U = trip_scope_for(USER_U)
TRIP_V = trip_scope_for(USER_V)
TRIP_W = trip_scope_for(USER_W)
TRIP_RACE = trip_scope_for(USER_RACE)
TRIP_HOOK = trip_scope_for(USER_HOOK)
TRIP_ATK = trip_scope_for(USER_ATK)

V4_ACCOUNT_TABLES = (
    'cj_dialogue_episode',
    'cj_focus_frame',
    'cj_decision_slot',
    'cj_turn_binding',
    'cj_turn_event',
    'cj_v4_payload_registry',
    'cj_v4_revoked_root',
)
V4_ALL_TABLES = V4_ACCOUNT_TABLES + ('cj_v4_restore_fence_pin',)
ZERO_ACCESS_ROLES = (
    'cj_ops_console',
    'cj_ops_metrics_ro',
    'cj_ops_feedback_ro',
    'cj_signin_worker',
    'cj_signin_admin',
    'cj_signin_email_match',
    'cj_account_provisioner',
)


def _h(text: str) -> str:
    return sha256(text.encode('utf-8')).hexdigest()


def _mac(label: str) -> bytes:
    return hmac.new(b'synthetic-v4-hmac-key-0000000001', label.encode('utf-8'), sha256).digest()


def _expect_pg_error(fn, *sqlstates, constraint_name=None, message_substr=None):
    try:
        fn()
    except psycopg.Error as exc:
        assert exc.sqlstate in sqlstates, (sqlstates, exc.sqlstate, str(exc)[:300])
        if constraint_name is not None:
            actual = getattr(exc.diag, 'constraint_name', None)
            assert actual == constraint_name, (constraint_name, actual, str(exc)[:300])
        if message_substr is not None:
            assert message_substr in str(exc), (message_substr, str(exc)[:300])
        return exc
    raise AssertionError(f'expected psycopg error in {sqlstates}')


def _bind_runtime(conn, msg_scope: str | None, trip_scope: str | None):
    if msg_scope is not None:
        conn.execute("SELECT set_config('cj.message_scope', %s, true)", (msg_scope,))
    if trip_scope is not None:
        conn.execute("SELECT set_config('cj.trip_scope', %s, true)", (trip_scope,))


def _bind_cleanup(conn, *, scope: str, subject_digest: str, operation_id: str, purpose: str):
    conn.execute(
        "SELECT set_config('cj.cleanup_scope', %s, true),"
        " set_config('cj.cleanup_subject', %s, true),"
        " set_config('cj.cleanup_operation', %s, true),"
        " set_config('cj.cleanup_purpose', %s, true)",
        (scope, subject_digest, operation_id, purpose),
    )


def _seed_cleanup_op(owner_conn, *, subject_digest: str, operation_id: str, purpose: str,
                     domain_scope: str, blocked: bool = False, with_step: bool = True,
                     step_state: str = 'in_progress', corrupt_step_digest: bool = False,
                     install_fence: bool = False, owner_scope: str | None = None,
                     namespaces: list[str] | None = None):
    plan_obj = {'business/trip-authoritative': {'domain_scope': domain_scope, 'selection': {'kind': purpose}}}
    plan = cleanup_encode(plan_obj)
    mini_reg = cleanup_encode({
        'version': 'v4-hook-fixture',
        'stores': [{'id': 'business', 'objects': [{'id': 'trip-authoritative', 'cleanup_protocol': 'CLEANUP@1.1'}]}],
    })
    manifest = freeze_registry(mini_reg, ('business/trip-authoritative',), versions=('CLEANUP@1.1',))
    owner_conn.execute(
        'INSERT INTO public.cj_cleanup_operation('
        'subject_digest, operation_id, confirmation_digest, purpose, plan_digest, plan_bytes,'
        'registry_bytes, inventory, protocol_versions, targets, blocked'
        ') VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)',
        (
            subject_digest,
            operation_id,
            _h('confirm-' + operation_id),
            purpose,
            sha256(plan).hexdigest(),
            plan,
            mini_reg,
            '["business/trip-authoritative"]',
            '["CLEANUP@1.1"]',
            '["business/trip-authoritative"]',
            blocked,
        ),
    )
    hook_req = None
    invocation_id = 'inv-' + operation_id
    if with_step:
        sel = Selection(purpose) if purpose == 'account' else Selection('memory', 'v4-item-1', 1, 1)
        hook_req = hooks_v1_1.make_request(
            operation_id=operation_id,
            invocation_id=invocation_id,
            target='business/trip-authoritative',
            subject_digest=subject_digest,
            registry_digest=manifest.digest,
            entry_digest=manifest.entries[0].version,
            domain_scope=domain_scope,
            selection=sel,
        )
        req_bytes = hook_req.original_utf8
        req_digest = ('0' * 64) if corrupt_step_digest else hook_req.digest
        owner_conn.execute(
            'INSERT INTO public.cj_cleanup_step('
            'subject_digest, operation_id, target, invocation_id, request_digest, request_bytes, state'
            ') VALUES (%s, %s, %s, %s, %s, %s, %s)',
            (
                subject_digest,
                operation_id,
                'business/trip-authoritative',
                invocation_id,
                req_digest,
                req_bytes,
                step_state,
            ),
        )
    if install_fence:
        assert owner_scope is not None and namespaces is not None
        owner_conn.execute(
            'INSERT INTO public.cj_cleanup_request('
            'subject_digest, operation_id, action_id, input_digest, registry_bytes, inventory,'
            'plan_bytes, plan_digest, binding_id, phase'
            ') VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)',
            (
                subject_digest,
                operation_id,
                'act-' + operation_id,
                _h('in-' + operation_id),
                mini_reg,
                '["business/trip-authoritative"]',
                plan,
                sha256(plan).hexdigest(),
                'bind-' + operation_id,
                'confirmed',
            ),
        )
        owner_conn.execute(
            'INSERT INTO public.cj_account_fence('
            'subject_digest, owner_digest, operation_id, namespace_digests'
            ') VALUES (%s, %s, %s, %s::jsonb)',
            (
                subject_digest,
                _h(owner_scope),
                operation_id,
                json.dumps(sorted({_h(ns) for ns in namespaces})),
            ),
        )
    return hook_req


def _register_payload(conn, scope: str, payload_ref: uuid.UUID, kind: str,
                      item_roots: list[uuid.UUID], rank_roots: list[uuid.UUID],
                      complete: bool, body: bytes, expires_at: datetime | None = None):
    exp = expires_at if expires_at is not None else datetime.now(timezone.utc) + timedelta(hours=2)
    conn.execute(
        "INSERT INTO public.cj_v4_payload_registry("
        "scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, provenance_complete,"
        "payload_bytes, payload_sha256, expires_at"
        ") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (scope, payload_ref, kind, item_roots, rank_roots, complete, body, sha256(body).hexdigest(), exp),
    )


def _pg_bin() -> Path:
    explicit = os.environ.get('CJ_PG17_BINDIR') or os.environ.get('CJ_PG_BINDIR')
    if explicit:
        return Path(explicit)
    brew17 = Path('/opt/homebrew/opt/postgresql@17/bin')
    if (brew17 / 'initdb').is_file():
        return brew17
    return pg_suites.bindir()


def _main():
    pg_bin = _pg_bin()
    migrations = migrate.load()
    v4_versions = [m['version'] for m in migrations if m['version'] in (82, 83, 84)]
    assert v4_versions == [82, 83, 84], v4_versions

    # Verify demo_schema.rollback_tables recognises all three down scripts cleanly.
    assert demo_schema.rollback_tables(82) == (
        'cj_turn_event', 'cj_turn_binding', 'cj_decision_slot', 'cj_focus_frame', 'cj_dialogue_episode'
    )
    assert demo_schema.rollback_tables(83) == ('cj_v4_payload_registry', 'cj_v4_revoked_root')
    assert demo_schema.rollback_tables(84) == ('cj_v4_restore_fence_pin',)

    registry_bytes = (ROOT / 'backend/storage-registry.json').read_bytes()
    registry_sha = sha256(registry_bytes).hexdigest()
    assert registry_sha == recover_tool.S27_15_REGISTRY_SHA256

    with pg_suites.cluster('v4_focus_p1a', port=55940, role='cj3653_owner',
                           socket=f'/tmp/cj3653-p1a-{os.getpid()}', pg=pg_bin) as config:
        owner = lambda: psycopg.connect(**config)
        runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
        cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))

        # Verify PG 17 engine.
        with owner() as conn:
            ver = conn.execute('SHOW server_version_num').fetchone()[0]
            assert ver.startswith('17'), f'expected PG17, got {ver}'

        # ------------------------------------------------------------------ 1. Staged 3-batch up/down/up
        with owner() as conn:
            conn.autocommit = True
            migrate.up(conn, migrations, 81)
            for tbl in V4_ALL_TABLES:
                assert conn.execute("SELECT to_regclass(%s)", (f'public.{tbl}',)).fetchone()[0] is None

            # Batch 1 alone (0082)
            migrate.up(conn, migrations, 82)
            for tbl in V4_ALL_TABLES[:5]:
                assert conn.execute("SELECT to_regclass(%s)", (f'public.{tbl}',)).fetchone()[0] == tbl
            assert conn.execute("SELECT to_regclass('public.cj_v4_revoked_root')").fetchone()[0] is None

            # Batch 2 (0083)
            migrate.up(conn, migrations, 83)
            assert conn.execute("SELECT to_regclass('public.cj_v4_revoked_root')").fetchone()[0] == 'cj_v4_revoked_root'
            assert conn.execute("SELECT to_regclass('public.cj_v4_payload_registry')").fetchone()[0] == 'cj_v4_payload_registry'

            # Batch 3 (0084)
            migrate.up(conn, migrations, 84)
            assert conn.execute("SELECT to_regclass('public.cj_v4_restore_fence_pin')").fetchone()[0] == 'cj_v4_restore_fence_pin'

            # Full down 84 -> 83 -> 82 -> 81 when empty, then up 82 -> 83 -> 84.
            migrate.down(conn, migrations, 81)
            for tbl in V4_ALL_TABLES:
                assert conn.execute("SELECT to_regclass(%s)", (f'public.{tbl}',)).fetchone()[0] is None
            assert conn.execute(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "WHERE n.nspname='public' AND p.proname LIKE 'cj_v4_%'"
            ).fetchone() == (0,)

            migrate.up(conn, migrations, 84)
        print('PASS 1: 3-batch staged up (81->82->83->84) -> down (84->81) -> up (81->84) idempotent on PG17')

        # ------------------------------------------------------------------ 2. Function & RLS/Grant Security Audit
        with owner() as conn:
            # Zero new SECURITY DEFINER functions in public.
            definer_fns = [
                r[0] for r in conn.execute(
                    "SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                    "WHERE n.nspname='public' AND p.prosecdef ORDER BY 1"
                ).fetchall()
            ]
            assert definer_fns == [
                'cj_account_provision_dynamic(text,timestamp with time zone)',
                'cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean)',
                'cj_signin_admin_find_email(text)',
            ], definer_fns

            # Every cj_v4_* function is SECURITY INVOKER with strict SET search_path = '' and zero PUBLIC execute.
            v4_procs = conn.execute(
                "SELECT p.oid::regprocedure::text, p.prosecdef, p.proconfig, "
                "has_function_privilege('public', p.oid, 'EXECUTE') "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "WHERE n.nspname='public' AND p.proname LIKE 'cj_v4_%' ORDER BY 1"
            ).fetchall()
            assert len(v4_procs) >= 21, len(v4_procs)
            for sig, secdef, cfg, pub_exec in v4_procs:
                assert secdef is False, (sig, secdef)
                assert cfg == ['search_path=""'], (sig, cfg)
                assert pub_exec is False, (sig, pub_exec)

            # P0-2: cj_local_cleanup MUST NOT hold EXECUTE on cj_v4_slot_visible / cj_v4_payload_visible!
            assert conn.execute(
                "SELECT has_function_privilege('cj_local_cleanup', 'public.cj_v4_slot_visible(text, uuid[], uuid[], boolean)', 'EXECUTE')"
            ).fetchone() == (False,)
            assert conn.execute(
                "SELECT has_function_privilege('cj_local_cleanup', 'public.cj_v4_payload_visible(text, uuid)', 'EXECUTE')"
            ).fetchone() == (False,)

            # All 8 tables have ENABLE + FORCE RLS and satisfy cj_v4_schema_contract_check().
            assert conn.execute('SELECT public.cj_v4_schema_contract_check()').fetchone() == (True,)
            # Empty restore_fence_pin -> fail-closed FALSE before reconciliation!
            assert conn.execute(
                'SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)
            ).fetchone() == (False,)

            # Zero access for all unrelated roles and PUBLIC (column + table).
            for tbl in V4_ALL_TABLES:
                for role in (*ZERO_ACCESS_ROLES, 'public'):
                    for priv in ('SELECT', 'INSERT', 'UPDATE'):
                        assert conn.execute(
                            'SELECT has_any_column_privilege(%s, %s, %s)', (role, f'public.{tbl}', priv)
                        ).fetchone() == (False,), (role, tbl, priv)
                    for priv in ('DELETE', 'TRUNCATE'):
                        assert conn.execute(
                            'SELECT has_table_privilege(%s, %s, %s)', (role, f'public.{tbl}', priv)
                        ).fetchone() == (False,), (role, tbl, priv)
                assert conn.execute(
                    'SELECT has_any_column_privilege(%s, %s, %s)', ('cj_m1_runtime', f'public.{tbl}', 'UPDATE')
                ).fetchone() == (False,), tbl
                for priv in ('DELETE', 'TRUNCATE'):
                    assert conn.execute(
                        'SELECT has_table_privilege(%s, %s, %s)', ('cj_m1_runtime', f'public.{tbl}', priv)
                    ).fetchone() == (False,), (tbl, priv)

        # Verify both runtime & cleanup can execute cj_v4_schema_contract_check / cj_v4_restore_fence_ready.
        with runtime() as conn:
            assert conn.execute('SELECT public.cj_v4_schema_contract_check()').fetchone() == (True,)
            assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
        with cleanup() as conn:
            assert conn.execute('SELECT public.cj_v4_schema_contract_check()').fetchone() == (True,)
            assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)

        # Active connection proof as read-only workbench & ops roles (zero privilege escalation).
        for role in ('cj_ops_metrics_ro', 'cj_ops_feedback_ro', 'cj_ops_console', 'cj_signin_worker', 'cj_signin_admin'):
            with psycopg.connect(**dict(config, user=role)) as conn:
                for tbl in V4_ALL_TABLES:
                    _expect_pg_error(lambda t=tbl: conn.execute(f'SELECT 1 FROM public.{t}'), '42501')
                    conn.rollback()
        print('PASS 2: zero new SECURITY DEFINER, SET search_path="", FORCE RLS, zero ops/signin/PUBLIC access')

        # Seed journeys for U, V, RACE, HOOK.
        j_u = 'j-' + '1' * 32
        j_v = 'j-' + '2' * 32
        j_hook = 'j-' + '3' * 32
        with owner() as conn:
            for msg_sc, trip_sc, jid in (
                (USER_U, TRIP_U, j_u),
                (USER_V, TRIP_V, j_v),
                (USER_W, TRIP_W, None),
                (USER_RACE, TRIP_RACE, None),
                (USER_HOOK, TRIP_HOOK, j_hook),
            ):
                conn.execute('INSERT INTO public.cj_message_scope(scope) VALUES (%s)', (msg_sc,))
                conn.execute('INSERT INTO public.cj_trip_scope(scope) VALUES (%s)', (trip_sc,))
                if jid is not None:
                    conn.execute(
                        "INSERT INTO public.cj_journey(scope, journey_id, state, origin) VALUES (%s, %s, 'active', 'user')",
                        (trip_sc, jid),
                    )
            conn.commit()

        # ------------------------------------------------------------------ 3. Schema constraints, P1-2, P2-1, P2-2
        eid_explore_u = uuid.uuid4()
        eid_plan_u = uuid.uuid4()
        fid_u1 = uuid.uuid4()
        fid_u2 = uuid.uuid4()
        list_l7 = uuid.uuid4()
        item_a_ref = uuid.uuid4()
        item_b_ref = uuid.uuid4()
        item_b_ranked_ref = uuid.uuid4()
        item_incomplete_ref = uuid.uuid4()
        root_a = uuid.uuid4()
        root_b = uuid.uuid4()
        root_divorce = uuid.uuid4()
        root_hotel = uuid.uuid4()
        root_quiet = uuid.uuid4()
        turn_u1 = uuid.uuid4()
        turn_u2 = uuid.uuid4()
        ev_payload_ref = uuid.uuid4()

        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)

            # 3a. cj_dialogue_episode constraints + P2-1 DB clock stamping
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                    "VALUES (%s, %s, NULL, 'plan', %s, %s)",
                    (TRIP_U, uuid.uuid4(), NOW, LATER),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                    "VALUES (%s, %s, %s, 'plan', %s, %s)",
                    (TRIP_U, uuid.uuid4(), j_v, NOW, LATER),
                ),
                '23503',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            # P2-1: even with backdated opened_at, past expires_at is rejected (23514) because DB clock overrides opened_at!
            forged_past = datetime(2020, 1, 1, tzinfo=timezone.utc)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s, %s)",
                    (TRIP_U, uuid.uuid4(), forged_past, forged_past + timedelta(hours=1)),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            # P2-1: valid insert with forged opened_at gets overwritten to live DB clock_timestamp()!
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                "VALUES (%s, %s, NULL, 'explore', %s, %s), (%s, %s, %s, 'plan', %s, %s)",
                (TRIP_U, eid_explore_u, forged_past, LATER, TRIP_U, eid_plan_u, j_u, forged_past, LATER),
            )
            db_now, actual_opened = conn.execute(
                'SELECT clock_timestamp(), opened_at FROM public.cj_dialogue_episode WHERE scope=%s AND eid=%s',
                (TRIP_U, eid_explore_u),
            ).fetchone()
            assert abs((db_now - actual_opened).total_seconds()) < 10, (db_now, actual_opened)

            # 3b. cj_focus_frame constraints & Case #12 (nullable memory_epoch != 0)
            forged_future = datetime(2099, 1, 1, tzinfo=timezone.utc)
            conn.execute(
                "INSERT INTO public.cj_focus_frame("
                "scope, fid, eid, device_alias, view_id, revision, mode, legs_json, focus_refs_json, created_at, expires_at"
                ") VALUES (%s, %s, %s, 'ios-dev-1', 'lio-main', 1, 'preview', %s::jsonb, %s::jsonb, %s, %s)",
                (
                    TRIP_U, fid_u1, eid_explore_u,
                    json.dumps([
                        {'leg_no': 1, 'city_key': 'CN_110000'},
                        {'leg_no': 2, 'city_key': 'CN_440100'},
                        {'leg_no': 3, 'city_key': 'CN_110000'},
                    ]),
                    json.dumps({
                        'subject': {'venue_ref': str(item_a_ref), 'menu_version': 'M3', 'dish_refs': ['dish-1', 'dish-2']},
                        'list': str(list_l7),
                        'pace': 'relaxed',
                    }),
                    forged_future, LATER,
                ),
            )
            stored_epoch, frame_created = conn.execute(
                'SELECT memory_epoch, created_at FROM public.cj_focus_frame WHERE scope=%s AND fid=%s',
                (TRIP_U, fid_u1),
            ).fetchone()
            assert stored_epoch is None, f'Case #12 violated: expected NULL memory_epoch, got {stored_epoch!r}'
            assert abs((db_now - frame_created).total_seconds()) < 10, (db_now, frame_created)

            conn.execute(
                "INSERT INTO public.cj_focus_frame("
                "scope, fid, eid, device_alias, view_id, revision, mode, memory_epoch, legs_json, focus_refs_json, expires_at"
                ") VALUES (%s, %s, %s, 'ios-dev-1', 'lio-main', 2, 'edit', 0, '[]'::jsonb, '{}'::jsonb, %s)",
                (TRIP_U, fid_u2, eid_plan_u, LATER),
            )
            assert conn.execute(
                'SELECT (SELECT memory_epoch FROM public.cj_focus_frame WHERE fid=%s) '
                'IS DISTINCT FROM (SELECT memory_epoch FROM public.cj_focus_frame WHERE fid=%s)',
                (fid_u1, fid_u2),
            ).fetchone() == (True,)
            conn.commit()

        # Negative cj_focus_frame CHECK & UNIQUE tests
        bad_frames = [
            ('23505', 'ios-dev-1', 'lio-main', 1, 'preview', None, '[]', '{}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', -1, '[]', '{}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'invalid_mode', None, '[]', '{}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[{"leg_no":2,"city_key":"CN_440100"},{"leg_no":1,"city_key":"CN_110000"}]', '{}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[{"leg_no":1,"city_key":"guangzhou"}]', '{}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[{"leg_no":1,"city_key":"CN_440100","chat":"raw"}]', '{}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[]', '{"ocr_text":"raw menu text"}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[]', '{"subject":"I am allergic to peanuts"}'),
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[]', json.dumps({'selection': ['a' * 120 for _ in range(18)]})),
        ]
        for expected_state, dev, vid, rev, mode, ep, legs, refs in bad_frames:
            with runtime() as conn:
                _bind_runtime(conn, USER_U, TRIP_U)
                _expect_pg_error(
                    lambda: conn.execute(
                        "INSERT INTO public.cj_focus_frame("
                        "scope, fid, eid, device_alias, view_id, revision, mode, memory_epoch, legs_json, focus_refs_json, expires_at"
                        ") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)",
                        (TRIP_U, uuid.uuid4(), eid_explore_u, dev, vid, rev, mode, ep, legs, refs, LATER),
                    ),
                    expected_state,
                )
                conn.rollback()

        # 3c. P1-2 multi-dimensional uuid[] safety + P2-2 FK checks + Case #07 decision slots
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)

            # P1-2: 2-D uuid[] MUST raise 23514 (CheckViolation), NEVER 0A000 (FeatureNotSupported)!
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_v4_payload_registry("
                    "scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, provenance_complete,"
                    "payload_bytes, payload_sha256, expires_at"
                    ") VALUES (%s, %s, 'slot_item', ARRAY[ARRAY[%s::uuid], ARRAY[%s::uuid]], '{}', true, %s, %s, %s)",
                    (TRIP_U, uuid.uuid4(), root_a, root_b, b'{"x":1}', sha256(b'{"x":1}').hexdigest(), LATER),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            # P1-2: 2-D uuid[] in visibility helpers returns FALSE, NEVER 0A000!
            assert conn.execute(
                "SELECT public.cj_v4_slot_visible_against(ARRAY[ARRAY[%s::uuid], ARRAY[%s::uuid]], '{}', true, '{}')",
                (root_a, root_b),
            ).fetchone() == (False,)
            assert conn.execute(
                "SELECT public.cj_v4_slot_visible(%s, ARRAY[ARRAY[%s::uuid], ARRAY[%s::uuid]], '{}', true)",
                (TRIP_U, root_a, root_b),
            ).fetchone() == (False,)

            # Register authoritative payloads first (P2-2).
            for pref, kind, roots_i, roots_r, complete, body in (
                (item_a_ref, 'slot_item', [root_a, root_divorce], [], True, b'{"venue":"A"}'),
                (item_b_ref, 'slot_item', [root_b], [root_quiet], True, b'{"venue":"B"}'),
                (item_b_ranked_ref, 'slot_item', [root_b], [root_hotel], True, b'{"venue":"B-near-hotel"}'),
                (item_incomplete_ref, 'slot_item', [root_b], [], False, b'{"venue":"overflow-1001"}'),
                (ev_payload_ref, 'turn_event', [root_b], [], True, b'{"block":"verified"}'),
            ):
                _register_payload(conn, TRIP_U, pref, kind, roots_i, roots_r, complete, body, LATER)
            conn.commit()

        # P2-2: unregistered item_ref in cj_decision_slot -> 23503 ForeignKeyViolation!
        # P1-2: 2-D uuid[] in cj_decision_slot -> 23514 CheckViolation (never 0A000)!
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_decision_slot("
                    "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                    ") VALUES (%s, %s, 99, %s, %s, %s, true, %s)",
                    (TRIP_U, list_l7, uuid.uuid4(), [root_b], [], LATER),
                ),
                '23503',
                constraint_name='cj_decision_slot_item_ref_fkey',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_decision_slot("
                    "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                    ") VALUES (%s, %s, 99, %s, ARRAY[ARRAY[%s::uuid], ARRAY[%s::uuid]], '{}', true, %s)",
                    (TRIP_U, list_l7, item_b_ref, root_a, root_b, LATER),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            conn.execute(
                "INSERT INTO public.cj_decision_slot("
                "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                ") VALUES "
                "(%s, %s, 1, %s, %s, %s, true, %s),"
                "(%s, %s, 2, %s, %s, %s, true, %s),"
                "(%s, %s, 3, %s, %s, %s, true, %s),"
                "(%s, %s, 4, %s, %s, %s, false, %s)",
                (
                    TRIP_U, list_l7, item_a_ref, [root_a, root_divorce], [], LATER,
                    TRIP_U, list_l7, item_b_ref, [root_b], [root_quiet], LATER,
                    TRIP_U, list_l7, item_b_ranked_ref, [root_b], [root_hotel], LATER,
                    TRIP_U, list_l7, item_incomplete_ref, [root_b], [], LATER,
                ),
            )
            conn.commit()

        # Verify GIN index plan on item_root_ids and rank_root_ids.
        with owner() as conn:
            conn.execute('SET LOCAL enable_seqscan = off')
            plan_item = '\n'.join(
                r[0] for r in conn.execute(
                    'EXPLAIN SELECT ordinal FROM public.cj_decision_slot WHERE item_root_ids && %s',
                    ([root_a],),
                ).fetchall()
            )
            plan_rank = '\n'.join(
                r[0] for r in conn.execute(
                    'EXPLAIN SELECT ordinal FROM public.cj_decision_slot WHERE rank_root_ids && %s',
                    ([root_hotel],),
                ).fetchall()
            )
            assert 'cj_decision_slot_item_roots_gin' in plan_item, plan_item
            assert 'cj_decision_slot_rank_roots_gin' in plan_rank, plan_rank

        # Case #07: runtime UPDATE & DELETE on cj_decision_slot MUST be refused!
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'UPDATE public.cj_decision_slot SET ordinal = 1 WHERE scope=%s AND list_id=%s AND ordinal=2',
                    (TRIP_U, list_l7),
                ),
                '42501',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'DELETE FROM public.cj_decision_slot WHERE scope=%s AND list_id=%s AND ordinal=1',
                    (TRIP_U, list_l7),
                ),
                '42501',
            )
            conn.rollback()
        with owner() as conn:
            _expect_pg_error(
                lambda: conn.execute('UPDATE public.cj_decision_slot SET ordinal = 99 WHERE ordinal = 1'),
                '42501',
            )
            conn.rollback()
            _expect_pg_error(lambda: conn.execute('TRUNCATE public.cj_decision_slot'), '42501')
            conn.rollback()

        # 3d. cj_turn_binding (Case #14) & cj_turn_event (Case #16, P1-1, P2-2)
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                    (TRIP_U, uuid.uuid4(), fid_u1, 'req-bad-mac', b'x' * 31, 'run-bad-mac', LATER),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            conn.execute(
                'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                (TRIP_U, turn_u1, fid_u1, 'req-u-1', _mac('req-u-1-input-a'), 'run-u-1', LATER),
            )
            conn.commit()

        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                    (TRIP_U, uuid.uuid4(), fid_u1, 'req-u-1', _mac('req-u-1-input-b'), 'run-u-dup-req', LATER),
                ),
                '23505',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                    (TRIP_U, uuid.uuid4(), fid_u1, 'req-u-other', _mac('req-u-other'), 'run-u-1', LATER),
                ),
                '23505',
            )
            conn.rollback()

            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                (TRIP_U, turn_u2, fid_u2, 'req-u-2', _mac('req-u-2'), 'run-u-2', LATER),
            )
            # P2-2: unregistered non-NULL payload_ref in cj_turn_event -> 23503!
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                    "VALUES (%s, %s, 1, 'verified_block', %s)",
                    (TRIP_U, turn_u2, uuid.uuid4()),
                ),
                '23503',
                constraint_name='cj_turn_event_payload_ref_fkey',
            )
            conn.rollback()

            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                (TRIP_U, turn_u2, fid_u2, 'req-u-2', _mac('req-u-2'), 'run-u-2', LATER),
            )
            # Case #16: contiguous events 1..4 (NULL & registered payload_ref) then 'end' at 5
            conn.execute(
                "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) VALUES "
                "(%s, %s, 1, 'status', NULL, %s),"
                "(%s, %s, 2, 'verified_block', %s, %s),"
                "(%s, %s, 3, 'proposal', %s, %s),"
                "(%s, %s, 4, 'receipt', %s, %s),"
                "(%s, %s, 5, 'end', NULL, %s)",
                (
                    TRIP_U, turn_u1, forged_past,
                    TRIP_U, turn_u1, ev_payload_ref, forged_past,
                    TRIP_U, turn_u1, ev_payload_ref, forged_past,
                    TRIP_U, turn_u1, ev_payload_ref, forged_past,
                    TRIP_U, turn_u1, forged_past,
                ),
            )
            ev_now, ev_created = conn.execute(
                'SELECT clock_timestamp(), created_at FROM public.cj_turn_event WHERE scope=%s AND turn_id=%s AND seq=1',
                (TRIP_U, turn_u1),
            ).fetchone()
            assert abs((ev_now - ev_created).total_seconds()) < 10, (ev_now, ev_created)
            conn.commit()

        # P1-1: cross-tenant cj_turn_event INSERT MUST fail immediately with 42501 without waiting on U's lock!
        with owner() as lock_holder:
            lock_holder.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('cj-v4-turn-event:' || %s || ':' || %s, 0))",
                (TRIP_U, str(turn_u1)),
            )
            with runtime() as attacker:
                _bind_runtime(attacker, USER_V, TRIP_V)
                attacker.execute("SET LOCAL lock_timeout = '300ms'")
                t0 = time.monotonic()
                _expect_pg_error(
                    lambda: attacker.execute(
                        "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                        "VALUES (%s, %s, 6, 'status', NULL)",
                        (TRIP_U, turn_u1),
                    ),
                    '42501',
                )
                elapsed = time.monotonic() - t0
                assert elapsed < 0.25, f'P1-1 cross-tenant lock wait side-channel detected: {elapsed:.3f}s'
                attacker.rollback()
            lock_holder.rollback()

        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                    "VALUES (%s, %s, 6, 'stop', NULL)",
                    (TRIP_U, turn_u1),
                ),
                '23505',
                constraint_name='cj_turn_event_one_terminal',
            )
            conn.rollback()

            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                    "VALUES (%s, %s, 6, 'end', NULL)",
                    (TRIP_U, turn_u1),
                ),
                '23505',
                constraint_name='cj_turn_event_one_terminal',
            )
            conn.rollback()

            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                    "VALUES (%s, %s, 6, 'status', NULL)",
                    (TRIP_U, turn_u1),
                ),
                '42501',
            )
            conn.rollback()

            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                    "VALUES (%s, %s, 2, 'status', NULL)",
                    (TRIP_U, turn_u2),
                ),
                '23514',
            )
            conn.rollback()

            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                "VALUES (%s, %s, 1, 'stop', NULL)",
                (TRIP_U, turn_u2),
            )
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                    "VALUES (%s, %s, 2, 'end', NULL)",
                    (TRIP_U, turn_u2),
                ),
                '23505',
                constraint_name='cj_turn_event_one_terminal',
            )
            conn.rollback()
        print('PASS 3: constraints across all 5 core tables (Cases #07, #12, #14, #16, P1-1, P1-2, P2-1, P2-2) + GIN verified')

        # ------------------------------------------------------------------ 4. Cases #07/#08/#09/#10/#19 & P0-2
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            rows = conn.execute(
                'SELECT ordinal, public.cj_v4_slot_visible(scope, item_root_ids, rank_root_ids, provenance_complete), '
                'public.cj_v4_payload_visible(scope, item_ref) '
                'FROM public.cj_decision_slot WHERE scope=%s AND list_id=%s ORDER BY ordinal',
                (TRIP_U, list_l7),
            ).fetchall()
            assert rows == [
                (1, True, True),
                (2, True, True),
                (3, True, True),
                (4, False, False),
            ], rows
            for chain_size, complete, expected in (
                (999, True, True),
                (1000, True, True),
                (1001, False, False),
                (10000, False, False),
            ):
                assert conn.execute(
                    'SELECT public.cj_v4_slot_visible_against(%s, %s, %s, %s)',
                    ([root_b], [], complete, []),
                ).fetchone() == (expected,), chain_size

            # Expired payload flips to fail-closed FALSE once DB clock passes expires_at!
            exp_ref = uuid.uuid4()
            _register_payload(
                conn, TRIP_U, exp_ref, 'menu_ref', [root_b], [], True, b'{"menu":"ephemeral"}',
                datetime.now(timezone.utc) + timedelta(milliseconds=60),
            )
            time.sleep(0.1)
            assert conn.execute(
                'SELECT public.cj_v4_payload_visible(%s, %s)', (TRIP_U, exp_ref)
            ).fetchone() == (False,)
            conn.rollback()

            # Cases #07, #08, #09 + P2-1: forged revoked_at overwritten to DB clock_timestamp().
            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                "INSERT INTO public.cj_v4_revoked_root(scope, root_id, reason, revoked_epoch, revoked_at) VALUES "
                "(%s, %s, 'memory_erasure', 1, %s), (%s, %s, 'stop_source', 1, %s), (%s, %s, 'memory_erasure', 1, %s)",
                (TRIP_U, root_a, forged_past, TRIP_U, root_divorce, forged_past, TRIP_U, root_hotel, forged_past),
            )
            r_now, r_ts = conn.execute(
                'SELECT clock_timestamp(), revoked_at FROM public.cj_v4_revoked_root WHERE scope=%s AND root_id=%s',
                (TRIP_U, root_a),
            ).fetchone()
            assert abs((r_now - r_ts).total_seconds()) < 10, (r_now, r_ts)

            rows_after = conn.execute(
                'SELECT ordinal, public.cj_v4_slot_visible(scope, item_root_ids, rank_root_ids, provenance_complete), '
                'public.cj_v4_payload_visible(scope, item_ref) '
                'FROM public.cj_decision_slot WHERE scope=%s AND list_id=%s ORDER BY ordinal',
                (TRIP_U, list_l7),
            ).fetchall()
            assert rows_after == [
                (1, False, False),
                (2, True, True),
                (3, False, False),
                (4, False, False),
            ], rows_after
            conn.commit()

        # P0-2: cj_local_cleanup calling cj_v4_slot_visible/cj_v4_payload_visible is refused (42501);
        # even if EXECUTE were granted inside a savepoint, row_security_active(...) forces fail-closed FALSE!
        with cleanup() as conn:
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_slot_visible(%s, %s, %s, true)', (TRIP_U, [root_a], [])),
                '42501',
            )
            conn.rollback()
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_payload_visible(%s, %s)', (TRIP_U, item_a_ref)),
                '42501',
            )
            conn.rollback()
        with owner() as conn:
            conn.execute('GRANT EXECUTE ON FUNCTION public.cj_v4_slot_visible(text, uuid[], uuid[], boolean) TO cj_local_cleanup')
            conn.execute('SET LOCAL ROLE cj_local_cleanup')
            assert conn.execute(
                'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)', (TRIP_U, [root_a], [])
            ).fetchone() == (False,)
            conn.rollback()
            # Even superuser without bound matching cj.message_scope fails closed FALSE!
            assert conn.execute(
                'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)', (TRIP_U, [root_b], [])
            ).fetchone() == (False,)
            conn.rollback()

        # Case #19 + P0-2: late stale writer referencing revoked root (in cj_v4_revoked_root OR 0044 cj_memory_erasure_fence) -> REFUSED!
        root_diet_old = uuid.uuid4()
        root_diet_new = uuid.uuid4()
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_decision_slot("
                    "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                    ") VALUES (%s, %s, 5, %s, %s, %s, true, %s)",
                    (TRIP_U, list_l7, item_b_ref, [root_hotel], [], LATER),
                ),
                '42501',
                message_substr='revoked root',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: _register_payload(
                    conn, TRIP_U, uuid.uuid4(), 'slot_item', [root_divorce], [], True, b'{"late":1}', LATER
                ),
                '42501',
                message_substr='revoked root',
            )
            conn.rollback()

            # Insert root_diet_old into 0044 cj_memory_erasure_fence ONLY (not in cj_v4_revoked_root).
            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                "INSERT INTO public.cj_memory_erasure_fence(scope_digest, kind, reference_sha256) "
                "VALUES (%s, 'item', %s)",
                (_h(USER_U), _h(str(root_diet_old))),
            )
            assert conn.execute(
                'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)',
                (TRIP_U, [root_diet_old], []),
            ).fetchone() == (False,)
            assert conn.execute(
                'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)',
                (TRIP_U, [root_diet_new], []),
            ).fetchone() == (True,)
            conn.commit()

            # P0-2 write-time check: late INSERT referencing 0044-fenced root MUST be refused on BOTH tables!
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: _register_payload(
                    conn, TRIP_U, uuid.uuid4(), 'slot_item', [root_diet_old], [], True, b'{"late0044":1}', LATER
                ),
                '42501',
                message_substr='0044 erased root',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_decision_slot("
                    "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                    ") VALUES (%s, %s, 6, %s, %s, %s, true, %s)",
                    (TRIP_U, list_l7, item_b_ref, [], [root_diet_old], LATER),
                ),
                '42501',
                message_substr='0044 erased root',
            )
            conn.rollback()
        print('PASS 4: provenance closure, P0-2 fail-closed visibility & 0044 write-time guard (#07-#10, #19) verified')

        # ------------------------------------------------------------------ 5. Case #22 Cross-account & pool-leak RLS
        eid_v = uuid.uuid4()
        with runtime() as conn:
            _bind_runtime(conn, USER_V, TRIP_V)
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                "VALUES (%s, %s, %s, 'plan', %s)",
                (TRIP_V, eid_v, j_v, LATER),
            )
            conn.commit()

        with runtime() as conn:
            _bind_runtime(conn, USER_V, TRIP_V)
            for tbl in V4_ACCOUNT_TABLES:
                assert conn.execute(
                    f'SELECT count(*) FROM public.{tbl} WHERE scope = %s', (TRIP_U,)
                ).fetchone() == (0,), tbl
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s)",
                    (TRIP_U, uuid.uuid4(), LATER),
                ),
                '42501',
            )
            conn.rollback()
            _bind_runtime(conn, USER_V, TRIP_V)
            assert conn.execute(
                'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)',
                (TRIP_U, [root_b], []),
            ).fetchone() == (False,)
            assert conn.execute(
                'SELECT public.cj_v4_payload_visible(%s, %s)',
                (TRIP_U, item_b_ref),
            ).fetchone() == (False,)

        for label_guc, msg_sc, trip_sc in (
            ('unbound (both NULL)', None, None),
            ('only trip_scope bound', None, TRIP_U),
            ('only message_scope bound', USER_U, None),
            ('mismatched V message_scope + U trip_scope', USER_V, TRIP_U),
        ):
            with runtime() as conn:
                _bind_runtime(conn, msg_sc, trip_sc)
                for tbl in V4_ACCOUNT_TABLES:
                    assert conn.execute(f'SELECT count(*) FROM public.{tbl}').fetchone() == (0,), (label_guc, tbl)
                assert conn.execute(
                    'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)',
                    (TRIP_U, [root_b], []),
                ).fetchone() == (False,), label_guc
                _expect_pg_error(
                    lambda: conn.execute(
                        "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                        "VALUES (%s, %s, NULL, 'explore', %s)",
                        (TRIP_U, uuid.uuid4(), LATER),
                    ),
                    '42501',
                )
                conn.rollback()

        # Retired user W blocked by RESTRICTIVE account_retired policy.
        with runtime() as conn:
            _bind_runtime(conn, USER_W, TRIP_W)
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                "VALUES (%s, %s, NULL, 'explore', %s)",
                (TRIP_W, uuid.uuid4(), LATER),
            )
            conn.commit()
        sub_w = _h('subject-w')
        op_w = 'op-retire-w'
        with owner() as conn:
            _seed_cleanup_op(
                conn, subject_digest=sub_w, operation_id=op_w, purpose='account',
                domain_scope=TRIP_W, install_fence=True, owner_scope=USER_W, namespaces=[USER_W, TRIP_W],
            )
            conn.commit()
        with runtime() as conn:
            _bind_runtime(conn, USER_W, TRIP_W)
            assert conn.execute('SELECT count(*) FROM public.cj_dialogue_episode').fetchone() == (0,)
            assert conn.execute('SELECT public.cj_v4_slot_visible(%s, %s, %s, true)', (TRIP_W, [], [])).fetchone() == (False,)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s)",
                    (TRIP_W, uuid.uuid4(), LATER),
                ),
                '42501',
            )
            conn.rollback()
        print('PASS 5: Case #22 cross-account RLS, double-GUC pool-leak denial, and account_retired verified')

        # ------------------------------------------------------------------ 6. P0-1 Cleanup cross-account & step guards
        sub_u = _h('subject-u')
        sub_v_atk = _h('subject-v-attack')
        op_mem_u = 'op-mem-u-1'
        op_blk_u = 'op-blk-u-1'
        op_nostep_u = 'op-nostep-u-1'
        op_baddigest_u = 'op-baddigest-u-1'
        op_acc_u = 'op-acc-u-1'
        op_mem_v = 'op-mem-v-atk'
        op_acc_v = 'op-acc-v-atk'
        with owner() as conn:
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_mem_u, purpose='memory', domain_scope=TRIP_U)
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_blk_u, purpose='memory', domain_scope=TRIP_U, blocked=True)
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_nostep_u, purpose='memory', domain_scope=TRIP_U, with_step=False)
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_baddigest_u, purpose='memory', domain_scope=TRIP_U, corrupt_step_digest=True)
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_acc_u, purpose='account', domain_scope=TRIP_U)
            # Attacker ATK has valid memory AND account operations (with an installed fence for ATK), tries to target U!
            _seed_cleanup_op(conn, subject_digest=sub_v_atk, operation_id=op_mem_v, purpose='memory', domain_scope=TRIP_ATK)
            _seed_cleanup_op(
                conn, subject_digest=sub_v_atk, operation_id=op_acc_v, purpose='account', domain_scope=TRIP_ATK,
                install_fence=True, owner_scope=USER_ATK, namespaces=[USER_ATK, TRIP_ATK],
            )
            conn.commit()

        # P0-1: Account V's cleanup operation CANNOT read, revoke, blank, or delete Account U's data!
        with cleanup() as conn:
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_v_atk, operation_id=op_acc_v, purpose='account')
            for tbl in V4_ACCOUNT_TABLES:
                assert conn.execute(f'SELECT count(*) FROM public.{tbl} WHERE scope=%s', (TRIP_U,)).fetchone() == (0,), tbl
                assert conn.execute(f'DELETE FROM public.{tbl} WHERE scope=%s', (TRIP_U,)).rowcount == 0, tbl
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (TRIP_U,)),
                '42501',
            )
            conn.rollback()

            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_v_atk, operation_id=op_mem_v, purpose='memory')
            assert conn.execute(
                'UPDATE public.cj_v4_payload_registry SET payload_bytes=NULL, erased_at=clock_timestamp() WHERE scope=%s',
                (TRIP_U,),
            ).rowcount == 0
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_v4_revoked_root(scope, root_id, reason) VALUES (%s, %s, 'memory_erasure')",
                    (TRIP_U, uuid.uuid4()),
                ),
                '42501',
            )
            conn.rollback()
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_v_atk, operation_id=op_mem_v, purpose='memory')
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_U, [root_b])),
                '42501',
            )
            conn.rollback()

            # P0-1: missing in_progress step or corrupted request_digest -> refused!
            for bad_op in (op_blk_u, op_nostep_u, op_baddigest_u):
                _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=bad_op, purpose='memory')
                _expect_pg_error(
                    lambda: conn.execute('SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_U, [root_a])),
                    '42501',
                )
                conn.rollback()

            # P0-1: direct DELETE under purpose='account' BEFORE cj_account_fence is installed -> 0 rows deleted across all 7 tables!
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_acc_u, purpose='account')
            for tbl in V4_ACCOUNT_TABLES:
                assert conn.execute(f'DELETE FROM public.{tbl} WHERE scope=%s', (TRIP_U,)).rowcount == 0, tbl
            conn.rollback()

            # P1-2: 2-D uuid[] to cj_v4_cleanup_erase_roots raises 22023 (never 0A000)!
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_mem_u, purpose='memory')
            _expect_pg_error(
                lambda: conn.execute(
                    'SELECT public.cj_v4_cleanup_erase_roots(%s, ARRAY[ARRAY[%s::uuid], ARRAY[%s::uuid]])',
                    (TRIP_U, root_a, root_b),
                ),
                '22023',
            )
            conn.rollback()

            # Valid 'memory' cleanup for U: blanks payloads for root_a & root_hotel, preserves tombstones & independent B!
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_mem_u, purpose='memory')
            stats = conn.execute(
                'SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_U, [root_a, root_hotel])
            ).fetchone()[0]
            assert stats == {'roots_revoked': 0, 'payloads_erased': 2, 'slots_invalidated': 2}, stats
            assert conn.execute('DELETE FROM public.cj_decision_slot WHERE scope=%s', (TRIP_U,)).rowcount == 0
            assert conn.execute('DELETE FROM public.cj_v4_revoked_root WHERE scope=%s', (TRIP_U,)).rowcount == 0
            conn.commit()

        with owner() as conn:
            payload_states = {
                r[0]: (r[1], r[2])
                for r in conn.execute(
                    'SELECT payload_ref, payload_bytes IS NULL, erased_at IS NOT NULL '
                    'FROM public.cj_v4_payload_registry WHERE scope=%s',
                    (TRIP_U,),
                ).fetchall()
            }
            assert payload_states[item_a_ref] == (True, True)
            assert payload_states[item_b_ranked_ref] == (True, True)
            assert payload_states[item_b_ref] == (False, False)
        print('PASS 6: P0-1 cross-account cleanup denial, step-digest/account-fence RLS & memory blanking verified')

        # ------------------------------------------------------------------ 7. P0-3 MVCC Write-Skew Probes A & B
        # Probe A1: Runtime inserts payload + slot referencing root_race_a and pauses BEFORE commit;
        # cleanup erase_roots([root_race_a]) blocks until runtime commits, then blanks runtime's new payload!
        root_race_a = uuid.uuid4()
        pref_race_a = uuid.uuid4()
        list_race_a = uuid.uuid4()
        sub_race = _h('subject-race')
        op_mem_race = 'op-mem-race-1'
        op_acc_race = 'op-acc-race-1'
        with owner() as conn:
            _seed_cleanup_op(conn, subject_digest=sub_race, operation_id=op_mem_race, purpose='memory', domain_scope=TRIP_RACE)
            conn.commit()

        # Probe A3: REPEATABLE READ runtime write immediately refused (40001)
        with runtime() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            _bind_runtime(conn, USER_RACE, TRIP_RACE)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s)",
                    (TRIP_RACE, uuid.uuid4(), LATER),
                ),
                '40001',
            )
            conn.rollback()

        cleanup_started = threading.Event()
        cleanup_done = threading.Event()
        cleanup_result = {}

        def _run_erase_race():
            try:
                with cleanup() as c2:
                    _bind_cleanup(c2, scope=TRIP_RACE, subject_digest=sub_race, operation_id=op_mem_race, purpose='memory')
                    cleanup_started.set()
                    cleanup_result['stats'] = c2.execute(
                        'SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_RACE, [root_race_a])
                    ).fetchone()[0]
                    c2.commit()
            except Exception as exc:
                cleanup_result['error'] = exc
            finally:
                cleanup_done.set()

        with runtime() as c1:
            _bind_runtime(c1, USER_RACE, TRIP_RACE)
            _register_payload(c1, TRIP_RACE, pref_race_a, 'slot_item', [root_race_a], [], True, b'{"race":"A1"}', LATER)
            c1.execute(
                "INSERT INTO public.cj_decision_slot("
                "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                ") VALUES (%s, %s, 1, %s, %s, %s, true, %s)",
                (TRIP_RACE, list_race_a, pref_race_a, [root_race_a], [], LATER),
            )
            t = threading.Thread(target=_run_erase_race)
            t.start()
            assert cleanup_started.wait(5)
            # Cleanup MUST be blocked behind c1's shared barrier lock!
            assert not cleanup_done.wait(0.2), 'Probe A1: cleanup did not block behind in-flight runtime writer!'
            c1.commit()
            t.join(10)
            assert cleanup_done.is_set() and 'error' not in cleanup_result, cleanup_result
        assert cleanup_result['stats'] == {'roots_revoked': 1, 'payloads_erased': 1, 'slots_invalidated': 1}, cleanup_result
        with owner() as conn:
            row = conn.execute(
                'SELECT payload_bytes IS NULL, erased_at IS NOT NULL FROM public.cj_v4_payload_registry '
                'WHERE scope=%s AND payload_ref=%s',
                (TRIP_RACE, pref_race_a),
            ).fetchone()
            assert row == (True, True), f'Probe A1 ghost payload survived: {row}'

        # Probe A2: Cleanup holds exclusive barrier -> concurrent runtime INSERT fails immediately with 40001!
        with cleanup() as c2:
            _bind_cleanup(c2, scope=TRIP_RACE, subject_digest=sub_race, operation_id=op_mem_race, purpose='memory')
            c2.execute('SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_RACE, [uuid.uuid4()]))
            with runtime() as c1:
                _bind_runtime(c1, USER_RACE, TRIP_RACE)
                _expect_pg_error(
                    lambda: _register_payload(
                        c1, TRIP_RACE, uuid.uuid4(), 'slot_item', [root_b], [], True, b'{"race":"A2"}', LATER
                    ),
                    '40001',
                )
                c1.rollback()
            c2.rollback()

        # Probe B: Runtime inserts into cj_dialogue_episode and pauses BEFORE commit while account purge runs ->
        # purge drains runtime commit and wipes all 7 tables to 0 rows (zero ghost residue)!
        purge_started = threading.Event()
        purge_done = threading.Event()
        purge_result = {}

        def _run_purge_race():
            try:
                with cleanup() as c2:
                    _bind_cleanup(c2, scope=TRIP_RACE, subject_digest=sub_race, operation_id=op_acc_race, purpose='account')
                    purge_started.set()
                    purge_result['stats'] = c2.execute(
                        'SELECT public.cj_v4_cleanup_purge_account(%s)', (TRIP_RACE,)
                    ).fetchone()[0]
                    c2.commit()
            except Exception as exc:
                purge_result['error'] = exc
            finally:
                purge_done.set()

        with runtime() as c1:
            _bind_runtime(c1, USER_RACE, TRIP_RACE)
            c1.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                "VALUES (%s, %s, NULL, 'explore', %s)",
                (TRIP_RACE, uuid.uuid4(), LATER),
            )
            # Install retirement fence on a separate committed owner connection AFTER c1 already inserted!
            with owner() as oc:
                _seed_cleanup_op(
                    oc, subject_digest=sub_race, operation_id=op_acc_race, purpose='account',
                    domain_scope=TRIP_RACE, install_fence=True, owner_scope=USER_RACE,
                    namespaces=[USER_RACE, TRIP_RACE],
                )
                oc.commit()
            t = threading.Thread(target=_run_purge_race)
            t.start()
            assert purge_started.wait(5)
            assert not purge_done.wait(0.2), 'Probe B: account purge did not block behind in-flight runtime writer!'
            c1.commit()
            t.join(10)
            assert purge_done.is_set() and 'error' not in purge_result, purge_result
        with owner() as conn:
            for tbl in V4_ACCOUNT_TABLES:
                assert conn.execute(
                    f'SELECT count(*) FROM public.{tbl} WHERE scope=%s', (TRIP_RACE,)
                ).fetchone() == (0,), f'Probe B ghost row survived in {tbl}'
        print('PASS 7: P0-3 MVCC write-skew concurrency Probes A1/A2/A3 & B (zero ghost residue) verified')

        # ------------------------------------------------------------------ 8. P0-4 Real TripAuthorityAccountHook E2E
        # Populate ALL 7 v4 tables + kind='plan' episode referencing cj_journey for USER_HOOK!
        eid_hook = uuid.uuid4()
        fid_hook = uuid.uuid4()
        pref_hook = uuid.uuid4()
        turn_hook = uuid.uuid4()
        root_hook = uuid.uuid4()
        with runtime() as conn:
            _bind_runtime(conn, USER_HOOK, TRIP_HOOK)
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) "
                "VALUES (%s, %s, %s, 'plan', %s)",
                (TRIP_HOOK, eid_hook, j_hook, LATER),
            )
            conn.execute(
                "INSERT INTO public.cj_focus_frame("
                "scope, fid, eid, device_alias, view_id, revision, mode, legs_json, focus_refs_json, expires_at"
                ") VALUES (%s, %s, %s, 'ios-hook', 'v-hook', 1, 'edit', '[{\"leg_no\":1,\"city_key\":\"CN_110000\"}]'::jsonb, '{}'::jsonb, %s)",
                (TRIP_HOOK, fid_hook, eid_hook, LATER),
            )
            _register_payload(conn, TRIP_HOOK, pref_hook, 'slot_item', [root_hook], [], True, b'{"hook":1}', LATER)
            conn.execute(
                "INSERT INTO public.cj_decision_slot("
                "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                ") VALUES (%s, %s, 1, %s, %s, %s, true, %s)",
                (TRIP_HOOK, uuid.uuid4(), pref_hook, [root_hook], [], LATER),
            )
            conn.execute(
                'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, expires_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s)',
                (TRIP_HOOK, turn_hook, fid_hook, 'req-hook-1', _mac('req-hook-1'), 'run-hook-1', LATER),
            )
            conn.execute(
                "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) "
                "VALUES (%s, %s, 1, 'verified_block', %s), (%s, %s, 2, 'end', NULL)",
                (TRIP_HOOK, turn_hook, pref_hook, TRIP_HOOK, turn_hook),
            )
            conn.execute(
                "INSERT INTO public.cj_v4_revoked_root(scope, root_id, reason) VALUES (%s, %s, 'memory_erasure')",
                (TRIP_HOOK, uuid.uuid4()),
            )
            conn.commit()

        sub_hook = _h('subject-hook')
        op_hook = 'op-acc-hook-1'
        with owner() as conn:
            hook_req = _seed_cleanup_op(
                conn, subject_digest=sub_hook, operation_id=op_hook, purpose='account',
                domain_scope=TRIP_HOOK, install_fence=True, owner_scope=USER_HOOK,
                namespaces=[USER_HOOK, TRIP_HOOK],
            )
            conn.commit()
        cleanup_store = CleanupStore(
            lambda: psycopg.connect(**dict(config, user='cj_local_cleanup')),
            sub_hook,
            lambda _stage: None,
        )
        hook = TripAuthorityAccountHook(cleanup_store, TRIP_HOOK)
        receipt = hook.execute(hook_req)
        assert receipt.outcome == 'confirmed', receipt
        with owner() as conn:
            for tbl in (*V4_ACCOUNT_TABLES, 'cj_journey', 'cj_trip_scope'):
                assert conn.execute(
                    f'SELECT count(*) FROM public.{tbl} WHERE scope=%s', (TRIP_HOOK,)
                ).fetchone() == (0,), f'P0-4 TripAuthorityAccountHook left rows in {tbl}'
            # V's journey & episode untouched!
            assert conn.execute('SELECT count(*) FROM public.cj_dialogue_episode WHERE scope=%s', (TRIP_V,)).fetchone() == (1,)
        print('PASS 8: P0-4 real TripAuthorityAccountHook deletes all 7 v4 tables + kind=plan episode + cj_journey cleanly')

        # ------------------------------------------------------------------ 9. Case #23 & P0-5 Backup/Restore/Pin
        with owner() as conn:
            live_instance = conn.execute('SELECT instance FROM cj.deployment_identity WHERE singleton').fetchone()[0]
            conn.execute(
                'INSERT INTO public.cj_v4_restore_fence_pin('
                'singleton, deployment_instance, registry_sha256, schema_version, required_fence_tables'
                ") VALUES (true, %s, %s, 84, ARRAY['cj_account_fence','cj_memory_erasure_fence','cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root'])",
                (live_instance, registry_sha),
            )
            # P0-5: verify recovery.fence_state includes cj_v4_revoked_root & enforces monotonicity!
            fences_before = recovery.fence_state(conn)
            assert 'cj_v4_revoked_root' in fences_before and len(fences_before['cj_v4_revoked_root']) == 3
            # Active account U missing a revoked_root entry -> MUST raise irreversible_fence_regressed!
            tampered_fences = dict(fences_before, cj_v4_revoked_root=fences_before['cj_v4_revoked_root'][1:])
            try:
                recovery.verify_irreversible_fences(conn, fences_before, tampered_fences)
            except ValueError as err:
                assert str(err) == 'irreversible_fence_regressed', str(err)
            else:
                raise AssertionError('verify_irreversible_fences failed to detect active cj_v4_revoked_root regression')
            # Retired account W missing a synthetic cj_v4_revoked_root entry -> allowed because W is in cj_account_fence!
            synthetic_prior = dict(
                fences_before,
                cj_v4_revoked_root=sorted(fences_before['cj_v4_revoked_root'] + [f'{_h(TRIP_W)}:{"f" * 64}']),
            )
            recovery.verify_irreversible_fences(conn, synthetic_prior, fences_before)
            conn.commit()
        with runtime() as conn:
            assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (True,)

        # Real pg_dump -> pg_restore into a second isolated PG17 cluster.
        with tempfile.TemporaryDirectory(prefix='cj3653-restore-') as tmp:
            dump_path = Path(tmp) / 'v4_backup.dump'
            dump_env = dict(
                pg_suites.clean_env(),
                PGHOST=config['host'],
                PGPORT=str(config['port']),
                PGUSER=config['user'],
                PGDATABASE=config['dbname'],
                PGPASSFILE=config['passfile'],
            )
            subprocess.run(
                [str(pg_bin / 'pg_dump'), '--format=custom', '--no-owner', '--file=' + str(dump_path)],
                env=dump_env,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

            with pg_suites.cluster('v4_focus_restore', port=55941, role='cj3653_owner',
                                   socket=f'/tmp/cj3653-rst-{os.getpid()}', pg=pg_bin) as rcfg:
                with psycopg.connect(**rcfg, autocommit=True) as rconn:
                    for role_sql in (
                        "CREATE ROLE cj_m1_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_local_cleanup LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_ops_console NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_signin_worker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_signin_admin NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_signin_email_match NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_ops_metrics_ro NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_ops_feedback_ro NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                        "CREATE ROLE cj_account_provisioner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
                    ):
                        rconn.execute(role_sql)
                rst_env = dict(
                    pg_suites.clean_env(),
                    PGHOST=rcfg['host'],
                    PGPORT=str(rcfg['port']),
                    PGUSER=rcfg['user'],
                    PGDATABASE=rcfg['dbname'],
                    PGPASSFILE=rcfg['passfile'],
                )
                subprocess.run(
                    [str(pg_bin / 'pg_restore'), '--exit-on-error', '--single-transaction', '--no-owner',
                     '--dbname=' + rcfg['dbname'], str(dump_path)],
                    env=rst_env,
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )

                r_owner = lambda: psycopg.connect(**rcfg)
                r_runtime = lambda: psycopg.connect(**dict(rcfg, user='cj_m1_runtime'))
                r_cleanup = lambda: psycopg.connect(**dict(rcfg, user='cj_local_cleanup'))

                # P0-5 Bypass 1: After restore rotates deployment_identity.instance (as recovery.py/checkpoint.py always do),
                # the stale pin row copied from the backup AUTOMATICALLY FAILS CLOSED (FALSE) even with valid registry_sha!
                with r_owner() as conn:
                    rotated_instance = recovery.rotate(conn)
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
                with r_cleanup() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)

                # Stamp live rotated_instance -> READY becomes TRUE!
                with r_owner() as conn:
                    conn.execute('UPDATE public.cj_v4_restore_fence_pin SET deployment_instance=%s', (rotated_instance,))
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (True,)
                with r_cleanup() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (True,)

                # P0-5 Bypass 2: Column-level privilege escalation -> MUST FAIL CLOSED (FALSE)!
                for grant_sql, revoke_sql in (
                    ('GRANT UPDATE (payload_bytes) ON public.cj_v4_payload_registry TO cj_m1_runtime',
                     'REVOKE UPDATE (payload_bytes) ON public.cj_v4_payload_registry FROM cj_m1_runtime'),
                    ('GRANT UPDATE (item_root_ids) ON public.cj_v4_payload_registry TO cj_local_cleanup',
                     'REVOKE UPDATE (item_root_ids) ON public.cj_v4_payload_registry FROM cj_local_cleanup'),
                    ('GRANT SELECT (eid) ON public.cj_dialogue_episode TO cj_ops_metrics_ro',
                     'REVOKE SELECT (eid) ON public.cj_dialogue_episode FROM cj_ops_metrics_ro'),
                    ('GRANT EXECUTE ON FUNCTION public.cj_v4_slot_visible(text, uuid[], uuid[], boolean) TO cj_local_cleanup',
                     'REVOKE EXECUTE ON FUNCTION public.cj_v4_slot_visible(text, uuid[], uuid[], boolean) FROM cj_local_cleanup'),
                ):
                    with r_owner() as conn:
                        conn.execute(grant_sql)
                        conn.commit()
                    with r_runtime() as conn:
                        assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,), grant_sql
                    with r_owner() as conn:
                        conn.execute(revoke_sql)
                        conn.commit()

                # P0-5 Bypass 3: Role BYPASSRLS escalation -> MUST FAIL CLOSED (FALSE)!
                with r_owner() as conn:
                    conn.execute('ALTER ROLE cj_m1_runtime BYPASSRLS')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
                with r_owner() as conn:
                    conn.execute('ALTER ROLE cj_m1_runtime NOBYPASSRLS')
                    conn.commit()

                # P0-5 Bypass 4: Dropped RESTRICTIVE policy OR rogue PERMISSIVE policy -> MUST FAIL CLOSED (FALSE)!
                with r_owner() as conn:
                    conn.execute('CREATE POLICY rogue_bypass ON public.cj_decision_slot TO cj_m1_runtime USING (true)')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
                with r_owner() as conn:
                    conn.execute('DROP POLICY rogue_bypass ON public.cj_decision_slot')
                    conn.execute('DROP POLICY account_retired ON public.cj_decision_slot')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
                with r_owner() as conn:
                    conn.execute(
                        'CREATE POLICY account_retired ON public.cj_decision_slot AS RESTRICTIVE TO cj_m1_runtime '
                        'USING (public.cj_account_scope_current(scope)) WITH CHECK (public.cj_account_scope_current(scope))'
                    )
                    conn.commit()

                # Case 23a/23b/23c: Missing pin / tampered SHA / NO FORCE RLS -> Fail-Closed FALSE!
                with r_owner() as conn:
                    conn.execute('DELETE FROM public.cj_v4_restore_fence_pin')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)

                tampered_sha = ('0' if registry_sha[0] != '0' else '1') + registry_sha[1:]
                with r_owner() as conn:
                    conn.execute(
                        'INSERT INTO public.cj_v4_restore_fence_pin('
                        'singleton, deployment_instance, registry_sha256, schema_version, required_fence_tables'
                        ") VALUES (true, %s, %s, 84, ARRAY['cj_account_fence','cj_memory_erasure_fence','cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root'])",
                        (rotated_instance, tampered_sha),
                    )
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)

                with r_owner() as conn:
                    conn.execute('UPDATE public.cj_v4_restore_fence_pin SET registry_sha256=%s', (registry_sha,))
                    conn.execute('ALTER TABLE public.cj_v4_revoked_root NO FORCE ROW LEVEL SECURITY')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
                with r_owner() as conn:
                    conn.execute('ALTER TABLE public.cj_v4_revoked_root FORCE ROW LEVEL SECURITY')
                    conn.commit()

                # Fully reconciled restored cluster -> READY=TRUE, fences enforced!
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (True,)
                    _bind_runtime(conn, USER_W, TRIP_W)
                    assert conn.execute('SELECT count(*) FROM public.cj_dialogue_episode').fetchone() == (0,)
                with r_runtime() as conn:
                    _bind_runtime(conn, USER_U, TRIP_U)
                    assert conn.execute(
                        'SELECT ordinal, public.cj_v4_slot_visible(scope, item_root_ids, rank_root_ids, provenance_complete) '
                        'FROM public.cj_decision_slot WHERE scope=%s AND list_id=%s ORDER BY ordinal',
                        (TRIP_U, list_l7),
                    ).fetchall() == [(1, False), (2, True), (3, False), (4, False)]

                # Pin checker script refuses 1-byte tampered storage-registry.json & accepts clean tree!
                pin_spec = importlib.util.spec_from_file_location(
                    'check_erasure_recover_pins',
                    ROOT / 'deploy/release-tools/check-erasure-recover-pins.py',
                )
                pin_mod = importlib.util.module_from_spec(pin_spec)
                pin_spec.loader.exec_module(pin_mod)
                tree = Path(tmp) / 'image_tree'
                for rel in recover_tool.PINNED_SOURCES:
                    dst = tree / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes((ROOT / rel).read_bytes())
                code, out = pin_mod.check(recover_tool, pin_mod.read_root(tree))
                assert code == 0 and out['result'] == pin_mod.OK, (code, out)
                (tree / 'backend/storage-registry.json').write_bytes(registry_bytes + b' ')
                code_bad, out_bad = pin_mod.check(recover_tool, pin_mod.read_root(tree))
                assert code_bad == 1 and out_bad['result'] == pin_mod.MISMATCH and out_bad['mismatched'] == [
                    'backend/storage-registry.json'
                ], (code_bad, out_bad)
        print('PASS 9: Case #23 & P0-5 pg_dump/pg_restore + instance rotation / column-grant / BYPASSRLS / pg_policies / recovery monotonicity Fail-Closed')

        # ------------------------------------------------------------------ 10. Full account purge & down refusals
        with cleanup() as conn:
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_acc_u, purpose='account')
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (TRIP_U,)),
                '42501',
                message_substr='account retirement fence required',
            )
            conn.rollback()

        with owner() as conn:
            conn.execute(
                'INSERT INTO public.cj_cleanup_request('
                'subject_digest, operation_id, action_id, input_digest, registry_bytes, inventory,'
                'plan_bytes, plan_digest, binding_id, phase'
                ') VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)',
                (
                    sub_u, op_acc_u, 'act-' + op_acc_u, _h('in-' + op_acc_u), b'{}',
                    '["business/trip-authoritative"]', b'{}', _h('{}'), 'bind-' + op_acc_u, 'confirmed',
                ),
            )
            conn.execute(
                'INSERT INTO public.cj_account_fence(subject_digest, owner_digest, operation_id, namespace_digests) '
                'VALUES (%s, %s, %s, %s::jsonb)',
                (sub_u, _h(USER_U), op_acc_u, json.dumps([_h(USER_U), _h(TRIP_U)])),
            )
            conn.commit()

        with cleanup() as conn:
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_acc_u, purpose='account')
            purged = conn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (TRIP_U,)).fetchone()[0]
            assert purged == {
                'cj_turn_event': 5,
                'cj_turn_binding': 2,
                'cj_decision_slot': 4,
                'cj_focus_frame': 2,
                'cj_dialogue_episode': 2,
                'cj_v4_payload_registry': 5,
                'cj_v4_revoked_root': 3,
            }, purged
            assert conn.execute('DELETE FROM public.cj_journey WHERE scope=%s', (TRIP_U,)).rowcount == 1
            conn.commit()

        # Verify V's data is untouched and still readable by active runtime V!
        with runtime() as conn:
            _bind_runtime(conn, USER_V, TRIP_V)
            assert conn.execute('SELECT count(*) FROM public.cj_dialogue_episode').fetchone() == (1,)
            # P2-2: seed a registered payload + decision_slot for V to verify 0083 down refuses non-empty tables.
            v_pref = uuid.uuid4()
            _register_payload(conn, TRIP_V, v_pref, 'slot_item', [root_b], [], True, b'{"v":1}', LATER)
            conn.execute(
                "INSERT INTO public.cj_decision_slot("
                "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, expires_at"
                ") VALUES (%s, %s, 1, %s, %s, %s, true, %s)",
                (TRIP_V, uuid.uuid4(), v_pref, [root_b], [], LATER),
            )
            conn.commit()

        # Non-empty & REPEATABLE READ down refusals on 0084, 0083, 0082!
        with owner() as conn:
            _expect_pg_error(
                lambda: conn.execute((ROOT / 'backend/migrations/down/0084_v4_focus_pins_and_registry.down.sql').read_text()),
                'P0001',
                message_substr='v4_focus_pins_and_registry down refused',
            )
            conn.rollback()
            conn.execute('DELETE FROM public.cj_v4_restore_fence_pin')
            conn.commit()
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            _expect_pg_error(
                lambda: conn.execute((ROOT / 'backend/migrations/down/0084_v4_focus_pins_and_registry.down.sql').read_text()),
                'P0001',
                message_substr='fresh snapshot',
            )
            conn.rollback()
        with owner() as conn:
            conn.autocommit = True
            migrate.down(conn, migrations, 83)
            # 0083 down refused while V's payload / decision_slot rows exist!
            _expect_pg_error(
                lambda: migrate.down(conn, migrations, 82),
                'P0001',
                message_substr='v4_focus_provenance_cleanup down refused',
            )
            conn.execute('DELETE FROM public.cj_decision_slot WHERE scope=%s', (TRIP_V,))
            conn.execute('DELETE FROM public.cj_v4_payload_registry WHERE scope=%s', (TRIP_V,))
            migrate.down(conn, migrations, 82)
            _expect_pg_error(
                lambda: migrate.down(conn, migrations, 81),
                'P0001',
                message_substr='v4_focus_tables_rls down refused',
            )
        print('PASS 10: cj_local_cleanup full purge + non-empty/REPEATABLE READ down refusals verified')
    print('PASS ALL Build 109 Phase 1-A PG17 checks (0082/0083/0084 + 6 P0 + 2 P1 + 3 P2)')


if __name__ == '__main__':
    _main()
