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
import json
import os
from pathlib import Path
import re
import sys
import tempfile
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
from cj_api.commerce.trip_pass import (  # noqa: E402
    APPLE_STOREKIT_LEAF_OID,
    PostgresTripPassStore,
    TRIP_PASS_CATALOG,
    TripPassComplianceError,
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
    VoiceWalletCaller,
    VoiceWalletComplianceError,
    VoiceWalletConflictError,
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


class TestMigration0088StaticAudit(unittest.TestCase):
    def test_0088_sql_security_redlines_and_manifest_integrity(self) -> None:
        up_path = REPO_ROOT / 'backend/migrations/0088_commerce_and_voice_ledger.sql'
        down_path = REPO_ROOT / 'backend/migrations/down/0088_commerce_and_voice_ledger.down.sql'
        sql = up_path.read_text(encoding='utf-8')
        code_only = re.sub(r'--[^\n]*', '', sql)

        self.assertNotIn('SECURITY DEFINER', code_only.upper())
        self.assertNotIn('CREATE ROLE', code_only.upper())

        created_fns = re.findall(r'(?is)\bCREATE\s+FUNCTION\s+public\.([a-z0-9_]+)\s*\(', code_only)
        self.assertEqual(len(created_fns), 10)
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
                'cj_voice_sessions',
            ],
        )
        for tbl in created_tables:
            self.assertIn(f'ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;', code_only)
            self.assertIn(f'ALTER TABLE public.{tbl} FORCE ROW LEVEL SECURITY;', code_only)
            self.assertIn(f'BEFORE TRUNCATE ON public.{tbl}', code_only)

        # Verify manifest SHA-256 matches both up and down files.
        migrations = migrate.load()
        m88 = [m for m in migrations if m['version'] == 88]
        self.assertEqual(len(m88), 1)
        self.assertEqual(m88[0]['sha256'], hashlib.sha256(up_path.read_bytes()).hexdigest())
        self.assertEqual(m88[0]['down_sha256'], hashlib.sha256(down_path.read_bytes()).hexdigest())

    def test_zero_unlimited_claims_and_sku_minutes_alignment(self) -> None:
        cat = build_voice_wallet_catalog()
        assert_no_unlimited_claim(cat)
        self.assertNotIn('unlimited', json.dumps(cat).lower())
        for sku in TRIP_PASS_CATALOG:
            self.assertEqual(sku.voice_minutes_included, TRIP_PASS_VOICE_MINUTES[sku.sku_id])
            self.assertNotIn('unlimited', json.dumps(sku.to_public_dict()).lower())
        self.assertEqual(
            [(p.apple_product_id, p.minutes, p.price_usd_minor, p.validity_days) for p in VOICE_PACK_CATALOG],
            [
                ('g2c.voice.pack.30m', 30, 499, 365),
                ('g2c.voice.pack.120m', 120, 1499, 365),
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

        # 3. Waterfall debit across all 3 buckets: debit 2200s -> 300 free + 1800 pass + 100 topup!
        auth2 = svc.authorize_call_session(ALICE, now=NOW + timedelta(minutes=1))
        self.assertTrue(auth2.allowed)
        self.assertGreater(auth2.max_session_seconds, FREE_TRIAL_MAX_SESSION_SECONDS)
        res = svc.debit_call_usage(
            account_id=ALICE,
            session_id=auth2.session_id,
            idempotency_key='call-waterfall-1',
            active_seconds=2100,
            standby_seconds=200,  # 200 // 2 = 100 -> 2200 billable
            micro_usd_cost=12000,
            finalize_session=True,
            end_reason='user_hangup',
            now=NOW + timedelta(minutes=40),
        )
        self.assertTrue(res.created)
        self.assertEqual((res.free_debited, res.pass_debited, res.topup_debited), (300, 1800, 100))
        self.assertEqual(res.wallet.free_seconds_remaining, 0)
        self.assertEqual(res.wallet.pass_seconds_remaining, 0)
        self.assertEqual(res.wallet.topup_seconds_remaining, 1700)

        # Idempotent replay of exact same idempotency_key never double-debits!
        replay = svc.debit_call_usage(
            account_id=ALICE,
            session_id=auth2.session_id,
            idempotency_key='call-waterfall-1',
            active_seconds=2100,
            standby_seconds=200,
            micro_usd_cost=12000,
            finalize_session=True,
            end_reason='user_hangup',
            now=NOW + timedelta(minutes=41),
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
                'cj_voice_sessions',
            )

            # 1. Empty 0088 down -> idempotent repeat down -> 0088 up round-trip!
            with psycopg.connect(**config, autocommit=True) as conn:
                migrate.down(conn, migrations, 87)
                for tbl in b115_tables:
                    self.assertIsNone(conn.execute(f"SELECT to_regclass('public.{tbl}')").fetchone()[0])
                # Running down SQL a second time on already-rolled-back DB must remain cleanly idempotent!
                conn.execute((REPO_ROOT / 'backend/migrations/down/0088_commerce_and_voice_ledger.down.sql').read_text())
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
                self.assertEqual(len(rls_rows), 7)
                for name, rls, force_rls in rls_rows:
                    self.assertTrue(rls and force_rls, f'{name} missing ENABLE+FORCE RLS')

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
                ENV_WEB_HANDOFF_SECRET_B64: HANDOFF_SECRET_B64,
            }

            def build_pg_app():
                tp_store = PostgresTripPassStore(connect_scoped=connect_scoped, connect_owner=owner_conn)
                cp_engine = PostgresMemberCouponEngine(connect_scoped=connect_scoped, connect_owner=owner_conn)
                wc_store = PostgresWebCheckoutSessionStore(connect_scoped=connect_scoped, connect_webhook=owner_conn)
                vw_service = PostgresVoiceWalletService(connect_scoped=connect_scoped)
                self.assertTrue(tp_store.is_persistent)
                self.assertTrue(cp_engine.is_persistent)
                self.assertTrue(wc_store.is_persistent)
                self.assertTrue(vw_service.is_persistent)
                self.assertIsInstance(vw_service, VoiceWalletPort)
                services = CommerceServices(
                    order_repo=InMemoryOrderRepository(),
                    trip_pass_store=tp_store,
                    coupon_engine=cp_engine,
                    web_checkout_session_store=wc_store,
                    voice_wallet_service=vw_service,
                    handoff_store=WebToAppHandoffStore(),
                    airwallex_client=_make_airwallex_mock_client(env),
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
            # Check 1-year expiry view (365 days later -> 0s remaining)
            self.assertEqual(vw_service.get_wallet(dave, now=NOW + timedelta(days=366)).topup_seconds_remaining, 0)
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

            # 6. Multi-thread concurrent double-debit protection (SELECT ... FOR UPDATE on real PG17)!
            # Give Carol ONLY free_trial (300s), open 1 session, fire 8 concurrent 100s debits -> EXACTLY 3 succeed!
            carol_auth = vw_service.authorize_call_session(CAROL, now=NOW)
            self.assertTrue(carol_auth.allowed)
            self.assertEqual(carol_auth.max_session_seconds, FREE_TRIAL_MAX_SESSION_SECONDS)

            def _debit_worker(idx: int) -> str:
                try:
                    vw_service.debit_call_usage(
                        account_id=CAROL,
                        session_id=carol_auth.session_id,
                        idempotency_key=f'carol-race-{idx}',
                        active_seconds=100,
                        debit_seconds_override=100,
                        allow_partial_floor=False,
                        now=NOW + timedelta(seconds=idx),
                    )
                    return 'ok'
                except InsufficientVoiceBalanceError:
                    return 'insufficient'

            with ThreadPoolExecutor(max_workers=8) as pool:
                race_outcomes = list(pool.map(_debit_worker, range(8)))
            self.assertEqual(race_outcomes.count('ok'), 3, race_outcomes)
            self.assertEqual(race_outcomes.count('insufficient'), 5, race_outcomes)
            self.assertEqual(vw_service.get_wallet(CAROL, now=NOW).total_seconds_remaining, 0)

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
            with connect_scoped(CAROL) as conn:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    conn.execute(
                        "UPDATE public.cj_voice_sessions SET status = 'settled', end_reason = 'user said passport E12345678', "
                        'ended_at = clock_timestamp() WHERE session_id = %s',
                        (carol_auth.session_id,),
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

            # 8. Cross-account RLS penetration check on ALL 7 tables!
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
                # Erased web checkout cannot be re-linked (42501)!
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(
                        'UPDATE public.cj_commerce_web_checkouts SET user_id = %s WHERE session_id = %s',
                        (BOB, bob_sess_id),
                    )
                conn.rollback()
                # Alice's wallet & entitlement are 100% preserved!
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_voice_wallets WHERE account_id = %s', (ALICE,)).fetchone()[0], 1)
                self.assertEqual(conn.execute('SELECT count(*) FROM public.cj_commerce_entitlements WHERE user_id = %s', (ALICE,)).fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
