"""Offline unit & adversarial mutation tests for App Store 10-locale ASO metadata & 6 CPP configs.

Usage:
    pytest -p no:cacheprovider tooling/release/test_aso_metadata.py
    python3 -B -m unittest -v tooling.release.test_aso_metadata
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest
import unicodedata

from tooling.release.aso import validate_aso


class LiveAsoAndCppConfigTests(unittest.TestCase):
    def setUp(self):
        self.meta = validate_aso.load_json_strict(validate_aso.DEFAULT_METADATA_PATH)
        self.cpp = validate_aso.load_json_strict(validate_aso.DEFAULT_CPP_PATH)
        self.app_flags = validate_aso.load_json_strict(validate_aso.APP_FLAGS_PATH)

    def test_live_configs_pass_all_checks(self):
        report = validate_aso.run_validation()
        self.assertTrue(report['ok'], f"Live ASO/CPP validation failed: {report['violations']}")
        self.assertEqual(report['violation_count'], 0)
        self.assertEqual(report['metadata_metrics']['required_10_present'], 10)
        self.assertEqual(report['metadata_metrics']['spec_expansion_present'], 2)
        self.assertEqual(report['metadata_metrics']['locales_count'], 12)
        self.assertEqual(report['cpp_metrics']['cpp_count'], 6)

    def test_cli_exit_zero_and_json_output(self):
        self.assertEqual(validate_aso.main([]), 0)

    def test_all_10_required_plus_2_expansion_locales_meet_exact_apple_limits(self):
        locales = self.meta['locales']
        for loc in validate_aso.EXPECTED_ALL_LOCALES:
            self.assertIn(loc, locales)
            entry = locales[loc]
            self.assertLessEqual(len(entry['app_name']), 30, f'{loc}.app_name')
            self.assertLessEqual(len(entry['subtitle']), 30, f'{loc}.subtitle')
            self.assertLessEqual(len(entry['keywords']), 100, f'{loc}.keywords chars')
            self.assertLessEqual(len(entry['promotional_text']), 170, f'{loc}.promotional_text')
            self.assertLessEqual(len(entry['description']), 4000, f'{loc}.description')
            self.assertLessEqual(len(entry['whats_new']), 4000, f'{loc}.whats_new')
            if loc in validate_aso.LATIN_LOCALES:
                self.assertLessEqual(len(entry['keywords'].encode('utf-8')), 100, f'{loc}.keywords UTF-8 bytes')
            else:
                fb = entry['keywords_100b_fallback']
                self.assertIsInstance(fb, str)
                self.assertLessEqual(len(fb.encode('utf-8')), 100, f'{loc}.keywords_100b_fallback UTF-8 bytes')

    def test_six_cpps_have_zero_cross_keyword_overlap_and_safe_aasa_links(self):
        seen: set[str] = set()
        self.assertEqual(len(self.cpp['packs']), 6)
        for pack in self.cpp['packs']:
            kws = [k.strip().lower() for k in pack['target_keywords'].split(',')]
            for kw in kws:
                self.assertNotIn(kw, seen, f'overlapping CPP keyword {kw!r}')
                seen.add(kw)
            self.assertTrue(pack['app_deep_link_url'].startswith('https://go2china.space/plan?'))
            self.assertNotIn('/concierge', pack['web_landing_url'])
            self.assertNotIn('/checkout', pack['web_landing_url'])
            self.assertEqual(len(pack['screenshots']), 6)
            for scr in pack['screenshots']:
                self.assertLessEqual(len(scr['ocr_headline']), 48)


class AdversarialValidatorMutationTests(unittest.TestCase):
    def setUp(self):
        self.base_meta = validate_aso.load_json_strict(validate_aso.DEFAULT_METADATA_PATH)
        self.base_cpp = validate_aso.load_json_strict(validate_aso.DEFAULT_CPP_PATH)
        self.app_flags = validate_aso.load_json_strict(validate_aso.APP_FLAGS_PATH)

    def _meta_checks(self, mutated: dict) -> set[str]:
        viols, _ = validate_aso.validate_aso_metadata(mutated, app_flags=self.app_flags)
        return {v.check for v in viols}

    def _cpp_checks(self, mutated: dict) -> set[str]:
        viols, _ = validate_aso.validate_cpp_config(mutated, valid_locales=set(self.base_meta['locales'].keys()))
        return {v.check for v in viols}

    def test_rejects_apple_character_and_byte_overflows(self):
        # Name > 30
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['app_name'] = 'Go2China: Super Long China Name'
        self.assertIn('asc_limit', self._meta_checks(m))

        # Subtitle > 30
        m = copy.deepcopy(self.base_meta)
        m['locales']['fr-FR']['subtitle'] = 'Alipay, Sans Visa, Train, eSIM!'
        self.assertIn('asc_limit', self._meta_checks(m))

        # Keywords > 100 chars
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = ','.join(f'word{i}' for i in range(25))
        self.assertIn('asc_limit', self._meta_checks(m))

        # Latin keywords <= 100 chars but > 100 UTF-8 bytes (classic es-MX accent trap!)
        m = copy.deepcopy(self.base_meta)
        m['locales']['es-MX']['keywords'] = (
            "Pekín,Shanghái,240h,WeChat,12306,metro,taxi,alergia,offline,mapa,traductor,Chengdu,Xi'an,Halal,DiDi"
        )
        self.assertEqual(len(m['locales']['es-MX']['keywords']), 99)
        self.assertEqual(len(m['locales']['es-MX']['keywords'].encode('utf-8')), 101)
        self.assertIn('asc_byte_limit', self._meta_checks(m))

        # Multi-byte fallback > 100 bytes
        m = copy.deepcopy(self.base_meta)
        m['locales']['ja']['keywords_100b_fallback'] = m['locales']['ja']['keywords']
        self.assertIn('asc_byte_limit', self._meta_checks(m))

        # Promotional text > 170 chars
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['promotional_text'] = 'A' * 171
        self.assertIn('asc_limit', self._meta_checks(m))

        # Description > 4000 chars
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['description'] += '\n' + ('x' * 2500)
        self.assertIn('asc_limit', self._meta_checks(m))

        # What's New > 4000 chars
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['whats_new'] = 'Release note ' * 350
        self.assertIn('asc_limit', self._meta_checks(m))

    def test_rejects_keyword_spaces_duplicates_and_name_subtitle_overlap(self):
        # Space after comma
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = m['locales']['en-US']['keywords'].replace(',', ', ', 1)
        self.assertIn('keyword_hygiene', self._meta_checks(m))

        # Duplicate keyword
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = 'Beijing,beijing,Shanghai,eSIM,12306,WeChat,train,metro,allergy,offline,DiDi'
        self.assertIn('keyword_hygiene', self._meta_checks(m))

        # Keyword overlaps with subtitle ("Alipay")
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = 'Beijing,Shanghai,Alipay,12306,WeChat,train,metro,allergy,offline,DiDi,Halal'
        self.assertIn('keyword_overlap', self._meta_checks(m))

    def test_rejects_all_nine_compliance_redlines(self):
        cases = [
            ('apple_3_1_1', 'Subscribe on our website for cheaper web pricing.'),
            ('vpn_gfw', 'Built-in VPN to bypass GFW firewall cleanly.'),
            ('vpn_gfw', '内置翻墙梯子科学上网工具。'),
            ('clinical_rx', 'Provides clinical diagnosis and prescription recommendations.'),
            ('false_guarantee', 'We guarantee entry at every China port.'),
            ('fake_goods', 'Find replica bags and fake market bargains in Shanghai.'),
            ('fake_goods', '推荐假货高仿市场攻略。'),
            ('unlimited_promise', 'Enjoy unlimited AI chat messages every day.'),
            ('unlimited_promise', '不限次无限使用 AI 对话。'),
            ('adr_0018', 'Paid placement and hospital kickback referrals available.'),
            ('adr_0018', '提供故宫黄牛票代抢服务。'),
            ('https_only', 'Visit http://go2china.space/support for details.'),
            ('competitor_trademark', 'Better than TripAdvisor and Google Maps in China.'),
            ('pii_leak', 'Contact traveler@gmail.com or 138-1234-5678 in Room 1204.'),
            ('secret_leak', 'Token sk-live1234567890abcdef for testing.'),
        ]
        for expected_check, snippet in cases:
            with self.subTest(expected=expected_check, snippet=snippet):
                m = copy.deepcopy(self.base_meta)
                m['locales']['en-US']['description'] = m['locales']['en-US']['description'] + '\n' + snippet
                self.assertIn(expected_check, self._meta_checks(m))

    def test_rejects_handoff_partner_in_discovery_slot(self):
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = 'Beijing,Shanghai,Trip.com,12306,WeChat,train,metro,allergy,offline,DiDi,Halal'
        self.assertIn('trademark_slot', self._meta_checks(m))

    def test_rejects_missing_locale_placeholders_english_copy_and_utf8_anomalies(self):
        # Missing mandatory locale
        m = copy.deepcopy(self.base_meta)
        del m['locales']['ko']
        self.assertIn('locale_coverage', self._meta_checks(m))

        # Placeholder leak
        m = copy.deepcopy(self.base_meta)
        m['locales']['ja']['whats_new'] += ' TODO'
        self.assertIn('placeholder', self._meta_checks(m))

        # Untranslated English copy in non-English locale
        m = copy.deepcopy(self.base_meta)
        m['locales']['fr-FR']['promotional_text'] = m['locales']['en-US']['promotional_text']
        checks = self._meta_checks(m)
        self.assertIn('untranslated_copy', checks)
        self.assertIn('english_leak', checks)

        # Zero-width invisible character
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['subtitle'] = 'Alipay,\u200b 240h Visa'
        self.assertIn('utf8_hygiene', self._meta_checks(m))

        # NFD decomposed Unicode
        m = copy.deepcopy(self.base_meta)
        m['locales']['fr-FR']['keywords'] = unicodedata.normalize('NFD', m['locales']['fr-FR']['keywords'])
        self.assertIn('utf8_hygiene', self._meta_checks(m))

        # UTF-8 BOM rejection on strict JSON load
        with tempfile.TemporaryDirectory() as tmp:
            bom_file = Path(tmp) / 'bom.json'
            bom_file.write_bytes(b'\xef\xbb\xbf{}')
            with self.assertRaises(ValueError):
                validate_aso.load_json_strict(bom_file)

    def test_rejects_cpp_keyword_overlap_ocr_overflow_and_checkout_links(self):
        # Cross-CPP keyword overlap
        c = copy.deepcopy(self.base_cpp)
        c['packs'][1]['target_keywords'] = c['packs'][1]['target_keywords'].replace('cashless China', 'China visa free')
        self.assertIn('cpp_keyword_overlap', self._cpp_checks(c))

        # OCR headline > 48 chars
        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['screenshots'][0]['ocr_headline'] = 'A' * 49
        self.assertIn('ocr_limit', self._cpp_checks(c))

        # Forbidden /concierge URL in web_landing_url or app_deep_link_url (Apple 3.1.1 / AASA guard)
        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['web_landing_url'] = 'https://go2china.space/concierge'
        self.assertIn('apple_3_1_1', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['app_deep_link_url'] = 'https://go2china.space/checkout?cpp=cpp-5-canton-fair-yiwu-business'
        checks = self._cpp_checks(c)
        self.assertIn('apple_3_1_1', checks)
        self.assertIn('deep_link', checks)

        # Unknown target locale
        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['target_locales'].append('ar-SA')
        self.assertIn('cpp_locales', self._cpp_checks(c))

        # Plain http:// URL in official references
        c = copy.deepcopy(self.base_cpp)
        c['official_references'].append('http://ticket.dpm.org.cn/')
        self.assertIn('https_only', self._cpp_checks(c))

    def test_rejects_storefront_drift_hotline_drift_review_contradiction_and_dup_json_keys(self):
        # Removing CHN from excluded_storefronts must fail
        m = copy.deepcopy(self.base_meta)
        m['app_identity']['excluded_storefronts'] = []
        checks = self._meta_checks(m)
        self.assertIn('storefront_policy', checks)
        self.assertIn('app_flags_sync', checks)

        # Activating v1.1 Trip Pass preview in v1.0.0 must fail
        m = copy.deepcopy(self.base_meta)
        m['v1_1_trip_pass_preview']['active_in_v1_0'] = True
        self.assertIn('v1_boundary', self._meta_checks(m))

        # Contradictory review_status vs native_reviewed must fail
        m = copy.deepcopy(self.base_meta)
        m['locales']['ja']['native_reviewed'] = True
        self.assertIn('review_meta', self._meta_checks(m))

        # Missing hotline (12367) or injected foreign emergency (911) must fail
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['description'] = m['locales']['en-US']['description'].replace('12367', '911')
        checks = self._meta_checks(m)
        self.assertIn('mandatory_hotlines', checks)
        self.assertIn('foreign_emergency', checks)

        # Duplicate JSON keys rejected by load_json_strict & CLI exits 1 on bad file
        with tempfile.TemporaryDirectory() as tmp:
            dup_file = Path(tmp) / 'dup.json'
            dup_file.write_text('{"a": 1, "a": 2}\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                validate_aso.load_json_strict(dup_file)
            self.assertEqual(
                validate_aso.main(['--metadata', str(dup_file), '--cpp', str(validate_aso.DEFAULT_CPP_PATH), '--no-app-flags']),
                1,
            )


if __name__ == '__main__':
    unittest.main()
