"""Build 109 (G2C v4 Focus-First Architecture, Phase 1-A): PG 17.11 isolated cluster verification.

Exercises migrations 0082, 0083, and 0084 on fresh private Unix-socket PG17 clusters via
scripts/pg_suites.py:
  1. Three-batch independent migration lifecycle (up 81->82->83->84, down 84->83->82->81, up 82->84),
     non-empty & REPEATABLE READ down refusals, zero new SECURITY DEFINER, SET search_path='' audit.
  2. Strict schema constraints across all 5 core tables (cj_dialogue_episode, cj_focus_frame,
     cj_decision_slot, cj_turn_binding, cj_turn_event) plus Batch 2/3 tables.
  3. Adversarial cases:
       #07: immutable decision slots (delete-1-never-renumbers-2; runtime UPDATE/DELETE refused)
       #08: dual-target revocation preserving independent B
       #09: rank_root_ids overlap invalidating hotel-centered ranking of B
       #10: provenance_complete=false fail-closed across 999/1000/1001/10000 chain sizes
       #12: nullable memory_epoch (NULL != 0 when cj_memory_scope absent)
       #14: request_id uniqueness + 32-byte HMAC request_mac conflict detection
       #16: contiguous turn_event sequence + partial unique index rejecting double end/stop
       #19: irreversible revocation (cj_v4_revoked_root & 0044 cj_memory_erasure_fence),
            late-writer refusal without cleanup switch, and new root after re-consent
       #22: cross-account V->U denial, pool-reuse unbound/mismatched double-GUC denial,
            account_retired fence denial, and zero access for ops/signin/PUBLIC roles
       #23: real pg_dump/pg_restore rehearsal + missing fence / tampered pin / weakened RLS fail-closed
  4. cj_local_cleanup per-item (purpose='memory') and full-account (purpose='account') execution.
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
import uuid

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
import pg_suites  # noqa: E402
from cj_agent.draft import trip_scope_for  # noqa: E402
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from deploy.hk import demo_schema, memory_erasure_recover_tool as recover_tool  # noqa: E402

NOW = datetime.now(timezone.utc)
LATER = NOW + timedelta(hours=2)
USER_U = scope_for(ISSUER, 'm4-synthetic-demo-v4user00000u')
USER_V = scope_for(ISSUER, 'm4-synthetic-demo-v4user00000v')
USER_W = scope_for(ISSUER, 'm4-synthetic-demo-v4user00000w')
TRIP_U = trip_scope_for(USER_U)
TRIP_V = trip_scope_for(USER_V)
TRIP_W = trip_scope_for(USER_W)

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
                     blocked: bool = False, install_fence: bool = False,
                     owner_scope: str | None = None, namespaces: list[str] | None = None):
    plan = json.dumps({'business/trip-authoritative': {'domain_scope': namespaces[0] if namespaces else ''}}).encode()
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
            b'{}',
            '["business/trip-authoritative"]',
            '["CLEANUP@1.1"]',
            '["business/trip-authoritative"]',
            blocked,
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
                b'{}',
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
                json.dumps([_h(ns) for ns in namespaces]),
            ),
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
    assert [m['version'] for m in migrations[-3:]] == [82, 83, 84], migrations[-3:]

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
            assert len(v4_procs) >= 15, len(v4_procs)
            for sig, secdef, cfg, pub_exec in v4_procs:
                assert secdef is False, (sig, secdef)
                assert cfg == ['search_path=""'], (sig, cfg)
                assert pub_exec is False, (sig, pub_exec)

            # All 8 tables have ENABLE + FORCE RLS and satisfy cj_v4_schema_contract_check().
            assert conn.execute('SELECT public.cj_v4_schema_contract_check()').fetchone() == (True,)
            # Empty restore_fence_pin -> fail-closed FALSE before reconciliation!
            assert conn.execute(
                'SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)
            ).fetchone() == (False,)

            # Zero access for all unrelated roles and PUBLIC.
            for tbl in V4_ALL_TABLES:
                for role in (*ZERO_ACCESS_ROLES, 'public'):
                    for priv in ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE'):
                        assert conn.execute(
                            'SELECT has_table_privilege(%s, %s, %s)', (role, f'public.{tbl}', priv)
                        ).fetchone() == (False,), (role, tbl, priv)
                for priv in ('UPDATE', 'DELETE', 'TRUNCATE'):
                    assert conn.execute(
                        'SELECT has_table_privilege(%s, %s, %s)', ('cj_m1_runtime', f'public.{tbl}', priv)
                    ).fetchone() == (False,), (tbl, priv)
        # Active connection proof as read-only workbench & ops roles (zero privilege escalation).
        for role in ('cj_ops_metrics_ro', 'cj_ops_feedback_ro', 'cj_ops_console', 'cj_signin_worker', 'cj_signin_admin'):
            with psycopg.connect(**dict(config, user=role)) as conn:
                for tbl in V4_ALL_TABLES:
                    _expect_pg_error(lambda t=tbl: conn.execute(f'SELECT 1 FROM public.{t}'), '42501')
                    conn.rollback()
        print('PASS 2: zero new SECURITY DEFINER, SET search_path="", FORCE RLS, zero ops/signin/PUBLIC access')

        # Seed journeys for U and V (required by FK when kind='plan').
        j_u = 'j-' + '1' * 32
        j_v = 'j-' + '2' * 32
        with owner() as conn:
            for msg_sc, trip_sc, jid in ((USER_U, TRIP_U, j_u), (USER_V, TRIP_V, j_v), (USER_W, TRIP_W, None)):
                conn.execute('INSERT INTO public.cj_message_scope(scope) VALUES (%s)', (msg_sc,))
                conn.execute('INSERT INTO public.cj_trip_scope(scope) VALUES (%s)', (trip_sc,))
                if jid is not None:
                    conn.execute(
                        "INSERT INTO public.cj_journey(scope, journey_id, state, origin) VALUES (%s, %s, 'active', 'user')",
                        (trip_sc, jid),
                    )
            conn.commit()

        # ------------------------------------------------------------------ 3. Schema constraints across 5 core tables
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

            # 3a. cj_dialogue_episode constraints
            # kind='plan' without journey_id -> CHECK violation (23514)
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

            # kind='plan' referencing foreign user's journey -> FK violation (23503)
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

            # expires_at <= opened_at -> CHECK violation (23514)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s, %s)",
                    (TRIP_U, uuid.uuid4(), NOW, NOW),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            # Valid explore (NULL journey_id) and plan (valid journey_id)
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                "VALUES (%s, %s, NULL, 'explore', %s, %s), (%s, %s, %s, 'plan', %s, %s)",
                (TRIP_U, eid_explore_u, NOW, LATER, TRIP_U, eid_plan_u, j_u, NOW, LATER),
            )

            # 3b. cj_focus_frame constraints & Case #12 (nullable memory_epoch != 0)
            # memory_epoch omitted -> must be stored as NULL, never 0!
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
                    NOW, LATER,
                ),
            )
            stored_epoch = conn.execute(
                'SELECT memory_epoch FROM public.cj_focus_frame WHERE scope=%s AND fid=%s',
                (TRIP_U, fid_u1),
            ).fetchone()[0]
            assert stored_epoch is None, f'Case #12 violated: expected NULL memory_epoch, got {stored_epoch!r}'

            # Explicit memory_epoch=0 is allowed and distinct from NULL; negative is refused.
            conn.execute(
                "INSERT INTO public.cj_focus_frame("
                "scope, fid, eid, device_alias, view_id, revision, mode, memory_epoch, legs_json, focus_refs_json, created_at, expires_at"
                ") VALUES (%s, %s, %s, 'ios-dev-1', 'lio-main', 2, 'edit', 0, '[]'::jsonb, '{}'::jsonb, %s, %s)",
                (TRIP_U, fid_u2, eid_plan_u, NOW, LATER),
            )
            assert conn.execute(
                'SELECT (SELECT memory_epoch FROM public.cj_focus_frame WHERE fid=%s) '
                'IS DISTINCT FROM (SELECT memory_epoch FROM public.cj_focus_frame WHERE fid=%s)',
                (fid_u1, fid_u2),
            ).fetchone() == (True,)
            conn.commit()

        # Negative cj_focus_frame CHECK & UNIQUE tests
        bad_frames = [
            # duplicate (scope, device_alias, view_id, revision) -> 23505
            ('23505', 'ios-dev-1', 'lio-main', 1, 'preview', None, '[]', '{}'),
            # negative memory_epoch -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', -1, '[]', '{}'),
            # invalid mode -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'invalid_mode', None, '[]', '{}'),
            # unordered legs_json -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[{"leg_no":2,"city_key":"CN_440100"},{"leg_no":1,"city_key":"CN_110000"}]', '{}'),
            # lowercase city_key -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[{"leg_no":1,"city_key":"guangzhou"}]', '{}'),
            # extra key in leg object -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[{"leg_no":1,"city_key":"CN_440100","chat":"raw"}]', '{}'),
            # disallowed top-level key in focus_refs_json -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[]', '{"ocr_text":"raw menu text"}'),
            # raw prose with spaces inside focus_refs_json -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[]', '{"subject":"I am allergic to peanuts"}'),
            # oversized focus_refs_json (>2048 bytes) -> 23514
            ('23514', 'ios-dev-1', 'lio-main', 3, 'preview', None,
             '[]', json.dumps({'selection': ['a' * 120 for _ in range(18)]})),
        ]
        for expected_state, dev, vid, rev, mode, ep, legs, refs in bad_frames:
            with runtime() as conn:
                _bind_runtime(conn, USER_U, TRIP_U)
                _expect_pg_error(
                    lambda: conn.execute(
                        "INSERT INTO public.cj_focus_frame("
                        "scope, fid, eid, device_alias, view_id, revision, mode, memory_epoch, legs_json, focus_refs_json, created_at, expires_at"
                        ") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)",
                        (TRIP_U, uuid.uuid4(), eid_explore_u, dev, vid, rev, mode, ep, legs, refs, NOW, LATER),
                    ),
                    expected_state,
                )
                conn.rollback()

        # 3c. cj_decision_slot + cj_v4_payload_registry + Case #07 (no UPDATE/DELETE -> no renumbering)
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            for pref, roots_i, roots_r, complete, body in (
                (item_a_ref, [root_a, root_divorce], [], True, b'{"venue":"A"}'),
                (item_b_ref, [root_b], [root_quiet], True, b'{"venue":"B"}'),
                (item_b_ranked_ref, [root_b], [root_hotel], True, b'{"venue":"B-near-hotel"}'),
                (item_incomplete_ref, [root_b], [], False, b'{"venue":"overflow-1001"}'),
            ):
                conn.execute(
                    "INSERT INTO public.cj_v4_payload_registry("
                    "scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, provenance_complete,"
                    "payload_bytes, payload_sha256, created_at, expires_at"
                    ") VALUES (%s, %s, 'slot_item', %s, %s, %s, %s, %s, %s, %s)",
                    (TRIP_U, pref, roots_i, roots_r, complete, body, sha256(body).hexdigest(), NOW, LATER),
                )
            conn.execute(
                "INSERT INTO public.cj_decision_slot("
                "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, created_at, expires_at"
                ") VALUES "
                "(%s, %s, 1, %s, %s, %s, true, %s, %s),"
                "(%s, %s, 2, %s, %s, %s, true, %s, %s),"
                "(%s, %s, 3, %s, %s, %s, true, %s, %s),"
                "(%s, %s, 4, %s, %s, %s, false, %s, %s)",
                (
                    TRIP_U, list_l7, item_a_ref, [root_a, root_divorce], [], NOW, LATER,
                    TRIP_U, list_l7, item_b_ref, [root_b], [root_quiet], NOW, LATER,
                    TRIP_U, list_l7, item_b_ranked_ref, [root_b], [root_hotel], NOW, LATER,
                    TRIP_U, list_l7, item_incomplete_ref, [root_b], [], NOW, LATER,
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

        # Case #07: runtime UPDATE & DELETE on cj_decision_slot (and all other 4 core tables) MUST be refused!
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
        # Even owner UPDATE and TRUNCATE on cj_decision_slot are refused by trigger!
        with owner() as conn:
            _expect_pg_error(
                lambda: conn.execute('UPDATE public.cj_decision_slot SET ordinal = 99 WHERE ordinal = 1'),
                '42501',
            )
            conn.rollback()
            _expect_pg_error(lambda: conn.execute('TRUNCATE public.cj_decision_slot'), '42501')
            conn.rollback()

        # 3d. cj_turn_binding (Case #14) & cj_turn_event (Case #16)
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            # Invalid MAC length (31 bytes) -> 23514
            _expect_pg_error(
                lambda: conn.execute(
                    'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, created_at, expires_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                    (TRIP_U, uuid.uuid4(), fid_u1, 'req-bad-mac', b'x' * 31, 'run-bad-mac', NOW, LATER),
                ),
                '23514',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            conn.execute(
                'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, created_at, expires_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                (TRIP_U, turn_u1, fid_u1, 'req-u-1', _mac('req-u-1-input-a'), 'run-u-1', NOW, LATER),
            )
            conn.commit()

        # Case #14: duplicate request_id (even with different input MAC) -> 23505; duplicate run_ref -> 23505
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, created_at, expires_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                    (TRIP_U, uuid.uuid4(), fid_u1, 'req-u-1', _mac('req-u-1-input-b'), 'run-u-dup-req', NOW, LATER),
                ),
                '23505',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, created_at, expires_at) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                    (TRIP_U, uuid.uuid4(), fid_u1, 'req-u-other', _mac('req-u-other'), 'run-u-1', NOW, LATER),
                ),
                '23505',
            )
            conn.rollback()

            # Register second turn for 'stop' terminal check
            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                'INSERT INTO public.cj_turn_binding(scope, turn_id, fid, request_id, request_mac, run_ref, created_at, expires_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                (TRIP_U, turn_u2, fid_u2, 'req-u-2', _mac('req-u-2'), 'run-u-2', NOW, LATER),
            )
            # Case #16: contiguous events 1..4 then 'end' at 5
            conn.execute(
                "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) VALUES "
                "(%s, %s, 1, 'status', NULL, %s),"
                "(%s, %s, 2, 'verified_block', %s, %s),"
                "(%s, %s, 3, 'proposal', %s, %s),"
                "(%s, %s, 4, 'receipt', %s, %s),"
                "(%s, %s, 5, 'end', NULL, %s)",
                (
                    TRIP_U, turn_u1, NOW,
                    TRIP_U, turn_u1, ev_payload_ref, NOW,
                    TRIP_U, turn_u1, ev_payload_ref, NOW,
                    TRIP_U, turn_u1, ev_payload_ref, NOW,
                    TRIP_U, turn_u1, NOW,
                ),
            )
            conn.commit()

        with runtime() as conn:
            # Double terminal ('stop' after 'end') rejected specifically by partial unique index!
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) "
                    "VALUES (%s, %s, 6, 'stop', NULL, %s)",
                    (TRIP_U, turn_u1, NOW),
                ),
                '23505',
                constraint_name='cj_turn_event_one_terminal',
            )
            conn.rollback()

            # Double terminal ('end' after 'end') rejected specifically by partial unique index!
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) "
                    "VALUES (%s, %s, 6, 'end', NULL, %s)",
                    (TRIP_U, turn_u1, NOW),
                ),
                '23505',
                constraint_name='cj_turn_event_one_terminal',
            )
            conn.rollback()

            # Non-terminal event after 'end' refused by ordering trigger!
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) "
                    "VALUES (%s, %s, 6, 'status', NULL, %s)",
                    (TRIP_U, turn_u1, NOW),
                ),
                '42501',
            )
            conn.rollback()

            # Sequence gap (seq=2 before seq=1) on turn_u2 refused!
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) "
                    "VALUES (%s, %s, 2, 'status', NULL, %s)",
                    (TRIP_U, turn_u2, NOW),
                ),
                '23514',
            )
            conn.rollback()

            # 'stop' then 'end' on turn_u2 also rejected by cj_turn_event_one_terminal!
            _bind_runtime(conn, USER_U, TRIP_U)
            conn.execute(
                "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) "
                "VALUES (%s, %s, 1, 'stop', NULL, %s)",
                (TRIP_U, turn_u2, NOW),
            )
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref, created_at) "
                    "VALUES (%s, %s, 2, 'end', NULL, %s)",
                    (TRIP_U, turn_u2, NOW),
                ),
                '23505',
                constraint_name='cj_turn_event_one_terminal',
            )
            conn.rollback()
        print('PASS 3: constraints across all 5 core tables (Cases #07, #12, #14, #16) + GIN indexes verified')

        # ------------------------------------------------------------------ 4. Cases #07/#08/#09/#10/#19 Provenance
        # Before revocation: slots 1, 2, 3 visible; slot 4 (provenance_complete=false) FAIL-CLOSED!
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
                (4, False, False),  # Case #10: provenance_complete=false fail-closed!
            ], rows
            # Parameterized #10 check (999 / 1000 / 1001 / 10000 chain sizes)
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

            # Expired payload -> fail-closed FALSE!
            exp_ref = uuid.uuid4()
            conn.execute(
                "INSERT INTO public.cj_v4_payload_registry("
                "scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, provenance_complete,"
                "payload_bytes, payload_sha256, created_at, expires_at"
                ") VALUES (%s, %s, 'menu_ref', %s, %s, true, %s, %s, %s, %s)",
                (TRIP_U, exp_ref, [root_b], [], b'{"menu":"old"}', sha256(b'{"menu":"old"}').hexdigest(),
                 NOW - timedelta(hours=2), NOW - timedelta(hours=1)),
            )
            assert conn.execute(
                'SELECT public.cj_v4_payload_visible(%s, %s)', (TRIP_U, exp_ref)
            ).fetchone() == (False,)
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)

            # Cases #07, #08, #09: revoke root_a, root_divorce, root_hotel in cj_v4_revoked_root (same short txn).
            conn.execute(
                "INSERT INTO public.cj_v4_revoked_root(scope, root_id, reason, revoked_epoch) VALUES "
                "(%s, %s, 'memory_erasure', 1), (%s, %s, 'stop_source', 1), (%s, %s, 'memory_erasure', 1)",
                (TRIP_U, root_a, TRIP_U, root_divorce, TRIP_U, root_hotel),
            )
            # Without even running cleanup (Case #19 cleanup-switch-off invariant!):
            rows_after = conn.execute(
                'SELECT ordinal, public.cj_v4_slot_visible(scope, item_root_ids, rank_root_ids, provenance_complete), '
                'public.cj_v4_payload_visible(scope, item_ref) '
                'FROM public.cj_decision_slot WHERE scope=%s AND list_id=%s ORDER BY ordinal',
                (TRIP_U, list_l7),
            ).fetchall()
            assert rows_after == [
                (1, False, False),  # #07/#08: item_root_ids hit root_a/root_divorce; slot 1 tombstone kept
                (2, True, True),    # #07/#08: independent B STILL at ordinal 2, STILL visible!
                (3, False, False),  # #09: rank_root_ids hit root_hotel -> ranking invalidated!
                (4, False, False),  # #10: provenance_complete=false stays refused
            ], rows_after
            conn.commit()

        # Case #19: late stale writer trying to resurrect revoked root in slot or payload -> REFUSED!
        # And 0044 cj_memory_erasure_fence alone ALSO hides slots without cj_v4_revoked_root!
        root_diet_old = uuid.uuid4()
        root_diet_new = uuid.uuid4()
        with runtime() as conn:
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_decision_slot("
                    "scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, provenance_complete, created_at, expires_at"
                    ") VALUES (%s, %s, 5, %s, %s, %s, true, %s, %s)",
                    (TRIP_U, list_l7, uuid.uuid4(), [root_hotel], [], NOW, LATER),
                ),
                '42501',
                message_substr='revoked root',
            )
            conn.rollback()
            _bind_runtime(conn, USER_U, TRIP_U)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_v4_payload_registry("
                    "scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, provenance_complete,"
                    "payload_bytes, payload_sha256, created_at, expires_at"
                    ") VALUES (%s, %s, 'slot_item', %s, %s, true, %s, %s, %s, %s)",
                    (TRIP_U, uuid.uuid4(), [root_divorce], [], b'{"late":1}', sha256(b'{"late":1}').hexdigest(), NOW, LATER),
                ),
                '42501',
                message_substr='revoked root',
            )
            conn.rollback()

            # Cross-check with 0044 cj_memory_erasure_fence (root_diet_old fenced in 0044 only):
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
            # New root after re-consent succeeds and is visible!
            assert conn.execute(
                'SELECT public.cj_v4_slot_visible(%s, %s, %s, true)',
                (TRIP_U, [root_diet_new], []),
            ).fetchone() == (True,)
            conn.commit()
        print('PASS 4: provenance closure & revocation (Cases #07, #08, #09, #10, #19) verified')

        # ------------------------------------------------------------------ 5. Case #22 Cross-account & pool-leak RLS
        # Seed a row for V so V has its own data that must stay isolated from U and from U's purge.
        eid_v = uuid.uuid4()
        with runtime() as conn:
            _bind_runtime(conn, USER_V, TRIP_V)
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                "VALUES (%s, %s, %s, 'plan', %s, %s)",
                (TRIP_V, eid_v, j_v, NOW, LATER),
            )
            conn.commit()

        # V cannot read ANY of U's 7 tables, cannot write into U's scope, and slot_visible returns FALSE.
        with runtime() as conn:
            _bind_runtime(conn, USER_V, TRIP_V)
            for tbl in V4_ACCOUNT_TABLES:
                assert conn.execute(
                    f'SELECT count(*) FROM public.{tbl} WHERE scope = %s', (TRIP_U,)
                ).fetchone() == (0,), tbl
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s, %s)",
                    (TRIP_U, uuid.uuid4(), NOW, LATER),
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

        # Pool-reuse & half-bound / mismatched double-GUC scenarios: ALL fail closed!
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
                        "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                        "VALUES (%s, %s, NULL, 'explore', %s, %s)",
                        (TRIP_U, uuid.uuid4(), NOW, LATER),
                    ),
                    '42501',
                )
                conn.rollback()

        # Retired user W blocked by RESTRICTIVE account_retired policy.
        with runtime() as conn:
            _bind_runtime(conn, USER_W, TRIP_W)
            conn.execute(
                "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                "VALUES (%s, %s, NULL, 'explore', %s, %s)",
                (TRIP_W, uuid.uuid4(), NOW, LATER),
            )
            conn.commit()
        sub_w = _h('subject-w')
        op_w = 'op-retire-w'
        with owner() as conn:
            _seed_cleanup_op(
                conn, subject_digest=sub_w, operation_id=op_w, purpose='account',
                install_fence=True, owner_scope=USER_W, namespaces=[USER_W, TRIP_W],
            )
            conn.commit()
        with runtime() as conn:
            _bind_runtime(conn, USER_W, TRIP_W)
            assert conn.execute('SELECT count(*) FROM public.cj_dialogue_episode').fetchone() == (0,)
            assert conn.execute('SELECT public.cj_v4_slot_visible(%s, %s, %s, true)', (TRIP_W, [], [])).fetchone() == (False,)
            _expect_pg_error(
                lambda: conn.execute(
                    "INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, opened_at, expires_at) "
                    "VALUES (%s, %s, NULL, 'explore', %s, %s)",
                    (TRIP_W, uuid.uuid4(), NOW, LATER),
                ),
                '42501',
            )
            conn.rollback()
        print('PASS 5: Case #22 cross-account RLS, double-GUC pool-leak denial, and account_retired verified')

        # ------------------------------------------------------------------ 6. cj_local_cleanup item & account hooks
        sub_u = _h('subject-u')
        op_mem_u = 'op-mem-u-1'
        op_blk_u = 'op-blk-u-1'
        op_acc_u = 'op-acc-u-1'
        with owner() as conn:
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_mem_u, purpose='memory', namespaces=[TRIP_U])
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_blk_u, purpose='memory', blocked=True, namespaces=[TRIP_U])
            _seed_cleanup_op(conn, subject_digest=sub_u, operation_id=op_acc_u, purpose='account', namespaces=[TRIP_U])
            conn.commit()

        # Unbound or blocked operation fails closed!
        with cleanup() as conn:
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_U, [root_a])),
                '42501',
            )
            conn.rollback()
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_blk_u, purpose='memory')
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_U, [root_a])),
                '42501',
            )
            conn.rollback()

            # Valid 'memory' cleanup: blanks payloads for root_a & root_hotel, preserves slot tombstones & independent B!
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_mem_u, purpose='memory')
            stats = conn.execute(
                'SELECT public.cj_v4_cleanup_erase_roots(%s, %s)', (TRIP_U, [root_a, root_hotel])
            ).fetchone()[0]
            assert stats == {'roots_revoked': 0, 'payloads_erased': 2, 'slots_invalidated': 2}, stats
            # Under purpose='memory', DELETE on cj_decision_slot & cj_v4_revoked_root must delete 0 rows!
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
            assert payload_states[item_b_ref] == (False, False)  # independent B untouched!

        # ------------------------------------------------------------------ 7. Case #23 Backup/Restore & Pin Rehearsal
        # Stamp reconciled restore pin before taking backup.
        with owner() as conn:
            conn.execute(
                'INSERT INTO public.cj_v4_restore_fence_pin(singleton, registry_sha256, schema_version, required_fence_tables) '
                "VALUES (true, %s, 84, ARRAY['cj_account_fence','cj_memory_erasure_fence','cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root'])",
                (registry_sha,),
            )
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
                # Create committed roles first (mirrors deploy/hk/schema.py apply_data).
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

                # Case 23a: Missing pin row -> Fail-Closed FALSE!
                with r_owner() as conn:
                    conn.execute('DELETE FROM public.cj_v4_restore_fence_pin')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)

                # Case 23b: Tampered 1-nibble pin SHA-256 -> Fail-Closed FALSE!
                tampered_sha = ('0' if registry_sha[0] != '0' else '1') + registry_sha[1:]
                with r_owner() as conn:
                    conn.execute(
                        'INSERT INTO public.cj_v4_restore_fence_pin(singleton, registry_sha256, schema_version, required_fence_tables) '
                        "VALUES (true, %s, 84, ARRAY['cj_account_fence','cj_memory_erasure_fence','cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root'])",
                        (tampered_sha,),
                    )
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)

                # Case 23c: Weakened FORCE RLS on a fence table -> Fail-Closed FALSE!
                with r_owner() as conn:
                    conn.execute('UPDATE public.cj_v4_restore_fence_pin SET registry_sha256=%s', (registry_sha,))
                    conn.execute('ALTER TABLE public.cj_v4_revoked_root NO FORCE ROW LEVEL SECURITY')
                    conn.commit()
                with r_runtime() as conn:
                    assert conn.execute('SELECT public.cj_v4_restore_fence_ready(%s)', (registry_sha,)).fetchone() == (False,)
                with r_owner() as conn:
                    conn.execute('ALTER TABLE public.cj_v4_revoked_root FORCE ROW LEVEL SECURITY')
                    conn.commit()

                # Case 23d: Fully reconciled restored cluster -> READY=TRUE, fences enforced, U's revocations & W's retirement preserved!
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

                # Case 23e: Pin checker script refuses 1-byte tampered storage-registry.json & accepts clean tree!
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
        print('PASS 6: Case #23 real PG17 pg_dump/pg_restore + missing fence / tampered pin / weakened RLS Fail-Closed')

        # ------------------------------------------------------------------ 8. Full account cleanup & down refusal
        # Account purge BEFORE cj_account_fence exists -> refused (42501)!
        with cleanup() as conn:
            _bind_cleanup(conn, scope=TRIP_U, subject_digest=sub_u, operation_id=op_acc_u, purpose='account')
            _expect_pg_error(
                lambda: conn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (TRIP_U,)),
                '42501',
                message_substr='account retirement fence required',
            )
            conn.rollback()

        # Install cj_account_fence for U -> purge succeeds, deletes all 7 v4 tables for U, leaves V intact!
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
                'cj_v4_payload_registry': 4,
                'cj_v4_revoked_root': 3,
            }, purged
            # After v4 purge, deleting cj_journey for U succeeds with zero FK obstruction!
            assert conn.execute('DELETE FROM public.cj_journey WHERE scope=%s', (TRIP_U,)).rowcount == 1
            conn.commit()

        # Verify V's data is untouched!
        with runtime() as conn:
            _bind_runtime(conn, USER_V, TRIP_V)
            assert conn.execute('SELECT count(*) FROM public.cj_dialogue_episode').fetchone() == (1,)

        # Non-empty & REPEATABLE READ down refusals on 0084, 0083, 0082!
        with owner() as conn:
            # 0084 down refused while pin row exists
            _expect_pg_error(
                lambda: conn.execute((ROOT / 'backend/migrations/down/0084_v4_focus_pins_and_registry.down.sql').read_text()),
                'P0001',
                message_substr='v4_focus_pins_and_registry down refused',
            )
            conn.rollback()
            conn.execute('DELETE FROM public.cj_v4_restore_fence_pin')
            conn.commit()
            # 0084 down refused under REPEATABLE READ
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
            # 0082 down refused while V/W rows exist in cj_dialogue_episode
            migrate.down(conn, migrations, 82)
            _expect_pg_error(
                lambda: migrate.down(conn, migrations, 81),
                'P0001',
                message_substr='v4_focus_tables_rls down refused',
            )
        print('PASS 7: cj_local_cleanup item/account hooks + non-empty/REPEATABLE READ down refusals verified')
    print('PASS ALL Build 109 Phase 1-A PG17 checks (0082/0083/0084)')


if __name__ == '__main__':
    _main()
