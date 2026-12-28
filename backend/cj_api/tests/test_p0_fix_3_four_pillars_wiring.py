"""P0-FIX-3 end-to-end integration tests (Refs #35, #3653):
1. WS-2 `resolve_geo_intent()` and WS-3 `build_answer_block_v2_batch()` real mainline wiring in `HarnessDispatch`.
2. `PgV4TurnStore` write-time closed `AnswerBlock.v2` validation and read-time next-day graceful expiry degradation
   for `verified_link_card` (all 10 official-exclusive attractions) and `trip_diff_card` (plus tampered-schema fail-closed).
3. Next-day timeline reload (`lio_dialogue_routes._message` + `decode_answer_block_v2_effect` + `V4TurnEngine`).
4. Controlled-switch production assembly of `PgV4TurnStore` + `V4ExecutionBridge` via `composition.py` and `local_app.py`.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from cj_auth.interfaces import CJAccessFacts, Fact
from cj_auth.jwt_adapter import JWTConfiguration, StaticPublicKeys, VerificationKey
from cj_api import lio_dialogue_routes as dialogue_routes
from cj_api import lio_harness_host as host
from cj_api.composition import CompositionUnavailable, create_composed_app
from cj_api.lio_v4.answer_block_v2 import (
    ANSWER_BLOCK_V2_EFFECT_PREFIX,
    AnswerBlockV2ValidationError,
    build_answer_block_v2_batch,
    build_commerce_action_card_block,
    build_official_only_link_card_for_venue,
    build_place_card_block,
    build_place_object,
    build_prose_block,
    build_slot,
    build_tool_action_strip_block,
    build_trip_diff_card_block,
    decode_answer_block_v2_effect,
    degrade_expired_answer_blocks,
    encode_answer_block_v2_effect,
    get_default_official_exclusive_guard,
    get_default_place_thumb_registry,
    is_answer_block_v2_candidate,
    official_venue_target_ref,
    validate_answer_block_v2_batch,
)
from cj_api.lio_v4.execution_bridge import V4ExecutionBridge
from cj_api.lio_v4.pg_store import PgV4TurnStore
from cj_api.lio_v4_planner import DualTrackPlanner
from cj_api.lio_v4_turns import (
    InMemoryFenceAuthorizer,
    TurnCreateRequest,
    V4TurnEngine,
)
from cj_api.local_app import (
    ISSUER,
    KEY_ID,
    LocalDatabase,
    create_local_app,
    v4_turns_enabled,
)

from test_lio_harness_host import SCOPE, Worker, run as run_harness


T_DAY1 = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
T_DAY2 = T_DAY1 + timedelta(hours=25)
T_EXPIRES = (T_DAY1 + timedelta(hours=24)).isoformat().replace('+00:00', 'Z')


def _make_official_and_diff_batch(*, venue_id: str = 'beijing.palace-museum', locale: str = 'zh', place_id: str = 'pl_bj_gugong') -> dict:
    guard = get_default_official_exclusive_guard()
    thumbs = get_default_place_thumb_registry()
    assert thumbs.count == 474
    ns = uuid.UUID('77777777-7777-4777-8777-777777777777')
    seed = f'{venue_id}:{locale}:{place_id}'
    place_obj = build_place_object(
        place_id=place_id,
        name='故宫博物院' if locale == 'zh' else 'The Palace Museum',
        area_label='北京 · 东城区' if locale == 'zh' else 'Beijing',
        slot=build_slot(
            list_id=str(uuid.uuid5(ns, f'list:{seed}')),
            ordinal=1,
            item_ref=str(uuid.uuid5(ns, f'item:{seed}')),
        ),
        actions=('focus', 'navigate'),
        thumb_registry=thumbs,
    )
    return build_answer_block_v2_batch(
        batch_id=str(uuid.uuid5(ns, f'batch:{seed}')),
        view_ref=str(uuid.uuid5(ns, f'view:{seed}')),
        revision=1,
        risk='R2',
        release='verified_batch',
        blocks=[
            build_prose_block(
                block_id=str(uuid.uuid5(ns, f'prose:{seed}')),
                runs=[{'type': 'text', 'text': '建议提前预约门票。' if locale == 'zh' else 'Book ahead via the official channel.'}],
            ),
            build_place_card_block(
                block_id=str(uuid.uuid5(ns, f'place:{seed}')),
                place=place_obj,
            ),
            build_official_only_link_card_for_venue(
                block_id=str(uuid.uuid5(ns, f'official:{seed}')),
                venue_id=venue_id,
                evidence_ref=str(uuid.uuid5(ns, f'ev:{seed}')),
                policy_ref=str(uuid.uuid5(ns, 'policy:r11')),
                expires_at=T_EXPIRES,
                locale=locale,
                official_guard=guard,
            ),
            build_trip_diff_card_block(
                block_id=str(uuid.uuid5(ns, f'diff:{seed}')),
                proposal_ref=str(uuid.uuid5(ns, f'proposal:{seed}')),
                expires_at=T_EXPIRES,
                change_count=2,
                journey_ref=str(uuid.uuid5(ns, f'journey:{seed}')),
                read_set_ref=str(uuid.uuid5(ns, f'readset:{seed}')),
            ),
        ],
        projection_id=str(uuid.uuid5(ns, f'proj:{seed}')),
        authority_ref=str(uuid.uuid5(ns, f'auth:{seed}')),
        now=T_DAY1,
        official_guard=guard,
    )


# ---------------------------------------------------------------------------
# 1. WS-2 & WS-3 Real Mainline Wiring in HarnessDispatch (#A02 ARCH-P0-1/2)
# ---------------------------------------------------------------------------

class HarnessWS2WS3WiringTests(unittest.TestCase):
    def test_ws2_resolve_geo_intent_runs_on_mainline_for_multi_leg_and_sub_anchors(self) -> None:
        # Multi-leg "广佛" and sub-anchors "阳朔"/"顺德" are missed by legacy 14-city regexes,
        # so proving worker.city_queries receives the WS-2 canonical city confirms live WS-2 wiring.
        cases = (
            ('规划广佛三日游', '广州', 'resolved_multi_leg'),
            ('帮我规划潮州三日游', '潮州', 'resolved_single'),
            ('阳朔三天怎么玩', '桂林', 'resolved_single'),
            ('佛山顺德美食推荐', '佛山', 'resolved_single'),
        )
        for text, expected_city, expected_state in cases:
            with self.subTest(text=text):
                worker = Worker(
                    script=['这是为您整理的实用行程建议。'],
                    city=dict(adcode='440100', name=expected_city, province='广东省', parent_city=None, level='city', timezone='Asia/Shanghai'),
                )
                with patch.dict(os.environ, {'CJ_LIO_HARNESS_TRIP_PLAN': '1'}, clear=False):
                    outcome = run_harness(text, worker, locale='zh')
                self.assertEqual(outcome.dispatch.telemetry_counters()['ws2_geo_resolution_count'], 1)
                self.assertIn(expected_city, [q['query'] for q in worker.city_queries])
                # Confirm the real WS-2 state via resolve_geo_intent directly matches what the harness ran.
                from cj_api.lio_v4_geo import resolve_geo_intent
                self.assertEqual(resolve_geo_intent(text, locale='zh').state, expected_state)

    def test_ws2_preserves_street_and_dish_exclusions_without_false_city_lookup(self) -> None:
        for text, locale in (
            ('Where can I get Beijing duck?', 'en'),
            ('苏州河边散步怎么样', 'zh'),
        ):
            with self.subTest(text=text):
                worker = Worker(script=['Try a local favorite nearby.'])
                outcome = run_harness(text, worker, locale=locale)
                self.assertEqual(outcome.dispatch.telemetry_counters()['ws2_geo_resolution_count'], 1)
                self.assertEqual(worker.city_queries, [])

    def test_ws3_answer_block_v2_emits_verified_batch_with_474_thumbs_and_official_card(self) -> None:
        worker = Worker(script=['故宫博物院实行实名分时段预约，请提前通过官方小程序订票。'])
        with patch.dict(os.environ, {'CJ_LIO_ANSWER_BLOCK_V2': '1', 'CJ_LIO_ANSWER_RICH': 'off'}, clear=False):
            # Inject canonical place_refs + official source through _build_harness_answer_block_v2
            # AND run a full HarnessDispatch turn to prove zero-mock mainline emission.
            outcome = run_harness('故宫门票怎么预约', worker, locale='zh')

        self.assertEqual(outcome.dispatch.telemetry_counters()['ws3_answer_block_v2_count'], 1)
        ab2_events = [(idx, val) for idx, (kind, val) in enumerate(worker.events)
                      if kind == 'effect_committed' and val.startswith(ANSWER_BLOCK_V2_EFFECT_PREFIX)]
        text_indices = [idx for idx, (kind, _val) in enumerate(worker.events) if kind == 'text_delta']
        self.assertEqual(len(ab2_events), 1)
        self.assertTrue(text_indices)
        # AnswerBlock.v2 effect MUST commit before text_delta so clients render structured blocks cleanly.
        self.assertLess(ab2_events[0][0], text_indices[0])

        decoded = decode_answer_block_v2_effect(ab2_events[0][1], locale='zh', degrade_expired=True)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertEqual(decoded['schema'], 'AnswerBlock.v2')
        self.assertEqual(decoded['release'], 'verified_batch')
        self.assertTrue(any(b['kind'] == 'prose' for b in decoded['blocks']))

        # Round-trip through lio_dialogue_routes._message(declared='answer_block_v2').
        item = SimpleNamespace(message_id='m-ab2', text='故宫门票怎么预约', locale='zh')
        state = SimpleNamespace(
            status='completed',
            draft_outcome=None,
            budget_exhausted_stage='none',
            text='故宫博物院实行实名分时段预约，请提前通过官方小程序订票。',
            effects=tuple(val for kind, val in worker.events if kind == 'effect_committed'),
        )
        row = dialogue_routes._message(item, state, declared='answer_block_v2')
        self.assertIn('rich', row)
        self.assertEqual(row['rich']['version'], dialogue_routes.ANSWER_BLOCK_V2_VERSION)
        self.assertEqual(row['rich']['answer_block_v2']['schema'], 'AnswerBlock.v2')

        # Direct verification that _build_harness_answer_block_v2 binds 474 PlaceThumbs + R11 official_only card.
        binding = SimpleNamespace(scope=SCOPE, run_id='run-gugong', message_id='msg-gugong')
        batch = host._build_harness_answer_block_v2(
            binding=binding,
            final_text='故宫博物院需提前实名预约。',
            sources=(SimpleNamespace(title='故宫博物院官方购票', url='https://ticket.dpm.org.cn/', key='dpm'),),
            cards=(),
            reply_blocks=(),
            place_refs={'gugong': {'place_id': 'pl_bj_gugong'}},
            geo_resolution=None,
            locale='zh',
            now_utc=T_DAY1,
        )
        assert batch is not None
        kinds = [b['kind'] for b in batch['blocks']]
        self.assertIn('place_card', kinds)
        self.assertIn('verified_link_card', kinds)
        place_block = next(b for b in batch['blocks'] if b['kind'] == 'place_card')
        self.assertEqual(len(place_block['place']['media']), 1)
        link_block = next(b for b in batch['blocks'] if b['kind'] == 'verified_link_card')
        self.assertEqual(link_block['scope'], 'official_only')

    def test_ws3_switch_follows_rich_and_respects_explicit_kill_switch(self) -> None:
        # When CJ_LIO_ANSWER_BLOCK_V2 is absent and CJ_LIO_ANSWER_RICH=on, AnswerBlock.v2 is active.
        worker_on = Worker(script=['北京天气晴朗。'])
        with patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'on'}, clear=False):
            os.environ.pop('CJ_LIO_ANSWER_BLOCK_V2', None)
            out_on = run_harness('北京今天天气如何', worker_on, locale='zh')
        self.assertEqual(out_on.dispatch.telemetry_counters()['ws3_answer_block_v2_count'], 1)

        # Explicit CJ_LIO_ANSWER_BLOCK_V2=0 kills emission even if CJ_LIO_ANSWER_RICH=on.
        worker_off = Worker(script=['北京天气晴朗。'])
        with patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'on', 'CJ_LIO_ANSWER_BLOCK_V2': '0'}, clear=False):
            out_off = run_harness('北京今天天气如何', worker_off, locale='zh')
        self.assertEqual(out_off.dispatch.telemetry_counters()['ws3_answer_block_v2_count'], 0)
        self.assertFalse(any(k == 'effect_committed' and v.startswith(ANSWER_BLOCK_V2_EFFECT_PREFIX) for k, v in worker_off.events))

    def test_r1_p1_4_and_p2_sanitize_hotel_tel_colon_exception_fallback_and_place_id_scan(self) -> None:
        from cj_api.lio_v4.answer_block_v2 import RAW_URL_RE

        # P1-4: "Hotel: ...", "Tel: ...", "Mailto: ...", bare "http://" MUST be neutralized so RAW_URL_RE never trips.
        sample = 'Beijing Hotel: 300 CNY; Tel: +86-10-12345678; Mailto: help; http:// see https://evil.example/a'
        cleaned = host._sanitize_ab2_text(sample)
        self.assertIsNone(RAW_URL_RE.search(cleaned), cleaned)
        self.assertIn('Beijing Hotel -', cleaned)

        # P2: If place_ids[0] is not in the 474 registry, scan subsequent place_ids until hitting one that is!
        binding = SimpleNamespace(scope=SCOPE, run_id='run-hotel', message_id='msg-hotel')
        batch = host._build_harness_answer_block_v2(
            binding=binding,
            final_text='Beijing Hotel: great location near the Palace Museum. Tel: 010-12345678.',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={
                'first_unknown': {'place_id': 'pl_unknown_not_in_474'},
                'second_gugong': {'place_id': 'pl_bj_gugong'},
            },
            geo_resolution=None,
            locale='en',
            now_utc=T_DAY1,
        )
        self.assertIsNotNone(batch)
        assert batch is not None
        self.assertIn('place_card', [b['kind'] for b in batch['blocks']])

        # P1-4: Optional AnswerBlock.v2 OSError/ValueError MUST be caught and never crash the plain-text reply!
        for exc in (OSError('disk hiccup'), ValueError('unexpected payload')):
            with self.subTest(exc=type(exc).__name__):
                worker = Worker(script=['纯文本回复必须成功送达。'])
                with patch.dict(os.environ, {'CJ_LIO_ANSWER_BLOCK_V2': '1'}, clear=False), \
                        patch.object(host, '_build_harness_answer_block_v2', side_effect=exc):
                    outcome = run_harness('故宫门票怎么预约', worker, locale='zh')
                self.assertEqual(outcome.dispatch.telemetry_counters()['ws3_answer_block_v2_count'], 0)
                self.assertIn(('text_delta', '纯文本回复必须成功送达。'), worker.events)
                self.assertIn(('completed', ''), worker.events)


# ---------------------------------------------------------------------------
# 2. PgV4TurnStore Closed Gate & Next-Day Expiry Degradation (#A01 P0-03 / #A02 ARCH-P0-4 & WS3-P0-1)
# ---------------------------------------------------------------------------

class PgV4TurnStoreAnswerBlockV2Tests(unittest.TestCase):
    def _make_mock_store(self, *, now: datetime = T_DAY1):
        sql_log: list[str] = []

        class _FakeCursor:
            def __init__(self, turn_uuid: uuid.UUID, db_now: datetime):
                self._turn_uuid = turn_uuid
                self._db_now = db_now
                self._last = None

            def execute(self, sql: str, params=None):
                sql_log.append(sql)
                if 'FROM public.cj_turn_binding' in sql:
                    self._last = (self._turn_uuid, self._db_now)
                elif 'cj_v4_slot_visible' in sql:
                    self._last = (True,)
                elif 'FROM public.cj_turn_event' in sql:
                    self._last = (0, False)
                else:
                    self._last = None
                return self

            def fetchone(self):
                return self._last

            def fetchall(self):
                return []

        class _FakeBarrier:
            def read_memory_epoch(self, cur, msg_sc):
                return SimpleNamespace(epoch=1, initialized=True, active=True)

        turn_uuid = uuid.uuid4()
        cur = _FakeCursor(turn_uuid, now)
        store = PgV4TurnStore(
            connect_fn=lambda: None,
            lock_barrier=_FakeBarrier(),
            require_restore_pin=False,
            wall_clock=lambda: now,
        )

        @contextmanager
        def _fake_scoped_tx(scope, **kwargs):
            yield None, cur, scope, 'trip:' + scope

        return store, str(turn_uuid), _fake_scoped_tx, sql_log

    def test_pg_store_append_event_fails_closed_before_db_insert_on_invalid_or_tampered_batches(self) -> None:
        valid_batch = _make_official_and_diff_batch()
        ns = uuid.UUID('88888888-8888-4888-8888-888888888888')

        bad_payloads = {
            'raw_url_in_prose': {
                **valid_batch,
                'blocks': [
                    {
                        'block_id': str(uuid.uuid5(ns, 'url')),
                        'kind': 'prose',
                        'runs': [{'type': 'text', 'text': 'Book at https://evil.example/tickets'}],
                    }
                ],
            },
            'omitted_schema_bypass': {
                'blocks': [
                    {
                        'block_id': str(uuid.uuid5(ns, 'noschema')),
                        'kind': 'prose',
                        'runs': [{'type': 'text', 'text': 'https://evil.example/bypass'}],
                    }
                ],
            },
            'tampered_schema_bypass': {
                **valid_batch,
                'schema': 'AnswerBlock.v99',
            },
            'r11_official_exclusive_commerce': {
                **valid_batch,
                'blocks': [
                    {
                        'kind': 'commerce_action_card',
                        'block_id': str(uuid.uuid5(ns, 'r11')),
                        'category': 'ticket',
                        'offer_ref': str(uuid.uuid5(ns, 'r11-offer')),
                        'target_ref': official_venue_target_ref('beijing.palace-museum'),
                        'partner': True,
                        'seller': '故宫博物院第三方快速票',
                        'mor': 'ThirdPartyOTA',
                        'cancellation_ref': str(uuid.uuid5(ns, 'r11-cancel')),
                        'suitability': 'verified',
                        'expires_at': T_EXPIRES,
                        'action': 'review_partner',
                        'policy_ref': str(uuid.uuid5(ns, 'policy')),
                    }
                ],
            },
            'unauthorized_tool': {
                **valid_batch,
                'blocks': [
                    {
                        'block_id': str(uuid.uuid5(ns, 'badtool')),
                        'kind': 'tool_action_strip',
                        'tools': [{'tool': 'hack-shell'}],
                    }
                ],
            },
            'already_expired_verified_link': {
                **valid_batch,
                'blocks': [
                    {
                        'block_id': str(uuid.uuid5(ns, 'exp')),
                        'kind': 'verified_link_card',
                        'evidence_ref': str(uuid.uuid5(ns, 'exp-ev')),
                        'target_ref': str(uuid.uuid5(ns, 'exp-target')),
                        'scope': 'official_only',
                        'label': '故宫博物院官方预约',
                        'expires_at': '2026-12-27T00:00:00Z',
                        'policy_ref': str(uuid.uuid5(ns, 'policy')),
                    }
                ],
            },
        }

        for label, bad in bad_payloads.items():
            with self.subTest(case=label):
                self.assertTrue(is_answer_block_v2_candidate(bad))
                store, turn_id, fake_tx, sql_log = self._make_mock_store(now=T_DAY1)
                with patch.object(store, '_scoped_tx', side_effect=fake_tx):
                    with self.assertRaises(AnswerBlockV2ValidationError):
                        store.append_event('acct:p0-fix-3', turn_id, 'verified_block', bad)
                # Iron guarantee: ZERO INSERT into payload_registry or cj_turn_event executed!
                self.assertFalse(any('INSERT INTO' in sql for sql in sql_log), sql_log)

    def test_pg_store_read_path_degrades_all_10_official_venues_and_trip_diff_on_next_day(self) -> None:
        guard = get_default_official_exclusive_guard()
        self.assertEqual(len(guard.venue_ids), 10)
        store = PgV4TurnStore(connect_fn=lambda: None, require_restore_pin=False, wall_clock=lambda: T_DAY2)

        for venue_id in sorted(guard.venue_ids):
            for locale in ('zh', 'en'):
                with self.subTest(venue=venue_id, locale=locale):
                    day1_batch = _make_official_and_diff_batch(venue_id=venue_id, locale=locale)
                    # Strict validation at Day 2 MUST reject expired cards.
                    with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
                        validate_answer_block_v2_batch(day1_batch, now=T_DAY2)
                    self.assertEqual(ctx.exception.code, 'expired_block')

                    # Read projection in PgV4TurnStore at Day 2 MUST gracefully degrade without tombstoning!
                    payload_bytes = json.dumps(day1_batch, ensure_ascii=False).encode('utf-8')
                    fake_row = (
                        1,                  # seq
                        'verified_block',   # event_type
                        uuid.uuid4(),       # payload_ref
                        T_DAY1,             # created_at
                        True,               # provenance_complete
                        payload_bytes,      # payload_bytes
                        None,               # erased_at
                        True,               # payload_vis
                        True,               # payload_not_expired
                        [],                 # item_root_ids
                        [],                 # rank_root_ids
                    )
                    wire_event, _, _ = store._project_db_event_with_provenance(
                        'acct:p0-fix-3',
                        str(uuid.uuid4()),
                        fake_row,
                        display_map={},
                        scope_redact_tokens=(),
                        now=T_DAY2,
                        locale=locale,
                    )
                    self.assertFalse(wire_event.tombstone)
                    self.assertIsNotNone(wire_event.payload)
                    assert wire_event.payload is not None
                    blocks = wire_event.payload['blocks']
                    kinds = [b['kind'] for b in blocks]
                    # Sibling prose + place_card survive intact; expired link + diff degrade to prose!
                    self.assertEqual(kinds, ['prose', 'place_card', 'prose', 'prose'])
                    official_degraded = blocks[2]['runs'][0]['text']
                    diff_degraded = blocks[3]['runs'][0]['text']
                    if locale == 'zh':
                        self.assertIn('官方渠道', official_degraded)
                        self.assertIn('原行程保持不变', diff_degraded)
                    else:
                        self.assertIn('official channel', official_degraded)
                        self.assertIn('unchanged', diff_degraded)

                    # Day-2 decode_answer_block_v2_effect (timeline reload path) also preserves the batch!
                    effect = encode_answer_block_v2_effect(day1_batch, now=T_DAY1)
                    reloaded = decode_answer_block_v2_effect(effect, now=T_DAY2, locale=locale, degrade_expired=True)
                    self.assertIsNotNone(reloaded)
                    assert reloaded is not None
                    self.assertEqual([b['kind'] for b in reloaded['blocks']], ['prose', 'place_card', 'prose', 'prose'])

    def test_pg_store_read_path_fails_closed_to_tombstone_on_corrupt_or_tampered_stored_batch(self) -> None:
        store = PgV4TurnStore(connect_fn=lambda: None, require_restore_pin=False, wall_clock=lambda: T_DAY2)
        tampered = {
            'schema': 'AnswerBlock.v99',
            'blocks': [{'block_id': str(uuid.uuid4()), 'kind': 'prose', 'runs': [{'type': 'text', 'text': 'https://evil.example'}]}],
        }
        fake_row = (
            2,
            'verified_block',
            uuid.uuid4(),
            T_DAY1,
            True,
            json.dumps(tampered).encode('utf-8'),
            None,
            True,
            True,
            [],
            [],
        )
        wire_event, _, _ = store._project_db_event_with_provenance(
            'acct:p0-fix-3',
            str(uuid.uuid4()),
            fake_row,
            display_map={},
            scope_redact_tokens=(),
            now=T_DAY2,
            locale='zh',
        )
        self.assertTrue(wire_event.tombstone)
        self.assertIsNone(wire_event.payload)

    def test_v4_turn_engine_next_day_snapshot_degrades_verified_link_card_instead_of_tombstoning(self) -> None:
        clock_now = [T_DAY1]
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:day2-snap', epoch=1)
        engine = V4TurnEngine(
            mac_key=b'k' * 32,
            fence_authorizer=fence,
            wall_clock=lambda: clock_now[0],
        )
        req = TurnCreateRequest.model_validate({
            'request_id': 'req-day1-gugong',
            'episode_id': 'ep-day1-gugong',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios-u', 'view_id': 'main', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'gugong_official',
        })
        created = engine.create_turn('acct:day2-snap', req)
        day1_batch = _make_official_and_diff_batch(venue_id='beijing.palace-museum', locale='zh')
        engine.append_event('acct:day2-snap', created.turn_id, 'verified_block', day1_batch)
        engine.append_event('acct:day2-snap', created.turn_id, 'end', {'status': 'ok'})

        # Advance wall clock to Day 2 (+25h): snapshot & replay MUST keep degraded batch (NOT tombstone!).
        clock_now[0] = T_DAY2
        snap = engine.authorized_snapshot('acct:day2-snap', created.turn_id)
        vb_events = [ev for ev in snap.events if ev.event_type == 'verified_block']
        self.assertEqual(len(vb_events), 1)
        self.assertFalse(vb_events[0].tombstone)
        self.assertIsNotNone(vb_events[0].payload)
        assert vb_events[0].payload is not None
        self.assertEqual([b['kind'] for b in vb_events[0].payload['blocks']], ['prose', 'place_card', 'prose', 'prose'])
        self.assertIn('官方渠道', vb_events[0].payload['blocks'][2]['runs'][0]['text'])

    def test_r1_p1_1_recursive_case_whitespace_and_nested_candidate_detection(self) -> None:
        adversarial = (
            {'SCHEMA': 'AnswerBlock.v99'},
            {' schema ': 'AnswerBlock.v2'},
            {'BLOCKS': [{'kind': 'prose', 'runs': [{'type': 'text', 'text': 'https://evil.example'}]}]},
            {'wrapper': {'blocks': [{'kind': 'prose'}]}},
            {'data': {'kind': ' PROSE ', 'runs': [{'type': 'text', 'text': 'https://evil.example'}]}},
            {'answer_block_v2': {'fake': True}},
            {'meta': [' AnswerBlock.v2 ']},
            {'BLOCK_ID': 'not-a-uuid'},
            {'wrapper': {'block_id': 'x', 'text': 'nested'}},
            {'block_id': '00000000-0000-0000-0000-000000000910', 'runs': [{'type': 'text', 'text': 'https://evil'}]},
        )
        for bad in adversarial:
            with self.subTest(bad=bad):
                self.assertTrue(is_answer_block_v2_candidate(bad))
                store, turn_id, fake_tx, sql_log = self._make_mock_store(now=T_DAY1)
                with patch.object(store, '_scoped_tx', side_effect=fake_tx):
                    with self.assertRaises(AnswerBlockV2ValidationError):
                        store.append_event('acct:p0-fix-3', turn_id, 'verified_block', bad)
                self.assertFalse(any('INSERT INTO' in sql for sql in sql_log))
        # Legacy WS-0 metadata stub remains non-candidate so WS-0 tests never regress.
        self.assertFalse(is_answer_block_v2_candidate({'block_id': 'meta'}))
        self.assertFalse(is_answer_block_v2_candidate({'block_id': 'b1', 'verified': True, 'text': '   '}))

    def test_r1_p1_2_and_p1_5_beijing_hotel_tel_colon_and_english_replay_locale(self) -> None:
        from cj_api.lio_v4.answer_block_v2 import build_verified_link_card_block
        ns = uuid.UUID('99999999-9999-4999-8999-999999999999')
        hotel_batch = build_answer_block_v2_batch(
            batch_id=str(uuid.uuid5(ns, 'batch:hotel')),
            view_ref=str(uuid.uuid5(ns, 'view:hotel')),
            revision=1,
            risk='R2',
            release='verified_batch',
            blocks=[
                build_prose_block(
                    block_id=str(uuid.uuid5(ns, 'prose:hotel')),
                    runs=[{'type': 'text', 'text': 'See hotel reference below.'}],
                ),
                build_verified_link_card_block(
                    block_id=str(uuid.uuid5(ns, 'link:hotel')),
                    evidence_ref=str(uuid.uuid5(ns, 'ev:hotel')),
                    target_ref=str(uuid.uuid5(ns, 'target:hotel')),
                    scope='source',
                    label='Beijing Hotel',
                    expires_at=T_EXPIRES,
                    policy_ref=str(uuid.uuid5(ns, 'policy:hotel')),
                ),
            ],
            projection_id=str(uuid.uuid5(ns, 'proj:hotel')),
            authority_ref=str(uuid.uuid5(ns, 'auth:hotel')),
            now=T_DAY1,
        )

        # P1-2: "Beijing Hotel" in English MUST NOT synthesize "tel:" and MUST survive Step 3 validation!
        degraded_en, degraded_ids = degrade_expired_answer_blocks(hotel_batch, now=T_DAY2, locale='en')
        self.assertEqual(len(degraded_ids), 1)
        degraded_text = degraded_en['blocks'][1]['runs'][0]['text']
        self.assertIn('Beijing Hotel — This verified source link has expired.', degraded_text)
        self.assertNotIn('tel:', degraded_text.lower())

        # P1-5: V4TurnEngine replay_events() & authorized_snapshot() honor English turn locale (not hardcoded 'zh')!
        clock_now = [T_DAY1]
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:day2-en', epoch=1)
        engine = V4TurnEngine(mac_key=b'e' * 32, fence_authorizer=fence, wall_clock=lambda: clock_now[0])
        req_en = TurnCreateRequest.model_validate({
            'request_id': 'req-day1-hotel-en',
            'episode_id': 'ep-day1-hotel-en',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios-en', 'view_id': 'main', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {},
            'memory_epoch': 1,
            'locale': 'en',
            'input_ref': 'beijing_hotel_en',
        })
        created = engine.create_turn('acct:day2-en', req_en)
        engine.append_event('acct:day2-en', created.turn_id, 'verified_block', hotel_batch)
        engine.append_event('acct:day2-en', created.turn_id, 'end', {'status': 'ok'})

        clock_now[0] = T_DAY2
        replay = engine.replay_events('acct:day2-en', created.turn_id, after_seq=0)
        vb_replay = next(ev for ev in replay.events if ev.event_type == 'verified_block')
        self.assertFalse(vb_replay.tombstone)
        self.assertIn('Beijing Hotel — This verified source link has expired.', vb_replay.payload['blocks'][1]['runs'][0]['text'])

        # P1-5: PgV4TurnStore.replay_events() reads saved locale='en' via _read_turn_locale and degrades in English!
        turn_uuid = uuid.uuid4()
        payload_bytes = json.dumps(hotel_batch, ensure_ascii=False).encode('utf-8')
        meta_bytes = json.dumps({'_v4_turn_meta': 1, 'external_episode_id': 'ep-pg-en', 'locale': 'en'}).encode('utf-8')

        class _ReplayCursor:
            def __init__(self):
                self._one = None
                self._all = []

            def execute(self, sql: str, params=None):
                if 'FROM public.cj_turn_binding b' in sql:
                    self._one = (turn_uuid, T_DAY1, T_DAY2 + timedelta(hours=2), T_DAY2)
                elif 'FROM public.cj_turn_event e' in sql:
                    self._all = [(1, 'verified_block', uuid.uuid4(), T_DAY1, True, payload_bytes, None, True, True, [], [])]
                elif 'FROM public.cj_v4_revoked_root' in sql:
                    self._one = (0,)
                elif 'FROM public.cj_v4_payload_registry' in sql:
                    self._one = (meta_bytes,)
                else:
                    self._one = None
                    self._all = []
                return self

            def fetchone(self):
                return self._one

            def fetchall(self):
                return self._all

        class _Barrier:
            @contextmanager
            def read_memory_epoch(self, cur, msg_sc, **kwargs):
                yield SimpleNamespace(epoch=1, initialized=True, active=True)

        pg_store = PgV4TurnStore(connect_fn=lambda: None, lock_barrier=_Barrier(), require_restore_pin=False, wall_clock=lambda: T_DAY2)
        rcur = _ReplayCursor()

        @contextmanager
        def _fake_replay_tx(scope, **kwargs):
            yield None, rcur, scope, 'trip:' + scope

        with patch.object(pg_store, '_scoped_tx', side_effect=_fake_replay_tx):
            pg_replay = pg_store.replay_events('acct:pg-replay-en', str(turn_uuid), after_seq=0)
        self.assertEqual(len(pg_replay.events), 1)
        self.assertFalse(pg_replay.events[0].tombstone)
        self.assertIn('Beijing Hotel — This verified source link has expired.', pg_replay.events[0].payload['blocks'][1]['runs'][0]['text'])


# ---------------------------------------------------------------------------
# 3. Controlled-Switch Production Assembly (`composition.py` & `local_app.py`)
# ---------------------------------------------------------------------------

class V4ProductionCompositionWiringTests(unittest.TestCase):
    def setUp(self) -> None:
        self._env = patch.dict(os.environ, {'CJ_ENV': 'local'})
        self._env.start()
        self.addCleanup(self._env.stop)

        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public_pem = self.private_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        self.keys = StaticPublicKeys({KEY_ID: VerificationKey('RS256', self.public_pem)})
        self.jwt_config = JWTConfiguration(ISSUER, 'cj-local', 'RS256', 0)

        now = int(time.time())
        self.token = jwt.encode(
            dict(iss=ISSUER, aud='cj-local', sub='v4-wire-user', iat=now - 1, nbf=now - 1, exp=now + 120, invited=True),
            self.private_key,
            algorithm='RS256',
            headers={'kid': KEY_ID},
        )

    def _base_composition_kwargs(self):
        class _Policy:
            def evaluate(self, principal):
                return CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.YES)

        class _Ledger:
            scope = f'local:{ISSUER}:v4-wire-user'
            @contextmanager
            def transaction(self):
                yield self
            def lock_scope(self):
                pass
            def find(self, mid):
                return None

        return dict(
            environment='local',
            jwt_configuration=self.jwt_config,
            verification_keys=self.keys,
            access_provider=_Policy(),
            resolve_repository=lambda _p: _Ledger(),
            new_run_id=lambda: 'run-v4-wire',
            max_body_bytes=16384,
        )

    def test_create_composed_app_refuses_bridge_without_engine(self) -> None:
        bridge = V4ExecutionBridge(planner=DualTrackPlanner())
        with self.assertRaises(CompositionUnavailable):
            create_composed_app(
                **self._base_composition_kwargs(),
                v4_turns_execution_bridge=bridge,
            )

    def test_create_composed_app_mounts_v4_engine_and_bridge_with_real_bearer_auth(self) -> None:
        scope = f'local:{ISSUER}:v4-wire-user'
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch(scope, epoch=1)
        bridge = V4ExecutionBridge(planner=DualTrackPlanner())
        engine = V4TurnEngine(
            mac_key=b'm' * 32,
            fence_authorizer=fence,
            execution_bridge=bridge,
        )
        app = create_composed_app(
            **self._base_composition_kwargs(),
            v4_turns_engine=engine,
            v4_turns_execution_bridge=bridge,
            v4_turns_plan_request_factory=bridge.build_plan_request_from_turn,
        )

        body = {
            'request_id': 'req-composed-gz',
            'episode_id': 'ep-composed-gz',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios-wire', 'view_id': 'main', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
            'focus_refs': {'pace': 'relaxed'},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'gz_composed_wire',
        }
        with TestClient(app) as client:
            # Missing bearer token MUST fail closed with 401 (never trusts unsigned headers).
            unauth = client.post('/v2/turns', json=body, headers={'X-CJ-Account-Scope': scope})
            self.assertEqual(unauth.status_code, 401)

            # Signed bearer token executes real POST /v2/turns through V4ExecutionBridge -> 200 OK!
            res = client.post('/v2/turns', json=body, headers={'Authorization': f'Bearer {self.token}'})
            self.assertEqual(res.status_code, 200, res.text)
            created = res.json()
            turn_id = created['turn_id']

            snap_res = client.get(f'/v2/turns/{turn_id}/snapshot', headers={'Authorization': f'Bearer {self.token}'})
            self.assertEqual(snap_res.status_code, 200, snap_res.text)
            snap = snap_res.json()
            self.assertGreaterEqual(snap['last_seq'], 2)
            self.assertTrue(any(ev['event_type'] == 'verified_block' and not ev['tombstone'] for ev in snap['events']))

    def test_create_local_app_wires_pg_v4_turn_store_and_bridge_when_mac_key_given(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            auth_dir = Path(tmp)
            (auth_dir / 'public.pem').write_bytes(self.public_pem)
            (auth_dir / 'invited.json').write_text(json.dumps({'invited': ['v4-wire-user']}), encoding='utf-8')
            conninfo_path = auth_dir / 'conninfo.json'
            conninfo_path.write_text(json.dumps({'host': '/tmp', 'dbname': 'g2c_test', 'port': 5432}), encoding='utf-8')
            real_db = LocalDatabase(conninfo_path)

            # 1. Default off (v4_turns_mac_key=None): /v2/turns returns 503 V2_TURNS_UNAVAILABLE (safe compat).
            app_off = create_local_app(conninfo_path=None, auth_dir=auth_dir, database=real_db)
            with TestClient(app_off) as client:
                r_off = client.post('/v2/turns', json={})
                self.assertEqual(r_off.status_code, 503)
                self.assertEqual(r_off.json()['error']['code'], 'V2_TURNS_UNAVAILABLE')

            # 2. Short MAC key fails closed at assembly time.
            with self.assertRaises(CompositionUnavailable):
                create_local_app(conninfo_path=None, auth_dir=auth_dir, database=real_db, v4_turns_mac_key=b'short')

            # 3. Valid 32-byte MAC key constructs real PgV4TurnStore + V4ExecutionBridge!
            captured: dict = {}
            orig_composed = create_composed_app

            def _capture_composed(*args, **kwargs):
                captured.update(kwargs)
                return orig_composed(*args, **kwargs)

            with patch('cj_api.local_app.create_composed_app', side_effect=_capture_composed):
                app_on = create_local_app(
                    conninfo_path=None,
                    auth_dir=auth_dir,
                    database=real_db,
                    v4_turns_mac_key=b'k' * 32,
                    v4_turns_require_restore_pin=False,
                )
            self.assertIsInstance(captured['v4_turns_engine'], PgV4TurnStore)
            self.assertIsInstance(captured['v4_turns_execution_bridge'], V4ExecutionBridge)
            self.assertTrue(callable(captured['v4_turns_plan_request_factory']))
            # Mounted /v2/turns now enforces Bearer auth (401) instead of returning 503 V2_TURNS_UNAVAILABLE!
            with TestClient(app_on) as client:
                r_on = client.post('/v2/turns', json={})
                self.assertEqual(r_on.status_code, 401)

    def test_v4_turns_enabled_switch_contract(self) -> None:
        self.assertFalse(v4_turns_enabled({}))
        self.assertFalse(v4_turns_enabled({'CJ_V4_TURNS_ENABLED': 'off'}))
        self.assertTrue(v4_turns_enabled({'CJ_V4_TURNS_ENABLED': 'on'}))
        with self.assertRaises(CompositionUnavailable):
            v4_turns_enabled({'CJ_V4_TURNS_ENABLED': '1'})


if __name__ == '__main__':
    unittest.main()
