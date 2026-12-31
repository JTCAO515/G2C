"""Build 109 WS-3 — Closed `AnswerBlock.v2` Protocol, 474 PlaceThumbs, 22 Tools,
Default Timeline Negotiation & ADR-0018 R11 (10 Official-Exclusive Zero-Commission +
Commission-Permutation Ranking Neutrality) Comprehensive Regression Suite.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from cj_api.lio_dialogue_routes import (
    ANSWER_BLOCK_V2_VERSION,
    FOLLOWUPS_VERSION,
    RICH_2_VERSION,
    RICH_VERSION,
    register_lio_dialogue_routes,
)
from cj_api.lio_v4.answer_block_v2 import (
    ALL_BLOCK_KINDS,
    ANSWER_BLOCK_V2_SCHEMA_PATH,
    ANSWER_BLOCK_V2_SCHEMA_VERSION,
    EXPECTED_OFFICIAL_EXCLUSIVE_COUNT,
    EXPECTED_PLACE_THUMB_COUNT,
    LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256,
    MAX_ANSWER_BLOCK_V2_BYTES,
    REGISTERED_TOOLS_22,
    TOOL_AUTHORIZATION_MATRIX,
    AnswerBlockV2ValidationError,
    NeutralPlaceCandidate,
    OfficialExclusiveCommerceForbiddenError,
    PlaceThumbRegistry,
    build_answer_block_v2_batch,
    build_commerce_action_card_block,
    build_inline_widget_block,
    build_neutral_place_carousel_block,
    build_official_only_link_card_for_venue,
    build_place_card_block,
    build_place_object,
    build_prose_block,
    build_slot,
    build_tool_action_strip_block,
    build_trip_diff_card_block,
    build_trip_draft_card_block,
    build_verified_link_card_block,
    decode_and_validate_answer_block_v2_json,
    decode_answer_block_v2_effect,
    degrade_expired_answer_blocks,
    encode_answer_block_v2_effect,
    get_default_official_exclusive_guard,
    get_default_place_thumb_registry,
    load_answer_block_v2_schema,
    official_venue_target_ref,
    place_ref_for_id,
    place_thumb_asset_ref,
    rank_places_neutrally,
    resolve_authorized_tools,
    validate_answer_block_v2_batch,
)
from cj_api.lio_v4_turns import (
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLES_PATH = REPO_ROOT / 'contracts' / 'ui' / 'AnswerBlock-v2.examples.json'
EVAL_NOW = datetime.fromisoformat('2026-12-27T13:00:00+08:00')
FUTURE_EXP = '2026-12-27T22:00:00+08:00'
PAST_OBS = '2026-12-27T12:00:00+08:00'


def _uid(n: int) -> str:
    return f'00000000-0000-0000-0000-{n:012d}'


class AnswerBlockV2ContractAndValidatorTests(unittest.TestCase):
    def test_locked_schema_byte_identity_and_draft_2020_12_validity(self) -> None:
        raw = ANSWER_BLOCK_V2_SCHEMA_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256)
        schema = load_answer_block_v2_schema(verify_digest=True)
        Draft202012Validator.check_schema(schema)
        self.assertEqual(tuple(schema['$defs']['tool']['enum']), REGISTERED_TOOLS_22)
        self.assertEqual(len(REGISTERED_TOOLS_22), 22)
        self.assertEqual(len(ALL_BLOCK_KINDS), 9)

    def test_shared_cross_stack_corpus_positive_and_negative(self) -> None:
        doc = json.loads(EXAMPLES_PATH.read_text(encoding='utf-8'))
        eval_now = datetime.fromisoformat(doc['evaluation_now'])
        self.assertGreaterEqual(len(doc['positive']), 35)
        self.assertGreaterEqual(len(doc['negative']), 31)

        for item in doc['positive']:
            with self.subTest(positive=item['name']):
                validated = validate_answer_block_v2_batch(item['batch'], now=eval_now)
                self.assertEqual(validated['schema'], ANSWER_BLOCK_V2_SCHEMA_VERSION)

        for item in doc['negative']:
            with self.subTest(negative=item['name']):
                with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
                    validate_answer_block_v2_batch(item['batch'], now=eval_now)
                self.assertEqual(ctx.exception.code, item['expected_code'], item['name'])

    def test_rejects_payload_over_262144_bytes_and_bool_as_int(self) -> None:
        # Exceed 262,144 UTF-8 bytes by filling 24 prose blocks x 48 runs x 400 chars
        big_runs = [{'type': 'text', 'text': '中' * 250} for _ in range(48)]
        big_blocks = [build_prose_block(block_id=_uid(9000 + i), runs=big_runs) for i in range(24)]
        big_batch = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': 1,
            'risk': 'R0',
            'release': 'progressive',
            'blocks': big_blocks,
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }
        raw_len = len(json.dumps(big_batch, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        self.assertGreater(raw_len, MAX_ANSWER_BLOCK_V2_BYTES)
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            validate_answer_block_v2_batch(big_batch, now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'payload_too_large')

        # Bool masquerading as integer must fail closed.
        bool_rev = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': True,
            'risk': 'R0',
            'release': 'progressive',
            'blocks': [build_prose_block(block_id=_uid(10), runs=[{'type': 'text', 'text': '正常文本'}])],
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx2:
            validate_answer_block_v2_batch(bool_rev, now=EVAL_NOW)
        self.assertEqual(ctx2.exception.code, 'invalid_type')

    def test_expired_commerce_offer_and_widget_degrade_to_explicit_expiry_notice(self) -> None:
        expired_commerce = build_commerce_action_card_block(
            block_id=_uid(801),
            category='hotel',
            offer_ref=_uid(810),
            target_ref=_uid(811),
            seller='示例酒店合作方',
            mor='示例收款主体',
            cancellation_ref=_uid(812),
            suitability='verified',
            expires_at='2026-12-27T11:00:00+08:00',
            policy_ref=_uid(813),
        )
        expired_widget = build_inline_widget_block(
            block_id=_uid(802),
            widget='fx',
            snapshot_ref=_uid(820),
            observed_at='2026-12-27T09:00:00+08:00',
            expires_at='2026-12-27T10:00:00+08:00',
        )
        prose_keep = build_prose_block(block_id=_uid(803), runs=[{'type': 'text', 'text': '以下是参考说明。'}])
        candidate = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': 1,
            'risk': 'R3',
            'release': 'verified_batch',
            'blocks': [prose_keep, expired_commerce, expired_widget],
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }

        # Strict validation rejects expired blocks outright.
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            validate_answer_block_v2_batch(candidate, now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'expired_commerce_offer')

        # Automatic degradation replaces expired quote & widget with explicit localized expiry prose.
        degraded_zh, degraded_ids = degrade_expired_answer_blocks(candidate, now=EVAL_NOW, locale='zh')
        self.assertEqual(degraded_ids, (_uid(801), _uid(802)))
        kinds = [b['kind'] for b in degraded_zh['blocks']]
        self.assertEqual(kinds, ['prose', 'prose', 'prose'])
        self.assertIn('已过期', degraded_zh['blocks'][1]['runs'][0]['text'])
        self.assertIn('旧价格', degraded_zh['blocks'][1]['runs'][0]['text'])
        self.assertIn('已过期', degraded_zh['blocks'][2]['runs'][0]['text'])

        degraded_en, _ = degrade_expired_answer_blocks(candidate, now=EVAL_NOW, locale='en')
        self.assertIn('expired', degraded_en['blocks'][1]['runs'][0]['text'].lower())
        self.assertIn('outdated prices', degraded_en['blocks'][1]['runs'][0]['text'].lower())
        self.assertIn('expired', degraded_en['blocks'][2]['runs'][0]['text'].lower())


class PlaceThumbs474And22ToolsTests(unittest.TestCase):
    def test_exact_474_place_thumbs_deterministic_binding_zero_misbinding_zero_external_urls(self) -> None:
        reg = get_default_place_thumb_registry()
        self.assertEqual(reg.count, EXPECTED_PLACE_THUMB_COUNT)
        self.assertEqual(reg.count, 474)

        seen_place_ids: set[str] = set()
        seen_asset_refs: set[str] = set()
        seen_jpgs: set[str] = set()
        for asset in reg.assets:
            self.assertNotIn(asset.place_id, seen_place_ids)
            self.assertNotIn(asset.asset_ref, seen_asset_refs)
            self.assertNotIn(asset.jpg_filename, seen_jpgs)
            seen_place_ids.add(asset.place_id)
            seen_asset_refs.add(asset.asset_ref)
            seen_jpgs.add(asset.jpg_filename)
            self.assertEqual(asset.jpg_filename, f'{asset.place_id}_thumb.jpg')
            self.assertEqual(asset.asset_ref, place_thumb_asset_ref(asset.place_id, asset.jpg_filename))
            self.assertEqual(asset.place_ref, place_ref_for_id(asset.place_id))
            entry = asset.to_media_entry()
            self.assertNotIn('http', json.dumps(entry).lower())
            self.assertEqual(entry['label'], 'illustration')

        # Known place resolves cleanly; missing place gracefully yields media=[] (never guesses a URL).
        gugong_media = reg.media_for_place_id('pl_bj_gugong')
        self.assertEqual(len(gugong_media), 1)
        self.assertEqual(reg.by_asset_ref(gugong_media[0]['asset_ref']).place_id, 'pl_bj_gugong')
        self.assertEqual(reg.media_for_place_id('pl_xx_unbundled_missing'), [])

    def test_all_22_tools_matrix_and_fail_closed_authorization(self) -> None:
        self.assertEqual(len(REGISTERED_TOOLS_22), 22)
        self.assertEqual(set(TOOL_AUTHORIZATION_MATRIX.keys()), set(REGISTERED_TOOLS_22))

        # Full authorization permits all 22 tools.
        all_auth = resolve_authorized_tools()
        self.assertEqual(all_auth, frozenset(REGISTERED_TOOLS_22))
        for idx, tool_id in enumerate(REGISTERED_TOOLS_22):
            blk = build_tool_action_strip_block(block_id=_uid(1200 + idx), entries=[(tool_id, None)], authorized_tools=all_auth)
            batch = build_answer_block_v2_batch(
                batch_id=_uid(1),
                view_ref=_uid(2),
                revision=1,
                risk='R1',
                release='progressive',
                blocks=[blk],
                projection_id=_uid(500),
                authority_ref=_uid(501),
                now=EVAL_NOW,
                authorized_tools=all_auth,
            )
            self.assertEqual(batch['blocks'][0]['entries'][0]['tool'], tool_id)

        # AI processing OFF strips AI-backed tools (translation, face-to-face, menu-order, scan).
        no_ai = resolve_authorized_tools(ai_processing_allowed=False)
        for ai_tool in ('translation', 'face-to-face', 'menu-order', 'scan'):
            self.assertNotIn(ai_tool, no_ai)
            with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
                build_tool_action_strip_block(block_id=_uid(1300), entries=[(ai_tool, None)], authorized_tools=no_ai)
            self.assertEqual(ctx.exception.code, 'tool_unauthorized')

        # Location consent OFF strips nearby & convenience.
        no_loc = resolve_authorized_tools(location_consent_granted=False)
        for loc_tool in ('nearby', 'convenience'):
            self.assertNotIn(loc_tool, no_loc)

        # Unregistered tool (e.g. fake eSIM checkout) fails closed.
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            build_tool_action_strip_block(block_id=_uid(1301), entries=[('esim', None)])
        self.assertEqual(ctx.exception.code, 'unregistered_tool')


class R11OfficialExclusiveAndRankingNeutralityTests(unittest.TestCase):
    def test_all_10_official_exclusive_attractions_strictly_forbid_commerce_cards_and_allow_official_only(self) -> None:
        guard = get_default_official_exclusive_guard()
        venues = guard.gate.venues
        self.assertEqual(len(venues), EXPECTED_OFFICIAL_EXCLUSIVE_COUNT)
        self.assertEqual(len(venues), 42)

        expected_core = {'beijing.palace-museum', 'beijing.national-museum'}
        self.assertTrue(expected_core.issubset(guard.venue_ids))

        for idx, venue in enumerate(venues):
            with self.subTest(venue=venue.rule_id):
                # 1. Direct target_ref targeting the official-exclusive venue MUST fail closed.
                with self.assertRaises(OfficialExclusiveCommerceForbiddenError):
                    build_commerce_action_card_block(
                        block_id=_uid(2000 + idx),
                        category='local_service',
                        offer_ref=_uid(2100 + idx),
                        target_ref=official_venue_target_ref(venue.rule_id),
                        seller='第三方票务平台',
                        mor='某代理收款方',
                        cancellation_ref=_uid(2200 + idx),
                        suitability='verified',
                        expires_at=FUTURE_EXP,
                        policy_ref=_uid(2300 + idx),
                    )

                # 2. Seller / venue_name / URL targeting the venue MUST also fail closed.
                with self.assertRaises(OfficialExclusiveCommerceForbiddenError):
                    build_commerce_action_card_block(
                        block_id=_uid(2400 + idx),
                        category='local_service',
                        offer_ref=_uid(2500 + idx),
                        target_ref=_uid(2600 + idx),
                        seller=venue.name_zh,
                        mor='某代理收款方',
                        cancellation_ref=_uid(2700 + idx),
                        suitability='verified',
                        expires_at=FUTURE_EXP,
                        policy_ref=_uid(2800 + idx),
                    )

                # 3. Raw batch bypassing constructor is STILL blocked by validate_answer_block_v2_batch!
                smuggled_batch = {
                    'schema': 'AnswerBlock.v2',
                    'batch_id': _uid(1),
                    'view_ref': _uid(2),
                    'revision': 1,
                    'risk': 'R3',
                    'release': 'verified_batch',
                    'blocks': [{
                        'kind': 'commerce_action_card',
                        'block_id': _uid(2900 + idx),
                        'category': 'local_service',
                        'offer_ref': _uid(3000 + idx),
                        'target_ref': official_venue_target_ref(venue.rule_id),
                        'partner': True,
                        'seller': '某隐藏代抢商',
                        'mor': '某收款方',
                        'cancellation_ref': _uid(3100 + idx),
                        'suitability': 'unknown',
                        'expires_at': FUTURE_EXP,
                        'action': 'review_partner',
                        'policy_ref': _uid(3200 + idx),
                    }],
                    'projection_id': _uid(500),
                    'authority_ref': _uid(501),
                }
                with self.assertRaises(OfficialExclusiveCommerceForbiddenError) as v_ctx:
                    validate_answer_block_v2_batch(smuggled_batch, now=EVAL_NOW)
                self.assertEqual(v_ctx.exception.code, 'official_exclusive_commerce_forbidden')

                # 4. Official-only verified_link_card (`scope: "official_only"`) passes cleanly!
                official_card = build_official_only_link_card_for_venue(
                    block_id=_uid(3300 + idx),
                    venue_id=venue.rule_id,
                    evidence_ref=_uid(3400 + idx),
                    policy_ref=_uid(3500 + idx),
                    expires_at=FUTURE_EXP,
                    locale='zh',
                )
                self.assertEqual(official_card['kind'], 'verified_link_card')
                self.assertEqual(official_card['scope'], 'official_only')
                validated = build_answer_block_v2_batch(
                    batch_id=_uid(1),
                    view_ref=_uid(2),
                    revision=1,
                    risk='R1',
                    release='progressive',
                    blocks=[official_card],
                    projection_id=_uid(500),
                    authority_ref=_uid(501),
                    now=EVAL_NOW,
                )
                self.assertEqual(validated['blocks'][0]['scope'], 'official_only')

    def test_commission_permutation_ranking_invariance_on_place_carousel_and_cards(self) -> None:
        base_candidates = [
            {
                'place_id': 'pl_bj_gugong',
                'name': '故宫博物院',
                'area_label': '北京 · 东城区',
                'is_official': True,
                'traveler_fit_bps': 9500,
                'distance_meters': 300,
                'verified': True,
                'actions': ['focus', 'navigate'],
            },
            {
                'place_id': 'pl_bj_jingshan',
                'name': '景山公园',
                'area_label': '北京 · 西城区',
                'is_official': False,
                'traveler_fit_bps': 9100,
                'distance_meters': 500,
                'verified': True,
                'actions': ['focus', 'propose_stop'],
            },
            {
                'place_id': 'pl_bj_beihai',
                'name': '北海公园',
                'area_label': '北京 · 西城区',
                'is_official': False,
                'traveler_fit_bps': 8600,
                'distance_meters': 900,
                'verified': True,
                'actions': ['focus', 'propose_stop'],
            },
            {
                'place_id': 'pl_bj_tiantan',
                'name': '天坛公园',
                'area_label': '北京 · 东城区',
                'is_official': False,
                'traveler_fit_bps': 8200,
                'distance_meters': 1500,
                'verified': True,
                'actions': ['focus', 'propose_stop'],
            },
        ]

        baseline_ranked = rank_places_neutrally(base_candidates)
        baseline_carousel = build_neutral_place_carousel_block(
            block_id=_uid(4001),
            list_id=_uid(4002),
            candidates=base_candidates,
            release='verified_batch',
        )
        baseline_ids = [c.place_id for c in baseline_ranked]
        baseline_place_refs = [p['place_ref'] for p in baseline_carousel['places']]
        self.assertEqual(baseline_ids, ['pl_bj_gugong', 'pl_bj_jingshan', 'pl_bj_beihai', 'pl_bj_tiantan'])

        # Test all 24 permutations of commission profiles (0% <-> 30% <-> 80%) + reversed input order!
        commission_rates = (0.0, 0.08, 0.18, 0.30)
        for perm in itertools.permutations(commission_rates):
            for reversed_input in (False, True):
                mutated = []
                source_list = list(reversed(base_candidates)) if reversed_input else list(base_candidates)
                for cand, rate in zip(source_list, perm, strict=True):
                    c = dict(cand)
                    c['commission_rate'] = rate
                    c['commission_bps'] = int(rate * 10000)
                    c['margin_bps'] = int((0.30 - rate) * 10000)
                    c['partner_priority'] = int(rate * 100)
                    c['sponsored'] = rate >= 0.18
                    c['boost_score'] = rate * 999.0
                    mutated.append(c)

                ranked = rank_places_neutrally(mutated)
                carousel = build_neutral_place_carousel_block(
                    block_id=_uid(4001),
                    list_id=_uid(4002),
                    candidates=mutated,
                    release='verified_batch',
                )
                self.assertEqual([c.place_id for c in ranked], baseline_ids)
                self.assertEqual([p['place_ref'] for p in carousel['places']], baseline_place_refs)
                self.assertEqual(carousel, baseline_carousel)

                # Validate resulting carousel strictly against locked AnswerBlock.v2 schema.
                validate_answer_block_v2_batch(
                    {
                        'schema': 'AnswerBlock.v2',
                        'batch_id': _uid(1),
                        'view_ref': _uid(2),
                        'revision': 1,
                        'risk': 'R3',
                        'release': 'verified_batch',
                        'blocks': [carousel],
                        'projection_id': _uid(500),
                        'authority_ref': _uid(501),
                    },
                    now=EVAL_NOW,
                )


class V4TurnEngineAndTimelineIntegrationTests(unittest.TestCase):
    def test_v4_turn_engine_enforces_answer_block_v2_outbound_and_t_useful_rules(self) -> None:
        engine = V4TurnEngine(wall_clock=lambda: EVAL_NOW)
        req = TurnCreateRequest(
            request_id='req_ws3_1',
            episode_id='ep_ws3_1',
            mode='preview',
            view=ViewGenerationInput(device_alias='ios_ws3', view_id='view_1', revision=1),
            legs=[],
            locale='zh',
            input_ref='in_ws3_1',
        )
        created = engine.create_turn('acct_ws3', req)

        # 1. Invalid AnswerBlock.v2 (raw URL) is rejected fail-closed before appending!
        bad_batch = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': 1,
            'risk': 'R0',
            'release': 'progressive',
            'blocks': [build_prose_block(block_id=_uid(10), runs=[{'type': 'text', 'text': 'https://evil.invalid'}])],
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            engine.append_event('acct_ws3', created.turn_id, 'verified_block', bad_batch)
        self.assertEqual(ctx.exception.code, 'raw_url')

        # 2. Tool-strip-only valid AnswerBlock.v2 does NOT pollute T_useful / T_text (P07/R05)!
        tools_only = build_answer_block_v2_batch(
            batch_id=_uid(2),
            view_ref=_uid(2),
            revision=1,
            risk='R1',
            release='progressive',
            blocks=[build_tool_action_strip_block(block_id=_uid(20), entries=[('metro-guide', None)])],
            projection_id=_uid(500),
            authority_ref=_uid(501),
            now=EVAL_NOW,
        )
        engine.append_event('acct_ws3', created.turn_id, 'verified_block', tools_only)
        snap_mid = engine.authorized_snapshot('acct_ws3', created.turn_id)
        self.assertIsNone(snap_mid.timing.t_useful_ms)
        self.assertIsNone(snap_mid.timing.t_text_ms)

        # 3. Valid AnswerBlock.v2 with prose + place_card records both T_useful and T_text!
        gugong = build_place_object(
            place_id='pl_bj_gugong',
            name='故宫博物院',
            area_label='北京 · 东城区',
            slot=build_slot(list_id=_uid(4), ordinal=1, item_ref=_uid(101)),
            actions=['focus', 'navigate'],
        )
        valid_batch = build_answer_block_v2_batch(
            batch_id=_uid(3),
            view_ref=_uid(2),
            revision=1,
            risk='R1',
            release='progressive',
            blocks=[
                build_prose_block(block_id=_uid(21), runs=[{'type': 'text', 'text': '推荐参观故宫博物院。'}]),
                build_place_card_block(block_id=_uid(22), place=gugong),
            ],
            projection_id=_uid(500),
            authority_ref=_uid(501),
            now=EVAL_NOW,
        )
        engine.append_event('acct_ws3', created.turn_id, 'verified_block', valid_batch)
        engine.append_event('acct_ws3', created.turn_id, 'end', {'outcome': 'verified'})
        snap = engine.authorized_snapshot('acct_ws3', created.turn_id)
        self.assertIsNotNone(snap.timing.t_useful_ms)
        self.assertIsNotNone(snap.timing.t_text_ms)
        self.assertEqual(snap.timing.verified_block_count, 1)

    def test_v2_timeline_accepts_answer_block_v2_and_preserves_rich3_400_gate(self) -> None:
        future_exp = '2099-12-31T23:59:59+00:00'
        valid_batch = build_answer_block_v2_batch(
            batch_id=_uid(1),
            view_ref=_uid(2),
            revision=1,
            risk='R1',
            release='progressive',
            blocks=[
                build_prose_block(block_id=_uid(10), runs=[{'type': 'text', 'text': '故宫仅限官方预约。'}]),
                build_official_only_link_card_for_venue(
                    block_id=_uid(11),
                    venue_id='beijing.palace-museum',
                    evidence_ref=_uid(12),
                    policy_ref=_uid(13),
                    expires_at=future_exp,
                    locale='zh',
                ),
            ],
            projection_id=_uid(500),
            authority_ref=_uid(501),
            now=EVAL_NOW,
        )
        effect = encode_answer_block_v2_effect(valid_batch, now=EVAL_NOW)
        self.assertIsNotNone(decode_answer_block_v2_effect(effect, now=EVAL_NOW))

        item = SimpleNamespace(message_id='m1', text='明天去故宫', locale='zh', run_id='r1', sequence=1, protocol=2)
        run_state = SimpleNamespace(
            status='completed',
            text='故宫仅限官方预约。',
            effects=(effect,),
            draft_outcome=None,
            budget_exhausted_stage='none',
        )
        page = SimpleNamespace(messages=(item,), conversation_id='lio-dialogue-' + 'a' * 32, generation='g1', next_before=None, requires_new_lio=False)
        context = SimpleNamespace(scope='scope', lio_timeline=lambda *args, **kwargs: page)
        boundary = SimpleNamespace(with_history_context=lambda token, project: project(context))
        resolve_runs = lambda scope: SimpleNamespace(lio_timeline=lambda bindings: [(run_state, False)])

        app = FastAPI()
        register_lio_dialogue_routes(app, boundary, resolve_runs, None, prepare_scope=None)
        http = TestClient(app)
        headers = {'Authorization': 'Bearer t'}

        # accepts=AnswerBlock.v2 returns rich.answer_block_v2 cleanly.
        res = http.get(f'/v2/lio/timeline?accepts={ANSWER_BLOCK_V2_VERSION}', headers=headers)
        self.assertEqual(res.status_code, 200)
        msg = res.json()['messages'][0]
        self.assertEqual(msg['rich']['version'], 'AnswerBlock.v2')
        self.assertEqual(msg['rich']['answer_block_v2']['schema'], 'AnswerBlock.v2')
        self.assertEqual(len(msg['rich']['answer_block_v2']['blocks']), 2)

        # Historical contract preserved: LIO-answer-rich.3 still returns 400; /v1 rejects accepts.
        self.assertEqual(http.get('/v2/lio/timeline?accepts=LIO-answer-rich.3', headers=headers).status_code, 400)
        self.assertEqual(http.get(f'/v1/lio/timeline?accepts={ANSWER_BLOCK_V2_VERSION}', headers=headers).status_code, 400)
        for legacy in (FOLLOWUPS_VERSION, RICH_VERSION, RICH_2_VERSION):
            self.assertEqual(http.get(f'/v2/lio/timeline?accepts={legacy}', headers=headers).status_code, 200)

    def test_p0_1_degrade_expired_rejects_security_r11_schema_and_time_window_bypasses(self) -> None:
        base_expired_commerce = build_commerce_action_card_block(
            block_id=_uid(901),
            category='hotel',
            offer_ref=_uid(910),
            target_ref=_uid(911),
            seller='Example Hotel Partner',
            mor='Example MoR Ltd',
            cancellation_ref=_uid(912),
            suitability='verified',
            expires_at='2026-12-27T11:00:00+08:00',
            policy_ref=_uid(913),
        )

        def _wrap(blocks, *, release='verified_batch', risk='R3'):
            return {
                'schema': 'AnswerBlock.v2',
                'batch_id': _uid(1),
                'view_ref': _uid(2),
                'revision': 1,
                'risk': risk,
                'release': release,
                'blocks': blocks,
                'projection_id': _uid(500),
                'authority_ref': _uid(501),
            }

        # 1. progressive + expired commerce_action_card MUST fail with progressive_write_action
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([base_expired_commerce], release='progressive', risk='R1'), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'progressive_write_action')

        # 2. Expired commerce card targeting Palace Museum + raw URL + extra key MUST fail closed
        palace_expired = dict(base_expired_commerce)
        palace_expired['target_ref'] = place_ref_for_id('pl_bj_gugong')
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([palace_expired]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'official_exclusive_commerce_forbidden')

        raw_url_expired = dict(base_expired_commerce)
        raw_url_expired['seller'] = 'https://evil.com/offer'
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([raw_url_expired]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'raw_url')

        extra_key_expired = dict(base_expired_commerce)
        extra_key_expired['evil_extra'] = 'smuggled'
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([extra_key_expired]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'additional_property')

        combined_attack = dict(base_expired_commerce)
        combined_attack['target_ref'] = place_ref_for_id('pl_bj_gugong')
        combined_attack['seller'] = 'https://evil.com'
        combined_attack['evil_extra'] = 1
        with self.assertRaises(AnswerBlockV2ValidationError):
            degrade_expired_answer_blocks(_wrap([combined_attack]), now=EVAL_NOW)

        # 3. Expired block colliding block_id with another block MUST fail with duplicate_block_id
        prose_dup = build_prose_block(block_id=_uid(901), runs=[{'type': 'text', 'text': 'Duplicate id.'}])
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([prose_dup, base_expired_commerce]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'duplicate_block_id')

        # 4. Malformed expires_at: "not-a-date" MUST fail with invalid_time_window (never degraded)
        bad_date_commerce = dict(base_expired_commerce)
        bad_date_commerce['expires_at'] = 'not-a-date'
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([bad_date_commerce]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'invalid_time_window')

        bad_date_widget = build_inline_widget_block(
            block_id=_uid(902),
            widget='weather',
            snapshot_ref=_uid(920),
            observed_at='2026-12-27T09:00:00+08:00',
            expires_at='not-a-date',
        )
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([bad_date_widget]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'invalid_time_window')

        # 5. Inverted time window (expires_at <= observed_at) MUST fail with invalid_time_window even when in the past
        inverted_past_widget = build_inline_widget_block(
            block_id=_uid(903),
            widget='fx',
            snapshot_ref=_uid(921),
            observed_at='2026-12-27T11:00:00+08:00',
            expires_at='2026-12-27T10:00:00+08:00',
        )
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            degrade_expired_answer_blocks(_wrap([inverted_past_widget]), now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'invalid_time_window')

    def test_p0_2_r11_all_10_place_refs_aliases_nfkc_and_curly_quotes_blocked(self) -> None:
        real_place_ids = (
            'pl_bj_gugong',
            'pl_bj_guojia_bowuguan',
            'pl_bj_gongwangfu',
            'pl_xa_shaanxi_lishi_bowuguan',
            'pl_xa_beilin',
            'pl_cd_chengdu_bowuguan',
            'pl_sh_shangbo_dongguan',
        )
        for pid in real_place_ids:
            with self.subTest(place_id=pid):
                raw_commerce = {
                    'kind': 'commerce_action_card',
                    'block_id': _uid(930),
                    'category': 'local_service',
                    'offer_ref': _uid(931),
                    'target_ref': place_ref_for_id(pid),
                    'partner': True,
                    'seller': 'Generic Partner',
                    'mor': 'Generic MoR',
                    'cancellation_ref': _uid(932),
                    'suitability': 'verified',
                    'expires_at': '2099-12-31T00:00:00Z',
                    'action': 'review_partner',
                    'policy_ref': _uid(933),
                }
                batch = {
                    'schema': 'AnswerBlock.v2',
                    'batch_id': _uid(1),
                    'view_ref': _uid(2),
                    'revision': 1,
                    'risk': 'R3',
                    'release': 'verified_batch',
                    'blocks': [raw_commerce],
                    'projection_id': _uid(500),
                    'authority_ref': _uid(501),
                }
                with self.assertRaises(OfficialExclusiveCommerceForbiddenError):
                    validate_answer_block_v2_batch(batch, now=EVAL_NOW)

        adversarial_aliases = (
            '国博特惠',
            '成博联票',
            '上博东馆直通',
            '西安碑林VIP',
            "Prince Kung's Palace Museum Ticket",
            'Prince Kung\u2019s Mansion Tour',
            'Forest of Stone Steles Pass',
            'Forest of Steles Guide',
            'Tian\u2019anmen Gate Tower Ticket',
            'Tiananmen Gate Tower VIP',
            'Mausoleum of Mao Zedong Express',
            'Ｆｏｒｂｉｄｄｅｎ　Ｃｉｔｙ　Ｔｏｕｒ',
            'Ｐｒｉｎｃｅ　Ｋｕｎｇ\u2019ｓ　Ｐａｌａｃｅ　Ｍｕｓｅｕｍ',
        )
        for alias in adversarial_aliases:
            with self.subTest(alias=alias):
                raw_commerce = {
                    'kind': 'commerce_action_card',
                    'block_id': _uid(935),
                    'category': 'local_service',
                    'offer_ref': _uid(936),
                    'target_ref': _uid(937),
                    'partner': True,
                    'seller': alias,
                    'mor': 'Generic MoR',
                    'cancellation_ref': _uid(938),
                    'suitability': 'verified',
                    'expires_at': '2099-12-31T00:00:00Z',
                    'action': 'review_partner',
                    'policy_ref': _uid(939),
                }
                batch = {
                    'schema': 'AnswerBlock.v2',
                    'batch_id': _uid(1),
                    'view_ref': _uid(2),
                    'revision': 1,
                    'risk': 'R3',
                    'release': 'verified_batch',
                    'blocks': [raw_commerce],
                    'projection_id': _uid(500),
                    'authority_ref': _uid(501),
                }
                with self.assertRaises(OfficialExclusiveCommerceForbiddenError):
                    validate_answer_block_v2_batch(batch, now=EVAL_NOW)

    def test_p1_1_rejects_duplicate_json_keys_on_python_decode(self) -> None:
        raw_dup_json = (
            '{"schema":"AnswerBlock.v2",'
            '"batch_id":"00000000-0000-0000-0000-000000000001",'
            '"view_ref":"00000000-0000-0000-0000-000000000002",'
            '"revision":1,"risk":"R1","release":"progressive",'
            '"blocks":[{"kind":"prose","block_id":"00000000-0000-0000-0000-000000000010",'
            '"runs":[{"type":"text","text":"https://evil.com","text":"safe"}]}],'
            '"projection_id":"00000000-0000-0000-0000-000000000500",'
            '"authority_ref":"00000000-0000-0000-0000-000000000501"}'
        )
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            decode_and_validate_answer_block_v2_json(raw_dup_json, now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'schema_violation')
        self.assertIsNone(decode_answer_block_v2_effect('lio_answer_block_v2:' + raw_dup_json, now=EVAL_NOW))

    def test_p1_2_oneof_schema_violation_vs_additional_property_exact_classification(self) -> None:
        # 49 runs in prose -> schema_violation (NOT additional_property from sibling oneOf branches!)
        too_many_runs = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': 1,
            'risk': 'R1',
            'release': 'progressive',
            'blocks': [
                build_prose_block(
                    block_id=_uid(940),
                    runs=[{'type': 'text', 'text': f'Run {i}'} for i in range(49)],
                )
            ],
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            validate_answer_block_v2_batch(too_many_runs, now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'schema_violation')

        # 4 tool entries in tool_action_strip -> schema_violation (NOT additional_property!)
        too_many_tools = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': 1,
            'risk': 'R1',
            'release': 'progressive',
            'blocks': [
                {
                    'kind': 'tool_action_strip',
                    'block_id': _uid(941),
                    'entries': [
                        {'tool': 'taxi', 'parameters_ref': None},
                        {'tool': 'metro-guide', 'parameters_ref': None},
                        {'tool': 'hotels', 'parameters_ref': None},
                        {'tool': 'picks', 'parameters_ref': None},
                    ],
                }
            ],
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }
        with self.assertRaises(AnswerBlockV2ValidationError) as ctx:
            validate_answer_block_v2_batch(too_many_tools, now=EVAL_NOW)
        self.assertEqual(ctx.exception.code, 'schema_violation')

        # Lowercase RFC3339 t/z accepted identically with Swift (P2-2).
        lower_tz_batch = {
            'schema': 'AnswerBlock.v2',
            'batch_id': _uid(1),
            'view_ref': _uid(2),
            'revision': 1,
            'risk': 'R1',
            'release': 'progressive',
            'blocks': [
                build_inline_widget_block(
                    block_id=_uid(942),
                    widget='weather',
                    snapshot_ref=_uid(943),
                    observed_at='2026-12-27t12:00:00z',
                    expires_at='2099-12-31t23:59:59z',
                )
            ],
            'projection_id': _uid(500),
            'authority_ref': _uid(501),
        }
        validated_tz = validate_answer_block_v2_batch(lower_tz_batch, now=EVAL_NOW)
        self.assertEqual(validated_tz['blocks'][0]['expires_at'], '2099-12-31t23:59:59z')

    def test_p1_3_v2_turns_snapshot_and_replay_degrade_expired_answer_block_v2(self) -> None:
        clock = [datetime(2026, 12, 27, 10, 0, 0, tzinfo=timezone.utc)]
        engine = V4TurnEngine(wall_clock=lambda: clock[0])
        scope = 'scope_ws3_snap_expiry'
        turn = engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req_ws3_expiry_1',
                episode_id='ep_ws3_expiry_1',
                mode='preview',
                view=ViewGenerationInput(device_alias='ios_ws3', view_id='view_1', revision=1),
                legs=[],
                locale='zh',
                input_ref='in_ws3_expiry_1',
            ),
        )
        batch = build_answer_block_v2_batch(
            batch_id=_uid(950),
            view_ref=_uid(951),
            revision=1,
            risk='R3',
            release='verified_batch',
            blocks=[
                build_commerce_action_card_block(
                    block_id=_uid(952),
                    category='hotel',
                    offer_ref=_uid(953),
                    target_ref=_uid(954),
                    seller='示例酒店合作方',
                    mor='示例收款方',
                    cancellation_ref=_uid(955),
                    suitability='verified',
                    expires_at='2026-12-27T11:00:00+00:00',
                    policy_ref=_uid(956),
                ),
                build_inline_widget_block(
                    block_id=_uid(957),
                    widget='fx',
                    snapshot_ref=_uid(958),
                    observed_at='2026-12-27T09:30:00+00:00',
                    expires_at='2026-12-27T10:30:00+00:00',
                ),
            ],
            projection_id=_uid(500),
            authority_ref=_uid(501),
            now=clock[0],
        )
        engine.append_event(scope, turn.turn_id, event_type='verified_block', payload=batch)

        # Before expiry: snapshot & replay return original commerce + widget cards.
        snap_fresh = engine.authorized_snapshot(scope, turn.turn_id)
        self.assertEqual([b['kind'] for b in snap_fresh.events[0].payload['blocks']], ['commerce_action_card', 'inline_widget'])

        # Advance wall clock past both expiries -> snapshot & replay MUST degrade both to prose expiry notices.
        clock[0] = datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc)
        snap_stale = engine.authorized_snapshot(scope, turn.turn_id)
        stale_blocks = snap_stale.events[0].payload['blocks']
        self.assertEqual([b['kind'] for b in stale_blocks], ['prose', 'prose'])
        self.assertIn('已过期', stale_blocks[0]['runs'][0]['text'])
        self.assertIn('已过期', stale_blocks[1]['runs'][0]['text'])

        replay_stale = engine.replay_events(scope, turn.turn_id, after_seq=0)
        replay_blocks = replay_stale.events[0].payload['blocks']
        self.assertEqual([b['kind'] for b in replay_blocks], ['prose', 'prose'])


if __name__ == '__main__':
    unittest.main()
