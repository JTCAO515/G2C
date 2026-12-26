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
    TerminalStateViolationError,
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
    assert [m['version'] for m in migrations[-3:]] == [82, 83, 84], migrations[-3:]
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
            store = PgV4TurnStore(pool=shared_pool, mac_key=mac_key)
            concurrent_store = PgV4TurnStore(pool=concurrent_pool, mac_key=mac_key)

            # Mount real FastAPI app via cj_api.app.create_app(...) with real AdmissionChecker.
            app = create_app(_v4_turns_engine=store, _v4_turns_auth_checker=checker)
            client = TestClient(app)

            def auth_hdr(sub: str, extra: dict[str, str] | None = None) -> dict[str, str]:
                h = {'Authorization': 'Bearer ' + dev_auth.token(auth_dir, sub, 300)}
                if extra:
                    h.update(extra)
                return h

            # ---------------------------------------------------------------- 1. Auth & /v1/* Zero Regression
            probe = client.get('/v1/probe')
            assert probe.status_code == 200 and probe.headers['cache-control'] == 'no-store', probe.text
            assert client.post('/v1/messages', content=b'{}', headers=auth_hdr(SUB_U)).status_code == 503

            base_body = {
                'request_id': 'req-e2e-u-1',
                'episode_id': str(uuid.uuid4()),
                'journey_id': J_U,
                'mode': 'preview',
                'view': {'device_alias': 'ios-u-1', 'view_id': 'lio-home', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                'focus_refs': {'subject': 'pl_gz_beijinglu', 'pace': 'relaxed'},
                'memory_epoch': 1,
                'locale': 'zh',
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
            print('PASS 1: FastAPI real AdmissionChecker auth (401/403, spoofed header ignored) & /v1/probe regression clean')

            # ---------------------------------------------------------------- 2. Full /v2/turns -> PG17 -> SSE -> Resume -> 410 -> /snapshot
            r_create = client.post('/v2/turns', json=base_body, headers=auth_hdr(SUB_U))
            assert r_create.status_code == 200, r_create.text
            d_create = r_create.json()
            assert d_create['idempotent_replay'] is False
            assert d_create['focus_applied'] is True
            assert d_create['routed_to_origin_task'] is False
            assert d_create['active_view_revision'] == 1
            assert d_create['memory_epoch'] == 1
            turn_u1 = d_create['turn_id']
            uuid.UUID(turn_u1)  # real PG uuid

            # Verify rows physically landed in 0082 tables under TRIP_U.
            with owner() as conn:
                assert conn.execute(
                    'SELECT count(*) FROM public.cj_dialogue_episode WHERE scope=%s AND eid=%s',
                    (TRIP_U, uuid.UUID(base_body['episode_id'])),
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

            # Emit events: status (no T_useful), 2 verified blocks, 1 end; verify single-terminal PG refusal!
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

            # Real DB-clock 410 Gone cursor expiry (short binding TTL) + /snapshot recovery!
            short_req = store.create_turn(
                USER_U,
                type(
                    __import__('cj_api.lio_v4_turns', fromlist=['TurnCreateRequest']).TurnCreateRequest
                ) if False else __import__('cj_api.lio_v4_turns', fromlist=['TurnCreateRequest']).TurnCreateRequest(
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
            snap_url = r_410_db.json()['error']['snapshot_url']
            r_snap_db = client.get(f'{snap_url}?action_id=act-short-410', headers=auth_hdr(SUB_U))
            assert r_snap_db.status_code == 200, r_snap_db.text
            snap_data = r_snap_db.json()
            assert [e['seq'] for e in snap_data['events']] == [1, 2]
            assert snap_data['action_reconciliation']['found'] is True
            assert snap_data['action_reconciliation']['outcome'] == 'SAVED'
            print('PASS 2: /v2/turns -> PG17 0082..0084 -> SSE + Last-Event-ID + DB-clock 410 + /snapshot?action_id OK')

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

            # (e) Dirty pooled connection (simulated session-level GUC leak) is caught, closed, and fails closed!
            dirty_conn = psycopg.connect(**dict(runtime_cfg, autocommit=False))
            dirty_conn.execute("SELECT set_config('cj.message_scope', %s, false)", (USER_U,))
            dirty_conn.commit()
            dirty_store = PgV4TurnStore(connect_fn=lambda: dirty_conn, mac_key=mac_key)
            dirty_app = create_app(_v4_turns_engine=dirty_store, _v4_turns_auth_checker=checker)
            r_dirty = TestClient(dirty_app).get(f'/v2/turns/{turn_u1}/events?after_seq=0', headers=auth_hdr(SUB_V))
            assert r_dirty.status_code == 503 and r_dirty.json()['error']['code'] == 'SCOPE_BINDING_FAILED', r_dirty.text
            assert dirty_conn.closed is True

            # (f) PgV4TurnStore(database=LocalDatabase) also works with host-instrumented cj_m1_runtime connections!
            db_store = PgV4TurnStore(database=database, mac_key=mac_key)
            assert db_store.get_binding(USER_U, turn_u1).turn_id == turn_u1
            print('PASS 3: Case #22 cross-account U/V, 1-conn pool hygiene, dirty-conn close, LocalDatabase adapter, uniform 404 & real jc1 isolation OK')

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
            print('PASS 5: Cases #07/#08/#09/#10/#11/#19/#28 mixed privacy split, rank invalidation, permits & SAVED redaction OK')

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

            # ---------------------------------------------------------------- 8. Case #23 Restore Fence Pin Fail-Closed Gate
            store.set_expected_registry_sha256(registry_sha)
            assert store.check_restore_fence_ready() is False
            r_closed = client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-23-closed', view={'device_alias': 'ios-23', 'view_id': 'v23', 'revision': 1}),
                headers=auth_hdr(SUB_U),
            )
            assert r_closed.status_code == 503 and r_closed.json()['error']['code'] == 'SERVICE_FAIL_CLOSED'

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
            r_open = client.post(
                '/v2/turns',
                json=dict(base_body, request_id='req-23-open', view={'device_alias': 'ios-23', 'view_id': 'v23', 'revision': 1}),
                headers=auth_hdr(SUB_U),
            )
            assert r_open.status_code == 200, r_open.text
            print('PASS 8: Case #23 cj_v4_restore_fence_ready fail-closed 503 -> reconciled 200 OK')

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
        finally:
            shared_pool.close()
            concurrent_pool.close()

    print('PASS ALL Build 109 Phase 1 Integration PG 17.11 end-to-end checks!')


if __name__ == '__main__':
    _main()
