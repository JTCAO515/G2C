"""Unit & HTTP API tests for Build 110 B110-3: Trip Readiness Kit & $9.99 Business Expense Pack.

Uses `unittest.TestCase` so both `scripts/test.py` (`unittest discover`) and `pytest` execute every test.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import unittest

from fastapi.testclient import TestClient

from cj_api.commerce import registry
from cj_api.commerce.api import CallerIdentity, CommerceServices, create_commerce_app
from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.orders.repository import CommerceOrder
from cj_api.commerce.orders.state_machine import OrderStatus, PaymentStatus, RefundStatus
from cj_api.commerce.readiness import (
    DeviceCompatibilityInput,
    TripStopInput,
    derive_esim_plan_recommendation,
    derive_official_exclusive_venues,
    derive_trip_readiness_kit,
    detect_device_eligibility,
    validate_transit_240h_route,
)
from cj_api.commerce.receipts.expense_export import (
    EXPENSE_PACK_NON_TAX_DISCLAIMER_EN,
    EXPENSE_PACK_PRICE_USD_MINOR,
    EXPENSE_PACK_SKU,
    SWITCH_EXPENSE_PACK_ENABLED,
    ExpenseReceiptError,
    WalletExpenseEntry,
    generate_business_expense_pack,
    generate_expense_receipt,
    is_expense_pack_enabled,
)

NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
SYNTH_CARD = '4111' + '1111' + '1111' + '1111'


class TripReadinessDerivationTests(unittest.TestCase):
    def test_esim_days_always_adds_one_buffer_day_and_maps_tiers(self):
        cases = [
            (1, 2, 3),
            (2, 3, 3),
            (6, 7, 7),
            (7, 8, 10),
            (9, 10, 10),
            (14, 15, 15),
            (15, 16, 30),
            (30, 31, 60),
        ]
        for trip_days, expected_cov, expected_tier in cases:
            rec = derive_esim_plan_recommendation(trip_days)
            self.assertEqual(rec['trip_days'], trip_days)
            self.assertEqual(rec['recommended_coverage_days'], expected_cov)
            self.assertEqual(rec['recommended_tier_days'], expected_tier)
            self.assertTrue(rec['device_compatibility']['esim_supported'])
            self.assertEqual(rec['device_compatibility']['recommended_channel'], 'native_esim')

    def test_silent_ch_a_and_carrier_locked_never_churn_and_switch_to_physical_sim_and_plus86(self):
        ch_a = detect_device_eligibility(DeviceCompatibilityInput(device_region='CH/A', device_model='iPhone16,2 A3108'))
        self.assertFalse(ch_a['esim_supported'])
        self.assertTrue(ch_a['is_mainland_ch_a'])
        self.assertEqual(ch_a['eligibility'], 'mainland_china_dual_sim')
        self.assertEqual(ch_a['recommended_channel'], 'physical_sim_and_plus86_fallback')
        opt_ids = {o['option_id'] for o in ch_a['fallback_options']}
        self.assertIn('airport_physical_tourist_sim', opt_ids)
        self.assertIn('compliant_plus86_sms_secondary', opt_ids)
        self.assertIn('airport_pocket_wifi', opt_ids)
        self.assertTrue(all(o['affiliate_active'] is False for o in ch_a['fallback_options']))

        locked = detect_device_eligibility(DeviceCompatibilityInput(device_region='LL/A', carrier_locked=True))
        self.assertFalse(locked['esim_supported'])
        self.assertEqual(locked['eligibility'], 'carrier_locked')
        self.assertTrue(locked['carrier_locked'])
        self.assertEqual(len(locked['fallback_options']), 3)

        ready = detect_device_eligibility(
            DeviceCompatibilityInput(device_region='LL/A', carrier_locked=False, ios_version_major=18, ios_version_minor=2)
        )
        self.assertTrue(ready['esim_supported'])
        self.assertTrue(ready['one_tap_ios_install_supported'])
        self.assertEqual(ready['fallback_options'], [])

    def test_all_ten_official_exclusive_venues_have_zero_commission_and_countdowns(self):
        # Visit 2027-01-08 vs NOW 2026-12-28 (Beijing 18:00):
        # Palace Museum window=7 -> opens 2027-01-01 20:00 Beijing; National Museum window=7 -> opens 2027-01-01 17:00
        stops = [
            TripStopInput(name_zh='故宫博物院', name_en='The Palace Museum', visit_date=date(2027, 1, 8)),
            TripStopInput(name_zh='陕西历史博物馆', name_en='Shaanxi History Museum', visit_date=date(2027, 1, 10)),
            TripStopInput(name_zh='慕田峪长城', name_en='Mutianyu Great Wall', visit_date=date(2027, 1, 9)),
        ]
        result = derive_official_exclusive_venues(stops, include_all_ten=True, now=NOW)
        self.assertEqual(result['official_exclusive_count'], 10)
        self.assertTrue(result['zero_commission_anchor'])
        self.assertEqual(len(result['all_official_exclusive_venues']), 10)

        # Mutianyu is partner_links=true so it must NOT appear in official-exclusive list.
        matched_ids = [v['venue_id'] for v in result['matched_trip_venues']]
        self.assertEqual(matched_ids, ['beijing.palace-museum', 'xian.shaanxi-history-museum'])

        palace = result['matched_trip_venues'][0]
        self.assertEqual(palace['status'], 'upcoming')
        self.assertEqual(palace['window_days'], 7)
        self.assertEqual(palace['release_time_beijing'], '20:00')
        self.assertEqual(palace['opens_at_beijing'], '2027-01-01T20:00:00+08:00')
        self.assertEqual(palace['reminder_fire_at_beijing'], '2027-01-01T19:50:00+08:00')

        # Hard ADR-0018 zero-commission trust anchor assertions across all 10 venues:
        for venue in result['all_official_exclusive_venues'] + result['matched_trip_venues']:
            self.assertTrue(venue['official_only'])
            self.assertEqual(venue['commission_rate'], 0)
            self.assertFalse(venue['affiliate_active'])
            self.assertEqual(venue['commercial_cards'], [])
            self.assertTrue(venue['official_url'].startswith('https://'))

    def test_transit_240h_blocks_same_origin_return_and_allows_hk_mo_tw(self):
        blocked = validate_transit_240h_route('US', 'USA', locale='en')
        self.assertEqual(blocked['verdict'], 'blocked_same_origin_return')
        self.assertFalse(blocked['eligible_route_pattern'])

        hk_ok = validate_transit_240h_route('US', 'Hong Kong', locale='zh')
        self.assertEqual(hk_ok['verdict'], 'valid_third_region')
        self.assertTrue(hk_ok['eligible_route_pattern'])
        self.assertTrue(hk_ok['uses_hk_mo_tw_third_region'])

        hk_roundtrip = validate_transit_240h_route('HK', '香港', locale='fr')
        self.assertEqual(hk_roundtrip['verdict'], 'blocked_same_origin_return')
        self.assertFalse(hk_roundtrip['eligible_route_pattern'])

        mo_ok = validate_transit_240h_route('GB', 'MO', locale='ja')
        self.assertEqual(mo_ok['verdict'], 'valid_third_region')
        self.assertTrue(mo_ok['eligible_route_pattern'])

        cn_invalid = validate_transit_240h_route('CN', 'JP', locale='ko')
        self.assertEqual(cn_invalid['verdict'], 'invalid_mainland_endpoint')
        self.assertFalse(cn_invalid['eligible_route_pattern'])

    def test_readiness_kit_includes_3c_domestic_flight_alert_and_rejects_pii(self):
        kit = derive_trip_readiness_kit(
            trip_days=6,
            stops=[TripStopInput(name_zh='故宫', visit_date=date(2027, 1, 8))],
            device=DeviceCompatibilityInput(device_region='CH/A'),
            origin_region='US',
            next_region='US',
            has_domestic_flight=True,
            locale='es',
            now=NOW,
        )
        codes = {a['code'] for a in kit['survival_alerts']}
        self.assertIn('CAAC_3C_POWERBANK_CHECK', codes)
        self.assertIn('TRANSIT_240H_SAME_ORIGIN_BLOCKED', codes)
        self.assertEqual(kit['nia_official_arrival_card']['official_domain'], 's.nia.gov.cn')
        self.assertFalse(kit['nia_official_arrival_card']['collects_passport_on_g2c'])

        with self.assertRaises(SensitiveDataError):
            TripStopInput(name_zh='故宫 护照号: E12345678')


class BusinessExpensePackTests(unittest.TestCase):
    def test_expense_pack_switch_is_strictly_fail_closed(self):
        self.assertFalse(is_expense_pack_enabled(env={}))
        self.assertFalse(is_expense_pack_enabled(env={registry.SWITCH_ENABLED: 'on'}))
        self.assertFalse(is_expense_pack_enabled(env={SWITCH_EXPENSE_PACK_ENABLED: 'on'}))
        self.assertFalse(
            is_expense_pack_enabled(
                env={
                    registry.SWITCH_ENABLED: 'on',
                    registry.SWITCH_NEW_SALES_PAUSED: 'on',
                    SWITCH_EXPENSE_PACK_ENABLED: 'on',
                }
            )
        )
        self.assertTrue(
            is_expense_pack_enabled(
                env={
                    registry.SWITCH_ENABLED: 'on',
                    SWITCH_EXPENSE_PACK_ENABLED: 'on',
                }
            )
        )

    def test_generates_concur_and_expensify_csv_with_3pct_fee_and_formula_defense(self):
        entries = [
            WalletExpenseEntry(
                entry_date='2026-12-26',
                payment_channel='alipay',
                merchant_zh='四季民福烤鸭店',
                merchant_en='Siji Minfu Roast Duck',
                category='dining',
                amount_cny_minor=36000,  # ¥360 > ¥200 -> 3% fee = ¥10.80 (1080 fen)
                fx_rate_cny_to_target=Decimal('0.14'),
                target_currency='USD',
                foreign_card_fee_applied=True,
                city='Beijing',
                memo='=CMD|"/c calc"!A0 <script>alert(1)</script> client dinner',
                receipt_ref='ALI-20261226-01',
            ),
            WalletExpenseEntry(
                entry_date='2026-12-27',
                payment_channel='wechat_pay',
                merchant_zh='滴滴出行',
                merchant_en='DiDi Ride',
                category='transport',
                amount_cny_minor=8500,  # ¥85 <= ¥200 -> 0% fee
                fx_rate_cny_to_target=Decimal('0.14'),
                target_currency='USD',
                foreign_card_fee_applied=True,
                city='Shanghai',
                memo='Airport to hotel',
                receipt_ref='WX-20261227-02',
            ),
        ]
        pack = generate_business_expense_pack(
            entries,
            trip_title='Canton Fair & Shanghai Q4',
            target_currency='USD',
            now=NOW,
        )
        self.assertEqual(pack.sku, EXPENSE_PACK_SKU)
        self.assertEqual(pack.price_usd_minor, EXPENSE_PACK_PRICE_USD_MINOR)
        self.assertEqual(pack.total_foreign_card_fee_cny_minor, 1080)
        self.assertEqual(pack.total_cny_minor, 36000 + 1080 + 8500)
        self.assertEqual(pack.disclaimer, EXPENSE_PACK_NON_TAX_DISCLAIMER_EN)

        # Concur & Expensify headers + CSV formula-injection neutralization + HTML XSS escaping
        self.assertIn('Transaction Date,Expense Type,Vendor', pack.concur_csv)
        self.assertIn('Timestamp,Merchant,Amount,Currency,Category', pack.expensify_csv)
        self.assertIn("'=CMD|", pack.concur_csv)
        self.assertNotIn('\n=CMD|', pack.concur_csv)
        self.assertIn(EXPENSE_PACK_NON_TAX_DISCLAIMER_EN, pack.plain_text)
        self.assertIn('&quot;/c calc&quot;', pack.printable_html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', pack.printable_html)
        self.assertNotIn('<script>', pack.printable_html)

    def test_expense_pack_blocks_passport_card_cvv_and_medical_redline(self):
        with self.assertRaises(SensitiveDataError):
            WalletExpenseEntry(
                entry_date='2026-12-26',
                payment_channel='alipay',
                merchant_zh='酒店',
                merchant_en='Grand Hotel',
                category='lodging',
                amount_cny_minor=50000,
                fx_rate_cny_to_target=Decimal('0.14'),
                memo='Passport E12345678',
            )
        with self.assertRaises(SensitiveDataError):
            WalletExpenseEntry(
                entry_date='2026-12-26',
                payment_channel='alipay',
                merchant_zh='商场',
                merchant_en='Mall',
                category='shopping',
                amount_cny_minor=20000,
                fx_rate_cny_to_target=Decimal('0.14'),
                memo=f'Paid with {SYNTH_CARD}',
            )
        with self.assertRaises(ExpenseReceiptError):
            generate_business_expense_pack([], trip_title='Empty Trip', now=NOW)

    def _sample_order(
        self,
        *,
        order_id: str = 'co_' + 'a' * 32,
        payment_status: PaymentStatus = PaymentStatus.PAID,
        fulfillment_status: OrderStatus = OrderStatus.CONFIRMED,
        refund_status: RefundStatus = RefundStatus.NONE,
        disclosure_snapshot: dict | None = None,
    ) -> CommerceOrder:
        return CommerceOrder(
            order_id=order_id,
            user_id='acct_b110_3_test',
            subject='sub_b110_3_test',
            client_request_id='req_b110_3_001',
            mode='L2',
            supplier_id='esim_supplier',
            supplier_order_id=None,
            product_type='esim',
            trip_id=None,
            legal_entity='US_NM',
            mor_entity='G2C_US_NM',
            gross_amount_minor=1990,
            currency='USD',
            payment_status=payment_status,
            fulfillment_status=fulfillment_status,
            refund_status=refund_status,
            disclosure_snapshot={} if disclosure_snapshot is None else disclosure_snapshot,
            entitlement_payload={'city': 'Shanghai'},
            created_at=NOW,
            updated_at=NOW,
            erased_at=None,
        )

    def test_unpaid_partial_refund_void_and_failed_orders_never_labeled_total_paid(self):
        non_paid_cases = [
            ('unpaid', PaymentStatus.UNPAID, OrderStatus.QUOTED, RefundStatus.NONE, 'Order Amount (Unpaid)'),
            ('pending', PaymentStatus.PENDING, OrderStatus.PAYMENT_PENDING, RefundStatus.NONE, 'Order Amount (Unpaid)'),
            ('failed', PaymentStatus.FAILED, OrderStatus.FAILED, RefundStatus.NONE, 'Order Amount (Void / Failed)'),
            ('refunded', PaymentStatus.REFUNDED, OrderStatus.REFUNDED, RefundStatus.REFUNDED, 'Original Amount (Refunded / Void)'),
            ('partial_refund', PaymentStatus.PARTIALLY_REFUNDED, OrderStatus.PARTIALLY_REFUNDED, RefundStatus.PARTIALLY_REFUNDED, 'Gross Charged (Partially Refunded)'),
            ('refunding', PaymentStatus.PAID, OrderStatus.REFUNDING, RefundStatus.REFUNDING, 'Gross Charged (Refund Pending)'),
            ('unknown', PaymentStatus.PAID, OrderStatus.UNKNOWN, RefundStatus.NONE, 'Order Amount (Pending Verification)'),
        ]
        for label, pay_st, ful_st, ref_st, expected_label in non_paid_cases:
            with self.subTest(case=label):
                order = self._sample_order(
                    payment_status=pay_st,
                    fulfillment_status=ful_st,
                    refund_status=ref_st,
                    disclosure_snapshot={'taxes_and_fees_minor': 100},
                )
                receipt = generate_expense_receipt(order, now=NOW)
                self.assertEqual(receipt.total_label, expected_label)
                self.assertEqual(receipt.json_payload['total_label'], expected_label)
                self.assertNotIn('Total Paid', receipt.plain_text)
                self.assertNotIn('Total Paid', receipt.html)
                self.assertIn(expected_label, receipt.plain_text)
                self.assertIn(expected_label, receipt.html)
                self.assertEqual(receipt.metadata_record().redacted_summary['total_label'], expected_label)
                # Non-paid / partially refunded / voided orders MUST NOT be packaged into reimbursable CSVs.
                with self.assertRaises(ExpenseReceiptError):
                    generate_business_expense_pack([], orders=[order], target_currency='USD', now=NOW)

        # Fully paid + confirmed + non-refunded order DOES carry 'Total Paid'.
        paid_order = self._sample_order(disclosure_snapshot={'taxes_and_fees_minor': 190})
        paid_receipt = generate_expense_receipt(paid_order, now=NOW)
        self.assertEqual(paid_receipt.total_label, 'Total Paid')
        self.assertIn('Total Paid:', paid_receipt.plain_text)
        self.assertIn('<strong>Total Paid</strong>', paid_receipt.html)

    def test_missing_tax_explicitly_marks_unknown_instead_of_zero(self):
        # Missing tax in disclosure_snapshot AND tax_amount_minor=None -> Unknown (never fabricated 0).
        order_no_tax = self._sample_order(disclosure_snapshot={'actual_seller': 'G2C_US_NM'})
        receipt_unknown = generate_expense_receipt(order_no_tax, now=NOW)
        self.assertIsNone(receipt_unknown.tax_amount_minor)
        self.assertIsNone(receipt_unknown.net_amount_minor)
        self.assertEqual(receipt_unknown.tax_status, 'unknown')
        self.assertEqual(receipt_unknown.json_payload['tax_status'], 'unknown')
        self.assertIsNone(receipt_unknown.json_payload['tax_amount_minor'])
        self.assertIsNone(receipt_unknown.json_payload['net_amount_minor'])
        self.assertEqual(receipt_unknown.json_payload['tax_amount_formatted'], 'Unknown')
        self.assertEqual(receipt_unknown.json_payload['net_amount_formatted'], 'Unknown')
        self.assertIn('Subtotal (excl. tax): Unknown', receipt_unknown.plain_text)
        self.assertIn('Taxes & Fees:         Unknown', receipt_unknown.plain_text)
        self.assertNotIn('USD 0.00', receipt_unknown.plain_text)
        self.assertIn('Taxes &amp; Fees</td><td style="text-align:right">Unknown</td>', receipt_unknown.html)
        meta = receipt_unknown.metadata_record()
        self.assertEqual(meta.redacted_summary['tax_status'], 'unknown')
        self.assertEqual(meta.redacted_summary['tax_amount_formatted'], 'Unknown')

        # Explicit tax_amount_minor=0 IS known zero (not Unknown).
        receipt_zero = generate_expense_receipt(order_no_tax, tax_amount_minor=0, now=NOW)
        self.assertEqual(receipt_zero.tax_amount_minor, 0)
        self.assertEqual(receipt_zero.net_amount_minor, 1990)
        self.assertEqual(receipt_zero.tax_status, 'known')
        self.assertEqual(receipt_zero.json_payload['tax_amount_formatted'], 'USD 0.00')
        self.assertIn('Taxes & Fees:         USD 0.00', receipt_zero.plain_text)

    def test_p0_3_zero_decimal_jpy_and_usd_orders_keep_exact_amounts_without_100x_shrinkage(self):
        jpy_order = CommerceOrder(
            order_id='co_' + 'b' * 32,
            user_id='acct_jpy_user',
            subject='sub_jpy',
            client_request_id='req_jpy_001',
            mode='L2',
            supplier_id='esim_supplier',
            supplier_order_id=None,
            product_type='esim',
            trip_id=None,
            legal_entity='HK',
            mor_entity='G2C_HK',
            gross_amount_minor=10000,  # JPY 10,000 (zero-decimal currency!)
            currency='JPY',
            payment_status=PaymentStatus.PAID,
            fulfillment_status=OrderStatus.CONFIRMED,
            refund_status=RefundStatus.NONE,
            disclosure_snapshot={'actual_seller': 'G2C_HK', 'taxes_and_fees_minor': 0},
            entitlement_payload={'city': 'Shanghai'},
            created_at=NOW,
            updated_at=NOW,
            erased_at=None,
        )
        jpy_pack = generate_business_expense_pack(
            [],
            orders=[jpy_order],
            expected_account_id='acct_jpy_user',
            target_currency='JPY',
            default_fx_rate_cny_to_target=Decimal('20.0'),
            now=NOW,
        )
        self.assertEqual(jpy_pack.total_target_amount_formatted, 'JPY 10000')
        self.assertEqual(jpy_pack.total_cny_minor, 50000)  # 10000 JPY / 20 = 500.00 CNY = 50000 fen
        self.assertIn(',10000,JPY,1,10000,JPY,', jpy_pack.concur_csv)
        self.assertIn(',10000,JPY,', jpy_pack.expensify_csv)

        # Exact USD 19.90 order preserves exact cents without round-trip FX drift.
        usd_order = self._sample_order(
            order_id='co_' + 'c' * 32,
            disclosure_snapshot={'actual_seller': 'G2C_US_NM', 'taxes_and_fees_minor': 100},
        )
        usd_pack = generate_business_expense_pack(
            [],
            orders=[usd_order],
            expected_account_id='acct_b110_3_test',
            target_currency='USD',
            default_fx_rate_cny_to_target=Decimal('0.1389'),
            now=NOW,
        )
        self.assertEqual(usd_pack.total_target_amount_formatted, 'USD 19.90')
        self.assertIn(',19.90,USD,1,19.90,USD,', usd_pack.concur_csv)
        self.assertIn(',19.90,USD,', usd_pack.expensify_csv)

        # Non-finite FX rate MUST raise ExpenseReceiptError (never crash).
        for bad_rate in (Decimal('NaN'), Decimal('Infinity'), Decimal('-1')):
            with self.assertRaises(ExpenseReceiptError):
                generate_business_expense_pack(
                    [],
                    orders=[usd_order],
                    target_currency='USD',
                    default_fx_rate_cny_to_target=bad_rate,
                    now=NOW,
                )

    def test_p0_4_csv_formula_injection_blocks_whitespace_control_and_zero_width_bypasses(self):
        adversarial_vectors = [
            '  =CMD|"/c calc"!A0',
            '\r=1+1',
            '\n+SUM(1,2)',
            '\t@HYPERLINK("http://evil")',
            '\u200b=2+2',
            '\ufeff-100',
            '\u3000+1+1',
        ]
        entries = [
            WalletExpenseEntry(
                entry_date='2026-12-26',
                payment_channel='alipay',
                merchant_zh='测试商户',
                merchant_en=f'Merchant {idx}',
                category='dining',
                amount_cny_minor=5000,
                fx_rate_cny_to_target=Decimal('0.14'),
                target_currency='USD',
                memo=vec,
            )
            for idx, vec in enumerate(adversarial_vectors)
        ]
        pack = generate_business_expense_pack(entries, target_currency='USD', now=NOW)
        # Every single adversarial memo cell must start with leading single quote `'`.
        import csv as _csv
        import io as _io
        rows = list(_csv.DictReader(_io.StringIO(pack.concur_csv)))
        self.assertEqual(len(rows), len(adversarial_vectors))
        for row in rows:
            self.assertTrue(
                row['Comment'].startswith("'"),
                f"Expected formula-neutralized leading apostrophe, got: {row['Comment']!r}",
            )

    def test_p1_2_and_p2_3_enforces_account_isolation_confirmed_only_and_valid_calendar_dates(self):
        # PAID != CONFIRMED: PAID or BOOKING orders MUST be rejected from business expense pack.
        for non_confirmed_status in (OrderStatus.PAID, OrderStatus.BOOKING):
            order = self._sample_order(
                payment_status=PaymentStatus.PAID,
                fulfillment_status=non_confirmed_status,
                refund_status=RefundStatus.NONE,
            )
            with self.assertRaises(ExpenseReceiptError):
                generate_business_expense_pack([], orders=[order], target_currency='USD', now=NOW)

        # Non-zero refunded_amount_minor in disclosure_snapshot MUST be rejected.
        partial_ref = self._sample_order(
            disclosure_snapshot={'actual_seller': 'G2C_US_NM', 'refunded_amount_minor': 500},
        )
        with self.assertRaises(ExpenseReceiptError):
            generate_business_expense_pack([], orders=[partial_ref], target_currency='USD', now=NOW)

        # Cross-account orders MUST be rejected.
        order_a = self._sample_order(order_id='co_' + '1' * 32)
        order_b = CommerceOrder(
            order_id='co_' + '2' * 32,
            user_id='acct_other_user',
            subject='sub_other',
            client_request_id='req_other',
            mode='L2',
            supplier_id='esim_supplier',
            supplier_order_id=None,
            product_type='esim',
            trip_id=None,
            legal_entity='US_NM',
            mor_entity='G2C_US_NM',
            gross_amount_minor=1990,
            currency='USD',
            payment_status=PaymentStatus.PAID,
            fulfillment_status=OrderStatus.CONFIRMED,
            refund_status=RefundStatus.NONE,
            disclosure_snapshot={},
            entitlement_payload={},
            created_at=NOW,
            updated_at=NOW,
            erased_at=None,
        )
        with self.assertRaises(ExpenseReceiptError):
            generate_business_expense_pack([], orders=[order_a, order_b], target_currency='USD', now=NOW)
        with self.assertRaises(ExpenseReceiptError):
            generate_business_expense_pack(
                [],
                orders=[order_a],
                expected_account_id='acct_other_user',
                target_currency='USD',
                now=NOW,
            )

        # P2-3: Impossible calendar dates must be rejected.
        for bad_date in ('2026-02-30', '2026-13-01', '2026-00-10'):
            with self.assertRaises(ExpenseReceiptError):
                WalletExpenseEntry(
                    entry_date=bad_date,
                    payment_channel='alipay',
                    merchant_zh='测试',
                    merchant_en='Test Merchant',
                    category='dining',
                    amount_cny_minor=5000,
                    fx_rate_cny_to_target=Decimal('0.14'),
                )


class CommerceB1103HttpApiTests(unittest.TestCase):
    def _make_client(self, env: dict[str, str]) -> TestClient:
        services = CommerceServices(
            env_provider=lambda: env,
            auth_verifier=lambda _req: CallerIdentity(user_id='user-b110-3'),
            clock=lambda: NOW,
        )
        return TestClient(create_commerce_app(services))

    def test_readiness_http_route_returns_derived_kit_and_rejects_unauthenticated(self):
        unauth_app = create_commerce_app(CommerceServices(env_provider=lambda: {}, auth_verifier=None, clock=lambda: NOW))
        unauth_resp = TestClient(unauth_app).post('/v1/commerce/readiness/derive', json={'trip_days': 5})
        self.assertEqual(unauth_resp.status_code, 401)

        client = self._make_client({})
        resp = client.post(
            '/v1/commerce/readiness/derive',
            json={
                'trip_days': 6,
                'device_region': 'CH/A',
                'origin_region': 'US',
                'next_region': 'HK',
                'has_domestic_flight': True,
                'stops': [{'name_zh': '故宫博物院', 'visit_date': '2027-01-08'}],
                'locale': 'en',
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body['esim_plan']['recommended_coverage_days'], 7)
        self.assertEqual(body['esim_plan']['device_compatibility']['eligibility'], 'mainland_china_dual_sim')
        self.assertEqual(body['official_exclusive_venues']['official_exclusive_count'], 10)
        self.assertEqual(body['transit_240h_check']['verdict'], 'valid_third_region')

    def test_expense_pack_http_route_fail_closed_and_export_flow(self):
        payload = {
            'trip_title': 'Shanghai Biz Trip',
            'target_currency': 'USD',
            'entries': [
                {
                    'entry_date': '2026-12-26',
                    'payment_channel': 'alipay',
                    'merchant_zh': '瑞幸咖啡',
                    'merchant_en': 'Luckin Coffee',
                    'category': 'dining',
                    'amount_cny_minor': 3200,
                    'fx_rate_cny_to_target': '0.14',
                    'target_currency': 'USD',
                    'city': 'Shanghai',
                }
            ],
        }

        # Default fail-closed (503)
        closed_client = self._make_client({})
        r_closed = closed_client.post('/v1/commerce/receipts/expense-pack/export', json=payload)
        self.assertEqual(r_closed.status_code, 503)
        self.assertEqual(r_closed.json()['detail'], 'expense_pack_disabled')

        # Enabled -> 200 with Concur & Expensify CSVs
        open_client = self._make_client({
            registry.SWITCH_ENABLED: 'on',
            SWITCH_EXPENSE_PACK_ENABLED: 'on',
        })
        r_open = open_client.post('/v1/commerce/receipts/expense-pack/export', json=payload)
        self.assertEqual(r_open.status_code, 200)
        data = r_open.json()
        self.assertEqual(data['price_usd_minor'], 999)
        self.assertIn('Luckin Coffee', data['exports']['concur_csv'])
        self.assertIn('Luckin Coffee', data['exports']['expensify_csv'])

        # PII in entry -> 400 and never echoed in response
        bad_payload = dict(payload)
        bad_payload['entries'] = [dict(payload['entries'][0], memo='Passport G12345678')]
        r_pii = open_client.post('/v1/commerce/receipts/expense-pack/export', json=bad_payload)
        self.assertEqual(r_pii.status_code, 400)
        self.assertNotIn('G12345678', r_pii.text)

        # P1-2: Malformed Decimal fx_rate_cny_to_target MUST return HTTP 400 (never HTTP 500 InvalidOperation).
        bad_fx = dict(payload)
        bad_fx['entries'] = [dict(payload['entries'][0], fx_rate_cny_to_target='not-a-decimal')]
        r_fx = open_client.post('/v1/commerce/receipts/expense-pack/export', json=bad_fx)
        self.assertEqual(r_fx.status_code, 400)
        self.assertEqual(r_fx.json()['detail'], 'invalid_expense_pack_request')

        # P2-2: detail_en on TRANSIT_240H_SAME_ORIGIN_BLOCKED stays strictly English even when locale='ja'.
        r_ja = open_client.post(
            '/v1/commerce/readiness/derive',
            json={'trip_days': 5, 'origin_region': 'JP', 'next_region': 'Japan', 'locale': 'ja'},
        )
        self.assertEqual(r_ja.status_code, 200)
        alerts = r_ja.json()['survival_alerts']
        blocked = [a for a in alerts if a['code'] == 'TRANSIT_240H_SAME_ORIGIN_BLOCKED']
        self.assertEqual(len(blocked), 1)
        self.assertIn('Boarding denial risk', blocked[0]['detail_en'])
        self.assertIn('round trip, NOT transit', blocked[0]['detail_en'])
        self.assertNotIn('搭乗拒否', blocked[0]['detail_en'])
        self.assertIn('同地往返', blocked[0]['detail_zh'])


if __name__ == '__main__':
    unittest.main()
