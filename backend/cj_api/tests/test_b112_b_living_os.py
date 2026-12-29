"""Build 112-B (#B04 G2C Living): Backend tests for Living OS, 8 cities, 12-clause lease scan & subscriptions."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import unittest

from cj_api import living_os
from cj_api import scene_pack_config as spc
from cj_feasibility import residence_183 as r183

ROOT = Path(__file__).resolve().parents[3]


class TestB112BLivingOS(unittest.TestCase):
    def test_switches_fail_closed_by_default_and_on_invalid_values(self):
        self.assertFalse(living_os.is_living_os_enabled({}))
        self.assertFalse(living_os.is_living_os_enabled({'CJ_LIVING_OS_ENABLED': 'off'}))
        self.assertFalse(living_os.is_living_os_enabled({'CJ_LIVING_OS_ENABLED': 'true'}))
        self.assertFalse(living_os.is_living_os_enabled({'CJ_LIVING_OS_ENABLED': '1'}))
        self.assertTrue(living_os.is_living_os_enabled({'CJ_LIVING_OS_ENABLED': 'on'}))

        with self.assertRaises(living_os.LivingOSDisabledError):
            living_os.require_living_os_enabled({})

        # Subscription sales fail closed unless BOTH CJ_LIVING_OS_ENABLED and CJ_COMMERCE_ENABLED are 'on'
        # AND CJ_COMMERCE_NEW_SALES_PAUSED is not 'on'.
        self.assertFalse(living_os.is_living_subscription_sales_enabled({'CJ_LIVING_OS_ENABLED': 'on'}))
        self.assertFalse(living_os.is_living_subscription_sales_enabled({'CJ_COMMERCE_ENABLED': 'on'}))
        self.assertFalse(living_os.is_living_subscription_sales_enabled({
            'CJ_LIVING_OS_ENABLED': 'on',
            'CJ_COMMERCE_ENABLED': 'on',
            'CJ_COMMERCE_NEW_SALES_PAUSED': 'on',
        }))
        self.assertTrue(living_os.is_living_subscription_sales_enabled({
            'CJ_LIVING_OS_ENABLED': 'on',
            'CJ_COMMERCE_ENABLED': 'on',
        }))

    def test_eight_cities_onboarding_checklists_match_living_scene_pack_and_gbt2260(self):
        living_pack = spc.load_pack('living')
        self.assertEqual(living_os.LIVING_CITIES, living_pack.cities)
        self.assertEqual(len(living_os.LIVING_CITIES), 8)

        for city in living_os.LIVING_CITIES:
            self.assertEqual(living_os.LIVING_CITY_ADCODES[city], spc.resolve_city_adcode(city))
            checklist_en = living_os.get_city_onboarding_checklist(city, locale='en')
            checklist_zh = living_os.get_city_onboarding_checklist(city, locale='zh')
            self.assertEqual(checklist_en['city'], city)
            self.assertEqual(checklist_en['adcode'], living_os.LIVING_CITY_ADCODES[city])
            self.assertEqual([s['category'] for s in checklist_en['steps']], [
                'police_registration', 'sim_mrz', 'bank_account', 'payment_limit',
            ])
            self.assertIn('临时住宿登记表', checklist_en['steps'][0]['landlord_brightface_zh'])
            self.assertIn('MRZ', checklist_en['steps'][1]['detail'])
            self.assertIn('MRZ', checklist_zh['steps'][1]['detail'])
            self.assertFalse(checklist_en['privacy_attestation']['china_has_digital_nomad_visa'])
            self.assertFalse(checklist_en['privacy_attestation']['visa_free_30_allows_local_employment'])
            r183.assert_honest_living_compliance(str(checklist_en['honest_compliance_notice']))
            r183.assert_honest_living_compliance(str(checklist_zh['honest_compliance_notice']))

        # Dali & Sanya must carry short_stay_work_warning=True
        self.assertTrue(living_os.get_city_onboarding_checklist('dali')['short_stay_work_warning'])
        self.assertTrue(living_os.get_city_onboarding_checklist('sanya')['short_stay_work_warning'])

        with self.assertRaises(living_os.LivingOSError):
            living_os.get_city_onboarding_checklist('atlantis')

    def test_twelve_clause_lease_scanner_red_flags_ephemeral_24h_and_zero_raw_echo(self):
        self.assertEqual(len(living_os.LEASE_RED_FLAG_RULES), 12)
        self.assertEqual([r.number for r in living_os.LEASE_RED_FLAG_RULES], list(range(1, 13)))

        submitted = datetime(2026, 12, 29, 2, 0, tzinfo=timezone.utc)
        risky_lease = (
            '甲方与乙方签订房屋租赁合同。月租金人民币8000元，押三付三，若提前退租押金概不退还。'
            '本房按商水商电标准计费。房东不配合办理住宿登记，且无法提供产权证。'
            '一切维修费用均由乙方承担，甲方可随时收回房屋，绝不开具发票。'
            '租客证件：护照号 E12345678 银行卡 6222 0210 0111 2222 333'
        )
        result = living_os.scan_lease_clauses(risky_lease, locale='zh', submitted_at=submitted)
        self.assertEqual(result['clause_count'], 12)
        self.assertGreaterEqual(result['red_flag_count'], 7)
        self.assertEqual(result['ephemeral_ttl_hours'], 24)
        self.assertEqual(result['expires_at'], '2026-12-30T02:00:00+00:00')
        self.assertFalse(result['stored_in_long_term_memory'])
        self.assertFalse(result['eligible_for_model_training'])
        self.assertFalse(result['persisted_raw_contract'])
        self.assertFalse(result['is_legal_advice'])
        self.assertTrue(result['pii_redaction_warning'])
        self.assertIn('passport_number', result['detected_pii_categories'])
        self.assertIn('bank_card_number', result['detected_pii_categories'])

        # Raw contract text and PII must NEVER be echoed in the output payload!
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn('E12345678', serialized)
        self.assertNotIn('6222 0210', serialized)

        by_id = {f['id']: f for f in result['findings']}
        self.assertEqual(by_id['deposit_ratio_and_refund']['severity'], 'red_flag')
        self.assertEqual(by_id['police_registration_cooperation']['severity'], 'red_flag')
        self.assertEqual(by_id['ownership_and_sublease_verification']['severity'], 'red_flag')
        self.assertEqual(by_id['appliance_inventory_and_repairs']['severity'], 'red_flag')
        self.assertEqual(by_id['landlord_default_and_entry_notice']['severity'], 'red_flag')
        self.assertEqual(by_id['fapiao_and_tax_responsibility']['severity'], 'red_flag')

        # Fail-closed on empty, oversized, or naive timestamp.
        with self.assertRaises(living_os.LivingOSError):
            living_os.scan_lease_clauses('   ')
        with self.assertRaises(living_os.LivingOSError):
            living_os.scan_lease_clauses('a' * (living_os.MAX_LEASE_TEXT_CHARS + 1))
        with self.assertRaises(living_os.LivingOSError):
            living_os.scan_lease_clauses('月租金5000元', submitted_at=datetime(2026, 12, 29, 2, 0))

    def test_subscription_plans_pricing_fail_closed_and_apple_3_1_1_isolation(self):
        # Default env -> fail-closed
        with self.assertRaises(living_os.LivingOSDisabledError):
            living_os.quote_living_subscription('living_standard_monthly', source_channel='apple_iap', env={})

        enabled_env = {'CJ_LIVING_OS_ENABLED': 'on', 'CJ_COMMERCE_ENABLED': 'on'}
        expected_prices = {
            'living_standard_monthly': (699, '$6.99', 30, 3, 0),
            'living_standard_annual': (4999, '$49.99', 365, 3, 0),
            'living_expat_pro_monthly': (1299, '$12.99', 30, None, 2),
            'living_expat_pro_annual': (9999, '$99.99', 365, None, 2),
        }
        for plan_id, (cents, display, days, scans, calls) in expected_prices.items():
            iap = living_os.quote_living_subscription(plan_id, source_channel='apple_iap', locale='de', env=enabled_env)
            self.assertEqual(iap['price_usd_cents'], cents)
            self.assertEqual(iap['price_display_usd'], display)
            self.assertEqual(iap['duration_days'], days)
            self.assertEqual(iap['lease_scans_per_year'], scans)
            self.assertEqual(iap['concierge_calls_per_month'], calls)
            self.assertEqual(iap['legal_entity'], 'CN_GZ')
            self.assertEqual(iap['ledger_domain'], 'apple_iap_living')
            living_os.assert_no_ios_living_steering('ios_native', json.dumps(iap, ensure_ascii=False))

            web = living_os.quote_living_subscription(plan_id, source_channel='web_checkout', locale='en', env=enabled_env)
            self.assertEqual(web['legal_entity'], 'HK')
            self.assertEqual(web['ledger_domain'], 'web_living')

        # Entity mismatch fails closed
        with self.assertRaises(living_os.LivingComplianceError):
            living_os.quote_living_subscription(
                'living_standard_monthly', source_channel='apple_iap', legal_entity='HK', env=enabled_env
            )
        with self.assertRaises(living_os.LivingComplianceError):
            living_os.quote_living_subscription(
                'living_standard_monthly', source_channel='web_checkout', legal_entity='CN_GZ', env=enabled_env
            )

        # Apple 3.1.1 steering guard rejects web-buy wording across ALL normalized iOS surfaces
        for surface in ('ios_native', 'IOS', 'ios_app', 'StoreKit', 'app_store'):
            with self.assertRaises(living_os.LivingComplianceError):
                living_os.assert_no_ios_living_steering(surface, 'Buy on web at go2china.space/living for 0% Apple fee')

    def test_pii_detection_redaction_and_prc_id_not_flagged_as_bank_card(self):
        # 18-digit PRC ID MUST NOT falsely trigger bank_card_number!
        prc_id_only = '出租方身份证号：110105199003071234，月租金 6000 元。'
        cats = living_os.detect_lease_pii_categories(prc_id_only)
        self.assertEqual(cats, ['prc_id_number'])
        self.assertNotIn('bank_card_number', cats)

        # Full PII bundle: PRC ID, varied passport forms, bank card, mobile (+86/hyphen/plain), detailed address.
        sample = (
            '甲方身份证 44010619880512123X，联系电话 +86 138-0013-8000；'
            '乙方护照号码：E12345678（备用 Passport: G98765432），'
            '收租卡号 6222 0210 0111 2222 333，'
            '房屋坐落于北京市朝阳区建国路88号院3号楼2单元501室，'
            '另有天河花园A座1203室。'
        )
        detected = living_os.detect_lease_pii_categories(sample)
        self.assertEqual(
            set(detected),
            {'prc_id_number', 'passport_number', 'bank_card_number', 'phone_number', 'detailed_address'},
        )
        redacted = living_os.redact_lease_pii(sample)
        for leaked in (
            '44010619880512123X', '138-0013-8000', 'E12345678', 'G98765432',
            '6222 0210 0111 2222 333', '88号院3号楼2单元501室', '天河花园A座1203室',
        ):
            self.assertNotIn(leaked, redacted, leaked)
        for token in (
            '[REDACTED_PRC_ID]', '[REDACTED_PASSPORT]', '[REDACTED_BANK_CARD]',
            '[REDACTED_PHONE]', '[REDACTED_ADDRESS]',
        ):
            self.assertIn(token, redacted)

        # Plain word after "passport" must NOT trigger false passport positive.
        clean = 'Please bring your passport copy and lease agreement.'
        self.assertEqual(living_os.detect_lease_pii_categories(clean), [])

        # Non-datetime submitted_at fails closed cleanly with ValueError (LivingOSError).
        with self.assertRaises(living_os.LivingOSError):
            living_os.scan_lease_clauses('月租金5000元', submitted_at='2026-12-29T00:00:00Z')  # type: ignore[arg-type]

        # Optional switch enforcement on onboarding & lease scan fails closed when off.
        with self.assertRaises(living_os.LivingOSDisabledError):
            living_os.get_city_onboarding_checklist('beijing', enforce_switch=True, env={})
        with self.assertRaises(living_os.LivingOSDisabledError):
            living_os.scan_lease_clauses('月租金5000元', enforce_switch=True, env={})

    def test_expanded_lease_red_flag_patterns_catch_high_frequency_phrasings(self):
        cases = {
            'deposit_ratio_and_refund': ['押金不退', '押金不予退还'],
            'payment_cycle': ['逾期每天收取1%违约金', '逾期每日按0.5%收取', '逾期每天加收千分之五'],
            'property_management_and_utilities': ['水电按商业标准计费', '按商业用电标准'],
            'early_termination_penalty': ['提前退租须赔付2个月房租'],
            'police_registration_cooperation': ['不可办理外籍人士住宿登记', '拒绝配合住宿登记'],
            'landlord_default_and_entry_notice': ['房东或中介可随时看房'],
            'fapiao_and_tax_responsibility': ['本套房不提供发票', '租金不开票'],
        }
        for expected_id, phrases in cases.items():
            for phrase in phrases:
                res = living_os.scan_lease_clauses(phrase, locale='zh')
                by_id = {f['id']: f for f in res['findings']}
                self.assertEqual(by_id[expected_id]['severity'], 'red_flag', f'{expected_id} missed {phrase!r}')

    def test_all_eight_languages_covered_across_living_disclaimers_onboarding_and_lease(self):
        non_en = ('zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
        for loc in ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'):
            self.assertIn(loc, living_os.LEASE_NON_LEGAL_DISCLAIMER_I18N)
            self.assertIn(loc, living_os.DIGITAL_NOMAD_HONEST_NOTICE_I18N)
            for city, profile in living_os.CITY_ONBOARDING_PROFILES.items():
                self.assertIn(loc, profile.names, city)
            for plan_id, plan in living_os.LIVING_SUBSCRIPTION_PLANS.items():
                self.assertIn(loc, plan.titles, plan_id)

        # Verify Korean Dali uses standard transliteration '달리' (never '다리').
        self.assertEqual(living_os.CITY_ONBOARDING_PROFILES['dali'].names['ko'], '달리')

        # Verify ALL 8 cities' 4 onboarding steps and ALL 12 lease clauses localize across all 6 non-ZH/EN languages!
        for city in living_os.LIVING_CITIES:
            en_steps = [s['detail'] for s in living_os.get_city_onboarding_checklist(city, locale='en')['steps']]
            for loc in non_en:
                loc_steps = [s['detail'] for s in living_os.get_city_onboarding_checklist(city, locale=loc)['steps']]
                for idx, (en_text, loc_text) in enumerate(zip(en_steps, loc_steps)):
                    self.assertNotEqual(loc_text, en_text, f'{city} step {idx} fell back to EN for {loc}')

        en_scan = living_os.scan_lease_clauses('月租金5000元', locale='en')['findings']
        for loc in non_en:
            loc_scan = living_os.scan_lease_clauses('月租金5000元', locale=loc)['findings']
            for en_item, loc_item in zip(en_scan, loc_scan):
                self.assertNotEqual(loc_item['title'], en_item['title'], f"{en_item['id']} title fell back to EN for {loc}")
                self.assertNotEqual(loc_item['guidance'], en_item['guidance'], f"{en_item['id']} guidance fell back to EN for {loc}")

    def test_residence_183_integrates_cleanly_with_living_workflow(self):
        permit = r183.evaluate_residence_permit('Z', date(2027, 1, 20), as_of=date(2026, 12, 29), locale='en')
        self.assertTrue(permit.renewal_window_open)
        self.assertEqual(permit.days_remaining, 22)
        tax = r183.calculate_183_day_stay(
            [r183.StayInterval(date(2026, 6, 1), None)],
            calendar_year=2026,
            as_of=date(2026, 12, 29),
            locale='en',
        )
        self.assertTrue(tax.reached_183)
        self.assertEqual(tax.cumulative_days, 212)


if __name__ == '__main__':
    unittest.main()
