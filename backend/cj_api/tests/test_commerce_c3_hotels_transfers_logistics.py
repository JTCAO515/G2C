"""Unit tests for ADR-0018 Wave C3a: hotels (LiteAPI L2 + HopeGoo), transfers, SF Express."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import json
import unittest

from fastapi.testclient import TestClient
import httpx

from cj_api.commerce import registry
from cj_api.commerce.api import CallerIdentity, CommerceServices, create_commerce_app
from cj_api.commerce.orders.state_machine import BlindRetryForbiddenError, OrderStatus
from cj_api.commerce.orders.repository import CreateOrderCommand, InMemoryOrderRepository
from cj_api.commerce.payments.supplier_sdk import (
    DuplicateReceiptError,
    ReceiptDeduplicator,
    SupplierReceiptVerificationError,
    SupplierSdkReceipt,
    compute_supplier_receipt_signature,
)
from cj_api.commerce.suppliers.esim.base import (
    SupplierNotConfiguredError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
)
from cj_api.commerce.suppliers.hotels import (
    ForeignGuestAcceptance,
    HotelBookingRejectedError,
    HotelPaymentContractError,
    HotelSearchQuery,
    LateArrivalNoteRequiredError,
    LookToBookGuard,
    LookToBookQueryError,
    LookToBookRateLimitError,
    MockLiteApiAdapter,
    NuiteeLiteApiAdapter,
    TongchengHopeGooAdapter,
    compute_margin_minor,
    is_cross_midnight_arrival,
    parse_foreign_guest_acceptance,
    verify_liteapi_webhook_signature,
)
from cj_api.commerce.suppliers.logistics import (
    DeliveryWindowViolationError,
    DomesticLuggageRequest,
    InternationalParcelRequest,
    LogisticsPiiError,
    LogisticsValidationError,
    MockSfExpressAdapter,
    SUPPLIER_ID_DOMESTIC,
    SUPPLIER_ID_INTERNATIONAL,
    SfExpressAdapter,
    assert_no_logistics_prohibited_data,
)
from cj_api.commerce.suppliers.transfers import (
    CtripTtdTransferAdapter,
    FlightArrivalInfo,
    KlookTransferAdapter,
    MockTransferAdapter,
    MozioAdapter,
    NonCnContactChannel,
    TransferOffer,
    TransferSearchQuery,
    TransferValidationError,
)

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
CHECKIN = date(2026, 12, 28)
CHECKOUT = date(2026, 12, 30)
LITEAPI_SECRET = 'synthetic-liteapi-webhook-secret'
VALID_TEST_PAN = '4111' + '1111' + '1111' + '1111'


def _clock() -> datetime:
    return NOW


def _hotel_query(**overrides) -> HotelSearchQuery:
    defaults = dict(
        city='Shanghai',
        checkin=CHECKIN,
        checkout=CHECKOUT,
        adults=2,
        children=0,
        currency='USD',
    )
    defaults.update(overrides)
    return HotelSearchQuery(**defaults)


def _signed_liteapi_receipt(
    *,
    order_id: str,
    amount_minor: int,
    currency: str = 'USD',
    receipt_id: str = 'txn_lite_001',
    mor_entity: str = 'Nuitee',
    supplier_id: str = 'nuitee_liteapi',
    secret: str = LITEAPI_SECRET,
) -> SupplierSdkReceipt:
    unsigned = SupplierSdkReceipt(
        supplier_id=supplier_id,
        receipt_id=receipt_id,
        order_id=order_id,
        mode='L2',
        mor_entity=mor_entity,
        amount_minor=amount_minor,
        currency=currency,
        status='succeeded',
    )
    sig = compute_supplier_receipt_signature(unsigned, secret)
    return SupplierSdkReceipt(
        supplier_id=unsigned.supplier_id,
        receipt_id=unsigned.receipt_id,
        order_id=unsigned.order_id,
        mode=unsigned.mode,
        mor_entity=unsigned.mor_entity,
        amount_minor=unsigned.amount_minor,
        currency=unsigned.currency,
        status=unsigned.status,
        signature=sig,
    )


def _flight(**overrides) -> FlightArrivalInfo:
    defaults = dict(
        flight_number='MU5101',
        departure_date=date(2026, 12, 27),
        arrival_date=date(2026, 12, 28),
        arrival_local_time='00:35',
        crosses_midnight=True,
    )
    defaults.update(overrides)
    return FlightArrivalInfo(**defaults)


def _domestic_luggage_req(**overrides) -> DomesticLuggageRequest:
    defaults = dict(
        origin_city='Shanghai',
        destination_city='Shanghai',
        sender_location_name='Bund Harbor Hotel Front Desk',
        receiver_location_name='PVG T2 Departures Luggage Desk',
        sender_handover_note='Hand over at main lobby concierge counter under booking reference.',
        receiver_handover_note='Hold at airport luggage service counter for passenger pickup.',
        bag_count=2,
        total_weight_kg=28.5,
        pickup_at=NOW + timedelta(hours=2),
        promised_delivery_at=NOW + timedelta(hours=6),
        checkout_at=NOW + timedelta(hours=8),
        remark='Handle upright.',
    )
    defaults.update(overrides)
    return DomesticLuggageRequest(**defaults)


def _intl_parcel_req(**overrides) -> InternationalParcelRequest:
    defaults = dict(
        origin_city='Guangzhou',
        destination_country='US',
        weight_kg=3.2,
        declared_category='tea_and_souvenirs',
        item_description='Packaged green tea tins and silk scarf gift box',
        declared_value_minor=68000,
        currency='CNY',
        sender_handover_note='Front desk pickup before noon.',
    )
    defaults.update(overrides)
    return InternationalParcelRequest(**defaults)


def _auth_headers(user_id: str = 'user-alice') -> dict[str, str]:
    return {'X-Test-User': user_id}


def _make_app(
    *,
    env: dict[str, str],
    hotel_adapters=None,
    transfer_adapters=None,
    logistics_adapters=None,
) -> TestClient:
    def _safe_verifier(request):
        uid = request.headers.get('X-Test-User')
        if not uid:
            return None  # type: ignore[return-value]
        return CallerIdentity(user_id=uid, subject=uid)

    services = CommerceServices(
        hotel_adapters=hotel_adapters or {},
        transfer_adapters=transfer_adapters or {},
        logistics_adapters=logistics_adapters or {},
        env_provider=lambda: env,
        auth_verifier=_safe_verifier,
        clock=_clock,
        sandbox_mode=True,
    )
    return TestClient(create_commerce_app(services))


class HotelLiteApiAndLookToBookTests(unittest.TestCase):
    def test_foreign_guest_acceptance_fail_closed(self):
        # Strictly allows only 'verified' (with source + timestamp) or 'unknown'.
        for bad in ('yes', 'true', 'friendly', 'assumed', 'likely', 'no'):
            with self.assertRaises(ValueError):
                ForeignGuestAcceptance(status=bad)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            ForeignGuestAcceptance(status='verified', source='', verified_at=NOW)
        with self.assertRaises(ValueError):
            ForeignGuestAcceptance(status='verified', source='desk_call', verified_at=None)
        with self.assertRaises(ValueError):
            ForeignGuestAcceptance(status='verified', source='desk_call', verified_at=NOW.replace(tzinfo=None))

        # Untrusted parser always fails closed to 'unknown' when proof is missing, vague, or future-dated.
        self.assertEqual(parse_foreign_guest_acceptance('yes', source='blog', verified_at=NOW, now=NOW).status, 'unknown')
        self.assertEqual(parse_foreign_guest_acceptance('verified', source=None, verified_at=NOW, now=NOW).status, 'unknown')
        self.assertEqual(
            parse_foreign_guest_acceptance('verified', source='desk', verified_at=NOW + timedelta(days=1), now=NOW).status,
            'unknown',
        )
        ok = parse_foreign_guest_acceptance(
            'verified',
            source='liteapi_property_policy',
            verified_at='2026-12-20',
            now=NOW,
        )
        self.assertEqual(ok.status, 'verified')
        self.assertEqual(ok.to_dict()['verified_date'], '2026-12-20')

    def test_look_to_book_guard_blocks_vague_dates_and_rate_limits(self):
        # Vague/empty city rejected.
        for bad_city in ('', '*', 'China', '全国', 'anywhere', 'a'):
            with self.assertRaises(LookToBookQueryError):
                _hotel_query(city=bad_city)
        # checkin >= checkout rejected.
        with self.assertRaises(LookToBookQueryError):
            _hotel_query(checkin=CHECKIN, checkout=CHECKIN)
        with self.assertRaises(LookToBookQueryError):
            _hotel_query(checkin=CHECKOUT, checkout=CHECKIN)
        # adults < 1 rejected.
        with self.assertRaises(LookToBookQueryError):
            _hotel_query(adults=0)

        guard = LookToBookGuard(max_nights=14, per_session_limit=2, per_subject_limit=3, clock=_clock)
        with self.assertRaises(LookToBookQueryError):
            guard.check_and_record_search(
                _hotel_query(checkout=CHECKIN + timedelta(days=20)),
                session_id='s1',
                subject_id='u1',
            )
        with self.assertRaises(LookToBookQueryError):
            guard.check_and_record_search(
                _hotel_query(checkin=date(2026, 12, 20), checkout=date(2026, 12, 22)),
                session_id='s1',
                subject_id='u1',
            )
        guard.check_and_record_search(_hotel_query(), session_id='s1', subject_id='u1')
        guard.check_and_record_search(_hotel_query(), session_id='s1', subject_id='u1')
        with self.assertRaises(LookToBookRateLimitError) as ctx:
            guard.check_and_record_search(_hotel_query(), session_id='s1', subject_id='u1')
        self.assertGreaterEqual(ctx.exception.retry_after_seconds, 1)
        # Subject limit blocks switching session_id to bypass quota.
        guard.check_and_record_search(_hotel_query(), session_id='s2', subject_id='u1')
        with self.assertRaises(LookToBookRateLimitError):
            guard.check_and_record_search(_hotel_query(), session_id='s3', subject_id='u1')
        guard.record_book()
        self.assertEqual(guard.stats()['look_count'], 3)
        self.assertEqual(guard.stats()['book_count'], 1)

    def test_cross_midnight_late_arrival_requires_note(self):
        self.assertTrue(is_cross_midnight_arrival('23:00'))
        self.assertTrue(is_cross_midnight_arrival('01:15'))
        self.assertTrue(is_cross_midnight_arrival('05:00'))
        self.assertFalse(is_cross_midnight_arrival('14:30'))
        self.assertFalse(is_cross_midnight_arrival('22:59'))

        adapter = MockLiteApiAdapter(sandbox_enabled=True, clock=_clock)
        late_q = _hotel_query(estimated_arrival_local_time='23:45')
        offers = adapter.search_rates(late_q, session_id='late-s', subject_id='u1')
        self.assertTrue(offers[0].late_arrival_risk)
        with self.assertRaises(LateArrivalNoteRequiredError):
            adapter.prebook(offers[0], client_request_id='pbk-no-note')
        prebook = adapter.prebook(
            offers[0],
            client_request_id='pbk-with-note',
            late_arrival_note='Flight lands 23:10; arriving 00:30 next day, please hold room.',
        )
        self.assertTrue(prebook.late_arrival_risk)
        self.assertTrue(prebook.use_payment_sdk)

    def test_liteapi_and_hopegoo_fail_closed_without_keys(self):
        mock_unarmed = False
        with self.assertRaises(SupplierNotConfiguredError):
            MockLiteApiAdapter(sandbox_enabled=mock_unarmed)

        lite = NuiteeLiteApiAdapter(env={}, clock=_clock)
        with self.assertRaises(SupplierNotConfiguredError):
            lite.search_rates(_hotel_query(), session_id='s1', subject_id='u1')
        with self.assertRaises(SupplierNotConfiguredError):
            verify_liteapi_webhook_signature(b'{}', 'abc', env={})

        # Invalid margin bps fails closed.
        bad_margin = NuiteeLiteApiAdapter(
            env={
                'CJ_LITEAPI_API_KEY': 'sk_test',
                'CJ_LITEAPI_WEBHOOK_SECRET': LITEAPI_SECRET,
                'CJ_LITEAPI_DEFAULT_MARGIN_BPS': '9999',
            },
            clock=_clock,
        )
        with self.assertRaises(SupplierNotConfiguredError):
            bad_margin.search_rates(_hotel_query(), session_id='s1', subject_id='u1')

        # Missing webhook secret fails closed BEFORE search_rates or prebook hits upstream.
        called = {'count': 0}

        def count_handler(request: httpx.Request) -> httpx.Response:
            called['count'] += 1
            return httpx.Response(200, json={'data': []})

        no_secret = NuiteeLiteApiAdapter(
            env={'CJ_LITEAPI_API_KEY': 'sk_test', 'CJ_LITEAPI_BASE_URL': 'https://liteapi.example.invalid/v3.0'},
            http_client=httpx.Client(transport=httpx.MockTransport(count_handler)),
            clock=_clock,
        )
        with self.assertRaises(SupplierNotConfiguredError):
            no_secret.search_rates(_hotel_query(), session_id='s-nosec', subject_id='u1')
        mock_offer = MockLiteApiAdapter(sandbox_enabled=True, clock=_clock).search_rates(
            _hotel_query(), session_id='s-mock', subject_id='u1',
        )[0]
        with self.assertRaises(SupplierNotConfiguredError):
            no_secret.prebook(mock_offer, client_request_id='pb-nosec')
        self.assertEqual(called['count'], 0)

        # Unified mor_entity matches registry.DEFAULT_CAPABILITY_MATRIX.
        reg_rule = registry.CapabilityRegistry().lookup('nuitee_liteapi', 'hotel', 'ios_native', 'HK')
        self.assertIsNotNone(reg_rule)
        self.assertEqual(reg_rule.mor_entity, NuiteeLiteApiAdapter.mor_entity)
        self.assertEqual(NuiteeLiteApiAdapter.mor_entity, 'Nuitee')

        # Tongcheng / HopeGoo CN_GZ slot fails closed if ANY of the 3 env vars is missing.
        for partial_env in (
            {},
            {'CJ_TONGCHENG_APP_ID': 'app', 'CJ_TONGCHENG_APP_SECRET': 'sec'},
            {'CJ_TONGCHENG_APP_ID': 'app', 'CJ_TONGCHENG_BASE_URL': 'https://hopegoo.example.invalid'},
        ):
            tc = TongchengHopeGooAdapter(env=partial_env, clock=_clock)
            with self.assertRaises(SupplierNotConfiguredError):
                tc.search_rates(_hotel_query(), session_id='s1', subject_id='u1')

    def test_liteapi_l2_flow_margin_use_payment_sdk_receipt_and_5xx_unknown(self):
        captured: list[tuple[str, str, dict]] = []
        book_status = {'code': 200}

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8')) if request.content else {}
            captured.append((request.method, request.url.path, body))
            if request.url.path.endswith('/hotels/rates'):
                return httpx.Response(
                    200,
                    json={
                        'data': [
                            {
                                'hotelId': 'h_exp',
                                'name': 'Grand Bund Palace',
                                'foreignGuestAcceptance': {
                                    'status': 'verified',
                                    'source': 'property_email',
                                    'verified_at': '2026-12-20T08:00:00Z',
                                },
                                'roomTypes': [
                                    {
                                        'rates': [
                                            {
                                                'offerId': 'off_1',
                                                'name': 'King Room',
                                                'retailRate': {
                                                    'total': [{'amount': '200.00', 'currency': 'USD'}],
                                                    'taxesAndFees': [{'amount': '20.00', 'currency': 'USD', 'included': True}],
                                                },
                                                'cancellationPolicies': {'summary': 'Free cancel 48h'},
                                            }
                                        ]
                                    }
                                ],
                            },
                            {
                                'hotelId': 'h_cheap',
                                'name': 'Budget Inn',
                                'foreignGuestAcceptance': {'status': 'yes', 'source': 'guess'},
                                'roomTypes': [
                                    {
                                        'rates': [
                                            {
                                                'offerId': 'off_2',
                                                'name': 'Twin Room',
                                                'retailRate': {
                                                    'total': [{'amount': '100.00', 'currency': 'USD'}],
                                                    'taxesAndFees': [],
                                                },
                                            }
                                        ]
                                    }
                                ],
                            },
                        ]
                    },
                )
            if request.url.path.endswith('/prebook'):
                return httpx.Response(
                    200,
                    json={
                        'data': {
                            'prebookId': 'pb_123',
                            'usePaymentSdk': True,
                            'price': '200.00',
                            'currency': 'USD',
                            'transactionId': 'txn_lite_001',
                            'secretKey': 'sdk_sec_xyz',
                        }
                    },
                )
            if request.url.path.endswith('/book'):
                if book_status['code'] >= 500:
                    return httpx.Response(book_status['code'], json={'error': 'gateway_error'})
                return httpx.Response(
                    200,
                    json={
                        'data': {
                            'bookingId': 'bk_999',
                            'status': 'CONFIRMED',
                            'currency': 'USD',
                            'hotelConfirmationCode': 'HCONF123',
                        }
                    },
                )
            if request.url.path.endswith('/bookings/bk_999'):
                if request.method == 'GET':
                    return httpx.Response(200, json={'data': {'status': 'CONFIRMED', 'hotelConfirmationCode': 'HCONF123'}})
                return httpx.Response(200, json={'data': {'refundAmount': '224.00', 'currency': 'USD'}})
            return httpx.Response(404)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        env = {
            'CJ_LITEAPI_API_KEY': 'lite-test-key',
            'CJ_LITEAPI_BASE_URL': 'https://liteapi.example.invalid/v3.0',
            'CJ_LITEAPI_WEBHOOK_SECRET': LITEAPI_SECRET,
            'CJ_LITEAPI_DEFAULT_MARGIN_BPS': '1200',  # 12%
        }
        adapter = NuiteeLiteApiAdapter(env=env, http_client=client, clock=_clock, backoff_seconds=0)
        offers = adapter.search_rates(_hotel_query(), session_id='s1', subject_id='u1')
        # Neutral sort: cheaper hotel first; invalid 'yes' downgraded to 'unknown'.
        self.assertEqual([o.hotel_id for o in offers], ['h_cheap', 'h_exp'])
        self.assertEqual(offers[0].foreign_guest_acceptance.status, 'unknown')
        self.assertEqual(offers[1].foreign_guest_acceptance.status, 'verified')
        # Single markup (option a): upstream always receives margin=0; local margin applied ONCE.
        self.assertEqual(offers[1].net_amount_minor, 20000)
        self.assertEqual(offers[1].margin_bps, 1200)
        self.assertEqual(offers[1].margin_amount_minor, compute_margin_minor(20000, 1200))
        self.assertEqual(offers[1].gross_amount_minor, 22400)
        self.assertNotEqual(offers[1].gross_amount_minor, 25088)
        self.assertEqual(captured[0][2]['margin'], 0)

        prebook = adapter.prebook(offers[1], client_request_id='req-pb-1')
        self.assertTrue(captured[1][2]['usePaymentSdk'])
        self.assertEqual(captured[1][2]['margin'], 0)
        self.assertEqual(prebook.mor_entity, 'Nuitee')
        self.assertEqual(prebook.gross_amount_minor, 22400)
        self.assertFalse(prebook.price_changed)
        self.assertEqual(prebook.price_delta_minor, 0)
        self.assertEqual(prebook.payment_sdk_session['transactionId'], 'txn_lite_001')

        # Forged G2C MoR receipt must be rejected by supplier_sdk verification.
        bad_mor = _signed_liteapi_receipt(order_id='co_h1', amount_minor=22400, mor_entity='G2C_HK')
        with self.assertRaises(SupplierReceiptVerificationError):
            adapter.book(
                'co_h1', prebook, client_request_id='req-b-bad',
                guest_name='Jane Doe', guest_email='jane@example.invalid', payment_receipt=bad_mor,
            )

        # Valid receipt with 5xx on /book -> SupplierTimeoutUnknownError (no blind retry!).
        dedup = ReceiptDeduplicator()
        good_receipt = _signed_liteapi_receipt(order_id='co_h1', amount_minor=22400)
        book_status['code'] = 502
        book_calls_before = sum(1 for _, p, _ in captured if p.endswith('/book'))
        with self.assertRaises(SupplierTimeoutUnknownError):
            adapter.book(
                'co_h1', prebook, client_request_id='req-b-502',
                guest_name='Jane Doe', guest_email='jane@example.invalid',
                payment_receipt=good_receipt, deduplicator=dedup,
            )
        book_calls_after = sum(1 for _, p, _ in captured if p.endswith('/book'))
        self.assertEqual(book_calls_after - book_calls_before, 1)

        # State machine invariant: UNKNOWN forbids blind retry.
        repo = InMemoryOrderRepository()
        order, _ = repo.create_order(
            CreateOrderCommand(
                client_request_id='req-b-502', user_id='u1', legal_entity='HK', mode='L2',
                mor_entity='Nuitee', supplier_id='nuitee_liteapi', product_type='hotel',
                gross_amount_minor=22400, currency='USD', disclosure_snapshot={'is_partner': True},
            ),
            now=NOW,
        )
        repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.PAID, now=NOW)
        repo.attempt_booking(order.order_id, now=NOW)
        repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=NOW)
        with self.assertRaises(BlindRetryForbiddenError):
            repo.attempt_booking(order.order_id, now=NOW)

        # Replaying same receipt on a different order raises DuplicateReceiptError.
        with self.assertRaises(DuplicateReceiptError):
            adapter.book(
                'co_h2', prebook, client_request_id='req-b-dup',
                guest_name='Jane Doe', guest_email='jane@example.invalid',
                payment_receipt=_signed_liteapi_receipt(order_id='co_h2', amount_minor=22400, receipt_id='txn_lite_001'),
                deduplicator=dedup,
            )

        # 200 OK path + get_booking + cancel_booking.
        book_status['code'] = 200
        receipt_ok = _signed_liteapi_receipt(order_id='co_h3', amount_minor=22400, receipt_id='txn_lite_002')
        booked = adapter.book(
            'co_h3', prebook, client_request_id='req-b-ok',
            guest_name='Jane Doe', guest_email='jane@example.invalid',
            payment_receipt=receipt_ok, deduplicator=dedup,
        )
        self.assertEqual(booked.status, 'confirmed')
        self.assertEqual(booked.confirmation_code, 'HCONF123')
        self.assertEqual(adapter.get_booking('bk_999').verdict, 'confirmed')
        cancelled = adapter.cancel_booking('bk_999')
        self.assertEqual(cancelled.status, 'cancelled')
        self.assertEqual(cancelled.refunded_amount_minor, 22400)

        # Webhook HMAC verification.
        raw_webhook = b'{"event":"booking.confirmed","id":"bk_999"}'
        valid_sig = hmac.new(LITEAPI_SECRET.encode('utf-8'), raw_webhook, hashlib.sha256).hexdigest()
        self.assertTrue(verify_liteapi_webhook_signature(raw_webhook, f'sha256={valid_sig}', env=env))
        self.assertFalse(verify_liteapi_webhook_signature(raw_webhook, 'deadbeef', env=env))


    def test_liteapi_prebook_rejects_disabled_payment_sdk(self):
        adapter_mock = MockLiteApiAdapter(sandbox_enabled=True, clock=_clock)
        offer = adapter_mock.search_rates(_hotel_query(), session_id='s', subject_id='u')[0]
        env = {
            'CJ_LITEAPI_API_KEY': 'k',
            'CJ_LITEAPI_BASE_URL': 'https://liteapi.example.invalid/v3.0',
            'CJ_LITEAPI_WEBHOOK_SECRET': LITEAPI_SECRET,
        }
        bad_payloads = (
            {'prebookId': 'pb_false', 'usePaymentSdk': False, 'price': '100.00', 'currency': 'USD', 'transactionId': 't1', 'secretKey': 's1'},
            {'prebookId': 'pb_missing_flag', 'price': '100.00', 'currency': 'USD', 'transactionId': 't1', 'secretKey': 's1'},
            {'prebookId': 'pb_no_txn', 'usePaymentSdk': True, 'price': '100.00', 'currency': 'USD', 'secretKey': 's1'},
            {'prebookId': 'pb_no_secret', 'usePaymentSdk': True, 'price': '100.00', 'currency': 'USD', 'transactionId': '   '},
        )
        for payload in bad_payloads:
            def handler(request: httpx.Request, body=payload) -> httpx.Response:
                return httpx.Response(200, json={'data': body})

            live = NuiteeLiteApiAdapter(
                env=env,
                http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                clock=_clock,
            )
            with self.assertRaises(HotelPaymentContractError):
                live.prebook(offer, client_request_id='req-bad-sdk')

        # Excessive price jump (e.g. 999.00 vs net_amount_minor) rejected; small drift (<=5%) flagged.
        def spike_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={'data': {
                'prebookId': 'pb_spike', 'usePaymentSdk': True, 'price': '999.00',
                'currency': 'USD', 'transactionId': 't1', 'secretKey': 's1',
            }})

        live_spike = NuiteeLiteApiAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(spike_handler)),
            clock=_clock,
        )
        with self.assertRaises(HotelBookingRejectedError):
            live_spike.prebook(offer, client_request_id='req-spike')

        drifted_net = f'{(offer.net_amount_minor + 200) / 100:.2f}'

        def small_drift_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={'data': {
                'prebookId': 'pb_drift', 'paymentSdkEnabled': True, 'price': drifted_net,
                'currency': 'USD', 'transactionId': 't1', 'secretKey': 's1',
            }})

        live_drift = NuiteeLiteApiAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(small_drift_handler)),
            clock=_clock,
        )
        drifted = live_drift.prebook(offer, client_request_id='req-drift')
        self.assertTrue(drifted.price_changed)
        self.assertGreater(drifted.price_delta_minor, 0)

    def test_look_to_book_guard_evicts_expired_and_caps_buckets(self):
        now_box = {'t': NOW}
        guard = LookToBookGuard(
            per_session_limit=1,
            per_subject_limit=100,
            window_seconds=1.0,
            max_buckets=3,
            clock=lambda: now_box['t'],
        )
        for i in range(5):
            guard.check_and_record_search(_hotel_query(), session_id=f's-{i}', subject_id=f'u-{i}')
        # Bounded even before window expires.
        self.assertLessEqual(len(guard._session_buckets), 3)
        self.assertLessEqual(len(guard._subject_buckets), 3)

        # After window expires, all stale buckets are pruned on next call.
        now_box['t'] = NOW + timedelta(hours=1)
        guard.check_and_record_search(_hotel_query(), session_id='s-new', subject_id='u-new')
        self.assertEqual(len(guard._session_buckets), 1)
        self.assertEqual(len(guard._subject_buckets), 1)

        # Rate-limited duplicate does not leak extra buckets.
        with self.assertRaises(LookToBookRateLimitError):
            guard.check_and_record_search(_hotel_query(), session_id='s-new', subject_id='u-new')
        self.assertEqual(len(guard._session_buckets), 1)
        self.assertEqual(len(guard._subject_buckets), 1)

    def test_hopegoo_status_mapping_currency_network_error_and_path_validation(self):
        tc_env = {
            'CJ_TONGCHENG_APP_ID': 'app',
            'CJ_TONGCHENG_APP_SECRET': 'sec',
            'CJ_TONGCHENG_BASE_URL': 'https://hopegoo.example.invalid',
        }
        # Malformed offer (empty hotel_name) wrapped as SupplierProtocolError (HTTP 502, not 400).
        tc_bad = TongchengHopeGooAdapter(
            env=tc_env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
                'offers': [{'offer_id': 'o1', 'hotel_id': 'h1', 'hotel_name': '', 'net_amount_minor': 10000, 'currency': 'CNY'}],
            }))),
            clock=_clock,
        )
        with self.assertRaises(SupplierProtocolError):
            tc_bad.search_rates(_hotel_query(currency='CNY'), session_id='s1', subject_id='u1')

        # Happy search + prebook + non-confirmed statuses + currency mismatch + whitespace client_request_id.
        tc_ok = TongchengHopeGooAdapter(
            env=tc_env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: (
                httpx.Response(200, json={'offers': [{
                    'offer_id': 'hg1', 'hotel_id': 'h1', 'hotel_name': 'GZ River Hotel',
                    'net_amount_minor': 10000, 'currency': 'CNY',
                }]}) if req.url.path.endswith('/rates') else
                httpx.Response(200, json={'prebook_id': 'hgpb1'}) if req.url.path.endswith('/prebook') else
                httpx.Response(200, json={'booking_id': 'hgbk1', 'status': 'PENDING', 'currency': 'CNY'})
            ))),
            clock=_clock,
        )
        offer = tc_ok.search_rates(_hotel_query(currency='CNY'), session_id='s2', subject_id='u1')[0]
        pb = tc_ok.prebook(offer, client_request_id='hg-pb-1')
        unsigned = SupplierSdkReceipt(
            supplier_id='tongcheng_hopegoo', receipt_id='hgr1', order_id='co_hg1',
            mode='L2', mor_entity='HopeGoo', amount_minor=pb.gross_amount_minor, currency='CNY', status='succeeded',
        )
        receipt = SupplierSdkReceipt(
            **{**unsigned.__dict__, 'signature': compute_supplier_receipt_signature(unsigned, 'sec')}
        )
        with self.assertRaises(ValueError):
            tc_ok.book('co_hg1', pb, client_request_id='   ', guest_name='Alice Lee', guest_email='a@example.invalid', payment_receipt=receipt)
        booked = tc_ok.book('co_hg1', pb, client_request_id='hg-b-1', guest_name='Alice Lee', guest_email='a@example.invalid', payment_receipt=receipt)
        self.assertEqual(booked.status, 'pending')

        tc_bad_cur = TongchengHopeGooAdapter(
            env=tc_env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
                200, json={'booking_id': 'hgbk2', 'status': 'CONFIRMED', 'currency': 'USD'},
            ))),
            clock=_clock,
        )
        with self.assertRaises(SupplierProtocolError):
            tc_bad_cur.book('co_hg1', pb, client_request_id='hg-b-2', guest_name='Alice Lee', guest_email='a@example.invalid', payment_receipt=receipt)

        # ReadError -> SupplierTimeoutUnknownError; ConnectError -> SupplierProtocolError; bad path rejected.
        def read_err(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadError('connection reset', request=request)

        def conn_err(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError('refused', request=request)

        tc_read = TongchengHopeGooAdapter(env=tc_env, http_client=httpx.Client(transport=httpx.MockTransport(read_err)), clock=_clock)
        with self.assertRaises(SupplierTimeoutUnknownError):
            tc_read.prebook(offer, client_request_id='hg-re')
        tc_conn = TongchengHopeGooAdapter(env=tc_env, http_client=httpx.Client(transport=httpx.MockTransport(conn_err)), clock=_clock)
        with self.assertRaises(SupplierProtocolError):
            tc_conn.prebook(offer, client_request_id='hg-ce')
        for bad_id in ('', '   ', '.', '..', '../admin', 'a/b', 'a\\b', 'a\nb'):
            with self.assertRaises(ValueError):
                tc_ok.get_booking(bad_id)
            with self.assertRaises(ValueError):
                tc_ok.cancel_booking(bad_id)

        lite_env = {
            'CJ_LITEAPI_API_KEY': 'k',
            'CJ_LITEAPI_BASE_URL': 'https://liteapi.example.invalid/v3.0',
            'CJ_LITEAPI_WEBHOOK_SECRET': LITEAPI_SECRET,
        }
        lite_offer = MockLiteApiAdapter(sandbox_enabled=True, clock=_clock).search_rates(
            _hotel_query(), session_id='s3', subject_id='u1',
        )[0]
        lite_read = NuiteeLiteApiAdapter(env=lite_env, http_client=httpx.Client(transport=httpx.MockTransport(read_err)), clock=_clock)
        with self.assertRaises(SupplierTimeoutUnknownError):
            lite_read.prebook(lite_offer, client_request_id='lite-re')
        for bad_id in ('', '   ', '.', '..', '../admin', 'a\nb'):
            with self.assertRaises(ValueError):
                lite_read.get_booking(bad_id)
            with self.assertRaises(ValueError):
                lite_read.cancel_booking(bad_id)


class TransferAdaptersTests(unittest.TestCase):
    def test_transfer_mandatory_field_validation(self):
        # Inconsistent crosses_midnight rejected.
        with self.assertRaises(TransferValidationError):
            _flight(departure_date=date(2026, 12, 27), arrival_date=date(2026, 12, 28), crosses_midnight=False)
        with self.assertRaises(TransferValidationError):
            _flight(departure_date=date(2026, 12, 28), arrival_date=date(2026, 12, 28), crosses_midnight=True)
        # Landing before departure rejected.
        with self.assertRaises(TransferValidationError):
            _flight(departure_date=date(2026, 12, 29), arrival_date=date(2026, 12, 28), crosses_midnight=True)

        valid_flight = _flight()
        self.assertTrue(valid_flight.late_arrival_hotel_hold_risk)

        base_kwargs = dict(
            offer_id='t1', supplier_id='mozio', mode='L2', mor_entity='Mozio', legal_entity='HK',
            vehicle_class='Sedan', airport_code='PVG', dropoff_area='Bund', direction='airport_to_city',
            flight=valid_flight, free_wait_minutes=60, passengers=2, luggage_pieces=3,
            non_cn_contact_channel=NonCnContactChannel(channel_type='whatsapp', instruction='WhatsApp dispatch active.'),
            support_24x7_en='+852-0000-0101', price_minor=4500, taxes_and_fees_minor=0, currency='USD',
            cancellation_summary='Free cancel 24h.', quoted_at=NOW, expires_at=NOW + timedelta(minutes=15),
        )
        # Negative or bool free_wait_minutes rejected.
        for bad_wait in (-1, True, '60'):
            with self.assertRaises(TransferValidationError):
                TransferOffer(**{**base_kwargs, 'free_wait_minutes': bad_wait})
        # Missing non_cn_contact_channel rejected.
        with self.assertRaises(TransferValidationError):
            TransferOffer(**{**base_kwargs, 'non_cn_contact_channel': None})
        # Missing 24/7 English support rejected.
        with self.assertRaises(TransferValidationError):
            TransferOffer(**{**base_kwargs, 'support_24x7_en': '   '})
        # Invalid passengers / negative luggage rejected.
        with self.assertRaises(TransferValidationError):
            TransferOffer(**{**base_kwargs, 'passengers': 0})
        with self.assertRaises(TransferValidationError):
            TransferOffer(**{**base_kwargs, 'luggage_pieces': -1})
        # Offer with zero free wait (0 >= 0) is valid.
        zero_wait = TransferOffer(**{**base_kwargs, 'free_wait_minutes': 0})
        self.assertEqual(zero_wait.free_wait_minutes, 0)

    def test_transfer_adapters_fail_closed_and_5xx_unknown(self):
        query = TransferSearchQuery(
            airport_code='PVG', dropoff_area='People Square', flight=_flight(),
            passengers=2, luggage_pieces=2, currency='USD',
        )
        for cls in (MozioAdapter, CtripTtdTransferAdapter, KlookTransferAdapter):
            with self.assertRaises(SupplierNotConfiguredError):
                cls(env={}, clock=_clock).search_transfers(query)

        with self.assertRaises(SupplierNotConfiguredError):
            MockTransferAdapter(sandbox_enabled=False)

        # 503 on booking raises SupplierTimeoutUnknownError across Mozio / Ctrip TTD / Klook.
        def err_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, json={'error': 'upstream_timeout'})

        client = httpx.Client(transport=httpx.MockTransport(err_handler))
        mock_trf = MockTransferAdapter(sandbox_enabled=True, clock=_clock)
        offer = mock_trf.search_transfers(query)[0]

        configured_adapters = (
            MozioAdapter(
                env={'CJ_MOZIO_API_KEY': 'k', 'CJ_MOZIO_BASE_URL': 'https://mozio.example.invalid'},
                http_client=client, clock=_clock, backoff_seconds=0,
            ),
            CtripTtdTransferAdapter(
                env={
                    'CJ_CTRIP_TTD_APP_KEY': 'k', 'CJ_CTRIP_TTD_APP_SECRET': 's',
                    'CJ_CTRIP_TTD_BASE_URL': 'https://ctrip.example.invalid',
                },
                http_client=client, clock=_clock, backoff_seconds=0,
            ),
            KlookTransferAdapter(
                env={'CJ_KLOOK_API_KEY': 'k', 'CJ_KLOOK_BASE_URL': 'https://klook.example.invalid'},
                http_client=client, clock=_clock, backoff_seconds=0,
            ),
        )
        for adapter in configured_adapters:
            with self.assertRaises(SupplierTimeoutUnknownError):
                adapter.book_transfer(
                    'co_t1', offer, client_request_id='req-t-503',
                    lead_passenger_name='John Smith', contact_handle='wa:+14155550199', has_cn_phone=False,
                )

    def test_transfer_missing_price_status_mapping_read_error_and_path_guard(self):
        query = TransferSearchQuery(
            airport_code='PVG', dropoff_area='The Bund', flight=_flight(),
            passengers=2, luggage_pieces=2, currency='USD',
        )
        env = {'CJ_MOZIO_API_KEY': 'k', 'CJ_MOZIO_BASE_URL': 'https://mozio.example.invalid'}
        offer = MockTransferAdapter(sandbox_enabled=True, clock=_clock).search_transfers(query)[0]

        # Missing price_minor/price MUST raise SupplierProtocolError (never fabricate $0.00).
        mozio_no_price = MozioAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
                'offers': [{
                    'offer_id': 'o1', 'free_wait_minutes': 60,
                    'non_cn_contact_channel': {'channel_type': 'whatsapp', 'instruction': 'WA active'},
                    'support_24x7_en': '+852-0000-0101', 'currency': 'USD',
                }],
            }))),
            clock=_clock,
        )
        with self.assertRaises(SupplierProtocolError):
            mozio_no_price.search_transfers(query)

        # Malformed offer (missing support_24x7_en) wrapped as SupplierProtocolError (502, not 400).
        mozio_bad_offer = MozioAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
                'offers': [{
                    'offer_id': 'o1', 'price_minor': 5000, 'free_wait_minutes': 60,
                    'non_cn_contact_channel': {'channel_type': 'whatsapp', 'instruction': 'WA active'},
                    'support_24x7_en': '', 'currency': 'USD',
                }],
            }))),
            clock=_clock,
        )
        with self.assertRaises(SupplierProtocolError):
            mozio_bad_offer.search_transfers(query)

        # Book status mapping (PENDING/FAILED/missing -> unknown), currency mismatch, whitespace client_request_id.
        for upstream_body, expected_status in (
            ({'reservation_id': 'r1', 'status': 'PENDING', 'currency': 'USD'}, 'pending'),
            ({'reservation_id': 'r2', 'status': 'FAILED', 'currency': 'USD'}, 'failed'),
            ({'reservation_id': 'r3', 'currency': 'USD'}, 'unknown'),
            ({'reservation_id': 'r4', 'status': 'CONFIRMED', 'currency': 'USD'}, 'confirmed'),
        ):
            mozio_book = MozioAdapter(
                env=env,
                http_client=httpx.Client(transport=httpx.MockTransport(lambda req, b=upstream_body: httpx.Response(200, json=b))),
                clock=_clock,
            )
            res = mozio_book.book_transfer(
                'co_t1', offer, client_request_id='req-t-s',
                lead_passenger_name='Jane Doe', contact_handle='wa:+14155550101',
            )
            self.assertEqual(res.status, expected_status)

        mozio_cur = MozioAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
                200, json={'reservation_id': 'r5', 'status': 'CONFIRMED', 'currency': 'EUR'},
            ))),
            clock=_clock,
        )
        with self.assertRaises(SupplierProtocolError):
            mozio_cur.book_transfer(
                'co_t1', offer, client_request_id='req-t-cur',
                lead_passenger_name='Jane Doe', contact_handle='wa:+14155550101',
            )
        with self.assertRaises(TransferValidationError):
            mozio_cur.book_transfer(
                'co_t1', offer, client_request_id='   ',
                lead_passenger_name='Jane Doe', contact_handle='wa:+14155550101',
            )

        # ReadError -> SupplierTimeoutUnknownError; bad path segments rejected.
        def read_err(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadError('reset', request=request)

        mozio_re = MozioAdapter(env=env, http_client=httpx.Client(transport=httpx.MockTransport(read_err)), clock=_clock)
        with self.assertRaises(SupplierTimeoutUnknownError):
            mozio_re.book_transfer(
                'co_t1', offer, client_request_id='req-t-re',
                lead_passenger_name='Jane Doe', contact_handle='wa:+14155550101',
            )
        for bad_id in ('', '   ', '.', '..', '../admin', 'a/b', 'a\\b', 'a\nb'):
            with self.assertRaises(TransferValidationError):
                mozio_re.get_transfer_status(bad_id)
            with self.assertRaises(TransferValidationError):
                mozio_re.cancel_transfer(bad_id)

    def test_mock_transfer_sandbox_full_flow_and_unknown_reconcile(self):
        query = TransferSearchQuery(
            airport_code='PVG', dropoff_area='The Bund', flight=_flight(),
            passengers=2, luggage_pieces=3, currency='USD',
        )
        mock = MockTransferAdapter(sandbox_enabled=True, clock=_clock)
        offers = mock.search_transfers(query)
        self.assertEqual(len(offers), 2)
        self.assertTrue(offers[0].flight.crosses_midnight)
        booked = mock.book_transfer(
            'co_t2', offers[0], client_request_id='req-t-ok',
            lead_passenger_name='Alice Lee', contact_handle='wa:+14155550100',
        )
        replay = mock.book_transfer(
            'co_t2', offers[0], client_request_id='req-t-ok',
            lead_passenger_name='Alice Lee', contact_handle='wa:+14155550100',
        )
        self.assertEqual(booked.supplier_order_id, replay.supplier_order_id)
        self.assertEqual(mock.book_call_count, 1)

        mock.set_key_scenario('req-t-unk', 'timeout_unknown')
        with self.assertRaises(SupplierTimeoutUnknownError) as ctx:
            mock.book_transfer(
                'co_t3', offers[0], client_request_id='req-t-unk',
                lead_passenger_name='Alice Lee', contact_handle='wa:+14155550100',
            )
        sid = ctx.exception.supplier_order_id
        self.assertEqual(mock.get_transfer_status(sid).verdict, 'confirmed')
        self.assertEqual(mock.cancel_transfer(booked.supplier_order_id).status, 'cancelled')


class SfExpressLogisticsTests(unittest.TestCase):
    def test_domestic_checkout_deadline_hard_enforcement(self):
        checkout = NOW + timedelta(hours=8)
        # Equal to checkout_at MUST be rejected.
        with self.assertRaises(DeliveryWindowViolationError):
            _domestic_luggage_req(promised_delivery_at=checkout, checkout_at=checkout)
        # Later than checkout_at MUST be rejected.
        with self.assertRaises(DeliveryWindowViolationError):
            _domestic_luggage_req(promised_delivery_at=checkout + timedelta(minutes=1), checkout_at=checkout)
        # Strictly earlier succeeds.
        ok = _domestic_luggage_req(promised_delivery_at=checkout - timedelta(minutes=1), checkout_at=checkout)
        self.assertLess(ok.promised_delivery_at, ok.checkout_at)

    def test_room_number_passport_and_card_blocked_in_logistics(self):
        # Room numbers in free text or keys.
        for bad_note in (
            'Pick up from Room 1208 please',
            'Drop off at Rm. 802 front desk',
            '请送到房号 1208',
            '酒店1208房前台',
            '送到803室',
            'room_number=1208',
            '送到Room 1208',
            '请到Room1208取件',
            '房间 1208',
            '客房802',
            'Suite 1208',
            'Ste. 1208',
            '8号房',
            '9室',
            '1208 Room',
            '1208Room取件',
            '套房 5A',
        ):
            with self.assertRaises(LogisticsPiiError, msg=bad_note):
                _domestic_luggage_req(sender_handover_note=bad_note)
        for raw_bytes in (b'Room 1208', bytearray(b'Suite 5'), memoryview(b'802 Room')):
            with self.assertRaises(LogisticsPiiError):
                assert_no_logistics_prohibited_data(raw_bytes)
        for bad_dict in (
            {'room_number': '1208'},
            {'guestRoomNumber': '1208'},
            {'suiteNumber': '1208'},
            {'guest_room_no': '5'},
        ):
            with self.assertRaises(LogisticsPiiError, msg=str(bad_dict)):
                _domestic_luggage_req(extra_fields=bad_dict)
        # Passport number & card PAN blocked.
        with self.assertRaises(LogisticsPiiError):
            _domestic_luggage_req(remark='Passport E12345678')
        with self.assertRaises(LogisticsPiiError):
            _intl_parcel_req(item_description=f'Gift receipt card {VALID_TEST_PAN}')
        with self.assertRaises(LogisticsPiiError):
            _intl_parcel_req(extra_fields={'passport_number': 'E12345678'})
        # Normal hotel lobby address passes without false positive.
        assert_no_logistics_prohibited_data('No. 128 Nanjing East Road, Main Lobby Concierge Desk')
        assert_no_logistics_prohibited_data('100 rooms hotel showroom counter')

    def test_sf_fail_closed_and_5xx_unknown(self):
        sf_empty = SfExpressAdapter(env={}, clock=_clock)
        with self.assertRaises(SupplierNotConfiguredError):
            sf_empty.quote_domestic_luggage(_domestic_luggage_req())
        with self.assertRaises(SupplierNotConfiguredError):
            sf_empty.quote_international_parcel(_intl_parcel_req())
        with self.assertRaises(SupplierNotConfiguredError):
            MockSfExpressAdapter(sandbox_enabled=False)

        # International parcel rejects CN destination and non-positive weight.
        with self.assertRaises(LogisticsValidationError):
            _intl_parcel_req(destination_country='CN')
        with self.assertRaises(LogisticsValidationError):
            _intl_parcel_req(weight_kg=0)

        def err_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={'error': 'internal_error'})

        env = {
            'CJ_SF_PARTNER_ID': 'sf_partner',
            'CJ_SF_CHECKWORD': 'sf_checkword',
            'CJ_SF_MONTHLY_CARD_NO': '7551234567',
            'CJ_SF_BASE_URL': 'https://sf.example.invalid',
        }
        sf_live = SfExpressAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(err_handler)),
            clock=_clock,
            backoff_seconds=0,
        )
        with self.assertRaises(SupplierTimeoutUnknownError):
            sf_live.create_domestic_luggage_order('co_sf1', _domestic_luggage_req(), client_request_id='req-sf-500')
        with self.assertRaises(SupplierTimeoutUnknownError):
            sf_live.create_international_parcel_order('co_sf2', _intl_parcel_req(), client_request_id='req-sfi-500')

        # ReadError -> SupplierTimeoutUnknownError; whitespace client_request_id rejected; bad path rejected.
        def read_err(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadError('connection reset', request=request)

        sf_re = SfExpressAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(read_err)),
            clock=_clock,
            backoff_seconds=0,
        )
        with self.assertRaises(SupplierTimeoutUnknownError):
            sf_re.create_domestic_luggage_order('co_sf3', _domestic_luggage_req(), client_request_id='req-sf-re')
        with self.assertRaises(LogisticsValidationError):
            sf_re.create_domestic_luggage_order('co_sf3', _domestic_luggage_req(), client_request_id='   ')
        for bad_wb in ('', '   ', '.', '..', '../admin', 'SF/1', 'SF\\1', 'SF\n1'):
            with self.assertRaises(LogisticsValidationError):
                sf_re.get_waybill_status(bad_wb)
            with self.assertRaises(LogisticsValidationError):
                sf_re.cancel_waybill(bad_wb)

        # Missing amount_minor rejected; upstream PENDING/FAILED/missing status mapped accurately.
        sf_missing_amt = SfExpressAdapter(
            env=env,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
                200, json={'waybill_no': 'SF123456', 'status': 'CONFIRMED', 'currency': 'CNY'},
            ))),
            clock=_clock,
        )
        with self.assertRaises(SupplierProtocolError):
            sf_missing_amt.create_domestic_luggage_order('co_sf4', _domestic_luggage_req(), client_request_id='req-no-amt')

        for raw_status, expected in (
            ('PENDING', 'pending'),
            ('FAILED', 'failed'),
            ('', 'unknown'),
            ('CREATED', 'confirmed'),
        ):
            sf_status = SfExpressAdapter(
                env=env,
                http_client=httpx.Client(transport=httpx.MockTransport(lambda req, st=raw_status: httpx.Response(
                    200, json={'waybill_no': 'SF123456', 'amount_minor': 4900, 'status': st, 'currency': 'CNY'},
                ))),
                clock=_clock,
            )
            wb = sf_status.create_domestic_luggage_order('co_sf5', _domestic_luggage_req(), client_request_id='req-st')
            self.assertEqual(wb.status, expected)

    def test_mock_sf_domestic_and_international_end_to_end(self):
        mock = MockSfExpressAdapter(sandbox_enabled=True, clock=_clock)
        dom_req = _domestic_luggage_req()
        dom_quote = mock.quote_domestic_luggage(dom_req)
        self.assertEqual(dom_quote.legal_entity, 'CN_GZ')
        self.assertEqual(dom_quote.supplier_id, SUPPLIER_ID_DOMESTIC)
        dom_wb = mock.create_domestic_luggage_order('co_d1', dom_req, client_request_id='req-dom-1')
        self.assertTrue(dom_wb.waybill_no.startswith('SF'))
        dom_wb_replay = mock.create_domestic_luggage_order('co_d1', dom_req, client_request_id='req-dom-1')
        self.assertEqual(dom_wb.waybill_no, dom_wb_replay.waybill_no)
        self.assertEqual(mock.create_call_count, 1)

        intl_req = _intl_parcel_req(destination_country='JP', weight_kg=2.4)
        intl_quote = mock.quote_international_parcel(intl_req)
        self.assertEqual(intl_quote.supplier_id, SUPPLIER_ID_INTERNATIONAL)
        self.assertEqual(intl_quote.destination_country, 'JP')
        self.assertEqual((intl_quote.estimated_transit_days_min, intl_quote.estimated_transit_days_max), (3, 5))
        intl_wb = mock.create_international_parcel_order('co_i1', intl_req, client_request_id='req-intl-1')
        self.assertEqual(mock.get_waybill_status(intl_wb.waybill_no).verdict, 'confirmed')
        self.assertEqual(mock.cancel_waybill(intl_wb.waybill_no).status, 'cancelled')


class CommerceApiC3RoutesTests(unittest.TestCase):
    def test_new_routes_default_fail_closed_and_sandbox_flows(self):
        hotel_mock = MockLiteApiAdapter(sandbox_enabled=True, clock=_clock)
        trf_mock = MockTransferAdapter(sandbox_enabled=True, clock=_clock)
        sf_mock = MockSfExpressAdapter(sandbox_enabled=True, clock=_clock)

        # Default switches off -> 503 fail-closed across all 5 C3a routes; unauthenticated -> 401.
        closed_client = _make_app(
            env={},
            hotel_adapters={'nuitee_liteapi': hotel_mock},
            transfer_adapters={'mozio': trf_mock},
            logistics_adapters={SUPPLIER_ID_DOMESTIC: sf_mock, SUPPLIER_ID_INTERNATIONAL: sf_mock},
        )
        c3_calls = (
            ('/v1/commerce/hotels/rates', {
                'session_id': 's1', 'city': 'Shanghai', 'checkin': '2026-12-28',
                'checkout': '2026-12-30', 'adults': 2,
            }),
            ('/v1/commerce/hotels/prebook', {
                'client_request_id': 'pb-closed', 'offer_id': 'off-1',
            }),
            ('/v1/commerce/transfers/search', {
                'airport_code': 'PVG', 'dropoff_area': 'The Bund', 'flight_number': 'MU5101',
                'departure_date': '2026-12-27', 'arrival_date': '2026-12-28',
                'arrival_local_time': '00:35', 'crosses_midnight': True,
                'passengers': 2, 'luggage_pieces': 3,
            }),
            ('/v1/commerce/logistics/domestic-luggage/quote', {
                'origin_city': 'Shanghai', 'destination_city': 'Shanghai',
                'sender_location_name': 'Hotel Front Desk', 'receiver_location_name': 'PVG T2 Counter',
                'sender_handover_note': 'Lobby concierge handover',
                'receiver_handover_note': 'Airport counter pickup',
                'bag_count': 1, 'total_weight_kg': 12.0,
                'pickup_at': (NOW + timedelta(hours=1)).isoformat(),
                'promised_delivery_at': (NOW + timedelta(hours=5)).isoformat(),
                'checkout_at': (NOW + timedelta(hours=8)).isoformat(),
            }),
            ('/v1/commerce/logistics/international/quote', {
                'origin_city': 'Guangzhou', 'destination_country': 'US', 'weight_kg': 2.0,
                'declared_category': 'souvenirs', 'item_description': 'Silk scarf gift',
                'declared_value_minor': 45000, 'currency': 'CNY',
            }),
        )
        for path, payload in c3_calls:
            self.assertEqual(closed_client.post(path, json=payload).status_code, 401, path)
            self.assertEqual(closed_client.post(path, headers=_auth_headers(), json=payload).status_code, 503, path)

        # Dead fields removed from CommerceServices.
        svc_fields = CommerceServices.__dataclass_fields__
        self.assertNotIn('look_to_book_guard', svc_fields)
        self.assertNotIn('receipt_deduplicator', svc_fields)

        # Enable C3a switches in sandbox.
        on_env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_HOTEL_ENABLED: 'on',
            registry.SWITCH_TRANSPORT_ENABLED: 'on',
            registry.SWITCH_LOGISTICS_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'nuitee_liteapi,mozio,sf_express_domestic,sf_international',
        }
        client = _make_app(
            env=on_env,
            hotel_adapters={'nuitee_liteapi': hotel_mock},
            transfer_adapters={'mozio': trf_mock},
            logistics_adapters={SUPPLIER_ID_DOMESTIC: sf_mock, SUPPLIER_ID_INTERNATIONAL: sf_mock},
        )

        # Hotels rates + prebook with late arrival enforcement.
        r_hotel = client.post(
            '/v1/commerce/hotels/rates',
            headers=_auth_headers(),
            json={
                'session_id': 's-http-1', 'city': 'Shanghai', 'checkin': '2026-12-28',
                'checkout': '2026-12-30', 'adults': 2, 'estimated_arrival_local_time': '23:30',
            },
        )
        self.assertEqual(r_hotel.status_code, 200)
        offers = r_hotel.json()['offers']
        self.assertTrue(r_hotel.json()['late_arrival_risk'])
        self.assertEqual(len(offers), 2)
        offer_id = offers[0]['offer_id']
        # Missing late_arrival_note on prebook -> 400.
        self.assertEqual(
            client.post(
                '/v1/commerce/hotels/prebook',
                headers=_auth_headers(),
                json={'client_request_id': 'pb-http-1', 'offer_id': offer_id},
            ).status_code,
            400,
        )
        r_pb = client.post(
            '/v1/commerce/hotels/prebook',
            headers=_auth_headers(),
            json={
                'client_request_id': 'pb-http-2', 'offer_id': offer_id,
                'late_arrival_note': 'Arriving 00:40 after PVG flight delay buffer.',
            },
        )
        self.assertEqual(r_pb.status_code, 200)
        self.assertTrue(r_pb.json()['use_payment_sdk'])

        # Transfers search.
        r_trf = client.post(
            '/v1/commerce/transfers/search',
            headers=_auth_headers(),
            json={
                'airport_code': 'PVG', 'dropoff_area': 'The Bund', 'flight_number': 'MU5101',
                'departure_date': '2026-12-27', 'arrival_date': '2026-12-28',
                'arrival_local_time': '00:35', 'crosses_midnight': True,
                'passengers': 2, 'luggage_pieces': 3,
            },
        )
        self.assertEqual(r_trf.status_code, 200)
        self.assertTrue(r_trf.json()['offers'][0]['non_cn_contact_channel']['instruction'])

        # Domestic luggage quote: late delivery rejected (400), room number rejected (400), valid (200).
        bad_deadline = client.post(
            '/v1/commerce/logistics/domestic-luggage/quote',
            headers=_auth_headers(),
            json={
                'origin_city': 'Shanghai', 'destination_city': 'Shanghai',
                'sender_location_name': 'Hotel Front Desk', 'receiver_location_name': 'PVG T2 Counter',
                'sender_handover_note': 'Lobby concierge handover',
                'receiver_handover_note': 'Airport counter pickup',
                'bag_count': 1, 'total_weight_kg': 12.0,
                'pickup_at': (NOW + timedelta(hours=1)).isoformat(),
                'promised_delivery_at': (NOW + timedelta(hours=8)).isoformat(),
                'checkout_at': (NOW + timedelta(hours=8)).isoformat(),
            },
        )
        self.assertEqual(bad_deadline.status_code, 400)

        bad_room = client.post(
            '/v1/commerce/logistics/domestic-luggage/quote',
            headers=_auth_headers(),
            json={
                'origin_city': 'Shanghai', 'destination_city': 'Shanghai',
                'sender_location_name': 'Hotel Front Desk', 'receiver_location_name': 'PVG T2 Counter',
                'sender_handover_note': 'Room 1208 door pickup',
                'receiver_handover_note': 'Airport counter pickup',
                'bag_count': 1, 'total_weight_kg': 12.0,
                'pickup_at': (NOW + timedelta(hours=1)).isoformat(),
                'promised_delivery_at': (NOW + timedelta(hours=5)).isoformat(),
                'checkout_at': (NOW + timedelta(hours=8)).isoformat(),
            },
        )
        self.assertEqual(bad_room.status_code, 400)

        ok_dom = client.post(
            '/v1/commerce/logistics/domestic-luggage/quote',
            headers=_auth_headers(),
            json={
                'origin_city': 'Shanghai', 'destination_city': 'Shanghai',
                'sender_location_name': 'Hotel Front Desk', 'receiver_location_name': 'PVG T2 Counter',
                'sender_handover_note': 'Lobby concierge handover',
                'receiver_handover_note': 'Airport counter pickup',
                'bag_count': 2, 'total_weight_kg': 22.0,
                'pickup_at': (NOW + timedelta(hours=1)).isoformat(),
                'promised_delivery_at': (NOW + timedelta(hours=5)).isoformat(),
                'checkout_at': (NOW + timedelta(hours=8)).isoformat(),
            },
        )
        self.assertEqual(ok_dom.status_code, 200)
        self.assertEqual(ok_dom.json()['legal_entity'], 'CN_GZ')

        # International parcel quote.
        ok_intl = client.post(
            '/v1/commerce/logistics/international/quote',
            headers=_auth_headers(),
            json={
                'origin_city': 'Guangzhou', 'destination_country': 'US', 'weight_kg': 2.0,
                'declared_category': 'souvenirs', 'item_description': 'Silk scarf and tea gift set',
                'declared_value_minor': 45000, 'currency': 'CNY',
            },
        )
        self.assertEqual(ok_intl.status_code, 200)
        self.assertEqual(ok_intl.json()['destination_country'], 'US')

    def test_hotel_routes_margin_tamper_cache_freshness_owner_and_502(self):
        now_box = {'t': NOW}
        hotel_mock = MockLiteApiAdapter(sandbox_enabled=True, default_margin_bps=1200, clock=lambda: now_box['t'])
        on_env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_HOTEL_ENABLED: 'on',
            registry.SWITCH_TRANSPORT_ENABLED: 'on',
            registry.SWITCH_LOGISTICS_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'nuitee_liteapi,tongcheng_hopegoo,mozio',
        }
        services = CommerceServices(
            hotel_adapters={'nuitee_liteapi': hotel_mock},
            transfer_adapters={'mozio': MozioAdapter(
                env={'CJ_MOZIO_API_KEY': 'k', 'CJ_MOZIO_BASE_URL': 'https://mozio.example.invalid'},
                http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
                    'offers': [{'offer_id': 'o1', 'free_wait_minutes': 60, 'non_cn_contact_channel': {'channel_type': 'whatsapp', 'instruction': 'wa'}, 'support_24x7_en': '+852', 'currency': 'USD'}],
                }))),
                clock=lambda: now_box['t'],
            )},
            env_provider=lambda: on_env,
            auth_verifier=lambda req: CallerIdentity(user_id=req.headers['X-Test-User']) if req.headers.get('X-Test-User') else None,  # type: ignore[return-value]
            clock=lambda: now_box['t'],
            sandbox_mode=True,
        )
        client = TestClient(create_commerce_app(services))

        # P0-1: Client-supplied margin_bps is rejected (422 extra_forbidden).
        tamper = client.post(
            '/v1/commerce/hotels/rates',
            headers=_auth_headers('alice'),
            json={
                'session_id': 's-tamper', 'city': 'Shanghai', 'checkin': '2026-12-28',
                'checkout': '2026-12-30', 'adults': 2, 'margin_bps': 0,
            },
        )
        self.assertEqual(tamper.status_code, 422)

        # P1-3: Search 1 (14:00, non-late) then Search 2 (23:30, late, same offer_id).
        r1 = client.post(
            '/v1/commerce/hotels/rates',
            headers=_auth_headers('alice'),
            json={
                'session_id': 's-r1', 'city': 'Shanghai', 'checkin': '2026-12-28',
                'checkout': '2026-12-30', 'adults': 2, 'estimated_arrival_local_time': '14:00',
            },
        )
        self.assertEqual(r1.status_code, 200)
        offer_id = r1.json()['offers'][0]['offer_id']
        self.assertEqual(r1.json()['offers'][0]['margin_bps'], 1200)
        q1_id = r1.json()['offers'][0]['quote_id']
        self.assertTrue(q1_id)

        r2 = client.post(
            '/v1/commerce/hotels/rates',
            headers=_auth_headers('alice'),
            json={
                'session_id': 's-r2', 'city': 'Shanghai', 'checkin': '2026-12-28',
                'checkout': '2026-12-30', 'adults': 2, 'estimated_arrival_local_time': '23:30',
            },
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['offers'][0]['offer_id'], offer_id)
        q2_id = r2.json()['offers'][0]['quote_id']
        self.assertNotEqual(q1_id, q2_id)

        # Whitespace client_request_id -> 400.
        self.assertEqual(
            client.post(
                '/v1/commerce/hotels/prebook',
                headers=_auth_headers('alice'),
                json={'client_request_id': '   ', 'offer_id': offer_id, 'quote_id': q2_id},
            ).status_code,
            400,
        )

        # Cross-account prebook -> 404.
        self.assertEqual(
            client.post(
                '/v1/commerce/hotels/prebook',
                headers=_auth_headers('bob'),
                json={'client_request_id': 'pb-bob', 'offer_id': offer_id, 'quote_id': q2_id, 'late_arrival_note': 'late'},
            ).status_code,
            404,
        )

        # Fallback without quote_id hits LATEST (r2, late_arrival_risk=True) -> 400 without note.
        self.assertEqual(
            client.post(
                '/v1/commerce/hotels/prebook',
                headers=_auth_headers('alice'),
                json={'client_request_id': 'pb-fallback-no-note', 'offer_id': offer_id},
            ).status_code,
            400,
        )

        # legal_entity mismatch -> 400/503 (registry rejects CN_GZ for nuitee_liteapi, or mismatch).
        bad_entity = client.post(
            '/v1/commerce/hotels/prebook',
            headers=_auth_headers('alice'),
            json={'client_request_id': 'pb-mismatch', 'offer_id': 'other-offer', 'quote_id': q2_id, 'late_arrival_note': 'late'},
        )
        self.assertEqual(bad_entity.status_code, 400)

        # Missing price in transfer upstream returns HTTP 502 (not 400).
        trf_502 = client.post(
            '/v1/commerce/transfers/search',
            headers=_auth_headers('alice'),
            json={
                'airport_code': 'PVG', 'dropoff_area': 'The Bund', 'flight_number': 'MU5101',
                'departure_date': '2026-12-27', 'arrival_date': '2026-12-28',
                'arrival_local_time': '00:35', 'crosses_midnight': True,
                'passengers': 2, 'luggage_pieces': 2,
            },
        )
        self.assertEqual(trf_502.status_code, 502)

        # Expired quote (>15m TTL) -> 409 quote_expired (both exact quote_id and offer_id fallback).
        now_box['t'] = NOW + timedelta(hours=2)
        exp_exact = client.post(
            '/v1/commerce/hotels/prebook',
            headers=_auth_headers('alice'),
            json={'client_request_id': 'pb-exp-1', 'offer_id': offer_id, 'quote_id': q2_id, 'late_arrival_note': 'late'},
        )
        self.assertEqual(exp_exact.status_code, 409)
        self.assertEqual(exp_exact.json()['detail'], 'quote_expired')
        exp_fallback = client.post(
            '/v1/commerce/hotels/prebook',
            headers=_auth_headers('alice'),
            json={'client_request_id': 'pb-exp-2', 'offer_id': offer_id, 'late_arrival_note': 'late'},
        )
        self.assertEqual(exp_fallback.status_code, 409)
        self.assertEqual(exp_fallback.json()['detail'], 'quote_expired')

        # HTTP 429 rate-limit coverage on hotel search route.
        for i in range(10):
            client.post(
                '/v1/commerce/hotels/rates',
                headers=_auth_headers('charlie'),
                json={
                    'session_id': f's-rl-{i}', 'city': 'Shanghai', 'checkin': '2026-12-28',
                    'checkout': '2026-12-30', 'adults': 2,
                },
            )
        rl_resp = client.post(
            '/v1/commerce/hotels/rates',
            headers=_auth_headers('charlie'),
            json={
                'session_id': 's-rl-over', 'city': 'Shanghai', 'checkin': '2026-12-28',
                'checkout': '2026-12-30', 'adults': 2,
            },
        )
        self.assertEqual(rl_resp.status_code, 429)
