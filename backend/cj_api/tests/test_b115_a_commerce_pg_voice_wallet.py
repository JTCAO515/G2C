"""Build 115 Track A (#2969) comprehensive unit, security, concurrency & real PG17 integration suite.

Covers:
  1. Static SQL audit of migration 0088 (zero SECURITY DEFINER, zero CREATE ROLE, strict search_path='',
     FORCE RLS, BEFORE TRUNCATE, manifest SHA-256 sync, zero "Unlimited" copy).
  2. Voice Wallet deduction priority (free_trial 5m/2m-cap -> Trip Pass 6-SKU matrix -> IAP top-up 30m/120m),
     standby 50% billing, StoreKit 2 ES256 x5c JWS verification, idempotent replay & unconsumed refund clawback,
     SOS never blocked, fail-closed CJ_VOICE_WALLET_ENABLED & multi-worker guards.
  3. Real PostgreSQL 17 integration against migrations 0001..0088:
     - Least-privilege audit (zero DELETE/TRUNCATE for cj_m1_runtime; FOR SELECT paired with cleanup UPDATE/DELETE)
     - Unrelated role 42501 isolation & cross-account RLS penetration (incl. Duo Pass companion & retired fence)
     - DB CHECK & immutability trigger negatives (negative balances, free-trial inflation, append-only ledger,
       Apple IAP coupon block, companion reassignment block, non-monotonic session block, invalid end_reason)
     - Multi-thread concurrent double-debit & concurrent duplicate StoreKit 2 JWS race tests on real PG17
     - Multi-worker (`CJ_API_PROCESSES=4`) FastAPI E2E + real PG17 restart persistence proof (Red-Team #1.3)
     - CLEANUP@1.1 (`cj_local_cleanup` via Coordinator + CommerceOrdersHook) account erasure & companion unbind
     - Non-empty 0088 down refusal + empty idempotent down -> up round-trip
"""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
import httpx
import psycopg

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / 'scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api.commerce import registry  # noqa: E402
from cj_api.commerce.api import CallerIdentity, CommerceServices, create_commerce_app  # noqa: E402
from cj_api.commerce.coupons import (  # noqa: E402
    CouponValidationError,
    ImmutablePromoLedgerError,
    PostgresMemberCouponEngine,
)
from cj_api.commerce.handoff_token import ENV_WEB_HANDOFF_SECRET_B64, WebToAppHandoffStore  # noqa: E402
from cj_api.commerce.orders.cleanup import CommerceOrdersHook  # noqa: E402
from cj_api.commerce.orders.repository import (  # noqa: E402
    CreateOrderCommand,
    InMemoryOrderRepository,
    PostgresOrderRepository,
)
from cj_api.commerce.payments.airwallex_checkout import (  # noqa: E402
    AirwallexHKCheckoutClient,
    ENV_AIRWALLEX_HK_API_KEY,
    ENV_AIRWALLEX_HK_CLIENT_ID,
    ENV_AIRWALLEX_HK_WEBHOOK_SECRET,
    build_airwallex_webhook_headers,
)
from cj_api.commerce.payments.stripe_checkout import (  # noqa: E402
    ENV_STRIPE_HK_SECRET_KEY,
    ENV_STRIPE_HK_WEBHOOK_SECRET,
    StripeCheckoutClient,
)
from cj_api.commerce.trip_pass import (  # noqa: E402
    APPLE_STOREKIT_LEAF_OID,
    AppleIapVerifierNotConfiguredError,
    PostgresTripPassStore,
    TRIP_PASS_CATALOG,
    TripPassComplianceError,
    VerifiedAppleTransaction,
    X5cAppleStoreKitJwsVerifier,
)
from cj_api.commerce.web_checkout import (  # noqa: E402
    PostgresWebCheckoutSessionStore,
    WebCheckoutService,
)
from cj_api.voice_wallet import (  # noqa: E402
    FREE_TRIAL_MAX_SESSION_SECONDS,
    FREE_TRIAL_TOTAL_SECONDS,
    InMemoryVoiceWalletService,
    InsufficientVoiceBalanceError,
    PostgresVoiceWalletService,
    SWITCH_VOICE_WALLET_ENABLED,
    TRIP_PASS_VOICE_MINUTES,
    VOICE_PACK_APPLE_PRODUCT_IDS,
    VOICE_PACK_CATALOG,
    VoiceSessionCapExceededError,
    VoiceWalletCaller,
    VoiceWalletComplianceError,
    VoiceWalletConflictError,
    VoiceWalletExpiredGrantError,
    VoiceWalletHttpServices,
    VoiceWalletPort,
    assert_no_unlimited_claim,
    build_voice_wallet_catalog,
    compute_billable_seconds,
    create_voice_wallet_app,
    is_voice_wallet_enabled,
)
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store as CleanupStore  # noqa: E402

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
ALICE = 'local:https://local.g2c.invalid:b115-alice-0001'
BOB = 'local:https://local.g2c.invalid:b115-bob-0002'
CAROL = 'local:https://local.g2c.invalid:b115-carol-0003'
HANDOFF_SECRET_B64 = base64.b64encode(b'b115-a-handoff-hmac-secret-32byt').decode('ascii')


def _pg17_bindir() -> Path | None:
    explicit = os.environ.get('CJ_PG_BINDIR')
    if explicit and (Path(explicit) / 'initdb').is_file():
        return Path(explicit)
    brew17 = Path('/opt/homebrew/opt/postgresql@17/bin')
    if (brew17 / 'initdb').is_file():
        return brew17
    try:
        candidate = pg_suites.bindir()
        if (candidate / 'initdb').is_file():
            return candidate
    except Exception:
        return None
    return None


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _make_apple_x5c_chain():
    root_key = ec.generate_private_key(ec.SECP256R1())
    inter_key = ec.generate_private_key(ec.SECP256R1())
    leaf_key = ec.generate_private_key(ec.SECP256R1())

    valid_from = min(NOW, datetime.now(timezone.utc)) - timedelta(days=1)
    valid_to = max(NOW, datetime.now(timezone.utc)) + timedelta(days=30)

    ca_ku = x509.KeyUsage(
        digital_signature=False,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=True,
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

    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Test Apple Root CA - B115')])
    root_cert = (
        x509.CertificateBuilder()
        .subject_name(root_name)
        .issuer_name(root_name)
        .public_key(root_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from)
        .not_valid_after(valid_to)
        .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
        .add_extension(ca_ku, critical=True)
        .sign(root_key, hashes.SHA256())
    )
    inter_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Test Apple WWDR - B115')])
    inter_cert = (
        x509.CertificateBuilder()
        .subject_name(inter_name)
        .issuer_name(root_name)
        .public_key(inter_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from)
        .not_valid_after(valid_to)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(ca_ku, critical=True)
        .sign(root_key, hashes.SHA256())
    )
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Test StoreKit Leaf - B115')])
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(leaf_name)
        .issuer_name(inter_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_from)
        .not_valid_after(valid_to)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(leaf_ku, critical=True)
        .add_extension(x509.UnrecognizedExtension(x509.ObjectIdentifier(APPLE_STOREKIT_LEAF_OID), b'\x05\x00'), critical=False)
        .sign(inter_key, hashes.SHA256())
    )

    x5c_b64 = [
        base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode('ascii')
        for c in (leaf_cert, inter_cert, root_cert)
    ]
    root_pem = root_cert.public_bytes(serialization.Encoding.PEM)

    def sign_jws(payload: dict) -> str:
        header = {'alg': 'ES256', 'x5c': x5c_b64}
        signing_input = (
            f'{_b64url(json.dumps(header, separators=(",", ":")).encode())}.'
            f'{_b64url(json.dumps(payload, separators=(",", ":")).encode())}'
        )
        der_sig = leaf_key.sign(signing_input.encode('ascii'), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der_sig)
        raw_sig = r.to_bytes(32, 'big') + s.to_bytes(32, 'big')
        return f'{signing_input}.{_b64url(raw_sig)}'

    return root_pem, sign_jws


def _make_airwallex_mock_client(env: dict[str, str]) -> AirwallexHKCheckoutClient:
    seq = [0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/v1/authentication/login':
            return httpx.Response(200, json={'token': 'awx_b115_tok'})
        if request.url.path == '/api/v1/pa/payment_intents/create':
            seq[0] += 1
            body = json.loads(request.content.decode('utf-8'))
            return httpx.Response(
                201,
                json={
                    'id': f'int_b115_hk_{seq[0]:03d}',
                    'client_secret': f'awx_cs_b115_{seq[0]:03d}',
                    'status': 'REQUIRES_PAYMENT_METHOD',
                    'amount': body['amount'],
                    'currency': body['currency'],
                    'merchant_order_id': body['merchant_order_id'],
                },
            )
        return httpx.Response(404)

    return AirwallexHKCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _make_stripe_mock_client(env: dict[str, str], *, prefix: str = 'pi_b115_hk') -> StripeCheckoutClient:
    seq = [0]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/v1/payment_intents':
            seq[0] += 1
            return httpx.Response(
                200,
                json={
                    'id': f'{prefix}_{seq[0]:03d}',
                    'client_secret': f'{prefix}_{seq[0]:03d}_secret_test',
                    'status': 'requires_payment_method',
                },
            )
        return httpx.Response(404)

    return StripeCheckoutClient(env=env, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _build_stripe_sig_header(payload: bytes, secret: str, ts: int) -> str:
    signed = f'{ts}.'.encode('ascii') + payload
    sig = hmac.new(secret.encode('utf-8'), signed, hashlib.sha256).hexdigest()
    return f't={ts},v1={sig}'


class TestMigration0088StaticAudit(unittest.TestCase):
    def test_0088_sql_security_redlines_and_manifest_integrity(self) -> None:
        up_path = REPO_ROOT / 'backend/migrations/0088_commerce_and_voice_ledger.sql'
        down_path = REPO_ROOT / 'backend/migrations/down/0088_commerce_and_voice_ledger.down.sql'
        sql = up_path.read_text(encoding='utf-8')
        code_only = re.sub(r'--[^\n]*', '', sql)

        self.assertNotIn('SECURITY DEFINER', code_only.upper())
        self.assertNotIn('CREATE ROLE', code_only.upper())

        created_fns = re.findall(r'(?is)\bCREATE\s+FUNCTION\s+public\.([a-z0-9_]+)\s*\(', code_only)
        self.assertEqual(len(created_fns), 11)
        search_paths = re.findall(r"(?is)SECURITY\s+INVOKER\s+SET\s+search_path\s*=\s*''", code_only)
        self.assertEqual(len(search_paths), len(created_fns))

        created_tables = re.findall(r'(?is)\bCREATE\s+TABLE\s+public\.(cj_[a-z0-9_]+)\b', code_only)
        self.assertEqual(
            created_tables,
            [
                'cj_commerce_entitlements',
                'cj_commerce_coupons',
                'cj_commerce_promo_ledger',
                'cj_commerce_web_checkouts',
                'cj_voice_wallets',
                'cj_voice_ledger',
                'cj_voice_lots',
                'cj_voice_sessions',
            ],
        )
        for tbl in created_tables:
            self.assertIn(f'ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;', code_only)
            self.assertIn(f'ALTER TABLE public.{tbl} FORCE ROW LEVEL SECURITY;', code_only)
            self.assertIn(f'BEFORE TRUNCATE ON public.{tbl}', code_only)
            self.assertIn(f'CREATE POLICY account_retired ON public.{tbl} AS RESTRICTIVE TO cj_m1_runtime', code_only)

        # Verify manifest SHA-256 matches both up and down files, and deploy.hk.demo_schema.rollback_tables(88)
        # recognises all 8 plain single-line DROP TABLE statements!
        migrations = migrate.load()
        m88 = [m for m in migrations if m['version'] == 88]
        self.assertEqual(len(m88), 1)
        self.assertEqual(m88[0]['sha256'], hashlib.sha256(up_path.read_bytes()).hexdigest())
        self.assertEqual(m88[0]['down_sha256'], hashlib.sha256(down_path.read_bytes()).hexdigest())
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from deploy.hk import demo_schema
        self.assertEqual(set(demo_schema.rollback_tables(88)), set(created_tables))
        self.assertEqual(len(demo_schema.rollback_tables(88)), 8)

    def test_zero_unlimited_claims_and_sku_minutes_alignment(self) -> None:
        cat = build_voice_wallet_catalog()
        assert_no_unlimited_claim(cat)
        self.assertNotIn('unlimited', json.dumps(cat).lower())
        for sku in TRIP_PASS_CATALOG:
            self.assertEqual(sku.voice_minutes_included, TRIP_PASS_VOICE_MINUTES[sku.sku_id])
            self.assertNotIn('unlimited', json.dumps(sku.to_public_dict()).lower())
        self.assertEqual(
            [(p.apple_product_id, p.minutes, p.price_usd_minor, p.validity_days, p.never_expires) for p in VOICE_PACK_CATALOG],
            [
                ('g2c.voice.pack.30m', 30, 499, None, True),
                ('g2c.voice.pack.120m', 120, 1499, None, True),
            ],
        )
        with self.assertRaises(VoiceWalletComplianceError):
            assert_no_unlimited_claim({'tagline': 'Enjoy Unlimited Voice Calls'})
        with self.assertRaises(VoiceWalletComplianceError):
            assert_no_unlimited_claim({'tagline': '畅享无限时长语音通话'})


class TestVoiceWalletEngineAndRoutes(unittest.TestCase):
    def test_switch_fail_closed_and_protocol_conformance(self) -> None:
        self.assertFalse(is_voice_wallet_enabled({}))
        self.assertFalse(is_voice_wallet_enabled({SWITCH_VOICE_WALLET_ENABLED: 'off'}))
        self.assertFalse(is_voice_wallet_enabled({SWITCH_VOICE_WALLET_ENABLED: '0'}))
        self.assertFalse(is_voice_wallet_enabled({SWITCH_VOICE_WALLET_ENABLED: 'true'}))
        self.assertFalse(is_voice_wallet_enabled({SWITCH_VOICE_WALLET_ENABLED: 'yes'}))
        self.assertTrue(is_voice_wallet_enabled({SWITCH_VOICE_WALLET_ENABLED: 'on'}))
        self.assertTrue(is_voice_wallet_enabled({SWITCH_VOICE_WALLET_ENABLED: '1'}))
        self.assertIsInstance(InMemoryVoiceWalletService(), VoiceWalletPort)

    def test_strict_priority_waterfall_trial_cap_expiry_and_sos_free(self) -> None:
        svc = InMemoryVoiceWalletService()
        self.assertEqual(compute_billable_seconds(active_seconds=45, standby_seconds=31), 60)

        # 1. Free trial auto-granted once (300s) with 120s single-session cap when trial-only!
        auth1 = svc.authorize_call_session(ALICE, now=NOW)
        self.assertTrue(auth1.allowed)
        self.assertEqual(auth1.max_session_seconds, FREE_TRIAL_MAX_SESSION_SECONDS)
        self.assertEqual(auth1.wallet.free_seconds_remaining, FREE_TRIAL_TOTAL_SECONDS)
        self.assertTrue(auth1.sos_always_free)
        # Close trial authorization (0s) cleanly so RT-33 single-active session lock allows next call.
        svc.debit_call_usage(
            account_id=ALICE,
            session_id=auth1.session_id,
            idempotency_key='call-close-auth1',
            active_seconds=0,
            finalize_session=True,
            end_reason='client_aborted',
            now=NOW + timedelta(seconds=5),
        )

        # Second ensure_free_trial is strictly idempotent (never re-grants 300s).
        _, _, created_again = svc.ensure_free_trial(ALICE, now=NOW + timedelta(seconds=10))
        self.assertFalse(created_again)

        # 2. Grant 7-day Trip Pass (+1800s, expires +7d) + Voice Pack 30m (+1800s, expires +365d).
        root_pem, sign_jws = _make_apple_x5c_chain()
        verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=('Production',),
            allowed_product_ids=VOICE_PACK_APPLE_PRODUCT_IDS,
        )
        svc.grant_trip_pass_minutes(
            account_id=ALICE,
            sku_id='pass_sprint_7d',
            entitlement_id='tp_' + 'a1' * 16,
            expires_at=NOW + timedelta(days=7),
            now=NOW,
        )
        tx_30m = verifier.verify_signed_transaction(
            sign_jws({
                'transactionId': '9000000000030',
                'originalTransactionId': '9000000000030',
                'productId': 'g2c.voice.pack.30m',
                'bundleId': 'space.go2china.app',
                'environment': 'Production',
                'purchaseDate': int(NOW.timestamp() * 1000),
            }),
            now=NOW,
        )
        w_top, e_top, top_created = svc.credit_apple_topup_from_verified_jws(account_id=ALICE, verified_tx=tx_30m, now=NOW)
        self.assertTrue(top_created)
        self.assertEqual(e_top.source_type, 'iap_topup_30m')
        self.assertEqual(w_top.total_seconds_remaining, 300 + 1800 + 1800)

        # 3. Waterfall debit across all 3 buckets respecting per-session max_session_seconds (1800s):
        #    Session A debits 1500s (300 free + 1200 pass), Session B debits 700s (600 pass + 100 topup) = 2200s!
        auth2 = svc.authorize_call_session(ALICE, now=NOW + timedelta(minutes=1))
        self.assertTrue(auth2.allowed)
        self.assertEqual(auth2.max_session_seconds, 1800)
        # Strict single-session overflow (> 1800s cap) MUST fail with VoiceSessionCapExceededError!
        with self.assertRaises(VoiceSessionCapExceededError):
            svc.debit_call_usage(
                account_id=ALICE,
                session_id=auth2.session_id,
                idempotency_key='call-overflow-attempt',
                active_seconds=1900,
                standby_seconds=0,
                allow_partial_floor=False,
                now=NOW + timedelta(minutes=35),
            )
        res_a = svc.debit_call_usage(
            account_id=ALICE,
            session_id=auth2.session_id,
            idempotency_key='call-waterfall-1a',
            active_seconds=1400,
            standby_seconds=200,  # 1400 + 100 = 1500 billable
            micro_usd_cost=8000,
            finalize_session=True,
            end_reason='user_hangup',
            now=NOW + timedelta(minutes=30),
        )
        self.assertTrue(res_a.created)
        self.assertEqual((res_a.free_debited, res_a.pass_debited, res_a.topup_debited), (300, 1200, 0))
        self.assertEqual(res_a.wallet.free_seconds_remaining, 0)
        self.assertEqual(res_a.wallet.pass_seconds_remaining, 600)

        auth3 = svc.authorize_call_session(ALICE, now=NOW + timedelta(minutes=35))
        self.assertTrue(auth3.allowed)
        res = svc.debit_call_usage(
            account_id=ALICE,
            session_id=auth3.session_id,
            idempotency_key='call-waterfall-1b',
            active_seconds=700,
            standby_seconds=0,
            micro_usd_cost=4000,
            finalize_session=True,
            end_reason='user_hangup',
            now=NOW + timedelta(minutes=47),
        )
        self.assertTrue(res.created)
        self.assertEqual((res.free_debited, res.pass_debited, res.topup_debited), (0, 600, 100))
        self.assertEqual(res.wallet.free_seconds_remaining, 0)
        self.assertEqual(res.wallet.pass_seconds_remaining, 0)
        self.assertEqual(res.wallet.topup_seconds_remaining, 1700)

        # Idempotent replay of exact same idempotency_key never double-debits!
        replay = svc.debit_call_usage(
            account_id=ALICE,
            session_id=auth3.session_id,
            idempotency_key='call-waterfall-1b',
            active_seconds=700,
            standby_seconds=0,
            micro_usd_cost=4000,
            finalize_session=True,
            end_reason='user_hangup',
            now=NOW + timedelta(minutes=48),
        )
        self.assertFalse(replay.created)
        self.assertEqual(replay.wallet.topup_seconds_remaining, 1700)

        # 4. Refund claws back ONLY unconsumed 1700s (not 1800s -> balance stays 0, never -100!).
        w_after_ref, rev_entry, rev_created = svc.process_apple_refund_reversal(
            account_id=ALICE,
            apple_transaction_id='9000000000030',
            now=NOW + timedelta(hours=1),
        )
        self.assertTrue(rev_created)
        self.assertEqual(rev_entry.seconds_delta, -1700)
        self.assertEqual(w_after_ref.total_seconds_remaining, 0)

        # Duplicate refund notification is strictly idempotent.
        w_ref2, rev2, rev_created2 = svc.process_apple_refund_reversal(
            account_id=ALICE,
            apple_transaction_id='9000000000030',
            now=NOW + timedelta(hours=2),
        )
        self.assertFalse(rev_created2)
        self.assertEqual(rev2.ledger_id, rev_entry.ledger_id)
        self.assertEqual(w_ref2.total_seconds_remaining, 0)

        # 5. Exhausted wallet blocks ONLY paid call, NEVER SOS/text!
        exhausted = svc.authorize_call_session(ALICE, now=NOW + timedelta(hours=3))
        self.assertFalse(exhausted.allowed)
        self.assertEqual(exhausted.reason, 'wallet_exhausted')
        self.assertTrue(exhausted.sos_always_free)
        self.assertTrue(exhausted.text_chat_unaffected)
        self.assertEqual(exhausted.to_public_dict()['emergency_numbers']['ambulance'], '120')

    def test_http_routes_fail_closed_multi_worker_guard_and_storekit2_sync(self) -> None:
        root_pem, sign_jws = _make_apple_x5c_chain()
        verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=('Production',),
            allowed_product_ids=VOICE_PACK_APPLE_PRODUCT_IDS,
        )
        env: dict[str, str] = {}
        svc = InMemoryVoiceWalletService()
        app = create_voice_wallet_app(
            VoiceWalletHttpServices(
                wallet=svc,
                apple_jws_verifier=verifier,
                auth_verifier=lambda req: (
                    VoiceWalletCaller(account_id=req.headers['X-Test-User'])
                    if req.headers.get('X-Test-User')
                    else None
                ),
                env_provider=lambda: env,
                clock=lambda: NOW,
            )
        )
        client = TestClient(app)

        # 1. Default off -> 503 voice_wallet_disabled (catalog stays public non-PII).
        self.assertEqual(client.get('/v1/voice/wallet/catalog').status_code, 200)
        self.assertEqual(client.get('/v1/voice/wallet/balance', headers={'X-Test-User': ALICE}).status_code, 503)

        # 2. Multi-worker + InMemory -> 503 persistent_store_required_for_multi_worker!
        env[SWITCH_VOICE_WALLET_ENABLED] = 'on'
        env['CJ_API_PROCESSES'] = '2'
        self.assertEqual(
            client.get('/v1/voice/wallet/balance', headers={'X-Test-User': ALICE}).status_code,
            503,
        )
        del env['CJ_API_PROCESSES']

        # 3. Unauthenticated -> 401.
        self.assertEqual(client.get('/v1/voice/wallet/balance').status_code, 401)

        # 4. StoreKit 2 Voice Pack 120m sync -> idempotent credit -> cross-account 409 -> revocation JWS clawback!
        jws_120m = sign_jws({
            'transactionId': '9000000000120',
            'originalTransactionId': '9000000000120',
            'productId': 'g2c.voice.pack.120m',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        r1 = client.post(
            '/v1/voice/wallet/apple-iap/sync',
            headers={'X-Test-User': ALICE},
            json={'signed_transaction_info': jws_120m},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()['created'])
        self.assertEqual(r1.json()['wallet']['topup_seconds_remaining'], 7200)

        # Duplicate sync -> created=False, balance still 7200!
        r2 = client.post(
            '/v1/voice/wallet/apple-iap/sync',
            headers={'X-Test-User': ALICE},
            json={'signed_transaction_info': jws_120m},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.json()['created'])
        self.assertEqual(r2.json()['wallet']['topup_seconds_remaining'], 7200)

        # Bob trying to steal Alice's transaction_id -> 409 Conflict!
        r_bob = client.post(
            '/v1/voice/wallet/apple-iap/sync',
            headers={'X-Test-User': BOB},
            json={'signed_transaction_info': jws_120m},
        )
        self.assertEqual(r_bob.status_code, 409)

        # Signed revocation JWS claws back unconsumed 7200s!
        jws_revoked = sign_jws({
            'transactionId': '9000000000120',
            'originalTransactionId': '9000000000120',
            'productId': 'g2c.voice.pack.120m',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int(NOW.timestamp() * 1000),
            'revocationDate': int((NOW + timedelta(minutes=30)).timestamp() * 1000),
        })
        r_rev = client.post(
            '/v1/voice/wallet/apple-iap/refund',
            headers={'X-Test-User': ALICE},
            json={'signed_transaction_info': jws_revoked},
        )
        self.assertEqual(r_rev.status_code, 200)
        self.assertTrue(r_rev.json()['created'])
        self.assertEqual(r_rev.json()['wallet']['topup_seconds_remaining'], 0)

    def test_p0_1_lot_expiry_refund_attack_and_expired_jws_replay_inmemory(self) -> None:
        """[P0-1 / RT-11] Independent IAP top-ups NEVER expire (Day 366 & Day 1000 intact); expired Trip Pass still rejected."""
        svc = InMemoryVoiceWalletService()
        day0 = NOW
        day364 = NOW + timedelta(days=364)
        day366 = NOW + timedelta(days=366)
        day1000 = NOW + timedelta(days=1000)

        tx_day0 = VerifiedAppleTransaction(
            transaction_id='9100000000001',
            original_transaction_id='9100000000001',
            product_id='g2c.voice.pack.120m',
            bundle_id='space.go2china.app',
            environment='Production',
            purchase_date=day0,
            expires_date=None,
            revocation_date=None,
        )
        w0, _, c0 = svc.credit_apple_topup_from_verified_jws(account_id=ALICE, verified_tx=tx_day0, now=day0)
        self.assertTrue(c0)
        self.assertEqual(w0.topup_seconds_remaining, 7200)
        self.assertIsNone(w0.topup_expires_at)

        # Day 364: buy 30m (also never expires per Apple 3.1.1)
        tx_day364 = VerifiedAppleTransaction(
            transaction_id='9100000000002',
            original_transaction_id='9100000000002',
            product_id='g2c.voice.pack.30m',
            bundle_id='space.go2china.app',
            environment='Production',
            purchase_date=day364,
            expires_date=None,
            revocation_date=None,
        )
        w1, _, c1 = svc.credit_apple_topup_from_verified_jws(account_id=ALICE, verified_tx=tx_day364, now=day364)
        self.assertTrue(c1)
        self.assertEqual(w1.topup_seconds_remaining, 9000)
        self.assertIsNone(w1.topup_expires_at)

        # On Day 366 and Day 1000, BOTH purchased packs remain 100% intact!
        self.assertEqual(svc.get_wallet(ALICE, now=day366).topup_seconds_remaining, 9000)
        self.assertEqual(svc.get_wallet(ALICE, now=day1000).topup_seconds_remaining, 9000)

        # Refunding the 30m pack claws back ONLY 1800s; Day 0 7200s survives on Day 366 & Day 1000!
        w_after_ref, rev, rev_c = svc.process_apple_refund_reversal(
            account_id=ALICE,
            apple_transaction_id='9100000000002',
            now=day364 + timedelta(minutes=5),
        )
        self.assertTrue(rev_c)
        self.assertEqual(rev.seconds_delta, -1800)
        self.assertEqual(w_after_ref.topup_seconds_remaining, 7200)
        self.assertIsNone(w_after_ref.topup_expires_at)
        w_day366 = svc.get_wallet(ALICE, now=day366)
        self.assertEqual(w_day366.topup_seconds_remaining, 7200)
        self.assertIsNone(w_day366.topup_expires_at)
        self.assertEqual(svc.get_wallet(ALICE, now=day1000).topup_seconds_remaining, 7200)

        # FIFO consumption + target-lot refund: Lot A (created earlier, 1800s) + Lot B (created later, 7200s).
        tx_a = VerifiedAppleTransaction(
            transaction_id='9100000000010',
            original_transaction_id='9100000000010',
            product_id='g2c.voice.pack.30m',
            bundle_id='space.go2china.app',
            environment='Production',
            purchase_date=NOW - timedelta(days=265),
            expires_date=None,
            revocation_date=None,
        )
        tx_b = VerifiedAppleTransaction(
            transaction_id='9100000000011',
            original_transaction_id='9100000000011',
            product_id='g2c.voice.pack.120m',
            bundle_id='space.go2china.app',
            environment='Production',
            purchase_date=NOW,
            expires_date=None,
            revocation_date=None,
        )
        svc.credit_apple_topup_from_verified_jws(account_id=BOB, verified_tx=tx_a, now=NOW - timedelta(seconds=10))
        svc.credit_apple_topup_from_verified_jws(account_id=BOB, verified_tx=tx_b, now=NOW)
        bob_auth = svc.authorize_call_session(BOB, auto_grant_free_trial=False, now=NOW)
        svc.debit_call_usage(
            account_id=BOB,
            session_id=bob_auth.session_id,
            idempotency_key='bob-fifo-1',
            active_seconds=1000,
            finalize_session=True,
            end_reason='user_hangup',
            now=NOW + timedelta(minutes=17),
        )
        # FIFO consumed 1000s from Lot A (leaving 800s in Lot A, 7200s untouched in Lot B).
        # Refunding Lot A claws back ONLY 800s; Lot B remains 7200s (never expires)!
        w_bob_ref, rev_a, _ = svc.process_apple_refund_reversal(
            account_id=BOB,
            apple_transaction_id='9100000000010',
            now=NOW + timedelta(minutes=20),
        )
        self.assertEqual(rev_a.seconds_delta, -800)
        self.assertEqual(w_bob_ref.topup_seconds_remaining, 7200)
        self.assertIsNone(w_bob_ref.topup_expires_at)

        # RT-11: A 2-year-old StoreKit 2 voice top-up JWS NEVER expires and credits cleanly;
        # expired Trip Pass grants STILL raise VoiceWalletExpiredGrantError!
        tx_old_pack = VerifiedAppleTransaction(
            transaction_id='9100000000099',
            original_transaction_id='9100000000099',
            product_id='g2c.voice.pack.120m',
            bundle_id='space.go2china.app',
            environment='Production',
            purchase_date=NOW - timedelta(days=730),
            expires_date=None,
            revocation_date=None,
        )
        w_carol, _, c_carol = svc.credit_apple_topup_from_verified_jws(account_id=CAROL, verified_tx=tx_old_pack, now=NOW)
        self.assertTrue(c_carol)
        self.assertEqual(w_carol.topup_seconds_remaining, 7200)
        self.assertIsNone(w_carol.topup_expires_at)
        with self.assertRaises(VoiceWalletExpiredGrantError):
            svc.grant_trip_pass_minutes(
                account_id=CAROL,
                sku_id='pass_sprint_7d',
                entitlement_id='tp_' + 'e9' * 16,
                expires_at=NOW - timedelta(seconds=1),
                now=NOW,
            )

    def test_p0_2_trial_single_active_session_and_120s_cap_inmemory(self) -> None:
        """[P0-2] PoC: Trial-only accounts capped at 1 active session & <=120s billed per session."""
        svc = InMemoryVoiceWalletService()
        a1 = svc.authorize_call_session(ALICE, now=NOW)
        self.assertTrue(a1.allowed)
        self.assertEqual(a1.max_session_seconds, 120)

        # Second concurrent session while first trial-only session is active MUST be refused!
        a2 = svc.authorize_call_session(ALICE, now=NOW + timedelta(seconds=5))
        self.assertFalse(a2.allowed)
        self.assertEqual(a2.reason, 'trial_concurrent_session_active')
        self.assertIsNone(a2.session_id)
        self.assertTrue(a2.sos_always_free)

        # Strict debit > 120s raises VoiceSessionCapExceededError without deducting!
        with self.assertRaises(VoiceSessionCapExceededError):
            svc.debit_call_usage(
                account_id=ALICE,
                session_id=a1.session_id,
                idempotency_key='trial-strict-over',
                active_seconds=180,
                allow_partial_floor=False,
                now=NOW + timedelta(minutes=3),
            )
        self.assertEqual(svc.get_wallet(ALICE, now=NOW).free_seconds_remaining, 300)

        # Partial-floor debit > 120s clamps to 120s and auto-finalizes with trial_cap_120s!
        clamped = svc.debit_call_usage(
            account_id=ALICE,
            session_id=a1.session_id,
            idempotency_key='trial-clamped-180',
            active_seconds=180,
            allow_partial_floor=True,
            now=NOW + timedelta(minutes=3),
        )
        self.assertEqual(clamped.debited_seconds, 120)
        self.assertEqual(clamped.wallet.free_seconds_remaining, 180)
        self.assertEqual(clamped.session.billed_seconds, 120)
        self.assertEqual(clamped.session.status, 'settled')
        self.assertEqual(clamped.session.end_reason, 'trial_cap_120s')

        # Once session 1 is settled, session 2 IS allowed with 120s cap (180s remaining)!
        a3 = svc.authorize_call_session(ALICE, now=NOW + timedelta(minutes=4))
        self.assertTrue(a3.allowed)
        self.assertEqual(a3.max_session_seconds, 120)

    def test_p2_1_p2_3_refund_edge_cases_and_shared_default_voice_wallet(self) -> None:
        """[P2-1] Refund 503/400/403/admin-JWS + [P2-3] shared default voice wallet across commerce routes."""
        root_pem, sign_jws = _make_apple_x5c_chain()
        pass_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=('Production',),
        )
        pack_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=('Production',),
            allowed_product_ids=VOICE_PACK_APPLE_PRODUCT_IDS,
        )
        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_TRIP_PASS_ENABLED: 'on',
            SWITCH_VOICE_WALLET_ENABLED: 'on',
        }

        # [P2-3]: voice_wallet_service=None MUST share ONE default instance between Trip Pass sync & balance route!
        commerce_app = create_commerce_app(
            CommerceServices(
                apple_jws_verifier=pass_verifier,
                voice_pack_jws_verifier=pack_verifier,
                env_provider=lambda: env,
                auth_verifier=lambda req: (
                    CallerIdentity(
                        user_id=req.headers['X-Test-User'],
                        is_admin=req.headers.get('X-Test-Admin') == '1',
                    )
                    if req.headers.get('X-Test-User')
                    else None
                ),
                clock=lambda: NOW,
            )
        )
        c_client = TestClient(commerce_app)
        jws_pass = sign_jws({
            'transactionId': '9200000000001',
            'originalTransactionId': '9200000000001',
            'productId': 'space.go2china.app.pass.explorer14d',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        sync_res = c_client.post(
            '/v1/commerce/trip-pass/apple-iap/sync',
            headers={'X-Test-User': ALICE},
            json={'signed_transaction_info': jws_pass},
        )
        self.assertEqual(sync_res.status_code, 200)
        bal_res = c_client.get('/v1/voice/wallet/balance', headers={'X-Test-User': ALICE})
        self.assertEqual(bal_res.status_code, 200)
        self.assertEqual(bal_res.json()['wallet']['pass_seconds_remaining'], 3600)

        # [P2-1a / RT-11]: 400-day-old Voice Pack JWS NEVER expires -> credits cleanly via HTTP sync (200)!
        jws_old_pack = sign_jws({
            'transactionId': '9200000000099',
            'originalTransactionId': '9200000000099',
            'productId': 'g2c.voice.pack.30m',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int((NOW - timedelta(days=400)).timestamp() * 1000),
        })
        r_old = c_client.post(
            '/v1/voice/wallet/apple-iap/sync',
            headers={'X-Test-User': ALICE},
            json={'signed_transaction_info': jws_old_pack},
        )
        self.assertEqual(r_old.status_code, 200)
        self.assertTrue(r_old.json()['acknowledged'])
        self.assertTrue(r_old.json()['delivered'])
        self.assertEqual(r_old.json()['wallet']['topup_seconds_remaining'], 1800)
        self.assertIsNone(r_old.json()['wallet']['topup_expires_at'])

        # [P2-1b]: Refund with signed JWS + admin account_id succeeds; non-admin cross-account -> 403!
        jws_pack = sign_jws({
            'transactionId': '9200000000030',
            'originalTransactionId': '9200000000030',
            'productId': 'g2c.voice.pack.30m',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        self.assertEqual(
            c_client.post(
                '/v1/voice/wallet/apple-iap/sync',
                headers={'X-Test-User': ALICE},
                json={'signed_transaction_info': jws_pack},
            ).status_code,
            200,
        )
        jws_pack_rev = sign_jws({
            'transactionId': '9200000000030',
            'originalTransactionId': '9200000000030',
            'productId': 'g2c.voice.pack.30m',
            'bundleId': 'space.go2china.app',
            'environment': 'Production',
            'purchaseDate': int(NOW.timestamp() * 1000),
            'revocationDate': int((NOW + timedelta(minutes=10)).timestamp() * 1000),
        })
        # Non-admin Bob cannot supply account_id=ALICE -> 403!
        self.assertEqual(
            c_client.post(
                '/v1/voice/wallet/apple-iap/refund',
                headers={'X-Test-User': BOB},
                json={'signed_transaction_info': jws_pack_rev, 'account_id': ALICE},
            ).status_code,
            403,
        )
        # Admin forwarding Apple Server Notification JWS with account_id=ALICE -> 200 and claws back 1800s!
        r_admin_rev = c_client.post(
            '/v1/voice/wallet/apple-iap/refund',
            headers={'X-Test-User': 'ops-admin', 'X-Test-Admin': '1'},
            json={'signed_transaction_info': jws_pack_rev, 'account_id': ALICE},
        )
        self.assertEqual(r_admin_rev.status_code, 200)
        # Only tx 9200000000030 was refunded; earlier 400-day-old never-expiring pack 9200000000099 (1800s) remains intact!
        self.assertEqual(r_admin_rev.json()['wallet']['topup_seconds_remaining'], 1800)

        # [P2-1c]: Verifier raising AppleIapVerifierNotConfiguredError -> 503; wrong product_id -> 400!
        class _UnconfiguredVerifier:
            def verify_signed_transaction(self, signed_jws: str, *, now: datetime | None = None):
                raise AppleIapVerifierNotConfiguredError('missing roots')

        class _WrongProductVerifier:
            def verify_signed_transaction(self, signed_jws: str, *, now: datetime | None = None):
                return VerifiedAppleTransaction(
                    transaction_id='9200000000077',
                    original_transaction_id='9200000000077',
                    product_id='space.go2china.app.pass.sprint7d',
                    bundle_id='space.go2china.app',
                    environment='Production',
                    purchase_date=NOW,
                    expires_date=None,
                    revocation_date=NOW + timedelta(minutes=1),
                )

        unconf_client = TestClient(
            create_voice_wallet_app(
                VoiceWalletHttpServices(
                    wallet=InMemoryVoiceWalletService(),
                    apple_jws_verifier=_UnconfiguredVerifier(),
                    auth_verifier=lambda req: VoiceWalletCaller(account_id=ALICE),
                    env_provider=lambda: {SWITCH_VOICE_WALLET_ENABLED: 'on'},
                    clock=lambda: NOW,
                )
            )
        )
        self.assertEqual(
            unconf_client.post(
                '/v1/voice/wallet/apple-iap/refund',
                json={'signed_transaction_info': 'x' * 40},
            ).status_code,
            503,
        )
        wrong_prod_client = TestClient(
            create_voice_wallet_app(
                VoiceWalletHttpServices(
                    wallet=InMemoryVoiceWalletService(),
                    apple_jws_verifier=_WrongProductVerifier(),
                    auth_verifier=lambda req: VoiceWalletCaller(account_id=ALICE),
                    env_provider=lambda: {SWITCH_VOICE_WALLET_ENABLED: 'on'},
                    clock=lambda: NOW,
                )
            )
        )
        self.assertEqual(
            wrong_prod_client.post(
                '/v1/voice/wallet/apple-iap/refund',
                json={'signed_transaction_info': 'x' * 40},
            ).status_code,
            400,
        )

        # [P1-2]: Multi-worker checks fail closed 503 if ANY store (coupon_engine / voice_wallet) is in-memory!
        env_mw = dict(env, CJ_API_PROCESSES='4')
        mw_client = TestClient(
            create_commerce_app(
                CommerceServices(
                    apple_jws_verifier=pass_verifier,
                    env_provider=lambda: env_mw,
                    auth_verifier=lambda req: CallerIdentity(user_id=ALICE),
                    clock=lambda: NOW,
                )
            )
        )
        self.assertEqual(mw_client.get('/v1/commerce/trip-pass/entitlement').status_code, 503)
        self.assertEqual(
            mw_client.post('/v1/commerce/trip-pass/apple-iap/sync', json={'signed_transaction_info': jws_pass}).status_code,
            503,
        )


class TestB115APg17FullIntegration(unittest.TestCase):
    @unittest.skipUnless(_pg17_bindir() is not None, 'PostgreSQL 17 initdb binary unavailable')
    def test_pg17_rls_penetration_concurrency_restart_cleanup_and_rollback(self) -> None:
        pg_bin = _pg17_bindir()
        assert pg_bin is not None
        migrations = migrate.load()
        latest = migrations[-1]['version']
        self.assertGreaterEqual(latest, 88)

        restart_hooks: list = []
        with tempfile.TemporaryDirectory(prefix='cj-b115-a-0088-') as tmpdir, pg_suites.cluster(
            'b115_a_0088',
            port=55948,
            role='cj_b115_owner',
            socket=f'{tmpdir}/s',
            root=f'{tmpdir}/c',
            pg=pg_bin,
            restart=restart_hooks,
        ) as config:
            owner_conn = lambda: psycopg.connect(**config)  # noqa: E731
            runtime_conn = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))  # noqa: E731
            cleanup_conn = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))  # noqa: E731

            def connect_scoped(scope: str):
                conn = runtime_conn()
                conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
                return conn

            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.up(conn, migrations, latest)

            b115_tables = (
                'cj_commerce_entitlements',
                'cj_commerce_coupons',
                'cj_commerce_promo_ledger',
                'cj_commerce_web_checkouts',
                'cj_voice_wallets',
                'cj_voice_ledger',
                'cj_voice_lots',
                'cj_voice_sessions',
            )

            # 1. Empty 0088 down -> idempotent migrate.down repeat -> 0088 up round-trip!
            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.down(conn, migrations, 87)
                for tbl in b115_tables:
                    self.assertIsNone(conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0])
                # Calling migrate.down(87) a second time on already-rolled-back DB stays cleanly idempotent!
                migrate.down(conn, migrations, 87)
                migrate.up(conn, migrations, latest)
                for tbl in b115_tables:
                    self.assertIsNotNone(conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0])

            # 2. Structural privilege & FORCE RLS audit (matches foundation_pg.py iron law!)
            with owner_conn() as conn:
                rls_rows = conn.execute(
                    'SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity '
                    'FROM pg_catalog.pg_class c '
                    'JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace '
                    "WHERE n.nspname = 'public' AND c.relname = ANY(%s) ORDER BY c.relname",
                    (list(b115_tables),),
                ).fetchall()
                self.assertEqual(len(rls_rows), 8)
                for name, rls, force_rls in rls_rows:
                    self.assertTrue(rls and force_rls, f'{name} missing ENABLE+FORCE RLS')

                # [P0-3] ALL 8 tables MUST carry a RESTRICTIVE `account_retired` policy for cj_m1_runtime!
                retired_tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT tablename FROM pg_policies "
                        "WHERE schemaname = 'public' AND tablename = ANY(%s) "
                        "AND policyname = 'account_retired' AND permissive = 'RESTRICTIVE' "
                        "AND 'cj_m1_runtime' = ANY(roles)",
                        (list(b115_tables),),
                    ).fetchall()
                }
                self.assertEqual(retired_tables, set(b115_tables))

                # CRITICAL PG17 REDLINE: cj_m1_runtime has ZERO DELETE or TRUNCATE across entire database!
                bad_runtime_grants = conn.execute(
                    "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                    "WHERE grantee = 'cj_m1_runtime' AND privilege_type IN ('DELETE', 'TRUNCATE')"
                ).fetchall()
                self.assertEqual(bad_runtime_grants, [], f'cj_m1_runtime acquired destructive grants: {bad_runtime_grants}')

                # Every 0088 table where cj_local_cleanup holds table-level DELETE or column-level UPDATE
                # MUST also have SELECT grant + a FOR SELECT RLS policy!
                cleanup_mut_tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT DISTINCT table_name FROM information_schema.role_table_grants "
                        "WHERE grantee = 'cj_local_cleanup' AND table_name = ANY(%s) "
                        "AND privilege_type IN ('DELETE', 'UPDATE') "
                        "UNION "
                        "SELECT DISTINCT table_name FROM information_schema.role_column_grants "
                        "WHERE grantee = 'cj_local_cleanup' AND table_name = ANY(%s) "
                        "AND privilege_type = 'UPDATE'",
                        (list(b115_tables), list(b115_tables)),
                    ).fetchall()
                }
                cleanup_select_policies = {
                    r[0]
                    for r in conn.execute(
                        "SELECT tablename FROM pg_policies "
                        "WHERE schemaname = 'public' AND tablename = ANY(%s) "
                        "AND cmd = 'SELECT' AND 'cj_local_cleanup' = ANY(roles)",
                        (list(b115_tables),),
                    ).fetchall()
                }
                self.assertTrue(cleanup_mut_tables.issubset(cleanup_select_policies))
                self.assertEqual(
                    cleanup_mut_tables,
                    {
                        'cj_commerce_entitlements',
                        'cj_commerce_coupons',
                        'cj_commerce_web_checkouts',
                        'cj_voice_wallets',
                        'cj_voice_ledger',
                        'cj_voice_lots',
                        'cj_voice_sessions',
                    },
                )

            # 3. Unrelated roles have ZERO access (42501) on all 7 tables!
            for role in ('cj_ops_metrics_ro', 'cj_ops_feedback_ro', 'cj_signin_worker', 'cj_signin_admin', 'cj_ops_console'):
                with psycopg.connect(**dict(config, user=role)) as conn:
                    for tbl in b115_tables:
                        with self.assertRaises(psycopg.errors.InsufficientPrivilege, msg=f'{role} read {tbl}'):
                            conn.execute(f'SELECT 1 FROM public.{tbl} LIMIT 1')
                        conn.rollback()

            # 4. Runtime DELETE & TRUNCATE refused (42501) on all 7 tables!
            with connect_scoped(ALICE) as conn:
                for tbl in b115_tables:
                    with self.assertRaises(psycopg.errors.InsufficientPrivilege, msg=f'runtime DELETE {tbl}'):
                        conn.execute(f'DELETE FROM public.{tbl}')
                    conn.rollback()
                    with self.assertRaises(psycopg.errors.InsufficientPrivilege, msg=f'runtime TRUNCATE {tbl}'):
                        conn.execute(f'TRUNCATE public.{tbl}')
                    conn.rollback()

            # 5. Multi-worker (CJ_API_PROCESSES=4) E2E Commerce + Voice Wallet on real PG17!
            root_pem, sign_jws = _make_apple_x5c_chain()
            pass_verifier = X5cAppleStoreKitJwsVerifier(
                trusted_root_certs_pem=(root_pem,),
                expected_bundle_id='space.go2china.app',
                allowed_environments=('Production',),
            )
            pack_verifier = X5cAppleStoreKitJwsVerifier(
                trusted_root_certs_pem=(root_pem,),
                expected_bundle_id='space.go2china.app',
                allowed_environments=('Production',),
                allowed_product_ids=VOICE_PACK_APPLE_PRODUCT_IDS,
            )
            env = {
                'CJ_API_PROCESSES': '4',
                registry.SWITCH_ENABLED: 'on',
                registry.SWITCH_TRIP_PASS_ENABLED: 'on',
                registry.SWITCH_WEB_CHECKOUT_ENABLED: 'on',
                SWITCH_VOICE_WALLET_ENABLED: 'on',
                ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_client_b115',
                ENV_AIRWALLEX_HK_API_KEY: 'awx_key_b115',
                ENV_AIRWALLEX_HK_WEBHOOK_SECRET: 'awx_whsec_b115',
                ENV_STRIPE_HK_SECRET_KEY: 'sk_test_b115hkvalidkey9999',
                ENV_STRIPE_HK_WEBHOOK_SECRET: 'whsec_b115_stripe_hk',
                ENV_WEB_HANDOFF_SECRET_B64: HANDOFF_SECRET_B64,
            }

            def build_pg_app():
                # [P1-1]: Strictly non-superuser `cj_m1_runtime`-ONLY stores (ZERO owner_conn / ZERO BYPASSRLS)!
                tp_store = PostgresTripPassStore(connect_scoped=connect_scoped)
                cp_engine = PostgresMemberCouponEngine(connect_scoped=connect_scoped)
                wc_store = PostgresWebCheckoutSessionStore(connect_scoped=connect_scoped)
                vw_service = PostgresVoiceWalletService(connect_scoped=connect_scoped)
                self.assertTrue(tp_store.is_persistent)
                self.assertTrue(cp_engine.is_persistent)
                self.assertTrue(wc_store.is_persistent)
                self.assertTrue(vw_service.is_persistent)
                self.assertIsInstance(vw_service, VoiceWalletPort)
                # [P1-2]: WebCheckoutService.is_persistent MUST fail closed if voice_wallet_port is in-memory!
                mixed_wc = WebCheckoutService(
                    trip_pass_store=tp_store,
                    coupon_engine=cp_engine,
                    handoff_store=WebToAppHandoffStore(),
                    session_store=wc_store,
                    voice_wallet_port=InMemoryVoiceWalletService(),
                )
                self.assertFalse(mixed_wc.is_persistent)
                services = CommerceServices(
                    order_repo=InMemoryOrderRepository(),
                    trip_pass_store=tp_store,
                    coupon_engine=cp_engine,
                    web_checkout_session_store=wc_store,
                    voice_wallet_service=vw_service,
                    handoff_store=WebToAppHandoffStore(),
                    airwallex_client=_make_airwallex_mock_client(env),
                    stripe_client=_make_stripe_mock_client(env, prefix='pi_b115_hk'),
                    apple_jws_verifier=pass_verifier,
                    voice_pack_jws_verifier=pack_verifier,
                    env_provider=lambda: env,
                    auth_verifier=lambda req: (
                        CallerIdentity(user_id=req.headers['X-Test-User'], subject=req.headers['X-Test-User'])
                        if req.headers.get('X-Test-User')
                        else None
                    ),
                    clock=lambda: NOW,
                    webhook_clock_ts=lambda: int(NOW.timestamp()),
                )
                return TestClient(create_commerce_app(services)), tp_store, cp_engine, wc_store, vw_service

            client, tp_store, cp_engine, wc_store, vw_service = build_pg_app()

            # 5a. Multi-worker web checkout status is ENABLED (NOT 503!) because all stores are PG-backed!
            wc_status = client.get('/v1/commerce/web-checkout/status')
            self.assertEqual(wc_status.status_code, 200)
            self.assertTrue(wc_status.json()['checkout_enabled'])

            # 5b. Alice buys Duo 14-Day Pass via Apple StoreKit 2 IAP -> activates Pass + 3 coupons + 120m voice!
            jws_duo = sign_jws({
                'transactionId': '7000000000001',
                'originalTransactionId': '7000000000001',
                'productId': 'space.go2china.app.pass.duo14d',
                'bundleId': 'space.go2china.app',
                'environment': 'Production',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            sync_duo = client.post(
                '/v1/commerce/trip-pass/apple-iap/sync',
                headers={'X-Test-User': ALICE},
                json={'signed_transaction_info': jws_duo},
            )
            self.assertEqual(sync_duo.status_code, 200)
            self.assertTrue(sync_duo.json()['created'])
            alice_ent_id = sync_duo.json()['entitlement']['entitlement_id']
            alice_coupons = sync_duo.json()['member_coupons']
            self.assertEqual(len(alice_coupons), 3)  # 2 eSIM + 1 transfer

            # Alice binds Carol as Duo companion -> Carol sees shared Duo Pass, Bob does NOT!
            bind_resp = client.post(
                '/v1/commerce/trip-pass/duo/bind-companion',
                headers={'X-Test-User': ALICE},
                json={'entitlement_id': alice_ent_id, 'companion_user_id': CAROL},
            )
            self.assertEqual(bind_resp.status_code, 200)
            self.assertTrue(bind_resp.json()['entitlement']['companion_bound'])
            self.assertIsNotNone(tp_store.active_entitlement_for_user(CAROL, now=NOW))
            self.assertIsNone(tp_store.active_entitlement_for_user(BOB, now=NOW))

            # Companion Carol CANNOT revoke or overwrite Alice's Duo Pass under PG17 RLS!
            with connect_scoped(CAROL) as conn:
                cur_c = conn.execute(
                    'UPDATE public.cj_commerce_entitlements SET revoked_at = clock_timestamp(), '
                    "revocation_reason = 'hijack' WHERE entitlement_id = %s",
                    (alice_ent_id,),
                )
                self.assertEqual(cur_c.rowcount, 0)
                conn.rollback()

            # Alice CANNOT clear or swap companion seat once bound (trigger 42501)!
            with connect_scoped(ALICE) as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'UPDATE public.cj_commerce_entitlements SET companion_user_id = NULL WHERE entitlement_id = %s',
                        (alice_ent_id,),
                    )
                conn.rollback()

            # Alice redeems 1 eSIM coupon on an external HK Stripe order + verifies idempotent replay,
            # tamper rejection, and refund reversal persistence on PG17!
            esim_cid = [c['coupon_id'] for c in alice_coupons if c['product_type'] == 'esim'][0]
            app_res, promo_entry = cp_engine.redeem_for_order(
                coupon_id=esim_cid,
                user_id=ALICE,
                order_id='co_' + 'ab' * 16,
                legal_entity='HK',
                product_type='esim',
                payment_channel='stripe_hk',
                gross_amount_minor=1999,
                currency='USD',
                now=NOW,
            )
            self.assertEqual(app_res.net_payable_minor, 1499)
            self.assertEqual(promo_entry.direction, 'redeem_contra')
            # Exact idempotent replay returns same entry; tampered gross raises CouponValidationError!
            app_replay, promo_replay = cp_engine.redeem_for_order(
                coupon_id=esim_cid,
                user_id=ALICE,
                order_id='co_' + 'ab' * 16,
                legal_entity='HK',
                product_type='esim',
                payment_channel='stripe_hk',
                gross_amount_minor=1999,
                currency='USD',
                now=NOW,
            )
            self.assertEqual(promo_replay.entry_id, promo_entry.entry_id)
            with self.assertRaises(CouponValidationError):
                cp_engine.redeem_for_order(
                    coupon_id=esim_cid,
                    user_id=ALICE,
                    order_id='co_' + 'ab' * 16,
                    legal_entity='HK',
                    product_type='esim',
                    payment_channel='stripe_hk',
                    gross_amount_minor=2999,
                    currency='USD',
                    now=NOW,
                )
            with self.assertRaises(ImmutablePromoLedgerError):
                cp_engine.delete_ledger_entry(promo_entry.entry_id)
            # Refund reversal appends exact negative entry and nets subsidy to 0 (and is idempotent)!
            revs = cp_engine.reverse_redemptions_for_order('co_' + 'ab' * 16, now=NOW, caller_user_id=ALICE)
            self.assertEqual(len(revs), 1)
            self.assertEqual(revs[0].discount_delta_minor, -500)
            self.assertEqual(cp_engine.net_promo_subsidy_minor(caller_user_id=ALICE), 0)
            revs_again = cp_engine.reverse_redemptions_for_order('co_' + 'ab' * 16, now=NOW, caller_user_id=ALICE)
            self.assertEqual(revs_again[0].entry_id, revs[0].entry_id)

            # Promo ledger is append-only even for cluster owner (42501)!
            with owner_conn() as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute("UPDATE public.cj_commerce_promo_ledger SET discount_delta_minor = 1 WHERE entry_id = %s", (promo_entry.entry_id,))
                conn.rollback()
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('DELETE FROM public.cj_commerce_promo_ledger WHERE entry_id = %s', (promo_entry.entry_id,))
                conn.rollback()

            # 5c. Bob creates & confirms a Web Checkout session (14d Explorer Pass) via Airwallex HK webhook!
            wc_create = client.post(
                '/v1/commerce/web-checkout/sessions',
                headers={'X-Test-User': BOB},
                json={'client_request_id': 'b115-bob-wc-1', 'sku_id': 'pass_explorer_14d'},
            )
            self.assertEqual(wc_create.status_code, 201)
            bob_sess = wc_create.json()
            now_ms = int(NOW.timestamp() * 1000)
            awx_ok_body = json.dumps({
                'id': 'evt_awx_b115_bob_01',
                'name': 'payment_intent.succeeded',
                'data': {
                    'object': {
                        'id': bob_sess['payment_intent_id'],
                        'amount': '19.99',
                        'currency': 'USD',
                        'status': 'SUCCEEDED',
                        'merchant_order_id': bob_sess['session_id'],
                    }
                },
            }).encode('utf-8')
            awx_wh = client.post(
                '/v1/commerce/webhooks/airwallex/HK',
                content=awx_ok_body,
                headers=build_airwallex_webhook_headers(awx_ok_body, 'awx_whsec_b115', now_ms),
            )
            self.assertEqual(awx_wh.status_code, 200)
            self.assertEqual(awx_wh.json()['status'], 'confirmed')
            # Bob's voice wallet automatically received 60m (3600s) from confirmed Web Checkout 14d Pass!
            bob_wallet = vw_service.get_wallet(BOB, now=NOW)
            self.assertEqual(bob_wallet.pass_seconds_remaining, 3600)

            # [P1-1] Stripe HK webhook for an unknown order_id on `cj_m1_runtime`-ONLY store MUST return 404 (NOT 500)!
            now_ts = int(NOW.timestamp())
            unknown_stripe_body = json.dumps({
                'id': 'evt_stripe_unknown_01',
                'type': 'payment_intent.succeeded',
                'data': {
                    'object': {
                        'id': 'pi_unknown_0001',
                        'amount_received': 1999,
                        'currency': 'usd',
                        'metadata': {'order_id': 'co_unknown_0001', 'legal_entity': 'HK'},
                    }
                },
            }).encode('utf-8')
            r_unknown_stripe = client.post(
                '/v1/commerce/webhooks/stripe/HK',
                content=unknown_stripe_body,
                headers={'Stripe-Signature': _build_stripe_sig_header(unknown_stripe_body, 'whsec_b115_stripe_hk', now_ts)},
            )
            self.assertEqual(r_unknown_stripe.status_code, 404)

            # [P1-1] End-to-end Stripe HK web checkout confirm + refund over HTTP using `cj_m1_runtime` ONLY!
            grace = 'local:https://local.g2c.invalid:b115-grace-0007'
            grace_wc = client.post(
                '/v1/commerce/web-checkout/sessions',
                headers={'X-Test-User': grace},
                json={'client_request_id': 'b115-grace-stripe-1', 'sku_id': 'pass_sprint_7d', 'preferred_rail': 'stripe_hk'},
            )
            self.assertEqual(grace_wc.status_code, 201)
            grace_sess = grace_wc.json()
            stripe_ok_body = json.dumps({
                'id': 'evt_stripe_grace_ok_01',
                'type': 'payment_intent.succeeded',
                'data': {
                    'object': {
                        'id': grace_sess['payment_intent_id'],
                        'amount_received': grace_sess['net_amount_minor'],
                        'currency': 'usd',
                        'metadata': {'order_id': grace_sess['session_id'], 'legal_entity': 'HK'},
                    }
                },
            }).encode('utf-8')
            r_grace_ok = client.post(
                '/v1/commerce/webhooks/stripe/HK',
                content=stripe_ok_body,
                headers={'Stripe-Signature': _build_stripe_sig_header(stripe_ok_body, 'whsec_b115_stripe_hk', now_ts)},
            )
            self.assertEqual(r_grace_ok.status_code, 200)
            self.assertEqual(r_grace_ok.json()['status'], 'confirmed')
            self.assertEqual(vw_service.get_wallet(grace, now=NOW).pass_seconds_remaining, 1800)
            stripe_ref_body = json.dumps({
                'id': 'evt_stripe_grace_ref_01',
                'type': 'charge.refunded',
                'data': {
                    'object': {
                        'id': 'ch_grace_01',
                        'payment_intent': grace_sess['payment_intent_id'],
                        'amount': grace_sess['net_amount_minor'],
                        'amount_refunded': grace_sess['net_amount_minor'],
                        'refunded': True,
                        'currency': 'usd',
                        'metadata': {'order_id': grace_sess['session_id'], 'legal_entity': 'HK'},
                    }
                },
            }).encode('utf-8')
            r_grace_ref = client.post(
                '/v1/commerce/webhooks/stripe/HK',
                content=stripe_ref_body,
                headers={'Stripe-Signature': _build_stripe_sig_header(stripe_ref_body, 'whsec_b115_stripe_hk', now_ts)},
            )
            self.assertEqual(r_grace_ref.status_code, 200)
            self.assertEqual(r_grace_ref.json()['status'], 'refunded')
            self.assertIsNone(tp_store.active_entitlement_for_user(grace, now=NOW))
            self.assertEqual(vw_service.get_wallet(grace, now=NOW).pass_seconds_remaining, 0)

            # [P1-1] Verify webhook lookup RLS cannot enumerate rows without exact key and cannot bypass user scope!
            with runtime_conn() as conn:
                conn.execute("SELECT pg_catalog.set_config('cj.message_scope', '', true)")
                conn.execute("SELECT pg_catalog.set_config('cj.webhook_lookup_mode', 'verified_payment_webhook', true)")
                # No exact webhook_session_id or webhook_payment_intent_id -> 0 rows visible!
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_commerce_web_checkouts').fetchone()[0], 0)
                conn.rollback()
            with connect_scoped(ALICE) as conn:
                # User-scoped session (cj.message_scope = ALICE) CANNOT read Bob's row even if setting webhook GUCs!
                conn.execute("SELECT pg_catalog.set_config('cj.webhook_lookup_mode', 'verified_payment_webhook', true)")
                conn.execute("SELECT pg_catalog.set_config('cj.webhook_session_id', %s, true)", (bob_sess['session_id'],))
                self.assertEqual(
                    conn.execute(
                        'SELECT count(*) FROM public.cj_commerce_web_checkouts WHERE session_id = %s',
                        (bob_sess['session_id'],),
                    ).fetchone()[0],
                    0,
                )
                conn.rollback()

            # [P1-2] Real PG17 atomic multi-thread race: confirm_payment vs handle_refund_or_revocation!
            # Across 6 barrier-synchronized races, ZERO orphan active Pass, coupons, or voice minutes may survive!
            wc_race_svc = WebCheckoutService(
                trip_pass_store=tp_store,
                coupon_engine=cp_engine,
                handoff_store=WebToAppHandoffStore(),
                session_store=wc_store,
                voice_wallet_port=vw_service,
                airwallex_client=_make_airwallex_mock_client(env),
                stripe_client=_make_stripe_mock_client(env, prefix='pi_b115_race'),
            )
            self.assertTrue(wc_race_svc.is_persistent)
            for race_idx in range(6):
                racer = f'local:https://local.g2c.invalid:b115-racer-{race_idx:04d}'
                race_sess, _ = wc_race_svc.create_session(
                    user_id=racer,
                    client_request_id=f'race-req-{race_idx}',
                    sku_id='pass_sprint_7d',
                    preferred_rail='stripe_hk',
                    env=env,
                    now=NOW,
                )
                barrier = threading.Barrier(2)
                race_errors: list[Exception] = []

                def _run_confirm():
                    try:
                        barrier.wait()
                        wc_race_svc.confirm_payment(
                            session_id=race_sess.session_id,
                            payment_intent_id=race_sess.payment_intent_id,
                            expected_amount_minor=race_sess.net_amount_minor,
                            expected_currency=race_sess.currency,
                            expected_legal_entity='HK',
                            now=NOW,
                        )
                    except Exception as exc:  # noqa: BLE001
                        race_errors.append(exc)

                def _run_refund():
                    try:
                        barrier.wait()
                        wc_race_svc.handle_refund_or_revocation(
                            session_id=race_sess.session_id,
                            payment_intent_id=race_sess.payment_intent_id,
                            target_status='refunded',
                            reason='concurrent_refund_race',
                            now=NOW + timedelta(seconds=1),
                        )
                    except Exception as exc:  # noqa: BLE001
                        race_errors.append(exc)

                t1 = threading.Thread(target=_run_confirm)
                t2 = threading.Thread(target=_run_refund)
                t1.start()
                t2.start()
                t1.join()
                t2.join()
                # Confirm may legitimately raise WebCheckoutValidationError if refund won Phase 1;
                # NO DB trigger error or unhandled failure may leave orphan benefits!
                final_sess = wc_store.get_by_session_id(race_sess.session_id, caller_user_id=racer)
                self.assertEqual(final_sess.status, 'refunded', f'race {race_idx} errors={race_errors}')
                self.assertIsNone(tp_store.active_entitlement_for_user(racer, now=NOW))
                self.assertEqual(
                    [c for c in cp_engine.list_for_user(racer) if c.status == 'available'],
                    [],
                )
                self.assertEqual(vw_service.get_wallet(racer, now=NOW).pass_seconds_remaining, 0)

            # 5d. Alice buys Voice Pack 30m via StoreKit 2 JWS under 6 concurrent racing threads -> EXACTLY 1 credit!
            jws_pack30 = sign_jws({
                'transactionId': '8800000000030',
                'originalTransactionId': '8800000000030',
                'productId': 'g2c.voice.pack.30m',
                'bundleId': 'space.go2china.app',
                'environment': 'Production',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            verified_pack30 = pack_verifier.verify_signed_transaction(jws_pack30, now=NOW)

            def _credit_worker(_i: int):
                return vw_service.credit_apple_topup_from_verified_jws(
                    account_id=ALICE,
                    verified_tx=verified_pack30,
                    now=NOW,
                )

            with ThreadPoolExecutor(max_workers=6) as pool:
                credit_results = list(pool.map(_credit_worker, range(6)))
            self.assertEqual(sum(1 for _, _, created in credit_results if created), 1)
            self.assertEqual(vw_service.get_wallet(ALICE, now=NOW).topup_seconds_remaining, 1800)

            # Bob attempting to claim Alice's StoreKit 2 transaction_id -> VoiceWalletConflictError (zero leakage)!
            with self.assertRaises(VoiceWalletConflictError):
                vw_service.credit_apple_topup_from_verified_jws(
                    account_id=BOB,
                    verified_tx=verified_pack30,
                    now=NOW,
                )
            self.assertEqual(vw_service.get_wallet(BOB, now=NOW).topup_seconds_remaining, 0)

            # 5e. Brand-new account concurrent free-trial race (6 threads, no pre-existing wallet row!) -> EXACTLY 1 grant!
            dave = 'local:https://local.g2c.invalid:b115-dave-0004'

            def _trial_worker(_i: int):
                return vw_service.ensure_free_trial(dave, now=NOW)

            with ThreadPoolExecutor(max_workers=6) as pool:
                trial_results = list(pool.map(_trial_worker, range(6)))
            self.assertEqual(sum(1 for _, _, created in trial_results if created), 1)
            self.assertEqual(vw_service.get_wallet(dave, now=NOW).free_seconds_remaining, 300)

            # 5f. Verify PG17 expiry semantics + partial-consumption Apple refund clawback!
            # Dave buys Voice Pack 30m (+1800s), spends 300s free + 500s topup = 800s (leaves 1300s topup),
            # then Apple refunds -> claws back ONLY unconsumed 1300s, balance=0, duplicate refund idempotent!
            jws_dave_30 = sign_jws({
                'transactionId': '8800000000930',
                'originalTransactionId': '8800000000930',
                'productId': 'g2c.voice.pack.30m',
                'bundleId': 'space.go2china.app',
                'environment': 'Production',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            vw_service.credit_apple_topup_from_verified_jws(
                account_id=dave,
                verified_tx=pack_verifier.verify_signed_transaction(jws_dave_30, now=NOW),
                now=NOW,
            )
            dave_auth = vw_service.authorize_call_session(dave, now=NOW)
            self.assertTrue(dave_auth.allowed)
            dave_debit = vw_service.debit_call_usage(
                account_id=dave,
                session_id=dave_auth.session_id,
                idempotency_key='dave-waterfall-1',
                active_seconds=700,
                standby_seconds=200,  # 700 + 100 = 800s -> 300 free + 500 topup
                micro_usd_cost=4500,
                finalize_session=True,
                end_reason='user_hangup',
                now=NOW + timedelta(minutes=15),
            )
            self.assertEqual((dave_debit.free_debited, dave_debit.pass_debited, dave_debit.topup_debited), (300, 0, 500))
            self.assertEqual(dave_debit.wallet.topup_seconds_remaining, 1300)
            # RT-11 (Apple 3.1.1): Purchased IAP top-up NEVER expires (Day 366 & Day 1000 retain full 1300s)!
            self.assertEqual(vw_service.get_wallet(dave, now=NOW + timedelta(days=366)).topup_seconds_remaining, 1300)
            self.assertEqual(vw_service.get_wallet(dave, now=NOW + timedelta(days=1000)).topup_seconds_remaining, 1300)
            self.assertIsNone(vw_service.get_wallet(dave, now=NOW + timedelta(days=366)).topup_expires_at)
            # Apple refund claws back ONLY unconsumed 1300s (never -1800 -> never negative)!
            w_dave_ref, rev_dave, rev_dave_created = vw_service.process_apple_refund_reversal(
                account_id=dave,
                apple_transaction_id='8800000000930',
                now=NOW + timedelta(hours=1),
            )
            self.assertTrue(rev_dave_created)
            self.assertEqual(rev_dave.seconds_delta, -1300)
            self.assertEqual(w_dave_ref.total_seconds_remaining, 0)
            # Duplicate refund notification is strictly idempotent
            _, rev_dave2, rev_dave_created2 = vw_service.process_apple_refund_reversal(
                account_id=dave,
                apple_transaction_id='8800000000930',
                now=NOW + timedelta(hours=2),
            )
            self.assertFalse(rev_dave_created2)
            self.assertEqual(rev_dave2.ledger_id, rev_dave.ledger_id)

            # 5g. [RT-11] Real PG17 Day-366 / Day-1000 never-expiring top-ups & target-lot refund!
            frank = 'local:https://local.g2c.invalid:b115-frank-0006'
            day364 = NOW + timedelta(days=364)
            day366 = NOW + timedelta(days=366)
            day1000 = NOW + timedelta(days=1000)
            tx_f0 = VerifiedAppleTransaction(
                transaction_id='8800000009001',
                original_transaction_id='8800000009001',
                product_id='g2c.voice.pack.120m',
                bundle_id='space.go2china.app',
                environment='Production',
                purchase_date=NOW,
                expires_date=None,
                revocation_date=None,
            )
            tx_f364 = VerifiedAppleTransaction(
                transaction_id='8800000009002',
                original_transaction_id='8800000009002',
                product_id='g2c.voice.pack.30m',
                bundle_id='space.go2china.app',
                environment='Production',
                purchase_date=day364,
                expires_date=None,
                revocation_date=None,
            )
            vw_service.credit_apple_topup_from_verified_jws(account_id=frank, verified_tx=tx_f0, now=NOW)
            vw_service.credit_apple_topup_from_verified_jws(account_id=frank, verified_tx=tx_f364, now=day364)
            # Both never-expiring lots remain intact on Day 366 and Day 1000!
            self.assertEqual(vw_service.get_wallet(frank, now=day366).topup_seconds_remaining, 9000)
            self.assertEqual(vw_service.get_wallet(frank, now=day1000).topup_seconds_remaining, 9000)
            # Refunding Day 364 pack claws back ONLY 1800s; Day 0 lot (7200s) survives forever!
            w_f_ref, rev_f, _ = vw_service.process_apple_refund_reversal(
                account_id=frank,
                apple_transaction_id='8800000009002',
                now=day364 + timedelta(minutes=2),
            )
            self.assertEqual(rev_f.seconds_delta, -1800)
            self.assertEqual(w_f_ref.topup_seconds_remaining, 7200)
            self.assertIsNone(w_f_ref.topup_expires_at)
            self.assertEqual(vw_service.get_wallet(frank, now=day366).topup_seconds_remaining, 7200)
            self.assertEqual(vw_service.get_wallet(frank, now=day1000).topup_seconds_remaining, 7200)
            # A 2-year-old StoreKit 2 voice top-up JWS NEVER expires and credits cleanly on PG17!
            w_f_old, _, c_f_old = vw_service.credit_apple_topup_from_verified_jws(
                account_id=frank,
                verified_tx=VerifiedAppleTransaction(
                    transaction_id='8800000009099',
                    original_transaction_id='8800000009099',
                    product_id='g2c.voice.pack.120m',
                    bundle_id='space.go2china.app',
                    environment='Production',
                    purchase_date=NOW - timedelta(days=730),
                    expires_date=None,
                    revocation_date=None,
                ),
                now=NOW,
            )
            self.assertTrue(c_f_old)
            self.assertEqual(w_f_old.topup_seconds_remaining, 14400)

            # 6a. [P0-2] Real PG17 Trial-Only Single Active Session & <=120s Cap Enforcement on Carol!
            carol_auth = vw_service.authorize_call_session(CAROL, now=NOW)
            self.assertTrue(carol_auth.allowed)
            self.assertEqual(carol_auth.max_session_seconds, FREE_TRIAL_MAX_SESSION_SECONDS)
            # Second concurrent trial-only session MUST be refused!
            carol_auth_dup = vw_service.authorize_call_session(CAROL, now=NOW + timedelta(seconds=1))
            self.assertFalse(carol_auth_dup.allowed)
            self.assertEqual(carol_auth_dup.reason, 'trial_concurrent_session_active')
            # Direct SQL inserting a second active trial-only session MUST fail with UniqueViolation!
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.UniqueViolation):
                    conn.execute(
                        'INSERT INTO public.cj_voice_sessions ('
                        'session_id, account_id, track, status, max_session_seconds, is_trial_only'
                        ") VALUES (%s, %s, 'track1_qwen', 'active', 120, true)",
                        ('vs_' + 'f1' * 16, CAROL),
                    )
                conn.rollback()
            # Direct SQL exceeding billed_seconds > max_session_seconds MUST fail with CheckViolation!
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        'UPDATE public.cj_voice_sessions SET billed_seconds = 121 WHERE session_id = %s',
                        (carol_auth.session_id,),
                    )
                conn.rollback()
            # Strict debit > 120s raises VoiceSessionCapExceededError!
            with self.assertRaises(VoiceSessionCapExceededError):
                vw_service.debit_call_usage(
                    account_id=CAROL,
                    session_id=carol_auth.session_id,
                    idempotency_key='carol-trial-over-strict',
                    active_seconds=180,
                    allow_partial_floor=False,
                    now=NOW + timedelta(minutes=3),
                )
            # Partial-floor debit > 120s clamps to 120s and auto-finalizes with trial_cap_120s!
            carol_clamped = vw_service.debit_call_usage(
                account_id=CAROL,
                session_id=carol_auth.session_id,
                idempotency_key='carol-trial-clamped',
                active_seconds=180,
                allow_partial_floor=True,
                now=NOW + timedelta(minutes=3),
            )
            self.assertEqual(carol_clamped.debited_seconds, 120)
            self.assertEqual(carol_clamped.session.status, 'settled')
            self.assertEqual(carol_clamped.session.end_reason, 'trial_cap_120s')
            self.assertEqual(vw_service.get_wallet(CAROL, now=NOW).free_seconds_remaining, 180)

            # 6b. Multi-thread concurrent double-debit protection (SELECT ... FOR UPDATE on real PG17)!
            # Give Erin 30m paid top-up (1800s), spend 1500s leaving 300s paid balance, open a paid session
            # (max_session_seconds = 300), and fire 8 concurrent 100s debits -> EXACTLY 3 succeed, 5 fail!
            erin = 'local:https://local.g2c.invalid:b115-erin-0005'
            vw_service.credit_apple_topup_from_verified_jws(
                account_id=erin,
                verified_tx=VerifiedAppleTransaction(
                    transaction_id='8800000000830',
                    original_transaction_id='8800000000830',
                    product_id='g2c.voice.pack.30m',
                    bundle_id='space.go2china.app',
                    environment='Production',
                    purchase_date=NOW,
                    expires_date=None,
                    revocation_date=None,
                ),
                now=NOW,
            )
            erin_prep = vw_service.authorize_call_session(erin, auto_grant_free_trial=False, now=NOW)
            vw_service.debit_call_usage(
                account_id=erin,
                session_id=erin_prep.session_id,
                idempotency_key='erin-prep-1500',
                active_seconds=1500,
                finalize_session=True,
                end_reason='user_hangup',
                now=NOW + timedelta(minutes=25),
            )
            erin_auth = vw_service.authorize_call_session(erin, auto_grant_free_trial=False, now=NOW + timedelta(minutes=26))
            self.assertTrue(erin_auth.allowed)
            self.assertEqual(erin_auth.max_session_seconds, 300)

            def _debit_worker(idx: int) -> str:
                try:
                    vw_service.debit_call_usage(
                        account_id=erin,
                        session_id=erin_auth.session_id,
                        idempotency_key=f'erin-race-{idx}',
                        active_seconds=100,
                        debit_seconds_override=100,
                        allow_partial_floor=False,
                        now=NOW + timedelta(minutes=27, seconds=idx),
                    )
                    return 'ok'
                except (InsufficientVoiceBalanceError, VoiceSessionCapExceededError):
                    return 'insufficient'

            with ThreadPoolExecutor(max_workers=8) as pool:
                race_outcomes = list(pool.map(_debit_worker, range(8)))
            self.assertEqual(race_outcomes.count('ok'), 3, race_outcomes)
            self.assertEqual(race_outcomes.count('insufficient'), 5, race_outcomes)
            self.assertEqual(vw_service.get_wallet(erin, now=NOW).total_seconds_remaining, 0)

            # 7. DB CHECK & trigger negatives on real PG17 (fresh scoped tx per probe since rollback clears local GUC)!
            # Negative wallet balance rejected by CHECK (23514)
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute('UPDATE public.cj_voice_wallets SET free_seconds_remaining = -1 WHERE account_id = %s', (CAROL,))
                conn.rollback()
            # Free trial re-inflation rejected by trigger (42501)
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('UPDATE public.cj_voice_wallets SET free_seconds_remaining = 300 WHERE account_id = %s', (CAROL,))
                conn.rollback()
            # Free-text PII in cj_voice_sessions.end_reason rejected by closed enum CHECK (23514)
            with connect_scoped(erin) as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        "UPDATE public.cj_voice_sessions SET status = 'settled', end_reason = 'user said passport E12345678', "
                        'ended_at = clock_timestamp() WHERE session_id = %s',
                        (erin_auth.session_id,),
                    )
                conn.rollback()
            # [P2-2] DB CHECKs: mismatched sku_id/apple_product_id, non-Duo seat_index=2, and confirmed->pending!
            with connect_scoped(ALICE) as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        'INSERT INTO public.cj_commerce_entitlements ('
                        'entitlement_id, user_id, sku_id, apple_product_id, source_channel, ledger_domain, '
                        'legal_entity, external_transaction_ref, gross_amount_minor, currency, activated_at, expires_at'
                        ") VALUES (%s, %s, 'pass_sprint_7d', 'space.go2china.app.pass.guardian14d', "
                        "'apple_iap', 'apple_iap_digital', 'CN_GZ', 'bad-pair-tx-1', 1199, 'USD', %s, %s)",
                        ('tp_' + 'd1' * 16, ALICE, NOW, NOW + timedelta(days=7)),
                    )
                conn.rollback()
            with connect_scoped(ALICE) as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        'INSERT INTO public.cj_commerce_coupons ('
                        'coupon_id, user_id, entitlement_id, sku_id, product_type, seat_index, discount_minor, '
                        'currency, min_order_minor, status, issued_at, expires_at, ledger_domain'
                        ") VALUES (%s, %s, %s, 'pass_sprint_7d', 'esim', 2, 500, 'USD', 1500, 'available', %s, %s, 'physical_service_promo')",
                        ('cp_' + 'd2' * 16, ALICE, alice_ent_id, NOW, NOW + timedelta(days=7)),
                    )
                conn.rollback()
            with connect_scoped(BOB) as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        "UPDATE public.cj_commerce_web_checkouts SET status = 'payment_pending' WHERE session_id = %s",
                        (bob_sess['session_id'],),
                    )
                conn.rollback()
            # Voice ledger UPDATE/DELETE refused for runtime (42501)
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('UPDATE public.cj_voice_ledger SET seconds_delta = 9999 WHERE account_id = %s', (CAROL,))
                conn.rollback()
            # Voice ledger DELETE refused even for cluster owner (42501)
            with owner_conn() as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute('DELETE FROM public.cj_voice_ledger WHERE account_id = %s', (CAROL,))
                conn.rollback()

            # 8. Cross-account RLS penetration check on ALL 8 tables!
            with connect_scoped(BOB) as conn:
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_commerce_entitlements WHERE user_id = %s', (ALICE,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_commerce_coupons WHERE user_id = %s', (ALICE,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_commerce_promo_ledger WHERE entitlement_id = %s', (alice_ent_id,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_commerce_web_checkouts WHERE user_id = %s', (ALICE,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_voice_wallets WHERE account_id = %s', (ALICE,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_voice_ledger WHERE account_id = %s', (ALICE,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_voice_lots WHERE account_id = %s', (ALICE,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute('SELECT count(*) FROM public.cj_voice_sessions WHERE account_id = %s', (CAROL,)).fetchone()[0],
                    0,
                )

            # 9. REAL PG17 CLUSTER RESTART + FULL PYTHON OBJECT DISPOSAL (Red-Team #1.3 Zero-Loss Proof!)
            alice_wallet_before = vw_service.get_wallet(ALICE, now=NOW)
            bob_sess_id = bob_sess['session_id']
            del client, tp_store, cp_engine, wc_store, vw_service
            restart_hooks[0]()  # Stops and restarts PostgreSQL 17 cluster!

            client2, tp2, cp2, wc2, vw2 = build_pg_app()
            self.assertEqual(tp2.active_entitlement_for_user(ALICE, now=NOW).entitlement_id, alice_ent_id)
            self.assertEqual(tp2.active_entitlement_for_user(CAROL, now=NOW).entitlement_id, alice_ent_id)
            self.assertEqual(len(cp2.list_for_user(ALICE)), 3)
            self.assertEqual(len(cp2.ledger_entries(caller_user_id=ALICE)), 2)
            self.assertEqual(cp2.net_promo_subsidy_minor(caller_user_id=ALICE), 0)
            reloaded_bob_wc = wc2.get_by_session_id(bob_sess_id, caller_user_id=BOB)
            self.assertIsNotNone(reloaded_bob_wc)
            self.assertEqual(reloaded_bob_wc.status, 'confirmed')
            self.assertEqual(vw2.get_wallet(ALICE, now=NOW).pass_seconds_remaining, alice_wallet_before.pass_seconds_remaining)
            self.assertEqual(vw2.get_wallet(ALICE, now=NOW).topup_seconds_remaining, 1800)
            self.assertEqual(vw2.get_wallet(BOB, now=NOW).pass_seconds_remaining, 3600)
            self.assertEqual(len(vw2.list_sessions(CAROL)), 1)
            bal_http = client2.get('/v1/voice/wallet/balance', headers={'X-Test-User': ALICE})
            self.assertEqual(bal_http.status_code, 200)
            self.assertEqual(bal_http.json()['wallet']['pass_seconds_remaining'], 7200)
            self.assertEqual(bal_http.json()['wallet']['topup_seconds_remaining'], 1800)

            # 10. Non-empty 0088 down MUST refuse rollback!
            with psycopg.connect(**config, autocommit=True) as conn:
                with self.assertRaises(psycopg.errors.RaiseException):
                    migrate.down(conn, migrations, 87)

            # 11. CLEANUP@1.1 Account Erasure via Coordinator + CommerceOrdersHook (`cj_local_cleanup`)!
            # First erase Carol (companion on Alice's Duo Pass + owner of Carol's wallet/session/ledger).
            target = 'business/commerce-orders'
            reg = encode(dict(version='b115-cleanup', stores=[dict(id='business', objects=[
                dict(id='commerce-orders', cleanup_protocol='CLEANUP@1.1')])]))
            frozen = freeze(reg, (target,), versions=('CLEANUP@1.1',))
            carol_sub = digest(b'b115-carol-erasure')
            carol_store = CleanupStore(cleanup_conn, carol_sub, lambda stage: None)
            carol_host = Coordinator(carol_store, lambda: frozen, {target: CommerceOrdersHook(carol_store, CAROL)})
            plan_carol = {target: {'domain_scope': CAROL, 'selection': {'kind': 'account'}}}
            carol_host.create('op-b115-carol', digest(b'confirm-carol'), 'account', plan_carol)
            carol_dig = digest(CAROL.encode('utf-8'))
            with carol_store.transaction('op-b115-carol') as cur:
                cur.execute(
                    "INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
                    "inventory,plan_bytes,plan_digest,binding_id,phase) VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s,"
                    "'b115-bind','confirmed')",
                    (carol_sub, 'op-b115-carol', 'op-b115-carol-act', digest(b'p-carol'), reg,
                     json.dumps([target]), encode(plan_carol), digest(encode(plan_carol))),
                )
                cur.execute(
                    'INSERT INTO public.cj_account_fence (subject_digest, owner_digest, operation_id, namespace_digests) '
                    'VALUES (%s, %s, %s, %s::jsonb)',
                    (carol_sub, carol_dig, 'op-b115-carol', json.dumps([carol_dig])),
                )
            carol_req = carol_host.request('op-b115-carol', target, CAROL, Selection('account'))
            self.assertEqual(carol_host.advance(carol_req)['status'], 'complete')

            # Verify Carol's retired account fence blocks runtime immediately, Carol's wallet/sessions physically deleted,
            # Carol's ledger de-linked, AND Alice's Duo Pass stays active with companion_user_id cleared & anti-rebind locked!
            with owner_conn() as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_wallets WHERE account_id = %s', (CAROL,)).fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_lots WHERE account_id = %s', (CAROL,)).fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_sessions WHERE account_id = %s', (CAROL,)).fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_ledger WHERE account_id = %s', (CAROL,)).fetchone()[0], 0)
                self.assertGreaterEqual(conn.execute('SELECT count(*) FROM public.cj_voice_ledger WHERE account_id IS NULL AND erased_at IS NOT NULL').fetchone()[0], 1)
                alice_duo_row = conn.execute(
                    'SELECT user_id, companion_user_id, companion_erased_at IS NOT NULL, erased_at '
                    'FROM public.cj_commerce_entitlements WHERE entitlement_id = %s',
                    (alice_ent_id,),
                ).fetchone()
                self.assertEqual(alice_duo_row, (ALICE, None, True, None))
            # Alice cannot re-bind a new companion onto a Duo Pass whose 2nd seat was already consumed & erased (42501)!
            with connect_scoped(ALICE) as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'UPDATE public.cj_commerce_entitlements SET companion_user_id = %s WHERE entitlement_id = %s',
                        (dave, alice_ent_id),
                    )
                conn.rollback()
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'INSERT INTO public.cj_voice_wallets(account_id) VALUES (%s)',
                        (CAROL,),
                    )
                conn.rollback()

            # Also erase Bob (owner of web checkout + entitlement + coupons + wallet + ledger) and verify Alice untouched!
            bob_sub = digest(b'b115-bob-erasure')
            bob_store = CleanupStore(cleanup_conn, bob_sub, lambda stage: None)
            bob_host = Coordinator(bob_store, lambda: frozen, {target: CommerceOrdersHook(bob_store, BOB)})
            plan_bob = {target: {'domain_scope': BOB, 'selection': {'kind': 'account'}}}
            bob_host.create('op-b115-bob', digest(b'confirm-bob'), 'account', plan_bob)
            bob_dig = digest(BOB.encode('utf-8'))
            with bob_store.transaction('op-b115-bob') as cur:
                cur.execute(
                    "INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
                    "inventory,plan_bytes,plan_digest,binding_id,phase) VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s,"
                    "'b115-bind-b','confirmed')",
                    (bob_sub, 'op-b115-bob', 'op-b115-bob-act', digest(b'p-bob'), reg,
                     json.dumps([target]), encode(plan_bob), digest(encode(plan_bob))),
                )
                cur.execute(
                    'INSERT INTO public.cj_account_fence (subject_digest, owner_digest, operation_id, namespace_digests) '
                    'VALUES (%s, %s, %s, %s::jsonb)',
                    (bob_sub, bob_dig, 'op-b115-bob', json.dumps([bob_dig])),
                )
            bob_req = bob_host.request('op-b115-bob', target, BOB, Selection('account'))
            self.assertEqual(bob_host.advance(bob_req)['status'], 'complete')

            with owner_conn() as conn:
                bob_wc_row = conn.execute(
                    'SELECT user_id, client_secret, erased_at FROM public.cj_commerce_web_checkouts WHERE session_id = %s',
                    (bob_sess_id,),
                ).fetchone()
                self.assertEqual(bob_wc_row[0], None)
                self.assertEqual(bob_wc_row[1], '[ERASED]')
                self.assertIsNotNone(bob_wc_row[2])
                # Bob's voice lots physically deleted!
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_lots WHERE account_id = %s', (BOB,)).fetchone()[0], 0)
                # Erased web checkout cannot be re-linked (42501)!
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'UPDATE public.cj_commerce_web_checkouts SET user_id = %s WHERE session_id = %s',
                        (BOB, bob_sess_id),
                    )
                conn.rollback()
                # Alice's wallet, lots & entitlement are 100% preserved!
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_wallets WHERE account_id = %s', (ALICE,)).fetchone()[0], 1)
                self.assertGreaterEqual(conn.execute('SELECT count(*) FROM public.cj_voice_lots WHERE account_id = %s', (ALICE,)).fetchone()[0], 2)
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_commerce_entitlements WHERE user_id = %s', (ALICE,)).fetchone()[0], 1)
            # [P0-3]: Retired account Bob MUST be blocked by RESTRICTIVE account_retired on cj_commerce_promo_ledger!
            with connect_scoped(BOB) as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_commerce_promo_ledger').fetchone()[0], 0)
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'INSERT INTO public.cj_commerce_promo_ledger ('
                        'entry_id, coupon_id, entitlement_id, order_id, legal_entity, product_type, '
                        'payment_channel, direction, discount_delta_minor, currency, ledger_domain, accounting_bucket'
                        ") VALUES (%s, %s, %s, 'co_retired_01', 'HK', 'esim', 'stripe_hk', 'redeem_contra', 500, 'USD', "
                        "'physical_service_promo', 'marketing_promo_contra')",
                        ('cl_' + 'b9' * 16, esim_cid, alice_ent_id),
                    )
                conn.rollback()


if __name__ == '__main__':
    unittest.main()
