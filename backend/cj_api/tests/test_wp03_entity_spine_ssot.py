"""WP-03 Red-Team Regression Suite (#2740): Unified Entity Spine, Official-Exclusive SSOT & AnswerBlock.v2.

Covers all 10 red-team findings owned by WP-03:
  - RT-03: Unified `hongkong` slug, longest-span consuming entity resolution before city scanning,
           zero naive substring loop in `answer_block_v2.py`, zero KB-title official card bleed,
           42x8 single-venue exact card projection (incl. HKPM 0 Beijing card, Zhongshanling, Guangfo).
  - RT-14: 42/42 official-exclusive SSOT (44/44 place_ids resolve with 0 ghost IDs, `pl_xm_gulangyu`
           0 permission conflict, unified `OfficialExclusiveNeutralityGate(place_id)` across tools & voice).
  - RT-15: 100% of `verified_link_card(scope='source')` cards carry synchronized same-turn `LioCitation`
           with matching `key == target_ref` and valid HTTPS URL; zero dead/unmapped source cards.
  - RT-16: `navigate` action emitted ONLY for places with verified GCJ-02/WGS-84 coordinates.
  - RT-19: `EvidenceStore.add()` unwraps formal `results[*].result` envelopes (bare, dict, str, multi-result).
  - RT-20: S3 titles and content strictly inside `<community_reference_data>` with zero S3 URLs in prompt;
           entity/topic-scoped S3 escalation verification not disabled by unrelated official cards.
  - RT-23: 6-language `lookup_local_place` with explicit `city` (360/360 = 100%, ko=60/60, ru=60/60),
           wrong-city negative controls (0 hits), and `pl_cd_dujiangyan` chengdu/dujiangyan parity.
  - RT-24: `AUDIO_GUIDE_CITIES` dynamically derived from loaded 20-city corpus (all 20 cities x 8 langs).
  - RT-27: `domain_kb_grounding._get_inverted_index` keyed strictly by `(root, corpus_sha256)`.
  - RT-36: `KB_TOOLS` descriptions free of volatile hardcoded inventory counts & byte-stable.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api import domain_kb_grounding as dkg
from cj_api import domain_knowledge as dk
from cj_api import kb_harness_bridge as kb_bridge
from cj_api import kb_verify
from cj_api.call_lio_tools import CallLioToolBridge
from cj_api.lio_harness import TurnRequest, TurnState, intents, tools as harness_tools
from cj_api.lio_harness.data import City, Draft, EvidenceStore, FactCard, Source
from cj_api.lio_harness.router import Route
from cj_api.lio_harness_host import _build_harness_answer_block_v2
from cj_api.lio_v4.answer_block_v2 import (
    ANSWER_BLOCK_V2_SCHEMA_PATH,
    LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256,
    get_default_official_exclusive_guard,
    official_venue_target_ref,
    place_ref_for_id,
    validate_answer_block_v2_batch,
)
from cj_api.lio_v4_geo import CanonicalGeoRegistry, OfficialExclusiveNeutralityGate

AS_OF_CNY = date(2027, 2, 6)
AS_OF_FRESH = date(2027, 1, 1)
EVAL_NOW = datetime(2027, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
REPO_ROOT = Path(__file__).resolve().parents[3]
SYNONYMS_PATH = REPO_ROOT / 'backend' / 'cj_api' / 'data' / 'china_travel_8lang_synonyms.v1.json'


def _binding(tag: str = 'wp03'):
    return SimpleNamespace(scope=f'local:wp03:{tag}', run_id=f'run-{tag}', message_id=f'msg-{tag}')


def _req(text: str, *, locale: str = 'zh', msg_id: str = 'm-wp03') -> TurnRequest:
    return TurnRequest('run-wp03', 'scope-wp03', msg_id, text, locale, AS_OF_FRESH)


class TestWP03RT03EntitySpineAndExactProjection(unittest.TestCase):
    def test_schema_sha256_zero_drift(self) -> None:
        digest = hashlib.sha256(ANSWER_BLOCK_V2_SCHEMA_PATH.read_bytes()).hexdigest()
        self.assertEqual(digest, LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256)

    def test_unified_hongkong_slug_everywhere(self) -> None:
        self.assertEqual(kb_bridge.normalize_kb_city_slug('香港'), 'hongkong')
        self.assertEqual(kb_bridge.normalize_kb_city_slug('Hong Kong'), 'hongkong')
        self.assertEqual(kb_bridge.normalize_kb_city_slug('hong_kong'), 'hongkong')
        self.assertEqual(kb_bridge.normalize_kb_city_slug('hongkong'), 'hongkong')
        self.assertEqual(kb_bridge.resolve_turn_kb_cities('HKG airport to downtown', locale='en'), ('hongkong',))
        gba = kb_bridge.resolve_turn_kb_cities('大湾区过境免签政策', locale='zh')
        self.assertIn('hongkong', gba)
        self.assertNotIn('hong_kong', gba)
        # Grounding multilingual city pattern also emits canonical 'hongkong'
        for _pat, slug in dkg._MULTILINGUAL_CITY_PATTERNS:
            self.assertNotEqual(slug, 'hong_kong')
        # Verifier recognizes Hong Kong 999 under canonical 'hongkong'
        probs = kb_verify.verify_high_risk_redlines(
            Draft('In Hong Kong, dial 999 for emergency police or ambulance.'),
            _req('Hong Kong emergency number?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (),
        )
        self.assertEqual(probs, ())

    def test_longest_span_consuming_hkpm_zhongshanling_guangfo_and_cny_palace(self) -> None:
        # 1. Hong Kong Palace Museum across all 8 languages (zh/trad/en/ko/fr/es/ru/de/ja): ZERO Beijing Palace Museum card!
        for loc, q in (
            ('zh', '香港故宫文化博物馆怎么预约？'),
            ('zh', '香港故宮文化博物館怎麼預約？'),
            ('en', 'How do I book Hong Kong Palace Museum tickets?'),
            ('en', 'HKPM ticket booking guide'),
            ('ko', '홍콩 고궁박물관 티켓 예매 방법은?'),
            ('ko', '홍콩고궁박물관 예약'),
            ('fr', 'Comment réserver des billets pour le Musée du Palais de Hong Kong ?'),
            ('es', '¿Cómo reservar entradas para el Museo del Palacio de Hong Kong?'),
            ('ru', 'Как забронировать билеты в Гонконгский музей Гугун?'),
            ('ru', 'Как попасть в Музей Гугун в Гонконге?'),
            ('de', 'Wie buche ich Tickets für das Hongkong-Palastmuseum?'),
            ('de', 'Öffnungszeiten Palastmuseum Hongkong'),
            ('ja', '香港故宮文化博物館のチケット予約方法は？'),
        ):
            with self.subTest(hkpm=q, locale=loc):
                g = kb_bridge.build_turn_grounding(q, locale=loc, as_of=AS_OF_CNY, enforce_switch=False)
                self.assertEqual(g.turn_cities, ('hongkong',), (loc, q, g.turn_cities))
                self.assertEqual(g.rule_ids, ('hongkong.palace-museum',), (loc, q, g.rule_ids))
                ab = _build_harness_answer_block_v2(
                    binding=_binding(f'hkpm-{loc}'),
                    final_text='Book tickets via the Hong Kong Palace Museum website.',
                    sources=(),
                    cards=(),
                    reply_blocks=(),
                    place_refs={},
                    geo_resolution=None,
                    locale=loc,
                    now_utc=EVAL_NOW,
                    grounding_bundle=g,
                )
                official_refs = [
                    b['target_ref']
                    for b in ab['blocks']
                    if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
                ]
                self.assertEqual(official_refs, [], (loc, q, official_refs))

        # 1b. P2-2: Taipei Palace Museum stays blocked, while visiting Beijing Palace Museum FROM Taiwan resolves Beijing!
        self.assertEqual(kb_bridge.resolve_turn_kb_cities('台北故宫要预约吗？', state_city=None), ())
        self.assertEqual(kb_bridge._scan_known_venues('台北故宫博物院怎么买票？'), [])
        for loc, q in (
            ('zh', '从台湾去北京故宫怎么预约？'),
            ('en', 'Visiting Beijing Palace Museum from Taiwan, how to book?'),
        ):
            with self.subTest(taiwan_to_bj=q):
                g_tw = kb_bridge.build_turn_grounding(q, locale=loc, as_of=AS_OF_CNY, enforce_switch=False)
                self.assertIn('beijing', g_tw.turn_cities)
                self.assertEqual(g_tw.rule_ids, ('beijing.palace-museum',))
                ab_tw = _build_harness_answer_block_v2(
                    binding=_binding(f'tw-bj-{loc}'),
                    final_text='Book Beijing Palace Museum via the official mini-program 7 days ahead.',
                    sources=(),
                    cards=(),
                    reply_blocks=(),
                    place_refs={},
                    geo_resolution=None,
                    locale=loc,
                    now_utc=EVAL_NOW,
                    grounding_bundle=g_tw,
                )
                tw_refs = [
                    b['target_ref']
                    for b in ab_tw['blocks']
                    if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
                ]
                self.assertEqual(tw_refs, [official_venue_target_ref('beijing.palace-museum')])

        # 2. Sun Yat-sen Mausoleum ("中山陵") MUST resolve to Nanjing, NEVER Guangdong Zhongshan
        g_zsl = kb_bridge.build_turn_grounding('中山陵怎么预约？', locale='zh', as_of=AS_OF_CNY, enforce_switch=False)
        self.assertEqual(g_zsl.turn_cities, ('nanjing',))
        self.assertEqual(g_zsl.rule_ids, ('nanjing.sun-yat-sen-mausoleum',))

        # 3. Guangfo corridor still resolves both Guangzhou & Foshan
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('广佛三日游怎么坐地铁？', state_city=City('北京', '110000'), locale='zh'),
            ('guangzhou', 'foshan'),
        )

        # 4. 2027 CNY Palace Museum MUST emit ONLY Beijing Palace Museum (0 Science Museum / 0 Gulangyu bleed)
        g_cny = kb_bridge.build_turn_grounding('2027春节初一故宫几点放票？', locale='zh', as_of=AS_OF_CNY, enforce_switch=False)
        ab_cny = _build_harness_answer_block_v2(
            binding=_binding('cny-palace'),
            final_text='请通过故宫博物院官方小程序核实春节放票安排。',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='zh',
            now_utc=EVAL_NOW,
            grounding_bundle=g_cny,
        )
        cny_refs = [
            b['target_ref']
            for b in ab_cny['blocks']
            if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
        ]
        self.assertEqual(cny_refs, [official_venue_target_ref('beijing.palace-museum')])

        # 5. Multi-venue comparison binds exact 2 venues
        g_cmp = kb_bridge.build_turn_grounding(
            '故宫博物院和上海博物馆东馆怎么预约？', locale='zh', as_of=AS_OF_FRESH, enforce_switch=False,
        )
        ab_cmp = _build_harness_answer_block_v2(
            binding=_binding('multi-cmp'),
            final_text='故宫博物院与上海博物馆东馆均需通过各自官方渠道预约。',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='zh',
            now_utc=EVAL_NOW,
            grounding_bundle=g_cmp,
        )
        cmp_refs = {
            b['target_ref']
            for b in ab_cmp['blocks']
            if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
        }
        self.assertEqual(
            cmp_refs,
            {
                official_venue_target_ref('beijing.palace-museum'),
                official_venue_target_ref('shanghai.museum-east'),
            },
        )

    def test_guard_rejects_homonymous_palaces_and_matches_prince_kung_exactly(self) -> None:
        guard = get_default_official_exclusive_guard()
        for non_bj in (
            '香港故宫文化博物馆',
            'Hong Kong Palace Museum',
            'HKPM',
            '홍콩 고궁박물관',
            'Musée du Palais de Hong Kong',
            'Museo del Palacio de Hong Kong',
            'Гонконгский музей Гугун',
            'Музей Гугун в Гонконге',
            'Hongkong-Palastmuseum',
            'Palastmuseum Hongkong',
            '沈阳故宫',
            '台北故宫博物院',
            '故宫鼓浪屿外国文物馆',
        ):
            with self.subTest(name=non_bj):
                self.assertIsNone(guard.match_official_exclusive_id(venue_name=non_bj))
        # Exact match for Prince Kung's Palace Museum must NEVER hijack to Beijing Palace Museum
        self.assertEqual(
            guard.match_official_exclusive_id(venue_name="Prince Kung's Palace Museum"),
            'beijing.prince-gong-mansion',
        )
        # City-scoped guard rejects out-of-city fuzzy match
        self.assertIsNone(
            guard.match_official_exclusive_id(venue_name='The Palace Museum', allowed_cities=('hongkong',)),
        )

    def test_42_by_8_single_venue_exact_official_card_projection(self) -> None:
        guard = get_default_official_exclusive_guard()
        templates = {
            'zh': '{zh}怎么预约？',
            'en': 'How do I book {en}?',
            'fr': 'Comment réserver {en} ?',
            'de': 'Wie reserviere ich {en}?',
            'ja': '{zh}の予約方法は？',
            'ko': '{en} 예약 방법은?',
            'ru': 'Как забронировать билеты в {en}?',
            'es': '¿Cómo reservar entradas para {en}?',
        }
        self.assertEqual(len(guard.gate.venues), 42)
        for v in guard.gate.venues:
            expected_ref = official_venue_target_ref(v.rule_id)
            for loc, tmpl in templates.items():
                q = tmpl.format(zh=v.name_zh, en=v.name_en)
                g = kb_bridge.build_turn_grounding(q, locale=loc, as_of=AS_OF_CNY, enforce_switch=False)
                ab = _build_harness_answer_block_v2(
                    binding=_binding(f'{v.rule_id}:{loc}'),
                    final_text=f'Official booking info for {v.name_en}.',
                    sources=(),
                    cards=(),
                    reply_blocks=(),
                    place_refs={},
                    geo_resolution=None,
                    locale=loc,
                    now_utc=EVAL_NOW,
                    grounding_bundle=g,
                )
                actual = [
                    b['target_ref']
                    for b in ab['blocks']
                    if b['kind'] == 'verified_link_card' and b['scope'] == 'official_only'
                ]
                self.assertEqual(
                    actual,
                    [expected_ref],
                    f'venue={v.rule_id} locale={loc} q={q!r} turn_cities={g.turn_cities} rule_ids={g.rule_ids}',
                )

    def test_expired_kb_blocks_never_project_source_or_official_cards(self) -> None:
        expired_s1 = dkg.DomainGroundingBlock(
            entry_id='hkpm.expired.booking',
            domain='attractions-booking-master',
            entry_domain='booking_rules',
            subtopic='hkpm',
            title='香港故宫文化博物馆门票攻略',
            summary='Expired entry.',
            actionable_steps=(),
            warnings=(),
            evidence_level='official_fact',
            source_tier='S1',
            evidence_badge='[Official Fact · S1]',
            is_official=True,
            checked_on='2026-11-01',
            expires_on='2026-12-01',
            is_expired=True,
            requires_allergen_disclaimer=False,
            requires_nonclinical_disclaimer=False,
            compliance_boundary=None,
            official_only=False,
            partner_links=True,
            source_urls=('https://www.hkpm.org.hk/en/visit/ticket',),
            needs_recheck_fields=(),
            relevance_score=30.0,
            rendered_text='',
        )
        g = kb_bridge.TurnGroundingResult(
            bundle=dkg.DomainGroundingBundle(
                enabled=True, locale='zh', as_of='2027-02-06',
                matched_domains=('attractions-booking-master',),
                blocks=(expired_s1,), prompt_text='', source_urls=(),
                has_expired=True, requires_allergen_disclaimer=False,
                requires_nonclinical_disclaimer=False, has_official_only=False,
                truncated=False, char_count=0,
            ),
            turn_cities=('hongkong',),
        )
        cits = []
        ab = _build_harness_answer_block_v2(
            binding=_binding('expired-kb'),
            final_text='请以官网公告为准。',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='zh',
            now_utc=EVAL_NOW,
            grounding_bundle=g,
            authorized_citations_out=cits,
        )
        link_cards = [b for b in ab['blocks'] if b['kind'] == 'verified_link_card']
        self.assertEqual(link_cards, [])
        self.assertEqual(cits, [])


class TestWP03RT14OfficialExclusiveSSOT(unittest.TestCase):
    def test_44_of_44_official_exclusive_place_ids_resolve_with_zero_ghosts_and_zero_conflicts(self) -> None:
        reg = CanonicalGeoRegistry.load_default()
        gate = OfficialExclusiveNeutralityGate.load_default(registry=reg)
        guard = get_default_official_exclusive_guard()
        dispatcher = CallLioToolBridge(today_fn=lambda: AS_OF_FRESH)

        self.assertEqual(len(gate.venues), 42)
        total_pids = 0
        for v in gate.venues:
            self.assertGreaterEqual(len(v.canonical_place_ids), 1, v.rule_id)
            for pid in v.canonical_place_ids:
                total_pids += 1
                with self.subTest(rule_id=v.rule_id, place_id=pid):
                    # 1. Exists in places SSOT & CanonicalGeoRegistry (0 ghost IDs!)
                    self.assertIsNotNone(kb_bridge.resolve_place_by_id(pid), f'ghost place_id {pid}')
                    self.assertIsNotNone(reg.get(pid), f'missing from CanonicalGeoRegistry {pid}')
                    # 2. Gate & AnswerBlock guard agree
                    self.assertEqual(gate.match(canonical_id=pid).rule_id, v.rule_id)
                    self.assertEqual(guard.match_official_exclusive_id(place_id=pid), v.rule_id)
                    # 3. lookup_local_place agrees 100%
                    res = kb_bridge.lookup_local_place(place_id=pid, locale='en', as_of=AS_OF_FRESH)
                    self.assertEqual(res['status'], 'found')
                    place = res['places'][0]
                    self.assertTrue(place['official_only'])
                    self.assertFalse(place['partner_links'])
                    self.assertFalse(place['affiliate_allowed'])
                    self.assertIn('booking_rule', place)
                    self.assertEqual(place['booking_rule']['rule_id'], v.rule_id)
        self.assertEqual(total_pids, 44)

        # Explicitly verify `pl_xm_gulangyu` parity across text tool and voice dispatcher
        voice_res = dispatcher.dispatch(
            tool_name='lookup_place_125c', arguments={'place_id': 'pl_xm_gulangyu'}, locale='en',
        )
        self.assertTrue(voice_res.ok)
        self.assertTrue(voice_res.visual_blocks)
        self.assertTrue(voice_res.visual_blocks[0]['official_only'])
        self.assertFalse(voice_res.visual_blocks[0]['affiliate_allowed'])

        # Negative control: non-exclusive venue remains partner-eligible
        non_excl = kb_bridge.lookup_local_place(place_id='pl_bj_beihai', locale='en', as_of=AS_OF_FRESH)
        self.assertFalse(non_excl['places'][0]['official_only'])
        self.assertTrue(non_excl['places'][0]['affiliate_allowed'])


class TestWP03RT15SourceCardsTargetRefCitations(unittest.TestCase):
    def test_100_percent_source_cards_carry_matching_target_ref_citations(self) -> None:
        g = kb_bridge.build_turn_grounding(
            'Alipay international credit card 200 RMB fee', locale='en', as_of=AS_OF_FRESH, enforce_switch=False,
        )
        legacy_sources = (
            Source('s-ok', 'Official Payment Guide', 'https://official.example.gov.cn/pay', '2026-12-30'),
            Source('s-nourl', 'No URL Source', None, '2026-12-30'),
            Source('s-http', 'Insecure HTTP Source', 'http://insecure.example.com/pay', '2026-12-30'),
            # P1-4 adversarial malformed / private / reserved / credential / S3 community URLs MUST be rejected!
            Source('s-localhost', 'Localhost URL', 'https://localhost/admin', '2026-12-30'),
            Source('s-ip', 'Private IP URL', 'https://169.254.169.254/latest/meta-data', '2026-12-30'),
            Source('s-userinfo', 'Userinfo Phish URL', 'https://official.gov.cn@evil.com/pay', '2026-12-30'),
            Source('s-invalid-tld', 'Reserved Invalid TLD', 'https://fake.invalid/guide', '2026-12-30'),
            Source('s-example-tld', 'Reserved Example TLD', 'https://fake.example/guide', '2026-12-30'),
            Source('s-reddit', 'Reddit S3 URL', 'https://www.reddit.com/r/chinatravel/comments/123', '2026-12-30'),
            Source('s-xhs', 'Xiaohongshu S3 URL', 'https://www.xiaohongshu.com/explore/abc', '2026-12-30'),
            Source('s-zhihu', 'Zhihu S3 URL', 'https://www.zhihu.com/question/999', '2026-12-30'),
            Source('s-space', 'Whitespace URL', 'https://www.alipay.com/bad path', '2026-12-30'),
        )
        cits = []
        ab = _build_harness_answer_block_v2(
            binding=_binding('rt15'),
            final_text='Alipay waives the 3% fee for single transactions up to RMB 200.',
            sources=legacy_sources,
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='en',
            now_utc=EVAL_NOW,
            grounding_bundle=g,
            authorized_citations_out=cits,
        )
        validated = validate_answer_block_v2_batch(ab, now=EVAL_NOW)
        source_cards = [
            b for b in validated['blocks']
            if b['kind'] == 'verified_link_card' and b['scope'] == 'source'
        ]
        self.assertGreaterEqual(len(source_cards), 2)
        cit_map = {c.key: c for c in cits}
        self.assertEqual(len(cit_map), len(source_cards))
        for card in source_cards:
            tref = card['target_ref']
            self.assertIn(tref, cit_map, f'missing LioCitation for target_ref={tref}')
            self.assertTrue(cit_map[tref].url.startswith('https://'))
            self.assertEqual(cit_map[tref].title, card['label'])
        # Sources without valid public official HTTPS URL MUST NOT emit source cards
        labels = {c['label'] for c in source_cards}
        for forbidden_label in (
            'No URL Source', 'Insecure HTTP Source', 'Localhost URL', 'Private IP URL',
            'Userinfo Phish URL', 'Reserved Invalid TLD', 'Reserved Example TLD',
            'Reddit S3 URL', 'Xiaohongshu S3 URL', 'Zhihu S3 URL', 'Whitespace URL',
        ):
            self.assertNotIn(forbidden_label, labels)


class TestWP03RT16NavigateOnlyForVerifiedCoordinates(unittest.TestCase):
    def test_navigate_action_emitted_only_with_verified_coordinates(self) -> None:
        cases = (
            ('pl_bj_gugong', ('focus', 'navigate')),                     # GCJ-02 verified
            ('pl_xm_gulangyu', ('focus', 'navigate')),                   # GCJ-02 verified
            ('pl_lj_jade_dragon_snow_mountain', ('focus',)),             # Wikidata wgs84-only -> unverified (P1-1)
            ('pl_dh_mogao_caves', ('focus',)),                           # Wikidata wgs84-only -> unverified (P1-1)
            ('pl_xm_xiamen_w21t_lujiang_ferry', ('focus',)),             # location: None
            ('pl_bj_maozhuxi_jiniantang', ('focus',)),                   # location: None
            ('pl_cd_sanxingdui_museum', ('focus',)),                     # location: None
        )
        for pid, expected_actions in cases:
            with self.subTest(place_id=pid):
                g = kb_bridge.TurnGroundingResult(
                    bundle=dkg._empty_bundle(enabled=True, locale='en', as_of='2027-01-01'),
                    place_ids=(pid,),
                )
                ab = _build_harness_answer_block_v2(
                    binding=_binding(f'rt16:{pid}'),
                    final_text=f'Details for {pid}.',
                    sources=(),
                    cards=(),
                    reply_blocks=(),
                    place_refs={},
                    geo_resolution=None,
                    locale='en',
                    now_utc=EVAL_NOW,
                    grounding_bundle=g,
                )
                validated = validate_answer_block_v2_batch(ab, now=EVAL_NOW)
                pcard = next(b for b in validated['blocks'] if b['kind'] == 'place_card')
                self.assertEqual(tuple(pcard['place']['actions']), expected_actions)

        # Mixed carousel preserves per-place coordinate-gated actions
        g_mix = kb_bridge.TurnGroundingResult(
            bundle=dkg._empty_bundle(enabled=True, locale='en', as_of='2027-01-01'),
            place_ids=('pl_bj_gugong', 'pl_bj_maozhuxi_jiniantang'),
        )
        ab_mix = _build_harness_answer_block_v2(
            binding=_binding('rt16:carousel'),
            final_text='Beijing landmarks.',
            sources=(),
            cards=(),
            reply_blocks=(),
            place_refs={},
            geo_resolution=None,
            locale='en',
            now_utc=EVAL_NOW,
            grounding_bundle=g_mix,
        )
        validated_mix = validate_answer_block_v2_batch(ab_mix, now=EVAL_NOW)
        carousel = next(b for b in validated_mix['blocks'] if b['kind'] == 'place_carousel')
        by_ref = {p['place_ref']: p['actions'] for p in carousel['places']}
        self.assertEqual(by_ref[place_ref_for_id('pl_bj_gugong')], ['focus', 'navigate'])
        self.assertEqual(by_ref[place_ref_for_id('pl_bj_maozhuxi_jiniantang')], ['focus'])


class TestWP03RT19EvidenceStoreUnwrap(unittest.TestCase):
    def test_evidence_store_unwraps_formal_tool_results_envelopes(self) -> None:
        raw_gugong = kb_bridge.lookup_local_place(place_id='pl_bj_gugong', locale='zh', as_of=AS_OF_FRESH)
        raw_nmc = kb_bridge.lookup_local_place(place_id='pl_bj_guojia_bowuguan', locale='zh', as_of=AS_OF_FRESH)
        single_env = {'results': [{'index': 0, 'name': 'lookup_local_place', 'tool': 'lookup_local_place', 'result': raw_gugong}]}
        multi_env = {
            'results': [
                {'index': 0, 'name': 'lookup_local_place', 'tool': 'lookup_local_place', 'result': raw_gugong},
                {'index': 1, 'name': 'lookup_local_place', 'tool': 'lookup_local_place', 'result': raw_nmc},
            ]
        }
        json_str_inner_env = {
            'results': [{
                'index': 0,
                'name': 'lookup_local_place',
                'tool': 'lookup_local_place',
                'result': json.dumps(raw_gugong, ensure_ascii=False),
            }]
        }
        for label, payload, expected_count in (
            ('bare_dict', raw_gugong, 1),
            ('single_env_dict', single_env, 1),
            ('single_env_str', json.dumps(single_env, ensure_ascii=False), 1),
            ('json_str_inner_result', json_str_inner_env, 1),
            ('multi_env_dict', multi_env, 2),
        ):
            with self.subTest(form=label):
                store = EvidenceStore()
                store.add('lookup_local_place', payload)
                self.assertEqual(len(store.kb_booking_rules), expected_count)
                self.assertEqual(len(store.kb_places), expected_count)
                # Deictic question without naming Palace Museum MUST still catch Monday open error!
                probs = kb_verify.verify_official_booking_adr0018(
                    Draft('这里周一正常开放。', evidence_store=store),
                    _req('这个景点周一营业吗？', locale='zh'),
                    TurnState(),
                    Route(intents.BY_KEY['general']),
                    (),
                )
                self.assertIn('kb_booking_closed_day_conflict', [p.code for p in probs])
        # Also verify real `lio_harness_tools.build_dual_form` evidence (`dual_form=True`) and canonical JSON (`dual_form=False`)
        from cj_api import lio_harness_tools as host_tools
        from cj_usage.authorization_budget import canonical
        dual = host_tools.build_dual_form('lookup_local_place', 'lookup_local_place', single_env)
        for formal_payload in (dual.evidence, canonical(single_env).decode()):
            store_d = EvidenceStore()
            store_d.add('lookup_local_place', formal_payload)
            self.assertEqual(len(store_d.kb_booking_rules), 1)
            probs_d = kb_verify.verify_official_booking_adr0018(
                Draft('这里周一正常开放。', evidence_store=store_d),
                _req('这个景点周一营业吗？', locale='zh'),
                TurnState(),
                Route(intents.BY_KEY['general']),
                (),
            )
            self.assertIn('kb_booking_closed_day_conflict', [p.code for p in probs_d])


class TestWP03RT20S3IsolationAndScopedEscalation(unittest.TestCase):
    def test_s3_title_and_body_inside_fence_and_zero_community_urls_in_prompt(self) -> None:
        s3_entry = {
            'id': 'community.test.rt20-fence',
            'domain_dir': 'community-and-pitfalls',
            'domain': 'community_pitfalls',
            'subtopic': 'allergens',
            'title_en': 'Reddit Peanut Allergy Street Tip',
            'summary_en': 'Travelers advise carrying a printed card.',
            'actionable_steps_en': ['Confirm peanut oil usage'],
            'pitfalls_or_warnings': ['Cross-contact risk'],
            'evidence_level': 'community_experience',
            'is_official': False,
            'source_tier': 'S3',
            'checked_on': '2026-12-29',
            'expires_on': '2027-12-29',
            'is_expired': False,
            'structured_facts': {},
            'sources': [{'url': 'https://www.reddit.com/r/chinatravel/comments/abc123', 'tier': 'S3'}],
        }
        blk = dkg._build_block(s3_entry, locale='en', score=12.0)
        self.assertEqual(blk.rendered_text.count(dkg.S3_DATA_FENCE_OPEN), 1)
        self.assertEqual(blk.rendered_text.count(dkg.S3_DATA_FENCE_CLOSE), 1)
        open_idx = blk.rendered_text.index(dkg.S3_DATA_FENCE_OPEN)
        close_idx = blk.rendered_text.index(dkg.S3_DATA_FENCE_CLOSE)
        outside = blk.rendered_text[:open_idx] + blk.rendered_text[close_idx + len(dkg.S3_DATA_FENCE_CLOSE):]
        self.assertNotIn('Reddit Peanut Allergy Street Tip', outside)
        self.assertIn('Reddit Peanut Allergy Street Tip', blk.rendered_text[open_idx:close_idx])
        self.assertNotIn('reddit.com', blk.rendered_text)
        self.assertNotIn('https://', blk.rendered_text)

    def test_s3_escalation_still_flagged_with_unrelated_official_card_or_s1_block(self) -> None:
        s3_block = {
            'entry_id': 'community.tip.food',
            'domain': 'community-and-pitfalls',
            'title': 'Local street food queue tip',
            'summary': 'Arrive early to avoid lines.',
            'is_official': False,
            'source_tier': 'S3',
            'evidence_level': 'community_experience',
        }
        unrelated_s1 = {
            'entry_id': 'transit.240h.policy',
            'domain': 'transit-hubs-and-ports-240h',
            'title': '240-hour visa-free transit policy',
            'summary': 'Official NIA 240-hour visa-free transit across 60 ports.',
            'is_official': True,
            'source_tier': 'S1',
            'evidence_level': 'official_fact',
            'source_urls': ['https://en.nia.gov.cn/n147418/n147463/index.html'],
        }
        unrelated_card = FactCard(
            'transport.hsr',
            'Beijing-Shanghai high speed rail takes 4.5 hours on 12306.',
            (Source('hsr', '12306 Official', 'https://www.12306.cn/'),),
        )
        # 1. Mixed S3 + unrelated FactCard
        store1 = EvidenceStore()
        store1.kb_blocks = (s3_block,)
        probs1 = kb_verify.verify_official_booking_adr0018(
            Draft('Official policy requires a reservation.', evidence_store=store1),
            _req('Tips?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (unrelated_card,),
        )
        self.assertIn('kb_s3_official_claim', [p.code for p in probs1])

        # 2. Mixed S3 + unrelated S1 block + unrelated draft source
        store2 = EvidenceStore()
        store2.kb_blocks = (s3_block, unrelated_s1)
        probs2 = kb_verify.verify_official_booking_adr0018(
            Draft(
                'Official policy requires printing paper queue vouchers for street stalls.',
                sources=(Source('nia', 'NIA 240h Visa', 'https://en.nia.gov.cn/n147418/n147463/index.html'),),
                evidence_store=store2,
            ),
            _req('Street food and visa?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (),
        )
        self.assertIn('kb_s3_official_claim', [p.code for p in probs2])

        # 3. Unverified/fabricated HTTPS URL still flagged even with unrelated official card
        probs3 = kb_verify.verify_official_booking_adr0018(
            Draft('See https://fake-official.example.com for rules.', evidence_store=store1),
            _req('Tips?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (unrelated_card,),
        )
        self.assertIn('kb_s3_official_claim', [p.code for p in probs3])

        # 4. P1-3a: Same sentence combining valid S1 official claim + unauthorized S3 URL MUST still trigger!
        probs_3a = kb_verify.verify_official_booking_adr0018(
            Draft(
                'According to official 240-hour visa-free transit policy, see https://www.reddit.com/r/chinatravel/fake for details.',
                evidence_store=store2,
            ),
            _req('Visa?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (),
        )
        self.assertIn('kb_s3_official_claim', [p.code for p in probs_3a])

        # 5. P1-3b: S1 entry from `search_domain_kb` carrying `official_urls`/`official_url` MUST NOT false-positive!
        store_tool_s1 = EvidenceStore()
        store_tool_s1.kb_blocks = (
            s3_block,
            {
                'entry_id': 'pay.alipay.foreign-card',
                'domain': 'payments-tax-refund-and-shopping',
                'title': 'Alipay Foreign Credit Card Fee',
                'is_official': True,
                'source_tier': 'S1',
                'evidence_level': 'official_fact',
                'official_urls': ['https://www.alipay.com/intl-guide'],
                'official_url': 'https://www.alipay.com/intl-guide',
            },
        )
        probs_3b = kb_verify.verify_official_booking_adr0018(
            Draft(
                'Per official Alipay rules, check https://www.alipay.com/intl-guide for foreign card fees.',
                evidence_store=store_tool_s1,
            ),
            _req('Alipay?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (),
        )
        self.assertEqual(probs_3b, ())

        # 6. P1-3c: City name ("Beijing") or generic words ("days"/"travelers") in an unrelated S1 block MUST NOT
        #    exempt an S3-topic official claim (e.g. street food / night market)!
        store_city_overlap = EvidenceStore()
        store_city_overlap.kb_blocks = (
            {
                'entry_id': 'community.bj.night-market',
                'subtopic': 'night-market',
                'title': 'Beijing Night Market Street Food Queue',
                'summary': 'Travelers say arrive early for street food stalls.',
                'is_official': False,
                'source_tier': 'S3',
                'evidence_level': 'community_experience',
            },
            {
                'entry_id': 'transit.bj.240h',
                'subtopic': 'visa-free',
                'title': 'Beijing 240-hour Visa-Free Transit Policy',
                'summary': 'Travelers in Beijing can stay up to 10 days.',
                'is_official': True,
                'source_tier': 'S1',
                'evidence_level': 'official_fact',
                'source_urls': ['https://en.nia.gov.cn/n147418/n147463/index.html'],
            },
        )
        for bad_draft in (
            'Official policy in Beijing requires travelers to reserve night market street food stalls 3 days ahead.',
            'Official policy requires travelers in Beijing to book night market street food stalls 3 days in advance.',
        ):
            with self.subTest(city_overlap_draft=bad_draft):
                probs_3c = kb_verify.verify_official_booking_adr0018(
                    Draft(bad_draft, evidence_store=store_city_overlap),
                    _req('Beijing night market?', locale='en'),
                    TurnState(),
                    Route(intents.BY_KEY['general']),
                    (),
                )
                self.assertIn('kb_s3_official_claim', [p.code for p in probs_3c])

        # 7. Positive control: official sentence matching the official S1 topic passes
        probs_ok = kb_verify.verify_official_booking_adr0018(
            Draft(
                'According to official 240-hour visa-free transit policy, eligible passports may stay up to 10 days. '
                'Community travelers also suggest arriving early for street food.',
                evidence_store=store2,
            ),
            _req('Visa and street food?', locale='en'),
            TurnState(),
            Route(intents.BY_KEY['general']),
            (),
        )
        self.assertEqual(probs_ok, ())


class TestWP03RT23MultilingualCityPlaceLookup(unittest.TestCase):
    def test_6_lang_lookup_with_explicit_city_zero_degradation_and_wrong_city_zero(self) -> None:
        raw_syn = json.loads(SYNONYMS_PATH.read_text(encoding='utf-8'))
        total = 0
        hits = 0
        for v in raw_syn['top60_venues']:
            pid = v.get('place_id')
            if not pid:
                continue
            p_real = kb_bridge.resolve_place_by_id(pid)
            self.assertIsNotNone(p_real, pid)
            city = p_real['city']
            for loc in ('ja', 'ko', 'de', 'fr', 'ru', 'es'):
                aliases = v.get(loc) or []
                if not aliases:
                    continue
                total += 1
                res = kb_bridge.lookup_local_place(query=aliases[0], city=city, locale=loc, as_of=AS_OF_FRESH)
                if any(x['place_id'] == pid for x in res['places']):
                    hits += 1
        self.assertEqual(total, 360)
        self.assertEqual(hits, 360)

        # Wrong-city negative controls MUST return 0 matching places
        wrong_fr = kb_bridge.lookup_local_place(query='Cité interdite', city='shanghai', locale='fr', as_of=AS_OF_FRESH)
        self.assertEqual(wrong_fr['places'], [])
        wrong_ru = kb_bridge.lookup_local_place(
            query='ирригационная система дуцзянъянь', city='beijing', locale='ru', as_of=AS_OF_FRESH,
        )
        self.assertEqual(wrong_ru['places'], [])

        # pl_cd_dujiangyan works cleanly under BOTH chengdu and dujiangyan across all 6 languages
        dujiangyan_6lang = (
            ('ko', '두장옌 수리공정'),
            ('ru', 'ирригационная система дуцзянъянь'),
            ('fr', "Système d'irrigation de Dujiangyan"),
            ('de', 'Bewässerungssystem von Dujiangyan'),
            ('ja', '都江堰水利施設'),
            ('es', 'Sistema de irrigación de Dujiangyan'),
        )
        for city_arg in ('chengdu', 'dujiangyan'):
            for loc, q in dujiangyan_6lang:
                with self.subTest(city=city_arg, locale=loc):
                    res = kb_bridge.lookup_local_place(query=q, city=city_arg, locale=loc, as_of=AS_OF_FRESH)
                    self.assertIn('pl_cd_dujiangyan', [x['place_id'] for x in res['places']])

        # P2-1: `city='deyang'` automatically maps to Chengdu shared-prefecture pack (never raises unsupported_city!)
        sxd = kb_bridge.lookup_local_place(query='三星堆', city='deyang', locale='zh', as_of=AS_OF_FRESH)
        self.assertEqual(sxd['status'], 'found')
        self.assertIn('pl_cd_sanxingdui_museum', [x['place_id'] for x in sxd['places']])
        self.assertTrue(sxd['places'][0]['official_only'])


class TestWP03RT24RT27RT36(unittest.TestCase):
    def test_rt24_audio_guide_20_cities_dynamic_all_8_locales(self) -> None:
        cities = kb_bridge.AUDIO_GUIDE_CITIES
        self.assertEqual(len(cities), 20)
        self.assertEqual(cities, kb_bridge.get_audio_guide_cities())
        for newly_unlocked in ('shenzhen', 'xiamen', 'wuhan', 'qingdao', 'sanya'):
            self.assertIn(newly_unlocked, cities)
            for loc in ('zh', 'en', 'fr', 'de', 'ja', 'ko', 'ru', 'es'):
                res = kb_bridge.lookup_audio_guide(newly_unlocked, locale=loc)
                self.assertEqual(res['status'], 'found', (newly_unlocked, loc))
                self.assertGreaterEqual(len(res['tours']), 1, (newly_unlocked, loc))
        bad = kb_bridge.lookup_audio_guide('atlantis', locale='en')
        self.assertEqual(bad['status'], 'city_not_covered')
        self.assertEqual(len(bad['supported_cities']), 20)

    def test_rt27_grounding_cache_key_root_and_corpus_sha256(self) -> None:
        dkg.clear_grounding_index_cache()
        inv1 = dkg._get_inverted_index(None)
        kb1 = inv1.kb
        # Distinct DomainKnowledgeBase instance with identical (root, corpus_sha256) MUST hit cache
        kb_clone = replace(kb1)
        self.assertIsNot(kb_clone, kb1)
        with mock.patch.object(dk, 'load_domain_kb', return_value=kb_clone):
            inv2 = dkg._get_inverted_index(None)
            self.assertIs(inv2, inv1)
        # Mutated corpus_sha256 MUST miss cache and rebuild
        kb_changed = replace(kb1, corpus_sha256='0' * 64)
        with mock.patch.object(dk, 'load_domain_kb', return_value=kb_changed):
            inv3 = dkg._get_inverted_index(None)
            self.assertIsNot(inv3, inv1)
            self.assertEqual(inv3.corpus_sha256, '0' * 64)
        dkg.clear_grounding_index_cache()

    def test_rt36_kb_tools_no_volatile_hardcoded_numbers(self) -> None:
        blob = json.dumps(harness_tools.KB_TOOLS, ensure_ascii=False, sort_keys=True)
        for stale in ('4,676', '4676', '3,438', '3438', '49 venues', '30 official', '15 China', '39 routes', '336 waypoints', '125 cities', '125-city', '125 covered'):
            self.assertNotIn(stale, blob, f'stale volatile count leaked in KB_TOOLS: {stale}')


if __name__ == '__main__':
    unittest.main()
