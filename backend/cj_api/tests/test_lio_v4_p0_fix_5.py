"""P0-FIX-5 Backend Regression Suite (unittest.TestCase for CI `scripts/test.py`).

Covers:
1. WS0-P0-1: `after_seq > 0` reconnect enforces `memory_epoch` drift AND prior-slot tombstone/redaction
   detection -> raises `CursorExpiredError` / returns HTTP `410 Gone`, never leaking pre-erasure plaintext.
2. WS0-P0-2: `AccountDispatchPermitGate.checkout_slot` (`_checkout_refcount`) prevents `prune_idle_slots`
   and `_evict_overflow_locked` from evicting a checked-out slot during concurrent exclusive/shared lock use.
3. WS0-P0-5: Returning user cold-start `POST /v2/turns` with `memory_epoch: null` receives authoritative
   `snap.memory_epoch` in BOTH fresh response and idempotent replay, breaking cold-start deadlock while
   preserving fail-closed `stop` on the first mismatched turn.
4. P1-12(b): Single-item memory erasure `TripDerivedItemHook.erase()` invokes
   `public.cj_v4_cleanup_erase_roots(scope, root_uuids::uuid[], 'memory_erasure')` for deduplicated
   coerced `[item_id, *source_refs]` in batches of 512 (and skips cleanly on pre-0083 schemas).
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
import unittest
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_api.lio_v4 import (
    AccountDispatchPermitGate,
    CommittedReceipt,
    CurrentAccountFenceState,
    DispatchChannel,
    DispatchSnapshot,
    MemoryEpochState,
    ProvenanceClosure,
    ReceiptDisplayField,
)
from cj_api.lio_v4_turns import (
    CursorExpiredError,
    FocusLegInput,
    InMemoryFenceAuthorizer,
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
)
from cj_memory_withdrawal.item_cleanup import TripDerivedItemHook, _coerce_v4_root_uuid

SENTINEL_SECRET = 'SYNTHETIC_P0_FIX_5 Rosewood Suite #9912'


def _make_request(
    *,
    request_id: str,
    episode_id: str,
    revision: int = 1,
    memory_epoch: int | None = 1,
    action_id: str | None = None,
) -> TurnCreateRequest:
    return TurnCreateRequest(
        request_id=request_id,
        episode_id=episode_id,
        journey_id=None,
        mode='preview',
        view=ViewGenerationInput(device_alias='ios_p05', view_id='v_p05', revision=revision),
        legs=(FocusLegInput(leg_no=1, city_key='CN_110000'),),
        focus_refs={},
        memory_epoch=memory_epoch,
        locale='zh',
        input_ref=f'in_{request_id}',
        action_id=action_id,
    )


class TestWS0ReconnectEpochAndTombstone(unittest.TestCase):
    def test_after_seq_reconnect_returns_410_on_memory_epoch_drift(self) -> None:
        fence = InMemoryFenceAuthorizer()
        scope = 'local:p05-epoch-drift'
        fence.initialize_epoch(scope, 1)
        engine = V4TurnEngine(fence_authorizer=fence)

        created = engine.create_turn(scope, _make_request(request_id='req_e1', episode_id='ep_e1', memory_epoch=1))
        tid = created.turn_id
        engine.append_event(scope, tid, 'verified_block', {'text': SENTINEL_SECRET}, item_root_ids=('root-secret-1',))
        engine.append_event(scope, tid, 'verified_block', {'text': 'Public metro tip'})
        engine.append_event(scope, tid, 'end', {'outcome': 'done'})

        # Clean reconnect before revocation/drift returns seq > 1 normally.
        clean = engine.replay_events(scope, tid, after_seq=1)
        self.assertEqual([ev.seq for ev in clean.events], [2, 3])

        # Revoke root (bumps memory_epoch 1 -> 2) -> after_seq=1 reconnect MUST fail closed with CursorExpiredError!
        fence.revoke_roots(scope, ('root-secret-1',))
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=1)

        # Snapshot recovery returns seq=1 tombstoned with zero sentinel secret and live memory_epoch=2.
        snap = engine.authorized_snapshot(scope, tid)
        self.assertEqual(snap.memory_epoch, 2)
        self.assertTrue(snap.events[0].tombstone)
        self.assertIsNone(snap.events[0].payload)
        self.assertNotIn(SENTINEL_SECRET, str(snap.model_dump(mode='json')))

    def test_after_seq_reconnect_returns_410_even_when_prior_slot_tombstoned_without_epoch_bump(self) -> None:
        fence = InMemoryFenceAuthorizer()
        scope = 'local:p05-same-epoch-tombstone'
        fence.initialize_epoch(scope, 2)
        engine = V4TurnEngine(fence_authorizer=fence)

        created = engine.create_turn(scope, _make_request(request_id='req_t1', episode_id='ep_t1', memory_epoch=2))
        tid = created.turn_id
        engine.append_event(scope, tid, 'verified_block', {'text': SENTINEL_SECRET}, item_root_ids=('root-silent-1',))
        engine.append_event(scope, tid, 'verified_block', {'text': 'Benign part 2'})

        # Simulate root revocation without incrementing memory_epoch (e.g., direct root deny insert).
        with fence._lock:
            fence._denied_roots.setdefault(scope, set()).add('root-silent-1')

        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=1)

    def test_after_seq_reconnect_returns_410_when_prior_receipt_turned_redacted(self) -> None:
        fence = InMemoryFenceAuthorizer()
        scope = 'local:p05-redacted-receipt'
        fence.initialize_epoch(scope, 2)
        engine = V4TurnEngine(fence_authorizer=fence)

        created = engine.create_turn(
            scope,
            _make_request(request_id='req_r1', episode_id='ep_r1', memory_epoch=2, action_id='act_r1'),
        )
        tid = created.turn_id
        engine.append_event(
            scope,
            tid,
            'receipt',
            {'action_id': 'act_r1', 'outcome': 'SAVED', 'display_summary': SENTINEL_SECRET},
            item_root_ids=('root-rec-1',),
        )
        engine.append_event(scope, tid, 'end', {'outcome': 'saved'})

        # Clean reconnect works before revocation.
        clean_rec = engine.replay_events(scope, tid, after_seq=1)
        self.assertEqual([ev.seq for ev in clean_rec.events], [2])

        # Mark receipt root denied without epoch bump -> prior seq=1 turns redacted -> MUST raise CursorExpiredError!
        with fence._lock:
            fence._denied_roots.setdefault(scope, set()).add('root-rec-1')
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=1)


class TestPermitGateCheckoutRefcount(unittest.TestCase):
    def test_checked_out_slot_cannot_be_evicted_by_prune_or_overflow(self) -> None:
        gate = AccountDispatchPermitGate(
            idle_slot_ttl_seconds=0.001,
            max_account_slots=1,
        )
        scope_a = 'local:p05-acct-a'
        scope_b = 'local:p05-acct-b'
        scope_c = 'local:p05-acct-c'

        with gate.checkout_slot(scope_a) as slot_a:
            self.assertEqual(slot_a._checkout_refcount, 1)
            # Touching other accounts with max_account_slots=1 triggers _evict_overflow_locked.
            with gate.checkout_slot(scope_b):
                pass
            with gate.checkout_slot(scope_c):
                pass
            time.sleep(0.005)
            # Explicit idle prune after TTL MUST NOT evict checked-out slot_a!
            gate.prune_idle_slots()
            with gate.checkout_slot(scope_a) as slot_a_again:
                self.assertIs(slot_a_again, slot_a)
                self.assertEqual(slot_a._checkout_refcount, 2)

        # Once refcount drops to 0 and TTL elapses, pruning removes it cleanly.
        self.assertEqual(slot_a._checkout_refcount, 0)
        time.sleep(0.005)
        evicted = gate.prune_idle_slots()
        self.assertGreaterEqual(evicted, 1)

    def test_concurrent_exclusive_and_overflow_never_split_brain_locks(self) -> None:
        gate = AccountDispatchPermitGate(idle_slot_ttl_seconds=0.001, max_account_slots=1)
        scope_a = 'local:p05-race-a'
        snap = DispatchSnapshot(
            dispatch_id='disp_p05_race',
            account_scope=scope_a,
            principal_id='iss:local|sub:p05-race-a',
            memory_epoch=1,
            provenance=ProvenanceClosure(
                item_root_ids=frozenset(),
                rank_root_ids=frozenset(),
                provenance_complete=True,
            ),
        )
        current_state = CurrentAccountFenceState(
            account_scope=scope_a,
            principal_id='iss:local|sub:p05-race-a',
            memory_epoch_state=MemoryEpochState(epoch=1, initialized=True, active=True),
            consent_state='granted',
        )
        exclusive_entered = threading.Event()
        release_exclusive = threading.Event()
        shared_entered_while_exclusive = threading.Event()
        errors: list[BaseException] = []

        def hold_exclusive() -> None:
            try:
                with gate.exclusive_permit(scope_a, timeout_seconds=5.0):
                    exclusive_entered.set()
                    release_exclusive.wait(timeout=5.0)
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        def flood_and_prune() -> None:
            try:
                for idx in range(40):
                    with gate.checkout_slot(f'local:p05-other-{idx}'):
                        pass
                    gate.prune_idle_slots()
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        def try_shared() -> None:
            try:
                exclusive_entered.wait(timeout=5.0)
                with gate.shared_permit(
                    scope_a,
                    DispatchChannel.LLM_REQUEST,
                    snapshot=snap,
                    fetch_current_state=lambda: current_state,
                    timeout_seconds=5.0,
                ):
                    if not release_exclusive.is_set():
                        shared_entered_while_exclusive.set()
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        t_exc = threading.Thread(target=hold_exclusive)
        t_flood = threading.Thread(target=flood_and_prune)
        t_sh = threading.Thread(target=try_shared)
        t_exc.start()
        self.assertTrue(exclusive_entered.wait(timeout=5.0))
        t_flood.start()
        t_sh.start()
        t_flood.join(timeout=5.0)
        # While exclusive is still held, shared MUST remain blocked on the exact same slot!
        self.assertFalse(shared_entered_while_exclusive.is_set())
        release_exclusive.set()
        t_exc.join(timeout=5.0)
        t_sh.join(timeout=5.0)
        self.assertEqual(errors, [])
        self.assertFalse(shared_entered_while_exclusive.is_set())

    def test_committed_receipt_sync_and_async_hold_checkout_refcount_against_eviction_and_exclusive(self) -> None:
        gate = AccountDispatchPermitGate(idle_slot_ttl_seconds=0.001, max_account_slots=1)
        scope_a = 'local:p05-receipt-race'
        principal_a = 'iss:local|sub:p05-receipt-race'
        current_state = CurrentAccountFenceState(
            account_scope=scope_a,
            principal_id=principal_a,
            memory_epoch_state=MemoryEpochState(epoch=1, initialized=True, active=True),
            consent_state='granted',
        )
        receipt_sync = CommittedReceipt(
            action_id='act_sync_p05',
            status='SAVED',
            trip_version=1,
            basis_id='basis_1',
            display_fields=(
                ReceiptDisplayField(
                    key='summary',
                    text='Saved hotel stop',
                    provenance=ProvenanceClosure(
                        item_root_ids=frozenset({'root_receipt_sync'}),
                        rank_root_ids=frozenset(),
                        provenance_complete=True,
                    ),
                ),
            ),
            snapshot_memory_epoch=1,
        )

        # 1. Sync dispatch_committed_receipt holds checkout_refcount so concurrent overflow/prune
        #    cannot evict the slot OR let exclusive_permit split-brain onto a fresh slot!
        sync_in_fetch = threading.Event()
        allow_sync_finish = threading.Event()
        exclusive_entered_during_sync = threading.Event()
        errors: list[BaseException] = []

        def fetch_sync() -> CurrentAccountFenceState:
            sync_in_fetch.set()
            allow_sync_finish.wait(timeout=5.0)
            return current_state

        def run_sync_receipt() -> None:
            try:
                projected = gate.dispatch_committed_receipt(
                    scope_a,
                    principal_a,
                    DispatchChannel.SSE_REPLAY,
                    receipt_sync,
                    fetch_current_state=fetch_sync,
                    timeout_seconds=5.0,
                )
                self.assertEqual(projected.status, 'SAVED')
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        def flood_prune_and_exclusive() -> None:
            try:
                sync_in_fetch.wait(timeout=5.0)
                for idx in range(30):
                    with gate.checkout_slot(f'local:p05-rec-other-{idx}'):
                        pass
                    gate.prune_idle_slots()
                with gate.exclusive_permit(scope_a, timeout_seconds=5.0):
                    if not allow_sync_finish.is_set():
                        exclusive_entered_during_sync.set()
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        t_rec = threading.Thread(target=run_sync_receipt)
        t_race = threading.Thread(target=flood_prune_and_exclusive)
        t_rec.start()
        self.assertTrue(sync_in_fetch.wait(timeout=5.0))
        t_race.start()
        time.sleep(0.03)
        # Exclusive MUST stay blocked on the exact same checked-out slot while sync receipt is in flight.
        self.assertFalse(exclusive_entered_during_sync.is_set())
        allow_sync_finish.set()
        t_rec.join(timeout=5.0)
        t_race.join(timeout=5.0)
        self.assertEqual(errors, [])
        self.assertFalse(exclusive_entered_during_sync.is_set())

        # Boundary ledger MUST retain the dispatched receipt entry on the non-evicted slot!
        boundary_sync = gate.assess_already_dispatched(scope_a, revoked_root_ids=('root_receipt_sync',))
        self.assertTrue(boundary_sync.already_left_boundary)
        self.assertTrue(any(e.dispatch_id == 'receipt:act_sync_p05' for e in boundary_sync.dispatched_records))

        # 2. Async async_dispatch_committed_receipt ALSO holds checkout_refcount against eviction & exclusive!
        receipt_async = CommittedReceipt(
            action_id='act_async_p05',
            status='SAVED',
            trip_version=2,
            basis_id='basis_2',
            display_fields=(
                ReceiptDisplayField(
                    key='summary',
                    text='Saved dinner stop',
                    provenance=ProvenanceClosure(
                        item_root_ids=frozenset({'root_receipt_async'}),
                        rank_root_ids=frozenset(),
                        provenance_complete=True,
                    ),
                ),
            ),
            snapshot_memory_epoch=1,
        )

        async def _verify_async_receipt() -> None:
            in_fetch = asyncio.Event()
            release_fetch = asyncio.Event()
            exclusive_barge_in = False

            async def fetch_async() -> CurrentAccountFenceState:
                in_fetch.set()
                await asyncio.wait_for(release_fetch.wait(), timeout=5.0)
                return current_state

            task_receipt = asyncio.create_task(
                gate.async_dispatch_committed_receipt(
                    scope_a,
                    principal_a,
                    DispatchChannel.SSE_INITIAL,
                    receipt_async,
                    fetch_current_state=fetch_async,
                    timeout_seconds=5.0,
                )
            )
            await asyncio.wait_for(in_fetch.wait(), timeout=5.0)
            for idx in range(30):
                with gate.checkout_slot(f'local:p05-async-other-{idx}'):
                    pass
                gate.prune_idle_slots()

            async def try_exclusive() -> None:
                nonlocal exclusive_barge_in
                async with gate.async_exclusive_permit(scope_a, timeout_seconds=5.0):
                    if not release_fetch.is_set():
                        exclusive_barge_in = True

            task_exc = asyncio.create_task(try_exclusive())
            await asyncio.sleep(0.03)
            self.assertFalse(exclusive_barge_in)
            release_fetch.set()
            projected = await task_receipt
            await task_exc
            self.assertEqual(projected.status, 'SAVED')
            self.assertFalse(exclusive_barge_in)

        asyncio.run(_verify_async_receipt())
        boundary_after = gate.assess_already_dispatched(scope_a, revoked_root_ids=('root_receipt_async',))
        self.assertTrue(boundary_after.already_left_boundary)
        self.assertTrue(any(e.dispatch_id == 'receipt:act_async_p05' for e in boundary_after.dispatched_records))


class TestColdStartMemoryEpochDeadlockBreak(unittest.TestCase):
    def test_returning_user_cold_start_null_epoch_receives_authoritative_epoch(self) -> None:
        fence = InMemoryFenceAuthorizer()
        scope = 'local:p05-cold-start'
        fence.initialize_epoch(scope, 4)
        engine = V4TurnEngine(fence_authorizer=fence)
        class _MinimalBridge:
            def execute_plan_for_turn(
                self,
                eng: V4TurnEngine,
                sc: str,
                turn_id: str,
                _plan_req: object,
                *,
                mode: str,
                require_epoch_match: bool,
                expected_epoch: int | None,
            ) -> None:
                live = eng.read_fence_snapshot(sc).memory_epoch
                if require_epoch_match and expected_epoch != live:
                    eng.append_event(sc, turn_id, 'stop', {'reason': 'memory_epoch_mismatch'})
                    return
                eng.append_event(sc, turn_id, 'verified_block', {'text': f'Synced {mode}'})
                eng.append_event(sc, turn_id, 'end', {'outcome': 'done'})

        with patch.dict(os.environ, {'CJ_ENV': 'local'}):
            # 1) Bridged path: returning user cold-start memory_epoch=None stops fail-closed
            #    AND returns authoritative memory_epoch=4 (both fresh and idempotent replay).
            app = create_app(
                _v4_turns_engine=engine,
                _v4_turns_scope_resolver=lambda _req: scope,
                _v4_turns_execution_bridge=_MinimalBridge(),
                _v4_turns_plan_request_factory=lambda _s, _b, _c: {'ok': True},
            )
            client = TestClient(app)

            body_null = {
                'request_id': 'req_p05_cold_1',
                'episode_id': 'ep_p05_cold_1',
                'journey_id': None,
                'mode': 'preview',
                'view': {'device_alias': 'ios_p05', 'view_id': 'v_p05_cold', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
                'focus_refs': {},
                'memory_epoch': None,
                'locale': 'zh',
                'input_ref': 'in_cold_1',
            }
            r1 = client.post('/v2/turns', json=body_null)
            self.assertEqual(r1.status_code, 200, r1.text)
            data1 = r1.json()
            self.assertEqual(data1['status'], 'stopped')
            self.assertEqual(data1['memory_epoch'], 4)

            r1_replay = client.post('/v2/turns', json=body_null)
            self.assertEqual(r1_replay.status_code, 200, r1_replay.text)
            data1_replay = r1_replay.json()
            self.assertTrue(data1_replay['idempotent_replay'])
            self.assertEqual(data1_replay['memory_epoch'], 4)

            body_synced = dict(
                body_null,
                request_id='req_p05_cold_2',
                view={'device_alias': 'ios_p05', 'view_id': 'v_p05_cold', 'revision': 2},
                memory_epoch=data1['memory_epoch'],
                input_ref='in_cold_2',
            )
            r2 = client.post('/v2/turns', json=body_synced)
            self.assertEqual(r2.status_code, 200, r2.text)
            self.assertEqual(r2.json()['status'], 'completed')
            self.assertEqual(r2.json()['memory_epoch'], 4)

            # 2) Unbridged path (no plan_request_factory): cold-start null STILL returns authoritative epoch=4!
            app_nobridge = create_app(
                _v4_turns_engine=engine,
                _v4_turns_scope_resolver=lambda _req: scope,
            )
            client_nb = TestClient(app_nobridge)
            body_nb = dict(
                body_null,
                request_id='req_p05_cold_nb',
                view={'device_alias': 'ios_p05', 'view_id': 'v_p05_cold_nb', 'revision': 1},
            )
            r_nb = client_nb.post('/v2/turns', json=body_nb)
            self.assertEqual(r_nb.status_code, 200, r_nb.text)
            self.assertEqual(r_nb.json()['memory_epoch'], 4)


class _FakeCleanupCursor:
    def __init__(self, *, has_v4_proc: bool) -> None:
        self.has_v4_proc = has_v4_proc
        self.executed: list[tuple[str, object]] = []
        self._next_one: tuple[object, ...] | None = None
        self._next_all: list[tuple[object, ...]] = []

    def execute(self, sql: str, params: object = None) -> None:
        self.executed.append((sql, params))
        if "to_regprocedure('public.cj_v4_cleanup_erase_roots" in sql:
            self._next_one = (self.has_v4_proc,)
        elif 'SELECT public.cj_v4_cleanup_erase_roots' in sql:
            self._next_one = ({'roots_revoked': 1, 'payloads_erased': 1},)
        elif 'SELECT proposal_id FROM cj_trip_proposal' in sql:
            self._next_all = []
        else:
            self._next_one = None

    def fetchone(self) -> tuple[object, ...] | None:
        return self._next_one

    def fetchall(self) -> list[tuple[object, ...]]:
        return self._next_all


class _DummyStore:
    subject_digest = 'sub-digest-p05'


class TestSingleItemMemoryErasureV4Hook(unittest.TestCase):
    def test_trip_derived_item_hook_calls_cj_v4_cleanup_erase_roots_deduped_and_coerced(self) -> None:
        hook = TripDerivedItemHook(_DummyStore(), 'iss:local|sub:u-p05')
        cursor = _FakeCleanupCursor(has_v4_proc=True)
        raw_uuid = '11111111-2222-3333-4444-555555555555'
        assoc = {
            'selection': {'item_id': 'mem-item-rosewood'},
            'source_refs': [
                {'source_id': raw_uuid},
                {'source_id': 'mem-item-rosewood'},  # duplicate -> deduplicated
                {'source_id': 'src-doc-99'},
                {'source_id': '   '},  # blank -> skipped
            ],
        }
        hook.erase(cursor, request=None, association=assoc)
        v4_calls = [
            (sql, params)
            for sql, params in cursor.executed
            if 'public.cj_v4_cleanup_erase_roots' in sql and sql.startswith('SELECT public.')
        ]
        self.assertEqual(len(v4_calls), 1)
        scope_arg, roots_arg, reason_arg = v4_calls[0][1]
        self.assertEqual(scope_arg, hook.domain_scope)
        self.assertEqual(reason_arg, 'memory_erasure')
        self.assertEqual(
            roots_arg,
            [
                _coerce_v4_root_uuid('mem-item-rosewood'),
                UUID(raw_uuid),
                _coerce_v4_root_uuid('src-doc-99'),
            ],
        )

    def test_trip_derived_item_hook_batches_over_512_roots(self) -> None:
        hook = TripDerivedItemHook(_DummyStore(), 'iss:local|sub:u-p05-batch')
        cursor = _FakeCleanupCursor(has_v4_proc=True)
        assoc = {
            'selection': {'item_id': 'mem-root-0'},
            'source_refs': [{'source_id': f'src-{i}'} for i in range(1, 600)],
        }
        hook.erase(cursor, request=None, association=assoc)
        v4_calls = [
            params
            for sql, params in cursor.executed
            if sql.startswith('SELECT public.cj_v4_cleanup_erase_roots')
        ]
        self.assertEqual(len(v4_calls), 2)
        self.assertEqual(len(v4_calls[0][1]), 512)
        self.assertEqual(len(v4_calls[1][1]), 88)

    def test_trip_derived_item_hook_skips_v4_cleanup_on_pre_0083_schema(self) -> None:
        hook = TripDerivedItemHook(_DummyStore(), 'iss:local|sub:u-p05-pre83')
        cursor = _FakeCleanupCursor(has_v4_proc=False)
        assoc = {'selection': {'item_id': 'mem-legacy'}, 'source_refs': [{'source_id': 'src-1'}]}
        hook.erase(cursor, request=None, association=assoc)
        v4_calls = [
            sql
            for sql, _ in cursor.executed
            if sql.startswith('SELECT public.cj_v4_cleanup_erase_roots')
        ]
        self.assertEqual(v4_calls, [])


if __name__ == '__main__':
    unittest.main()
