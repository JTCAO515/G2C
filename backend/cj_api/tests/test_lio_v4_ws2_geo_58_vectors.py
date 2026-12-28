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

                if exp['anchors']:
                    if vid == 'G48':
                        # Protected hotel brand anchor ("Shangri-La Hotel Guangzhou") preserves all expected tokens
                        self.assertEqual(len(res.anchors), 1)
                        self.assertEqual(res.anchor_records[0].kind, 'hotel_brand')
                        self.assertEqual(list(res.anchor_records[0].tokens), exp['anchors'])
                    else:
                        self.assertEqual(list(res.anchors), exp['anchors'])
                else:
                    self.assertEqual(list(res.anchors), [])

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

    def test_guangfo_resolution_end_to_end_compatible_with_tier2_amap_bbox_and_budget_gate(self) -> None:
        # 1. Resolve "规划广佛三日游" -> [CN_440100, CN_440600]
        geo = resolve_geo_intent('规划广佛三日游', locale='zh')
        self.assertEqual(geo.state, 'resolved_multi_leg')
        self.assertEqual(geo.ordered_parent_keys, ('CN_440100', 'CN_440600'))

        # 2. Plan Guangzhou (Days 1-2, Tier 1) -> Foshan (Day 3, Tier 2 metered Amap POI)
        amap_stub = _StubAmapPort({
            ('CN_440600', '景点'): (
                AmapPoiRecord('B0FSZUMIAO', '佛山祖庙', '440604', 23.0215, 113.1214, 'attraction', district_zh='禅城区'),
                AmapPoiRecord('B0FSQINGHUI', '清晖园', '440606', 22.8364, 113.2554, 'attraction', district_zh='顺德区'),
            ),
            ('CN_440600', '美食'): (
                AmapPoiRecord('B0FSSHUNDE', '仁信老铺双皮奶', '440606', 22.8380, 113.2540, 'food', district_zh='顺德区'),
            ),
            ('CN_440600', '火车站'): (
                AmapPoiRecord('B0FSWEST', '佛山西站', '440605', 23.0630, 113.0660, 'hub', district_zh='南海区', hub_type='rail'),
            ),
        })
        budget_gate = InMemoryMeteringBudgetGate(max_calls_per_run=10)
        planner = DualTrackPlanner(amap_port=amap_stub, budget_gate=budget_gate)
        res = planner.plan(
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
        self.assertTrue(res.verified, msg=res.violations)
        self.assertEqual(res.track, 'tier2_amap')
        self.assertGreaterEqual(len(res.budget_receipts), 1)
        assert res.rendered is not None
        self.assertIn('广州 → 佛山 3日行程', res.rendered.title)
        self.assertIn('佛山祖庙', res.rendered.body_markdown)
        self.assertIn('佛山西站 (佛山)', res.rendered.body_markdown)
        # Zero bare CN_440100 / CN_440600 anywhere in user-visible output!
        for surface in res.rendered.user_visible_text_surfaces():
            self.assertIsNone(re.search(r'CN_\d{6}', surface), msg=f'Leaked code in {surface!r}')

        # 3. Budget gate exhaustion still fails closed cleanly (no bypass, no silent fallback)
        closed_gate = InMemoryMeteringBudgetGate(period_open=False)
        res_denied = DualTrackPlanner(amap_port=amap_stub, budget_gate=closed_gate).plan(
            DualTrackPlanRequest(
                plan_id='ws2-guangfo-denied',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(1, 'CN_440100', (1, 2)),
                    DualTrackLegRequest(2, 'CN_440600', (3,)),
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


if __name__ == '__main__':
    unittest.main()
