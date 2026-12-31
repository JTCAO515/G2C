"""Unit & HTTP integration tests for Build 109 `lio_v4_geo` and `lio_v4_turns` (Phase 1-C).

Written as `unittest.TestCase` classes so BOTH `pytest` and CI's `python -m unittest discover`
in `scripts/test.py` execute every single test — including all R1 adversarial hardening regressions
(3 P0 + 6 P1 + 3 P2).
"""
from __future__ import annotations

import asyncio
from datetime import datetime
import math
import threading
import time
import unittest
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import httpx
from pydantic import ValidationError

from cj_api.lio_v4_geo import (
    CanonicalGeoRegistry,
    OfficialExclusiveNeutralityGate,
    PlanLegSpec,
    PlanNodeSpec,
    PlanProjectionRequest,
    SUPPORTED_LOCALES,
    Tier2AmapPoiInput,
    VenueChannelCandidate,
    derive_admin_parent_chain,
    render_verified_plan,
    validate_plan_projection,
)
from cj_api.lio_v4_turns import (
    CursorExpiredError,
    CursorStreamReconciler,
    DispatchBlockedError,
    DispatchPermitCoordinator,
    FocusLegInput,
    FocusRefsInput,
    FocusRevisionConflictError,
    InMemoryFenceAuthorizer,
    PermitReentrancyError,
    PermitTimeoutError,
    RequestIdConflictError,
    TerminalStateViolationError,
    TurnAccessDeniedError,
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
    compute_request_mac,
    create_v2_turns_router,
)


class _ManualClock:
    def __init__(self, start_ms: float = 1000.0) -> None:
        self.now_ms = start_ms

    def __call__(self) -> float:
        return self.now_ms

    def advance(self, delta_ms: float) -> float:
        self.now_ms += delta_ms
        return self.now_ms


def _make_turn_req(**overrides) -> TurnCreateRequest:
    base = dict(
        request_id='req-001',
        episode_id='ep-001',
        journey_id='J1',
        mode='preview',
        view=ViewGenerationInput(device_alias='ios_main', view_id='lio_home', revision=1),
        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
        focus_refs=FocusRefsInput(subject='pl_gz_beijinglu', pace='relaxed'),
        memory_epoch=None,
        locale='zh',
        input_ref='msg_001',
    )
    base.update(overrides)
    return TurnCreateRequest(**base)


def _test_only_scope_resolver(request: Request) -> str | None:
    """Explicit test-only resolver mimicking trusted upstream auth middleware."""
    return request.headers.get('X-Test-Authenticated-Scope')


class LioV4GeoProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.geo_registry = CanonicalGeoRegistry.load_default()
        cls.official_gate = OfficialExclusiveNeutralityGate.load_default(registry=cls.geo_registry)

    def test_registry_loads_all_100_city_packs_and_2525_curated_places(self) -> None:
        # 125 city JSON packs map to 123 distinct GB/T 2260 prefecture city_keys
        # (dujiangyan -> Chengdu CN_510100, yangshuo -> Guilin CN_450300).
        self.assertEqual(len(self.geo_registry.city_keys), 123)
        self.assertGreaterEqual(self.geo_registry.entity_count, 3488)
        for excluded_id in (
            'pl_zjj_furong_town_link',
            'pl_dl_xizhou_ancient_town',
            'pl_bs_cbs_north_slope',
            'pl_hk_tim_ho_wan_sham_shui_po',
            'pl_djy_irrigation_system',
            'pl_djy_guanxian_ancient_town',
            'pl_ys_yulong_bamboo_rafting',
            'pl_ls_gonggar_airport',
            'pl_py_jings_residence',
        ):
            self.assertIsNone(self.geo_registry.get(excluded_id), excluded_id)
        self.assertTrue(self.geo_registry.geo_version.startswith('g2c-places.1+'))
        for city_key in self.geo_registry.city_keys:
            places = self.geo_registry.by_city(city_key)
            self.assertGreater(len(places), 0)
            for ent in places:
                self.assertTrue(ent.belongs_to_city(city_key))
                self.assertIn(city_key, ent.admin_parent_chain)
                self.assertTrue(self.geo_registry.coords_within_city_box(city_key, ent.lat, ent.lng))

    def test_admin_parent_chain_derivation_and_invalid_adcode_rejection_p1_1(self) -> None:
        ck_gz, chain_gz = derive_admin_parent_chain('440104')  # 广州市越秀区
        self.assertEqual(ck_gz, 'CN_440100')
        self.assertEqual(chain_gz, ('CN', 'CN_440000', 'CN_440100', 'CN_440104'))

        ck_bj, chain_bj = derive_admin_parent_chain('110101')  # 北京市东城区
        self.assertEqual(ck_bj, 'CN_110000')
        self.assertEqual(chain_bj, ('CN', 'CN_110000', 'CN_110101'))

        ck_zjj, chain_zjj = derive_admin_parent_chain('430802')  # 张家界市永定区
        self.assertEqual(ck_zjj, 'CN_430800')
        self.assertEqual(chain_zjj, ('CN', 'CN_430000', 'CN_430800', 'CN_430802'))

        # P1-1: reject non-6-digit, invalid province prefixes, and non-municipality XX0000/XX00ZZ
        for bad_adcode in ('4401', '000000', '999999', '990101', '440000', '440001', '320000'):
            with self.subTest(bad_adcode=bad_adcode):
                with self.assertRaises(ValueError):
                    derive_admin_parent_chain(bad_adcode)

    def test_zero_string_blacklist_homonyms_beijing_road_and_guangzhou_road(self) -> None:
        bj_road_gz = self.geo_registry.get('pl_gz_beijinglu')
        assert bj_road_gz is not None
        self.assertEqual(bj_road_gz.name_zh, '北京路步行街')
        self.assertEqual(bj_road_gz.adcode, '440104')
        self.assertTrue(bj_road_gz.belongs_to_city('CN_440100'))
        self.assertFalse(bj_road_gz.belongs_to_city('CN_110000'))

        gugong = self.geo_registry.get('pl_bj_gugong')
        assert gugong is not None
        self.assertEqual(gugong.adcode, '110101')
        self.assertTrue(gugong.belongs_to_city('CN_110000'))
        self.assertFalse(gugong.belongs_to_city('CN_440100'))

        nj_gz_road = self.geo_registry.get('pl_nj_avantgarde_wutaishan')
        assert nj_gz_road is not None
        self.assertIn('广州路', nj_gz_road.address_zh or '')
        self.assertTrue(nj_gz_road.belongs_to_city('CN_320100'))
        self.assertFalse(nj_gz_road.belongs_to_city('CN_440100'))

        km_bj_road = self.geo_registry.get('pl_km_kunming_railway')
        assert km_bj_road is not None
        self.assertIn('北京路', km_bj_road.address_zh or '')
        self.assertTrue(km_bj_road.belongs_to_city('CN_530100'))
        self.assertFalse(km_bj_road.belongs_to_city('CN_110000'))

        scoped = self.geo_registry.with_tier2_amap_pois([
            Tier2AmapPoiInput(
                amap_id='B0TESTGZST01',
                name_zh='广州街',
                name_en='Guangzhou Street (Nanjing)',
                adcode='320106',
                district_zh='鼓楼区',
                lat=32.055,
                lng=118.775,
            )
        ])
        self.assertIsNone(self.geo_registry.get('amap:B0TESTGZST01'))
        gz_street_nj = scoped.get('amap:B0TESTGZST01')
        assert gz_street_nj is not None
        self.assertTrue(gz_street_nj.belongs_to_city('CN_320100'))
        self.assertFalse(gz_street_nj.belongs_to_city('CN_440100'))

        ok_plan = PlanProjectionRequest(
            plan_id='plan-gz-homonym-ok',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),
            ),
        )
        res_ok = validate_plan_projection(ok_plan, scoped, official_gate=self.official_gate)
        self.assertTrue(res_ok.verified)
        assert res_ok.rendered is not None
        self.assertIn('北京路步行街', res_ok.rendered.body_markdown)

        bad_plan = PlanProjectionRequest(
            plan_id='plan-gz-foreign-gz-street',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='amap:B0TESTGZST01'),
            ),
        )
        res_bad = validate_plan_projection(bad_plan, scoped, official_gate=self.official_gate)
        self.assertFalse(res_bad.verified)
        self.assertEqual(res_bad.verified_block_count, 0)
        self.assertIsNone(res_bad.rendered)
        self.assertEqual(res_bad.violations[0].code, 'ADMIN_PARENT_CHAIN_MISMATCH')

    def test_batch1_generic_hosts_and_independent_museums_not_false_positive_p0_3_p1_2(self) -> None:
        # P0-3: none of the 8 shared gov/news domains leak into bare exclusive_hosts.
        leaked_hosts = {
            'gz.gov.cn', 'zschina.nanjing.gov.cn', 'xinhuanet.com', 'xhby.net',
            'hznews.hangzhou.com.cn', 'ctnews.com.cn', 'cq.cnr.cn', 'cnr.cn', 'm.tibetcti.com', 'tibetcti.com',
        }
        for venue in self.official_gate.venues:
            self.assertTrue(
                venue.exclusive_hosts.isdisjoint(leaked_hosts),
                msg=f'{venue.rule_id} leaked generic host(s): {venue.exclusive_hosts & leaked_hosts}',
            )

        # Unrelated Guangzhou & Nanjing places on gz.gov.cn / zschina.nanjing.gov.cn stay non-exclusive.
        for pid in (
            'pl_gz_guangzhounan',
            'pl_gz_guangdong_meishuguan',
            'pl_nj_service_25c781130f93',
            'pl_nj_service_6eb82cb5dc4b',
            'pl_nj_nanjing_gushengwu',
            'pl_su_suzhou_bowuguan_xi',
        ):
            ent = self.geo_registry.get(pid)
            assert ent is not None, f'missing {pid}'
            matched = self.official_gate.match(
                canonical_id=ent.canonical_id,
                names=(ent.name_zh, ent.name_en, *ent.aliases),
                destination_url=ent.official_url,
            )
            self.assertIsNone(matched, msg=f'False-positive official-exclusive match for {pid}: {matched}')

        # Unrelated paths on all 8 shared/news hosts do not trigger false positives.
        for unrelated_url in (
            'https://www.gz.gov.cn/zwgk/unrelated.html',
            'https://wglj.gz.gov.cn/xxgk/qt/unrelated.html',
            'https://zschina.nanjing.gov.cn/lyzx/202604/t20260430_5833519.html',
            'https://www.xinhuanet.com/travel/unrelated.htm',
            'https://www.xhby.net/content/unrelated.html',
            'https://hznews.hangzhou.com.cn/chengshi/unrelated.htm',
            'https://www.ctnews.com.cn/dongtai/unrelated.html',
            'https://cq.cnr.cn/unrelated.shtml',
            'https://m.tibetcti.com/unrelated',
            'https://wlt.xizang.gov.cn/unrelated.html',
            'https://www.cq.gov.cn/unrelated.html',
            'https://news.xmnn.cn/unrelated.html',
        ):
            self.assertIsNone(
                self.official_gate.match(destination_url=unrelated_url),
                msg=f'Unrelated URL falsely matched official-exclusive gate: {unrelated_url}',
            )

        # Exact official-exclusive paths on those shared/news hosts DO still match.
        for exact_rule_id, exact_url in (
            ('suzhou.suzhou-museum-main', 'https://www.szmuseum.com/News/Index/OpenGuide'),
            ('hangzhou.lingyin-feilaifeng', 'https://www.hzzx.gov.cn/cshz/content/2025-11/20/content_9127903.htm'),
            ('lhasa.potala-palace', 'https://www.xizang.gov.cn/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html'),
            ('beijing.lama-temple', 'https://english.beijing.gov.cn/latest/news/202201/t20220106_2584077.html'),
            ('lijiang.jade-dragon-snow-mountain-cableway', 'https://www.lijiang.cn/news/travel/article/180993.html'),
            ('guangzhou.guangdong-museum', 'https://www.gz.gov.cn/zwgk/zdly/shgysyjs/ggwhty/ggwh/content/post_9864493.html'),
            ('nanjing.sun-yat-sen-mausoleum', 'https://zschina.nanjing.gov.cn/zszx/dtxx/202506/t20250626_5593899.html'),
        ):
            matched = self.official_gate.match(destination_url=exact_url)
            self.assertIsNotNone(matched, msg=f'Missed exact shared-host URL for {exact_rule_id}')
            assert matched is not None
            self.assertEqual(matched.rule_id, exact_rule_id)

    def test_official_exclusive_gate_fails_closed_on_adr0018_official_only_mismatch(self) -> None:
        import copy
        import json
        import tempfile
        from pathlib import Path
        from cj_api.lio_v4_geo import BOOKING_RULES_PATH

        base = json.loads(BOOKING_RULES_PATH.read_text(encoding='utf-8'))
        cases = [
            ('both_true', lambda r: r.update(partner_links=True, official_only=True)),
            ('both_false', lambda r: r.update(partner_links=False, official_only=False)),
            ('missing_official_only', lambda r: r.pop('official_only', None)),
            ('non_bool_official_only', lambda r: r.update(official_only='true')),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for label, mutate in cases:
                with self.subTest(case=label):
                    bad = copy.deepcopy(base)
                    mutate(bad['rules'][0])
                    p = Path(tmp) / f'{label}.json'
                    p.write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        OfficialExclusiveNeutralityGate.load_default(booking_rules_path=p)

    def test_tier2_amap_whitelist_hardening_coords_unboxed_collision_and_name_p1_1(self) -> None:
        # Legitimate boxed Tier 2 (Zhangjiajie) + unboxed Tier 2 (Wuhan & Foshan) succeed
        scoped = self.geo_registry.with_tier2_amap_pois([
            Tier2AmapPoiInput(
                amap_id='B02DB00001', name_zh='天门山国家森林公园', name_en='Tianmen Mountain',
                adcode='430802', district_zh='永定区', lat=29.0512, lng=110.4789,
            ),
            Tier2AmapPoiInput(
                amap_id='B0WUHAN001', name_zh='黄鹤楼', name_en='Yellow Crane Tower',
                adcode='420106', district_zh='武昌区', lat=30.5446, lng=114.3025,
            ),
            Tier2AmapPoiInput(
                amap_id='B0FOSHAN01', name_zh='佛山祖庙', name_en='Foshan Ancestral Temple',
                adcode='440604', district_zh='禅城区', lat=23.0215, lng=113.1214,
            ),
        ])
        self.assertIsNotNone(scoped.get('amap:B02DB00001'))
        self.assertIsNotNone(scoped.get('amap:B0WUHAN001'))
        self.assertIsNotNone(scoped.get('amap:B0FOSHAN01'))

        # P1-1: Reject missing/bool/NaN/inf coords, empty name_zh, out-of-China, boxed mismatch, & unboxed core collision
        bad_pois = [
            Tier2AmapPoiInput(amap_id='B1', name_zh='缺失坐标', adcode='440104', lat=None, lng=None),  # type: ignore[arg-type]
            Tier2AmapPoiInput(amap_id='B2', name_zh='布尔坐标', adcode='440104', lat=True, lng=113.26),  # type: ignore[arg-type]
            Tier2AmapPoiInput(amap_id='B3', name_zh='NaN坐标', adcode='440104', lat=math.nan, lng=113.26),
            Tier2AmapPoiInput(amap_id='B4', name_zh='Inf坐标', adcode='440104', lat=math.inf, lng=113.26),
            Tier2AmapPoiInput(amap_id='B5', name_zh='   ', adcode='440104', lat=23.12, lng=113.26),
            Tier2AmapPoiInput(amap_id='B6', name_zh='海外坐标', adcode='420106', lat=35.68, lng=139.69),  # Tokyo
            Tier2AmapPoiInput(amap_id='B7', name_zh='广州盒外北京点', adcode='440104', lat=39.9163, lng=116.3971),
            Tier2AmapPoiInput(amap_id='B8', name_zh='无盒武汉撞北京核心', adcode='420106', lat=39.9163, lng=116.3971),
            Tier2AmapPoiInput(amap_id='B9', name_zh='无盒佛山撞广州核心', adcode='440604', lat=23.1065, lng=113.3245),
        ]
        for bad in bad_pois:
            with self.subTest(bad_id=bad.amap_id):
                with self.assertRaises(ValueError):
                    self.geo_registry.with_tier2_amap_pois([bad])

    def test_single_source_render_blocks_free_text_smuggling_via_slot_pace_train_no_p0_2(self) -> None:
        bj_hub = next(e.canonical_id for e in self.geo_registry.by_city('CN_110000', category='hub'))
        gz_hub = next(e.canonical_id for e in self.geo_registry.by_city('CN_440100', category='hub'))

        # 1. Smuggling via node.slot
        slot_smuggle = PlanProjectionRequest(
            plan_id='smuggle-slot',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(
                    node_id='n1', kind='visit', day=1, slot='morning 顺便去故宫博物院',
                    leg_no=1, canonical_id='pl_gz_beijinglu',
                ),
            ),
        )
        r_slot = validate_plan_projection(slot_smuggle, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(r_slot.verified)
        self.assertEqual(r_slot.verified_block_count, 0)
        self.assertIsNone(r_slot.rendered)
        self.assertEqual(r_slot.violations[0].code, 'INVALID_SLOT_ENUM')

        # 2. Smuggling via proposal.pace
        pace_smuggle = PlanProjectionRequest(
            plan_id='smuggle-pace',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),
            ),
            pace='relaxed 但下午去北京天坛公园',
        )
        r_pace = validate_plan_projection(pace_smuggle, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(r_pace.verified)
        self.assertIsNone(r_pace.rendered)
        self.assertEqual(r_pace.violations[0].code, 'INVALID_PACE_ENUM')

        # 3. Smuggling via node.train_no (even when train_evidence_verified=True!)
        train_smuggle = PlanProjectionRequest(
            plan_id='smuggle-train',
            mode='multi_leg',
            legs=(
                PlanLegSpec(leg_no=1, city_key='CN_110000', days=(1,)),
                PlanLegSpec(leg_no=2, city_key='CN_440100', days=(2,)),
            ),
            nodes=(
                PlanNodeSpec(
                    node_id='t1', kind='transit', day=1, slot='intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                    train_no='G79 顺路逛故宫', train_evidence_verified=True,
                ),
            ),
        )
        r_train = validate_plan_projection(train_smuggle, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(r_train.verified)
        self.assertIsNone(r_train.rendered)
        self.assertEqual(r_train.violations[0].code, 'INVALID_TRAIN_NO_FORMAT')

        # 4. Smuggling via node_id / plan_id in compare panel also blocked
        id_smuggle = PlanProjectionRequest(
            plan_id='plan-ok',
            mode='compare',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(
                    node_id='cmp 去北京故宫博物院', kind='compare', day=1, slot='compare',
                    compare_city_keys=('CN_440100',),
                ),
            ),
        )
        r_id = validate_plan_projection(id_smuggle, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(r_id.verified)
        self.assertEqual(r_id.violations[0].code, 'INVALID_NODE_ID_FORMAT')

        # 5. Defense-in-depth: direct call to render_verified_plan also rejects invalid pace/slot
        ent = self.geo_registry.get('pl_gz_beijinglu')
        assert ent is not None
        with self.assertRaises(ValueError):
            render_verified_plan(pace_smuggle, [(pace_smuggle.nodes[0], (ent,))], self.geo_registry, {})
        with self.assertRaises(ValueError):
            render_verified_plan(slot_smuggle, [(slot_smuggle.nodes[0], (ent,))], self.geo_registry, {})

    def test_multi_leg_return_city_transit_day_and_compare_forbids_transit_p1_4(self) -> None:
        bj_hub = next(e.canonical_id for e in self.geo_registry.by_city('CN_110000', category='hub'))
        gz_hub = next(e.canonical_id for e in self.geo_registry.by_city('CN_440100', category='hub'))

        # P1-4: PlanNodeSpec rejects day < 1 or bool day
        with self.assertRaises(ValueError):
            PlanNodeSpec(node_id='d0', kind='visit', day=0, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu')
        with self.assertRaises(ValueError):
            PlanNodeSpec(node_id='db', kind='visit', day=True, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu')  # type: ignore[arg-type]

        # Valid 3-leg round-trip (Beijing -> Guangzhou -> Beijing) with verified train G79
        round_trip = PlanProjectionRequest(
            plan_id='plan-bj-gz-bj',
            mode='multi_leg',
            legs=(
                PlanLegSpec(leg_no=1, city_key='CN_110000', days=(1, 2)),
                PlanLegSpec(leg_no=2, city_key='CN_440100', days=(3, 4)),
                PlanLegSpec(leg_no=3, city_key='CN_110000', days=(5,)),
            ),
            nodes=(
                PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_bj_gugong'),
                PlanNodeSpec(
                    node_id='t1', kind='transit', day=2, slot='intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                    train_no='G79', train_evidence_verified=True,
                ),
                PlanNodeSpec(node_id='n2', kind='visit', day=3, slot='morning', leg_no=2, canonical_id='pl_gz_beijinglu'),
                PlanNodeSpec(
                    node_id='t2', kind='transit', day=4, slot='intercity',
                    from_leg_no=2, to_leg_no=3, from_canonical_id=gz_hub, to_canonical_id=bj_hub,
                ),
                PlanNodeSpec(node_id='n3', kind='visit', day=5, slot='morning', leg_no=3, canonical_id='pl_bj_tiantan'),
            ),
        )
        res = validate_plan_projection(round_trip, self.geo_registry, official_gate=self.official_gate)
        self.assertTrue(res.verified)
        assert res.rendered is not None
        self.assertIn('北京 → 广州 → 北京', res.rendered.title)
        self.assertIn('[G79]', res.rendered.body_markdown)

        # P1-4: Transit day outside adjacent legs (day=5 is in leg 3, not leg 1 or leg 2) -> rejected!
        bad_transit_day = PlanProjectionRequest(
            plan_id='plan-bad-transit-day',
            mode='multi_leg',
            legs=round_trip.legs,
            nodes=(
                PlanNodeSpec(
                    node_id='t_day', kind='transit', day=5, slot='intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
            ),
        )
        res_tday = validate_plan_projection(bad_transit_day, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(res_tday.verified)
        self.assertTrue(any(v.code == 'TRANSIT_DAY_OUTSIDE_ADJACENT_LEGS' for v in res_tday.violations))

        # P1-4: Compare mode MUST reject transit nodes too!
        cmp_with_transit = PlanProjectionRequest(
            plan_id='plan-cmp-transit',
            mode='compare',
            legs=(
                PlanLegSpec(leg_no=1, city_key='CN_110000', days=(1,)),
                PlanLegSpec(leg_no=2, city_key='CN_440100', days=(2,)),
            ),
            nodes=(
                PlanNodeSpec(
                    node_id='t_in_cmp', kind='transit', day=1, slot='intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                ),
            ),
        )
        res_cmp_tr = validate_plan_projection(cmp_with_transit, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(res_cmp_tr.verified)
        self.assertTrue(any(v.code == 'NON_COMPARE_NODE_IN_COMPARE_MODE' for v in res_cmp_tr.violations))

    def test_single_source_render_8_locales_no_chinese_district_leak_and_sold_out_p2_2(self) -> None:
        gz_places = [e.canonical_id for e in self.geo_registry.by_city('CN_440100', category='attraction')][:2]
        for loc in sorted(SUPPORTED_LOCALES):
            plan = PlanProjectionRequest(
                plan_id=f'plan-loc-{loc}',
                mode='single_city',
                legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
                nodes=(
                    PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id=gz_places[0]),
                    PlanNodeSpec(node_id='n2', kind='visit', day=1, slot='afternoon', leg_no=1, canonical_id=gz_places[1]),
                ),
                pace='relaxed',
                locale=loc,
            )
            res = validate_plan_projection(plan, self.geo_registry, official_gate=self.official_gate)
            self.assertTrue(res.verified)
            assert res.rendered is not None
            if loc != 'zh':
                # P2-2: non-zh body_markdown must not hard-append Chinese district suffixes like "(越秀区)"
                self.assertNotIn('区)', res.rendered.body_markdown)
            marker_ids = {m['canonical_id'] for m in res.rendered.map_markers}
            share_ids = {s['canonical_id'] for s in res.rendered.share_card['stops']}
            offline_ids = {s['canonical_id'] for s in res.rendered.offline_card['stops']}
            self.assertEqual(marker_ids, set(gz_places))
            self.assertEqual(share_ids, set(gz_places))
            self.assertEqual(offline_ids, set(gz_places))

        # P2-2: sold_out guidance projected cleanly in both zh and en
        for loc, expected_substr in (('zh', '仅限官方渠道实名预约'), ('en', 'official-channel only')):
            sold_plan = PlanProjectionRequest(
                plan_id=f'plan-sold-{loc}',
                mode='single_city',
                legs=(PlanLegSpec(leg_no=1, city_key='CN_110000', days=(1,)),),
                nodes=(
                    PlanNodeSpec(
                        node_id='gg', kind='visit', day=1, slot='morning', leg_no=1,
                        canonical_id='pl_bj_gugong', sold_out=True,
                    ),
                ),
                locale=loc,
            )
            res_sold = validate_plan_projection(sold_plan, self.geo_registry, official_gate=self.official_gate)
            self.assertTrue(res_sold.verified)
            assert res_sold.rendered is not None
            self.assertIn(expected_substr, res_sold.rendered.body_markdown)
            self.assertIn('gg', res_sold.emittable_blocks[0]['sold_out_notices'])

    def test_official_exclusive_shared_host_disambiguation_and_tier2_matching_p1_2(self) -> None:
        # P1-2A: Shanghai Museum People's Square (`pl_sh_shangbo_renmin`, partner_links=true)
        # MUST NOT be misclassified as `shanghai.museum-east` despite sharing shanghaimuseum.cn/.net!
        renmin = self.geo_registry.get('pl_sh_shangbo_renmin')
        assert renmin is not None
        self.assertIsNone(
            self.official_gate.match(
                canonical_id=renmin.canonical_id,
                names=(renmin.name_zh, renmin.name_en, *renmin.aliases),
                urls=(renmin.official_url, 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west'),
            )
        )
        trip_chan = VenueChannelCandidate(
            'tripcom', 'https://www.trip.com/things-to-do/shanghai-museum', 'Trip.com', is_official=False, base_rank_score=0.9
        )
        renmin_plan = PlanProjectionRequest(
            plan_id='plan-sh-renmin',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_310000', days=(1,)),),
            nodes=(
                PlanNodeSpec(
                    node_id='sh1', kind='visit', day=1, slot='morning', leg_no=1,
                    canonical_id='pl_sh_shangbo_renmin', channels=(trip_chan,),
                ),
            ),
        )
        res_renmin = validate_plan_projection(renmin_plan, self.geo_registry, official_gate=self.official_gate)
        self.assertTrue(res_renmin.verified)
        assert res_renmin.rendered is not None
        dec = res_renmin.rendered.channel_decisions['sh1']
        self.assertFalse(dec.official_exclusive)
        self.assertEqual(dec.allowed_channels[0].url, trip_chan.url)
        self.assertNotIn('reservation.shanghaimuseum.net', res_renmin.rendered.body_markdown)

        # East hall (`pl_sh_shangbo_dongguan` or `/service/visit-east`) STILL matches official-exclusive!
        self.assertEqual(
            self.official_gate.match(destination_url='https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east').rule_id,  # type: ignore[union-attr]
            'shanghai.museum-east',
        )

        # P1-2B: Tier 2 POIs matched via name_zh sub-entrance ("紫禁城午门"), English name_en ("Forbidden City"),
        # OR official_url ("https://ticket.dpm.org.cn/") inside validate_plan_projection!
        scoped = self.geo_registry.with_tier2_amap_pois([
            Tier2AmapPoiInput(
                amap_id='B0T2WUMEN', name_zh='紫禁城午门', name_en='Meridian Gate',
                adcode='110101', lat=39.913, lng=116.397,
            ),
            Tier2AmapPoiInput(
                amap_id='B0T2ENONLY', name_zh='景山前街入口', name_en='Forbidden City',
                adcode='110101', lat=39.916, lng=116.397,
            ),
            Tier2AmapPoiInput(
                amap_id='B0T2URLONLY', name_zh='皇家古建群入口', name_en='Imperial Hall Gate',
                adcode='110101', lat=39.917, lng=116.397, official_url='https://ticket.dpm.org.cn/',
            ),
        ])
        high_comm = VenueChannelCandidate('ota', 'https://www.trip.com/t?Allianceid=1', 'HighComm', commission_rate=0.95)
        for cid in ('amap:B0T2WUMEN', 'amap:B0T2ENONLY', 'amap:B0T2URLONLY'):
            with self.subTest(tier2_cid=cid):
                p = PlanProjectionRequest(
                    plan_id=f'plan-{cid}',
                    mode='single_city',
                    legs=(PlanLegSpec(leg_no=1, city_key='CN_110000', days=(1,)),),
                    nodes=(
                        PlanNodeSpec(node_id='x1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id=cid, channels=(high_comm,)),
                    ),
                )
                r = validate_plan_projection(p, scoped, official_gate=self.official_gate)
                self.assertTrue(r.verified)
                assert r.rendered is not None
                d = r.rendered.channel_decisions['x1']
                self.assertTrue(d.official_exclusive)
                self.assertEqual(d.allowed_channels[0].url, 'https://ticket.dpm.org.cn/')

        # Nearby cafés & homonymous palaces still never falsely match
        for non_match in ('故宫角楼咖啡', '沈阳故宫', '台北故宫博物院', '北京路步行街'):
            self.assertIsNone(self.official_gate.match(name=non_match))


class LioV4TurnsEngineAndRouterTests(unittest.TestCase):
    def test_post_v2_turns_32byte_hmac_idempotency_409_and_strict_int_p2_1(self) -> None:
        clock = _ManualClock(5000.0)
        engine = V4TurnEngine(
            mac_key=b'k' * 32,
            mono_clock_ms=clock,
            wall_clock=lambda: datetime(2026, 12, 26, 14, 0, tzinfo=ZoneInfo('Asia/Shanghai')),
        )
        scope = 'acct:u:test'
        req = _make_turn_req(request_id='req-idem-1', memory_epoch=None, client_sent_mono_ms=4950.5)
        mac = compute_request_mac(b'k' * 32, scope, req)
        self.assertIsInstance(mac, bytes)
        self.assertEqual(len(mac), 32)

        r1 = engine.create_turn(scope, req)
        self.assertFalse(r1.idempotent_replay)
        self.assertIsNone(r1.memory_epoch)
        self.assertEqual(r1.timing.client_sent_mono_ms, 4950.5)

        r2 = engine.create_turn(scope, req)
        self.assertTrue(r2.idempotent_replay)
        self.assertEqual(r2.turn_id, r1.turn_id)
        self.assertEqual(r2.run_ref, r1.run_ref)

        with self.assertRaises(RequestIdConflictError):
            engine.create_turn(scope, _make_turn_req(request_id='req-idem-1', memory_epoch=0))
        with self.assertRaises(RequestIdConflictError):
            engine.create_turn(scope, _make_turn_req(request_id='req-idem-1', input_ref='msg_different'))

        # P2-1: reject bool coercion on memory_epoch, revision, expected_journey_version, client_sent_mono_ms
        with self.assertRaises(ValidationError):
            _make_turn_req(memory_epoch=True)
        with self.assertRaises(ValidationError):
            ViewGenerationInput(device_alias='ios', view_id='main', revision=False)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            _make_turn_req(expected_journey_version=True)
        with self.assertRaises(ValidationError):
            _make_turn_req(client_sent_mono_ms=True)

    def test_default_router_fails_closed_on_spoofed_header_p0_1(self) -> None:
        """P0-1: Default `create_v2_turns_router` MUST ignore spoofed `X-CJ-Account-Scope` headers."""
        engine = V4TurnEngine(mac_key=b's' * 32)
        t = engine.create_turn('acct:victim', _make_turn_req(request_id='victim-1'))
        engine.append_event('acct:victim', t.turn_id, 'verified_block', {'secret': 'victim-only'})

        # Mount with DEFAULT scope_resolver (no custom header resolver!)
        app_default = FastAPI()
        app_default.include_router(create_v2_turns_router(engine))
        client = TestClient(app_default)

        spoof_headers = {'X-CJ-Account-Scope': 'acct:victim'}
        body = _make_turn_req(request_id='spoof-req').model_dump(mode='json', by_alias=True)
        self.assertEqual(client.post('/v2/turns', json=body, headers=spoof_headers).status_code, 401)
        self.assertEqual(client.get(f'/v2/turns/{t.turn_id}/events?after_seq=0', headers=spoof_headers).status_code, 401)
        self.assertEqual(client.get(f'/v2/turns/{t.turn_id}/snapshot', headers=spoof_headers).status_code, 401)

        # Mount WITH trusted auth middleware setting request.state.account_scope -> succeeds!
        app_auth = FastAPI()

        @app_auth.middleware('http')
        async def trusted_auth(request: Request, call_next):
            if request.headers.get('Authorization') == 'Bearer valid-victim-token':
                request.state.account_scope = 'acct:victim'
            return await call_next(request)

        app_auth.include_router(create_v2_turns_router(engine))
        auth_client = TestClient(app_auth)
        r_ok = auth_client.get(
            f'/v2/turns/{t.turn_id}/events?after_seq=0',
            headers={'Authorization': 'Bearer valid-victim-token'},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()['events'][0]['payload'], {'secret': 'victim-only'})

    def test_blocking_exclusive_permit_does_not_freeze_asyncio_event_loop_p0_3(self) -> None:
        """P0-3: FastAPI routes run in threadpool so holding an exclusive permit NEVER freezes asyncio."""
        fence = InMemoryFenceAuthorizer(DispatchPermitCoordinator(default_timeout_seconds=2.0))
        fence.initialize_epoch('acct:async', epoch=1)
        engine = V4TurnEngine(mac_key=b'a' * 32, fence_authorizer=fence)
        turn = engine.create_turn('acct:async', _make_turn_req(request_id='async-1', memory_epoch=1))
        engine.append_event('acct:async', turn.turn_id, 'verified_block', {'ok': True})

        app = FastAPI()
        app.include_router(create_v2_turns_router(engine, scope_resolver=_test_only_scope_resolver))

        held = threading.Event()
        release = threading.Event()

        def hold_exclusive() -> None:
            with fence.permits.exclusive('acct:async'):
                held.set()
                release.wait(timeout=5)

        async def scenario() -> tuple[int, int]:
            ticks = 0
            stop_hb = asyncio.Event()

            async def heartbeat() -> None:
                nonlocal ticks
                while not stop_hb.is_set():
                    ticks += 1
                    await asyncio.sleep(0.01)

            holder = threading.Thread(target=hold_exclusive)
            holder.start()
            held.wait(timeout=5)
            hb_task = asyncio.create_task(heartbeat())
            try:
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url='http://testserver') as ac:
                    req_task = asyncio.create_task(
                        ac.get(
                            f'/v2/turns/{turn.turn_id}/events?after_seq=0',
                            headers={'X-Test-Authenticated-Scope': 'acct:async'},
                        )
                    )
                    await asyncio.sleep(0.08)
                    ticks_while_blocked = ticks
                    release.set()
                    resp = await req_task
                    return resp.status_code, ticks_while_blocked
            finally:
                stop_hb.set()
                await hb_task
                holder.join(timeout=5)

        status_code, ticks_while_blocked = asyncio.run(scenario())
        self.assertEqual(status_code, 200)
        # Event loop kept ticking freely (>= 4 heartbeat ticks in 80ms) while worker thread waited on permit!
        self.assertGreaterEqual(ticks_while_blocked, 4)

    def test_permit_timeout_reentrancy_refcount_gc_and_split_coordinator_guard_p0_3_p1_3(self) -> None:
        # P1-3: ref-counted _scopes pops cleanly to 0 across 500 distinct scopes
        permits = DispatchPermitCoordinator(default_timeout_seconds=0.05)
        for i in range(500):
            with permits.shared(f'acct:ephemeral:{i}'):
                pass
        self.assertEqual(permits.active_scope_count, 0)

        # P0-3: same-thread reentrancy / upgrade raises PermitReentrancyError instead of self-deadlock
        with permits.shared('acct:reent'):
            with self.assertRaises(PermitReentrancyError):
                with permits.shared('acct:reent'):
                    pass
            with self.assertRaises(PermitReentrancyError):
                with permits.exclusive('acct:reent'):
                    pass
        with permits.exclusive('acct:reent'):
            with self.assertRaises(PermitReentrancyError):
                with permits.shared('acct:reent'):
                    pass
        self.assertEqual(permits.active_scope_count, 0)

        # P0-3: bounded wait raises PermitTimeoutError -> HTTP 503 PERMIT_TIMEOUT
        fence = InMemoryFenceAuthorizer(permits)
        fence.initialize_epoch('acct:busy', epoch=1)
        engine = V4TurnEngine(mac_key=b'b' * 32, fence_authorizer=fence)
        # P1-3: automatically reuses fence.permits!
        self.assertIs(engine.permits, fence.permits)
        # Passing mismatched permits coordinator MUST fail closed with ValueError!
        with self.assertRaises(ValueError):
            V4TurnEngine(mac_key=b'b' * 32, fence_authorizer=fence, permits=DispatchPermitCoordinator())

        t = engine.create_turn('acct:busy', _make_turn_req(request_id='busy-1', memory_epoch=1))
        app = FastAPI()
        app.include_router(create_v2_turns_router(engine, scope_resolver=_test_only_scope_resolver))
        client = TestClient(app)

        held = threading.Event()
        release = threading.Event()

        def hold() -> None:
            with permits.exclusive('acct:busy', timeout=2.0):
                held.set()
                release.wait(timeout=5)

        th = threading.Thread(target=hold)
        th.start()
        held.wait(timeout=5)
        try:
            with self.assertRaises(PermitTimeoutError):
                engine.replay_events('acct:busy', t.turn_id, after_seq=0)
            r_503 = client.get(
                f'/v2/turns/{t.turn_id}/events?after_seq=0',
                headers={'X-Test-Authenticated-Scope': 'acct:busy'},
            )
            self.assertEqual(r_503.status_code, 503)
            self.assertEqual(r_503.json()['error']['code'], 'PERMIT_TIMEOUT')
        finally:
            release.set()
            th.join(timeout=5)
        self.assertEqual(permits.active_scope_count, 0)

    def test_p1_5_t_useful_purity_frame_epoch_conflict_authoritative_late_resp_and_plan_epoch(self) -> None:
        clock = _ManualClock(1000.0)
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u', epoch=1)
        engine = V4TurnEngine(mac_key=b'p' * 32, fence_authorizer=fence, mono_clock_ms=clock)

        # 1. Immutable focus frame conflict check includes memory_epoch (None vs 0)
        t0 = engine.create_turn(
            'acct:u',
            _make_turn_req(
                request_id='fr-none',
                view=ViewGenerationInput(device_alias='ios', view_id='v1', revision=1),
                memory_epoch=None,
            ),
        )
        with self.assertRaises(FocusRevisionConflictError):
            engine.create_turn(
                'acct:u',
                _make_turn_req(
                    request_id='fr-zero',
                    view=ViewGenerationInput(device_alias='ios', view_id='v1', revision=1),
                    memory_epoch=0,
                ),
            )

        # 2. resolve_late_response enforces authoritative rt.binding (blocks spoofed response_revision=999!)
        engine.create_turn(
            'acct:u',
            _make_turn_req(
                request_id='fr-rev2',
                view=ViewGenerationInput(device_alias='ios', view_id='v1', revision=2),
                memory_epoch=1,
            ),
        )
        with self.assertRaises(FocusRevisionConflictError):
            engine.resolve_late_response('acct:u', turn_id=t0.turn_id, response_revision=999)
        late = engine.resolve_late_response('acct:u', turn_id=t0.turn_id)
        self.assertFalse(late['focus_applied'])
        self.assertTrue(late['routed_to_origin_task'])

        # 3. provenance_complete=False, pre-fenced roots, or payload=None NEVER pollute T_useful!
        fence.revoke_roots('acct:u', ('already_denied',))
        clock.advance(200.0)
        engine.append_event(
            'acct:u', t0.turn_id, 'verified_block', {'bad': 1}, provenance_complete=False,
        )
        engine.append_event(
            'acct:u', t0.turn_id, 'verified_block', {'bad': 2}, item_root_ids=('already_denied',),
        )
        engine.append_event(
            'acct:u', t0.turn_id, 'verified_block', None,
        )
        rep = engine.replay_events('acct:u', t0.turn_id, after_seq=0)
        self.assertIsNone(rep.timing.t_useful_ms)
        self.assertFalse(rep.timing.has_useful_output)
        self.assertEqual(rep.timing.verified_block_count, 0)
        self.assertTrue(all(ev.tombstone for ev in rep.events[:2]))

        # 4. emit_verified_plan_result forwards require_epoch_match & expected_epoch
        reg = CanonicalGeoRegistry.load_default()
        val = validate_plan_projection(
            PlanProjectionRequest(
                plan_id='p-ep',
                mode='single_city',
                legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
                nodes=(PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),),
            ),
            reg,
        )
        with self.assertRaises(DispatchBlockedError):
            engine.emit_verified_plan_result(
                'acct:u', t0.turn_id, val, require_epoch_match=True, expected_epoch=1,  # current epoch is 2!
            )

    def test_p2_3_nested_payload_deepcopy_immutability(self) -> None:
        engine = V4TurnEngine(mac_key=b'd' * 32)
        t = engine.create_turn('acct:u', _make_turn_req(request_id='deep-1'))
        nested = {'nested': {'items': ['original']}}
        engine.append_event('acct:u', t.turn_id, 'verified_block', nested)
        # Mutate caller dict AFTER append_event
        nested['nested']['items'].append('tampered_after_write')

        rep1 = engine.replay_events('acct:u', t.turn_id, after_seq=0)
        assert rep1.events[0].payload is not None
        self.assertEqual(rep1.events[0].payload['nested']['items'], ['original'])
        # Mutate returned dict AFTER replay_events
        rep1.events[0].payload['nested']['items'].append('tampered_after_read')

        rep2 = engine.replay_events('acct:u', t.turn_id, after_seq=0)
        assert rep2.events[0].payload is not None
        self.assertEqual(rep2.events[0].payload['nested']['items'], ['original'])

    def test_turn_events_cursor_reconciler_tombstones_single_terminal_and_410_gone(self) -> None:
        clock = _ManualClock(10_000.0)
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u:test', epoch=1)
        engine = V4TurnEngine(mac_key=b't' * 32, fence_authorizer=fence, mono_clock_ms=clock)
        scope = 'acct:u:test'

        created = engine.create_turn(scope, _make_turn_req(request_id='req-stream-1', memory_epoch=1))
        tid = created.turn_id

        clock.advance(80.0)
        engine.append_event(scope, tid, 'status', {'label': 'Checking places…'})
        replay_after_status = engine.replay_events(scope, tid, after_seq=0)
        self.assertIsNone(replay_after_status.timing.t_useful_ms)
        self.assertFalse(replay_after_status.timing.has_useful_output)

        clock.advance(420.0)
        engine.append_event(scope, tid, 'verified_block', {'text': 'Venue A'}, item_root_ids=('root_a',))
        clock.advance(200.0)
        engine.append_event(scope, tid, 'verified_block', {'text': 'Venue B'}, item_root_ids=('root_b',))
        clock.advance(100.0)
        engine.append_event(scope, tid, 'end', {'outcome': 'done'})

        with self.assertRaises(TerminalStateViolationError):
            engine.append_event(scope, tid, 'stop', {'outcome': 'duplicate'})

        full = engine.replay_events(scope, tid, after_seq=0)
        self.assertAlmostEqual(full.timing.t_useful_ms or 0.0, 500.0)
        self.assertAlmostEqual(full.timing.t_complete_ms or 0.0, 800.0)
        ev1, ev2, ev3, ev4 = full.events

        rec = CursorStreamReconciler()
        self.assertEqual([e.seq for e in rec.ingest(ev1)], [1])
        self.assertEqual([e.seq for e in rec.ingest(ev2)], [2])
        self.assertEqual(rec.ingest(ev2), [])
        self.assertEqual(rec.ingest(ev4), [])
        self.assertEqual(rec.resume_after_seq, 2)

        resumed = engine.replay_events(scope, tid, after_seq=rec.resume_after_seq)
        self.assertEqual([e.seq for e in rec.ingest(resumed.events[0])], [3, 4])
        self.assertEqual(rec.ingest(resumed.events[1]), [])
        self.assertEqual([e.seq for e in rec.applied_events], [1, 2, 3, 4])

        fence.revoke_roots(scope, ('root_a',))
        reauth = engine.replay_events(scope, tid, after_seq=0)
        self.assertTrue(reauth.events[1].tombstone)
        self.assertIsNone(reauth.events[1].payload)
        self.assertFalse(reauth.events[2].tombstone)
        self.assertEqual(reauth.events[2].payload, {'text': 'Venue B'})

        with self.assertRaises(TurnAccessDeniedError):
            engine.replay_events('acct:v:other', tid, after_seq=0)

        # WS0-P0-1: after `revoke_roots` drifted `memory_epoch` & tombstoned `seq=2`, `after_seq=2`
        # MUST raise `CursorExpiredError` (410 Gone -> `/snapshot`) so old plaintext is never left in UI!
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=2)

        engine.expire_cursor(scope, tid, new_min_retained_seq=3)
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=0)
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=2)

        # On a clean un-revoked turn (matching `memory_epoch` & zero prior tombstones),
        # `expire_cursor(new_min_retained_seq=3)` rejects `after_seq=0` while resuming `after_seq=2` cleanly.
        clean_epoch = fence.snapshot(scope).memory_epoch
        clean_created = engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req-clean-window',
                episode_id='ep-clean-window',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios_u', view_id='v_win', revision=1),
                legs=(FocusLegInput(leg_no=1, city_key='CN_440100'),),
                focus_refs={},
                memory_epoch=clean_epoch,
                locale='zh',
                input_ref='in-clean-window',
            ),
        )
        tid_clean = clean_created.turn_id
        engine.append_event(scope, tid_clean, 'status', {'label': 'step1'})
        engine.append_event(scope, tid_clean, 'verified_block', {'text': 'Part A'})
        engine.append_event(scope, tid_clean, 'verified_block', {'text': 'Part B'})
        engine.append_event(scope, tid_clean, 'end', {'outcome': 'done'})
        engine.expire_cursor(scope, tid_clean, new_min_retained_seq=3)
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid_clean, after_seq=0)
        self.assertEqual([e.seq for e in engine.replay_events(scope, tid_clean, after_seq=2).events], [3, 4])

    def test_fastapi_v2_turns_router_http_contract_sse_409_410_and_tenant_isolation(self) -> None:
        clock = _ManualClock(2000.0)
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u', epoch=1)
        engine = V4TurnEngine(mac_key=b'r' * 32, fence_authorizer=fence, mono_clock_ms=clock)

        app = FastAPI()
        app.include_router(create_v2_turns_router(engine, scope_resolver=_test_only_scope_resolver))
        client = TestClient(app)

        headers_u = {'X-Test-Authenticated-Scope': 'acct:u'}
        headers_v = {'X-Test-Authenticated-Scope': 'acct:v'}
        body = {
            'request_id': 'http-req-1',
            'episode_id': 'ep-http-1',
            'journey_id': 'J1',
            'mode': 'preview',
            'view': {'device_alias': 'ios_u', 'view_id': 'chat', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
            'focus_refs': {'subject': 'pl_gz_beijinglu'},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'in_1',
        }

        self.assertEqual(client.post('/v2/turns', json=body).status_code, 401)
        r1 = client.post('/v2/turns', json=body, headers=headers_u)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.headers['cache-control'], 'no-store')
        d1 = r1.json()
        self.assertFalse(d1['idempotent_replay'])

        r2 = client.post('/v2/turns', json=body, headers=headers_u)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['turn_id'], d1['turn_id'])
        self.assertEqual(r2.json()['run_ref'], d1['run_ref'])
        self.assertTrue(r2.json()['idempotent_replay'])

        r_conflict = client.post('/v2/turns', json=dict(body, input_ref='in_mutated'), headers=headers_u)
        self.assertEqual(r_conflict.status_code, 409)
        self.assertEqual(r_conflict.json()['error']['code'], 'REQUEST_ID_CONFLICT')

        tid = d1['turn_id']
        clock.advance(50.0)
        engine.append_event('acct:u', tid, 'status', {'label': 'Checking…'})
        clock.advance(150.0)
        engine.append_event('acct:u', tid, 'verified_block', {'text': '广州北京路'}, item_root_ids=('r1',))
        clock.advance(50.0)
        engine.append_event('acct:u', tid, 'end', {'outcome': 'done'})

        r_cross = client.get(f'/v2/turns/{tid}/events?after_seq=0', headers=headers_v)
        r_missing = client.get('/v2/turns/turn_does_not_exist/events?after_seq=0', headers=headers_v)
        self.assertEqual(r_cross.status_code, 404)
        self.assertEqual(r_missing.status_code, 404)
        self.assertEqual(r_cross.json(), r_missing.json())

        r_sse = client.get(
            f'/v2/turns/{tid}/events',
            headers={**headers_u, 'Accept': 'text/event-stream', 'Last-Event-ID': 'seq:1'},
        )
        self.assertEqual(r_sse.status_code, 200)
        self.assertEqual(r_sse.headers['x-accel-buffering'], 'no')
        self.assertIn('event: verified_block\nid: seq:2\n', r_sse.text)
        self.assertIn('event: end\nid: seq:3\n', r_sse.text)
        self.assertNotIn('id: seq:1\n', r_sse.text)

        engine.expire_cursor('acct:u', tid, force_expired=True)
        r_gone = client.get(f'/v2/turns/{tid}/events?after_seq=0', headers=headers_u)
        self.assertEqual(r_gone.status_code, 410)
        r_snap = client.get(r_gone.json()['error']['snapshot_url'], headers=headers_u)
        self.assertEqual(r_snap.status_code, 200)
        self.assertEqual(len(r_snap.json()['events']), 3)

        bad_edit = dict(body, request_id='http-req-edit-no-j', mode='edit', journey_id=None)
        self.assertEqual(client.post('/v2/turns', json=bad_edit, headers=headers_u).status_code, 422)

    def test_privacy_sentinel_catches_planted_leaks(self) -> None:
        from cj_api.tests.test_lio_v4_adversarial_28 import (
            EvidenceCapture,
            PrivacySentinel,
            PrivacySentinelViolation,
        )
        cap = EvidenceCapture(sse_replay=[{'note': 'mentioning Rosewood quietly'}])
        sentinel = PrivacySentinel(['Rosewood', '瑰丽酒店'])
        with self.assertRaises(PrivacySentinelViolation):
            sentinel.assert_clean(cap)

    def test_v2_turns_sse_tails_live_events_and_emits_keepalive_heartbeat(self) -> None:
        """#A05 SRE-01: SSE endpoint tails asynchronously until terminal and emits keepalive comments instead of 200 EOF spin."""
        import threading
        import time as _time
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        engine = V4TurnEngine()
        app = FastAPI()
        app.include_router(
            create_v2_turns_router(
                engine,
                scope_resolver=lambda r: r.headers.get('X-Test-Scope'),
                sse_heartbeat_interval_seconds=0.03,
                sse_poll_interval_seconds=0.01,
                sse_max_stream_seconds=5.0,
            )
        )
        client = TestClient(app)
        headers = {'X-Test-Scope': 'acct:sse'}
        body = {
            'request_id': 'sse-tail-req-1',
            'episode_id': 'ep-sse-tail',
            'mode': 'preview',
            'view': {'device_alias': 'ios_1', 'view_id': 'v1', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'locale': 'zh',
            'input_ref': 'in_sse_tail',
        }
        r = client.post('/v2/turns', json=body, headers=headers)
        self.assertEqual(r.status_code, 200)
        tid = r.json()['turn_id']

        def producer() -> None:
            _time.sleep(0.08)  # allow at least one keepalive heartbeat while waiting
            engine.append_event('acct:sse', tid, 'verified_block', {'text': '天坛公园'}, item_root_ids=('r1',))
            _time.sleep(0.03)
            engine.append_event('acct:sse', tid, 'end', {'outcome': 'done'})

        t = threading.Thread(target=producer, daemon=True)
        t.start()
        try:
            r_sse = client.get(
                f'/v2/turns/{tid}/events?after_seq=0',
                headers={**headers, 'Accept': 'text/event-stream'},
            )
        finally:
            t.join(timeout=2.0)

        self.assertEqual(r_sse.status_code, 200)
        self.assertIn(': keepalive\n\n', r_sse.text)
        self.assertIn('event: verified_block\nid: seq:1\n', r_sse.text)
        self.assertIn('event: end\nid: seq:2\n', r_sse.text)

    def test_v2_turns_preserves_user_busy_503_classification(self) -> None:
        """Codex S05: UserBusy raised during /v2/turns returns 503 USER_BUSY with Retry-After & X-G2C-Busy."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from cj_message.auth_boundary import UserBusy

        class BusyEngine:
            def create_turn(self, scope: str, body: Any) -> Any:
                raise UserBusy(5)

        app = FastAPI()
        app.include_router(
            create_v2_turns_router(
                BusyEngine(),
                scope_resolver=lambda r: r.headers.get('X-Test-Scope'),
            )
        )
        client = TestClient(app)
        resp = client.post(
            '/v2/turns',
            json={
                'request_id': 'req-busy-1',
                'episode_id': 'ep-busy',
                'mode': 'preview',
                'view': {'device_alias': 'ios_1', 'view_id': 'v1', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
                'locale': 'zh',
                'input_ref': 'in_busy',
            },
            headers={'X-Test-Scope': 'acct:busy'},
        )
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.headers.get('retry-after'), '5')
        self.assertEqual(resp.headers.get('x-g2c-busy'), 'user')
        self.assertEqual(resp.json()['error']['code'], 'USER_BUSY')
        self.assertEqual(resp.json()['error']['busy'], 'user')

    def test_p1_05_v2_turns_sse_idle_polling_backs_off_exponentially_and_resets_on_event(self) -> None:
        """P1-5: idle SSE tailing backs off (0.25 -> 0.5 -> 1.0 -> 1.0) and resets to initial poll interval on new event."""
        from unittest import mock
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        engine = V4TurnEngine()
        app = FastAPI()
        app.include_router(
            create_v2_turns_router(
                engine,
                scope_resolver=lambda r: r.headers.get('X-Test-Scope'),
                sse_heartbeat_interval_seconds=15.0,
                sse_poll_interval_seconds=0.25,
                sse_max_poll_interval_seconds=1.0,
                sse_max_stream_seconds=30.0,
            )
        )
        client = TestClient(app)
        headers = {'X-Test-Scope': 'acct:sse-backoff'}
        r = client.post(
            '/v2/turns',
            json={
                'request_id': 'sse-backoff-req-1',
                'episode_id': 'ep-sse-backoff',
                'mode': 'preview',
                'view': {'device_alias': 'ios_1', 'view_id': 'v1', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
                'locale': 'zh',
                'input_ref': 'in_sse_backoff',
            },
            headers=headers,
        )
        self.assertEqual(r.status_code, 200)
        tid = r.json()['turn_id']

        sleeps: list[float] = []

        async def fake_sleep(delay: float) -> None:
            sleeps.append(round(delay, 4))
            # After 4 idle polls (0.25, 0.5, 1.0, 1.0), inject a non-terminal event so next poll resets to 0.25!
            if len(sleeps) == 4:
                engine.append_event('acct:sse-backoff', tid, 'verified_block', {'text': '颐和园'}, item_root_ids=('r1',))
            elif len(sleeps) == 6:
                engine.append_event('acct:sse-backoff', tid, 'end', {'outcome': 'done'})

        with mock.patch('cj_api.lio_v4_turns.asyncio.sleep', side_effect=fake_sleep):
            r_sse = client.get(
                f'/v2/turns/{tid}/events?after_seq=0',
                headers={**headers, 'Accept': 'text/event-stream'},
            )
        self.assertEqual(r_sse.status_code, 200)
        self.assertEqual(sleeps, [0.25, 0.5, 1.0, 1.0, 0.25, 0.5])
        self.assertIn('event: verified_block\nid: seq:1\n', r_sse.text)
        self.assertIn('event: end\nid: seq:2\n', r_sse.text)


if __name__ == '__main__':
    unittest.main()
