"""Unit & contract tests for Build 110 B110-5:
1. ADR-0006 non-renewing Trip Pass 6-SKU matrix & cross-platform entitlement isolation (Apple 3.1.1 / 3.1.3(b))
2. Member-exclusive physical-service coupons ($5 eSIM + $8 pickup) with strict Apple 3.1.3(e) & ledger isolation
3. Dual-channel Web Checkout (Airwallex HK USD native primary + Stripe HK/US fallback, fail-closed, ADR-0018 split)
4. Short-lived single-use anti-replay Web-to-App QR handoff tokens
5. Login-free `/t/{short_id}` interactive trip share with strict allowlist & zero-PII negative leak tests
6. Short-lived HMAC SSE direct-connect token issuance & `/v2/turns/{id}/events` direct authentication
7. Wave 1 micro-defect regression: `pii_guard.py` opaque hex `quote_id`/`order_id` safe generation & zero false positives

Zero live paid API calls ($0 cost); all external gateways use httpx.MockTransport.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx

from cj_api.commerce import registry
from cj_api.commerce.api import CallerIdentity, CommerceServices, create_commerce_app
from cj_api.commerce.coupons import (
    COUPON_ACCOUNTING_BUCKET,
    COUPON_LEDGER_DOMAIN,
    CouponComplianceError,
    CouponValidationError,
    ImmutablePromoLedgerError,
    MemberCouponEngine,
    assert_coupon_channel_isolated,
    forbid_iap_physical_mix,
)
from cj_api.commerce.handoff_token import (
    ENV_WEB_HANDOFF_SECRET_B64,
    HandoffNotConfiguredError,
    HandoffTokenExpiredError,
    HandoffTokenInvalidError,
    HandoffTokenOwnershipError,
    HandoffTokenReplayedError,
    WebToAppHandoffStore,
)
from cj_api.commerce.orders.pii_guard import (
    SensitiveDataError,
    assert_no_sensitive_data,
    generate_safe_opaque_id,
    has_pii_like_digit_run,
    redact_for_log,
)
from cj_api.commerce.payments.airwallex_checkout import (
    AirwallexHKCheckoutClient,
    AirwallexNotConfiguredError,
    ENV_AIRWALLEX_HK_API_KEY,
    ENV_AIRWALLEX_HK_CLIENT_ID,
    ENV_AIRWALLEX_HK_WEBHOOK_SECRET,
    build_airwallex_webhook_headers,
    verify_airwallex_webhook_signature,
)
from cj_api.commerce.payments.stripe_checkout import (
    ENV_STRIPE_HK_SECRET_KEY,
    ENV_STRIPE_US_SECRET_KEY,
    PaymentPolicyError,
    StripeCheckoutClient,
    WebhookSignatureError,
)
from cj_api.commerce.trip_pass import (
    InMemoryTripPassStore,
    TRIP_PASS_CATALOG,
    TripPassComplianceError,
    assert_no_ios_iap_steering,
)
from cj_api.commerce.web_checkout import (
    STARTER_PACK_ESIM_MINOR,
    STARTER_PACK_PASS_MINOR,
    STARTER_PACK_SKU_ID,
    STARTER_PACK_TOTAL_MINOR,
    WebCheckoutNotConfiguredError,
    WebCheckoutService,
    WebCheckoutValidationError,
)
from cj_api.funnel_telemetry import detect_pii_in_value
from cj_api.lio_v4_turns import V4TurnEngine, register_v2_turns_routes
from cj_api.sse_direct_token import (
    ENV_SSE_STREAM_TOKEN_SECRET_B64,
    SseDirectTokenService,
    SseStreamTokenError,
    SseStreamTokenNotConfiguredError,
    SseStreamTokenRateLimitError,
)
from cj_api.trip_share import (
    InMemoryTripShareRepository,
    TripSharePIIViolationError,
    sanitize_trip_for_public_share,
)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
HANDOFF_SECRET_B64 = base64.b64encode(b'b110-5-handoff-hmac-secret-32byt').decode('ascii')
SSE_SECRET_B64 = base64.b64encode(b'b110-5-sse-stream-token-secret32').decode('ascii')


def _make_airwallex_mock_client(env: dict[str, str]) -> tuple[AirwallexHKCheckoutClient, list[dict]]:
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append({'method': request.method, 'path': request.url.path, 'body': request.content.decode('utf-8')})
        if request.url.path == '/api/v1/authentication/login':
            return httpx.Response(200, json={'token': 'awx_bearer_test_tok_001'})
        if request.url.path == '/api/v1/pa/payment_intents/create':
            body = json.loads(request.content.decode('utf-8'))
            return httpx.Response(
                201,
                json={
                    'id': 'int_hk_usd_001',
                    'client_secret': 'awx_cs_hk_usd_001',
                    'status': 'REQUIRES_PAYMENT_METHOD',
                    'amount': body['amount'],
                    'currency': body['currency'],
                    'merchant_order_id': body['merchant_order_id'],
                },
            )
        if request.url.path == '/api/v1/pa/payment_intents/int_hk_usd_001':
            return httpx.Response(
                200,
                json={
                    'id': 'int_hk_usd_001',
                    'client_secret': 'awx_cs_hk_usd_001',
                    'status': 'SUCCEEDED',
                    'amount': '34.99',
                    'currency': 'USD',
                    'merchant_order_id': 'wc_001',
                },
            )
        if request.url.path == '/api/v1/pa/refunds/create':
            body = json.loads(request.content.decode('utf-8'))
            return httpx.Response(
                201,
                json={
                    'id': 'rfd_hk_001',
                    'payment_intent_id': body['payment_intent_id'],
                    'amount': body['amount'],
                    'status': 'SUCCEEDED',
                },
            )
        return httpx.Response(404)

    return (
        AirwallexHKCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        calls,
    )


def _make_stripe_mock_client(env: dict[str, str]) -> StripeCheckoutClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/v1/payment_intents':
            return httpx.Response(
                200,
                json={
                    'id': 'pi_web_fallback_001',
                    'client_secret': 'pi_web_fallback_001_secret',
                    'status': 'requires_payment_method',
                    'amount': 3499,
                    'currency': 'usd',
                },
            )
        return httpx.Response(404)

    return StripeCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


class TestTripPassCatalogAndApple311Isolation(unittest.TestCase):
    def test_six_sku_matrix_matches_adr_0006_exact_prices_and_semantics(self):
        self.assertEqual(len(TRIP_PASS_CATALOG), 6)
        summary = [(s.sku_id, s.price_usd_minor, s.duration_days, s.billing_kind, s.seat_count) for s in TRIP_PASS_CATALOG]
        self.assertEqual(
            summary,
            [
                ('pass_sprint_7d', 1199, 7, 'non_renewing', 1),
                ('pass_explorer_14d', 1999, 14, 'non_renewing', 1),
                ('pass_explorer_30d', 2999, 30, 'non_renewing', 1),
                ('pass_duo_14d', 3499, 14, 'non_renewing', 2),
                ('pass_guardian_14d', 4999, 14, 'non_renewing', 1),
                ('pass_business_annual', 5999, 365, 'auto_renewable_yearly', 1),
            ],
        )
        highlighted = [s.sku_id for s in TRIP_PASS_CATALOG if s.highlighted]
        self.assertEqual(highlighted, ['pass_explorer_14d'])
        for sku in TRIP_PASS_CATALOG:
            self.assertEqual(sku.esim_coupon_minor, 500)
            self.assertEqual(sku.transfer_coupon_minor, 800)

    def test_iap_and_web_pass_ledgers_strictly_separated_and_expiry_preserves_memory(self):
        store = InMemoryTripPassStore()
        iap_ent, created = store.activate_from_apple_iap(
            user_id='user-alice',
            product_id_or_sku='space.go2china.app.pass.sprint7d',
            apple_transaction_id='2000000888001',
            purchased_at=NOW,
        )
        self.assertTrue(created)
        self.assertEqual(iap_ent.source_channel, 'apple_iap')
        self.assertEqual(iap_ent.ledger_domain, 'apple_iap_digital')
        self.assertEqual(iap_ent.legal_entity, 'CN_GZ')

        # Web-acquired higher tier syncs cross-platform (Apple 3.1.3(b)) while keeping separate ledger domain.
        web_ent, web_created = store.activate_from_web_checkout(
            user_id='user-alice',
            sku_id='pass_explorer_14d',
            checkout_session_id='wc_session_001',
            legal_entity='HK',
            gross_amount_minor=1500,
            currency='USD',
            activated_at=NOW + timedelta(hours=1),
        )
        self.assertTrue(web_created)
        self.assertEqual(web_ent.ledger_domain, 'web_digital_pass')
        self.assertEqual(web_ent.legal_entity, 'HK')

        active = store.active_entitlement_for_user('user-alice', now=NOW + timedelta(hours=2))
        self.assertIsNotNone(active)
        self.assertEqual(active.sku_id, 'pass_explorer_14d')

        totals = store.ledger_totals_by_domain()
        self.assertEqual(totals['apple_iap_digital'], 1199)
        self.assertEqual(totals['web_digital_pass'], 1500)

        # Expiry never deletes memory or blocks wallet orders.
        expired_view = web_ent.to_public_dict(now=NOW + timedelta(days=30))
        self.assertEqual(expired_view['status'], 'expired')
        self.assertTrue(expired_view['memory_preserved'])
        self.assertTrue(expired_view['p0_emergency_free'])
        self.assertTrue(expired_view['wallet_orders_accessible'])

    def test_ios_in_app_steering_rejected_fail_closed(self):
        for bad in (
            'Save $4.99 at https://go2china.space/checkout',
            'Open go2china.space/start to bypass IAP',
            '网页购买更便宜',
        ):
            with self.assertRaises(TripPassComplianceError):
                assert_no_ios_iap_steering('ios_native', bad)
        # Web landing page may reference /checkout cleanly.
        assert_no_ios_iap_steering('web', 'https://go2china.space/checkout')


class TestMemberCouponsApple313eComplianceAndLedgerIsolation(unittest.TestCase):
    def test_pass_unlocks_esim_5_and_transfer_8_coupons_with_isolated_promo_ledger(self):
        pass_store = InMemoryTripPassStore()
        coupons = MemberCouponEngine()
        ent, _ = pass_store.activate_from_apple_iap(
            user_id='user-bob',
            product_id_or_sku='space.go2china.app.pass.explorer14d',
            apple_transaction_id='2000000999001',
            purchased_at=NOW,
        )
        issued = coupons.issue_for_entitlement(ent, now=NOW)
        self.assertEqual(len(issued), 2)
        by_product = {c.product_type: c for c in issued}
        self.assertEqual(by_product['esim'].discount_minor, 500)
        self.assertEqual(by_product['transfer'].discount_minor, 800)

        # Idempotent reissue never duplicates coupons.
        reissued = coupons.issue_for_entitlement(ent, now=NOW + timedelta(minutes=5))
        self.assertEqual([c.coupon_id for c in reissued], [c.coupon_id for c in issued])

        # Duo pass grants 2 eSIM coupons ($5 each) + 1 transfer coupon ($8).
        duo_ent, _ = pass_store.activate_from_apple_iap(
            user_id='user-duo',
            product_id_or_sku='space.go2china.app.pass.duo14d',
            apple_transaction_id='2000000999002',
            purchased_at=NOW,
        )
        duo_coupons = coupons.issue_for_entitlement(duo_ent, now=NOW)
        self.assertEqual(sum(1 for c in duo_coupons if c.product_type == 'esim'), 2)
        self.assertEqual(sum(1 for c in duo_coupons if c.product_type == 'transfer'), 1)

        # Redeem eSIM $5 coupon on external Stripe HK order -> isolated physical_service_promo ledger!
        esim_cp = by_product['esim']
        app_res, entry = coupons.redeem_for_order(
            coupon_id=esim_cp.coupon_id,
            user_id='user-bob',
            order_id='co_' + 'a' * 32,
            legal_entity='HK',
            product_type='esim',
            payment_channel='stripe_hk',
            gross_amount_minor=1999,
            currency='USD',
            now=NOW + timedelta(minutes=10),
        )
        self.assertEqual(app_res.discount_minor, 500)
        self.assertEqual(app_res.net_payable_minor, 1499)
        self.assertEqual(entry.ledger_domain, COUPON_LEDGER_DOMAIN)
        self.assertEqual(entry.accounting_bucket, COUPON_ACCOUNTING_BUCKET)
        self.assertEqual(coupons.net_promo_subsidy_minor(legal_entity='HK'), 500)
        # Apple IAP ledger stays 100% untouched ($19.99, zero contra-revenue leakage!).
        self.assertEqual(pass_store.ledger_totals_by_domain()['apple_iap_digital'], 1999 + 3499)

        # Promo ledger is strictly append-only; deletion raises ImmutablePromoLedgerError.
        with self.assertRaises(ImmutablePromoLedgerError):
            coupons.delete_ledger_entry(entry.entry_id)

        # Refund appends a negative reversal entry bringing net subsidy back to 0 without deleting history.
        rev = coupons.reverse_redemption_for_refund(
            coupon_id=esim_cp.coupon_id,
            order_id='co_' + 'a' * 32,
            now=NOW + timedelta(hours=1),
        )
        self.assertEqual(rev.discount_delta_minor, -500)
        self.assertEqual(rev.adjustment_ref, entry.entry_id)
        self.assertEqual(coupons.net_promo_subsidy_minor(legal_entity='HK'), 0)
        self.assertEqual(len(coupons.ledger_entries()), 2)

        # Pass revocation voids any unredeemed coupons (transfer $8 coupon) immediately.
        pass_store.revoke(ent.entitlement_id, reason='apple_refund', now=NOW + timedelta(hours=2))
        voided = coupons.void_unredeemed_for_entitlement(ent.entitlement_id, now=NOW + timedelta(hours=2))
        self.assertEqual(len(voided), 1)
        self.assertEqual(voided[0].product_type, 'transfer')
        self.assertEqual(voided[0].status, 'voided_pass_revoked')
        with self.assertRaises(CouponValidationError):
            coupons.preview_discount(
                coupon_id=voided[0].coupon_id,
                user_id='user-bob',
                product_type='transfer',
                payment_channel='airwallex_hk',
                gross_amount_minor=4500,
                currency='USD',
                now=NOW + timedelta(hours=3),
            )

    def test_apple_311_and_313e_forbid_iap_coupon_redemption_and_mixed_bundles(self):
        for bad_channel in ('apple_iap', 'iap', 'storekit', 'app_store_iap'):
            with self.assertRaises(CouponComplianceError):
                assert_coupon_channel_isolated(payment_channel=bad_channel, product_type='esim')
        for bad_product in ('trip_pass', 'digital_pass', 'subscription', 'audio_guide', 'hotel'):
            with self.assertRaises(CouponComplianceError):
                assert_coupon_channel_isolated(payment_channel='airwallex_hk', product_type=bad_product)
        with self.assertRaises(CouponComplianceError):
            forbid_iap_physical_mix(payment_channel='apple_iap', product_types=['trip_pass', 'esim'])
        with self.assertRaises(CouponComplianceError):
            forbid_iap_physical_mix(payment_channel='ios_native', product_types=['trip_pass', 'esim'])
        # Clean digital-only IAP and physical-only external rails pass.
        forbid_iap_physical_mix(payment_channel='apple_iap', product_types=['trip_pass'])
        forbid_iap_physical_mix(payment_channel='airwallex_hk', product_types=['esim', 'transfer'])


class TestAirwallexAndDualChannelWebCheckoutAndHandoffQR(unittest.TestCase):
    def test_airwallex_hk_fails_closed_without_real_env_credentials(self):
        for bad_env in (
            {},
            {ENV_AIRWALLEX_HK_CLIENT_ID: 'placeholder_id', ENV_AIRWALLEX_HK_API_KEY: 'placeholder_key'},
            {ENV_AIRWALLEX_HK_CLIENT_ID: 'cid_short', ENV_AIRWALLEX_HK_API_KEY: ''},
        ):
            client = AirwallexHKCheckoutClient(env=bad_env)
            with self.assertRaises(AirwallexNotConfiguredError):
                client.create_payment_intent(
                    legal_entity='HK',
                    amount_minor=3499,
                    currency='USD',
                    merchant_order_id='wc_test_1',
                    request_id='req_awx_1',
                    product_type='esim',
                )
        # CN_GZ and US_NM forbidden on Airwallex HK adapter.
        valid_env = {
            ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_client_live_01',
            ENV_AIRWALLEX_HK_API_KEY: 'awx_api_key_live_01',
        }
        client = AirwallexHKCheckoutClient(env=valid_env)
        for bad_entity in ('CN_GZ', 'US_NM'):
            with self.assertRaises(PaymentPolicyError):
                client.build_payment_intent_payload(
                    legal_entity=bad_entity,  # type: ignore[arg-type]
                    amount_minor=1999,
                    currency='USD',
                    merchant_order_id='wc_1',
                    request_id='req_1',
                    product_type='esim',
                )

    def test_airwallex_webhook_hmac_replay_and_tamper_guards(self):
        secret = 'whsec_airwallex_hk_test_secret_01'
        body = json.dumps({
            'id': 'evt_awx_001',
            'name': 'payment_intent.succeeded',
            'data': {
                'object': {
                    'id': 'int_hk_usd_001',
                    'amount': '34.99',
                    'currency': 'USD',
                    'status': 'SUCCEEDED',
                    'merchant_order_id': 'wc_001',
                    'metadata': {'session_id': 'wc_001'},
                }
            },
        }).encode('utf-8')
        now_ms = int(NOW.timestamp() * 1000)
        hdrs = build_airwallex_webhook_headers(body, secret, now_ms)
        ev = verify_airwallex_webhook_signature(
            body,
            timestamp_header=hdrs['x-timestamp'],
            signature_header=hdrs['x-signature'],
            env={ENV_AIRWALLEX_HK_WEBHOOK_SECRET: secret},
            now_ms=now_ms,
        )
        self.assertEqual(ev.event_id, 'evt_awx_001')
        self.assertEqual(ev.amount_minor, 3499)
        self.assertEqual(ev.currency, 'USD')

        # Expired timestamp rejected.
        with self.assertRaises(WebhookSignatureError):
            verify_airwallex_webhook_signature(
                body,
                timestamp_header=hdrs['x-timestamp'],
                signature_header=hdrs['x-signature'],
                env={ENV_AIRWALLEX_HK_WEBHOOK_SECRET: secret},
                now_ms=now_ms + 400_000,
            )
        # Tampered body rejected.
        with self.assertRaises(WebhookSignatureError):
            verify_airwallex_webhook_signature(
                body + b' ',
                timestamp_header=hdrs['x-timestamp'],
                signature_header=hdrs['x-signature'],
                env={ENV_AIRWALLEX_HK_WEBHOOK_SECRET: secret},
                now_ms=now_ms,
            )
        # Missing secret fails closed.
        with self.assertRaises(AirwallexNotConfiguredError):
            verify_airwallex_webhook_signature(
                body,
                timestamp_header=hdrs['x-timestamp'],
                signature_header=hdrs['x-signature'],
                env={},
                now_ms=now_ms,
            )

    def test_dual_channel_web_checkout_starter_pack_split_and_anti_replay_qr_handoff(self):
        env_awx = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_WEB_CHECKOUT_ENABLED: 'on',
            ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_client_test_01',
            ENV_AIRWALLEX_HK_API_KEY: 'awx_apikey_test_01',
            ENV_AIRWALLEX_HK_WEBHOOK_SECRET: 'awx_whsec_test_01',
            ENV_STRIPE_HK_SECRET_KEY: 'sk_test_hk_fallback_01',
            ENV_STRIPE_US_SECRET_KEY: 'sk_test_us_fallback_01',
            ENV_WEB_HANDOFF_SECRET_B64: HANDOFF_SECRET_B64,
        }
        pass_store = InMemoryTripPassStore()
        coupon_engine = MemberCouponEngine()
        handoff_store = WebToAppHandoffStore()
        awx_client, awx_calls = _make_airwallex_mock_client(env_awx)
        stripe_client = _make_stripe_mock_client(env_awx)
        svc = WebCheckoutService(
            trip_pass_store=pass_store,
            coupon_engine=coupon_engine,
            handoff_store=handoff_store,
            airwallex_client=awx_client,
            stripe_client=stripe_client,
        )

        # Fail closed when switch is off or unconfigured.
        self.assertFalse(svc.public_rail_status(env={})['checkout_enabled'])
        with self.assertRaises(WebCheckoutNotConfiguredError):
            svc.create_session(
                user_id='alice',
                client_request_id='req-off',
                sku_id=STARTER_PACK_SKU_ID,
                esim_compatibility_acknowledged=True,
                env={},
            )

        # Starter pack requires eSIM device compatibility acknowledgement.
        with self.assertRaises(WebCheckoutValidationError):
            svc.create_session(
                user_id='alice',
                client_request_id='req-no-ack',
                sku_id=STARTER_PACK_SKU_ID,
                esim_compatibility_acknowledged=False,
                env=env_awx,
            )

        # Primary channel chooses Airwallex HK USD native settlement; splits $34.99 transparently ($19.99 + $15.00).
        session, created = svc.create_session(
            user_id='alice',
            client_request_id='req-starter-1',
            sku_id=STARTER_PACK_SKU_ID,
            esim_compatibility_acknowledged=True,
            env=env_awx,
            now=NOW,
        )
        self.assertTrue(created)
        self.assertEqual(session.payment_rail, 'airwallex_hk')
        self.assertEqual(session.legal_entity, 'HK')
        self.assertTrue(session.native_usd_settlement)
        self.assertEqual(session.net_amount_minor, STARTER_PACK_TOTAL_MINOR)
        self.assertEqual(len(session.line_items), 2)
        self.assertEqual([li.amount_minor for li in session.line_items], [STARTER_PACK_ESIM_MINOR, STARTER_PACK_PASS_MINOR])
        self.assertGreaterEqual(len(awx_calls), 2)

        # Cannot issue QR handoff before confirmation.
        with self.assertRaises(WebCheckoutValidationError):
            svc.issue_handoff_qr(session_id=session.session_id, caller_user_id='alice', now=NOW, env_override=env_awx)

        # Confirm payment -> activates 14-day Explorer Pass & unlocks $5 eSIM + $8 pickup coupons.
        confirmed = svc.confirm_payment(session_id=session.session_id, now=NOW + timedelta(seconds=15))
        self.assertEqual(confirmed.status, 'confirmed')
        self.assertIsNotNone(confirmed.entitlement_id)
        self.assertEqual(len(confirmed.coupon_ids), 2)

        # Issue short-lived anti-replay QR handoff token -> zero credentials/PII in QR link.
        qr = svc.issue_handoff_qr(
            session_id=session.session_id,
            caller_user_id='alice',
            ttl_seconds=300,
            now=NOW + timedelta(seconds=20),
            env_override=env_awx,
        )
        self.assertTrue(qr.qr_universal_link.startswith('https://go2china.space/r/sync?ht='))
        self.assertNotIn('alice', qr.qr_universal_link)

        # Cross-account redemption rejected (403 ownership mismatch).
        with self.assertRaises(HandoffTokenOwnershipError):
            handoff_store.redeem(token=qr.token, caller_user_id='mallory', now=NOW + timedelta(seconds=30), env_override=env_awx)

        # Owner redemption succeeds once.
        rec = handoff_store.redeem(token=qr.token, caller_user_id='alice', now=NOW + timedelta(seconds=30), env_override=env_awx)
        self.assertEqual(rec.session_id, session.session_id)
        self.assertEqual(rec.entitlement_id, confirmed.entitlement_id)

        # Second redemption is blocked (strict anti-replay).
        with self.assertRaises(HandoffTokenReplayedError):
            handoff_store.redeem(token=qr.token, caller_user_id='alice', now=NOW + timedelta(seconds=35), env_override=env_awx)

        # Expired token fails closed.
        qr2 = svc.issue_handoff_qr(
            session_id=session.session_id,
            caller_user_id='alice',
            ttl_seconds=60,
            now=NOW + timedelta(seconds=40),
            env_override=env_awx,
        )
        with self.assertRaises(HandoffTokenExpiredError):
            handoff_store.redeem(token=qr2.token, caller_user_id='alice', now=NOW + timedelta(seconds=120), env_override=env_awx)

        # Tampered token rejected.
        with self.assertRaises(HandoffTokenInvalidError):
            handoff_store.redeem(token=qr2.token[:-2] + 'zz', caller_user_id='alice', now=NOW + timedelta(seconds=45), env_override=env_awx)

        # Missing handoff secret fails closed.
        with self.assertRaises(HandoffNotConfiguredError):
            handoff_store.issue(owner_user_id='alice', session_id=session.session_id, env_override={})

        # Fallback to Stripe HK / US works when Airwallex is unconfigured.
        env_stripe_only = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_WEB_CHECKOUT_ENABLED: 'on',
            ENV_STRIPE_US_SECRET_KEY: 'sk_test_us_only_01',
        }
        s_us, _ = svc.create_session(
            user_id='alice',
            client_request_id='req-us-fallback',
            sku_id='pass_sprint_7d',
            env=env_stripe_only,
            now=NOW,
        )
        self.assertEqual(s_us.payment_rail, 'stripe_us')
        self.assertEqual(s_us.legal_entity, 'US_NM')


class TestPublicTripShareZeroPiiFirewall(unittest.TestCase):
    def test_allowlist_strips_private_keys_and_rejects_pii_leaks_in_public_fields(self):
        raw_with_private_fields = {
            'title': '10-Day Beijing & Xi’an Classic',
            'locale': 'en',
            'city_keys': ['CN_110000', 'CN_610100'],
            # Private fields that MUST be stripped out completely:
            'hotel_room': 'Room 1208',
            'flight_pnr': 'PNR: X7K9Q2',
            'passport_no': 'E12345678',
            'phone': '+86 13800138000',
            'email': 'traveler@example.com',
            'allergies': ['peanut', 'shellfish'],
            'personal_memories': ['Travels with elderly mother'],
            'days': [
                {
                    'day_index': 1,
                    'city_label': 'Beijing',
                    'theme': 'Imperial Axis',
                    'room_number': '1208',
                    'stops': [
                        {
                            'place_id': 'pl_bj_gugong',
                            'name_en': 'Palace Museum (Forbidden City)',
                            'name_zh': '故宫博物院',
                            'area_label': 'Dongcheng',
                            'time_slot': '09:00-12:30',
                            'public_address_zh': '北京市东城区景山前街4号',
                            'official_only': True,
                            'official_booking_rule': 'Book 7 days ahead at 20:00 Beijing time on official portal.',
                            'booking_ref': 'BK-99887766',
                            'guest_phone': '13800138000',
                            'allergy_note': 'Severe peanut allergy',
                        }
                    ],
                }
            ],
        }
        sanitized = sanitize_trip_for_public_share(raw_with_private_fields)
        dumped = json.dumps(sanitized, ensure_ascii=False)
        for forbidden in (
            '1208', 'X7K9Q2', 'E12345678', '13800138000', 'traveler@example.com',
            'peanut', 'shellfish', 'BK-99887766', 'elderly mother',
        ):
            self.assertNotIn(forbidden, dumped)
        self.assertEqual(sanitized['days'][0]['stops'][0]['name_zh'], '故宫博物院')

        # Negative leak tests: ANY PII injected into allowlisted public strings MUST fail closed!
        leak_payloads = [
            ('room_en', 'Meet in lobby near Room 1208'),
            ('room_zh', '住在房号802等车'),
            ('pnr', 'Flight confirmation PNR: ABC123'),
            ('booking_ref', '订单号：202612289988'),
            ('passport', 'Bring passport E12345678'),
            ('cn_mobile', 'Call driver 13800138000'),
            ('intl_phone', 'WhatsApp +1-415-555-0199'),
            ('email', 'Send copy to alice@example.com'),
            ('allergy_en', 'Warning: severe peanut allergy'),
            ('allergy_zh', '注意：同行人花生过敏'),
            ('card', 'Card 4111-1111-1111-1111'),
            ('fullwidth_email', '联系 ａｌｉｃｅ＠ｅｘａｍｐｌｅ．ｃｏｍ'),
        ]
        for label, bad_note in leak_payloads:
            with self.subTest(leak=label):
                bad_trip = {
                    'title': 'Beijing Day 1',
                    'days': [
                        {
                            'day_index': 1,
                            'stops': [{'name_en': 'Temple of Heaven', 'notes_public': bad_note}],
                        }
                    ],
                }
                with self.assertRaises(TripSharePIIViolationError):
                    sanitize_trip_for_public_share(bad_trip)

    def test_trip_share_lifecycle_login_free_read_vote_and_revoke_http(self):
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_WEB_CHECKOUT_ENABLED: 'on',
            ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_cid_http_01',
            ENV_AIRWALLEX_HK_API_KEY: 'awx_key_http_01',
            ENV_AIRWALLEX_HK_WEBHOOK_SECRET: 'awx_whsec_http_01',
            ENV_WEB_HANDOFF_SECRET_B64: HANDOFF_SECRET_B64,
        }
        awx_client, _ = _make_airwallex_mock_client(env)
        services = CommerceServices(
            airwallex_client=awx_client,
            env_provider=lambda: env,
            auth_verifier=lambda req: (
                CallerIdentity(user_id=req.headers['X-Test-User'], subject=req.headers['X-Test-User'])
                if req.headers.get('X-Test-User')
                else None
            ),
            clock=lambda: NOW,
        )
        client = TestClient(create_commerce_app(services))

        # Create share (authenticated).
        create_resp = client.post(
            '/v1/trip-shares',
            headers={'X-Test-User': 'owner-1'},
            json={
                'trip': {
                    'title': 'Shanghai 3 Days',
                    'city_keys': ['CN_310000'],
                    'hotel_room': 'Room 1502',
                    'days': [
                        {
                            'day_index': 1,
                            'city_label': 'Shanghai',
                            'stops': [{'name_en': 'The Bund', 'name_zh': '外滩'}],
                        }
                    ],
                }
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        data = create_resp.json()
        short_id = data['short_id']
        self.assertNotIn('1502', json.dumps(data))
        self.assertIn(f'https://go2china.space/t/{short_id}?action=clone', data['universal_link_clone_url'])

        # Login-free public GET succeeds with noindex header.
        pub = client.get(f'/v1/trip-shares/{short_id}')
        self.assertEqual(pub.status_code, 200)
        self.assertIn('noindex', pub.headers.get('x-robots-tag', ''))
        self.assertEqual(pub.json()['view_count'], 1)

        # Login-free companion vote works and deduplicates per voter.
        vote1 = client.post(f'/v1/trip-shares/{short_id}/votes', json={'day_index': 1, 'stop_index': 1, 'reaction': 'upvote'})
        self.assertEqual(vote1.status_code, 200)
        self.assertEqual(vote1.json()['votes']['d1_s1']['upvote'], 1)

        # Non-owner cannot revoke; owner revocation makes GET return 404 immediately.
        self.assertEqual(client.delete(f'/v1/trip-shares/{short_id}', headers={'X-Test-User': 'other'}).status_code, 404)
        self.assertEqual(client.delete(f'/v1/trip-shares/{short_id}', headers={'X-Test-User': 'owner-1'}).status_code, 200)
        self.assertEqual(client.get(f'/v1/trip-shares/{short_id}').status_code, 404)


class TestShortLivedSseDirectTokenAndV2TurnsOffload(unittest.TestCase):
    def test_sse_token_issue_verify_turn_binding_expiry_rate_limit_and_v2_events_direct_auth(self):
        clock_now = [1_800_000_000.0]
        # Fail-closed when secret is absent.
        unconfigured = SseDirectTokenService(env={})
        with self.assertRaises(SseStreamTokenNotConfiguredError):
            unconfigured.issue(scope='scope-a', turn_id='turn_1')

        svc = SseDirectTokenService(
            env={ENV_SSE_STREAM_TOKEN_SECRET_B64: SSE_SECRET_B64},
            max_per_window=3,
            window_seconds=60.0,
            clock=lambda: clock_now[0],
        )
        issued = svc.issue(scope='scope-a', turn_id='turn_123', ttl_seconds=60)
        claims = svc.verify(issued.stream_token, expected_turn_id='turn_123')
        self.assertEqual(claims.scope, 'scope-a')
        self.assertEqual(claims.turn_id, 'turn_123')

        # Wrong turn_id rejected.
        with self.assertRaises(SseStreamTokenError):
            svc.verify(issued.stream_token, expected_turn_id='turn_other')
        # Tampered token rejected.
        with self.assertRaises(SseStreamTokenError):
            svc.verify(issued.stream_token[:-2] + 'xx', expected_turn_id='turn_123')
        # Rate limit triggers after 3 issuances in 60s.
        svc.issue(scope='scope-a', turn_id='turn_123')
        svc.issue(scope='scope-a', turn_id='turn_123')
        with self.assertRaises(SseStreamTokenRateLimitError):
            svc.issue(scope='scope-a', turn_id='turn_123')
        # Expired token rejected after 61s.
        clock_now[0] += 61.0
        with self.assertRaises(SseStreamTokenError):
            svc.verify(issued.stream_token, expected_turn_id='turn_123')

        # End-to-end with FastAPI /v2/turns + /v2/turns/stream-tokens + direct GET /v2/turns/{id}/events!
        engine = V4TurnEngine(mac_key=b'v4-turn-hmac-key-for-b110-5-test')
        app = FastAPI()
        sse_svc = SseDirectTokenService(
            env={ENV_SSE_STREAM_TOKEN_SECRET_B64: SSE_SECRET_B64},
            clock=lambda: clock_now[0],
        )

        def resolver(req):
            return req.headers.get('X-Test-Scope')

        register_v2_turns_routes(
            app,
            engine,
            scope_resolver=resolver,
            sse_token_service=sse_svc,
            direct_sse_base_url='https://api.go2china.space',
        )
        client = TestClient(app)
        create = client.post(
            '/v2/turns',
            headers={'X-Test-Scope': 'scope-alice'},
            json={
                'request_id': 'req_sse_001',
                'episode_id': 'ep_sse_001',
                'mode': 'preview',
                'view': {'device_alias': 'web-1', 'view_id': 'v1', 'revision': 1},
                'input_ref': 'msg_001',
                'locale': 'de',
            },
        )
        self.assertEqual(create.status_code, 200)
        turn_id = create.json()['turn_id']

        # Cross-tenant user cannot mint stream token for Alice's turn (404 zero oracle).
        denied = client.post(
            '/v2/turns/stream-tokens',
            headers={'X-Test-Scope': 'scope-mallory'},
            json={'turn_id': turn_id},
        )
        self.assertEqual(denied.status_code, 404)

        # Alice mints a short-lived direct SSE token (never exposes session token!).
        mint = client.post(
            '/v2/turns/stream-tokens',
            headers={'X-Test-Scope': 'scope-alice'},
            json={'turn_id': turn_id, 'ttl_seconds': 60},
        )
        self.assertEqual(mint.status_code, 200)
        stream_tok = mint.json()['stream_token']
        self.assertEqual(mint.json()['direct_url'], f'https://api.go2china.space/v2/turns/{turn_id}/events')

        # Direct GET /v2/turns/{id}/events with ONLY the short-lived stream token (no session header!) succeeds.
        direct_ev = client.get(
            f'/v2/turns/{turn_id}/events?follow=false',
            headers={'Authorization': f'Bearer {stream_tok}'},
        )
        self.assertEqual(direct_ev.status_code, 200)

        # Query-param EventSource auth also works for that exact turn_id, and fails for any tampered token.
        direct_qs = client.get(f'/v2/turns/{turn_id}/events?follow=false&stream_token={stream_tok}')
        self.assertEqual(direct_qs.status_code, 200)
        bad_qs = client.get(f'/v2/turns/{turn_id}/events?follow=false&stream_token={stream_tok}tamper')
        self.assertEqual(bad_qs.status_code, 401)


class TestPiiGuardOpaqueHexIdHardeningRegression(unittest.TestCase):
    """Wave 1 micro-defect regression: random hex quote_id/order_id must never false-positive as phone/PAN/passport."""

    def test_exact_24hex_quote_ids_and_32hex_order_ids_with_mobile_or_luhn_digits_do_not_false_positive(self):
        mobile_24hex = 'a13800138000bcdef0123456'
        luhn_24hex = 'a4111111111111111bcdef01'
        for prefix in ('qe', 'qh', 'qt', 'mf', 'ea'):
            for body in (mobile_24hex, luhn_24hex):
                qid = f'{prefix}_{body}'
                assert_no_sensitive_data({'quote_id': qid})
                self.assertEqual(redact_for_log({'quote_id': qid})['quote_id'], qid)

        for prefix in ('co', 'tp', 'cp', 'wc', 'ht', 'ep'):
            oid = f'{prefix}_4111111111111111a0b1c2d3e4f50123'
            assert_no_sensitive_data({'order_id': oid})
            self.assertEqual(redact_for_log({'order_id': oid})['order_id'], oid)

        # Non-exact / tampered quote_id containing Luhn PAN still fails closed.
        with self.assertRaises(SensitiveDataError):
            assert_no_sensitive_data({'quote_id': 'qe_4111111111111111'})

    def test_generate_safe_opaque_id_redraws_and_deterministic_fallback_passes_funnel_pii_detector(self):
        # 1. Redraws automatically when first random hex embeds CN mobile 13800138000.
        seq = iter([
            'a13800138000bcdef0123456',
            'ab01cd23ef45ab67cd89ef01',
        ])
        qid = generate_safe_opaque_id('qe', 12, token_hex_fn=lambda _: next(seq))
        self.assertEqual(qid, 'qe_ab01cd23ef45ab67cd89ef01')
        self.assertFalse(has_pii_like_digit_run(qid))
        self.assertIsNone(detect_pii_in_value(qid))

        # 2. Deterministic fallback when all 32 draws embed CN mobile + Luhn PAN still yields valid 32-hex ID!
        always_mobile = lambda _: '13800138000411111111111111110000'
        safe_oid = generate_safe_opaque_id('co', 16, token_hex_fn=always_mobile)
        self.assertEqual(len(safe_oid), 3 + 32)
        self.assertFalse(has_pii_like_digit_run(safe_oid))
        self.assertIsNone(detect_pii_in_value(safe_oid))
        assert_no_sensitive_data({'order_id': safe_oid})

        # 3. Stress test: 2,000 generated quote_ids & order_ids NEVER trip pii_guard or funnel_telemetry!
        for _ in range(1_000):
            o = generate_safe_opaque_id('co', 16)
            q = generate_safe_opaque_id('qe', 12)
            self.assertIsNone(detect_pii_in_value(o), o)
            self.assertIsNone(detect_pii_in_value(q), q)
            assert_no_sensitive_data({'order_id': o, 'quote_id': q})


if __name__ == '__main__':
    unittest.main()
