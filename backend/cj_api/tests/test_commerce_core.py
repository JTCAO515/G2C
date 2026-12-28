"""Unit tests for ADR-0018 Wave C1 commerce foundation (#3628)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cj_api.commerce import registry
from cj_api.commerce.affiliate.links import (
    OFFICIAL_ONLY_IDS,
    PARTNER_SPECS,
    UnsafeDestinationError,
    build_affiliate_link,
    make_anonymous_sub_id,
)
from cj_api.commerce.affiliate.router import InMemoryClickRecorder, register_commerce_affiliate_routes
from cj_api.commerce.disclosure import (
    Quote,
    QuoteExpiredError,
    build_disclosure_snapshot,
    split_checkout_cart,
    validate_quote_freshness,
)
from cj_api.commerce.ledger.service import (
    DuplicateStatementRefError,
    ImmutableLedgerError,
    InMemoryLedgerStore,
    LedgerService,
)
from cj_api.commerce.orders.pii_guard import (
    SensitiveDataError,
    assert_no_sensitive_data,
    is_dob_key,
    redact_for_log,
)
from cj_api.commerce.orders.repository import (
    CreateOrderCommand,
    IdempotencyConflictError,
    InMemoryOrderRepository,
)
from cj_api.commerce.orders.state_machine import (
    BlindRetryForbiddenError,
    InvalidStateTransitionError,
    OrderStatus,
    PaymentNotConfirmationError,
    PaymentStatus,
    RefundStatus,
    ensure_can_submit_booking,
    is_confirmed,
    validate_transition,
)

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
VALID_TEST_PAN = '4111' + '1111' + '1111' + '1111'  # Luhn-valid synthetic test card


def _quote(**overrides) -> Quote:
    defaults = dict(
        quote_id='q_test_001',
        supplier_id='nuitee_liteapi',
        mor_entity='Nuitee',
        seller_name='Example Hotel Shanghai',
        legal_entity='HK',
        mode='L2',
        product_type='hotel',
        bundle_category='lodging',
        amount_minor=128000,
        taxes_and_fees_minor=12000,
        currency='USD',
        quoted_at=NOW - timedelta(minutes=5),
        expires_at=NOW + timedelta(minutes=25),
        cancellation_summary='Free cancellation until 48h before check-in.',
    )
    defaults.update(overrides)
    return Quote(**defaults)


def _create_cmd(**overrides) -> CreateOrderCommand:
    defaults = dict(
        client_request_id='req-001',
        user_id='local:https://local.g2c.invalid:alice',
        subject='alice-sub',
        legal_entity='HK',
        mode='L3',
        mor_entity='G2C_HK',
        supplier_id='esim_access',
        product_type='esim',
        gross_amount_minor=1990,
        currency='USD',
        disclosure_snapshot={'actual_seller': 'G2C_HK', 'is_partner': True},
        entitlement_payload={'plan_code': 'CN-7D-10GB'},
        trip_id='trip-abc',
    )
    defaults.update(overrides)
    return CreateOrderCommand(**defaults)


class RegistryAndSwitchesTests(unittest.TestCase):
    def test_all_switches_default_off_and_invalid_fail_closed(self):
        switches = registry.CommerceSwitches.from_env({})
        self.assertFalse(switches.enabled)
        self.assertFalse(switches.new_sales_paused)
        self.assertFalse(switches.affiliate_enabled)
        self.assertFalse(switches.esim_enabled)
        self.assertFalse(switches.hotel_enabled)
        self.assertEqual(switches.enabled_suppliers, frozenset())

        bad = registry.CommerceSwitches.from_env({
            registry.SWITCH_ENABLED: 'true',
            registry.SWITCH_ESIM_ENABLED: '1',
            registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access,bad supplier!',
        })
        self.assertFalse(bad.enabled)
        self.assertFalse(bad.esim_enabled)
        self.assertEqual(bad.enabled_suppliers, frozenset())

    def test_pause_new_sales_keeps_post_purchase_actions_available(self):
        cap = registry.CapabilityRegistry()
        # Even when master switch is off and NEW_SALES_PAUSED=on:
        paused = registry.CommerceSwitches.from_env({
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_ESIM_ENABLED: 'on',
            registry.SWITCH_NEW_SALES_PAUSED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access',
        })
        self.assertEqual(
            cap.allowed_actions('esim_access', 'esim', 'ios_native', 'HK', switches=paused, has_existing_order=False),
            frozenset(),
        )
        post = cap.allowed_actions('esim_access', 'esim', 'ios_native', 'HK', switches=paused, has_existing_order=True)
        self.assertEqual(post, registry.POST_PURCHASE_ACTIONS)
        self.assertNotIn('book', post)
        self.assertNotIn('quote', post)

        # Even if master switch is completely off, existing orders still allow status/voucher/refund.
        all_off = registry.CommerceSwitches.from_env({})
        self.assertEqual(
            cap.allowed_actions('esim_access', 'esim', 'ios_native', 'HK', switches=all_off, has_existing_order=True),
            registry.POST_PURCHASE_ACTIONS,
        )

    def test_multi_entity_capability_matrix_and_us_nm_guard(self):
        cap = registry.CapabilityRegistry()
        on_all = registry.CommerceSwitches.from_env({
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_ESIM_ENABLED: 'on',
            registry.SWITCH_HOTEL_ENABLED: 'on',
            registry.SWITCH_LOGISTICS_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access,nuitee_liteapi,sf_express_domestic',
        })
        self.assertIn('book', cap.allowed_actions('nuitee_liteapi', 'hotel', 'ios_native', 'HK', switches=on_all))
        self.assertIn('book', cap.allowed_actions('sf_express_domestic', 'luggage_delivery', 'ios_native', 'CN_GZ', switches=on_all))
        # US_NM intentionally does NOT allow direct resale of forward hotel or airfare principal.
        self.assertIsNone(cap.lookup('nuitee_liteapi', 'hotel', 'ios_native', 'US_NM'))
        self.assertIsNone(cap.lookup('duffel', 'flight', 'ios_native', 'US_NM'))
        # Disabled supplier is blocked for new sales.
        self.assertEqual(
            cap.allowed_actions('airalo', 'esim', 'ios_native', 'HK', switches=on_all),
            frozenset(),
        )

    def test_all_switches_registered_in_workbench_tsv(self):
        tsv_path = Path(__file__).resolve().parents[3] / 'jt/workbench/server_switches.tsv'
        registered = {line.split('\t', 1)[0] for line in tsv_path.read_text(encoding='utf-8').splitlines()[1:] if line}
        for switch_name in registry.ALL_SWITCHES:
            self.assertIn(switch_name, registered, f'missing switch in server_switches.tsv: {switch_name}')


class OrderStateMachineAndRepositoryTests(unittest.TestCase):
    def test_full_happy_path_and_partial_to_full_refund(self):
        repo = InMemoryOrderRepository()
        order, created = repo.create_order(_create_cmd(), now=NOW)
        self.assertTrue(created)
        self.assertEqual(order.fulfillment_status, OrderStatus.QUOTED)
        self.assertEqual(order.payment_status, PaymentStatus.UNPAID)
        self.assertFalse(order.is_confirmed)

        # Idempotent replay returns same order without creating a second one.
        replay, created_again = repo.create_order(_create_cmd(), now=NOW + timedelta(seconds=10))
        self.assertFalse(created_again)
        self.assertEqual(replay.order_id, order.order_id)

        # Conflicting replay with same client_request_id raises.
        with self.assertRaises(IdempotencyConflictError):
            repo.create_order(_create_cmd(gross_amount_minor=2990), now=NOW)

        order = repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        self.assertEqual(order.payment_status, PaymentStatus.PENDING)

        order = repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
        self.assertEqual(order.payment_status, PaymentStatus.PAID)
        self.assertFalse(order.is_confirmed)
        self.assertFalse(is_confirmed(order.fulfillment_status))

        # PAID != CONFIRMED: cannot skip BOOKING.
        with self.assertRaises(PaymentNotConfirmationError):
            repo.transition_order(order.order_id, OrderStatus.CONFIRMED, now=NOW)

        order = repo.attempt_booking(order.order_id, now=NOW)
        self.assertEqual(order.fulfillment_status, OrderStatus.BOOKING)
        self.assertEqual(order.payment_status, PaymentStatus.PAID)
        self.assertFalse(order.is_confirmed)

        order = repo.transition_order(
            order.order_id,
            OrderStatus.CONFIRMED,
            supplier_order_id='SUP-12345',
            entitlement_payload={'plan_code': 'CN-7D-10GB', 'status': 'issued'},
            now=NOW,
        )
        self.assertTrue(order.is_confirmed)
        self.assertEqual(order.supplier_order_id, 'SUP-12345')

        order = repo.transition_order(order.order_id, OrderStatus.REFUNDING, now=NOW)
        self.assertEqual(order.refund_status, RefundStatus.REFUNDING)
        order = repo.transition_order(order.order_id, OrderStatus.PARTIALLY_REFUNDED, now=NOW)
        self.assertEqual(order.refund_status, RefundStatus.PARTIALLY_REFUNDED)
        order = repo.transition_order(order.order_id, OrderStatus.REFUNDING, now=NOW)
        order = repo.transition_order(order.order_id, OrderStatus.REFUNDED, now=NOW)
        self.assertEqual(order.refund_status, RefundStatus.REFUNDED)

        # Terminal state cannot transition further.
        with self.assertRaises(InvalidStateTransitionError):
            repo.transition_order(order.order_id, OrderStatus.BOOKING, now=NOW)

    def test_unknown_blocks_blind_retry_and_resolves_via_reconcile(self):
        repo = InMemoryOrderRepository()
        order, _ = repo.create_order(_create_cmd(client_request_id='req-unk-1'), now=NOW)
        repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(order.order_id, now=NOW)
        order = repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=NOW)
        self.assertFalse(order.is_confirmed)

        with self.assertRaises(BlindRetryForbiddenError):
            ensure_can_submit_booking(order.fulfillment_status)
        with self.assertRaises(BlindRetryForbiddenError):
            repo.attempt_booking(order.order_id, now=NOW)
        with self.assertRaises(InvalidStateTransitionError):
            validate_transition(OrderStatus.UNKNOWN, OrderStatus.BOOKING)

        # Reconcile still_unknown leaves order in UNKNOWN.
        order = repo.reconcile_unknown_order(order.order_id, 'still_unknown', now=NOW)
        self.assertEqual(order.fulfillment_status, OrderStatus.UNKNOWN)

        # Authoritative webhook/poll resolves to CONFIRMED.
        order = repo.reconcile_unknown_order(
            order.order_id, 'confirmed', supplier_order_id='SUP-OK-99', now=NOW,
        )
        self.assertTrue(order.is_confirmed)
        self.assertEqual(order.supplier_order_id, 'SUP-OK-99')

        # Separate UNKNOWN order resolving to FAILED via not_found.
        order2, _ = repo.create_order(_create_cmd(client_request_id='req-unk-2'), now=NOW)
        repo.transition_order(order2.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order2.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(order2.order_id, now=NOW)
        repo.transition_order(order2.order_id, OrderStatus.UNKNOWN, now=NOW)
        order2 = repo.reconcile_unknown_order(order2.order_id, 'not_found', now=NOW)
        self.assertEqual(order2.fulfillment_status, OrderStatus.FAILED)

    def test_pii_guard_blocks_and_redacts_passport_pan_and_cvv(self):
        fake_passport = 'E' + '12345678'
        fake_passport_lower = 'e' + '12345678'
        fake_cvv = '842'
        samples = [
            {'passport_no': 'SYNTHETIC'},
            {'guest_passport_no': 'SYNTHETIC'},
            {'holder_passport': 'SYNTHETIC'},
            {'note': f'guest passport {fake_passport}'},
            {'note': fake_passport_lower},
            {'note': f'card {VALID_TEST_PAN}'},
            {'note': f'cvv: {fake_cvv}'},
            {'note': f'安全码: {fake_cvv}'},
            {'note': f'安全码：{fake_cvv}'},
            {'cvv': fake_cvv},
            {'raw': VALID_TEST_PAN.encode('ascii')},
            {f'note_{fake_passport}': 'ok'},
        ]
        for sample in samples:
            with self.subTest(keys=tuple(sample)):
                with self.assertRaises(SensitiveDataError) as ctx:
                    assert_no_sensitive_data(sample)
                self.assertNotIn(fake_passport, str(ctx.exception))
                self.assertNotIn(fake_passport_lower, str(ctx.exception))
                self.assertNotIn(VALID_TEST_PAN, str(ctx.exception))
                self.assertNotIn(fake_cvv, str(ctx.exception))

        # Benign keys containing substrings like 'pan' are not false-positived.
        assert_no_sensitive_data({'company': 'Demo Co', 'participant_count': 2, 'panel': 'main'})

        # Order creation refuses PII inside entitlement/disclosure snapshots; supplier_order_id checked too.
        repo = InMemoryOrderRepository()
        with self.assertRaises(SensitiveDataError):
            repo.create_order(_create_cmd(client_request_id='req-pii', entitlement_payload={'note': fake_passport}))
        order, _ = repo.create_order(_create_cmd(client_request_id='req-sup-pii'), now=NOW)
        repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(order.order_id, now=NOW)
        with self.assertRaises(SensitiveDataError):
            repo.transition_order(order.order_id, OrderStatus.CONFIRMED, supplier_order_id=fake_passport, now=NOW)

        # Redaction masks raw secrets cleanly.
        redacted = redact_for_log({
            'note': f'pp={fake_passport_lower} card={VALID_TEST_PAN} 安全码={fake_cvv}',
            'guest_passport_no': 'X',
            'raw': VALID_TEST_PAN.encode('ascii'),
        })
        rendered = json.dumps(redacted)
        self.assertNotIn(fake_passport_lower, rendered)
        self.assertNotIn(VALID_TEST_PAN, rendered)
        self.assertNotIn(fake_cvv, rendered)
        self.assertEqual(redacted['guest_passport_no'], '[REDACTED]')

    def test_pii_guard_exempts_exact_opaque_32hex_internal_ids_only(self):
        # Safe 32-hex internal IDs (generated via generate_safe_opaque_id) pass cleanly under whitelisted ID keys.
        safe_hex32 = 'ab01cd23ef45ab67cd89ef01ab23cd45'
        for prefix in ('co', 'cl', 'sb', 'ac', 'ed', 'er', 'med'):
            opaque_id = f'{prefix}_{safe_hex32}'
            with self.subTest(prefix=prefix):
                assert_no_sensitive_data({'order_id': opaque_id})
                assert_no_sensitive_data(opaque_id)
                assert_no_sensitive_data({'order_id': opaque_id.encode('ascii')})
                self.assertEqual(redact_for_log({'order_id': opaque_id})['order_id'], opaque_id)

        # PAN-bearing or passport-bearing hex values MUST be rejected and redacted EVERYWHERE (even with co_ prefix!).
        luhn_hex32 = f'{VALID_TEST_PAN}a0b1c2d3e4f50123'
        passport_hex32 = 'e12345678aaaaaaaaaaaaaaaaaaaaaaa'
        for bad_payload in (
            {'order_id': f'co_{luhn_hex32}'},
            {'memo': f'co_{luhn_hex32}'},
            {'order_id': f'co_{passport_hex32}'},
            {'remark': f'co_{passport_hex32}'},
            f'co_{luhn_hex32}',
        ):
            with self.subTest(bad_payload=bad_payload):
                with self.assertRaises(SensitiveDataError):
                    assert_no_sensitive_data(bad_payload)
                self.assertIn('[REDACTED]', json.dumps(redact_for_log(bad_payload)))

        # Sensitive keys must always be rejected and redacted even when value matches a safe opaque ID.
        sample_co_id = f'co_{safe_hex32}'
        for bad_key in ('card_number', 'pan', 'passport_number', 'cvv'):
            with self.subTest(bad_key=bad_key):
                with self.assertRaises(SensitiveDataError):
                    assert_no_sensitive_data({bad_key: sample_co_id})
                self.assertEqual(redact_for_log({bad_key: sample_co_id})[bad_key], '[REDACTED]')

        # Wrong length, whitespace/newline, uppercase hex, extra text, raw PAN, or unknown prefixes stay blocked.
        for bad_value in (
            f'co_{VALID_TEST_PAN}',
            f'co_{luhn_hex32}0',
            f'co_{luhn_hex32} {VALID_TEST_PAN}',
            f' {sample_co_id} {VALID_TEST_PAN}',
            f'{sample_co_id} {VALID_TEST_PAN}\n',
            f'co_{luhn_hex32.upper()}',
            f'ce_{luhn_hex32}',
            f'cb_{luhn_hex32}',
            f'cd_{luhn_hex32}',
            f'cr_{luhn_hex32}',
            VALID_TEST_PAN,
        ):
            with self.subTest(bad_value=bad_value):
                with self.assertRaises(SensitiveDataError):
                    assert_no_sensitive_data({'order_id': bad_value})
                self.assertIn('[REDACTED]', redact_for_log({'order_id': bad_value})['order_id'])

        # Existing iccid exemption and DOB key detection remain intact.
        valid_iccid = '8985200123456789017'
        assert_no_sensitive_data({'iccid': valid_iccid})
        self.assertEqual(redact_for_log({'iccid': valid_iccid})['iccid'], valid_iccid)
        with self.assertRaises(SensitiveDataError):
            assert_no_sensitive_data({'note': valid_iccid})
        self.assertTrue(is_dob_key('dob'))
        self.assertTrue(is_dob_key('userDOB'))
        self.assertFalse(is_dob_key('order_id'))

    def test_unpaid_failed_cannot_refund_and_refund_failure_restores_paid(self):
        repo = InMemoryOrderRepository()
        # Unpaid QUOTED -> FAILED -> REFUNDING must be blocked.
        unpaid, _ = repo.create_order(_create_cmd(client_request_id='req-unpaid-fail'), now=NOW)
        unpaid = repo.transition_order(unpaid.order_id, OrderStatus.FAILED, now=NOW)
        self.assertEqual(unpaid.payment_status, PaymentStatus.FAILED)
        with self.assertRaises(InvalidStateTransitionError):
            repo.transition_order(unpaid.order_id, OrderStatus.REFUNDING, now=NOW)

        # Paid order: REFUNDING -> FAILED must not leave dirty payment_status='REFUNDING'.
        paid, _ = repo.create_order(_create_cmd(client_request_id='req-refund-fail'), now=NOW)
        repo.transition_order(paid.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(paid.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(paid.order_id, now=NOW)
        repo.transition_order(paid.order_id, OrderStatus.CONFIRMED, supplier_order_id='SUP-1', now=NOW)
        paid = repo.transition_order(paid.order_id, OrderStatus.REFUNDING, now=NOW)
        self.assertEqual(paid.payment_status, PaymentStatus.REFUNDING)
        paid = repo.transition_order(paid.order_id, OrderStatus.FAILED, now=NOW)
        self.assertEqual(paid.payment_status, PaymentStatus.PAID)
        self.assertEqual(paid.refund_status, RefundStatus.FAILED)


class LedgerServiceTests(unittest.TestCase):
    def test_append_only_reversal_and_credit_isolation(self):
        order_a = 'co_' + 'a' * 32
        order_b = 'co_' + 'b' * 32
        ledger = LedgerService(InMemoryLedgerStore(order_entities={order_a: 'HK', order_b: 'HK'}))
        original = ledger.record_commission_entry(
            order_id=order_a,
            contract_version='nuitee-2026-v1',
            eligible_base_minor=10000,
            currency='USD',
            expected_commission_minor=1000,
            confirmed_commission_minor=1000,
            status='payable',
            sub_id='0123456789abcdef' * 2,
            now=NOW,
        )
        # In-place update/delete forbidden.
        with self.assertRaises(ImmutableLedgerError):
            ledger.update_commission_entry(original.entry_id, confirmed_commission_minor=0)
        with self.assertRaises(ImmutableLedgerError):
            ledger.delete_commission_entry(original.entry_id)

        # Partial reversal appends a negative entry referencing original.
        rev1 = ledger.reverse_commission_entry(
            original.entry_id,
            expected_reversal_minor=300,
            confirmed_reversal_minor=300,
            eligible_base_delta_minor=3000,
            now=NOW + timedelta(minutes=1),
        )
        self.assertEqual(rev1.status, 'reversed')
        self.assertEqual(rev1.adjustment_ref, original.entry_id)
        self.assertEqual(rev1.confirmed_commission_minor, -300)
        self.assertEqual(rev1.eligible_base_minor, -3000)

        # Original row untouched.
        entries = ledger._store.list_commissions(order_id=original.order_id)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].confirmed_commission_minor, 1000)

        # Cumulative over-reversal rejected.
        with self.assertRaises(ValueError):
            ledger.reverse_commission_entry(
                original.entry_id,
                expected_reversal_minor=800,
                confirmed_reversal_minor=800,
                eligible_base_delta_minor=8000,
            )

        # Non-withdrawable credit recorded separately.
        ledger.record_commission_entry(
            order_id='co_' + 'b' * 32,
            contract_version='esim-2026-v1',
            eligible_base_minor=5000,
            currency='USD',
            expected_commission_minor=500,
            confirmed_commission_minor=500,
            status='non_withdrawable_credit',
            now=NOW,
        )

        batch = ledger.record_settlement_batch(
            receiving_entity='HK',
            payout_channel='stripe_hk',
            gross_payout_minor=700,
            currency='USD',
            fx_rate=Decimal('1.00000000'),
            bank_fee_minor=25,
            statement_ref='STMT-HK-2026-12-01',
            reconciled_at=NOW,
            now=NOW,
        )
        self.assertEqual(batch.net_received_minor, 675)

        with self.assertRaises(DuplicateStatementRefError):
            ledger.record_settlement_batch(
                receiving_entity='HK',
                payout_channel='stripe_hk',
                gross_payout_minor=100,
                currency='USD',
                statement_ref='STMT-HK-2026-12-01',
            )

        summary = ledger.reconcile_summary(currency='USD', orders_gross_minor=15000, receiving_entity='HK')
        self.assertEqual(summary.commission_payable_minor, 1000)
        self.assertEqual(summary.commission_reversed_minor, -300)
        self.assertEqual(summary.commission_confirmed_cash_minor, 700)
        self.assertEqual(summary.non_withdrawable_credit_minor, 500)
        self.assertEqual(summary.settlement_net_received_minor, 675)
        self.assertEqual(summary.variance_minor, -25)  # exact bank fee gap

    def test_reversal_bucket_isolation_entity_filter_partial_reversal_and_fx_rate(self):
        hk_order = 'co_' + '1' * 32
        us_order = 'co_' + '2' * 32
        store = InMemoryLedgerStore(order_entities={hk_order: 'HK', us_order: 'US_NM'})
        ledger = LedgerService(store)

        credit = ledger.record_commission_entry(
            order_id=hk_order,
            contract_version='esim-2026-v1',
            eligible_base_minor=5000,
            currency='USD',
            expected_commission_minor=500,
            confirmed_commission_minor=500,
            status='non_withdrawable_credit',
            now=NOW,
        )
        ledger.reverse_commission_entry(credit.entry_id, now=NOW)

        est = ledger.record_commission_entry(
            order_id=hk_order,
            contract_version='esim-2026-v1',
            eligible_base_minor=10000,
            currency='USD',
            expected_commission_minor=1000,
            confirmed_commission_minor=None,
            status='estimated',
            now=NOW,
        )
        # Reversing an entry with confirmed=None must reject non-null confirmed_reversal_minor.
        with self.assertRaises(ValueError):
            ledger.reverse_commission_entry(est.entry_id, confirmed_reversal_minor=500, now=NOW)
        ledger.reverse_commission_entry(est.entry_id, now=NOW)

        # US_NM USD commission must NOT bleed into HK reconciliation.
        ledger.record_commission_entry(
            order_id=us_order,
            contract_version='affiliate-2026-v1',
            eligible_base_minor=8000,
            currency='USD',
            expected_commission_minor=800,
            confirmed_commission_minor=800,
            status='payable',
            now=NOW,
        )
        hk_summary = ledger.reconcile_summary(currency='USD', receiving_entity='HK')
        self.assertEqual(hk_summary.commission_confirmed_cash_minor, 0)
        self.assertEqual(hk_summary.non_withdrawable_credit_minor, 0)
        self.assertEqual(hk_summary.commission_estimated_minor, 0)
        self.assertEqual(hk_summary.commission_reversed_minor, -1500)
        self.assertEqual(hk_summary.variance_minor, 0)

        us_summary = ledger.reconcile_summary(currency='USD', legal_entity='US_NM')
        self.assertEqual(us_summary.commission_confirmed_cash_minor, 800)

        # Partial reversal omitting confirmed_reversal_minor on a confirmed entry must fail.
        confirmed = ledger.record_commission_entry(
            order_id=hk_order,
            contract_version='hotel-2026-v1',
            eligible_base_minor=10000,
            currency='USD',
            expected_commission_minor=1000,
            confirmed_commission_minor=800,
            status='locked',
            now=NOW,
        )
        with self.assertRaises(ValueError):
            ledger.reverse_commission_entry(
                confirmed.entry_id,
                expected_reversal_minor=500,
                confirmed_reversal_minor=None,
                now=NOW,
            )

        # Non-finite fx_rate values (Infinity / NaN) rejected as ValueError.
        for bad_rate in ('Infinity', 'NaN', '-1', '0', 'not-a-number'):
            with self.subTest(fx_rate=bad_rate), self.assertRaises(ValueError):
                ledger.record_settlement_batch(
                    receiving_entity='HK',
                    payout_channel='stripe_hk',
                    gross_payout_minor=100,
                    currency='USD',
                    fx_rate=bad_rate,
                    statement_ref=f'BAD-{bad_rate}',
                )

        # Mismatched legal_entity vs receiving_entity rejected.
        with self.assertRaises(ValueError):
            ledger.reconcile_summary(currency='USD', receiving_entity='HK', legal_entity='US_NM')


class DisclosureAndCartSplitTests(unittest.TestCase):
    def test_quote_expiry_and_fail_closed_verification(self):
        expired = _quote(expires_at=NOW - timedelta(seconds=1))
        with self.assertRaises(QuoteExpiredError):
            validate_quote_freshness(expired, now=NOW)
        with self.assertRaises(QuoteExpiredError):
            build_disclosure_snapshot(expired, now=NOW)

        # Claiming verified without source & timestamp fails closed to 'unknown'.
        unproven = _quote(verified_status='verified', verified_source=None, verified_at=None)
        snap = build_disclosure_snapshot(unproven, now=NOW, locale='zh')
        self.assertEqual(snap['verified_status'], 'unknown')
        self.assertTrue(snap['is_partner'])
        self.assertEqual(snap['partner_label'], '合作')

        proven = _quote(
            verified_status='verified',
            verified_source='nuitee_api_snapshot',
            verified_at=NOW - timedelta(minutes=2),
        )
        snap_ok = build_disclosure_snapshot(proven, now=NOW, locale='en')
        self.assertEqual(snap_ok['verified_status'], 'verified')
        self.assertEqual(snap_ok['partner_label'], 'Partner')

        # Whitespace-only verified_source downgrades to 'unknown'.
        blank_source = _quote(
            verified_status='verified',
            verified_source='   ',
            verified_at=NOW - timedelta(minutes=2),
        )
        snap_blank = build_disclosure_snapshot(blank_source, now=NOW, locale='en')
        self.assertEqual(snap_blank['verified_status'], 'unknown')
        self.assertIsNone(snap_blank['verified_source'])

        # Future verified_at and invalid amounts rejected explicitly.
        with self.assertRaises(ValueError):
            build_disclosure_snapshot(
                _quote(verified_status='verified', verified_source='api', verified_at=NOW + timedelta(days=1)),
                now=NOW,
            )
        with self.assertRaises(ValueError):
            build_disclosure_snapshot(_quote(amount_minor=-100), now=NOW)
        with self.assertRaises(ValueError):
            build_disclosure_snapshot(_quote(amount_minor=100, taxes_and_fees_minor=101), now=NOW)

    def test_cross_entity_and_anti_unlicensed_bundling_cart_split(self):
        # Same seller/entity/currency, but lodging + tour -> MUST split without travel agency license.
        hotel = _quote(quote_id='q_hotel', legal_entity='CN_GZ', mor_entity='G2C_CN_GZ',
                       seller_name='Demo Co', currency='CNY', bundle_category='lodging', amount_minor=50000)
        tour = _quote(quote_id='q_tour', legal_entity='CN_GZ', mor_entity='G2C_CN_GZ',
                      seller_name='Demo Co', currency='CNY', bundle_category='tour', amount_minor=20000)
        esim_hk = _quote(quote_id='q_esim', legal_entity='HK', mor_entity='G2C_HK',
                         seller_name='G2C_HK', currency='USD', bundle_category='connectivity', amount_minor=1500)

        split = split_checkout_cart([hotel, tour, esim_hk], has_travel_agency_license=False)
        self.assertTrue(split.split_applied)
        self.assertEqual(len(split.orders), 3)
        self.assertIn('anti_unlicensed_bundling', split.split_reasons)
        self.assertIn('cross_legal_entity', split.split_reasons)
        self.assertIn('cross_currency', split.split_reasons)
        cn_groups = [g for g in split.orders if g.legal_entity == 'CN_GZ']
        self.assertTrue(all(g.separate_pricing_required for g in cn_groups))
        self.assertEqual(sorted(g.subtotal_minor for g in cn_groups), [20000, 50000])

        # Single non-core + single lodging stays together under same entity/seller/currency.
        esim_cn = _quote(quote_id='q_esim_cn', legal_entity='CN_GZ', mor_entity='G2C_CN_GZ',
                         seller_name='Demo Co', currency='CNY', bundle_category='connectivity', amount_minor=3000)
        unsplit = split_checkout_cart([hotel, esim_cn], has_travel_agency_license=False)
        self.assertFalse(unsplit.split_applied)
        self.assertEqual(len(unsplit.orders), 1)


class AffiliateEngineAndRouterTests(unittest.TestCase):
    def test_all_partners_degrade_safely_when_unconfigured_or_switches_off(self):
        self.assertGreaterEqual(len(PARTNER_SPECS), 12)
        for partner_id, spec in PARTNER_SPECS.items():
            with self.subTest(partner=partner_id):
                res = build_affiliate_link(
                    partner_id=partner_id,
                    product_type='attraction_ticket',
                    session_seed='alice-raw-secret-id',
                    env={},
                )
                self.assertFalse(res.affiliate_active)
                self.assertFalse(res.official_only)
                self.assertNotIn(spec.id_param + '=', res.url)
                self.assertNotIn('alice-raw-secret-id', res.sub_id)
                self.assertNotIn('alice-raw-secret-id', res.url)

    def test_active_affiliate_uses_anonymous_hmac_sub_id(self):
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_AFFILIATE_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'klook_affiliate,travelpayouts',
            'CJ_AFFILIATE_KLOOK_ID': 'KLK-9988',
            'CJ_COMMERCE_AFFILIATE_SUB_ID_SECRET': 'synthetic-hmac-secret',
        }
        res = build_affiliate_link(
            partner_id='klook',
            product_type='attraction_ticket',
            destination_url='https://www.klook.com/search/result/?query=Terracotta%20Warriors',
            session_seed='user-raw-id-42',
            env=env,
        )
        self.assertTrue(res.affiliate_active)
        self.assertFalse(res.official_only)
        self.assertIn('aid=KLK-9988', res.url)
        self.assertIn('sub_id=' + res.sub_id, res.url)
        self.assertNotIn('user-raw-id-42', res.url)
        self.assertNotIn('user-raw-id-42', res.sub_id)
        self.assertEqual(
            res.sub_id,
            make_anonymous_sub_id('user-raw-id-42', 'klook', 'attraction_ticket', secret='synthetic-hmac-secret'),
        )
        self.assertIsNotNone(res.disclosure)

        # Caller-injected affiliate params stripped when affiliate switch is paused.
        paused_env = dict(env, **{registry.SWITCH_NEW_SALES_PAUSED: 'on'})
        degraded = build_affiliate_link(
            partner_id='klook',
            product_type='attraction_ticket',
            destination_url='https://www.klook.com/search/result/?query=Panda&aid=EVIL&sub_id=EVIL',
            env=paused_env,
        )
        self.assertFalse(degraded.affiliate_active)
        self.assertNotIn('EVIL', degraded.url)

        # Without secret, make_anonymous_sub_id uses a fresh random nonce (never deterministic on low-entropy seeds).
        s1 = make_anonymous_sub_id('user-1', 'klook', 'attraction_ticket', secret=None)
        s2 = make_anonymous_sub_id('user-1', 'klook', 'attraction_ticket', secret=None)
        self.assertNotEqual(s1, s2)
        self.assertEqual(len(s1), 32)

    def test_official_only_blocks_palace_museum_and_encoded_bypasses(self):
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_AFFILIATE_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'klook_affiliate,tripcom_affiliate,travelpayouts',
            'CJ_AFFILIATE_KLOOK_ID': 'KLK-9988',
            'CJ_AFFILIATE_TRIPCOM_ID': 'TRIP-7766',
            'CJ_AFFILIATE_TRAVELPAYOUTS_MARKER': 'TP-5544',
        }
        cases = [
            dict(partner_id='klook', venue_id='beijing.palace-museum'),
            dict(partner_id='klook', venue_name='故宫博物院'),
            dict(partner_id='klook', venue_name='Forbidden City tour'),
            dict(partner_id='tripcom_ticket', destination_url='https://www.trip.com/things-to-do/list?keyword=Palace%20Museum'),
            dict(partner_id='klook', destination_url='https://www.klook.com/search/result/?query=%E6%95%85%E5%AE%AB'),
            dict(partner_id='klook', destination_url='https://www.klook.com/search/result/?query=%2525E6%252595%252585%2525E5%2525AE%2525AB'),
            dict(partner_id='tripcom_ticket', destination_url='https://www.trip.com/things-to-do/list?keyword=Palace%252520Museum'),
            dict(partner_id='klook', destination_url='https://www.klook.com/activity/123-palace_museum/'),
            dict(partner_id='tripcom_ticket', destination_url='https://www.trip.com/things-to-do/list?keyword=forbidden_city'),
            dict(partner_id='travelpayouts', destination_url='https://tp.media/r?u=https%3A%2F%2Fticket.dpm.org.cn%2F'),
            dict(partner_id='klook', destination_url='https://www.klook.com/search/result/#palace%20museum'),
            dict(partner_id='klook', venue_id='beijing.national-museum'),
            dict(partner_id='klook', venue_name='中国国家博物馆'),
            dict(partner_id='klook', venue_name='国博'),
            dict(partner_id='klook', venue_name='天安门广场'),
            dict(partner_id='klook', venue_name='陕西历史博物馆'),
            dict(partner_id='klook', venue_id='xian.shaanxi-history-museum'),
        ]
        self.assertIn('beijing.palace-museum', OFFICIAL_ONLY_IDS)
        for case in cases:
            with self.subTest(case=case):
                res = build_affiliate_link(
                    product_type='attraction_ticket',
                    env=env,
                    **case,
                )
                self.assertTrue(res.official_only)
                self.assertFalse(res.affiliate_active)
                self.assertEqual(res.partner_id, 'official')
                self.assertNotIn('KLK-9988', res.url)
                self.assertNotIn('TRIP-7766', res.url)
                self.assertNotIn('TP-5544', res.url)
                self.assertIsNotNone(res.official_guidance_zh)

        # Foreign national museum is NOT falsely blocked as National Museum of China.
        korea = build_affiliate_link(
            partner_id='klook',
            product_type='attraction_ticket',
            venue_name='National Museum of Korea',
            env=env,
        )
        self.assertFalse(korea.official_only)
        self.assertTrue(korea.affiliate_active)

    def test_open_redirect_http_userinfo_port_and_deep_encoding_rejected(self):
        # 9-layer percent encoding hits the 8-round unquote cap and must fail closed.
        deep_encoded = 'Palace Museum'
        for _ in range(9):
            deep_encoded = deep_encoded.replace('%', '%25').replace(' ', '%20')
        bad_urls = (
            'http://www.klook.com/',
            'https://evil.example.com/',
            'javascript:alert(1)',
            'https://user:pass@www.klook.com/search/result/?query=Great+Wall',
            'https://www.klook.com:8443/search/result/?query=Great+Wall',
            f'https://www.klook.com/search/result/?query={deep_encoded}',
        )
        for bad_url in bad_urls:
            with self.subTest(url=bad_url), self.assertRaises(UnsafeDestinationError):
                build_affiliate_link(partner_id='klook', product_type='attraction_ticket', destination_url=bad_url, env={})

    def test_fastapi_router_records_anonymous_click_and_hides_secrets(self):
        recorder = InMemoryClickRecorder()
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_AFFILIATE_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'tripcom_affiliate',
            'CJ_AFFILIATE_TRIPCOM_ID': 'SECRET-TRIP-ID',
        }
        app = FastAPI()
        register_commerce_affiliate_routes(app, click_recorder=recorder, env_provider=lambda: env)
        client = TestClient(app)

        caps = client.get('/v1/commerce/capabilities')
        self.assertEqual(caps.status_code, 200)
        self.assertTrue(caps.json()['categories']['affiliate'])
        self.assertNotIn('SECRET-TRIP-ID', caps.text)

        resp = client.post('/v1/commerce/affiliate/link', json={
            'partner_id': 'tripcom_ticket',
            'product_type': 'attraction_ticket',
            'venue_name': 'Mutianyu Great Wall',
            'session_seed': 'user-alice-raw',
        })
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload['affiliate_active'])
        self.assertFalse(payload['official_only'])
        self.assertNotIn('user-alice-raw', json.dumps(payload))
        self.assertEqual(len(recorder.clicks), 1)
        self.assertNotIn('user-alice-raw', repr(recorder.clicks[0]))
        self.assertEqual(len(recorder.clicks[0].destination_url_hash), 64)

        blocked = client.post('/v1/commerce/affiliate/link', json={
            'partner_id': 'tripcom_ticket',
            'product_type': 'attraction_ticket',
            'venue_name': '故宫博物院',
            'session_seed': 'user-alice-raw',
        })
        self.assertEqual(blocked.status_code, 200)
        self.assertTrue(blocked.json()['official_only'])
        self.assertFalse(blocked.json()['affiliate_active'])
        self.assertEqual(blocked.json()['url'], 'https://ticket.dpm.org.cn/')


if __name__ == '__main__':
    unittest.main()
