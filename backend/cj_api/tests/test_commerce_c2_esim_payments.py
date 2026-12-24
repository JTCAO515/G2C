"""Unit & integration tests for ADR-0018 Wave C2a: eSIM adapters, payments, HTTP API, and C1 R2 fixes."""
from datetime import datetime, timedelta, timezone
import json
import re
import unittest

import httpx
from fastapi.testclient import TestClient

from cj_api.commerce import registry
from cj_api.commerce.affiliate.links import build_affiliate_link
from cj_api.commerce.affiliate.router import InMemoryClickRecorder
from cj_api.commerce.api import (
    CallerIdentity,
    CommerceServices,
    SlidingWindowRateLimiter,
    StoredQuote,
    create_commerce_app,
)
from cj_api.commerce.disclosure import Quote
from cj_api.commerce.ledger.service import InMemoryLedgerStore, LedgerService
from cj_api.commerce.orders.pii_guard import SensitiveDataError, assert_no_sensitive_data, redact_for_log
from cj_api.commerce.orders.repository import InMemoryOrderRepository
from cj_api.commerce.orders.state_machine import OrderStatus, PaymentStatus, RefundStatus
from cj_api.commerce.payments.cn_split_pay import (
    SecondClearingForbiddenError,
    SplitReceiver,
    build_cn_split_pay_contract,
    require_cn_split_config,
)
from cj_api.commerce.payments.stripe_checkout import (
    ENV_STRIPE_HK_SECRET_KEY,
    ENV_STRIPE_HK_WEBHOOK_SECRET,
    ENV_STRIPE_US_SECRET_KEY,
    ENV_STRIPE_US_WEBHOOK_SECRET,
    PaymentNotConfiguredError,
    PaymentPolicyError,
    StripeCheckoutClient,
    WebhookSignatureError,
    build_stripe_signature_header,
    verify_stripe_webhook_signature,
)
from cj_api.commerce.payments.supplier_sdk import (
    DuplicateReceiptError,
    ReceiptDeduplicator,
    SupplierReceiptVerificationError,
    SupplierSdkReceipt,
    compute_supplier_receipt_signature,
    verify_supplier_sdk_receipt,
)
from cj_api.commerce.suppliers.esim import (
    APPLE_UNIVERSAL_INSTALL_BASE,
    AiraloAdapter,
    AlphacommAdapter,
    EsimAccessAdapter,
    ForbiddenEsimCopyError,
    MockEsimAdapter,
    SupplierAuthError,
    SupplierInsufficientBalanceError,
    SupplierNotConfiguredError,
    SupplierTimeoutUnknownError,
    assert_neutral_esim_copy,
    build_apple_universal_install_url,
)
from cj_api.commerce.suppliers.esim.esim_access import (
    compute_esim_access_signature,
    verify_esim_access_signature,
)

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
NOW_TS = int(NOW.timestamp())
SYNTHETIC_LPA = 'LPA:1$smdp.example.invalid$MATCH-001-ABC'
FORBIDDEN_WORDS_CHECK = re.compile(r'(?i)(翻墙|科学上网|梯子|\bvpn\b|bypass\s+gfw|\bgfw\b)')


def _all_esim_switches_on(**extra: str) -> dict[str, str]:
    env = {
        registry.SWITCH_ENABLED: 'on',
        registry.SWITCH_ESIM_ENABLED: 'on',
        registry.SWITCH_AFFILIATE_ENABLED: 'on',
        registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access,airalo,alphacomm,klook_affiliate,tripcom_affiliate',
        ENV_STRIPE_HK_SECRET_KEY: 'sk_test_synthetic_hk',
        ENV_STRIPE_HK_WEBHOOK_SECRET: 'whsec_synthetic_hk',
        ENV_STRIPE_US_SECRET_KEY: 'sk_test_synthetic_us',
        ENV_STRIPE_US_WEBHOOK_SECRET: 'whsec_synthetic_us',
        'CJ_AFFILIATE_KLOOK_ID': 'KLK-SYNTH',
        'CJ_AFFILIATE_TRIPCOM_ID': 'TRIP-SYNTH',
    }
    env.update(extra)
    return env


def _fake_stripe_client(env: dict[str, str]) -> StripeCheckoutClient:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == '/v1/payment_intents'
        assert request.headers['content-type'] == 'application/x-www-form-urlencoded'
        return httpx.Response(
            200,
            json={
                'id': 'pi_synth_001',
                'client_secret': 'pi_synth_001_secret_synth',
                'status': 'requires_payment_method',
            },
        )

    return StripeCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


class C1R2HardeningFixesTests(unittest.TestCase):
    def test_zero_separator_official_only_slugs_blocked(self):
        env = _all_esim_switches_on()
        for kwargs in (
            dict(venue_name='palacemuseum'),
            dict(venue_name='ForbiddenCity private tour'),
            dict(destination_url='https://www.klook.com/activity/99-palacemuseum/'),
            dict(destination_url='https://www.trip.com/things-to-do/list?keyword=forbiddencity'),
        ):
            with self.subTest(kwargs=kwargs):
                res = build_affiliate_link(
                    partner_id='klook' if 'klook' in str(kwargs.get('destination_url', 'klook')) else 'tripcom_ticket',
                    product_type='attraction_ticket',
                    env=env,
                    **kwargs,
                )
                self.assertTrue(res.official_only)
                self.assertFalse(res.affiliate_active)
                self.assertEqual(res.url, 'https://ticket.dpm.org.cn/')

    def test_camelcase_sensitive_keys_blocked_and_redacted(self):
        for key in ('guestPassportNo', 'passportNumber', 'cardNumber', 'securityCode', 'bankAccount', 'myPAN'):
            with self.subTest(key=key):
                with self.assertRaises(SensitiveDataError):
                    assert_no_sensitive_data({key: 'SYNTHETIC-VAL'})
                redacted = redact_for_log({key: 'SYNTHETIC-VAL'})
                self.assertEqual(redacted[key], '[REDACTED]')

        # Benign camelCase keys pass without false positives.
        assert_no_sensitive_data({'participantCount': 2, 'shippingAddress': 'Demo Rd', 'panoramicView': True})

    def test_non_reversed_ledger_entry_cannot_carry_adjustment_ref(self):
        ledger = LedgerService(InMemoryLedgerStore())
        for status in ('estimated', 'locked', 'payable', 'non_withdrawable_credit'):
            with self.subTest(status=status), self.assertRaises(ValueError):
                ledger.record_commission_entry(
                    order_id='co_' + 'a' * 32,
                    contract_version='v1',
                    eligible_base_minor=1000,
                    currency='USD',
                    expected_commission_minor=100,
                    status=status,
                    adjustment_ref='cl_' + 'b' * 32,
                    now=NOW,
                )


class EsimAdaptersTests(unittest.TestCase):
    def test_all_adapters_fail_closed_without_keys_or_sandbox_flag(self):
        with self.assertRaises(SupplierNotConfiguredError):
            EsimAccessAdapter(env={}).search_offers(days=7, data_gb_min=5.0)
        with self.assertRaises(SupplierNotConfiguredError):
            EsimAccessAdapter(env={}).quote_offer('PK-1')
        with self.assertRaises(SupplierNotConfiguredError):
            EsimAccessAdapter(env={}).provision_order('o1', 'PK-1', 'idem-1')

        with self.assertRaises(SupplierNotConfiguredError):
            AiraloAdapter(env={}).search_offers(days=7, data_gb_min=5.0)
        with self.assertRaises(SupplierNotConfiguredError):
            AiraloAdapter(env={}).provision_order('o1', 'pkg-1', 'idem-1')

        with self.assertRaises(SupplierNotConfiguredError):
            AlphacommAdapter(env={}).search_offers(days=7, data_gb_min=5.0)
        with self.assertRaises(SupplierNotConfiguredError):
            AlphacommAdapter(env={'CJ_ALPHACOMM_API_KEY': 'k'}).search_offers(days=7, data_gb_min=5.0)

        with self.assertRaises(SupplierNotConfiguredError):
            MockEsimAdapter(sandbox_enabled=False)

    def test_neutral_copy_and_apple_universal_install_url(self):
        url = build_apple_universal_install_url(SYNTHETIC_LPA)
        self.assertTrue(url.startswith(APPLE_UNIVERSAL_INSTALL_BASE))
        self.assertIn(SYNTHETIC_LPA, url)
        for bad_phrase in ('翻墙神器', 'China VPN included', 'bypass GFW', '科学上网', '梯子套餐'):
            with self.subTest(bad_phrase=bad_phrase), self.assertRaises(ForbiddenEsimCopyError):
                assert_neutral_esim_copy(bad_phrase, context='test')

    def test_esim_access_signing_retry_exit_filter_provision_timeout_and_refund(self):
        env = {
            'CJ_ESIM_ACCESS_ACCESS_CODE': 'ea_access_synth',
            'CJ_ESIM_ACCESS_SECRET_KEY': 'ea_secret_synth',
            'CJ_ESIM_ACCESS_BASE_URL': 'https://api.esimaccess.com/api/v1/open',
        }
        calls: list[str] = []
        list_attempts = {'n': 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            # Verify RT-Signature matches computed HMAC-SHA256.
            body_text = request.content.decode('utf-8')
            self.assertTrue(
                verify_esim_access_signature(
                    request.content,
                    access_code=env['CJ_ESIM_ACCESS_ACCESS_CODE'],
                    secret_key=env['CJ_ESIM_ACCESS_SECRET_KEY'],
                    timestamp=request.headers['RT-Timestamp'],
                    request_id=request.headers['RT-RequestID'],
                    signature=request.headers['RT-Signature'],
                    now_ts=NOW_TS,
                )
            )
            if request.url.path.endswith('/package/list'):
                list_attempts['n'] += 1
                if list_attempts['n'] == 1:
                    return httpx.Response(503, json={'success': False})
                return httpx.Response(200, json={
                    'success': True,
                    'obj': {
                        'packageList': [
                            {
                                'packageCode': 'EA-CN-HK-10G',
                                'name': 'China 10GB 7 Days Roaming eSIM',
                                'description': 'Standard roaming via HK breakout',
                                'volume': 10 * (1024 ** 3),
                                'duration': 7,
                                'price': 159000,  # $15.90
                                'currencyCode': 'USD',
                                'location': 'CN',
                                'ipExport': 'HK',
                                'creditType': 'non_withdrawable_credit',
                            },
                            {
                                'packageCode': 'EA-CN-SG-5G',
                                'name': 'China 5GB 7 Days Roaming eSIM',
                                'description': 'Standard roaming via SG breakout',
                                'volume': 5 * (1024 ** 3),
                                'duration': 7,
                                'price': 99000,  # $9.90
                                'currencyCode': 'USD',
                                'location': 'CN',
                                'ipExport': 'SG',
                            },
                        ],
                    },
                })
            if request.url.path.endswith('/esim/order'):
                tx_id = json.loads(body_text)['transactionId']
                if tx_id == 'idem-timeout':
                    raise httpx.ReadTimeout('simulated read timeout')
                if tx_id == 'idem-balance':
                    return httpx.Response(200, json={'success': False, 'errorCode': '200007', 'errorMsg': 'Insufficient balance'})
                return httpx.Response(200, json={
                    'success': True,
                    'obj': {
                        'orderNo': 'EA-ORD-100',
                        'ac': SYNTHETIC_LPA,
                        'iccid': '8985200123456789012',
                        'ipExport': 'HK',
                        'creditType': 'non_withdrawable_credit',
                        'amount': 159000,
                        'currencyCode': 'USD',
                    },
                })
            if request.url.path.endswith('/esim/query'):
                return httpx.Response(200, json={
                    'success': True,
                    'obj': {
                        'esimList': [{
                            'esimStatus': 'GOT_RESOURCE',
                            'ac': SYNTHETIC_LPA,
                            'iccid': '8985200123456789012',
                            'totalVolume': 10 * (1024 ** 3),
                            'orderUsage': 2 * (1024 ** 3),
                        }],
                    },
                })
            if request.url.path.endswith('/esim/cancel'):
                return httpx.Response(200, json={
                    'success': True,
                    'obj': {'refundAmount': 159000, 'currencyCode': 'USD', 'creditType': 'non_withdrawable_credit'},
                })
            return httpx.Response(404)

        adapter = EsimAccessAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            clock=lambda: NOW,
            backoff_seconds=0.0,
            sleep_fn=lambda _: None,
        )
        # Transient 503 retried automatically on read-only search_offers; filtered to HK exit.
        hk_offers = adapter.search_offers(days=7, data_gb_min=5.0, currency='USD', exit_region='HK')
        self.assertEqual(len(hk_offers), 1)
        self.assertEqual(hk_offers[0].offer_id, 'EA-CN-HK-10G')
        self.assertEqual(hk_offers[0].price_minor, 1590)
        self.assertEqual(hk_offers[0].roaming_exit_region, 'HK')
        self.assertEqual(hk_offers[0].credit_type, 'non_withdrawable_credit')
        self.assertTrue(hk_offers[0].compatibility.excludes_cn_mainland_hardware)
        self.assertIsNone(FORBIDDEN_WORDS_CHECK.search(json.dumps(hk_offers[0].to_dict(), ensure_ascii=False)))

        prov = adapter.provision_order('co_1', 'EA-CN-HK-10G', 'idem-ok')
        self.assertEqual(prov.status, 'confirmed')
        self.assertEqual(prov.lpa_activation_code, SYNTHETIC_LPA)
        self.assertTrue(prov.apple_universal_install_url.startswith(APPLE_UNIVERSAL_INSTALL_BASE))
        self.assertEqual(prov.credit_type, 'non_withdrawable_credit')

        # Timeout on provision MUST raise SupplierTimeoutUnknownError and MUST NOT retry POST /esim/order.
        before = calls.count('/api/v1/open/esim/order')
        with self.assertRaises(SupplierTimeoutUnknownError):
            adapter.provision_order('co_2', 'EA-CN-HK-10G', 'idem-timeout')
        self.assertEqual(calls.count('/api/v1/open/esim/order'), before + 1)

        with self.assertRaises(SupplierInsufficientBalanceError):
            adapter.provision_order('co_3', 'EA-CN-HK-10G', 'idem-balance')

        st = adapter.get_order_status('EA-ORD-100')
        self.assertEqual(st.verdict, 'confirmed')
        self.assertEqual(st.data_remaining_mb, 8192)

        ref = adapter.cancel_or_refund('EA-ORD-100')
        self.assertEqual(ref.status, 'refunded')
        self.assertEqual(ref.refunded_amount_minor, 1590)
        self.assertEqual(ref.credit_type, 'non_withdrawable_credit')

        # Tampered or expired response signature raises SupplierAuthError.
        good_sig = compute_esim_access_signature(
            timestamp=str(NOW_TS * 1000),
            request_id='r1',
            access_code=env['CJ_ESIM_ACCESS_ACCESS_CODE'],
            body_text='{"success":true}',
            secret_key=env['CJ_ESIM_ACCESS_SECRET_KEY'],
        )
        self.assertFalse(verify_esim_access_signature(
            b'{"success":true}',
            access_code=env['CJ_ESIM_ACCESS_ACCESS_CODE'],
            secret_key=env['CJ_ESIM_ACCESS_SECRET_KEY'],
            timestamp=str((NOW_TS - 999) * 1000),
            request_id='r1',
            signature=good_sig,
            now_ts=NOW_TS,
        ))

        def bad_sig_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={'success': True, 'obj': {'packageList': []}},
                headers={
                    'RT-Signature': 'DEADBEEF',
                    'RT-Timestamp': str(NOW_TS * 1000),
                    'RT-RequestID': 'r-bad',
                },
            )

        bad_adapter = EsimAccessAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(bad_sig_handler)),
            clock=lambda: NOW,
        )
        with self.assertRaises(SupplierAuthError):
            bad_adapter.search_offers(days=7, data_gb_min=1.0)

    def test_airalo_oauth_cache_401_refresh_and_provision(self):
        env = {
            'CJ_AIRALO_CLIENT_ID': 'airalo_id_synth',
            'CJ_AIRALO_CLIENT_SECRET': 'airalo_secret_synth',
            'CJ_AIRALO_BASE_URL': 'https://partners-api.airalo.com',
        }
        token_calls = {'n': 0}
        first_pkg_call = {'done': False}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == '/v2/token':
                token_calls['n'] += 1
                return httpx.Response(200, json={'data': {'access_token': f'tok_{token_calls["n"]}', 'expires_in': 3600}})
            if request.url.path == '/v2/packages':
                if not first_pkg_call['done']:
                    first_pkg_call['done'] = True
                    return httpx.Response(401, json={'message': 'expired'})
                self.assertEqual(request.headers['Authorization'], 'Bearer tok_2')
                return httpx.Response(200, json={
                    'data': [{
                        'operators': [{
                            'title': 'China Roaming SG',
                            'packages': [{
                                'id': 'airalo-cn-sg-5g',
                                'title': 'China 5GB 15 Days eSIM',
                                'amount': 5120,
                                'day': 15,
                                'net_price': '14.50',
                                'currency': 'USD',
                                'roaming_exit_region': 'SG',
                            }],
                        }],
                    }],
                })
            if request.url.path == '/v2/orders':
                self.assertEqual(request.headers['Idempotency-Key'], 'idem-airalo-1')
                return httpx.Response(200, json={
                    'data': {
                        'id': 'AIR-900',
                        'price': '14.50',
                        'currency': 'USD',
                        'sims': [{'lpa': 'smdp.airalo.invalid', 'matching_id': 'ABC-900', 'iccid': '8985200999'}],
                    },
                })
            if request.url.path == '/v2/orders/AIR-900':
                return httpx.Response(200, json={
                    'data': {'status': {'slug': 'completed'}, 'sims': [{'qrcode': SYNTHETIC_LPA}]},
                })
            if request.url.path == '/v2/orders/AIR-900/refund':
                return httpx.Response(422, json={'message': 'cannot refund activated sim'})
            return httpx.Response(404)

        adapter = AiraloAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            clock=lambda: NOW,
        )
        offers = adapter.search_offers(days=7, data_gb_min=5.0, exit_region='SG')
        self.assertEqual(len(offers), 1)
        self.assertEqual(token_calls['n'], 2)  # initial + 401 refresh
        prov = adapter.provision_order('co_a1', 'airalo-cn-sg-5g', 'idem-airalo-1')
        self.assertEqual(prov.status, 'confirmed')
        self.assertEqual(token_calls['n'], 2)  # token reused from cache
        self.assertEqual(prov.lpa_activation_code, 'LPA:1$smdp.airalo.invalid$ABC-900')
        self.assertEqual(adapter.get_order_status('AIR-900').verdict, 'confirmed')
        self.assertEqual(adapter.cancel_or_refund('AIR-900').status, 'rejected')

    def test_alphacomm_l2_mor_slot(self):
        env = {
            'CJ_ALPHACOMM_API_KEY': 'ac_key_synth',
            'CJ_ALPHACOMM_BASE_URL': 'https://alphacomm.partner.invalid/v1',
        }

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers['Authorization'], 'Bearer ac_key_synth')
            if request.method == 'GET' and request.url.path == '/v1/offers':
                return httpx.Response(200, json={
                    'offers': [{
                        'id': 'ac-cn-10g',
                        'name': 'China 10GB 10 Days L2 eSIM',
                        'data_gb': 10,
                        'days': 10,
                        'price_minor': 2100,
                        'currency': 'USD',
                        'roaming_exit_region': 'HK',
                    }],
                })
            if request.method == 'POST' and request.url.path == '/v1/orders':
                return httpx.Response(200, json={
                    'supplier_order_id': 'AC-ORD-1',
                    'lpa_activation_code': SYNTHETIC_LPA,
                })
            return httpx.Response(404)

        adapter = AlphacommAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            clock=lambda: NOW,
        )
        self.assertEqual(adapter.mode, 'L2')
        self.assertEqual(adapter.mor_entity, 'Alphacomm')
        offers = adapter.search_offers(days=7, data_gb_min=5.0, exit_region='HK')
        self.assertEqual(offers[0].mode, 'L2')
        self.assertEqual(offers[0].mor_entity, 'Alphacomm')
        prov = adapter.provision_order('co_ac', 'ac-cn-10g', 'idem-ac-1')
        self.assertEqual(prov.status, 'confirmed')
        self.assertTrue(prov.apple_universal_install_url.startswith(APPLE_UNIVERSAL_INSTALL_BASE))

    def test_mock_adapter_end_to_end_balances_unknown_and_idempotency(self):
        mock = MockEsimAdapter(
            sandbox_enabled=True,
            initial_cash_balance_minor=5000,
            initial_non_withdrawable_credit_minor=3000,
            clock=lambda: NOW,
        )
        all_offers = mock.search_offers(days=1, data_gb_min=1.0)
        self.assertEqual(len(all_offers), 3)
        for offer in all_offers:
            self.assertIsNone(FORBIDDEN_WORDS_CHECK.search(json.dumps(offer.to_dict(), ensure_ascii=False)))
        hk_offers = mock.search_offers(days=7, data_gb_min=5.0, exit_region='HK')
        self.assertTrue(all(o.roaming_exit_region == 'HK' for o in hk_offers))

        # Non-withdrawable credit order + idempotent replay (no double charge).
        p1 = mock.provision_order('co_m1', 'mock-cn-7d-5gb-hk', 'idem-m1')
        p2 = mock.provision_order('co_m1', 'mock-cn-7d-5gb-hk', 'idem-m1')
        self.assertEqual(p1.supplier_order_id, p2.supplier_order_id)
        self.assertEqual(mock.non_withdrawable_credit_minor, 3000 - 1290)
        self.assertEqual(mock.cash_balance_minor, 5000)

        # Refund restores exact non_withdrawable_credit bucket.
        ref = mock.cancel_or_refund(p1.supplier_order_id)
        self.assertEqual(ref.credit_type, 'non_withdrawable_credit')
        self.assertEqual(mock.non_withdrawable_credit_minor, 3000)

        # Activation failed does not debit balance.
        mock.set_key_scenario('idem-fail', 'activation_failed')
        pf = mock.provision_order('co_m2', 'mock-cn-7d-5gb-hk', 'idem-fail')
        self.assertEqual(pf.status, 'failed')
        self.assertEqual(mock.non_withdrawable_credit_minor, 3000)

        # Insufficient balance rejected cleanly.
        with self.assertRaises(SupplierInsufficientBalanceError):
            mock.provision_order('co_m3', 'mock-cn-30d-20gb-hk', 'idem-poor')  # 3990 > 3000

        # Timeout unknown reconciles via get_order_status.
        mock.set_key_scenario('idem-unk', 'timeout_unknown')
        with self.assertRaises(SupplierTimeoutUnknownError) as ctx:
            mock.provision_order('co_m4', 'mock-cn-7d-5gb-hk', 'idem-unk')
        self.assertIsNotNone(ctx.exception.supplier_order_id)
        mock.set_unknown_resolution(ctx.exception.supplier_order_id, 'failed')
        st = mock.get_order_status(ctx.exception.supplier_order_id)
        self.assertEqual(st.verdict, 'failed')
        self.assertEqual(mock.non_withdrawable_credit_minor, 3000)  # refunded on failed resolution


class PaymentsAbstractionTests(unittest.TestCase):
    def test_stripe_policy_and_webhook_verification(self):
        env = _all_esim_switches_on()
        client = _fake_stripe_client(env)

        # Missing secret fails closed.
        with self.assertRaises(PaymentNotConfiguredError):
            StripeCheckoutClient(env={}).create_payment_intent(
                legal_entity='HK', amount_minor=1290, currency='USD',
                order_id='co_1', client_request_id='r1', product_type='esim', supplier_id='esim_access',
            )
        # Apple IAP & CN_GZ forbidden.
        with self.assertRaises(PaymentPolicyError):
            client.build_payment_intent_payload(
                legal_entity='HK', amount_minor=1290, currency='USD',
                order_id='co_1', client_request_id='r1', product_type='esim', supplier_id='esim_access',
                payment_channel='apple_iap',
            )
        with self.assertRaises(PaymentPolicyError):
            client.build_payment_intent_payload(
                legal_entity='CN_GZ', amount_minor=1290, currency='CNY',
                order_id='co_1', client_request_id='r1', product_type='esim', supplier_id='esim_access',
            )
        # US_NM strictly forbids forward airfare/hotel principal (CST/SOT guard).
        for prod in ('flight', 'hotel'):
            with self.subTest(product=prod), self.assertRaises(PaymentPolicyError):
                client.build_payment_intent_payload(
                    legal_entity='US_NM', amount_minor=50000, currency='USD',
                    order_id='co_2', client_request_id='r2', product_type=prod, supplier_id='nuitee_liteapi',
                )
        with self.assertRaises(PaymentPolicyError):
            client.build_payment_intent_payload(
                legal_entity='US_NM', amount_minor=10000, currency='USD',
                order_id='co_3', client_request_id='r3', product_type='transfer', supplier_id='mozio',
                bundle_category='transport', is_forward_principal=True,
            )

        # Valid HK PaymentIntent with Apple Pay.
        pi = client.create_payment_intent(
            legal_entity='HK', amount_minor=1290, currency='USD',
            order_id='co_1', client_request_id='r1', product_type='esim', supplier_id='esim_access',
            payment_method_types=('card', 'apple_pay'),
        )
        self.assertEqual(pi.payment_intent_id, 'pi_synth_001')
        self.assertIn('apple_pay', pi.payment_method_types)

        # Webhook HMAC-SHA256 verification: valid, rotation, tampered, replay, missing secret.
        payload = json.dumps({
            'id': 'evt_1',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_1', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': 'co_1'}}},
        }).encode('utf-8')
        sig = build_stripe_signature_header(payload, env[ENV_STRIPE_HK_WEBHOOK_SECRET], NOW_TS)
        evt = verify_stripe_webhook_signature(payload, sig, legal_entity='HK', env=env, now_ts=NOW_TS)
        self.assertEqual(evt.event_id, 'evt_1')
        self.assertEqual(evt.amount_minor, 1290)
        self.assertEqual(evt.currency, 'USD')

        # Key rotation multiple v1 digests.
        rotated = f't={NOW_TS},v1={"0" * 64},{sig.split(",", 1)[1]}'
        self.assertEqual(
            verify_stripe_webhook_signature(payload, rotated, legal_entity='HK', env=env, now_ts=NOW_TS).event_id,
            'evt_1',
        )
        # Tampered body.
        with self.assertRaises(WebhookSignatureError):
            verify_stripe_webhook_signature(payload + b' ', sig, legal_entity='HK', env=env, now_ts=NOW_TS)
        # Expired replay timestamp.
        old_sig = build_stripe_signature_header(payload, env[ENV_STRIPE_HK_WEBHOOK_SECRET], NOW_TS - 301)
        with self.assertRaises(WebhookSignatureError):
            verify_stripe_webhook_signature(payload, old_sig, legal_entity='HK', env=env, now_ts=NOW_TS)
        # Missing secret.
        with self.assertRaises(PaymentNotConfiguredError):
            verify_stripe_webhook_signature(payload, sig, legal_entity='HK', env={}, now_ts=NOW_TS)

    def test_l2_supplier_sdk_receipt_verification_and_dedup(self):
        secret = 'l2_synth_secret'
        dedup = ReceiptDeduplicator()
        base = SupplierSdkReceipt(
            supplier_id='nuitee_liteapi',
            receipt_id='rcpt_001',
            order_id='co_h1',
            mode='L2',
            mor_entity='Nuitee',
            amount_minor=128000,
            currency='USD',
            status='paid',
        )
        signed = SupplierSdkReceipt(**{**base.__dict__, 'signature': compute_supplier_receipt_signature(base, secret)})
        verified = verify_supplier_sdk_receipt(
            signed,
            expected_supplier_id='nuitee_liteapi',
            expected_mor_entity='Nuitee',
            expected_order_id='co_h1',
            expected_amount_minor=128000,
            expected_currency='USD',
            signing_secret=secret,
            deduplicator=dedup,
        )
        self.assertFalse(verified.duplicate)
        # Idempotent replay for same order returns duplicate=True.
        replay = verify_supplier_sdk_receipt(
            signed,
            expected_supplier_id='nuitee_liteapi',
            expected_mor_entity='Nuitee',
            expected_order_id='co_h1',
            expected_amount_minor=128000,
            expected_currency='USD',
            signing_secret=secret,
            deduplicator=dedup,
        )
        self.assertTrue(replay.duplicate)
        # Reusing same receipt_id on another order fails.
        other = SupplierSdkReceipt(**{**base.__dict__, 'order_id': 'co_h2'})
        other_signed = SupplierSdkReceipt(**{**other.__dict__, 'signature': compute_supplier_receipt_signature(other, secret)})
        with self.assertRaises(DuplicateReceiptError):
            verify_supplier_sdk_receipt(
                other_signed,
                expected_supplier_id='nuitee_liteapi',
                expected_mor_entity='Nuitee',
                expected_order_id='co_h2',
                expected_amount_minor=128000,
                expected_currency='USD',
                signing_secret=secret,
                deduplicator=dedup,
            )
        # G2C MoR rejected on L2, amount/currency mismatch rejected, Apple IAP rejected.
        bad_mor = SupplierSdkReceipt(**{**base.__dict__, 'mor_entity': 'G2C_HK'})
        with self.assertRaises(SupplierReceiptVerificationError):
            verify_supplier_sdk_receipt(
                bad_mor,
                expected_supplier_id='nuitee_liteapi', expected_mor_entity='G2C_HK',
                expected_order_id='co_h1', expected_amount_minor=128000, expected_currency='USD',
                signing_secret=secret, require_signature=False,
            )
        with self.assertRaises(PaymentPolicyError):
            verify_supplier_sdk_receipt(
                SupplierSdkReceipt(**{**signed.__dict__, 'payment_channel': 'apple_iap'}),
                expected_supplier_id='nuitee_liteapi', expected_mor_entity='Nuitee',
                expected_order_id='co_h1', expected_amount_minor=128000, expected_currency='USD',
                signing_secret=secret,
            )

    def test_cn_split_pay_prevents_second_clearing(self):
        with self.assertRaises(PaymentNotConfiguredError):
            require_cn_split_config('alipay_zhifutong', env={})
        with self.assertRaises(PaymentNotConfiguredError):
            require_cn_split_config('wechat_partner_split', env={})

        receivers = (
            SplitReceiver(merchant_id='MCH_GZ_001', receiver_type='direct_merchant', role='merchant_principal', share_minor=8500),
            SplitReceiver(merchant_id='G2C_ISV_FEE', receiver_type='licensed_isv_fee_account', role='platform_service_fee', share_minor=1500),
        )
        ok = build_cn_split_pay_contract(
            legal_entity='CN_GZ',
            channel='alipay_zhifutong',
            order_id='co_cn_1',
            total_amount_minor=10000,
            licensed_isv_mode=True,
            split_receivers=receivers,
        )
        self.assertEqual(ok.merchant_principal_minor, 8500)
        self.assertEqual(ok.platform_fee_minor, 1500)

        # Reject non-licensed ISV mode ("二清").
        with self.assertRaises(SecondClearingForbiddenError):
            build_cn_split_pay_contract(
                legal_entity='CN_GZ', channel='wechat_partner_split', order_id='co_cn_2',
                total_amount_minor=10000, licensed_isv_mode=False, split_receivers=receivers,
            )
        # Reject pooling multi-merchant funds.
        with self.assertRaises(SecondClearingForbiddenError):
            build_cn_split_pay_contract(
                legal_entity='CN_GZ', channel='wechat_partner_split', order_id='co_cn_3',
                total_amount_minor=10000, licensed_isv_mode=True,
                split_receivers=(
                    SplitReceiver('G2C_POOL', 'platform_pool', 'merchant_principal', 10000, holds_multi_merchant_funds=True),
                ),
            )
        # Reject share sum mismatch and excessive commission bps (>30%).
        with self.assertRaises(SecondClearingForbiddenError):
            build_cn_split_pay_contract(
                legal_entity='CN_GZ', channel='alipay_zhifutong', order_id='co_cn_4',
                total_amount_minor=10000, licensed_isv_mode=True,
                split_receivers=(SplitReceiver('MCH_1', 'direct_merchant', 'merchant_principal', 9000),),
            )
        with self.assertRaises(SecondClearingForbiddenError):
            build_cn_split_pay_contract(
                legal_entity='CN_GZ', channel='wechat_partner_split', order_id='co_cn_5',
                total_amount_minor=10000, licensed_isv_mode=True,
                split_receivers=(
                    SplitReceiver('MCH_1', 'direct_merchant', 'merchant_principal', 6000),
                    SplitReceiver('G2C_FEE', 'licensed_isv_fee_account', 'platform_service_fee', 4000),
                ),
            )
        # Reject HK entity & Apple IAP.
        with self.assertRaises(PaymentPolicyError):
            build_cn_split_pay_contract(
                legal_entity='HK', channel='alipay_zhifutong', order_id='co_cn_6',
                total_amount_minor=10000, licensed_isv_mode=True, split_receivers=receivers,
            )
        with self.assertRaises(PaymentPolicyError):
            build_cn_split_pay_contract(
                legal_entity='CN_GZ', channel='alipay_zhifutong', order_id='co_cn_7',
                total_amount_minor=10000, licensed_isv_mode=True, split_receivers=receivers,
                payment_channel='apple_iap',
            )


class CommerceApiTests(unittest.TestCase):
    def _build_services(self, env: dict[str, str], *, default_scenario: str = 'success', rate_limiter=None):
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())
        mock = MockEsimAdapter(sandbox_enabled=True, default_scenario=default_scenario, clock=lambda: NOW)
        recorder = InMemoryClickRecorder()
        current_env = dict(env)

        def auth(request):
            user_hdr = request.headers.get('X-Test-User')
            if not user_hdr:
                return None
            return CallerIdentity(user_id=user_hdr, subject=user_hdr)

        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=_fake_stripe_client(current_env),
            click_recorder=recorder,
            env_provider=lambda: current_env,
            auth_verifier=auth,
            rate_limiter=rate_limiter or SlidingWindowRateLimiter(),
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        return services, current_env, mock, recorder, ledger

    def test_auth_fail_closed_and_switches_off_return_503(self):
        # No auth_verifier -> 401 fail-closed.
        unauth_app = create_commerce_app(CommerceServices(env_provider=lambda: {}))
        unauth_client = TestClient(unauth_app)
        self.assertEqual(unauth_client.get('/v1/commerce/capabilities').status_code, 200)
        self.assertEqual(unauth_client.get('/v1/commerce/esim/offers?days=7&data_gb_min=5').status_code, 401)
        self.assertEqual(unauth_client.post('/v1/commerce/affiliate/resolve', json={
            'partner_id': 'klook', 'product_type': 'attraction_ticket',
        }).status_code, 401)

        # Switches default off -> 503.
        services, _, _, _, _ = self._build_services({})
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}
        self.assertEqual(client.get('/v1/commerce/esim/offers?days=7&data_gb_min=5', headers=hdr).status_code, 503)
        self.assertEqual(client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-off',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).status_code, 503)

    def test_full_api_lifecycle_pause_preserves_lookup_and_refund_plus_ledger_reversal(self):
        services, env, mock, _, ledger = self._build_services(_all_esim_switches_on())
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        offers_resp = client.get('/v1/commerce/esim/offers?days=7&data_gb_min=5&exit_region=HK', headers=hdr)
        self.assertEqual(offers_resp.status_code, 200)
        offer = offers_resp.json()['offers'][0]
        self.assertEqual(offer['roaming_exit_region'], 'HK')
        self.assertTrue(offer['compatibility']['requires_carrier_unlocked'])

        # Missing device compatibility ack -> 400.
        self.assertEqual(client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-no-ack',
            'offer_id': offer['offer_id'],
            'quote_id': offer['quote_id'],
            'device_compatibility_acknowledged': False,
        }).status_code, 400)

        # Apple IAP channel rejected -> 400.
        self.assertEqual(client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-iap',
            'offer_id': offer['offer_id'],
            'quote_id': offer['quote_id'],
            'device_compatibility_acknowledged': True,
            'payment_channel': 'apple_iap',
        }).status_code, 400)

        # Expired quote rejected -> 409.
        expired_q = Quote(
            quote_id='qe_expired_1',
            supplier_id='esim_access',
            mor_entity='G2C_HK',
            seller_name='G2C_HK',
            legal_entity='HK',
            mode='L3',
            product_type='esim',
            bundle_category='connectivity',
            amount_minor=1290,
            taxes_and_fees_minor=0,
            currency='USD',
            quoted_at=NOW - timedelta(hours=1),
            expires_at=NOW - timedelta(minutes=1),
            cancellation_summary='Sandbox.',
        )
        services.quote_store.put(StoredQuote(
            quote=expired_q, offer_id=offer['offer_id'], owner_user_id='alice', compatibility={},
        ))
        self.assertEqual(client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-exp',
            'offer_id': offer['offer_id'],
            'quote_id': 'qe_expired_1',
            'device_compatibility_acknowledged': True,
        }).status_code, 409)

        # Create real order -> PAYMENT_PENDING (not confirmed!).
        create_resp = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-e2e-1',
            'offer_id': offer['offer_id'],
            'quote_id': offer['quote_id'],
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(create_resp.status_code, 201)
        order_id = create_resp.json()['order_id']
        self.assertEqual(create_resp.json()['fulfillment_status'], OrderStatus.PAYMENT_PENDING.value)
        self.assertFalse(create_resp.json()['is_confirmed'])
        self.assertEqual(create_resp.json()['credit_type'], 'non_withdrawable_credit')

        # Record a non_withdrawable_credit commission rebate row to verify reversal on refund.
        ledger.record_commission_entry(
            order_id=order_id,
            contract_version='esim-2026-v1',
            eligible_base_minor=1290,
            currency='USD',
            expected_commission_minor=200,
            confirmed_commission_minor=200,
            status='non_withdrawable_credit',
            now=NOW,
        )

        # Deliver Stripe payment_intent.succeeded webhook -> PAID -> BOOKING -> CONFIRMED.
        wh_body = json.dumps({
            'id': 'evt_e2e_1',
            'type': 'payment_intent.succeeded',
            'data': {
                'object': {
                    'id': 'pi_synth_001',
                    'amount_received': offer['price_minor'],
                    'currency': 'usd',
                    'metadata': {'order_id': order_id, 'offer_id': offer['offer_id']},
                },
            },
        }).encode('utf-8')
        sig = build_stripe_signature_header(wh_body, env[ENV_STRIPE_HK_WEBHOOK_SECRET], NOW_TS)
        wh_resp = client.post('/v1/commerce/webhooks/stripe/HK', content=wh_body, headers={'Stripe-Signature': sig})
        self.assertEqual(wh_resp.status_code, 200)
        self.assertEqual(wh_resp.json()['status'], 'CONFIRMED')

        # Pause new sales AND turn master switch off — new orders MUST fail (503), existing lookup & refund MUST work!
        env[registry.SWITCH_NEW_SALES_PAUSED] = 'on'
        env[registry.SWITCH_ENABLED] = 'off'
        self.assertEqual(client.get('/v1/commerce/esim/offers?days=7&data_gb_min=5', headers=hdr).status_code, 503)
        self.assertEqual(client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-blocked-after-pause',
            'offer_id': offer['offer_id'],
            'device_compatibility_acknowledged': True,
        }).status_code, 503)

        # Idempotent replay of req-e2e-1 still returns 200 with existing order.
        replay = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-e2e-1',
            'offer_id': offer['offer_id'],
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.json()['idempotent_replay'])

        # Cross-user access denied (404).
        self.assertEqual(client.get(f'/v1/commerce/orders/{order_id}', headers={'X-Test-User': 'bob'}).status_code, 404)

        # Owner can still read order and LPA universal install link while switches are OFF.
        get_resp = client.get(f'/v1/commerce/orders/{order_id}', headers=hdr)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTrue(get_resp.json()['is_confirmed'])
        self.assertTrue(get_resp.json()['apple_universal_install_url'].startswith(APPLE_UNIVERSAL_INSTALL_BASE))

        # Owner can still refund while switches are OFF; balance restored and ledger reversed!
        bal_before_refund = mock.non_withdrawable_credit_minor
        ref_resp = client.post(f'/v1/commerce/orders/{order_id}/refund', headers=hdr, json={'reason': 'trip cancelled'})
        self.assertEqual(ref_resp.status_code, 200)
        self.assertEqual(ref_resp.json()['fulfillment_status'], OrderStatus.REFUNDED.value)
        self.assertEqual(ref_resp.json()['refund_status'], RefundStatus.REFUNDED.value)
        self.assertEqual(mock.non_withdrawable_credit_minor, bal_before_refund + offer['price_minor'])
        comm_rows = ledger._store.list_commissions(order_id=order_id)
        self.assertEqual(len(comm_rows), 2)
        self.assertEqual(comm_rows[1].status, 'reversed')
        self.assertEqual(comm_rows[1].confirmed_commission_minor, -200)

    def test_webhook_unknown_blocks_blind_retry_then_reconciles(self):
        services, env, mock, _, _ = self._build_services(_all_esim_switches_on(), default_scenario='timeout_unknown')
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        create_resp = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-unk-wh',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        order_id = create_resp.json()['order_id']

        def _send_wh(event_id: str, amount: int = 1290, entity: str = 'HK', sig_override: str | None = None):
            body = json.dumps({
                'id': event_id,
                'type': 'payment_intent.succeeded',
                'data': {'object': {'id': 'pi_synth_001', 'amount_received': amount, 'currency': 'usd', 'metadata': {'order_id': order_id}}},
            }).encode('utf-8')
            sig = sig_override or build_stripe_signature_header(body, env[ENV_STRIPE_HK_WEBHOOK_SECRET], NOW_TS)
            return client.post(f'/v1/commerce/webhooks/stripe/{entity}', content=body, headers={'Stripe-Signature': sig})

        # Invalid signature, wrong entity, wrong amount rejected.
        self.assertEqual(_send_wh('evt_bad', sig_override=f't={NOW_TS},v1={"a" * 64}').status_code, 400)
        self.assertEqual(_send_wh('evt_ent', entity='US_NM').status_code, 400)
        self.assertEqual(_send_wh('evt_amt', amount=100).status_code, 400)

        # First valid webhook hits timeout -> UNKNOWN.
        r1 = _send_wh('evt_unk_1')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['status'], 'UNKNOWN')
        self.assertEqual(mock.provision_call_count, 1)

        # Duplicate event ID ignored.
        r_dup = _send_wh('evt_unk_1')
        self.assertEqual(r_dup.json()['status'], 'duplicate_ignored')
        self.assertEqual(mock.provision_call_count, 1)

        # New event ID while UNKNOWN MUST NOT blind-retry provision_order.
        r2 = _send_wh('evt_unk_2')
        self.assertEqual(r2.json()['status'], 'unknown_blind_retry_blocked')
        self.assertEqual(mock.provision_call_count, 1)

        # Reconcile via GET /v1/commerce/orders/{id}?reconcile=true resolves UNKNOWN -> CONFIRMED.
        rec = client.get(f'/v1/commerce/orders/{order_id}?reconcile=true', headers=hdr)
        self.assertEqual(rec.status_code, 200)
        self.assertTrue(rec.json()['is_confirmed'])
        self.assertTrue(rec.json()['apple_universal_install_url'].startswith(APPLE_UNIVERSAL_INSTALL_BASE))
        self.assertEqual(mock.provision_call_count, 1)

    def test_affiliate_resolve_product_allowlist_official_only_no_click_and_rate_limit(self):
        limiter = SlidingWindowRateLimiter(limits={'affiliate_resolve': (3, 60.0)})
        services, _, _, recorder, _ = self._build_services(_all_esim_switches_on(), rate_limiter=limiter)
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        # 1) Invalid product_type rejected -> 400 (still rate-limit metered).
        self.assertEqual(client.post('/v1/commerce/affiliate/resolve', headers=hdr, json={
            'partner_id': 'klook',
            'product_type': 'mystery_product',
        }).status_code, 400)

        # 2) officialOnly request does NOT pollute click_recorder.
        off_resp = client.post('/v1/commerce/affiliate/resolve', headers=hdr, json={
            'partner_id': 'klook',
            'product_type': 'attraction_ticket',
            'venue_name': 'palacemuseum',
            'session_seed': 'alice-raw',
        })
        self.assertEqual(off_resp.status_code, 200)
        self.assertTrue(off_resp.json()['official_only'])
        self.assertFalse(off_resp.json()['affiliate_active'])
        self.assertIsNone(off_resp.json()['click_id'])
        self.assertEqual(len(recorder.clicks), 0)

        # 3) Valid partner call records anonymous click.
        ok_resp = client.post('/v1/commerce/affiliate/resolve', headers=hdr, json={
            'partner_id': 'klook',
            'product_type': 'attraction_ticket',
            'venue_name': 'Mutianyu Great Wall',
            'session_seed': 'alice-raw',
        })
        self.assertEqual(ok_resp.status_code, 200)
        self.assertTrue(ok_resp.json()['affiliate_active'])
        self.assertIsNotNone(ok_resp.json()['click_id'])
        self.assertEqual(len(recorder.clicks), 1)
        self.assertNotIn('alice-raw', json.dumps(ok_resp.json()))

        # 4) 4th request hits 429 with Retry-After (limit 3/60s).
        limited = client.post('/v1/commerce/affiliate/resolve', headers=hdr, json={
            'partner_id': 'klook',
            'product_type': 'attraction_ticket',
            'venue_name': 'Temple of Heaven',
        })
        self.assertEqual(limited.status_code, 429)
        self.assertIn('retry-after', {k.lower() for k in limited.headers.keys()})


if __name__ == '__main__':
    unittest.main()
