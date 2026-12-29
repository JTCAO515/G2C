"""Build 109 WS-2 — Full GB/T 2260 + 8-Language Geo Compiler & 58-Vector State Machine Tests.

Written as `unittest.TestCase` classes so BOTH `pytest` and CI's `python -m unittest discover`
in `scripts/test.py` run every single test and all 58 locked regression vectors (`G01–G58`).
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import unittest

from cj_api.lio_v4_geo import (
    CITY_META_BY_KEY,
    CITY_META_BY_SLUG,
    DISTRICT_ADCODES,
    GEO_CATALOG_PATH,
    RAW_CITY_CODE_RE,
    SUPPORTED_LOCALES,
    CanonicalGeoRegistry,
    Tier2AmapPoiInput,
    city_key_for_slug,
    derive_admin_parent_chain,
    find_raw_city_codes,
    get_geo_catalog,
    is_known_admin_adcode,
    localized_city_name,
    resolve_geo_intent,
)
from cj_api.lio_v4_geo_compiler import compile_geo_catalog, serialize_catalog
from cj_api.lio_v4_planner import (
    AmapPoiLookupBatch,
    AmapPoiRecord,
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanner,
    InMemoryMeteringBudgetGate,
    PaceProfile,
)

FIXTURE_58_PATH = Path(__file__).resolve().parent / 'fixtures' / 'geo_vectors_ws2_58.json'


class _StubAmapPort:
    def __init__(self, responses: dict[tuple[str, str], tuple[AmapPoiRecord, ...]]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, str, str | None]] = []

    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch:
        _ = page_size
        self.calls.append((city_key, query, region_adcode))
        return AmapPoiLookupBatch(
            city_key=city_key,
            query=query,
            pois=self._responses.get((city_key, query), ()),
            stream_complete=True,
        )


class Gbt2260CatalogCompilerTests(unittest.TestCase):
    def test_committed_catalog_matches_compiler_byte_for_byte_and_covers_nationwide_gbt2260(self) -> None:
        self.assertTrue(GEO_CATALOG_PATH.is_file(), f'Missing compiled artifact: {GEO_CATALOG_PATH}')
        compiled = compile_geo_catalog()
        expected_text = serialize_catalog(compiled)
        committed_text = GEO_CATALOG_PATH.read_text(encoding='utf-8')
        self.assertEqual(
            committed_text,
            expected_text,
            'Committed gbt2260_catalog.v1.json drifted from lio_v4_geo_compiler.py output',
        )

        cat = get_geo_catalog()
        # Full nationwide GB/T 2260 coverage: 34 provincial units, >=333 prefectures + municipalities + HK/MO/TW
        self.assertEqual(cat['stats']['province_count'], 34)
        self.assertGreaterEqual(cat['stats']['city_count'], 360)
        self.assertEqual(tuple(cat['supported_locales']), ('zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de'))

        # Public lio_v4_geo symbols remain backward-compatible and cover all nationwide cities
        self.assertGreaterEqual(len(CITY_META_BY_KEY), 360)
        self.assertGreaterEqual(len(CITY_META_BY_SLUG), 360)
        self.assertEqual(city_key_for_slug('foshan'), 'CN_440600')
        self.assertEqual(city_key_for_slug('urumqi'), 'CN_650100')
        self.assertEqual(city_key_for_slug('hongkong'), 'CN_810000')
        self.assertEqual(city_key_for_slug('macau'), 'CN_820000')
        self.assertEqual(DISTRICT_ADCODES['foshan']['顺德区'], '440606')
        self.assertEqual(DISTRICT_ADCODES['guangzhou']['越秀区'], '440104')

        # Every city in GB/T 2260 renders a non-empty localized display name with ZERO bare CN_XXXXXX across all 8 locales
        for ck in cat['cities']:
            for loc in SUPPORTED_LOCALES:
                label = localized_city_name(ck, loc)
                self.assertTrue(label.strip(), msg=f'empty label for {ck} in {loc}')
                self.assertEqual(find_raw_city_codes(label), (), msg=f'bare code leaked for {ck}/{loc}: {label}')

        # Even unknown city keys NEVER leak raw CN_XXXXXX
        for loc in SUPPORTED_LOCALES:
            fallback = localized_city_name('CN_999999', loc)
            self.assertEqual(find_raw_city_codes(fallback), ())

    def test_admin_snapshot_rejects_bogus_adcodes_while_preserving_valid_chains(self) -> None:
        self.assertEqual(derive_admin_parent_chain('440606'), ('CN_440600', ('CN', 'CN_440000', 'CN_440600', 'CN_440606')))
        self.assertEqual(derive_admin_parent_chain('440605'), ('CN_440600', ('CN', 'CN_440000', 'CN_440600', 'CN_440605')))
        self.assertEqual(derive_admin_parent_chain('450321'), ('CN_450300', ('CN', 'CN_450000', 'CN_450300', 'CN_450321')))
        self.assertEqual(derive_admin_parent_chain('513225'), ('CN_513200', ('CN', 'CN_510000', 'CN_513200', 'CN_513225')))
        self.assertEqual(derive_admin_parent_chain('810000'), ('CN_810000', ('CN', 'CN_810000')))
        self.assertEqual(derive_admin_parent_chain('820000'), ('CN_820000', ('CN', 'CN_820000')))
        # P1-3: Taiwan province code 710000 aligns between is_known_admin_adcode and derive_admin_parent_chain
        self.assertTrue(is_known_admin_adcode('710000'))
        self.assertEqual(derive_admin_parent_chain('710000'), ('CN_710000', ('CN', 'CN_710000')))

        # G58-style non-existent prefecture code 449999 is strictly rejected by admin snapshot
        self.assertFalse(is_known_admin_adcode('449999'))
        with self.assertRaises(ValueError):
            derive_admin_parent_chain('449999')


class Ws2Geo58VectorsRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.vectors = json.loads(FIXTURE_58_PATH.read_text(encoding='utf-8'))

    def test_fixture_contains_all_58_locked_vectors_g01_to_g58(self) -> None:
        self.assertEqual(len(self.vectors), 58)
        ids = [v['id'] for v in self.vectors]
        self.assertEqual(ids, [f'G{i:02d}' for i in range(1, 59)])

    def test_all_58_locked_geo_vectors_pass_with_zero_bare_codes(self) -> None:
        for vec in self.vectors:
            vid = vec['id']
            exp = vec['expect']
            with self.subTest(vector=vid, locale=vec['locale'], text=vec['text']):
                res = resolve_geo_intent(
                    vec['text'],
                    locale=vec['locale'],
                    evidence_fixture=exp.get('fixture'),
                )
                self.assertEqual(res.state, exp['state'])
                self.assertEqual(list(res.ordered_parent_keys), exp['ordered_parent_keys'])
                self.assertEqual(res.duration_days, exp['duration_days'])
                self.assertEqual(list(res.choices), exp['choices'])
                self.assertEqual(res.formal_writes, exp['formal_writes'])

                # P2-2: Uniform anchor contract across ALL 58 vectors (no G48 special-case bypass!)
                self.assertEqual(list(res.anchors), exp['anchors'])
                if vid == 'G48':
                    self.assertEqual(len(res.anchor_records), 1)
                    self.assertEqual(res.anchor_records[0].kind, 'hotel_brand')
                    self.assertEqual(res.anchor_records[0].label, 'Shangri-La Hotel Guangzhou')
                    self.assertEqual(list(res.anchor_records[0].tokens), exp['anchors'])

                if 'order' in exp:
                    self.assertEqual(res.order, exp['order'])
                if 'forbid_city_keys' in exp:
                    for fk in exp['forbid_city_keys']:
                        self.assertNotIn(fk, res.ordered_parent_keys)
                        self.assertNotIn(fk, res.recognized)
                if 'required_adcodes' in exp:
                    for ad in exp['required_adcodes']:
                        self.assertIn(ad, res.required_adcodes)
                if 'separate_visits' in exp:
                    self.assertEqual(res.separate_visits, exp['separate_visits'])
                if 'cross_boundary_review' in exp:
                    self.assertEqual(res.cross_boundary_review, exp['cross_boundary_review'])
                if 'excluded' in exp:
                    self.assertEqual(list(res.excluded), exp['excluded'])
                if 'excluded_places' in exp:
                    self.assertEqual(list(res.excluded_places), exp['excluded_places'])
                if 'transfer_only' in exp:
                    self.assertEqual(list(res.transfer_only), exp['transfer_only'])
                if 'protected' in exp:
                    self.assertEqual(list(res.protected), exp['protected'])
                if 'recognized' in exp:
                    self.assertEqual(list(res.recognized), exp['recognized'])
                if 'missing' in exp:
                    self.assertEqual(list(res.missing), exp['missing'])

                # Zero bare CN_XXXXXX leak across ALL user-visible strings (clarification, summary, choices, anchors)
                for surface in res.user_visible_texts():
                    self.assertIsNone(
                        RAW_CITY_CODE_RE.search(surface),
                        msg=f'{vid} leaked bare internal code in {surface!r}',
                    )

    def test_online_reproduced_guangfo_failures_and_compound_route_generalizations(self) -> None:
        # Production failure #1: "规划广佛三日游" -> resolved_multi_leg [广州, 佛山], 3 days
        r1 = resolve_geo_intent('规划广佛三日游', locale='zh')
        self.assertEqual(r1.state, 'resolved_multi_leg')
        self.assertEqual(r1.ordered_parent_keys, ('CN_440100', 'CN_440600'))
        self.assertEqual(r1.duration_days, 3)
        self.assertEqual(r1.choices, ())
        self.assertEqual(r1.order, 'suggested')

        # Production failure #2: "规划广州和佛山的三日游" -> resolved_multi_leg [广州, 佛山], NEVER asks "哪个行政区"
        r2 = resolve_geo_intent('规划广州和佛山的三日游', locale='zh')
        self.assertEqual(r2.state, 'resolved_multi_leg')
        self.assertEqual(r2.ordered_parent_keys, ('CN_440100', 'CN_440600'))
        self.assertEqual(r2.duration_days, 3)
        self.assertEqual(r2.choices, ())
        self.assertIsNone(r2.clarification_prompt)

        # Additional compound abbreviations, sub-anchors, historical exonyms & fuzzy translation
        cases = [
            ('京津两日游', 'zh', 'resolved_multi_leg', ('CN_110000', 'CN_120000'), 2),
            ('厦泉三日游', 'zh', 'resolved_multi_leg', ('CN_350200', 'CN_350500'), 3),
            ('京津冀五日游', 'zh', 'resolved_multi_leg', ('CN_110000', 'CN_120000', 'CN_130100'), 5),
            ('沪杭三日游', 'zh', 'resolved_multi_leg', ('CN_310000', 'CN_330100'), 3),
            ('深港两日游', 'zh', 'resolved_multi_leg', ('CN_440300', 'CN_810000'), 2),
            ('慕田峪长城一日游', 'zh', 'resolved_single', ('CN_110000',), 1),
            ('九寨沟三天', 'zh', 'resolved_single', ('CN_513200',), 3),
            ('杭州西湖两天', 'zh', 'resolved_single', ('CN_330100',), 2),
            ('Nanking and Chunking 6 days', 'en', 'resolved_multi_leg', ('CN_320100', 'CN_500000'), 6),
        ]
        for text, loc, exp_state, exp_keys, exp_days in cases:
            with self.subTest(text=text):
                res = resolve_geo_intent(text, locale=loc)
                self.assertEqual(res.state, exp_state)
                self.assertEqual(res.ordered_parent_keys, exp_keys)
                self.assertEqual(res.duration_days, exp_days)
                for surface in res.user_visible_texts():
                    self.assertIsNone(re.search(r'CN_\d{6}', surface))

        # Fuzzy translation without explicit fixture also confirms rather than silently committing
        r_fuzzy = resolve_geo_intent('Gwangjou', locale='en')
        self.assertEqual(r_fuzzy.state, 'confirm_single_translation')
        self.assertEqual(r_fuzzy.choices, ('Guangzhou',))

    def test_r1_natural_language_8_locale_queries_and_p0_1_p1_2_p2_regressions(self) -> None:
        # P0-1: Real 8-locale natural-language planning queries MUST resolve cleanly (never falsely `partial`!)
        nl_cases: list[tuple[str, str, str, tuple[str, ...], int | None]] = [
            ('Plan a 3-day trip to Canton and Shunde', 'en', 'resolved_multi_leg', ('CN_440100', 'CN_440600'), 3),
            ('I want to visit Beijing and Shanghai for 5 days', 'en', 'resolved_multi_leg', ('CN_110000', 'CN_310000'), 5),
            ("Let's go to Hangzhou and Suzhou", 'en', 'resolved_multi_leg', ('CN_330100', 'CN_320500'), None),
            ('Beijing to Guangzhou and back to Beijing, 5 days', 'en', 'resolved_multi_leg', ('CN_110000', 'CN_440100', 'CN_110000'), 5),
            ('3-day family vacation to Guangzhou and Foshan', 'en', 'resolved_multi_leg', ('CN_440100', 'CN_440600'), 3),
            ('Shangri-La Hotel, Beijing', 'en', 'resolved_single', ('CN_110000',), None),
            ('Bonjour, je veux aller à Pékin et Canton', 'fr', 'resolved_multi_leg', ('CN_110000', 'CN_440100'), None),
            ('Hola, quiero viajar a Pekín y Cantón', 'es', 'resolved_multi_leg', ('CN_110000', 'CN_440100'), None),
            ('Hallo, ich möchte nach Peking und Guangzhou reisen', 'de', 'resolved_multi_leg', ('CN_110000', 'CN_440100'), None),
            ('北京和西安，想去爬山', 'zh', 'resolved_multi_leg', ('CN_110000', 'CN_610100'), None),
            ('广州和佛山，顺便去老城', 'zh', 'resolved_multi_leg', ('CN_440100', 'CN_440600'), None),
            # Stage 12 `has_hit` coverage for protected transit routes & hotel brands
            ('去广州和广佛线', 'zh', 'resolved_single', ('CN_440100',), None),
            ('Shangri-La Hotel and Guangzhou', 'en', 'resolved_single', ('CN_440100',), None),
        ]
        for text, loc, exp_state, exp_keys, exp_days in nl_cases:
            with self.subTest(nl_text=text, locale=loc):
                res = resolve_geo_intent(text, locale=loc)
                self.assertEqual(res.state, exp_state, msg=res)
                self.assertEqual(res.ordered_parent_keys, exp_keys, msg=res)
                self.assertEqual(res.duration_days, exp_days, msg=res)
                self.assertEqual(res.missing, (), msg=res)
                for surface in res.user_visible_texts():
                    self.assertEqual(find_raw_city_codes(surface), (), msg=surface)

        # Verify Shangri-La Hotel, Beijing forbids Yunnan Diqing (CN_533400) and captures hotel_brand anchor
        r_hotel = resolve_geo_intent('Shangri-La Hotel, Beijing', locale='en')
        self.assertNotIn('CN_533400', r_hotel.ordered_parent_keys)
        self.assertEqual(r_hotel.anchors, ('Shangri-La', 'Hotel', 'Beijing'))
        self.assertEqual(r_hotel.anchor_records[0].kind, 'hotel_brand')
        self.assertEqual(r_hotel.anchor_records[0].city_key, 'CN_110000')

        # True peer-coordinated missing destination still triggers `partial` cleanly
        r_partial_zh = resolve_geo_intent('广州、佛山和火星市', locale='zh')
        self.assertEqual(r_partial_zh.state, 'partial')
        self.assertEqual(r_partial_zh.recognized, ('CN_440100', 'CN_440600'))
        self.assertEqual(r_partial_zh.missing, ('火星市',))
        r_partial_en = resolve_geo_intent('Beijing, Guangzhou, and ZZZville', locale='en')
        self.assertEqual(r_partial_en.state, 'partial')
        self.assertEqual(r_partial_en.recognized, ('CN_110000', 'CN_440100'))
        self.assertEqual(r_partial_en.missing, ('ZZZville',))

        # P1-2: Mixed recognized city + unresolved homonym MUST trigger `disambiguate_homonym` (never swallow/partial!)
        for text, exp_rec in (('去北京顺便去西湖区', ('CN_110000',)), ('广州和西湖区', ('CN_440100',))):
            with self.subTest(mixed_homonym=text):
                r_hom = resolve_geo_intent(text, locale='zh')
                self.assertEqual(r_hom.state, 'disambiguate_homonym', msg=r_hom)
                self.assertEqual(r_hom.ordered_parent_keys, ())
                self.assertEqual(r_hom.recognized, exp_rec)
                self.assertEqual(r_hom.choices, ('杭州·西湖区', '南昌·西湖区'))
                for surface in r_hom.user_visible_texts():
                    self.assertEqual(find_raw_city_codes(surface), (), msg=surface)

        # P2-1: Reversed multi-city order attaches protected street via likely_city_keys intersection (CN_440100!)
        r_rev_street = resolve_geo_intent('佛山和广州三日游，顺便去北京路步行街', locale='zh')
        self.assertEqual(r_rev_street.state, 'resolved_multi_leg')
        self.assertEqual(r_rev_street.ordered_parent_keys, ('CN_440600', 'CN_440100'))
        self.assertEqual(r_rev_street.anchors, ('北京路步行街',))
        self.assertNotIn('CN_110000', r_rev_street.ordered_parent_keys)
        street_recs = [rec for rec in r_rev_street.anchor_records if rec.label == '北京路步行街']
        self.assertEqual(len(street_recs), 1)
        self.assertEqual(street_recs[0].city_key, 'CN_440100')

        # P2-4: English G47 duration contradiction with preposition gap ("for 2 days") triggers `clarify_duration`
        r_g47_en = resolve_geo_intent(
            'Guangzhou for 2 days, Foshan for 2 days, total 3 days, no same-day switch',
            locale='en',
        )
        self.assertEqual(r_g47_en.state, 'clarify_duration', msg=r_g47_en)
        self.assertEqual(r_g47_en.ordered_parent_keys, ())
        self.assertEqual(r_g47_en.recognized, ('CN_440100', 'CN_440600'))
        self.assertIsNone(r_g47_en.duration_days)
        for surface in r_g47_en.user_visible_texts():
            self.assertEqual(find_raw_city_codes(surface), (), msg=surface)

    def test_guangfo_resolution_end_to_end_compatible_with_tier2_amap_bbox_and_budget_gate(self) -> None:
        # 1. Resolve "规划广佛三日游" -> [CN_440100, CN_440600]
        geo = resolve_geo_intent('规划广佛三日游', locale='zh')
        self.assertEqual(geo.state, 'resolved_multi_leg')
        self.assertEqual(geo.ordered_parent_keys, ('CN_440100', 'CN_440600'))

        # 2. Plan Guangzhou (Days 1-2, Tier 1) -> Foshan (Day 3, Tier 2 metered Amap POI)
        # 2a. Guangfo (广州 + 佛山) now runs end-to-end on curated Tier 1 (both cities in 100-city catalog)
        planner_t1 = DualTrackPlanner()
        res_guangfo = planner_t1.plan(
            DualTrackPlanRequest(
                plan_id='ws2-guangfo-3d',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(1, geo.ordered_parent_keys[0], (1, 2)),
                    DualTrackLegRequest(2, geo.ordered_parent_keys[1], (3,)),
                ),
                start_date=date(2026, 12, 29),
                pace=PaceProfile.for_level('relaxed'),
                locale='zh',
            )
        )
        self.assertTrue(res_guangfo.verified, msg=res_guangfo.violations)
        self.assertEqual(res_guangfo.track, 'tier1_curated')
        assert res_guangfo.rendered is not None
        self.assertIn('广州 → 佛山 3日行程', res_guangfo.rendered.title)
        for surface in res_guangfo.rendered.user_visible_text_surfaces():
            self.assertIsNone(re.search(r'CN_\d{6}', surface), msg=f'Leaked code in {surface!r}')

        # 2b. Tier 2 AMap + budget-gate multi-leg flow using genuine non-100-city Tier 2 city Huizhou (CN_441300)
        amap_stub = _StubAmapPort({
            ('CN_441300', '景点'): (
                AmapPoiRecord('B0HZLAKE01', '惠州西湖', '441302', 23.0938, 114.3982, 'attraction', district_zh='惠城区'),
                AmapPoiRecord('B0HZMUSEUM', '惠州博物馆', '441302', 23.1118, 114.4162, 'attraction', district_zh='惠城区'),
            ),
            ('CN_441300', '美食'): (
                AmapPoiRecord('B0HZHAKKA1', '东江酿豆腐菜馆', '441302', 23.1055, 114.4050, 'food', district_zh='惠城区'),
            ),
            ('CN_441300', '火车站'): (
                AmapPoiRecord('B0HZSTATION', '惠州站', '441302', 23.1535, 114.4152, 'hub', district_zh='惠城区', hub_type='rail'),
            ),
        })
        budget_gate = InMemoryMeteringBudgetGate(max_calls_per_run=10)
        planner = DualTrackPlanner(amap_port=amap_stub, budget_gate=budget_gate)
        res = planner.plan(
            DualTrackPlanRequest(
                plan_id='ws2-gz-hz-3d',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(1, 'CN_440100', (1, 2)),
                    DualTrackLegRequest(2, 'CN_441300', (3,)),
                ),
                start_date=date(2026, 12, 29),
                pace=PaceProfile.for_level('relaxed'),
                locale='zh',
            )
        )
        self.assertTrue(res.verified, msg=res.violations)
        self.assertEqual(res.track, 'tier2_amap')
        self.assertGreaterEqual(len(res.budget_receipts), 1)
        assert res.rendered is not None
        self.assertIn('广州 → 惠州 3日行程', res.rendered.title)
        self.assertIn('惠州西湖', res.rendered.body_markdown)
        self.assertIn('惠州站 (惠州)', res.rendered.body_markdown)
        # Zero bare CN_440100 / CN_441300 anywhere in user-visible output!
        for surface in res.rendered.user_visible_text_surfaces():
            self.assertIsNone(re.search(r'CN_\d{6}', surface), msg=f'Leaked code in {surface!r}')

        # 3. Budget gate exhaustion still fails closed cleanly (no bypass, no silent fallback)
        closed_gate = InMemoryMeteringBudgetGate(period_open=False)
        res_denied = DualTrackPlanner(amap_port=amap_stub, budget_gate=closed_gate).plan(
            DualTrackPlanRequest(
                plan_id='ws2-gz-hz-denied',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(1, 'CN_440100', (1, 2)),
                    DualTrackLegRequest(2, 'CN_441300', (3,)),
                ),
            )
        )
        self.assertFalse(res_denied.verified)
        self.assertEqual(res_denied.verified_block_count, 0)
        self.assertEqual(res_denied.violations[0].code, 'BUDGET_GATE_DENIED')

        # 4. Tier 2 bbox anti-collision guard remains active (Foshan POI spoofing Guangzhou Canton Tower coords blocked)
        reg = CanonicalGeoRegistry.load_default()
        with self.assertRaises(ValueError):
            reg.with_tier2_amap_pois([
                Tier2AmapPoiInput(
                    amap_id='B0FSSPOOF', name_zh='冒充佛山景点', adcode='440604',
                    lat=23.1065, lng=113.3245,
                )
            ])

    def test_p0_fix_4_28_xzhou_cities_subanchors_roads_hotels_dishes_and_zero_bare_code_leak(self) -> None:
        # 1. Zero false matches on multilingual function words previously hijacked by 28 truncated 2-char "X州" cities
        zero_false_match_cases = (
            ('Voyage de Pékin à Shanghai', 'fr', 'resolved_multi_leg', ('CN_110000', 'CN_310000')),
            ('Viaje de Pekín a Shanghái', 'es', 'resolved_multi_leg', ('CN_110000', 'CN_310000')),
            ('He wants to visit Beijing', 'en', 'resolved_single', ('CN_110000',)),
            ('E-ticket for Beijing', 'en', 'resolved_single', ('CN_110000',)),
            ('Ich bin in Peking', 'de', 'resolved_single', ('CN_110000',)),
            ('소주 한 잔 마시고 베이징 여행', 'ko', 'resolved_single', ('CN_110000',)),
            ('다리가 아파요 상하이 일정 추천', 'ko', 'resolved_single', ('CN_310000',)),
        )
        for text, loc, exp_state, exp_keys in zero_false_match_cases:
            with self.subTest(false_match_guard=text, locale=loc):
                res = resolve_geo_intent(text, locale=loc)
                self.assertEqual(res.state, exp_state, msg=res)
                self.assertEqual(res.ordered_parent_keys, exp_keys, msg=res)
                for hijacked in ('CN_371400', 'CN_451100', 'CN_371600', 'CN_420700'):
                    self.assertNotIn(hijacked, res.ordered_parent_keys, msg=res)
                for surface in res.user_visible_texts():
                    self.assertEqual(find_raw_city_codes(surface), (), msg=surface)

        # 2. ALL 2-char "X州" prefecture-level cities in GB/T 2260 catalog match 100% accurately by both Chinese & Pinyin!
        cat = get_geo_catalog()
        xzhou_cities = [
            (ck, meta) for ck, meta in sorted(cat['cities'].items())
            if isinstance(meta.get('short_zh'), str)
            and len(meta['short_zh']) == 2
            and meta['short_zh'].endswith('州')
        ]
        self.assertGreaterEqual(len(xzhou_cities), 28)
        # Verify explicit named list from P0-FIX-4 plus every catalog 2-char X-zhou city
        explicit_pinyin_checks = (
            ('Yangzhou', 'CN_321000'), ('Wenzhou', 'CN_330300'), ('Xuzhou', 'CN_320300'),
            ('Changzhou', 'CN_320400'), ('Quanzhou', 'CN_350500'), ('Hangzhou', 'CN_330100'),
            ('Guangzhou', 'CN_440100'), ('Zhengzhou', 'CN_410100'), ('Lanzhou', 'CN_620100'),
            ('Huizhou', 'CN_441300'), ('Dezhou', 'CN_371400'), ('Hezhou', 'CN_451100'),
            ('Binzhou', 'CN_371600'), ('Ezhou', 'CN_420700'),
        )
        for pinyin_name, exp_ck in explicit_pinyin_checks:
            with self.subTest(xzhou_pinyin=pinyin_name):
                res = resolve_geo_intent(f'Plan a 2-day trip to {pinyin_name}', locale='en')
                self.assertEqual(res.state, 'resolved_single', msg=res)
                self.assertEqual(res.ordered_parent_keys, (exp_ck,), msg=res)
        # Verify homophone pairs (Fuzhou/Suzhou/Taizhou) and every single X-zhou city in Chinese
        for ck, meta in xzhou_cities:
            short_zh = meta['short_zh']
            name_en = meta['names']['en']
            with self.subTest(xzhou_city=short_zh, city_key=ck):
                r_zh = resolve_geo_intent(f'去{short_zh}玩两天', locale='zh')
                self.assertEqual(r_zh.state, 'resolved_single', msg=r_zh)
                self.assertEqual(r_zh.ordered_parent_keys, (ck,), msg=r_zh)
                # Ensure no truncated 1-2 letter stub like "De"/"He"/"Bin"/"E" leaked into catalog aliases
                stripped_stub = name_en[:-4].casefold() if name_en.casefold().endswith('zhou') else ''
                if stripped_stub:
                    self.assertNotIn(stripped_stub, cat['alias_index'], msg=f'Truncated stub {stripped_stub!r} in alias_index!')

        # 3. Sub-anchor resolution: 峨眉山 -> 乐山 (CN_511100), 泰山南天门 -> 泰安 (CN_370900), Korean 봉황고성/장가계
        sub_anchor_cases = (
            ('去峨眉山玩两天', 'zh', 'resolved_single', ('CN_511100',)),
            ('去泰山南天门看日出', 'zh', 'resolved_single', ('CN_370900',)),
            ('想去乐山大佛和峨眉山', 'zh', 'resolved_single', ('CN_511100',)),
            ('봉황고성 여행 일정', 'ko', 'resolved_single', ('CN_433100',)),
            ('장가계 3일 여행', 'ko', 'resolved_single', ('CN_430800',)),
        )
        for text, loc, exp_state, exp_keys in sub_anchor_cases:
            with self.subTest(sub_anchor=text):
                res = resolve_geo_intent(text, locale=loc)
                self.assertEqual(res.state, exp_state, msg=res)
                self.assertEqual(res.ordered_parent_keys, exp_keys, msg=res)

        # 4. Road names, hotel names & dish names must NOT trigger false cross-city switches
        bleed_guard_cases = (
            ('在上海逛南京路', 'zh', ('CN_310000',)),
            ('Walk along Nanjing Road in Shanghai', 'en', ('CN_310000',)),
            ('Beijing Road Pedestrian Street in Guangzhou', 'en', ('CN_440100',)),
            ('去青岛香港中路散步', 'zh', ('CN_370200',)),
            ('广州香格里拉住两晚', 'zh', ('CN_440100',)),
            ('Stay at Shangri-La Hotel in Beijing for 3 days', 'en', ('CN_110000',)),
            ('シャングリラホテル上海に2泊します', 'ja', ('CN_310000',)),
            ('샹그릴라 호텔 상하이 2박 일정', 'ko', ('CN_310000',)),
            ('在上海住北京饭店', 'zh', ('CN_310000',)),
            ('在上海吃北京烤鸭', 'zh', ('CN_310000',)),
            ('Where to eat Peking duck in Shanghai?', 'en', ('CN_310000',)),
            ('在广州吃桂林米粉和兰州拉面', 'zh', ('CN_440100',)),
            ('在成都吃重庆火锅', 'zh', ('CN_510100',)),
        )
        for text, loc, exp_keys in bleed_guard_cases:
            with self.subTest(bleed_guard=text, locale=loc):
                res = resolve_geo_intent(text, locale=loc)
                self.assertEqual(res.state, 'resolved_single', msg=res)
                self.assertEqual(res.ordered_parent_keys, exp_keys, msg=res)

        # 5. Raw CN_XXXXXX code leakage plugged across ALL user-visible outputs (including partial/missing/clarify)
        for raw_code_input in ('北京和CN_440100', 'CN_110000和CN_310000', '去CN_999999玩', '北京、CN_440100和火星市'):
            with self.subTest(raw_code=raw_code_input):
                res = resolve_geo_intent(raw_code_input, locale='zh')
                for surface in (*res.user_visible_texts(), *res.missing, *res.anchors, *res.protected, *res.excluded_places):
                    self.assertEqual(find_raw_city_codes(surface), (), msg=f'Raw code leaked in {surface!r} ({res})')

        # 6. R1 P0/P1/P2 adversarial regressions:
        #    - Korean Hangul NFKD non-decomposition & strict left/right Hangul boundary checks
        #    - Japanese Kana dakuten/handakuten preservation (`ペキン`, `ハルビン`)
        #    - High-frequency Korean '지난' (Jinan) & Russian 'дали' (Dali) zero false hijack
        #    - English non-tier-1 roads (`Yangzhou Road`), `Beijing Shangri-La` / `Shangri-La Beijing`,
        #      `Shanghai Beijing Hotel`, `北海公园`, `普洱茶`, `苏州河`
        from cj_api.lio_v4_geo_compiler import _strip_diacritics as compiler_strip
        from cj_api.lio_v4_geo_resolver import _strip_diacritics as resolver_strip
        self.assertEqual(compiler_strip('청동기 상행선 성동구 우식당'), '청동기 상행선 성동구 우식당')
        self.assertEqual(resolver_strip('ペキン ハルビン'), 'ペキン ハルビン')

        r1_adversarial_cases = (
            # P0 Korean syllable-internal prefix hijack guards
            ('상하이 박물관 청동기 전시 보고 싶어요', 'ko', 'resolved_single', ('CN_310000',)),
            ('지하철 상행선 베이징', 'ko', 'resolved_single', ('CN_110000',)),
            ('서울 성동구에서 베이징으로 출발', 'ko', 'resolved_single', ('CN_110000',)),
            ('우식당에서 베이징덕 먹고 싶어요', 'ko', 'unresolved', ()),
            # P0 Japanese dakuten/handakuten preservation
            ('ペキンとハルビン旅行', 'ja', 'resolved_multi_leg', ('CN_110000', 'CN_230100')),
            # P1-1 Korean '지난' (last/past) & Russian 'дали' (gave) zero hijack + qualified hits
            ('지난 주 베이징 여행 갔어요', 'ko', 'resolved_single', ('CN_110000',)),
            ('지난시 2일 여행', 'ko', 'resolved_single', ('CN_370100',)),
            ('제남 여행 일정', 'ko', 'resolved_single', ('CN_370100',)),
            ('Мне дали визу в Пекин', 'ru', 'resolved_single', ('CN_110000',)),
            ('мне дали ключ от номера в Шанхае', 'ru', 'resolved_single', ('CN_310000',)),
            ('Поездка в город Дали на 2 дня', 'ru', 'resolved_single', ('CN_532900',)),
            ('Маршрут по Дали Юньнань', 'ru', 'resolved_single', ('CN_532900',)),
            # P2-1 English non-tier-1 road, Shangri-La variants, English <City> Hotel, landmarks & tea
            ('Walk along Yangzhou Road in Shanghai', 'en', 'resolved_single', ('CN_310000',)),
            ('Beijing Shangri-La', 'en', 'resolved_single', ('CN_110000',)),
            ('Shangri-La Beijing', 'en', 'resolved_single', ('CN_110000',)),
            ('Visit Beijing and Shangri-La', 'en', 'resolved_multi_leg', ('CN_110000', 'CN_533400')),
            ('Shanghai Beijing Hotel', 'en', 'resolved_single', ('CN_310000',)),
            ('去北京北海公园玩', 'zh', 'resolved_single', ('CN_110000',)),
            ('在上海买普洱茶', 'zh', 'resolved_single', ('CN_310000',)),
            ('在上海沿着苏州河散步', 'zh', 'resolved_single', ('CN_310000',)),
        )
        for text, loc, exp_state, exp_keys in r1_adversarial_cases:
            with self.subTest(r1_adversarial=text, locale=loc):
                res = resolve_geo_intent(text, locale=loc)
                self.assertEqual(res.state, exp_state, msg=res)
                self.assertEqual(res.ordered_parent_keys, exp_keys, msg=res)
                for surface in res.user_visible_texts():
                    self.assertEqual(find_raw_city_codes(surface), (), msg=surface)


if __name__ == '__main__':
    unittest.main()
