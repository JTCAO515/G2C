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

    def test_all_10_required_plus_2_expansion_locales_meet_exact_apple_limits_and_fallbacks(self):
        locales = self.meta['locales']
        self.assertEqual(set(locales.keys()), set(validate_aso.EXPECTED_ALL_LOCALES))
        for loc in validate_aso.EXPECTED_ALL_LOCALES:
            entry = locales[loc]
            self.assertLessEqual(len(entry['app_name']), 30, f'{loc}.app_name')
            self.assertLessEqual(len(entry['subtitle']), 30, f'{loc}.subtitle')
            self.assertLessEqual(len(entry['subtitle_trademark_free_fallback']), 30, f'{loc}.subtitle_tm_free')
            self.assertLessEqual(len(entry['keywords']), 100, f'{loc}.keywords chars')
            self.assertLessEqual(len(entry['keywords_trademark_free_fallback']), 100, f'{loc}.keywords_tm_free chars')
            self.assertLessEqual(len(entry['keywords_trademark_free_fallback'].encode('utf-8')), 100, f'{loc}.keywords_tm_free bytes')
            self.assertLessEqual(len(entry['promotional_text']), 170, f'{loc}.promotional_text')
            self.assertLessEqual(len(entry['description']), 4000, f'{loc}.description')
            self.assertLessEqual(len(entry['whats_new']), 4000, f'{loc}.whats_new')
            if loc in validate_aso.LATIN_LOCALES:
                self.assertLessEqual(len(entry['keywords'].encode('utf-8')), 100, f'{loc}.keywords UTF-8 bytes')
            else:
                fb = entry['keywords_100b_fallback']
                self.assertIsInstance(fb, str)
                self.assertLessEqual(len(fb.encode('utf-8')), 100, f'{loc}.keywords_100b_fallback UTF-8 bytes')
            # P2-1: non-English marketing URLs omit trailing slash to match web/vercel.json
            if not loc.startswith('en-'):
                self.assertFalse(entry['marketing_url'].endswith('/'), f'{loc}.marketing_url trailing slash')

    def test_six_cpps_have_zero_cross_keyword_overlap_safe_aasa_links_and_v1_scope(self):
        seen: set[str] = set()
        self.assertEqual(len(self.cpp['packs']), 6)
        for pack in self.cpp['packs']:
            kws = [k.strip().lower() for k in pack['target_keywords'].split(',')]
            for kw in kws:
                self.assertNotIn(kw, seen, f'overlapping CPP keyword {kw!r}')
                seen.add(kw)
            self.assertEqual(pack['app_deep_link_state'], validate_aso.REQUIRED_APP_DEEP_LINK_STATE)
            self.assertTrue(pack['app_deep_link_url'].startswith('https://go2china.space/plan?'))
            for bad in ('/concierge', '/checkout', '/start', '/layover'):
                self.assertNotIn(bad, pack['web_landing_url'])
                for sec in pack['secondary_web_landing_urls']:
                    self.assertNotIn(bad, sec)
            self.assertEqual(len(pack['screenshots']), 6)
            for scr in pack['screenshots']:
                self.assertLessEqual(len(scr['ocr_headline']), 48)


class AdversarialValidatorMutationTests(unittest.TestCase):
    def setUp(self):
        self.base_meta = validate_aso.load_json_strict(validate_aso.DEFAULT_METADATA_PATH)
        self.base_cpp = validate_aso.load_json_strict(validate_aso.DEFAULT_CPP_PATH)
        self.app_flags = validate_aso.load_json_strict(validate_aso.APP_FLAGS_PATH)

    def _meta_checks(self, mutated: dict) -> set[str]:
        viols, _ = validate_aso.validate_aso_metadata(
            mutated,
            app_flags=self.app_flags,
            web_root=validate_aso.DEFAULT_WEB_ROOT,
        )
        return {v.check for v in viols}

    def _cpp_checks(self, mutated: dict) -> set[str]:
        viols, _ = validate_aso.validate_cpp_config(
            mutated,
            valid_locales=set(self.base_meta['locales'].keys()),
            app_flags=self.app_flags,
            web_root=validate_aso.DEFAULT_WEB_ROOT,
        )
        return {v.check for v in viols}

    # --- P0-1: Fail-closed on empty JSON {} & missing app_flags.json ---
    def test_p0_1_empty_json_and_missing_app_flags_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            empty_meta = tmp_path / 'empty_meta.json'
            empty_cpp = tmp_path / 'empty_cpp.json'
            empty_meta.write_text('{}\n', encoding='utf-8')
            empty_cpp.write_text('{}\n', encoding='utf-8')
            report = validate_aso.run_validation(
                metadata_path=empty_meta,
                cpp_path=empty_cpp,
                app_flags_path=tmp_path / 'nonexistent_app_flags.json',
                web_root=validate_aso.DEFAULT_WEB_ROOT,
            )
            self.assertFalse(report['ok'])
            checks = {v['check'] for v in report['violations']}
            self.assertIn('schema', checks)
            self.assertIn('cpp_count', checks)
            self.assertIn('app_flags_missing', checks)

            # Live files with missing app_flags_path must also fail closed
            report_missing_flags = validate_aso.run_validation(
                metadata_path=validate_aso.DEFAULT_METADATA_PATH,
                cpp_path=validate_aso.DEFAULT_CPP_PATH,
                app_flags_path=tmp_path / 'missing.json',
            )
            self.assertFalse(report_missing_flags['ok'])
            self.assertIn('app_flags_missing', {v['check'] for v in report_missing_flags['violations']})

    # --- P0-2: NFKC full-width & Unicode Cf/Cc/Cs/Co invisible obfuscation cannot bypass redlines ---
    def test_p0_2_nfkc_fullwidth_and_invisible_unicode_cannot_bypass_redlines(self):
        # Full-width ASCII VPN, http://, Unlimited, TripAdvisor, Stripe
        obfuscations = [
            ('vpn_gfw', 'Built-in ＶＰＮ for travel.'),
            ('vpn_gfw', 'Built-in V\u00adP\u2060N with soft hyphen and word joiner.'),
            ('https_only', 'Visit ｈｔｔｐ：／／go2china.space/support now.'),
            ('unlimited_promise', 'Enjoy Ｕｎｌｉｍｉｔｅｄ chat access.'),
            ('competitor_trademark', 'Better than ＴｒｉｐＡｄｖｉｓｏｒ guides.'),
            ('apple_3_1_1', 'Pay at ｃｈｅｃｋｏｕｔ．ｓｔｒｉｐｅ．ｃｏｍ today.'),
            ('pii_leak', 'Call １３８－１２３４－５６７８ anytime.'),
        ]
        for expected_check, payload in obfuscations:
            with self.subTest(expected=expected_check, payload=payload):
                m = copy.deepcopy(self.base_meta)
                m['locales']['en-US']['description'] += '\n' + payload
                self.assertIn(expected_check, self._meta_checks(m))

        # Invisible Cf/variation selector characters rejected by utf8_hygiene
        for ch_name, ch in (
            ('soft_hyphen', '\u00ad'),
            ('word_joiner', '\u2060'),
            ('combining_grapheme_joiner', '\u034f'),
            ('arabic_letter_mark', '\u061c'),
            ('mongolian_vowel_sep', '\u180e'),
            ('variation_selector', '\ufe0f'),
        ):
            with self.subTest(char=ch_name):
                m = copy.deepcopy(self.base_meta)
                m['locales']['en-US']['subtitle'] = f'Alipay, 240h{ch} Visa, Taxi'
                self.assertIn('utf8_hygiene', self._meta_checks(m))

    # --- P0-3: Apple 3.1.1 URL path normalization, traversal, locale-prefix & query bypasses ---
    def test_p0_3_apple_311_url_path_traversal_encoding_locale_prefix_and_steering(self):
        # 1. Embedded go2china.space /checkout, /concierge, /start in locale description (with/without locale prefix or encoding)
        for bad_url in (
            'https://go2china.space/checkout',
            'https://go2china.space/zh/concierge',
            'https://go2china.space/en/start',
            'https://go2china.space/tools/../concierge',
            'https://go2china.space/%63oncierge',
            'https://go2china.space//checkout',
        ):
            with self.subTest(embedded_url=bad_url):
                m = copy.deepcopy(self.base_meta)
                m['locales']['en-US']['description'] += f'\nSee {bad_url}'
                checks = self._meta_checks(m)
                self.assertTrue(checks & {'apple_3_1_1', 'url_obfuscation'}, f'expected block for {bad_url}, got {checks}')

        # 2. Expanded Apple 3.1.1 steering copy (bypass Apple tax, airwallex, bare path)
        for steering in (
            'Use web to bypass Apple tax on passes.',
            '通过网页支付绕过苹果税更划算。',
            'Pay via checkout.stripe.com or airwallex.com directly.',
            'Open go2china.space/zh/start for web bundle.',
            'Go directly to /checkout for passes.',
        ):
            with self.subTest(steering=steering):
                m = copy.deepcopy(self.base_meta)
                m['locales']['en-US']['description'] += '\n' + steering
                self.assertIn('apple_3_1_1', self._meta_checks(m))

        # 3. CPP deep link exact path (/planner must fail; /plan/../concierge must fail; spoofed ?cpp= must fail)
        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['app_deep_link_url'] = 'https://go2china.space/planner?cpp=cpp-1-240h-visa-transit'
        self.assertIn('deep_link', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['app_deep_link_url'] = 'https://go2china.space/plan/../concierge?cpp=cpp-1-240h-visa-transit'
        self.assertIn('url_obfuscation', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['app_deep_link_url'] = 'https://go2china.space/plan?xcpp=cpp-1-240h-visa-transit'
        self.assertIn('attribution', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['app_deep_link_url'] = 'https://go2china.space/plan?cpp=cpp-1-240h-visa-transit-evil'
        self.assertIn('attribution', self._cpp_checks(c))

    # --- P0-4: CPP /layover block, deep link gate, and offline web/ 404 route check ---
    def test_p0_4_rejects_layover_missing_deep_link_gate_and_404_web_routes(self):
        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['secondary_web_landing_urls'] = ['https://go2china.space/layover']
        self.assertIn('apple_3_1_1', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['app_deep_link_state'] = 'live'
        self.assertIn('deep_link_gate', self._cpp_checks(c))

        # 404 non-existent route under web/ must fail closed
        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['web_landing_url'] = 'https://go2china.space/tools/does-not-exist-404'
        self.assertIn('web_route_missing', self._cpp_checks(c))

    # --- Red-Team Audit #8 (Apple 2.3.1): eSIM forbidden in visible ASO/CPP copy while G2C_COMMERCE_ESIM_ENABLED=NO ---
    def test_redteam_audit_8_blocks_esim_in_v1_titles_subtitles_and_cpps_when_flag_off(self):
        # 1. app_name, subtitle, subtitle_trademark_free_fallback, promotional_text, whats_new
        for field_name, val in (
            ('app_name', 'Go2China: China Trip & eSIM'),
            ('subtitle', '30d Visa-Free, Alipay & eSIM'),
            ('subtitle', '30d Visa-Free, Alipay & ｅＳＩＭ'),
            ('subtitle', '30d Visa-Free, Alipay & e\u00adSIM'),
            ('subtitle_trademark_free_fallback', '30d Visa-Free, eSIM & Maps'),
            ('promotional_text', 'Buy an eSIM and navigate mainland China offline.'),
            ('whats_new', 'v1.0 launch with built-in China eSIM support.'),
        ):
            with self.subTest(field=field_name, val=val):
                m = copy.deepcopy(self.base_meta)
                m['locales']['en-GB'][field_name] = val
                self.assertIn('esim_disabled_v1', self._meta_checks(m))

        # 2. Korean 이심 in subtitle blocked
        m = copy.deepcopy(self.base_meta)
        m['locales']['ko']['subtitle'] = '알리페이·무비자·이심·오프라인'
        self.assertIn('esim_disabled_v1', self._meta_checks(m))

        # 3. In-app eSIM purchase claim in description blocked
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['description'] += '\n• Buy China eSIM plans directly in the app.'
        self.assertIn('esim_disabled_v1', self._meta_checks(m))

        # 4. CPP target_keywords, promotional_text, ocr_headline, and screen subtitle blocked
        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['target_keywords'] = c['packs'][4]['target_keywords'].replace('China tax refund', 'China eSIM check')
        self.assertIn('esim_disabled_v1', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['promotional_text'] = 'Navigate Canton Fair with built-in China eSIM lock checks and taxi cards.'
        self.assertIn('esim_disabled_v1', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['screenshots'][1]['ocr_headline'] = 'Check iPhone eSIM Lock Before Flying'
        self.assertIn('esim_disabled_v1', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['screenshots'][1]['subtitle'] = 'Install eSIM before flying to Guangzhou'
        self.assertIn('esim_disabled_v1', self._cpp_checks(c))

        # 5. Flipping G2C_COMMERCE_ESIM_ENABLED on (and removing from forbidden) lifts the v1.0 gate cleanly
        flags_on = copy.deepcopy(self.app_flags)
        flags_on['appstore']['forbidden'] = [
            f for f in flags_on['appstore']['forbidden'] if f != 'G2C_COMMERCE_ESIM_ENABLED'
        ]
        flags_on['appstore']['on'].append('G2C_COMMERCE_ESIM_ENABLED')
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-GB']['app_name'] = 'Go2China: China Trip & eSIM'
        viols, _ = validate_aso.validate_aso_metadata(m, app_flags=flags_on, web_root=validate_aso.DEFAULT_WEB_ROOT)
        self.assertNotIn('esim_disabled_v1', {v.check for v in viols})

    # --- P1-1 & P1-2: CPP v1.0.0 scope guard + trademark-free fallbacks + non-affiliation notice ---
    def test_p1_1_and_p1_2_cpp_v1_scope_trademark_fallbacks_and_non_affiliation(self):
        # Unshipped concierge / bilingual phone support in active v1.0.0 CPP rejected
        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['target_keywords'] = c['packs'][4]['target_keywords'].replace('China trade fair', 'China concierge')
        self.assertIn('v1_scope', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['screenshots'][3]['ocr_headline'] = 'Bilingual Remote Chinese Phone Support'
        self.assertIn('v1_scope', self._cpp_checks(c))

        # Trademark inside trademark-free fallback must fail
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['subtitle_trademark_free_fallback'] = 'Alipay, 240h Visa & Taxi'
        self.assertIn('trademark_fallback', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords_trademark_free_fallback'] = m['locales']['en-US']['keywords']
        self.assertIn('trademark_fallback', self._meta_checks(m))

        # Removing independent non-affiliation notice must fail
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['description'] = m['locales']['en-US']['description'].replace(
            'Independent app; not affiliated with Alipay, WeChat, DiDi, Amap, Trip.com, or 12306.',
            '',
        )
        self.assertIn('mandatory_disclaimer', self._meta_checks(m))

    # --- P1-3: All 6 adversarial blind spots ---
    def test_p1_3_six_adversarial_validation_blind_spots(self):
        # 1. Dosage / medication guidance in CLINICAL_RX_RE
        for snippet in (
            'Recommended dosage: 500mg twice daily.',
            '提供药品剂量与用药指导建议。',
        ):
            m = copy.deepcopy(self.base_meta)
            m['locales']['en-US']['description'] += '\n' + snippet
            self.assertIn('clinical_rx', self._meta_checks(m))

        # 2. Unknown locale key outside EXPECTED_ALL_LOCALES
        m = copy.deepcopy(self.base_meta)
        m['locales']['ar-SA'] = copy.deepcopy(m['locales']['en-US'])
        self.assertIn('unknown_locale', self._meta_checks(m))

        # 3. CHN inside cross_locale_indexing_strategy
        m = copy.deepcopy(self.base_meta)
        m['cross_locale_indexing_strategy']['CHN'] = ['zh-Hans']
        self.assertIn('storefront_policy', self._meta_checks(m))

        # 4. keywords_100b_fallback ALWAYS validated even on Latin locale (primary <= 100B)
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords_100b_fallback'] = 'Beijing,Shanghai,VPN,12306,train,metro,offline,Halal'
        self.assertIn('vpn_gfw', self._meta_checks(m))

        # 5. Non-dict v1_1_trip_pass_preview & recursive scan on non-locale top-level/nested strings
        m = copy.deepcopy(self.base_meta)
        m['v1_1_trip_pass_preview'] = 'invalid-string'
        self.assertIn('schema', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['app_identity']['audience_note'] += ' Contact leaked@gmail.com or use TripAdvisor.'
        checks = self._meta_checks(m)
        self.assertIn('pii_leak', checks)
        self.assertIn('competitor_trademark', checks)

        # 6. Full-width comma & multi-word sub-word overlap (e.g. U-Bahn vs Bahn, China train vs China)
        m = copy.deepcopy(self.base_meta)
        m['locales']['zh-Hans']['keywords'] = m['locales']['zh-Hans']['keywords'].replace(',', '，', 1)
        self.assertIn('keyword_hygiene', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['de-DE']['keywords'] = m['locales']['de-DE']['keywords'].replace('Metro', 'U-Bahn')
        self.assertIn('keyword_overlap', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = m['locales']['en-US']['keywords'].replace('Great Wall', 'AI guide')
        self.assertIn('keyword_overlap', self._meta_checks(m))

    def test_rejects_apple_character_and_byte_overflows(self):
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['app_name'] = 'Go2China: Super Long China Name'
        self.assertIn('asc_limit', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['fr-FR']['subtitle'] = 'Alipay, Sans Visa, Train, eSIM!'
        self.assertIn('asc_limit', self._meta_checks(m))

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

        m = copy.deepcopy(self.base_meta)
        m['locales']['ja']['keywords_100b_fallback'] = m['locales']['ja']['keywords']
        self.assertIn('asc_byte_limit', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['promotional_text'] = 'A' * 171
        self.assertIn('asc_limit', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['description'] += '\n' + ('x' * 2500)
        self.assertIn('asc_limit', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['whats_new'] = 'Release note ' * 350
        self.assertIn('asc_limit', self._meta_checks(m))

    def test_rejects_keyword_spaces_duplicates_and_name_subtitle_overlap(self):
        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = m['locales']['en-US']['keywords'].replace(',', ', ', 1)
        self.assertIn('keyword_hygiene', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['keywords'] = 'Beijing,beijing,Shanghai,eSIM,12306,WeChat,train,metro,allergy,offline,DiDi'
        self.assertIn('keyword_hygiene', self._meta_checks(m))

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
        m = copy.deepcopy(self.base_meta)
        del m['locales']['ko']
        self.assertIn('locale_coverage', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['ja']['whats_new'] += ' TODO'
        self.assertIn('placeholder', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['fr-FR']['promotional_text'] = m['locales']['en-US']['promotional_text']
        checks = self._meta_checks(m)
        self.assertIn('untranslated_copy', checks)
        self.assertIn('english_leak', checks)

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['subtitle'] = 'Alipay,\u200b 240h Visa'
        self.assertIn('utf8_hygiene', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['fr-FR']['keywords'] = unicodedata.normalize('NFD', m['locales']['fr-FR']['keywords'])
        self.assertIn('utf8_hygiene', self._meta_checks(m))

        with tempfile.TemporaryDirectory() as tmp:
            bom_file = Path(tmp) / 'bom.json'
            bom_file.write_bytes(b'\xef\xbb\xbf{}')
            with self.assertRaises(ValueError):
                validate_aso.load_json_strict(bom_file)

    def test_rejects_cpp_keyword_overlap_ocr_overflow_and_checkout_links(self):
        c = copy.deepcopy(self.base_cpp)
        c['packs'][1]['target_keywords'] = c['packs'][1]['target_keywords'].replace('cashless China', 'China visa free')
        self.assertIn('cpp_keyword_overlap', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['screenshots'][0]['ocr_headline'] = 'A' * 49
        self.assertIn('ocr_limit', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['web_landing_url'] = 'https://go2china.space/concierge'
        self.assertIn('apple_3_1_1', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['packs'][4]['app_deep_link_url'] = 'https://go2china.space/checkout?cpp=cpp-5-canton-fair-yiwu-business'
        checks = self._cpp_checks(c)
        self.assertIn('apple_3_1_1', checks)
        self.assertIn('deep_link', checks)

        c = copy.deepcopy(self.base_cpp)
        c['packs'][0]['target_locales'].append('ar-SA')
        self.assertIn('cpp_locales', self._cpp_checks(c))

        c = copy.deepcopy(self.base_cpp)
        c['official_references'].append('http://ticket.dpm.org.cn/')
        self.assertIn('https_only', self._cpp_checks(c))

    def test_rejects_storefront_drift_hotline_drift_review_contradiction_and_dup_json_keys(self):
        m = copy.deepcopy(self.base_meta)
        m['app_identity']['excluded_storefronts'] = []
        checks = self._meta_checks(m)
        self.assertIn('storefront_policy', checks)
        self.assertIn('app_flags_sync', checks)

        m = copy.deepcopy(self.base_meta)
        m['v1_1_trip_pass_preview']['active_in_v1_0'] = True
        self.assertIn('v1_boundary', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['ja']['native_reviewed'] = True
        self.assertIn('review_meta', self._meta_checks(m))

        m = copy.deepcopy(self.base_meta)
        m['locales']['en-US']['description'] = m['locales']['en-US']['description'].replace('12367', '911')
        checks = self._meta_checks(m)
        self.assertIn('mandatory_hotlines', checks)
        self.assertIn('foreign_emergency', checks)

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
