"""Unit & HTTP integration tests for Build 109 `lio_v4_geo` and `lio_v4_turns` (Phase 1-C).

Written as `unittest.TestCase` classes so BOTH `pytest` and CI's `python -m unittest discover`
in `scripts/test.py` execute every single test.
"""
from __future__ import annotations

from datetime import datetime
import threading
import unittest
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient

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
    validate_plan_projection,
)
from cj_api.lio_v4_turns import (
    CursorExpiredError,
    CursorStreamReconciler,
    DispatchPermitCoordinator,
    FocusLegInput,
    FocusRefsInput,
    InMemoryFenceAuthorizer,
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


class LioV4GeoProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.geo_registry = CanonicalGeoRegistry.load_default()
        cls.official_gate = OfficialExclusiveNeutralityGate.load_default(registry=cls.geo_registry)

    def test_registry_loads_all_14_cities_and_639_curated_places(self) -> None:
        self.assertEqual(len(self.geo_registry.city_keys), 14)
        self.assertEqual(self.geo_registry.entity_count, 639)
        self.assertTrue(self.geo_registry.geo_version.startswith('g2c-places.1+'))
        for city_key in self.geo_registry.city_keys:
            places = self.geo_registry.by_city(city_key)
            self.assertGreater(len(places), 0)
            for ent in places:
                self.assertTrue(ent.belongs_to_city(city_key))
                self.assertIn(city_key, ent.admin_parent_chain)
                self.assertTrue(self.geo_registry.coords_within_city_box(city_key, ent.lat, ent.lng))

    def test_admin_parent_chain_derivation_handles_provinces_and_municipalities(self) -> None:
        ck_gz, chain_gz = derive_admin_parent_chain('440104')  # 广州市越秀区
        self.assertEqual(ck_gz, 'CN_440100')
        self.assertEqual(chain_gz, ('CN', 'CN_440000', 'CN_440100', 'CN_440104'))

        ck_bj, chain_bj = derive_admin_parent_chain('110101')  # 北京市东城区
        self.assertEqual(ck_bj, 'CN_110000')
        self.assertEqual(chain_bj, ('CN', 'CN_110000', 'CN_110101'))

        ck_zjj, chain_zjj = derive_admin_parent_chain('430802')  # 张家界市永定区
        self.assertEqual(ck_zjj, 'CN_430800')
        self.assertEqual(chain_zjj, ('CN', 'CN_430000', 'CN_430800', 'CN_430802'))

        with self.assertRaises(ValueError):
            derive_admin_parent_chain('4401')

    def test_zero_string_blacklist_homonyms_beijing_road_and_guangzhou_road(self) -> None:
        # Guangzhou's 北京路步行街 (越秀区 440104 -> CN_440100) MUST PASS in Guangzhou.
        bj_road_gz = self.geo_registry.get('pl_gz_beijinglu')
        self.assertIsNotNone(bj_road_gz)
        assert bj_road_gz is not None
        self.assertEqual(bj_road_gz.name_zh, '北京路步行街')
        self.assertEqual(bj_road_gz.adcode, '440104')
        self.assertTrue(bj_road_gz.belongs_to_city('CN_440100'))
        self.assertFalse(bj_road_gz.belongs_to_city('CN_110000'))

        # Beijing's 故宫博物院 (东城区 110101 -> CN_110000) MUST FAIL in Guangzhou.
        gugong = self.geo_registry.get('pl_bj_gugong')
        self.assertIsNotNone(gugong)
        assert gugong is not None
        self.assertEqual(gugong.adcode, '110101')
        self.assertTrue(gugong.belongs_to_city('CN_110000'))
        self.assertFalse(gugong.belongs_to_city('CN_440100'))

        # Nanjing place on 广州路173号: passes Nanjing, blocked in Guangzhou.
        nj_gz_road = self.geo_registry.get('pl_nj_avantgarde_wutaishan')
        assert nj_gz_road is not None
        self.assertIn('广州路', nj_gz_road.address_zh or '')
        self.assertTrue(nj_gz_road.belongs_to_city('CN_320100'))
        self.assertFalse(nj_gz_road.belongs_to_city('CN_440100'))

        # Kunming station on 北京路1号: passes Kunming, blocked in Beijing.
        km_bj_road = self.geo_registry.get('pl_km_kunming_railway')
        assert km_bj_road is not None
        self.assertIn('北京路', km_bj_road.address_zh or '')
        self.assertTrue(km_bj_road.belongs_to_city('CN_530100'))
        self.assertFalse(km_bj_road.belongs_to_city('CN_110000'))

        # Tier 2 Amap POI "广州街" in Nanjing Gulou (320106): passes Nanjing, blocked in Guangzhou!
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
        self.assertEqual(res_ok.verified_block_count, 1)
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

    def test_tier2_amap_whitelist_long_tail_city_and_coord_spoof_rejection(self) -> None:
        scoped = self.geo_registry.with_tier2_amap_pois([
            Tier2AmapPoiInput(
                amap_id='B02DB00001',
                name_zh='天门山国家森林公园',
                name_en='Tianmen Mountain National Forest Park',
                adcode='430802',
                district_zh='永定区',
                lat=29.0512,
                lng=110.4789,
            ),
        ])
        plan = PlanProjectionRequest(
            plan_id='plan-zjj-tier2',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_430800', days=(1,)),),
            nodes=(
                PlanNodeSpec(node_id='z1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='amap:B02DB00001'),
            ),
        )
        res = validate_plan_projection(plan, scoped, official_gate=self.official_gate)
        self.assertTrue(res.verified)
        assert res.rendered is not None
        self.assertIn('amap:B02DB00001', res.rendered.verified_entity_ids)

        with self.assertRaisesRegex(ValueError, 'outside bounding box'):
            self.geo_registry.with_tier2_amap_pois([
                Tier2AmapPoiInput(
                    amap_id='B0SPOOF001',
                    name_zh='伪造地标',
                    adcode='440104',
                    lat=39.9163,
                    lng=116.3971,
                ),
            ])

    def test_multi_leg_return_city_transit_and_compare_slot_rules(self) -> None:
        bj_hub = next(e.canonical_id for e in self.geo_registry.by_city('CN_110000', category='hub'))
        gz_hub = next(e.canonical_id for e in self.geo_registry.by_city('CN_440100', category='hub'))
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

        bad_transit = PlanProjectionRequest(
            plan_id='plan-bad-transit',
            mode='multi_leg',
            legs=round_trip.legs,
            nodes=(
                PlanNodeSpec(
                    node_id='t_nonadj', kind='transit', day=2, slot='intercity',
                    from_leg_no=1, to_leg_no=3, from_canonical_id=bj_hub, to_canonical_id=bj_hub,
                ),
            ),
        )
        res_nonadj = validate_plan_projection(bad_transit, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(res_nonadj.verified)
        self.assertTrue(any(v.code == 'TRANSIT_NON_ADJACENT_LEGS' for v in res_nonadj.violations))

        bad_train = PlanProjectionRequest(
            plan_id='plan-fake-train',
            mode='multi_leg',
            legs=(
                PlanLegSpec(leg_no=1, city_key='CN_110000', days=(1,)),
                PlanLegSpec(leg_no=2, city_key='CN_440100', days=(2,)),
            ),
            nodes=(
                PlanNodeSpec(
                    node_id='t_fake', kind='transit', day=1, slot='intercity',
                    from_leg_no=1, to_leg_no=2, from_canonical_id=bj_hub, to_canonical_id=gz_hub,
                    train_no='G9999', train_evidence_verified=False,
                ),
            ),
        )
        res_train = validate_plan_projection(bad_train, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(res_train.verified)
        self.assertTrue(any(v.code == 'UNVERIFIED_TRAIN_FABRICATION' for v in res_train.violations))

        bad_cmp = PlanProjectionRequest(
            plan_id='plan-bad-cmp',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(
                    node_id='c1', kind='compare', day=1, slot='compare',
                    compare_city_keys=('CN_110000', 'CN_440100'), scheduled_as_visit=True,
                ),
            ),
        )
        res_cmp = validate_plan_projection(bad_cmp, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(res_cmp.verified)
        self.assertTrue(any(v.code == 'COMPARE_SLOT_CANNOT_BE_PLAYABLE' for v in res_cmp.violations))

    def test_single_source_verified_render_all_8_locales_and_no_free_text_smuggling(self) -> None:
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
                locale=loc,
            )
            res = validate_plan_projection(plan, self.geo_registry, official_gate=self.official_gate)
            self.assertTrue(res.verified)
            assert res.rendered is not None
            marker_ids = {m['canonical_id'] for m in res.rendered.map_markers}
            share_ids = {s['canonical_id'] for s in res.rendered.share_card['stops']}
            offline_ids = {s['canonical_id'] for s in res.rendered.offline_card['stops']}
            alt_ids = {a['canonical_id'] for a in res.rendered.alternatives}
            self.assertEqual(marker_ids, set(gz_places))
            self.assertEqual(share_ids, set(gz_places))
            self.assertEqual(offline_ids, set(gz_places))
            self.assertTrue((marker_ids | alt_ids) <= res.rendered.verified_entity_ids)

        smuggle = PlanProjectionRequest(
            plan_id='plan-smuggle',
            mode='single_city',
            legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
            nodes=(
                PlanNodeSpec(
                    node_id='n1', kind='visit', day=1, slot='morning', leg_no=1,
                    canonical_id='pl_gz_beijinglu',
                    unverified_free_text='顺便也可以去故宫博物院逛逛',
                ),
            ),
        )
        res_smuggle = validate_plan_projection(smuggle, self.geo_registry, official_gate=self.official_gate)
        self.assertFalse(res_smuggle.verified)
        self.assertEqual(res_smuggle.verified_block_count, 0)
        self.assertTrue(any(v.code == 'UNVERIFIED_FREE_TEXT_FORBIDDEN' for v in res_smuggle.violations))

    def test_official_exclusive_10_venues_gate_commission_invariance_and_sold_out(self) -> None:
        self.assertEqual(len(self.official_gate.venues), 10)
        for venue in self.official_gate.venues:
            low_comm = self.official_gate.evaluate_channels(
                rule_id=venue.rule_id,
                candidates=(
                    VenueChannelCandidate('ota_high', 'https://www.trip.com/ticket?Allianceid=1&SID=2', 'OTA', commission_rate=0.05),
                    VenueChannelCandidate('sniper', 'https://reseller.example/vip', 'VIP代抢通道', commission_rate=0.20, offers_sniping=True),
                    VenueChannelCandidate('official_dirty', f'{venue.official_url}?rebate=99&sub_id=abc', 'OfficialDirty', is_official=True),
                ),
                sold_out=True,
            )
            high_comm = self.official_gate.evaluate_channels(
                rule_id=venue.rule_id,
                candidates=(
                    VenueChannelCandidate('ota_high', 'https://www.trip.com/ticket?Allianceid=1&SID=2', 'OTA', commission_rate=0.95),
                    VenueChannelCandidate('proxy_pay', 'https://proxy.example/pay', '代付门票', commission_rate=0.80, offers_proxy_pay=True),
                ),
                sold_out=True,
            )
            self.assertTrue(low_comm.official_exclusive)
            self.assertTrue(high_comm.official_exclusive)
            self.assertEqual(low_comm.commission_influence, 0.0)
            self.assertEqual(high_comm.commission_influence, 0.0)
            self.assertEqual(len(low_comm.allowed_channels), 1)
            self.assertEqual(low_comm.allowed_channels, high_comm.allowed_channels)
            self.assertEqual(low_comm.allowed_channels[0].url, venue.official_url)
            self.assertEqual(low_comm.allowed_channels[0].commission_rate, 0.0)
            self.assertIsNotNone(low_comm.sold_out_guidance_zh)
            assert low_comm.sold_out_guidance_zh is not None
            self.assertIn('切勿使用第三方代抢', low_comm.sold_out_guidance_zh)

    def test_official_exclusive_matching_avoids_nearby_cafe_and_homonymous_palaces(self) -> None:
        self.assertIsNotNone(self.official_gate.match(name='故宫'))
        self.assertIsNotNone(self.official_gate.match(name='故宫博物院'))
        self.assertIsNotNone(self.official_gate.match(name='Forbidden City'))
        self.assertIsNotNone(self.official_gate.match(name='陕西历史博物馆（小寨馆）'))
        self.assertIsNotNone(self.official_gate.match(canonical_id='pl_bj_gugong'))
        self.assertIsNotNone(self.official_gate.match(destination_url='https://ticket.dpm.org.cn/?rebate=99'))

        self.assertIsNone(self.official_gate.match(name='故宫角楼咖啡'))
        self.assertIsNone(self.official_gate.match(name='沈阳故宫'))
        self.assertIsNone(self.official_gate.match(name='台北故宫博物院'))
        self.assertIsNone(self.official_gate.match(name='北京路步行街'))


class LioV4TurnsEngineAndRouterTests(unittest.TestCase):
    def test_post_v2_turns_32byte_hmac_idempotency_and_409_conflict(self) -> None:
        clock = _ManualClock(5000.0)
        engine = V4TurnEngine(
            mac_key=b'k' * 32,
            mono_clock_ms=clock,
            wall_clock=lambda: datetime(2026, 12, 26, 14, 0, tzinfo=ZoneInfo('Asia/Shanghai')),
        )
        scope = 'acct:u:test'
        req = _make_turn_req(request_id='req-idem-1', memory_epoch=None)
        mac = compute_request_mac(b'k' * 32, scope, req)
        self.assertIsInstance(mac, bytes)
        self.assertEqual(len(mac), 32)

        r1 = engine.create_turn(scope, req)
        self.assertFalse(r1.idempotent_replay)
        self.assertIsNone(r1.memory_epoch)
        binding = engine.get_binding(scope, r1.turn_id)
        self.assertEqual(len(binding.request_mac), 32)

        r2 = engine.create_turn(scope, req)
        self.assertTrue(r2.idempotent_replay)
        self.assertEqual(r2.turn_id, r1.turn_id)
        self.assertEqual(r2.run_ref, r1.run_ref)

        with self.assertRaises(RequestIdConflictError):
            engine.create_turn(scope, _make_turn_req(request_id='req-idem-1', memory_epoch=0))

        with self.assertRaises(RequestIdConflictError):
            engine.create_turn(scope, _make_turn_req(request_id='req-idem-1', input_ref='msg_different'))

    def test_focus_refs_forbids_raw_chat_or_allergy_prose(self) -> None:
        with self.assertRaises(ValueError):
            FocusRefsInput(subject='我妈有严重花生过敏不能吃辣')
        ok = FocusRefsInput(subject='ref:dish_001', **{'list': 'L7'}, pace='relaxed')
        self.assertEqual(ok.list_ref, 'L7')

    def test_view_generation_anti_hijack_and_late_response_fallback(self) -> None:
        engine = V4TurnEngine(mac_key=b'm' * 32)
        scope = 'acct:u:test'

        turn_a = engine.create_turn(
            scope,
            _make_turn_req(
                request_id='req-a',
                episode_id='ep-a',
                view=ViewGenerationInput(device_alias='ios_1', view_id='main', revision=1),
                focus_refs=FocusRefsInput(selection='venue_a'),
            ),
        )
        self.assertTrue(turn_a.focus_applied)
        self.assertEqual(turn_a.active_view_revision, 1)

        turn_b = engine.create_turn(
            scope,
            _make_turn_req(
                request_id='req-b',
                episode_id='ep-b',
                view=ViewGenerationInput(device_alias='ios_1', view_id='main', revision=2),
                focus_refs=FocusRefsInput(selection='venue_b'),
            ),
        )
        self.assertTrue(turn_b.focus_applied)
        self.assertEqual(turn_b.active_view_revision, 2)

        late_turn = engine.create_turn(
            scope,
            _make_turn_req(
                request_id='req-a-late',
                episode_id='ep-a',
                view=ViewGenerationInput(device_alias='ios_1', view_id='main', revision=1),
                focus_refs=FocusRefsInput(selection='venue_a'),
            ),
        )
        self.assertFalse(late_turn.focus_applied)
        self.assertTrue(late_turn.routed_to_origin_task)
        self.assertEqual(late_turn.active_view_revision, 2)
        self.assertEqual(late_turn.active_focus_frame_id, turn_b.focus_frame_id)

        late_res = engine.resolve_late_response(
            scope, device_alias='ios_1', view_id='main', response_revision=1, turn_id=turn_a.turn_id
        )
        self.assertFalse(late_res['focus_applied'])
        self.assertTrue(late_res['routed_to_origin_task'])
        self.assertEqual(late_res['active_episode_id'], 'ep-b')

    def test_turn_events_cursor_reconciler_tombstones_single_terminal_and_410_gone(self) -> None:
        clock = _ManualClock(10_000.0)
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u:test', epoch=1)
        engine = V4TurnEngine(mac_key=b't' * 32, fence_authorizer=fence, permits=fence.permits, mono_clock_ms=clock)
        scope = 'acct:u:test'

        created = engine.create_turn(scope, _make_turn_req(request_id='req-stream-1', memory_epoch=1))
        tid = created.turn_id

        clock.advance(80.0)
        engine.append_event(scope, tid, 'status', {'label': 'Checking places…'})
        replay_after_status = engine.replay_events(scope, tid, after_seq=0)
        self.assertIsNone(replay_after_status.timing.t_useful_ms)
        self.assertFalse(replay_after_status.timing.has_useful_output)
        self.assertEqual(replay_after_status.timing.status_events_count, 1)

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
        self.assertEqual(rec.pending_seqs, (4,))

        resumed = engine.replay_events(scope, tid, after_seq=rec.resume_after_seq)
        self.assertEqual([e.seq for e in resumed.events], [3, 4])
        self.assertEqual([e.seq for e in rec.ingest(resumed.events[0])], [3, 4])
        self.assertEqual(rec.ingest(resumed.events[1]), [])
        self.assertEqual([e.seq for e in rec.applied_events], [1, 2, 3, 4])

        fence.revoke_roots(scope, ('root_a',))
        reauth = engine.replay_events(scope, tid, after_seq=0)
        self.assertEqual(reauth.events[1].seq, 2)
        self.assertTrue(reauth.events[1].tombstone)
        self.assertIsNone(reauth.events[1].payload)
        self.assertEqual(reauth.events[2].seq, 3)
        self.assertFalse(reauth.events[2].tombstone)
        self.assertEqual(reauth.events[2].payload, {'text': 'Venue B'})

        with self.assertRaises(TurnAccessDeniedError):
            engine.replay_events('acct:v:other', tid, after_seq=0)

        engine.expire_cursor(scope, tid, new_min_retained_seq=3)
        with self.assertRaises(CursorExpiredError):
            engine.replay_events(scope, tid, after_seq=0)
        self.assertEqual([e.seq for e in engine.replay_events(scope, tid, after_seq=2).events], [3, 4])

    def test_fastapi_v2_turns_router_http_contract_sse_409_410_and_tenant_isolation(self) -> None:
        clock = _ManualClock(2000.0)
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch('acct:u', epoch=1)
        engine = V4TurnEngine(mac_key=b'r' * 32, fence_authorizer=fence, permits=fence.permits, mono_clock_ms=clock)

        app = FastAPI()
        app.include_router(create_v2_turns_router(engine))
        client = TestClient(app)

        headers_u = {'X-CJ-Account-Scope': 'acct:u'}
        headers_v = {'X-CJ-Account-Scope': 'acct:v'}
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

        mutated = dict(body, input_ref='in_mutated')
        r_conflict = client.post('/v2/turns', json=mutated, headers=headers_u)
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
        self.assertEqual(r_gone.json()['error']['code'], 'CURSOR_EXPIRED')
        snapshot_url = r_gone.json()['error']['snapshot_url']

        r_snap = client.get(snapshot_url, headers=headers_u)
        self.assertEqual(r_snap.status_code, 200)
        self.assertEqual(r_snap.json()['turn_id'], tid)
        self.assertEqual(len(r_snap.json()['events']), 3)

        bad_edit = dict(body, request_id='http-req-edit-no-j', mode='edit', journey_id=None)
        self.assertEqual(client.post('/v2/turns', json=bad_edit, headers=headers_u).status_code, 422)

    def test_dispatch_permit_coordinator_serializes_exclusive_withdrawal_against_shared_readers(self) -> None:
        permits = DispatchPermitCoordinator()
        timeline: list[str] = []
        reader_entered = threading.Event()
        release_reader = threading.Event()
        writer_started = threading.Event()

        def shared_reader() -> None:
            with permits.shared('acct:race'):
                timeline.append('reader_enter')
                reader_entered.set()
                release_reader.wait(timeout=5)
                timeline.append('reader_exit')

        def exclusive_writer() -> None:
            reader_entered.wait(timeout=5)
            writer_started.set()
            with permits.exclusive('acct:race'):
                timeline.append('writer_enter')
                timeline.append('writer_exit')

        t_r = threading.Thread(target=shared_reader)
        t_w = threading.Thread(target=exclusive_writer)
        t_r.start()
        t_w.start()
        writer_started.wait(timeout=5)
        threading.Event().wait(0.03)
        self.assertNotIn('writer_enter', timeline)
        release_reader.set()
        t_r.join(timeout=5)
        t_w.join(timeout=5)
        self.assertEqual(timeline, ['reader_enter', 'reader_exit', 'writer_enter', 'writer_exit'])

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


if __name__ == '__main__':
    unittest.main()
