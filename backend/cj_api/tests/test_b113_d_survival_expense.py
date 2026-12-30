"""Build 113-D (#2969) tests: Super-App Survival Bridge, AI Lens Trio & $9.99 Concur/Expensify Expense Pack.

Covers:
  1. 8-language zero-fallback parity (`zh`, `en`, `fr`, `ja`, `ru`, `es`, `ko`, `de`) across every table.
  2. Fail-closed feature switches (`CJ_SURVIVAL_BRIDGE_ENABLED`, `CJ_AI_LENS_TRIO_ENABLED`,
     `CJ_COMMERCE_EXPENSE_PACK_ENABLED`, invalid values, new-sales pause).
  3. SAP Concur & Expensify CSV/JSON export with invoice categories (`e_fapiao` 数电票 / `regular_fapiao` 普通发票 /
     `special_fapiao` / `non_tax_summary`), reference FX notes, 3% foreign-card fee, and OWASP CSV formula injection
     neutralization (`=`, `+`, `-`, `@`, `\\t`, `\\r`, `\\n`, Unicode zero-width/fullwidth whitespace).
  4. Strict zero PII leakage (PRC 18-digit ID, passport numbers, Luhn & labeled non-Luhn bank cards, CVV).
  5. Super-App Table-QR screenshot glossary + 8-lang -> pure Simplified Chinese BrightFace allergen/dietary card
     (strictly zero Latin/Kana/Hangul/Cyrillic on face, exact single thank-you == 1, mandatory cross-contamination).
  6. AI Lens Trio Mode 1 (GB 7718 menu/ingredient allergen + hidden sauce highlights + mandatory cross-contamination),
     Mode 2 (OTC literal label translation ONLY + mandatory non-clinical warning with 120 + diagnosis/dosage rejection),
     Mode 3 (legitimate trade/souvenir price anchors + strict zero counterfeit/replica rejection across 8 languages).
  7. Apple 3.1.1 anti-steering (`assert_no_ios_steering` normalized across `ios`, `ios_native`, `ios-native`,
     `ios_app`, `storekit`, `app_store`, `app-store`, `appstore`).
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
import json
import re
import unittest

from cj_api import survival_bridge as sb
from cj_api.commerce import registry
from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.receipts.expense_export import (
    EXPENSE_PACK_PRICE_USD_MINOR,
    EXPENSE_PACK_SKU,
    SWITCH_EXPENSE_PACK_ENABLED,
    ExpenseReceiptError,
    WalletExpenseEntry,
)

NOW = datetime(2026, 12, 30, 3, 15, tzinfo=timezone.utc)
SYNTH_LUHN_CARD = '4111' + '1111' + '1111' + '1111'
SYNTH_NON_LUHN_BANK_CARD = '6222 0210 0111 2222 333'
SYNTH_PRC_ID = '11010519900101123X'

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
    def test_all_eight_languages_are_distinct_and_non_empty_without_english_fallback(self):
        self.assertEqual(sb.SUPPORTED_SURVIVAL_LOCALES, ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))
        non_en_locales = [loc for loc in sb.SUPPORTED_SURVIVAL_LOCALES if loc != 'en']

        # Mandatory disclaimers & warnings
        for mapping_name, table in (
            ('CROSS_CONTAMINATION_DISCLAIMER_I18N', sb.CROSS_CONTAMINATION_DISCLAIMER_I18N),
            ('OTC_NON_CLINICAL_WARNING_I18N', sb.OTC_NON_CLINICAL_WARNING_I18N),
            ('TRADE_ANCHOR_DISCLAIMER_I18N', sb.TRADE_ANCHOR_DISCLAIMER_I18N),
        ):
            self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES), mapping_name)
            en_val = table['en'].strip()
            self.assertTrue(en_val)
            for loc in non_en_locales:
                val = table[loc].strip()
                self.assertTrue(val, f'{mapping_name}[{loc}] empty')
                self.assertNotEqual(val, en_val, f'{mapping_name}[{loc}] fell back to English')

        # Table-QR glossary items
        self.assertGreaterEqual(len(sb.TABLE_QR_GLOSSARY), 12)
        for item in sb.TABLE_QR_GLOSSARY:
            for field_name, table in (('meaning', item.meaning), ('action_tip', item.action_tip)):
                self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
                en_val = table['en']
                for loc in non_en_locales:
                    self.assertTrue(table[loc].strip(), f'{item.item_id}.{field_name}[{loc}]')
                    self.assertNotEqual(table[loc], en_val, f'{item.item_id}.{field_name}[{loc}]')

        # GB 7718 allergens & dietary preferences
        self.assertEqual(len(sb.GB7718_ALLERGENS), 9)
        for spec in sb.GB7718_ALLERGENS:
            self.assertEqual(set(spec.names.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            self.assertEqual(set(spec.hidden_sauce_note.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(spec.names[loc], spec.names['en'], f'{spec.key}.names[{loc}]')
                self.assertNotEqual(
                    spec.hidden_sauce_note[loc],
                    spec.hidden_sauce_note['en'],
                    f'{spec.key}.hidden_sauce_note[{loc}]',
                )

        # OTC fields, trade anchors, invoice categories, expense pack UI copy
        for field in sb.OTC_LABEL_FIELDS:
            self.assertEqual(set(field.localized_label.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(field.localized_label[loc], field.localized_label['en'])

        for anchor in sb.LEGITIMATE_TRADE_ANCHORS:
            self.assertEqual(set(anchor.title.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            self.assertEqual(set(anchor.quality_checkpoints.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(anchor.title[loc], anchor.title['en'])
                self.assertNotEqual(anchor.quality_checkpoints[loc], anchor.quality_checkpoints['en'])

        for inv_cat in sb.INVOICE_CATEGORIES:
            table = sb.INVOICE_CATEGORY_I18N[inv_cat]
            self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(table[loc], table['en'], f'invoice_category {inv_cat}[{loc}]')

        for ui_key, table in sb.EXPENSE_PACK_UI_COPY_I18N.items():
            self.assertEqual(set(table.keys()), set(sb.SUPPORTED_SURVIVAL_LOCALES))
            for loc in non_en_locales:
                self.assertNotEqual(table[loc], table['en'], f'expense_ui {ui_key}[{loc}]')


class TestB113DSuperAppSurvivalBridge(unittest.TestCase):
    def test_table_qr_screenshot_matcher_recognizes_core_controls(self):
        sample_ocr = '桌号 A12 | 堂食 / 外带 | 口味：免辣 少冰 少糖 不要香菜 | 选好了 -> 提交订单 -> 结账 开发票'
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
            # Strictly pure Simplified Chinese face across all 8 traveler locales
            self.assertTrue(_HAN_RE.search(face))
            self.assertIsNone(_LATIN_RE.search(face), f'Latin leaked in {loc}: {face}')
            self.assertIsNone(_KANA_RE.search(face), f'Kana leaked in {loc}: {face}')
            self.assertIsNone(_HANGUL_RE.search(face), f'Hangul leaked in {loc}: {face}')
            self.assertIsNone(_CYRILLIC_RE.search(face), f'Cyrillic leaked in {loc}: {face}')

            # Single thank-you == 1
            self.assertEqual(card['thank_you_count'], 1)
            self.assertEqual(face.count('谢谢'), 1)

            # Explicit cross-contamination clause on both face and localized traveler disclaimer
            self.assertIn('交叉污染', face)
            self.assertIn('共用炒锅', face)
            self.assertFalse(card['allergen_guarantee'])
            self.assertIn('120', card['cross_contamination_disclaimer'])
            self.assertEqual(card['cross_contamination_disclaimer'], sb.CROSS_CONTAMINATION_DISCLAIMER_I18N[loc])

    def test_allergen_card_rejects_empty_and_unknown_keys(self):
        with self.assertRaises(sb.SurvivalBridgeError):
            sb.build_allergen_brightface_card([], dietary_keys=[])
        with self.assertRaises(sb.SurvivalBridgeError):
            sb.build_allergen_brightface_card(['unlisted_custom_allergen'])


class TestB113DAILensTrioSafetyGuards(unittest.TestCase):
    def test_mode1_menu_ingredients_highlights_gb7718_allergens_hidden_sauces_and_cross_contamination(self):
        menu_ocr = '宫保鸡丁（含花生米、生抽酱油）\n蚝油生菜\n芝麻酱拌面（小麦面粉、香油）'
        res = sb.analyze_ai_lens_trio('menu_ingredients', menu_ocr, locale='fr')
        self.assertEqual(res['gb7718_standard'], 'GB 7718')
        self.assertFalse(res['allergen_guarantee'])
        self.assertIn('120', res['cross_contamination_disclaimer'])
        self.assertEqual(res['cross_contamination_disclaimer'], sb.CROSS_CONTAMINATION_DISCLAIMER_I18N['fr'])

        keys = {item['allergen_key'] for item in res['detected_allergens']}
        self.assertTrue({'peanut', 'shellfish', 'wheat', 'soy', 'sesame'} <= keys)
        shellfish_item = next(item for item in res['detected_allergens'] if item['allergen_key'] == 'shellfish')
        self.assertIn('蚝油', shellfish_item['hidden_sauce_matches'])

    def test_mode2_otc_packaging_literal_translation_only_and_mandatory_non_clinical_warning(self):
        otc_ocr = (
            '乙类非处方药 OTC\n'
            '通用名称：布洛芬缓释胶囊\n'
            '成分：本品主要成分为布洛芬。\n'
            '批准文号：国药准字H10900089\n'
            '贮藏：密封保存，阴凉干燥处。\n'
            '有效期：36个月'
        )
        for loc in sb.SUPPORTED_SURVIVAL_LOCALES:
            res = sb.analyze_ai_lens_trio('otc_packaging', otc_ocr, locale=loc)
            self.assertTrue(res['is_literal_translation_only'])
            self.assertFalse(res['is_clinical_diagnosis'])
            self.assertFalse(res['is_dosage_advice'])
            self.assertEqual(res['emergency_number'], '120')
            self.assertEqual(res['non_clinical_warning_zh'], '严禁临床诊断/用药剂量建议，请咨询执业药师或拨打 120')
            self.assertIn('120', res['non_clinical_warning'])
            self.assertEqual(res['non_clinical_warning'], sb.OTC_NON_CLINICAL_WARNING_I18N[loc])
            section_keys = {s['field_key'] for s in res['extracted_sections']}
            self.assertTrue({'otc_badge', 'generic_name', 'ingredients', 'approval_number', 'expiry_storage'} <= section_keys)
            zh_terms = {h['zh'] for h in res['literal_glossary_hits']}
            self.assertIn('布洛芬', zh_terms)
            self.assertIn('乙类非处方药', zh_terms)

        # Clinical diagnosis, dosage advice, or cure claims MUST be rejected fail-closed!
        clinical_violations = (
            '临床诊断：您患有细菌性肺炎',
            '用药剂量建议：每次服用2粒，每日3次',
            'Recommended dosage: take 2 tablets every 6 hours',
            'Diagnosis: you have flu and this will cure fever',
            '包治百病，药到病除',
        )
        for bad in clinical_violations:
            with self.subTest(bad=bad):
                with self.assertRaises(sb.SurvivalComplianceError):
                    sb.analyze_otc_packaging(bad, locale='zh')

    def test_mode3_trade_bargain_anchors_strictly_zero_counterfeit_and_single_thanks(self):
        res = sb.analyze_ai_lens_trio('trade_bargain_anchor', '杭州桑蚕丝围巾 景德镇茶具', locale='ja')
        self.assertTrue(res['counterfeit_excluded'])
        self.assertTrue(res['legitimate_goods_only'])
        self.assertTrue(res['matched_directly'])
        ids = {a['anchor_id'] for a in res['anchors']}
        self.assertEqual(ids, {'hangzhou_silk_scarf', 'porcelain_tea_set'})
        for anchor in res['anchors']:
            self.assertEqual(anchor['bargain_card_thank_you_count'], 1)
            self.assertEqual(anchor['bargain_card_zh'].count('谢谢'), 1)

        counterfeit_queries = (
            '高仿名牌包砍价攻略',
            '超A复刻表价格锚点',
            '三元里A货皮具',
            '仿牌运动鞋批发价',
            'Best 1:1 replica luxury watch price',
            'Superfake designer bag bargain guide',
            'Contrefaçon sac de luxe',
            'Fälschung Markenuhren',
            '偽ブランド バッグ 価格',
            '짝퉁 명품 가방 시세',
            'Подделка брендовых часов',
            'Falsificación reloj de lujo',
        )
        for bad in counterfeit_queries:
            with self.subTest(bad=bad):
                with self.assertRaises(sb.SurvivalComplianceError):
                    sb.analyze_trade_bargain_anchor(bad, locale='en')


class TestB113DExpensePackSecurityAndApple311(unittest.TestCase):
    def test_concur_and_expensify_export_includes_fapiao_category_fx_note_and_blocks_formula_injection(self):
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
                amount_cny_minor=35000,  # > ¥200 -> 3% card fee = 1050 fen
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
        self.assertEqual(res['price_usd_minor'], EXPENSE_PACK_PRICE_USD_MINOR)
        self.assertTrue(res['apple_3_1_1_isolated'])
        self.assertTrue(res['privacy_attestation']['zero_pii_written'])
        self.assertTrue(res['privacy_attestation']['csv_formula_injection_protected'])
        self.assertEqual(res['locale'], 'de')
        self.assertIn('Digitales E-Fapiao', res['invoice_category_labels']['e_fapiao'])

        concur_rows = list(csv.DictReader(io.StringIO(res['exports']['concur_csv'])))
        expensify_rows = list(csv.DictReader(io.StringIO(res['exports']['expensify_csv'])))
        self.assertEqual(len(concur_rows), len(adversarial_vectors))
        self.assertEqual(len(expensify_rows), len(adversarial_vectors))

        for idx, (c_row, e_row) in enumerate(zip(concur_rows, expensify_rows)):
            self.assertTrue(c_row['Comment'].startswith("'"), f'Concur Comment unneutralized: {c_row["Comment"]!r}')
            self.assertTrue(
                c_row['FX Reference Note'].startswith("'"),
                f'Concur FX Reference Note unneutralized: {c_row["FX Reference Note"]!r}',
            )
            self.assertTrue(
                e_row['FX Reference Note'].startswith("'"),
                f'Expensify FX Reference Note unneutralized: {e_row["FX Reference Note"]!r}',
            )
            expected_invoice = 'Digital E-Fapiao (数电票)' if idx % 2 == 0 else 'General VAT Fapiao (普通发票)'
            self.assertEqual(c_row['Invoice Category'], expected_invoice)
            self.assertEqual(e_row['Invoice Category'], expected_invoice)

        # JSON payload preserves invoice category & FX note
        json_entries = res['exports']['json']['entries']
        self.assertEqual(json_entries[0]['invoice_category'], 'e_fapiao')
        self.assertEqual(json_entries[1]['invoice_category'], 'regular_fapiao')

    def test_zero_pii_blocks_prc_id_passport_luhn_and_labeled_bank_cards_and_cvv(self):
        pii_samples = (
            f'身份证号：{SYNTH_PRC_ID}',
            SYNTH_PRC_ID,
            'Passport E12345678',
            f'Paid by card {SYNTH_LUHN_CARD}',
            f'银行卡号：{SYNTH_NON_LUHN_BANK_CARD}',
            'CVV: 942',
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
                    WalletExpenseEntry(
                        entry_date='2026-12-28',
                        payment_channel='alipay',
                        merchant_zh='酒店',
                        merchant_en='Grand Hotel',
                        category='lodging',
                        amount_cny_minor=50000,
                        fx_rate_cny_to_target=Decimal('0.14'),
                        fx_reference_note=sample,
                    )
                with self.assertRaises(SensitiveDataError):
                    sb.match_table_qr_screenshot_terms(f'堂食 {sample}')
                with self.assertRaises(SensitiveDataError):
                    sb.analyze_menu_ingredients(f'宫保鸡丁 {sample}')
                with self.assertRaises(SensitiveDataError):
                    sb.analyze_otc_packaging(f'通用名称：布洛芬 {sample}')
                with self.assertRaises(SensitiveDataError):
                    sb.analyze_trade_bargain_anchor(f'真丝围巾 {sample}')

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

    def test_apple_3_1_1_anti_steering_normalizes_all_ios_surface_variants(self):
        ios_variants = (
            'ios',
            'iOS',
            'ios_native',
            'ios-native',
            'ios_app',
            'storekit',
            'StoreKit',
            'app_store',
            'app-store',
            'appstore',
            '  App_Store  ',
        )
        steering_payloads = (
            'Buy cheaper on web at go2china.space/checkout',
            'Save with 0% Apple fee via external checkout',
            '官网直充免苹果税，网页购买更便宜',
            'bypass iap now',
        )
        for surface in ios_variants:
            self.assertTrue(sb.is_ios_surface(surface), surface)
            for payload in steering_payloads:
                with self.assertRaises(sb.SurvivalComplianceError, msg=f'{surface} allowed {payload}'):
                    sb.assert_no_ios_steering(surface, payload)

            # Catalog on every iOS surface strictly omits web rails and passes anti-steering
            cat = sb.build_expense_pack_offer_catalog(surface=surface, locale='en', env={})
            self.assertEqual(cat['channel'], 'apple_iap')
            self.assertEqual(cat['legal_entity'], 'CN_GZ')
            self.assertNotIn('supported_web_rails', cat)
            sb.assert_no_ios_steering(surface, json.dumps(cat, ensure_ascii=False))

        # Web surface permits web checkout rails and is not blocked by iOS anti-steering
        self.assertFalse(sb.is_ios_surface('web_checkout'))
        sb.assert_no_ios_steering('web_checkout', 'go2china.space/checkout')
        web_cat = sb.build_expense_pack_offer_catalog(surface='web_checkout', locale='en', env={})
        self.assertEqual(web_cat['channel'], 'web_checkout')
        self.assertEqual(web_cat['legal_entity'], 'HK')
        self.assertEqual(web_cat['supported_web_rails'], ['airwallex_hk', 'stripe_hk'])

        # build_travel_expense_pack rejects iOS web-steering trip title on Apple surfaces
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
        with self.assertRaises(sb.SurvivalComplianceError):
            sb.build_travel_expense_pack(
                [sample_entry],
                trip_title='Buy cheaper on web at go2china.space/checkout',
                surface='storekit',
                enforce_switch=False,
                now=NOW,
            )


if __name__ == '__main__':
    unittest.main()
