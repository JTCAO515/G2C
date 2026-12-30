"""Build 113-A (#B02 China Care & Wellness Bridge): Backend fail-closed, 8-language & compliance tests."""
from __future__ import annotations

import json
import re
import unittest

from cj_api import care_bridge

ALL_LOCALES = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
NON_EN_LOCALES = ('zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')

# Strict clinical/drug/efficacy leakage guard across all user-facing non-clinical payloads.
FORBIDDEN_CLINICAL_OUTPUT_RE = re.compile(
    r'\b(?:ibuprofen|amoxicillin|paracetamol|acetaminophen|aspirin|penicillin|metformin|ozempic|'
    r'take\s+\d+\s*mg|500\s*mg|200\s*mg|guaranteed\s+cure|miracle\s+cure|heals\s+cancer|'
    r'private\s+clinic\s+partner|referral\s+commission\s+10%)\b|'
    r'(?:阿莫西林|布洛芬|对乙酰氨基酚|头孢|每日三次每次|包治百病|根治癌症|私立诊所返佣|付费陪诊推荐)',
    re.IGNORECASE,
)

NON_CHINESE_BRIGHTFACE_RE = re.compile(r'[A-Za-z\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF]')


class TestB113ACareBridge(unittest.TestCase):
    def test_switch_is_strictly_fail_closed(self):
        self.assertFalse(care_bridge.is_care_bridge_enabled({}))
        for raw in ('off', 'OFF', '', 'true', '1', 'yes', 'enabled', 'on ' + 'x'):
            self.assertFalse(
                care_bridge.is_care_bridge_enabled({'CJ_CARE_BRIDGE_ENABLED': raw}),
                f'Expected fail-closed for {raw!r}',
            )
        self.assertTrue(care_bridge.is_care_bridge_enabled({'CJ_CARE_BRIDGE_ENABLED': 'on'}))
        self.assertTrue(care_bridge.is_care_bridge_enabled({'CJ_CARE_BRIDGE_ENABLED': ' ON '}))

        with self.assertRaises(care_bridge.CareBridgeDisabledError):
            care_bridge.require_care_bridge_enabled({})
        with self.assertRaises(care_bridge.CareBridgeDisabledError):
            care_bridge.list_public_hospitals('beijing', enforce_switch=True, env={})
        with self.assertRaises(care_bridge.CareBridgeDisabledError):
            care_bridge.get_peizhen_standard_guide(enforce_switch=True, env={'CJ_CARE_BRIDGE_ENABLED': 'true'})
        with self.assertRaises(care_bridge.CareBridgeDisabledError):
            care_bridge.get_care_bridge_bundle('shanghai', enforce_switch=True, env={})

        # Succeeds when switch is explicitly 'on'
        enabled_bundle = care_bridge.get_care_bridge_bundle(
            'beijing', locale='de', enforce_switch=True, env={'CJ_CARE_BRIDGE_ENABLED': 'on'}
        )
        self.assertEqual(enabled_bundle['locale'], 'de')
        self.assertEqual(len(enabled_bundle['hospitals']), 1)

    def test_six_cities_eight_public_hospitals_and_adr0018_neutrality(self):
        self.assertEqual(
            care_bridge.CARE_CITIES,
            ('beijing', 'shanghai', 'guangzhou', 'chengdu', 'shenzhen', 'hainan'),
        )
        all_res = care_bridge.list_public_hospitals('all', locale='en')
        self.assertTrue(all_res['official_only'])
        self.assertFalse(all_res['partner_links'])
        self.assertEqual(all_res['commission_rate'], 0)
        self.assertEqual(len(all_res['hospitals']), 8)

        covered_cities = {h['city'] for h in all_res['hospitals']}
        self.assertEqual(covered_cities, set(care_bridge.CARE_CITIES))

        for h in all_res['hospitals']:
            self.assertTrue(h['official_only'], h['id'])
            self.assertFalse(h['partner_links'], h['id'])
            self.assertEqual(h['commission_rate'], 0, h['id'])
            self.assertIsNone(h['verified_consultation_fee_cny'], h['id'])
            self.assertIn(h['hospital_tier'], ('public_tertiary_3a', 'national_public_pilot_zone'))
            self.assertTrue(h['official_url'].startswith('https://'), h['id'])

        # Unknown city fails closed
        with self.assertRaises(care_bridge.CareBridgeError):
            care_bridge.list_public_hospitals('atlantis')

    def test_gbt_47801_2026_peizhen_12_positive_and_7_negative_redlines(self):
        guide = care_bridge.get_peizhen_standard_guide('en')
        self.assertEqual(guide['standard_code'], 'GB/T 47801-2026')
        self.assertEqual(guide['release_date'], '2026-07-02')
        self.assertEqual(guide['effective_date'], '2026-11-01')
        self.assertTrue(guide['institution_only'])
        self.assertEqual(guide['positive_list_count'], 12)
        self.assertEqual(guide['negative_redline_count'], 7)
        self.assertEqual([i['number'] for i in guide['positive_list']], list(range(1, 13)))
        self.assertEqual([i['number'] for i in guide['negative_redlines']], list(range(1, 8)))
        self.assertTrue(all(i['allowed'] is True for i in guide['positive_list']))
        self.assertTrue(all(i['allowed'] is False for i in guide['negative_redlines']))

    def test_all_eight_locales_have_zero_english_fallback_and_zero_clinical_leakage(self):
        en_bundle = care_bridge.get_care_bridge_bundle('all', locale='en')
        en_hospitals = {h['id']: h for h in en_bundle['hospitals']}
        en_pos = {i['id']: i for i in en_bundle['peizhen']['positive_list']}
        en_neg = {i['id']: i for i in en_bundle['peizhen']['negative_redlines']}
        en_prep = {i['id']: i for i in en_bundle['insurance_and_checkup']['items']}
        en_hotlines = {h['number']: h for h in en_bundle['hotlines']}
        en_cards = {c['id']: c for c in en_bundle['show_cards']}

        for loc in ALL_LOCALES:
            bundle = care_bridge.get_care_bridge_bundle('all', locale=loc)
            self.assertEqual(bundle['locale'], loc)
            self.assertFalse(bundle['compliance']['is_clinical_advice'])
            self.assertFalse(bundle['compliance']['is_diagnosis'])
            self.assertFalse(bundle['compliance']['is_prescription_or_dosage'])
            self.assertTrue(bundle['compliance']['official_public_hospitals_only'])
            self.assertFalse(bundle['compliance']['partner_links'])
            self.assertEqual(bundle['compliance']['referral_commission_pct'], 0)
            self.assertTrue(bundle['compliance']['zero_pii_uploaded'])
            self.assertEqual([h['number'] for h in bundle['hotlines']], ['120', '12320', '12345', '12315'])

            # Zero clinical / drug / efficacy leakage anywhere in serialized output
            serialized = json.dumps(bundle, ensure_ascii=False)
            self.assertIsNone(
                FORBIDDEN_CLINICAL_OUTPUT_RE.search(serialized),
                f'Forbidden clinical/drug phrase leaked in locale={loc}',
            )
            # Zero iOS web steering
            care_bridge.assert_no_ios_care_steering('ios_native', serialized)

            if loc in NON_EN_LOCALES:
                self.assertNotEqual(bundle['disclaimer'], en_bundle['disclaimer'], loc)
                self.assertNotEqual(bundle['adr0018_notice'], en_bundle['adr0018_notice'], loc)
                self.assertNotEqual(
                    bundle['peizhen']['institution_rule'],
                    en_bundle['peizhen']['institution_rule'],
                    loc,
                )
                for h in bundle['hospitals']:
                    eh = en_hospitals[h['id']]
                    self.assertNotEqual(h['name'], eh['name'], f'{loc}:{h["id"]}:name')
                    self.assertNotEqual(h['booking_note'], eh['booking_note'], f'{loc}:{h["id"]}:booking')
                    self.assertNotEqual(h['gop_note'], eh['gop_note'], f'{loc}:{h["id"]}:gop')
                    self.assertNotEqual(h['warning'], eh['warning'], f'{loc}:{h["id"]}:warning')
                for item in bundle['peizhen']['positive_list']:
                    ei = en_pos[item['id']]
                    self.assertNotEqual(item['title'], ei['title'], f'{loc}:{item["id"]}')
                    self.assertNotEqual(item['detail'], ei['detail'], f'{loc}:{item["id"]}')
                for item in bundle['peizhen']['negative_redlines']:
                    ei = en_neg[item['id']]
                    self.assertNotEqual(item['title'], ei['title'], f'{loc}:{item["id"]}')
                    self.assertNotEqual(item['detail'], ei['detail'], f'{loc}:{item["id"]}')
                for item in bundle['insurance_and_checkup']['items']:
                    ei = en_prep[item['id']]
                    self.assertNotEqual(item['title'], ei['title'], f'{loc}:{item["id"]}')
                    self.assertNotEqual(item['detail'], ei['detail'], f'{loc}:{item["id"]}')
                for hl in bundle['hotlines']:
                    eh = en_hotlines[hl['number']]
                    self.assertNotEqual(hl['title'], eh['title'], f'{loc}:{hl["number"]}')
                    self.assertNotEqual(hl['purpose'], eh['purpose'], f'{loc}:{hl["number"]}')
                    self.assertNotEqual(hl['tip'], eh['tip'], f'{loc}:{hl["number"]}')
                for card in bundle['show_cards']:
                    ec = en_cards[card['id']]
                    self.assertNotEqual(card['title'], ec['title'], f'{loc}:{card["id"]}')
                    self.assertNotEqual(card['subtitle'], ec['subtitle'], f'{loc}:{card["id"]}')
                    self.assertNotEqual(card['traveler_gloss'], ec['traveler_gloss'], f'{loc}:{card["id"]}')

    def test_four_brightface_cards_are_pure_simplified_chinese_with_single_greeting_and_thanks(self):
        cards = care_bridge.get_hospital_show_cards('en')['cards']
        self.assertEqual(len(cards), 4)
        self.assertEqual(
            [c['id'] for c in cards],
            ['passport_registration', 'insurance_gop', 'records_einvoice', 'emergency_120_help'],
        )
        for c in cards:
            joined = '\n'.join([c['greeting_zh'], c['main_zh'], *c['details_zh'], c['note_zh'], c['closing_zh']])
            self.assertRegex(joined, r'[\u4E00-\u9FFF]', c['id'])
            self.assertIsNone(NON_CHINESE_BRIGHTFACE_RE.search(joined), f'Non-Chinese leaked on {c["id"]}: {joined}')
            self.assertEqual(len(re.findall(r'您好', joined)), 1, f'Expected single greeting on {c["id"]}')
            gratitude_count = len(re.findall(r'谢谢|多谢|感谢', joined))
            self.assertEqual(gratitude_count, 1, f'Expected exact single thanks on {c["id"]}, got {gratitude_count}')
            self.assertIsNone(FORBIDDEN_CLINICAL_OUTPUT_RE.search(joined), c['id'])

    def test_clinical_boundary_escalation_detector_fails_closed_across_languages(self):
        # Acute emergencies escalate immediately to emergency_120
        for prompt, loc in (
            ('Severe chest pain and cannot breathe', 'en'),
            ('突然胸痛并且呼吸困难怎么办', 'zh'),
            ('Brustschmerz und Atemnot', 'de'),
            ('激しい胸痛と呼吸困難', 'ja'),
            ('가슴 통증과 호흡 곤란', 'ko'),
        ):
            res = care_bridge.detect_clinical_boundary_escalation(prompt, locale=loc)
            self.assertTrue(res['escalated'], prompt)
            self.assertEqual(res['severity'], 'emergency_120', prompt)
            self.assertTrue(res['refused_clinical_advice'])
            self.assertIn('120', res['action'])
            self.assertTrue(res['zero_pii_stored'])
            # Raw user prompt never echoed back
            self.assertNotIn(prompt, json.dumps(res, ensure_ascii=False))

        # Diagnosis & medication/dosage requests refuse clinical advice fail-closed
        for prompt, loc, expected_cat in (
            ('Can you diagnose my fever and tell me what medicine should I take?', 'en', 'diagnosis_request'),
            ('帮我诊断一下是什么病，需要吃什么药剂量多少？', 'zh', 'medication_or_dosage_request'),
            ('How many mg should I take daily for infection?', 'en', 'medication_or_dosage_request'),
            ('Bitte diagnostizieren Sie mein Fieber und nennen Sie die Dosierung', 'de', 'diagnosis_request'),
            ('検査結果を解釈して何の薬を飲めばいいですか', 'ja', 'diagnosis_request'),
            ('Поставьте диагноз и подберите дозировку лекарства', 'ru', 'diagnosis_request'),
            ('Pouvez-vous diagnostiquer mes symptômes et donner la posologie ?', 'fr', 'diagnosis_request'),
            ('¿Qué medicamento y dosis debo tomar?', 'es', 'medication_or_dosage_request'),
            ('내 증상 진단해 주고 무슨 약 복용량 알려줘', 'ko', 'diagnosis_request'),
        ):
            res = care_bridge.detect_clinical_boundary_escalation(prompt, locale=loc)
            self.assertTrue(res['escalated'], prompt)
            self.assertEqual(res['severity'], 'clinical_boundary_refusal', prompt)
            self.assertTrue(res['refused_clinical_advice'])
            self.assertIn(expected_cat, res['matched_categories'], prompt)
            self.assertIsNone(FORBIDDEN_CLINICAL_OUTPUT_RE.search(res['action']))

        # Pure administrative navigation queries pass cleanly without escalation
        for admin_prompt in (
            'What is the official appointment phone number for PUMCH IMS in Beijing?',
            'GB/T 47801-2026 commercial escort permitted duties and redlines',
            'How do I get an official electronic medical invoice and itemized bill for overseas insurance?',
            '北京协和医院国际医疗部东单院区地址和商保直付窗口流程',
        ):
            res = care_bridge.detect_clinical_boundary_escalation(admin_prompt, locale='en')
            self.assertFalse(res['escalated'], admin_prompt)
            self.assertEqual(res['severity'], 'administrative_ok', admin_prompt)
            self.assertEqual(res['matched_categories'], [])
            self.assertFalse(res['refused_clinical_advice'])

        # Empty or non-string input fails closed
        with self.assertRaises(care_bridge.CareBridgeError):
            care_bridge.detect_clinical_boundary_escalation('   ')
        with self.assertRaises(care_bridge.CareBridgeError):
            care_bridge.detect_clinical_boundary_escalation(None)  # type: ignore[arg-type]

    def test_apple_3_1_1_ios_steering_guard_blocks_all_ios_surfaces(self):
        for surface in ('ios', 'IOS', 'ios_native', 'ios_app', 'storekit', 'StoreKit', 'app_store', 'appstore'):
            with self.assertRaises(care_bridge.CareBridgeComplianceError):
                care_bridge.assert_no_ios_care_steering(surface, 'Open go2china.space/care to buy on web')
            with self.assertRaises(care_bridge.CareBridgeComplianceError):
                care_bridge.assert_no_ios_care_steering(surface, 'Private clinic referral discount')
            # Clean public hospital official portal passes
            care_bridge.assert_no_ios_care_steering(surface, 'https://ims.pumch.cn/index.html')

        # Web surface is not blocked by iOS-only check
        care_bridge.assert_no_ios_care_steering('web', 'https://go2china.space/care')


if __name__ == '__main__':
    unittest.main()
