"""Comprehensive unit & PostgreSQL 17 RLS tests for Build 114 Proactive 2.0 (Refs #2969).

Runs under both `unittest discover` (`scripts/test.py`) and `pytest`.
Zero real outbound network calls and zero paid API spend (`$0`).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import jwt

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))

from cj_api.proactive2 import (
    ALL_SCENARIO_IDS,
    APNS_BUNDLE_ID,
    APNS_LIVE_ACTIVITY_TOPIC,
    BEIJING_TZ,
    PROACTIVE_SUPPORTED_LOCALES,
    SCENARIO_REGISTRY,
    ApnsAuthConfig,
    ApnsContractError,
    ApnsDryRunDispatcher,
    ApnsTokenProvider,
    DispatchHistoryRecord,
    InvalidTransitionError,
    Proactive2ComplianceError,
    Proactive2DisabledError,
    Proactive2PrivacyError,
    Proactive2Service,
    Proactive2Switches,
    SubDayContext,
    UserProactivePreferences,
    assert_compliant_copy,
    assert_valid_transition,
    assert_zero_pii_payload,
    build_alert_envelope,
    build_live_activity_envelope,
    compute_s09_fire_time_cst,
    derive_micro_states,
    evaluate_delivery_gate,
    evaluate_s01_flight_delay_midnight,
    evaluate_s02_weather_indoor_swap,
    evaluate_s03_ticket_drop_alarm15,
    evaluate_s04_checkout_eve_luggage,
    evaluate_s05_transit_240h_exit,
    evaluate_s06_hsr_t45_live_activity,
    evaluate_s07_esim_low_data,
    evaluate_s08_venue_conflict_48h,
    evaluate_s09_departure_tax_refund,
    evaluate_s10_landing_first_hour,
    export_schema_b_pack,
    extract_estimated_arrival_cst,
    find_proactive_pii_reason,
    generate_activity_id,
    generate_advisory_id,
    generate_event_id,
    generate_token_id,
    is_in_quiet_hours,
    load_verified_attraction_rules,
    next_quiet_end,
    official_only_venue_ids,
    rank_neutral_indoor_alternatives,
    validate_deep_link,
    validate_envelope_dry_run,
    validate_gate_code,
    validate_live_activity_content_state,
    validate_platform_color,
)

MIGRATION_UP = ROOT / 'backend/migrations/0087_proactive_2_0.sql'
MIGRATION_DOWN = ROOT / 'backend/migrations/down/0087_proactive_2_0.down.sql'

VALID_APNS_TOKEN = 'a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90'
VALID_INSTALL_HASH = '8f4e2a1c9b0d7e6f5a4b3c2d1e0f9a8b'


def _generate_ephemeral_ec_p256_pem() -> tuple[str, str]:
    """Generate an ephemeral test-only EC P-256 keypair in memory (never committed to repo)."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode('ascii')
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode('ascii')
    return priv_pem, pub_pem


class TestMigration0087Static(unittest.TestCase):
    def test_migration_0087_static_invariants_and_zero_0086_touch(self) -> None:
        self.assertTrue(MIGRATION_UP.is_file(), '0087_proactive_2_0.sql must exist')
        self.assertTrue(MIGRATION_DOWN.is_file(), '0087_proactive_2_0.down.sql must exist')
        self.assertFalse((ROOT / 'backend/migrations/0086_proactive_2_0.sql').exists())

        up_sql = MIGRATION_UP.read_text(encoding='utf-8')
        down_sql = MIGRATION_DOWN.read_text(encoding='utf-8')
        code_only = re.sub(r'--[^\n]*', '', up_sql)

        self.assertNotIn('SECURITY DEFINER', code_only.upper())
        created_tables = re.findall(r'CREATE TABLE public\.(\w+)', code_only)
        self.assertEqual(created_tables, [
            'cj_proactive_device_tokens',
            'cj_proactive_preferences',
            'cj_proactive_events',
            'cj_proactive_advisories',
        ])
        for table in created_tables:
            self.assertIn(f'ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;', up_sql)
            self.assertIn(f'ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY;', up_sql)
            self.assertIn(f"row_security_active('public.{table}')", down_sql)
            self.assertIn(f'DROP TABLE public.{table};', down_sql)

        created_fns = re.findall(r'CREATE FUNCTION public\.([a-z0-9_]+)\(\)', code_only)
        self.assertEqual(len(created_fns), 4)
        search_paths = re.findall(r"SECURITY INVOKER SET search_path = ''", code_only)
        self.assertEqual(len(search_paths), len(created_fns))
        for fn in created_fns:
            self.assertIn(f'DROP FUNCTION public.{fn}();', down_sql)

        # Ensure zero unqualified CREATE TABLE/FUNCTION (deploy/tests/test_hk_migration_qualified.py invariant)
        unqualified = re.findall(
            r'(?is)\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|FUNCTION)\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][\w$]*)\s*[(]',
            code_only,
        )
        self.assertEqual(unqualified, [])

        # Zero PII column definitions in CREATE TABLE DDL (before trigger functions)
        ddl_tables = code_only.split('CREATE FUNCTION')[0].lower()
        for forbidden_col in (
            'passport_no', 'date_of_birth', 'card_number', 'cvv', 'room_number',
            'phone_number', 'full_name', 'dosage_advice', 'hospital_commission',
        ):
            self.assertNotIn(forbidden_col, ddl_tables)


class TestSwitchesAndZeroPII(unittest.TestCase):
    def test_switches_fail_closed_by_default_and_on_invalid_values(self) -> None:
        default_sw = Proactive2Switches.from_env({})
        self.assertFalse(default_sw.proactive_2_enabled)
        self.assertFalse(default_sw.apns_enabled)
        self.assertFalse(default_sw.live_activity_push_enabled)
        with self.assertRaises(Proactive2DisabledError):
            default_sw.require_enabled('user-1')

        # Garbage values fail closed
        bad_sw = Proactive2Switches.from_env({
            'CJ_PROACTIVE_2_ENABLED': 'yes_maybe',
            'CJ_PROACTIVE_APNS_ENABLED': '1',
            'CJ_PROACTIVE_LIVE_ACTIVITY_PUSH': '1',
        })
        self.assertFalse(bad_sw.proactive_2_enabled)
        self.assertFalse(bad_sw.apns_enabled)
        self.assertFalse(bad_sw.live_activity_push_enabled)

        # Malformed subject allowlist fails closed even if main switch is 1
        bad_list = Proactive2Switches.from_env({
            'CJ_PROACTIVE_2_ENABLED': '1',
            'CJ_PROACTIVE_SUBJECTS_JSON': '{not-a-list}',
        })
        self.assertFalse(bad_list.proactive_2_enabled)
        self.assertFalse(bad_list.is_subject_allowed('u1'))

        # Valid subject allowlist gates precisely
        gated = Proactive2Switches.from_env({
            'CJ_PROACTIVE_2_ENABLED': '1',
            'CJ_PROACTIVE_APNS_ENABLED': '1',
            'CJ_PROACTIVE_LIVE_ACTIVITY_PUSH': '0',
            'CJ_PROACTIVE_SUBJECTS_JSON': '["u-beta-1"]',
        })
        self.assertTrue(gated.can_send_apns_alert('u-beta-1'))
        self.assertFalse(gated.can_send_apns_alert('u-other'))
        self.assertFalse(gated.can_send_live_activity_push('u-beta-1'))

    def test_zero_pii_guard_blocks_all_10_plus_categories_and_homoglyphs(self) -> None:
        leaky_strings = [
            'Passport No: E12345678',
            'Ｐａｓｓｐｏｒｔ: \u041512345678',  # Fullwidth + Cyrillic homoglyph E
            'ID 11010119900307123X',
            'Card 4532-0151-1283-0366',
            'CVV: 842',
            'Call +86 138-0013-8000',
            'Mobile 13912345678',
            'Phone (415) 555-0199',
            'Hotel Room 1208A',
            '房号：808',
            'Order E123456789',
            '05车 04F',
            'alice.traveler@example.com',
            'Guest: Zhang San',
            '89860012345678901234',  # ICCID
            'LPA:1$smdp.example.com$MATCHING-ID',
            'Severe peanut allergy alert',
        ]
        for sample in leaky_strings:
            with self.subTest(sample=sample):
                self.assertIsNotNone(find_proactive_pii_reason(sample))
                with self.assertRaises(Proactive2PrivacyError):
                    assert_zero_pii_payload({'note': sample})

        for forbidden_key in (
            'passport_no', 'roomNumber', 'iccid', 'lpa_payload', 'seat_number', 'dateOfBirth', 'dosage_advice',
            'ｐａｓｓｐｏｒｔ', 'Room\u034fNo', 'R\u043e\u043emNo', '房\u200b号',
        ):
            with self.subTest(key=forbidden_key):
                with self.assertRaises(Proactive2PrivacyError):
                    assert_zero_pii_payload({forbidden_key: 'clean'})

        # Combining mark / CGJ evasion in value
        with self.assertRaises(Proactive2PrivacyError):
            assert_zero_pii_payload({'note': 'Room\u034f 1208'})
        with self.assertRaises(Proactive2PrivacyError):
            assert_zero_pii_payload({'note': 'R\u006fo\u0301m 808'})

    def test_deep_link_allowlist_and_opaque_ids(self) -> None:
        self.assertEqual(
            validate_deep_link('go2china://proactive/late-hotel-card'),
            'go2china://proactive/late-hotel-card',
        )
        for bad_url in (
            'https://evil.example/proactive/late-hotel-card',
            'go2china://proactive/late-hotel-card?room=808',
            'go2china://proactive/late-hotel-card#frag',
            'go2china://user:pass@proactive/late-hotel-card',
            'go2china://proactive:80/late-hotel-card',
            'go2china://proactive/unknown-route',
        ):
            with self.subTest(url=bad_url):
                with self.assertRaises(Proactive2PrivacyError):
                    validate_deep_link(bad_url)

        for gen in (generate_token_id, generate_event_id, generate_advisory_id, generate_activity_id):
            generated = gen()
            assert_zero_pii_payload({'token_id': generated})

        self.assertEqual(validate_gate_code('14b'), '14B')
        self.assertEqual(validate_platform_color('GREEN'), 'green')
        with self.assertRaises(Proactive2PrivacyError):
            validate_gate_code('Room 14B')
        with self.assertRaises(Proactive2PrivacyError):
            validate_platform_color('pink')

    def test_compliance_copy_blocks_vpn_gfw_and_medical_dosage(self) -> None:
        for bad in (
            '一键翻墙直连', '翻\u200b墙', 'bypass GFW with VPN', 'ＶＰＮ', 'V\u0420N',
            'data routing region HK', '推荐用药剂量 500mg',
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(Proactive2ComplianceError):
                    assert_compliant_copy(bad)


class TestRegistryAnd8LangParity(unittest.TestCase):
    def test_all_10_scenarios_registered_with_8_languages_and_schema_b_export(self) -> None:
        self.assertEqual(tuple(SCENARIO_REGISTRY.keys()), ALL_SCENARIO_IDS)
        self.assertEqual(len(SCENARIO_REGISTRY), 10)
        for sid, spec in SCENARIO_REGISTRY.items():
            for loc in PROACTIVE_SUPPORTED_LOCALES:
                self.assertTrue(spec.localized_title(loc).strip(), f'{sid} missing title {loc}')
                self.assertTrue(spec.localized_body(loc).strip(), f'{sid} missing body {loc}')
                self.assertTrue(spec.localized_cta(loc).strip(), f'{sid} missing cta {loc}')
            self.assertGreaterEqual(len(spec.sources), 1)
            for src in spec.sources:
                self.assertTrue(src.url.startswith('https://'), src.url)
            self.assertGreater(spec.expires_on, spec.checked_on)

        # S04 must default to inApp (Apple Review 4.5.4)
        self.assertEqual(SCENARIO_REGISTRY['S04'].default_level, 'inApp')

        pack = export_schema_b_pack()
        self.assertEqual(len(pack['entries']), 10)
        # Verify 49 attraction rules & 30 official-only partner_links=False venues loaded
        rules = load_verified_attraction_rules()
        self.assertGreaterEqual(len(rules), 49)
        self.assertGreaterEqual(len(official_only_venue_ids()), 30)


class TestTenScenarioEvaluators(unittest.TestCase):
    def test_s01_flight_delay_midnight(self) -> None:
        est = extract_estimated_arrival_cst({'FlightArrtimeReadyDate': '2026-12-31 01:25:00'})
        self.assertIsNotNone(est)
        planned = datetime(2026, 12, 30, 22, 40, tzinfo=BEIJING_TZ)
        now = datetime(2026, 12, 30, 21, 0, tzinfo=BEIJING_TZ)

        cand = evaluate_s01_flight_delay_midnight(
            flight_code='CA982',
            planned_arrival=planned,
            estimated_arrival=est,
            has_saved_hotel_tonight=True,
            now=now,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand.scenario_id, 'S01')
        self.assertTrue(cand.bypass_quiet_hours)
        self.assertEqual(cand.payload['delay_minutes'], 165)
        self.assertIsNone(cand.payload['free_late_hold_guaranteed'])

        # Without saved hotel -> does not trigger
        self.assertIsNone(evaluate_s01_flight_delay_midnight(
            flight_code='CA982',
            planned_arrival=planned,
            estimated_arrival=est,
            has_saved_hotel_tonight=False,
            now=now,
        ))
        # Minor daytime delay -> does not trigger
        self.assertIsNone(evaluate_s01_flight_delay_midnight(
            flight_code='CA982',
            planned_arrival=datetime(2026, 12, 30, 14, 0, tzinfo=BEIJING_TZ),
            estimated_arrival=datetime(2026, 12, 30, 15, 0, tzinfo=BEIJING_TZ),
            has_saved_hotel_tonight=True,
            now=datetime(2026, 12, 30, 12, 0, tzinfo=BEIJING_TZ),
        ))
        # P2-1: Already expired flight past D+1 06:00 CST -> returns None
        self.assertIsNone(evaluate_s01_flight_delay_midnight(
            flight_code='CA982',
            planned_arrival=planned,
            estimated_arrival=est,
            has_saved_hotel_tonight=True,
            now=datetime(2026, 12, 31, 6, 30, tzinfo=BEIJING_TZ),
        ))

    def test_s02_weather_indoor_swap_and_zero_commission_ranking(self) -> None:
        now = datetime(2026, 7, 18, 12, 30, tzinfo=BEIJING_TZ)
        stop_at = datetime(2026, 7, 18, 14, 0, tzinfo=BEIJING_TZ)
        indoor_pool = [
            {'place_id': 'p_mall', 'city_id': 'beijing', 'district_zh': '东城区', 'subcategory': 'mall', 'distance_km': 0.8, 'name_zh': '王府中环', 'name_en': 'WF Central'},
            {'place_id': 'p_museum', 'city_id': 'beijing', 'district_zh': '东城区', 'subcategory': 'museum', 'distance_km': 1.2, 'partner_links': False, 'closed_weekdays': ['monday'], 'name_zh': '国家博物馆', 'name_en': 'National Museum'},
            {'place_id': 'p_closed', 'city_id': 'beijing', 'district_zh': '东城区', 'subcategory': 'museum', 'distance_km': 0.2, 'closed_weekdays': ['saturday'], 'name_zh': '闭馆测试', 'name_en': 'Closed Test'},
        ]
        cand = evaluate_s02_weather_indoor_swap(
            city_id='beijing',
            stop_item_id='item_03',
            stop_subcategory='park',
            stop_starts_at=stop_at,
            now=now,
            district_zh='东城区',
            hourly_next_2h=[{'precipitation_percent': 85, 'condition': 'Heavy Rain', 'temperature_c': 28}],
            indoor_pool=indoor_pool,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        alts = cand.metadata['alternatives']
        self.assertEqual([a['place_id'] for a in alts], ['p_museum', 'p_mall'])
        self.assertTrue(cand.payload['requires_trip_diff_confirmation'])

        # ADR-0018: commission field in ranking input must raise fail-closed
        with self.assertRaises(Proactive2ComplianceError):
            rank_neutral_indoor_alternatives(
                [{'place_id': 'p1', 'city_id': 'beijing', 'subcategory': 'mall', 'commission_rate': 0.15}],
                city_id='beijing',
                district_zh='东城区',
                visit_weekday='saturday',
            )

        # MonthlyCap guard stops triggering at 40,000
        self.assertIsNone(evaluate_s02_weather_indoor_swap(
            city_id='beijing',
            stop_item_id='item_03',
            stop_subcategory='park',
            stop_starts_at=stop_at,
            now=now,
            district_zh='东城区',
            hourly_next_2h=[{'precipitation_percent': 90, 'condition': 'Rainstorm', 'temperature_c': 27}],
            indoor_pool=indoor_pool,
            qweather_monthly_used=40000,
        ))

    def test_s03_ticket_drop_alarm15_official_only(self) -> None:
        # Palace Museum checked_on=2026-12-15 -> review_due=2027-01-14; visit 2027-01-10 -> opens 2027-01-03 20:00 CST -> fires 19:45 CST
        now = datetime(2027, 1, 3, 18, 0, tzinfo=BEIJING_TZ)
        cand = evaluate_s03_ticket_drop_alarm15(
            venue_rule_id='beijing.palace-museum',
            visit_day=date(2027, 1, 10),
            now=now,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand.payload['lead_minutes'], 15)
        self.assertEqual(cand.payload['fire_at_cst'], '2027-01-03T19:45:00+08:00')
        self.assertEqual(cand.payload['opens_at_cst'], '2027-01-03T20:00:00+08:00')
        self.assertEqual(cand.payload['service_fee_cny'], 0)
        self.assertTrue(cand.payload['official_only'])
        self.assertFalse(cand.payload['partner_links'])
        self.assertEqual(cand.payload['official_url'], 'https://ticket.dpm.org.cn/')

        # Stale rule past 30-day review_due does not fire
        self.assertIsNone(evaluate_s03_ticket_drop_alarm15(
            venue_rule_id='beijing.palace-museum',
            visit_day=date(2027, 3, 10),
            now=datetime(2027, 3, 1, 10, 0, tzinfo=BEIJING_TZ),
        ))

    def test_s04_checkout_eve_luggage(self) -> None:
        checkout_day = date(2027, 1, 5)
        now_20 = datetime(2027, 1, 4, 20, 5, tzinfo=BEIJING_TZ)
        cand = evaluate_s04_checkout_eve_luggage(
            city_id='shanghai',
            checkout_day=checkout_day,
            now=now_20,
            promised_delivery_at=datetime(2027, 1, 5, 14, 0, tzinfo=BEIJING_TZ),
            cutoff_at=datetime(2027, 1, 5, 16, 0, tzinfo=BEIJING_TZ),
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand.delivery_channel, 'apns_alert')
        self.assertIsNone(cand.payload['domestic_luggage_flat_fee_cny'])

        # Violating promised_delivery_at < cutoff_at -> rejected
        self.assertIsNone(evaluate_s04_checkout_eve_luggage(
            city_id='shanghai',
            checkout_day=checkout_day,
            now=now_20,
            promised_delivery_at=datetime(2027, 1, 5, 16, 0, tzinfo=BEIJING_TZ),
            cutoff_at=datetime(2027, 1, 5, 16, 0, tzinfo=BEIJING_TZ),
        ))

        # After 21:30 CST -> in_app_only
        late_cand = evaluate_s04_checkout_eve_luggage(
            city_id='shanghai',
            checkout_day=checkout_day,
            now=datetime(2027, 1, 4, 21, 40, tzinfo=BEIJING_TZ),
            promised_delivery_at=None,
            cutoff_at=None,
        )
        self.assertIsNotNone(late_cand)
        assert late_cand is not None
        self.assertEqual(late_cand.delivery_channel, 'in_app_only')

    def test_s05_transit_240h_exit_t24_and_t6_with_stamp_override(self) -> None:
        arrival = date(2027, 1, 1)  # conservative last_allowed_day = 2027-01-10
        # Stamp shortens exit day to 2027-01-09
        t24 = evaluate_s05_transit_240h_exit(
            arrival_day=arrival,
            stamped_exit_day=date(2027, 1, 9),
            now=datetime(2027, 1, 9, 1, 0, tzinfo=BEIJING_TZ),
        )
        self.assertIsNotNone(t24)
        assert t24 is not None
        self.assertEqual(t24.payload['stage'], 't_minus_24h')
        self.assertFalse(t24.bypass_quiet_hours)
        self.assertEqual(t24.delivery_channel, 'in_app_only')

        t6 = evaluate_s05_transit_240h_exit(
            arrival_day=arrival,
            stamped_exit_day=date(2027, 1, 9),
            now=datetime(2027, 1, 9, 18, 30, tzinfo=BEIJING_TZ),
        )
        self.assertIsNotNone(t6)
        assert t6 is not None
        self.assertEqual(t6.payload['stage'], 't_minus_6h')
        self.assertTrue(t6.bypass_quiet_hours)
        self.assertEqual(t6.payload['nia_hotline'], '12367')

        # P2-2: 10 full calendar days stamp (arrival + 10d = 2027-01-11) honored, and overstay flight clamped to statutory deadline
        overstay = evaluate_s05_transit_240h_exit(
            arrival_day=arrival,
            stamped_exit_day=date(2027, 1, 11),
            departure_flight_at=datetime(2027, 1, 12, 10, 0, tzinfo=BEIJING_TZ),
            now=datetime(2027, 1, 11, 19, 0, tzinfo=BEIJING_TZ),
        )
        self.assertIsNotNone(overstay)
        assert overstay is not None
        self.assertTrue(overstay.payload['flight_exceeds_statutory_deadline'])
        self.assertEqual(overstay.payload['exit_deadline_cst'], '2027-01-11T23:59:00+08:00')
        self.assertEqual(overstay.payload['stage'], 't_minus_6h')

    def test_s06_hsr_t45_five_color_live_activity(self) -> None:
        dep = datetime(2027, 1, 2, 10, 0, tzinfo=BEIJING_TZ)
        now = datetime(2027, 1, 2, 9, 15, tzinfo=BEIJING_TZ)
        cand = evaluate_s06_hsr_t45_live_activity(
            train_code='G12',
            departure_at=dep,
            now=now,
            gate_code='14B',
            platform_color='green',
            locale='de-DE',
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand.delivery_channel, 'apns_live_start')
        cs = cand.payload['content_state']
        self.assertEqual(cs['platformColor'], 'green')
        self.assertEqual(cs['gateCode'], '14B')
        self.assertTrue(cs['manualLaneHint'])
        self.assertEqual(cs['languageCode'], 'de')
        self.assertIn('Gate zu -5 Min.', cs['primaryTitle'])
        self.assertIn('Grüne Markierung', cs['secondarySubtitle'])
        self.assertEqual(cs['countdownTargetEpoch'], int((dep - timedelta(minutes=5)).timestamp()))

        # P1-5: All 8 locales produce localized S06 primaryTitle & secondarySubtitle (no English fallback for non-EN)
        en_cand = evaluate_s06_hsr_t45_live_activity(
            train_code='G12', departure_at=dep, now=now, gate_code='14B', platform_color='green', locale='en',
        )
        assert en_cand is not None
        for loc in PROACTIVE_SUPPORTED_LOCALES:
            c_loc = evaluate_s06_hsr_t45_live_activity(
                train_code='G12', departure_at=dep, now=now, gate_code='14B', platform_color='green', locale=loc,
            )
            assert c_loc is not None
            if loc != 'en':
                self.assertNotEqual(c_loc.payload['content_state']['primaryTitle'], en_cand.payload['content_state']['primaryTitle'])
                self.assertNotEqual(c_loc.payload['content_state']['secondarySubtitle'], en_cand.payload['content_state']['secondarySubtitle'])

        # Unknown platform color stays None (never guessed)
        cand_no_color = evaluate_s06_hsr_t45_live_activity(
            train_code='D301',
            departure_at=dep,
            now=now,
            gate_code=None,
            platform_color=None,
        )
        self.assertIsNotNone(cand_no_color)
        assert cand_no_color is not None
        self.assertIsNone(cand_no_color.payload['content_state']['platformColor'])

    def test_s07_esim_low_data_warn_and_critical(self) -> None:
        now = datetime(2027, 1, 3, 14, 0, tzinfo=BEIJING_TZ)
        order_id = 'co_a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'
        warn = evaluate_s07_esim_low_data(
            order_id=order_id, esim_status='IN_USE', remaining_mb=280, total_mb=3000, now=now,
        )
        self.assertIsNotNone(warn)
        assert warn is not None
        self.assertEqual(warn.payload['threshold_tier'], 'warn_20pct')
        self.assertEqual(warn.priority, 'P2')
        self.assertFalse(warn.payload['trigger_offline_vault_refresh'])

        crit = evaluate_s07_esim_low_data(
            order_id=order_id, esim_status='IN_USE', remaining_mb=40, total_mb=3000, now=now,
        )
        self.assertIsNotNone(crit)
        assert crit is not None
        self.assertEqual(crit.payload['threshold_tier'], 'critical_5pct')
        self.assertEqual(crit.priority, 'P1')
        self.assertTrue(crit.payload['trigger_offline_vault_refresh'])

        # Plenty of data -> None
        self.assertIsNone(evaluate_s07_esim_low_data(
            order_id=order_id, esim_status='IN_USE', remaining_mb=1500, total_mb=3000, now=now,
        ))

    def test_s08_venue_conflict_48h_monday_tuesday_holiday_and_advisory(self) -> None:
        # 2027-01-11 is Monday; now = 2027-01-09 09:00 CST (48h before)
        now = datetime(2027, 1, 9, 9, 0, tzinfo=BEIJING_TZ)
        mon = date(2027, 1, 11)
        tue = date(2027, 1, 12)
        wed = date(2027, 1, 13)

        # Palace Museum closed Monday -> triggers with open swap days Tue/Wed
        pm = evaluate_s08_venue_conflict_48h(
            venue_rule_id='beijing.palace-museum',
            visit_day=mon,
            now=now,
            trip_days=(mon, tue, wed),
        )
        self.assertIsNotNone(pm)
        assert pm is not None
        self.assertEqual(pm.payload['conflict_type'], 'monday_closed')
        self.assertEqual(pm.payload['open_swap_days'], ['2027-01-12', '2027-01-13'])
        self.assertTrue(pm.payload['official_only'])

        # On a public holiday, Palace Museum is open -> fail-closed no false positive
        self.assertIsNone(evaluate_s08_venue_conflict_48h(
            venue_rule_id='beijing.palace-museum',
            visit_day=mon,
            now=now,
            is_public_holiday=True,
        ))

        # Counter-example: Sanxingdui open on Monday -> no false positive
        self.assertIsNone(evaluate_s08_venue_conflict_48h(
            venue_rule_id='sichuan.sanxingdui-museum',
            visit_day=mon,
            now=now,
        ))

        # Active unexpired temporary crowd_limit advisory overrides open day
        adv = evaluate_s08_venue_conflict_48h(
            venue_rule_id='beijing.palace-museum',
            visit_day=tue,
            now=datetime(2027, 1, 10, 9, 0, tzinfo=BEIJING_TZ),
            advisories=[{
                'venue_rule_id': 'beijing.palace-museum',
                'advisory_type': 'crowd_limit',
                'effective_from': '2027-01-12T00:00:00+08:00',
                'effective_until': '2027-01-12T23:59:59+08:00',
                'expires_on': '2027-01-20',
                'source_urls': ['https://www.dpm.org.cn/Visit.html'],
            }],
        )
        self.assertIsNotNone(adv)
        assert adv is not None
        self.assertEqual(adv.payload['conflict_type'], 'crowd_limit')

        # P2-3: Dirty advisory (missing https:// source_urls) must NOT swallow routine Monday closure,
        # and multi-day valid advisories must be excluded from open_swap_days.
        dirty_and_multiday = evaluate_s08_venue_conflict_48h(
            venue_rule_id='beijing.palace-museum',
            visit_day=mon,
            now=now,
            trip_days=(mon, tue, wed),
            advisories=[
                {
                    'venue_rule_id': 'beijing.palace-museum',
                    'advisory_type': 'temp_closure',
                    'effective_from': '2027-01-11T00:00:00+08:00',
                    'effective_until': '2027-01-11T23:59:59+08:00',
                    'expires_on': '2027-01-20',
                    'source_urls': ['http://insecure.invalid'],  # invalid!
                },
                {
                    'venue_rule_id': 'beijing.palace-museum',
                    'advisory_type': 'crowd_limit',
                    'effective_from': '2027-01-12T00:00:00+08:00',
                    'effective_until': '2027-01-12T23:59:59+08:00',
                    'expires_on': '2027-01-20',
                    'source_urls': ['https://www.dpm.org.cn/Visit.html'],
                },
            ],
        )
        self.assertIsNotNone(dirty_and_multiday)
        assert dirty_and_multiday is not None
        self.assertEqual(dirty_and_multiday.payload['conflict_type'], 'monday_closed')
        self.assertEqual(dirty_and_multiday.payload['open_swap_days'], ['2027-01-13'])

    def test_s09_departure_tax_refund_quiet_shift(self) -> None:
        # Departure at 10:00 -> T-12h is 22:00 previous night (inside quiet hours) -> shifts to 20:30!
        dep_morning = datetime(2027, 1, 12, 10, 0, tzinfo=BEIJING_TZ)
        shifted = compute_s09_fire_time_cst(dep_morning)
        self.assertEqual(shifted, datetime(2027, 1, 11, 20, 30, tzinfo=BEIJING_TZ))

        # Departure at 15:00 -> T-12h is 03:00 same day (inside quiet hours) -> shifts to 20:30 previous night!
        dep_afternoon = datetime(2027, 1, 12, 15, 0, tzinfo=BEIJING_TZ)
        self.assertEqual(compute_s09_fire_time_cst(dep_afternoon), datetime(2027, 1, 11, 20, 30, tzinfo=BEIJING_TZ))

        cand = evaluate_s09_departure_tax_refund(
            departure_at=dep_morning,
            now=datetime(2027, 1, 11, 20, 30, tzinfo=BEIJING_TZ),
            has_local_receipts=True,
            has_instant_refund_preauth=True,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertTrue(cand.payload['customs_before_checkin_required'])
        self.assertIsNone(cand.payload['preauth_release_bank_days'])

    def test_s10_landing_first_hour_daytime_and_overnight(self) -> None:
        # Too early (5 min) -> None
        self.assertIsNone(evaluate_s10_landing_first_hour(
            arrival_day=date(2027, 1, 1),
            minutes_since_landing=5,
            now=datetime(2027, 1, 1, 14, 5, tzinfo=BEIJING_TZ),
        ))
        day_cand = evaluate_s10_landing_first_hour(
            arrival_day=date(2027, 1, 1),
            minutes_since_landing=20,
            now=datetime(2027, 1, 1, 14, 20, tzinfo=BEIJING_TZ),
        )
        self.assertIsNotNone(day_cand)
        assert day_cand is not None
        self.assertFalse(day_cand.payload['silent_overnight_pin'])
        self.assertEqual(day_cand.payload['foreign_card_fee_free_cny'], 200)
        self.assertEqual(day_cand.payload['registration_deadline_hours'], 24)

        night_cand = evaluate_s10_landing_first_hour(
            arrival_day=date(2027, 1, 1),
            minutes_since_landing=20,
            now=datetime(2027, 1, 1, 23, 45, tzinfo=BEIJING_TZ),
        )
        self.assertIsNotNone(night_cand)
        assert night_cand is not None
        self.assertTrue(night_cand.payload['silent_overnight_pin'])


class TestStateMachineFrequencyCapsAndApns(unittest.TestCase):
    def test_micro_state_derivation_covers_subday_windows(self) -> None:
        states = derive_micro_states(SubDayContext(
            now=datetime(2027, 1, 4, 20, 15, tzinfo=BEIJING_TZ),
            trip_phase='in_china',
            has_ticket_window_24h=True,
            has_visit_48h_audit=True,
            has_midnight_flight_delay=True,
            minutes_since_landing=25,
            minutes_to_hsr_departure=40,
            is_checkout_tomorrow=True,
            transit_240h_remaining_hours=6.0,
            hours_to_international_departure=12.0,
            has_outdoor_stop_within_2h=True,
        ))
        self.assertEqual(set(states), {
            'pre_trip_ticket_window',
            'pre_visit_48h_audit',
            'inbound_delay_midnight',
            'landing_first_hour',
            'pre_hsr_t45',
            'checkout_eve_20',
            'transit_240h_exit_window',
            'departure_t12',
            'in_trip_active_day',
        })
        self.assertEqual(
            derive_micro_states(SubDayContext(now=datetime(2027, 1, 10, 12, 0, tzinfo=BEIJING_TZ), trip_phase='ended')),
            ('idle',),
        )

    def test_quiet_hours_freq_caps_negative_feedback_and_mute(self) -> None:
        prefs = UserProactivePreferences(
            scope='scope-u1',
            remote_push_enabled=True,
            live_activity_push_enabled=True,
        )
        # 23:00 CST is in quiet hours (22:00..07:30)
        night = datetime(2027, 1, 5, 23, 0, tzinfo=BEIJING_TZ)
        self.assertTrue(is_in_quiet_hours(night, prefs))
        self.assertEqual(next_quiet_end(night, prefs), datetime(2027, 1, 6, 7, 30, tzinfo=BEIJING_TZ))

        # P2 weather deferred until 07:30 if expires later
        quiet_decision = evaluate_delivery_gate(
            scenario_id='S02',
            priority='P2',
            dedupe_key='weather:1',
            requested_channel='apns_alert',
            now=night,
            expires_at=datetime(2027, 1, 6, 12, 0, tzinfo=BEIJING_TZ),
            prefs=prefs,
        )
        self.assertEqual(quiet_decision.state, 'SUPPRESSED_QUIET')
        self.assertEqual(quiet_decision.scheduled_at, datetime(2027, 1, 6, 7, 30, tzinfo=BEIJING_TZ))

        # P1 S01 bypasses quiet hours
        p1_decision = evaluate_delivery_gate(
            scenario_id='S01',
            priority='P1',
            dedupe_key='flight:1',
            requested_channel='apns_alert',
            now=night,
            expires_at=datetime(2027, 1, 6, 6, 0, tzinfo=BEIJING_TZ),
            prefs=prefs,
        )
        self.assertEqual(p1_decision.state, 'DISPATCH_PENDING')

        # 60m rolling cap for P2/P3
        noon = datetime(2027, 1, 6, 12, 0, tzinfo=BEIJING_TZ)
        recent_p2 = DispatchHistoryRecord(
            scenario_id='S08', priority='P2', dedupe_key='prev', dispatched_at=noon - timedelta(minutes=25),
        )
        cap_hourly = evaluate_delivery_gate(
            scenario_id='S02',
            priority='P2',
            dedupe_key='weather:2',
            requested_channel='apns_alert',
            now=noon,
            expires_at=noon + timedelta(hours=3),
            prefs=prefs,
            history=(recent_p2,),
        )
        self.assertEqual(cap_hourly.state, 'SUPPRESSED_CAP')
        self.assertEqual(cap_hourly.reason, 'hourly_p2_p3_cap_1_reached')

        # Daily P2+P3 cap = 4
        four_p2 = tuple(
            DispatchHistoryRecord(
                scenario_id='S02', priority='P2', dedupe_key=f'd:{i}',
                dispatched_at=datetime(2027, 1, 6, 8 + i, 0, tzinfo=BEIJING_TZ),
            )
            for i in range(4)
        )
        cap_daily = evaluate_delivery_gate(
            scenario_id='S08',
            priority='P2',
            dedupe_key='d:5',
            requested_channel='apns_alert',
            now=datetime(2027, 1, 6, 15, 0, tzinfo=BEIJING_TZ),
            expires_at=datetime(2027, 1, 6, 18, 0, tzinfo=BEIJING_TZ),
            prefs=prefs,
            history=four_p2,
        )
        self.assertEqual(cap_daily.state, 'SUPPRESSED_CAP')
        self.assertEqual(cap_daily.reason, 'daily_p2_p3_cap_4_reached')

        # Daily hard cap = 6 (even for P1)
        six_all = tuple(
            DispatchHistoryRecord(
                scenario_id='S01', priority='P1', dedupe_key=f'all:{i}',
                dispatched_at=datetime(2027, 1, 6, 8 + i, 0, tzinfo=BEIJING_TZ),
            )
            for i in range(6)
        )
        cap_all = evaluate_delivery_gate(
            scenario_id='S01',
            priority='P1',
            dedupe_key='all:7',
            requested_channel='apns_alert',
            now=datetime(2027, 1, 6, 16, 0, tzinfo=BEIJING_TZ),
            expires_at=datetime(2027, 1, 6, 20, 0, tzinfo=BEIJING_TZ),
            prefs=prefs,
            history=six_all,
        )
        self.assertEqual(cap_all.state, 'SUPPRESSED_CAP')
        self.assertEqual(cap_all.reason, 'daily_hard_cap_6_reached')

        # P1-3: P0 crisis is exempt from daily hard cap of 6
        p0_exempt = evaluate_delivery_gate(
            scenario_id='S05',
            priority='P0',
            dedupe_key='crisis:p0',
            requested_channel='apns_alert',
            now=datetime(2027, 1, 6, 16, 0, tzinfo=BEIJING_TZ),
            expires_at=datetime(2027, 1, 6, 20, 0, tzinfo=BEIJING_TZ),
            prefs=prefs,
            history=six_all,
        )
        self.assertEqual(p0_exempt.state, 'DISPATCH_PENDING')

        # P1-3: in_app_only history records do NOT consume remote push daily/hourly quota
        six_in_app = tuple(
            DispatchHistoryRecord(
                scenario_id='S10', priority='P2', dedupe_key=f'ia:{i}',
                dispatched_at=datetime(2027, 1, 6, 11, 40 + i, tzinfo=BEIJING_TZ),
                delivery_channel='in_app_only',
            )
            for i in range(6)
        )
        not_blocked = evaluate_delivery_gate(
            scenario_id='S02',
            priority='P2',
            dedupe_key='weather:notblocked',
            requested_channel='apns_alert',
            now=noon,
            expires_at=noon + timedelta(hours=3),
            prefs=prefs,
            history=six_in_app,
        )
        self.assertEqual(not_blocked.state, 'DISPATCH_PENDING')

        # P2-5: Non-consecutive dismisses separated by feedback_action=None must NOT trip 72h cooldown
        non_consec = (
            DispatchHistoryRecord(
                scenario_id='S02', priority='P2', dedupe_key='nc:1',
                dispatched_at=noon - timedelta(hours=30),
                feedback_action='dismissed', feedback_at=noon - timedelta(hours=29),
            ),
            DispatchHistoryRecord(
                scenario_id='S02', priority='P2', dedupe_key='nc:2',
                dispatched_at=noon - timedelta(hours=15),
                feedback_action=None,
            ),
            DispatchHistoryRecord(
                scenario_id='S02', priority='P2', dedupe_key='nc:3',
                dispatched_at=noon - timedelta(hours=5),
                feedback_action='dismissed', feedback_at=noon - timedelta(hours=4),
            ),
        )
        nc_res = evaluate_delivery_gate(
            scenario_id='S02',
            priority='P2',
            dedupe_key='nc:4',
            requested_channel='apns_alert',
            now=noon,
            expires_at=noon + timedelta(hours=3),
            prefs=prefs,
            history=non_consec,
        )
        self.assertEqual(nc_res.state, 'DISPATCH_PENDING')

        # 2 consecutive dismisses -> 72h cooldown & downgrade suggestion
        dismissed_twice = (
            DispatchHistoryRecord(
                scenario_id='S02', priority='P2', dedupe_key='dis:1',
                dispatched_at=noon - timedelta(hours=30),
                feedback_action='dismissed', feedback_at=noon - timedelta(hours=29),
            ),
            DispatchHistoryRecord(
                scenario_id='S02', priority='P2', dedupe_key='dis:2',
                dispatched_at=noon - timedelta(hours=10),
                feedback_action='dismissed', feedback_at=noon - timedelta(hours=9),
            ),
        )
        cool = evaluate_delivery_gate(
            scenario_id='S02',
            priority='P2',
            dedupe_key='dis:3',
            requested_channel='apns_alert',
            now=noon,
            expires_at=noon + timedelta(hours=3),
            prefs=prefs,
            history=dismissed_twice,
        )
        self.assertEqual(cool.state, 'SUPPRESSED_CAP')
        self.assertEqual(cool.reason, 'negative_feedback_72h_cooldown')
        self.assertTrue(cool.suggest_in_app_downgrade)

        with self.assertRaises(InvalidTransitionError):
            assert_valid_transition('EXPIRED', 'DISPATCHED')

    def test_apns_es256_jwt_cache_and_live_activity_push_to_start_contract(self) -> None:
        priv_pem, pub_pem = _generate_ephemeral_ec_p256_pem()
        fake_now = [1_700_000_000.0]
        auth_cfg = ApnsAuthConfig(key_id='KEY1234567', team_id='TEAM123456', private_key_pem=priv_pem)
        # P1-4: ApnsAuthConfig repr never exposes private key PEM
        self.assertNotIn('PRIVATE KEY', repr(auth_cfg))
        provider = ApnsTokenProvider(auth_cfg, clock=lambda: fake_now[0])
        tok1 = provider.get_bearer_token()
        fake_now[0] += 1800  # +30 min -> still cached
        self.assertEqual(provider.get_bearer_token(), tok1)
        fake_now[0] += 1000  # +46.6 min -> rotates cleanly
        tok2 = provider.get_bearer_token()
        self.assertNotEqual(tok1, tok2)
        # P2-4: Clock rollback forces immediate rotation instead of serving future-iat cached token
        fake_now[0] -= 500
        tok3 = provider.get_bearer_token()
        self.assertNotEqual(tok2, tok3)

        decoded = jwt.decode(tok3, pub_pem, algorithms=['ES256'])
        self.assertEqual(decoded['iss'], 'TEAM123456')

        now = datetime(2027, 1, 2, 9, 15, tzinfo=BEIJING_TZ)
        dep = datetime(2027, 1, 2, 10, 0, tzinfo=BEIJING_TZ)
        cand = evaluate_s06_hsr_t45_live_activity(
            train_code='G12', departure_at=dep, now=now, gate_code='14B', platform_color='green',
        )
        assert cand is not None
        env = build_live_activity_envelope(
            device_token=VALID_APNS_TOKEN,
            apns_env='sandbox',
            event_kind='start',
            activity_id=cand.payload['activity_id'],
            dedupe_key=cand.dedupe_key,
            priority='P1',
            timestamp=now,
            expires_at=cand.expires_at,
            content_state=cand.payload['content_state'],
            stale_date=cand.expires_at,
            dismissal_date=cand.expires_at,
            alert_title_loc_key='PROACTIVE_S06_TITLE',
            alert_body_loc_key='PROACTIVE_S06_BODY',
            bearer_token=tok2,
        )
        self.assertEqual(env.headers['apns-topic'], APNS_LIVE_ACTIVITY_TOPIC)
        self.assertEqual(env.headers['apns-push-type'], 'liveactivity')
        self.assertEqual(env.headers['apns-priority'], '10')
        # P1-4: ApnsEnvelope repr never exposes raw device token or bearer JWT
        env_repr = repr(env)
        self.assertNotIn(VALID_APNS_TOKEN, env_repr)
        self.assertNotIn(tok2, env_repr)
        dry = validate_envelope_dry_run(env)
        self.assertEqual(dry.status, 'dry_run_valid')
        self.assertLess(dry.envelope_bytes, 1500)

        # P2-4: NaN rejected fail-closed & languageCode normalized
        with self.assertRaises(ApnsContractError):
            build_alert_envelope(
                device_token=VALID_APNS_TOKEN,
                apns_env='sandbox',
                scenario_id='S01',
                dedupe_key='nan:1',
                priority='P1',
                expires_at=dep,
                title_loc_key='T',
                body_loc_key='B',
                g2c_payload={'deep_link': 'go2china://proactive/late-hotel-card', 'bad_num': float('nan')},
            )
        norm_state = validate_live_activity_content_state({**cand.payload['content_state'], 'languageCode': 'de-DE'})
        self.assertEqual(norm_state['languageCode'], 'de')

        # Update & End contracts validate cleanly
        upd_env = build_live_activity_envelope(
            device_token=VALID_APNS_TOKEN,
            apns_env='production',
            event_kind='update',
            activity_id=cand.payload['activity_id'],
            dedupe_key=cand.dedupe_key,
            priority='P2',
            timestamp=now + timedelta(minutes=25),
            expires_at=cand.expires_at,
            content_state={**cand.payload['content_state'], 'progress': 0.78},
        )
        self.assertEqual(validate_envelope_dry_run(upd_env).status, 'dry_run_valid')

        # Oversized payload (>4096 bytes) fails closed
        with self.assertRaises(ApnsContractError):
            build_alert_envelope(
                device_token=VALID_APNS_TOKEN,
                apns_env='sandbox',
                scenario_id='S01',
                dedupe_key='oversize:1',
                priority='P1',
                expires_at=dep,
                title_loc_key='T',
                body_loc_key='B',
                g2c_payload={'deep_link': 'go2china://proactive/late-hotel-card', 'pad': 'x' * 4200},
            )

    def test_service_end_to_end_410_revocation_mute_and_erasure(self) -> None:
        switches = Proactive2Switches.from_env({
            'CJ_PROACTIVE_2_ENABLED': '1',
            'CJ_PROACTIVE_APNS_ENABLED': '1',
            'CJ_PROACTIVE_LIVE_ACTIVITY_PUSH': '1',
        })
        responses: list[tuple[int, dict[str, str], str]] = [
            (503, {}, 'ServiceUnavailable'),
            (410, {'apns-id': '11111111-2222-3333-4444-555555555555'}, 'Unregistered'),
        ]
        dispatcher = ApnsDryRunDispatcher(
            dry_run=False,
            transport=lambda url, hdrs, body: responses.pop(0),
        )
        svc = Proactive2Service(switches=switches, dispatcher=dispatcher)
        now = datetime(2026, 12, 30, 21, 0, tzinfo=BEIJING_TZ)
        scope = 'local:https://local.g2c.invalid:proactive-u1'
        svc.set_preferences(UserProactivePreferences(
            scope=scope, remote_push_enabled=True, live_activity_push_enabled=True,
        ))
        reg = svc.register_push_token(
            scope=scope,
            device_install_hash=VALID_INSTALL_HASH,
            token_kind='alert',
            apns_token=VALID_APNS_TOKEN,
            apns_env='sandbox',
            locale='de-DE',
            now=now,
        )
        self.assertEqual(reg['status'], 'registered')

        cand = evaluate_s01_flight_delay_midnight(
            flight_code='CA982',
            planned_arrival=datetime(2026, 12, 30, 22, 40, tzinfo=BEIJING_TZ),
            estimated_arrival=datetime(2026, 12, 31, 1, 25, tzinfo=BEIJING_TZ),
            has_saved_hotel_tonight=True,
            now=now,
        )
        assert cand is not None
        ev = svc.submit_candidate(scope, cand, now=now)
        # Idempotent re-submit returns same event
        self.assertEqual(svc.submit_candidate(scope, cand, now=now).event_id, ev.event_id)

        # 1st attempt -> 503 retryable
        res1 = svc.dispatch_event(scope, ev.event_id, now=now)
        assert res1 is not None
        self.assertEqual(res1.status, 'retryable_failure')
        self.assertEqual(ev.state, 'FAILED_RETRYABLE')

        # P1-3: Calling dispatch_event before backoff window expires returns None (does not spin)
        self.assertIsNone(svc.dispatch_event(scope, ev.event_id, now=now + timedelta(seconds=10)))
        self.assertEqual(ev.attempt_count, 1)

        # 2nd attempt after backoff -> 410 revokes token immediately & dead-letters event
        res2 = svc.dispatch_event(scope, ev.event_id, now=now + timedelta(minutes=2))
        assert res2 is not None
        self.assertTrue(res2.revoke_token)
        self.assertEqual(ev.state, 'DEAD_LETTER')
        self.assertIsNotNone(svc._tokens[reg['token_id']].revoked_at)

        # P1-3: Quiet-deferred event respects latest pause preference on wake-up (zero APNs call)
        quiet_time = datetime(2027, 1, 5, 23, 0, tzinfo=BEIJING_TZ)
        s02_cand = evaluate_s02_weather_indoor_swap(
            city_id='beijing',
            stop_item_id='q_item',
            stop_subcategory='park',
            stop_starts_at=datetime(2027, 1, 6, 0, 30, tzinfo=BEIJING_TZ),
            now=quiet_time,
            district_zh='东城区',
            hourly_next_2h=[{'precipitation_percent': 85, 'condition': 'Rainstorm', 'temperature_c': 28}],
            indoor_pool=[{'place_id': 'p_m', 'city_id': 'beijing', 'district_zh': '东城区', 'subcategory': 'mall', 'distance_km': 0.5, 'name_zh': '王府中环', 'name_en': 'WF'}],
        )
        assert s02_cand is not None
        # Extend expiry past 07:30 so it queues as SUPPRESSED_QUIET
        from dataclasses import replace as dc_replace
        quiet_cand = dc_replace(s02_cand, expires_at=datetime(2027, 1, 6, 12, 0, tzinfo=BEIJING_TZ))
        q_ev = svc.submit_candidate(scope, quiet_cand, now=quiet_time)
        self.assertEqual(q_ev.state, 'SUPPRESSED_QUIET')
        # User pauses all pushes overnight before 07:30 wake-up
        svc.set_preferences(UserProactivePreferences(
            scope=scope, remote_push_enabled=True, all_push_paused=True,
        ))
        wake_res = svc.dispatch_event(scope, q_ev.event_id, now=datetime(2027, 1, 6, 7, 35, tzinfo=BEIJING_TZ))
        self.assertIsNone(wake_res)
        self.assertEqual(q_ev.delivery_channel, 'in_app_only')

        # P1-3: Active DISPATCH_PENDING remote event reserves rolling 60m quota against concurrent submissions
        svc.set_preferences(UserProactivePreferences(scope=scope, remote_push_enabled=True, all_push_paused=False))
        noon_day = datetime(2027, 1, 7, 12, 0, tzinfo=BEIJING_TZ)
        p2_a = evaluate_s02_weather_indoor_swap(
            city_id='beijing', stop_item_id='p_a', stop_subcategory='park',
            stop_starts_at=datetime(2027, 1, 7, 13, 0, tzinfo=BEIJING_TZ), now=noon_day, district_zh='东城区',
            hourly_next_2h=[{'precipitation_percent': 85, 'condition': 'Rainstorm', 'temperature_c': 28}],
            indoor_pool=[{'place_id': 'p_m', 'city_id': 'beijing', 'district_zh': '东城区', 'subcategory': 'mall', 'distance_km': 0.5, 'name_zh': '王府中环', 'name_en': 'WF'}],
        )
        p2_b = evaluate_s02_weather_indoor_swap(
            city_id='beijing', stop_item_id='p_b', stop_subcategory='park',
            stop_starts_at=datetime(2027, 1, 7, 13, 30, tzinfo=BEIJING_TZ), now=noon_day + timedelta(minutes=10), district_zh='东城区',
            hourly_next_2h=[{'precipitation_percent': 85, 'condition': 'Rainstorm', 'temperature_c': 28}],
            indoor_pool=[{'place_id': 'p_m', 'city_id': 'beijing', 'district_zh': '东城区', 'subcategory': 'mall', 'distance_km': 0.5, 'name_zh': '王府中环', 'name_en': 'WF'}],
        )
        assert p2_a is not None and p2_b is not None
        ev_a = svc.submit_candidate(scope, p2_a, now=noon_day)
        self.assertEqual(ev_a.state, 'DISPATCH_PENDING')
        ev_b = svc.submit_candidate(scope, p2_b, now=noon_day + timedelta(minutes=10))
        self.assertEqual(ev_b.state, 'SUPPRESSED_CAP')
        self.assertEqual(ev_b.reason, 'hourly_p2_p3_cap_1_reached')

        # One-tap mute returns X-Lio-Muted-Reminders token
        mute_res = svc.mute_scenario_one_tap(scope, 'S02', now=now)
        self.assertIn('weather_indoor_swap', mute_res['x_lio_muted_reminders'])

        # Account erasure wipes tokens, preferences & event payloads
        erased = svc.erase_account_data(scope, now=now + timedelta(minutes=5))
        self.assertEqual(erased['tokens_erased'], 1)
        self.assertEqual(erased['preferences_deleted'], 1)
        self.assertEqual(erased['events_erased'], 4)
        self.assertIsNone(svc._tokens[reg['token_id']].apns_token)
        self.assertEqual(ev.payload, {})


def _pg_available() -> bool:
    return shutil.which('postgres') is not None and shutil.which('initdb') is not None


@unittest.skipUnless(_pg_available(), 'postgres binary unavailable in non-PG unit environment')
class TestMigration0087Postgres17RLS(unittest.TestCase):
    """Real PostgreSQL 17 isolated-cluster verification of 0087 up/down, RLS, Zero-PII & cleanup."""

    def test_0087_up_rls_zero_pii_advisory_cleanup_and_reversible_down(self) -> None:
        sys.path.insert(0, str(ROOT / 'scripts'))
        import migrate
        import pg_suites
        import psycopg

        with tempfile.TemporaryDirectory(prefix='g2c-pg0087-') as tmpdir:
            with pg_suites.cluster('proactive0087', port=55497, role='cj_migrate', root=tmpdir) as cfg:
                with psycopg.connect(**cfg, autocommit=True) as conn:
                    migrations = migrate.load()
                    self.assertGreaterEqual(migrations[-1]['version'], 87)
                    migrate.up(conn, migrations, migrations[-1]['version'])

                    scope_a = 'local:https://local.g2c.invalid:proactive-a'
                    scope_b = 'local:https://local.g2c.invalid:proactive-b'
                    for sc in (scope_a, scope_b):
                        conn.execute('INSERT INTO public.cj_message_scope(scope) VALUES (%s) ON CONFLICT DO NOTHING', (sc,))

                    # 1. Cross-tenant RLS isolation & Zero-PII DB trigger as cj_m1_runtime
                    with conn.transaction():
                        conn.execute('SET LOCAL ROLE cj_m1_runtime')
                        conn.execute("SELECT set_config('cj.message_scope', %s, true)", (scope_a,))
                        tid_a = generate_token_id()
                        conn.execute(
                            """
                            INSERT INTO public.cj_proactive_device_tokens
                                (token_id, scope, device_install_hash, token_kind, apns_token, apns_env, locale)
                            VALUES (%s, %s, %s, 'alert', %s, 'sandbox', 'de')
                            """,
                            (tid_a, scope_a, VALID_INSTALL_HASH, VALID_APNS_TOKEN),
                        )
                        conn.execute(
                            """
                            INSERT INTO public.cj_proactive_preferences
                                (scope, remote_push_enabled, enabled_scenarios)
                            VALUES (%s, true, ARRAY['S01','S06'])
                            """,
                            (scope_a,),
                        )
                        eid_a = generate_event_id()
                        conn.execute(
                            """
                            INSERT INTO public.cj_proactive_events
                                (event_id, scope, scenario_id, dedupe_key, priority, state,
                                 delivery_channel, payload_json, expires_at)
                            VALUES (%s, %s, 'S01', 'flight_delay_midnight:CA982:2026-12-30', 'P1',
                                    'DISPATCH_PENDING', 'apns_alert',
                                    '{"schema":"PROACTIVE-PUSH.2","scenario_id":"S01"}'::jsonb,
                                    clock_timestamp() + interval '4 hours')
                            """,
                            (eid_a, scope_a),
                        )
                        # Zero-PII DB trigger rejects nested snake_case, camelCase, NFKC fullwidth, spaced/tabbed,
                        # zero-width, Chinese keys & NFKC/raw scalar PII values
                        for bad_json in (
                            '{"nested":{"room_number":"1208"}}',
                            '{"nested":{"roomNumber":"1208"}}',
                            '{"nested":{"passportNo":"E123"}}',
                            '{"nested":{"cardNumber":"4111"}}',
                            '{"nested":{"fullName":"Jane"}}',
                            '{"nested":{"dob":"1990-01-01"}}',
                            '{"nested":{"房\u200b号":"808"}}',
                            '{"nested":{"房 号":"808"}}',
                            '{"nested":{"ｒｏｏｍ ｎｕｍｂｅｒ":"1208"}}',
                            '{"nested":{"  Passport\\tNumber  ":"E123"}}',
                            '{"nested":{"Ｐａｓｓｐｏｒｔ\u200b Ｎｏ":"E123"}}',
                            '{"nested":{"Guest Name":"Jane"}}',
                            '{"note":"contact alice@example.com"}',
                            '{"note":"ｕｓｅｒ＠ｅｘａｍｐｌｅ．ｃｏｍ"}',
                            '{"note":"LPA:1$smdp.example.com$ABC"}',
                            '{"note":"89860012345678901234"}',
                            '{"note":"call 138-0013-8000"}',
                            '{"note":"１３８００１３８０００"}',
                        ):
                            with self.assertRaises(psycopg.errors.CheckViolation):
                                with conn.transaction():
                                    conn.execute(
                                        """
                                        INSERT INTO public.cj_proactive_events
                                            (event_id, scope, scenario_id, dedupe_key, priority, state,
                                             delivery_channel, payload_json, expires_at)
                                        VALUES (%s, %s, 'S01', %s, 'P1', 'CANDIDATE', 'apns_alert',
                                                %s::jsonb,
                                                clock_timestamp() + interval '1 hour')
                                        """,
                                        (generate_event_id(), scope_a, f'bad:{generate_event_id()}', bad_json),
                                    )
                        # Runtime cannot DELETE or TRUNCATE any proactive table
                        for forbidden_sql in (
                            'DELETE FROM public.cj_proactive_preferences',
                            'DELETE FROM public.cj_proactive_device_tokens',
                            'DELETE FROM public.cj_proactive_events',
                            'TRUNCATE public.cj_proactive_events',
                        ):
                            with self.assertRaises(psycopg.Error):
                                with conn.transaction():
                                    conn.execute(forbidden_sql)

                    # Hard invariant (foundation_pg.py): cj_m1_runtime holds zero DELETE/TRUNCATE table grants
                    # and zero permissive FOR DELETE/ALL policies on cj_proactive_*
                    self.assertEqual(
                        conn.execute(
                            "SELECT count(*) FROM information_schema.role_table_grants "
                            "WHERE grantee = 'cj_m1_runtime' AND privilege_type IN ('DELETE', 'TRUNCATE')"
                        ).fetchone()[0],
                        0,
                    )
                    self.assertEqual(
                        conn.execute(
                            "SELECT count(*) FROM pg_policies "
                            "WHERE schemaname = 'public' AND tablename LIKE 'cj_proactive_%' "
                            "AND 'cj_m1_runtime' = ANY(roles) AND cmd IN ('DELETE', 'ALL') "
                            "AND permissive = 'PERMISSIVE'"
                        ).fetchone()[0],
                        0,
                    )

                    # Switch to scope_b -> must see 0 rows of scope_a
                    with conn.transaction():
                        conn.execute('SET LOCAL ROLE cj_m1_runtime')
                        conn.execute("SELECT set_config('cj.message_scope', %s, true)", (scope_b,))
                        self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_proactive_device_tokens').fetchone()[0], 0)
                        self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_proactive_preferences').fetchone()[0], 0)
                        self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_proactive_events').fetchone()[0], 0)

                    # 2. Advisories: https:// enforced, expired hidden by RLS, runtime read-only
                    adv_live = generate_advisory_id()
                    adv_exp = generate_advisory_id()
                    conn.execute(
                        """
                        INSERT INTO public.cj_proactive_advisories
                            (advisory_id, city_id, venue_rule_id, advisory_type,
                             effective_from, effective_until, title_zh, title_en,
                             summary_zh, summary_en, source_urls, checked_on, expires_on)
                        VALUES
                            (%s, 'beijing', 'beijing.palace-museum', 'crowd_limit',
                             clock_timestamp(), clock_timestamp() + interval '2 days',
                             '限流', 'Crowd limit', '详情', 'Details',
                             ARRAY['https://www.dpm.org.cn/Visit.html'], CURRENT_DATE, CURRENT_DATE + 10),
                            (%s, 'beijing', 'beijing.palace-museum', 'temp_closure',
                             clock_timestamp() - interval '10 days', clock_timestamp() - interval '8 days',
                             '过期', 'Expired', '详情', 'Details',
                             ARRAY['https://www.dpm.org.cn/Visit.html'], CURRENT_DATE - 10, CURRENT_DATE - 1)
                        """,
                        (adv_live, adv_exp),
                    )
                    for bad_urls in (
                        ['http://insecure.example/a'],
                        ['https://localhost/a'],
                        ['https://www.dpm.org.cn/a b'],
                        ['https://www.dpm.org.cn/a\nb'],
                    ):
                        with self.assertRaises(psycopg.errors.CheckViolation):
                            conn.execute(
                                """
                                INSERT INTO public.cj_proactive_advisories
                                    (advisory_id, city_id, advisory_type, effective_from, effective_until,
                                     title_zh, title_en, summary_zh, summary_en, source_urls, checked_on, expires_on)
                                VALUES (%s, 'beijing', 'temp_closure', clock_timestamp(), clock_timestamp() + interval '1 day',
                                        'x', 'x', 'x', 'x', %s, CURRENT_DATE, CURRENT_DATE + 5)
                                """,
                                (generate_advisory_id(), bad_urls),
                            )
                    # P1-2: 2-D source_urls array rejected by array_ndims = 1 CHECK
                    with self.assertRaises(psycopg.errors.CheckViolation):
                        conn.execute(
                            """
                            INSERT INTO public.cj_proactive_advisories
                                (advisory_id, city_id, advisory_type, effective_from, effective_until,
                                 title_zh, title_en, summary_zh, summary_en, source_urls, checked_on, expires_on)
                            VALUES (%s, 'beijing', 'temp_closure', clock_timestamp(), clock_timestamp() + interval '1 day',
                                    'x', 'x', 'x', 'x', ARRAY[ARRAY['https://www.dpm.org.cn/Visit.html']], CURRENT_DATE, CURRENT_DATE + 5)
                            """,
                            (generate_advisory_id(),),
                        )
                    with conn.transaction():
                        conn.execute('SET LOCAL ROLE cj_m1_runtime')
                        conn.execute("SELECT set_config('cj.message_scope', %s, true)", (scope_a,))
                        visible_ids = [r[0] for r in conn.execute('SELECT advisory_id FROM public.cj_proactive_advisories').fetchall()]
                        self.assertEqual(visible_ids, [adv_live])

                    # 3. Down migration refuses while rows exist
                    with self.assertRaises(psycopg.Error):
                        with conn.transaction():
                            conn.execute(MIGRATION_DOWN.read_text(encoding='utf-8'))

                    # 4. Clear all rows (superuser test teardown) -> down reverts cleanly -> re-apply up cleanly
                    conn.execute('DELETE FROM public.cj_proactive_advisories')
                    conn.execute('DELETE FROM public.cj_proactive_events')
                    conn.execute('DELETE FROM public.cj_proactive_preferences')
                    conn.execute('DELETE FROM public.cj_proactive_device_tokens')
                    with conn.transaction():
                        conn.execute(MIGRATION_DOWN.read_text(encoding='utf-8'))

                    leftover = conn.execute(
                        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'cj_proactive_%'"
                    ).fetchall()
                    self.assertEqual(leftover, [])

                    with conn.transaction():
                        conn.execute(MIGRATION_UP.read_text(encoding='utf-8'))
                    restored = sorted(
                        r[0] for r in conn.execute(
                            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'cj_proactive_%'"
                        ).fetchall()
                    )
                    self.assertEqual(restored, [
                        'cj_proactive_advisories',
                        'cj_proactive_device_tokens',
                        'cj_proactive_events',
                        'cj_proactive_preferences',
                    ])


if __name__ == '__main__':
    unittest.main()
