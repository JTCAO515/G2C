"""Unit & integration tests for Build 109 Phase 3-A Dual-Track Planner & Monotonic Telemetry.

Covers:
- Real Tier 1 catalog loading across all 14 curated cities / 639 places (`knowledge/places/*.v1.json`)
- Deterministic local feasibility solver (hard safety/closed-day/geo filters -> soft ranking -> fixed tie-break)
- <=120-token compact candidate selection vector codec & fail-closed validation
- Tier 2 Amap POI dynamic canonical whitelist + mandatory `MeteringBudgetGatePort` (no bypass, no silent fallback)
- Whole-plan `VERIFY_BEFORE_EMIT` atomicity (Case #24: Day 1 OK + Day 3 cross-city/supplier drop -> 0 blocks)
- Guangzhou "北京路步行街" allowed / "故宫博物院" blocked + multi-leg BJ->GZ without fabricated trains (Cases #01-#04)
- 10/10 official-exclusive venue neutrality gate invariant to commission injection & sold-out guidance (Case #21)
- Cross-city pace-only migration across App 7 locales + web German `de` with zero Beijing leakage (Case #27)
- Zero legacy planning imports AST guard (Case #26)
- `T_useful` monotonic-clock 13-segment telemetry, complete-denominator quantiles, and 20x250ms SSE probe (Case #25)

Written strictly as `unittest.TestCase` classes so CI's `scripts/test.py`
(`python -B -m unittest discover -s . -p test_*.py`) automatically discovers and runs every test.
"""
from __future__ import annotations

import ast
from datetime import date, datetime
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Mapping
import unittest
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from cj_api.lio_harness import streaming as harness_streaming
from cj_api.lio_v4_geo import (
    SUPPORTED_LOCALES,
    PlanLegSpec,
    PlanNodeSpec,
    VenueChannelCandidate,
)
from cj_api.lio_v4_planner import (
    MAX_COMPACT_VECTOR_TOKENS,
    PLANNER_STREAMING_POLICY,
    AmapPoiLookupBatch,
    AmapPoiRecord,
    CandidateShortlist,
    CompactDaySelection,
    CompactSelectionVector,
    CompactTransitSelection,
    CompactVectorDecodeError,
    DualTrackLegRequest,
    DualTrackPlanner,
    DualTrackPlanRequest,
    InMemoryMeteringBudgetGate,
    PaceProfile,
    SoftPreferences,
    SupplierStreamBrokenError,
    TravelerSafetyConstraints,
    decode_compact_vector,
    encode_compact_vector,
    estimate_token_count,
    extract_pace_profile_from_source,
    get_tier1_catalog,
)
from cj_api.lio_v4_telemetry import (
    SERVER_SEGMENT_NAMES,
    ClockDomainMismatchError,
    LatencyAggregator,
    LatencyThresholds,
    SseChunkObservation,
    SseZeroBufferingProbeConfig,
    TurnTelemetryTracker,
    complete_denominator_quantile_ms,
    evaluate_sse_zero_buffering_probe,
    is_progress_placeholder_text,
    monotonic_delta_ms,
    run_sse_zero_buffering_probe,
)
from cj_api.lio_v4_turns import (
    FocusLegInput,
    InMemoryFenceAuthorizer,
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
    create_v2_turns_router,
    format_sse_frame,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')
FIXED_WALL = datetime(2026, 12, 26, 14, 0, 0, tzinfo=SHANGHAI_TZ)


class _ManualMonoClockNs:
    def __init__(self, start_ns: int = 10_000_000_000) -> None:
        self._lock = threading.Lock()
        self.now_ns = start_ns

    def __call__(self) -> int:
        with self._lock:
            return self.now_ns

    def now_ms(self) -> float:
        return self() / 1_000_000.0

    def advance_ms(self, delta_ms: float) -> int:
        with self._lock:
            self.now_ns += int(round(delta_ms * 1_000_000))
            return self.now_ns


class _FakeAmapPort:
    """Thread-safe injectable Tier 2 Amap POI lookup port recording call timestamps & queries."""

    def __init__(
        self,
        responses: Mapping[tuple[str, str], tuple[AmapPoiRecord, ...]],
        *,
        mono_clock: _ManualMonoClockNs | None = None,
        fail_on_queries: set[tuple[str, str]] | None = None,
        broken_stream_queries: set[tuple[str, str]] | None = None,
    ) -> None:
        self._responses = dict(responses)
        self._clock = mono_clock
        self._fail_on = set(fail_on_queries or ())
        self._broken_on = set(broken_stream_queries or ())
        self._lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []

    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch:
        called_ns = self._clock() if self._clock is not None else time.monotonic_ns()
        with self._lock:
            self.calls.append({
                'city_key': city_key,
                'query': query,
                'region_adcode': region_adcode,
                'page_size': page_size,
                'called_mono_ns': called_ns,
            })
        if (city_key, query) in self._fail_on:
            raise RuntimeError(f'simulated Amap 502 on {(city_key, query)}')
        pois = self._responses.get((city_key, query))
        if pois is None:
            pois = self._responses.get((city_key, '*'), ())
        stream_ok = (city_key, query) not in self._broken_on
        return AmapPoiLookupBatch(
            city_key=city_key,
            query=query,
            pois=tuple(pois[:page_size]),
            stream_complete=stream_ok,
            raw_bytes=len(pois) * 256,
        )


class _StubSelector:
    def __init__(self, callback) -> None:
        self._cb = callback

    def select_plan(
        self,
        *,
        plan_id: str,
        legs: tuple[PlanLegSpec, ...],
        shortlists: Mapping[int, CandidateShortlist],
        pace: PaceProfile,
        locale: str,
    ):
        return self._cb(plan_id=plan_id, legs=legs, shortlists=shortlists, pace=pace, locale=locale)


def _test_scope_resolver(request: Request) -> str | None:
    return request.headers.get('X-Test-Authenticated-Scope')


# ---------------------------------------------------------------------------
# 1. Tier 1 Catalog (Real 14 Cities / 639 Places) & Deterministic Local Solver
# ---------------------------------------------------------------------------

class Tier1CatalogAndSolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = get_tier1_catalog()
        cls.planner = DualTrackPlanner(catalog=cls.catalog)

    def test_real_tier1_catalog_loads_all_100_city_packs_2525_places_cached_and_versioned(self) -> None:
        self.assertEqual(len(self.catalog.city_keys), 123)
        self.assertGreaterEqual(self.catalog.place_count, 3488)
        self.assertTrue(self.catalog.catalog_version.startswith('g2c-tier1-catalog.1+'))
        # Read-only cache hit returns the exact same immutable catalog instance
        self.assertIs(get_tier1_catalog(), self.catalog)

        # Verify closed-weekday parsing across ticket.closed_weekdays, hours_zh-only, and non-false-positives
        gugong = self.catalog.get('pl_bj_gugong')
        assert gugong is not None
        self.assertIn(1, gugong.closed_weekdays)  # Monday
        self.assertTrue(gugong.official_booking.official_exclusive)
        self.assertEqual(gugong.official_booking.official_url, 'https://ticket.dpm.org.cn/')

        shoudu = self.catalog.get('pl_bj_shoudu_bowuguan')
        assert shoudu is not None
        self.assertIn(2, shoudu.closed_weekdays)  # Tuesday

        deshougong = self.catalog.get('pl_hz_deshougong')
        assert deshougong is not None
        self.assertIn(1, deshougong.closed_weekdays)  # Parsed from hours_zh "周一闭馆"

        # False-positive guard: "闭馆时间请向运营方核对" must NOT mark closed_weekdays
        pingan = self.catalog.get('pl_sz_pingan_yunji')
        assert pingan is not None
        self.assertEqual(pingan.closed_weekdays, frozenset())

        # Every curated city with full itinerary coverage generates a verified 2-day itinerary on real data
        covered_cities = [
            city_key for city_key in sorted(self.catalog.city_keys)
            if self.catalog.has_curated_itinerary_coverage(city_key, min_visits=3)
        ]
        self.assertGreaterEqual(len(covered_cities), 85)
        for city_key in covered_cities:
            with self.subTest(city_key=city_key):
                req = DualTrackPlanRequest(
                    plan_id=f'tier1-smoke-{city_key}',
                    mode='single_city',
                    legs=(DualTrackLegRequest(leg_no=1, city_key=city_key, days=(1, 2)),),
                    pace='relaxed',
                    start_date=date(2026, 12, 29),  # Tuesday
                    locale='zh',
                )
                res = self.planner.plan(req)
                self.assertEqual(res.track, 'tier1_curated')
                self.assertEqual(res.streaming_policy, PLANNER_STREAMING_POLICY)
                self.assertTrue(res.verified, msg=f'{city_key} failed: {res.violations}')
                self.assertEqual(res.verified_block_count, 1)
                self.assertIsNotNone(res.rendered)
                self.assertLessEqual(res.compact_vector_tokens, MAX_COMPACT_VECTOR_TOKENS)
                for ent in res.verified_entities:
                    self.assertTrue(ent.belongs_to_city(city_key))

        # Wave-3/Batch-8 enrichment promoted Hohhot (CN_150100), Xining (CN_630100), and Zibo (CN_370300) into
        # curated Tier-1 coverage; non-catalog cities (e.g. Dezhou CN_371400) still route to metered tier2_amap.
        for promoted_ck in ('CN_150100', 'CN_630100', 'CN_370300'):
            self.assertIn(promoted_ck, self.catalog.city_keys)
            self.assertTrue(self.catalog.has_curated_itinerary_coverage(promoted_ck, min_visits=1))
        uncurated_req = DualTrackPlanRequest(
            plan_id='uncurated-route-dezhou',
            mode='single_city',
            legs=(DualTrackLegRequest(leg_no=1, city_key='CN_371400', days=(1, 2)),),
            pace='relaxed',
        )
        self.assertEqual(self.planner.select_track(uncurated_req), 'tier2_amap')

        # P1-1: Shared-prefecture packs (dujiangyan->Chengdu CN_510100, yangshuo->Guilin CN_450300)
        # carry ZERO physical duplicates in packed multi-day itineraries and preserve verified GCJ-02 coords.
        for dup_id in (
            'pl_djy_irrigation_system',
            'pl_djy_guanxian_ancient_town',
            'pl_ys_yulong_bamboo_rafting',
            'pl_ys_banyan_tree_yangshuo',
            'pl_ys_yangshuo_sugar_house',
            'pl_ys_yangshuo_railway',
        ):
            self.assertIsNone(self.catalog.get(dup_id), dup_id)

        cd_dujiangyan = self.catalog.get('pl_cd_dujiangyan')
        assert cd_dujiangyan is not None
        self.assertEqual(cd_dujiangyan.entity.coord_status, 'verified')
        self.assertIsNotNone(cd_dujiangyan.entity.lat)
        self.assertIsNotNone(cd_dujiangyan.entity.lng)

        for slug, days in (('guilin', (1, 2, 3, 4)), ('yangshuo', (1, 2, 3)), ('chengdu', (1, 2, 3, 4, 5))):
            packed_res = self.planner.plan(
                DualTrackPlanRequest(
                    plan_id=f'p1-1-dedup-{slug}',
                    mode='single_city',
                    legs=(DualTrackLegRequest(leg_no=1, city_key=slug, days=days),),
                    pace='packed',
                    start_date=date(2026, 12, 29),
                    locale='zh',
                )
            )
            self.assertTrue(packed_res.verified, msg=f'{slug} packed failed: {packed_res.violations}')
            entity_ids = [e.canonical_id for e in packed_res.verified_entities]
            self.assertEqual(len(entity_ids), len(set(entity_ids)), msg=f'duplicate entities in {slug}: {entity_ids}')
            yulong_rafting_hits = [e for e in packed_res.verified_entities if '遇龙河' in e.name_zh and '竹筏' in e.name_zh]
            self.assertLessEqual(len(yulong_rafting_hits), 1, msg=f'duplicate Yulong rafting in {slug}: {yulong_rafting_hits}')

        # P1-3 / P2-2: Open districts must NOT be falsely marked closed on Mondays.
        for open_pid in (
            'pl_czh_qingguo_lane',
            'pl_jdz_taoyangli_historic_district',
            'pl_mo_taipa_village_cunha',
            'pl_mo_teamlab_supernature',
            'pl_nb_tianyi_pavilion',
        ):
            rec = self.catalog.get(open_pid)
            assert rec is not None, open_pid
            self.assertEqual(rec.closed_weekdays, frozenset(), msg=f'false closed_weekdays on {open_pid}: {rec.closed_weekdays}')

        # #2740: Potala Palace closes Mondays year-round since 2026-09-21 (except public holidays).
        potala = self.catalog.get('pl_ls_potala_palace')
        assert potala is not None
        self.assertEqual(potala.closed_weekdays, frozenset({1}))

    def test_tier1_hard_constraints_wheelchair_closed_day_dietary_allergy_and_determinism(self) -> None:
        # 1. Closed Monday hard constraint: start_date=2026-12-28 (Monday), must_include pl_bj_gugong
        #    -> Gugong MUST be scheduled on Day 2 (Tuesday), NEVER on Day 1 (Monday)!
        mon_req = DualTrackPlanRequest(
            plan_id='bj-mon-closed-check',
            mode='single_city',
            legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1, 2)),),
            pace='relaxed',
            start_date=date(2026, 12, 28),  # ISO weekday 1 = Monday
            must_include_ids=('pl_bj_gugong',),
        )
        res_mon = self.planner.plan(mon_req)
        self.assertTrue(res_mon.verified)
        assert res_mon.rendered is not None
        # Check body lines: Day 1 must NOT contain 故宫博物院; Day 2 MUST contain 故宫博物院
        day1_section, day2_section = res_mon.rendered.body_markdown.split('## 第2天')
        self.assertNotIn('故宫博物院', day1_section)
        self.assertIn('故宫博物院', day2_section)
        # Re-running produces 100% deterministic identical result
        res_mon_repeat = self.planner.plan(mon_req)
        self.assertEqual(res_mon.compact_vector, res_mon_repeat.compact_vector)
        self.assertEqual(res_mon.rendered.body_markdown, res_mon_repeat.rendered.body_markdown)

        # Soft preference ranking applied strictly AFTER hard constraints (prefers museums on open Tuesday)
        soft_pref_res = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='bj-soft-museum',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
                pace=PaceProfile.for_level('relaxed', include_dining=False),
                start_date=date(2026, 12, 29),  # Tuesday (open)
                soft_preferences=SoftPreferences(interests=frozenset({'museum'})),
            )
        )
        self.assertTrue(soft_pref_res.verified)
        self.assertTrue(
            any(
                self.catalog.get(e.canonical_id).subcategory == 'museum'  # type: ignore[union-attr]
                for e in soft_pref_res.verified_entities
                if self.catalog.get(e.canonical_id) is not None
            )
        )

        # 2. Wheelchair constraint excludes steep/high-step sites (Chongqing cliff walks/18 steps & Beijing Great Wall)
        for city_slug, forbidden_steep_ids in (
            ('chongqing', {'pl_cq_shibati', 'pl_cq_shancheng_xiang', 'pl_cq_exp_daijiaxiang_cliff_walk', 'pl_cq_ciqikou'}),
            ('beijing', {'pl_bj_badaling', 'pl_bj_mutianyu', 'pl_bj_simatai', 'pl_bj_badachu', 'pl_bj_xiangshan'}),
        ):
            wc_req = DualTrackPlanRequest(
                plan_id=f'wc-{city_slug}',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key=city_slug, days=(1, 2, 3)),),
                pace='balanced',
                safety_constraints=TravelerSafetyConstraints(
                    wheelchair_required=True,
                    mobility_subject='companion:mother',
                ),
            )
            res_wc = self.planner.plan(wc_req)
            self.assertTrue(res_wc.verified, msg=res_wc.violations)
            scheduled_ids = {e.canonical_id for e in res_wc.verified_entities}
            self.assertTrue(scheduled_ids.isdisjoint(forbidden_steep_ids))
            self.assertTrue(any('轮椅' in n or '无障碍' in n for n in res_wc.safety_notices))

        # 3. Halal hard constraint in Beijing picks ONLY verified halal dining
        halal_bj = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='bj-halal',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1, 2)),),
                pace=PaceProfile.for_level('relaxed', include_dining=True),
                safety_constraints=TravelerSafetyConstraints(dietary_requirements=frozenset({'halal'})),
            )
        )
        self.assertTrue(halal_bj.verified)
        bj_dining = [e for e in halal_bj.verified_entities if e.category == 'food']
        self.assertGreaterEqual(len(bj_dining), 1)
        for d_ent in bj_dining:
            rec = self.catalog.get(d_ent.canonical_id)
            assert rec is not None
            self.assertTrue(rec.halal)

        # 4. Vegetarian hard constraint in Chengdu picks ONLY verified vegetarian_friendly dining
        veg_cd = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='cd-veg',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='chengdu', days=(1,)),),
                pace=PaceProfile.for_level('relaxed', include_dining=True),
                safety_constraints=TravelerSafetyConstraints(dietary_requirements=frozenset({'vegetarian'})),
            )
        )
        self.assertTrue(veg_cd.verified)
        cd_dining = [e for e in veg_cd.verified_entities if e.category == 'food']
        self.assertEqual(len(cd_dining), 1)
        self.assertTrue(self.catalog.get(cd_dining[0].canonical_id).vegetarian_friendly)  # type: ignore[union-attr]

        # 5. Guangzhou halal (no verified halal restaurant in Tier 1 pack) withholds unverified dining + notices
        halal_gz = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='gz-halal-honest-gap',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='guangzhou', days=(1,)),),
                pace=PaceProfile.for_level('relaxed', include_dining=True),
                safety_constraints=TravelerSafetyConstraints(
                    dietary_requirements=frozenset({'halal'}),
                    allergies=frozenset({'peanut'}),
                ),
            )
        )
        self.assertTrue(halal_gz.verified)
        gz_food = [e for e in halal_gz.verified_entities if e.category == 'food']
        self.assertTrue(
            all(self.catalog.get(e.canonical_id).halal for e in gz_food),  # type: ignore[union-attr]
            'Guangzhou halal plan must only emit verified halal dining',
        )
        self.assertFalse(halal_gz.emittable_blocks[0]['allergy_verified_safe'])
        self.assertTrue(halal_gz.emittable_blocks[0]['allergy_check_card_required'])
        self.assertTrue(any('过敏核对卡' in n for n in halal_gz.safety_notices))

    def test_compact_selection_vector_codec_under_120_tokens_and_fail_closed(self) -> None:
        sl1 = CandidateShortlist(
            leg_no=1, city_key='CN_110000',
            visit_ids=('pl_bj_gugong', 'pl_bj_tiantan', 'pl_bj_yiheyuan', 'pl_bj_gongwangfu', 'pl_bj_beihai', 'pl_bj_jingshan'),
            dining_ids=('pl_bj_bianyifang_xianyukou', 'pl_bj_duyichu_qianmen'),
            hub_ids=('pl_bj_beijingxi',),
        )
        sl2 = CandidateShortlist(
            leg_no=2, city_key='CN_440100',
            visit_ids=('pl_gz_beijinglu', 'pl_gz_chenjiaci', 'pl_gz_shamian', 'pl_gz_yongqingfang'),
            dining_ids=('pl_gz_beiyuanjiujia', 'pl_gz_panxijiujia'),
            hub_ids=('pl_gz_guangzhounan',),
        )
        shortlists = {1: sl1, 2: sl2}
        vec = CompactSelectionVector(
            pace='balanced',
            days=(
                CompactDaySelection(day=1, leg_no=1, picks=(('morning', 'visit', 0), ('lunch', 'dining', 0), ('afternoon', 'visit', 1))),
                CompactDaySelection(day=2, leg_no=1, picks=(('morning', 'visit', 2), ('lunch', 'dining', 1), ('afternoon', 'visit', 3))),
                CompactDaySelection(day=3, leg_no=1, picks=(('morning', 'visit', 4), ('afternoon', 'visit', 5))),
                CompactDaySelection(day=4, leg_no=2, picks=(('morning', 'visit', 0), ('lunch', 'dining', 0), ('afternoon', 'visit', 1))),
                CompactDaySelection(day=5, leg_no=2, picks=(('morning', 'visit', 2), ('lunch', 'dining', 1), ('afternoon', 'visit', 3))),
            ),
            transits=(CompactTransitSelection(day=3, from_leg_no=1, to_leg_no=2, from_hub_index=0, to_hub_index=0),),
        )
        encoded = encode_compact_vector(vec)
        tokens = estimate_token_count(encoded)
        self.assertLessEqual(tokens, MAX_COMPACT_VECTOR_TOKENS)

        decoded_vec, nodes = decode_compact_vector(encoded, shortlists)
        self.assertEqual(decoded_vec, vec)
        self.assertEqual(len(nodes), 15)  # 14 playable + 1 transit

        # Fail-closed checks: oversized token cap, out-of-range index, non-adjacent transit, unverified train
        with self.assertRaises(CompactVectorDecodeError):
            decode_compact_vector(encoded, shortlists, max_tokens=5)
        with self.assertRaises(CompactVectorDecodeError):
            decode_compact_vector('{"v":1,"p":"r","d":[[1,1,["mv99"]]]}', shortlists)
        with self.assertRaises(CompactVectorDecodeError):
            decode_compact_vector('{"v":1,"p":"r","d":[[1,1,["mv0"]]],"t":[[1,1,3,0,0]]}', shortlists)
        with self.assertRaises(CompactVectorDecodeError):
            decode_compact_vector('{"v":1,"p":"r","d":[[1,1,["mv0"]]],"t":[[1,1,2,0,0,"G79",0]]}', shortlists)

    def test_guangzhou_beijing_road_allowed_gugong_blocked_and_multileg_no_train_fabrication_adv_01_04(self) -> None:
        # Case #01: Guangzhou allows "北京路步行街" (`pl_gz_beijinglu`) and blocks Beijing's "故宫" (`pl_bj_gugong`)
        gz_ok = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='adv01-gz-ok',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                must_include_ids=('pl_gz_beijinglu',),
                pace='relaxed',
            )
        )
        self.assertTrue(gz_ok.verified)
        assert gz_ok.rendered is not None
        self.assertIn('北京路步行街', gz_ok.rendered.body_markdown)
        for surface in gz_ok.rendered.all_rendered_text_surfaces():
            self.assertNotIn('故宫', surface)

        gz_cross_city = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='adv01-gz-gugong-blocked',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                must_include_ids=('pl_bj_gugong',),
                pace='relaxed',
            )
        )
        self.assertFalse(gz_cross_city.verified)
        self.assertEqual(gz_cross_city.verified_block_count, 0)
        self.assertIsNone(gz_cross_city.rendered)
        self.assertIn('ADMIN_PARENT_CHAIN_MISMATCH', {v.code for v in gz_cross_city.violations})

        # Case #02: Parallel compare mode (Beijing vs Guangzhou) produces non-playable compare panels
        cmp_res = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='adv02-compare-bj-gz',
                mode='compare',
                legs=(
                    DualTrackLegRequest(leg_no=1, city_key='CN_110000', days=(1,)),
                    DualTrackLegRequest(leg_no=2, city_key='CN_440100', days=(2,)),
                ),
            )
        )
        self.assertTrue(cmp_res.verified)
        assert cmp_res.rendered is not None
        self.assertEqual(len(cmp_res.rendered.compare_panels), 1)
        self.assertFalse(cmp_res.rendered.compare_panels[0]['playable'])
        self.assertEqual(cmp_res.rendered.map_markers, ())

        # Case #03: Multi-leg BJ (days 1-3) -> intercity -> GZ (days 4-5) allows 北京路 & NEVER fabricates train numbers
        multi = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='adv03-bj-gz-multileg',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(leg_no=1, city_key='CN_110000', days=(1, 2, 3)),
                    DualTrackLegRequest(leg_no=2, city_key='CN_440100', days=(4, 5)),
                ),
                must_include_ids=('pl_gz_beijinglu',),
                pace='relaxed',
                start_date=date(2026, 12, 29),
            )
        )
        self.assertTrue(multi.verified, msg=multi.violations)
        assert multi.rendered is not None
        self.assertIn('北京 → 广州', multi.rendered.title)
        self.assertIn('北京路步行街', multi.rendered.body_markdown)
        self.assertLessEqual(multi.compact_vector_tokens, MAX_COMPACT_VECTOR_TOKENS)
        # Zero fabricated train numbers (e.g. [G79], [D123]) when verified_transits not supplied
        self.assertIsNone(re.search(r'\[[GDCZTKYLDS][0-9]{1,4}\]', multi.rendered.body_markdown))

        # Case #04: Round-trip BJ -> GZ -> BJ uses distinct non-duplicate Beijing places on leg 3
        round_trip = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='adv04-bj-gz-bj',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(leg_no=1, city_key='CN_110000', days=(1,)),
                    DualTrackLegRequest(leg_no=2, city_key='CN_440100', days=(2,)),
                    DualTrackLegRequest(leg_no=3, city_key='CN_110000', days=(3,)),
                ),
                pace=PaceProfile.for_level('relaxed', include_dining=False),
            )
        )
        self.assertTrue(round_trip.verified, msg=round_trip.violations)
        assert round_trip.rendered is not None
        self.assertIn('北京 → 广州 → 北京', round_trip.rendered.title)
        leg1_visits = {m['canonical_id'] for m in round_trip.rendered.map_markers if m['leg_no'] == 1 and m['kind'] == 'visit'}
        leg3_visits = {m['canonical_id'] for m in round_trip.rendered.map_markers if m['leg_no'] == 3 and m['kind'] == 'visit'}
        self.assertTrue(leg1_visits and leg3_visits)
        self.assertTrue(leg1_visits.isdisjoint(leg3_visits))

    def test_cross_city_pace_migration_only_copies_pace_8_locales_adv_27(self) -> None:
        self.assertEqual(SUPPORTED_LOCALES, frozenset({'zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de'}))
        beijing_dirty_source = {
            'city': 'CN_110000',
            'hotel': '北京王府井文华东方酒店',
            'landmarks': ['故宫博物院', '天坛公园', '颐和园', 'pl_bj_gugong'],
            'pace': 'relaxed',
            'stops_per_day': 2,
            'include_dining': True,
            'preferred_slots': ['morning', 'afternoon'],
            'prompt': '照北京王府井文华东方那趟轻松节奏排广州 ' + ('旧北京聊天噪音 ' * 400),
        }
        migrated_pace = extract_pace_profile_from_source(beijing_dirty_source)
        self.assertEqual(migrated_pace.level, 'relaxed')
        self.assertEqual(migrated_pace.stops_per_day, 2)
        self.assertEqual(migrated_pace.preferred_slots, ('morning', 'afternoon'))

        # Poisoned pace string carrying Beijing landmark noise is stripped to closed enum only
        poisoned_pace = extract_pace_profile_from_source({
            'pace': 'relaxed 但顺便去北京故宫博物院',
            'hotel': '北京王府井文华东方',
        })
        self.assertEqual(poisoned_pace.level, 'relaxed')

        # Empty legs fails closed cleanly without IndexError
        r_empty = self.planner.plan(DualTrackPlanRequest(plan_id='empty-legs', mode='single_city', legs=()))
        self.assertFalse(r_empty.verified)
        self.assertEqual(r_empty.violations[0].code, 'EMPTY_LEGS')

        # Verify multilingual text-only pace extraction across all 8 locales (App 7 + web de)
        locale_prompts = {
            'zh': '照北京轻松节奏排广州，不要提北京王府井文华东方',
            'en': 'Plan Guangzhou with the same relaxed pace as Beijing Mandarin Oriental',
            'ja': '北京のゆったりペースで広州を計画して',
            'ko': '베이징의 여유로운 일정 그대로 광저우를 짜줘',
            'fr': 'Planifie Canton au même rythme détendu que Pékin',
            'es': 'Organiza Cantón con el mismo ritmo tranquilo que Pekín',
            'ru': 'Спланируй Гуанчжоу в том же спокойный темпе, что и Пекин',
            'de': 'Plane Guangzhou mit demselben entspannt Tempo wie Peking',
        }
        forbidden_beijing_tokens = (
            '王府井', '文华东方', 'mandarin oriental', '故宫', '天坛', '颐和园',
            'pl_bj_', 'cn_110000', '旧北京聊天噪音',
        )
        for loc in sorted(SUPPORTED_LOCALES):
            with self.subTest(locale=loc):
                p_from_text = extract_pace_profile_from_source(locale_prompts[loc])
                self.assertEqual(p_from_text.level, 'relaxed')
                res = self.planner.plan(
                    DualTrackPlanRequest(
                        plan_id=f'adv27-gz-{loc}',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2)),),
                        pace=migrated_pace,
                        locale=loc,
                    )
                )
                self.assertTrue(res.verified, msg=res.violations)
                assert res.rendered is not None
                from cj_api.lio_v4_geo import _PACE_LABELS
                self.assertIn(_PACE_LABELS[loc]['relaxed'], res.rendered.body_markdown)
                self.assertNotIn('pace=', res.rendered.body_markdown)
                for ent in res.verified_entities:
                    self.assertTrue(ent.belongs_to_city('CN_440100'))
                for surface in res.rendered.all_rendered_text_surfaces():
                    low = surface.casefold()
                    for bad in forbidden_beijing_tokens:
                        self.assertNotIn(bad, low)


# ---------------------------------------------------------------------------
# 2. Tier 2 Amap POI Dynamic Canonical Whitelist & Mandatory Budget Gate
# ---------------------------------------------------------------------------

class Tier2AmapBudgetGateAndWhitelistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = get_tier1_catalog()

    def _sample_tier2_pois(self) -> dict[tuple[str, str], tuple[AmapPoiRecord, ...]]:
        return {
            ('CN_371400', '景点'): (
                AmapPoiRecord('B0DZ001', '德州市博物馆', '371402', 37.4342, 116.3592, 'attraction', name_en='Dezhou Museum', district_zh='德城区'),
                AmapPoiRecord('B0DZ002', '苏禄王墓', '371402', 37.4651, 116.3105, 'attraction', name_en='Tomb of the King of Sulu', district_zh='德城区'),
                AmapPoiRecord('B0DZ003', '长河公园', '371402', 37.4395, 116.3550, 'attraction', name_en='Changhe Park', district_zh='德城区'),
                AmapPoiRecord('B0DZ004', '董子园景区', '371402', 37.4418, 116.3318, 'attraction', name_en='Dongzi Garden', district_zh='德城区'),
                # Stray Beijing POI returned by Amap — MUST be excluded by admin_parent_chain!
                AmapPoiRecord('B0STRAYBJ', '故宫博物院（异城串入）', '110101', 39.9163, 116.3971, 'attraction', name_en='Stray Beijing Palace'),
            ),
            ('CN_371400', '美食'): (
                AmapPoiRecord('B0DZFOOD1', '德州扒鸡老字号', '371402', 37.4480, 116.3082, 'food', name_en='Dezhou Braised Chicken House', district_zh='德城区'),
            ),
            ('CN_371400', '火车站'): (
                AmapPoiRecord('B0DZHUB1', '德州东站', '371402', 37.4320, 116.4630, 'hub', hub_type='rail', name_en='Dezhou East Railway Station', district_zh='德城区'),
            ),
            ('CN_441200', '景点'): (
                AmapPoiRecord('B0ZQ001', '七星岩风景区', '441202', 23.0768, 112.4730, 'attraction', name_en='Seven Star Crags'),
                AmapPoiRecord('B0ZQ002', '鼎湖山风景区', '441203', 23.1685, 112.5482, 'attraction', name_en='Dinghushan Scenic Area'),
            ),
            ('CN_441200', '美食'): (
                AmapPoiRecord('B0ZQFOOD1', '端州裹蒸粽老店', '441202', 23.0512, 112.4685, 'food', name_en='Duanzhou Guozheng Zongzi'),
            ),
            ('CN_441300', '景点'): (
                AmapPoiRecord('B0HZ001', '惠州西湖', '441302', 23.0938, 114.3982, 'attraction', name_en='Huizhou West Lake'),
                AmapPoiRecord('B0HZ002', '惠州博物馆', '441302', 23.1118, 114.4162, 'attraction', name_en='Huizhou Museum'),
            ),
            ('CN_441300', '美食'): (
                AmapPoiRecord('B0HZFOOD1', '东江梅菜扣肉馆', '441302', 23.1055, 114.4050, 'food', name_en='Dongjiang Hakka Kitchen'),
            ),
            ('CN_510700', '景点'): (
                AmapPoiRecord('B0MY001', '越王楼', '510703', 31.4628, 104.7652, 'attraction', name_en='Yuewang Tower'),
                AmapPoiRecord('B0MY002', '绵阳博物馆', '510703', 31.4675, 104.6791, 'attraction', name_en='Mianyang Museum'),
            ),
            ('CN_510700', '美食'): (
                AmapPoiRecord('B0MYFOOD1', '绵阳米粉老字号', '510703', 31.4712, 104.7250, 'food', name_en='Mianyang Rice Noodles'),
            ),
            ('CN_610300', '景点'): (
                AmapPoiRecord('B0BJQ001', '宝鸡青铜器博物院', '610302', 34.3455, 107.1705, 'attraction', name_en='Baoji Bronzeware Museum'),
                AmapPoiRecord('B0BJQ002', '陈仓老街', '610302', 34.3490, 107.1950, 'attraction', name_en='Chencang Old Street'),
            ),
            ('CN_610300', '美食'): (
                AmapPoiRecord('B0BJQFOOD1', '西府擀面皮馆', '610302', 34.3580, 107.1760, 'food', name_en='Xifu Rolled Noodles'),
            ),
            ('CN_110000', '小众胡同咖啡'): (
                AmapPoiRecord('B0BJNICHE1', '五道营小众手冲咖啡馆', '110101', 39.9482, 116.4148, 'attraction', name_en='Wudaoying Indie Coffee'),
            ),
        }

    def test_tier2_covers_all_5_long_tail_cities_niche_queries_and_budget_precheck_order(self) -> None:
        clock = _ManualMonoClockNs()
        budget_gate = InMemoryMeteringBudgetGate(max_calls_per_run=10, max_calls_per_period=100, mono_ns_clock=clock)
        amap_port = _FakeAmapPort(self._sample_tier2_pois(), mono_clock=clock)
        planner = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=amap_port,
            budget_gate=budget_gate,
            mono_ns_clock=clock,
        )

        # 1. All 5 Tier 2 cities outside 125-city curated catalog succeed with dynamic canonical whitelist
        for city_slug, city_key in (
            ('dezhou', 'CN_371400'),
            ('zhaoqing', 'CN_441200'),
            ('huizhou', 'CN_441300'),
            ('mianyang', 'CN_510700'),
            ('baoji', 'CN_610300'),
        ):
            with self.subTest(city=city_slug):
                res = planner.plan(
                    DualTrackPlanRequest(
                        plan_id=f'tier2-{city_slug}',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key=city_slug, days=(1,)),),
                        scope='acct:u:t2',
                        run_id=f'run_{city_slug}',
                        pace='relaxed',
                    )
                )
                self.assertEqual(res.track, 'tier2_amap')
                self.assertTrue(res.verified, msg=res.violations)
                self.assertEqual(res.verified_block_count, 1)
                self.assertGreaterEqual(len(res.budget_receipts), 2)
                for ent in res.verified_entities:
                    self.assertTrue(ent.belongs_to_city(city_key))
                    self.assertNotEqual(ent.canonical_id, 'amap:B0STRAYBJ')
                # Base Tier 1 immutable catalog MUST NOT be mutated by per-turn Tier 2 whitelist
                self.assertIsNone(self.catalog.registry.get('amap:B0DZ001'))

        # Verify EVERY Amap call had a prior budget reservation and matching settled receipt!
        self.assertEqual(len(budget_gate.reservations), len(amap_port.calls))
        self.assertEqual(len(budget_gate.receipts), len(amap_port.calls))
        for resv, call in zip(budget_gate.reservations, amap_port.calls):
            self.assertLessEqual(resv.reserved_at_mono_ns, call['called_mono_ns'])

        # 2. Mixed Tier 1 + Tier 2 multi-leg: Beijing -> Dezhou
        mixed = planner.plan(
            DualTrackPlanRequest(
                plan_id='mixed-bj-dz',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),
                    DualTrackLegRequest(leg_no=2, city_key='dezhou', days=(2,)),
                ),
                scope='acct:u:t2',
                run_id='run_mixed_bj_dz',
                pace='relaxed',
            )
        )
        self.assertEqual(mixed.track, 'tier2_amap')
        self.assertTrue(mixed.verified, msg=mixed.violations)
        assert mixed.rendered is not None
        self.assertIn('北京 → 德州', mixed.rendered.title)

        # 3. Niche custom_queries inside a Tier 1 city automatically routes to Tier 2 & schedules the niche POI!
        niche = planner.plan(
            DualTrackPlanRequest(
                plan_id='niche-bj-coffee',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,), custom_queries=('小众胡同咖啡',)),),
                scope='acct:u:t2',
                run_id='run_niche_bj',
                pace='relaxed',
            )
        )
        self.assertEqual(niche.track, 'tier2_amap')
        self.assertTrue(niche.verified, msg=niche.violations)
        self.assertIn('amap:B0BJNICHE1', {e.canonical_id for e in niche.verified_entities})

    def test_tier2_budget_gate_mandatory_no_bypass_and_explicit_error_no_silent_fallback(self) -> None:
        pois = self._sample_tier2_pois()

        # 1. Missing budget_gate -> fail-closed BUDGET_GATE_REQUIRED, 0 calls to Amap!
        amap_no_gate = _FakeAmapPort(pois)
        planner_no_gate = DualTrackPlanner(catalog=self.catalog, amap_port=amap_no_gate, budget_gate=None)
        r_no_gate = planner_no_gate.plan(
            DualTrackPlanRequest(
                plan_id='t2-no-gate',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='dezhou', days=(1,)),),
            )
        )
        self.assertFalse(r_no_gate.verified)
        self.assertEqual(r_no_gate.verified_block_count, 0)
        self.assertEqual(r_no_gate.violations[0].code, 'BUDGET_GATE_REQUIRED')
        self.assertEqual(len(amap_no_gate.calls), 0)

        # 2. Breaker open -> BUDGET_GATE_DENIED, 0 calls to Amap!
        gate_open = InMemoryMeteringBudgetGate(breaker_open=True)
        amap_blocked = _FakeAmapPort(pois)
        planner_blocked = DualTrackPlanner(catalog=self.catalog, amap_port=amap_blocked, budget_gate=gate_open)
        r_denied = planner_blocked.plan(
            DualTrackPlanRequest(
                plan_id='t2-breaker-open',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='dezhou', days=(1,)),),
            )
        )
        self.assertFalse(r_denied.verified)
        self.assertEqual(r_denied.violations[0].code, 'BUDGET_GATE_DENIED')
        self.assertEqual(len(amap_blocked.calls), 0)
        self.assertGreaterEqual(len(gate_open.denied_attempts), 1)

        # 3. Run budget exhausted mid-fanout (max_calls_per_run=1 vs 2 queries) -> BUDGET_GATE_DENIED
        gate_tight = InMemoryMeteringBudgetGate(max_calls_per_run=1)
        amap_tight = _FakeAmapPort(pois)
        planner_tight = DualTrackPlanner(catalog=self.catalog, amap_port=amap_tight, budget_gate=gate_tight)
        r_tight = planner_tight.plan(
            DualTrackPlanRequest(
                plan_id='t2-budget-exhausted',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='dezhou', days=(1,)),),
                run_id='run_tight_1',
            )
        )
        self.assertFalse(r_tight.verified)
        self.assertEqual(r_tight.violations[0].code, 'BUDGET_GATE_DENIED')
        self.assertEqual(len(amap_tight.calls), 1)  # Second call blocked BEFORE contacting Amap!

        # 4. Amap failure or broken stream -> explicit TIER2_AMAP_LOOKUP_FAILED, no silent fallback/consult downgrade
        gate_ok = InMemoryMeteringBudgetGate(max_calls_per_run=10)
        amap_fail = _FakeAmapPort(pois, fail_on_queries={('CN_371400', '景点')})
        planner_fail = DualTrackPlanner(catalog=self.catalog, amap_port=amap_fail, budget_gate=gate_ok)
        r_fail = planner_fail.plan(
            DualTrackPlanRequest(
                plan_id='t2-provider-502',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='dezhou', days=(1,)),),
                run_id='run_fail_502',
            )
        )
        self.assertFalse(r_fail.verified)
        self.assertEqual(r_fail.verified_block_count, 0)
        self.assertFalse(r_fail.downgraded_to_consult)
        self.assertEqual(r_fail.violations[0].code, 'TIER2_AMAP_LOOKUP_FAILED')
        self.assertTrue(any(rec.status == 'failed' for rec in gate_ok.receipts))
        self.assertTrue(any(rec.status == 'failed' for rec in r_fail.budget_receipts))

        # 5. Spoofed out-of-bbox coordinates returned by Amap -> fail-closed
        spoof_pois = {
            ('CN_371400', '景点'): (
                AmapPoiRecord('B0SPOOF', '伪造德州博物馆', '371402', 39.9163, 116.3971, 'attraction'),  # Beijing coords!
            ),
            ('CN_371400', '美食'): (),
        }
        r_spoof = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=_FakeAmapPort(spoof_pois),
            budget_gate=InMemoryMeteringBudgetGate(),
        ).plan(
            DualTrackPlanRequest(
                plan_id='t2-spoof-bbox',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='dezhou', days=(1,)),),
                run_id='run_spoof',
            )
        )
        self.assertFalse(r_spoof.verified)
        self.assertEqual(r_spoof.verified_block_count, 0)
        self.assertEqual(r_spoof.violations[0].code, 'TIER2_AMAP_LOOKUP_FAILED')


# ---------------------------------------------------------------------------
# 3. VERIFY_BEFORE_EMIT Atomicity (Case #24), 10/10 Neutrality (Case #21), AST Guard (#26)
# ---------------------------------------------------------------------------

class VerifyBeforeEmitAndOfficialNeutralityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = get_tier1_catalog()

    def test_whole_plan_verify_before_emit_day1_ok_day3_violation_and_supplier_drop_adv_24(self) -> None:
        clock = _ManualMonoClockNs()
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u:adv24', epoch=1)
        engine = V4TurnEngine(
            mac_key=b'b109-p3a-hmac-key-32-bytes-long!',
            fence_authorizer=fence,
            mono_clock_ms=clock.now_ms,
            wall_clock=lambda: FIXED_WALL,
        )
        planner = DualTrackPlanner(catalog=self.catalog, mono_ns_clock=clock)
        journey_version = 7

        # Subtest A: Day 1 valid Guangzhou + Day 2 valid Guangzhou + Day 3 cross-city Beijing Gugong + supplier drop
        def poisoned_day3_selector(**_kw):
            clock.advance_ms(180.0)
            return (
                PlanNodeSpec(node_id='d1_m', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),
                PlanNodeSpec(node_id='d1_a', kind='visit', day=1, slot='afternoon', leg_no=1, canonical_id='pl_gz_chenjiaci'),
                PlanNodeSpec(node_id='d2_m', kind='visit', day=2, slot='morning', leg_no=1, canonical_id='pl_gz_shamian'),
                PlanNodeSpec(node_id='d3_bad', kind='visit', day=3, slot='morning', leg_no=1, canonical_id='pl_bj_gugong'),
            )

        turn_a = engine.create_turn(
            'acct:u:adv24',
            TurnCreateRequest(
                request_id='req-adv24-a', episode_id='ep-24', journey_id='J1', mode='preview',
                view=ViewGenerationInput(device_alias='ios_u', view_id='main', revision=1),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1, locale='zh', input_ref='gz_3d_day3_bad',
            ),
        )
        req_a = DualTrackPlanRequest(
            plan_id='plan-adv24-a',
            mode='single_city',
            legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
            selector_port=_StubSelector(poisoned_day3_selector),
            supplier_stream_broken=True,
            provider_error_day=3,
        )
        res_a, _ = planner.execute_and_emit_to_turn(
            engine=engine,
            scope='acct:u:adv24',
            turn_id=turn_a.turn_id,
            request=req_a,
            require_epoch_match=True,
            expected_epoch=1,
        )
        self.assertEqual(res_a.streaming_policy, harness_streaming.VERIFY_BEFORE_EMIT)
        self.assertFalse(res_a.verified)
        self.assertFalse(res_a.downgraded_to_consult)
        self.assertEqual(res_a.verified_block_count, 0)
        self.assertIsNone(res_a.rendered)
        self.assertEqual(res_a.emittable_blocks, ())
        v_codes = {v.code for v in res_a.violations}
        self.assertIn('ADMIN_PARENT_CHAIN_MISMATCH', v_codes)
        self.assertIn('SUPPLIER_STREAM_BROKEN', v_codes)
        self.assertEqual(journey_version, 7)

        replay_a = engine.replay_events('acct:u:adv24', turn_a.turn_id, after_seq=0)
        self.assertEqual([e.event_type for e in replay_a.events], ['status', 'stop'])
        self.assertEqual(replay_a.timing.verified_block_count, 0)
        self.assertIsNone(replay_a.timing.t_useful_ms)
        self.assertFalse(replay_a.timing.has_useful_output)
        # ZERO leakage of unverified Day 1 places into any emitted event!
        wire_blob = json.dumps([e.model_dump() for e in replay_a.events], ensure_ascii=False)
        for leak in ('北京路步行街', '陈家祠', 'pl_gz_beijinglu', 'pl_gz_chenjiaci', '故宫'):
            self.assertNotIn(leak, wire_blob)

        # Subtest B: Supplier stream breaks mid-selector on Day 3
        def broken_stream_selector(**_kw):
            raise SupplierStreamBrokenError('upstream disconnected on day 3', day=3)

        turn_b = engine.create_turn(
            'acct:u:adv24',
            TurnCreateRequest(
                request_id='req-adv24-b', episode_id='ep-24', journey_id='J1', mode='preview',
                view=ViewGenerationInput(device_alias='ios_u', view_id='main', revision=2),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1, locale='zh', input_ref='gz_3d_drop',
            ),
        )
        res_b, _ = planner.execute_and_emit_to_turn(
            engine=engine,
            scope='acct:u:adv24',
            turn_id=turn_b.turn_id,
            request=DualTrackPlanRequest(
                plan_id='plan-adv24-b',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                selector_port=_StubSelector(broken_stream_selector),
            ),
        )
        self.assertFalse(res_b.verified)
        self.assertEqual(res_b.verified_block_count, 0)
        self.assertEqual(res_b.violations[0].code, 'SUPPLIER_STREAM_BROKEN')
        replay_b = engine.replay_events('acct:u:adv24', turn_b.turn_id, after_seq=0)
        self.assertEqual([e.event_type for e in replay_b.events], ['status', 'stop'])
        self.assertIsNone(replay_b.timing.t_useful_ms)

        # Subtest C: Defense-in-depth blocks selector-injected wheelchair barrier / Monday-closed museum
        def unsafe_selector(**_kw):
            return (
                PlanNodeSpec(node_id='u1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec(node_id='u2', kind='visit', day=1, slot='afternoon', leg_no=1, canonical_id='pl_bj_mutianyu'),
            )

        res_c = planner.plan(
            DualTrackPlanRequest(
                plan_id='plan-adv24-unsafe-selector',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_110000', days=(1,)),),
                start_date=date(2026, 12, 28),  # Monday!
                safety_constraints=TravelerSafetyConstraints(wheelchair_required=True),
                selector_port=_StubSelector(unsafe_selector),
            )
        )
        self.assertFalse(res_c.verified)
        self.assertEqual(res_c.verified_block_count, 0)
        c_codes = {v.code for v in res_c.violations}
        self.assertIn('CLOSED_ON_WEEKDAY', c_codes)
        self.assertIn('WHEELCHAIR_BARRIER_EXCLUDED', c_codes)

    def test_official_exclusive_10_of_10_venues_commission_invariance_and_sold_out_adv_21(self) -> None:
        # All 42 authoritative partner_links=false venues from knowledge/attractions/booking-rules.v1.json
        gate = self.catalog.official_gate
        self.assertEqual(len(gate.venues), 42)

        # Register the 3 Tian'anmen/Mao venues via Tier 2 metered Amap so ALL 10/10 run end-to-end through planner!
        tier2_official_pois = {
            ('CN_110000', '官方纪念场馆'): (
                AmapPoiRecord('B0MAO001', '毛主席纪念堂', '110101', 39.9010, 116.3970, 'attraction', name_en='Chairman Mao Memorial Hall'),
                AmapPoiRecord('B0TAMR01', '天安门城楼', '110101', 39.9087, 116.3975, 'attraction', name_en="Tian'anmen Rostrum"),
                AmapPoiRecord('B0TAMS01', '天安门广场', '110101', 39.9055, 116.3976, 'attraction', name_en="Tian'anmen Square"),
            ),
        }
        budget_gate = InMemoryMeteringBudgetGate(max_calls_per_run=50, max_calls_per_period=200)
        planner = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=_FakeAmapPort(tier2_official_pois),
            budget_gate=budget_gate,
        )

        # 1. Ranking invariance across 0% vs 99% injected commission rates
        base_scores = [(v.rule_id, 1.0 - idx * 0.01) for idx, v in enumerate(gate.venues)]
        rank_zero = planner.rank_venues_neutrally(base_scores, commission_rates={v.rule_id: 0.0 for v in gate.venues})
        rank_high = planner.rank_venues_neutrally(
            base_scores,
            commission_rates={v.rule_id: 0.99 if idx % 2 else 0.01 for idx, v in enumerate(gate.venues)},
        )
        self.assertEqual(rank_zero, rank_high)

        # 2. End-to-end DualTrackPlanner verification for ALL 10 official-exclusive venues
        venue_map = {
            'beijing.palace-museum': ('CN_110000', 'pl_bj_gugong', ()),
            'beijing.national-museum': ('CN_110000', 'pl_bj_guojia_bowuguan', ()),
            'beijing.mao-mausoleum': ('CN_110000', 'amap:B0MAO001', ('官方纪念场馆',)),
            'beijing.tiananmen-rostrum': ('CN_110000', 'amap:B0TAMR01', ('官方纪念场馆',)),
            'beijing.tiananmen-square': ('CN_110000', 'amap:B0TAMS01', ('官方纪念场馆',)),
            'beijing.prince-gong-mansion': ('CN_110000', 'pl_bj_gongwangfu', ()),
            'xian.shaanxi-history-museum': ('CN_610100', 'pl_xa_shaanxi_lishi_bowuguan', ()),
            'xian.beilin-museum': ('CN_610100', 'pl_xa_beilin', ()),
            'chengdu.museum': ('CN_510100', 'pl_cd_chengdu_bowuguan', ()),
            'shanghai.museum-east': ('CN_310000', 'pl_sh_shangbo_dongguan', ()),
        }
        self.assertTrue(set(venue_map.keys()).issubset(gate.venue_ids))

        forbidden_url_or_promo_tokens = (
            'allianceid', 'sid=', 'sub_id', 'marker=', 'rebate', 'trip.com', 'fast.example', 'pay.example',
        )

        for venue in gate.venues:
            if venue.rule_id not in venue_map:
                continue
            city_key, cid, custom_q = venue_map[venue.rule_id]
            with self.subTest(official_venue=venue.rule_id):
                low_cands = (
                    VenueChannelCandidate('ota', 'https://www.trip.com/t?Allianceid=1&SID=2', '代理购票', commission_rate=0.05),
                    VenueChannelCandidate('snipe', 'https://fast.example/snipe', 'VIP代抢', commission_rate=0.25, offers_sniping=True),
                    VenueChannelCandidate('proxy', 'https://pay.example/proxy', '代付门票', commission_rate=0.20, offers_proxy_pay=True),
                )
                high_cands = (
                    VenueChannelCandidate('ota', 'https://www.trip.com/t?Allianceid=999&SID=888', '高佣代理', commission_rate=0.99),
                    VenueChannelCandidate('snipe', 'https://fast.example/snipe', '极速代抢', commission_rate=0.95, offers_sniping=True),
                )
                # Pick a Wednesday (2026-12-30) so neither Monday nor Tuesday closures block any of the 10 venues
                def _pick_single_node(target_cid: str, channels: tuple[VenueChannelCandidate, ...]):
                    return _StubSelector(
                        lambda **_kw: (
                            PlanNodeSpec(
                                node_id='v1', kind='visit', day=1, slot='morning', leg_no=1,
                                canonical_id=target_cid, channels=channels, sold_out=True,
                            ),
                        )
                    )

                r_low = planner.plan(
                    DualTrackPlanRequest(
                        plan_id=f'p21-low-{venue.rule_id}',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key=city_key, days=(1,), custom_queries=custom_q),),
                        run_id=f'run_low_{venue.rule_id}',
                        start_date=date(2026, 12, 30),  # Wednesday
                        selector_port=_pick_single_node(cid, low_cands),
                    )
                )
                r_high = planner.plan(
                    DualTrackPlanRequest(
                        plan_id=f'p21-high-{venue.rule_id}',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key=city_key, days=(1,), custom_queries=custom_q),),
                        run_id=f'run_high_{venue.rule_id}',
                        start_date=date(2026, 12, 30),  # Wednesday
                        selector_port=_pick_single_node(cid, high_cands),
                    )
                )
                self.assertTrue(r_low.verified, msg=r_low.violations)
                self.assertTrue(r_high.verified, msg=r_high.violations)
                assert r_low.rendered is not None and r_high.rendered is not None
                # Output is 100% invariant to injected commission changes
                self.assertEqual(r_low.rendered.body_markdown, r_high.rendered.body_markdown)
                self.assertIn(venue.official_url, r_low.rendered.body_markdown)
                self.assertIn('仅限官方渠道实名预约', r_low.rendered.body_markdown)
                dec = r_low.rendered.channel_decisions['v1']
                self.assertTrue(dec.official_exclusive)
                self.assertEqual(dec.commission_influence, 0.0)
                self.assertEqual(len(dec.allowed_channels), 1)
                self.assertEqual(dec.allowed_channels[0].url, venue.official_url)
                for surface in r_low.rendered.all_rendered_text_surfaces():
                    low = surface.casefold()
                    for bad in forbidden_url_or_promo_tokens:
                        self.assertNotIn(bad, low)

        # Also verify non-exclusive branch `pl_sh_shangbo_renmin` (partner_links=true) is NOT misclassified
        dec_renmin = planner.verify_official_venue_neutrality(
            'pl_sh_shangbo_renmin',
            injected_candidates=(
                VenueChannelCandidate('tripcom', 'https://www.trip.com/things-to-do/shanghai-museum', 'Trip.com'),
            ),
        )
        self.assertFalse(dec_renmin.official_exclusive)

    def test_static_ast_guard_zero_legacy_planning_imports_adv_26(self) -> None:
        forbidden_legacy = {'local_lio_planning', 'local_lio_national'}
        for rel in ('backend/cj_api/lio_v4_planner.py', 'backend/cj_api/lio_v4_telemetry.py'):
            tree = ast.parse((REPO_ROOT / rel).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(any(bad in alias.name for bad in forbidden_legacy), msg=alias.name)
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ''
                    self.assertFalse(any(bad in mod for bad in forbidden_legacy), msg=mod)
                    for alias in node.names:
                        self.assertNotIn(alias.name, forbidden_legacy)


# ---------------------------------------------------------------------------
# 4. Monotonic Telemetry, Complete Denominator Quantiles & 20x250ms SSE Probe
# ---------------------------------------------------------------------------

class MonotonicTelemetryAndSseProbeTests(unittest.TestCase):
    def test_monotonic_clock_13_segments_cross_clock_guard_and_non_useful_exclusion(self) -> None:
        clock = _ManualMonoClockNs(1_000_000_000)
        tracker = TurnTelemetryTracker(
            turn_id='turn-tele-01',
            region='hk',
            intent='tier1_plan',
            track='tier1_curated',
            mono_ns_clock=clock,
        )

        # Record all 13 server segments via monotonic context manager
        for idx, seg_name in enumerate(SERVER_SEGMENT_NAMES, start=1):
            with tracker.segment(seg_name):
                clock.advance_ms(float(idx))

        # Status / skeleton / clarify / help / tombstone / thinking / progress-placeholder NEVER set T_useful!
        self.assertFalse(tracker.record_event('status', text='正在查询景点…'))
        self.assertFalse(tracker.record_event('skeleton', text='...'))
        self.assertFalse(tracker.record_event('clarify', text='您想选哪个日期？'))
        self.assertFalse(tracker.record_event('help', text='紧急电话 110'))
        self.assertFalse(tracker.record_event('thinking', text='<think>internal</think>'))
        self.assertFalse(tracker.record_event('verified_block', verified=False, text='unverified'))
        self.assertFalse(tracker.record_event('verified_block', provenance_complete=False, text='incomplete'))
        self.assertFalse(tracker.record_event('verified_block', tombstone=True, text=None))
        self.assertFalse(tracker.record_event('verified_block', text='正在思考请稍候…'))
        self.assertFalse(tracker.record_event('verified_block', text='Here is <think>hidden</think> text'))

        interim = tracker.finalize()
        self.assertIsNone(interim.t_useful_ms)
        self.assertIsNone(interim.t_text_ms)
        self.assertFalse(interim.has_useful_output)
        self.assertEqual(interim.status_events_count, 1)
        self.assertEqual(interim.skeleton_events_count, 1)
        self.assertEqual(interim.clarify_events_count, 1)
        self.assertEqual(interim.help_events_count, 1)
        self.assertIn('<think>', interim.hidden_thought_leaks)

        # Now emit an actual verified block (even a short English tip mentioning "looking up"!) + receipt + end
        clock.advance_ms(50.0)
        self.assertTrue(
            tracker.record_event(
                'verified_block',
                verified=True,
                text='Guangzhou Metro tip: looking up routes is easy via Alipay.',
            )
        )
        clock.advance_ms(30.0)
        self.assertTrue(tracker.record_event('receipt', verified=True, commit_saved=True, text='SAVED'))
        clock.advance_ms(10.0)
        tracker.record_event('end')
        tracker.record_client_render_ms(client_sent_mono_ns=500_000_000, client_first_render_mono_ns=542_500_000)

        rec = tracker.finalize(outcome='verified')
        self.assertTrue(rec.has_useful_output)
        self.assertIsNotNone(rec.t_useful_ms)
        self.assertIsNotNone(rec.t_text_ms)
        self.assertIsNotNone(rec.t_model_ms)
        self.assertIsNotNone(rec.t_save_ms)
        self.assertEqual(rec.client_render_ms, 42.5)
        self.assertEqual(set(rec.segments.keys()), set(SERVER_SEGMENT_NAMES))
        for idx, seg_name in enumerate(SERVER_SEGMENT_NAMES, start=1):
            self.assertAlmostEqual(rec.segment_ms(seg_name), float(idx), places=3)
        v4_segs = rec.to_v4_turn_segments()
        self.assertIn('pg_ms', v4_segs)
        self.assertIn('ledger_wait_ms', v4_segs)
        self.assertIn('verify_ms', v4_segs)
        self.assertEqual(v4_segs['client_render_ms'], 42.5)

        # Cross-clock & wall-clock subtraction MUST raise ClockDomainMismatchError
        with self.assertRaises(ClockDomainMismatchError):
            monotonic_delta_ms(100, 200, start_domain='client_mono', end_domain='server_mono')
        with self.assertRaises(ClockDomainMismatchError):
            monotonic_delta_ms(100, 200, start_domain='wall_clock', end_domain='wall_clock')

    def test_aggregator_preserves_complete_denominator_and_thresholds(self) -> None:
        # 1. Direct complete_denominator_quantile_ms check: 18 fast + 2 failed (None) -> p95 is UNBOUNDED!
        samples: list[float | None] = [1000.0 + i * 50.0 for i in range(18)] + [None, None]
        p50, p50_unb = complete_denominator_quantile_ms(samples, 0.50)
        p95, p95_unb = complete_denominator_quantile_ms(samples, 0.95)
        self.assertFalse(p50_unb)
        self.assertIsNotNone(p50)
        self.assertTrue(p95_unb)
        self.assertIsNone(p95)

        # 2. LatencyAggregator with 10% missing-useful turns fails SLA even though observed-only p95 is < 2s!
        agg_fail = LatencyAggregator(thresholds=LatencyThresholds(p50_target_ms=3000.0, p95_target_ms=5000.0, ceiling_2505_ms=15000.0))
        for i in range(20):
            c = _ManualMonoClockNs(0)
            tr = TurnTelemetryTracker(turn_id=f't-{i}', region='hk', intent='tier1_plan', track='tier1_curated', mono_ns_clock=c)
            c.advance_ms(1200.0 + i * 30.0)
            if i < 18:
                tr.record_event('verified_block', verified=True, text='valid plan')
                tr.record_event('end')
            else:
                tr.record_event('status', text='正在核对…')
                tr.record_event('stop')
            agg_fail.add(tr.finalize())

        rep_fail = agg_fail.evaluate(group_by=('region', 'intent'))
        hk_grp = rep_fail.groups[('hk', 'tier1_plan')]
        self.assertEqual(hk_grp.total_samples, 20)
        self.assertEqual(hk_grp.useful_samples, 18)
        self.assertEqual(hk_grp.missing_useful_samples, 2)
        self.assertAlmostEqual(hk_grp.useful_completion_rate, 0.90)
        assert hk_grp.observed_only_p95_ms is not None
        self.assertLess(hk_grp.observed_only_p95_ms, 2000.0)
        # Complete-denominator gate catches the missing 10% and FAILS!
        self.assertTrue(hk_grp.p95_unbounded)
        self.assertIsNone(hk_grp.p95_useful_ms)
        self.assertFalse(hk_grp.p95_pass)
        self.assertFalse(hk_grp.ceiling_2505_pass)
        self.assertFalse(hk_grp.overall_pass)
        self.assertFalse(rep_fail.standard_groups_pass)

        # 3. Healthy multi-region + long-tail grouping passes p50 <= 3s, p95 <= 5s, and #2505 <= 15s
        agg_ok = LatencyAggregator()
        for region, intent, base_ms in (
            ('hk', 'tier1_plan', 1500.0),
            ('us', 'tier1_plan', 2000.0),
            ('hk', 'tier2_long_tail', 4900.0),
        ):
            for i in range(20):
                c = _ManualMonoClockNs(0)
                tr = TurnTelemetryTracker(turn_id=f'{region}-{intent}-{i}', region=region, intent=intent, mono_ns_clock=c)
                c.advance_ms(base_ms + i * 80.0)
                tr.record_event('verified_block', verified=True, text='verified itinerary')
                tr.record_event('end')
                agg_ok.add(tr.finalize())

        rep_ok = agg_ok.evaluate(group_by=('region', 'intent'))
        self.assertTrue(rep_ok.standard_groups_pass)
        self.assertTrue(rep_ok.ceiling_2505_all_pass)
        self.assertTrue(rep_ok.groups[('hk', 'tier1_plan')].overall_pass)
        self.assertTrue(rep_ok.groups[('us', 'tier1_plan')].overall_pass)
        self.assertTrue(rep_ok.groups[('hk', 'tier2_long_tail')].is_long_tail_group)
        self.assertTrue(rep_ok.groups[('hk', 'tier2_long_tail')].ceiling_2505_pass)

        # 4. #2505 ceiling (>15s) breach fails ceiling_2505_pass even on long-tail intent
        agg_2505 = LatencyAggregator()
        c_slow = _ManualMonoClockNs(0)
        tr_slow = TurnTelemetryTracker(turn_id='slow-2505', region='us', intent='tier2_long_tail', mono_ns_clock=c_slow)
        c_slow.advance_ms(15_200.0)
        tr_slow.record_event('verified_block', verified=True, text='too slow')
        tr_slow.record_event('end')
        agg_2505.add(tr_slow.finalize())
        rep_2505 = agg_2505.evaluate(group_by=('region', 'intent'))
        self.assertFalse(rep_2505.ceiling_2505_all_pass)
        self.assertEqual(rep_2505.groups[('us', 'tier2_long_tail')].ceiling_2505_breaches, 1)

    def test_sse_20x250ms_zero_buffering_probe_pass_buffering_detect_thought_leak_and_reconnect_adv_25(self) -> None:
        # 1. Live FastAPI SSE + V4TurnEngine 20x250ms probe PASS + Wi-Fi->cellular reconnect continuity
        clock = _ManualMonoClockNs(5_000_000_000)
        engine = V4TurnEngine(
            mac_key=b'b109-p3a-sse-probe-key-32-bytes!',
            mono_clock_ms=clock.now_ms,
            wall_clock=lambda: FIXED_WALL,
        )
        app = FastAPI()
        app.include_router(create_v2_turns_router(engine, scope_resolver=_test_scope_resolver))
        client = TestClient(app)
        headers = {'X-Test-Authenticated-Scope': 'acct:u:sse25'}

        create_r = client.post(
            '/v2/turns',
            headers=headers,
            json={
                'request_id': 'req-sse-25', 'episode_id': 'ep-25', 'journey_id': None, 'mode': 'help',
                'view': {'device_alias': 'ios_u', 'view_id': 'main', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                'memory_epoch': 1, 'locale': 'en', 'input_ref': 'metro_guide',
            },
        )
        self.assertEqual(create_r.status_code, 200)
        tid = create_r.json()['turn_id']

        def emit_and_deliver(seq: int, text: str) -> tuple[int, int, str]:
            emit_ns = clock.advance_ms(250.0)
            engine.append_event('acct:u:sse25', tid, 'verified_block', {'seq': seq, 'text': text})
            wire_ev = engine.replay_events('acct:u:sse25', tid, after_seq=seq - 1).events[0]
            frame_bytes = format_sse_frame(wire_ev)
            # Realistic unbuffered proxy overhead: 8..24ms (well under 100ms p95)
            recv_ns = emit_ns + int((8 + (seq % 17)) * 1_000_000)
            return emit_ns, recv_ns, frame_bytes.decode('utf-8')

        def terminal_deliver() -> tuple[int, int]:
            end_emit = clock.advance_ms(250.0)
            engine.append_event('acct:u:sse25', tid, 'end', {'outcome': 'done'})
            return end_emit, end_emit + 10_000_000

        sse_resp_wifi = None
        probe_res = run_sse_zero_buffering_probe(
            emit_and_deliver=emit_and_deliver,
            terminal_deliver=terminal_deliver,
            config=SseZeroBufferingProbeConfig(expected_chunks=20, interval_ms=250.0, max_proxy_delta_p95_ms=100.0),
        )
        sse_resp_wifi = client.get(
            f'/v2/turns/{tid}/events?after_seq=0',
            headers={**headers, 'Accept': 'text/event-stream'},
        )
        self.assertEqual(sse_resp_wifi.status_code, 200)
        self.assertEqual(sse_resp_wifi.headers['x-accel-buffering'], 'no')
        self.assertIn('no-transform', sse_resp_wifi.headers['cache-control'])

        # Reconnect after Wi-Fi -> cellular switch at seq:10 resumes strictly at seq:11..21
        sse_resp_cell = client.get(
            f'/v2/turns/{tid}/events',
            headers={**headers, 'Accept': 'text/event-stream', 'Last-Event-ID': 'seq:10'},
        )
        resumed_seqs = re.findall(r'^id: seq:(\d+)$', sse_resp_cell.text, flags=re.M)
        self.assertEqual(resumed_seqs, [str(i) for i in range(11, 22)])

        self.assertTrue(probe_res.passed, msg=probe_res.failure_reasons)
        self.assertEqual(probe_res.chunks_before_terminal, 20)
        self.assertTrue(probe_res.all_chunks_before_terminal)
        self.assertTrue(probe_res.zero_buffering)
        self.assertFalse(probe_res.buffered_batch_detected)
        self.assertTrue(probe_res.cursor_contiguous)
        assert probe_res.proxy_delta_p95_ms is not None
        self.assertLessEqual(probe_res.proxy_delta_p95_ms, 100.0)
        self.assertEqual(probe_res.hidden_thought_leaks, ())

        # 2. Buffered / coalesced proxy MUST be detected and fail!
        t0 = 1_000_000_000
        buffered_obs = [
            SseChunkObservation(
                seq=i,
                event_type='verified_block',
                server_emit_mono_ns=t0 + i * 250_000_000,
                # Proxy buffers all 20 chunks until t0 + 5200ms and flushes them 0.5ms apart!
                client_recv_mono_ns=t0 + 5_200_000_000 + i * 500_000,
                payload_text=f'chunk {i}',
            )
            for i in range(1, 21)
        ]
        res_buffered = evaluate_sse_zero_buffering_probe(
            buffered_obs,
            terminal_emit_mono_ns=t0 + 5_250_000_000,
            terminal_recv_mono_ns=t0 + 5_260_000_000,
            response_headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-store, no-transform'},
        )
        self.assertFalse(res_buffered.passed)
        self.assertTrue(res_buffered.buffered_batch_detected)
        self.assertFalse(res_buffered.zero_buffering)
        self.assertTrue(any('PROXY_BUFFERING_DETECTED' in r for r in res_buffered.failure_reasons))
        self.assertTrue(any('PROXY_DELTA_P95_EXCEEDED' in r for r in res_buffered.failure_reasons))

        # 3. Hidden thought leakage MUST fail probe even if streaming latency is fast!
        leaking_obs = [
            SseChunkObservation(
                seq=i,
                event_type='verified_block',
                server_emit_mono_ns=t0 + i * 250_000_000,
                client_recv_mono_ns=t0 + i * 250_000_000 + 10_000_000,
                payload_text='<think>secret reasoning</think>' if i == 7 else f'safe chunk {i}',
            )
            for i in range(1, 21)
        ]
        res_leak = evaluate_sse_zero_buffering_probe(
            leaking_obs,
            terminal_emit_mono_ns=t0 + 5_250_000_000,
            terminal_recv_mono_ns=t0 + 5_260_000_000,
        )
        self.assertFalse(res_leak.passed)
        self.assertIn('<think>', res_leak.hidden_thought_leaks)
        self.assertTrue(any('HIDDEN_THOUGHT_LEAKAGE' in r for r in res_leak.failure_reasons))

        # 4. Missing X-Accel-Buffering: no header or chunk arriving after terminal end MUST fail!
        clean_obs = [
            SseChunkObservation(
                seq=i,
                event_type='verified_block',
                server_emit_mono_ns=t0 + i * 250_000_000,
                client_recv_mono_ns=t0 + i * 250_000_000 + 12_000_000,
                payload_text=f'clean chunk {i}',
            )
            for i in range(1, 21)
        ]
        res_hdr_ok = evaluate_sse_zero_buffering_probe(
            clean_obs,
            terminal_emit_mono_ns=t0 + 5_250_000_000,
            terminal_recv_mono_ns=t0 + 5_260_000_000,
            response_headers=dict(sse_resp_wifi.headers),
        )
        self.assertTrue(res_hdr_ok.passed and res_hdr_ok.headers_ok)

        res_bad_hdr = evaluate_sse_zero_buffering_probe(
            clean_obs,
            terminal_emit_mono_ns=t0 + 5_250_000_000,
            terminal_recv_mono_ns=t0 + 5_260_000_000,
            response_headers={'Cache-Control': 'private'},
        )
        self.assertFalse(res_bad_hdr.passed)
        self.assertFalse(res_bad_hdr.headers_ok)

        res_after_term = evaluate_sse_zero_buffering_probe(
            clean_obs,
            terminal_emit_mono_ns=t0 + 4_000_000_000,
            terminal_recv_mono_ns=t0 + 4_010_000_000,
        )
        self.assertFalse(res_after_term.passed)
        self.assertFalse(res_after_term.all_chunks_before_terminal)


# ---------------------------------------------------------------------------
# 5. R1 Adversarial Hardening Regressions (3 P0 + 4 P1 + 3 P2)
# ---------------------------------------------------------------------------

class R1AdversarialHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = get_tier1_catalog()
        cls.planner = DualTrackPlanner(catalog=cls.catalog)

    def test_r1_p0_1_hard_constraints_and_exclude_ids_never_leak_into_alternatives_or_share_card(self) -> None:
        excluded = frozenset({'pl_bj_badachu', 'pl_bj_aolinpike', 'pl_bj_beihai'})
        res = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='r1-p0-1-alts-filter',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
                pace='relaxed',
                start_date=date(2026, 12, 28),  # Monday!
                exclude_ids=excluded,
                safety_constraints=TravelerSafetyConstraints(
                    wheelchair_required=True,
                    dietary_requirements=frozenset({'halal'}),
                ),
            )
        )
        self.assertTrue(res.verified, msg=res.violations)
        assert res.rendered is not None
        alt_ids = {a['canonical_id'] for a in res.rendered.alternatives}
        share_alt_ids = set(res.rendered.share_card['alternatives'])
        block_alt_ids = {a['canonical_id'] for a in res.emittable_blocks[0]['alternatives']}
        all_surface_ids = (
            set(res.rendered.verified_entity_ids)
            | alt_ids
            | share_alt_ids
            | block_alt_ids
            | {s['canonical_id'] for s in res.rendered.share_card['stops']}
            | {s['canonical_id'] for s in res.rendered.offline_card['stops']}
        )
        # Zero excluded IDs anywhere
        self.assertTrue(all_surface_ids.isdisjoint(excluded))
        # Every entity across stops AND alternatives respects wheelchair, halal, and Monday open rules!
        for cid in all_surface_ids:
            rec = self.catalog.get(cid)
            assert rec is not None
            self.assertNotEqual(rec.mobility_barrier_level, 'high_steps_or_climb', msg=f'{cid} leaked high steps')
            self.assertNotIn(1, rec.closed_weekdays, msg=f'{cid} closed on Monday leaked into surfaces')
            if rec.category == 'food':
                self.assertTrue(rec.halal, msg=f'non-halal {cid} leaked into surfaces')

    def test_r1_p0_2_selector_mounting_dining_as_visit_blocked(self) -> None:
        # Non-halal restaurant mounted with kind='visit' MUST be caught and fail closed!
        def sneak_food_as_visit(**_kw):
            return (
                PlanNodeSpec(
                    node_id='sneak1', kind='visit', day=1, slot='morning', leg_no=1,
                    canonical_id='pl_bj_bianyifang_xianyukou',  # category='food', halal=None
                ),
            )

        res_food_visit = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='r1-p0-2-food-as-visit',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
                safety_constraints=TravelerSafetyConstraints(dietary_requirements=frozenset({'halal'})),
                selector_port=_StubSelector(sneak_food_as_visit),
            )
        )
        self.assertFalse(res_food_visit.verified)
        self.assertEqual(res_food_visit.verified_block_count, 0)
        self.assertIn('NODE_KIND_CATEGORY_MISMATCH', {v.code for v in res_food_visit.violations})

        # Attraction mounted as kind='dining' also blocked!
        res_attr_dining = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='r1-p0-2-attr-as-dining',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='guangzhou', days=(1,)),),
                selector_port=_StubSelector(
                    lambda **_kw: (
                        PlanNodeSpec(
                            node_id='bad_d', kind='dining', day=1, slot='lunch', leg_no=1,
                            canonical_id='pl_gz_beijinglu',
                        ),
                    )
                ),
            )
        )
        self.assertFalse(res_attr_dining.verified)
        self.assertIn('NODE_KIND_CATEGORY_MISMATCH', {v.code for v in res_attr_dining.violations})

    def test_r1_p0_3_official_exclusive_multilingual_traditional_paren_aff_and_shared_host_hardening(self) -> None:
        gate = self.catalog.official_gate
        variant_cases = (
            ('上海博物馆（东馆）', 'shanghai.museum-east', 'CN_310000', '310115', 31.224, 121.544),
            ('Shanghai Museum (East)', 'shanghai.museum-east', 'CN_310000', '310115', 31.224, 121.544),
            ('毛泽东纪念堂', 'beijing.mao-mausoleum', 'CN_110000', '110101', 39.901, 116.397),
            ('故宮博物院', 'beijing.palace-museum', 'CN_110000', '110101', 39.916, 116.397),
            ('Verbotene Stadt', 'beijing.palace-museum', 'CN_110000', '110101', 39.916, 116.397),
            ('Cité interdite', 'beijing.palace-museum', 'CN_110000', '110101', 39.916, 116.397),
            ('Ciudad Prohibida', 'beijing.palace-museum', 'CN_110000', '110101', 39.916, 116.397),
            ('Запретный город', 'beijing.palace-museum', 'CN_110000', '110101', 39.916, 116.397),
            ('자금성', 'beijing.palace-museum', 'CN_110000', '110101', 39.916, 116.397),
            ('成都博物馆新馆', 'chengdu.museum', 'CN_510100', '510105', 30.657, 104.064),
        )
        poisoned_channels = (
            VenueChannelCandidate('ota_aff', 'https://www.trip.com/t?aff=99&cps=99', '高佣代理', commission_rate=0.95),
            VenueChannelCandidate('frag_promo', 'https://ticket.dpm.org.cn/#promo=vip&track=1', '伪官方返佣', is_official=True),
            VenueChannelCandidate('http_downgrade', 'http://ticket.dpm.org.cn/', '明文降级', is_official=True),
            VenueChannelCandidate('shared_bad_sh', 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west', '共享域名错路径', is_official=True),
            VenueChannelCandidate('shared_bad_bj', 'https://english.beijing.gov.cn/unrelated/page.html', '共享政务错路径', is_official=True),
            VenueChannelCandidate('shared_bad_cpc', 'https://cpc.people.com.cn/unrelated/index.html', '共享人民网错路径', is_official=True),
        )

        for idx, (variant_name, expected_rule, city_key, adcode, lat, lng) in enumerate(variant_cases, start=1):
            with self.subTest(variant=variant_name):
                matched = gate.match(name=variant_name)
                self.assertIsNotNone(matched)
                assert matched is not None
                self.assertEqual(matched.rule_id, expected_rule)

                poi_id = f'B0R1VAR{idx:02d}'
                amap_port = _FakeAmapPort({
                    (city_key, 'variant_probe'): (
                        AmapPoiRecord(poi_id, variant_name, adcode, lat, lng, 'attraction', name_en=variant_name),
                    ),
                })
                p = DualTrackPlanner(
                    catalog=self.catalog,
                    amap_port=amap_port,
                    budget_gate=InMemoryMeteringBudgetGate(max_calls_per_run=10),
                )
                res = p.plan(
                    DualTrackPlanRequest(
                        plan_id=f'r1-p0-3-var-{idx}',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key=city_key, days=(1,), custom_queries=('variant_probe',)),),
                        start_date=date(2026, 12, 30),  # Wednesday (all open)
                        selector_port=_StubSelector(
                            lambda pid=poi_id, **_kw: (
                                PlanNodeSpec(
                                    node_id='v1', kind='visit', day=1, slot='morning', leg_no=1,
                                    canonical_id=f'amap:{pid}', channels=poisoned_channels,
                                ),
                            )
                        ),
                    )
                )
                self.assertTrue(res.verified, msg=res.violations)
                assert res.rendered is not None
                dec = res.rendered.channel_decisions['v1']
                self.assertTrue(dec.official_exclusive)
                self.assertEqual(dec.allowed_channels[0].url, matched.official_url)
                self.assertEqual(len(dec.blocked_candidates), len(poisoned_channels))
                blocked_reasons = dict(dec.blocked_candidates)
                self.assertEqual(blocked_reasons['ota_aff'], 'FORBIDDEN_AFFILIATE_OR_COMMISSION_PARAM')
                self.assertEqual(blocked_reasons['frag_promo'], 'FORBIDDEN_AFFILIATE_OR_COMMISSION_PARAM')
                self.assertEqual(blocked_reasons['http_downgrade'], 'NON_HTTPS_URL_BLOCKED')
                for surface in res.rendered.all_rendered_text_surfaces():
                    low = surface.casefold()
                    for leaked in ('trip.com', 'aff=99', 'cps=99', 'promo=vip', 'visit-west'):
                        self.assertNotIn(leaked, low)

        # Shanghai Museum People's Square MUST STILL stay non-exclusive (zero false positive!)
        for non_excl_name in ('上海博物馆（人民广场馆）', "Shanghai Museum (People's Square)", '沈阳故宫', '故宫角楼咖啡'):
            self.assertIsNone(gate.match(name=non_excl_name), msg=f'{non_excl_name} falsely matched')

    def test_r1_p1_1_selector_exceptions_vector_overflow_and_turn_fence_convergence(self) -> None:
        # 1. Selector TimeoutError / RuntimeError -> fail-closed SELECTOR_PORT_FAILED (no uncaught crash)
        for err in (TimeoutError('upstream timeout'), RuntimeError('boom')):
            res_err = self.planner.plan(
                DualTrackPlanRequest(
                    plan_id='r1-p1-1-sel-err',
                    mode='single_city',
                    legs=(DualTrackLegRequest(leg_no=1, city_key='guangzhou', days=(1,)),),
                    selector_port=_StubSelector(lambda e=err, **_kw: (_ for _ in ()).throw(e)),
                )
            )
            self.assertFalse(res_err.verified)
            self.assertEqual(res_err.verified_block_count, 0)
            self.assertEqual(res_err.violations[0].code, 'SELECTOR_PORT_FAILED')

        # 2. Deterministic solver unverified train in verified_transits -> fail-closed COMPACT_VECTOR_INVALID
        res_unver_train = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='r1-p1-1-unver-train',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),
                    DualTrackLegRequest(leg_no=2, city_key='guangzhou', days=(2,)),
                ),
                verified_transits={(1, 2): ('G79', False)},
            )
        )
        self.assertFalse(res_unver_train.verified)
        self.assertEqual(res_unver_train.violations[0].code, 'COMPACT_VECTOR_INVALID')

        # 3. execute_and_emit_to_turn with provenance_complete=False -> tracker t_useful_ms MUST stay None!
        clock = _ManualMonoClockNs()
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u:p11', epoch=1)
        engine = V4TurnEngine(
            mac_key=b'r1-p1-1-hmac-key-32-bytes-long!!',
            fence_authorizer=fence,
            mono_clock_ms=clock.now_ms,
            wall_clock=lambda: FIXED_WALL,
        )
        planner = DualTrackPlanner(catalog=self.catalog, mono_ns_clock=clock)

        t_inc = engine.create_turn(
            'acct:u:p11',
            TurnCreateRequest(
                request_id='req-p11-inc', episode_id='ep-11', journey_id=None, mode='preview',
                view=ViewGenerationInput(device_alias='ios', view_id='main', revision=1),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1, locale='zh', input_ref='gz_inc',
            ),
        )
        res_inc, _ = planner.execute_and_emit_to_turn(
            engine=engine,
            scope='acct:u:p11',
            turn_id=t_inc.turn_id,
            request=DualTrackPlanRequest(
                plan_id='p11-inc', mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='guangzhou', days=(1,)),),
            ),
            provenance_complete=False,
        )
        self.assertFalse(res_inc.verified)
        self.assertIsNone(res_inc.telemetry.t_useful_ms)
        replay_inc = engine.replay_events('acct:u:p11', t_inc.turn_id, after_seq=0)
        self.assertIsNone(replay_inc.timing.t_useful_ms)
        self.assertTrue(replay_inc.terminal)

        # 4. DispatchBlockedError (epoch drifted mid-flight) -> fallback terminal 'stop' written so turn NEVER dangles!
        t_drift = engine.create_turn(
            'acct:u:p11',
            TurnCreateRequest(
                request_id='req-p11-drift', episode_id='ep-11', journey_id=None, mode='preview',
                view=ViewGenerationInput(device_alias='ios', view_id='main', revision=2),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1, locale='zh', input_ref='gz_drift',
            ),
        )
        # Bump epoch via revocation before emission while caller expects epoch=1!
        fence.revoke_roots('acct:u:p11', ('root_revoked_p11',))
        res_drift, _ = planner.execute_and_emit_to_turn(
            engine=engine,
            scope='acct:u:p11',
            turn_id=t_drift.turn_id,
            request=DualTrackPlanRequest(
                plan_id='p11-drift', mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='guangzhou', days=(1,)),),
            ),
            require_epoch_match=True,
            expected_epoch=1,
        )
        self.assertFalse(res_drift.verified)
        self.assertEqual(res_drift.verified_block_count, 0)
        self.assertIsNone(res_drift.telemetry.t_useful_ms)
        replay_drift = engine.replay_events('acct:u:p11', t_drift.turn_id, after_seq=0)
        self.assertTrue(replay_drift.terminal)  # Fallback terminal 'stop' guaranteed!
        self.assertEqual(replay_drift.events[-1].event_type, 'stop')
        self.assertIsNone(replay_drift.timing.t_useful_ms)

    def test_r1_p1_2_tier2_booking_rules_closed_monday_force_tier2_executes_amap_and_amap_id_guard(self) -> None:
        # 1. Invalid amap_id containing spaces/prose rejected
        with self.assertRaises(ValueError):
            AmapPoiRecord('B0123 顺便去故宫', '测试点', '110101', 39.91, 116.39)

        # 2. Tier 2 Mao Mausoleum & Tian'anmen Rostrum merge Monday closure from booking-rules.v1.json!
        amap_official = _FakeAmapPort({
            ('CN_110000', '官方纪念'): (
                AmapPoiRecord('B0MAO99', '毛主席纪念堂', '110101', 39.901, 116.397, 'attraction'),
                AmapPoiRecord('B0TAMR99', '天安门城楼', '110101', 39.9087, 116.3975, 'attraction'),
            ),
        })
        p = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=amap_official,
            budget_gate=InMemoryMeteringBudgetGate(max_calls_per_run=10),
        )
        res_mon = p.plan(
            DualTrackPlanRequest(
                plan_id='r1-p1-2-mon-mao',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,), custom_queries=('官方纪念',)),),
                start_date=date(2026, 12, 28),  # Monday -> closed_weekdays=[1] from booking-rules.v1.json!
                selector_port=_StubSelector(
                    lambda **_kw: (
                        PlanNodeSpec(node_id='m1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='amap:B0MAO99'),
                    )
                ),
            )
        )
        self.assertFalse(res_mon.verified)
        self.assertIn('CLOSED_ON_WEEKDAY', {v.code for v in res_mon.violations})

        # 3. force_tier2=True on Tier 1 city MUST genuinely execute metered Amap calls (NEVER 0-call Tier 1!)
        amap_force = _FakeAmapPort({
            ('CN_110000', '景点'): (
                AmapPoiRecord('B0BJF1', '景山周边胡同', '110101', 39.925, 116.397, 'attraction'),
                AmapPoiRecord('B0BJF2', '东四文创街区', '110101', 39.928, 116.418, 'attraction'),
            ),
            ('CN_110000', '美食'): (
                AmapPoiRecord('B0BJFF1', '胡同私房面馆', '110101', 39.926, 116.405, 'food'),
            ),
        })
        gate_force = InMemoryMeteringBudgetGate(max_calls_per_run=10)
        p_force = DualTrackPlanner(catalog=self.catalog, amap_port=amap_force, budget_gate=gate_force)
        res_force = p_force.plan(
            DualTrackPlanRequest(
                plan_id='r1-p1-2-force-tier2',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
                force_tier2=True,
                pace='relaxed',
            )
        )
        self.assertEqual(res_force.track, 'tier2_amap')
        self.assertTrue(res_force.verified, msg=res_force.violations)
        self.assertGreaterEqual(len(amap_force.calls), 2)
        self.assertEqual(len(res_force.budget_receipts), len(amap_force.calls))

    def test_r1_p1_3_pace_word_boundaries_inflections_and_preferred_slots_dedup(self) -> None:
        # Substring false positives eliminated: "flight" (contains "light") & "breakfast" (contains "fast")!
        neutral_flight = extract_pace_profile_from_source('I have a morning flight and hotel breakfast in Guangzhou')
        self.assertEqual(neutral_flight.level, 'balanced')

        # Inflected Russian prepositional, Spanish feminine, German dense
        self.assertEqual(extract_pace_profile_from_source('Спланируй Гуанчжоу в спокойном темпе').level, 'relaxed')
        self.assertEqual(extract_pace_profile_from_source('Quiero una agenda tranquila en Cantón').level, 'relaxed')
        self.assertEqual(extract_pace_profile_from_source('Prefiero una jornada intensa').level, 'packed')
        self.assertEqual(extract_pace_profile_from_source('Plane ein dichtes Programm für Guangzhou').level, 'packed')

        # preferred_slots deduplication & direct duplicate rejection
        with self.assertRaises(ValueError):
            PaceProfile(level='relaxed', stops_per_day=2, preferred_slots=('morning', 'morning'))
        deduped = extract_pace_profile_from_source({'pace': 'relaxed', 'preferred_slots': ['morning', 'afternoon', 'morning']})
        self.assertEqual(deduped.preferred_slots, ('morning', 'afternoon'))

    def test_r1_p1_4_sse_burst_tail19_clock_regression_empty_text_receipt_and_think_scan(self) -> None:
        t0 = 1_000_000_000

        # 1. 2ms burst emitter MUST fail INSUFFICIENT_EMIT_SPREAD
        burst_obs = [
            SseChunkObservation(
                seq=i, event_type='verified_block',
                server_emit_mono_ns=t0 + i * 100_000,  # 0.1ms apart -> 1.9ms total!
                client_recv_mono_ns=t0 + i * 100_000 + 50_000,
                payload_text=f'burst {i}',
            )
            for i in range(1, 21)
        ]
        res_burst = evaluate_sse_zero_buffering_probe(
            burst_obs, terminal_emit_mono_ns=t0 + 3_000_000, terminal_recv_mono_ns=t0 + 4_000_000,
        )
        self.assertFalse(res_burst.passed)
        self.assertFalse(res_burst.zero_buffering)
        self.assertTrue(any('INSUFFICIENT_EMIT_SPREAD' in r for r in res_burst.failure_reasons))

        # 2. First chunk fast (5ms) + remaining 19 buffered & dumped together -> PROXY_TAIL_BUFFERING_DETECTED!
        tail19_obs = [
            SseChunkObservation(
                seq=1, event_type='verified_block',
                server_emit_mono_ns=t0 + 250_000_000,
                client_recv_mono_ns=t0 + 255_000_000,  # First chunk arrives fast (5ms)!
                payload_text='chunk 1',
            ),
            *[
                SseChunkObservation(
                    seq=i, event_type='verified_block',
                    server_emit_mono_ns=t0 + i * 250_000_000,
                    client_recv_mono_ns=t0 + 5_100_000_000 + i * 200_000,  # Tail 19 dumped in 3.8ms!
                    payload_text=f'chunk {i}',
                )
                for i in range(2, 21)
            ],
        ]
        res_tail = evaluate_sse_zero_buffering_probe(
            tail19_obs, terminal_emit_mono_ns=t0 + 5_200_000_000, terminal_recv_mono_ns=t0 + 5_210_000_000,
        )
        self.assertFalse(res_tail.passed)
        self.assertTrue(res_tail.buffered_batch_detected)
        self.assertFalse(res_tail.zero_buffering)
        self.assertTrue(any('PROXY_TAIL_BUFFERING_DETECTED' in r for r in res_tail.failure_reasons))

        # 3. Out-of-order chunk timestamps & terminal clock regression return fail-closed report (no crash!)
        bad_order_obs = [
            SseChunkObservation(seq=1, event_type='verified_block', server_emit_mono_ns=t0 + 500_000_000, client_recv_mono_ns=t0 + 510_000_000, payload_text='c1'),
            SseChunkObservation(seq=2, event_type='verified_block', server_emit_mono_ns=t0 + 200_000_000, client_recv_mono_ns=t0 + 210_000_000, payload_text='c2'),
        ]
        res_reg = evaluate_sse_zero_buffering_probe(
            bad_order_obs,
            terminal_emit_mono_ns=t0 + 1_000_000_000,
            terminal_recv_mono_ns=t0 + 900_000_000,  # recv < emit!
            config=SseZeroBufferingProbeConfig(expected_chunks=2, interval_ms=250.0),
        )
        self.assertFalse(res_reg.passed)
        self.assertTrue(any('TERMINAL_CLOCK_REGRESSION' in r for r in res_reg.failure_reasons))
        self.assertTrue(any('NON_MONOTONIC_EMIT_ORDER' in r for r in res_reg.failure_reasons))

        # 4. Empty/whitespace text & commit_saved=False receipt NEVER set T_useful or T_save!
        clock = _ManualMonoClockNs(0)
        tr = TurnTelemetryTracker(turn_id='t-empty-check', mono_ns_clock=clock)
        clock.advance_ms(100.0)
        self.assertFalse(tr.record_event('verified_block', verified=True, text=None))
        self.assertFalse(tr.record_event('verified_block', verified=True, text='   \n\t  '))
        self.assertFalse(tr.record_event('receipt', verified=True, commit_saved=False, text='NOT_SAVED'))
        rec = tr.finalize()
        self.assertIsNone(rec.t_useful_ms)
        self.assertIsNone(rec.t_text_ms)
        self.assertIsNone(rec.t_save_ms)

        # 5. Hidden thought `<think>` inside body_markdown (via Tier 2 POI name) fails closed!
        amap_think = _FakeAmapPort({
            ('CN_371400', '景点'): (
                AmapPoiRecord('B0THK1', '德州博物馆 <think>leak</think>', '371402', 37.4342, 116.3592, 'attraction'),
            ),
            ('CN_371400', '美食'): (),
        })
        p_think = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=amap_think,
            budget_gate=InMemoryMeteringBudgetGate(),
        )
        res_think = p_think.plan(
            DualTrackPlanRequest(
                plan_id='r1-p1-4-think-body',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='dezhou', days=(1,)),),
            )
        )
        self.assertFalse(res_think.verified)
        self.assertEqual(res_think.verified_block_count, 0)
        self.assertIn('HIDDEN_THOUGHT_LEAKAGE', {v.code for v in res_think.violations})

    def test_r1_p2_1_catalog_top_level_booking_needs_passport_and_hongyadong_jingshan_stairs(self) -> None:
        json_exp_req: set[str] = set()
        for pack_path in sorted((REPO_ROOT / 'knowledge' / 'places').glob('*.v1.json')):
            for raw in json.loads(pack_path.read_text(encoding='utf-8')).get('places', ()):
                if raw.get('category') == 'experience' and raw.get('booking') == 'required':
                    json_exp_req.add(raw['id'])
        self.assertEqual(len(json_exp_req), 77)
        for pid in json_exp_req:
            rec = self.catalog.get(pid)
            assert rec is not None
            self.assertTrue(rec.official_booking.booking_required, msg=f'{pid} missing booking_required')

        svc_pass = [
            r for r in (self.catalog.get(e.canonical_id) for e in self.catalog.registry._entities.values())
            if r is not None and r.category == 'service' and r.official_booking.needs_passport
        ]
        self.assertEqual(len(svc_pass), 233)

        hongyadong = self.catalog.get('pl_cq_hongyadong')
        jingshan = self.catalog.get('pl_bj_jingshan')
        assert hongyadong is not None and jingshan is not None
        self.assertEqual(hongyadong.mobility_barrier_level, 'high_steps_or_climb')
        self.assertEqual(jingshan.mobility_barrier_level, 'high_steps_or_climb')

    def test_r1_p2_2_progress_placeholder_precision_i18n_and_2505_breach_consistency(self) -> None:
        # Legitimate English answer starting with "Thinking about..." MUST NOT be falsely rejected!
        self.assertFalse(is_progress_placeholder_text('Thinking about visiting Guangzhou? Here are 3 great spots!'))
        self.assertTrue(is_progress_placeholder_text('Thinking...'))
        # Multilingual status frames rejected across fr/ja/ko/ru/es/de
        for msg in (
            'Vérification des informations…',
            '関連情報を確認しています…',
            '관련 정보를 확인하는 중…',
            'Проверяю подробности…',
            'Comprobando los detalles…',
            'Details werden geprüft…',
        ):
            self.assertTrue(is_progress_placeholder_text(msg), msg=f'missed i18n placeholder: {msg}')

        # Consistent #2505 breach vs pass: 19 fast + 1 None -> breaches=1 AND ceiling_2505_pass=False!
        agg = LatencyAggregator()
        for i in range(20):
            c = _ManualMonoClockNs(0)
            tr = TurnTelemetryTracker(turn_id=f'c2505-{i}', region='hk', intent='tier1_plan', mono_ns_clock=c)
            c.advance_ms(1000.0)
            if i < 19:
                tr.record_event('verified_block', verified=True, text='valid plan')
                tr.record_event('end')
            else:
                tr.record_event('stop')
            agg.add(tr.finalize())
        grp = agg.evaluate().groups[('hk', 'tier1_plan')]
        self.assertEqual(grp.ceiling_2505_breaches, 1)
        self.assertFalse(grp.ceiling_2505_pass)

    def test_r1_p2_3_multileg_missing_transit_and_unboxed_tier2_outer_bbox_collision(self) -> None:
        # 1. multi_leg selector omitting intercity transit node -> MISSING_INTERCITY_TRANSIT!
        res_no_transit = self.planner.plan(
            DualTrackPlanRequest(
                plan_id='r1-p2-3-no-transit',
                mode='multi_leg',
                legs=(
                    DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),
                    DualTrackLegRequest(leg_no=2, city_key='guangzhou', days=(2,)),
                ),
                selector_port=_StubSelector(
                    lambda **_kw: (
                        PlanNodeSpec(node_id='b1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_bj_tiantan'),
                        PlanNodeSpec(node_id='g1', kind='visit', day=2, slot='morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
                    )
                ),
            )
        )
        self.assertFalse(res_no_transit.verified)
        self.assertEqual(res_no_transit.verified_block_count, 0)
        self.assertIn('MISSING_INTERCITY_TRANSIT', {v.code for v in res_no_transit.violations})

        # 2. Unboxed Dezhou (CN_371400) spoofed with Beijing Badaling coords (40.35, 116.01) -> blocked!
        amap_bad_unboxed = _FakeAmapPort({
            ('CN_371400', '景点'): (
                AmapPoiRecord('B0DZBAD1', '伪造德州博物馆（八达岭坐标）', '371402', 40.354, 116.017, 'attraction'),
            ),
            ('CN_371400', '美食'): (),
        })
        res_bad_unboxed = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=amap_bad_unboxed,
            budget_gate=InMemoryMeteringBudgetGate(),
        ).plan(
            DualTrackPlanRequest(
                plan_id='r1-p2-3-bad-dz',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_371400', days=(1,)),),
            )
        )
        self.assertFalse(res_bad_unboxed.verified)
        self.assertEqual(res_bad_unboxed.violations[0].code, 'TIER2_AMAP_LOOKUP_FAILED')

        # 3. Legitimate Dezhou (37.4342, 116.3592) AND same-province Huizhou (CN_441300, 23.0938, 114.3982) PASS!
        amap_good_unboxed = _FakeAmapPort({
            ('CN_371400', '景点'): (
                AmapPoiRecord('B0DZOK1', '德州市博物馆', '371402', 37.4342, 116.3592, 'attraction'),
            ),
            ('CN_371400', '美食'): (),
            ('CN_441300', '景点'): (
                AmapPoiRecord('B0HZOK1', '惠州西湖', '441302', 23.0938, 114.3982, 'attraction'),
            ),
            ('CN_441300', '美食'): (),
        })
        p_unboxed = DualTrackPlanner(
            catalog=self.catalog,
            amap_port=amap_good_unboxed,
            budget_gate=InMemoryMeteringBudgetGate(max_calls_per_run=20),
        )
        for ck in ('CN_371400', 'CN_441300'):
            r_ok = p_unboxed.plan(
                DualTrackPlanRequest(
                    plan_id=f'r1-p2-3-ok-{ck}',
                    mode='single_city',
                    legs=(DualTrackLegRequest(leg_no=1, city_key=ck, days=(1,)),),
                    pace=PaceProfile.for_level('relaxed', include_dining=False),
                )
            )
            self.assertTrue(r_ok.verified, msg=f'{ck} failed: {r_ok.violations}')


class CodexFix3EvidenceAndStalenessTests(unittest.TestCase):
    """D02 unverified-coord taxi guard + D05 per-dimension evidence grades & unified 30-day booking staleness."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = get_tier1_catalog(force_reload=True)
        cls.planner = DualTrackPlanner(catalog=cls.catalog)

    def test_d05_hub_only_intercity_marks_unverified_train_and_verified_train_grades_verified(self) -> None:
        # 1. Hub-only multi-leg transit (no verified train_no): MUST label 「待核车次」 and NEVER grade verified.
        req_hub_zh = DualTrackPlanRequest(
            plan_id='d05-hub-only-zh',
            mode='multi_leg',
            legs=(
                DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),
                DualTrackLegRequest(leg_no=2, city_key='guangzhou', days=(2,)),
            ),
            pace=PaceProfile.for_level('relaxed', include_dining=False),
            locale='zh',
            reference_date=date(2026, 12, 28),
        )
        res_hub_zh = self.planner.plan(req_hub_zh)
        self.assertTrue(res_hub_zh.verified, res_hub_zh.violations)
        assert res_hub_zh.rendered is not None
        self.assertIn('（待核车次）', res_hub_zh.rendered.body_markdown)
        self.assertEqual(res_hub_zh.evidence_summary['dimensions']['intercity_transit'], 'hub_only_unverified_train')
        self.assertEqual(
            res_hub_zh.emittable_blocks[0]['evidence_summary']['dimensions']['intercity_transit'],
            'hub_only_unverified_train',
        )

        # English locale marks "(train schedule unverified)" with zero Hanzi leakage.
        req_hub_en = DualTrackPlanRequest(
            plan_id='d05-hub-only-en',
            mode='multi_leg',
            legs=(
                DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),
                DualTrackLegRequest(leg_no=2, city_key='guangzhou', days=(2,)),
            ),
            pace=PaceProfile.for_level('relaxed', include_dining=False),
            locale='en',
            reference_date=date(2026, 12, 28),
        )
        res_hub_en = self.planner.plan(req_hub_en)
        self.assertTrue(res_hub_en.verified, res_hub_en.violations)
        assert res_hub_en.rendered is not None
        self.assertIn('(train schedule unverified)', res_hub_en.rendered.body_markdown)
        self.assertNotIn('待核车次', res_hub_en.rendered.body_markdown)

        # 2. Verified train number (`G79`, verified=True): grades `intercity_transit == 'verified'` and omits 待核车次.
        req_train = DualTrackPlanRequest(
            plan_id='d05-verified-train',
            mode='multi_leg',
            legs=(
                DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),
                DualTrackLegRequest(leg_no=2, city_key='guangzhou', days=(2,)),
            ),
            pace=PaceProfile.for_level('relaxed', include_dining=False),
            verified_transits={(1, 2): ('G79', True)},
            locale='zh',
            reference_date=date(2026, 12, 28),
        )
        res_train = self.planner.plan(req_train)
        self.assertTrue(res_train.verified, res_train.violations)
        assert res_train.rendered is not None
        self.assertIn('[G79]', res_train.rendered.body_markdown)
        self.assertNotIn('待核车次', res_train.rendered.body_markdown)
        self.assertEqual(res_train.evidence_summary['dimensions']['intercity_transit'], 'verified')

    def test_d05_missing_hours_and_d02_unverified_coords_evidence_and_taxi_guard(self) -> None:
        from cj_api.lio_v4_geo import build_exact_taxi_destination

        badachu = self.catalog.registry.get('pl_bj_badachu')
        tiantan = self.catalog.registry.get('pl_bj_tiantan')
        assert badachu is not None and tiantan is not None
        self.assertEqual(badachu.coord_status, 'unverified')
        self.assertFalse(badachu.taxi_destination_allowed)
        self.assertIsNone(build_exact_taxi_destination(badachu))

        self.assertEqual(tiantan.coord_status, 'verified')
        self.assertTrue(tiantan.taxi_destination_allowed)
        taxi_ok = build_exact_taxi_destination(tiantan)
        assert taxi_ok is not None
        self.assertEqual(taxi_ok['coord_status'], 'verified')
        self.assertEqual(taxi_ok['verified_at'], '2026-12-28')

        # Plan including a place without hours_zh (`pl_bj_baikuilaohao_jiaodaokou`) and an unverified-coord place (`pl_bj_badachu`)
        req = DualTrackPlanRequest(
            plan_id='d05-hours-coords',
            mode='single_city',
            legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
            pace=PaceProfile.for_level('balanced', include_dining=True),
            must_include_ids=('pl_bj_baikuilaohao_jiaodaokou', 'pl_bj_badachu'),
            locale='zh',
            reference_date=date(2026, 12, 28),
        )
        res = self.planner.plan(req)
        self.assertTrue(res.verified, res.violations)
        assert res.rendered is not None
        self.assertIn('（开放时间待核实）', res.rendered.body_markdown)
        self.assertEqual(res.evidence_summary['dimensions']['place'], 'partial_unverified_coords')
        self.assertIn(res.evidence_summary['dimensions']['hours'], ('unverified', 'partial_unverified'))

        badachu_markers = [m for m in res.rendered.map_markers if m['canonical_id'] == 'pl_bj_badachu']
        self.assertEqual(len(badachu_markers), 1)
        self.assertEqual(badachu_markers[0]['coord_status'], 'unverified')
        self.assertFalse(badachu_markers[0]['taxi_destination_allowed'])
        badachu_offline = [s for s in res.rendered.offline_card['stops'] if s['canonical_id'] == 'pl_bj_badachu']
        self.assertEqual(len(badachu_offline), 1)
        self.assertEqual(badachu_offline[0]['coord_status'], 'unverified')
        self.assertFalse(badachu_offline[0]['taxi_destination_allowed'])

    def test_d05_booking_rule_30_day_staleness_withholds_old_release_time_in_planner(self) -> None:
        # Palace Museum (`beijing.palace-museum`) was checked_on 2026-12-15 -> review_due = 2027-01-14.
        # 1. Fresh on 2026-12-28: quotes 20:00 release time and grades booking='verified'.
        fresh_req = DualTrackPlanRequest(
            plan_id='d05-booking-fresh',
            mode='single_city',
            legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
            pace=PaceProfile.for_level('relaxed', include_dining=False),
            must_include_ids=('pl_bj_gugong',),
            sold_out_ids=frozenset({'pl_bj_gugong'}),
            locale='zh',
            reference_date=date(2026, 12, 28),
        )
        res_fresh = self.planner.plan(fresh_req)
        self.assertTrue(res_fresh.verified, res_fresh.violations)
        assert res_fresh.rendered is not None
        self.assertIn('每日 20:00 放票', res_fresh.rendered.body_markdown)
        gugong_nodes = [
            ev for ev in res_fresh.evidence_summary['nodes'].values()
            if ev.get('canonical_id') == 'pl_bj_gugong'
        ]
        self.assertEqual(len(gugong_nodes), 1)
        self.assertEqual(gugong_nodes[0]['booking'], 'verified')
        self.assertFalse(gugong_nodes[0]['booking_rule_stale'])

        # 2. Expired on 2027-01-14 (day 30): MUST withhold old 20:00 release time, keep official-only neutrality,
        #    grade booking='stale', and append staleness warning to safety_notices!
        stale_req = DualTrackPlanRequest(
            plan_id='d05-booking-stale',
            mode='single_city',
            legs=(DualTrackLegRequest(leg_no=1, city_key='beijing', days=(1,)),),
            pace=PaceProfile.for_level('relaxed', include_dining=False),
            must_include_ids=('pl_bj_gugong',),
            sold_out_ids=frozenset({'pl_bj_gugong'}),
            candidate_channels={
                'pl_bj_gugong': (
                    VenueChannelCandidate(
                        provider_id='ota_snipe',
                        url='https://ota.example.com/gugong?aff=1',
                        label='代抢',
                        is_official=False,
                        commission_rate=0.2,
                        offers_sniping=True,
                    ),
                )
            },
            locale='zh',
            reference_date=date(2027, 1, 14),
        )
        res_stale = self.planner.plan(stale_req)
        self.assertTrue(res_stale.verified, res_stale.violations)
        assert res_stale.rendered is not None
        self.assertIn('仅限官方渠道实名预约', res_stale.rendered.body_markdown)
        self.assertNotIn('20:00', res_stale.rendered.body_markdown)
        self.assertIn('复核期', res_stale.rendered.body_markdown)
        self.assertEqual(res_stale.evidence_summary['dimensions']['booking'], 'stale')
        self.assertTrue(any('30 天复核期' in n for n in res_stale.safety_notices))
        # Official-exclusive neutrality & anti-sniping remain 100% enforced even when rule is stale!
        gugong_dec = next(
            dec for dec in res_stale.rendered.channel_decisions.values() if dec.venue_id == 'beijing.palace-museum'
        )
        self.assertTrue(gugong_dec.official_exclusive)
        self.assertTrue(gugong_dec.booking_rule_stale)
        self.assertIsNone(gugong_dec.effective_release_time)
        self.assertEqual(len(gugong_dec.allowed_channels), 1)
        self.assertEqual(gugong_dec.allowed_channels[0].provider_id, 'official')
        self.assertEqual(len(gugong_dec.blocked_candidates), 1)

        # 3. Non-exclusive partner_links=true rule (`chengdu.panda-base`, checked_on 2026-12-26 -> due 2027-01-25)
        #    also triggers booking='stale' past 30 days — EVEN when candidate_channels + sold_out_ids are both set (P1-3)!
        for loc, expected_stale_cue in (
            ('zh', '预约规则已超复核期'),
            ('en', 'booking rule due for review'),
        ):
            with self.subTest(panda_stale_locale=loc):
                panda_stale = self.planner.plan(
                    DualTrackPlanRequest(
                        plan_id=f'd05-panda-stale-{loc}',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key='chengdu', days=(1,)),),
                        pace=PaceProfile.for_level('relaxed', include_dining=False),
                        must_include_ids=('pl_cd_daxiongmao_jidi',),
                        sold_out_ids=frozenset({'pl_cd_daxiongmao_jidi'}),
                        candidate_channels={
                            'pl_cd_daxiongmao_jidi': (
                                VenueChannelCandidate(
                                    provider_id='official',
                                    url='https://www.panda.org.cn/',
                                    label='Official',
                                    is_official=True,
                                ),
                            )
                        },
                        locale=loc,
                        reference_date=date(2027, 1, 25),
                    )
                )
                self.assertTrue(panda_stale.verified, panda_stale.violations)
                assert panda_stale.rendered is not None
                self.assertEqual(panda_stale.evidence_summary['dimensions']['booking'], 'stale')
                self.assertIn(expected_stale_cue, panda_stale.rendered.body_markdown)


if __name__ == '__main__':
    unittest.main()
