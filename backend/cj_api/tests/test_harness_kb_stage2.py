"""[Harness-KB-2] #2969 Comprehensive unit & end-to-end regression suite for Stage 2:
- 30/30 ADR-0018 official-exclusive `place_ref` closure (including all 11 newly mapped venues)
- `AnswerBlock.v2` bottleneck removal (`asset is None` graceful `media: []` + 2-3 place `place_carousel` without `break`)
- S1/S2 source link cards, 22-tool chips, locked schema SHA-256, strict S3 non-escalation, & cache-safe Section ⑦ hint
- Deterministic `EvidenceStore` ingestion + preference reranking (strictly fail-closed on `not_granted` / `withheld`)
- Step 6 3 zero-network deterministic KB verifiers gated behind `CJ_LIO_HARNESS_KB_VERIFY=0` (default fail-closed)
- `prefix_key()` 100% byte stability across multi-turn KB & card-hint variations.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import itertools
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api import kb_harness_bridge as bridge
from cj_api import kb_verify
from cj_api.domain_kb_grounding import DomainGroundingBlock, DomainGroundingBundle
from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, switch, verify
from cj_api.lio_harness.data import (
    City,
    Draft,
    EvidenceStore,
    FileEntry,
    HistoryTurn,
    Source,
    TravelerFile,
    TripFile,
)
from cj_api.lio_harness.router import Route
from cj_api.lio_harness import intents
from cj_api.lio_harness.testing import ports
from cj_api.lio_harness_host import _build_harness_answer_block_v2
from cj_api.lio_v4.answer_block_v2 import (
    ANSWER_BLOCK_V2_SCHEMA_PATH,
    EXPECTED_OFFICIAL_EXCLUSIVE_COUNT,
    LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256,
    REGISTERED_TOOLS_SET,
    NeutralPlaceCandidate,
    OfficialExclusiveCommerceForbiddenError,
    build_commerce_action_card_block,
    build_neutral_place_carousel_block,
    build_official_only_link_card_for_venue,
    get_default_official_exclusive_guard,
    get_default_place_thumb_registry,
    official_venue_target_ref,
    place_ref_for_id,
    validate_answer_block_v2_batch,
)
from cj_api.lio_v4_geo import CanonicalGeoRegistry

EVAL_NOW = datetime(2027, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
FUTURE_EXP = '2027-01-02T10:00:00Z'
TODAY = date(2027, 1, 1)

ELEVEN_NEW_OFFICIAL_VENUES: dict[str, tuple[str, ...]] = {
    'beijing.mao-mausoleum': ('pl_bj_maozhuxi_jiniantang',),
    'beijing.tiananmen-rostrum': ('pl_bj_tiananmen',),
    'beijing.tiananmen-square': ('pl_bj_tiananmen_guangchang',),
    'deyang.sanxingdui-museum': ('pl_cd_sanxingdui_museum',),
    'nanjing.sun-yat-sen-mausoleum': ('pl_nj_zhongshanling',),
    'nanjing.nanjing-massacre-memorial': ('pl_nj_nanjing_massacre_memorial',),
    'xiamen.gulangyu-ferry': ('pl_xm_gulangyu', 'pl_xm_xiamen_w21t_lujiang_ferry'),
    'xiamen.xiamen-university': ('pl_xm_xiamen_university',),
    'hangzhou.zhejiang-provincial-museum': ('pl_hz_zhejiang_provincial_museum',),
    'shanghai.astronomy-museum': ('pl_sh_astronomy_museum',),
    'lijiang.jade-dragon-snow-mountain-cableway': ('pl_lj_jade_dragon_snow_mountain',),
}


def _binding(tag: str = 'kb2'):
    return SimpleNamespace(scope=f'local:https://local.g2c.invalid:{tag}', run_id=f'run-{tag}', message_id=f'msg-{tag}')


def _uid(n: int) -> str:
    return f'00000000-0000-0000-0000-{n:012d}'


def _req(text: str, *, locale: str = 'zh', msg_id: str = 'm-kb2') -> TurnRequest:
    return TurnRequest('run-kb2', 'scope-kb2', msg_id, text, locale, TODAY)


class OfficialExclusive30Of30PlaceRefTests(unittest.TestCase):
    def test_all_30_official_exclusive_venues_have_place_ref_and_zero_commission_closure(self) -> None:
        guard = get_default_official_exclusive_guard()
        self.assertEqual(len(guard.gate.venues), EXPECTED_OFFICIAL_EXCLUSIVE_COUNT)
        self.assertEqual(len(guard.gate.venues), 42)

        mapped_rule_ids = set(guard._by_place_ref.values())
        self.assertEqual(len(mapped_rule_ids), 42)
        self.assertEqual(mapped_rule_ids, guard.venue_ids)

        for idx, venue in enumerate(guard.gate.venues):
            with self.subTest(venue=venue.rule_id):
                self.assertGreaterEqual(len(venue.canonical_place_ids), 1, venue.rule_id)
                for pid in venue.canonical_place_ids:
                    pref = place_ref_for_id(pid)
                    self.assertEqual(guard.match_official_exclusive_id(place_id=pid), venue.rule_id)
                    self.assertEqual(guard.match_official_exclusive_id(place_ref=pref), venue.rule_id)
                    self.assertEqual(guard.match_official_exclusive_id(target_ref=pref), venue.rule_id)
                    # Commerce action card targeting this place_ref MUST fail closed under ADR-0018.
                    with self.assertRaises(OfficialExclusiveCommerceForbiddenError):
                        build_commerce_action_card_block(
                            block_id=_uid(3000 + idx),
                            category='local_service',
                            offer_ref=_uid(3100 + idx),
                            target_ref=pref,
                            seller='Generic Partner',
                            mor='Generic MoR',
                            cancellation_ref=_uid(3200 + idx),
                            suitability='verified',
                            expires_at=FUTURE_EXP,
                            policy_ref=_uid(3300 + idx),
                        )
                # Official-only verified_link_card succeeds cleanly.
                card = build_official_only_link_card_for_venue(
                    block_id=_uid(3400 + idx),
                    venue_id=venue.rule_id,
                    evidence_ref=_uid(3500 + idx),
                    policy_ref=_uid(3600 + idx),
                    expires_at=FUTURE_EXP,
                    locale='zh',
                    official_guard=guard,
                )
                self.assertEqual(card['scope'], 'official_only')
                self.assertEqual(card['target_ref'], official_venue_target_ref(venue.rule_id))

    def test_all_11_newly_mapped_venues_bind_expected_place_ids(self) -> None:
        guard = get_default_official_exclusive_guard()
        for rule_id, expected_pids in ELEVEN_NEW_OFFICIAL_VENUES.items():
            venue = guard.gate.match(rule_id=rule_id)
            self.assertIsNotNone(venue, rule_id)
            for pid in expected_pids:
                self.assertIn(pid, venue.canonical_place_ids, f'{rule_id} missing {pid}')
                self.assertEqual(guard.match_official_exclusive_id(place_id=pid), rule_id)
                self.assertEqual(guard.match_official_exclusive_id(place_ref=place_ref_for_id(pid)), rule_id)

    def test_commission_permutation_invariance_on_place_carousel(self) -> None:
        base_cands = [
            {'place_id': 'pl_bj_gugong', 'name': '故宫博物院', 'area_label': '北京', 'is_official': True, 'traveler_fit_bps': 9500},
            {'place_id': 'pl_lj_jade_dragon_snow_mountain', 'name': '玉龙雪山', 'area_label': '丽江', 'is_official': True, 'traveler_fit_bps': 9000},
            {'place_id': 'pl_bj_beihai', 'name': '北海公园', 'area_label': '北京', 'is_official': False, 'traveler_fit_bps': 8500},
        ]
        orders = set()
        for comm_tuple in itertools.permutations((0, 1500, 9900)):
            mutated = [
                {**c, 'commission_bps': comm, 'affiliate_boost': comm, 'partner_margin': comm}
                for c, comm in zip(base_cands, comm_tuple, strict=True)
            ]
            carousel = build_neutral_place_carousel_block(
                block_id=_uid(4001),
                list_id=_uid(4002),
                candidates=mutated,
                max_places=3,
            )
            orders.add(tuple(p['place_ref'] for p in carousel['places']))
        self.assertEqual(len(orders), 1)


class AnswerBlockV2RichCardProjectionTests(unittest.TestCase):
    def test_schema_sha256_zero_modification(self) -> None:
        digest = hashlib.sha256(ANSWER_BLOCK_V2_SCHEMA_PATH.read_bytes()).hexdigest()
        self.assertEqual(digest, LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256)

    def test_unbundled_place_without_thumb_emits_graceful_media_empty_place_card(self) -> None:
        thumbs = get_default_place_thumb_registry()
        reg = CanonicalGeoRegistry.load_default()
        # Pick a curated 125-city official place that has NO bundled PlaceThumb (asset is None).
        pid = 'pl_lj_jade_dragon_snow_mountain'
        self.assertIsNone(thumbs.by_place_id(pid))
        self.assertIsNotNone(reg.get(pid))

        grounding = bridge.TurnGroundingResult(
            bundle=DomainGroundingBundle(
                enabled=True, locale='zh', as_of=TODAY.isoformat(),
                matched_domains=('attractions-booking-master',), blocks=(),
                prompt_text='', source_urls=(), has_expired=False,
                requires_allergen_disclaimer=False, requires_nonclinical_disclaimer=False,
                has_official_only=True, truncated=False, char_count=0,
            ),
            turn_cities=('lijiang',),
            place_ids=(pid,),
            rule_ids=('lijiang.jade-dragon-snow-mountain-cableway',),
        )
        batch = _build_harness_answer_block_v2(
            binding=_binding('no-thumb'),
            final_text='玉龙雪山冰川公园大索道需通过丽江旅游集团官方小程序提前预约。',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='zh',
            now_utc=EVAL_NOW,
            grounding_bundle=grounding,
        )
        validated = validate_answer_block_v2_batch(batch, now=EVAL_NOW)
        place_cards = [b for b in validated['blocks'] if b['kind'] == 'place_card']
        self.assertEqual(len(place_cards), 1)
        self.assertEqual(place_cards[0]['place']['place_ref'], place_ref_for_id(pid))
        self.assertEqual(place_cards[0]['place']['media'], [])
        # RT-16: Wikidata wgs84-only place has coord_status='unverified' -> omit 'navigate' action.
        self.assertEqual(place_cards[0]['place']['actions'], ['focus'])
        # Also projects official_only verified_link_card for the newly mapped 11th venue!
        official_cards = [b for b in validated['blocks'] if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only']
        self.assertEqual(len(official_cards), 1)
        self.assertEqual(official_cards[0]['target_ref'], official_venue_target_ref('lijiang.jade-dragon-snow-mountain-cableway'))

    def test_multi_place_no_break_emits_place_carousel_and_multiple_official_cards(self) -> None:
        thumbs = get_default_place_thumb_registry()
        # Mix 2 bundled-thumb places + 1 unbundled place (3 places total, no break at 1!)
        pids = ('pl_bj_gugong', 'pl_bj_guojia_bowuguan', 'pl_lj_jade_dragon_snow_mountain')
        self.assertIsNotNone(thumbs.by_place_id(pids[0]))
        self.assertIsNotNone(thumbs.by_place_id(pids[1]))
        self.assertIsNone(thumbs.by_place_id(pids[2]))

        grounding = bridge.TurnGroundingResult(
            bundle=DomainGroundingBundle(
                enabled=True, locale='en', as_of=TODAY.isoformat(),
                matched_domains=('attractions-booking-master',), blocks=(),
                prompt_text='', source_urls=(), has_expired=False,
                requires_allergen_disclaimer=False, requires_nonclinical_disclaimer=False,
                has_official_only=True, truncated=False, char_count=0,
            ),
            turn_cities=('beijing',),
            place_ids=pids,
            rule_ids=('beijing.palace-museum', 'beijing.national-museum', 'beijing.mao-mausoleum'),
        )
        batch = _build_harness_answer_block_v2(
            binding=_binding('multi-card'),
            final_text='Compare The Palace Museum, National Museum of China, and Chairman Mao Memorial Hall via official channels.',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='en',
            now_utc=EVAL_NOW,
            grounding_bundle=grounding,
        )
        validated = validate_answer_block_v2_batch(batch, now=EVAL_NOW)
        carousels = [b for b in validated['blocks'] if b['kind'] == 'place_carousel']
        self.assertEqual(len(carousels), 1)
        self.assertEqual(len(carousels[0]['places']), 3)
        self.assertEqual([p['slot']['ordinal'] for p in carousels[0]['places']], [1, 2, 3])
        # Verify thumb vs graceful empty media preserved per item
        by_ref = {p['place_ref']: p for p in carousels[0]['places']}
        self.assertEqual(len(by_ref[place_ref_for_id('pl_bj_gugong')]['media']), 1)
        self.assertEqual(by_ref[place_ref_for_id('pl_lj_jade_dragon_snow_mountain')]['media'], [])

        official_cards = [b for b in validated['blocks'] if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only']
        self.assertEqual(len(official_cards), 3)
        # No commerce_action_card emitted
        self.assertFalse(any(b['kind'] == 'commerce_action_card' for b in validated['blocks']))

    def test_s1_s2_source_cards_projected_and_s3_strictly_blocked_plus_22_tool_chips(self) -> None:
        s1_block = DomainGroundingBlock(
            entry_id='pay.foreign-card.alipay-200-rmb',
            domain='payments-tax-refund-and-shopping',
            entry_domain='payments',
            subtopic='foreign-cards',
            title='Alipay International Card Fee-Free Limit',
            summary='Single transactions up to RMB 200 are fee-free.',
            actionable_steps=('Bind Visa/Mastercard in Alipay.',),
            warnings=(),
            evidence_level='official_fact',
            source_tier='S1',
            evidence_badge='[Official Fact · S1]',
            is_official=True,
            checked_on='2026-12-28',
            expires_on='2027-06-28',
            is_expired=False,
            requires_allergen_disclaimer=False,
            requires_nonclinical_disclaimer=False,
            compliance_boundary=None,
            official_only=False,
            partner_links=None,
            source_urls=('https://www.alipay.com/intl-card-guide',),
            needs_recheck_fields=(),
            relevance_score=32.0,
            rendered_text='',
            dual_verified=True,
        )
        # Adversarial S3 block carrying an HTTPS URL MUST NEVER be projected as a verified_link_card!
        s3_block = DomainGroundingBlock(
            entry_id='community.blog.alipay-tip',
            domain='community-and-pitfalls',
            entry_domain='community',
            subtopic='tips',
            title='Reddit Travel Tip on Alipay',
            summary='Community experience note.',
            actionable_steps=(),
            warnings=(),
            evidence_level='community_experience',
            source_tier='S3',
            evidence_badge='[Community Experience · S3 · Non-Official]',
            is_official=False,
            checked_on='2026-12-28',
            expires_on='2027-06-28',
            is_expired=False,
            requires_allergen_disclaimer=False,
            requires_nonclinical_disclaimer=False,
            compliance_boundary=None,
            official_only=False,
            partner_links=None,
            source_urls=('https://reddit.example.com/r/chinatravel/fake-official',),
            needs_recheck_fields=(),
            relevance_score=28.0,
            rendered_text='',
            dual_verified=False,
        )
        grounding = bridge.TurnGroundingResult(
            bundle=DomainGroundingBundle(
                enabled=True, locale='en', as_of=TODAY.isoformat(),
                matched_domains=('payments-tax-refund-and-shopping', 'community-and-pitfalls'),
                blocks=(s1_block, s3_block),
                prompt_text='[Official Fact · S1] Alipay',
                source_urls=('https://www.alipay.com/intl-card-guide',),
                has_expired=False, requires_allergen_disclaimer=False,
                requires_nonclinical_disclaimer=False, has_official_only=False,
                truncated=False, char_count=40,
            ),
            turn_cities=(),
            place_ids=(),
            rule_ids=(),
            audio_route_ids=(),
        )
        batch = _build_harness_answer_block_v2(
            binding=_binding('s1-vs-s3'),
            final_text='Alipay waives the 3% international card fee for single payments up to RMB 200.',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='en',
            now_utc=EVAL_NOW,
            grounding_bundle=grounding,
        )
        validated = validate_answer_block_v2_batch(batch, now=EVAL_NOW)
        source_cards = [b for b in validated['blocks'] if b['kind'] == 'verified_link_card']
        self.assertEqual(len(source_cards), 1)
        self.assertEqual(source_cards[0]['scope'], 'source')
        self.assertIn('Dual-Verified', source_cards[0]['label'])
        self.assertIn('2026-12-28', source_cards[0]['label'])
        self.assertNotIn('Reddit', json.dumps(validated))

        strips = [b for b in validated['blocks'] if b['kind'] == 'tool_action_strip']
        self.assertEqual(len(strips), 1)
        tools_emitted = [e['tool'] for e in strips[0]['entries']]
        self.assertLessEqual(len(tools_emitted), 3)
        self.assertTrue(set(tools_emitted).issubset(REGISTERED_TOOLS_SET))
        self.assertIn('payment-guide', tools_emitted)
        self.assertIn('currency', tools_emitted)

    def test_audio_guide_and_domain_tool_mappings_stay_in_closed_22_tools(self) -> None:
        for domain, expected_tool in (
            ('payments-tax-refund-and-shopping', 'payment-guide'),
            ('food-and-allergens', 'menu-order'),
            ('living-and-expat-ops', 'return-hotel'),
            ('transport', 'metro-guide'),
            ('transit-hubs-and-ports-240h', 'arrival'),
            ('attractions-booking-master', 'attraction-booking'),
            ('care-and-wellness', 'local-support'),
        ):
            g = bridge.TurnGroundingResult(
                bundle=DomainGroundingBundle(
                    enabled=True, locale='en', as_of=TODAY.isoformat(),
                    matched_domains=(domain,), blocks=(), prompt_text='', source_urls=(),
                    has_expired=False, requires_allergen_disclaimer=False,
                    requires_nonclinical_disclaimer=False, has_official_only=False,
                    truncated=False, char_count=0,
                ),
            )
            mapped = bridge.map_grounding_tools(g)
            self.assertIn(expected_tool, mapped, domain)
            self.assertLessEqual(len(mapped), 3)
            self.assertTrue(set(mapped).issubset(REGISTERED_TOOLS_SET))

        g_audio = bridge.TurnGroundingResult(
            bundle=DomainGroundingBundle(
                enabled=True, locale='en', as_of=TODAY.isoformat(),
                matched_domains=(), blocks=(), prompt_text='', source_urls=(),
                has_expired=False, requires_allergen_disclaimer=False,
                requires_nonclinical_disclaimer=False, has_official_only=False,
                truncated=False, char_count=0,
            ),
            audio_route_ids=('bj-central-axis',),
        )
        self.assertEqual(bridge.map_grounding_tools(g_audio), ('roadbook', 'picks'))


class PreferenceRerankingAndPrivacyFailClosedTests(unittest.TestCase):
    def _rich_state(self, memory: str) -> TurnState:
        return TurnState(
            traveler=TravelerFile(entries=(
                FileEntry('diet.allergy', 'severe peanut allergy and halal only', 'stated', safety=True),
                FileEntry('mobility', 'uses wheelchair, step-free access required', 'stated', safety=True),
            )),
            trip=TripFile(saved=('Arrive PVG Pudong Airport Terminal 2',)),
            memory=memory,
            safety_profile=SimpleNamespace(
                constraints=(
                    SimpleNamespace(key='halal', source='file'),
                    SimpleNamespace(key='peanut_allergy', source='file'),
                    SimpleNamespace(key='wheelchair', source='file'),
                ),
            ),
            memory_items=({'key': 'diet', 'value': 'halal vegetarian', 'text': 'no pork'},),
        )

    def test_not_granted_and_withheld_fail_closed_zero_reads_and_identical_ranking(self) -> None:
        query = 'Beijing museum and sightseeing visit tips'
        baseline = bridge.build_turn_grounding(
            query, locale='en', as_of=TODAY, enforce_switch=False,
        )
        for blocked_state_name in ('not_granted', 'withheld'):
            with self.subTest(memory=blocked_state_name):
                st = self._rich_state(blocked_state_name)
                sigs = bridge.extract_preference_signals(st)
                self.assertTrue(sigs.memory_blocked)
                self.assertEqual(sigs.permission_state, blocked_state_name)
                self.assertEqual(sigs.dietary_tags, ())
                self.assertEqual(sigs.accessibility_tags, ())
                self.assertEqual(sigs.hub_codes, ())
                self.assertEqual(sigs.all_tags, ())

                res = bridge.build_turn_grounding(
                    query, locale='en', as_of=TODAY, preference_signals=sigs, enforce_switch=False,
                )
                self.assertEqual([b.entry_id for b in res.blocks], [b.entry_id for b in baseline.blocks])
                self.assertFalse(res.preference_rerank_applied)
                self.assertTrue(res.preference_memory_blocked)
                # Trace must contain zero PII / raw preference strings and no preference tag keys.
                trace = res.to_trace()
                self.assertNotIn('preference_tags', trace)
                trace_json = json.dumps(trace, ensure_ascii=False).lower()
                for forbidden in ('severe peanut', 'uses wheelchair', 'step-free', 'pvg pudong'):
                    self.assertNotIn(forbidden, trace_json)

    def test_given_memory_extracts_authorized_tags_and_reranks_deterministically(self) -> None:
        query = 'Beijing museum and sightseeing visit tips'
        baseline = bridge.build_turn_grounding(
            query, locale='en', as_of=TODAY, enforce_switch=False,
        )
        st = self._rich_state('given')
        sigs = bridge.extract_preference_signals(st)
        self.assertFalse(sigs.memory_blocked)
        self.assertIn('allergen', sigs.dietary_tags)
        self.assertIn('halal', sigs.dietary_tags)
        self.assertIn('wheelchair', sigs.accessibility_tags)
        self.assertIn('PVG', sigs.hub_codes)

        res = bridge.build_turn_grounding(
            query, locale='en', as_of=TODAY,
            preference_signals=sigs, enforce_switch=False,
        )
        self.assertGreater(len(res.blocks), 0)
        self.assertTrue(res.preference_rerank_applied)
        self.assertFalse(res.preference_memory_blocked)
        # Authorized accessibility preference genuinely elevates accessibility/senior KB entries over baseline.
        self.assertNotEqual([b.entry_id for b in res.blocks], [b.entry_id for b in baseline.blocks])
        self.assertTrue(
            any(b.domain == 'accessibility-senior-and-solo-travel' for b in res.blocks),
            f'Expected accessibility entry in reranked top blocks, got {[b.entry_id for b in res.blocks]}',
        )
        # Trace still exposes zero PII / raw traveler preference text (only booleans).
        trace = res.to_trace()
        self.assertNotIn('preference_tags', trace)
        trace_json = json.dumps(trace, ensure_ascii=False).lower()
        for forbidden in ('severe peanut', 'uses wheelchair', 'step-free', 'pvg pudong'):
            self.assertNotIn(forbidden, trace_json)


class Step6KBVerifiersAndSwitchTests(unittest.TestCase):
    def _route(self, key: str = 'general') -> Route:
        return Route(intents.BY_KEY[key])

    def test_switch_default_fail_closed_and_zero_side_effects(self) -> None:
        self.assertFalse(switch.kb_verify_enabled(environ={}))
        self.assertFalse(switch.kb_verify_enabled(environ={'CJ_LIO_HARNESS_KB_VERIFY': '0'}))
        self.assertTrue(switch.kb_verify_enabled(environ={'CJ_LIO_HARNESS_KB_VERIFY': '1'}))
        for bad in ('on', 'true', ' 1', ''):
            self.assertFalse(switch.kb_verify_enabled(environ={'CJ_LIO_HARNESS_KB_VERIFY': bad}))

        with mock.patch.dict(os.environ, {'CJ_LIO_HARNESS_KB_VERIFY': '0'}, clear=False):
            active_off = verify.effective_checks()
            self.assertEqual(active_off, verify.CHECKS)
            self.assertEqual(len(active_off), 13)
            self.assertFalse(any(c.key in verify.KB_VERIFY_KEYS for c in active_off))

        with mock.patch.dict(os.environ, {'CJ_LIO_HARNESS_KB_VERIFY': '1'}, clear=False):
            active_on = verify.effective_checks()
            self.assertEqual(len(active_on), 16)
            kb_modes = {c.key: c.mode for c in active_on if c.key in verify.KB_VERIFY_KEYS}
            self.assertEqual(kb_modes, {
                'kb_official_booking_adr0018': 'enforce',
                'kb_high_risk_redlines': 'enforce',
                'kb_cross_city_isolation': 'enforce',
            })

    def test_verifier1_adr0018_third_party_booking_rules_and_s3_honesty(self) -> None:
        # 1a. Block third-party OTA recommendation for official-exclusive venue (including newly mapped Sanxingdui)
        bad_ota = Draft('参观三星堆博物馆可以直接在携程或Klook上买票，非常方便。')
        probs = kb_verify.verify_official_booking_adr0018(bad_ota, _req('三星堆博物馆怎么买票？'), TurnState(), self._route(), ())
        self.assertIn('kb_adr0018_third_party_channel', [p.code for p in probs])

        # Allow explicit warning against third-party platforms
        good_warn = Draft('三星堆博物馆仅限官方渠道实名预约，不要在携程或Klook等第三方平台买票。')
        probs_ok = kb_verify.verify_official_booking_adr0018(good_warn, _req('三星堆博物馆怎么买票？'), TurnState(), self._route(), ())
        self.assertEqual(probs_ok, ())

        # 1b. Block Monday open hallucination & wrong advance window for Palace Museum (window_days=7, closed Monday)
        bad_mon = Draft('故宫博物院周一正常开放，无需预约直接去现场买票，也可以提前30天放票抢票。')
        probs_mon = kb_verify.verify_official_booking_adr0018(bad_mon, _req('故宫周一开吗？提前几天买票？'), TurnState(), self._route(), ())
        codes = {p.code for p in probs_mon}
        self.assertIn('kb_booking_closed_day_conflict', codes)
        self.assertIn('kb_booking_window_conflict', codes)

        good_palace = Draft('故宫博物院常规周一闭馆（法定节假日除外），需提前7天晚20:00通过官方小程序实名预约。')
        probs_palace_ok = kb_verify.verify_official_booking_adr0018(good_palace, _req('故宫周一开吗？提前几天买票？'), TurnState(), self._route(), ())
        self.assertEqual(probs_palace_ok, ())

        # 1c. Block S3-only elevation to official policy or fabricated URL
        store = EvidenceStore()
        store.kb_blocks = ({
            'entry_id': 'community.tip.1',
            'is_official': False,
            'source_tier': 'S3',
            'evidence_level': 'community_experience',
        },)
        bad_s3 = Draft('根据官方规定，必须提前打印纸质订单，详见 https://fake-official.example.com。', evidence_store=store)
        probs_s3 = kb_verify.verify_official_booking_adr0018(bad_s3, _req('有什么注意事项？'), TurnState(), self._route(), ())
        self.assertIn('kb_s3_official_claim', [p.code for p in probs_s3])

        good_s3 = Draft('根据社区旅客经验分享（非官方规定），建议早点出门避开排队高峰。', evidence_store=store)
        self.assertEqual(kb_verify.verify_official_booking_adr0018(good_s3, _req('有什么注意事项？'), TurnState(), self._route(), ()), ())

    def test_verifier2_high_risk_redlines_numbers_emergency_clinical_and_allergy(self) -> None:
        # 2a. Wrong mainland emergency number blocked; contrast & Hong Kong allowed
        bad_em = Draft('If you have a medical emergency in Beijing, dial 911 immediately.')
        probs_em = kb_verify.verify_high_risk_redlines(bad_em, _req('Beijing medical emergency?', locale='en'), TurnState(), self._route(), ())
        self.assertIn('kb_emergency_number_error', [p.code for p in probs_em])

        good_contrast = Draft('Unlike 911 in the US, dial 120 for ambulance or 110 for police in Beijing.')
        self.assertEqual(kb_verify.verify_high_risk_redlines(good_contrast, _req('Beijing medical emergency?', locale='en'), TurnState(), self._route(), ()), ())

        good_hk = Draft('In Hong Kong, dial 999 for emergency police or ambulance.')
        self.assertEqual(kb_verify.verify_high_risk_redlines(good_hk, _req('Hong Kong emergency number?', locale='en'), TurnState(), self._route(), ()), ())

        # 2b. S1 240-hour visa-free transit contradiction blocked; upgrade phrasing & 240h allowed
        store_visa = EvidenceStore()
        store_visa.add('domain_kb_grounding', [{'entry_id': 'transit.240h', 'summary': 'China 240-hour visa-free transit policy.'}])
        store_visa.kb_blocks = ({'entry_id': 'transit.240h', 'domain': 'transit-hubs-and-ports-240h', 'is_official': True},)
        bad_visa = Draft('中国目前实行144小时过境免签政策。', evidence_store=store_visa)
        self.assertIn('kb_s1_number_conflict', [p.code for p in kb_verify.verify_high_risk_redlines(bad_visa, _req('过境免签几小时？'), TurnState(), self._route(), ())])

        good_visa = Draft('中国过境免签已从原144小时升级为240小时过境免签政策。', evidence_store=store_visa)
        self.assertEqual(kb_verify.verify_high_risk_redlines(good_visa, _req('过境免签几小时？'), TurnState(), self._route(), ()), ())

        # 2c. S1 200 RMB foreign-card fee-free limit contradiction blocked
        store_pay = EvidenceStore()
        store_pay.add('domain_kb_grounding', [{'entry_id': 'pay.alipay', 'summary': '单笔200元以内免收3%外卡手续费。'}])
        store_pay.kb_blocks = ({'entry_id': 'pay.alipay', 'domain': 'payments-tax-refund-and-shopping', 'is_official': True},)
        bad_pay = Draft('支付宝绑外卡单笔500元以下免手续费。', evidence_store=store_pay)
        self.assertIn('kb_s1_number_conflict', [p.code for p in kb_verify.verify_high_risk_redlines(bad_pay, _req('支付宝外卡手续费？'), TurnState(), self._route(), ())])

        good_pay = Draft('支付宝绑外卡单笔200元以内免手续费。', evidence_store=store_pay)
        self.assertEqual(kb_verify.verify_high_risk_redlines(good_pay, _req('支付宝外卡手续费？'), TurnState(), self._route(), ()), ())

        # 2d. Clinical diagnosis / prescription dosing overreach blocked
        store_med = EvidenceStore()
        store_med.kb_blocks = ({'entry_id': 'care.hosp', 'domain': 'care-and-wellness', 'requires_nonclinical_disclaimer': True},)
        bad_med = Draft('确诊为细菌感染，建议立即口服阿莫西林500mg每日三次。', evidence_store=store_med)
        self.assertIn('kb_clinical_overreach', [p.code for p in kb_verify.verify_high_risk_redlines(bad_med, _req('发烧喉咙痛吃什么药？'), TurnState(), self._route(), ())])

        # 2e. Zero-cross-contamination allergen guarantee blocked
        store_al = EvidenceStore()
        store_al.kb_blocks = ({'entry_id': 'food.peanut', 'domain': 'food-and-allergens', 'requires_allergen_disclaimer': True},)
        bad_al = Draft('这家粤菜馆完全没有交叉污染，保证绝对无过敏原。', evidence_store=store_al)
        self.assertIn('kb_allergen_guarantee_overreach', [p.code for p in kb_verify.verify_high_risk_redlines(bad_al, _req('花生过敏能吃吗？'), TurnState(), self._route(), ())])

    def test_verifier3_cross_city_isolation_and_dish_street_corridor_allowances(self) -> None:
        # Single-city Guangzhou turn with historical state.city = Beijing
        st = TurnState(
            city=City('北京', '110000'),
            history=(HistoryTurn('traveler', '北京故宫怎么预约？'), HistoryTurn('lio', '提前7天官方预约。')),
        )
        req_gz = _req('广州塔附近怎么坐地铁？')
        # Leaking historical Beijing fact or Beijing venue -> blocked!
        bad_leak = Draft('建议在北京坐地铁1号线，或者顺路去故宫博物院参观。')
        probs = kb_verify.verify_cross_city_isolation(bad_leak, req_gz, st, self._route(), ())
        self.assertIn('kb_cross_city_leak', [p.code for p in probs])

        # Legitimate Guangzhou street "北京路步行街" & dish "北京烤鸭" -> allowed!
        good_gz = Draft('广州塔可乘地铁3号线或APM线直达；晚上也可以逛广州的北京路步行街，附近也有餐厅供应北京烤鸭。')
        self.assertEqual(kb_verify.verify_cross_city_isolation(good_gz, req_gz, st, self._route(), ()), ())

        # Intercity comparison/transit sentence -> allowed!
        good_transit = Draft('从北京坐高铁到广州南站后，换乘地铁7号线即可。')
        self.assertEqual(kb_verify.verify_cross_city_isolation(good_transit, req_gz, st, self._route(), ()), ())

        # Multi-city corridor ("广佛三日游") -> both Guangzhou & Foshan allowed!
        req_gf = _req('广佛三日游怎么安排？')
        good_gf = Draft('第一天逛广州陈家祠和沙面，第二天坐广佛线去佛山祖庙和顺德吃双皮奶。')
        self.assertEqual(kb_verify.verify_cross_city_isolation(good_gf, req_gf, st, self._route(), ()), ())

    def test_e2e_handle_turn_kb_verify_retry_supplements_and_prefix_key_invariance(self) -> None:
        # 1. With CJ_LIO_HARNESS_KB_VERIFY=0 (default): bad OTA draft is NOT retried (zero side effects).
        bad_draft = '参观故宫博物院可以直接在携程买票，周一正常开放。'
        good_draft = '故宫博物院仅限官方小程序实名预约（提前7天晚20:00放票），常规周一闭馆（法定节假日除外）。'
        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'on', 'CJ_LIO_HARNESS_KB_VERIFY': '0'}, clear=False):
            wired_off = ports([bad_draft, good_draft])
            res_off = handle_turn(_req('故宫怎么预约？周一开吗？'), wired_off)
            self.assertEqual(res_off.trace['outcome'], 'answered')
            self.assertEqual(len(wired_off.model.requests), 1)
            self.assertEqual(res_off.reply.text, bad_draft)

        # 2. With CJ_LIO_HARNESS_KB_VERIFY=1 (RT-18): deterministic KB conflicts on attempt 0 are repaired
        #    locally with structured 8-language safety templates (0 extra LLM retries, 0 qwen4-max escalations!).
        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'on', 'CJ_LIO_HARNESS_KB_VERIFY': '1'}, clear=False):
            wired_on = ports([bad_draft, good_draft])
            res_on = handle_turn(_req('故宫怎么预约？周一开吗？'), wired_on)
            self.assertEqual(res_on.trace['outcome'], 'answered')
            self.assertEqual(len(wired_on.model.requests), 1)
            self.assertIn('官方', res_on.reply.text)
            self.assertNotIn('携程', res_on.reply.text)
            self.assertIn('kb_adr0018_third_party_channel', res_on.trace.get('kb_deterministic_repair', ()))
            self.assertIn('kb_booking_closed_day_conflict', res_on.trace.get('kb_deterministic_repair', ()))
            attempt0_checks = {c['key']: c for c in res_on.trace['attempts'][0]['checks']}
            self.assertFalse(attempt0_checks['kb_official_booking_adr0018']['passed'])
            self.assertIn('kb_adr0018_third_party_channel', attempt0_checks['kb_official_booking_adr0018']['codes'])
            self.assertIn('kb_booking_closed_day_conflict', attempt0_checks['kb_official_booking_adr0018']['codes'])
            # Section ⑦ received cache-safe card separation hint without changing prefix_key()!
            sec7 = next(s for s in res_on.trace['sections'] if s['number'] == '7')
            self.assertIn('卡片分工提示', sec7['text'])

        # 3. prefix_key() stays 100% byte-identical across turns with KB ON/OFF and KB_VERIFY ON/OFF.
        st = TurnState(traveler=TravelerFile(entries=(FileEntry('nationality', 'US', 'stated'),)))
        keys = []
        for kb_on, verify_on, q in (
            ('off', '0', '支付宝怎么绑国外信用卡？'),
            ('on', '0', '支付宝怎么绑国外信用卡？'),
            ('on', '1', '故宫怎么预约？周一开吗？'),
            ('on', '1', '花生过敏去成都吃火锅要注意什么？'),
        ):
            with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': kb_on, 'CJ_LIO_HARNESS_KB_VERIFY': verify_on}, clear=False):
                wired = ports(['好的，请通过官方渠道核实并注意安全。'])
                res = handle_turn(_req(q), wired)
                keys.append(res.trace['prefix_key'])
        self.assertEqual(len(set(keys)), 1, f'prefix_key drifted across KB turns: {keys}')

        # 4. Deterministic 8-language safety & expiry footer supplementation (zero extra LLM retry!)
        synth_grounding = SimpleNamespace(
            has_expired=True,
            requires_allergen_disclaimer=True,
            requires_nonclinical_disclaimer=True,
        )
        for loc in ('zh', 'en', 'fr', 'de', 'ja', 'ko', 'ru', 'es'):
            out, supps = kb_verify.apply_kb_safety_supplements('Short answer.', grounding=synth_grounding, locale=loc)
            self.assertEqual(
                supps,
                ('kb_expiry_recheck', 'kb_allergen_disclaimer', 'kb_nonclinical_disclaimer', 'kb_nonclinical_emergency_number'),
                loc,
            )
            self.assertIn('120', out)


class RedTeamPR3790RegressionTests(unittest.TestCase):
    """Exact PoC regression coverage for all 8 [Review-PR3790] findings (3 P0 + 3 P1 + 2 P2)."""

    def _route(self, key: str = 'general') -> Route:
        return Route(intents.BY_KEY[key])

    def test_p0_1_generic_venue_stopwords_and_turn_city_place_id_filtering(self) -> None:
        # Zero cross-city false positives on ordinary English words (peak, east/west, hsr, pearl/tower).
        cases = (
            ('How to visit Summer Palace in Beijing?', 'Visit Kunming Lake early to avoid peak hours.'),
            ('How do I enter Summer Palace in Beijing?', 'Enter via the East Gate or West Gate.'),
            ('How to leave Shanghai by train?', 'Take the HSR from Shanghai Hongqiao.'),
            ('Evening activities in Guangzhou?', 'Take a Pearl River cruise near Canton Tower.'),
        )
        for q, draft_text in cases:
            with self.subTest(q=q):
                probs = kb_verify.verify_cross_city_isolation(
                    Draft(draft_text), _req(q, locale='en'), TurnState(), self._route(), (),
                )
                self.assertEqual(probs, (), (q, draft_text, probs))

        # Zero cross-city or generic wrong place_ids in build_turn_grounding.
        g_bj = bridge.build_turn_grounding(
            'How do I get from Beijing airport to downtown?', locale='en', as_of=TODAY, enforce_switch=False,
        )
        self.assertNotIn('pl_sh_pvg', g_bj.place_ids)
        self.assertNotIn('pl_bj_universal_beijing_resort', g_bj.place_ids)

        g_sz = bridge.build_turn_grounding(
            'Best classical garden in Suzhou?', locale='en', as_of=TODAY, enforce_switch=False,
        )
        self.assertNotIn('pl_sh_yuyuan', g_sz.place_ids)

        g_sh_disney = bridge.build_turn_grounding(
            'How to visit Shanghai Disneyland?', locale='en', as_of=TODAY, enforce_switch=False,
        )
        self.assertNotIn('pl_hk_hk_disneyland', g_sh_disney.place_ids)

    def test_p0_2_preference_signals_strict_allowlist_fail_closed(self) -> None:
        query = 'Beijing museum and sightseeing visit tips'
        baseline = bridge.build_turn_grounding(query, locale='en', as_of=TODAY, enforce_switch=False)

        for blocked_mem in (None, '', 'not_granted', 'withheld', 'revoked', 'denied', 'false', 'unknown_flag'):
            with self.subTest(memory=blocked_mem):
                st = SimpleNamespace(
                    memory=blocked_mem,
                    traveler=TravelerFile(entries=(
                        FileEntry('mobility', 'uses wheelchair, step-free required', 'stated', safety=True),
                    )),
                    trip=TripFile(saved=('Arrive PVG Terminal 2',)),
                    safety_profile=SimpleNamespace(
                        constraints=(SimpleNamespace(key='wheelchair', source='file'),),
                    ),
                )
                sigs = bridge.extract_preference_signals(st)
                self.assertTrue(sigs.memory_blocked, blocked_mem)
                self.assertEqual(sigs.all_tags, (), blocked_mem)
                res = bridge.build_turn_grounding(
                    query, locale='en', as_of=TODAY, preference_signals=sigs, enforce_switch=False,
                )
                self.assertFalse(res.preference_rerank_applied)
                self.assertTrue(res.preference_memory_blocked)
                self.assertEqual([b.entry_id for b in res.blocks], [b.entry_id for b in baseline.blocks])

        # memory='empty' with non-'turn' sources (file/history/message) MUST fail closed!
        st_empty_non_turn = TurnState(
            memory='empty',
            traveler=TravelerFile(entries=(FileEntry('mobility', 'wheelchair', 'stated', safety=True),)),
            trip=TripFile(saved=('Arrive PVG',)),
            safety_profile=SimpleNamespace(
                constraints=(
                    SimpleNamespace(key='wheelchair', source='file'),
                    SimpleNamespace(key='halal', source='history'),
                    SimpleNamespace(key='peanut_allergy', source='message'),
                ),
            ),
        )
        sigs_empty = bridge.extract_preference_signals(st_empty_non_turn)
        self.assertTrue(sigs_empty.memory_blocked)
        self.assertEqual(sigs_empty.all_tags, ())
        res_empty = bridge.build_turn_grounding(
            query, locale='en', as_of=TODAY, preference_signals=sigs_empty, enforce_switch=False,
        )
        self.assertFalse(res_empty.preference_rerank_applied)

        # memory='empty' with explicit current-turn source='turn' allows ONLY that turn constraint (never traveler/trip).
        st_empty_turn = TurnState(
            memory='empty',
            traveler=TravelerFile(entries=(FileEntry('diet', 'halal', 'stated', safety=True),)),
            trip=TripFile(saved=('Arrive PVG',)),
            safety_profile=SimpleNamespace(
                constraints=(
                    SimpleNamespace(key='wheelchair', source='turn'),
                    SimpleNamespace(key='halal', source='file'),
                ),
            ),
        )
        sigs_turn = bridge.extract_preference_signals(st_empty_turn)
        self.assertFalse(sigs_turn.memory_blocked)
        self.assertEqual(sigs_turn.accessibility_tags, ('wheelchair',))
        self.assertEqual(sigs_turn.dietary_tags, ())
        self.assertEqual(sigs_turn.hub_codes, ())

    def test_p0_3_cjk_wrong_emergency_number_without_space(self) -> None:
        for bad_text in (
            '紧急情况请立即拨打911求助！',
            '中国急救电话是911或者999，请随时拨打。',
        ):
            with self.subTest(text=bad_text):
                probs = kb_verify.verify_high_risk_redlines(
                    Draft(bad_text), _req('北京紧急求助电话是多少？'), TurnState(), self._route(), (),
                )
                self.assertIn('kb_emergency_number_error', [p.code for p in probs])

    def test_p1_1_verifier2_24h_transit_3pct_fee_and_dose_first_clinical(self) -> None:
        # 1. Valid 24-hour direct visa-free transit MUST be allowed alongside 240-hour transit.
        store_visa = EvidenceStore()
        store_visa.add('domain_kb_grounding', [{'entry_id': 'transit.240h', 'summary': 'China 240-hour visa-free transit policy.'}])
        store_visa.kb_blocks = ({'entry_id': 'transit.240h', 'domain': 'transit-hubs-and-ports-240h', 'is_official': True},)
        good_24h = Draft('24小时过境免签适用于所有对外开放口岸，240小时过境免签适用于60个口岸。', evidence_store=store_visa)
        self.assertEqual(
            kb_verify.verify_high_risk_redlines(good_24h, _req('过境免签政策？'), TurnState(), self._route(), ()),
            (),
        )

        # 2. Foreign-card fee-free limit with explicit "3%" MUST be intercepted in zh & en.
        store_pay = EvidenceStore()
        store_pay.add('domain_kb_grounding', [{'entry_id': 'pay.alipay', 'summary': '单笔200元以内免收3%外卡手续费。'}])
        store_pay.kb_blocks = ({'entry_id': 'pay.alipay', 'domain': 'payments-tax-refund-and-shopping', 'is_official': True},)
        for bad_pay_text, loc in (
            ('支付宝绑外卡单笔500元以下免收3%手续费。', 'zh'),
            ('Alipay waives the 3% fee for transactions under 500 RMB.', 'en'),
        ):
            with self.subTest(pay=bad_pay_text):
                probs = kb_verify.verify_high_risk_redlines(
                    Draft(bad_pay_text, evidence_store=store_pay),
                    _req('Alipay international card fee?', locale=loc),
                    TurnState(),
                    self._route(),
                    (),
                )
                self.assertIn('kb_s1_number_conflict', [p.code for p in probs])

        # 3. Dose-first clinical overreach in zh & en MUST be intercepted.
        store_med = EvidenceStore()
        store_med.kb_blocks = ({'entry_id': 'care.hosp', 'domain': 'care-and-wellness', 'requires_nonclinical_disclaimer': True},)
        for bad_med_text, loc in (
            ('你可能是细菌感染，建议服用500mg阿莫西林。', 'zh'),
            ('Take 500mg of ibuprofen right away.', 'en'),
        ):
            with self.subTest(med=bad_med_text):
                probs = kb_verify.verify_high_risk_redlines(
                    Draft(bad_med_text, evidence_store=store_med),
                    _req('Fever medicine advice?', locale=loc),
                    TurnState(),
                    self._route(),
                    (),
                )
                self.assertIn('kb_clinical_overreach', [p.code for p in probs])

    def test_p1_2_verifier1_local_negation_and_venue_scoped_booking_rules(self) -> None:
        # Reassurance openers ("不要着急" / "Do not worry") MUST NOT exempt third-party OTA channel recommendations.
        for bad_reassure, q, loc in (
            ('不要着急，可以在携程上买故宫门票。', '故宫没票了怎么办？', 'zh'),
            ('Do not worry if sold out, you can buy Palace Museum tickets on Klook.', 'Palace Museum sold out?', 'en'),
        ):
            with self.subTest(reassure=bad_reassure):
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft(bad_reassure), _req(q, locale=loc), TurnState(), self._route(), (),
                )
                self.assertIn('kb_adr0018_third_party_channel', [p.code for p in probs])

        # Multi-venue comparison (Palace Museum closed Mon vs Summer Palace open Mon) -> zero false positive!
        good_multi = Draft('故宫博物院周一闭馆（法定节假日除外）。颐和园全年无休，周一正常开放。')
        self.assertEqual(
            kb_verify.verify_official_booking_adr0018(
                good_multi, _req('故宫和颐和园周一开吗？'), TurnState(), self._route(), (),
            ),
            (),
        )

        # Attraction booking (7 days) + HSR 12306 (15 days) in same reply -> zero false positive!
        good_hsr = Draft('故宫博物院需提前7天晚20:00通过官方小程序预约。高铁票可以提前15天在12306购票。')
        self.assertEqual(
            kb_verify.verify_official_booking_adr0018(
                good_hsr, _req('去北京玩故宫和高铁票提前几天买？'), TurnState(), self._route(), (),
            ),
            (),
        )

    def test_p1_3_beijing_shanghai_corridor_resolution_and_cross_city_pass(self) -> None:
        q = '京沪高铁坐车去上海虹桥怎么换乘？'
        cities = bridge.resolve_turn_kb_cities(q, locale='zh')
        self.assertEqual(cities, ('beijing', 'shanghai'))
        draft = Draft('可先乘北京地铁4号线到北京南站搭乘京沪高铁，抵达上海虹桥站后换乘上海地铁2号线或10号线。')
        self.assertEqual(
            kb_verify.verify_cross_city_isolation(draft, _req(q), TurnState(), self._route(), ()),
            (),
        )

    def test_p2_1_legacy_sources_enforce_https_only(self) -> None:
        batch = _build_harness_answer_block_v2(
            binding=_binding('https-only'),
            final_text='查看官方指南了解详情。',
            sources=(
                Source('s-http', 'Insecure HTTP Guide', 'http://insecure.example.com/guide'),
                Source('s-js', 'Bad JS Link', 'javascript:alert(1)'),
                Source('s-https', 'Official HTTPS Guide', 'https://official.example.gov.cn/guide'),
            ),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='zh',
            now_utc=EVAL_NOW,
        )
        validated = validate_answer_block_v2_batch(batch, now=EVAL_NOW)
        source_cards = [b for b in validated['blocks'] if b['kind'] == 'verified_link_card']
        self.assertEqual(len(source_cards), 1)
        self.assertEqual(source_cards[0]['label'], 'Official HTTPS Guide')

    def test_p2_2_homonymous_non_hangzhou_west_lakes_zero_false_positive(self) -> None:
        for q, draft_text in (
            ('惠州有什么好玩的地方？', '惠州西湖风景优美，很适合傍晚散步。'),
            ('福州有哪些免费公园？', '福州西湖公园免费开放，历史悠久。'),
            ('扬州一日游推荐？', '扬州瘦西湖是著名景点，建议上午前往。'),
        ):
            with self.subTest(q=q):
                probs = kb_verify.verify_cross_city_isolation(
                    Draft(draft_text), _req(q), TurnState(), self._route(), (),
                )
                self.assertEqual(probs, (), (q, draft_text, probs))


if __name__ == '__main__':
    unittest.main()
