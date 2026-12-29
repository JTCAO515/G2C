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

        # Apple 3.1.1 steering guard rejects web-buy wording on ios_native
        with self.assertRaises(living_os.LivingComplianceError):
            living_os.assert_no_ios_living_steering('ios_native', 'Buy on web at go2china.space/living for 0% Apple fee')

    def test_all_eight_languages_covered_across_living_disclaimers_and_cities(self):
        for loc in ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'):
            self.assertIn(loc, living_os.LEASE_NON_LEGAL_DISCLAIMER_I18N)
            self.assertIn(loc, living_os.DIGITAL_NOMAD_HONEST_NOTICE_I18N)
            for city, profile in living_os.CITY_ONBOARDING_PROFILES.items():
                self.assertIn(loc, profile.names, city)
            for plan_id, plan in living_os.LIVING_SUBSCRIPTION_PLANS.items():
                self.assertIn(loc, plan.titles, plan_id)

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
