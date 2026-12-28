"""Build 109 (G2C v4 Focus-First Architecture, Phase 1 Integration): Real PG 17.11 E2E Suite.

Registered as `lio_v4_pg_integration` in `scripts/pg_suites.py`.
Runs against a fresh private Unix-socket PostgreSQL 17.11 cluster with all migrations `0001..0084`,
strictly using:
- Non-superuser, non-BYPASSRLS `cj_m1_runtime` via a real `psycopg_pool.ConnectionPool` (small pool
  forcing physical connection reuse across accounts U and V);
- Real FastAPI `cj_api.app.create_app(...)` mounted with real `AdmissionChecker` (`PyJWTVerifier`
  STRICT_V1 + RSA-2048 keys via `dev_auth` + `AccountRevocationAccess(InvitedSubjects, retired_for)`);
- Zero trust of unsigned `X-CJ-Account-Scope` headers;
- All `/v1/*` routes untouched (zero regression).

End-to-end assertions covered on real PG 17.11:
  1. Real FastAPI auth (401 missing/invalid/spoofed header, 403 uninvited/retired, /v1/probe OK)
  2. Full `/v2/turns` -> `0082..0084` PG persistence -> `/events` SSE (`text/event-stream`,
     `X-Accel-Buffering: no`, `Last-Event-ID` resume, `CursorStreamReconciler`, single-terminal,
     real DB-clock `410 Gone` + window-eviction `410 Gone`) -> `/snapshot` recovery & `action_id`
     reconciliation
  3. Case #22: Cross-account `U` vs `V` over a 1-connection pool (zero dirty GUC state on reuse,
     uniform 404 zero-oracle on `/events` & `/snapshot`, cross-account `focus/list/jc1/journey`
     all refused, dirty-pooled-connection guard closes tainted conn, retired account `W` denied)
  4. Case #12: Brand-new account with empty `cj_memory_scope` -> `cj_focus_frame.memory_epoch IS NULL`
     (strictly `IS DISTINCT FROM 0`), concurrent `PgAccountLockBarrier` `FOR KEY SHARE` vs `FOR UPDATE`
     serialization on `cj_message_scope`, stale `memory_epoch=None` dispatch blocked after init
  5. Cases #07/#08/#09/#10/#11/#19/#28: `MixedPrivacyCommandSplitter` + same-tx `cj_v4_revoked_root` +
     `cj_memory_scope.epoch` bump + `AccountDispatchPermitGate` blocking paused old-epoch LLM stream &
     `ExtractEnqueueRef` + immutable `cj_decision_slot` (delete 1 keeps tombstone, 2 never becomes 1,
     `rank_root_ids` invalidates Rosewood-ranked B, `provenance_complete=false` fails closed) +
     post-revocation `SAVED` receipt retains authoritative `SAVED` while redacting hotel/divorce prose
     across BOTH SSE & JSON `/events` and `/snapshot?action_id=...`
  6. Case #14: 6-way concurrent same `request_id` -> 1 PG `cj_turn_binding` row (32-byte server HMAC),
     5 idempotent replays, mutated input -> 409 `REQUEST_ID_CONFLICT` with zero orphan rows
  7. Case #06: Per-view `(device_alias, view_id, revision)` uniqueness, `memory_epoch=None vs 0`
     conflict -> 409 `FOCUS_REVISION_CONFLICT`, late rev-1 response blocked from hijacking rev-2 focus
  8. Case #23: `cj_v4_restore_fence_ready` fail-closed 503 when pin empty -> 200 after stamping live
     `cj.deployment_identity.instance` + `backend/storage-registry.json` SHA-256
  9. Output-level `lio_v4_geo` + `PgV4TurnStore.emit_verified_plan_result`: Guangzhou "北京路步行街"
     passes into PG17; Day-3 Beijing "故宫" cross-city violation emits 0 `verified_block` + `stop` (#01/#24)
"""
from __future__ import annotations

import asyncio
import atexit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import uuid

from fastapi.testclient import TestClient
import psycopg
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import dev_auth  # noqa: E402
import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api.app import create_app  # noqa: E402
from cj_api.lio_v4 import (  # noqa: E402
    CommittedReceipt,
    DispatchChannel,
    DispatchDeniedError,
    DispatchPermitError,
    DispatchSnapshot,
    ExtractEnqueueRef,
    MemoryEpochState,
    ProvenanceClosure,
    ReceiptDisplayField,
    TargetMatchInventory,
)
from cj_api.lio_v4.pg_store import (  # noqa: E402
    DecisionSlotInput,
    PgV4TurnStore,
    _reset_pooled_connection,
    coerce_v4_uuid,
    load_repo_storage_registry_sha256,
    v4_trip_scope_for,
)
from cj_api.lio_v4_geo import (  # noqa: E402
    CanonicalGeoRegistry,
    OfficialExclusiveNeutralityGate,
    PlanLegSpec,
    PlanNodeSpec,
    PlanProjectionRequest,
    validate_plan_projection,
)
from cj_api.lio_v4_turns import (  # noqa: E402
    CursorStreamReconciler,
    DispatchBlockedError,
    FocusRevisionConflictError,
    MemoryScopeInactiveError,
    PermitReentrancyError,
    PermitTimeoutError,
    TerminalStateViolationError,
    TurnCreateRequest,
    TurnWireEvent,
)
from cj_api.local_account_admission_v2 import retired_for  # noqa: E402
from cj_api.local_app import AUDIENCE, ISSUER, KEY_ID, InvitedSubjects, LocalDatabase, scope_for  # noqa: E402
from cj_auth.account_revocation import AccountRevocationAccess  # noqa: E402
from cj_auth.admission import AdmissionChecker  # noqa: E402
from cj_auth.jwt_adapter import JWTConfiguration, PyJWTVerifier, StaticPublicKeys, VerificationKey  # noqa: E402
from cj_trip.confirmation import ConfirmationSigner  # noqa: E402
from cj_trip.journey import JourneyConfirm, JourneyStore  # noqa: E402
from cj_trip.journey_ops import JourneyOps  # noqa: E402
from cj_trip.postgres import Repository as TripRepository  # noqa: E402
from cj_api.journey_routes import journey_key  # noqa: E402

SUB_U = 'm4-synthetic-demo-v4int000000u'
SUB_V = 'm4-synthetic-demo-v4int000000v'
SUB_W = 'm4-synthetic-demo-v4int000000w'
SUB_N = 'm4-synthetic-demo-v4int000000n'
SUB_UNINVITED = 'm4-synthetic-demo-v4int00uninv'

USER_U = scope_for(ISSUER, SUB_U)
USER_V = scope_for(ISSUER, SUB_V)
USER_W = scope_for(ISSUER, SUB_W)
USER_N = scope_for(ISSUER, SUB_N)

TRIP_U = v4_trip_scope_for(USER_U)
TRIP_V = v4_trip_scope_for(USER_V)
TRIP_W = v4_trip_scope_for(USER_W)
TRIP_N = v4_trip_scope_for(USER_N)

J_U = 'j-' + 'a' * 32
J_V = 'j-' + 'b' * 32


def _h(text: str) -> str:
    return sha256(text.encode('utf-8')).hexdigest()


def _pg_bin() -> Path:
    explicit = os.environ.get('CJ_PG17_BINDIR') or os.environ.get('CJ_PG_BINDIR')
    if explicit:
        return Path(explicit)
    brew17 = Path('/opt/homebrew/opt/postgresql@17/bin')
    if (brew17 / 'initdb').is_file():
        return brew17
    return pg_suites.bindir()


def _parse_sse_frames(body: str) -> list[dict[str, object]]:
    frames: list[dict[str, object]] = []
    for raw_block in body.strip().split('\n\n'):
        if not raw_block.strip():
            continue
        ev_type = None
        ev_id = None
        data_obj = None
        for line in raw_block.splitlines():
            if line.startswith('event:'):
                ev_type = line.split(':', 1)[1].strip()
            elif line.startswith('id:'):
                ev_id = line.split(':', 1)[1].strip()
            elif line.startswith('data:'):
                data_obj = json.loads(line.split(':', 1)[1].strip())
        frames.append({'event': ev_type, 'id': ev_id, 'data': data_obj})
    return frames


def _main() -> None:
    os.environ['CJ_ENV'] = 'local'
    pg_bin = _pg_bin()
    migrations = migrate.load()
    versions = [m['version'] for m in migrations]
    assert {82, 83, 84}.issubset(versions) and versions[-1] >= 84, versions[-5:]
    registry_sha = sha256((ROOT / 'backend/storage-registry.json').read_bytes()).hexdigest()

    scratch = tempfile.mkdtemp(prefix='cj-v4-int-')
    atexit.register(shutil.rmtree, scratch, True)
    auth_dir = Path(scratch) / 'auth'
    dev_auth.init(auth_dir, [SUB_U, SUB_V, SUB_W, SUB_N])

    with pg_suites.cluster(
        'lio_v4_pg_integration',
        port=55945,
        role='cj_v4_int_owner',
        socket=f'/tmp/cj-v4-int-{os.getpid()}',
        pg=pg_bin,
    ) as config:
        owner = lambda: psycopg.connect(**config)

        # Verify PostgreSQL 17 engine & apply full migrations 0001..0084.
        with owner() as conn:
            conn.autocommit = True
            ver = conn.execute('SHOW server_version_num').fetchone()[0]
            assert ver.startswith('17'), f'expected PG17, got {ver}'
            migrate.up(conn, migrations, migrations[-1]['version'])

        conninfo_path = Path(scratch) / 'conninfo.json'
        conninfo_path.write_text(json.dumps(config), encoding='utf-8')
        database = LocalDatabase(conninfo_path)

        # Seed message_scope, trip_scope, demo expiry (for retired_for checks), and journeys.
        # NOTE: USER_N intentionally has NO cj_memory_scope row (Case #12)!
        # USER_U starts with memory_epoch=1; USER_V has its own journey J_V.
        future_invite = datetime.now(timezone.utc) + timedelta(days=7)
        with owner() as conn:
            for msg_sc, trip_sc, jid, init_mem in (
                (USER_U, TRIP_U, J_U, True),
                (USER_V, TRIP_V, J_V, False),
                (USER_W, TRIP_W, None, False),
                (USER_N, TRIP_N, None, False),
            ):
                conn.execute(
                    'INSERT INTO public.cj_message_scope(scope, demo_invite_expires_at, demo_session_floor) '
                    'VALUES (%s, %s, 0)',
                    (msg_sc, future_invite),
                )
                conn.execute('INSERT INTO public.cj_trip_scope(scope) VALUES (%s)', (trip_sc,))
                if jid is not None:
                    conn.execute(
                        "INSERT INTO public.cj_journey(scope, journey_id, state, origin) "
                        "VALUES (%s, %s, 'active', 'user')",
                        (trip_sc, jid),
                    )
                if init_mem:
                    conn.execute(
                        'INSERT INTO public.cj_memory_scope(scope, active, epoch) VALUES (%s, true, 1)',
                        (msg_sc,),
                    )
            # Retire USER_W via real cj_account_fence (Case #22).
            sub_w_dig = _h('v4-int-retire-w')
            conn.execute(
                'INSERT INTO public.cj_cleanup_request('
                'subject_digest, operation_id, action_id, input_digest, registry_bytes, '
                'inventory, plan_bytes, plan_digest, binding_id, phase'
                ") VALUES (%s, 'op-v4-retire-w', 'act-v4-retire-w', %s, %s, '[]'::jsonb, %s, %s, 'bind-w', 'confirmed')",
                (sub_w_dig, _h('in-w'), b'{}', b'{}', _h('{}')),
            )
            conn.execute(
                'INSERT INTO public.cj_account_fence(subject_digest, owner_digest, operation_id, namespace_digests) '
                'VALUES (%s, %s, %s, %s::jsonb)',
                (sub_w_dig, _h(USER_W), 'op-v4-retire-w', json.dumps(sorted({_h(USER_W), _h(TRIP_W)}))),
            )
            conn.commit()

        # Real AdmissionChecker (identical to cj_api/local_app.py: STRICT_V1 RS256 + InvitedSubjects + retired_for).
        keys = StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth_dir / 'public.pem').read_bytes())})
        jwt_cfg = JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0)
        access = AccountRevocationAccess(InvitedSubjects(auth_dir / 'invited.json'), retired_for(database))
        checker = AdmissionChecker(PyJWTVerifier(jwt_cfg, keys), access)

        # Real single-connection pool (min_size=1, max_size=1) as cj_m1_runtime to force connection reuse across U/V!
        runtime_cfg = dict(config, user='cj_m1_runtime')
        runtime_cfg.pop('password', None)
        shared_pool = ConnectionPool(
            kwargs=dict(runtime_cfg, autocommit=False),
            min_size=1,
            max_size=1,
            reset=_reset_pooled_connection,
            open=True,
        )
        # Separate 4-connection pool for concurrent concurrency tests (#12 & #14).
        concurrent_pool = ConnectionPool(
            kwargs=dict(runtime_cfg, autocommit=False),
            min_size=2,
            max_size=6,
            reset=_reset_pooled_connection,
            open=True,
        )
        try:
            mac_key = b'b109-pg17-integration-hmac-key32'
            # [P0-3] Default PgV4TurnStore(pool=...) MUST fail closed (require_restore_pin=True) before pin stamp!
            store = PgV4TurnStore(pool=shared_pool, mac_key=mac_key)
            assert store.expected_registry_sha256 == registry_sha == load_repo_storage_registry_sha256()
            assert store.check_restore_fence_ready() is False
            try:
                store.set_expected_registry_sha256(None)  # type: ignore[arg-type]
            except ValueError:
                pass
            else:
                raise AssertionError('set_expected_registry_sha256(None) MUST raise ValueError')
            concurrent_store = PgV4TurnStore(pool=concurrent_pool, mac_key=mac_key)

            # Mount real FastAPI app via cj_api.app.create_app(...) with real AdmissionChecker.
            app = create_app(_v4_turns_engine=store, _v4_turns_auth_checker=checker)
            client = TestClient(app)

            def auth_hdr(sub: str, extra: dict[str, str] | None = None) -> dict[str, str]:
                h = {'Authorization': 'Bearer ' + dev_auth.token(auth_dir, sub, 300)}
                if extra:
                    h.update(extra)
                return h

            # ---------------------------------------------------------------- 0. Case #23 [P0-3] Default Fail-Closed Restore Pin Gate
            r_unpinned = client.post(
                '/v2/turns',
                json={
                    'request_id': 'req-23-default-closed',
                    'episode_id': 'ep_unpinned_23',
                    'journey_id': J_U,
                    'mode': 'preview',
                    'view': {'device_alias': 'ios-u-23', 'view_id': 'home', 'revision': 1},
                    'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                    'memory_epoch': 1,
                    'locale': 'zh',
                    'input_ref': 'msg-23',
                },
                headers=auth_hdr(SUB_U),
            )
            assert r_unpinned.status_code == 503 and r_unpinned.json()['error']['code'] == 'SERVICE_FAIL_CLOSED', r_unpinned.text
            # Stamp live deployment_instance + registry_sha into cj_v4_restore_fence_pin -> gate opens!
            with owner() as conn:
                live_inst = conn.execute('SELECT instance FROM cj.deployment_identity WHERE singleton').fetchone()[0]
                conn.execute(
                    'INSERT INTO public.cj_v4_restore_fence_pin('
                    'singleton, deployment_instance, registry_sha256, schema_version, required_fence_tables'
                    ") VALUES (true, %s, %s, 84, ARRAY['cj_account_fence','cj_memory_erasure_fence','cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root'])",
                    (live_inst, registry_sha),
                )
                conn.commit()
            assert store.check_restore_fence_ready() is True
            print('PASS 0: [P0-3] Case #23 default fail-closed restore pin (503 before stamp, None rejected, open after stamp) OK')

            # ---------------------------------------------------------------- 1. Auth & /v1/* Zero Regression & [P1-1]/[P2-3] Wire Guards
            probe = client.get('/v1/probe')
            assert probe.status_code == 200 and probe.headers['cache-control'] == 'no-store', probe.text
            assert client.post('/v1/messages', content=b'{}', headers=auth_hdr(SUB_U)).status_code == 503

            base_body = {
                'request_id': 'req-e2e-u-1',
                'episode_id': 'ep_a1b2c3d4e5f67890',
                'journey_id': J_U,
                'mode': 'preview',
                'view': {'device_alias': 'ios-u-1', 'view_id': 'lio-home', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                'focus_refs': {'subject': 'pl_gz_beijinglu', 'pace': 'relaxed'},
                'memory_epoch': 1,
                'locale': 'de',
                'input_ref': 'msg-u-1',
            }
            # Missing token & spoofed X-CJ-Account-Scope MUST be 401!
            assert client.post('/v2/turns', json=base_body).status_code == 401
            assert client.post(
                '/v2/turns',
                json=base_body,
                headers={'X-CJ-Account-Scope': USER_U},
            ).status_code == 401
            assert client.post(
                '/v2/turns',
                json=base_body,
                headers={'Authorization': 'Bearer invalid.jwt.token', 'X-CJ-Account-Scope': USER_U},
            ).status_code == 401
            # Uninvited & retired accounts MUST be 403!
            assert client.post('/v2/turns', json=base_body, headers=auth_hdr(SUB_UNINVITED)).status_code == 403
            assert client.post('/v2/turns', json=base_body, headers=auth_hdr(SUB_W)).status_code == 403
            # [P1-1] 17 legs -> 422; revision=0 -> 422; [P2-3] duplicate Content-Encoding -> 415!
            assert client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-17-legs', legs=[{'leg_no': i, 'city_key': 'CN_440100'} for i in range(1, 18)]),
                headers=auth_hdr(SUB_U),
            ).status_code == 422
            assert client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-rev-zero', view={'device_alias': 'ios-u-1', 'view_id': 'lio-home', 'revision': 0}),
                headers=auth_hdr(SUB_U),
            ).status_code == 422
            r_dup_enc = client.post(
                '/v2/turns',
                content=json.dumps(dict(base_body, request_id='req-dup-enc')).encode('utf-8'),
                headers=[
                    ('Authorization', 'Bearer ' + dev_auth.token(auth_dir, SUB_U, 300)),
                    ('Content-Type', 'application/json'),
                    ('Content-Encoding', 'identity'),
                    ('Content-Encoding', 'gzip'),
                ],
            )
            assert r_dup_enc.status_code == 415 and r_dup_enc.json()['error']['code'] == 'UNSUPPORTED_MEDIA_TYPE'
            print('PASS 1: FastAPI real AdmissionChecker auth, /v1/probe, [P1-1] 422 legs/rev0 & [P2-3] dup Content-Encoding 415 OK')

            # ---------------------------------------------------------------- 2. Full /v2/turns -> PG17 -> SSE -> Resume -> 410 -> /snapshot
            r_create = client.post('/v2/turns', json=base_body, headers=auth_hdr(SUB_U))
            assert r_create.status_code == 200, r_create.text
            d_create = r_create.json()
            assert d_create['idempotent_replay'] is False
            assert d_create['episode_id'] == 'ep_a1b2c3d4e5f67890'
            assert d_create['focus_applied'] is True
            assert d_create['routed_to_origin_task'] is False
            assert d_create['active_view_revision'] == 1
            assert d_create['memory_epoch'] == 1
            turn_u1 = d_create['turn_id']
            uuid.UUID(turn_u1)  # real PG uuid

            # [P1-1]/[P2-2] Brand-new PgV4TurnStore instance restores exact opaque episode_id AND 8-locale 'de' from PG!
            fresh_store = PgV4TurnStore(pool=shared_pool, mac_key=mac_key)
            fresh_binding = fresh_store.get_binding(USER_U, turn_u1)
            assert fresh_binding.episode_id == 'ep_a1b2c3d4e5f67890', fresh_binding
            assert fresh_binding.locale == 'de', fresh_binding
            fresh_focus = fresh_store.active_focus(USER_U, 'ios-u-1', 'lio-home')
            assert fresh_focus is not None and fresh_focus.eid == 'ep_a1b2c3d4e5f67890'
            r_replay_create = client.post('/v2/turns', json=base_body, headers=auth_hdr(SUB_U))
            assert r_replay_create.status_code == 200
            assert r_replay_create.json()['idempotent_replay'] is True
            assert r_replay_create.json()['episode_id'] == 'ep_a1b2c3d4e5f67890'

            # Verify rows physically landed in 0082 tables under TRIP_U.
            with owner() as conn:
                assert conn.execute(
                    'SELECT count(*) FROM public.cj_dialogue_episode WHERE scope=%s AND eid=%s',
                    (TRIP_U, coerce_v4_uuid(base_body['episode_id'])),
                ).fetchone() == (1,)
                assert conn.execute(
                    'SELECT revision, memory_epoch FROM public.cj_focus_frame WHERE scope=%s AND fid=%s',
                    (TRIP_U, uuid.UUID(d_create['focus_frame_id'])),
                ).fetchone() == (1, 1)
                mac_len = conn.execute(
                    'SELECT octet_length(request_mac) FROM public.cj_turn_binding WHERE scope=%s AND turn_id=%s',
                    (TRIP_U, uuid.UUID(turn_u1)),
                ).fetchone()
                assert mac_len == (32,), mac_len

            # Emit events: status (no T_useful), 2 verified blocks, 1 receipt, 1 end; verify single-terminal PG refusal!
            store.append_event(USER_U, turn_u1, 'status', {'label': 'Checking places'})
            replay_status = client.get(f'/v2/turns/{turn_u1}/events?after_seq=0', headers=auth_hdr(SUB_U))
            assert replay_status.status_code == 200
            assert replay_status.json()['timing']['t_useful_ms'] is None
            assert replay_status.json()['timing']['has_useful_output'] is False

            root_clean_1 = uuid.uuid4()
            root_clean_2 = uuid.uuid4()
            store.append_event(USER_U, turn_u1, 'verified_block', {'text': '北京路步行街'}, item_root_ids=(root_clean_1,))
            store.append_event(USER_U, turn_u1, 'verified_block', {'text': '沙面岛'}, item_root_ids=(root_clean_2,))
            store.append_event(
                USER_U,
                turn_u1,
                'receipt',
                {
                    'action_id': 'act-u1-ok',
                    'outcome': 'SAVED',
                    'journey_id': J_U,
                    'journey_version': 8,
                    'basis_id': 'basis-u1',
                },
                item_root_ids=(root_clean_2,),
            )
            store.append_event(USER_U, turn_u1, 'end', {'outcome': 'done'})

            # Single-terminal enforcement on PG17!
            try:
                store.append_event(USER_U, turn_u1, 'stop', {'outcome': 'dup'})
            except TerminalStateViolationError:
                pass
            else:
                raise AssertionError('expected TerminalStateViolationError on duplicate terminal')

            # [P1-1] Invalid Last-Event-ID MUST fail 400 even when ?after_seq=0 is provided;
            # valid Last-Event-ID + ?after_seq takes max(after_seq, Last-Event-ID)!
            r_bad_last = client.get(
                f'/v2/turns/{turn_u1}/events?after_seq=0',
                headers=auth_hdr(SUB_U, {'Last-Event-ID': 'not-a-cursor'}),
            )
            assert r_bad_last.status_code == 400 and r_bad_last.json()['error']['code'] == 'INVALID_CURSOR'
            r_max_cursor = client.get(
                f'/v2/turns/{turn_u1}/events?after_seq=1',
                headers=auth_hdr(SUB_U, {'Last-Event-ID': 'seq:3'}),
            )
            assert r_max_cursor.status_code == 200
            assert r_max_cursor.json()['after_seq'] == 3
            assert [e['seq'] for e in r_max_cursor.json()['events']] == [4, 5]

            # Real SSE streaming with X-Accel-Buffering: no & Cache-Control: no-store, no-transform!
            r_sse_all = client.get(
                f'/v2/turns/{turn_u1}/events?after_seq=0',
                headers=auth_hdr(SUB_U, {'Accept': 'text/event-stream'}),
            )
            assert r_sse_all.status_code == 200
            assert r_sse_all.headers['content-type'].startswith('text/event-stream')
            assert r_sse_all.headers['x-accel-buffering'] == 'no'
            assert 'no-store' in r_sse_all.headers['cache-control']
            assert 'no-transform' in r_sse_all.headers['cache-control']
            frames_all = _parse_sse_frames(r_sse_all.text)
            assert [f['id'] for f in frames_all] == ['seq:1', 'seq:2', 'seq:3', 'seq:4', 'seq:5'], frames_all

            # Last-Event-ID resume & out-of-order CursorStreamReconciler (1,2,2,4 -> resume after 2 -> 3,4,5)
            wire_all = [TurnWireEvent.model_validate(f['data']) for f in frames_all]
            reconciler = CursorStreamReconciler()
            assert [e.seq for e in reconciler.ingest(wire_all[0])] == [1]
            assert [e.seq for e in reconciler.ingest(wire_all[1])] == [2]
            assert reconciler.ingest(wire_all[1]) == []
            assert reconciler.ingest(wire_all[3]) == []
            assert reconciler.resume_after_seq == 2

            r_sse_resume = client.get(
                f'/v2/turns/{turn_u1}/events',
                headers=auth_hdr(SUB_U, {'Accept': 'text/event-stream', 'Last-Event-ID': f'seq:{reconciler.resume_after_seq}'}),
            )
            assert r_sse_resume.status_code == 200
            resumed_frames = _parse_sse_frames(r_sse_resume.text)
            assert [f['id'] for f in resumed_frames] == ['seq:3', 'seq:4', 'seq:5']
            for fr in resumed_frames:
                reconciler.ingest(TurnWireEvent.model_validate(fr['data']))
            assert [e.seq for e in reconciler.applied_events] == [1, 2, 3, 4, 5]

            # Real DB-clock 410 Gone cursor expiry (short binding TTL) + memory_epoch + /snapshot recovery & min_retained_seq!
            short_req = store.create_turn(
                USER_U,
                TurnCreateRequest(
                    request_id='req-u-short-cursor',
                    episode_id=base_body['episode_id'],
                    journey_id=J_U,
                    mode='preview',
                    view={'device_alias': 'ios-u-short', 'view_id': 'v-short', 'revision': 1},
                    legs=[{'leg_no': 1, 'city_key': 'CN_440100'}],
                    memory_epoch=1,
                    locale='zh',
                    input_ref='in-short',
                ),
                cursor_ttl=timedelta(milliseconds=80),
            )
            store.append_event(
                USER_U,
                short_req.turn_id,
                'receipt',
                {'action_id': 'act-short-410', 'outcome': 'SAVED', 'journey_id': J_U, 'journey_version': 8},
                payload_ttl=timedelta(hours=1),
            )
            store.append_event(USER_U, short_req.turn_id, 'end', {'outcome': 'done'}, payload_ttl=timedelta(hours=1))
            time.sleep(0.15)
            r_410_db = client.get(f'/v2/turns/{short_req.turn_id}/events?after_seq=0', headers=auth_hdr(SUB_U))
            assert r_410_db.status_code == 410, r_410_db.text
            assert r_410_db.json()['error']['code'] == 'CURSOR_EXPIRED'
            assert r_410_db.json()['error']['memory_epoch'] == 1
            snap_url = r_410_db.json()['error']['snapshot_url']
            r_snap_db = client.get(f'{snap_url}?action_id=act-short-410', headers=auth_hdr(SUB_U))
            assert r_snap_db.status_code == 200, r_snap_db.text
            snap_data = r_snap_db.json()
            assert snap_data['episode_id'] == 'ep_a1b2c3d4e5f67890'
            assert snap_data['min_retained_seq'] == 1
            assert [e['seq'] for e in snap_data['events']] == [1, 2]
            assert snap_data['action_reconciliation']['found'] is True
            assert snap_data['action_reconciliation']['outcome'] == 'SAVED'
            print('PASS 2: /v2/turns -> PG17 -> SSE + Last-Event-ID + DB-clock 410(memory_epoch) + /snapshot(min_retained_seq, opaque ep) OK')

            # ---------------------------------------------------------------- 3. Case #22 Cross-Account U vs V + 1-Conn Pool Reuse
            # On the EXACT same 1-connection pool (just used by U!):
            # (a) V sends X-CJ-Account-Scope: USER_U alongside V's real JWT -> STILL scoped to V -> uniform 404!
            r_v_ev = client.get(
                f'/v2/turns/{turn_u1}/events?after_seq=0',
                headers=auth_hdr(SUB_V, {'X-CJ-Account-Scope': USER_U}),
            )
            r_none_ev = client.get(
                f'/v2/turns/{uuid.uuid4()}/events?after_seq=0',
                headers=auth_hdr(SUB_V),
            )
            r_bad_ev = client.get(
                '/v2/turns/not-even-a-uuid/events?after_seq=0',
                headers=auth_hdr(SUB_V),
            )
            assert r_v_ev.status_code == 404 and r_v_ev.json() == r_none_ev.json() == r_bad_ev.json()

            r_v_snap = client.get(
                f'/v2/turns/{turn_u1}/snapshot',
                headers=auth_hdr(SUB_V, {'X-CJ-Account-Scope': USER_U}),
            )
            r_none_snap = client.get(f'/v2/turns/{uuid.uuid4()}/snapshot', headers=auth_hdr(SUB_V))
            assert r_v_snap.status_code == 404 and r_v_snap.json() == r_none_snap.json()

            # (b) V trying to create an edit turn pointing to U's journey J_U (new AND existing V episode!) -> 403!
            v_existing_ep = str(uuid.uuid4())
            r_v_ok = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-v-own-ep',
                    episode_id=v_existing_ep,
                    journey_id=None,
                    mode='preview',
                    view={'device_alias': 'ios-v', 'view_id': 'home-v', 'revision': 1},
                    memory_epoch=None,
                ),
                headers=auth_hdr(SUB_V),
            )
            assert r_v_ok.status_code == 200, r_v_ok.text
            for req_id, ep_id in (('req-v-steal-j-new', str(uuid.uuid4())), ('req-v-steal-j-existing', v_existing_ep)):
                r_v_cross_j = client.post(
                    '/v2/turns',
                    json=dict(
                        base_body,
                        request_id=req_id,
                        episode_id=ep_id,
                        journey_id=J_U,
                        mode='edit',
                        view={'device_alias': 'ios-v', 'view_id': 'home-v', 'revision': 2},
                        memory_epoch=None,
                    ),
                    headers=auth_hdr(SUB_V),
                )
                assert r_v_cross_j.status_code == 403, (req_id, r_v_cross_j.status_code, r_v_cross_j.text)

            # (c) Verify pooled connection has ZERO GUC residue when checked out directly!
            with shared_pool.connection() as raw_conn:
                gucs = raw_conn.execute(
                    "SELECT nullif(current_setting('cj.message_scope', true), ''), "
                    "       nullif(current_setting('cj.trip_scope', true), ''), "
                    '       (SELECT count(*) FROM public.cj_turn_binding), '
                    '       (SELECT count(*) FROM public.cj_focus_frame), '
                    '       (SELECT count(*) FROM public.cj_decision_slot)'
                ).fetchone()
                raw_conn.rollback()
                assert gucs == (None, None, 0, 0, 0), f'pool leaked GUC or RLS rows: {gucs}'

            # (d) Real PG17 cross-account jc1. confirmation token rejected by JourneyOps (Case #22)!
            signer = ConfirmationSigner(b'b109-jc1-confirmation-key-32byte')
            j_key = journey_key(signer)
            ops_u = JourneyOps(
                JourneyStore(TripRepository(
                    lambda: database.connect(USER_U),
                    TRIP_U,
                    confirm=JourneyConfirm(signer),
                    structured=True,
                    calendar=True,
                    rich=True,
                )),
                key=j_key,
            )
            ops_v = JourneyOps(
                JourneyStore(TripRepository(
                    lambda: database.connect(USER_V),
                    TRIP_V,
                    confirm=JourneyConfirm(signer),
                    structured=True,
                    calendar=True,
                    rich=True,
                )),
                key=j_key,
            )
            prop_u = ops_u.propose(
                run_id='run-u-22',
                n=1,
                ops=[{'op': 'wish_add', 'text': '北京路步行街'}],
                message_scope=USER_U,
            )
            assert prop_u.state == 'proposed' and prop_u.proposal_ref is not None, prop_u
            conf_u = ops_u.confirmation(J_U, prop_u.proposal_ref)
            assert conf_u.confirmation.startswith('jc1.'), conf_u
            # V tries to accept U's real jc1. token against U's journey -> refused (not_saved) & U untouched!
            v_steal = ops_v.accept({
                'client_action_id': 'app-v-steal-jc1',
                'journey_id': J_U,
                'proposal_ref': prop_u.proposal_ref,
                'op_ids': [0],
                'confirmation': conf_u.confirmation,
            })
            assert v_steal.state == 'not_saved', v_steal

            # (e) Dirty pooled connections (cj.message_scope, cj.needs_scope, cj.cleanup_scope) caught, closed, fail-closed!
            for dirty_guc in ('cj.message_scope', 'cj.needs_scope', 'cj.cleanup_scope'):
                dirty_conn = psycopg.connect(**dict(runtime_cfg, autocommit=False))
                dirty_conn.execute('SELECT set_config(%s, %s, false)', (dirty_guc, USER_U))
                dirty_conn.commit()
                dirty_store = PgV4TurnStore(connect_fn=lambda c=dirty_conn: c, mac_key=mac_key)
                dirty_app = create_app(_v4_turns_engine=dirty_store, _v4_turns_auth_checker=checker)
                r_dirty = TestClient(dirty_app).get(f'/v2/turns/{turn_u1}/events?after_seq=0', headers=auth_hdr(SUB_V))
                assert r_dirty.status_code == 503 and r_dirty.json()['error']['code'] == 'SCOPE_BINDING_FAILED', (dirty_guc, r_dirty.text)
                assert dirty_conn.closed is True, dirty_guc

            # (f) PgV4TurnStore(database=LocalDatabase) also works with host-instrumented cj_m1_runtime connections!
            db_store = PgV4TurnStore(database=database, mac_key=mac_key)
            assert db_store.get_binding(USER_U, turn_u1).turn_id == turn_u1
            print('PASS 3: Case #22 cross-account U/V, 1-conn pool hygiene, [P2-2] dirty-conn close, LocalDatabase, 404 & jc1 OK')

            # ---------------------------------------------------------------- 4. Case #12 Empty cj_memory_scope Barrier (NULL != 0)
            with owner() as conn:
                assert conn.execute(
                    'SELECT count(*) FROM public.cj_memory_scope WHERE scope=%s', (USER_N,)
                ).fetchone() == (0,)

            # New account N creates a turn with memory_epoch=None -> PG stores SQL NULL (NOT 0!)
            r_n_turn = client.post(
                '/v2/turns',
                json={
                    'request_id': 'req-n-null-epoch',
                    'episode_id': str(uuid.uuid4()),
                    'journey_id': None,
                    'mode': 'preview',
                    'view': {'device_alias': 'ios-n', 'view_id': 'home', 'revision': 1},
                    'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                    'memory_epoch': None,
                    'locale': 'zh',
                    'input_ref': 'msg-n-1',
                },
                headers=auth_hdr(SUB_N),
            )
            assert r_n_turn.status_code == 200, r_n_turn.text
            assert r_n_turn.json()['memory_epoch'] is None
            fid_n = uuid.UUID(r_n_turn.json()['focus_frame_id'])
            with owner() as conn:
                assert conn.execute(
                    'SELECT memory_epoch IS NULL, memory_epoch IS DISTINCT FROM 0 '
                    'FROM public.cj_focus_frame WHERE scope=%s AND fid=%s',
                    (TRIP_N, fid_n),
                ).fetchone() == (True, True)
                # Still NO cj_memory_scope row created by reading/creating turn!
                assert conn.execute(
                    'SELECT count(*) FROM public.cj_memory_scope WHERE scope=%s', (USER_N,)
                ).fetchone() == (0,)

            # Concurrency proof: Thread A holds FOR KEY SHARE on cj_message_scope via read_memory_epoch;
            # Thread B attempts ensure_memory_scope (FOR UPDATE on cj_message_scope) and MUST BLOCK until A releases!
            a_holding = threading.Event()
            a_release = threading.Event()
            b_started = threading.Event()
            b_done = threading.Event()
            b_state: dict[str, object] = {}

            def _reader_a():
                st = concurrent_store.read_memory_epoch(
                    USER_N,
                    on_barrier_held=lambda _s: (a_holding.set(), a_release.wait(5)),
                )
                b_state['a_observed'] = st

            def _writer_b():
                b_started.set()
                b_state['b_created'] = concurrent_store.ensure_memory_scope(USER_N, initial_epoch=1)
                b_done.set()

            ta = threading.Thread(target=_reader_a)
            tb = threading.Thread(target=_writer_b)
            ta.start()
            assert a_holding.wait(5)
            tb.start()
            assert b_started.wait(5)
            assert not b_done.wait(0.2), 'Case #12 broken: empty-row writer did NOT serialize behind message_scope barrier!'
            a_release.set()
            ta.join(5)
            tb.join(5)
            assert b_done.is_set()
            assert b_state['a_observed'] == MemoryEpochState.uninitialized()
            assert b_state['b_created'] == MemoryEpochState(epoch=1, initialized=True, active=True)

            # Stale dispatch captured when memory_epoch=None MUST now be blocked because DB is epoch=1!
            stale_snap = DispatchSnapshot(
                dispatch_id='disp-n-stale-null',
                account_scope=USER_N,
                principal_id=SUB_N,
                memory_epoch=None,
                provenance=ProvenanceClosure.complete(item_root_ids=(str(uuid.uuid4()),)),
            )
            try:
                with concurrent_store.shared_dispatch_permit(USER_N, DispatchChannel.LLM_REQUEST, snapshot=stale_snap):
                    raise AssertionError('stale NULL-epoch dispatch should have been denied after init to epoch=1')
            except DispatchDeniedError as exc:
                assert exc.reason == 'memory_epoch_mismatch', exc.reason
            print('PASS 4: Case #12 empty cj_memory_scope barrier (NULL != 0, concurrent serialization & stale block) OK')

            # ---------------------------------------------------------------- 5. Cases #07/#08/#09/#10/#11/#19/#28
            # Mixed privacy command + cj_v4_revoked_root + rank_root_ids + provenance_complete=false +
            # short-lived dispatch permit + post-revocation SAVED receipt redaction!
            list_l7 = uuid.uuid4()
            root_a = uuid.uuid4()
            root_b = uuid.uuid4()
            root_divorce = uuid.uuid4()
            root_hotel = uuid.uuid4()
            root_quiet = uuid.uuid4()

            store.put_decision_slots(
                USER_U,
                list_l7,
                [
                    DecisionSlotInput(1, {'venue': 'A', 'label': '瑰丽旁餐厅A'}, [root_a, root_divorce], [], True),
                    DecisionSlotInput(2, {'venue': 'B', 'label': '独立安静小馆B'}, [root_b], [root_quiet], True),
                    DecisionSlotInput(3, {'venue': 'B_ranked', 'label': '按瑰丽排序B'}, [root_b], [root_hotel], True),
                    DecisionSlotInput(4, {'venue': 'Overflow_1001'}, [root_b], [], False),
                ],
            )
            # Cross-tenant V cannot see U's list_l7 via RLS!
            assert store.list_decision_slots(USER_V, list_l7) == []
            before_slots = store.list_decision_slots(USER_U, list_l7)
            assert [(s.ordinal, s.visible, s.tombstone) for s in before_slots] == [
                (1, True, False),
                (2, True, False),
                (3, True, False),
                (4, False, True),  # Case #10: provenance_complete=false fail-closed immediately!
            ]

            # Create a turn for U with sensitive blocks, independent B, rank-dependent B, incomplete block, and SAVED receipt (#28).
            r_priv_turn = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-u-privacy-e2e',
                    episode_id=str(uuid.uuid4()),
                    view={'device_alias': 'ios-u-priv', 'view_id': 'lio-priv', 'revision': 1},
                    memory_epoch=1,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_priv_turn.status_code == 200
            tid_priv = r_priv_turn.json()['turn_id']
            store.append_event(USER_U, tid_priv, 'status', {'step': 'searching'})
            store.append_event(USER_U, tid_priv, 'verified_block', {'text': '离婚后住瑰丽酒店 nearby A'}, item_root_ids=(root_a, root_divorce))
            store.append_event(USER_U, tid_priv, 'verified_block', {'text': '独立安静餐厅 B'}, item_root_ids=(root_b,), rank_root_ids=(root_quiet,))
            store.append_event(USER_U, tid_priv, 'verified_block', {'text': '瑰丽酒店圆心排序 B'}, item_root_ids=(root_b,), rank_root_ids=(root_hotel,))
            store.append_event(USER_U, tid_priv, 'verified_block', {'text': 'chain-1001-overflow'}, item_root_ids=(root_b,), provenance_complete=False)
            store.append_event(
                USER_U,
                tid_priv,
                'receipt',
                {
                    'action_id': 'act-28-pg',
                    'outcome': 'SAVED',
                    'journey_id': J_U,
                    'journey_version': 8,
                    'basis_id': 'basis-28-pg',
                    'display_summary': '已保存到 12月27日晚餐（瑰丽酒店 Rosewood 附近）',
                },
                item_root_ids=(root_hotel,),
                provenance_complete=True,
            )
            store.append_event(USER_U, tid_priv, 'end', {'outcome': 'done'})

            # Build authoritative inventory mapping targets to real UUID roots (divorce = source-only; Rosewood = memory item).
            inventory = TargetMatchInventory(
                memory_items_by_target={'瑰丽酒店': ('mem-rosewood-1',)},
                source_roots_by_target={
                    '离婚': (str(root_divorce),),
                    '瑰丽酒店': (str(root_hotel),),
                },
            )
            # Capture pre-revocation snapshots at epoch=1 (Case #11: paused in-flight old stream + extraction!).
            old_llm_snap = DispatchSnapshot(
                dispatch_id='disp-u-old-llm',
                account_scope=USER_U,
                principal_id=SUB_U,
                memory_epoch=1,
                provenance=ProvenanceClosure.complete(item_root_ids=(str(root_hotel),)),
            )
            old_extract_ref = ExtractEnqueueRef(
                account_scope=USER_U,
                run_id='run-u-old',
                message_id='msg-u-old',
                source_handle=str(root_divorce),
                source_version=1,
                memory_epoch=1,
                item_root_ids=(str(root_divorce),),
            )
            old_extract_snap = DispatchSnapshot(
                dispatch_id='disp-u-old-extract',
                account_scope=USER_U,
                principal_id=SUB_U,
                memory_epoch=1,
                provenance=ProvenanceClosure.complete(item_root_ids=(str(root_divorce),)),
                requires_consent=True,
            )

            # Execute mixed privacy command -> same PG tx writes cj_v4_revoked_root + bumps epoch 1 -> 2!
            split_res, rev_res = store.execute_mixed_privacy_turn(
                USER_U,
                '忘掉离婚和瑰丽酒店，顺便改到第二家',
                turn_id=tid_priv,
                locale='zh',
                inventory=inventory,
            )
            assert split_res.has_privacy_command is True
            assert rev_res is not None
            assert rev_res.new_memory_epoch_state.epoch == 2
            assert rev_res.residual_intent is not None
            assert '改到第二家' in rev_res.residual_intent.clean_text
            assert rev_res.residual_intent.required_min_epoch == 2
            for forbidden in ('离婚', '瑰丽', 'rosewood', 'divorce'):
                assert forbidden not in rev_res.residual_intent.clean_text.casefold()
                assert forbidden not in rev_res.honest_confirmation.casefold()

            # Verify PG17 physical state: cj_v4_revoked_root has BOTH roots at revoked_epoch=2 & cj_memory_scope.epoch=2!
            with owner() as conn:
                mem_ep = conn.execute('SELECT epoch FROM public.cj_memory_scope WHERE scope=%s', (USER_U,)).fetchone()
                assert mem_ep == (2,), mem_ep
                revoked_db = {
                    (r[0], r[1], r[2])
                    for r in conn.execute(
                        'SELECT root_id, reason, revoked_epoch FROM public.cj_v4_revoked_root WHERE scope=%s',
                        (TRIP_U,),
                    ).fetchall()
                }
                assert (root_divorce, 'stop_source', 2) in revoked_db, revoked_db
                assert (root_hotel, 'memory_erasure', 2) in revoked_db, revoked_db

            # Release paused old-epoch LLM stream & memory.extract -> BOTH BLOCKED by DispatchPermitGate (#11)!
            try:
                with store.shared_dispatch_permit(USER_U, DispatchChannel.LLM_REQUEST, snapshot=old_llm_snap):
                    raise AssertionError('old epoch LLM stream should be blocked')
            except DispatchDeniedError as exc:
                assert exc.reason == 'memory_epoch_mismatch', exc.reason

            enqueued_writes: list[object] = []
            try:
                store.enqueue_memory_extraction(
                    old_extract_ref,
                    snapshot=old_extract_snap,
                    enqueue_fn=enqueued_writes.append,
                )
            except DispatchDeniedError as exc:
                assert exc.reason == 'source_handle_denied', exc.reason
            else:
                raise AssertionError('revoked-source extraction should be denied')

            # Unrevoked source handle from stale epoch=1 is ALSO blocked by memory_epoch_mismatch (#11)!
            stale_epoch_extract_ref = ExtractEnqueueRef(
                account_scope=USER_U,
                run_id='run-u-old-ep',
                message_id='msg-u-old-ep',
                source_handle=str(root_b),
                source_version=1,
                memory_epoch=1,
                item_root_ids=(str(root_b),),
            )
            stale_epoch_extract_snap = DispatchSnapshot(
                dispatch_id='disp-u-old-extract-ep',
                account_scope=USER_U,
                principal_id=SUB_U,
                memory_epoch=1,
                provenance=ProvenanceClosure.complete(item_root_ids=(str(root_b),)),
                requires_consent=True,
            )
            try:
                store.enqueue_memory_extraction(
                    stale_epoch_extract_ref,
                    snapshot=stale_epoch_extract_snap,
                    enqueue_fn=enqueued_writes.append,
                )
            except DispatchDeniedError as exc:
                assert exc.reason == 'memory_epoch_mismatch', exc.reason
            else:
                raise AssertionError('stale-epoch extraction should be denied')
            assert enqueued_writes == []

            # Also verify 0044 cj_memory_erasure_fence alone blocks outbound shared_dispatch_permit!
            root_0044_only = uuid.uuid4()
            with owner() as conn:
                conn.execute(
                    "INSERT INTO public.cj_memory_erasure_fence(scope_digest, kind, reference_sha256) "
                    "VALUES (%s, 'item', %s)",
                    (_h(USER_U), _h(str(root_0044_only))),
                )
                conn.commit()
            snap_0044 = DispatchSnapshot(
                dispatch_id='disp-u-0044-fenced',
                account_scope=USER_U,
                principal_id=SUB_U,
                memory_epoch=2,
                provenance=ProvenanceClosure.complete(item_root_ids=(str(root_0044_only),)),
            )
            try:
                with store.shared_dispatch_permit(USER_U, DispatchChannel.TOOL_CALL, snapshot=snap_0044):
                    raise AssertionError('0044-fenced root should be denied on outbound tool call')
            except DispatchDeniedError as exc:
                assert exc.reason == 'item_root_denied', exc.reason

            # Late stale writer trying to insert a new slot or event referencing revoked root -> BLOCKED!
            try:
                store.put_decision_slots(
                    USER_U,
                    uuid.uuid4(),
                    [DecisionSlotInput(1, {'late': 'rosewood'}, [root_hotel], [], True)],
                )
            except DispatchBlockedError:
                pass
            else:
                raise AssertionError('late writer with revoked root should be refused by PG 0083 trigger')

            # Verify L7 decision slots after revocation (#07/#08/#09/#10):
            # Slot 1 tombstoned, Slot 2 stays ordinal=2 (independent B intact!), Slot 3 rank-invalidated, Slot 4 incomplete!
            after_slots = store.list_decision_slots(USER_U, list_l7)
            assert [(s.ordinal, s.visible, s.tombstone, s.payload) for s in after_slots] == [
                (1, False, True, None),
                (2, True, False, {'venue': 'B', 'label': '独立安静小馆B'}),
                (3, False, True, None),
                (4, False, True, None),
            ], after_slots
            assert store.get_decision_slot(USER_U, list_l7, 2).payload == {'venue': 'B', 'label': '独立安静小馆B'}

            # Verify HTTP replay (BOTH JSON & SSE) and /snapshot?action_id=act-28-pg (#07/#09/#10/#28)!
            r_priv_json = client.get(f'/v2/turns/{tid_priv}/events?after_seq=0', headers=auth_hdr(SUB_U))
            r_priv_sse = client.get(
                f'/v2/turns/{tid_priv}/events?after_seq=0',
                headers=auth_hdr(SUB_U, {'Accept': 'text/event-stream'}),
            )
            r_priv_snap = client.get(
                f'/v2/turns/{tid_priv}/snapshot?action_id=act-28-pg',
                headers=auth_hdr(SUB_U),
            )
            assert r_priv_json.status_code == 200 and r_priv_sse.status_code == 200 and r_priv_snap.status_code == 200
            for raw_text in (r_priv_json.text, r_priv_sse.text, r_priv_snap.text):
                lower = raw_text.casefold()
                for forbidden in ('离婚', '瑰丽', 'rosewood', 'divorce', 'chain-1001-overflow'):
                    assert forbidden not in lower, f'privacy leak {forbidden!r} in response!'

            evs_by_seq = {ev['seq']: ev for ev in r_priv_json.json()['events']}
            assert evs_by_seq[2]['tombstone'] is True and evs_by_seq[2]['payload'] is None
            assert evs_by_seq[3]['tombstone'] is False and evs_by_seq[3]['payload'] == {'text': '独立安静餐厅 B'}
            assert evs_by_seq[4]['tombstone'] is True and evs_by_seq[4]['payload'] is None
            assert evs_by_seq[5]['tombstone'] is True and evs_by_seq[5]['payload'] is None
            # Case #28: SAVED receipt preserved truthfully with redacted display!
            rcpt_ev = evs_by_seq[6]
            assert rcpt_ev['tombstone'] is False and rcpt_ev['redacted'] is True
            assert rcpt_ev['payload']['outcome'] == 'SAVED'
            assert rcpt_ev['payload']['action_id'] == 'act-28-pg'
            assert rcpt_ev['payload']['journey_version'] == 8
            assert rcpt_ev['payload']['display_redacted'] is True

            snap_priv = r_priv_snap.json()
            assert snap_priv['memory_epoch'] == 2
            assert snap_priv['action_reconciliation']['found'] is True
            assert snap_priv['action_reconciliation']['outcome'] == 'SAVED'
            assert snap_priv['action_reconciliation']['redacted'] is True

            # Also verify structured CommittedReceipt projection via store.dispatch_committed_receipt (#28)
            proj_rcpt = store.dispatch_committed_receipt(
                USER_U,
                SUB_U,
                DispatchChannel.SSE_REPLAY,
                CommittedReceipt(
                    action_id='act-28-struct',
                    status='SAVED',
                    trip_version=8,
                    basis_id='basis-28-struct',
                    display_fields=(
                        ReceiptDisplayField(
                            key='date',
                            text='12月27日晚餐',
                            provenance=ProvenanceClosure.complete(item_root_ids=(str(root_b),)),
                        ),
                        ReceiptDisplayField(
                            key='note',
                            text='靠近瑰丽酒店 Rosewood',
                            provenance=ProvenanceClosure.complete(item_root_ids=(str(root_hotel),)),
                        ),
                    ),
                ),
            )
            assert proj_rcpt.status == 'SAVED' and proj_rcpt.any_redacted is True
            assert proj_rcpt.field_map()['date'] == '12月27日晚餐'
            assert '瑰丽' not in proj_rcpt.field_map()['note'] and 'Rosewood' not in proj_rcpt.field_map()['note']

            # [P0-1] Dual-hash 0044 check for non-UUID raw root strings & >1000 root overflow fail-closed!
            raw_non_uuid_0044 = 'mem-0044-nonuuid-raw-rosewood'
            with owner() as conn:
                conn.execute(
                    "INSERT INTO public.cj_memory_erasure_fence(scope_digest, kind, reference_sha256) "
                    "VALUES (%s, 'item', %s)",
                    (_h(USER_U), _h(raw_non_uuid_0044)),
                )
                conn.commit()
            # (a) shared_dispatch_permit blocked by raw 0044 hash
            try:
                with store.shared_dispatch_permit(
                    USER_U,
                    DispatchChannel.LLM_REQUEST,
                    snapshot=DispatchSnapshot(
                        dispatch_id='disp-0044-raw-nonuuid',
                        account_scope=USER_U,
                        principal_id=SUB_U,
                        memory_epoch=2,
                        provenance=ProvenanceClosure.complete(item_root_ids=(raw_non_uuid_0044,)),
                    ),
                ):
                    raise AssertionError('non-UUID raw root in 0044 must deny shared_dispatch_permit')
            except DispatchDeniedError as exc:
                assert exc.reason == 'item_root_denied', exc.reason
            # (b) enqueue_memory_extraction blocked by raw 0044 hash
            try:
                store.enqueue_memory_extraction(
                    ExtractEnqueueRef(
                        account_scope=USER_U,
                        run_id='run-0044-raw',
                        message_id='msg-0044-raw',
                        source_handle=raw_non_uuid_0044,
                        source_version=1,
                        memory_epoch=2,
                        item_root_ids=(raw_non_uuid_0044,),
                    ),
                    snapshot=DispatchSnapshot(
                        dispatch_id='disp-0044-raw-extract',
                        account_scope=USER_U,
                        principal_id=SUB_U,
                        memory_epoch=2,
                        provenance=ProvenanceClosure.complete(item_root_ids=(raw_non_uuid_0044,)),
                        requires_consent=True,
                    ),
                    enqueue_fn=enqueued_writes.append,
                )
            except DispatchDeniedError as exc:
                assert exc.reason == 'source_handle_denied', exc.reason
            else:
                raise AssertionError('non-UUID raw root in 0044 must deny enqueue_memory_extraction')
            # (c) dispatch_committed_receipt redacts display field backed ONLY by raw 0044 hash while keeping SAVED!
            proj_0044 = store.dispatch_committed_receipt(
                USER_U,
                SUB_U,
                DispatchChannel.SSE_REPLAY,
                CommittedReceipt(
                    action_id='act-0044-raw-rcpt',
                    status='SAVED',
                    trip_version=9,
                    basis_id='basis-0044-raw',
                    display_fields=(
                        ReceiptDisplayField(
                            key='venue',
                            text='0044隐藏秘境餐厅',
                            provenance=ProvenanceClosure.complete(item_root_ids=(raw_non_uuid_0044,)),
                        ),
                    ),
                ),
            )
            assert proj_0044.status == 'SAVED' and proj_0044.any_redacted is True
            assert '0044隐藏秘境餐厅' not in proj_0044.field_map()['venue']
            # (d) >1000 roots (1001) fails closed without silent truncation!
            roots_1001 = tuple(f'root-ovf-{i}' for i in range(1001))
            ovf_fence = store.fetch_current_fence_state(USER_U, check_roots=roots_1001)
            assert ovf_fence.erasure_fence_complete is False
            try:
                with store.shared_dispatch_permit(
                    USER_U,
                    DispatchChannel.TOOL_CALL,
                    snapshot=DispatchSnapshot(
                        dispatch_id='disp-ovf-1001',
                        account_scope=USER_U,
                        principal_id=SUB_U,
                        memory_epoch=2,
                        provenance=ProvenanceClosure(
                            item_root_ids=frozenset(roots_1001),
                            provenance_complete=True,
                            scanned_nodes=0,
                            max_scan=2000,
                        ),
                    ),
                ):
                    raise AssertionError('1001-root closure MUST fail closed')
            except DispatchDeniedError as exc:
                assert exc.reason in ('erasure_fence_incomplete', 'provenance_incomplete', 'provenance_root_limit_exceeded'), exc.reason

            # [P0-2] Case #28 (a): Appending a receipt AFTER root_hotel is revoked succeeds pre-redacted (zero 42501, zero PII)!
            r_late_rcpt_turn = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-28-late-rcpt',
                    episode_id='ep_28_late_receipt',
                    view={'device_alias': 'ios-u-28late', 'view_id': 'v-28late', 'revision': 1},
                    memory_epoch=2,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_late_rcpt_turn.status_code == 200
            tid_late_rcpt = r_late_rcpt_turn.json()['turn_id']
            store.append_event(
                USER_U,
                tid_late_rcpt,
                'receipt',
                {
                    'action_id': 'act-28-post-revoke',
                    'outcome': 'SAVED',
                    'journey_id': J_U,
                    'journey_version': 9,
                    'basis_id': 'basis-28-post',
                    'display_summary': '瑰丽酒店 Rosewood 旁晚餐',
                },
                item_root_ids=(root_hotel,),
            )
            store.append_event(USER_U, tid_late_rcpt, 'end', {'outcome': 'done'})
            r_late_ev = client.get(f'/v2/turns/{tid_late_rcpt}/events?after_seq=0', headers=auth_hdr(SUB_U))
            r_late_snap = client.get(f'/v2/turns/{tid_late_rcpt}/snapshot?action_id=act-28-post-revoke', headers=auth_hdr(SUB_U))
            assert r_late_ev.status_code == 200 and r_late_snap.status_code == 200
            assert '瑰丽' not in r_late_ev.text and 'rosewood' not in r_late_ev.text.casefold()
            assert r_late_ev.json()['events'][0]['redacted'] is True
            assert r_late_ev.json()['events'][0]['payload']['outcome'] == 'SAVED'
            assert r_late_snap.json()['action_reconciliation']['found'] is True
            assert r_late_snap.json()['action_reconciliation']['outcome'] == 'SAVED'
            assert r_late_snap.json()['action_reconciliation']['redacted'] is True

            # [P0-2] Case #28 (b): Real cj_local_cleanup running cj_v4_cleanup_erase_roots physically blanks Carrier 1,
            # YET Carrier 2 preserves SAVED receipt & action_reconciliation with zero sensitive bytes!
            sub_u_clean = _h('v4-int-cleanup-u')
            op_mem_u = 'op-v4-int-mem-u'
            plan_bytes_u = json.dumps(
                {'business/trip-authoritative': {'domain_scope': TRIP_U, 'selection': {'kind': 'memory'}}},
                separators=(',', ':'),
                sort_keys=True,
            ).encode('utf-8')
            req_bytes_u = json.dumps({'op': op_mem_u, 'scope': TRIP_U}, separators=(',', ':')).encode('utf-8')
            with owner() as conn:
                conn.execute(
                    'INSERT INTO public.cj_cleanup_operation('
                    'subject_digest, operation_id, confirmation_digest, purpose, plan_digest, plan_bytes,'
                    'registry_bytes, inventory, protocol_versions, targets, blocked'
                    ") VALUES (%s, %s, %s, 'memory', %s, %s, %s, '[\"business/trip-authoritative\"]'::jsonb,"
                    "'[\"CLEANUP@1.1\"]'::jsonb, '[\"business/trip-authoritative\"]'::jsonb, false)",
                    (sub_u_clean, op_mem_u, _h('conf-' + op_mem_u), sha256(plan_bytes_u).hexdigest(), plan_bytes_u, b'{}'),
                )
                conn.execute(
                    'INSERT INTO public.cj_cleanup_step('
                    'subject_digest, operation_id, target, invocation_id, request_digest, request_bytes, state'
                    ") VALUES (%s, %s, 'business/trip-authoritative', 'inv-mem-u', %s, %s, 'in_progress')",
                    (sub_u_clean, op_mem_u, sha256(req_bytes_u).hexdigest(), req_bytes_u),
                )
                conn.commit()
            cleanup_cfg = dict(config, user='cj_local_cleanup')
            cleanup_cfg.pop('password', None)
            with psycopg.connect(**dict(cleanup_cfg, autocommit=False)) as cconn:
                cconn.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                cconn.execute(
                    "SELECT set_config('cj.cleanup_scope', %s, true),"
                    " set_config('cj.cleanup_subject', %s, true),"
                    " set_config('cj.cleanup_operation', %s, true),"
                    " set_config('cj.cleanup_purpose', 'memory', true)",
                    (TRIP_U, sub_u_clean, op_mem_u),
                )
                erase_stats = cconn.execute(
                    'SELECT public.cj_v4_cleanup_erase_roots(%s, %s)',
                    (TRIP_U, [root_hotel]),
                ).fetchone()[0]
                cconn.commit()
            assert erase_stats['payloads_erased'] >= 1, erase_stats
            # Verify Carrier 1 bytes referencing root_hotel are PHYSICALLY NULL in PG17!
            with owner() as conn:
                unerased = conn.execute(
                    'SELECT count(*) FROM public.cj_v4_payload_registry '
                    ' WHERE scope = %s AND (item_root_ids && %s::uuid[] OR rank_root_ids && %s::uuid[]) '
                    '   AND (payload_bytes IS NOT NULL OR erased_at IS NULL)',
                    (TRIP_U, [root_hotel], [root_hotel]),
                ).fetchone()
                assert unerased == (0,), unerased
            # Replay & /snapshot STILL report SAVED + redacted=True after physical erasure!
            r_post_erase_ev = client.get(f'/v2/turns/{tid_priv}/events?after_seq=0', headers=auth_hdr(SUB_U))
            r_post_erase_snap = client.get(f'/v2/turns/{tid_priv}/snapshot?action_id=act-28-pg', headers=auth_hdr(SUB_U))
            assert r_post_erase_ev.status_code == 200 and r_post_erase_snap.status_code == 200
            for raw_txt in (r_post_erase_ev.text, r_post_erase_snap.text):
                assert '瑰丽' not in raw_txt and 'rosewood' not in raw_txt.casefold()
            rcpt_after_erase = {ev['seq']: ev for ev in r_post_erase_ev.json()['events']}[6]
            assert rcpt_after_erase['tombstone'] is False and rcpt_after_erase['redacted'] is True
            assert rcpt_after_erase['payload']['outcome'] == 'SAVED'
            assert r_post_erase_snap.json()['action_reconciliation']['found'] is True
            assert r_post_erase_snap.json()['action_reconciliation']['outcome'] == 'SAVED'
            assert r_post_erase_snap.json()['action_reconciliation']['redacted'] is True

            # [P0-4] Case #11 Reverse-Timing Honest Boundary: HTTP replay leaves boundary BEFORE non-UUID revocation!
            raw_rev_11_root = 'src-reverse-11-peninsula'
            r_rev11_turn = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-11-reverse-timing',
                    episode_id='ep_11_reverse_timing',
                    view={'device_alias': 'ios-u-11', 'view_id': 'v-11', 'revision': 1},
                    memory_epoch=2,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_rev11_turn.status_code == 200
            tid_rev11 = r_rev11_turn.json()['turn_id']
            store.append_event(
                USER_U,
                tid_rev11,
                'verified_block',
                {'text': '半岛酒店下午茶'},
                item_root_ids=(raw_rev_11_root,),
            )
            # Client actually receives the event over HTTP -> crosses outbound boundary!
            r_rev11_seen = client.get(f'/v2/turns/{tid_rev11}/events?after_seq=0', headers=auth_hdr(SUB_U))
            assert r_rev11_seen.status_code == 200 and '半岛酒店' in r_rev11_seen.text
            # Now user revokes Peninsula Hotel with non-UUID root string -> MUST report already_dispatched honestly!
            _sp11, rev11_exec = store.execute_mixed_privacy_turn(
                USER_U,
                '忘掉半岛酒店，顺便推荐一家茶楼',
                turn_id=tid_rev11,
                locale='zh',
                inventory=TargetMatchInventory(source_roots_by_target={'半岛酒店': (raw_rev_11_root,)}),
            )
            assert rev11_exec is not None
            assert rev11_exec.already_dispatched_boundary.already_left_boundary is True
            assert rev11_exec.already_dispatched_boundary.recallable is False
            assert rev11_exec.already_dispatched_boundary.honest_status == 'already_dispatched_cannot_recall'
            assert len(rev11_exec.already_dispatched_boundary.dispatched_records) >= 1
            assert str(coerce_v4_uuid(raw_rev_11_root)) in rev11_exec.installed_denied_root_ids
            print('PASS 5: Cases #07/#08/#09/#10/#11/#19/#28 + [P0-1] 0044 dual-hash/overflow + [P0-2] cleanup survival + [P0-4] reverse-timing OK')

            # ---------------------------------------------------------------- 6. Case #14 Concurrent request_id Idempotency & 409
            conc_app = create_app(_v4_turns_engine=concurrent_store, _v4_turns_auth_checker=checker)
            conc_client = TestClient(conc_app)
            conc_body = {
                'request_id': 'req-14-concurrent-race',
                'episode_id': str(uuid.uuid4()),
                'journey_id': J_U,
                'mode': 'preview',
                'view': {'device_alias': 'ios-u-race', 'view_id': 'v-race', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                'memory_epoch': 2,
                'locale': 'zh',
                'input_ref': 'msg-race-14',
            }
            hdr_u = auth_hdr(SUB_U)

            def _send_same(_idx: int):
                resp = conc_client.post('/v2/turns', json=conc_body, headers=hdr_u)
                return resp.status_code, resp.json()

            with ThreadPoolExecutor(max_workers=6) as pool_exec:
                race_results = list(pool_exec.map(_send_same, range(6)))

            assert all(code == 200 for code, _ in race_results), race_results
            turn_ids = {data['turn_id'] for _, data in race_results}
            run_refs = {data['run_ref'] for _, data in race_results}
            replays = [data['idempotent_replay'] for _, data in race_results]
            assert len(turn_ids) == 1 and len(run_refs) == 1, (turn_ids, run_refs)
            assert replays.count(False) == 1 and replays.count(True) == 5, replays

            # Mutated input with SAME request_id -> 409 REQUEST_ID_CONFLICT & ZERO extra PG rows!
            r_409 = conc_client.post('/v2/turns', json=dict(conc_body, input_ref='msg-race-14-MUTATED'), headers=hdr_u)
            assert r_409.status_code == 409 and r_409.json()['error']['code'] == 'REQUEST_ID_CONFLICT'
            with owner() as conn:
                assert conn.execute(
                    'SELECT count(*) FROM public.cj_turn_binding WHERE scope=%s AND request_id=%s',
                    (TRIP_U, 'req-14-concurrent-race'),
                ).fetchone() == (1,)
            print('PASS 6: Case #14 6-way concurrent request_id idempotency & mutated-input 409 conflict OK')

            # ---------------------------------------------------------------- 7. Case #06 Per-View Generation & Anti-Hijack
            ep_a = str(uuid.uuid4())
            ep_b = str(uuid.uuid4())
            r_rev1 = client.post(
                '/v2/turns',
                json={
                    'request_id': 'req-06-rev1',
                    'episode_id': ep_a,
                    'journey_id': None,
                    'mode': 'preview',
                    'view': {'device_alias': 'ios-u-06', 'view_id': 'tab-lio', 'revision': 1},
                    'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
                    'memory_epoch': None,
                    'locale': 'zh',
                    'input_ref': 'click-a',
                },
                headers=auth_hdr(SUB_U),
            )
            assert r_rev1.status_code == 200 and r_rev1.json()['focus_applied'] is True
            tid_a = r_rev1.json()['turn_id']

            # Same (device_alias, view_id, revision=1) with memory_epoch=0 (instead of None!) -> 409 FOCUS_REVISION_CONFLICT!
            r_rev1_conflict = client.post(
                '/v2/turns',
                json={
                    'request_id': 'req-06-rev1-epoch0',
                    'episode_id': ep_a,
                    'journey_id': None,
                    'mode': 'preview',
                    'view': {'device_alias': 'ios-u-06', 'view_id': 'tab-lio', 'revision': 1},
                    'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
                    'memory_epoch': 0,
                    'locale': 'zh',
                    'input_ref': 'click-a-epoch0',
                },
                headers=auth_hdr(SUB_U),
            )
            assert r_rev1_conflict.status_code == 409
            assert r_rev1_conflict.json()['error']['code'] == 'FOCUS_REVISION_CONFLICT'

            # Advance view to revision=2 (user clicks B).
            r_rev2 = client.post(
                '/v2/turns',
                json={
                    'request_id': 'req-06-rev2',
                    'episode_id': ep_b,
                    'journey_id': None,
                    'mode': 'preview',
                    'view': {'device_alias': 'ios-u-06', 'view_id': 'tab-lio', 'revision': 2},
                    'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                    'memory_epoch': 2,
                    'locale': 'zh',
                    'input_ref': 'click-b',
                },
                headers=auth_hdr(SUB_U),
            )
            assert r_rev2.status_code == 200 and r_rev2.json()['active_view_revision'] == 2
            fid_b = r_rev2.json()['focus_frame_id']

            # Late response for A (revision=1) MUST NOT hijack active focus B (revision=2)!
            late_res = store.resolve_late_response(USER_U, turn_id=tid_a)
            assert late_res['focus_applied'] is False
            assert late_res['routed_to_origin_task'] is True
            assert late_res['active_revision'] == 2
            assert late_res['active_focus_frame_id'] == fid_b
            assert late_res['origin_episode_id'] == ep_a
            assert late_res['active_episode_id'] == ep_b
            # Spoofing response_revision=999 MUST fail closed!
            try:
                store.resolve_late_response(USER_U, turn_id=tid_a, response_revision=999)
            except FocusRevisionConflictError:
                pass
            else:
                raise AssertionError('spoofed response_revision was not rejected')
            print('PASS 7: Case #06 per-view (device_alias, view_id, revision) uniqueness, NULL!=0 & anti-hijack OK')

            # ---------------------------------------------------------------- 8. Case #23 [P0-3] Pin Tamper Re-Closes Gate + R1 Hardening Suite ([P1-2]/[P1-3]/[P1-4]/[P2-1])
            # 8a. [P1-2] authorized_snapshot serializes behind cj_message_scope FOR UPDATE & cj_memory_scope.active=false fails closed 403!
            n_tid = r_n_turn.json()['turn_id']
            snap_done = threading.Event()
            snap_res: dict[str, object] = {}
            with owner() as lock_conn:
                lock_conn.execute('SELECT scope FROM public.cj_message_scope WHERE scope = %s FOR UPDATE', (USER_N,))

                def _run_snap():
                    snap_res['snap'] = concurrent_store.authorized_snapshot(USER_N, n_tid)
                    snap_done.set()

                ts = threading.Thread(target=_run_snap)
                ts.start()
                assert not snap_done.wait(0.2), '[P1-2] authorized_snapshot bypassed cj_message_scope lock barrier!'
                lock_conn.rollback()
                ts.join(5)
                assert snap_done.is_set() and snap_res['snap'].memory_epoch == 1

            with owner() as conn:
                conn.execute('UPDATE public.cj_memory_scope SET active = false WHERE scope = %s', (USER_N,))
                conn.commit()
            try:
                try:
                    with store.shared_dispatch_permit(
                        USER_N,
                        DispatchChannel.LLM_REQUEST,
                        snapshot=DispatchSnapshot(
                            dispatch_id='disp-n-inactive',
                            account_scope=USER_N,
                            principal_id=SUB_N,
                            memory_epoch=1,
                            provenance=ProvenanceClosure.complete(item_root_ids=(str(uuid.uuid4()),)),
                        ),
                    ):
                        raise AssertionError('inactive memory_scope must deny shared_dispatch_permit')
                except DispatchDeniedError as exc:
                    assert exc.reason == 'memory_scope_inactive', exc.reason

                r_inact_ev = client.get(f'/v2/turns/{n_tid}/events?after_seq=0', headers=auth_hdr(SUB_N))
                r_inact_snap = client.get(f'/v2/turns/{n_tid}/snapshot', headers=auth_hdr(SUB_N))
                r_inact_post = client.post(
                    '/v2/turns',
                    json={
                        'request_id': 'req-n-inactive-post',
                        'episode_id': 'ep_n_inactive',
                        'journey_id': None,
                        'mode': 'preview',
                        'view': {'device_alias': 'ios-n-inact', 'view_id': 'home', 'revision': 1},
                        'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                        'memory_epoch': 1,
                        'locale': 'zh',
                        'input_ref': 'msg-inact',
                    },
                    headers=auth_hdr(SUB_N),
                )
                for resp in (r_inact_ev, r_inact_snap, r_inact_post):
                    assert resp.status_code == 403 and resp.json()['error']['code'] == 'MEMORY_SCOPE_INACTIVE', (resp.status_code, resp.text)
            finally:
                with owner() as conn:
                    conn.execute('UPDATE public.cj_memory_scope SET active = true WHERE scope = %s', (USER_N,))
                    conn.commit()

            # 8b. [P1-3] Reusing existing episode_id with mismatched journey_id, kind, or expired episode -> 409!
            ep_p13 = 'ep_p13_conflict_guard'
            r_p13_init = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p13-init',
                    episode_id=ep_p13,
                    journey_id=None,
                    mode='preview',
                    view={'device_alias': 'ios-p13', 'view_id': 'v13', 'revision': 1},
                    memory_epoch=3,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_p13_init.status_code == 200, r_p13_init.text
            # Wrong journey_id on existing explore episode (journey_id=None -> J_U) -> 409
            r_p13_j = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p13-j-mismatch',
                    episode_id=ep_p13,
                    journey_id=J_U,
                    mode='preview',
                    view={'device_alias': 'ios-p13', 'view_id': 'v13', 'revision': 2},
                    memory_epoch=3,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_p13_j.status_code == 409 and r_p13_j.json()['error']['code'] == 'FOCUS_REVISION_CONFLICT', r_p13_j.text
            # Wrong kind (explore reused as plan/edit) -> 409
            r_p13_kind = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p13-kind-mismatch',
                    episode_id=ep_p13,
                    journey_id=J_U,
                    mode='edit',
                    view={'device_alias': 'ios-p13', 'view_id': 'v13', 'revision': 3},
                    memory_epoch=3,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_p13_kind.status_code == 409 and r_p13_kind.json()['error']['code'] == 'FOCUS_REVISION_CONFLICT', r_p13_kind.text
            # Expired episode reused -> 409
            ep_p13_exp = 'ep_p13_expired_guard'
            exp_store = PgV4TurnStore(pool=shared_pool, mac_key=mac_key, default_episode_ttl=timedelta(milliseconds=80))
            exp_store.create_turn(
                USER_U,
                TurnCreateRequest(
                    request_id='req-p13-exp-1',
                    episode_id=ep_p13_exp,
                    journey_id=None,
                    mode='preview',
                    view={'device_alias': 'ios-p13e', 'view_id': 'v13e', 'revision': 1},
                    legs=[{'leg_no': 1, 'city_key': 'CN_440100'}],
                    memory_epoch=3,
                    locale='zh',
                    input_ref='in-exp-1',
                ),
            )
            time.sleep(0.15)
            r_p13_exp = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p13-exp-2',
                    episode_id=ep_p13_exp,
                    journey_id=None,
                    mode='preview',
                    view={'device_alias': 'ios-p13e', 'view_id': 'v13e', 'revision': 2},
                    memory_epoch=3,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_p13_exp.status_code == 409 and r_p13_exp.json()['error']['code'] == 'FOCUS_REVISION_CONFLICT', r_p13_exp.text

            # 8c. [P1-4] Cleanup exclusive barrier PG SQLSTATE 40001 -> HTTP 503 PERMIT_TIMEOUT (never 500)!
            with owner() as barrier_conn:
                barrier_conn.execute(
                    "SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('cj-v4-scope-barrier:' || %s, 0))",
                    (TRIP_U,),
                )
                r_503_barrier = client.post(
                    '/v2/turns',
                    json=dict(
                        base_body,
                        request_id='req-p14-cleanup-40001',
                        episode_id='ep_p14_cleanup_40001',
                        view={'device_alias': 'ios-p14', 'view_id': 'v14', 'revision': 1},
                        memory_epoch=3,
                    ),
                    headers=auth_hdr(SUB_U),
                )
                assert r_503_barrier.status_code == 503 and r_503_barrier.json()['error']['code'] == 'PERMIT_TIMEOUT', (
                    r_503_barrier.status_code,
                    r_503_barrier.text,
                )
                try:
                    store.put_decision_slots(USER_U, uuid.uuid4(), [DecisionSlotInput(1, {'k': 'v'})])
                except PermitTimeoutError:
                    pass
                else:
                    raise AssertionError('[P1-4] put_decision_slots under cleanup barrier must raise PermitTimeoutError')
                try:
                    store.append_event(USER_U, tid_rev11, 'status', {'label': 'blocked'})
                except PermitTimeoutError:
                    pass
                else:
                    raise AssertionError('[P1-4] append_event under cleanup barrier must raise PermitTimeoutError')
                barrier_conn.rollback()

            # 8d. [P2-1] _shared_gate same-thread reentrancy -> PermitReentrancyError & running event-loop rejected!
            with store._shared_gate(USER_U):
                try:
                    with store._shared_gate(USER_U):
                        raise AssertionError('nested _shared_gate MUST raise PermitReentrancyError')
                except PermitReentrancyError:
                    pass

            async def _check_loop_guard() -> None:
                try:
                    with store._shared_gate(USER_U):
                        raise AssertionError('_shared_gate inside running event loop MUST fail')
                except DispatchPermitError as exc:
                    assert exc.code == 'sync_wait_in_event_loop_forbidden', exc.code

            asyncio.run(_check_loop_guard())

            # 8e. [P0-3] Tampering with cj_v4_restore_fence_pin (e.g. post-restore instance drift) re-closes gate 503!
            with owner() as conn:
                conn.execute(
                    'UPDATE public.cj_v4_restore_fence_pin SET deployment_instance = %s WHERE singleton = true',
                    (uuid.uuid4(),),
                )
                conn.commit()
            assert store.check_restore_fence_ready() is False
            r_tampered = client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-23-tampered', episode_id='ep_23_tampered', view={'device_alias': 'ios-23', 'view_id': 'v23', 'revision': 1}),
                headers=auth_hdr(SUB_U),
            )
            assert r_tampered.status_code == 503 and r_tampered.json()['error']['code'] == 'SERVICE_FAIL_CLOSED'
            # Restore live instance so Block 9 passes cleanly
            with owner() as conn:
                live_inst = conn.execute('SELECT instance FROM cj.deployment_identity WHERE singleton').fetchone()[0]
                conn.execute(
                    'UPDATE public.cj_v4_restore_fence_pin SET deployment_instance = %s WHERE singleton = true',
                    (live_inst,),
                )
                conn.commit()
            assert store.check_restore_fence_ready() is True
            r_open = client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-23-open', episode_id='ep_23_open', view={'device_alias': 'ios-23', 'view_id': 'v23', 'revision': 1}),
                headers=auth_hdr(SUB_U),
            )
            assert r_open.status_code == 200, r_open.text
            print('PASS 8: [P1-2] active=false/lock-barrier, [P1-3] ep conflict/expiry, [P1-4] 40001->503, [P2-1] gate guards & [P0-3] pin tamper OK')

            # ---------------------------------------------------------------- 9. lio_v4_geo -> PgV4TurnStore VERIFY_BEFORE_EMIT (#01/#24)
            geo_reg = CanonicalGeoRegistry.load_default()
            official_gate = OfficialExclusiveNeutralityGate.load_default(registry=geo_reg)

            # 9a. Valid Guangzhou plan with "北京路步行街" passes parent-chain check and persists verified_block + end
            turn_geo_ok = r_open.json()['turn_id']
            ok_plan = PlanProjectionRequest(
                plan_id='pg-gz-ok',
                mode='single_city',
                legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
                nodes=(PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),),
            )
            val_ok = validate_plan_projection(ok_plan, geo_reg, official_gate=official_gate)
            assert val_ok.verified is True
            emitted_ok = store.emit_verified_plan_result(USER_U, turn_geo_ok, val_ok)
            assert any(e.event_type == 'verified_block' for e in emitted_ok) and emitted_ok[-1].event_type == 'end'
            rep_geo_ok = client.get(f'/v2/turns/{turn_geo_ok}/events?after_seq=0', headers=auth_hdr(SUB_U)).json()
            assert rep_geo_ok['timing']['verified_block_count'] >= 1
            assert '北京路步行街' in json.dumps(rep_geo_ok, ensure_ascii=False)

            # 9b. Cross-city plan sneaking Beijing "故宫博物院" on Day 3 -> 0 verified_block, stop only, zero leak (#01/#24)
            r_geo_bad = client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-24-cross-city', view={'device_alias': 'ios-24', 'view_id': 'v24', 'revision': 1}),
                headers=auth_hdr(SUB_U),
            )
            assert r_geo_bad.status_code == 200
            tid_geo_bad = r_geo_bad.json()['turn_id']
            bad_plan = PlanProjectionRequest(
                plan_id='pg-gz-bad-day3',
                mode='single_city',
                legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                nodes=(
                    PlanNodeSpec(node_id='d1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),
                    PlanNodeSpec(node_id='d3', kind='visit', day=3, slot='morning', leg_no=1, canonical_id='pl_bj_gugong'),
                ),
            )
            val_bad = validate_plan_projection(bad_plan, geo_reg, official_gate=official_gate)
            assert val_bad.verified is False and val_bad.verified_block_count == 0
            emitted_bad = store.emit_verified_plan_result(USER_U, tid_geo_bad, val_bad)
            assert [e.event_type for e in emitted_bad] == ['stop']
            rep_geo_bad = client.get(f'/v2/turns/{tid_geo_bad}/events?after_seq=0', headers=auth_hdr(SUB_U))
            assert rep_geo_bad.status_code == 200
            assert rep_geo_bad.json()['timing']['verified_block_count'] == 0
            assert rep_geo_bad.json()['timing']['t_useful_ms'] is None
            assert '故宫' not in rep_geo_bad.text
            print('PASS 9: lio_v4_geo -> PgV4TurnStore VERIFY_BEFORE_EMIT (Beijing Rd allowed, Gugong blocked) OK')

            # ---------------------------------------------------------------- 10. Phase 3-B: >1024 batched revoke_roots + DualTrackPlanner/V4ExecutionBridge PG17 E2E
            from cj_api.lio_v4.execution_bridge import V4_EXECUTION_VERSION, V4ExecutionBridge
            from cj_api.lio_v4_planner import DualTrackLegRequest, DualTrackPlanRequest, DualTrackPlanner
            from cj_api.lio_v4_turns import FocusLegInput, FocusRefsInput, ViewGenerationInput

            # 10a. [R2 P2-3] revoke_roots with 1,250 roots (>1024) writes ALL roots atomically with zero truncation
            bulk_list_id = uuid.uuid4()
            bulk_roots = [f'pg-bulk-root-{i:04d}' for i in range(1250)]
            tail_root = bulk_roots[-1]  # index 1249 (>1024!) — would have been dropped before fix!
            store.put_decision_slots(
                USER_U,
                bulk_list_id,
                [
                    DecisionSlotInput(1, {'venue': 'Tail-Root-Venue'}, item_root_ids=(tail_root,)),
                    DecisionSlotInput(2, {'venue': 'Independent-Safe-Venue'}, item_root_ids=('pg-unrelated-root',)),
                ],
            )
            before_slots = store.list_decision_slots(USER_U, bulk_list_id)
            assert [s.visible for s in before_slots] == [True, True], before_slots

            bulk_epoch, _bulk_boundary = store.revoke_roots(USER_U, bulk_roots, reason='memory_erasure')
            assert bulk_epoch.epoch is not None and bulk_epoch.epoch >= 1
            tail_uuid = coerce_v4_uuid(tail_root)
            with owner() as conn:
                rev_cnt = conn.execute(
                    'SELECT count(*)::integer FROM public.cj_v4_revoked_root WHERE scope = %s',
                    (TRIP_U,),
                ).fetchone()[0]
                tail_present = conn.execute(
                    'SELECT 1 FROM public.cj_v4_revoked_root WHERE scope = %s AND root_id = %s',
                    (TRIP_U, tail_uuid),
                ).fetchone()
            assert rev_cnt >= 1250, f'expected >=1250 revoked roots, got {rev_cnt}'
            assert tail_present == (1,), 'root #1250 (>1024) was silently truncated!'
            after_slots = store.list_decision_slots(USER_U, bulk_list_id)
            assert after_slots[0].ordinal == 1 and after_slots[0].tombstone is True and after_slots[0].payload is None
            assert after_slots[1].ordinal == 2 and after_slots[1].visible is True and after_slots[1].payload == {'venue': 'Independent-Safe-Venue'}

            # 10b. Phase 3-B: DualTrackPlanner + V4ExecutionBridge + TurnLatencyTracker wired onto real PgV4TurnStore
            bridge = V4ExecutionBridge(planner=DualTrackPlanner())
            store.attach_execution_bridge(bridge)

            live_epoch_now = store.read_memory_epoch(USER_U).epoch
            req_p3b_ok = TurnCreateRequest(
                request_id='req-p3b-pg-tier1-ok',
                episode_id='ep_p3b_pg_ok',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios-p3b', view_id='v3b', revision=1),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                focus_refs=FocusRefsInput(pace='relaxed'),
                memory_epoch=live_epoch_now,
                locale='zh',
                input_ref='pg_tier1_gz_2d',
            )
            created_p3b, outcome_p3b = store.create_and_execute_plan_turn(
                USER_U,
                req_p3b_ok,
                prompt_text='帮我规划广州两天轻松行程',
                legacy_planning_open=True,
                days_per_leg=2,
            )
            assert outcome_p3b.execution_version == V4_EXECUTION_VERSION
            assert outcome_p3b.routed_intent == 'trip_draft_plan'
            assert outcome_p3b.verified is True and outcome_p3b.verified_block_count >= 1
            assert outcome_p3b.legacy_planning_entry_count == 0
            assert outcome_p3b.v4_harness_entry_count == 1
            assert outcome_p3b.telemetry.t_useful_ms is not None
            assert created_p3b.status == 'completed'
            assert created_p3b.timing.verified_block_count >= 1
            assert created_p3b.timing.t_useful_ms is not None

            r_p3b_events = client.get(f'/v2/turns/{created_p3b.turn_id}/events?after_seq=0', headers=auth_hdr(SUB_U))
            assert r_p3b_events.status_code == 200
            ev_types = [e['event_type'] for e in r_p3b_events.json()['events']]
            assert 'verified_block' in ev_types and ev_types[-1] == 'end'
            assert '故宫' not in r_p3b_events.text

            # Idempotent replay on exact same request_id prevents duplicate execution/billing
            created_p3b_rep, outcome_p3b_rep = store.create_and_execute_plan_turn(
                USER_U,
                req_p3b_ok,
                prompt_text='帮我规划广州两天轻松行程',
                legacy_planning_open=True,
                days_per_leg=2,
            )
            assert created_p3b_rep.idempotent_replay is True
            assert outcome_p3b_rep.duplicate_billing_prevented is True
            assert bridge.v4_harness_entry_count == 1
            assert bridge.legacy_planning_entry_count == 0

            # 10c. Case #24/#26 on PG17: selector timeout & cross-city Day 3 fail closed with zero legacy fallback
            class _PgTimeoutSelector:
                def select_plan(self, **kwargs):
                    _ = kwargs
                    raise TimeoutError('simulated tool timeout on PG17')

            req_p3b_fail = TurnCreateRequest(
                request_id='req-p3b-pg-fail-26',
                episode_id='ep_p3b_pg_fail',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios-p3b', view_id='v3b', revision=2),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=live_epoch_now,
                locale='zh',
                input_ref='pg_tier1_timeout_26',
            )
            created_fail, outcome_fail = store.create_and_execute_plan_turn(
                USER_U,
                req_p3b_fail,
                plan_request=DualTrackPlanRequest(
                    plan_id='pg-fail-26',
                    mode='single_city',
                    legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                    selector_port=_PgTimeoutSelector(),
                ),
                prompt_text='帮我规划广州三天行程',
                legacy_planning_open=True,
            )
            assert outcome_fail.verified is False and outcome_fail.verified_block_count == 0
            assert outcome_fail.fail_closed is True
            assert outcome_fail.fallback_to_legacy is False
            assert outcome_fail.supplier_switched is False
            assert outcome_fail.legacy_planning_entry_count == 0
            assert outcome_fail.telemetry.t_useful_ms is None
            assert created_fail.status == 'stopped'
            r_fail_ev = client.get(f'/v2/turns/{created_fail.turn_id}/events?after_seq=0', headers=auth_hdr(SUB_U))
            assert r_fail_ev.status_code == 200
            assert [e['event_type'] for e in r_fail_ev.json()['events']] == ['status', 'stop']
            assert r_fail_ev.json()['timing']['verified_block_count'] == 0
            assert r_fail_ev.json()['timing']['t_useful_ms'] is None

            # 10d. [R1 P2-2] list_decision_slots with >1,024 extra_denied_roots blocks tail root #1250 on PG17
            extra_list_id = uuid.uuid4()
            extra_roots_1250 = [f'pg-extra-denied-slot-{i:04d}' for i in range(1250)]
            extra_tail = extra_roots_1250[-1]
            store.put_decision_slots(
                USER_U,
                extra_list_id,
                [
                    DecisionSlotInput(1, {'venue': 'Extra-Tail-1250'}, item_root_ids=(extra_tail,)),
                    DecisionSlotInput(2, {'venue': 'Extra-Safe-Slot'}, item_root_ids=('pg-extra-safe-only',)),
                ],
            )
            slots_with_extra = store.list_decision_slots(USER_U, extra_list_id, extra_denied_roots=extra_roots_1250)
            assert slots_with_extra[0].ordinal == 1 and slots_with_extra[0].tombstone is True and slots_with_extra[0].payload is None
            assert slots_with_extra[1].ordinal == 2 and slots_with_extra[1].visible is True and slots_with_extra[1].payload == {'venue': 'Extra-Safe-Slot'}

            # 10e. [R1 P1-2] 0044 cj_memory_erasure_fence hit via read_fence_snapshot(check_roots=...) & emit_verified_plan_result -> 'stop' (NOT 'end')
            root_0044_p12 = 'pg-0044-fenced-p12-root'
            with owner() as conn:
                conn.execute(
                    "INSERT INTO public.cj_memory_erasure_fence(scope_digest, kind, reference_sha256) "
                    "VALUES (%s, 'item', %s)",
                    (_h(USER_U), _h(root_0044_p12)),
                )
                conn.commit()
            snap_0044_p12 = store.read_fence_snapshot(USER_U, check_roots=(root_0044_p12,))
            assert root_0044_p12 in snap_0044_p12.denied_roots, snap_0044_p12.denied_roots
            r_0044_turn = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p3b-0044-p12-stop',
                    episode_id='ep_p3b_0044_p12',
                    view={'device_alias': 'ios-p3b', 'view_id': 'v3b', 'revision': 3},
                    memory_epoch=live_epoch_now,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_0044_turn.status_code == 200, r_0044_turn.text
            tid_0044_p12 = r_0044_turn.json()['turn_id']
            emitted_0044 = store.emit_verified_plan_result(
                USER_U,
                tid_0044_p12,
                val_ok,
                item_root_ids=(root_0044_p12,),
                require_epoch_match=False,
            )
            assert [e.event_type for e in emitted_0044] == ['stop'], emitted_0044
            rep_0044 = client.get(f'/v2/turns/{tid_0044_p12}/events?after_seq=0', headers=auth_hdr(SUB_U)).json()
            assert [e['event_type'] for e in rep_0044['events']] == ['stop']
            assert rep_0044['timing']['verified_block_count'] == 0
            assert rep_0044['timing']['t_useful_ms'] is None

            # 10f. [R1 P0-2] Cross-bridge-instance replay & post-revocation replay zero cached PII on PG17
            fresh_bridge = V4ExecutionBridge(planner=DualTrackPlanner())
            created_fresh, outcome_fresh = fresh_bridge.create_and_execute_plan_turn(
                store,
                USER_U,
                req_p3b_ok,
                prompt_text='帮我规划广州两天轻松行程',
                legacy_planning_open=True,
                days_per_leg=2,
            )
            assert created_fresh.idempotent_replay is True
            assert outcome_fresh.duplicate_billing_prevented is True
            assert outcome_fresh.verified is True
            assert outcome_fresh.plan_result is None
            assert fresh_bridge.v4_harness_entry_count == 0

            secret_pg_root = 'pg-p02-secret-replay-root'
            req_p02_pg = TurnCreateRequest(
                request_id='req-p3b-p02-secret-pg',
                episode_id='ep_p3b_p02_secret',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios-p3b', view_id='v3b', revision=4),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=live_epoch_now,
                locale='zh',
                input_ref='pg_p02_secret',
            )
            _c_sec_pg, out_sec_pg = store.create_and_execute_plan_turn(
                USER_U,
                req_p02_pg,
                prompt_text='帮我规划广州两天行程',
                item_root_ids=(secret_pg_root,),
                days_per_leg=2,
            )
            assert out_sec_pg.verified is True and out_sec_pg.plan_result is not None
            store.revoke_roots(USER_U, (secret_pg_root,), reason='memory_erasure')
            _c_sec_rep, out_sec_rep = store.create_and_execute_plan_turn(
                USER_U,
                req_p02_pg,
                prompt_text='帮我规划广州两天行程',
                item_root_ids=(secret_pg_root,),
                days_per_leg=2,
            )
            assert out_sec_rep.verified is False
            assert out_sec_rep.verified_block_count == 0
            assert out_sec_rep.plan_result is None
            assert out_sec_rep.error_code == 'FENCED_ON_REPLAY'
            assert out_sec_rep.telemetry.t_useful_ms is None
            assert '北京路' not in repr(out_sec_rep)
            print('PASS 10: [R2 P2-3] >1024 batched revoke_roots + [Phase 3-B & R1] DualTrackPlanner/V4ExecutionBridge/0044/replay PG17 E2E OK')

            # =====================================================================
            # 11. Build 109 WS-0: 4-End Cross-Stack (Real Swift + Real Web + PG17)
            #     P01-P10, R01-R05 & R14 verification on real PostgreSQL 17.11!
            # =====================================================================
            from test_lio_v4_ws0_p0_cross_stack import (
                R01_INVALID_TURN_BODIES,
                SENTINEL_SECRET,
                run_swift_ws0_probe,
                run_web_ws0_probe,
            )

            live_epoch_ws0 = store.read_fence_snapshot(USER_U).memory_epoch
            assert live_epoch_ws0 is not None

            # 11a. Feed real Web AND real Swift wire JSON (preview -> inspect -> +601s expiry) straight into PG17!
            client_probes: list[tuple[str, dict]] = [('web', run_web_ws0_probe())]
            swift_probe = run_swift_ws0_probe()
            if swift_probe is not None:
                client_probes.append(('swift', swift_probe))
            for client_tag, probe in client_probes:
                turns = probe['turns']
                assert len(turns) == 3, (client_tag, turns)
                assert turns[0]['episode_id'] != turns[1]['episode_id'], f'{client_tag} P09 explore->object reused episode_id'
                assert turns[1]['episode_id'] != turns[2]['episode_id'], f'{client_tag} P09 object->explore reused episode_id'
                for idx, raw_body in enumerate(turns, start=1):
                    pg_body = dict(raw_body, memory_epoch=live_epoch_ws0)
                    r_ws0 = client.post('/v2/turns', json=pg_body, headers=auth_hdr(SUB_U))
                    assert r_ws0.status_code == 200, f'PG17 {client_tag} turn {idx} failed: {r_ws0.status_code} {r_ws0.text}'
                    assert r_ws0.json()['episode_id'] == pg_body['episode_id']

                # Deliberate P09 violation against PG17: reusing Turn 1 explore episode_id with mode='inspect' -> 409!
                bad_p09 = dict(
                    turns[1],
                    request_id=f'req_pg17_{client_tag}_bad_p09',
                    episode_id=turns[0]['episode_id'],
                    view=dict(turns[1]['view'], revision=99),
                    memory_epoch=live_epoch_ws0,
                )
                r_bad_p09 = client.post('/v2/turns', json=bad_p09, headers=auth_hdr(SUB_U))
                assert r_bad_p09.status_code == 409, f'PG17 {client_tag} cross-mode reuse expected 409, got {r_bad_p09.status_code} {r_bad_p09.text}'

            # 11b. R01 invalid wire corpus rejected by FastAPI + PG17 (400/422)
            for name, invalid_body in R01_INVALID_TURN_BODIES:
                r_inv = client.post('/v2/turns', json=invalid_body, headers=auth_hdr(SUB_U))
                assert r_inv.status_code in (400, 422), f'PG17 R01 {name} unexpectedly accepted: {r_inv.status_code} {r_inv.text}'

            # 11c. P07/P08/R05 on PG17: metadata-only {"block_id": "meta"} NEVER records t_useful_ms / t_text_ms!
            r_meta_turn = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-ws0-pg17-meta-only',
                    episode_id='ep_ws0_pg17_meta',
                    view={'device_alias': 'ios-ws0', 'view_id': 'v-ws0', 'revision': 1},
                    memory_epoch=live_epoch_ws0,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_meta_turn.status_code == 200, r_meta_turn.text
            tid_meta = r_meta_turn.json()['turn_id']
            store.append_event(USER_U, tid_meta, 'verified_block', {'block_id': 'meta'})
            store.append_event(
                USER_U,
                tid_meta,
                'verified_block',
                {'type': 'tool_action_strip', 'buttons': [{'id': 'b1', 'label': 'Go'}]},
            )
            # R1 P0-3 on PG17: top-level `type` with `text` / `items` MUST NOT pollute T_useful / T_text
            for bad_typed in (
                {'type': 'tool_action_strip', 'text': 'Open map'},
                {'type': 'buttons', 'items': [{'label': 'Book'}]},
                {'type': 'skeleton', 'text': 'Loading...'},
                {'type': 'clarify', 'text': 'Which branch?'},
                {'type': 'help', 'text': 'Call 120'},
            ):
                store.append_event(USER_U, tid_meta, 'verified_block', bad_typed)
            snap_meta = store.authorized_snapshot(USER_U, tid_meta)
            assert snap_meta.timing.t_useful_ms is None, snap_meta.timing
            assert snap_meta.timing.t_text_ms is None, snap_meta.timing
            assert snap_meta.timing.verified_block_count == 0, snap_meta.timing

            # R1 P0-2 on PG17: (a) hot-write & cold-read UNKNOWN/NOT_SAVED receipts MUST NOT set t_useful_ms / t_save_ms
            r_unk_rec = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-ws0-pg17-receipt-unknown',
                    episode_id='ep_ws0_pg17_receipt_unk',
                    view={'device_alias': 'ios-ws0', 'view_id': 'v-ws0', 'revision': 3},
                    memory_epoch=live_epoch_ws0,
                    action_id='act-ws0-pg17-unk',
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_unk_rec.status_code == 200, r_unk_rec.text
            tid_unk_rec = r_unk_rec.json()['turn_id']
            store.append_event(
                USER_U,
                tid_unk_rec,
                'receipt',
                {'action_id': 'act-ws0-pg17-unk', 'outcome': 'UNKNOWN', 'display_summary': 'Pending'},
                item_root_ids=('pg-ws0-unk-root',),
            )
            store.append_event(
                USER_U,
                tid_unk_rec,
                'receipt',
                {'action_id': 'act-ws0-pg17-unk', 'outcome': 'NOT_SAVED'},
            )
            cold_store = PgV4TurnStore(pool=shared_pool, mac_key=mac_key)
            for label_st, st in (('hot', store), ('cold', cold_store)):
                snap_unk = st.authorized_snapshot(USER_U, tid_unk_rec)
                assert snap_unk.timing.t_useful_ms is None, (label_st, snap_unk.timing)
                assert snap_unk.timing.t_save_ms is None, (label_st, snap_unk.timing)

            # 11d. P03/P04 + R1 P0-2(b) cold-read SAVED receipt envelope on PG17!
            r_rec_turn = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-ws0-pg17-receipt',
                    episode_id='ep_ws0_pg17_receipt',
                    view={'device_alias': 'ios-ws0', 'view_id': 'v-ws0', 'revision': 2},
                    memory_epoch=live_epoch_ws0,
                    action_id='act-ws0-pg17-redacted',
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_rec_turn.status_code == 200, r_rec_turn.text
            tid_rec = r_rec_turn.json()['turn_id']
            root_ws0_rec = 'pg-ws0-receipt-secret-root'
            store.append_event(
                USER_U,
                tid_rec,
                'receipt',
                {
                    'action_id': 'act-ws0-pg17-redacted',
                    'outcome': 'SAVED',
                    'journey_version': 8,
                    'display_summary': SENTINEL_SECRET,
                },
                item_root_ids=(root_ws0_rec,),
            )
            store.append_event(USER_U, tid_rec, 'end', {'outcome': 'saved'})
            # Cold read (zero in-process `_overlays`!) MUST decode two-carrier `_v4_receipt_envelope` and report SAVED timing!
            cold_saved_before_revoke = cold_store.authorized_snapshot(USER_U, tid_rec)
            assert cold_saved_before_revoke.timing.t_useful_ms is not None, cold_saved_before_revoke.timing
            assert cold_saved_before_revoke.timing.t_save_ms is not None, cold_saved_before_revoke.timing

            store.revoke_roots(USER_U, (root_ws0_rec,), reason='memory_erasure')
            cold_saved_after_revoke = cold_store.authorized_snapshot(USER_U, tid_rec, action_id='act-ws0-pg17-redacted')
            assert cold_saved_after_revoke.timing.t_useful_ms is not None, cold_saved_after_revoke.timing
            assert cold_saved_after_revoke.timing.t_save_ms is not None, cold_saved_after_revoke.timing
            assert SENTINEL_SECRET not in json.dumps(cold_saved_after_revoke.model_dump(mode='json'))
            snap_rec = client.get(
                f'/v2/turns/{tid_rec}/snapshot?action_id=act-ws0-pg17-redacted',
                headers=auth_hdr(SUB_U),
            )
            assert snap_rec.status_code == 200, snap_rec.text
            snap_rec_json = snap_rec.json()
            assert SENTINEL_SECRET not in json.dumps(snap_rec_json)
            assert snap_rec_json['action_reconciliation']['outcome'] == 'SAVED'
            assert snap_rec_json['action_reconciliation']['redacted'] is True
            print(f'PASS 11: [WS-0 P01-P10 & R01-R05] 4-End Cross-Stack ({",".join(t for t, _ in client_probes)} + Python + PG17) OK')

            # =========================================================================
            # 12. P0-FIX-5 Real PG17 Integration:
            #   (a) after_seq > 0 reconnect 410 Gone on memory_epoch drift & silent root revocation
            #   (b) returning user cold-start memory_epoch=None receives authoritative memory_epoch
            #   (c) single-item memory erasure TripDerivedItemHook invokes cj_v4_cleanup_erase_roots
            # =========================================================================
            from cj_cleanup.coordinator import Coordinator as CleanupCoordinator
            from cj_cleanup.core import encode as cleanup_encode, digest as cleanup_digest
            from cj_cleanup.hooks_v1_1 import Selection as CleanupSelection
            from cj_cleanup.registry import freeze as cleanup_registry_freeze
            from cj_cleanup.store import Store as CleanupStore
            from cj_memory_withdrawal.item_cleanup import TripDerivedItemHook as MemoryTripItemHook

            # 12a. Reconnect after_seq > 0 after root revocation (bump_epoch=False) & epoch drift (bump_epoch=True)
            live_ep_12 = store.read_memory_epoch(USER_U).epoch
            r_12a = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p05-pg17-reconnect-1',
                    episode_id='ep_p05_pg17_reconnect_1',
                    view={'device_alias': 'ios-p05', 'view_id': 'v-p05', 'revision': 1},
                    memory_epoch=live_ep_12,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_12a.status_code == 200, r_12a.text
            tid_12a = r_12a.json()['turn_id']
            secret_12a = 'SYNTHETIC_P05_PG17_RECONNECT Rosewood #4401'
            root_12a = 'pg-p05-reconnect-root-1'
            store.append_event(USER_U, tid_12a, 'verified_block', {'text': secret_12a}, item_root_ids=(root_12a,))
            store.append_event(USER_U, tid_12a, 'verified_block', {'text': 'Public metro transfer note'})
            store.append_event(USER_U, tid_12a, 'end', {'outcome': 'done'})

            # Clean reconnect returns 200 with seq 2..3
            r_clean_reconn = client.get(
                f'/v2/turns/{tid_12a}/events?after_seq=1',
                headers=auth_hdr(SUB_U),
            )
            assert r_clean_reconn.status_code == 200, r_clean_reconn.text
            assert [ev['seq'] for ev in r_clean_reconn.json()['events']] == [2, 3]

            # Revoke root_12a WITHOUT bumping epoch -> after_seq=1 MUST return HTTP 410 Gone!
            store.revoke_roots(USER_U, (root_12a,), reason='memory_erasure', bump_epoch=False)
            r_410_tombstone = client.get(
                f'/v2/turns/{tid_12a}/events?after_seq=1',
                headers=auth_hdr(SUB_U),
            )
            assert r_410_tombstone.status_code == 410, r_410_tombstone.text
            assert r_410_tombstone.json()['error']['code'] == 'CURSOR_EXPIRED'
            # Snapshot recovery returns seq=1 tombstoned with zero sentinel plaintext
            r_snap_12a = client.get(f'/v2/turns/{tid_12a}/snapshot', headers=auth_hdr(SUB_U))
            assert r_snap_12a.status_code == 200, r_snap_12a.text
            assert secret_12a not in r_snap_12a.text
            assert r_snap_12a.json()['events'][0]['tombstone'] is True
            assert r_snap_12a.json()['events'][0]['payload'] is None

            # Also verify memory_epoch drift ALONE (no revoked root on this turn) forces 410 Gone on after_seq=1
            r_12b = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p05-pg17-reconnect-2',
                    episode_id='ep_p05_pg17_reconnect_2',
                    view={'device_alias': 'ios-p05', 'view_id': 'v-p05', 'revision': 2},
                    memory_epoch=live_ep_12,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_12b.status_code == 200, r_12b.text
            tid_12b = r_12b.json()['turn_id']
            store.append_event(USER_U, tid_12b, 'verified_block', {'text': 'Part 1'})
            store.append_event(USER_U, tid_12b, 'verified_block', {'text': 'Part 2'})
            store.revoke_roots(USER_U, ('pg-p05-unrelated-root',), reason='memory_erasure', bump_epoch=True)
            r_410_drift = client.get(
                f'/v2/turns/{tid_12b}/events?after_seq=1',
                headers=auth_hdr(SUB_U),
            )
            assert r_410_drift.status_code == 410, r_410_drift.text

            # 12b. Returning user cold-start with memory_epoch=None gets authoritative epoch from bridge!
            live_ep_after = store.read_memory_epoch(USER_U).epoch
            assert isinstance(live_ep_after, int) and live_ep_after >= 1
            r_cold_null = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p05-pg17-cold-null',
                    episode_id='ep_p05_pg17_cold_null',
                    view={'device_alias': 'ios-p05', 'view_id': 'v-p05-cold', 'revision': 1},
                    memory_epoch=None,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_cold_null.status_code == 200, r_cold_null.text
            cold_json = r_cold_null.json()
            assert cold_json['memory_epoch'] == live_ep_after, cold_json
            # Idempotent replay also returns authoritative memory_epoch
            r_cold_replay = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p05-pg17-cold-null',
                    episode_id='ep_p05_pg17_cold_null',
                    view={'device_alias': 'ios-p05', 'view_id': 'v-p05-cold', 'revision': 1},
                    memory_epoch=None,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_cold_replay.status_code == 200, r_cold_replay.text
            assert r_cold_replay.json()['memory_epoch'] == live_ep_after

            # 12c. Real PG17 single-item memory erasure via TripDerivedItemHook -> cj_v4_cleanup_erase_roots!
            single_item_id = 'mem-p05-single-item-erase'
            single_source_id = 'src-p05-single-item-erase'
            single_item_uuid = coerce_v4_uuid(single_item_id)
            single_source_uuid = coerce_v4_uuid(single_source_id)
            secret_12c = 'SYNTHETIC_P05_SINGLE_ITEM_SECRET Rosewood #7788'

            # Anchor both a v4 payload (via event) and a decision slot under single_item_id
            r_12c = client.post(
                '/v2/turns',
                json=dict(
                    base_body,
                    request_id='req-p05-pg17-single-erase',
                    episode_id='ep_p05_pg17_single_erase',
                    view={'device_alias': 'ios-p05', 'view_id': 'v-p05-erase', 'revision': 1},
                    memory_epoch=live_ep_after,
                ),
                headers=auth_hdr(SUB_U),
            )
            assert r_12c.status_code == 200, r_12c.text
            tid_12c = r_12c.json()['turn_id']
            store.append_event(
                USER_U,
                tid_12c,
                'verified_block',
                {'text': secret_12c},
                item_root_ids=(single_item_id,),
            )
            list_p05_erase = uuid.uuid4()
            store.put_decision_slots(
                USER_U,
                list_p05_erase,
                [
                    DecisionSlotInput(
                        1,
                        {'venue': 'Rosewood P05', 'item_ref': 'item_rosewood_p05'},
                        [single_item_uuid],
                        [],
                        True,
                    ),
                    DecisionSlotInput(
                        2,
                        {'venue': 'Public Hotel P05', 'item_ref': 'item_public_p05'},
                        [coerce_v4_uuid('public-unrelated-root-p05')],
                        [],
                        True,
                    ),
                ],
            )

            # Set up a real frozen cleanup operation + in_progress step for business/trip-authoritative as cj_local_cleanup
            op_id_12c = 'op-p05-single-item-erase'
            sub_digest_12c = _h(USER_U)
            selection_12c = CleanupSelection(kind='memory', item_id=single_item_id, item_version=1, scope_epoch=live_ep_after)
            plan_12c = {
                'business/trip-authoritative': {
                    'domain_scope': TRIP_U,
                    'selection': selection_12c.to_dict(),
                },
            }
            cleanup_store = CleanupStore(
                lambda: psycopg.connect(**dict(config, user='cj_local_cleanup')),
                sub_digest_12c,
                lambda _stage: None,
            )
            cleanup_registry = cleanup_registry_freeze(
                cleanup_encode(
                    {
                        'version': 'p05-trip-item',
                        'stores': [
                            {
                                'id': 'business',
                                'objects': [{'id': 'trip-authoritative', 'cleanup_protocol': 'CLEANUP@1.1'}],
                            },
                        ],
                    },
                ),
                ('business/trip-authoritative',),
                versions=('CLEANUP@1.1',),
            )
            hook_12c = MemoryTripItemHook(cleanup_store, USER_U)
            coordinator_12c = CleanupCoordinator(
                cleanup_store,
                lambda: cleanup_registry,
                {'business/trip-authoritative': hook_12c},
            )
            coordinator_12c.create(op_id_12c, cleanup_digest(b'p05-single-item'), 'memory', plan_12c)
            req_12c = coordinator_12c.request(op_id_12c, 'business/trip-authoritative', TRIP_U, selection_12c)
            cleanup_store.intent(req_12c)
            assoc_12c = {
                'selection': {'item_id': single_item_id},
                'source_refs': [{'source_id': single_source_id}],
            }
            with cleanup_store.transaction(op_id_12c) as cur_12c:
                cur_12c.execute(
                    "SELECT set_config('cj.cleanup_scope', %s, true), set_config('cj.cleanup_purpose', 'memory', true)",
                    (TRIP_U,),
                )
                hook_12c.erase(cur_12c, req_12c, assoc_12c)

            # Verify in PG17: payload physically blanked, both roots revoked, slot 1 tombstoned, slot 2 kept at ordinal 2!
            with owner() as conn:
                revoked_rows = conn.execute(
                    'SELECT root_id, reason FROM public.cj_v4_revoked_root WHERE scope = %s AND root_id = ANY(%s::uuid[])',
                    (TRIP_U, [single_item_uuid, single_source_uuid]),
                ).fetchall()
                assert {row[0] for row in revoked_rows} == {single_item_uuid, single_source_uuid}, revoked_rows
                assert all(row[1] == 'memory_erasure' for row in revoked_rows), revoked_rows

                payload_rows = conn.execute(
                    'SELECT payload_bytes, erased_at FROM public.cj_v4_payload_registry '
                    'WHERE scope = %s AND item_root_ids && %s::uuid[]',
                    (TRIP_U, [single_item_uuid]),
                ).fetchall()
                assert payload_rows, 'expected anchored v4 payload rows'
                for p_bytes, erased_at in payload_rows:
                    assert p_bytes is None, 'v4 payload_bytes MUST be physically blanked to NULL'
                    assert erased_at is not None, 'v4 erased_at MUST be stamped'

                slot_rows = conn.execute(
                    'SELECT ordinal FROM public.cj_decision_slot '
                    'WHERE scope = %s AND list_id = %s ORDER BY ordinal',
                    (TRIP_U, list_p05_erase),
                ).fetchall()
                assert slot_rows == [(1,), (2,)], slot_rows

            projected_slots_12c = store.list_decision_slots(USER_U, list_p05_erase)
            assert [(s.ordinal, s.visible, s.tombstone, s.payload) for s in projected_slots_12c] == [
                (1, False, True, None),
                (2, True, False, {'venue': 'Public Hotel P05', 'item_ref': 'item_public_p05'}),
            ], projected_slots_12c

            snap_12c = client.get(f'/v2/turns/{tid_12c}/snapshot', headers=auth_hdr(SUB_U))
            assert snap_12c.status_code == 200, snap_12c.text
            assert secret_12c not in snap_12c.text
            assert snap_12c.json()['events'][0]['tombstone'] is True
            print('PASS 12: [P0-FIX-5 PG17] reconnect 410 drift/tombstone + cold-start epoch break + TripDerivedItemHook cj_v4_cleanup_erase_roots OK')
        finally:
            shared_pool.close()
            concurrent_pool.close()

    print('PASS ALL Build 109 Phase 1 Integration PG 17.11 end-to-end checks!')


if __name__ == '__main__':
    _main()
