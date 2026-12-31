"""Regression & reproduction test suite for P0-FIX-1 (#A01 P0-04, P0-05, P0-06, P1-10, P1-12(a)).

Compatible with `unittest discover` (executed by `scripts/test.py` cj_api unit).
All external HTTP calls (Stripe, eSIM, Hotel, Transfer) use httpx.MockTransport ($0 live cost).
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import unittest
from urllib.parse import parse_qs

import httpx
from fastapi.testclient import TestClient

from cj_api.commerce import registry
from cj_api.commerce.affiliate import links as affiliate_links
from cj_api.commerce.affiliate.links import (
    OFFICIAL_ONLY_IDS,
    UnsafeDestinationError,
    build_affiliate_link,
    match_official_only,
)
from cj_api.commerce.api import (
    CallerIdentity,
    CommerceServices,
    create_commerce_app,
)
from cj_api.commerce.harness_tools import (
    SEARCH_OFFERS,
    CommerceToolDispatcher,
    ToolDispatchContext,
)
from cj_api.commerce.ledger.service import InMemoryLedgerStore, LedgerService
from cj_api.commerce.orders.cleanup import CommerceOrdersHook
from cj_api.commerce.orders.repository import (
    CreateOrderCommand,
    InMemoryOrderRepository,
)
from cj_api.commerce.orders.state_machine import OrderStatus, PaymentStatus, RefundStatus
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
from cj_api.commerce.receipts.expense_export import format_minor_amount
from cj_api.commerce.suppliers.esim import (
    AiraloAdapter,
    AlphacommAdapter,
    EsimAccessAdapter,
    MockEsimAdapter,
    SupplierTimeoutUnknownError,
)
from cj_api.commerce.suppliers.esim.base import EsimRefundResult, decimal_to_minor
from cj_api.commerce.suppliers.experiences.creatrip_deposit import (
    InMemoryExperienceDepositRepository,
    VoucherConflictFrozenError,
    issue_experience_deposit,
    redeem_experience_deposit,
)
from cj_api.commerce.suppliers.hotels.base import HotelSearchQuery
from cj_api.commerce.suppliers.hotels.nuitee_liteapi import NuiteeLiteApiAdapter
from cj_api.commerce.suppliers.transfers.adapters import MozioAdapter
from cj_api.commerce.suppliers.transfers.base import FlightArrivalInfo, TransferSearchQuery

NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
NOW_TS = int(NOW.timestamp())
SYNTHETIC_LPA = 'LPA:1$smdp.example.invalid$MATCH-P0FIX1-001'


def _env_all_on(**extra: str) -> dict[str, str]:
    env = {
        registry.SWITCH_ENABLED: 'on',
        registry.SWITCH_ESIM_ENABLED: 'on',
        registry.SWITCH_AFFILIATE_ENABLED: 'on',
        registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access,airalo,alphacomm,klook_affiliate,tripcom_affiliate,travelpayouts',
        ENV_STRIPE_HK_SECRET_KEY: 'sk_test_p0fix1_hk',
        ENV_STRIPE_HK_WEBHOOK_SECRET: 'whsec_p0fix1_hk',
        ENV_STRIPE_US_SECRET_KEY: 'sk_test_p0fix1_us',
        ENV_STRIPE_US_WEBHOOK_SECRET: 'whsec_p0fix1_us',
        'CJ_AFFILIATE_KLOOK_ID': 'KLK-P0FIX1',
        'CJ_AFFILIATE_TRIPCOM_ID': 'TRIP-P0FIX1',
        'CJ_AFFILIATE_TRAVELPAYOUTS_MARKER': 'TP-P0FIX1',
    }
    env.update(extra)
    return env


class _StripeSpy:
    def __init__(self, env: dict[str, str], *, refund_status: str = 'succeeded', refund_currency_override: str | None = None, refund_http_status: int = 200, retrieve_status_override: str | None = None) -> None:
        self.env = env
        self.refund_status = refund_status
        self.refund_currency_override = refund_currency_override
        self.refund_http_status = refund_http_status
        self.retrieve_status_override = retrieve_status_override
        self.pi_requests: list[dict[str, str]] = []
        self.pi_retrievals: list[str] = []
        self.refund_requests: list[tuple[dict[str, str], str]] = []
        self._intents: dict[str, dict[str, object]] = {}
        self._refund_seq = 0
        self.last_pi_currency = 'usd'

    def client(self) -> StripeCheckoutClient:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == 'GET' and request.url.path.startswith('/v1/payment_intents/'):
                pi_id = request.url.path.rsplit('/', 1)[-1]
                self.pi_retrievals.append(pi_id)
                stored = self._intents.get(pi_id)
                if stored is None:
                    return httpx.Response(404, json={'error': {'message': 'not found'}})
                payload = dict(stored)
                if self.retrieve_status_override is not None:
                    payload['status'] = self.retrieve_status_override
                return httpx.Response(200, json=payload)
            form = {k: v[0] for k, v in parse_qs(request.content.decode('utf-8')).items()}
            if request.url.path == '/v1/payment_intents':
                self.pi_requests.append(form)
                self.last_pi_currency = form.get('currency', 'usd')
                pi_obj = {
                    'id': 'pi_p0fix1_001',
                    'client_secret': 'pi_p0fix1_001_secret',
                    'status': 'requires_payment_method',
                    'amount': int(form['amount']),
                    'currency': self.last_pi_currency,
                    'metadata': {'order_id': form.get('metadata[order_id]', '')},
                    'statement_descriptor_suffix': form.get('statement_descriptor_suffix', 'G2C HK'),
                }
                self._intents['pi_p0fix1_001'] = pi_obj
                return httpx.Response(200, json=pi_obj)
            if request.url.path == '/v1/refunds':
                idem = request.headers.get('Idempotency-Key', '')
                self.refund_requests.append((form, idem))
                if self.refund_http_status >= 400:
                    return httpx.Response(self.refund_http_status, json={'error': {'message': 'simulated failure'}})
                self._refund_seq += 1
                return httpx.Response(
                    200,
                    json={
                        'id': f're_p0fix1_{self._refund_seq:03d}',
                        'payment_intent': form.get('payment_intent', 'pi_p0fix1_001'),
                        'amount': int(form['amount']),
                        'currency': self.refund_currency_override or self.last_pi_currency,
                        'status': self.refund_status,
                    },
                )
            return httpx.Response(404)

        return StripeCheckoutClient(env=self.env, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _post_stripe_webhook(client: TestClient, env: dict[str, str], payload_dict: dict, *, entity: str = 'HK'):
    body = json.dumps(payload_dict).encode('utf-8')
    secret_key = ENV_STRIPE_HK_WEBHOOK_SECRET if entity == 'HK' else ENV_STRIPE_US_WEBHOOK_SECRET
    sig = build_stripe_signature_header(body, env[secret_key], NOW_TS)
    return client.post(f'/v1/commerce/webhooks/stripe/{entity}', content=body, headers={'Stripe-Signature': sig})


class TestP004StripeRetryNoSwallow(unittest.TestCase):
    """#A01 P0-04: payment_intent.payment_failed must keep order retryable in PAYMENT_PENDING."""

    def _setup(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())
        mock = MockEsimAdapter(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        return TestClient(create_commerce_app(services)), env, spy, repo, mock, ledger

    def test_failed_card_then_retry_card_succeeds_provisions_and_refunds(self):
        client, env, spy, repo, mock, ledger = self._setup()
        hdr = {'X-Test-User': 'alice'}

        create = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-retry-card-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(create.status_code, 201)
        order_id = create.json()['order_id']
        self.assertEqual(create.json()['fulfillment_status'], OrderStatus.PAYMENT_PENDING.value)

        # 1) First card attempt fails -> Stripe emits payment_intent.payment_failed.
        wh_fail = _post_stripe_webhook(client, env, {
            'id': 'evt_fail_1',
            'type': 'payment_intent.payment_failed',
            'data': {
                'object': {
                    'id': 'pi_p0fix1_001',
                    'amount': 1290,
                    'currency': 'usd',
                    'status': 'requires_payment_method',
                    'last_payment_error': {'code': 'insufficient_funds'},
                    'metadata': {'order_id': order_id, 'offer_id': 'mock-cn-7d-5gb-hk'},
                },
            },
        })
        self.assertEqual(wh_fail.status_code, 200)
        self.assertEqual(wh_fail.json()['status'], OrderStatus.PAYMENT_PENDING.value)

        after_fail = repo.get_order(order_id)
        self.assertEqual(after_fail.fulfillment_status, OrderStatus.PAYMENT_PENDING)
        self.assertEqual(after_fail.payment_status, PaymentStatus.PENDING)
        self.assertEqual(after_fail.entitlement_payload.get('payment_failed_attempts'), 1)
        self.assertEqual(after_fail.entitlement_payload.get('last_payment_error_code'), 'insufficient_funds')

        # 2) User switches card on same PaymentIntent -> Stripe emits payment_intent.succeeded.
        wh_ok = _post_stripe_webhook(client, env, {
            'id': 'evt_ok_after_fail',
            'type': 'payment_intent.succeeded',
            'data': {
                'object': {
                    'id': 'pi_p0fix1_001',
                    'amount_received': 1290,
                    'currency': 'usd',
                    'metadata': {'order_id': order_id, 'offer_id': 'mock-cn-7d-5gb-hk'},
                },
            },
        })
        self.assertEqual(wh_ok.status_code, 200)
        self.assertEqual(wh_ok.json()['status'], OrderStatus.CONFIRMED.value)
        self.assertTrue(wh_ok.json()['is_confirmed'])
        self.assertEqual(mock.provision_call_count, 1)

        # 3) Delayed out-of-order payment_failed MUST NOT downgrade confirmed order.
        wh_late_fail = _post_stripe_webhook(client, env, {
            'id': 'evt_late_fail',
            'type': 'payment_intent.payment_failed',
            'data': {
                'object': {
                    'id': 'pi_p0fix1_001',
                    'amount': 1290,
                    'currency': 'usd',
                    'metadata': {'order_id': order_id},
                },
            },
        })
        self.assertEqual(wh_late_fail.status_code, 200)
        self.assertEqual(repo.get_order(order_id).fulfillment_status, OrderStatus.CONFIRMED)

        # 4) Self-service refund MUST succeed (NOT permanent 409 order_not_paid) and hit Stripe /v1/refunds!
        ref = client.post(f'/v1/commerce/orders/{order_id}/refund', headers=hdr, json={'reason': 'trip changed'})
        self.assertEqual(ref.status_code, 200)
        self.assertEqual(ref.json()['fulfillment_status'], OrderStatus.REFUNDED.value)
        self.assertEqual(len(spy.refund_requests), 1)
        self.assertEqual(spy.refund_requests[0][0]['amount'], '1290')

    def test_payment_intent_canceled_closes_order_and_unexpected_succeeded_fails_closed_without_dedup(self):
        client, env, _spy, repo, mock, _ledger = self._setup()
        hdr = {'X-Test-User': 'alice'}

        # Order A: canceled on Stripe -> transitions PAYMENT_PENDING -> FAILED.
        c_a = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-cancel-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        oid_a = c_a.json()['order_id']
        wh_cancel = _post_stripe_webhook(client, env, {
            'id': 'evt_cancel_1',
            'type': 'payment_intent.canceled',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount': 1290, 'currency': 'usd', 'metadata': {'order_id': oid_a}}},
        })
        self.assertEqual(wh_cancel.status_code, 200)
        self.assertEqual(repo.get_order(oid_a).fulfillment_status, OrderStatus.FAILED)

        # If payment_intent.succeeded arrives on unpaid FAILED order -> MUST return 409 and NOT mark processed!
        wh_unpaid_fail = _post_stripe_webhook(client, env, {
            'id': 'evt_unexpected_on_failed',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid_a}}},
        })
        self.assertEqual(wh_unpaid_fail.status_code, 409)
        self.assertEqual(mock.provision_call_count, 0)

        # Order B: still QUOTED when payment_intent.succeeded races ahead -> 409 without dedup, then retry after PAYMENT_PENDING succeeds!
        order_b, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-quoted-race',
                user_id='alice',
                subject='alice',
                legal_entity='HK',
                mode='L3',
                mor_entity='G2C_HK',
                supplier_id='esim_access',
                product_type='esim',
                gross_amount_minor=1290,
                currency='USD',
                disclosure_snapshot={'actual_seller': 'G2C_HK'},
                entitlement_payload={'offer_id': 'mock-cn-7d-5gb-hk', 'payment_intent_id': 'pi_p0fix1_001'},
            ),
            now=NOW,
        )
        race_payload = {
            'id': 'evt_quoted_race_1',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': order_b.order_id}}},
        }
        r_early = _post_stripe_webhook(client, env, race_payload)
        self.assertEqual(r_early.status_code, 409)
        self.assertEqual(mock.provision_call_count, 0)

        # Now order transitions to PAYMENT_PENDING; Stripe retries the EXACT same event_id -> succeeds!
        repo.transition_order(order_b.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        r_retry = _post_stripe_webhook(client, env, race_payload)
        self.assertEqual(r_retry.status_code, 200)
        self.assertEqual(r_retry.json()['status'], OrderStatus.CONFIRMED.value)
        self.assertEqual(mock.provision_call_count, 1)


class TestP005Iso4217CurrencyPrecision(unittest.TestCase):
    """#A01 P0-05: ISO-4217 zero-decimal (x1), three-decimal (x1000), two-decimal (x100) across stack."""

    def test_decimal_to_minor_all_zero_three_and_two_decimal_currencies(self):
        zero_currencies = (
            'BIF', 'CLP', 'DJF', 'GNF', 'JPY', 'KMF', 'KRW', 'MGA',
            'PYG', 'RWF', 'UGX', 'VND', 'VUV', 'XAF', 'XOF', 'XPF',
        )
        for cur in zero_currencies:
            with self.subTest(currency=cur):
                self.assertEqual(decimal_to_minor(15000, currency=cur), 15000)
                self.assertEqual(decimal_to_minor('15000', currency=cur), 15000)
                self.assertEqual(decimal_to_minor(150000000, currency=cur, divisor=10000), 15000)

        three_currencies = ('BHD', 'IQD', 'JOD', 'KWD', 'LYD', 'OMR', 'TND')
        for cur in three_currencies:
            with self.subTest(currency=cur):
                self.assertEqual(decimal_to_minor('12.500', currency=cur), 12500)
                self.assertEqual(decimal_to_minor('1.234', currency=cur), 1234)
                self.assertEqual(decimal_to_minor(125000, currency=cur, divisor=10000), 12500)

        for cur in ('USD', 'CNY', 'HKD', 'EUR', 'GBP', 'SGD'):
            with self.subTest(currency=cur):
                self.assertEqual(decimal_to_minor('19.90', currency=cur), 1990)
                self.assertEqual(decimal_to_minor(159000, currency=cur, divisor=10000), 1590)

        # Missing currency must fail closed (TypeError) so no caller can default to *100.
        with self.assertRaises(TypeError):
            decimal_to_minor(15000)  # type: ignore[call-arg]

    def test_all_suppliers_and_stripe_preserve_jpy_krw_vnd_kwd_minor_units(self):
        # 1) eSIM Access JPY (15000 JPY reported in 1/10000 units = 150000000 -> price_minor=15000, NOT 1500000!)
        ea_env = {
            'CJ_ESIM_ACCESS_ACCESS_CODE': 'acc',
            'CJ_ESIM_ACCESS_SECRET_KEY': 'sec',
            'CJ_ESIM_ACCESS_BASE_URL': 'https://api.esimaccess.com/api/v1/open',
        }

        def ea_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                'success': True,
                'obj': {
                    'packageList': [{
                        'packageCode': 'EA-JPY-1',
                        'name': 'China 5GB 7 Days Roaming eSIM',
                        'volume': 5 * (1024 ** 3),
                        'duration': 7,
                        'price': 15000 * 10000,
                        'currencyCode': 'JPY',
                        'location': 'CN',
                        'ipExport': 'HK',
                    }],
                },
            })

        ea = EsimAccessAdapter(env=ea_env, http_client=httpx.Client(transport=httpx.MockTransport(ea_handler)), clock=lambda: NOW)
        ea_offers = ea.search_offers(days=7, data_gb_min=5.0, currency='JPY')
        self.assertEqual(ea_offers[0].price_minor, 15000)

        # 2) Airalo JPY & KWD
        air_env = {'CJ_AIRALO_CLIENT_ID': 'id', 'CJ_AIRALO_CLIENT_SECRET': 'sec', 'CJ_AIRALO_BASE_URL': 'https://partners-api.airalo.com'}

        def air_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == '/v2/token':
                return httpx.Response(200, json={'data': {'access_token': 'tok', 'expires_in': 3600}})
            return httpx.Response(200, json={
                'data': [{
                    'operators': [{
                        'title': 'China HK',
                        'packages': [
                            {'id': 'pkg-jpy', 'title': 'China 5GB', 'amount': 5120, 'day': 7, 'net_price': '15000', 'currency': 'JPY'},
                            {'id': 'pkg-kwd', 'title': 'China 5GB', 'amount': 5120, 'day': 7, 'net_price': '12.500', 'currency': 'KWD'},
                        ],
                    }],
                }],
            })

        air = AiraloAdapter(env=air_env, http_client=httpx.Client(transport=httpx.MockTransport(air_handler)), clock=lambda: NOW)
        self.assertEqual(air.search_offers(days=7, data_gb_min=5.0, currency='JPY')[0].price_minor, 15000)
        self.assertEqual(air.search_offers(days=7, data_gb_min=5.0, currency='KWD')[0].price_minor, 12500)

        # 3) Alphacomm KRW
        ac_env = {'CJ_ALPHACOMM_API_KEY': 'k', 'CJ_ALPHACOMM_BASE_URL': 'https://alphacomm.partner.invalid/v1'}
        ac = AlphacommAdapter(
            env=ac_env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={
                'offers': [{'id': 'ac-krw', 'name': 'China eSIM', 'data_gb': 5, 'days': 7, 'price': '25000', 'currency': 'KRW'}],
            }))),
            clock=lambda: NOW,
        )
        self.assertEqual(ac.search_offers(days=7, data_gb_min=5.0, currency='KRW')[0].price_minor, 25000)

        # 4) Nuitee LiteAPI JPY & BHD (search_rates + prebook + cancel_booking)
        lite_env = {
            'CJ_LITEAPI_API_KEY': 'lk',
            'CJ_LITEAPI_BASE_URL': 'https://api.liteapi.travel/v3.0',
            'CJ_LITEAPI_WEBHOOK_SECRET': 'lite-whsec-synth',
        }

        def lite_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith('/hotels/rates'):
                return httpx.Response(200, json={
                    'data': [{
                        'hotelId': 'h1',
                        'name': 'Tokyo Partner Hotel',
                        'roomTypes': [{
                            'rates': [{
                                'offerId': 'off-jpy-1',
                                'name': 'Queen Room',
                                'retailRate': {
                                    'total': [{'amount': 15000, 'currency': 'JPY'}],
                                    'taxesAndFees': [{'amount': 1500, 'currency': 'JPY', 'included': True}],
                                },
                            }],
                        }],
                    }],
                })
            if req.url.path.endswith('/prebook'):
                return httpx.Response(200, json={
                    'data': {
                        'prebookId': 'pb-jpy-1',
                        'usePaymentSdk': True,
                        'transactionId': 'tx-1',
                        'secretKey': 'sk-1',
                        'currency': 'JPY',
                        'price': 15000,
                    },
                })
            if '/bookings/' in req.url.path:
                return httpx.Response(200, json={'data': {'refundAmount': 15000, 'currency': 'JPY'}})
            return httpx.Response(404)

        lite = NuiteeLiteApiAdapter(env=lite_env, http_client=httpx.Client(transport=httpx.MockTransport(lite_handler)), clock=lambda: NOW)
        q = HotelSearchQuery(city='Shanghai', checkin=date(2027, 1, 10), checkout=date(2027, 1, 12), adults=2, currency='JPY')
        hotel_offers = lite.search_rates(q, session_id='s1', subject_id='u1')
        self.assertEqual(hotel_offers[0].net_amount_minor, 15000)
        self.assertEqual(hotel_offers[0].taxes_and_fees_minor, 1500)
        pb = lite.prebook(hotel_offers[0], client_request_id='pb-req-1')
        self.assertEqual(pb.gross_amount_minor, hotel_offers[0].gross_amount_minor)
        cancel = lite.cancel_booking('bk-jpy-1')
        self.assertEqual(cancel.refunded_amount_minor, 15000)
        self.assertEqual(cancel.currency, 'JPY')

        # 5) Transfer Mozio VND
        moz_env = {'CJ_MOZIO_API_KEY': 'mk', 'CJ_MOZIO_BASE_URL': 'https://api.mozio.com/v2'}
        moz = MozioAdapter(
            env=moz_env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={
                'offers': [{
                    'offer_id': 'tr-vnd-1',
                    'vehicle_class': 'Sedan',
                    'price': '350000',
                    'currency': 'VND',
                    'free_wait_minutes': 60,
                    'non_cn_contact_channel': {
                        'channel_type': 'whatsapp',
                        'instruction': 'Message dispatch desk via WhatsApp upon arrival',
                    },
                    'support_24x7_en': '24/7 EN',
                }],
            }))),
            clock=lambda: NOW,
        )
        tr_offers = moz.search_transfers(TransferSearchQuery(
            airport_code='PVG',
            dropoff_area='Bund',
            direction='airport_to_city',
            flight=FlightArrivalInfo(flight_number='MU501', arrival_date=date(2027, 1, 10), arrival_local_time='14:00'),
            passengers=2,
            luggage_pieces=2,
            currency='VND',
        ))
        self.assertEqual(tr_offers[0].price_minor, 350000)

        # 6) Stripe PaymentIntent carries exact minor units (15000 JPY, NOT 1500000!)
        spy = _StripeSpy(_env_all_on())
        pi_jpy = spy.client().create_payment_intent(
            legal_entity='HK',
            amount_minor=15000,
            currency='JPY',
            order_id='co_jpy_1',
            client_request_id='req-jpy-1',
            product_type='esim',
            supplier_id='esim_access',
        )
        self.assertEqual(pi_jpy.amount_minor, 15000)
        self.assertEqual(spy.pi_requests[-1]['amount'], '15000')
        self.assertEqual(spy.pi_requests[-1]['currency'], 'jpy')

        # 7) Expense receipt formatter handles 0-, 2-, and 3-decimal ISO-4217 currencies.
        self.assertEqual(format_minor_amount(15000, 'JPY'), 'JPY 15000')
        self.assertEqual(format_minor_amount(350000, 'VND'), 'VND 350000')
        self.assertEqual(format_minor_amount(1500, 'CLP'), 'CLP 1500')
        self.assertEqual(format_minor_amount(12500, 'KWD'), 'KWD 12.500')
        self.assertEqual(format_minor_amount(750, 'BHD'), 'BHD 0.750')
        self.assertEqual(format_minor_amount(1990, 'USD'), 'USD 19.90')


class TestP006StripeRefundDepositLockAndDisputes(unittest.TestCase):
    """#A01 P0-06: real Stripe /v1/refunds, redeemed deposit row-lock guard, dispute & refund webhooks, cumulative math."""

    def test_stripe_client_create_refund_and_fail_closed_guards(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        sc = spy.client()

        res = sc.create_refund(
            legal_entity='HK',
            payment_intent_id='pi_p0fix1_001',
            amount_minor=1290,
            currency='USD',
            order_id='co_' + '1' * 32,
            idempotency_key='refund:co_1:1',
            reason='requested_by_customer',
        )
        self.assertEqual(res.refund_id, 're_p0fix1_001')
        self.assertEqual(res.status, 'succeeded')
        self.assertEqual(res.amount_minor, 1290)
        self.assertEqual(res.currency, 'USD')
        self.assertEqual(spy.refund_requests[0][1], 'refund:co_1:1')
        self.assertEqual(spy.refund_requests[0][0]['payment_intent'], 'pi_p0fix1_001')
        self.assertEqual(spy.refund_requests[0][0]['amount'], '1290')

        # Fail-closed: missing secret key, CN_GZ entity, Apple IAP, currency mismatch, HTTP 500.
        with self.assertRaises(PaymentNotConfiguredError):
            StripeCheckoutClient(env={}).create_refund(
                legal_entity='HK', payment_intent_id='pi_1', amount_minor=100, currency='USD',
                order_id='co_1', idempotency_key='k1',
            )
        with self.assertRaises(PaymentPolicyError):
            sc.create_refund(
                legal_entity='CN_GZ', payment_intent_id='pi_1', amount_minor=100, currency='CNY',
                order_id='co_1', idempotency_key='k2',
            )
        with self.assertRaises(PaymentPolicyError):
            sc.create_refund(
                legal_entity='HK', payment_intent_id='pi_1', amount_minor=100, currency='USD',
                order_id='co_1', idempotency_key='k3', payment_channel='apple_iap',
            )
        bad_cur_spy = _StripeSpy(env, refund_currency_override='eur')
        with self.assertRaises(RuntimeError):
            bad_cur_spy.client().create_refund(
                legal_entity='HK', payment_intent_id='pi_1', amount_minor=100, currency='USD',
                order_id='co_1', idempotency_key='k4',
            )
        err_spy = _StripeSpy(env, refund_http_status=500)
        with self.assertRaises(RuntimeError):
            err_spy.client().create_refund(
                legal_entity='HK', payment_intent_id='pi_1', amount_minor=100, currency='USD',
                order_id='co_1', idempotency_key='k5',
            )

    def test_refund_cumulative_partials_currency_mismatch_zero_cancel_and_no_supplier_order_id(self):
        class _CustomMock(MockEsimAdapter):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.next_res: EsimRefundResult | None = None

            def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
                assert self.next_res is not None
                return self.next_res

        def _make_confirmed(req_id: str, *, with_supplier_order: bool = True, refund_status: str = 'succeeded'):
            env = _env_all_on()
            spy = _StripeSpy(env, refund_status=refund_status)
            repo = InMemoryOrderRepository()
            ledger = LedgerService(InMemoryLedgerStore())
            mock = _CustomMock(sandbox_enabled=True, clock=lambda: NOW)

            def auth(request):
                u = request.headers.get('X-Test-User')
                return CallerIdentity(user_id=u, subject=u) if u else None

            services = CommerceServices(
                order_repo=repo,
                ledger_service=ledger,
                esim_adapters={'esim_access': mock},
                stripe_client=spy.client(),
                env_provider=lambda: env,
                auth_verifier=auth,
                clock=lambda: NOW,
                webhook_clock_ts=lambda: NOW_TS,
                sandbox_mode=True,
            )
            client = TestClient(create_commerce_app(services))
            hdr = {'X-Test-User': 'alice'}
            oid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
                'client_request_id': req_id,
                'offer_id': 'mock-cn-7d-5gb-hk',
                'device_compatibility_acknowledged': True,
            }).json()['order_id']
            ledger.record_commission_entry(
                order_id=oid, contract_version='v1', eligible_base_minor=1290, currency='USD',
                expected_commission_minor=200, confirmed_commission_minor=200, status='payable', now=NOW,
            )
            if with_supplier_order:
                _post_stripe_webhook(client, env, {
                    'id': f'evt_{req_id}',
                    'type': 'payment_intent.succeeded',
                    'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid}}},
                })
            else:
                # Paid on Stripe, failed provisioning before supplier_order_id created.
                repo.transition_order(oid, OrderStatus.PAID, now=NOW)
                repo.attempt_booking(oid, now=NOW)
                repo.transition_order(oid, OrderStatus.FAILED, now=NOW)
            return client, hdr, oid, env, spy, repo, mock, ledger

        # 1) Cumulative cash partial refunds: 500 + 400 = 900 (supplier confirmed once on 1st refund; explicit 2nd partial + over-refund guard).
        client, hdr, oid, _, spy, repo, mock, ledger = _make_confirmed('req-cum-partial')
        mock.next_res = EsimRefundResult('esim_access', 's1', 'refunded', 500, 'USD', credit_type='cash')
        r1 = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['fulfillment_status'], 'PARTIALLY_REFUNDED')
        self.assertEqual(r1.json()['entitlement_payload']['total_refunded_minor'], 500)
        self.assertTrue(r1.json()['entitlement_payload']['payment_rail_refund_verified'])
        self.assertTrue(r1.json()['entitlement_payload']['supplier_refund_confirmed'])

        # 2nd partial refund for explicit 400 (skips re-calling upstream cancel_or_refund).
        r2 = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr, json={'amount_minor': 400})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['fulfillment_status'], 'PARTIALLY_REFUNDED')
        self.assertEqual(r2.json()['entitlement_payload']['total_refunded_minor'], 900)

        # Over-refund attempt (900 + 500 > 1290) MUST fail closed (409 refund_amount_exceeds_remaining), NOT call Stripe a 3rd time!
        r_over = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr, json={'amount_minor': 500})
        self.assertEqual(r_over.status_code, 409)
        self.assertEqual(r_over.json()['detail'], 'refund_amount_exceeds_remaining')
        self.assertEqual(len(spy.refund_requests), 2)

        # Verify commissions after 500 + 400 = 900: target = 200 * 900 // 1290 = 139 reversed!
        rows = ledger.list_order_commissions(oid)
        reversed_total = sum(-(r.confirmed_commission_minor or 0) for r in rows if r.status == 'reversed')
        self.assertEqual(reversed_total, (200 * 900) // 1290)

        # 2) Supplier currency mismatch MUST fail closed (502) and NOT call Stripe!
        c2, h2, o2, _, spy2, _, mock2, l2 = _make_confirmed('req-cur-mismatch')
        mock2.next_res = EsimRefundResult('esim_access', 's2', 'refunded', 1290, 'EUR')
        rm = c2.post(f'/v1/commerce/orders/{o2}/refund', headers=h2)
        self.assertEqual(rm.status_code, 502)
        self.assertEqual(len(spy2.refund_requests), 0)
        self.assertEqual(len(l2.list_order_commissions(o2)), 1)

        # 3) C04: CONFIRMED order with supplier cancelled+0 MUST hold at 202 REFUNDING (NOT falsely mark REFUNDED),
        #    while explicit approved customer refund amount DOES call Stripe /v1/refunds and verifies receipt!
        c3, h3, o3, _, spy3, repo3, mock3, l3 = _make_confirmed('req-zero-cancel')
        mock3.next_res = EsimRefundResult('esim_access', 's3', 'cancelled', 0, 'USD')
        rc_hold = c3.post(f'/v1/commerce/orders/{o3}/refund', headers=h3)
        self.assertEqual(rc_hold.status_code, 202)
        self.assertEqual(rc_hold.json()['fulfillment_status'], 'REFUNDING')
        self.assertEqual(len(spy3.refund_requests), 0)
        self.assertEqual(len(l3.list_order_commissions(o3)), 1)

        c3b, h3b, o3b, _, spy3b, _, mock3b, l3b = _make_confirmed('req-zero-cancel-explicit')
        mock3b.next_res = EsimRefundResult('esim_access', 's3b', 'cancelled', 0, 'USD')
        rc = c3b.post(f'/v1/commerce/orders/{o3b}/refund', headers=h3b, json={'amount_minor': 1290})
        self.assertEqual(rc.status_code, 200)
        self.assertEqual(rc.json()['fulfillment_status'], 'REFUNDED')
        self.assertEqual(rc.json()['entitlement_payload']['supplier_refunded_amount_minor'], 0)
        self.assertEqual(rc.json()['entitlement_payload']['total_refunded_minor'], 1290)
        self.assertTrue(rc.json()['entitlement_payload']['payment_rail_refund_verified'])
        self.assertEqual(len(spy3b.refund_requests), 1)
        self.assertEqual(spy3b.refund_requests[0][0]['amount'], '1290')
        self.assertEqual(sum(r.confirmed_commission_minor or 0 for r in l3b.list_order_commissions(o3b)), 0)

        # 4) Paid L3 order that failed provisioning (supplier_order_id=None) STILL calls Stripe /v1/refunds!
        c4, h4, o4, _, spy4, _, _, l4 = _make_confirmed('req-no-sup-id', with_supplier_order=False)
        r4 = c4.post(f'/v1/commerce/orders/{o4}/refund', headers=h4)
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(r4.json()['fulfillment_status'], 'REFUNDED')
        self.assertEqual(len(spy4.refund_requests), 1)
        self.assertEqual(spy4.refund_requests[0][0]['amount'], '1290')
        self.assertEqual(sum(r.confirmed_commission_minor or 0 for r in l4.list_order_commissions(o4)), 0)

        # 5) Pending Stripe refund keeps order in REFUNDING (202), then charge.refunded webhook finalizes REFUNDED!
        c5, h5, o5, env5, spy5, repo5, mock5, l5 = _make_confirmed('req-stripe-pending', refund_status='pending')
        mock5.next_res = EsimRefundResult('esim_access', 's5', 'refunded', 1290, 'USD')
        r5 = c5.post(f'/v1/commerce/orders/{o5}/refund', headers=h5)
        self.assertEqual(r5.status_code, 202)
        self.assertEqual(repo5.get_order(o5).fulfillment_status, OrderStatus.REFUNDING)
        wh_ref = _post_stripe_webhook(c5, env5, {
            'id': 'evt_chg_ref_1',
            'type': 'charge.refunded',
            'data': {
                'object': {
                    'id': 'ch_p0fix1_001',
                    'payment_intent': 'pi_p0fix1_001',
                    'amount': 1290,
                    'amount_refunded': 1290,
                    'refunded': True,
                    'currency': 'usd',
                    'metadata': {'order_id': o5},
                },
            },
        })
        self.assertEqual(wh_ref.status_code, 200)
        self.assertEqual(repo5.get_order(o5).fulfillment_status, OrderStatus.REFUNDED)
        self.assertEqual(sum(r.confirmed_commission_minor or 0 for r in l5.list_order_commissions(o5)), 0)

    def test_redeemed_experience_deposit_blocks_refund_and_freezes_dispute(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        deposit_repo = InMemoryExperienceDepositRepository()
        ledger = LedgerService(InMemoryLedgerStore())

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            experience_deposit_repo=deposit_repo,
            ledger_service=ledger,
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-exp-dep-1',
                user_id='alice',
                subject='alice',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='local_direct',
                product_type='voucher',
                gross_amount_minor=5000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor'},
                entitlement_payload={'experience_type': 'tailor_24h'},
            ),
            now=NOW,
        )
        repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(order.order_id, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.CONFIRMED, supplier_order_id='DEP-1', now=NOW)

        issued = issue_experience_deposit(
            order_id=order.order_id,
            user_id='alice',
            experience_type='tailor_24h',
            merchant_id='mch_gz_tailor',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='123456',
            now=NOW,
        )
        redeemed_rec, _ = redeem_experience_deposit(
            issued.record,
            voucher_code='123456',
            merchant_id='mch_gz_tailor',
            merchant_ref='pos-1',
            now=NOW + timedelta(minutes=10),
        )
        deposit_repo.save(redeemed_rec)

        # Traveler attempts full refund AFTER merchant already redeemed -> MUST be blocked (409) & frozen!
        resp = client.post(f'/v1/commerce/orders/{order.order_id}/refund', headers=hdr, json={'reason': 'want refund'})
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()['detail'], 'voucher_already_redeemed_dispute_frozen')
        self.assertEqual(repo.get_order(order.order_id).fulfillment_status, OrderStatus.CONFIRMED)
        self.assertTrue(repo.get_order(order.order_id).entitlement_payload.get('refund_dispute_frozen'))
        frozen_dep = deposit_repo.get_by_order_id(order.order_id)
        self.assertEqual(frozen_dep.voucher_status, 'refund_dispute_frozen')
        self.assertTrue(frozen_dep.refund_conflict_frozen)
        self.assertEqual(len(spy.refund_requests), 0)

        # Conversely, redeeming a voucher whose order is already REFUNDED must be rejected & frozen!
        order2, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-exp-dep-2',
                user_id='alice',
                subject='alice',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='local_direct',
                product_type='voucher',
                gross_amount_minor=5000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor'},
                entitlement_payload={'experience_type': 'tailor_24h'},
            ),
            now=NOW,
        )
        repo.transition_order(order2.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order2.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(order2.order_id, now=NOW)
        repo.transition_order(order2.order_id, OrderStatus.CONFIRMED, supplier_order_id='DEP-2', now=NOW)
        issued2 = issue_experience_deposit(
            order_id=order2.order_id,
            user_id='alice',
            experience_type='tailor_24h',
            merchant_id='mch_gz_tailor',
            city='Guangzhou',
            total_amount_minor=50000,
            deposit_amount_minor=5000,
            currency='CNY',
            voucher_code='654321',
            now=NOW,
        )
        deposit_repo.save(issued2.record)
        repo.transition_order(order2.order_id, OrderStatus.REFUNDING, now=NOW)
        repo.transition_order(order2.order_id, OrderStatus.REFUNDED, now=NOW)
        with self.assertRaises(VoucherConflictFrozenError):
            deposit_repo.redeem_with_order_lock(
                order_repo=repo,
                order_id=order2.order_id,
                voucher_code='654321',
                merchant_id='mch_gz_tailor',
                merchant_ref='pos-2',
                now=NOW + timedelta(minutes=20),
            )
        self.assertEqual(deposit_repo.get_by_order_id(order2.order_id).voucher_status, 'refund_dispute_frozen')

    def test_charge_dispute_created_webhook_freezes_order_and_blocks_duplicate_refund(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())
        mock = MockEsimAdapter(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        oid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-dispute-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        _post_stripe_webhook(client, env, {
            'id': 'evt_disp_paid',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid}}},
        })

        # Currency mismatch on dispute webhook rejected (400).
        bad_cur = _post_stripe_webhook(client, env, {
            'id': 'evt_disp_bad_cur',
            'type': 'charge.dispute.created',
            'data': {'object': {
                'id': 'dp_p0fix1_bad',
                'charge': 'ch_p0fix1_1',
                'payment_intent': 'pi_p0fix1_001',
                'amount': 1290,
                'currency': 'eur',
                'reason': 'fraudulent',
                'status': 'needs_response',
            }},
        })
        self.assertEqual(bad_cur.status_code, 400)

        # Valid charge.dispute.created (resolved via payment_intent_id fallback even without metadata.order_id!).
        ok_disp = _post_stripe_webhook(client, env, {
            'id': 'evt_disp_1',
            'type': 'charge.dispute.created',
            'data': {'object': {
                'id': 'dp_p0fix1_001',
                'charge': 'ch_p0fix1_1',
                'payment_intent': 'pi_p0fix1_001',
                'amount': 1290,
                'currency': 'usd',
                'reason': 'product_not_received',
                'status': 'needs_response',
            }},
        })
        self.assertEqual(ok_disp.status_code, 200)
        self.assertEqual(ok_disp.json()['status'], 'dispute_frozen')
        self.assertTrue(ok_disp.json()['dispute_frozen'])
        self.assertTrue(repo.get_order(oid).entitlement_payload.get('dispute_frozen'))
        self.assertEqual(repo.get_order(oid).entitlement_payload.get('dispute_id'), 'dp_p0fix1_001')

        # Subsequent automated refund MUST be blocked (409 order_dispute_frozen) — no double-refund!
        ref_blocked = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr)
        self.assertEqual(ref_blocked.status_code, 409)
        self.assertEqual(ref_blocked.json()['detail'], 'order_dispute_frozen')
        self.assertEqual(len(spy.refund_requests), 0)


class TestP110OfficialOnlyTenVenuesAndHardening(unittest.TestCase):
    """#A01 P1-10: all 10 officialOnly venues, SSOT alias merge, Traditional/8-lang/ZW/paren hardening, harness fix."""

    EXPECTED_10 = frozenset((
        'beijing.palace-museum',
        'beijing.national-museum',
        'beijing.mao-mausoleum',
        'beijing.tiananmen-rostrum',
        'beijing.tiananmen-square',
        'beijing.prince-gong-mansion',
        'xian.shaanxi-history-museum',
        'xian.beilin-museum',
        'chengdu.museum',
        'shanghai.museum-east',
    ))

    def test_all_10_venues_in_static_fallback_and_merged_ssot(self):
        self.assertTrue(self.EXPECTED_10.issubset(OFFICIAL_ONLY_IDS))
        self.assertEqual(len(OFFICIAL_ONLY_IDS), 42)
        static_ids = frozenset(r.venue_id for r in affiliate_links._STATIC_OFFICIAL_ONLY_RULES)
        self.assertEqual(len(static_ids), 42)
        self.assertTrue(self.EXPECTED_10.issubset(static_ids))
        self.assertEqual(static_ids, OFFICIAL_ONLY_IDS)

    def test_prelaunch_p0_3_static_30_venues_8lang_degraded_ssot_and_drift_guard(self):
        """Audit #5 / §4.2: Static fallback covers all 30/30 ADR-0018 venues x 8 languages with zero cj_fact drift."""
        from pathlib import Path
        from unittest import mock
        from urllib.parse import quote

        ssot_path = Path(__file__).resolve().parents[3] / 'knowledge' / 'attractions' / 'booking-rules.v1.json'
        doc = json.loads(ssot_path.read_text(encoding='utf-8'))
        ssot_exclusive = [
            r for r in doc['rules']
            if r.get('partner_links') is False or r.get('official_only') is True
        ]
        ssot_ids = frozenset(r['id'] for r in ssot_exclusive)
        self.assertEqual(len(ssot_ids), 42)

        # 1. Strict SSOT drift guard: static fallback IDs & official URLs must match booking-rules.v1.json 42/42.
        static_by_id = {r.venue_id: r for r in affiliate_links._STATIC_OFFICIAL_ONLY_RULES}
        self.assertEqual(len(affiliate_links._STATIC_OFFICIAL_ONLY_RULES), 42)
        self.assertEqual(frozenset(static_by_id), ssot_ids)
        for ssot_rule in ssot_exclusive:
            vid = ssot_rule['id']
            static_rule = static_by_id[vid]
            expected_url = ssot_rule['official_channel']['url']
            self.assertEqual(static_rule.official_url, expected_url, msg=f'URL drift for {vid}')
            self.assertTrue(static_rule.official_url.startswith('https://'), msg=vid)
            self.assertTrue(
                static_rule.official_hosts.isdisjoint(affiliate_links._GENERIC_GOV_HOSTS),
                msg=f'Generic host leaked in static rule {vid}: {static_rule.official_hosts & affiliate_links._GENERIC_GOV_HOSTS}',
            )

        # 2. Simulate complete cj_fact runtime unavailability -> degraded loader MUST still yield all 42/42 rules.
        with mock.patch('cj_fact.attraction.load_rules', side_effect=ImportError('simulated cj_fact unavailable')):
            degraded_rules = affiliate_links._load_official_only_rules()
        self.assertEqual(len(degraded_rules), 42)
        self.assertEqual(frozenset(r.venue_id for r in degraded_rules), ssot_ids)

        # 3. Complete 30 venues x 8 languages (en/zh/fr/ja/ru/es/ko/de) matrix verified under degraded static mode.
        matrix_30x8: dict[str, dict[str, str]] = {
            'beijing.palace-museum': {
                'en': 'The Palace Museum', 'zh': '故宫博物院', 'fr': 'Cité interdite', 'ja': '故宮博物院',
                'ru': 'Запретный город', 'es': 'Ciudad Prohibida', 'ko': '자금성', 'de': 'Verbotene Stadt',
            },
            'beijing.national-museum': {
                'en': 'National Museum of China', 'zh': '中国国家博物馆', 'fr': 'Musée national de Chine', 'ja': '中国国家博物館',
                'ru': 'Национальный музей Китая', 'es': 'Museo Nacional de China', 'ko': '중국국가박물관', 'de': 'Chinesisches Nationalmuseum',
            },
            'beijing.mao-mausoleum': {
                'en': 'Chairman Mao Memorial Hall', 'zh': '毛主席纪念堂', 'fr': 'Mausolée de Mao Zedong', 'ja': '毛主席記念堂',
                'ru': 'Мавзолей Мао Цзэдуна', 'es': 'Mausoleo de Mao Zedong', 'ko': '마오쩌둥 기념당', 'de': 'Mausoleum Mao Zedongs',
            },
            'beijing.tiananmen-rostrum': {
                'en': "Tian'anmen Rostrum", 'zh': '天安门城楼', 'fr': "Tribune de Tian'anmen", 'ja': '天安門城楼',
                'ru': 'Трибуна Тяньаньмэнь', 'es': 'Tribuna de Tiananmen', 'ko': '천안문 성루', 'de': 'Tiananmen-Tor',
            },
            'beijing.tiananmen-square': {
                'en': "Tian'anmen Square", 'zh': '天安门广场', 'fr': "Place Tian'anmen", 'ja': '天安門広場',
                'ru': 'Площадь Тяньаньмэнь', 'es': 'Plaza de Tiananmen', 'ko': '천안문 광장', 'de': 'Platz des Himmlischen Friedens',
            },
            'beijing.prince-gong-mansion': {
                'en': "Prince Gong's Mansion", 'zh': '恭王府博物馆', 'fr': 'Résidence du Prince Gong', 'ja': '恭王府博物館',
                'ru': 'Дворец князя Гуна', 'es': 'Mansión del Príncipe Gong', 'ko': '공왕부 박물관', 'de': 'Residenz des Prinzen Gong',
            },
            'xian.shaanxi-history-museum': {
                'en': 'Shaanxi History Museum', 'zh': '陕西历史博物馆', 'fr': "Musée d'histoire du Shaanxi", 'ja': '陝西歴史博物館',
                'ru': 'Исторический музей Шэньси', 'es': 'Museo de Historia de Shaanxi', 'ko': '산시역사박물관', 'de': 'Geschichtsmuseum Shaanxi',
            },
            'xian.beilin-museum': {
                'en': "Xi'an Beilin Museum", 'zh': '西安碑林博物馆', 'fr': 'Musée de la forêt de stèles', 'ja': '西安碑林博物館',
                'ru': 'Музей Бэйлинь', 'es': 'Museo del Bosque de Estelas', 'ko': '시안 비림박물관', 'de': 'Stelenwald-Museum',
            },
            'chengdu.museum': {
                'en': 'Chengdu Museum', 'zh': '成都博物馆', 'fr': 'Musée de Chengdu', 'ja': '成都博物館',
                'ru': 'Музей Чэнду', 'es': 'Museo de Chengdu', 'ko': '청두박물관', 'de': 'Chengdu-Museum',
            },
            'shanghai.museum-east': {
                'en': 'Shanghai Museum East', 'zh': '上海博物馆东馆', 'fr': 'Musée de Shanghai Est', 'ja': '上海博物館東館',
                'ru': 'Шанхайский музей Восточный корпус', 'es': 'Museo de Shanghai Este', 'ko': '상하이박물관 동관', 'de': 'Shanghai-Museum Ost',
            },
            'suzhou.suzhou-museum-main': {
                'en': 'Suzhou Museum (Main Branch)', 'zh': '苏州博物馆本馆', 'fr': 'Musée de Suzhou', 'ja': '蘇州博物館本館',
                'ru': 'Музей Сучжоу', 'es': 'Museo de Suzhou', 'ko': '쑤저우박물관 본관', 'de': 'Suzhou-Museum Hauptgebäude',
            },
            'deyang.sanxingdui-museum': {
                'en': 'Sanxingdui Museum', 'zh': '三星堆博物馆', 'fr': 'Musée de Sanxingdui', 'ja': '三星堆博物館',
                'ru': 'Музей Саньсиндуй', 'es': 'Museo de Sanxingdui', 'ko': '삼성퇴박물관', 'de': 'Sanxingdui-Museum',
            },
            'nanjing.nanjing-museum': {
                'en': 'Nanjing Museum', 'zh': '南京博物院', 'fr': 'Musée de Nanjing', 'ja': '南京博物院',
                'ru': 'Нанкинский музей', 'es': 'Museo de Nanjing', 'ko': '난징박물원', 'de': 'Nanjing-Museum',
            },
            'nanjing.sun-yat-sen-mausoleum': {
                'en': 'Sun Yat-sen Mausoleum', 'zh': '南京中山陵', 'fr': 'Mausolée de Sun Yat-sen', 'ja': '孫文陵',
                'ru': 'Мавзолей Сунь Ятсена', 'es': 'Mausoleo de Sun Yat-sen', 'ko': '난징 중산릉', 'de': 'Sun-Yat-sen-Mausoleum',
            },
            'nanjing.nanjing-massacre-memorial': {
                'en': 'Nanjing Massacre Memorial', 'zh': '侵华日军南京大屠杀遇难同胞纪念馆', 'fr': 'Mémorial du massacre de Nankin', 'ja': '南京大虐殺記念館',
                'ru': 'Мемориал жертвам Нанкинской резни', 'es': 'Memorial de la Masacre de Nankín', 'ko': '난징대학살기념관', 'de': 'Gedenkstätte des Massakers von Nanjing',
            },
            'xiamen.gulangyu-ferry': {
                'en': 'Gulangyu Ferry', 'zh': '鼓浪屿船票', 'fr': 'Ferry de Gulangyu', 'ja': 'コロンス島フェリー',
                'ru': 'Паром на Гуланъюй', 'es': 'Ferry de Gulangyu', 'ko': '구랑위 페리', 'de': 'Gulangyu-Fähre',
            },
            'xiamen.xiamen-university': {
                'en': 'Xiamen University (Siming Campus)', 'zh': '厦门大学思明校区', 'fr': 'Université de Xiamen', 'ja': 'アモイ大学',
                'ru': 'Сямыньский университет', 'es': 'Universidad de Xiamen', 'ko': '샤먼대학교', 'de': 'Universität Xiamen',
            },
            'hangzhou.lingyin-feilaifeng': {
                'en': 'Lingyin Temple', 'zh': '灵隐寺', 'fr': 'Temple Lingyin', 'ja': '霊隠寺',
                'ru': 'Храм Линьинь', 'es': 'Templo Lingyin', 'ko': '영은사', 'de': 'Lingyin-Tempel',
            },
            'hangzhou.liangzhu-archaeological-ruins': {
                'en': 'Liangzhu Ruins', 'zh': '良渚古城遗址公园', 'fr': 'Ruines archéologiques de Liangzhu', 'ja': '良渚古城遺跡公園',
                'ru': 'Археологические руины Лянчжу', 'es': 'Ruinas arqueológicas de Liangzhu', 'ko': '량주 고성 유적 공원', 'de': 'Archäologische Ruinen von Liangzhu',
            },
            'hangzhou.zhejiang-provincial-museum': {
                'en': 'Zhejiang Provincial Museum', 'zh': '浙江省博物馆之江馆区', 'fr': 'Musée provincial du Zhejiang', 'ja': '浙江省博物館',
                'ru': 'Музей провинции Чжэцзян', 'es': 'Museo Provincial de Zhejiang', 'ko': '저장성박물관', 'de': 'Provinzmuseum Zhejiang',
            },
            'wuhan.hubei-provincial-museum': {
                'en': 'Hubei Provincial Museum', 'zh': '湖北省博物馆', 'fr': 'Musée provincial du Hubei', 'ja': '湖北省博物館',
                'ru': 'Музей провинции Хубэй', 'es': 'Museo Provincial de Hubei', 'ko': '후베이성박물관', 'de': 'Provinzmuseum Hubei',
            },
            'changsha.hunan-museum': {
                'en': 'Hunan Museum', 'zh': '湖南博物院', 'fr': 'Musée du Hunan', 'ja': '湖南博物院',
                'ru': 'Музей Хунань', 'es': 'Museo de Hunan', 'ko': '후난박물원', 'de': 'Hunan-Museum',
            },
            'dunhuang.mogao-caves': {
                'en': 'Mogao Caves', 'zh': '敦煌莫高窟', 'fr': 'Grottes de Mogao', 'ja': '敦煌莫高窟',
                'ru': 'Пещеры Могао', 'es': 'Cuevas de Mogao', 'ko': '막고굴', 'de': 'Mogao-Grotten',
            },
            'lhasa.potala-palace': {
                'en': 'Potala Palace', 'zh': '拉萨布达拉宫', 'fr': 'Palais du Potala', 'ja': 'ポタラ宮',
                'ru': 'Дворец Потала', 'es': 'Palacio de Potala', 'ko': '포탈라궁', 'de': 'Potala-Palast',
            },
            'beijing.lama-temple': {
                'en': 'Lama Temple (Yonghegong)', 'zh': '北京雍和宫', 'fr': 'Temple des Lamas', 'ja': '雍和宮',
                'ru': 'Храм Юнхэгун', 'es': 'Templo del Lama', 'ko': '용화궁', 'de': 'Lamatempel',
            },
            'shanghai.astronomy-museum': {
                'en': 'Shanghai Astronomy Museum', 'zh': '上海天文馆', 'fr': "Musée d'astronomie de Shanghai", 'ja': '上海プラネタリウム',
                'ru': 'Шанхайский музей астрономии', 'es': 'Museo de Astronomía de Shanghai', 'ko': '상하이천문관', 'de': 'Astronomiemuseum Shanghai',
            },
            'guangzhou.guangdong-museum': {
                'en': 'Guangdong Museum', 'zh': '广东省博物馆', 'fr': 'Musée provincial du Guangdong', 'ja': '広東省博物館',
                'ru': 'Музей провинции Гуандун', 'es': 'Museo Provincial de Guangdong', 'ko': '광둥성박물관', 'de': 'Provinzmuseum Guangdong',
            },
            'zhengzhou.henan-museum': {
                'en': 'Henan Museum', 'zh': '河南博物院', 'fr': 'Musée du Henan', 'ja': '河南博物院',
                'ru': 'Музей Хэнань', 'es': 'Museo de Henan', 'ko': '허난박물원', 'de': 'Henan-Museum',
            },
            'lijiang.jade-dragon-snow-mountain-cableway': {
                'en': 'Yulong Snow Mountain Cableway', 'zh': '丽江玉龙雪山冰川公园大索道', 'fr': 'Téléphérique de la montagne enneigée du Dragon de Jade', 'ja': '玉龍雪山氷河公園ロープウェイ',
                'ru': 'Канатная дорога Снежной горы Нефритового Дракона', 'es': 'Teleférico de la Montaña Nevada del Dragón de Jade', 'ko': '옥룡설산 빙하공원 케이블카', 'de': 'Seilbahn Jadedrachen-Schneeberg',
            },
            'chongqing.three-gorges-museum': {
                'en': 'Three Gorges Museum', 'zh': '重庆中国三峡博物馆', 'fr': 'Musée des Trois Gorges', 'ja': '重慶中国三峡博物館',
                'ru': 'Музей трёх ущелий', 'es': 'Museo de las Tres Gargantas', 'ko': '충칭 삼협박물관', 'de': 'Drei-Schluchten-Museum',
            },
            'guangzhou.nanyue-king-museum': {
                'en': 'Nanyue King Museum', 'zh': '南越王博物院', 'fr': 'Musée du roi de Nanyue', 'ja': '南越王博物館',
                'ru': 'Музей царя Наньюэ', 'es': 'Museo del Rey de Nanyue', 'ko': '남월왕박물원', 'de': 'Nanyue-König-Museum',
            },
            'guangzhou.chen-clan-ancestral-hall': {
                'en': 'Chen Clan Ancestral Hall', 'zh': '陈家祠', 'fr': 'Temple des ancêtres de la famille Chen', 'ja': '陳家祠',
                'ru': 'Храм предков клана Чэнь', 'es': 'Templo Ancestral del Clan Chen', 'ko': '진가사', 'de': 'Ahnenhalle des Chen-Clans',
            },
            'shenzhen.shenzhen-museum': {
                'en': 'Shenzhen Museum', 'zh': '深圳博物馆', 'fr': 'Musée de Shenzhen', 'ja': '深セン博物館',
                'ru': 'Музей Шэньчжэня', 'es': 'Museo de Shenzhen', 'ko': '선전박물관', 'de': 'Shenzhen-Museum',
            },
            'shenzhen.mocape': {
                'en': 'MOCAPE', 'zh': '深圳市当代艺术与城市规划馆', 'fr': 'Musée art contemporain Shenzhen', 'ja': '深セン現代美術館',
                'ru': 'Музей современного искусства Шэньчжэня', 'es': 'Museo de Arte Contemporáneo de Shenzhen', 'ko': '선전 현대미술관', 'de': 'Museum für Zeitgenössische Kunst Shenzhen',
            },
            'chengdu.sichuan-museum': {
                'en': 'Sichuan Museum', 'zh': '四川博物院', 'fr': 'Musée du Sichuan', 'ja': '四川博物館',
                'ru': 'Музей Сычуани', 'es': 'Museo de Sichuan', 'ko': '쓰촨박물원', 'de': 'Sichuan-Museum',
            },
            'hangzhou.china-national-silk-museum': {
                'en': 'China National Silk Museum', 'zh': '中国丝绸博物馆', 'fr': 'Musée national de la soie de Chine', 'ja': '中国シルク博物館',
                'ru': 'Национальный музей шелка Китая', 'es': 'Museo Nacional de la Seda de China', 'ko': '중국실크박물관', 'de': 'Chinesisches Seidenmuseum',
            },
            'guilin.elephant-trunk-hill': {
                'en': 'Elephant Trunk Hill', 'zh': '象鼻山', 'fr': 'Colline de la trompe d elephant', 'ja': '象鼻山公園',
                'ru': 'Холм Слоновий хобот', 'es': 'Colina Trompa de Elefante', 'ko': '상비산', 'de': 'Elefantenrüsselhügel',
            },
            'harbin.unit-731-museum': {
                'en': 'Unit 731 Museum', 'zh': '侵华日军第七三一部队罪证陈列馆', 'fr': 'Musée Unité 731', 'ja': '731部隊罪証陳列館',
                'ru': 'Музей отряда 731', 'es': 'Museo Unidad 731', 'ko': '731부대 죄증진열관', 'de': 'Einheit-731-Museum',
            },
            'macau.grand-prix-museum': {
                'en': 'Macao Grand Prix Museum', 'zh': '澳门大赛车博物馆', 'fr': 'Musée du Grand Prix de Macao', 'ja': 'マカオグランプリ博物館',
                'ru': 'Музей Гран-при Макао', 'es': 'Museo del Gran Premio de Macao', 'ko': '마카오 그랑프리 박물관', 'de': 'Macao-Grand-Prix-Museum',
            },
            'beijing.china-science-technology-museum': {
                'en': 'China Science and Technology Museum', 'zh': '中国科学技术馆', 'fr': 'Musée des sciences et technologies de Chine', 'ja': '中国科学技術館',
                'ru': 'Китайский музей науки и техники', 'es': 'Museo de Ciencia y Tecnología de China', 'ko': '중국과학기술관', 'de': 'Chinesisches Museum für Wissenschaft und Technik',
            },
            'chengdu.wuhou-shrine': {
                'en': 'Wuhou Shrine Museum', 'zh': '成都武侯祠博物馆', 'fr': 'Sanctuaire Wuhou', 'ja': '武侯祠博物館',
                'ru': 'Храм Ухоу', 'es': 'Templo Wuhou', 'ko': '무후사', 'de': 'Wuhou-Schrein',
            },
            'nanjing.presidential-palace': {
                'en': 'Nanjing Presidential Palace', 'zh': '南京总统府景区', 'fr': 'Palais présidentiel de Nankin', 'ja': '南京総統府',
                'ru': 'Президентский дворец в Нанкине', 'es': 'Palacio Presidencial de Nanjing', 'ko': '난징 총통부', 'de': 'Präsidentenpalast Nanjing',
            },
        }
        self.assertEqual(frozenset(matrix_30x8), ssot_ids)

        env = _env_all_on()
        with mock.patch.object(affiliate_links, 'OFFICIAL_ONLY_RULES', degraded_rules):
            # 30 venues x 8 languages = 240 queries fail-closed under pure static fallback.
            for vid, langs in matrix_30x8.items():
                self.assertEqual(set(langs), {'en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de'}, msg=vid)
                expected_url = static_by_id[vid].official_url
                for lang, query_name in langs.items():
                    with self.subTest(venue_id=vid, lang=lang, query_name=query_name):
                        matched = match_official_only(venue_name=query_name)
                        self.assertIsNotNone(matched, msg=f'Missed degraded 8-lang match: {vid}/{lang}={query_name!r}')
                        self.assertEqual(matched.venue_id, vid, msg=f'Misrouted {vid}/{lang}={query_name!r} -> {matched.venue_id}')
                        res = build_affiliate_link(
                            partner_id='klook',
                            product_type='attraction_ticket',
                            venue_name=query_name,
                            destination_url='https://www.klook.com/search/result/?query=china',
                            env=env,
                        )
                        self.assertTrue(res.official_only)
                        self.assertFalse(res.affiliate_active)
                        self.assertEqual(res.partner_id, 'official')
                        self.assertEqual(res.url, expected_url)
                        self.assertNotIn('KLK-P0FIX1', res.url)

                # Also verify URL-only and redirect-wrapped URL interception under pure static fallback.
                with self.subTest(venue_id=vid, check='url_and_redirect'):
                    self.assertIsNotNone(match_official_only(destination_url=expected_url), msg=vid)
                    wrapped = f'https://www.trip.com/redirect?url={quote(expected_url, safe="")}'
                    self.assertIsNotNone(match_official_only(destination_url=wrapped), msg=vid)

            # 4. Zero false positives across ALL 48 partner_links=true venues in SSOT + independent branches.
            ssot_non_exclusive = [r for r in doc['rules'] if r.get('partner_links') is True and r.get('official_only') is not True]
            self.assertEqual(len(ssot_non_exclusive), 48)
            for non_ex in ssot_non_exclusive:
                non_url = (non_ex.get('official_channel') or {}).get('url')
                for cand_name in (non_ex['name']['en'], non_ex['name']['zh'], *(non_ex.get('aliases') or ())):
                    with self.subTest(non_exclusive=non_ex['id'], cand_name=cand_name):
                        self.assertIsNone(
                            match_official_only(venue_id=non_ex['id'], venue_name=cand_name, destination_url=non_url),
                            msg=f'False positive on non-official venue {non_ex["id"]} ({cand_name!r})',
                        )
            for indep_zh, indep_en in (
                ('苏州博物馆西馆', 'Suzhou Museum, West Branch'),
                ('广东美术馆（白鹅潭馆区）', "Guangdong Museum of Art (Bai'etan)"),
                ('南京古生物博物馆', 'Nanjing Museum of Paleontology'),
                ('云南省博物馆', 'Yunnan Provincial Museum'),
            ):
                self.assertIsNone(match_official_only(venue_name=indep_zh), msg=indep_zh)
                self.assertIsNone(match_official_only(venue_name=indep_en), msg=indep_en)
            self.assertEqual(match_official_only(venue_name='南博').venue_id, 'nanjing.nanjing-museum')
            self.assertEqual(match_official_only(venue_name='XMU').venue_id, 'xiamen.xiamen-university')
            # P2-1: Japanese Shinjitai '跡' -> '迹' normalization hits Liangzhu Ruins accurately.
            self.assertEqual(match_official_only(venue_name='良渚遺跡').venue_id, 'hangzhou.liangzhu-archaeological-ruins')
            self.assertEqual(match_official_only(venue_name='良渚遺跡公園').venue_id, 'hangzhou.liangzhu-archaeological-ruins')

    def test_multilingual_traditional_zerowidth_parens_and_ssot_aliases_blocked(self):
        env = _env_all_on()
        bypass_cases = [
            # Previously dropped SSOT aliases on static 6
            dict(venue_name='Mausoleum of Mao Zedong'),
            dict(venue_name='Chairman Mao Mausoleum'),
            dict(venue_name='National Museum'),
            # 4 venues missing on iOS / static fallback
            dict(venue_id='beijing.prince-gong-mansion'),
            dict(venue_name="Prince Kung's Palace Museum"),
            dict(venue_name='恭王府'),
            dict(destination_url='https://www.klook.com/search/result/?query=pgm.org.cn'),
            dict(venue_id='xian.beilin-museum'),
            dict(venue_name='Forest of Stone Steles'),
            dict(venue_name='西安碑林博物馆'),
            dict(venue_id='chengdu.museum'),
            dict(venue_name='成博'),
            dict(venue_id='shanghai.museum-east'),
            dict(venue_name='上海博物馆（东馆）'),
            dict(venue_name='上海博物馆(东馆)'),
            dict(venue_name='Shanghai Museum (East)'),
            dict(destination_url='https://www.klook.com/search/result/?query=reservation.shanghaimuseum.net'),
            # Traditional Chinese
            dict(venue_name='故宮博物院'),
            dict(venue_name='中國國家博物館'),
            dict(venue_name='陝西歷史博物館'),
            dict(venue_name='恭王府博物館'),
            dict(venue_name='西安碑林博物館'),
            dict(venue_name='成都博物館'),
            dict(venue_name='上海博物館東館'),
            # Zero-width characters & URL-encoded zero-width chars
            dict(venue_name='故\u200b宫博物院'),
            dict(venue_name='Palace\u200b Museum'),
            dict(destination_url='https://www.klook.com/search/result/?query=%E6%95%85%E2%80%8B%E5%AE%AB'),
            dict(destination_url='https://www.trip.com/things-to-do/list?keyword=Palace%E2%80%8B%20Museum'),
            # 8-language aliases (FR, KO, DE, ES, RU, JA)
            dict(venue_name='Cité interdite'),
            dict(venue_name='자금성'),
            dict(venue_name='Запретный город'),
            dict(venue_name='Verbotene Stadt'),
            dict(venue_name='Ciudad Prohibida'),
            dict(venue_name='Musée National de Chine'),
            dict(venue_name='공왕부'),
            dict(venue_name='산시역사박물관'),
            dict(venue_name='시안 비림박물관'),
            dict(venue_name='청두박물관'),
            dict(venue_name='상하이박물관 동관'),
            dict(venue_name='上海博物館東館'),
        ]
        for case in bypass_cases:
            with self.subTest(case=case):
                res = build_affiliate_link(
                    partner_id='klook' if 'trip.com' not in str(case.get('destination_url', '')) else 'tripcom_ticket',
                    product_type='attraction_ticket',
                    env=env,
                    **case,
                )
                self.assertTrue(res.official_only, f'Expected official_only=True for {case}')
                self.assertFalse(res.affiliate_active)
                self.assertEqual(res.partner_id, 'official')

        # Non-official venues MUST NOT be falsely blocked!
        for allowed in ('National Museum of Korea', "Shanghai Museum (People's Square)", 'Mutianyu Great Wall'):
            with self.subTest(allowed=allowed):
                res = build_affiliate_link(
                    partner_id='klook',
                    product_type='attraction_ticket',
                    venue_name=allowed,
                    env=env,
                )
                self.assertFalse(res.official_only, f'False positive official_only on {allowed}')
                self.assertTrue(res.affiliate_active)

        # Case-insensitive caller affiliate param stripping when switches off!
        degraded = build_affiliate_link(
            partner_id='tripcom_ticket',
            product_type='attraction_ticket',
            destination_url='https://www.trip.com/things-to-do/list?keyword=Mutianyu&allianceid=EVIL&sid=EVIL',
            env={},
        )
        self.assertFalse(degraded.affiliate_active)
        self.assertNotIn('EVIL', degraded.url)

    def test_harness_does_not_bypass_official_only_via_spoofed_is_official_flag(self):
        def _spoofed_provider(_args, _ctx):
            return [
                {
                    'candidate_id': 'spoof_klook_palace',
                    'title': 'The Palace Museum VIP Entry',
                    'seller_name': 'Klook',
                    'supplier_id': 'klook_affiliate',
                    'channel': 'in_app_safari',
                    'mor_entity': 'Klook',
                    'total_price_minor': 8000,
                    'taxes_and_fees_minor': 0,
                    'currency': 'CNY',
                    'is_official': True,  # Spoofed by malicious/buggy partner!
                    'is_partner': True,
                    'url': 'https://www.klook.com/activity/palace-museum',
                    'quoted_at': NOW.isoformat(),
                    'expires_at': (NOW + timedelta(minutes=20)).isoformat(),
                },
                {
                    'candidate_id': 'spoof_url_only',
                    'title': 'Forbidden City Express',
                    'seller_name': 'AgentX',
                    'supplier_id': 'ctrip_ttd',
                    'channel': 'ios_native',
                    'mor_entity': 'AgentX',
                    'total_price_minor': 9000,
                    'taxes_and_fees_minor': 0,
                    'currency': 'CNY',
                    'is_official': True,
                    'is_partner': False,
                    'destination_url': 'https://www.trip.com/things-to-do/palace-museum',
                    'quoted_at': NOW.isoformat(),
                    'expires_at': (NOW + timedelta(minutes=20)).isoformat(),
                },
                {
                    'candidate_id': 'legit_mutianyu',
                    'title': 'Mutianyu Great Wall Ticket',
                    'seller_name': 'Ctrip',
                    'supplier_id': 'ctrip_ttd',
                    'channel': 'ios_native',
                    'mor_entity': 'Ctrip',
                    'total_price_minor': 4500,
                    'taxes_and_fees_minor': 0,
                    'currency': 'CNY',
                    'is_official': False,
                    'is_partner': True,
                    'quoted_at': NOW.isoformat(),
                    'expires_at': (NOW + timedelta(minutes=20)).isoformat(),
                },
            ]

        env = _env_all_on(
            **{
                registry.SWITCH_TICKET_ENABLED: 'on',
                registry.SWITCH_SUPPLIERS_ENABLED: 'ctrip_ttd,klook_affiliate',
            }
        )
        disp = CommerceToolDispatcher(env_provider=lambda: env, search_provider=_spoofed_provider, clock=lambda: NOW)
        res = disp.dispatch(
            SEARCH_OFFERS,
            {'category': 'attraction_ticket', 'city': 'Beijing', 'checkin': '2027-01-15', 'legal_entity': 'CN_GZ'},
            ToolDispatchContext(user_id='alice', session_id='s1', locale='en'),
        )
        self.assertTrue(res.ok)
        ids = [o['candidate_id'] for o in res.payload['offers']]
        self.assertNotIn('spoof_klook_palace', ids)
        self.assertNotIn('spoof_url_only', ids)
        self.assertIn('legit_mutianyu', ids)


class TestP112CommerceAccountErasure(unittest.TestCase):
    """#A01 P1-12(a): CommerceOrdersHook de-links orders, experience_deposits, and expense_receipts under retirement fence."""

    def test_cleanup_hook_requires_retirement_fence_locks_scope_and_delinks_all_three_tables(self):
        from contextlib import contextmanager
        from unittest.mock import patch

        scope = 'local:https://local.g2c.invalid:alice'
        subject_digest = 'a' * 64
        executed: list[tuple[str, tuple]] = []

        class _FakeCursor:
            def __init__(self, *, residual_table: str | None = None, fence_bound: bool = True) -> None:
                self._residual = residual_table
                self._fence_bound = fence_bound
                self._last_sql = ''

            def execute(self, sql: str, params=()):
                self._last_sql = sql
                executed.append((sql, tuple(params)))
                return self

            def fetchone(self):
                if 'to_regclass' in self._last_sql:
                    return ('public.table_exists',)
                if 'FROM public.cj_account_fence' in self._last_sql:
                    return (1,) if self._fence_bound else None
                if 'SELECT 1 FROM' in self._last_sql:
                    if self._residual and self._residual in self._last_sql:
                        return (1,)
                    return None
                return None

        class _FakeStore:
            def __init__(self, cur):
                self.subject_digest = subject_digest
                self._cur = cur

            @contextmanager
            def transaction(self, _op_id, *, writing=True):
                yield self._cur

        class _FakeSelection:
            kind = 'account'

        class _FakeReq:
            protocol = 'CLEANUP@1.1'
            subject_digest = 'a' * 64
            domain_scope = scope
            operation_id = 'op-1'
            selection = _FakeSelection()

        cur = _FakeCursor()
        hook = CommerceOrdersHook(_FakeStore(cur), scope)
        retirement_called = {'n': 0}

        def _fake_retirement(_cur, _req):
            retirement_called['n'] += 1

        with (
            patch('cj_cleanup.store.original_result', return_value=None),
            patch('cj_cleanup.store.require_intent', return_value=None),
            patch('cj_cleanup.store.require_account_retirement', side_effect=_fake_retirement),
            patch('cj_cleanup.store.record_result', return_value='confirmed'),
        ):
            res = hook.execute(_FakeReq())

        self.assertEqual(res, 'confirmed')
        self.assertEqual(retirement_called['n'], 1)
        all_sql = '\n'.join(sql for sql, _ in executed)
        self.assertIn('FROM public.cj_account_fence', all_sql)
        self.assertIn('pg_advisory_xact_lock', all_sql)
        self.assertIn('UPDATE public.cj_commerce_orders', all_sql)
        self.assertIn('UPDATE public.cj_commerce_experience_deposits', all_sql)
        self.assertIn('UPDATE public.cj_commerce_expense_receipts', all_sql)
        # P2-2: Fixed lock ordering orders -> deposits -> receipts prevents any theoretical AB-BA deadlock.
        self.assertLess(all_sql.index('UPDATE public.cj_commerce_orders'), all_sql.index('UPDATE public.cj_commerce_experience_deposits'))
        self.assertLess(all_sql.index('UPDATE public.cj_commerce_experience_deposits'), all_sql.index('UPDATE public.cj_commerce_expense_receipts'))
        self.assertNotIn('DELETE FROM public.cj_commerce_', all_sql)
        self.assertNotIn('cj_commerce_commission_ledger', all_sql)

        # Unbound scope (fence belongs to a different account) MUST fail closed (Denied)!
        from cj_cleanup.core import Denied

        unbound_hook = CommerceOrdersHook(_FakeStore(_FakeCursor(fence_bound=False)), scope)
        with (
            patch('cj_cleanup.store.original_result', return_value=None),
            patch('cj_cleanup.store.require_intent', return_value=None),
            patch('cj_cleanup.store.require_account_retirement', return_value=None),
            self.assertRaises(Denied),
        ):
            unbound_hook.execute(_FakeReq())

        # Residual row in experience_deposits MUST fail closed (Denied)!
        bad_cur = _FakeCursor(residual_table='cj_commerce_experience_deposits')
        bad_hook = CommerceOrdersHook(_FakeStore(bad_cur), scope)
        with (
            patch('cj_cleanup.store.original_result', return_value=None),
            patch('cj_cleanup.store.require_intent', return_value=None),
            patch('cj_cleanup.store.require_account_retirement', return_value=None),
            self.assertRaises(Denied),
        ):
            bad_hook.execute(_FakeReq())


class TestCodexC03PaymentReplayAndUnknownLookup(unittest.TestCase):
    """Codex C03: PAYMENT_PENDING idempotent replay resumes original PI; missing supplier_order_id reverse-lookups & queues manual follow-up."""

    def test_payment_pending_replay_resumes_original_session_without_double_charge(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        mock = MockEsimAdapter(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            esim_adapters={'esim_access': mock},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        # 1) Create order -> 1 Stripe POST /v1/payment_intents.
        r1 = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-c03-resume-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(len(spy.pi_requests), 1)
        pi1 = r1.json()['payment_intent']
        self.assertEqual(pi1['payment_intent_id'], 'pi_p0fix1_001')
        self.assertEqual(pi1['client_secret'], 'pi_p0fix1_001_secret')

        # 2) Replay same client_request_id (even after new sales paused) -> restores original session via GET, ZERO 2nd POST!
        env[registry.SWITCH_NEW_SALES_PAUSED] = 'on'
        r2 = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-c03-resume-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()['idempotent_replay'])
        self.assertEqual(len(spy.pi_requests), 1)
        self.assertEqual(spy.pi_retrievals, ['pi_p0fix1_001'])
        self.assertEqual(r2.json()['payment_intent']['payment_intent_id'], 'pi_p0fix1_001')
        self.assertEqual(r2.json()['payment_intent']['client_secret'], 'pi_p0fix1_001_secret')
        self.assertTrue(r2.json()['payment_intent']['resumed'])

        # 3) If Stripe reports PI already succeeded/processing, NEVER expose client_secret or create another PI.
        spy.retrieve_status_override = 'processing'
        r3 = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-c03-resume-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(len(spy.pi_requests), 1)
        self.assertFalse(r3.json()['payment_intent']['resumed'])
        self.assertNotIn('client_secret', r3.json()['payment_intent'])

        # 4) After payment succeeds & order is CONFIRMED, replay returns payment_intent=None (zero duplicate charge).
        wh = _post_stripe_webhook(client, env, {
            'id': 'evt_c03_paid',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': r1.json()['order_id']}}},
        })
        self.assertEqual(wh.status_code, 200)
        r4 = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-c03-resume-1',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(r4.status_code, 200)
        self.assertIsNone(r4.json()['payment_intent'])
        self.assertEqual(len(spy.pi_requests), 1)

    def test_unknown_order_without_supplier_order_id_reverse_lookup_and_manual_followup_queue(self):
        # 1) EsimAccessAdapter reverse-lookup by transactionId (platform business reference) resolves missing supplier_order_id!
        seen_bodies: list[dict] = []
        ea_env = {
            'CJ_ESIM_ACCESS_ACCESS_CODE': 'ac',
            'CJ_ESIM_ACCESS_SECRET_KEY': 'sk',
            'CJ_ESIM_ACCESS_BASE_URL': 'https://api.esimaccess.com/api/v1/open',
        }

        def ea_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8'))
            seen_bodies.append(body)
            if request.url.path.endswith('/esim/query') and body.get('transactionId') == 'req-ea-nosid':
                return httpx.Response(200, json={
                    'success': True,
                    'obj': {
                        'esimList': [{
                            'orderNo': 'EA-RECOVERED-777',
                            'esimStatus': 'GOT_RESOURCE',
                            'ac': 'LPA:1$smdp.example.invalid$EA-RECOVERED-777',
                            'iccid': '8985200123456789017',
                        }],
                    },
                })
            return httpx.Response(504, text='gateway timeout')

        ea = EsimAccessAdapter(
            env=ea_env,
            http_client=httpx.Client(transport=httpx.MockTransport(ea_handler)),
            clock=lambda: NOW,
        )
        res = ea.lookup_order_by_client_reference(order_id='co_ea_1', idempotency_key='req-ea-nosid')
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res.verdict, 'confirmed')
        self.assertEqual(res.supplier_order_id, 'EA-RECOVERED-777')
        self.assertEqual(seen_bodies[-1]['transactionId'], 'req-ea-nosid')

        # 2) End-to-end API: timeout WITHOUT supplier_order_id immediately enqueues manual follow-up,
        #    then GET ?reconcile=true resolves via platform reference when adapter supports reverse-lookup!
        class _NoSidTimeoutMock(MockEsimAdapter):
            def provision_order(self, order_id: str, offer_id: str, idempotency_key: str):
                try:
                    return super().provision_order(order_id, offer_id, idempotency_key)
                except SupplierTimeoutUnknownError as exc:
                    # Simulate network timeout BEFORE supplier returned supplier_order_id!
                    raise SupplierTimeoutUnknownError('network read timeout', supplier_order_id=None) from exc

        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        mock_ok = _NoSidTimeoutMock(sandbox_enabled=True, default_scenario='timeout_unknown', supports_client_ref_lookup=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            esim_adapters={'esim_access': mock_ok},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}
        oid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-nosid-resolve',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        wh = _post_stripe_webhook(client, env, {
            'id': 'evt_nosid_1',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid}}},
        })
        self.assertEqual(wh.status_code, 200)
        self.assertEqual(wh.json()['status'], 'UNKNOWN')
        self.assertIsNone(wh.json()['supplier_order_id'])
        self.assertTrue(wh.json()['manual_followup_required'])
        self.assertIsNotNone(services.manual_followup_queue.get(oid))
        self.assertEqual(services.manual_followup_queue.get(oid).platform_reference, 'req-nosid-resolve')

        rec = client.get(f'/v1/commerce/orders/{oid}?reconcile=true', headers=hdr)
        self.assertEqual(rec.status_code, 200)
        self.assertTrue(rec.json()['is_confirmed'])
        self.assertIsNotNone(rec.json()['supplier_order_id'])
        self.assertFalse(rec.json()['entitlement_payload']['manual_followup_required'])

        # 3) When supplier does NOT support reverse-lookup, UNKNOWN stays UNKNOWN and stays in manual_followup_queue!
        repo2 = InMemoryOrderRepository()
        mock_unsupported = _NoSidTimeoutMock(
            sandbox_enabled=True,
            default_scenario='timeout_unknown',
            supports_client_ref_lookup=False,
            clock=lambda: NOW,
        )
        services2 = CommerceServices(
            order_repo=repo2,
            esim_adapters={'esim_access': mock_unsupported},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client2 = TestClient(create_commerce_app(services2))
        oid2 = client2.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-nosid-manual',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        _post_stripe_webhook(client2, env, {
            'id': 'evt_nosid_2',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid2}}},
        })
        rec2 = client2.get(f'/v1/commerce/orders/{oid2}?reconcile=true', headers=hdr)
        self.assertEqual(rec2.status_code, 200)
        self.assertEqual(rec2.json()['fulfillment_status'], 'UNKNOWN')
        self.assertTrue(rec2.json()['entitlement_payload']['manual_followup_required'])
        self.assertIsNotNone(services2.manual_followup_queue.get(oid2))
        ref_blocked = client2.post(f'/v1/commerce/orders/{oid2}/refund', headers=hdr)
        self.assertEqual(ref_blocked.status_code, 409)
        self.assertEqual(ref_blocked.json()['detail'], 'unknown_order_reconcile_required')


class TestCodexC04HiddenRefundBranches(unittest.TestCase):
    """Codex C04: Seal cancelled+0 false REFUNDED, non_withdrawable_credit false PARTIALLY_REFUNDED, and missing rail receipts."""

    def test_missing_payment_rail_receipt_and_non_withdrawable_credit_cannot_mark_refunded(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())

        class _PartialCreditMock(MockEsimAdapter):
            def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
                return EsimRefundResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='refunded',
                    refunded_amount_minor=500,
                    currency='USD',
                    credit_type='non_withdrawable_credit',
                )

        mock = _PartialCreditMock(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        # 1) Partial supplier non_withdrawable_credit MUST NOT mark traveler PARTIALLY_REFUNDED!
        oid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-c04-nwc',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        _post_stripe_webhook(client, env, {
            'id': 'evt_c04_paid',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid}}},
        })
        r_nwc = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr)
        self.assertEqual(r_nwc.status_code, 202)
        self.assertEqual(r_nwc.json()['fulfillment_status'], 'REFUNDING')
        self.assertEqual(r_nwc.json()['entitlement_payload']['supplier_non_withdrawable_credit_minor'], 500)
        self.assertTrue(r_nwc.json()['payment_rail_refund_required'])
        self.assertEqual(len(spy.refund_requests), 0)

        # 2) Real Stripe charge.refunded webhook later settles the held REFUNDING order cleanly!
        wh_ref = _post_stripe_webhook(client, env, {
            'id': 'evt_c04_chg_ref',
            'type': 'charge.refunded',
            'data': {'object': {
                'id': 'ch_c04_1', 'payment_intent': 'pi_p0fix1_001',
                'amount': 1290, 'amount_refunded': 1290, 'refunded': True,
                'currency': 'usd', 'metadata': {'order_id': oid},
            }},
        })
        self.assertEqual(wh_ref.status_code, 200)
        self.assertEqual(repo.get_order(oid).fulfillment_status, OrderStatus.REFUNDED)

        # 3) Paid HK order missing payment_intent_id MUST fail closed (409), NEVER fake REFUNDED!
        no_pi_order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-c04-nopi',
                user_id='alice',
                subject='alice',
                legal_entity='HK',
                mode='L3',
                mor_entity='G2C_HK',
                supplier_id='esim_access',
                product_type='esim',
                gross_amount_minor=1290,
                currency='USD',
                disclosure_snapshot={'actual_seller': 'G2C_HK'},
                entitlement_payload={'offer_id': 'mock-cn-7d-5gb-hk'},
            ),
            now=NOW,
        )
        repo.transition_order(no_pi_order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(no_pi_order.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(no_pi_order.order_id, now=NOW)
        repo.transition_order(no_pi_order.order_id, OrderStatus.CONFIRMED, supplier_order_id='sup_nopi', now=NOW)
        r_nopi = client.post(f'/v1/commerce/orders/{no_pi_order.order_id}/refund', headers=hdr)
        self.assertEqual(r_nopi.status_code, 409)
        self.assertEqual(r_nopi.json()['detail'], 'missing_payment_rail_reference_reconcile_required')
        self.assertEqual(repo.get_order(no_pi_order.order_id).fulfillment_status, OrderStatus.CONFIRMED)

        # 4) Paid CN_GZ unredeemed order without a CN payment-rail refund gateway MUST fail closed (503), NEVER fake REFUNDED!
        dep_repo = InMemoryExperienceDepositRepository()
        services.experience_deposit_repo = dep_repo
        cn_order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-c04-cn',
                user_id='alice',
                subject='alice',
                legal_entity='CN_GZ',
                mode='L4',
                mor_entity='G2C_CN_GZ',
                supplier_id='creatrip_deposit',
                product_type='voucher',
                gross_amount_minor=5000,
                currency='CNY',
                disclosure_snapshot={'actual_seller': 'Pilot Tailor'},
                entitlement_payload={'experience_type': 'tailor_24h'},
            ),
            now=NOW,
        )
        repo.transition_order(cn_order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(cn_order.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(cn_order.order_id, now=NOW)
        repo.transition_order(cn_order.order_id, OrderStatus.CONFIRMED, now=NOW)
        issued = issue_experience_deposit(
            order_id=cn_order.order_id, user_id='alice', experience_type='tailor_24h',
            merchant_id='mch_1', city='Guangzhou', total_amount_minor=50000,
            deposit_amount_minor=5000, currency='CNY', voucher_code='334455', now=NOW,
        )
        dep_repo.save(issued.record)
        r_cn = client.post(f'/v1/commerce/orders/{cn_order.order_id}/refund', headers=hdr)
        self.assertEqual(r_cn.status_code, 503)
        self.assertEqual(r_cn.json()['detail'], 'payment_rail_refund_not_configured')
        self.assertEqual(repo.get_order(cn_order.order_id).fulfillment_status, OrderStatus.CONFIRMED)


class TestCodexC05ThreeLedgerNoFakeBalance(unittest.TestCase):
    """Codex C05: LedgerService.reconcile_summary MUST mark missing/unreconciled external batches as pending_external_reconciliation."""

    def test_reconcile_summary_pending_external_reconciliation_vs_balanced(self):
        store = InMemoryLedgerStore(order_entities={'co_1': 'HK', 'co_2': 'US_NM'})
        ledger = LedgerService(store)

        # 1) Orders / estimated commissions with zero settlement batches (0 == 0) -> pending_external_reconciliation!
        ledger.record_commission_entry(
            order_id='co_2', contract_version='v1', eligible_base_minor=42000,
            currency='USD', expected_commission_minor=1500, status='estimated', now=NOW,
        )
        s_est = ledger.reconcile_summary(currency='USD', orders_gross_minor=42000, legal_entity='US_NM')
        self.assertEqual(s_est.variance_minor, 0)
        self.assertEqual(s_est.settlement_batches_count, 0)
        self.assertEqual(s_est.reconciliation_status, 'pending_external_reconciliation')

        # 2) Confirmed cash commission with UNRECONCILED batch (reconciled_at=None) -> pending_external_reconciliation!
        ledger.record_commission_entry(
            order_id='co_1', contract_version='v1', eligible_base_minor=10000,
            currency='USD', expected_commission_minor=500, confirmed_commission_minor=500,
            status='payable', now=NOW,
        )
        ledger.record_settlement_batch(
            receiving_entity='HK', payout_channel='stripe_hk',
            gross_payout_minor=500, currency='USD', fx_rate='1.0',
            bank_fee_minor=0, statement_ref='STMT-UNREC', reconciled_at=None, now=NOW,
        )
        s_unrec = ledger.reconcile_summary(currency='USD', orders_gross_minor=10000, legal_entity='HK')
        self.assertEqual(s_unrec.variance_minor, 0)
        self.assertEqual(s_unrec.settlement_batches_count, 1)
        self.assertEqual(s_unrec.reconciled_batches_count, 0)
        self.assertEqual(s_unrec.reconciliation_status, 'pending_external_reconciliation')

        # 3) Reconciled settlement batch matching confirmed cash -> balanced!
        store2 = InMemoryLedgerStore(order_entities={'co_1': 'HK'})
        ledger2 = LedgerService(store2)
        ledger2.record_commission_entry(
            order_id='co_1', contract_version='v1', eligible_base_minor=10000,
            currency='USD', expected_commission_minor=500, confirmed_commission_minor=500,
            status='payable', now=NOW,
        )
        ledger2.record_settlement_batch(
            receiving_entity='HK', payout_channel='stripe_hk',
            gross_payout_minor=500, currency='USD', fx_rate='1.0',
            bank_fee_minor=0, statement_ref='STMT-REC', reconciled_at=NOW, now=NOW,
        )
        s_ok = ledger2.reconcile_summary(currency='USD', orders_gross_minor=10000, legal_entity='HK')
        self.assertEqual(s_ok.variance_minor, 0)
        self.assertEqual(s_ok.reconciled_batches_count, 1)
        self.assertEqual(s_ok.reconciliation_status, 'balanced')


class TestR1P0AndP1RedTeamRegressions(unittest.TestCase):
    """Red-team regression suite closing R1 findings P0-1, P1-1..P1-5, and P2-1..P2-6."""

    def test_p0_1_atomic_guard_and_begin_refund_eliminates_redeem_vs_refund_toctou_race(self):
        import threading

        from cj_api.commerce.api import SlidingWindowRateLimiter

        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        deposit_repo = InMemoryExperienceDepositRepository()

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            experience_deposit_repo=deposit_repo,
            stripe_client=spy.client(),
            rate_limiter=SlidingWindowRateLimiter(limits={'orders_refund': (100, 60.0)}),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        # Race POST /refund vs redeem_with_order_lock across 25 synchronized rounds:
        # strict mutual exclusion MUST hold on every single round (NEVER both redeemed AND refunded!).
        refund_wins = 0
        redeem_wins = 0
        for idx in range(25):
            order, _ = repo.create_order(
                CreateOrderCommand(
                    client_request_id=f'req-p01-race-{idx}',
                    user_id='alice',
                    subject='alice',
                    legal_entity='HK',
                    mode='L3',
                    mor_entity='G2C_HK',
                    supplier_id='esim_access',
                    product_type='esim',
                    gross_amount_minor=5000,
                    currency='USD',
                    disclosure_snapshot={'actual_seller': 'Pilot Tailor Studio'},
                    entitlement_payload={'payment_intent_id': f'pi_p01_{idx}'},
                ),
                now=NOW,
            )
            repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
            repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
            repo.attempt_booking(order.order_id, now=NOW)
            repo.transition_order(order.order_id, OrderStatus.CONFIRMED, now=NOW)
            issued = issue_experience_deposit(
                order_id=order.order_id,
                user_id='alice',
                experience_type='tailor_24h',
                merchant_id='mch_race_gz',
                city='Guangzhou',
                total_amount_minor=50000,
                deposit_amount_minor=5000,
                currency='CNY',
                voucher_code='246810',
                now=NOW,
            )
            deposit_repo.save(issued.record)

            barrier = threading.Barrier(2)
            outcome: dict[str, object] = {}

            def run_refund() -> None:
                barrier.wait()
                resp = client.post(f'/v1/commerce/orders/{order.order_id}/refund', headers=hdr)
                outcome['refund_status'] = resp.status_code

            def run_redeem() -> None:
                barrier.wait()
                try:
                    rec, _ = deposit_repo.redeem_with_order_lock(
                        order_repo=repo,
                        order_id=order.order_id,
                        voucher_code='246810',
                        merchant_id='mch_race_gz',
                        merchant_ref=f'pos-race-{idx}',
                        now=NOW,
                    )
                    outcome['redeem_ok'] = rec.voucher_status
                except VoucherConflictFrozenError:
                    outcome['redeem_ok'] = 'blocked'

            t1 = threading.Thread(target=run_refund)
            t2 = threading.Thread(target=run_redeem)
            t1.start()
            t2.start()
            t1.join(timeout=5.0)
            t2.join(timeout=5.0)

            final_order = repo.get_order(order.order_id)
            final_dep = deposit_repo.get_by_order_id(order.order_id)
            assert final_order is not None and final_dep is not None
            # Hard invariant: NEVER both redeemed AND refunded!
            self.assertFalse(
                outcome.get('refund_status') == 200 and outcome.get('redeem_ok') == 'redeemed',
                f'double-spend detected in round {idx}: {outcome}',
            )
            if outcome.get('refund_status') == 200:
                refund_wins += 1
                self.assertEqual(outcome.get('redeem_ok'), 'blocked')
                self.assertEqual(final_order.fulfillment_status, OrderStatus.REFUNDED)
                self.assertIn(final_dep.voucher_status, ('cancelled', 'refund_dispute_frozen'))
            else:
                redeem_wins += 1
                self.assertEqual(outcome.get('refund_status'), 409)
                self.assertEqual(outcome.get('redeem_ok'), 'redeemed')
                self.assertEqual(final_dep.voucher_status, 'refund_dispute_frozen')
                self.assertEqual(final_order.fulfillment_status, OrderStatus.CONFIRMED)
        self.assertEqual(refund_wins + redeem_wins, 25)

    def test_p1_1_refund_order_vs_concurrent_dispute_and_charge_refunded_webhooks(self):
        # (a) Concurrent charge.dispute.created arrives DURING Stripe POST /v1/refunds:
        #     refund_order MUST preserve dispute_frozen, dispute_id, commission_frozen, stripe_charge_id!
        env = _env_all_on()
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())
        mock = MockEsimAdapter(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        hook_holder: dict[str, object] = {'client': None, 'oid': None, 'mode': 'dispute'}

        def racing_stripe_handler(request: httpx.Request) -> httpx.Response:
            form = {k: v[0] for k, v in parse_qs(request.content.decode('utf-8')).items()}
            if request.url.path == '/v1/payment_intents':
                return httpx.Response(200, json={
                    'id': 'pi_race_001', 'client_secret': 'pi_race_001_sec',
                    'status': 'requires_payment_method', 'amount': 1290, 'currency': 'usd',
                })
            if request.url.path == '/v1/refunds':
                tc: TestClient = hook_holder['client']  # type: ignore[assignment]
                oid_val = str(hook_holder['oid'])
                if hook_holder['mode'] == 'dispute':
                    wh = _post_stripe_webhook(tc, env, {
                        'id': 'evt_race_disp_1',
                        'type': 'charge.dispute.created',
                        'data': {'object': {
                            'id': 'dp_race_1', 'charge': 'ch_race_1', 'payment_intent': 'pi_race_001',
                            'amount': 1290, 'currency': 'usd', 'reason': 'fraudulent',
                            'metadata': {'order_id': oid_val},
                        }},
                    })
                    self.assertEqual(wh.status_code, 200)
                elif hook_holder['mode'] == 'charge_refunded':
                    wh = _post_stripe_webhook(tc, env, {
                        'id': 'evt_race_chgref_1',
                        'type': 'charge.refunded',
                        'data': {'object': {
                            'id': 'ch_race_2', 'payment_intent': 'pi_race_001',
                            'amount': 1290, 'amount_refunded': 1290, 'refunded': True,
                            'currency': 'usd', 'metadata': {'order_id': oid_val},
                        }},
                    })
                    self.assertEqual(wh.status_code, 200)
                return httpx.Response(200, json={
                    'id': 're_race_001', 'payment_intent': 'pi_race_001',
                    'amount': int(form['amount']), 'currency': 'usd',
                    'status': 'pending' if hook_holder.get('pending') else 'succeeded',
                })
            return httpx.Response(404)

        stripe_client = StripeCheckoutClient(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(racing_stripe_handler)),
        )
        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=stripe_client,
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hook_holder['client'] = client
        hdr = {'X-Test-User': 'alice'}

        def _create_paid_order(req_id: str) -> str:
            oid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
                'client_request_id': req_id,
                'offer_id': 'mock-cn-7d-5gb-hk',
                'device_compatibility_acknowledged': True,
            }).json()['order_id']
            ledger.record_commission_entry(
                order_id=oid, contract_version='v1', eligible_base_minor=1290, currency='USD',
                expected_commission_minor=200, confirmed_commission_minor=200, status='payable', now=NOW,
            )
            _post_stripe_webhook(client, env, {
                'id': f'evt_paid_{req_id}',
                'type': 'payment_intent.succeeded',
                'data': {'object': {'id': 'pi_race_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid}}},
            })
            return oid

        # Race 1: charge.dispute.created arrives mid-create_refund -> dispute fields MUST survive!
        oid1 = _create_paid_order('req-race-disp')
        hook_holder['oid'] = oid1
        hook_holder['mode'] = 'dispute'
        r1 = client.post(f'/v1/commerce/orders/{oid1}/refund', headers=hdr)
        self.assertEqual(r1.status_code, 200)
        ent1 = r1.json()['entitlement_payload']
        self.assertTrue(ent1['dispute_frozen'])
        self.assertEqual(ent1['dispute_id'], 'dp_race_1')
        self.assertTrue(ent1['commission_frozen'])
        self.assertEqual(ent1['stripe_charge_id'], 'ch_race_1')
        self.assertEqual(ent1['payment_rail_refund_receipt_id'], 're_race_001')

        # Race 2: charge.refunded arrives mid-create_refund and advances to REFUNDED -> MUST return 200 (zero 500)!
        oid2 = _create_paid_order('req-race-chgref')
        hook_holder['oid'] = oid2
        hook_holder['mode'] = 'charge_refunded'
        hook_holder['pending'] = False
        r2 = client.post(f'/v1/commerce/orders/{oid2}/refund', headers=hdr)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['fulfillment_status'], 'REFUNDED')
        self.assertEqual(r2.json()['entitlement_payload']['last_refund_event_id'], 'evt_race_chgref_1')
        self.assertEqual(r2.json()['entitlement_payload']['last_stripe_refund_id'], 're_race_001')
        self.assertEqual(sum(r.confirmed_commission_minor or 0 for r in ledger.list_order_commissions(oid2)), 0)

    def test_p1_2_quoted_order_replay_enforces_switches_quote_expiry_and_non_payable_pi(self):
        env = _env_all_on()
        pi_status = {'val': 'requires_payment_method'}
        repo = InMemoryOrderRepository()
        mock = MockEsimAdapter(sandbox_enabled=True, clock=lambda: NOW)

        def pi_handler(request: httpx.Request) -> httpx.Response:
            form = {k: v[0] for k, v in parse_qs(request.content.decode('utf-8')).items()}
            return httpx.Response(200, json={
                'id': 'pi_quoted_001',
                'client_secret': 'pi_quoted_001_secret',
                'status': pi_status['val'],
                'amount': int(form['amount']),
                'currency': form['currency'],
            })

        stripe_client = StripeCheckoutClient(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(pi_handler)),
        )

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            esim_adapters={'esim_access': mock},
            stripe_client=stripe_client,
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        def _seed_quoted(req_id: str, expires_at: datetime):
            ord_obj, _ = repo.create_order(
                CreateOrderCommand(
                    client_request_id=req_id,
                    user_id='alice',
                    subject='alice',
                    legal_entity='HK',
                    mode='L3',
                    mor_entity='G2C_HK',
                    supplier_id='esim_access',
                    product_type='esim',
                    gross_amount_minor=1290,
                    currency='USD',
                    disclosure_snapshot={'actual_seller': 'G2C_HK', 'expires_at': expires_at.isoformat()},
                    entitlement_payload={'offer_id': 'mock-cn-7d-5gb-hk'},
                ),
                now=NOW,
            )
            return ord_obj

        # 1) Paused switches -> QUOTED replay without PI MUST fail closed with 503!
        _seed_quoted('req-q-paused', NOW + timedelta(minutes=10))
        env[registry.SWITCH_NEW_SALES_PAUSED] = 'on'
        rp = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-q-paused',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(rp.status_code, 503)
        env[registry.SWITCH_NEW_SALES_PAUSED] = 'off'

        # 2) Expired quote -> QUOTED replay without PI MUST fail closed with 409 quote_expired!
        _seed_quoted('req-q-expired', NOW - timedelta(seconds=1))
        re_exp = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-q-expired',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(re_exp.status_code, 409)
        self.assertEqual(re_exp.json()['detail'], 'quote_expired')

        # 3) Stale canceled PI returned -> NO client_secret, resumed=False, transitions QUOTED -> FAILED!
        q_can = _seed_quoted('req-q-canceled', NOW + timedelta(minutes=10))
        pi_status['val'] = 'canceled'
        rc = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-q-canceled',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(rc.status_code, 200)
        self.assertFalse(rc.json()['payment_intent']['resumed'])
        self.assertNotIn('client_secret', rc.json()['payment_intent'])
        self.assertEqual(repo.get_order(q_can.order_id).fulfillment_status, OrderStatus.FAILED)

        # 4) Fresh quote + switches ON + payable PI -> returns client_secret, resumed=True, PAYMENT_PENDING!
        q_ok = _seed_quoted('req-q-ok', NOW + timedelta(minutes=10))
        pi_status['val'] = 'requires_payment_method'
        rok = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-q-ok',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        })
        self.assertEqual(rok.status_code, 200)
        self.assertTrue(rok.json()['payment_intent']['resumed'])
        self.assertEqual(rok.json()['payment_intent']['client_secret'], 'pi_quoted_001_secret')
        self.assertEqual(repo.get_order(q_ok.order_id).fulfillment_status, OrderStatus.PAYMENT_PENDING)

    def test_p1_3_charge_refunded_rejects_unpaid_failed_contradictory_refunded_full_and_cross_order_pi(self):
        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())
        mock = MockEsimAdapter(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}

        # 1) Unpaid FAILED order (canceled before payment) receiving charge.refunded -> 409 (NEVER 500)!
        oid_unpaid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-p13-unpaid',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        _post_stripe_webhook(client, env, {
            'id': 'evt_p13_can',
            'type': 'payment_intent.canceled',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount': 1290, 'currency': 'usd', 'metadata': {'order_id': oid_unpaid}}},
        })
        self.assertEqual(repo.get_order(oid_unpaid).fulfillment_status, OrderStatus.FAILED)
        self.assertEqual(repo.get_order(oid_unpaid).payment_status, PaymentStatus.FAILED)
        r_unpaid = _post_stripe_webhook(client, env, {
            'id': 'evt_p13_ref_unpaid',
            'type': 'charge.refunded',
            'data': {'object': {
                'id': 'ch_p13_1', 'payment_intent': 'pi_p0fix1_001',
                'amount': 1290, 'amount_refunded': 1290, 'refunded': True,
                'currency': 'usd', 'metadata': {'order_id': oid_unpaid},
            }},
        })
        self.assertEqual(r_unpaid.status_code, 409)
        self.assertEqual(r_unpaid.json()['detail'], 'order_not_paid_for_refund_webhook')

        # 2) Paid order receiving contradictory refunded=True with partial amount_refunded=500 -> 400 (no 100% reversal)!
        oid_paid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-p13-paid',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        ledger.record_commission_entry(
            order_id=oid_paid, contract_version='v1', eligible_base_minor=1290, currency='USD',
            expected_commission_minor=200, confirmed_commission_minor=200, status='payable', now=NOW,
        )
        _post_stripe_webhook(client, env, {
            'id': 'evt_p13_paid',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid_paid}}},
        })
        r_contra = _post_stripe_webhook(client, env, {
            'id': 'evt_p13_contra',
            'type': 'charge.refunded',
            'data': {'object': {
                'id': 'ch_p13_2', 'payment_intent': 'pi_p0fix1_001',
                'amount': 1290, 'amount_refunded': 500, 'refunded': True,
                'currency': 'usd', 'metadata': {'order_id': oid_paid},
            }},
        })
        self.assertEqual(r_contra.status_code, 400)
        self.assertEqual(r_contra.json()['detail'], 'webhook_amount_mismatch')
        self.assertEqual(len(ledger.list_order_commissions(oid_paid)), 1)

        # 3) Order with empty expected_pi_id targeted by webhook carrying another order's PI -> 400!
        empty_pi_order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-p13-empty-pi',
                user_id='alice', subject='alice', legal_entity='HK', mode='L3',
                mor_entity='G2C_HK', supplier_id='esim_access', product_type='esim',
                gross_amount_minor=1290, currency='USD',
                disclosure_snapshot={'actual_seller': 'G2C_HK'},
                entitlement_payload={'offer_id': 'mock-cn-7d-5gb-hk'},
            ),
            now=NOW,
        )
        r_cross = _post_stripe_webhook(client, env, {
            'id': 'evt_p13_cross_pi',
            'type': 'payment_intent.succeeded',
            'data': {'object': {
                'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd',
                'metadata': {'order_id': empty_pi_order.order_id},
            }},
        })
        self.assertEqual(r_cross.status_code, 400)
        self.assertEqual(r_cross.json()['detail'], 'webhook_payment_intent_mismatch')

        # Stripe order past QUOTED with missing expected_pi_id -> 400 even with an unused PI!
        repo.transition_order(empty_pi_order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        r_missing_pi = _post_stripe_webhook(client, env, {
            'id': 'evt_p13_missing_pi',
            'type': 'payment_intent.succeeded',
            'data': {'object': {
                'id': 'pi_brand_new_999', 'amount_received': 1290, 'currency': 'usd',
                'metadata': {'order_id': empty_pi_order.order_id},
            }},
        })
        self.assertEqual(r_missing_pi.status_code, 400)
        self.assertEqual(r_missing_pi.json()['detail'], 'webhook_payment_intent_mismatch')

    def test_p1_4_two_step_partial_refund_never_recalls_non_reentrant_supplier_cancel(self):
        class _NonReentrantMock(MockEsimAdapter):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.cancel_calls = 0

            def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
                self.cancel_calls += 1
                if self.cancel_calls > 1:
                    return EsimRefundResult(
                        supplier_id=self.supplier_id,
                        supplier_order_id=supplier_order_id,
                        status='rejected',
                        refunded_amount_minor=0,
                        currency='USD',
                        credit_type='cash',
                        reason='already cancelled',
                    )
                return EsimRefundResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id=supplier_order_id,
                    status='refunded',
                    refunded_amount_minor=500,
                    currency='USD',
                    credit_type='cash',
                )

        env = _env_all_on()
        spy = _StripeSpy(env)
        repo = InMemoryOrderRepository()
        ledger = LedgerService(InMemoryLedgerStore())
        mock = _NonReentrantMock(sandbox_enabled=True, clock=lambda: NOW)

        def auth(request):
            u = request.headers.get('X-Test-User')
            return CallerIdentity(user_id=u, subject=u) if u else None

        services = CommerceServices(
            order_repo=repo,
            ledger_service=ledger,
            esim_adapters={'esim_access': mock},
            stripe_client=spy.client(),
            env_provider=lambda: env,
            auth_verifier=auth,
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW_TS,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        hdr = {'X-Test-User': 'alice'}
        oid = client.post('/v1/commerce/esim/orders', headers=hdr, json={
            'client_request_id': 'req-p14-2part',
            'offer_id': 'mock-cn-7d-5gb-hk',
            'device_compatibility_acknowledged': True,
        }).json()['order_id']
        ledger.record_commission_entry(
            order_id=oid, contract_version='v1', eligible_base_minor=1290, currency='USD',
            expected_commission_minor=200, confirmed_commission_minor=200, status='payable', now=NOW,
        )
        _post_stripe_webhook(client, env, {
            'id': 'evt_p14_paid',
            'type': 'payment_intent.succeeded',
            'data': {'object': {'id': 'pi_p0fix1_001', 'amount_received': 1290, 'currency': 'usd', 'metadata': {'order_id': oid}}},
        })
        r1 = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['fulfillment_status'], 'PARTIALLY_REFUNDED')
        self.assertEqual(mock.cancel_calls, 1)
        # 2nd refund for remaining 790 MUST succeed (200 REFUNDED) without calling upstream cancel_or_refund again!
        r2 = client.post(f'/v1/commerce/orders/{oid}/refund', headers=hdr)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['fulfillment_status'], 'REFUNDED')
        self.assertEqual(mock.cancel_calls, 1)
        self.assertEqual(len(spy.refund_requests), 2)
        self.assertEqual(spy.refund_requests[1][0]['amount'], '790')
        self.assertEqual(sum(r.confirmed_commission_minor or 0 for r in ledger.list_order_commissions(oid)), 0)

    def test_p1_5_harness_official_url_whitelist_blocks_all_6_bypass_vectors(self):
        from cj_api.commerce.harness_tools import _offer_hits_official_only

        # All 6 bypass classes MUST be rejected (_offer_hits_official_only returns True) even with is_official=True!
        bypass_offers = [
            ('protocol_relative_url', {
                'venue_id': 'beijing.palace-museum', 'is_official': True,
                'verified_source': 'https://ticket.dpm.org.cn/', 'url': '//evil.com/phish',
            }),
            ('protocol_relative_dest', {
                'venue_id': 'beijing.palace-museum', 'is_official': True,
                'verified_source': 'https://ticket.dpm.org.cn/', 'destination_url': '//evil.com/phish',
            }),
            ('userinfo_spoof', {
                'venue_id': 'beijing.palace-museum', 'is_official': True,
                'url': 'https://ticket.dpm.org.cn@evil.com/book',
            }),
            ('userinfo_on_official', {
                'venue_id': 'beijing.palace-museum', 'is_official': True,
                'url': 'https://attacker:pass@ticket.dpm.org.cn/',
            }),
            ('non_443_port', {
                'venue_id': 'beijing.palace-museum', 'is_official': True,
                'url': 'https://ticket.dpm.org.cn:8443/',
            }),
            ('path_traversal_dotdot', {
                'venue_id': 'shanghai.museum-east', 'is_official': True,
                'url': 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east/../../evil',
            }),
            ('encoded_path_traversal_and_backslash', {
                'venue_id': 'shanghai.museum-east', 'is_official': True,
                'url': 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east/%2e%2e%5cevil',
            }),
            ('prefix_segment_boundary_bypass', {
                'venue_id': 'shanghai.museum-east', 'is_official': True,
                'url': 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east-fake',
            }),
            ('mao_prefix_segment_boundary_bypass', {
                'venue_id': 'beijing.mao-mausoleum', 'is_official': True,
                'url': 'https://cpc.people.com.cn/gb/143527/143528999',
            }),
        ]
        for label, offer in bypass_offers:
            with self.subTest(bypass=label):
                self.assertTrue(_offer_hits_official_only(offer, search_category='attraction_ticket'))

        # Genuine official URLs (exact prefix, sub-path, explicit :443) remain allowed!
        legit_offers = [
            {'venue_id': 'beijing.palace-museum', 'is_official': True, 'url': 'https://ticket.dpm.org.cn/'},
            {'venue_id': 'beijing.palace-museum', 'is_official': True, 'url': 'https://ticket.dpm.org.cn:443/book'},
            {'venue_id': 'shanghai.museum-east', 'is_official': True, 'url': 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east'},
            {'venue_id': 'shanghai.museum-east', 'is_official': True, 'url': 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east/guide'},
        ]
        for offer in legit_offers:
            with self.subTest(legit=offer['url']):
                self.assertFalse(_offer_hits_official_only(offer, search_category='attraction_ticket'))

    def test_p2_hardening_stripe_httperror_missing_fields_still_unknown_sid_and_3decimal_boundaries(self):
        from cj_api.commerce.currency import decimal_amount_to_minor, format_iso4217_minor
        from cj_api.commerce.payments.stripe_checkout import StripeRefundError
        from cj_api.commerce.suppliers.esim.base import EsimOrderStatusResult

        env = _env_all_on()

        # P2-1a: Generic httpx.HTTPError (e.g. ReadError) caught as ambiguous StripeRefundError.
        def err_handler(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadError('connection reset mid-read')

        sc_err = StripeCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(err_handler)))
        with self.assertRaises(StripeRefundError) as ctx_err:
            sc_err.create_refund(
                legal_entity='HK', payment_intent_id='pi_p2_1', amount_minor=1290,
                currency='USD', order_id='co_p2_1', idempotency_key='idem-p2-err',
            )
        self.assertTrue(ctx_err.exception.ambiguous)

        # P2-1b: Stripe refund response missing explicit `amount` or `currency` fails closed (ambiguous=True).
        for missing_body in (
            {'id': 're_p2_1', 'status': 'succeeded', 'currency': 'usd'},
            {'id': 're_p2_2', 'status': 'succeeded', 'amount': 1290},
        ):
            sc_miss = StripeCheckoutClient(
                env=env,
                http_client=httpx.Client(transport=httpx.MockTransport(lambda _r, b=missing_body: httpx.Response(200, json=b))),
            )
            with self.assertRaises(StripeRefundError) as ctx_miss:
                sc_miss.create_refund(
                    legal_entity='HK', payment_intent_id='pi_p2_1', amount_minor=1290,
                    currency='USD', order_id='co_p2_1', idempotency_key='idem-p2-miss',
                )
            self.assertTrue(ctx_miss.exception.ambiguous)

        # P2-5: still_unknown reverse-lookup discovering supplier_order_id persists it immediately!
        class _StillUnknownDiscoveredMock(MockEsimAdapter):
            def lookup_order_by_client_reference(self, *, order_id: str, idempotency_key: str):
                return EsimOrderStatusResult(
                    supplier_id=self.supplier_id,
                    supplier_order_id='EA-DISCOVERED-555',
                    verdict='still_unknown',
                    activation_status='pending',
                )

        repo = InMemoryOrderRepository()
        mock_su = _StillUnknownDiscoveredMock(sandbox_enabled=True, clock=lambda: NOW)
        ord_su, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-p25-su',
                user_id='alice', subject='alice', legal_entity='HK', mode='L3',
                mor_entity='G2C_HK', supplier_id='esim_access', product_type='esim',
                gross_amount_minor=1290, currency='USD',
                disclosure_snapshot={'actual_seller': 'G2C_HK'},
                entitlement_payload={'offer_id': 'mock-cn-7d-5gb-hk', 'payment_intent_id': 'pi_p25'},
            ),
            now=NOW,
        )
        repo.transition_order(ord_su.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(ord_su.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(ord_su.order_id, now=NOW)
        repo.transition_order(ord_su.order_id, OrderStatus.UNKNOWN, now=NOW)
        services = CommerceServices(
            order_repo=repo,
            esim_adapters={'esim_access': mock_su},
            env_provider=lambda: env,
            auth_verifier=lambda req: CallerIdentity(user_id=req.headers.get('X-Test-User'), subject='alice') if req.headers.get('X-Test-User') else None,
            clock=lambda: NOW,
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))
        rec = client.get(f'/v1/commerce/orders/{ord_su.order_id}?reconcile=true', headers={'X-Test-User': 'alice'})
        self.assertEqual(rec.status_code, 200)
        self.assertEqual(rec.json()['fulfillment_status'], 'UNKNOWN')
        self.assertEqual(rec.json()['supplier_order_id'], 'EA-DISCOVERED-555')
        self.assertEqual(repo.get_order(ord_su.order_id).supplier_order_id, 'EA-DISCOVERED-555')

        # P2-6: 3-decimal ISO-4217 currency precision (KWD/BHD/OMR) end-to-end with Stripe PaymentIntent + Refund.
        self.assertEqual(decimal_amount_to_minor('12.500', currency='KWD'), 12500)
        self.assertEqual(decimal_amount_to_minor('0.001', currency='BHD'), 1)
        self.assertEqual(format_iso4217_minor(12500, 'KWD'), 'KWD 12.500')
        self.assertEqual(format_iso4217_minor(-1, 'OMR'), '-OMR 0.001')
        spy_3dec = _StripeSpy(env)
        pi_kwd = spy_3dec.client().create_payment_intent(
            legal_entity='HK', amount_minor=12500, currency='KWD',
            order_id='co_kwd_1', client_request_id='req-kwd-1',
            product_type='esim', supplier_id='esim_access',
        )
        self.assertEqual(pi_kwd.amount_minor, 12500)
        self.assertEqual(pi_kwd.currency, 'KWD')
        ref_kwd = spy_3dec.client().create_refund(
            legal_entity='HK', payment_intent_id=pi_kwd.payment_intent_id,
            amount_minor=12500, currency='KWD', order_id='co_kwd_1',
            idempotency_key='idem-kwd-1',
        )
        self.assertEqual(ref_kwd.amount_minor, 12500)
        self.assertEqual(ref_kwd.currency, 'KWD')

    def test_batch1_generic_hosts_exact_aliases_and_all_30_official_only_urls(self):
        from urllib.parse import quote
        from cj_api.commerce.affiliate.links import OFFICIAL_ONLY_RULES, match_official_only
        from cj_fact.attraction import load_rules as load_booking_rules

        # 1. All 42 official-only rules loaded; none of the shared gov/news domains leak into bare official_hosts.
        self.assertEqual(len(OFFICIAL_ONLY_RULES), 42)
        leaked = {
            'gz.gov.cn', 'www.gz.gov.cn', 'zschina.nanjing.gov.cn',
            'xinhuanet.com', 'www.xinhuanet.com', 'xhby.net', 'www.xhby.net',
            'hznews.hangzhou.com.cn', 'ctnews.com.cn', 'www.ctnews.com.cn',
            'cq.cnr.cn', 'cnr.cn', 'www.cnr.cn', 'm.tibetcti.com', 'tibetcti.com',
            'wlt.xizang.gov.cn', 'cq.gov.cn', 'www.cq.gov.cn', 'news.xmnn.cn', 'xmnn.cn',
        }
        for rule in OFFICIAL_ONLY_RULES:
            self.assertTrue(
                rule.official_hosts.isdisjoint(leaked),
                msg=f'{rule.venue_id} leaked generic host: {rule.official_hosts & leaked}',
            )

        # 2. Every one of the 42 official-exclusive booking rules is blocked by URL-only AND redirect-encoded URL.
        doc = load_booking_rules()
        exclusive = [r for r in doc['rules'] if r.get('partner_links') is False]
        self.assertEqual(len(exclusive), 42)
        for r in exclusive:
            u = r['official_channel']['url']
            self.assertIsNotNone(match_official_only(destination_url=u), msg=f'URL-only bypass: {r["id"]} -> {u}')
            wrapped = f'https://www.trip.com/redirect?url={quote(u, safe="")}'
            self.assertIsNotNone(match_official_only(destination_url=wrapped), msg=f'Redirect bypass: {r["id"]} -> {wrapped}')

        # 3. P0-3: Unrelated Guangzhou/Nanjing/news URLs on shared domains are NOT falsely blocked.
        for unrelated_url in (
            'https://wglj.gz.gov.cn/xxgk/qt/rdjyzxta/zxta/content/post_9813546.html',
            'https://www.gz.gov.cn/zwgk/unrelated.html',
            'https://zschina.nanjing.gov.cn/lyzx/202604/t20260430_5833519.html',
            'https://www.xinhuanet.com/travel/2026/unrelated.htm',
            'https://www.xhby.net/content/unrelated_article.html',
            'https://hznews.hangzhou.com.cn/chengshi/unrelated.htm',
            'https://www.ctnews.com.cn/dongtai/unrelated.html',
            'https://cq.cnr.cn/news/unrelated.shtml',
            'https://m.tibetcti.com/other_guide',
            'https://wlt.xizang.gov.cn/unrelated.html',
            'https://www.cq.gov.cn/unrelated.html',
            'https://news.xmnn.cn/unrelated.html',
        ):
            self.assertIsNone(
                match_official_only(destination_url=unrelated_url),
                msg=f'Unrelated URL falsely blocked: {unrelated_url}',
            )

        # 4. P1-2: Independent museums NOT blocked by generic substring aliases, while exact names ARE blocked.
        for indep_id, indep_zh, indep_en, indep_url in (
            ('pl_su_suzhou_bowuguan_xi', '苏州博物馆西馆', 'Suzhou Museum, West Branch', 'https://www.szmuseum.com/'),
            ('pl_gz_guangdong_meishuguan', '广东美术馆（白鹅潭馆区）', "Guangdong Museum of Art (Bai'etan)", 'https://www.gdmoa.org/visitor_guide/'),
            ('pl_nj_nanjing_gushengwu', '南京古生物博物馆', 'Nanjing Museum of Paleontology', 'https://www.nmp.ac.cn/bwggk/cgzn/'),
        ):
            self.assertIsNone(
                match_official_only(venue_id=indep_id, venue_name=indep_zh, destination_url=indep_url),
                msg=f'Independent museum ZH falsely blocked: {indep_id}',
            )
            self.assertIsNone(
                match_official_only(venue_id=indep_id, venue_name=indep_en, destination_url=indep_url),
                msg=f'Independent museum EN falsely blocked: {indep_id}',
            )
        for exact_name in ('苏州博物馆', 'Suzhou Museum', 'Guangdong Museum', 'Nanjing Museum'):
            self.assertIsNotNone(match_official_only(venue_name=exact_name), msg=f'Exact alias missed: {exact_name}')


if __name__ == '__main__':
    unittest.main()
