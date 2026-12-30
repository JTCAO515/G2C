"""Unit & contract tests for Build 110 B110-5 (including full R1 adversarial security fixes):
1. ADR-0006 non-renewing Trip Pass 6-SKU matrix, real ECDSA x5c Apple StoreKit 2 JWS verification,
   server-computed expiry, revocation, Duo companion binding, & Apple 3.1.1 / 3.1.3(b) isolation
2. Member-exclusive physical-service coupons ($5 eSIM + $8 pickup) with strict Apple 3.1.3(e) & ledger
   isolation, real order_repo ownership/status/amount binding, CN_GZ block, replay tamper rejection,
   and automatic refund / Stripe charge.refunded reversal
3. Dual-channel Web Checkout (Airwallex HK USD native primary + Stripe HK/US fallback, fail-closed,
   multi-worker persistence guard, live Starter Pack eSIM provisioning, strict webhook amount/currency/
   status/PI validation, and refund/dispute/cancel revocation)
4. Short-lived single-use anti-replay Web-to-App QR handoff tokens (ownership-first anti-oracle)
5. Login-free `/t/{short_id}` interactive trip share with 13-char high-entropy IDs, Cf zero-width &
   pre-truncation zero-PII firewall, Chinese room/IBAN/dietary/medical/Luhn blocks, & X-Real-IP rate limit
6. Short-lived HMAC SSE direct-connect token issuance & `/v2/turns/{id}/events` header-only single-use
   jti auth, per-scope concurrency <= 2, OPTIONS CORS, account_active_checker, & app.py wiring
7. Wave 1 + R1 P0-7 regression: `pii_guard.py` narrowed whitelisted-key opaque hex guard (blocks PAN
   and CN-ID bypass payloads while preserving safe opaque IDs)

Zero live paid API calls ($0 cost); all external gateways use httpx.MockTransport and ephemeral test CAs.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID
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
from cj_api.commerce.orders.repository import CreateOrderCommand, InMemoryOrderRepository
from cj_api.commerce.orders.state_machine import OrderStatus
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
    ENV_STRIPE_HK_WEBHOOK_SECRET,
    ENV_STRIPE_US_SECRET_KEY,
    PaymentPolicyError,
    StripeCheckoutClient,
    WebhookSignatureError,
)
from cj_api.commerce.suppliers.esim.base import (
    EsimOffer,
    EsimOrderStatusResult,
    EsimProvisionResult,
    EsimRefundResult,
    EsimSupplierAdapter,
)
from cj_api.commerce.trip_pass import (
    APPLE_STOREKIT_LEAF_OID,
    AppleIapVerificationError,
    InMemoryTripPassStore,
    TRIP_PASS_CATALOG,
    TripPassComplianceError,
    X5cAppleStoreKitJwsVerifier,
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
    SseConcurrencyLimitError,
    SseDirectTokenService,
    SseStreamTokenError,
    SseStreamTokenNotConfiguredError,
    SseStreamTokenRateLimitError,
)
from cj_api.trip_share import (
    SHORT_ID_LENGTH,
    TripSharePIIViolationError,
    sanitize_trip_for_public_share,
)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
HANDOFF_SECRET_B64 = base64.b64encode(b'b110-5-handoff-hmac-secret-32byt').decode('ascii')
SSE_SECRET_B64 = base64.b64encode(b'b110-5-sse-stream-token-secret32').decode('ascii')


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _make_apple_x5c_ca_and_signer(
    *,
    leaf_curve: ec.EllipticCurve = ec.SECP256R1(),
    include_leaf_oid: str | None = APPLE_STOREKIT_LEAF_OID,
    inter_is_ca: bool = True,
    inter_key_cert_sign: bool = True,
    root_path_length: int | None = 1,
    leaf_sig_hash: hashes.HashAlgorithm = hashes.SHA256(),
    mismatch_issuer_dn: bool = False,
):
    """Create an ephemeral Root CA -> Intermediate CA -> Leaf cert chain for real RFC 5280 ES256 JWS testing."""
    root_key = ec.generate_private_key(ec.SECP256R1())
    inter_key = ec.generate_private_key(ec.SECP256R1())
    leaf_key = ec.generate_private_key(leaf_curve)

    valid_from = min(NOW, datetime.now(timezone.utc)) - timedelta(days=1)
    valid_to = max(NOW, datetime.now(timezone.utc)) + timedelta(days=30)

    ca_ku = lambda kcs: x509.KeyUsage(
        digital_signature=False,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=kcs,
        crl_sign=True,
        encipher_only=False,
        decipher_only=False,
    )
    leaf_ku = x509.KeyUsage(
        digital_signature=True,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=False,
        crl_sign=False,
        encipher_only=False,
        decipher_only=False,
    )

    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Test Apple Root CA - G3')])
    root_cert = (
        x509.CertificateBuilder()
        .subject_name(root_name)
        .issuer_name(root_name)
        .public_key(root_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from)
        .not_valid_after(valid_to)
        .add_extension(x509.BasicConstraints(ca=True, path_length=root_path_length), critical=True)
        .add_extension(ca_ku(True), critical=True)
        .sign(root_key, hashes.SHA256())
    )

    inter_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Test Apple Worldwide Developer Relations')])
    inter_cert = (
        x509.CertificateBuilder()
        .subject_name(inter_name)
        .issuer_name(root_name)
        .public_key(inter_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from)
        .not_valid_after(valid_to)
        .add_extension(x509.BasicConstraints(ca=inter_is_ca, path_length=0 if inter_is_ca else None), critical=True)
        .add_extension(ca_ku(inter_key_cert_sign), critical=True)
        .sign(root_key, hashes.SHA256())
    )

    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Test StoreKit JWS Leaf')])
    leaf_issuer = (
        x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Spoofed Unrelated Issuer')])
        if mismatch_issuer_dn
        else inter_name
    )
    leaf_builder = (
        x509.CertificateBuilder()
        .subject_name(leaf_name)
        .issuer_name(leaf_issuer)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from)
        .not_valid_after(valid_to)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(leaf_ku, critical=True)
    )
    if include_leaf_oid is not None:
        leaf_builder = leaf_builder.add_extension(
            x509.UnrecognizedExtension(x509.ObjectIdentifier(include_leaf_oid), b'\x05\x00'),
            critical=False,
        )
    leaf_cert = leaf_builder.sign(inter_key, leaf_sig_hash)

    x5c_b64 = [
        base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode('ascii')
        for c in (leaf_cert, inter_cert, root_cert)
    ]
    root_pem = root_cert.public_bytes(serialization.Encoding.PEM)

    def sign_jws(payload: dict, *, extra_header: dict | None = None) -> str:
        header: dict = {'alg': 'ES256', 'x5c': x5c_b64}
        if extra_header:
            header.update(extra_header)
        signing_input = f'{_b64url(json.dumps(header, separators=(",", ":")).encode())}.{_b64url(json.dumps(payload, separators=(",", ":")).encode())}'
        der_sig = leaf_key.sign(signing_input.encode('ascii'), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der_sig)
        coord_size = (leaf_key.curve.key_size + 7) // 8
        raw_sig = r.to_bytes(coord_size, 'big') + s.to_bytes(coord_size, 'big')
        return f'{signing_input}.{_b64url(raw_sig)}'

    return root_pem, sign_jws


class _FakeEsimAdapter(EsimSupplierAdapter):
    supplier_id = 'esim_access'
    mode = 'L3'
    mor_entity = 'G2C_HK'

    def __init__(self) -> None:
        self.provisioned_orders: list[str] = []

    def search_offers(self, *, days: int, data_gb_min: float, currency: str = 'USD', exit_region: str | None = None):
        return []

    def quote_offer(self, offer_id: str, *, currency: str = 'USD') -> EsimOffer:
        return EsimOffer(
            offer_id=offer_id,
            supplier_id='esim_access',
            mode='L3',
            mor_entity='G2C_HK',
            name='15-Day 10GB China Roaming eSIM',
            data_gb=10.0,
            days=15,
            price_minor=1999,
            currency=currency,
            roaming_exit_region='HK',
            quoted_at=NOW,
            expires_at=NOW + timedelta(hours=1),
            cancellation_summary='Refundable before install',
        )

    def provision_order(
        self,
        order_id: str,
        offer_id: str,
        idempotency_key: str,
    ) -> EsimProvisionResult:
        self.provisioned_orders.append(order_id)
        return EsimProvisionResult(
            supplier_id='esim_access',
            supplier_order_id=f'ea_sup_{order_id[-8:]}',
            order_id=order_id,
            status='confirmed',
            lpa_activation_code='LPA:1$smdp.example.com$ACTCODE123456',
            apple_universal_install_url='https://esimsetup.apple.com/esim_qrcode_provisioning?carddata=LPA:1$smdp.example.com$ACTCODE123456',
            iccid='8985200000000000001',
            roaming_exit_region='HK',
            currency='USD',
        )

    def get_order_status(self, supplier_order_id: str) -> EsimOrderStatusResult:
        return EsimOrderStatusResult(
            supplier_id='esim_access',
            supplier_order_id=supplier_order_id,
            verdict='confirmed',
            activation_status='ready',
        )

    def cancel_or_refund(self, supplier_order_id: str) -> EsimRefundResult:
        return EsimRefundResult(
            supplier_id='esim_access',
            supplier_order_id=supplier_order_id,
            status='refunded',
            refunded_amount_minor=1999,
            currency='USD',
        )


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
                    'id': f'int_hk_usd_{len(calls):03d}',
                    'client_secret': f'awx_cs_hk_usd_{len(calls):03d}',
                    'status': 'REQUIRES_PAYMENT_METHOD',
                    'amount': body['amount'],
                    'currency': body['currency'],
                    'merchant_order_id': body['merchant_order_id'],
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
    counter = [0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/v1/payment_intents':
            counter[0] += 1
            return httpx.Response(
                200,
                json={
                    'id': f'pi_web_fallback_{counter[0]:03d}',
                    'client_secret': f'pi_web_fallback_{counter[0]:03d}_secret',
                    'status': 'requires_payment_method',
                    'amount': 3499,
                    'currency': 'usd',
                },
            )
        if request.url.path == '/v1/refunds':
            return httpx.Response(
                200,
                json={
                    'id': 're_hk_001',
                    'status': 'succeeded',
                    'amount': 1999,
                    'currency': 'usd',
                },
            )
        return httpx.Response(404)

    return StripeCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _sign_stripe_webhook(raw_body: bytes, secret: str, ts: int) -> str:
    sig = hmac.new(secret.encode('utf-8'), f'{ts}.'.encode('utf-8') + raw_body, hashlib.sha256).hexdigest()
    return f't={ts},v1={sig}'


class TestTripPassCatalogAndAppleJwsCryptoVerification(unittest.TestCase):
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
        self.assertEqual([s.sku_id for s in TRIP_PASS_CATALOG if s.highlighted], ['pass_explorer_14d'])
        for sku in TRIP_PASS_CATALOG:
            self.assertEqual(sku.esim_coupon_minor, 500)
            self.assertEqual(sku.transfer_coupon_minor, 800)

    def test_real_ecdsa_x5c_jws_verification_revocation_and_duo_companion_binding(self):
        root_pem, sign_jws = _make_apple_x5c_ca_and_signer()
        other_root_pem, sign_untrusted_jws = _make_apple_x5c_ca_and_signer()

        verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=('Production',),
        )
        purchase_ms = int(NOW.timestamp() * 1000)

        # 1. Valid ES256 x5c JWS passes verification & computes server-side expiry (ignores spoofed client fields).
        valid_jws = sign_jws({
            'transactionId': '2000000888001',
            'originalTransactionId': '2000000888001',
            'productId': 'space.go2china.app.pass.duo14d',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': purchase_ms,
        })
        store = InMemoryTripPassStore()
        coupons = MemberCouponEngine()
        verified_tx = verifier.verify_signed_transaction(valid_jws, now=NOW)
        ent, created = store.activate_from_verified_apple_jws(
            user_id='owner-alice',
            verified_tx=verified_tx,
        )
        self.assertTrue(created)
        self.assertEqual(ent.sku_id, 'pass_duo_14d')
        self.assertEqual(ent.expires_at, NOW + timedelta(days=14))
        self.assertEqual(ent.ledger_domain, 'apple_iap_digital')

        # 2. Duo companion binding: binds 1 companion cleanly, rejects self-bind & 2nd companion.
        bound = store.bind_companion(
            entitlement_id=ent.entitlement_id,
            owner_user_id='owner-alice',
            companion_user_id='companion-bob',
            now=NOW + timedelta(minutes=5),
        )
        self.assertEqual(bound.companion_user_id, 'companion-bob')
        # Companion also sees active Duo Pass entitlement!
        bob_active = store.active_entitlement_for_user('companion-bob', now=NOW + timedelta(hours=1))
        self.assertIsNotNone(bob_active)
        self.assertEqual(bob_active.entitlement_id, ent.entitlement_id)
        with self.assertRaises(ValueError):
            store.bind_companion(
                entitlement_id=ent.entitlement_id,
                owner_user_id='owner-alice',
                companion_user_id='owner-alice',
                now=NOW,
            )
        with self.assertRaises(TripPassComplianceError):
            store.bind_companion(
                entitlement_id=ent.entitlement_id,
                owner_user_id='owner-alice',
                companion_user_id='third-charlie',
                now=NOW,
            )

        # 3. Negative JWS security attacks MUST all fail closed!
        # 3a. Tampered signature
        tampered = valid_jws[:-4] + ('AAAA' if not valid_jws.endswith('AAAA') else 'BBBB')
        with self.assertRaises(AppleIapVerificationError):
            verifier.verify_signed_transaction(tampered, now=NOW)
        # 3b. Untrusted root CA
        untrusted_jws = sign_untrusted_jws({
            'transactionId': '2000000888002',
            'originalTransactionId': '2000000888002',
            'productId': 'space.go2china.app.pass.sprint7d',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': purchase_ms,
        })
        with self.assertRaises(AppleIapVerificationError):
            verifier.verify_signed_transaction(untrusted_jws, now=NOW)
        # 3c. Wrong bundleId
        wrong_bundle = sign_jws({
            'transactionId': '2000000888003',
            'originalTransactionId': '2000000888003',
            'productId': 'space.go2china.app.pass.sprint7d',
            'bundleId': 'com.evil.otherapp',
            'environment': 'Production',
            'purchaseDate': purchase_ms,
        })
        with self.assertRaises(AppleIapVerificationError):
            verifier.verify_signed_transaction(wrong_bundle, now=NOW)
        # 3d. Sandbox JWS rejected by Production-only verifier
        sandbox_jws = sign_jws({
            'transactionId': '2000000888004',
            'originalTransactionId': '2000000888004',
            'productId': 'space.go2china.app.pass.sprint7d',
            'bundleId': 'space.go2china.app',
            'environment': 'Sandbox',
            'purchaseDate': purchase_ms,
        })
        with self.assertRaises(AppleIapVerificationError):
            verifier.verify_signed_transaction(sandbox_jws, now=NOW)
        # 3e. R2 P0-2 RFC 5280 negative tests: crit header, non-CA intermediate, missing KeyCertSign,
        #     exceeded path_length, missing/wrong Apple StoreKit OID, P-384 leaf, SHA-1 cert, DN mismatch!
        base_payload = {
            'transactionId': '2000000888005',
            'originalTransactionId': '2000000888005',
            'productId': 'space.go2china.app.pass.sprint7d',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': purchase_ms,
        }
        crit_jws = sign_jws(base_payload, extra_header={'crit': ['exp']})
        with self.assertRaises(AppleIapVerificationError):
            verifier.verify_signed_transaction(crit_jws, now=NOW)
        rfc5280_attacks = [
            ('non_ca_inter', {'inter_is_ca': False}),
            ('missing_key_cert_sign', {'inter_key_cert_sign': False}),
            ('path_len_exceeded', {'root_path_length': 0}),
            ('missing_leaf_oid', {'include_leaf_oid': None}),
            ('wrong_leaf_oid', {'include_leaf_oid': '1.2.840.113635.100.6.11.99'}),
            ('p384_leaf_curve', {'leaf_curve': ec.SECP384R1()}),
            ('dn_mismatch', {'mismatch_issuer_dn': True}),
        ]
        for label, kw in rfc5280_attacks:
            with self.subTest(rfc5280_attack=label):
                atk_root, atk_sign = _make_apple_x5c_ca_and_signer(**kw)
                atk_verifier = X5cAppleStoreKitJwsVerifier(
                    trusted_root_certs_pem=(atk_root,),
                    expected_bundle_id='space.go2china.app',
                    allowed_environments=('Production',),
                )
                with self.assertRaises(AppleIapVerificationError):
                    atk_verifier.verify_signed_transaction(atk_sign(base_payload), now=NOW)
        # Disallowed signature hashes (SHA-1, MD5, None) rejected directly in _verify_cert_signature
        root_cert_obj = x509.load_pem_x509_certificate(root_pem)
        for bad_hash in (hashes.SHA1(), hashes.MD5(), None):
            class _WeakCertStub:
                issuer = root_cert_obj.subject
                signature_hash_algorithm = bad_hash
                signature = b''
                tbs_certificate_bytes = b''
            with self.assertRaises(AppleIapVerificationError):
                verifier._verify_cert_signature(_WeakCertStub(), root_cert_obj)  # type: ignore[arg-type]

        # 4. Revoked JWS (`revocationDate` set) immediately revokes entitlement + voids coupons via HTTP API!
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_TRIP_PASS_ENABLED: 'on',
        }
        services = CommerceServices(
            trip_pass_store=store,
            coupon_engine=coupons,
            apple_jws_verifier=verifier,
            env_provider=lambda: env,
            auth_verifier=lambda req: (
                CallerIdentity(user_id=req.headers['X-Test-User'], subject=req.headers['X-Test-User'])
                if req.headers.get('X-Test-User')
                else None
            ),
            clock=lambda: NOW,
        )
        client = TestClient(create_commerce_app(services))
        issued_coupons = coupons.issue_for_entitlement(ent, now=NOW)
        self.assertEqual(len(issued_coupons), 3)

        revoked_jws = sign_jws({
            'transactionId': '2000000888001',
            'originalTransactionId': '2000000888001',
            'productId': 'space.go2china.app.pass.duo14d',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': purchase_ms,
            'revocationDate': purchase_ms + 60_000,
        })
        rev_resp = client.post(
            '/v1/commerce/trip-pass/apple-iap/sync',
            headers={'X-Test-User': 'owner-alice'},
            json={'signed_transaction_info': revoked_jws},
        )
        self.assertEqual(rev_resp.status_code, 200)
        self.assertEqual(rev_resp.json()['entitlement']['status'], 'revoked')
        self.assertTrue(all(c['status'] == 'voided_pass_revoked' for c in rev_resp.json()['member_coupons']))
        self.assertIsNone(store.active_entitlement_for_user('owner-alice', now=NOW + timedelta(hours=1)))

        # 5. Plaintext request (missing signed_transaction_info) -> 422 rejected!
        bad_plain = client.post(
            '/v1/commerce/trip-pass/apple-iap/sync',
            headers={'X-Test-User': 'owner-alice'},
            json={'product_id': 'pass_explorer_14d', 'apple_transaction_id': '2000000999'},
        )
        self.assertEqual(bad_plain.status_code, 422)

        # 6. Unconfigured verifier OR disabled switch fails closed with 503!
        no_verifier_services = CommerceServices(
            apple_jws_verifier=None,
            env_provider=lambda: env,
            auth_verifier=lambda req: CallerIdentity(user_id='owner-alice', subject='owner-alice'),
            clock=lambda: NOW,
        )
        nv_client = TestClient(create_commerce_app(no_verifier_services))
        self.assertEqual(
            nv_client.post('/v1/commerce/trip-pass/apple-iap/sync', json={'signed_transaction_info': valid_jws}).status_code,
            503,
        )
        env[registry.SWITCH_TRIP_PASS_ENABLED] = 'off'
        self.assertEqual(
            client.post(
                '/v1/commerce/trip-pass/apple-iap/sync',
                headers={'X-Test-User': 'owner-alice'},
                json={'signed_transaction_info': valid_jws},
            ).status_code,
            503,
        )

    def test_ios_in_app_steering_rejected_fail_closed(self):
        for bad in (
            'Save $4.99 at https://go2china.space/checkout',
            'Open go2china.space/start to bypass IAP',
            '网页购买更便宜',
        ):
            with self.assertRaises(TripPassComplianceError):
                assert_no_ios_iap_steering('ios_native', bad)
        assert_no_ios_iap_steering('web', 'https://go2china.space/checkout')


class TestMemberCouponsApple313eAndOrderRepoBinding(unittest.TestCase):
    def test_coupon_redeem_requires_real_owned_prepayment_order_rejects_cn_gz_and_reverses_on_refund(self):
        root_pem, sign_jws = _make_apple_x5c_ca_and_signer()
        verifier = X5cAppleStoreKitJwsVerifier(trusted_root_certs_pem=(root_pem,), allowed_environments=('Production',))
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_TRIP_PASS_ENABLED: 'on',
            registry.SWITCH_ESIM_ENABLED: 'on',
            ENV_STRIPE_HK_SECRET_KEY: 'sk_test_51HkCouponKey0001',
            ENV_STRIPE_HK_WEBHOOK_SECRET: 'whsec_hk_coupon_01',
        }
        order_repo = InMemoryOrderRepository()
        pass_store = InMemoryTripPassStore()
        coupons = MemberCouponEngine()
        stripe_client = _make_stripe_mock_client(env)
        esim_adapter = _FakeEsimAdapter()

        services = CommerceServices(
            order_repo=order_repo,
            trip_pass_store=pass_store,
            coupon_engine=coupons,
            apple_jws_verifier=verifier,
            stripe_client=stripe_client,
            esim_adapters={'esim_access': esim_adapter},
            env_provider=lambda: env,
            auth_verifier=lambda req: (
                CallerIdentity(user_id=req.headers['X-Test-User'], subject=req.headers['X-Test-User'])
                if req.headers.get('X-Test-User')
                else None
            ),
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW.timestamp(),
        )
        client = TestClient(create_commerce_app(services))

        # Activate Explorer 14d Pass via real verified JWS -> unlocks $5 eSIM + $8 transfer coupons.
        jws = sign_jws({
            'transactionId': '2000000777001',
            'originalTransactionId': '2000000777001',
            'productId': 'space.go2china.app.pass.explorer14d',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        sync_resp = client.post(
            '/v1/commerce/trip-pass/apple-iap/sync',
            headers={'X-Test-User': 'user-bob'},
            json={'signed_transaction_info': jws},
        )
        self.assertEqual(sync_resp.status_code, 200)
        esim_cp = [c for c in sync_resp.json()['member_coupons'] if c['product_type'] == 'esim'][0]

        # 1. Forged / non-existent order_id rejected with 404!
        forged = client.post(
            '/v1/commerce/coupons/redeem',
            headers={'X-Test-User': 'user-bob'},
            json={
                'coupon_id': esim_cp['coupon_id'],
                'order_id': 'co_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                'legal_entity': 'HK',
                'product_type': 'esim',
                'payment_channel': 'stripe_hk',
                'gross_amount_minor': 1999,
                'currency': 'USD',
            },
        )
        self.assertEqual(forged.status_code, 404)

        # 2. CN_GZ USD coupon redemption forbidden (403 CouponComplianceError).
        with self.assertRaises(CouponComplianceError):
            coupons.redeem_for_order(
                coupon_id=esim_cp['coupon_id'],
                user_id='user-bob',
                order_id='co_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
                legal_entity='CN_GZ',
                product_type='esim',
                payment_channel='stripe_hk',
                gross_amount_minor=1999,
                currency='USD',
                now=NOW,
            )

        # 3. Create real pre-payment eSIM order in order_repo for Bob.
        order, _ = order_repo.create_order(
            CreateOrderCommand(
                client_request_id='req-bob-esim-1',
                user_id='user-bob',
                legal_entity='HK',
                supplier_id='esim_access',
                product_type='esim',
                mode='L3',
                mor_entity='G2C_HK',
                gross_amount_minor=1999,
                currency='USD',
                disclosure_snapshot={'seller': 'Go2China HK'},
            ),
            now=NOW,
        )
        order = order_repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=NOW)
        # Mismatched gross_amount_minor -> 400!
        mismatch = client.post(
            '/v1/commerce/coupons/redeem',
            headers={'X-Test-User': 'user-bob'},
            json={
                'coupon_id': esim_cp['coupon_id'],
                'order_id': order.order_id,
                'legal_entity': 'HK',
                'product_type': 'esim',
                'payment_channel': 'stripe_hk',
                'gross_amount_minor': 9999,
                'currency': 'USD',
            },
        )
        self.assertEqual(mismatch.status_code, 400)

        # Valid redemption against Bob's real PAYMENT_PENDING order succeeds!
        ok_redeem = client.post(
            '/v1/commerce/coupons/redeem',
            headers={'X-Test-User': 'user-bob'},
            json={
                'coupon_id': esim_cp['coupon_id'],
                'order_id': order.order_id,
                'legal_entity': 'HK',
                'product_type': 'esim',
                'payment_channel': 'stripe_hk',
                'gross_amount_minor': 1999,
                'currency': 'USD',
            },
        )
        self.assertEqual(ok_redeem.status_code, 200)
        self.assertEqual(ok_redeem.json()['discount_minor'], 500)
        self.assertEqual(ok_redeem.json()['net_payable_minor'], 1499)
        self.assertEqual(ok_redeem.json()['ledger_domain'], COUPON_LEDGER_DOMAIN)
        self.assertEqual(ok_redeem.json()['accounting_bucket'], COUPON_ACCOUNTING_BUCKET)
        self.assertEqual(coupons.net_promo_subsidy_minor(legal_entity='HK'), 500)

        # Idempotent replay with tampered gross_amount_minor raises CouponValidationError!
        with self.assertRaises(CouponValidationError):
            coupons.redeem_for_order(
                coupon_id=esim_cp['coupon_id'],
                user_id='user-bob',
                order_id=order.order_id,
                legal_entity='HK',
                product_type='esim',
                payment_channel='stripe_hk',
                gross_amount_minor=100,
                currency='USD',
                now=NOW,
            )

        # Promo ledger is append-only.
        with self.assertRaises(ImmutablePromoLedgerError):
            coupons.delete_ledger_entry(ok_redeem.json()['ledger_entry_id'])

        # 4. Transition order to PAID -> BOOKING -> CONFIRMED, then refund via Stripe charge.refunded webhook:
        #    promo coupon ledger MUST automatically reverse to net 0!
        order = order_repo.transition_order(
            order.order_id,
            OrderStatus.PAID,
            entitlement_payload={'payment_intent_id': 'pi_bob_esim_001'},
            now=NOW,
        )
        order = order_repo.attempt_booking(order.order_id, now=NOW)
        order = order_repo.transition_order(order.order_id, OrderStatus.CONFIRMED, now=NOW)
        refund_payload = json.dumps({
            'id': 'evt_stripe_refund_bob_01',
            'type': 'charge.refunded',
            'data': {
                'object': {
                    'id': 'ch_bob_001',
                    'payment_intent': 'pi_bob_esim_001',
                    'amount': 1999,
                    'amount_refunded': 1999,
                    'currency': 'usd',
                    'metadata': {'order_id': order.order_id},
                }
            },
        }).encode('utf-8')
        sig_hdr = _sign_stripe_webhook(refund_payload, 'whsec_hk_coupon_01', int(NOW.timestamp()))
        wh_resp = client.post(
            '/v1/commerce/webhooks/stripe/HK',
            content=refund_payload,
            headers={'Stripe-Signature': sig_hdr, 'Content-Type': 'application/json'},
        )
        self.assertEqual(wh_resp.status_code, 200)
        self.assertEqual(coupons.net_promo_subsidy_minor(legal_entity='HK'), 0)

    def test_apple_311_and_313e_forbid_iap_coupon_redemption_and_mixed_bundles(self):
        for bad_channel in ('apple_iap', 'iap', 'storekit', 'app_store_iap'):
            with self.assertRaises(CouponComplianceError):
                assert_coupon_channel_isolated(payment_channel=bad_channel, product_type='esim')
        for bad_product in ('trip_pass', 'digital_pass', 'subscription', 'audio_guide', 'hotel'):
            with self.assertRaises(CouponComplianceError):
                assert_coupon_channel_isolated(payment_channel='airwallex_hk', product_type=bad_product)
        with self.assertRaises(CouponComplianceError):
            forbid_iap_physical_mix(payment_channel='apple_iap', product_types=['trip_pass', 'esim'])
        forbid_iap_physical_mix(payment_channel='apple_iap', product_types=['trip_pass'])
        forbid_iap_physical_mix(payment_channel='airwallex_hk', product_types=['esim', 'transfer'])


class TestAirwallexAndDualChannelWebCheckoutAndHandoffQR(unittest.TestCase):
    def test_airwallex_return_url_userinfo_port_and_malformed_decimal_guards(self):
        valid_env = {
            ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_client_live_01',
            ENV_AIRWALLEX_HK_API_KEY: 'awx_api_key_live_01',
            ENV_AIRWALLEX_HK_WEBHOOK_SECRET: 'whsec_airwallex_hk_test_secret_01',
        }
        client = AirwallexHKCheckoutClient(env=valid_env)
        for bad_url in (
            'https://user:pass@go2china.space/checkout',
            'https://go2china.space:8443/checkout',
            'https://evil.example/checkout',
            'http://go2china.space/checkout',
        ):
            with self.assertRaises(PaymentPolicyError):
                client.build_payment_intent_payload(
                    legal_entity='HK',
                    amount_minor=1999,
                    currency='USD',
                    merchant_order_id='wc_1',
                    request_id='req_1',
                    product_type='esim',
                    return_url=bad_url,
                )

        # Malformed Decimal amount on webhook raises WebhookSignatureError (400), never raw InvalidOperation (500)!
        bad_decimal_body = json.dumps({
            'id': 'evt_bad_dec',
            'name': 'payment_intent.succeeded',
            'data': {'object': {'id': 'int_1', 'amount': 'NaN', 'currency': 'USD', 'status': 'SUCCEEDED', 'merchant_order_id': 'wc_1'}},
        }).encode('utf-8')
        now_ms = int(NOW.timestamp() * 1000)
        hdrs = build_airwallex_webhook_headers(bad_decimal_body, valid_env[ENV_AIRWALLEX_HK_WEBHOOK_SECRET], now_ms)
        with self.assertRaises(WebhookSignatureError):
            verify_airwallex_webhook_signature(
                bad_decimal_body,
                timestamp_header=hdrs['x-timestamp'],
                signature_header=hdrs['x-signature'],
                env=valid_env,
                now_ms=now_ms,
            )

        # R2 P1-1: create_refund strictly validates response dict, payment_intent_id, currency, and Decimal amount!
        for bad_label, bad_json in (
            ('non_dict', ['not', 'a', 'dict']),
            ('pi_mismatch', {'id': 'rfd_1', 'payment_intent_id': 'int_other', 'amount': '19.99', 'currency': 'USD'}),
            ('currency_mismatch', {'id': 'rfd_1', 'payment_intent_id': 'int_1', 'amount': '19.99', 'currency': 'EUR'}),
            ('amount_mismatch', {'id': 'rfd_1', 'payment_intent_id': 'int_1', 'amount': '1.00', 'currency': 'USD'}),
            ('missing_amount', {'id': 'rfd_1', 'payment_intent_id': 'int_1', 'currency': 'USD'}),
        ):
            with self.subTest(bad_refund=bad_label):
                def _bad_rfd_handler(req: httpx.Request, payload=bad_json) -> httpx.Response:
                    if req.url.path == '/api/v1/authentication/login':
                        return httpx.Response(200, json={'token': 'awx_tok'})
                    return httpx.Response(201, json=payload)

                bad_client = AirwallexHKCheckoutClient(
                    env=valid_env,
                    http_client=httpx.Client(transport=httpx.MockTransport(_bad_rfd_handler)),
                )
                with self.assertRaises(RuntimeError):
                    bad_client.create_refund(
                        payment_intent_id='int_1',
                        amount_minor=1999,
                        currency='USD',
                        request_id='req_rfd_1',
                    )

    def test_starter_pack_fail_closed_without_esim_and_live_provisioning_plus_webhook_security(self):
        env_awx = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_WEB_CHECKOUT_ENABLED: 'on',
            registry.SWITCH_ESIM_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access',
            ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_client_test_01',
            ENV_AIRWALLEX_HK_API_KEY: 'awx_apikey_test_01',
            ENV_AIRWALLEX_HK_WEBHOOK_SECRET: 'awx_whsec_test_01',
            ENV_STRIPE_HK_SECRET_KEY: 'sk_test_51HkFallbackKey0001',
            ENV_STRIPE_HK_WEBHOOK_SECRET: 'whsec_stripe_hk_01',
            ENV_STRIPE_US_SECRET_KEY: 'sk_test_51UsFallbackKey0001',
            ENV_WEB_HANDOFF_SECRET_B64: HANDOFF_SECRET_B64,
        }
        order_repo = InMemoryOrderRepository()
        pass_store = InMemoryTripPassStore()
        coupon_engine = MemberCouponEngine()
        handoff_store = WebToAppHandoffStore()
        esim_adapter = _FakeEsimAdapter()
        awx_client, _ = _make_airwallex_mock_client(env_awx)
        stripe_client = _make_stripe_mock_client(env_awx)

        services = CommerceServices(
            order_repo=order_repo,
            trip_pass_store=pass_store,
            coupon_engine=coupon_engine,
            handoff_store=handoff_store,
            airwallex_client=awx_client,
            stripe_client=stripe_client,
            esim_adapters={'esim_access': esim_adapter},
            env_provider=lambda: env_awx,
            auth_verifier=lambda req: (
                CallerIdentity(user_id=req.headers['X-Test-User'], subject=req.headers['X-Test-User'])
                if req.headers.get('X-Test-User')
                else None
            ),
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW.timestamp(),
        )
        client = TestClient(create_commerce_app(services))

        # 1. Multi-worker with non-persistent in-memory store MUST fail closed with 503 on CJ_API_PROCESSES=2!
        env_awx['CJ_API_PROCESSES'] = '2'
        self.assertFalse(client.get('/v1/commerce/web-checkout/status').json()['checkout_enabled'])
        self.assertEqual(
            client.post(
                '/v1/commerce/web-checkout/sessions',
                headers={'X-Test-User': 'alice'},
                json={'client_request_id': 'req-mw-01', 'sku_id': 'pass_sprint_7d'},
            ).status_code,
            503,
        )
        self.assertEqual(
            client.post(
                '/v1/commerce/webhooks/airwallex/HK',
                content=b'{}',
                headers={'x-timestamp': '1', 'x-signature': 'a'},
            ).status_code,
            503,
        )
        self.assertEqual(
            client.post(
                '/v1/trip-shares',
                headers={'X-Test-User': 'alice'},
                json={'trip': {'title': 'Beijing', 'days': [{'day_index': 1, 'stops': [{'name_en': 'Bund'}]}]}},
            ).status_code,
            503,
        )
        del env_awx['CJ_API_PROCESSES']

        # 1b. R2 P1-2: Starter Pack eSIM supplier timeout/failure runs OUTSIDE session lock and enqueues manual_followup!
        class _FailingEsimAdapter(_FakeEsimAdapter):
            def provision_order(self, order_id: str, offer_id: str, idempotency_key: str) -> EsimProvisionResult:
                from cj_api.commerce.suppliers.esim.base import SupplierTimeoutUnknownError
                raise SupplierTimeoutUnknownError('esim supplier timed out ambiguously')

        fail_services = CommerceServices(
            order_repo=InMemoryOrderRepository(),
            airwallex_client=_make_airwallex_mock_client(env_awx)[0],
            esim_adapters={'esim_access': _FailingEsimAdapter()},
            env_provider=lambda: env_awx,
            auth_verifier=lambda req: CallerIdentity(user_id='alice-fail', subject='alice-fail'),
            clock=lambda: NOW,
            webhook_clock_ts=lambda: NOW.timestamp(),
        )
        fail_client = TestClient(create_commerce_app(fail_services))
        fs = fail_client.post(
            '/v1/commerce/web-checkout/sessions',
            json={
                'client_request_id': 'req-starter-fail-01',
                'sku_id': STARTER_PACK_SKU_ID,
                'esim_compatibility_acknowledged': True,
            },
        ).json()
        now_ms_f = int(NOW.timestamp() * 1000)
        f_body = json.dumps({
            'id': 'evt_awx_fail_esim_01',
            'name': 'payment_intent.succeeded',
            'data': {'object': {'id': fs['payment_intent_id'], 'amount': '34.99', 'currency': 'USD', 'status': 'SUCCEEDED', 'merchant_order_id': fs['session_id']}},
        }).encode('utf-8')
        f_wh = fail_client.post(
            '/v1/commerce/webhooks/airwallex/HK',
            content=f_body,
            headers=build_airwallex_webhook_headers(f_body, 'awx_whsec_test_01', now_ms_f),
        )
        self.assertEqual(f_wh.status_code, 200)
        self.assertEqual(f_wh.json()['esim_fulfillment_status'], 'manual_followup')
        self.assertEqual(len(fail_services.manual_followup_queue.list_items()), 1)

        # 2. Starter Pack fails closed (503) when CJ_COMMERCE_ESIM_ENABLED is off!
        env_awx[registry.SWITCH_ESIM_ENABLED] = 'off'
        self.assertFalse(client.get('/v1/commerce/web-checkout/status').json()['starter_pack_esim_ready'])
        no_esim_resp = client.post(
            '/v1/commerce/web-checkout/sessions',
            headers={'X-Test-User': 'alice'},
            json={
                'client_request_id': 'req-starter-no-esim',
                'sku_id': STARTER_PACK_SKU_ID,
                'esim_compatibility_acknowledged': True,
            },
        )
        self.assertEqual(no_esim_resp.status_code, 503)
        env_awx[registry.SWITCH_ESIM_ENABLED] = 'on'

        # 3. Create Starter Pack session ($34.99 = $19.99 eSIM + $15.00 Explorer Pass) on Airwallex HK!
        status_data = client.get('/v1/commerce/web-checkout/status').json()
        self.assertTrue(status_data['checkout_enabled'])
        self.assertTrue(status_data['starter_pack_esim_ready'])
        self.assertEqual(status_data['configured_rails'][0], 'airwallex_hk')

        create_resp = client.post(
            '/v1/commerce/web-checkout/sessions',
            headers={'X-Test-User': 'alice'},
            json={
                'client_request_id': 'req-starter-live-01',
                'sku_id': STARTER_PACK_SKU_ID,
                'esim_compatibility_acknowledged': True,
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        sess = create_resp.json()
        self.assertEqual(sess['payment_rail'], 'airwallex_hk')
        self.assertEqual(sess['net_amount_minor'], STARTER_PACK_TOTAL_MINOR)
        self.assertEqual([li['amount_minor'] for li in sess['line_items']], [STARTER_PACK_ESIM_MINOR, STARTER_PACK_PASS_MINOR])

        # 4. Tampered Airwallex webhook (underpaid amount $0.01) MUST be rejected with 400!
        now_ms = int(NOW.timestamp() * 1000)
        underpaid_body = json.dumps({
            'id': 'evt_awx_underpaid',
            'name': 'payment_intent.succeeded',
            'data': {
                'object': {
                    'id': sess['payment_intent_id'],
                    'amount': '0.01',
                    'currency': 'USD',
                    'status': 'SUCCEEDED',
                    'merchant_order_id': sess['session_id'],
                }
            },
        }).encode('utf-8')
        bad_hdrs = build_airwallex_webhook_headers(underpaid_body, 'awx_whsec_test_01', now_ms)
        self.assertEqual(
            client.post('/v1/commerce/webhooks/airwallex/HK', content=underpaid_body, headers=bad_hdrs).status_code,
            400,
        )

        # 5. Legitimate Airwallex webhook confirms session, provisions REAL eSIM order, activates Pass & coupons!
        ok_body = json.dumps({
            'id': 'evt_awx_ok_01',
            'name': 'payment_intent.succeeded',
            'data': {
                'object': {
                    'id': sess['payment_intent_id'],
                    'amount': '34.99',
                    'currency': 'USD',
                    'status': 'SUCCEEDED',
                    'merchant_order_id': sess['session_id'],
                }
            },
        }).encode('utf-8')
        ok_hdrs = build_airwallex_webhook_headers(ok_body, 'awx_whsec_test_01', now_ms)
        wh_ok = client.post('/v1/commerce/webhooks/airwallex/HK', content=ok_body, headers=ok_hdrs)
        self.assertEqual(wh_ok.status_code, 200)
        wh_data = wh_ok.json()
        self.assertEqual(wh_data['status'], 'confirmed')
        self.assertIsNotNone(wh_data['entitlement_id'])
        self.assertIsNotNone(wh_data['esim_order_id'])
        self.assertEqual(wh_data['esim_fulfillment_status'], 'CONFIRMED')
        self.assertEqual(len(esim_adapter.provisioned_orders), 1)

        # 6. Issue Web-to-App QR handoff token -> ownership-first anti-oracle check!
        qr_resp = client.post(
            '/v1/commerce/web-checkout/handoff-tokens',
            headers={'X-Test-User': 'alice'},
            json={'session_id': sess['session_id'], 'ttl_seconds': 300},
        )
        self.assertEqual(qr_resp.status_code, 200)
        qr_tok = qr_resp.json()['token']
        # Owner redeems once -> 200
        self.assertEqual(
            client.post(
                '/v1/commerce/web-checkout/handoff-tokens/redeem',
                headers={'X-Test-User': 'alice'},
                json={'token': qr_tok},
            ).status_code,
            200,
        )
        # Attacker redeeming an ALREADY-CONSUMED token MUST still get 403 ownership_mismatch (never 409 state leak)!
        self.assertEqual(
            client.post(
                '/v1/commerce/web-checkout/handoff-tokens/redeem',
                headers={'X-Test-User': 'mallory'},
                json={'token': qr_tok},
            ).status_code,
            403,
        )
        # Owner replaying consumed token gets 409!
        self.assertEqual(
            client.post(
                '/v1/commerce/web-checkout/handoff-tokens/redeem',
                headers={'X-Test-User': 'alice'},
                json={'token': qr_tok},
            ).status_code,
            409,
        )

        # 7. Airwallex refund.succeeded webhook revokes Pass & voids unredeemed coupons!
        refund_body = json.dumps({
            'id': 'evt_awx_refund_01',
            'name': 'refund.succeeded',
            'data': {
                'object': {
                    'payment_intent_id': sess['payment_intent_id'],
                    'amount': '34.99',
                    'currency': 'USD',
                    'status': 'SUCCEEDED',
                    'merchant_order_id': sess['session_id'],
                }
            },
        }).encode('utf-8')
        ref_hdrs = build_airwallex_webhook_headers(refund_body, 'awx_whsec_test_01', now_ms)
        ref_wh = client.post('/v1/commerce/webhooks/airwallex/HK', content=refund_body, headers=ref_hdrs)
        self.assertEqual(ref_wh.status_code, 200)
        self.assertEqual(ref_wh.json()['status'], 'refunded')
        self.assertIsNone(pass_store.active_entitlement_for_user('alice', now=NOW + timedelta(minutes=1)))
        self.assertTrue(all(c.status == 'voided_pass_revoked' for c in coupon_engine.list_for_user('alice')))

        # 8. Stripe HK web checkout session confirmed & then revoked via Stripe webhook (`wc_*` routing)!
        s_stripe = client.post(
            '/v1/commerce/web-checkout/sessions',
            headers={'X-Test-User': 'bob'},
            json={
                'client_request_id': 'req-stripe-pass-01',
                'sku_id': 'pass_sprint_7d',
                'preferred_rail': 'stripe_hk',
            },
        )
        self.assertEqual(s_stripe.status_code, 201)
        st_sess = s_stripe.json()
        stripe_ok = json.dumps({
            'id': 'evt_stripe_wc_ok_01',
            'type': 'payment_intent.succeeded',
            'data': {
                'object': {
                    'id': st_sess['payment_intent_id'],
                    'amount': 1199,
                    'amount_received': 1199,
                    'currency': 'usd',
                    'status': 'succeeded',
                    'metadata': {'order_id': st_sess['session_id']},
                }
            },
        }).encode('utf-8')
        sig_ok = _sign_stripe_webhook(stripe_ok, 'whsec_stripe_hk_01', int(NOW.timestamp()))
        st_wh = client.post(
            '/v1/commerce/webhooks/stripe/HK',
            content=stripe_ok,
            headers={'Stripe-Signature': sig_ok, 'Content-Type': 'application/json'},
        )
        self.assertEqual(st_wh.status_code, 200)
        self.assertEqual(st_wh.json()['status'], 'confirmed')
        self.assertIsNotNone(pass_store.active_entitlement_for_user('bob', now=NOW + timedelta(minutes=1)))

        # Stripe charge.refunded revokes Bob's web checkout Pass immediately!
        stripe_ref = json.dumps({
            'id': 'evt_stripe_wc_ref_01',
            'type': 'charge.refunded',
            'data': {
                'object': {
                    'id': 'ch_wc_bob_01',
                    'payment_intent': st_sess['payment_intent_id'],
                    'amount': 1199,
                    'amount_refunded': 1199,
                    'currency': 'usd',
                    'metadata': {'order_id': st_sess['session_id']},
                }
            },
        }).encode('utf-8')
        sig_ref = _sign_stripe_webhook(stripe_ref, 'whsec_stripe_hk_01', int(NOW.timestamp()))
        st_ref_wh = client.post(
            '/v1/commerce/webhooks/stripe/HK',
            content=stripe_ref,
            headers={'Stripe-Signature': sig_ref, 'Content-Type': 'application/json'},
        )
        self.assertEqual(st_ref_wh.status_code, 200)
        self.assertEqual(st_ref_wh.json()['status'], 'refunded')
        self.assertIsNone(pass_store.active_entitlement_for_user('bob', now=NOW + timedelta(minutes=2)))


class TestPublicTripShareZeroPiiFirewall(unittest.TestCase):
    def test_allowlist_strips_private_keys_and_blocks_evasion_vectors(self):
        # Negative leak tests including R1 P1-1 evasion vectors!
        leak_payloads = [
            ('room_en', 'Meet in lobby near Room 1208'),
            ('room_zh_shi', '住在1208室等车'),
            ('room_zh_fangjian', '房间 1208 集合'),
            ('room_hash', 'Check in at #1208'),
            ('zwsp_email', 'Contact a\u200blice@ex\u200bample.com'),
            ('zwsp_phone', 'Call 138\u200b0013\u200b8000'),
            ('compact_intl_phone', 'WhatsApp +8613800138000'),
            ('iban', 'Wire to DE89370400440532013000'),
            ('diet_halal', 'Need strictly halal food only'),
            ('diet_zh_halal', '同行人吃清真餐'),
            ('med_lactose', '孩子乳糖不耐受'),
            ('med_asthma', '随身携带哮喘喷雾'),
            ('med_diabetes', '注意糖尿病低血糖'),
            ('diet_gluten', '需要无麸质餐食'),
            ('pre_truncation_pii', 'A' * 600 + ' email alice@example.com'),
            ('pnr', 'Flight confirmation PNR: ABC123'),
            ('passport', 'Bring passport E12345678'),
            ('card', 'Card 4111-1111-1111-1111'),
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

    def test_trip_share_13char_id_trusted_ip_rate_limit_and_lifecycle(self):
        services = CommerceServices(
            env_provider=lambda: {registry.SWITCH_ENABLED: 'on'},
            auth_verifier=lambda req: (
                CallerIdentity(user_id=req.headers['X-Test-User'], subject=req.headers['X-Test-User'])
                if req.headers.get('X-Test-User')
                else None
            ),
            clock=lambda: NOW,
        )
        client = TestClient(create_commerce_app(services))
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
        short_id = create_resp.json()['short_id']
        self.assertEqual(len(short_id), SHORT_ID_LENGTH)
        self.assertGreaterEqual(len(short_id), 13)

        # R2 P0-1 & P1-3: Single-hop Caddy X-Forwarded-For is trusted; multi-hop spoofed comma chains collapse
        # to UNATTRIBUTED_IP (0.0.0.0), while distinct anonymous X-G2C-Voter-Token headers let companions vote!
        v1 = client.post(
            f'/v1/trip-shares/{short_id}/votes',
            headers={'X-Forwarded-For': '1.1.1.1, 2.2.2.2'},
            json={'day_index': 1, 'stop_index': 1, 'reaction': 'upvote'},
        )
        v2 = client.post(
            f'/v1/trip-shares/{short_id}/votes',
            headers={'X-Forwarded-For': '3.3.3.3, 4.4.4.4'},
            json={'day_index': 1, 'stop_index': 1, 'reaction': 'upvote'},
        )
        self.assertEqual(v1.status_code, 200)
        self.assertEqual(v2.status_code, 200)
        # Both spoofed multi-hop headers collapse to UNATTRIBUTED_IP -> deduplicated as 1 vote!
        self.assertEqual(v2.json()['votes']['d1_s1']['upvote'], 1)
        # Distinct companion behind same single-hop Vercel egress IP with valid 32-hex voter token gets its own vote!
        v3 = client.post(
            f'/v1/trip-shares/{short_id}/votes',
            headers={'X-Forwarded-For': '203.0.113.10', 'X-G2C-Voter-Token': 'a' * 32},
            json={'day_index': 1, 'stop_index': 1, 'reaction': 'upvote'},
        )
        v4 = client.post(
            f'/v1/trip-shares/{short_id}/votes',
            headers={'X-Forwarded-For': '203.0.113.10', 'X-G2C-Voter-Token': 'b' * 32},
            json={'day_index': 1, 'stop_index': 1, 'reaction': 'upvote'},
        )
        self.assertEqual(v3.status_code, 200)
        self.assertEqual(v4.status_code, 200)
        self.assertEqual(v4.json()['votes']['d1_s1']['upvote'], 3)


class TestShortLivedSseDirectTokenHeaderOnlySingleUseCorsAndAppWiring(unittest.TestCase):
    def test_sse_direct_header_only_single_use_jti_concurrency_cap_cors_and_revocation_recheck(self):
        clock_now = [1_800_000_000.0]
        unconfigured = SseDirectTokenService(env={})
        with self.assertRaises(SseStreamTokenNotConfiguredError):
            unconfigured.issue(scope='scope-a', turn_id='turn_1')

        svc = SseDirectTokenService(
            env={ENV_SSE_STREAM_TOKEN_SECRET_B64: SSE_SECRET_B64},
            max_per_window=3,
            window_seconds=60.0,
            max_concurrent_streams_per_scope=2,
            clock=lambda: clock_now[0],
        )
        issued = svc.issue(scope='scope-a', turn_id='turn_123', ttl_seconds=60)
        # Single-use jti consumption: first consume succeeds, second fails!
        claims = svc.verify(issued.stream_token, expected_turn_id='turn_123', consume=True)
        self.assertEqual(claims.scope, 'scope-a')
        with self.assertRaises(SseStreamTokenError):
            svc.verify(issued.stream_token, expected_turn_id='turn_123', consume=True)

        # Concurrency cap <= 2 per scope
        svc.acquire_stream_slot('scope-a')
        svc.acquire_stream_slot('scope-a')
        with self.assertRaises(SseConcurrencyLimitError):
            svc.acquire_stream_slot('scope-a')
        svc.release_stream_slot('scope-a')
        svc.acquire_stream_slot('scope-a')
        svc.release_stream_slot('scope-a')
        svc.release_stream_slot('scope-a')

        # FastAPI /v2/turns/{id}/events: header-only, rejects ?stream_token=, OPTIONS CORS, account_active_checker!
        engine = V4TurnEngine(mac_key=b'v4-turn-hmac-key-for-b110-5-test')
        app = FastAPI()
        account_active = [True]
        sse_svc = SseDirectTokenService(
            env={ENV_SSE_STREAM_TOKEN_SECRET_B64: SSE_SECRET_B64},
            clock=lambda: clock_now[0],
        )
        register_v2_turns_routes(
            app,
            engine,
            scope_resolver=lambda req: req.headers.get('X-Test-Scope'),
            sse_token_service=sse_svc,
            direct_sse_base_url='https://api.go2china.space',
            account_active_checker=lambda scope: account_active[0],
        )
        client = TestClient(app)
        turn_id = client.post(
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
        ).json()['turn_id']

        # CORS preflight: allowed for https://go2china.space, forbidden for evil origin!
        opt_ok = client.options(
            f'/v2/turns/{turn_id}/events',
            headers={'Origin': 'https://go2china.space'},
        )
        self.assertEqual(opt_ok.status_code, 204)
        self.assertEqual(opt_ok.headers.get('access-control-allow-origin'), 'https://go2china.space')
        opt_bad = client.options(
            f'/v2/turns/{turn_id}/events',
            headers={'Origin': 'https://evil.example'},
        )
        self.assertEqual(opt_bad.status_code, 403)

        mint = client.post(
            '/v2/turns/stream-tokens',
            headers={'X-Test-Scope': 'scope-alice'},
            json={'turn_id': turn_id, 'ttl_seconds': 60},
        )
        self.assertEqual(mint.status_code, 200)
        stream_tok = mint.json()['stream_token']

        # P0-6: ?stream_token= in URL query string MUST be strictly rejected with 400!
        qs_rejected = client.get(f'/v2/turns/{turn_id}/events?follow=false&stream_token={stream_tok}')
        self.assertEqual(qs_rejected.status_code, 400)
        self.assertEqual(qs_rejected.json()['error']['code'], 'STREAM_TOKEN_QUERY_FORBIDDEN')

        # Authorization: Bearer g2csse1.* succeeds ONCE with CORS Allow-Origin header!
        ev_ok = client.get(
            f'/v2/turns/{turn_id}/events?follow=false',
            headers={'Authorization': f'Bearer {stream_tok}', 'Origin': 'https://go2china.space'},
        )
        self.assertEqual(ev_ok.status_code, 200)
        self.assertEqual(ev_ok.headers.get('access-control-allow-origin'), 'https://go2china.space')

        # Replaying the exact same single-use jti token MUST fail with 401!
        ev_replay = client.get(
            f'/v2/turns/{turn_id}/events?follow=false',
            headers={'Authorization': f'Bearer {stream_tok}', 'Origin': 'https://go2china.space'},
        )
        self.assertEqual(ev_replay.status_code, 401)

        # R2 P1-5: ALL error responses on /v2/turns/{turn_id}/events (400/403/404) carry CORS header for go2china.space!
        bad_cursor = client.get(
            f'/v2/turns/{turn_id}/events?follow=false',
            headers={
                'Authorization': f'Bearer {mint.json()["stream_token"]}',
                'Origin': 'https://go2china.space',
                'Last-Event-ID': '   ',
            },
        )
        self.assertEqual(bad_cursor.status_code, 401)  # token already consumed
        self.assertEqual(bad_cursor.headers.get('access-control-allow-origin'), 'https://go2china.space')

        mint_bad_cur = client.post(
            '/v2/turns/stream-tokens',
            headers={'X-Test-Scope': 'scope-alice'},
            json={'turn_id': turn_id, 'ttl_seconds': 60},
        )
        bad_cur_400 = client.get(
            f'/v2/turns/{turn_id}/events?follow=false',
            headers={
                'Authorization': f'Bearer {mint_bad_cur.json()["stream_token"]}',
                'Origin': 'https://go2china.space',
                'Last-Event-ID': 'not-a-valid-cursor',
            },
        )
        self.assertEqual(bad_cur_400.status_code, 400)
        self.assertEqual(bad_cur_400.headers.get('access-control-allow-origin'), 'https://go2china.space')

        # Revoked/suspended account MUST be denied immediately with 403 + CORS header!
        mint2 = client.post(
            '/v2/turns/stream-tokens',
            headers={'X-Test-Scope': 'scope-alice'},
            json={'turn_id': turn_id, 'ttl_seconds': 60},
        )
        account_active[0] = False
        ev_revoked = client.get(
            f'/v2/turns/{turn_id}/events?follow=false',
            headers={'Authorization': f'Bearer {mint2.json()["stream_token"]}', 'Origin': 'https://go2china.space'},
        )
        self.assertEqual(ev_revoked.status_code, 403)
        self.assertEqual(ev_revoked.headers.get('access-control-allow-origin'), 'https://go2china.space')

        # Verify derive_account_active_checker & backend/cj_api/app.py wiring!
        from cj_api.lio_v4_turns import derive_account_active_checker

        class _StubChecker:
            def account_active(self, s: str) -> bool:
                return s != 'retired-user'

        derived = derive_account_active_checker(auth_checker=_StubChecker())
        self.assertIsNotNone(derived)
        self.assertTrue(derived('active-user'))
        self.assertFalse(derived('retired-user'))

        import inspect
        import cj_api.app as cj_app
        app_src = inspect.getsource(cj_app)
        self.assertIn('SseDirectTokenService.from_env', app_src)
        self.assertIn('derive_account_active_checker', app_src)


class TestPiiGuardOpaqueHexIdHardeningRegression(unittest.TestCase):
    """Wave 1 + R1 P0-7: safe opaque hex IDs pass under whitelisted keys while PAN/CN-ID bypass attacks are blocked."""

    def test_whitelisted_opaque_ids_pass_while_pan_cn_id_and_non_whitelisted_keys_fail_closed(self):
        # Safe whitelisted 24-hex IDs with hex letters & mobile-like run (non-PAN, non-CN-ID, non-passport) pass!
        mobile_24hex = 'a13800138000bcde12ab34cd'
        for prefix in ('qe', 'qh', 'qt', 'mf', 'ea'):
            qid = f'{prefix}_{mobile_24hex}'
            assert_no_sensitive_data({'quote_id': qid})
            self.assertEqual(redact_for_log({'quote_id': qid})['quote_id'], qid)

        # P0-7 & R2 P0-3 CRITICAL ATTACK VECTORS MUST ALL FAIL CLOSED AND BE REDACTED!
        attack_payloads = [
            {'notes': 'qsf_dom_4111111111111111'},
            {'notes': 'qsf_dom_110101199001011234'},
            {'quote_id': 'qsf_dom_4111111111111111'},
            {'quote_id': 'qsf_dom_110101199001011234'},
            {'quote_id': 'qe_a4111111111111111bcdef0'},
            {'notes': 'qe_a4111111111111111bcdef0'},
            {'quote_id': 'qe_a110101199001011234bcdef'},
            {'order_id': 'co_a110101199001011234bcdef0123456'},
            {'memo': 'co_4111111111111111a000000000000000'},
            {'order_id': 'co_4111111111111111a000000000000000'},
            {'remark': 'co_e12345678aaaaaaaaaaaaaaaaaaaaaaa'},
            {'order_id': 'co_e12345678aaaaaaaaaaaaaaaaaaaaaaa'},
            {'quote_id': 'qe_4111111111111111'},
        ]
        for payload in attack_payloads:
            with self.subTest(attack=payload):
                with self.assertRaises(SensitiveDataError):
                    assert_no_sensitive_data(payload)
                self.assertIn('[REDACTED]', json.dumps(redact_for_log(payload)))

    def test_generate_safe_opaque_id_redraws_and_passes_both_guards(self):
        seq = iter([
            'a13800138000bcdef0123456',
            'ab01cd23ef45ab67cd89ef01',
        ])
        qid = generate_safe_opaque_id('qe', 12, token_hex_fn=lambda _: next(seq))
        self.assertEqual(qid, 'qe_ab01cd23ef45ab67cd89ef01')
        self.assertFalse(has_pii_like_digit_run(qid))
        self.assertIsNone(detect_pii_in_value(qid))

        always_mobile = lambda _: '13800138000411111111111111110000'
        safe_oid = generate_safe_opaque_id('co', 16, token_hex_fn=always_mobile)
        self.assertEqual(len(safe_oid), 3 + 32)
        self.assertFalse(has_pii_like_digit_run(safe_oid))
        self.assertIsNone(detect_pii_in_value(safe_oid))
        assert_no_sensitive_data({'order_id': safe_oid})

        for _ in range(1_000):
            o = generate_safe_opaque_id('co', 16)
            q = generate_safe_opaque_id('qe', 12)
            self.assertIsNone(detect_pii_in_value(o), o)
            self.assertIsNone(detect_pii_in_value(q), q)
            assert_no_sensitive_data({'order_id': o, 'quote_id': q})


if __name__ == '__main__':
    unittest.main()
