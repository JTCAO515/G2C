"""Build 113-E (#2969): Tests for 8-language GPS-geofenced city audio guide engine MVP."""
from __future__ import annotations

import json
import math
from pathlib import Path
import unittest

from cj_api import audio_guide as ag

ROOT = Path(__file__).resolve().parents[3]


class TestB113EAudioGuide(unittest.TestCase):
    def test_feature_switch_fails_closed_by_default_and_on_invalid_values(self):
        self.assertEqual(ag.SWITCH_AUDIO_GUIDE_ENABLED, 'CJ_AUDIO_GUIDE_ENABLED')
        self.assertFalse(ag.is_audio_guide_enabled({}))
        self.assertFalse(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': 'off'}))
        self.assertFalse(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': 'true'}))
        self.assertFalse(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': '1'}))
        self.assertFalse(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': 'yes'}))
        self.assertFalse(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': ''}))
        self.assertTrue(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': 'on'}))
        self.assertTrue(ag.is_audio_guide_enabled({'CJ_AUDIO_GUIDE_ENABLED': ' ON '}))

        with self.assertRaises(ag.AudioGuideDisabledError):
            ag.require_audio_guide_enabled({})
        with self.assertRaises(ag.AudioGuideDisabledError):
            ag.list_audio_guide_packs(enforce_switch=True, env={})
        with self.assertRaises(ag.AudioGuideDisabledError):
            ag.get_audio_guide_pack('beijing.palace-museum', enforce_switch=True, env={'CJ_AUDIO_GUIDE_ENABLED': 'off'})

        enabled_packs = ag.list_audio_guide_packs(
            enforce_switch=True,
            env={'CJ_AUDIO_GUIDE_ENABLED': 'on'},
            locale='de',
        )
        self.assertEqual(len(enabled_packs), 6)

    def test_fifteen_cities_six_core_packs_and_eight_language_zero_english_fallback(self):
        for expected_city in (
            'beijing', 'shanghai', 'xian',
            'chengdu', 'guangzhou', 'hangzhou', 'suzhou',
            'chongqing', 'guilin', 'hongkong', 'macau',
            'nanjing', 'zhangjiajie', 'lijiang', 'harbin',
            'shenzhen', 'xiamen', 'wuhan',
            'qingdao', 'sanya',
        ):
            self.assertIn(expected_city, ag.AUDIO_GUIDE_CITIES)
        self.assertEqual(len(ag.AUDIO_GUIDE_CITIES), 20)
        self.assertEqual(len(ag.AUDIO_GUIDE_PACKS), 6)
        self.assertEqual(
            [p.pack_id for p in ag.AUDIO_GUIDE_PACKS],
            [
                'beijing.palace-museum',
                'beijing.national-museum',
                'beijing.summer-palace',
                'shanghai.museum',
                'xian.qin-mausoleum-museum',
                'xian.shaanxi-history-museum',
            ],
        )

        # Verify city filtering
        self.assertEqual(len(ag.list_audio_guide_packs(city='beijing')), 3)
        self.assertEqual(len(ag.list_audio_guide_packs(city='shanghai')), 1)
        self.assertEqual(len(ag.list_audio_guide_packs(city='xian')), 2)
        with self.assertRaises(ag.AudioGuideError):
            ag.list_audio_guide_packs(city='atlantis')
        with self.assertRaises(ag.AudioGuideError):
            ag.get_audio_guide_pack('nonexistent.pack')

        # Locale normalization rejects ar and zh-Hant -> safely defaults to 'en'
        for unsupported in ('ar', 'ar-SA', 'zh-Hant', 'zh-TW', 'zh-HK', 'pt-BR', '', None):
            self.assertEqual(ag.normalize_audio_guide_locale(unsupported), 'en')
        self.assertEqual(ag.normalize_audio_guide_locale('zh-Hans'), 'zh')
        self.assertEqual(ag.normalize_audio_guide_locale('de-DE'), 'de')
        self.assertEqual(ag.normalize_audio_guide_locale('ko_KR'), 'ko')

        # Zero English fallback across all 7 non-English languages for every pack, stop, script & notice
        non_en = ('zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
        for notice_map in (
            ag.INDEPENDENT_AUDIO_NOTICE_I18N,
            ag.PRIVACY_ON_DEVICE_NOTICE_I18N,
            ag.PREVIEW_UNLOCK_NOTICE_I18N,
        ):
            self.assertEqual(set(notice_map.keys()), set(ag.SUPPORTED_AUDIO_GUIDE_LOCALES))
            for loc in non_en:
                self.assertNotEqual(notice_map[loc], notice_map['en'], f'Notice fell back to EN for {loc}')

        en_packs = {p['pack_id']: p for p in ag.list_audio_guide_packs(locale='en', is_unlocked=True)}
        for loc in non_en:
            loc_packs = {p['pack_id']: p for p in ag.list_audio_guide_packs(locale=loc, is_unlocked=True)}
            for pack_id, en_pack in en_packs.items():
                lp = loc_packs[pack_id]
                for field in ('title', 'subtitle', 'venue_name', 'official_channel_name', 'official_booking_note'):
                    self.assertTrue(lp[field].strip(), f'{pack_id}.{field} empty for {loc}')
                    self.assertNotEqual(lp[field], en_pack[field], f'{pack_id}.{field} fell back to EN for {loc}')
                for en_stop, loc_stop in zip(en_pack['stops'], lp['stops']):
                    for sfield in ('title', 'summary', 'script'):
                        self.assertIsInstance(loc_stop[sfield], str)
                        self.assertTrue(loc_stop[sfield].strip())
                        self.assertNotEqual(
                            loc_stop[sfield],
                            en_stop[sfield],
                            f'{en_stop["stop_id"]}.{sfield} fell back to EN for {loc}',
                        )

        # Preview gate hides locked stop scripts when is_unlocked=False, exposes preview chapter 1
        locked_pack = ag.get_audio_guide_pack('beijing.palace-museum', locale='en', is_unlocked=False)
        self.assertTrue(locked_pack['stops'][0]['is_preview'])
        self.assertFalse(locked_pack['stops'][0]['locked'])
        self.assertIsInstance(locked_pack['stops'][0]['script'], str)
        self.assertFalse(locked_pack['stops'][1]['is_preview'])
        self.assertTrue(locked_pack['stops'][1]['locked'])
        self.assertIsNone(locked_pack['stops'][1]['script'])

    def test_coordinates_and_official_urls_match_verified_knowledge_base_exactly(self):
        places_by_id: dict[str, dict] = {}
        for city in ('beijing', 'shanghai', 'xian'):
            doc = json.loads((ROOT / f'knowledge/places/{city}.v1.json').read_text(encoding='utf-8'))
            for item in doc['places']:
                places_by_id[item['id']] = item

        rules_doc = json.loads((ROOT / 'knowledge/attractions/booking-rules.v1.json').read_text(encoding='utf-8'))
        rules_by_id = {r['id']: r for r in rules_doc['rules']}

        for pack in ag.AUDIO_GUIDE_PACKS:
            self.assertIn(pack.booking_rule_id, rules_by_id, f'Missing booking rule {pack.booking_rule_id}')
            expected_url = rules_by_id[pack.booking_rule_id]['official_channel']['url']
            self.assertEqual(pack.official_ticket_url, expected_url, f'URL mismatch for {pack.pack_id}')

            for stop in pack.stops:
                self.assertIn(stop.place_id, places_by_id, f'Missing verified place {stop.place_id}')
                gcj = places_by_id[stop.place_id]['location']['gcj02']
                self.assertAlmostEqual(stop.latitude, gcj['lat'], places=6)
                self.assertAlmostEqual(stop.longitude, gcj['lng'], places=6)

    def test_geofence_trigger_hysteresis_debounce_cooldown_and_zero_location_retention(self):
        stops = ag.get_all_geofence_stops()
        self.assertEqual(len(stops), 8)  # 6 primary venues + Jingshan axis + Shanghai People's Square

        state = ag.GeofenceSessionState()
        gugong = next(s for s in stops if s.stop_id == 'bj_gugong_01_axis_gate')
        jingshan = next(s for s in stops if s.stop_id == 'bj_gugong_03_jingshan_axis')

        # 1. Far away (outside all geofences)
        res_far = ag.evaluate_geofence_trigger(
            39.950000, 116.450000, stops=stops, state=state, now_seconds=1000.0
        )
        self.assertEqual(res_far.status, 'outside')
        self.assertIsNone(res_far.triggered_stop_id)
        self.assertFalse(res_far.user_location_retained)
        self.assertFalse(res_far.user_location_uploaded)

        # 2. Exact arrival at Forbidden City Meridian Gate (preview stop) -> triggers immediately
        res_enter = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude, stops=stops, state=state, now_seconds=1010.0
        )
        self.assertEqual(res_enter.status, 'triggered')
        self.assertEqual(res_enter.triggered_stop_id, 'bj_gugong_01_axis_gate')
        self.assertEqual(res_enter.pack_id, 'beijing.palace-museum')
        self.assertEqual(res_enter.distance_meters, 0.0)
        self.assertFalse(res_enter.requires_unlock)

        # Verify ZERO user latitude/longitude stored in state or serialized result
        result_json = json.dumps(res_enter.to_dict(), ensure_ascii=False)
        self.assertNotIn('latitude', result_json)
        self.assertNotIn('longitude', result_json)
        self.assertNotIn('39.917839', result_json)
        self.assertEqual(set(vars(state).keys()), {'active_stop_ids', 'last_triggered_at'})

        # 3. GPS jitter at ~200m from center (outside 180m trigger, inside 240m exit hysteresis) -> debounced!
        # ~0.0018 deg latitude ≈ 200 m north
        jitter_lat = gugong.latitude + 0.0018
        jitter_dist = ag.haversine_meters(jitter_lat, gugong.longitude, gugong.latitude, gugong.longitude)
        self.assertGreater(jitter_dist, gugong.trigger_radius_meters)
        self.assertLess(jitter_dist, gugong.exit_radius_meters)
        res_jitter = ag.evaluate_geofence_trigger(
            jitter_lat, gugong.longitude, stops=stops, state=state, now_seconds=1020.0
        )
        self.assertEqual(res_jitter.status, 'inside_debounced')
        self.assertIn('bj_gugong_01_axis_gate', res_jitter.active_stop_ids)

        # Step back inside 180m while still active -> STILL debounced, never double-triggers!
        res_back_in = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude, stops=stops, state=state, now_seconds=1030.0
        )
        self.assertEqual(res_back_in.status, 'inside_debounced')

        # 4. Walk cleanly past exit hysteresis (~300m away) -> active zone released
        far_lat = gugong.latitude + 0.0027
        res_exit = ag.evaluate_geofence_trigger(
            far_lat, gugong.longitude, stops=stops, state=state, now_seconds=1050.0
        )
        self.assertEqual(res_exit.status, 'outside')
        self.assertNotIn('bj_gugong_01_axis_gate', res_exit.active_stop_ids)

        # 5. Re-enter BEFORE cooldown (180s) expires -> cooldown_suppressed
        res_cd = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude, stops=stops, state=state, now_seconds=1100.0
        )
        self.assertEqual(res_cd.status, 'cooldown_suppressed')

        # Exit again and re-enter AFTER cooldown (1010 + 180 = 1190; use 1250) -> triggers again!
        ag.evaluate_geofence_trigger(far_lat, gugong.longitude, stops=stops, state=state, now_seconds=1200.0)
        res_retrigger = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude, stops=stops, state=state, now_seconds=1250.0
        )
        self.assertEqual(res_retrigger.status, 'triggered')

        # 6. Arrive at locked non-preview geofence (Jingshan Hill) with is_unlocked=False -> locked_preview_only
        res_locked = ag.evaluate_geofence_trigger(
            jingshan.latitude, jingshan.longitude, stops=stops, state=state, now_seconds=1300.0, is_unlocked=False
        )
        self.assertEqual(res_locked.status, 'locked_preview_only')
        self.assertEqual(res_locked.triggered_stop_id, 'bj_gugong_03_jingshan_axis')
        self.assertTrue(res_locked.requires_unlock)

        # Exit and re-arrive with is_unlocked=True -> triggers cleanly
        state.reset()
        res_unlocked = ag.evaluate_geofence_trigger(
            jingshan.latitude, jingshan.longitude, stops=stops, state=state, now_seconds=1400.0, is_unlocked=True
        )
        self.assertEqual(res_unlocked.status, 'triggered')
        self.assertEqual(res_unlocked.triggered_stop_id, 'bj_gugong_03_jingshan_axis')
        self.assertFalse(res_unlocked.requires_unlock)

        # 7. Poor GPS accuracy (> 150m or negative) -> low_accuracy without mutating state
        prev_active = set(state.active_stop_ids)
        res_acc = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude,
            stops=stops, state=state, now_seconds=1450.0,
            horizontal_accuracy_meters=250.0,
        )
        self.assertEqual(res_acc.status, 'low_accuracy')
        self.assertEqual(state.active_stop_ids, prev_active)

        res_neg_acc = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude,
            stops=stops, state=state, now_seconds=1455.0,
            horizontal_accuracy_meters=-1.0,
        )
        self.assertEqual(res_neg_acc.status, 'low_accuracy')

        # 8. WGS-84 input CRS conversion matches GCJ-02 anchor cleanly
        state.reset()
        # Approximate WGS-84 inverse of Shanghai Museum East (31.219913, 121.538745)
        sh_east = next(s for s in stops if s.stop_id == 'sh_museum_01_east_bronzes')
        wgs_lat, wgs_lng = sh_east.latitude, sh_east.longitude
        for _ in range(5):
            g_lat, g_lng = ag.wgs84_to_gcj02(wgs_lat, wgs_lng)
            wgs_lat += sh_east.latitude - g_lat
            wgs_lng += sh_east.longitude - g_lng
        res_wgs = ag.evaluate_geofence_trigger(
            wgs_lat, wgs_lng,
            stops=stops, state=state, now_seconds=1500.0, input_crs='wgs84',
        )
        self.assertEqual(res_wgs.status, 'triggered')
        self.assertEqual(res_wgs.triggered_stop_id, 'sh_museum_01_east_bronzes')
        self.assertIsNotNone(res_wgs.distance_meters)
        assert res_wgs.distance_meters is not None
        self.assertLess(res_wgs.distance_meters, 2.0)

    def test_invalid_coordinates_and_anomalous_radii_fail_closed(self):
        stops = ag.get_all_geofence_stops()
        state = ag.GeofenceSessionState()

        bad_coords = [
            (math.nan, 116.39),
            (39.91, math.nan),
            (math.inf, 116.39),
            (39.91, -math.inf),
            (91.0, 116.39),
            (-90.1, 116.39),
            (39.91, 181.0),
            (39.91, -180.5),
            (True, 116.39),
            ('39.91', 116.39),
        ]
        for lat, lng in bad_coords:
            with self.assertRaises(ag.AudioGuideError, msg=f'Failed to reject ({lat!r}, {lng!r})'):
                ag.haversine_meters(lat, lng, 39.91, 116.39)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError, msg=f'Geofence failed to reject ({lat!r}, {lng!r})'):
                ag.evaluate_geofence_trigger(lat, lng, stops=stops, state=state, now_seconds=100.0)  # type: ignore[arg-type]

        # Anomalous trigger radius (>500m or <20m or NaN) fails closed at schema construction
        sample = stops[0]
        for bad_radius in (5.0, 501.0, 50_000.0, math.nan, math.inf, -10.0):
            with self.assertRaises(ag.AudioGuideError, msg=f'Failed to reject radius {bad_radius!r}'):
                ag.AudioGuideStop(
                    stop_id='bad_stop',
                    pack_id=sample.pack_id,
                    place_id=sample.place_id,
                    order=1,
                    is_preview=True,
                    geofence_enabled=True,
                    latitude=sample.latitude,
                    longitude=sample.longitude,
                    trigger_radius_meters=bad_radius,
                    exit_hysteresis_meters=60.0,
                    duration_seconds=120,
                    titles=sample.titles,
                    summaries=sample.summaries,
                    scripts=sample.scripts,
                )

    def test_adr_0018_zero_ticket_bundling_and_apple_3_1_1_compliance(self):
        # Every built-in pack across all 8 locales enforces official_only=True, partner_links=False, includes_ticket=False
        for loc in ag.SUPPORTED_AUDIO_GUIDE_LOCALES:
            for pack in ag.list_audio_guide_packs(locale=loc, is_unlocked=True):
                self.assertTrue(pack['official_only'])
                self.assertFalse(pack['partner_links'])
                self.assertFalse(pack['includes_ticket'])
                self.assertEqual(pack['adr_0018_attestation']['ticket_commission_rate'], 0.0)
                self.assertFalse(pack['adr_0018_attestation']['includes_admission_ticket'])
                self.assertFalse(pack['adr_0018_attestation']['user_location_uploaded'])
                self.assertFalse(pack['adr_0018_attestation']['user_location_persisted'])
                ag.assert_adr_0018_audio_guide_compliance(pack)
                # Verify zero Apple 3.1.1 steering in any serialized pack text
                ag.assert_no_ios_audio_steering('ios_native', json.dumps(pack, ensure_ascii=False))

        # Negative ADR-0018 compliance checks
        base_pack = ag.get_audio_guide_pack('beijing.palace-museum', locale='en', is_unlocked=True)
        for mutation in (
            {'official_only': False},
            {'partner_links': True},
            {'includes_ticket': True},
            {'official_ticket_url': 'https://www.klook.com/activity/palace-museum'},
            {'official_ticket_url': 'https://www.trip.com/travel-guide/forbidden-city'},
            {'official_ticket_url': 'http://ticket.dpm.org.cn/'},
            {'official_ticket_url': 'https://unverified-scalper.example.com/'},
            {'title': 'Forbidden City Audio Guide + Ticket Bundle'},
            {'subtitle': '含门票代抢票服务'},
        ):
            mutated = dict(base_pack)
            mutated.update(mutation)
            with self.assertRaises(ag.AudioGuideComplianceError, msg=f'Failed to block {mutation!r}'):
                ag.assert_adr_0018_audio_guide_compliance(mutated)

        # Negative Apple 3.1.1 steering checks across all iOS surface aliases
        for surface in ('ios', 'IOS_NATIVE', 'ios_app', 'StoreKit', 'app_store', 'appstore'):
            for steering_copy in (
                'Buy on web at go2china.space/checkout for 0% Apple fee',
                'Unlock cheaper on web: go2china.space/audio',
                '网页购买更便宜，官网直充免苹果税',
            ):
                with self.assertRaises(ag.AudioGuideComplianceError):
                    ag.assert_no_ios_audio_steering(surface, steering_copy)

        # Non-iOS surface passes steering guard (only iOS surfaces are blocked by 3.1.1)
        ag.assert_no_ios_audio_steering('web', 'go2china.space/audio')

    def test_p0_1_adversarial_bypasses_unicode_encoding_userinfo_and_nested_mapping_fields(self):
        # 1. Surface normalization: hyphen, full-width, zero-width Cf all caught
        deeply_encoded = '%61'
        for _ in range(10):
            deeply_encoded = deeply_encoded.replace('%', '%25')
        for surface in ('ios-native', 'iOS_App', 'ｉｏｓ', 'i\u200bos', 'app-store', 'Store-Kit'):
            for payload in (
                'ｂｕｙ　ｏｎ　ｗｅｂ',
                'buy\u200bon\u200bweb',
                'buy-on-web',
                'save_on_web',
                'web-discount',
                'external-payment',
                'go2china.space/%63heckout',
                'go2china.space/%2563heckout',
                '網頁購買更便宜',
                '免蘋果稅',
                '繞過蘋果',
                '0%\u200bApple',
                'búy òñ wéb',
                deeply_encoded,  # excessive nested percent encoding fails closed
            ):
                with self.assertRaises(
                    ag.AudioGuideComplianceError,
                    msg=f'Surface {surface!r} failed to block {payload!r}',
                ):
                    ag.assert_no_ios_audio_steering(surface, payload)

        # Benign strings with literal '%' or negated '不包含门票' must never false-positive
        ag.assert_no_ios_audio_steering('ios_native', '100% On-Device GPS · Zero Location Upload')
        benign_negated = dict(ag.get_audio_guide_pack('beijing.palace-museum', locale='zh', is_unlocked=True))
        benign_negated['extra_note'] = '本导览不包含门票，100% 离线文化讲解'
        ag.assert_adr_0018_audio_guide_compliance(benign_negated)

        # Affirmative '包含门票' and diacritic-obfuscated OTA host must still be caught
        for extra_bypass in ({'extra_note': '本套包含门票'}, {'extra_note': 'klóok.com'}):
            mutated_bypass = dict(benign_negated, **extra_bypass)
            with self.assertRaises(ag.AudioGuideComplianceError):
                ag.assert_adr_0018_audio_guide_compliance(mutated_bypass)

        # 2. ADR-0018 URL userinfo, custom port, invisible chars, backslash, excessive encoding
        base_pack = ag.get_audio_guide_pack('beijing.palace-museum', locale='en', is_unlocked=True)
        for bad_url in (
            'https://ticket.dpm.org.cn@evil.com/',
            'https://user:pass@ticket.dpm.org.cn/',
            'https://ticket.dpm.org.cn:8443/',
            'https://ticket.dpm.org.cn\\@evil.com/',
            'https://ticket.dpm.org.cn/\u200b',
            'https://ticket.dpm.org.cn/?q=' + deeply_encoded,
            'https://ticket.dpm.org.cn/?ref=klook.com',
            'https://ticket.dpm.org.cn/?sub_id%3Dabc',
        ):
            mutated = dict(base_pack, official_ticket_url=bad_url)
            with self.assertRaises(ag.AudioGuideComplianceError, msg=f'Failed to reject URL {bad_url!r}'):
                ag.assert_adr_0018_audio_guide_compliance(mutated)

        # 3. Unscanned nested fields, obfuscated OTA/ticket copy, expanded Chinese 含..门票/联票 regex
        for extra_field in (
            {'extra_cta': {'banner': '含故宫门票'}},
            {'extra_cta': {'banner': '含珍宝馆联票'}},
            {'extra_cta': {'banner': '含\u200b門\u200b票'}},
            {'extra_cta': {'banner': '代\u200b搶\u200b票'}},
            {'extra_cta': {'banner': 'ｋｌｏｏｋ．ｃｏｍ'}},
            {'extra_cta': {'banner': 'ticket-bundle'}},
            {'extra_cta': {'banner': 'includes_ticket'}},
            {'extra_cta': {'banner': '%E4%BB%A3%E6%8A%A2%E7%A5%A8'}},
            {'extra_cta': ['nested', {'deep': '捆綁門票'}]},
        ):
            mutated = dict(base_pack)
            mutated.update(extra_field)
            with self.assertRaises(ag.AudioGuideComplianceError, msg=f'Failed to reject {extra_field!r}'):
                ag.assert_adr_0018_audio_guide_compliance(mutated)

        # 4. stops=None / empty / non-sequence / no preview stop -> AudioGuideComplianceError (never TypeError!)
        for bad_stops in (None, [], 'not-a-list', 123, [{'stop_id': 's1', 'is_preview': False}], ['bad-stop']):
            mutated = dict(base_pack, stops=bad_stops)
            with self.assertRaises(ag.AudioGuideComplianceError, msg=f'Failed to reject stops={bad_stops!r}'):
                ag.assert_adr_0018_audio_guide_compliance(mutated)

    def test_p1_1_taxi_geography_exact_mainland_polygon_zero_shift_for_overseas_and_hkmotw(self):
        # Hong Kong, Macau, Taipei, Seoul, Fukuoka must receive ZERO GCJ-02 shift!
        outside_points = {
            'hong_kong': (22.3193, 114.1694),
            'macau': (22.1987, 113.5439),
            'taipei': (25.0330, 121.5654),
            'seoul': (37.5665, 126.9780),
            'fukuoka': (33.5902, 130.4017),
        }
        for name, (lat, lng) in outside_points.items():
            out_lat, out_lng = ag.wgs84_to_gcj02(lat, lng)
            self.assertEqual((out_lat, out_lng), (lat, lng), f'{name} unexpectedly shifted!')

        # Beijing & Shanghai inside Mainland China DO apply GCJ-02 offset (> 200m).
        for lat, lng in ((39.9178, 116.3970), (31.2199, 121.5387)):
            out_lat, out_lng = ag.wgs84_to_gcj02(lat, lng)
            shift = ag.haversine_meters(lat, lng, out_lat, out_lng)
            self.assertGreater(shift, 200.0)
            self.assertLess(shift, 800.0)

    def test_p1_2_in_place_unlock_stale_pruning_clock_rollback_and_strict_types(self):
        stops = ag.get_all_geofence_stops()
        jingshan = next(s for s in stops if s.stop_id == 'bj_gugong_03_jingshan_axis')
        gugong = next(s for s in stops if s.stop_id == 'bj_gugong_01_axis_gate')
        state = ag.GeofenceSessionState()

        # 1. Hit locked_preview_only -> unlock in place -> immediate next fix triggers without leaving!
        locked_res = ag.evaluate_geofence_trigger(
            jingshan.latitude, jingshan.longitude,
            stops=stops, state=state, now_seconds=2000.0, is_unlocked=False,
        )
        self.assertEqual(locked_res.status, 'locked_preview_only')
        self.assertTrue(locked_res.requires_unlock)
        self.assertNotIn(jingshan.stop_id, state.active_stop_ids)

        unlocked_in_place = ag.evaluate_geofence_trigger(
            jingshan.latitude, jingshan.longitude,
            stops=stops, state=state, now_seconds=2005.0, is_unlocked=True,
        )
        self.assertEqual(unlocked_in_place.status, 'triggered')
        self.assertEqual(unlocked_in_place.triggered_stop_id, jingshan.stop_id)
        self.assertFalse(unlocked_in_place.requires_unlock)

        # 2. Stale active_stop_ids pruned when stop list changes or becomes empty.
        state.active_stop_ids.add('stale_deleted_stop')
        pruned_res = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude,
            stops=(gugong,), state=state, now_seconds=2010.0, is_unlocked=True,
        )
        self.assertNotIn('stale_deleted_stop', pruned_res.active_stop_ids)
        self.assertNotIn(jingshan.stop_id, pruned_res.active_stop_ids)
        self.assertEqual(pruned_res.status, 'triggered')

        empty_res = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude,
            stops=(), state=state, now_seconds=2015.0, is_unlocked=True,
        )
        self.assertEqual(empty_res.status, 'outside')
        self.assertEqual(empty_res.active_stop_ids, ())
        self.assertEqual(state.active_stop_ids, set())

        # 3. Clock rollback (now < last_ts) resets timestamp so trigger is not permanently blocked.
        state.reset()
        first = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude, stops=(gugong,), state=state, now_seconds=5000.0
        )
        self.assertEqual(first.status, 'triggered')
        # Exit zone
        ag.evaluate_geofence_trigger(
            gugong.latitude + 0.004, gugong.longitude, stops=(gugong,), state=state, now_seconds=5010.0
        )
        # Clock rolled back to 100.0 (< 5000.0): must reset stale timestamp and trigger cleanly!
        rollback = ag.evaluate_geofence_trigger(
            gugong.latitude, gugong.longitude, stops=(gugong,), state=state, now_seconds=100.0
        )
        self.assertEqual(rollback.status, 'triggered')

        # 4. Strict Python types reject bool/float/inf/bad stop_id/bad CRS/non-bool is_unlocked.
        sample = stops[0]
        bad_stop_kwargs = [
            {'order': True},
            {'order': 1.5},
            {'order': float('inf')},
            {'duration_seconds': True},
            {'duration_seconds': 120.5},
            {'stop_id': '../escape'},
            {'stop_id': 'bad stop id'},
            {'coordinate_system': 'wgs84'},
            {'is_preview': 'true'},
            {'geofence_enabled': 1},
        ]
        for override in bad_stop_kwargs:
            kwargs = dict(
                stop_id='valid_stop_1',
                pack_id=sample.pack_id,
                place_id=sample.place_id,
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=sample.latitude,
                longitude=sample.longitude,
                trigger_radius_meters=120.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=120,
                titles=sample.titles,
                summaries=sample.summaries,
                scripts=sample.scripts,
                coordinate_system='gcj02',
            )
            kwargs.update(override)
            with self.assertRaises(ag.AudioGuideError, msg=f'Failed to reject {override!r}'):
                ag.AudioGuideStop(**kwargs)  # type: ignore[arg-type]

        for bad_unlocked in ('false', '0', 1, 0, None):
            with self.assertRaises(ag.AudioGuideError):
                ag.list_audio_guide_packs(is_unlocked=bad_unlocked)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError):
                ag.get_audio_guide_pack('beijing.palace-museum', is_unlocked=bad_unlocked)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError):
                ag.evaluate_geofence_trigger(
                    gugong.latitude, gugong.longitude,
                    stops=(gugong,), state=state, now_seconds=3000.0,
                    is_unlocked=bad_unlocked,  # type: ignore[arg-type]
                )

    def test_kb33_corpus_39_tours_336_waypoints_and_15_flagship_8lang_with_bilingual_fallback(self):
        corpus = ag.load_kb33_audio_guide_corpus()
        self.assertEqual(len(corpus.city_packs), 20)
        self.assertEqual(len(corpus.tours), 44)
        self.assertEqual(len(corpus.waypoints_by_id), 372)
        self.assertEqual(len(corpus.geofence_stops), 186)
        self.assertEqual(set(corpus.i18n_sidecars.keys()), {'de', 'es', 'fr', 'ja', 'ko', 'ru'})

        # City tour & geofence breakdown across Wave 1/2/3/4
        self.assertEqual(len(ag.list_kb33_audio_tours(city='beijing')), 5)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='shanghai')), 3)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='xian')), 3)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='chengdu')), 3)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='guangzhou')), 3)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='hangzhou')), 3)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='suzhou')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='chongqing')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='guilin')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='hongkong')), 3)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='macau')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='nanjing')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='zhangjiajie')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='lijiang')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='harbin')), 2)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='shenzhen')), 1)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='xiamen')), 1)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='wuhan')), 1)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='qingdao')), 1)
        self.assertEqual(len(ag.list_kb33_audio_tours(city='sanya')), 1)
        self.assertEqual(len(ag.get_kb33_geofence_stops(city='beijing')), 18)
        self.assertEqual(len(ag.get_kb33_geofence_stops(city='shanghai')), 13)
        self.assertEqual(len(ag.get_kb33_geofence_stops(city='xian')), 10)
        self.assertEqual(len(ag.get_kb33_geofence_stops(tour_id='tour_bj_forbidden_city')), 9)

        # Verify index.v1.json & iOS bundle corpus_sha256 + i18n_sha256 exact parity
        index_doc = json.loads((ROOT / 'knowledge/audio-guides/index.v1.json').read_text(encoding='utf-8'))
        self.assertEqual(corpus.corpus_sha256, index_doc['corpus_sha256'])
        self.assertEqual(corpus.i18n_sha256, index_doc['i18n_sha256'])
        ios_bundle_path = ROOT / 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioAudioGuideTours.v1.json'
        ios_bundle = json.loads(ios_bundle_path.read_text(encoding='utf-8'))
        self.assertEqual(ios_bundle['corpus_sha256'], corpus.corpus_sha256)
        self.assertEqual(ios_bundle['i18n_sha256'], corpus.i18n_sha256)

        # Fail-closed feature switch checks
        with self.assertRaises(ag.AudioGuideDisabledError):
            ag.list_kb33_audio_tours(enforce_switch=True, env={})
        with self.assertRaises(ag.AudioGuideDisabledError):
            ag.get_kb33_audio_tour('tour_bj_forbidden_city', enforce_switch=True, env={'CJ_AUDIO_GUIDE_ENABLED': 'off'})
        with self.assertRaises(ag.AudioGuideDisabledError):
            ag.build_audio_guide_offline_pack('beijing', enforce_switch=True, env={'CJ_AUDIO_GUIDE_ENABLED': 'true'})

        enabled_tours = ag.list_kb33_audio_tours(enforce_switch=True, env={'CJ_AUDIO_GUIDE_ENABLED': 'on'}, locale='ja')
        self.assertEqual(len(enabled_tours), 44)

        # 8-language UI copy tables must have ZERO English fallback across all 7 non-EN locales
        non_en = ('zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
        for table in (
            ag.KB33_SCRIPT_FALLBACK_NOTICE_I18N,
            ag.KB33_OFFICIAL_ONLY_BADGE_I18N,
            ag.KB33_TICKET_SEPARATE_BADGE_I18N,
            *ag.KB33_MOBILITY_MODE_LABELS_I18N.values(),
            *ag.KB33_DIFFICULTY_LABELS_I18N.values(),
        ):
            self.assertEqual(set(table.keys()), set(ag.SUPPORTED_AUDIO_GUIDE_LOCALES))
            for loc in non_en:
                self.assertTrue(table[loc].strip())
                self.assertNotEqual(table[loc], table['en'])

        # Flagship Top 3 route uses native German broadcast script (exact match, no EN fallback!) + preview gating
        de_tour_locked = ag.get_kb33_audio_tour('tour_bj_forbidden_city', locale='de', is_unlocked=False)
        self.assertEqual(de_tour_locked['ui_locale'], 'de')
        self.assertEqual(de_tour_locked['script_locale'], 'de')
        self.assertEqual(de_tour_locked['tts_locale'], 'de-DE')
        self.assertFalse(de_tour_locked['is_script_fallback'])
        self.assertIsNone(de_tour_locked['script_fallback_notice'])
        self.assertTrue(de_tour_locked['official_only_venue'])
        self.assertFalse(de_tour_locked['partner_links'])
        self.assertFalse(de_tour_locked['ticket_included'])
        self.assertEqual(len(de_tour_locked['waypoints']), 10)
        self.assertTrue(de_tour_locked['waypoints'][0]['is_preview'])
        self.assertFalse(de_tour_locked['waypoints'][0]['locked'])
        self.assertIsInstance(de_tour_locked['waypoints'][0]['script'], str)
        self.assertNotEqual(de_tour_locked['waypoints'][0]['script'], de_tour_locked['waypoints'][0]['bilingual_scripts']['en'])
        self.assertEqual(set(de_tour_locked['waypoints'][0]['bilingual_scripts'].keys()), {'en', 'zh'})
        self.assertIsInstance(de_tour_locked['waypoints'][0]['insider_fact_or_story'], str)
        self.assertIsInstance(de_tour_locked['waypoints'][0]['insider_fact_or_story_en'], str)
        self.assertIsInstance(de_tour_locked['waypoints'][0]['family_kid_hook_en'], str)
        self.assertIsInstance(de_tour_locked['waypoints'][0]['photo_spot_tip_en'], str)
        self.assertFalse(de_tour_locked['waypoints'][1]['is_preview'])
        self.assertTrue(de_tour_locked['waypoints'][1]['locked'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['script'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['bilingual_scripts'])
        # P1-2: Paid curatorial extras are strictly gated on locked waypoints
        self.assertIsNone(de_tour_locked['waypoints'][1]['insider_fact_or_story'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['family_kid_hook'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['photo_spot_tip'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['insider_fact_or_story_en'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['family_kid_hook_en'])
        self.assertIsNone(de_tour_locked['waypoints'][1]['photo_spot_tip_en'])

        # Non-flagship route safely falls back to EN when ui_locale is German, with transparent notice
        de_fallback_tour = ag.get_kb33_audio_tour('tour_bj_temple_of_heaven', locale='de', is_unlocked=False)
        self.assertEqual(de_fallback_tour['ui_locale'], 'de')
        self.assertEqual(de_fallback_tour['script_locale'], 'en')
        self.assertEqual(de_fallback_tour['tts_locale'], 'en-US')
        self.assertTrue(de_fallback_tour['is_script_fallback'])
        self.assertEqual(de_fallback_tour['script_fallback_notice'], ag.KB33_SCRIPT_FALLBACK_NOTICE_I18N['de'])

        zh_tour_unlocked = ag.get_kb33_audio_tour('tour_xa_terracotta_warriors', locale='zh-Hans', is_unlocked=True)
        self.assertEqual(zh_tour_unlocked['ui_locale'], 'zh')
        self.assertEqual(zh_tour_unlocked['script_locale'], 'zh')
        self.assertFalse(zh_tour_unlocked['is_script_fallback'])
        self.assertIsNone(zh_tour_unlocked['script_fallback_notice'])
        self.assertTrue(zh_tour_unlocked['official_only_venue'])
        self.assertEqual(len(zh_tour_unlocked['waypoints']), 9)
        for wp in zh_tour_unlocked['waypoints']:
            self.assertFalse(wp['locked'])
            self.assertEqual(wp['script'], wp['bilingual_scripts']['zh'])
            self.assertIsInstance(wp['insider_fact_or_story_en'], str)
            self.assertIsInstance(wp['family_kid_hook_en'], str)
            self.assertIsInstance(wp['photo_spot_tip_en'], str)
            self.assertTrue(wp['official_only'])
            self.assertFalse(wp['partner_links'])
            self.assertFalse(wp['ticket_included'])

        # P0-1: Zero internal engineering codes in traveler-facing copy across all 39 tours & 336 waypoints
        import re
        internal_code_re = re.compile(
            r'(?:ADR-\d+|B11[0-9](?:-?[A-Z])?|\bKB\d+(?:-W\d)?\b|PR\s*#\d+|\bS[123]\b(?![0-9])|合规红线|医疗红线|\(G2C\)|\bCodex\b|主库|本卡|置信度|置\s*null|待复核)',
            re.IGNORECASE,
        )
        for tour in ag.list_kb33_audio_tours(locale='en', is_unlocked=True, include_waypoints=True):
            for fld in ('title_en', 'title_zh', 'subtitle_en', 'subtitle_zh', 'ticket_notice_en', 'ticket_notice_zh', 'commercial_disclosure'):
                self.assertIsNone(internal_code_re.search(tour[fld]), f'Internal code leaked in {tour["tour_id"]}.{fld}')
            for wp in tour['waypoints']:
                for fld in ('title_en', 'title_zh', 'summary_en', 'summary_zh', 'walking_cue_en', 'walking_cue_zh', 'insider_fact_or_story_en', 'family_kid_hook_en', 'photo_spot_tip_en'):
                    self.assertIsNone(internal_code_re.search(wp[fld]), f'Internal code leaked in {wp["waypoint_id"]}.{fld}')

        # P1-3: Unknown tour / bad city / non-string params / city+tour conflict fail closed with AudioGuideError
        with self.assertRaises(ag.AudioGuideError):
            ag.get_kb33_audio_tour('tour_bj_nonexistent')
        with self.assertRaises(ag.AudioGuideError):
            ag.list_kb33_audio_tours(city='narnia')
        with self.assertRaises(ag.AudioGuideError):
            ag.list_kb33_audio_tours(include_waypoints='yes')  # type: ignore[arg-type]
        for bad_param in (123, ['beijing'], True, '', '   '):
            with self.assertRaises(ag.AudioGuideError):
                ag.list_kb33_audio_tours(city=bad_param)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError):
                ag.get_kb33_audio_tour(bad_param)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError):
                ag.get_kb33_geofence_stops(city=bad_param)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError):
                ag.get_kb33_geofence_stops(tour_id=bad_param)  # type: ignore[arg-type]
            with self.assertRaises(ag.AudioGuideError):
                ag.build_audio_guide_offline_pack(bad_param)  # type: ignore[arg-type]
        with self.assertRaises(ag.AudioGuideError):
            ag.get_kb33_geofence_stops(city='shanghai', tour_id='tour_bj_forbidden_city')
        self.assertEqual(len(ag.get_kb33_geofence_stops(city='beijing', tour_id='tour_bj_forbidden_city')), 9)

    def test_kb33_geofence_projection_and_offline_pack_builder(self):
        # Verify WGS-84 CC0 coordinates project accurately to GCJ-02 and trigger evaluate_geofence_trigger
        fc_stops = ag.get_kb33_geofence_stops(tour_id='tour_bj_forbidden_city')
        self.assertEqual(len(fc_stops), 9)  # wp_bj_fc_07 is indoor null -> excluded from geofence
        self.assertNotIn('wp_bj_fc_07', {s.stop_id for s in fc_stops})

        corpus = ag.load_kb33_audio_guide_corpus()
        wp01 = corpus.waypoints_by_id['wp_bj_fc_01']
        wp02 = corpus.waypoints_by_id['wp_bj_fc_02']
        wp07 = corpus.waypoints_by_id['wp_bj_fc_07']
        self.assertIsNotNone(wp01.coordinates)
        self.assertIsNotNone(wp02.coordinates)
        self.assertIsNone(wp07.coordinates)
        assert wp01.coordinates is not None and wp02.coordinates is not None

        state = ag.GeofenceSessionState()
        # Pass raw WGS-84 GPS fix matching Wikidata Q1140102 -> triggers wp_bj_fc_01 preview immediately!
        res1 = ag.evaluate_geofence_trigger(
            wp01.coordinates.lat,
            wp01.coordinates.lng,
            stops=fc_stops,
            state=state,
            now_seconds=1000.0,
            is_unlocked=False,
            input_crs='wgs84',
        )
        self.assertEqual(res1.status, 'triggered')
        self.assertEqual(res1.triggered_stop_id, 'wp_bj_fc_01')
        self.assertEqual(res1.pack_id, 'tour_bj_forbidden_city')
        self.assertIsNotNone(res1.distance_meters)
        assert res1.distance_meters is not None
        self.assertLess(res1.distance_meters, 1.0)

        # Walk to wp_bj_fc_02 (non-preview) while locked -> locked_preview_only, then unlock in place -> triggered!
        res2_locked = ag.evaluate_geofence_trigger(
            wp02.coordinates.lat,
            wp02.coordinates.lng,
            stops=fc_stops,
            state=state,
            now_seconds=1060.0,
            is_unlocked=False,
            input_crs='wgs84',
        )
        self.assertEqual(res2_locked.status, 'locked_preview_only')
        self.assertEqual(res2_locked.triggered_stop_id, 'wp_bj_fc_02')
        self.assertTrue(res2_locked.requires_unlock)

        res2_unlocked = ag.evaluate_geofence_trigger(
            wp02.coordinates.lat,
            wp02.coordinates.lng,
            stops=fc_stops,
            state=state,
            now_seconds=1065.0,
            is_unlocked=True,
            input_crs='wgs84',
        )
        self.assertEqual(res2_unlocked.status, 'triggered')
        self.assertEqual(res2_unlocked.triggered_stop_id, 'wp_bj_fc_02')

        # Build offline city packs for all 3 cities and verify determinism, checksum, & ADR-0018/3.1.1 compliance
        expected_counts = {
            'beijing': (3, 5, 40, 18),
            'shanghai': (1, 3, 25, 13),
            'xian': (2, 3, 25, 10),
        }
        for city, (flag_n, tour_n, wp_n, geo_n) in expected_counts.items():
            pack_a = ag.build_audio_guide_offline_pack(city, locale='fr', is_unlocked=True)
            pack_b = ag.build_audio_guide_offline_pack(city, locale='fr', is_unlocked=True)
            self.assertEqual(pack_a['pack_sha256'], pack_b['pack_sha256'])
            self.assertEqual(pack_a['schema'], ag.KB33_OFFLINE_PACK_SCHEMA_VERSION)
            self.assertEqual(pack_a['ui_locale'], 'fr')
            self.assertEqual(pack_a['script_locale'], 'en')
            self.assertTrue(pack_a['is_script_fallback'])
            self.assertEqual(pack_a['summary']['flagship_pack_count'], flag_n)
            self.assertEqual(pack_a['summary']['tour_count'], tour_n)
            self.assertEqual(pack_a['summary']['waypoint_count'], wp_n)
            self.assertEqual(pack_a['summary']['kb33_geofence_waypoint_count'], geo_n)
            self.assertEqual(pack_a['adr_0018_attestation']['ticket_commission_rate'], 0.0)
            self.assertFalse(pack_a['compliance']['partner_links'])
            self.assertFalse(pack_a['compliance']['ticket_included'])
            self.assertFalse(pack_a['compliance']['medical_claims'])
            ag.assert_no_ios_audio_steering('ios_native', json.dumps(pack_a, ensure_ascii=False))

    def test_kb33_loader_fails_closed_on_tampering_ota_odbl_and_steering(self):
        import shutil
        import tempfile

        src_root = ROOT / 'knowledge/audio-guides'
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)

            def _fresh_copy() -> Path:
                dst = tmp_root / f'case_{len(list(tmp_root.iterdir()))}'
                shutil.copytree(src_root, dst)
                return dst

            # 1. Tampered index.v1.json SHA-256 fails closed
            c1 = _fresh_copy()
            idx_path = c1 / 'index.v1.json'
            idx = json.loads(idx_path.read_text(encoding='utf-8'))
            idx['corpus_sha256'] = '0' * 64
            idx_path.write_text(json.dumps(idx), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c1)

            # 1b. P0-2: Missing index.v1.json fails closed by default (require_index=True)
            c_missing_idx = _fresh_copy()
            (c_missing_idx / 'index.v1.json').unlink()
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c_missing_idx)

            # 1c. P0-2: Symlinked root, symlinked index.v1.json, and symlinked city pack ALL rejected!
            c_sym_base = _fresh_copy()
            sym_root = tmp_root / 'symlink_root'
            sym_root.symlink_to(c_sym_base)
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=sym_root)

            c_sym_file = _fresh_copy()
            outside_bj = tmp_root / 'outside_beijing.json'
            shutil.copy2(c_sym_file / 'beijing-audio-guide.v1.json', outside_bj)
            (c_sym_file / 'beijing-audio-guide.v1.json').unlink()
            (c_sym_file / 'beijing-audio-guide.v1.json').symlink_to(outside_bj)
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c_sym_file)

            c_sym_idx = _fresh_copy()
            outside_idx = tmp_root / 'outside_index.json'
            shutil.copy2(c_sym_idx / 'index.v1.json', outside_idx)
            (c_sym_idx / 'index.v1.json').unlink()
            (c_sym_idx / 'index.v1.json').symlink_to(outside_idx)
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c_sym_idx)

            # 1d. P0-2: Custom root loads bypass default global LRU cache (zero cache poisoning/eviction)
            default_corpus = ag.load_kb33_audio_guide_corpus()
            before_info = ag._load_default_kb33_corpus_cached.cache_info()
            c_custom = _fresh_copy()
            custom_corpus = ag.load_kb33_audio_guide_corpus(root=c_custom)
            after_info = ag._load_default_kb33_corpus_cached.cache_info()
            self.assertEqual(custom_corpus.corpus_sha256, default_corpus.corpus_sha256)
            self.assertEqual(before_info, after_info)
            self.assertLessEqual(after_info.currsize, 1)

            # 2. Tampered partner_links=True or official_only_venue=False on Forbidden City fails closed
            c2 = _fresh_copy()
            (c2 / 'index.v1.json').unlink()
            bj_path = c2 / 'beijing-audio-guide.v1.json'
            bj = json.loads(bj_path.read_text(encoding='utf-8'))
            bj['tours'][0]['official_only_venue'] = False
            bj_path.write_text(json.dumps(bj, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideComplianceError):
                ag.load_kb33_audio_guide_corpus(root=c2, require_index=False)

            # 3. Unverified OTA / ODbL coordinate license fails closed
            c3 = _fresh_copy()
            (c3 / 'index.v1.json').unlink()
            sh_path = c3 / 'shanghai-audio-guide.v1.json'
            sh = json.loads(sh_path.read_text(encoding='utf-8'))
            sh['entries'][0]['coordinates']['license'] = 'ODbL-1.0'
            sh['entries'][0]['coordinates']['source'] = 'osm:node/12345'
            sh_path.write_text(json.dumps(sh, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideComplianceError):
                ag.load_kb33_audio_guide_corpus(root=c3, require_index=False)

            # 4. Injected Apple 3.1.1 steering copy fails closed
            c4 = _fresh_copy()
            (c4 / 'index.v1.json').unlink()
            xa_path = c4 / 'xian-audio-guide.v1.json'
            xa = json.loads(xa_path.read_text(encoding='utf-8'))
            xa['entries'][0]['walking_cue_en'] = 'Buy on web at go2china.space/checkout for 0% Apple fee!'
            xa_path.write_text(json.dumps(xa, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideComplianceError):
                ag.load_kb33_audio_guide_corpus(root=c4, require_index=False)

            # 5. Unverified http:// or OTA official_sources URL fails closed
            c5 = _fresh_copy()
            (c5 / 'index.v1.json').unlink()
            bj5_path = c5 / 'beijing-audio-guide.v1.json'
            bj5 = json.loads(bj5_path.read_text(encoding='utf-8'))
            bj5['entries'][0]['official_sources'].append('https://www.klook.com/activity/palace-museum')
            bj5_path.write_text(json.dumps(bj5, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideComplianceError):
                ag.load_kb33_audio_guide_corpus(root=c5, require_index=False)

            # 6. Duplicate JSON key fails closed
            c6 = _fresh_copy()
            (c6 / 'index.v1.json').unlink()
            dup_path = c6 / 'beijing-audio-guide.v1.json'
            dup_path.write_text('{"version": 1, "version": 1}', encoding='utf-8')
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c6, require_index=False)

            # 7. Per-city sha256 tampering inside index.v1.json fails closed even if corpus_sha256 left intact
            c7 = _fresh_copy()
            idx7_path = c7 / 'index.v1.json'
            idx7 = json.loads(idx7_path.read_text(encoding='utf-8'))
            idx7['cities'][0]['sha256'] = 'f' * 64
            idx7_path.write_text(json.dumps(idx7), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c7)

            # 8. P0-1 validator blocks internal engineering codes (ADR-0018 / B113 / KB33 / 合规红线) in traveler text
            import importlib.util
            spec = importlib.util.spec_from_file_location('validate_audio_guides', src_root / 'validate_audio_guides.py')
            assert spec is not None and spec.loader is not None
            val_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(val_mod)
            val_errors: list[str] = []
            val_mod.scan_redlines_recursive(
                {'ticket_notice_en': 'ADR-0018 official-only B113-E venue', 'pack_id': 'kb33-audio-guide-beijing'},
                'test.json',
                val_errors,
                check_internal_codes=True,
            )
            self.assertEqual(len(val_errors), 1)
            self.assertIn('internal engineering code', val_errors[0])


if __name__ == '__main__':
    unittest.main()
