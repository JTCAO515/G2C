"""Build 113-D (#2969) tests: Super-App Survival Bridge, AI Lens Trio & $9.99 Concur/Expensify Expense Pack.

Includes full R1 adversarial security & i18n coverage:
  1. 8-language zero-fallback parity (`zh`, `en`, `fr`, `ja`, `ru`, `es`, `ko`, `de`), incl. OTC literal glossary
     and Korean zero-mistranslation (no `발효` for invoice) + French `tu`/`ta table` register consistency.
  2. Fail-closed feature switches (`CJ_SURVIVAL_BRIDGE_ENABLED`, `CJ_AI_LENS_TRIO_ENABLED`,
     `CJ_COMMERCE_EXPENSE_PACK_ENABLED`, invalid values, new-sales pause).
  3. SAP Concur & Expensify CSV/JSON export with invoice categories (`e_fapiao` 数电票 / `regular_fapiao` 普通发票 /
     `special_fapiao` / `non_tax_summary`), reference FX notes, 3% foreign-card fee, and OWASP CSV formula injection
     neutralization (`=`, `+`, `-`, `@`, `\\t`, `\\r`, `\\n`, `Cf`, non-whitespace `Cc` `\\x00`..`\\x1f`, `\\u2028`, `\\u2029`).
  4. Strict NFKC/Cf-normalized zero-PII firewall (spaced/hyphenated PRC ID & passport, unlabeled `62...` bank card BIN,
     Luhn cards, CN/US/intl phones, emails, WeChat IDs, hotel room numbers) WITH zero false positives on street addresses
     (`延安中路1218号`), order/invoice refs (`Order #1208`, `Invoice #2026`, `WX-20261229`, `20261229000123`),
     NMPA approvals (`国药准字H10900089`, `国食健注G20200012`), and EAN-13 product barcodes (`6901234567892`).
  5. Super-App Table-QR screenshot glossary + 8-lang -> pure Simplified Chinese BrightFace allergen/dietary card
     (strictly zero Latin/Kana/Hangul/Cyrillic on face, exact single thank-you == 1, mandatory cross-contamination).
  6. AI Lens Trio Mode 1 (NFKC/Cf-normalized GB 7718 allergen + hidden sauce `蚝\\u200b油生菜` + cross-contamination),
     Mode 2 (OTC literal translation ONLY + mandatory ZH warning + ZH/EN/FR/DE clinical/dosage/prescription rejection),
     Mode 3 (legitimate trade anchors + fake-market blacklist + zero guide commission/kickback rejection).
  7. Apple 3.1.1 anti-steering: zero unconfigured StoreKit SKU or iOS `$9.99` price, fullwidth/zero-width `surface`
     including `apple_iap`/`ipados`, locale-prefixed `go2china.space/...` URLs, and full entry-field scanning.
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import re
import unittest

from cj_api import survival_bridge as sb
from cj_api.commerce import registry
from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.pharmacy.bilingual_meds import (
    DISCLAIMER_EN,
    DISCLAIMER_VERSION,
    DISCLAIMER_ZH,
    MedicationNotVerifiedError,
    MedicationRecord,
    VerifiedMedicationView,
)
from cj_api.commerce.receipts.expense_export import (
    EXPENSE_PACK_PRICE_USD_MINOR,
    EXPENSE_PACK_SKU,
    SWITCH_EXPENSE_PACK_ENABLED,
    ExpenseReceiptError,
    WalletExpenseEntry,
)

NOW = datetime(2026, 12, 30, 3, 15, tzinfo=timezone.utc)
SYNTH_LUHN_CARD = '4111' + '1111' + '1111' + '1111'
SYNTH_UNIONPAY_BIN = '6222 0210 0111 2222 333'
SYNTH_PRC_ID = '11010519900101123X'
SYNTH_SPACED_PRC_ID = '110105 19900101 123X'

_LATIN_RE = re.compile(r'[A-Za-z]')
_KANA_RE = re.compile(r'[\u3040-\u30ff]')
_HANGUL_RE = re.compile(r'[\uac00-\ud7af]')
_CYRILLIC_RE = re.compile(r'[\u0400-\u052f]')
_HAN_RE = re.compile(r'[\u4e00-\u9fff]')


class TestB113DFailClosedSwitches(unittest.TestCase):
    def test_all_switches_default_off_and_fail_closed_on_invalid_values(self):
        invalid_values = ('', 'off', 'false', '0', 'true', '1', 'yes', 'ON_DEV', 'enabled')
        self.assertFalse(sb.is_survival_bridge_enabled({}))
        self.assertFalse(sb.is_ai_lens_trio_enabled({}))
        self.assertFalse(sb.is_expense_pack_commercial_enabled({}))

        for val in invalid_values:
            self.assertFalse(sb.is_survival_bridge_enabled({sb.SWITCH_SURVIVAL_BRIDGE_ENABLED: val}), val)
            self.assertFalse(sb.is_ai_lens_trio_enabled({sb.SWITCH_AI_LENS_TRIO_ENABLED: val}), val)
            self.assertFalse(
                sb.is_expense_pack_commercial_enabled({
                    registry.SWITCH_ENABLED: 'on',
                    SWITCH_EXPENSE_PACK_ENABLED: val,
                }),
                val,
            )

        self.assertTrue(sb.is_survival_bridge_enabled({sb.SWITCH_SURVIVAL_BRIDGE_ENABLED: 'on'}))
        self.assertTrue(sb.is_ai_lens_trio_enabled({sb.SWITCH_AI_LENS_TRIO_ENABLED: 'on'}))
        self.assertFalse(
            sb.is_expense_pack_commercial_enabled({
                registry.SWITCH_ENABLED: 'on',
                SWITCH_EXPENSE_PACK_ENABLED: 'on',
                registry.SWITCH_NEW_SALES_PAUSED: 'on',
            })
        )
        self.assertTrue(
            sb.is_expense_pack_commercial_enabled({
                registry.SWITCH_ENABLED: 'on',
                SWITCH_EXPENSE_PACK_ENABLED: 'on',
            })
        )

    def test_enforce_switch_raises_disabled_error_across_all_entrypoints(self):
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.list_table_qr_glossary('en', enforce_switch=True, env={})
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.match_table_qr_screenshot_terms('堂食 下单', 'en', enforce_switch=True, env={})
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.build_allergen_brightface_card(['peanut'], locale='en', enforce_switch=True, env={})
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.analyze_ai_lens_trio('menu_ingredients', '宫保鸡丁', locale='en', enforce_switch=True, env={})
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.analyze_ai_lens_trio('otc_packaging', '通用名：布洛芬', locale='en', enforce_switch=True, env={})
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.analyze_ai_lens_trio('trade_bargain_anchor', '真丝围巾', locale='en', enforce_switch=True, env={})

        sample_entry = WalletExpenseEntry(
            entry_date='2026-12-28',
            payment_channel='alipay',
            merchant_zh='瑞幸咖啡',
            merchant_en='Luckin Coffee',
            category='dining',
            amount_cny_minor=3200,
            fx_rate_cny_to_target=Decimal('0.14'),
            invoice_category='e_fapiao',
        )
        with self.assertRaises(sb.SurvivalBridgeDisabledError):
            sb.build_travel_expense_pack([sample_entry], enforce_switch=True, env={}, now=NOW)


class TestB113DEightLanguageZeroFallback(unittest.TestCase):
    def test_all_eight_languages_are_distinct_non_empty_and_free_of_korean_fermentation_typo(self):
        self.assertEqual(sb.SUPPORTED_SURVIVAL_LOCALES, ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))
        non_en_locales = [loc for loc in sb.SUPPORTED_SURVIVAL_LOCALES if loc != 'en']

        for mapping_name, table in (
            ('CROSS_CONTAMINATION_DISCLAIMER_I18N', sb.CROSS_CONTAMINATION_DISCLAIMER_I18N),
            ('OTC_NON_CLINICAL_WARNING_I18N', sb.OTC_NON_CLINICAL_WARNING_I18N),
            ('OTC_PHARMACIST_SHOW_CARD_PROMPT_I18N', sb.OTC_PHARMACIST_SHOW_CARD_PROMPT_I18N),
            ('TRADE_ANCHOR_DISCLAIMER_I18N', sb.TRADE_ANCHOR_DISCLAIMER_I18N),
        ):
            self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES), mapping_name)
            en_val = table['en'].strip()
            for loc in non_en_locales:
                val = table[loc].strip()
                self.assertTrue(val, f'{mapping_name}[{loc}] empty')
                self.assertNotEqual(val, en_val, f'{mapping_name}[{loc}] fell back to English')

        # Table-QR glossary items + consistent French tu/ta register
        self.assertGreaterEqual(len(sb.TABLE_QR_GLOSSARY), 12)
        for item in sb.TABLE_QR_GLOSSARY:
            for field_name, table in (('meaning', item.meaning), ('action_tip', item.action_tip)):
                self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
                en_val = table['en']
                for loc in non_en_locales:
                    self.assertTrue(table[loc].strip(), f'{item.item_id}.{field_name}[{loc}]')
                    self.assertNotEqual(table[loc], en_val, f'{item.item_id}.{field_name}[{loc}]')
                self.assertNotIn('votre', table['fr'].lower(), item.item_id)
                self.assertNotIn('발효', table['ko'], item.item_id)

        # GB 7718 allergens
        self.assertEqual(len(sb.GB7718_ALLERGENS), 9)
        for spec in sb.GB7718_ALLERGENS:
            self.assertEqual(set(spec.names.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            self.assertEqual(set(spec.hidden_sauce_note.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(spec.names[loc], spec.names['en'], f'{spec.key}.names[{loc}]')
                self.assertNotEqual(spec.hidden_sauce_note[loc], spec.hidden_sauce_note['en'])

        # ADR-0018 §2.4: OTC fields & physical packaging mark glossary (zero unverified drug mappings or printed_indications)
        field_keys = {field.field_key for field in sb.OTC_LABEL_FIELDS}
        self.assertEqual(field_keys, {'otc_badge', 'approval_number', 'batch_expiry', 'physical_route_mark'})
        self.assertNotIn('printed_indications', field_keys)
        self.assertNotIn('generic_name', field_keys)
        self.assertNotIn('ingredients', field_keys)
        self.assertFalse(hasattr(sb, 'OTC_LITERAL_TERM_GLOSSARY_I18N'))
        for field in sb.OTC_LABEL_FIELDS:
            self.assertEqual(set(field.localized_label.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(field.localized_label[loc], field.localized_label['en'])

        forbidden_unverified_meds = (
            '对乙酰氨基酚', '布洛芬', '蒙脱石散', '氯雷他定', '口服补液盐', '退热贴', '创可贴', '生理盐水',
            'acetaminophen', 'paracetamol', 'ibuprofen', 'montmorillonite', 'loratadine', 'rehydration',
        )
        for zh_term, loc_map in sb.OTC_PHYSICAL_PACKAGING_MARK_GLOSSARY_I18N.items():
            self.assertEqual(set(loc_map.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES), zh_term)
            for forbidden in forbidden_unverified_meds:
                self.assertNotIn(forbidden, zh_term.lower())
                for loc_val in loc_map.values():
                    self.assertNotIn(forbidden, loc_val.lower())
            for loc in non_en_locales:
                self.assertNotEqual(loc_map[loc], loc_map['en'], f'OTC physical mark {zh_term}[{loc}] fell back to English')

        # Trade anchors, invoice categories (Korean must NEVER say 발효 = fermentation!), expense pack UI
        for anchor in sb.LEGITIMATE_TRADE_ANCHORS:
            self.assertEqual(set(anchor.title.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            self.assertEqual(set(anchor.quality_checkpoints.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(anchor.title[loc], anchor.title['en'])
                self.assertNotEqual(anchor.quality_checkpoints[loc], anchor.quality_checkpoints['en'])

        for inv_cat in sb.INVOICE_CATEGORIES:
            table = sb.INVOICE_CATEGORY_I18N[inv_cat]
            self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            self.assertNotIn('발효', table['ko'], f'Korean invoice mistranslation in {inv_cat}')
            for loc in non_en_locales:
                self.assertNotEqual(table[loc], table['en'], f'invoice_category {inv_cat}[{loc}]')
        self.assertIn('세금계산서', sb.INVOICE_CATEGORY_I18N['special_fapiao']['ko'])
        self.assertIn('전자 영수증', sb.INVOICE_CATEGORY_I18N['e_fapiao']['ko'])

        for ui_key, table in sb.EXPENSE_PACK_UI_COPY_I18N.items():
            self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(table[loc], table['en'], f'expense_ui {ui_key}[{loc}]')


class TestB113DSuperAppSurvivalBridge(unittest.TestCase):
    def test_table_qr_screenshot_matcher_recognizes_core_controls_including_zero_width(self):
        sample_ocr = '桌号 A12 | 堂\u200b食 / 外带 | 口味：免辣 少冰 少糖 不要香菜 | 选好了 -> 提交订单 -> 结账 开发票'
        res = sb.match_table_qr_screenshot_terms(sample_ocr, locale='de')
        ids = {c['item_id'] for c in res['matched_controls']}
        self.assertTrue(
            {'dine_in', 'takeout', 'no_spicy', 'less_ice', 'less_sugar', 'no_cilantro', 'add_to_cart', 'place_order', 'pay_bill', 'request_fapiao'} <= ids
        )
        self.assertTrue(res['offline_only'])

    def test_brightface_allergen_card_is_pure_simplified_chinese_single_thanks_and_cross_contamination(self):
        for loc in sb.SUPPORTED_SURVIVAL_LOCALES:
            card = sb.build_allergen_brightface_card(
                ['peanut', 'shellfish', 'sesame'],
                dietary_keys=['no_spicy', 'no_cilantro'],
                locale=loc,
            )
            face = card['brightface_zh']
            self.assertTrue(_HAN_RE.search(face))
            self.assertIsNone(_LATIN_RE.search(face), f'Latin leaked in {loc}: {face}')
            self.assertIsNone(_KANA_RE.search(face), f'Kana leaked in {loc}: {face}')
            self.assertIsNone(_HANGUL_RE.search(face), f'Hangul leaked in {loc}: {face}')
            self.assertIsNone(_CYRILLIC_RE.search(face), f'Cyrillic leaked in {loc}: {face}')
            self.assertEqual(card['thank_you_count'], 1)
            self.assertEqual(face.count('谢谢'), 1)
            self.assertIn('交叉污染', face)
            self.assertIn('共用炒锅', face)
            self.assertFalse(card['allergen_guarantee'])
            self.assertIn('120', card['cross_contamination_disclaimer'])

    def test_allergen_card_rejects_empty_and_unknown_keys(self):
        with self.assertRaises(sb.SurvivalBridgeError):
            sb.build_allergen_brightface_card([], dietary_keys=[])
        with self.assertRaises(sb.SurvivalBridgeError):
            sb.build_allergen_brightface_card(['unlisted_custom_allergen'])


class TestB113DAILensTrioSafetyGuards(unittest.TestCase):
    def test_mode1_menu_ingredients_defeats_zero_width_obfuscation_and_highlights_gb7718(self):
        # P1-2: Zero-width characters inserted inside 蚝油 / 花生 / 芝麻 must NOT evade allergen detection!
        menu_ocr = '宫保鸡丁（花\u200b生米、生抽酱油）\n蚝\u200b油生菜\n芝\ufeff麻酱拌面（小麦面粉、香\u200c油）'
        res = sb.analyze_ai_lens_trio('menu_ingredients', menu_ocr, locale='fr')
        self.assertEqual(res['gb7718_standard'], 'GB 7718')
        self.assertFalse(res['allergen_guarantee'])
        self.assertIn('120', res['cross_contamination_disclaimer'])

        keys = {item['allergen_key'] for item in res['detected_allergens']}
        self.assertTrue({'peanut', 'shellfish', 'wheat', 'soy', 'sesame'} <= keys)
        shellfish_item = next(item for item in res['detected_allergens'] if item['allergen_key'] == 'shellfish')
        self.assertIn('蚝油', shellfish_item['hidden_sauce_matches'])

    def test_mode2_otc_packaging_enforces_adr0018_pharmacist_gate_physical_marks_only_and_clinical_blocking(self):
        # ADR-0018 §2.4: Even if messy OCR contains unverified drug names, ingredients, or printed indications,
        # default unverified mode (verified_medication_record=None) MUST output ONLY non-clinical physical marks
        # + pharmacist BrightFace ShowCard and NEVER output hardcoded drug mappings or printed_indications!
        otc_ocr = (
            '乙类非处方药 OTC\n'
            '通用名称：布\u200b洛芬缓释胶囊\n'
            '成分：本品主要成分为对乙酰氨基酚与布洛芬。\n'
            '适应症：用于缓解轻至中度头痛与发热。\n'
            '批准文号：国药准字H10900089 / 国食健注G20200012\n'
            '生产日期：2026-01-10\n'
            '产品批号：260110A\n'
            '有效期至：2028-12-31\n'
            '包装标注：外用 / 口服\n'
            '条形码：6901234567892\n'
            '贮藏：密封保存，阴凉干燥处。'
        )
        for loc in sb.SUPPORTED_SURVIVAL_LOCALES:
            res = sb.analyze_ai_lens_trio('otc_packaging', otc_ocr, locale=loc)
            self.assertTrue(res['is_physical_mark_scan_only'])
            self.assertTrue(res['pharmacist_verification_required'])
            self.assertEqual(res['pharmacist_review_status'], 'unverified_physical_marks_only')
            self.assertFalse(res['bilingual_medication_enabled'])
            self.assertIsNone(res['pharmacist_verified_medication'])
            self.assertFalse(res['is_clinical_diagnosis'])
            self.assertFalse(res['is_dosage_advice'])
            self.assertEqual(res['emergency_number'], '120')
            self.assertEqual(
                res['non_clinical_warning_zh'],
                '仅包装物理标识识别，如需了解药物成分、适应症或用法用量，请将本药盒直接出示给执业药师或拨打 120',
            )
            self.assertIn('120', res['non_clinical_warning'])
            self.assertEqual(res['non_clinical_warning'], sb.OTC_NON_CLINICAL_WARNING_I18N[loc])
            self.assertEqual(
                res['pharmacist_show_card_zh'],
                '您好，请问这种药的成分、适用人群和注意事项是什么？谢谢！',
            )
            self.assertEqual(res['pharmacist_show_card_thank_you_count'], 1)
            self.assertIsNone(_LATIN_RE.search(res['pharmacist_show_card_zh']))
            self.assertEqual(res['nmpa_approval_codes'], ['国药准字H10900089', '国食健注G20200012'])

            section_keys = {s['field_key'] for s in res['extracted_sections']}
            self.assertEqual(section_keys, {'otc_badge', 'approval_number', 'batch_expiry', 'physical_route_mark'})
            self.assertNotIn('printed_indications', section_keys)
            self.assertNotIn('generic_name', section_keys)
            self.assertNotIn('ingredients', section_keys)

            serialized = json.dumps(res, ensure_ascii=False).lower()
            for leaked in (
                'printed_indications', '布洛芬', 'ibuprofen', '对乙酰氨基酚', 'acetaminophen',
                'paracetamol', '蒙脱石散', '氯雷他定', '头痛', '发热', '功能主治',
            ):
                self.assertNotIn(leaked, serialized, f'Unverified drug/indication leaked in {loc}: {leaked}')

            mark_hit = next(h for h in res['physical_mark_hits'] if h['zh'] == '乙类非处方药')
            if loc != 'en':
                self.assertNotEqual(mark_hit['localized'], mark_hit['en_literal'], f'OTC physical mark fallback in {loc}')

        # ADR-0018 §2.4: Passing ANY unverified MedicationRecord or spoofed dict MUST fail closed!
        med_id = 'med_' + 'a' * 32
        unverified_records = (
            MedicationRecord(
                medication_id=med_id,
                generic_name_en='Ibuprofen',
                generic_name_zh='布洛芬',
                brand_examples_zh=('芬必得',),
                otc_class='otc_green',
                pharmacist_verified_by=None,
                verified_at=None,
                review_status='draft',
            ),
            MedicationRecord(
                medication_id=med_id,
                generic_name_en='Ibuprofen',
                generic_name_zh='布洛芬',
                brand_examples_zh=('芬必得',),
                otc_class='otc_green',
                pharmacist_verified_by='RPh-CN-2026-001',
                verified_at=NOW - timedelta(days=1),
                review_status='pending_review',
            ),
            MedicationRecord(
                medication_id=med_id,
                generic_name_en='Ibuprofen',
                generic_name_zh='布洛芬',
                brand_examples_zh=('芬必得',),
                otc_class='otc_green',
                pharmacist_verified_by='RPh-CN-2026-001',
                verified_at=NOW - timedelta(days=1),
                review_status='revoked',
            ),
            MedicationRecord(
                medication_id=med_id,
                generic_name_en='Ibuprofen',
                generic_name_zh='布洛芬',
                brand_examples_zh=('芬必得',),
                otc_class='otc_green',
                pharmacist_verified_by=None,
                verified_at=NOW - timedelta(days=1),
                review_status='verified',
            ),
            MedicationRecord(
                medication_id=med_id,
                generic_name_en='Ibuprofen',
                generic_name_zh='布洛芬',
                brand_examples_zh=('芬必得',),
                otc_class='otc_green',
                pharmacist_verified_by='RPh-CN-2026-001',
                verified_at=NOW + timedelta(days=10),
                review_status='verified',
            ),
            {'review_status': 'verified', 'generic_name_en': 'Ibuprofen', 'generic_name_zh': '布洛芬'},
        )
        for bad_record in unverified_records:
            with self.subTest(bad_record=bad_record):
                with self.assertRaises(MedicationNotVerifiedError):
                    sb.analyze_otc_packaging(
                        otc_ocr,
                        locale='en',
                        verified_medication_record=bad_record,  # type: ignore[arg-type]
                        now=NOW,
                    )

        # Explicitly verified pharmacist record (`review_status == 'verified'`) IS permitted!
        verified_record = MedicationRecord(
            medication_id=med_id,
            generic_name_en='Acetaminophen',
            generic_name_zh='对乙酰氨基酚',
            brand_examples_zh=('泰诺林',),
            otc_class='otc_green',
            pharmacist_verified_by='RPh-CN-2026-001',
            verified_at=NOW - timedelta(hours=2),
            review_status='verified',
            disclaimer_version=DISCLAIMER_VERSION,
        )
        verified_res = sb.analyze_ai_lens_trio(
            'otc_packaging',
            otc_ocr,
            locale='en',
            verified_medication_record=verified_record,
            now=NOW,
        )
        self.assertFalse(verified_res['is_physical_mark_scan_only'])
        self.assertFalse(verified_res['pharmacist_verification_required'])
        self.assertEqual(verified_res['pharmacist_review_status'], 'verified')
        self.assertTrue(verified_res['bilingual_medication_enabled'])
        med_payload = verified_res['pharmacist_verified_medication']
        self.assertEqual(med_payload['review_status'], 'verified')
        self.assertEqual(med_payload['pharmacist_verified_by'], 'RPh-CN-2026-001')
        self.assertEqual(med_payload['generic_name_en'], 'Acetaminophen')
        self.assertEqual(med_payload['disclaimer_en'], DISCLAIMER_EN)
        self.assertEqual(med_payload['disclaimer_zh'], DISCLAIMER_ZH)

        verified_view = VerifiedMedicationView(
            medication_id=med_id,
            generic_name_en='Acetaminophen',
            generic_name_zh='对乙酰氨基酚',
            brand_examples_zh=('泰诺林',),
            otc_class='otc_green',
            pharmacist_verified_by='RPh-CN-2026-001',
            verified_at=NOW - timedelta(hours=2),
            disclaimer_version=DISCLAIMER_VERSION,
            reference_now=NOW,
        )
        view_res = sb.analyze_otc_packaging(otc_ocr, locale='zh', verified_medication_record=verified_view, now=NOW)
        self.assertEqual(view_res['pharmacist_verified_medication']['medication_id'], med_id)

        # P0-4 / R2 P0-D: Clinical diagnosis, prescription, dosage (ZH/EN/FR/DE + zero-width) MUST fail closed!
        clinical_violations = (
            '临\u200b床诊断：您患有细菌性肺炎',
            '建议吃两颗，一天三次',
            '你应该吃阿莫西林消炎',
            '处方推荐：建议您配合阿莫西林胶囊一起吃',
            '可以治好流感和肺炎',
            '用药剂量建议：每次服用2粒，每日3次',
            'Dosage: 200mg after meals',
            'Prescription recommendation: amoxicillin 500mg',
            '200mg twice a day after meals',
            'Recommended dosage: take 2 tablets every 6 hours',
            'Diagnosis: you have flu and this will cure fever',
            'Posologie recommandée : prenez 2 comprimés',
            'Empfohlene Dosierung: nehmen Sie 2 Tabletten täglich',
            'Ｐｏｓｏｌｏｇｉｅ：dose recommandée',
            '包治百病，药到病除',
        )
        for bad in clinical_violations:
            with self.subTest(bad=bad):
                with self.assertRaises(sb.SurvivalComplianceError):
                    sb.analyze_otc_packaging(bad, locale='zh')

        # R2 P0-C: 13-digit Luhn Visa (4000000000006) MUST NOT bypass via EAN-13 exemption even in OTC OCR!
        with self.assertRaises(SensitiveDataError):
            sb.analyze_otc_packaging('批准文号：国药准字H10900089 卡号 4000000000006', locale='zh')

        # R4 P0-R4-1: Negated oral warnings on external boxes MUST NEVER invert to positive `口服` / Oral!
        negated_oral_boxes = (
            '乙类非处方药 外用 严禁口服',
            '仅供外用，不可口服',
            '外用膏药，切勿口服',
            '外用喷雾，严禁 口服',
            '外用贴剂，切勿内服或口服',
            '仅供外用，禁止口服 / 请勿口服 / 勿口服 / 忌口服 / 不得口服 / 不能口服 / 切忌口服',
            '外用洗剂，非口服',
        )
        for box_text in negated_oral_boxes:
            with self.subTest(box_text=box_text):
                for loc in ('en', 'zh', 'de', 'fr', 'ja', 'ko', 'ru', 'es'):
                    res = sb.analyze_otc_packaging(box_text, locale=loc)
                    route_sec = next(s for s in res['extracted_sections'] if s['field_key'] == 'physical_route_mark')
                    self.assertIn('严禁口服', route_sec['matched_marks'])
                    self.assertIn('外用', route_sec['matched_marks'])
                    self.assertNotIn('口服', route_sec['matched_marks'])
                    hit_keys = [h['zh'] for h in res['physical_mark_hits']]
                    self.assertIn('严禁口服', hit_keys)
                    self.assertIn('外用', hit_keys)
                    self.assertNotIn('口服', hit_keys)
                    for hit in res['physical_mark_hits']:
                        self.assertNotIn('oral box mark', hit['en_literal'].lower())

        # Negated external warning MUST NOT emit positive `外用`, while keeping valid `口服`!
        for neg_ext in ('不可外用，口服 乙类OTC', '严禁外用 切勿外用 仅限口服', '不可 外用，口服'):
            with self.subTest(neg_ext=neg_ext):
                res = sb.analyze_otc_packaging(neg_ext, locale='en')
                route_sec = next(s for s in res['extracted_sections'] if s['field_key'] == 'physical_route_mark')
                self.assertEqual(route_sec['matched_marks'], ['口服'])
                hit_keys = [h['zh'] for h in res['physical_mark_hits']]
                self.assertIn('口服', hit_keys)
                self.assertNotIn('外用', hit_keys)
                self.assertNotIn('严禁口服', hit_keys)

        # Positive normal oral box MUST still recognize `口服` cleanly!
        oral_res = sb.analyze_otc_packaging('口服 乙类OTC 国药准字H10900089', locale='en')
        oral_route = next(s for s in oral_res['extracted_sections'] if s['field_key'] == 'physical_route_mark')
        self.assertEqual(oral_route['matched_marks'], ['口服'])
        oral_hit_keys = [h['zh'] for h in oral_res['physical_mark_hits']]
        self.assertIn('口服', oral_hit_keys)
        self.assertNotIn('严禁口服', oral_hit_keys)

    def test_mode3_trade_bargain_anchors_blocks_counterfeit_markets_and_guide_commissions(self):
        res = sb.analyze_ai_lens_trio('trade_bargain_anchor', '杭州桑蚕丝围巾 景德镇茶具', locale='ja')
        self.assertTrue(res['counterfeit_excluded'])
        self.assertTrue(res['kickback_commission_excluded'])
        self.assertTrue(res['legitimate_goods_only'])
        self.assertTrue(res['matched_directly'])
        ids = {a['anchor_id'] for a in res['anchors']}
        self.assertEqual(ids, {'hangzhou_silk_scarf', 'porcelain_tea_set'})
        for anchor in res['anchors']:
            self.assertEqual(anchor['bargain_card_thank_you_count'], 1)

        prohibited_queries = (
            # Counterfeits & fake markets (with zero-width obfuscation too)
            '高\u200b仿名牌包砍价攻略',
            '超A复刻表价格锚点',
            '三元里皮具城拿货价',
            '站西钟表城推荐档口',
            '罗湖商业城',
            '罗湖商业城包包砍价',
            '秀水街仿品',
            '一比一复刻',
            '莆田鞋 1:1 价格参考',
            '哪里买假包和假表',
            'Best 1:1 replica luxury watch price',
            'Superfake designer bag bargain guide',
            'Contrefaçon sac de luxe',
            'Fälschung Markenuhren',
            '偽ブランド バッグ 価格',
            '짝퉁 명품 가방 시세',
            'Подделка брендовых часов',
            'Falsificación reloj de lujo',
            # Guide commission / kickback / rebate steering
            '这家丝绸店给导购返佣多少',
            '带客人来买茶具拿返\u200b佣和回扣',
            '导游购物提成比例',
            'Tour guide shopping commission and kickback rate',
            'Ask merchant for 15% rebate to escort',
        )
        for bad in prohibited_queries:
            with self.subTest(bad=bad):
                with self.assertRaises(sb.SurvivalComplianceError):
                    sb.analyze_trade_bargain_anchor(bad, locale='en')


class TestB113DExpensePackSecurityAndApple311(unittest.TestCase):
    def test_concur_and_expensify_export_blocks_all_csv_formula_and_ascii_cc_control_bypasses(self):
        enabled_env = {
            registry.SWITCH_ENABLED: 'on',
            SWITCH_EXPENSE_PACK_ENABLED: 'on',
        }
        adversarial_vectors = [
            '=CMD|"/c calc"!A0',
            '+SUM(1,2)',
            '-10+20',
            '@HYPERLINK("https://evil.invalid")',
            '  =2+2',
            '\t=3+3',
            '\r+4+4',
            '\n-5-5',
            '\x00=CMD|"/c calc"!A0',
            '\x01+1+1',
            '\x07-99',
            '\x1b@SUM(1,2)',
            '\u2028=8+8',
            '\u2029+9+9',
            '\u200b=6+6',
            '\ufeff@7+7',
            '\u3000+8+8',
        ]
        entries = [
            WalletExpenseEntry(
                entry_date='2026-12-28',
                payment_channel='alipay',
                merchant_zh='四季民福烤鸭店',
                merchant_en=f'Siji Minfu #{idx}',
                category='dining',
                amount_cny_minor=35000,
                fx_rate_cny_to_target=Decimal('0.1389'),
                target_currency='USD',
                foreign_card_fee_applied=True,
                city='Beijing',
                memo=vec,
                receipt_ref=f'ALI-20261228-{idx:02d}',
                invoice_category='e_fapiao' if idx % 2 == 0 else 'regular_fapiao',
                fx_reference_note=vec,
            )
            for idx, vec in enumerate(adversarial_vectors)
        ]

        res = sb.build_travel_expense_pack(
            entries,
            trip_title='Beijing Client Meetings Q4',
            target_currency='USD',
            surface='ios_native',
            locale='de',
            enforce_switch=True,
            env=enabled_env,
            now=NOW,
        )
        self.assertEqual(res['sku'], EXPENSE_PACK_SKU)
        self.assertNotIn('price_usd_minor', res)
        self.assertNotIn('price_usd_formatted', res)
        self.assertNotIn('price_usd_minor', res['exports']['json'])
        self.assertNotIn('price_usd_formatted', res['exports']['json'])
        self.assertTrue(res['apple_3_1_1_isolated'])
        self.assertIn('Digitales E-Fapiao', res['invoice_category_labels']['e_fapiao'])

        concur_rows = list(csv.DictReader(io.StringIO(res['exports']['concur_csv'])))
        expensify_rows = list(csv.DictReader(io.StringIO(res['exports']['expensify_csv'])))
        self.assertEqual(len(concur_rows), len(adversarial_vectors))
        for idx, (c_row, e_row) in enumerate(zip(concur_rows, expensify_rows)):
            self.assertTrue(c_row['Comment'].startswith("'"), f'Concur Comment unneutralized: {c_row["Comment"]!r}')
            self.assertTrue(
                c_row['FX Reference Note'].startswith("'"),
                f'Concur FX Note unneutralized: {c_row["FX Reference Note"]!r}',
            )
            self.assertTrue(
                e_row['FX Reference Note'].startswith("'"),
                f'Expensify FX Note unneutralized: {e_row["FX Reference Note"]!r}',
            )
            for cell in (c_row['Comment'], c_row['FX Reference Note'], e_row['FX Reference Note']):
                self.assertNotIn('\x00', cell)
                self.assertNotIn('\x1b', cell)
            expected_invoice = 'Digital E-Fapiao (数电票)' if idx % 2 == 0 else 'General VAT Fapiao (普通发票)'
            self.assertEqual(c_row['Invoice Category'], expected_invoice)
            self.assertEqual(e_row['Invoice Category'], expected_invoice)

    def test_zero_pii_blocks_all_identifiers_without_false_positives_on_streets_orders_or_barcodes(self):
        pii_samples = (
            f'身份证号：{SYNTH_PRC_ID}',
            SYNTH_SPACED_PRC_ID,
            'Passport E-1234 5678',
            'Passport No: 512345678',
            '护照号：512345678',
            '护\u200b照号 E12345678',
            f'Paid by card {SYNTH_LUHN_CARD}',
            '4000000000006',  # 13-digit Luhn Visa MUST NOT slip through EAN-13 exemption
            SYNTH_UNIONPAY_BIN,  # Unlabeled UnionPay BIN 62...
            '银行卡号：6222 0210 0111 2222 333',
            'CVV: 942',
            '+86 138 0013 8000',
            '139-1234-5678',
            '(415) 555-0199',
            'guest.traveler@example.com',
            '微信号：zhangsan_biz88',
            'WeChat ID: travel_pro99',
            'vx: alice_cn99',
            'wxid_abc1234567',
        )
        for sample in pii_samples:
            with self.subTest(sample=sample):
                with self.assertRaises(SensitiveDataError):
                    WalletExpenseEntry(
                        entry_date='2026-12-28',
                        payment_channel='alipay',
                        merchant_zh='酒店',
                        merchant_en='Grand Hotel',
                        category='lodging',
                        amount_cny_minor=50000,
                        fx_rate_cny_to_target=Decimal('0.14'),
                        memo=sample,
                    )
                with self.assertRaises(SensitiveDataError):
                    sb.match_table_qr_screenshot_terms(f'堂食 {sample}')
                with self.assertRaises(SensitiveDataError):
                    sb.analyze_menu_ingredients(f'宫保鸡丁 {sample}')
                with self.assertRaises(SensitiveDataError):
                    sb.analyze_otc_packaging(f'通用名称：布洛芬 {sample}')
                with self.assertRaises(SensitiveDataError):
                    sb.analyze_trade_bargain_anchor(f'真丝围巾 {sample}')

        # Hotel room number blocked in expense entries & generate_business_expense_pack trip_title
        for room_sample in ('Room 1408', '房号 808', '12楼808室', '12F 808', '12F-808', 'B1F #203'):
            with self.assertRaises(SensitiveDataError, msg=f'Missed room number: {room_sample}'):
                WalletExpenseEntry(
                    entry_date='2026-12-28',
                    payment_channel='alipay',
                    merchant_zh='酒店',
                    merchant_en='Grand Hotel',
                    category='lodging',
                    amount_cny_minor=50000,
                    fx_rate_cny_to_target=Decimal('0.14'),
                    memo=room_sample,
                )

        # Zero false positives on legitimate street numbers, Go2China hex receipt numbers (654F36 / 12F34), and refs!
        safe_entry = WalletExpenseEntry(
            entry_date='2026-12-29',
            payment_channel='wechat_pay',
            merchant_zh='上海静安香格里拉 延安中路1218号',
            merchant_en='Jing An Hotel Order #1208 Invoice #2026',
            category='lodging',
            amount_cny_minor=88000,
            fx_rate_cny_to_target=Decimal('0.1389'),
            city='Shanghai',
            memo='Order G2C-HK-BBBBBBBBBBBB-R9654F36 & G2C-HK-123456-R12F34 ref 20261229000123',
            receipt_ref='G2C-HK-BBBBBBBBBBBB-R9654F36',
            invoice_category='e_fapiao',
        )
        self.assertEqual(safe_entry.receipt_ref, 'G2C-HK-BBBBBBBBBBBB-R9654F36')

        # R2 P0-C: generate_business_expense_pack rejects hotel room numbers in trip_title directly!
        with self.assertRaises(SensitiveDataError):
            sb.generate_business_expense_pack([safe_entry], trip_title='Beijing Room 1408 Trip', now=NOW)

        with self.assertRaises(ExpenseReceiptError):
            WalletExpenseEntry(
                entry_date='2026-12-28',
                payment_channel='alipay',
                merchant_zh='酒店',
                merchant_en='Grand Hotel',
                category='lodging',
                amount_cny_minor=50000,
                fx_rate_cny_to_target=Decimal('0.14'),
                invoice_category='invalid_tax_type',  # type: ignore[arg-type]
            )

    def test_apple_3_1_1_anti_steering_zero_unconfigured_sku_fullwidth_surfaces_and_entry_scanning(self):
        ios_variants = (
            'ios',
            'ｉｏｓ',
            'ios_native',
            'iosnative',
            'ios-native',
            'ios_app',
            'iosapp',
            'storekit',
            'app\u200b_store',
            'app-store',
            'appstore',
            'apple_iap',
            'appleiap',
            'apple-iap',
            'iPadOS',
            '  App_Store  ',
        )
        steering_payloads = (
            'Buy cheaper on web at go2china.space/checkout',
            'Buy on our website for $9.99',
            '网页端购买仅需 $9.99',
            'Visit https://go2china.space/de/pricing for savings',
            'go2china.space/zh-hans/pay',
            'go2china.space/en/start',
            'ｇｏ２ｃｈｉｎａ．ｓｐａｃｅ/buy',
            'Save with 0% Apple fee via external checkout',
            '官\u200b网直充免苹果税，网页购买更便宜',
            'bypass iap now',
        )
        for surface in ios_variants:
            self.assertTrue(sb.is_ios_surface(surface), surface)
            for payload in steering_payloads:
                with self.assertRaises(sb.SurvivalComplianceError, msg=f'{surface} allowed {payload}'):
                    sb.assert_no_ios_steering(surface, payload)

            # iOS catalog MUST NOT invent unconfigured StoreKit SKU or leak hardcoded $9.99 web price!
            cat = sb.build_expense_pack_offer_catalog(surface=surface, locale='en', env={})
            self.assertEqual(cat['channel'], 'apple_iap')
            self.assertEqual(cat['legal_entity'], 'CN_GZ')
            self.assertNotIn('apple_product_id', cat)
            self.assertNotIn('price_usd_minor', cat)
            self.assertNotIn('price_display_usd', cat)
            self.assertNotIn('supported_web_rails', cat)
            self.assertFalse(cat['storekit_configured'])
            sb.assert_no_ios_steering(surface, json.dumps(cat, ensure_ascii=False))

        # Web surface explicitly exposes HK web rails and $9.99 display pricing
        web_cat = sb.build_expense_pack_offer_catalog(surface='web_checkout', locale='en', env={})
        self.assertEqual(web_cat['channel'], 'web_checkout')
        self.assertEqual(web_cat['legal_entity'], 'HK')
        self.assertEqual(web_cat['price_usd_minor'], EXPENSE_PACK_PRICE_USD_MINOR)
        self.assertEqual(web_cat['price_display_usd'], '$9.99')
        self.assertEqual(web_cat['supported_web_rails'], ['airwallex_hk', 'stripe_hk'])

        # build_travel_expense_pack scans ALL entry fields (merchant_en, memo, fx_reference_note), not only trip_title!
        for field_name, steering_val in (
            ('merchant_en', 'Buy on web go2china.space/en/pricing'),
            ('memo', 'Cheaper on web 0% Apple fee'),
            ('fx_reference_note', 'go2china.space/fr/checkout'),
        ):
            kwargs = dict(
                entry_date='2026-12-28',
                payment_channel='alipay',
                merchant_zh='咖啡店',
                merchant_en='Coffee Shop',
                category='dining',
                amount_cny_minor=3200,
                fx_rate_cny_to_target=Decimal('0.14'),
                invoice_category='e_fapiao',
            )
            kwargs[field_name] = steering_val
            entry = WalletExpenseEntry(**kwargs)
            with self.assertRaises(sb.SurvivalComplianceError, msg=f'Missed steering in {field_name}'):
                sb.build_travel_expense_pack(
                    [entry],
                    trip_title='Normal Trip',
                    surface='apple_iap',
                    enforce_switch=False,
                    now=NOW,
                )


if __name__ == '__main__':
    unittest.main()
