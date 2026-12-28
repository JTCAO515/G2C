"""Build 109 WS-1 — Single-Calendar Multi-City Timeline Hard Validation (P13–P19),
Zero Bare Geo Codes, and TransactionGraph Exact Conflict Binding Tests.

Written as `unittest.TestCase` classes so BOTH `pytest` and CI's `python -m unittest discover`
in `scripts/test.py` run every single test.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
import unittest

from cj_api.commerce.transaction_graph import GraphEvent, analyze_transaction_graph
from cj_api.lio_v4_geo import (
    RAW_CITY_CODE_RE,
    SUPPORTED_LOCALES,
    CanonicalGeoRegistry,
    OfficialExclusiveNeutralityGate,
    PlanLegSpec,
    PlanNodeSpec,
    PlanProjectionRequest,
    find_raw_city_codes,
    validate_plan_projection,
)
from cj_api.lio_v4_planner import (
    AmapPoiLookupBatch,
    AmapPoiRecord,
    CompactDaySelection,
    CompactSelectionVector,
    CompactTransitSelection,
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanner,
    InMemoryMeteringBudgetGate,
    PaceProfile,
    encode_compact_vector,
)

TZ_CST = timezone(timedelta(hours=8))


class _FoshanAmapStub:
    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch:
        _ = (region_adcode, page_size)
        data: dict[tuple[str, str], tuple[AmapPoiRecord, ...]] = {
            ('CN_440600', '景点'): (
                AmapPoiRecord('B0FSZUMIAO', '佛山祖庙', '440604', 23.0215, 113.1214, 'attraction', district_zh='禅城区'),
                AmapPoiRecord('B0FSQINGHUI', '清晖园', '440606', 22.8364, 113.2554, 'attraction', district_zh='顺德区'),
            ),
            ('CN_440600', '美食'): (
                AmapPoiRecord('B0FSRENXIN', '仁信老铺双皮奶', '440606', 22.8380, 113.2540, 'food', district_zh='顺德区'),
            ),
            ('CN_440600', '火车站'): (
                AmapPoiRecord('B0FSWEST', '佛山西站', '440605', 23.0630, 113.0660, 'hub', district_zh='南海区', hub_type='rail'),
            ),
        }
        return AmapPoiLookupBatch(city_key=city_key, query=query, pois=data.get((city_key, query), ()), stream_complete=True)


class Ws1SingleCalendarP13ToP19Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.planner = DualTrackPlanner()
        cls.registry = CanonicalGeoRegistry.load_default()
        cls.official_gate = OfficialExclusiveNeutralityGate.load_default(registry=cls.registry)

    def _run_p_case(self, label: str, seq: list[tuple[str, tuple[int, ...]]], **extra_kwargs):
        legs = tuple(DualTrackLegRequest(i, 'CN_' + city, days) for i, (city, days) in enumerate(seq, 1))
        req = DualTrackPlanRequest(
            plan_id=f'ws1-{label}',
            mode='multi_leg' if len(legs) > 1 else 'single_city',
            legs=legs,
            start_date=date(2026, 12, 29),
            pace='relaxed',
            **extra_kwargs,
        )
        return self.planner.plan(req)

    def test_p13_to_p19_exact_round2_matrix_on_dual_track_planner(self) -> None:
        # P13 (PASS control): Chronological Beijing Day 1 -> Guangzhou Day 2
        r13 = self._run_p_case('p13-control', [('110000', (1,)), ('440100', (2,))])
        self.assertTrue(r13.verified, msg=r13.violations)
        self.assertEqual(r13.verified_block_count, 1)
        assert r13.rendered is not None
        self.assertEqual(r13.rendered.title, '北京 → 广州 2日行程')
        self.assertIn('## 第1天', r13.rendered.body_markdown)
        self.assertIn('## 第2天', r13.rendered.body_markdown)
        # Transit sits on Day 1 seam BEFORE Day 2 Guangzhou visits
        d1_section, d2_section = r13.rendered.body_markdown.split('## 第2天')
        self.assertIn('[城际交通]', d1_section)
        self.assertNotIn('[城际交通]', d2_section)
        for surface in r13.rendered.user_visible_text_surfaces():
            self.assertIsNone(RAW_CITY_CODE_RE.search(surface), msg=surface)

        # P14 (FAIL): Reversed leg dates (Beijing Day 2 -> Guangzhou Day 1)
        r14 = self._run_p_case('p14-reversed', [('110000', (2,)), ('440100', (1,))])
        self.assertFalse(r14.verified)
        self.assertEqual(r14.verified_block_count, 0)
        self.assertIsNone(r14.rendered)
        self.assertEqual(r14.emittable_blocks, ())
        self.assertIn('LEG_DATES_OUT_OF_CHRONOLOGICAL_ORDER', {v.code for v in r14.violations})

        # P15 (FAIL): Undeclared gap day (Beijing Day 1 -> Guangzhou Day 3, missing Day 2)
        r15 = self._run_p_case('p15-gap', [('110000', (1,)), ('440100', (3,))])
        self.assertFalse(r15.verified)
        self.assertEqual(r15.verified_block_count, 0)
        self.assertIsNone(r15.rendered)
        self.assertEqual(r15.emittable_blocks, ())
        self.assertIn('UNDECLARED_CALENDAR_GAP_DAY', {v.code for v in r15.violations})

        # P16 (FAIL): Two full city plans crammed onto Day 1 (Beijing Day 1 + Guangzhou Day 1)
        r16 = self._run_p_case('p16-same-day', [('110000', (1,)), ('440100', (1,))])
        self.assertFalse(r16.verified)
        self.assertEqual(r16.verified_block_count, 0)
        self.assertIsNone(r16.rendered)
        self.assertEqual(r16.emittable_blocks, ())
        self.assertIn('SAME_DAY_MULTI_CITY_CONFLICT', {v.code for v in r16.violations})

        # P16b (FAIL): Even with allow_same_day_transfer=True, Beijing <-> Guangzhou (~1890 km) without
        # verified fast transit is rejected as SAME_DAY_INTERCITY_INFEASIBLE!
        r16_long = self._run_p_case(
            'p16-long-haul-same-day',
            [('110000', (1,)), ('440100', (1,))],
            allow_same_day_transfer=True,
        )
        self.assertFalse(r16_long.verified)
        self.assertIn('SAME_DAY_INTERCITY_INFEASIBLE', {v.code for v in r16_long.violations})

        # P17 (FAIL): Single-leg duplicate day ([1, 1])
        r17 = self._run_p_case('p17-duplicate', [('110000', (1, 1))])
        self.assertFalse(r17.verified)
        self.assertEqual(r17.verified_block_count, 0)
        self.assertIsNone(r17.rendered)
        self.assertEqual(r17.emittable_blocks, ())
        self.assertEqual([v.code for v in r17.violations], ['LEG_DUPLICATE_OR_UNSORTED_DAYS'])

        # P18 (FAIL): Whole itinerary starting on non-Day-1 (only Day 3)
        r18 = self._run_p_case('p18-day3-only', [('110000', (3,))])
        self.assertFalse(r18.verified)
        self.assertEqual(r18.verified_block_count, 0)
        self.assertIsNone(r18.rendered)
        self.assertEqual(r18.emittable_blocks, ())
        self.assertIn('ITINERARY_MUST_START_AT_DAY_1', {v.code for v in r18.violations})

        # P19 (PASS control): Round-trip Beijing Day 1 -> Guangzhou Day 2 -> Beijing Day 3 (NOT deduplicated!)
        r19 = self._run_p_case('p19-return', [('110000', (1,)), ('440100', (2,)), ('110000', (3,))])
        self.assertTrue(r19.verified, msg=r19.violations)
        self.assertEqual(r19.verified_block_count, 1)
        assert r19.rendered is not None
        self.assertEqual(r19.rendered.title, '北京 → 广州 → 北京 3日行程')
        self.assertEqual(r19.rendered.share_card['city_keys'], ['CN_110000', 'CN_440100', 'CN_110000'])
        for surface in r19.rendered.user_visible_text_surfaces():
            self.assertIsNone(RAW_CITY_CODE_RE.search(surface), msg=surface)

    def test_declared_rest_and_transfer_gap_days_and_explicit_fragment_controls(self) -> None:
        # P15 positive control 1: Day 2 explicitly declared as 'transfer'
        r_tr = self._run_p_case(
            'p15-declared-transfer',
            [('110000', (1,)), ('440100', (3,))],
            declared_gap_days={2: 'transfer'},
        )
        self.assertTrue(r_tr.verified, msg=r_tr.violations)
        assert r_tr.rendered is not None
        self.assertEqual(r_tr.rendered.title, '北京 → 广州 3日行程')
        self.assertIn('## 第2天', r_tr.rendered.body_markdown)
        self.assertIn('[城际交通] 北京北站 (北京) -> 广州白云站 (广州)', r_tr.rendered.body_markdown)

        # P15 positive control 2: Day 2 explicitly declared as 'rest'
        r_rest = self._run_p_case(
            'p15-declared-rest',
            [('110000', (1,)), ('440100', (3,))],
            declared_gap_days={2: 'rest'},
        )
        self.assertTrue(r_rest.verified, msg=r_rest.violations)
        assert r_rest.rendered is not None
        self.assertEqual(r_rest.rendered.title, '北京 → 广州 3日行程')
        self.assertIn('[休整]', r_rest.rendered.body_markdown)

        # P18 positive control: explicit allow_fragment=True allows a Day 3 excerpt
        r_frag = self._run_p_case('p18-explicit-fragment', [('110000', (3,))], allow_fragment=True)
        self.assertTrue(r_frag.verified, msg=r_frag.violations)

    def test_short_haul_same_day_roundtrip_guangfo_partitions_slots_with_seam_transits(self) -> None:
        # G46 short-haul same-day round trip: Guangzhou -> Foshan -> Guangzhou on Day 1
        planner = DualTrackPlanner(
            amap_port=_FoshanAmapStub(),
            budget_gate=InMemoryMeteringBudgetGate(max_calls_per_run=10),
        )
        res = planner.plan(
            DualTrackPlanRequest(
                plan_id='ws1-g46-guangfo-1d',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(1, 'CN_440100', (1,)),
                    DualTrackLegRequest(2, 'CN_440600', (1,)),
                    DualTrackLegRequest(3, 'CN_440100', (1,)),
                ),
                start_date=date(2026, 12, 29),
                pace=PaceProfile.for_level('relaxed', include_dining=False),
                allow_same_day_transfer=True,
                locale='zh',
            )
        )
        self.assertTrue(res.verified, msg=res.violations)
        assert res.rendered is not None
        self.assertEqual(res.rendered.title, '广州 → 佛山 → 广州 1日行程')
        lines = [ln for ln in res.rendered.body_markdown.splitlines() if ln.startswith('- [')]
        # Exact chronological seam ordering: morning(GZ) -> transit(GZ->FS) -> afternoon(FS) -> transit(FS->GZ) -> evening(GZ)
        self.assertEqual(len(lines), 5, msg=lines)
        self.assertTrue(lines[0].startswith('- [上午]'))
        self.assertTrue(lines[1].startswith('- [城际交通]') and '(广州) ->' in lines[1] and '(佛山)' in lines[1])
        self.assertTrue(lines[2].startswith('- [下午]'))
        self.assertTrue(lines[3].startswith('- [城际交通]') and '(佛山) ->' in lines[3] and '(广州)' in lines[3])
        self.assertTrue(lines[4].startswith('- [傍晚]'))
        for surface in res.rendered.user_visible_text_surfaces():
            self.assertIsNone(RAW_CITY_CODE_RE.search(surface))

    def test_validate_plan_projection_directly_blocks_p16_duplicate_slots_and_trailing_transit(self) -> None:
        bj_hub = next(e.canonical_id for e in self.registry.by_city('CN_110000', category='hub'))
        gz_hub = next(e.canonical_id for e in self.registry.by_city('CN_440100', category='hub'))

        # 1. Duplicate morning/lunch/afternoon + trailing transit at end -> BLOCKED
        bad_same_day = PlanProjectionRequest(
            plan_id='direct-p16-dup',
            mode='multi_leg',
            legs=(
                PlanLegSpec(1, 'CN_110000', (1,)),
                PlanLegSpec(2, 'CN_440100', (1,)),
            ),
            nodes=(
                PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec('b2', 'visit', 1, 'afternoon', leg_no=1, canonical_id='pl_bj_tiantan'),
                PlanNodeSpec('g1', 'visit', 1, 'morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
                PlanNodeSpec('g2', 'visit', 1, 'afternoon', leg_no=2, canonical_id='pl_gz_chenjiaci'),
                PlanNodeSpec(
                    'tr1', 'transit', 1, 'intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
            ),
        )
        res_dup = validate_plan_projection(bad_same_day, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_dup.verified)
        self.assertEqual(res_dup.verified_block_count, 0)
        self.assertIsNone(res_dup.rendered)
        codes = {v.code for v in res_dup.violations}
        self.assertIn('SAME_DAY_SLOT_CONFLICT', codes)
        self.assertIn('TRANSIT_NOT_AT_LEG_SEAM', codes)

        # 2. Non-duplicate slots but transit placed AFTER leg 2 -> TRANSIT_NOT_AT_LEG_SEAM
        trailing_tr = PlanProjectionRequest(
            plan_id='direct-p16-trailing',
            mode='multi_leg',
            legs=(
                PlanLegSpec(1, 'CN_110000', (1,)),
                PlanLegSpec(2, 'CN_440100', (1,)),
            ),
            nodes=(
                PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec('g1', 'visit', 1, 'afternoon', leg_no=2, canonical_id='pl_gz_beijinglu'),
                PlanNodeSpec(
                    'tr1', 'transit', 1, 'intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
            ),
        )
        res_tr = validate_plan_projection(trailing_tr, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_tr.verified)
        self.assertIn('TRANSIT_NOT_AT_LEG_SEAM', {v.code for v in res_tr.violations})

        # 3. Reversed slot chronology (leg 1 afternoon, transit, leg 2 morning) -> SAME_DAY_CHRONOLOGY_VIOLATION
        rev_slots = PlanProjectionRequest(
            plan_id='direct-p16-rev-slots',
            mode='multi_leg',
            legs=(
                PlanLegSpec(1, 'CN_110000', (1,)),
                PlanLegSpec(2, 'CN_440100', (1,)),
            ),
            nodes=(
                PlanNodeSpec('b1', 'visit', 1, 'afternoon', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec(
                    'tr1', 'transit', 1, 'intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
                PlanNodeSpec('g1', 'visit', 1, 'morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
            ),
        )
        res_rev = validate_plan_projection(rev_slots, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_rev.verified)
        self.assertIn('SAME_DAY_CHRONOLOGY_VIOLATION', {v.code for v in res_rev.violations})

    def test_zero_bare_internal_geo_codes_across_all_8_locales_in_multileg_renders(self) -> None:
        expected_city_labels = {
            'zh': ('北京', '广州'),
            'en': ('Beijing', 'Guangzhou'),
            'ja': ('北京', '広州'),
            'ko': ('베이징', '광저우'),
            'fr': ('Pékin', 'Canton'),
            'es': ('Pekín', 'Cantón'),
            'ru': ('Пекин', 'Гуанчжоу'),
            'de': ('Peking', 'Guangzhou'),
        }
        for loc in sorted(SUPPORTED_LOCALES):
            with self.subTest(locale=loc):
                res = self.planner.plan(
                    DualTrackPlanRequest(
                        plan_id=f'ws1-nocode-{loc}',
                        mode='multi_leg',
                        legs=(
                            DualTrackLegRequest(1, 'CN_110000', (1,)),
                            DualTrackLegRequest(2, 'CN_440100', (2,)),
                        ),
                        start_date=date(2026, 12, 29),
                        pace='relaxed',
                        locale=loc,
                    )
                )
                self.assertTrue(res.verified, msg=res.violations)
                assert res.rendered is not None
                bj_lbl, gz_lbl = expected_city_labels[loc]
                self.assertIn(f'({bj_lbl})', res.rendered.body_markdown)
                self.assertIn(f'({gz_lbl})', res.rendered.body_markdown)
                for surface in (*res.rendered.user_visible_text_surfaces(), *res.safety_notices):
                    self.assertIsNone(
                        re.search(r'CN_\d{6}', surface),
                        msg=f'Bare CN_XXXXXX leaked in locale={loc}: {surface!r}',
                    )

    def test_r1_p0_2_zero_bare_city_codes_in_all_geoviolation_details(self) -> None:
        bj_hub = next(e.canonical_id for e in self.registry.by_city('CN_110000', category='hub'))
        gz_hub = next(e.canonical_id for e in self.registry.by_city('CN_440100', category='hub'))

        violation_cases = [
            # 1. Cross-city ADMIN_PARENT_CHAIN_MISMATCH
            validate_plan_projection(
                PlanProjectionRequest(
                    plan_id='v-cross-city',
                    mode='single_city',
                    legs=(PlanLegSpec(1, 'CN_440100', (1,)),),
                    nodes=(PlanNodeSpec('n1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),),
                ),
                self.registry,
                official_gate=self.official_gate,
            ).violations,
            # 2. COMPARE_ENTITY_CITY_MISMATCH
            validate_plan_projection(
                PlanProjectionRequest(
                    plan_id='v-cmp-mismatch',
                    mode='compare',
                    legs=(PlanLegSpec(1, 'CN_440100', (1,)),),
                    nodes=(
                        PlanNodeSpec(
                            'c1', 'compare', 1, 'compare',
                            compare_city_keys=('CN_440100',),
                            compare_canonical_ids=('pl_bj_gugong',),
                        ),
                    ),
                ),
                self.registry,
                official_gate=self.official_gate,
            ).violations,
            # 3. TRANSIT_ORIGIN_CITY_MISMATCH & TRANSIT_DEST_CITY_MISMATCH
            validate_plan_projection(
                PlanProjectionRequest(
                    plan_id='v-transit-mismatch',
                    mode='multi_leg',
                    legs=(PlanLegSpec(1, 'CN_110000', (1,)), PlanLegSpec(2, 'CN_440100', (2,))),
                    nodes=(
                        PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),
                        PlanNodeSpec(
                            'tr1', 'transit', 1, 'intercity',
                            from_leg_no=1, to_leg_no=2, from_canonical_id=gz_hub, to_canonical_id=bj_hub,
                        ),
                        PlanNodeSpec('g1', 'visit', 2, 'morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
                    ),
                ),
                self.registry,
                official_gate=self.official_gate,
            ).violations,
            # 4. GEO_SPOOF_CITY_KEY
            validate_plan_projection(
                PlanProjectionRequest(
                    plan_id='v-spoof-ck',
                    mode='single_city',
                    legs=(PlanLegSpec(1, 'CN_440100', (1,)),),
                    nodes=(
                        PlanNodeSpec(
                            'n1', 'visit', 1, 'morning', leg_no=1,
                            canonical_id='pl_gz_beijinglu', claimed_city_key='CN_110000',
                        ),
                    ),
                ),
                self.registry,
                official_gate=self.official_gate,
            ).violations,
            # 5. must_include_id cross-city mismatch in planner
            self.planner.plan(
                DualTrackPlanRequest(
                    plan_id='v-must-include',
                    mode='single_city',
                    legs=(DualTrackLegRequest(1, 'CN_440100', (1,)),),
                    must_include_ids=('pl_bj_gugong',),
                )
            ).violations,
            # 6. SAME_DAY_MULTI_CITY_CONFLICT in planner
            self._run_p_case('v-same-day-detail', [('110000', (1,)), ('440100', (1,))]).violations,
        ]

        for idx, vlist in enumerate(violation_cases):
            self.assertTrue(len(vlist) >= 1, msg=f'case {idx} expected violations')
            for v in vlist:
                self.assertEqual(
                    find_raw_city_codes(v.detail),
                    (),
                    msg=f'case {idx} violation {v.code} leaked raw city code in detail: {v.detail!r}',
                )

    def test_r1_p1_1_selector_port_enforces_p16_and_missing_coords_fail_closed(self) -> None:
        class _StubSelectorPort:
            def __init__(self) -> None:
                self.called = False

            def select_compact_vector(self, *, request, shortlists, pace) -> str:
                self.called = True
                _ = (request, shortlists)
                vec = CompactSelectionVector(
                    pace=pace.level,
                    days=(
                        CompactDaySelection(day=1, leg_no=1, picks=(('morning', 'visit', 0),)),
                        CompactDaySelection(day=1, leg_no=2, picks=(('afternoon', 'visit', 0),)),
                    ),
                    transits=(CompactTransitSelection(day=1, from_leg_no=1, to_leg_no=2, from_hub_index=0, to_hub_index=0),),
                )
                return encode_compact_vector(vec)

        # 1. selector_port MUST NOT bypass P16 SAME_DAY_MULTI_CITY_CONFLICT when allow_same_day_transfer=False
        port1 = _StubSelectorPort()
        res_sel_p16 = self._run_p_case(
            'p1-1-selector-p16',
            [('110000', (1,)), ('440100', (1,))],
            selector_port=port1,
        )
        self.assertFalse(res_sel_p16.verified)
        self.assertEqual(res_sel_p16.verified_block_count, 0)
        self.assertFalse(port1.called, 'Calendar pre-check must reject BEFORE invoking selector_port')
        self.assertIn('SAME_DAY_MULTI_CITY_CONFLICT', {v.code for v in res_sel_p16.violations})

        # 2. selector_port MUST NOT bypass SAME_DAY_INTERCITY_INFEASIBLE for long-haul Beijing<->Guangzhou
        port2 = _StubSelectorPort()
        res_sel_long = self._run_p_case(
            'p1-1-selector-longhaul',
            [('110000', (1,)), ('440100', (1,))],
            allow_same_day_transfer=True,
            selector_port=port2,
        )
        self.assertFalse(res_sel_long.verified)
        self.assertFalse(port2.called)
        self.assertIn('SAME_DAY_INTERCITY_INFEASIBLE', {v.code for v in res_sel_long.violations})

        # 3. Distinct cities lacking center coordinates (CN_130200 Tangshan <-> CN_130300 Qinhuangdao)
        #    MUST fail closed on same-day transfer when no verified transit evidence is supplied!
        res_nocoord = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='p1-1-missing-coords',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(1, 'CN_130200', (1,)),
                    DualTrackLegRequest(2, 'CN_130300', (1,)),
                ),
                allow_same_day_transfer=True,
            )
        )
        self.assertFalse(res_nocoord.verified)
        self.assertEqual(res_nocoord.verified_block_count, 0)
        self.assertIn('SAME_DAY_INTERCITY_INFEASIBLE', {v.code for v in res_nocoord.violations})

    def test_r1_p1_5_and_p2_3_projection_day_coverage_transfer_centering_and_invalid_leg_days(self) -> None:
        bj_hub = next(e.canonical_id for e in self.registry.by_city('CN_110000', category='hub'))
        gz_hub = next(e.canonical_id for e in self.registry.by_city('CN_440100', category='hub'))

        # P1-5a: Empty leg 2 MUST NOT return verified=True (MISSING_DAY_COVERAGE)
        empty_leg2 = PlanProjectionRequest(
            plan_id='p1-5-empty-leg2',
            mode='multi_leg',
            legs=(PlanLegSpec(1, 'CN_110000', (1,)), PlanLegSpec(2, 'CN_440100', (2,))),
            nodes=(
                PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec(
                    'tr1', 'transit', 1, 'intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
            ),
        )
        res_empty = validate_plan_projection(empty_leg2, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_empty.verified)
        self.assertIn('MISSING_DAY_COVERAGE', {v.code for v in res_empty.violations})

        # P1-5b: Uncovered Day 2 within single-city 2-day leg -> MISSING_DAY_COVERAGE
        missing_d2 = PlanProjectionRequest(
            plan_id='p1-5-missing-day2',
            mode='single_city',
            legs=(PlanLegSpec(1, 'CN_110000', (1, 2)),),
            nodes=(PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),),
        )
        res_d2 = validate_plan_projection(missing_d2, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_d2.verified)
        self.assertIn('MISSING_DAY_COVERAGE', {v.code for v in res_d2.violations})

        # P1-5c: Multi-leg missing intercity transit node -> MISSING_INTERCITY_TRANSIT
        no_transit = PlanProjectionRequest(
            plan_id='p1-5-no-transit',
            mode='multi_leg',
            legs=(PlanLegSpec(1, 'CN_110000', (1,)), PlanLegSpec(2, 'CN_440100', (2,))),
            nodes=(
                PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec('g1', 'visit', 2, 'morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
            ),
        )
        res_notr = validate_plan_projection(no_transit, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_notr.verified)
        self.assertIn('MISSING_INTERCITY_TRANSIT', {v.code for v in res_notr.violations})

        # P1-5d: Dangling trailing 'transfer' gap day (outside adjacent legs) rejected in BOTH projection & planner
        trailing_transfer = PlanProjectionRequest(
            plan_id='p1-5-trailing-transfer',
            mode='multi_leg',
            legs=(PlanLegSpec(1, 'CN_110000', (1,)), PlanLegSpec(2, 'CN_440100', (2,))),
            nodes=(
                PlanNodeSpec('b1', 'visit', 1, 'morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec(
                    'tr1', 'transit', 1, 'intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
                PlanNodeSpec('g1', 'visit', 2, 'morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
            ),
            declared_gap_days={3: 'transfer'},
        )
        res_trail = validate_plan_projection(trailing_transfer, self.registry, official_gate=self.official_gate)
        self.assertFalse(res_trail.verified)
        self.assertIn('INVALID_DECLARED_GAP_DAY', {v.code for v in res_trail.violations})

        res_trail_planner = self._run_p_case(
            'p1-5-trailing-transfer-planner',
            [('110000', (1,)), ('440100', (2,))],
            declared_gap_days={3: 'transfer'},
        )
        self.assertFalse(res_trail_planner.verified)
        self.assertIn('INVALID_DECLARED_GAP_DAY', {v.code for v in res_trail_planner.violations})

        # P2-3: Invalid leg days (0 / -1 / empty) emit INVALID_LEG_DAYS distinct from INVALID_LEG_CITY_KEY
        for bad_days in ((0,), (-1,), ()):
            with self.subTest(bad_days=bad_days):
                r_bad_days = self.planner.plan(
                    DualTrackPlanRequest(
                        plan_id='p2-3-bad-days',
                        mode='single_city',
                        legs=(DualTrackLegRequest(1, 'CN_110000', bad_days),),
                    )
                )
                self.assertFalse(r_bad_days.verified)
                self.assertEqual([v.code for v in r_bad_days.violations], ['INVALID_LEG_DAYS'])

        r_bad_city = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='p2-3-bad-city',
                mode='single_city',
                legs=(DualTrackLegRequest(1, 'NOT_A_VALID_CITY_KEY_!!!', (1,)),),
            )
        )
        self.assertFalse(r_bad_city.verified)
        self.assertEqual([v.code for v in r_bad_city.violations], ['INVALID_LEG_CITY_KEY'])


class Ws1TransactionGraphExactBindingTests(unittest.TestCase):
    def test_s6_checked_out_beijing_hotel_never_flagged_by_delayed_guangzhou_flight(self) -> None:
        # S6 exact reproduction:
        # - Leg 1 Beijing hotel checked in Dec 25, checked out Dec 27 (ALREADY CHECKED OUT!)
        # - Leg 2 Guangzhou hotel checks in Dec 28, checks out Dec 30 (ACTIVE WINDOW!)
        # - Guangzhou flight CZ3102 scheduled Dec 28 22:30 -> delayed 3h to Dec 29 01:30
        events = [
            GraphEvent(
                event_id='htl_bj_checked_out',
                trip_id='trip_multi_1',
                kind='hotel',
                status='CONFIRMED',
                city='Beijing',
                city_key='CN_110000',
                hotel_name='Wangfujing Mandarin Hotel',
                hotel_address='269 Wangfujing St, Beijing',
                checkin_date=date(2026, 12, 25),
                checkout_date=date(2026, 12, 27),
                late_arrival_note_present=False,
            ),
            GraphEvent(
                event_id='htl_gz_active',
                trip_id='trip_multi_1',
                kind='hotel',
                status='CONFIRMED',
                city='Guangzhou',
                city_key='CN_440100',
                hotel_name='White Swan Hotel Guangzhou',
                hotel_address='1 Shamian South St, Guangzhou',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
                late_arrival_note_present=False,
            ),
            GraphEvent(
                event_id='flt_gz_delayed',
                trip_id='trip_multi_1',
                kind='flight',
                status='DELAYED',
                city='Canton',  # French/historical alias canonicalizes to CN_440100!
                flight_instance_id='CZ3102:2026-12-28',
                flight_number='CZ3102',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 1, 30, tzinfo=TZ_CST),
                delay_minutes=180,
            ),
        ]
        report = analyze_transaction_graph(events)
        hotel_conflicts = [c for c in report.conflicts if c.rule_id == 'RULE_1_FLIGHT_DELAY_HOTEL']
        self.assertEqual(len(hotel_conflicts), 1, msg=hotel_conflicts)
        c = hotel_conflicts[0]
        self.assertEqual(c.code, 'FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK')
        self.assertEqual(c.affected_event_ids, ('flt_gz_delayed', 'htl_gz_active'))
        self.assertNotIn('htl_bj_checked_out', c.affected_event_ids)
        self.assertEqual(c.suggestion_card.get('destination_city_key'), 'CN_440100')
        self.assertEqual(c.suggestion_card.get('flight_instance_id'), 'inst:cz3102:20261228')

    def test_checked_out_hotel_excluded_even_without_flight_city_and_same_city_prior_stay_excluded(self) -> None:
        events = [
            # Prior Guangzhou stay already checked out Dec 28 noon
            GraphEvent(
                event_id='htl_gz_prev',
                trip_id='trip_multi_2',
                kind='hotel',
                city='广州',
                hotel_name='Old Tianhe Hotel',
                hotel_address='10 Tianhe Rd',
                checkin_date=date(2026, 12, 26),
                checkout_date=date(2026, 12, 28),
            ),
            # Current 1-night Guangzhou stay (Dec 28 -> Dec 29 noon): MUST STILL BE CAUGHT!
            GraphEvent(
                event_id='htl_gz_1night',
                trip_id='trip_multi_2',
                kind='hotel',
                city='Guangzhou',
                hotel_name='Shamian Riverside Hotel',
                hotel_address='8 Shamian St',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 29),
            ),
            # Future Guangzhou stay (Dec 31 -> Jan 2): MUST NOT BE CAUGHT!
            GraphEvent(
                event_id='htl_gz_future',
                trip_id='trip_multi_2',
                kind='hotel',
                city='Guangzhou',
                hotel_name='Zhujiang Future Hotel',
                hotel_address='88 Zhujiang Rd',
                checkin_date=date(2026, 12, 31),
                checkout_date=date(2027, 1, 2),
            ),
            GraphEvent(
                event_id='flt_no_city',
                trip_id='trip_multi_2',
                kind='flight',
                status='DELAYED',
                flight_number='CZ3102',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 1, 30, tzinfo=TZ_CST),
                delay_minutes=180,
            ),
        ]
        report = analyze_transaction_graph(events)
        hotel_conflicts = [c for c in report.conflicts if c.rule_id == 'RULE_1_FLIGHT_DELAY_HOTEL']
        self.assertEqual(len(hotel_conflicts), 1, msg=hotel_conflicts)
        self.assertEqual(hotel_conflicts[0].affected_event_ids, ('flt_no_city', 'htl_gz_1night'))

    def test_cross_city_hotel_in_same_date_window_not_falsely_flagged_and_flight_revision_monotonic(self) -> None:
        # 1. Active Beijing hotel on Dec 28-30 MUST NOT conflict with a delayed Guangzhou flight on Dec 28-29!
        cross_city_events = [
            GraphEvent(
                event_id='htl_bj_same_dates',
                trip_id='trip_cross',
                kind='hotel',
                city='北京',
                hotel_name='Beijing Courtyard Hotel',
                hotel_address='5 Dongcheng St',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='trf_bj',
                trip_id='trip_cross',
                kind='transfer',
                city='Beijing',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='flt_gz',
                trip_id='trip_cross',
                kind='flight',
                status='DELAYED',
                destination_city_key='CN_440100',
                flight_number='CZ3102',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 1, 30, tzinfo=TZ_CST),
                delay_minutes=180,
            ),
        ]
        self.assertEqual(analyze_transaction_graph(cross_city_events).conflicts, ())

        # 2. Stale flight revision (revision=1 delayed 180m) MUST NOT override newer revision=2 (on-time)!
        rev_events = [
            GraphEvent(
                event_id='flt_rev1_stale',
                trip_id='trip_rev',
                kind='flight',
                status='DELAYED',
                city_key='CN_440100',
                flight_instance_id='CZ3102:2026-12-28',
                flight_number='CZ3102',
                revision=1,
                scheduled_arrival_at=datetime(2026, 12, 28, 21, 0, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 0, 30, tzinfo=TZ_CST),
                delay_minutes=210,
            ),
            GraphEvent(
                event_id='flt_rev2_latest',
                trip_id='trip_rev',
                kind='flight',
                status='CONFIRMED',
                city_key='CN_440100',
                flight_instance_id='CZ3102:2026-12-28',
                flight_number='CZ3102',
                revision=2,
                scheduled_arrival_at=datetime(2026, 12, 28, 21, 0, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 28, 21, 10, tzinfo=TZ_CST),
                delay_minutes=10,
            ),
            GraphEvent(
                event_id='htl_gz_rev',
                trip_id='trip_rev',
                kind='hotel',
                city_key='CN_440100',
                hotel_name='Garden Hotel Guangzhou',
                hotel_address='368 Huanshi East Rd',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
        ]
        self.assertEqual(analyze_transaction_graph(rev_events).conflicts, ())

    def test_explicit_flight_instance_binding_and_transfer_time_window(self) -> None:
        # Two flights into Guangzhou on different days: transfer on Dec 25 must NOT pair with Dec 28 delayed flight
        events = [
            GraphEvent(
                event_id='trf_dec25',
                trip_id='trip_trf_win',
                kind='transfer',
                city_key='CN_440100',
                pickup_scheduled_at=datetime(2026, 12, 25, 14, 0, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='trf_bound_other',
                trip_id='trip_trf_win',
                kind='transfer',
                city_key='CN_440100',
                bound_flight_instance_id='CA1301:2026-12-28',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='trf_bound_match',
                trip_id='trip_trf_win',
                kind='transfer',
                city_key='CN_440100',
                bound_flight_instance_id='CZ3102:2026-12-28',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='flt_cz',
                trip_id='trip_trf_win',
                kind='flight',
                status='DELAYED',
                city_key='CN_440100',
                flight_instance_id='CZ3102:2026-12-28',
                flight_number='CZ3102',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 0, 30, tzinfo=TZ_CST),
                delay_minutes=120,
            ),
        ]
        report = analyze_transaction_graph(events)
        trf_conflicts = [c for c in report.conflicts if c.rule_id == 'RULE_1_FLIGHT_DELAY_TRANSFER']
        self.assertEqual(len(trf_conflicts), 1, msg=trf_conflicts)
        self.assertEqual(trf_conflicts[0].affected_event_ids, ('flt_cz', 'trf_bound_match'))

    def test_r1_p1_4_city_suffix_normalization_and_timestampless_flight_revision_dedup(self) -> None:
        # 1. English/romanized administrative suffixes ("Guangzhou City", "Beijing, China",
        #    "Shanghai Municipality", "Foshan Shi") canonicalize to GB/T 2260 city_keys!
        suffix_events = [
            GraphEvent(
                event_id='htl_bj_suffix',
                trip_id='trip_suffix',
                kind='hotel',
                city='Beijing, China',
                hotel_name='Beijing Capital Hotel',
                hotel_address='3 Qianmen East St',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='htl_sh_suffix',
                trip_id='trip_suffix',
                kind='hotel',
                city='Shanghai Municipality',
                hotel_name='Bund Heritage Hotel',
                hotel_address='10 Zhongshan East Rd',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='htl_fs_suffix',
                trip_id='trip_suffix',
                kind='hotel',
                city='Foshan Shi',
                hotel_name='Lingnan Tiandi Hotel',
                hotel_address='1 Zumiao Rd',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='htl_gz_suffix',
                trip_id='trip_suffix',
                kind='hotel',
                city='Guangzhou City, China',
                hotel_name='White Swan Hotel',
                hotel_address='1 Shamian South St',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='flt_gz_city_suffix',
                trip_id='trip_suffix',
                kind='flight',
                status='DELAYED',
                city='Guangzhou City',
                flight_number='CZ3102',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 1, 30, tzinfo=TZ_CST),
                delay_minutes=180,
            ),
        ]
        rep_suffix = analyze_transaction_graph(suffix_events)
        hotel_conflicts = [c for c in rep_suffix.conflicts if c.rule_id == 'RULE_1_FLIGHT_DELAY_HOTEL']
        self.assertEqual(len(hotel_conflicts), 1, msg=hotel_conflicts)
        self.assertEqual(hotel_conflicts[0].affected_event_ids, ('flt_gz_city_suffix', 'htl_gz_suffix'))
        self.assertEqual(hotel_conflicts[0].suggestion_card.get('destination_city_key'), 'CN_440100')

        # 2. Timestamp-less flight revisions (no scheduled_arrival_at, no flight_instance_id):
        #    CZ3102 rev=1 DELAYED superseded by rev=2 CONFIRMED -> ZERO conflicts!
        timeless_rev_events = [
            GraphEvent(
                event_id='flt_cz_rev1_notime',
                trip_id='trip_notime_rev',
                kind='flight',
                status='DELAYED',
                city='Guangzhou City',
                flight_number='CZ3102',
                revision=1,
                delay_minutes=180,
            ),
            GraphEvent(
                event_id='flt_cz_rev2_notime',
                trip_id='trip_notime_rev',
                kind='flight',
                status='CONFIRMED',
                city='Guangzhou',
                flight_number='CZ3102',
                revision=2,
                delay_minutes=0,
            ),
            GraphEvent(
                event_id='trf_gz_notime',
                trip_id='trip_notime_rev',
                kind='transfer',
                city='Guangzhou',
                flight_number='CZ3102',
                free_wait_minutes=60,
            ),
        ]
        self.assertEqual(analyze_transaction_graph(timeless_rev_events).conflicts, ())

    def test_p0_fix_4_cancelled_flight_no_resurrection_orphan_transfer_pickup_window_and_cross_city(self) -> None:
        # 1. Cancelled flight key-split: rev=1 dated DELAYED + rev=2 timestamp-less CANCELLED
        #    MUST NOT resurrect rev=1 delay, and MUST emit FLIGHT_CANCELLED_ORPHAN_TRANSFER!
        cancel_split_events = [
            GraphEvent(
                event_id='flt_cz_rev1_delayed',
                trip_id='trip_cancel_split',
                kind='flight',
                status='DELAYED',
                city='Guangzhou',
                flight_number='CZ3102',
                revision=1,
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 1, 30, tzinfo=TZ_CST),
                delay_minutes=180,
            ),
            GraphEvent(
                event_id='flt_cz_rev2_cancelled',
                trip_id='trip_cancel_split',
                kind='flight',
                status='CANCELLED',
                city='Guangzhou',
                flight_number='CZ3102',
                revision=2,
            ),
            GraphEvent(
                event_id='trf_cz_orphan',
                trip_id='trip_cancel_split',
                kind='transfer',
                status='CONFIRMED',
                city='Guangzhou',
                flight_number='CZ3102',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='htl_cz',
                trip_id='trip_cancel_split',
                kind='hotel',
                status='CONFIRMED',
                city='Guangzhou',
                hotel_name='White Swan Hotel',
                hotel_address='1 Shamian South St',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
        ]
        rep_split = analyze_transaction_graph(cancel_split_events)
        codes_split = {c.code for c in rep_split.conflicts}
        self.assertNotIn('FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED', codes_split)
        self.assertNotIn('FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK', codes_split)
        self.assertEqual(codes_split, {'FLIGHT_CANCELLED_ORPHAN_TRANSFER'})

        # 2. Same-revision cancellation tie-break ('flt_delay' > 'flt_cancel' lexicographically):
        #    terminal CANCELLED MUST win over DELAYED at equal revision!
        same_rev_cancel = [
            GraphEvent(
                event_id='flt_cancel',
                trip_id='trip_same_rev_cancel',
                kind='flight',
                status='CANCELLED',
                city='Shanghai',
                flight_instance_id='MU5101:2026-12-28',
                flight_number='MU5101',
                revision=1,
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 0, tzinfo=TZ_CST),
            ),
            GraphEvent(
                event_id='flt_delay',
                trip_id='trip_same_rev_cancel',
                kind='flight',
                status='DELAYED',
                city='Shanghai',
                flight_instance_id='MU5101:2026-12-28',
                flight_number='MU5101',
                revision=1,
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 0, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 0, 30, tzinfo=TZ_CST),
                delay_minutes=150,
            ),
            GraphEvent(
                event_id='trf_mu',
                trip_id='trip_same_rev_cancel',
                kind='transfer',
                status='CONFIRMED',
                city='Shanghai',
                bound_flight_instance_id='MU5101:2026-12-28',
                pickup_scheduled_at=datetime(2026, 12, 28, 22, 0, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
        ]
        codes_same_rev = {c.code for c in analyze_transaction_graph(same_rev_cancel).conflicts}
        self.assertNotIn('FLIGHT_DELAY_TRANSFER_WAIT_EXCEEDED', codes_same_rev)
        self.assertEqual(codes_same_rev, {'FLIGHT_CANCELLED_ORPHAN_TRANSFER'})

        # 3. Morning 09:00 transfer + Evening 20:00 delayed flight in same city -> ZERO false 660-min timeout!
        morning_evening_events = [
            GraphEvent(
                event_id='trf_morning_0900',
                trip_id='trip_am_pm',
                kind='transfer',
                status='CONFIRMED',
                city='Shanghai',
                pickup_scheduled_at=datetime(2026, 12, 28, 9, 0, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='flt_evening_2000',
                trip_id='trip_am_pm',
                kind='flight',
                status='DELAYED',
                city='Shanghai',
                flight_number='MU5199',
                scheduled_arrival_at=datetime(2026, 12, 28, 20, 0, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 28, 21, 0, tzinfo=TZ_CST),
                delay_minutes=60,
            ),
        ]
        self.assertEqual(analyze_transaction_graph(morning_evening_events).conflicts, ())

        # 4. Flight with estimated_arrival_at + delay_minutes only (scheduled_arrival_at=None) vs transfer 9 days earlier
        #    MUST NOT emit 12,900-min false overrun!
        cross_week_events = [
            GraphEvent(
                event_id='trf_day1',
                trip_id='trip_cross_week',
                kind='transfer',
                status='CONFIRMED',
                city='Beijing',
                pickup_scheduled_at=datetime(2026, 12, 19, 10, 0, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='flt_day10_est_only',
                trip_id='trip_cross_week',
                kind='flight',
                status='DELAYED',
                city='Beijing',
                estimated_arrival_at=datetime(2026, 12, 28, 12, 0, tzinfo=TZ_CST),
                delay_minutes=90,
            ),
        ]
        self.assertEqual(analyze_transaction_graph(cross_week_events).conflicts, ())

        # 5. Sub-anchor parent canonicalization: Yangshuo hotel matches Guilin flight (CN_450300)
        sub_anchor_events = [
            GraphEvent(
                event_id='flt_gl',
                trip_id='trip_sub_anchor',
                kind='flight',
                status='DELAYED',
                city='Guilin',
                scheduled_arrival_at=datetime(2026, 12, 28, 22, 30, tzinfo=TZ_CST),
                estimated_arrival_at=datetime(2026, 12, 29, 0, 30, tzinfo=TZ_CST),
                delay_minutes=120,
            ),
            GraphEvent(
                event_id='htl_yangshuo',
                trip_id='trip_sub_anchor',
                kind='hotel',
                status='CONFIRMED',
                city='阳朔',
                hotel_name='Yangshuo West Street Inn',
                hotel_address='8 West St, Yangshuo',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
        ]
        sub_conflicts = analyze_transaction_graph(sub_anchor_events).conflicts
        self.assertEqual([c.code for c in sub_conflicts], ['FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK'])
        self.assertEqual(sub_conflicts[0].suggestion_card.get('destination_city_key'), 'CN_450300')

        # 6. Early-AM landing with prior-night hotel already covering Dec 28->29 exempts Dec 29 hotel from date trap
        prior_night_events = [
            GraphEvent(
                event_id='flt_0130',
                trip_id='trip_prior_night',
                kind='flight',
                status='CONFIRMED',
                city='Shanghai',
                scheduled_arrival_at=datetime(2026, 12, 29, 1, 30, tzinfo=TZ_CST),
            ),
            GraphEvent(
                event_id='htl_dec28_bridge',
                trip_id='trip_prior_night',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                hotel_name='Pudong Airport Transit Hotel',
                hotel_address='1 Terminal Rd',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 29),
                late_arrival_note_present=True,
            ),
            GraphEvent(
                event_id='htl_dec29_main',
                trip_id='trip_prior_night',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                hotel_name='Bund Heritage Hotel',
                hotel_address='10 Bund Rd',
                checkin_date=date(2026, 12, 29),
                checkout_date=date(2026, 12, 31),
            ),
        ]
        self.assertEqual(analyze_transaction_graph(prior_night_events).conflicts, ())

        # 7. Rule 2 cross-city guard + date-only hotel modification + modified-hotel stale luggage
        r2_cross_city = [
            GraphEvent(
                event_id='htl_bj_cancel',
                trip_id='trip_r2_city',
                kind='hotel',
                status='CANCELLED',
                city='Beijing',
                hotel_name='Atour Hotel',
                hotel_address='1 Wangfujing St',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='trf_sh_atour',
                trip_id='trip_r2_city',
                kind='transfer',
                status='CONFIRMED',
                city='Shanghai',
                dropoff_hotel_name='Atour Hotel',
                dropoff_date=date(2026, 12, 28),
            ),
            GraphEvent(
                event_id='lug_sh_atour',
                trip_id='trip_r2_city',
                kind='luggage_delivery',
                status='CONFIRMED',
                city='Shanghai',
                receiver_hotel_name='Atour Hotel',
            ),
        ]
        self.assertEqual(analyze_transaction_graph(r2_cross_city).conflicts, ())

        r2_date_and_lug = [
            GraphEvent(
                event_id='htl_mod_date',
                trip_id='trip_r2_mod',
                kind='hotel',
                status='MODIFIED',
                city='Shanghai',
                hotel_name='New Bund Hotel',
                hotel_address='88 Bund Rd',
                checkin_date=date(2026, 12, 29),
                checkout_date=date(2026, 12, 31),
                previous_hotel_name='Old JingAn Hotel',
                previous_hotel_address='10 JingAn Rd',
                previous_checkin_date=date(2026, 12, 28),
            ),
            GraphEvent(
                event_id='trf_old_date',
                trip_id='trip_r2_mod',
                kind='transfer',
                status='CONFIRMED',
                city='Shanghai',
                dropoff_hotel_name='New Bund Hotel',
                dropoff_hotel_address='88 Bund Rd',
                dropoff_date=date(2026, 12, 28),
            ),
            GraphEvent(
                event_id='lug_old_hotel',
                trip_id='trip_r2_mod',
                kind='luggage_delivery',
                status='CONFIRMED',
                city='Shanghai',
                receiver_hotel_name='Old JingAn Hotel',
                receiver_hotel_address='10 JingAn Rd',
            ),
        ]
        mod_codes = {c.code for c in analyze_transaction_graph(r2_date_and_lug).conflicts}
        self.assertIn('HOTEL_CHANGE_STALE_TRANSFER', mod_codes)
        self.assertIn('HOTEL_CHANGE_STALE_LUGGAGE', mod_codes)

        # 8. Rule 4a Chinese chain-hotel parenthetical branch conflict + Rule 4b cross-city/non-overlapping UNKNOWN guard
        chain_and_r4b = [
            GraphEvent(
                event_id='h_ji_1',
                trip_id='trip_r4',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                hotel_name='全季酒店(上海南京东路店)',
                hotel_address='上海市黄浦区南京东路100号',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='h_ji_2',
                trip_id='trip_r4',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                hotel_name='全季酒店(上海人民广场店)',
                hotel_address='上海市黄浦区人民大道200号',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='h_bj_unk',
                trip_id='trip_r4',
                kind='hotel',
                status='UNKNOWN',
                city='Beijing',
                supplier_id='nuitee_liteapi',
                client_request_id='req-bj-1',
                hotel_name='Beijing Hotel',
                hotel_address='33 East ChangAn Ave',
                checkin_date=date(2026, 12, 28),
                checkout_date=date(2026, 12, 30),
            ),
            GraphEvent(
                event_id='h_sh_confirmed_same_supplier',
                trip_id='trip_r4',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                supplier_id='nuitee_liteapi',
                client_request_id='req-sh-2',
                hotel_name='Shanghai Distinct Hotel',
                hotel_address='99 Century Ave',
                checkin_date=date(2027, 1, 2),
                checkout_date=date(2027, 1, 4),
            ),
        ]
        rep_r4 = analyze_transaction_graph(chain_and_r4b)
        r4_codes = {c.code for c in rep_r4.conflicts}
        self.assertIn('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT', r4_codes)
        self.assertIn('UNKNOWN_ORDER_RECONCILE_REQUIRED', r4_codes)
        self.assertNotIn('UNKNOWN_ORDER_DUPLICATE_RISK', r4_codes)

        # 9. R1 P1-4 & P2-2 regressions:
        #    (a) Rule 1c ref_sched picks highest revision (even when rev=2 event_id < rev=1 event_id lexicographically)
        r1c_rev_order = [
            GraphEvent(
                event_id='flt_z_rev1',
                trip_id='trip_r1c_rev',
                kind='flight',
                status='CONFIRMED',
                city='Shanghai',
                flight_instance_id='MU888:2026-12-28',
                flight_number='MU888',
                revision=1,
                scheduled_arrival_at=datetime(2026, 12, 28, 10, 0, tzinfo=TZ_CST),
            ),
            GraphEvent(
                event_id='flt_a_rev2',
                trip_id='trip_r1c_rev',
                kind='flight',
                status='DELAYED',
                city='Shanghai',
                flight_instance_id='MU888:2026-12-28',
                flight_number='MU888',
                revision=2,
                scheduled_arrival_at=datetime(2026, 12, 29, 14, 0, tzinfo=TZ_CST),
            ),
            GraphEvent(
                event_id='flt_b_rev3_cancel',
                trip_id='trip_r1c_rev',
                kind='flight',
                status='CANCELLED',
                city='Shanghai',
                flight_instance_id='MU888:2026-12-28',
                flight_number='MU888',
                revision=3,
            ),
            GraphEvent(
                event_id='trf_dec28_stale',
                trip_id='trip_r1c_rev',
                kind='transfer',
                status='CONFIRMED',
                city='Shanghai',
                pickup_scheduled_at=datetime(2026, 12, 28, 10, 0, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
            GraphEvent(
                event_id='trf_dec29_latest',
                trip_id='trip_r1c_rev',
                kind='transfer',
                status='CONFIRMED',
                city='Shanghai',
                pickup_scheduled_at=datetime(2026, 12, 29, 14, 0, tzinfo=TZ_CST),
                free_wait_minutes=60,
            ),
        ]
        rep_r1c = analyze_transaction_graph(r1c_rev_order)
        orphan_conflicts = [c for c in rep_r1c.conflicts if c.code == 'FLIGHT_CANCELLED_ORPHAN_TRANSFER']
        self.assertEqual(len(orphan_conflicts), 1, orphan_conflicts)
        self.assertEqual(orphan_conflicts[0].affected_event_ids, ('flt_b_rev3_cancel', 'trf_dec29_latest'))

        #    (b) Different hotel brands sharing a long parenthetical location suffix MUST NOT falsely collide
        distinct_brands_same_suffix = [
            GraphEvent(
                event_id='h_ji_lujiazui',
                trip_id='trip_diff_brand',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                hotel_name='全季酒店(上海陆家嘴金融中心店)',
                hotel_address='上海市浦东新区世纪大道100号',
            ),
            GraphEvent(
                event_id='h_atour_lujiazui',
                trip_id='trip_diff_brand',
                kind='hotel',
                status='CONFIRMED',
                city='Shanghai',
                hotel_name='亚朵酒店(上海陆家嘴金融中心店)',
                hotel_address='上海市浦东新区陆家嘴环路200号',
            ),
        ]
        self.assertEqual(analyze_transaction_graph(distinct_brands_same_suffix).conflicts, ())

        #    (c) Sub-anchor canonicalization uses `anchor` field (`峨眉山` -> `CN_511100`, `泰山南天门` -> `CN_370900`)
        from cj_api.commerce.transaction_graph import _canonical_city_token
        self.assertEqual(_canonical_city_token(None, '峨眉山'), 'CN_511100')
        self.assertEqual(_canonical_city_token(None, '泰山南天门'), 'CN_370900')
        self.assertEqual(_canonical_city_token(None, '阳朔'), 'CN_450300')

        # 10. Verify ko dinner/evening and es evening/night slot labels are strictly distinct
        from cj_api.lio_v4_geo import _SLOT_LABELS
        self.assertNotEqual(_SLOT_LABELS['ko']['dinner'], _SLOT_LABELS['ko']['evening'])
        self.assertNotEqual(_SLOT_LABELS['es']['evening'], _SLOT_LABELS['es']['night'])


if __name__ == '__main__':
    unittest.main()
