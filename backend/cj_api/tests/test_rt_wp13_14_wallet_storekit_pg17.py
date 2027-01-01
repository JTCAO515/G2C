"""Plan C Wave 2 WP-13 + WP-14 (#3653) Red-Team Adversarial & Real PG17 Integration Suite.

Explicitly covers all 8 P0/P1 red-team items + 2 JT architectural hard constraints:
  - RT-08: Single authoritative `VoiceWalletPort` (`PostgresVoiceWalletService` directly wired
           to `CallLioGateway`), PG-generated `vs_*` IDs, unified track/end_reason enums,
           unified half-second integer rounding (zero 1s drift), failed-mint lease release.
  - RT-09: Trusted `media_ready` ACK starts billing clock (unconnected calls net 0s/$0);
           independent background `CallLioSessionSupervisor` + `on_upstream_disconnect` callback;
           hard-capped catch-up billing (`<= min(90s, session_cap, wallet)`) — never retroactive
           600s/$0.36 or 1800s/$1.08 user overcharge; platform overrun tracked separately.
  - RT-10: Main `cj_api.app.create_app(...)` mounts `/v1/commerce/trip-pass/apple-iap/sync` and
           `/v1/voice/wallet/apple-iap/sync` (zero 404); single-contract `{"signed_transaction_info": ...}`
           with `extra="forbid"` 422 rejection; real ECDSA P-256 x5c 3-tier cert-chain JWS verifier
           (accepts valid ES256 chain; rejects tampered payload, untrusted root CA, wrong bundleId,
           wrong environment, `alg: none`, plaintext JSON).
  - RT-11: Migration 0089 Apple 3.1.1 compliance — independent `iap_topup` voice packs NEVER expire
           (`expires_at IS NULL`); Day 366 & Day 1000 balance intact; deduction priority consumes
           expirable `free_trial` -> expirable `trip_pass` -> never-expiring `iap_topup`.
  - RT-29: Dual-region official realtime voice pricing selected by `CJ_DASHSCOPE_REGION`:
           default `cn-beijing` (¥1.50/¥6.00/¥4.50/¥12.00 per 1M -> 1000/500 micro-CNY/s, 143/72 micro-USD/s)
           and dynamic `ap-southeast-1` (650/325 micro-USD/s, fixing legacy 600/300 -8.33% undercount);
           half-rate standby applies ONLY after upstream `session.paused` ACK, never on local silence alone.
  - RT-33: Durable single-active lease for ALL accounts (trial + paid) at PG17 unique-index level
           (`idx_cj_voice_sessions_single_active_account`); cross-worker session hydration without 404;
           shared daily voice seconds (`PostgresVoiceDailySecondsStore` & `SqliteVoiceDailySecondsStore`);
           fail-closed 503 when `CJ_API_PROCESSES > 1` with non-persistent wallet or daily store.
  - RT-34: Single locked interval settlement `_settle_elapsed_until_locked()` eliminates tool-pause /
           heartbeat interleaving double-billing (both exact RT-34 timelines + multi-thread stress test).
  - RT-35: Authoritative `cj_apple_transaction_states` table & irreversible `'revoked'` tombstone
           trigger on real PG17 — out-of-order Path A (revoked JWS first) and Path B (`refund_reversal`
           first) block late un-revoked purchase JWS for BOTH Voice Wallet and Trip Pass (net balance == 0).
  - JT Hard Constraint #1 (SKU-Agnostic): Hot-injected custom SKUs via `CJ_IAP_SKU_CATALOG_JSON` work
           end-to-end through x5c ES256 JWS -> PG17 without hardcoding legacy 5+1+2 tiers.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
import psycopg

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / 'scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api.app import create_app  # noqa: E402
from cj_api.call_lio_config import (  # noqa: E402
    SWITCH_CALL_LIO_ENABLED,
    VoiceWalletPort,
    compute_billable_wallet_seconds,
)
from cj_api.call_lio_gateway import (  # noqa: E402
    CallLioConcurrencyError,
    CallLioGateway,
    CallLioPersistenceRequiredError,
    CallLioStateError,
    DryRunEphemeralTokenMinter,
    EphemeralTokenMintError,
)
from cj_api.call_lio_routes import CallLioRuntimeService  # noqa: E402
from cj_api.call_lio_tools import CallLioToolBridge  # noqa: E402
from cj_api.commerce.api import CallerIdentity, CommerceServices  # noqa: E402
from cj_api.commerce.sku_catalog import (  # noqa: E402
    ENV_IAP_SKU_CATALOG_JSON,
    ProductCatalogRegistry,
)
from cj_api.commerce.trip_pass import (  # noqa: E402
    APPLE_STOREKIT_LEAF_OID,
    AppleIapVerificationError,
    ENV_APPLE_IAP_ALLOWED_ENVS,
    ENV_APPLE_IAP_BUNDLE_ID,
    ENV_APPLE_IAP_ROOT_CERT_PEM,
    InMemoryTripPassStore,
    PostgresTripPassStore,
    TripPassComplianceError,
    X5cAppleStoreKitJwsVerifier,
)
from cj_api.voice_lens_budget import (  # noqa: E402
    DEFAULT_VOICE_PRICING_REGION,
    QWEN_CN_BEIJING_ACTIVE_MICRO_CNY_PER_SECOND,
    QWEN_CN_BEIJING_ACTIVE_MICRO_USD_PER_SECOND,
    QWEN_CN_BEIJING_STANDBY_MICRO_CNY_PER_SECOND,
    QWEN_CN_BEIJING_STANDBY_MICRO_USD_PER_SECOND,
    QWEN_SG_LIVE_ACTIVE_MICRO_USD_PER_SECOND,
    QWEN_SG_LIVE_STANDBY_MICRO_USD_PER_SECOND,
    SWITCH_DASHSCOPE_REGION,
    PostgresVoiceDailySecondsStore,
    SqliteVoiceDailySecondsStore,
    VoiceLensBudgetConfig,
    VoiceLensBudgetGuard,
    compute_cn_beijing_realtime_token_micro_cny,
    compute_realtime_voice_micro_usd,
    get_realtime_voice_rate_card,
    resolve_voice_pricing_region,
)
from cj_api.voice_lens_config import PROVIDER_DASHSCOPE_CN, PROVIDER_DASHSCOPE_SG, PROVIDER_GEMINI_LIVE  # noqa: E402
from cj_api.voice_lens_key_pool import KeySlotConfig, ProviderKeyPool  # noqa: E402
from cj_api.voice_lens_routes import VoiceLensRuntimeService  # noqa: E402
from cj_api.voice_wallet import (  # noqa: E402
    InMemoryVoiceWalletService,
    PostgresVoiceWalletService,
    SWITCH_VOICE_WALLET_ENABLED,
    VoiceWalletCaller,
    VoiceWalletConflictError,
    VoiceWalletHttpServices,
)

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
ALICE = 'local:https://local.g2c.invalid:rt-wp13-alice-0001'
BOB = 'local:https://local.g2c.invalid:rt-wp13-bob-0002'
CAROL = 'local:https://local.g2c.invalid:rt-wp13-carol-0003'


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


def _make_x5c_signer(*, root_cn: str = 'Test Apple Root CA - WP13'):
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

    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, root_cn)])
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
    inter_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f'{root_cn} Intermediate')])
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
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f'{root_cn} Leaf')])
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
        .add_extension(
            x509.UnrecognizedExtension(x509.ObjectIdentifier(APPLE_STOREKIT_LEAF_OID), b'\x05\x00'),
            critical=False,
        )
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


def _make_pools(clock_fn=lambda: 1_000.0):
    sg_pool = ProviderKeyPool(
        provider=PROVIDER_DASHSCOPE_SG,
        pool_region='overseas',
        slots=[
            KeySlotConfig(
                alias='sg-primary',
                provider=PROVIDER_DASHSCOPE_SG,
                api_key='sk-sg-secret-primary-9999',
                pool_region='overseas',
                priority=1,
                region='ap-southeast-1',
            ),
        ],
        clock=clock_fn,
    )
    cn_pool = ProviderKeyPool(
        provider=PROVIDER_DASHSCOPE_CN,
        pool_region='cn_mainland',
        slots=[
            KeySlotConfig(
                alias='cn-bj-primary',
                provider=PROVIDER_DASHSCOPE_CN,
                api_key='sk-cn-secret-primary-7777',
                pool_region='cn_mainland',
                priority=1,
                region='cn-beijing',
            ),
        ],
        clock=clock_fn,
    )
    gem_pool = ProviderKeyPool(
        provider=PROVIDER_GEMINI_LIVE,
        pool_region='overseas',
        slots=[
            KeySlotConfig(
                alias='gem-primary',
                provider=PROVIDER_GEMINI_LIVE,
                api_key='AIza-secret-gemini-6666',
                pool_region='overseas',
                priority=1,
                region='global',
            ),
        ],
        clock=clock_fn,
    )
    return sg_pool, cn_pool, gem_pool


def _make_budget(
    *,
    daily_usd: int = 50,
    session_cap_micro: int = 180_000,
    mono_fn=None,
    daily_seconds_store=None,
) -> VoiceLensBudgetGuard:
    kwargs: dict = {}
    if mono_fn is not None:
        kwargs['mono_fn'] = mono_fn
    if daily_seconds_store is not None:
        kwargs['voice_seconds_store'] = daily_seconds_store
    return VoiceLensBudgetGuard(
        VoiceLensBudgetConfig(
            voice_daily_budget_micro_usd=daily_usd * 1_000_000,
            lens_daily_budget_micro_usd=10_000_000,
            gemini_daily_sublimit_micro_usd=int(daily_usd * 1_000_000 * 0.25),
            per_session_cap_micro_usd=session_cap_micro,
            ticket_rpm_limit=30,
        ),
        **kwargs,
    )


class TestRT29DualRegionPricingAndUpstreamPauseAck(unittest.TestCase):
    def test_dual_region_rate_cards_default_cn_beijing_and_ap_southeast_1_calibration(self) -> None:
        self.assertEqual(DEFAULT_VOICE_PRICING_REGION, 'cn-beijing')
        self.assertEqual(resolve_voice_pricing_region({}), 'cn-beijing')
        self.assertEqual(resolve_voice_pricing_region({SWITCH_DASHSCOPE_REGION: 'cn-beijing'}), 'cn-beijing')
        self.assertEqual(resolve_voice_pricing_region({SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'}), 'ap-southeast-1')

        cn_card = get_realtime_voice_rate_card(region='cn-beijing')
        self.assertEqual(cn_card.active_micro_cny_per_second, QWEN_CN_BEIJING_ACTIVE_MICRO_CNY_PER_SECOND)
        self.assertEqual(cn_card.standby_micro_cny_per_second, QWEN_CN_BEIJING_STANDBY_MICRO_CNY_PER_SECOND)
        self.assertEqual(cn_card.active_micro_usd_per_second, QWEN_CN_BEIJING_ACTIVE_MICRO_USD_PER_SECOND)
        self.assertEqual(cn_card.standby_micro_usd_per_second, QWEN_CN_BEIJING_STANDBY_MICRO_USD_PER_SECOND)
        # Published Beijing token pricing: ¥1.50/M text-in, ¥6.00/M audio-in, ¥4.50/M text-out, ¥12.00/M audio-out
        token_cny = compute_cn_beijing_realtime_token_micro_cny(
            text_input_tokens=1_000_000,
            audio_input_tokens=1_000_000,
            text_output_tokens=1_000_000,
            audio_output_tokens=1_000_000,
        )
        self.assertEqual(token_cny, 24_000_000)  # ¥24.00 total across 1M of each modality

        sg_card = get_realtime_voice_rate_card(region='ap-southeast-1')
        self.assertEqual(sg_card.active_micro_usd_per_second, 650)
        self.assertEqual(sg_card.standby_micro_usd_per_second, 325)
        self.assertEqual(QWEN_SG_LIVE_ACTIVE_MICRO_USD_PER_SECOND, 650)
        self.assertEqual(QWEN_SG_LIVE_STANDBY_MICRO_USD_PER_SECOND, 325)

        # Without upstream_paused_acked, standby seconds MUST bill at 100% active rate!
        self.assertEqual(
            compute_realtime_voice_micro_usd(
                active_seconds=10,
                standby_seconds=20,
                region='ap-southeast-1',
                upstream_paused_acked=False,
            ),
            30 * 650,
        )
        self.assertEqual(
            compute_realtime_voice_micro_usd(
                active_seconds=10,
                standby_seconds=20,
                region='ap-southeast-1',
                upstream_paused_acked=True,
            ),
            10 * 650 + 20 * 325,
        )

    def test_rt29_local_standby_without_upstream_ack_bills_full_rate_and_sg_cap_stops_at_276s(self) -> None:
        mono = [1_000.0]
        sg, cn, gem = _make_pools(clock_fn=lambda: mono[0])
        wallet = InMemoryVoiceWalletService()
        wallet.grant_trip_pass_minutes(
            account_id='acct_rt29',
            sku_id='pass_explorer_14d',
            entitlement_id='ent_rt29',
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            track1_cn_pool=cn,
            track2_gemini_pool=gem,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=180_000, mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'},
        )
        sid = gw.start_session(account_id='acct_rt29')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_rt29')

        # 30s silence WITHOUT upstream session.paused ACK -> enters STANDBY_HALF_PRICE state,
        # but billing_rate_multiplier MUST remain 1.0!
        mono[0] += 30.0
        hb30 = gw.process_heartbeat(session_id=sid, account_id='acct_rt29', event='silence')
        self.assertEqual(hb30['state'], 'STANDBY_HALF_PRICE')
        self.assertFalse(hb30['upstream_paused_acked'])
        self.assertEqual(hb30['billing_rate_multiplier'], 1.0)

        # Next 15s silence still WITHOUT upstream ACK -> MUST bill at 100% active rate (650/s, 0 standby)!
        mono[0] += 15.0
        hb45 = gw.process_heartbeat(session_id=sid, account_id='acct_rt29', event='silence')
        self.assertEqual(hb45['active_seconds'], 45)
        self.assertEqual(hb45['standby_seconds'], 0)
        self.assertEqual(hb45['micro_usd_cost'], 45 * 650)

        # Now upstream confirms `session.paused` ACK! Next 10s silence bills at 50% standby (325/s)!
        hb_ack = gw.process_heartbeat(session_id=sid, account_id='acct_rt29', event='upstream_session_paused')
        self.assertTrue(hb_ack['upstream_paused_acked'])
        self.assertEqual(hb_ack['billing_rate_multiplier'], 0.5)
        mono[0] += 10.0
        hb55 = gw.process_heartbeat(session_id=sid, account_id='acct_rt29', event='silence')
        self.assertEqual(hb55['active_seconds'], 45)
        self.assertEqual(hb55['standby_seconds'], 10)
        self.assertEqual(hb55['micro_usd_cost'], 45 * 650 + 10 * 325)

        # Upstream resumes -> multiplier back to 1.0
        hb_res = gw.process_heartbeat(session_id=sid, account_id='acct_rt29', event='upstream_session_resumed')
        self.assertFalse(hb_res['upstream_paused_acked'])
        self.assertEqual(hb_res['billing_rate_multiplier'], 1.0)
        gw.end_session(session_id=sid, account_id='acct_rt29')

        # SG 650/s with $0.18 cap (180_000): 275s -> 178_750 (ACTIVE); 276s -> 179_400 (< 1s cap room left -> ENDED!)
        sid2 = gw.start_session(account_id='acct_rt29', tier='paid')['data']['session_id']
        gw.confirm_media_ready(session_id=sid2, account_id='acct_rt29')
        for _ in range(4):
            mono[0] += 60.0
            hb = gw.process_heartbeat(session_id=sid2, account_id='acct_rt29', event='speech_active')
            self.assertEqual(hb['state'], 'ACTIVE')
        mono[0] += 35.0  # total 275s -> 178_750 micro-USD (still 1s room under 180_000!)
        hb275 = gw.process_heartbeat(session_id=sid2, account_id='acct_rt29', event='speech_active')
        self.assertEqual(hb275['state'], 'ACTIVE')
        self.assertEqual(hb275['micro_usd_cost'], 178_750)
        mono[0] += 5.0  # crosses 180_000 cap -> hard-capped at 179_400 (<= 180_000), ENDED!
        hb280 = gw.process_heartbeat(session_id=sid2, account_id='acct_rt29', event='speech_active')
        self.assertEqual(hb280['state'], 'ENDED')
        self.assertEqual(hb280['end_reason'], 'session_micro_usd_cap')
        self.assertEqual(hb280['micro_usd_cost'], 179_400)
        self.assertLessEqual(hb280['micro_usd_cost'], 180_000)


class TestRT09MediaReadyHardCapAndSupervisor(unittest.TestCase):
    def test_unconnected_awaiting_media_charges_zero_even_at_t1800(self) -> None:
        mono = [1_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = InMemoryVoiceWalletService()
        wallet.grant_trip_pass_minutes(
            account_id='acct_unconn',
            sku_id='pass_explorer_14d',
            entitlement_id='ent_unconn',
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        initial_bal = wallet.get_wallet('acct_unconn', now=NOW).total_seconds_remaining
        disconnects: list[tuple[str, str]] = []
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            on_upstream_disconnect=lambda sid, reason: disconnects.append((sid, reason)),
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'},
        )
        sid = gw.start_session(account_id='acct_unconn')['data']['session_id']
        # Heartbeat before media_ready rejected cleanly without starting billing!
        with self.assertRaises(CallLioStateError):
            gw.process_heartbeat(session_id=sid, account_id='acct_unconn', event='speech_active')

        # 1800s pass without media_ready -> /end charges ZERO seconds & $0!
        mono[0] += 1_800.0
        ended = gw.end_session(session_id=sid, account_id='acct_unconn')
        self.assertEqual(ended['active_seconds'], 0)
        self.assertEqual(ended['billable_wallet_seconds'], 0)
        self.assertEqual(ended['micro_usd_cost'], 0)
        self.assertEqual(wallet.get_wallet('acct_unconn', now=NOW).total_seconds_remaining, initial_bal)

        # Second unconnected call reaped by supervisor at t=600 -> also charges 0s & $0!
        sid2 = gw.start_session(account_id='acct_unconn')['data']['session_id']
        mono[0] += 600.0
        reaped = gw.reap_zombie_sessions()
        self.assertEqual(reaped, [sid2])
        self.assertEqual(wallet.get_wallet('acct_unconn', now=NOW).total_seconds_remaining, initial_bal)
        self.assertTrue(any(s == sid2 for s, _ in disconnects))

    def test_rt09_missing_heartbeat_at_t600_and_t1800_hard_capped_at_90s_and_never_retroactive_overcharge(self) -> None:
        mono = [2_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = InMemoryVoiceWalletService()
        wallet.grant_trip_pass_minutes(
            account_id='acct_cap90',
            sku_id='pass_guardian_14d',
            entitlement_id='ent_cap90',
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        initial_bal = wallet.get_wallet('acct_cap90', now=NOW).total_seconds_remaining
        disconnects: list[tuple[str, str]] = []
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=180_000, mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            zombie_heartbeat_timeout_seconds=90.0,
            on_upstream_disconnect=lambda sid, reason: disconnects.append((sid, reason)),
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'},
        )

        # Case 1: Dead client reaped at t=600 -> hard-capped at 90s ($0.0585), NEVER 600s ($0.36/$0.39)!
        sid1 = gw.start_session(account_id='acct_cap90')['data']['session_id']
        gw.confirm_media_ready(session_id=sid1, account_id='acct_cap90')
        mono[0] += 600.0
        reaped = gw.reap_zombie_sessions()
        self.assertEqual(reaped, [sid1])
        self.assertEqual(initial_bal - wallet.get_wallet('acct_cap90', now=NOW).total_seconds_remaining, 90)
        self.assertEqual(gw._sessions[sid1].micro_usd_cost, 90 * 650)
        self.assertEqual(gw._sessions[sid1].unbilled_overrun_seconds, 510)
        self.assertEqual(disconnects[-1], (sid1, 'zombie_heartbeat_timeout'))

        # Case 2: Client vanishes until t=1800 and sends /end -> STILL hard-capped at 90s, NEVER 1800s ($1.08/$1.17)!
        bal_before_2 = wallet.get_wallet('acct_cap90', now=NOW).total_seconds_remaining
        sid2 = gw.start_session(account_id='acct_cap90')['data']['session_id']
        gw.confirm_media_ready(session_id=sid2, account_id='acct_cap90')
        mono[0] += 1_800.0
        ended2 = gw.end_session(session_id=sid2, account_id='acct_cap90')
        self.assertEqual(ended2['billable_wallet_seconds'], 90)
        self.assertEqual(ended2['micro_usd_cost'], 90 * 650)
        self.assertLessEqual(ended2['micro_usd_cost'], 180_000)
        self.assertEqual(bal_before_2 - wallet.get_wallet('acct_cap90', now=NOW).total_seconds_remaining, 90)

    def test_rt09_background_supervisor_thread_proactively_reaps_without_requests(self) -> None:
        now_box = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: now_box[0])
        wallet = InMemoryVoiceWalletService()
        wallet.ensure_free_trial('acct_sup', now=NOW)
        disconnect_evt = threading.Event()
        disconnected: list[tuple[str, str]] = []

        def on_disc(sid: str, reason: str) -> None:
            disconnected.append((sid, reason))
            disconnect_evt.set()

        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(mono_fn=lambda: now_box[0]),
            wallet_port=wallet,
            mono_clock=lambda: now_box[0],
            utc_clock=lambda: NOW,
            zombie_heartbeat_timeout_seconds=30.0,
            supervisor_poll_interval_seconds=0.05,
            on_upstream_disconnect=on_disc,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        gw.start_supervisor()
        try:
            sid = gw.start_session(account_id='acct_sup')['data']['session_id']
            gw.confirm_media_ready(session_id=sid, account_id='acct_sup')
            now_box[0] += 35.0  # past 30s zombie timeout without any HTTP request!
            self.assertTrue(disconnect_evt.wait(timeout=2.0), 'supervisor failed to proactively reap zombie session')
            # Wait briefly for supervisor's post-callback finalize/lease-release to complete
            gw.stop_supervisor()
            self.assertEqual(disconnected[0][0], sid)
            self.assertEqual(gw._sessions[sid].state, 'ENDED')
            self.assertEqual(gw._sessions[sid].billable_wallet_seconds, 30)
            self.assertEqual(sg.health_snapshot()[0]['active_streams'], 0)
        finally:
            gw.stop_supervisor()
            self.assertFalse(gw.supervisor.is_running)


class TestRT34SingleLockedSettlementNoDoubleBilling(unittest.TestCase):
    def test_rt34_exact_redteam_interleaving_timelines_zero_double_billing(self) -> None:
        # Timeline A: t=0 media_ready; [10, 15] tool call; t=12 heartbeat arrives mid-tool; t=20 /end.
        # Expected: active=15s ([0,10] + [15,20]), paused=5s ([10,15]), sum == 20s (NEVER 18s active!).
        mono = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = InMemoryVoiceWalletService()
        wallet.ensure_free_trial('acct_rt34_a', now=NOW)
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            tool_bridge=CallLioToolBridge(),
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid_a = gw.start_session(account_id='acct_rt34_a')['data']['session_id']
        gw.confirm_media_ready(session_id=sid_a, account_id='acct_rt34_a')

        mono[0] = 110.0  # t=10s: tool starts
        orig_dispatch = gw.tools.dispatch

        def interleaved_dispatch(**kwargs):
            # Inside tool execution: clock advances to t=12 and a concurrent heartbeat arrives!
            mono[0] = 112.0
            hb_mid = gw.process_heartbeat(session_id=sid_a, account_id='acct_rt34_a', event='speech_active')
            self.assertEqual(hb_mid['state'], 'PAUSED_TOOL_WAIT')
            self.assertEqual(hb_mid['active_seconds'], 10)
            self.assertEqual(hb_mid['paused_seconds'], 2)
            # Tool finishes at t=15
            mono[0] = 115.0
            return orig_dispatch(**kwargs)

        gw.tools.dispatch = interleaved_dispatch  # type: ignore[method-assign]
        gw.execute_tool_call(
            session_id=sid_a,
            account_id='acct_rt34_a',
            tool_name='lookup_booking_rule_49',
            arguments={'attraction': 'Palace Museum'},
        )
        gw.tools.dispatch = orig_dispatch  # type: ignore[method-assign]

        mono[0] = 120.0  # t=20s: end
        end_a = gw.end_session(session_id=sid_a, account_id='acct_rt34_a')
        self.assertEqual(end_a['active_seconds'], 15)
        self.assertEqual(end_a['paused_seconds'], 5)
        self.assertEqual(end_a['active_seconds'] + end_a['standby_seconds'] + end_a['paused_seconds'], 20)

        # Timeline B: t=10 hb + [10, 15] tool + t=12 hb + t=16 end -> active=11s, paused=5s, sum == 16s!
        mono[0] = 200.0
        sid_b = gw.start_session(account_id='acct_rt34_a')['data']['session_id']
        gw.confirm_media_ready(session_id=sid_b, account_id='acct_rt34_a')
        mono[0] = 210.0
        gw.process_heartbeat(session_id=sid_b, account_id='acct_rt34_a', event='speech_active')

        def interleaved_dispatch_b(**kwargs):
            mono[0] = 212.0
            gw.process_heartbeat(session_id=sid_b, account_id='acct_rt34_a', event='speech_active')
            mono[0] = 215.0
            return orig_dispatch(**kwargs)

        gw.tools.dispatch = interleaved_dispatch_b  # type: ignore[method-assign]
        gw.execute_tool_call(
            session_id=sid_b,
            account_id='acct_rt34_a',
            tool_name='lookup_booking_rule_49',
            arguments={'attraction': 'Palace Museum'},
        )
        gw.tools.dispatch = orig_dispatch  # type: ignore[method-assign]

        mono[0] = 216.0
        end_b = gw.end_session(session_id=sid_b, account_id='acct_rt34_a')
        self.assertEqual(end_b['active_seconds'], 11)
        self.assertEqual(end_b['paused_seconds'], 5)
        self.assertEqual(end_b['active_seconds'] + end_b['standby_seconds'] + end_b['paused_seconds'], 16)

    def test_rt34_multithreaded_concurrent_heartbeats_and_tool_calls_never_exceed_wall_clock(self) -> None:
        sg, _, _ = _make_pools()
        wallet = InMemoryVoiceWalletService()
        wallet.grant_trip_pass_minutes(
            account_id='acct_stress',
            sku_id='pass_explorer_14d',
            entitlement_id='ent_stress',
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(),
            wallet_port=wallet,
            tool_bridge=CallLioToolBridge(),
            utc_clock=lambda: NOW,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_stress')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_stress')
        t0 = gw._sessions[sid].media_ready_at_mono
        assert t0 is not None

        errors: list[Exception] = []
        stop = threading.Event()

        def hb_worker():
            while not stop.is_set():
                try:
                    gw.process_heartbeat(session_id=sid, account_id='acct_stress', event='speech_active')
                except Exception as exc:
                    errors.append(exc)
                time.sleep(0.005)

        def tool_worker():
            for _ in range(8):
                try:
                    gw.execute_tool_call(
                        session_id=sid,
                        account_id='acct_stress',
                        tool_name='lookup_booking_rule_49',
                        arguments={'attraction': 'Palace Museum'},
                    )
                except Exception as exc:
                    errors.append(exc)
                time.sleep(0.01)
            stop.set()

        t_hb = threading.Thread(target=hb_worker)
        t_tool = threading.Thread(target=tool_worker)
        t_hb.start()
        t_tool.start()
        t_tool.join(timeout=5.0)
        stop.set()
        t_hb.join(timeout=5.0)

        self.assertEqual(errors, [])
        ended = gw.end_session(session_id=sid, account_id='acct_stress')
        sess = gw._sessions[sid]
        wall = sess.last_tick_mono - t0
        accounted = float(sess.active_seconds_dec + sess.standby_seconds_dec + sess.paused_seconds_dec)
        self.assertAlmostEqual(accounted, wall, delta=0.01)
        self.assertLessEqual(accounted, wall + 0.005)
        self.assertLessEqual(ended['billable_wallet_seconds'], int(wall) + 1)


class TestRT10MainAppMountAndX5cStoreKitJws(unittest.TestCase):
    def test_main_app_mounts_commerce_and_voice_wallet_routes_with_single_contract_and_real_x5c_jws(self) -> None:
        root_pem, sign_jws = _make_x5c_signer(root_cn='Test Apple Root CA - MainApp')
        rogue_pem, sign_rogue = _make_x5c_signer(root_cn='Rogue Attacker Root CA')
        _ = rogue_pem

        # Default create_app() MUST mount routes (zero 404!) and fail closed (401/503)
        dummy_jws = f'{"a" * 24}.{"b" * 24}.{"c" * 24}'
        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            default_app = create_app()
            default_client = TestClient(default_app)
            r_tp_default = default_client.post(
                '/v1/commerce/trip-pass/apple-iap/sync',
                json={'signed_transaction_info': dummy_jws},
            )
            self.assertNotEqual(r_tp_default.status_code, 404)
            self.assertIn(r_tp_default.status_code, (401, 503))

            r_vw_default = default_client.post(
                '/v1/voice/wallet/apple-iap/sync',
                json={'signed_transaction_info': dummy_jws},
            )
            self.assertNotEqual(r_vw_default.status_code, 404)
            self.assertIn(r_vw_default.status_code, (401, 503))

        # Configured main app with real x5c ES256 verifier + custom SKU-agnostic `product_id -> entitlement_spec` catalog!
        custom_catalog_json = json.dumps({
            'g2c.voice.pack.flex45m': {
                'kind': 'voice_topup',
                'sku_id': 'iap_topup_flex45m',
                'minutes': 45,
                'price_usd_minor': 699,
                'name_en': 'Voice Pack Flex 45 (+45 min)',
                'name_zh': '灵活语音加购包 45 分钟',
            },
            'space.go2china.app.pass.flex10d': {
                'kind': 'trip_pass',
                'sku_id': 'flex_10d',
                'duration_days': 10,
                'voice_minutes_included': 90,
                'price_usd_minor': 2499,
                'seat_count': 1,
                'billing_kind': 'non_renewing',
                'name_en': 'Flex 10-Day Pass',
                'name_zh': '10天灵活畅行卡',
            },
        })
        env = {
            'CJ_ENV': 'local',
            'CJ_COMMERCE_ENABLED': 'on',
            'CJ_COMMERCE_TRIP_PASS_ENABLED': 'on',
            SWITCH_VOICE_WALLET_ENABLED: 'on',
            ENV_IAP_SKU_CATALOG_JSON: custom_catalog_json,
        }
        catalog = ProductCatalogRegistry.from_env(env)
        wallet = InMemoryVoiceWalletService(catalog=catalog)
        trip_store = InMemoryTripPassStore(catalog=catalog)

        tp_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=catalog.trip_pass_product_ids,
        )
        vw_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=catalog.voice_topup_product_ids,
        )

        def _verify_caller(req):
            if req.headers.get('authorization') == 'Bearer alice':
                return CallerIdentity(user_id=ALICE)
            from fastapi import HTTPException
            raise HTTPException(status_code=401, detail='unauthorized')

        commerce_services = CommerceServices(
            env_provider=lambda: env,
            auth_verifier=_verify_caller,
            trip_pass_store=trip_store,
            voice_wallet_service=wallet,
            sku_catalog=catalog,
            apple_jws_verifier=tp_verifier,
            clock=lambda: NOW,
        )

        def _verify_wallet_caller(req):
            if req.headers.get('authorization') == 'Bearer alice':
                return VoiceWalletCaller(account_id=ALICE)
            from fastapi import HTTPException
            raise HTTPException(status_code=401, detail='unauthorized')

        voice_http = VoiceWalletHttpServices(
            wallet=wallet,
            env_provider=lambda: env,
            auth_verifier=_verify_wallet_caller,
            apple_jws_verifier=vw_verifier,
            catalog=catalog,
            clock=lambda: NOW,
        )

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_commerce_services=commerce_services, _voice_wallet_services=voice_http)
            client = TestClient(app)

            # 1. Extra fields strictly rejected with 422 (extra="forbid" single-contract enforcement!)
            valid_voice_jws = sign_jws({
                'transactionId': '9900001001',
                'originalTransactionId': '9900001001',
                'bundleId': 'space.go2china.app',
                'productId': 'g2c.voice.pack.flex45m',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            r_extra = client.post(
                '/v1/voice/wallet/apple-iap/sync',
                headers={'Authorization': 'Bearer alice'},
                json={
                    'signed_transaction_info': valid_voice_jws,
                    'transaction_id': '9900001001',
                    'product_id': 'g2c.voice.pack.flex45m',
                },
            )
            self.assertEqual(r_extra.status_code, 422)

            # 2. Single-contract valid ES256 x5c JWS for hot-injected custom SKU -> 200 acknowledged & delivered!
            r_ok = client.post(
                '/v1/voice/wallet/apple-iap/sync',
                headers={'Authorization': 'Bearer alice'},
                json={'signed_transaction_info': valid_voice_jws},
            )
            self.assertEqual(r_ok.status_code, 200)
            body_ok = r_ok.json()
            self.assertTrue(body_ok['acknowledged'])
            self.assertTrue(body_ok['delivered'])
            self.assertEqual(body_ok['wallet']['topup_seconds_remaining'], 45 * 60)
            self.assertIsNone(body_ok['wallet']['topup_expires_at'])  # RT-11: never expires!

            # 3. Valid custom Trip Pass SKU via main app -> activates pass + grants 90m voice minutes!
            valid_tp_jws = sign_jws({
                'transactionId': '9900002001',
                'originalTransactionId': '9900002001',
                'bundleId': 'space.go2china.app',
                'productId': 'space.go2china.app.pass.flex10d',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
                'expiresDate': int((NOW + timedelta(days=10)).timestamp() * 1000),
            })
            r_tp_ok = client.post(
                '/v1/commerce/trip-pass/apple-iap/sync',
                headers={'Authorization': 'Bearer alice'},
                json={'signed_transaction_info': valid_tp_jws},
            )
            self.assertEqual(r_tp_ok.status_code, 200)
            tp_body = r_tp_ok.json()
            self.assertTrue(tp_body['acknowledged'])
            self.assertTrue(tp_body['delivered'])
            self.assertEqual(tp_body['entitlement']['sku_id'], 'flex_10d')
            self.assertEqual(wallet.get_wallet(ALICE, now=NOW).pass_seconds_remaining, 90 * 60)

            # 4. Adversarial JWS rejections: tampered payload, rogue root CA, wrong bundleId, wrong env, alg:none, plaintext JSON
            parts = valid_voice_jws.split('.')
            tampered_payload = _b64url(json.dumps({
                'transactionId': '9900009999',
                'originalTransactionId': '9900009999',
                'bundleId': 'space.go2china.app',
                'productId': 'g2c.voice.pack.flex45m',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
            }).encode())
            tampered_jws = f'{parts[0]}.{tampered_payload}.{parts[2]}'

            rogue_jws = sign_rogue({
                'transactionId': '9900001002',
                'originalTransactionId': '9900001002',
                'bundleId': 'space.go2china.app',
                'productId': 'g2c.voice.pack.flex45m',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            wrong_bundle_jws = sign_jws({
                'transactionId': '9900001003',
                'originalTransactionId': '9900001003',
                'bundleId': 'com.evil.clone',
                'productId': 'g2c.voice.pack.flex45m',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            wrong_env_jws = sign_jws({
                'transactionId': '9900001004',
                'originalTransactionId': '9900001004',
                'bundleId': 'space.go2china.app',
                'productId': 'g2c.voice.pack.flex45m',
                'environment': 'Xcode',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            alg_none_jws = (
                f'{_b64url(json.dumps({"alg": "none"}).encode())}.'
                f'{tampered_payload}.'
            )
            plaintext_json = json.dumps({'transactionId': '9900001005', 'productId': 'g2c.voice.pack.flex45m'})

            for label, bad_jws in (
                ('tampered', tampered_jws),
                ('rogue_root', rogue_jws),
                ('wrong_bundle', wrong_bundle_jws),
                ('wrong_env', wrong_env_jws),
                ('alg_none', alg_none_jws),
                ('plaintext_json', plaintext_json),
            ):
                r_bad = client.post(
                    '/v1/voice/wallet/apple-iap/sync',
                    headers={'Authorization': 'Bearer alice'},
                    json={'signed_transaction_info': bad_jws},
                )
                self.assertEqual(r_bad.status_code, 400, f'Expected 400 for {label}, got {r_bad.status_code}')


class TestRT33SqliteDailySecondsAndMultiWorkerGuard(unittest.TestCase):
    def test_sqlite_daily_seconds_shared_across_instances_and_multiworker_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'daily_usage.sqlite3'
            store_a = SqliteVoiceDailySecondsStore(db_path)
            store_b = SqliteVoiceDailySecondsStore(db_path)
            self.assertTrue(store_a.is_persistent)
            day = NOW.strftime('%Y-%m-%d')
            # P2-6: exact parameter order (day_key, scope_key, seconds)
            self.assertEqual(store_a.add_seconds(day, 'scope_1', 45), 45)
            self.assertEqual(store_b.get_seconds(day, 'scope_1'), 45)
            self.assertEqual(store_b.add_seconds(day, 'scope_1', 30), 75)
            self.assertEqual(store_a.get_seconds(day, 'scope_1'), 75)

        # Multi-worker (CJ_API_PROCESSES=2) with in-memory wallet MUST fail closed with 503!
        sg, _, _ = _make_pools()
        env = {SWITCH_CALL_LIO_ENABLED: 'on', 'CJ_API_PROCESSES': '2'}
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(),
            wallet_port=InMemoryVoiceWalletService(),
            env=env,
        )
        with self.assertRaises(CallLioPersistenceRequiredError):
            gw.start_session(account_id='acct_mw')

        # Also via FastAPI route -> HTTP 503!
        def auth_resolver(request):
            return ('acct_mw', 'paid') if request.headers.get('authorization') == 'Bearer u1' else None

        vl_service = VoiceLensRuntimeService.default_fail_closed(env=env)
        vl_service.auth_resolver = auth_resolver
        vl_service.call_lio_service = CallLioRuntimeService(gateway=gw, env=env, auth_resolver=auth_resolver)
        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_voice_lens_service=vl_service)
            client = TestClient(app)
            r = client.post('/v1/call-lio/session/start', headers={'Authorization': 'Bearer u1'}, json={})
            self.assertEqual(r.status_code, 503)


@unittest.skipIf(_pg17_bindir() is None, 'PostgreSQL 17 binary not installed locally')
class TestWP13WP14RealPG17Integration(unittest.TestCase):
    """End-to-end real PostgreSQL 17 tests for RT-08, RT-11, RT-33, RT-35, and SKU-Agnostic."""

    _tmpdir_cm = None
    _cluster_cm = None
    _config: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        pg_bin = _pg17_bindir()
        assert pg_bin is not None
        cls._tmpdir_cm = tempfile.TemporaryDirectory(prefix='cj-rt-wp13-14-')
        tmpdir = cls._tmpdir_cm.__enter__()
        cls._cluster_cm = pg_suites.cluster(
            'rt_wp13_14',
            port=55949,
            role='cj_rt_wp13_owner',
            socket=f'{tmpdir}/s',
            root=f'{tmpdir}/c',
            pg=pg_bin,
        )
        cls._config = cls._cluster_cm.__enter__()
        migrations = migrate.load()
        latest = migrations[-1]['version']
        with psycopg.connect(**cls._config, autocommit=True) as conn:
            migrate.up(conn, migrations, latest)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._cluster_cm is not None:
            cls._cluster_cm.__exit__(None, None, None)
        if cls._tmpdir_cm is not None:
            cls._tmpdir_cm.__exit__(None, None, None)

    @classmethod
    def _connect_scoped(cls, scope: str):
        conn = psycopg.connect(**dict(cls._config, user='cj_m1_runtime'))
        conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
        return conn

    def test_rt08_rt33_pg17_direct_wallet_paid_single_active_and_cross_worker_hydration(self) -> None:
        mono = [1_000.0]
        wallet = PostgresVoiceWalletService(connect_scoped=self._connect_scoped)
        self.assertIsInstance(wallet, VoiceWalletPort)
        daily_store = PostgresVoiceDailySecondsStore(connect_scoped=self._connect_scoped)
        self.assertTrue(daily_store.is_persistent)

        # Grant paid minutes + free trial to ALICE on PG17
        wallet.ensure_free_trial(ALICE, now=NOW)
        wallet.grant_trip_pass_minutes(
            account_id=ALICE,
            sku_id='pass_explorer_14d',
            entitlement_id='tp_' + ('a' * 32),
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        start_total = wallet.get_wallet(ALICE, now=NOW).total_seconds_remaining

        # Two separate API worker processes (gw_a and gw_b) sharing PG17!
        sg_a, cn_a, gem_a = _make_pools(clock_fn=lambda: mono[0])
        sg_b, cn_b, gem_b = _make_pools(clock_fn=lambda: mono[0])
        env = {SWITCH_CALL_LIO_ENABLED: 'on', 'CJ_API_PROCESSES': '4', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'}

        gw_a = CallLioGateway(
            track1_overseas_pool=sg_a,
            track1_cn_pool=cn_a,
            track2_gemini_pool=gem_a,
            budget_guard=_make_budget(mono_fn=lambda: mono[0], daily_seconds_store=daily_store),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            env=env,
        )
        gw_b = CallLioGateway(
            track1_overseas_pool=sg_b,
            track1_cn_pool=cn_b,
            track2_gemini_pool=gem_b,
            budget_guard=_make_budget(mono_fn=lambda: mono[0], daily_seconds_store=daily_store),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            env=env,
        )

        # 1. Worker A starts session for PAID user ALICE -> PG-generated `vs_*` session ID!
        started = gw_a.start_session(account_id=ALICE, locale='en')
        self.assertTrue(started['ok'])
        sid = started['data']['session_id']
        self.assertTrue(sid.startswith('vs_'))

        # 2. RT-33: Worker B attempts concurrent 2nd call for the SAME paid user ALICE -> BLOCKED by PG17 unique index!
        with self.assertRaises(CallLioConcurrencyError):
            gw_b.start_session(account_id=ALICE, locale='en')

        # 3. RT-33: Worker B (which never saw start_session!) hydrates session from PG17 -> zero 404!
        ready_b = gw_b.confirm_media_ready(session_id=sid, account_id=ALICE)
        self.assertTrue(ready_b['media_ready'])
        self.assertEqual(ready_b['state'], 'ACTIVE')

        # 4. RT-08: Odd standby seconds (active=30, standby=1 -> 30s; active=30, standby=3 -> 31s) exact parity!
        mono[0] += 30.0
        gw_b.process_heartbeat(session_id=sid, account_id=ALICE, event='silence', upstream_paused_ack=True)
        mono[0] += 3.0
        hb_standby = gw_b.process_heartbeat(session_id=sid, account_id=ALICE, event='silence')
        self.assertEqual(hb_standby['active_seconds'], 30)
        self.assertEqual(hb_standby['standby_seconds'], 3)
        self.assertEqual(hb_standby['billable_wallet_seconds'], 31)
        self.assertEqual(compute_billable_wallet_seconds(active_seconds=30, standby_seconds=3), 31)

        ended = gw_b.end_session(session_id=sid, account_id=ALICE)
        self.assertEqual(ended['billable_wallet_seconds'], 31)
        self.assertEqual(ended['wallet_settlement']['debited_seconds'], 31)
        self.assertEqual(start_total - wallet.get_wallet(ALICE, now=NOW).total_seconds_remaining, 31)
        # Idempotent replay on Worker A -> zero double-debit!
        replay = gw_a.end_session(session_id=sid, account_id=ALICE)
        self.assertTrue(replay['wallet_settlement']['idempotent_replay'])
        self.assertEqual(start_total - wallet.get_wallet(ALICE, now=NOW).total_seconds_remaining, 31)
        # Daily seconds persisted in PG17 and visible across workers!
        self.assertEqual(gw_a.budget.get_voice_seconds_used(ALICE), 31)

        # 5. RT-08: Failed upstream mint releases PG17 active session lease (0s debited), allowing immediate retry!
        def fail_once(**kwargs):
            raise EphemeralTokenMintError('TransientUpstreamFailure', http_status=503)

        orig_qwen = gw_a._qwen_minter
        gw_a._qwen_minter = fail_once
        gw_a._gemini_minter = fail_once
        failed_res = gw_a.start_session(account_id=ALICE, locale='en')
        self.assertFalse(failed_res['ok'])
        gw_a._qwen_minter = orig_qwen
        gw_a._gemini_minter = DryRunEphemeralTokenMinter().mint_gemini
        retry_res = gw_b.start_session(account_id=ALICE, locale='en')
        self.assertTrue(retry_res['ok'])
        gw_b.end_session(session_id=retry_res['data']['session_id'], account_id=ALICE)

    def test_rt11_pg17_never_expiring_iap_topup_day_366_and_day_1000_and_custom_sku(self) -> None:
        root_pem, sign_jws = _make_x5c_signer(root_cn='Test Apple Root CA - RT11')
        custom_catalog = ProductCatalogRegistry.from_env({
            ENV_IAP_SKU_CATALOG_JSON: json.dumps({
                'g2c.voice.pack.custom60m': {
                    'kind': 'voice_topup',
                    'sku_id': 'iap_topup_custom60m',
                    'minutes': 60,
                    'price_usd_minor': 899,
                    'name_en': 'Voice Pack 60 (+60 min)',
                    'name_zh': '语音加购包 60 分钟',
                },
            }),
        })
        wallet = PostgresVoiceWalletService(connect_scoped=self._connect_scoped, catalog=custom_catalog)
        verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=custom_catalog.voice_topup_product_ids,
        )

        # Grant expirable free trial + expirable 7d trip pass + never-expiring custom 60m IAP top-up
        wallet.ensure_free_trial(BOB, now=NOW)
        wallet.grant_trip_pass_minutes(
            account_id=BOB,
            sku_id='pass_sprint_7d',
            entitlement_id='tp_' + ('b' * 32),
            expires_at=NOW + timedelta(days=7),
            now=NOW,
        )
        jws = sign_jws({
            'transactionId': '7700001001',
            'originalTransactionId': '7700001001',
            'bundleId': 'space.go2china.app',
            'productId': 'g2c.voice.pack.custom60m',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        vtx = verifier.verify_signed_transaction(jws, now=NOW)
        snap0, _, created = wallet.credit_apple_topup_from_verified_jws(account_id=BOB, verified_tx=vtx, now=NOW)
        self.assertTrue(created)
        self.assertIsNone(snap0.topup_expires_at)
        self.assertEqual(snap0.topup_seconds_remaining, 3_600)

        # Day 366 and Day 1000: trip_pass expired, but IAP top-up is 100% intact!
        day366 = NOW + timedelta(days=366)
        day1000 = NOW + timedelta(days=1_000)
        snap366 = wallet.get_wallet(BOB, now=day366)
        self.assertEqual(snap366.pass_seconds_remaining, 0)
        self.assertEqual(snap366.topup_seconds_remaining, 3_600)
        self.assertIsNone(snap366.topup_expires_at)

        snap1000 = wallet.get_wallet(BOB, now=day1000)
        self.assertEqual(snap1000.topup_seconds_remaining, 3_600)

        # Verify deduction priority: consumes free_trial first, then never-expiring topup on Day 1000!
        auth = wallet.authorize_call_session(BOB, track='track1_qwen', auto_grant_free_trial=False, now=day1000)
        self.assertTrue(auth.allowed)
        assert auth.session_id is not None
        debit = wallet.debit_call_usage(
            account_id=BOB,
            session_id=auth.session_id,
            idempotency_key=f'rt11_day1000:{auth.session_id}',
            active_seconds=360,
            standby_seconds=0,
            micro_usd_cost=360 * 143,
            track='track1_qwen',
            end_reason='user_hangup',
            finalize_session=True,
            now=day1000,
        )
        self.assertEqual(debit.free_debited, 300)
        self.assertEqual(debit.pass_debited, 0)
        self.assertEqual(debit.topup_debited, 60)
        self.assertEqual(debit.wallet.topup_seconds_remaining, 3_540)

    def test_rt35_pg17_out_of_order_refund_tombstones_for_voice_wallet_and_trip_pass(self) -> None:
        root_pem, sign_jws = _make_x5c_signer(root_cn='Test Apple Root CA - RT35')
        wallet = PostgresVoiceWalletService(connect_scoped=self._connect_scoped)
        trip_store = PostgresTripPassStore(connect_scoped=self._connect_scoped)
        vw_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=wallet._catalog.voice_topup_product_ids,
        )
        tp_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=trip_store._catalog.trip_pass_product_ids,
        )

        # ---- Voice Wallet Path A: revoked JWS arrives BEFORE un-revoked purchase JWS ----
        tx_a = '8800001001'
        revoked_jws_a = sign_jws({
            'transactionId': tx_a,
            'originalTransactionId': tx_a,
            'bundleId': 'space.go2china.app',
            'productId': 'g2c.voice.pack.30m',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
            'revocationDate': int((NOW + timedelta(minutes=1)).timestamp() * 1000),
        })
        late_purchase_jws_a = sign_jws({
            'transactionId': tx_a,
            'originalTransactionId': tx_a,
            'bundleId': 'space.go2china.app',
            'productId': 'g2c.voice.pack.30m',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        snap_a1, entry_a1, created_a1 = wallet.credit_apple_topup_from_verified_jws(
            account_id=CAROL,
            verified_tx=vw_verifier.verify_signed_transaction(revoked_jws_a, now=NOW),
            now=NOW,
        )
        self.assertTrue(created_a1)
        assert entry_a1 is not None
        self.assertEqual(entry_a1.source_type, 'refund_reversal')
        self.assertEqual(entry_a1.seconds_delta, 0)
        self.assertEqual(snap_a1.topup_seconds_remaining, 0)
        self.assertTrue(
            wallet.is_apple_transaction_tombstoned(
                tx_a, environment='Sandbox', bundle_id='space.go2china.app', account_id=CAROL
            )
        )

        # Late un-revoked purchase JWS arrives -> MUST be blocked by tombstone, net balance == 0!
        snap_a2, _, created_a2 = wallet.credit_apple_topup_from_verified_jws(
            account_id=CAROL,
            verified_tx=vw_verifier.verify_signed_transaction(late_purchase_jws_a, now=NOW + timedelta(minutes=5)),
            now=NOW + timedelta(minutes=5),
        )
        self.assertFalse(created_a2)
        self.assertEqual(snap_a2.topup_seconds_remaining, 0)

        # ---- Voice Wallet Path B: Apple Server Notification refund arrives BEFORE purchase JWS ----
        tx_b = '8800001002'
        snap_b1, _, created_b1 = wallet.process_apple_refund_reversal(
            account_id=CAROL,
            apple_transaction_id=tx_b,
            environment='Sandbox',
            bundle_id='space.go2china.app',
            now=NOW,
        )
        self.assertEqual(snap_b1.topup_seconds_remaining, 0)
        self.assertTrue(
            wallet.is_apple_transaction_tombstoned(
                tx_b, environment='Sandbox', bundle_id='space.go2china.app', account_id=CAROL
            )
        )
        late_purchase_jws_b = sign_jws({
            'transactionId': tx_b,
            'originalTransactionId': tx_b,
            'bundleId': 'space.go2china.app',
            'productId': 'g2c.voice.pack.120m',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        snap_b2, _, created_b2 = wallet.credit_apple_topup_from_verified_jws(
            account_id=CAROL,
            verified_tx=vw_verifier.verify_signed_transaction(late_purchase_jws_b, now=NOW + timedelta(minutes=10)),
            now=NOW + timedelta(minutes=10),
        )
        self.assertFalse(created_b2)
        self.assertEqual(snap_b2.topup_seconds_remaining, 0)

        # ---- Trip Pass Path A: revoked Trip Pass JWS arrives BEFORE un-revoked purchase JWS ----
        tx_tp = '8800002001'
        revoked_tp_jws = sign_jws({
            'transactionId': tx_tp,
            'originalTransactionId': tx_tp,
            'bundleId': 'space.go2china.app',
            'productId': 'space.go2china.app.pass.explorer14d',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
            'expiresDate': int((NOW + timedelta(days=14)).timestamp() * 1000),
            'revocationDate': int((NOW + timedelta(minutes=1)).timestamp() * 1000),
        })
        late_tp_jws = sign_jws({
            'transactionId': tx_tp,
            'originalTransactionId': tx_tp,
            'bundleId': 'space.go2china.app',
            'productId': 'space.go2china.app.pass.explorer14d',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
            'expiresDate': int((NOW + timedelta(days=14)).timestamp() * 1000),
        })
        ent1, _ = trip_store.activate_from_verified_apple_jws(
            user_id=CAROL,
            verified_tx=tp_verifier.verify_signed_transaction(revoked_tp_jws, now=NOW),
        )
        self.assertIsNotNone(ent1.revoked_at)
        self.assertFalse(ent1.is_active(NOW))

        ent2, created_tp2 = trip_store.activate_from_verified_apple_jws(
            user_id=CAROL,
            verified_tx=tp_verifier.verify_signed_transaction(late_tp_jws, now=NOW + timedelta(minutes=5)),
        )
        self.assertFalse(created_tp2)
        self.assertIsNotNone(ent2.revoked_at)
        self.assertFalse(ent2.is_active(NOW + timedelta(minutes=5)))

        # ---- PG17 Irreversibility Trigger Check: cannot revert 'revoked' back to 'granted'! ----
        with psycopg.connect(**self._config) as conn:
            with conn.cursor() as cur:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        "UPDATE public.cj_apple_transaction_states SET state = 'granted' "
                        "WHERE environment = 'Sandbox' AND bundle_id = 'space.go2china.app' "
                        "AND apple_transaction_id = %s",
                        (tx_a,),
                    )
            conn.rollback()

    def test_p0_1_p0_2_pg17_cross_account_tombstone_blocks_resurrection_voice_and_trip_pass(self) -> None:
        """[Review-PR3801 P0-1 & P0-2] Real PG17 cross-account tombstone & same-tx TOCTOU defense."""
        root_pem, sign_jws = _make_x5c_signer(root_cn='Test Apple Root CA - CrossAcct')
        wallet = PostgresVoiceWalletService(connect_scoped=self._connect_scoped)
        trip_store = PostgresTripPassStore(connect_scoped=self._connect_scoped)
        vw_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=wallet._catalog.voice_topup_product_ids,
        )
        tp_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=trip_store._catalog.trip_pass_product_ids,
        )

        # ---- P0-1: Voice Wallet cross-account (Account A refunds first -> Account B submits purchase JWS) ----
        tx_vw = '9100001001'
        wallet.process_apple_refund_reversal(
            account_id=ALICE,
            apple_transaction_id=tx_vw,
            environment='Sandbox',
            bundle_id='space.go2china.app',
            now=NOW,
        )
        bob_bal_before = wallet.get_wallet(BOB, now=NOW).topup_seconds_remaining
        bob_purchase_jws = sign_jws({
            'transactionId': tx_vw,
            'originalTransactionId': tx_vw,
            'bundleId': 'space.go2china.app',
            'productId': 'g2c.voice.pack.30m',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        with self.assertRaises(VoiceWalletConflictError):
            wallet.credit_apple_topup_from_verified_jws(
                account_id=BOB,
                verified_tx=vw_verifier.verify_signed_transaction(bob_purchase_jws, now=NOW + timedelta(minutes=2)),
                now=NOW + timedelta(minutes=2),
            )
        # Bob MUST receive 0 seconds (zero resurrection, zero ledger/lot written)!
        self.assertEqual(wallet.get_wallet(BOB, now=NOW).topup_seconds_remaining, bob_bal_before)

        # ---- P0-2: Trip Pass cross-account (Account A revokes first -> Account B submits purchase JWS) ----
        tx_tp = '9100002001'
        trip_store.record_apple_revocation_tombstone(
            user_id=ALICE,
            apple_transaction_id=tx_tp,
            environment='Sandbox',
            bundle_id='space.go2china.app',
            product_id='space.go2china.app.pass.explorer14d',
            revoked_at=NOW,
        )
        bob_tp_jws = sign_jws({
            'transactionId': tx_tp,
            'originalTransactionId': tx_tp,
            'bundleId': 'space.go2china.app',
            'productId': 'space.go2china.app.pass.explorer14d',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
            'expiresDate': int((NOW + timedelta(days=14)).timestamp() * 1000),
        })
        with self.assertRaises(TripPassComplianceError):
            trip_store.activate_from_verified_apple_jws(
                user_id=BOB,
                verified_tx=tp_verifier.verify_signed_transaction(bob_tp_jws, now=NOW + timedelta(minutes=2)),
            )
        # Bob MUST NOT have any Trip Pass entitlement for tx_tp, and grant_trip_pass_minutes MUST also refuse!
        self.assertFalse(any(e.external_transaction_ref == tx_tp for e in trip_store.list_for_user(BOB)))
        with self.assertRaises(VoiceWalletConflictError):
            wallet.grant_trip_pass_minutes(
                account_id=BOB,
                sku_id='pass_explorer_14d',
                entitlement_id='tp_' + ('c' * 32),
                expires_at=NOW + timedelta(days=14),
                apple_transaction_id=tx_tp,
                environment='Sandbox',
                bundle_id='space.go2china.app',
                now=NOW,
            )

    def test_p1_2_p1_3_pg17_cross_process_utc_hydration_and_connect_scoped_zombie_recovery(self) -> None:
        """[Review-PR3801 P1-2 & P1-3] Divergent monotonic clocks never false-kill + connect_scoped RLS zombie recovery."""
        acct_p12 = 'local:https://local.g2c.invalid:rt-wp13-p12-0004'
        utc_box = [NOW]
        mono_a = [100.0]
        mono_b = [50_000.0]  # Wildly different monotonic clock on Worker B!

        wallet = PostgresVoiceWalletService(connect_scoped=self._connect_scoped)
        daily_store = PostgresVoiceDailySecondsStore(connect_scoped=self._connect_scoped)
        wallet.grant_trip_pass_minutes(
            account_id=acct_p12,
            sku_id='pass_explorer_14d',
            entitlement_id='tp_' + ('d' * 32),
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        env = {SWITCH_CALL_LIO_ENABLED: 'on', 'CJ_API_PROCESSES': '4', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'}
        sg_a, cn_a, gem_a = _make_pools(clock_fn=lambda: mono_a[0])
        sg_b, cn_b, gem_b = _make_pools(clock_fn=lambda: mono_b[0])

        gw_a = CallLioGateway(
            track1_overseas_pool=sg_a,
            track1_cn_pool=cn_a,
            track2_gemini_pool=gem_a,
            budget_guard=_make_budget(mono_fn=lambda: mono_a[0], daily_seconds_store=daily_store),
            wallet_port=wallet,
            mono_clock=lambda: mono_a[0],
            utc_clock=lambda: utc_box[0],
            env=env,
        )
        gw_b = CallLioGateway(
            track1_overseas_pool=sg_b,
            track1_cn_pool=cn_b,
            track2_gemini_pool=gem_b,
            budget_guard=_make_budget(mono_fn=lambda: mono_b[0], daily_seconds_store=daily_store),
            wallet_port=wallet,
            mono_clock=lambda: mono_b[0],
            utc_clock=lambda: utc_box[0],
            env=env,
        )

        # P1-2: Worker A (mono=100) starts + confirms media_ready; 5s later Worker B (mono=50000) receives heartbeat!
        sid = gw_a.start_session(account_id=acct_p12, tier='paid')['data']['session_id']
        gw_a.confirm_media_ready(session_id=sid, account_id=acct_p12)

        utc_box[0] = NOW + timedelta(seconds=5)
        hb_b = gw_b.process_heartbeat(session_id=sid, account_id=acct_p12, event='speech_active')
        self.assertEqual(hb_b['state'], 'ACTIVE', 'Worker B must NOT false-kill call due to mono clock offset!')
        self.assertEqual(hb_b['active_seconds'], 5)
        self.assertEqual(hb_b['billable_wallet_seconds'], 5)
        gw_b.end_session(session_id=sid, account_id=acct_p12)

        # P1-3: Worker A crashes leaving an active session in PG17 under connect_scoped RLS!
        # After 100s (>90s zombie timeout), fresh Worker C (empty local memory) receives start_session ->
        # MUST auto-reap orphaned zombie for acct_p12 via scoped list_active_sessions and succeed (NO permanent 409)!
        utc_box[0] = NOW + timedelta(seconds=20)
        sid_orphan = gw_a.start_session(account_id=acct_p12, tier='paid')['data']['session_id']
        gw_a.confirm_media_ready(session_id=sid_orphan, account_id=acct_p12)

        utc_box[0] = NOW + timedelta(seconds=130)  # 110s elapsed (> 90s zombie timeout!)
        mono_c = [88_000.0]
        sg_c, cn_c, gem_c = _make_pools(clock_fn=lambda: mono_c[0])
        gw_c = CallLioGateway(
            track1_overseas_pool=sg_c,
            track1_cn_pool=cn_c,
            track2_gemini_pool=gem_c,
            budget_guard=_make_budget(mono_fn=lambda: mono_c[0], daily_seconds_store=daily_store),
            wallet_port=wallet,
            mono_clock=lambda: mono_c[0],
            utc_clock=lambda: utc_box[0],
            env=env,
        )
        recovered = gw_c.start_session(account_id=acct_p12, tier='paid')
        self.assertTrue(recovered['ok'])
        self.assertNotEqual(recovered['data']['session_id'], sid_orphan)
        # Verify orphaned session is settled in PG17 (hard-capped <= 90s!)
        orphan_rec = wallet.get_session(acct_p12, sid_orphan)
        assert orphan_rec is not None
        self.assertEqual(orphan_rec.status, 'settled')
        self.assertLessEqual(orphan_rec.billed_seconds, 90)
        gw_c.end_session(session_id=recovered['data']['session_id'], account_id=acct_p12)

    def test_p1_5_pg17_unauthenticated_webhook_tombstone_allowed_under_rls(self) -> None:
        """[Review-PR3801 P1-5] cj_m1_runtime without cj.message_scope can write/read (account_id=NULL, state='revoked')."""
        tx_wh = '9200001001'
        with psycopg.connect(**dict(self._config, user='cj_m1_runtime')) as conn:
            with conn.cursor() as cur:
                # Explicitly ensure NO cj.message_scope is set (unauthenticated Apple Server Notification V2 webhook!)
                cur.execute('RESET cj.message_scope')
                cur.execute(
                    'INSERT INTO public.cj_apple_transaction_states ('
                    'environment, bundle_id, apple_transaction_id, account_id, product_id, '
                    "entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at"
                    ") VALUES ('Sandbox', 'space.go2china.app', %s, NULL, 'g2c.voice.pack.30m', "
                    "'voice_topup', 'revoked', %s, 'apple_server_v2_refund', %s, %s) "
                    'RETURNING state, account_id',
                    (tx_wh, NOW, NOW, NOW),
                )
                row = cur.fetchone()
                self.assertEqual(row, ('revoked', None))
            conn.commit()

        # Now CAROL attempts to redeem tx_wh with a late un-revoked purchase JWS -> strictly blocked!
        root_pem, sign_jws = _make_x5c_signer(root_cn='Test Apple Root CA - Webhook')
        wallet = PostgresVoiceWalletService(connect_scoped=self._connect_scoped)
        vw_verifier = X5cAppleStoreKitJwsVerifier(
            trusted_root_certs_pem=(root_pem,),
            expected_bundle_id='space.go2china.app',
            allowed_environments=frozenset({'Sandbox', 'Production'}),
            allowed_product_ids=wallet._catalog.voice_topup_product_ids,
        )
        carol_before = wallet.get_wallet(CAROL, now=NOW).topup_seconds_remaining
        late_jws = sign_jws({
            'transactionId': tx_wh,
            'originalTransactionId': tx_wh,
            'bundleId': 'space.go2china.app',
            'productId': 'g2c.voice.pack.30m',
            'environment': 'Sandbox',
            'purchaseDate': int(NOW.timestamp() * 1000),
        })
        snap, entry, created = wallet.credit_apple_topup_from_verified_jws(
            account_id=CAROL,
            verified_tx=vw_verifier.verify_signed_transaction(late_jws, now=NOW + timedelta(minutes=5)),
            now=NOW + timedelta(minutes=5),
        )
        self.assertFalse(created)
        self.assertIsNone(entry)
        self.assertEqual(snap.topup_seconds_remaining, carol_before)
        self.assertTrue(
            wallet.is_apple_transaction_tombstoned(
                tx_wh, environment='Sandbox', bundle_id='space.go2china.app', account_id=CAROL
            )
        )

    def test_p1_1_pg17_upgrade_from_0088_populated_data_to_0089_zero_check_violation(self) -> None:
        """[Review-PR3801 P1-1] Real PG17 upgrade: populate 0088 legacy data -> apply 0089 cleanly -> test down refusals."""
        pg_bin = _pg17_bindir()
        assert pg_bin is not None
        migrations = migrate.load()
        with tempfile.TemporaryDirectory(prefix='cj-p1-1-upgrade-') as tmpdir, pg_suites.cluster(
            'p1_1_0088_to_0089',
            port=55951,
            role='cj_p11_owner',
            socket=f'{tmpdir}/s',
            root=f'{tmpdir}/c',
            pg=pg_bin,
        ) as cfg:
            with psycopg.connect(**cfg, autocommit=True) as conn:
                # 1. Migrate up to 0088 ONLY
                migrate.up(conn, migrations, 88)
                exp_365 = NOW + timedelta(days=365)
                legacy_acct = 'local:https://local.g2c.invalid:legacy-0088-user-0001'
                # Seed legacy 0088 rows with 365-day topup expiry + duplicate active paid sessions!
                conn.execute(
                    'INSERT INTO public.cj_voice_wallets ('
                    'account_id, free_seconds_remaining, pass_seconds_remaining, topup_seconds_remaining, '
                    'topup_expires_at, created_at, updated_at'
                    ') VALUES (%s, 0, 0, 1800, %s, %s, %s)',
                    (legacy_acct, exp_365, NOW, NOW),
                )
                conn.execute(
                    'INSERT INTO public.cj_voice_ledger ('
                    'ledger_id, account_id, source_type, idempotency_key, apple_transaction_id, '
                    'seconds_delta, free_seconds_delta, pass_seconds_delta, topup_seconds_delta, '
                    'balance_after_seconds, expires_at, created_at'
                    ") VALUES ('vl_' || repeat('1', 32), %s, 'iap_topup_30m', 'apple_iap:5500001', "
                    "'5500001', 1800, 0, 0, 1800, 1800, %s, %s)",
                    (legacy_acct, exp_365, NOW),
                )
                conn.execute(
                    'INSERT INTO public.cj_voice_lots ('
                    'lot_id, account_id, bucket, source_type, source_ledger_id, apple_transaction_id, '
                    'initial_seconds, remaining_seconds, expires_at, created_at, updated_at'
                    ") VALUES ('vt_' || repeat('1', 32), %s, 'iap_topup', 'iap_topup_30m', "
                    "'vl_' || repeat('1', 32), '5500001', 1800, 1800, %s, %s, %s)",
                    (legacy_acct, exp_365, NOW, NOW),
                )
                # Two concurrent active paid sessions under 0088 (0088 only fenced is_trial_only=true!)
                conn.execute(
                    'INSERT INTO public.cj_voice_sessions ('
                    'session_id, account_id, track, status, max_session_seconds, is_trial_only, started_at, updated_at'
                    ") VALUES ('vs_' || repeat('a', 32), %s, 'track1_qwen', 'active', 1800, false, %s, %s)",
                    (legacy_acct, NOW, NOW),
                )
                conn.execute(
                    'INSERT INTO public.cj_voice_sessions ('
                    'session_id, account_id, track, status, max_session_seconds, is_trial_only, started_at, updated_at'
                    ") VALUES ('vs_' || repeat('b', 32), %s, 'track1_qwen', 'active', 1800, false, %s, %s)",
                    (legacy_acct, NOW + timedelta(seconds=10), NOW + timedelta(seconds=10)),
                )

                # 2. Apply migration 0089 on populated 0088 DB -> MUST succeed with ZERO CheckViolation/UniqueViolation!
                migrate.up(conn, migrations, 89)

                # Verify legacy topup lot & wallet converted cleanly to never-expiring (expires_at IS NULL)!
                lot_exp = conn.execute(
                    "SELECT expires_at FROM public.cj_voice_lots WHERE lot_id = 'vt_' || repeat('1', 32)"
                ).fetchone()
                self.assertEqual(lot_exp, (None,))
                wallet_exp = conn.execute(
                    'SELECT topup_expires_at FROM public.cj_voice_wallets WHERE account_id = %s',
                    (legacy_acct,),
                ).fetchone()
                self.assertEqual(wallet_exp, (None,))
                # Verify duplicate paid active session was safely closed (newest kept active!)
                active_sids = [
                    r[0]
                    for r in conn.execute(
                        "SELECT session_id FROM public.cj_voice_sessions WHERE account_id = %s AND status = 'active'",
                        (legacy_acct,),
                    ).fetchall()
                ]
                self.assertEqual(active_sids, ['vs_' + ('b' * 32)])

                # 3. Verify 0089 down pre-flight check refuses rollback while never-expiring data exists!
                with self.assertRaises(psycopg.errors.RaiseException):
                    migrate.down(conn, migrations, 88)


class TestReviewPR3801P0P1P2Regressions(unittest.TestCase):
    """Dedicated regressions for P0-3, P1-4, P2-2, P2-3, P2-4, and P2-5."""

    def test_p0_3_paused_reconnecting_and_paused_tool_wait_hard_capped_at_90s(self) -> None:
        mono = [1_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = InMemoryVoiceWalletService()
        wallet.grant_trip_pass_minutes(
            account_id='acct_p03_cap',
            sku_id='pass_guardian_14d',
            entitlement_id='tp_' + ('e' * 32),
            expires_at=NOW + timedelta(days=14),
            now=NOW,
        )
        start_bal = wallet.get_wallet('acct_p03_cap', now=NOW).total_seconds_remaining
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=500_000, mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            zombie_heartbeat_timeout_seconds=90.0,
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'},
        )
        sid = gw.start_session(account_id='acct_p03_cap', tier='paid')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_p03_cap')

        # t=10s: enter PAUSED_RECONNECTING, then vanish until t=600s!
        mono[0] += 10.0
        gw.process_heartbeat(session_id=sid, account_id='acct_p03_cap', event='reconnect_start')
        mono[0] += 590.0  # t=600s!
        reaped = gw.reap_zombie_sessions()
        self.assertEqual(reaped, [sid])
        debited = start_bal - wallet.get_wallet('acct_p03_cap', now=NOW).total_seconds_remaining
        # 10s initial active + capped 90s reconnect interval (30s free pause + 60s overflow) = 70s <= 90s!
        # NEVER 570s!
        self.assertEqual(debited, 70)
        self.assertLessEqual(debited, 90)
        self.assertGreaterEqual(gw._sessions[sid].unbilled_overrun_seconds, 500)

    def test_p1_4_and_p2_5_create_app_env_sku_catalog_and_multi_root_pem_bundle_end_to_end(self) -> None:
        """[Review-PR3801 P1-4 & P2-5] Default stores + env CJ_IAP_SKU_CATALOG_JSON + multi-cert PEM bundle -> 200 on BOTH routes."""
        root1_pem, _ = _make_x5c_signer(root_cn='Test Apple Root CA - G2')
        root2_pem, sign_jws_g3 = _make_x5c_signer(root_cn='Test Apple Root CA - G3')
        bundled_pems = (root1_pem.decode('ascii') + '\n' + root2_pem.decode('ascii')).strip()

        custom_catalog_json = json.dumps({
            'g2c.voice.pack.hot75m': {
                'kind': 'voice_topup',
                'sku_id': 'iap_topup_hot75m',
                'minutes': 75,
                'price_usd_minor': 999,
                'name_en': 'Hot Voice Pack 75 (+75 min)',
                'name_zh': '热注入语音包 75 分钟',
            },
            'space.go2china.app.pass.hot21d': {
                'kind': 'trip_pass',
                'sku_id': 'pass_hot_21d',
                'duration_days': 21,
                'voice_minutes_included': 150,
                'price_usd_minor': 2999,
                'seat_count': 1,
                'billing_kind': 'non_renewing',
                'name_en': 'Hot 21-Day Pass',
                'name_zh': '热注入 21 天畅行卡',
            },
        })
        env = {
            'CJ_ENV': 'local',
            'CJ_COMMERCE_ENABLED': 'on',
            'CJ_COMMERCE_TRIP_PASS_ENABLED': 'on',
            SWITCH_VOICE_WALLET_ENABLED: 'on',
            ENV_IAP_SKU_CATALOG_JSON: custom_catalog_json,
            ENV_APPLE_IAP_ROOT_CERT_PEM: bundled_pems,
            ENV_APPLE_IAP_BUNDLE_ID: 'space.go2china.app',
            ENV_APPLE_IAP_ALLOWED_ENVS: 'Sandbox,Production',
        }
        # Deliberately construct DEFAULT stores WITHOUT pre-passing custom catalog, and NO pre-built verifier!
        default_wallet = InMemoryVoiceWalletService()
        default_trip_store = InMemoryTripPassStore()

        def _verify_caller(req):
            if req.headers.get('authorization') == 'Bearer hot':
                return CallerIdentity(user_id=ALICE)
            from fastapi import HTTPException
            raise HTTPException(status_code=401, detail='unauthorized')

        commerce_services = CommerceServices(
            env_provider=lambda: env,
            auth_verifier=_verify_caller,
            trip_pass_store=default_trip_store,
            voice_wallet_service=default_wallet,
            clock=lambda: NOW,
        )
        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_commerce_services=commerce_services)
            client = TestClient(app)

            # 1. Voice Pack hot-injected SKU via env + multi-cert PEM bundle (signed by 2nd root in bundle!)
            jws_vw = sign_jws_g3({
                'transactionId': '9300001001',
                'originalTransactionId': '9300001001',
                'bundleId': 'space.go2china.app',
                'productId': 'g2c.voice.pack.hot75m',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
            })
            r_vw = client.post(
                '/v1/voice/wallet/apple-iap/sync',
                headers={'Authorization': 'Bearer hot'},
                json={'signed_transaction_info': jws_vw},
            )
            self.assertEqual(r_vw.status_code, 200, r_vw.text)
            self.assertTrue(r_vw.json()['acknowledged'])
            self.assertTrue(r_vw.json()['delivered'])
            self.assertEqual(r_vw.json()['wallet']['topup_seconds_remaining'], 75 * 60)

            # 2. Trip Pass hot-injected SKU via env + multi-cert PEM bundle -> 200 with custom name & 150m voice!
            jws_tp = sign_jws_g3({
                'transactionId': '9300002001',
                'originalTransactionId': '9300002001',
                'bundleId': 'space.go2china.app',
                'productId': 'space.go2china.app.pass.hot21d',
                'environment': 'Sandbox',
                'purchaseDate': int(NOW.timestamp() * 1000),
                'expiresDate': int((NOW + timedelta(days=21)).timestamp() * 1000),
            })
            r_tp = client.post(
                '/v1/commerce/trip-pass/apple-iap/sync',
                headers={'Authorization': 'Bearer hot'},
                json={'signed_transaction_info': jws_tp},
            )
            self.assertEqual(r_tp.status_code, 200, r_tp.text)
            tp_json = r_tp.json()
            self.assertTrue(tp_json['acknowledged'])
            self.assertTrue(tp_json['delivered'])
            self.assertEqual(tp_json['entitlement']['sku_id'], 'pass_hot_21d')
            self.assertEqual(tp_json['entitlement']['name_en'], 'Hot 21-Day Pass')
            self.assertEqual(default_wallet.get_wallet(ALICE, now=NOW).pass_seconds_remaining, 150 * 60)

    def test_p2_2_p2_3_p2_4_auth_before_switch_free_expires_and_concurrent_tools(self) -> None:
        # P2-2: Unauthenticated /v1/voice/wallet/apple-iap/sync when switch is OFF MUST return 401 (not 503)!
        dummy_jws = f'{"a" * 24}.{"b" * 24}.{"c" * 24}'
        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app()
            client = TestClient(app)
            r_unauth = client.post(
                '/v1/voice/wallet/apple-iap/sync',
                json={'signed_transaction_info': dummy_jws},
            )
            self.assertEqual(r_unauth.status_code, 401)

        # P2-3: free_expires_at preserved across get_wallet, grant_trip_pass_minutes, and debit_call_usage!
        w = InMemoryVoiceWalletService()
        w.ensure_free_trial('acct_free_exp', now=NOW)
        exp_free = NOW + timedelta(days=30)
        with w._lock:
            from dataclasses import replace as _dc_replace
            w._wallets['acct_free_exp'] = _dc_replace(w._wallets['acct_free_exp'], free_expires_at=exp_free)
        self.assertEqual(w.get_wallet('acct_free_exp', now=NOW).free_expires_at, exp_free)
        snap_tp, _, _ = w.grant_trip_pass_minutes(
            account_id='acct_free_exp',
            sku_id='pass_sprint_7d',
            entitlement_id='tp_' + ('f' * 32),
            expires_at=NOW + timedelta(days=7),
            now=NOW,
        )
        self.assertEqual(snap_tp.free_expires_at, exp_free)
        auth = w.authorize_call_session('acct_free_exp', auto_grant_free_trial=False, now=NOW)
        assert auth.session_id is not None
        debit = w.debit_call_usage(
            account_id='acct_free_exp',
            session_id=auth.session_id,
            idempotency_key=f'p23:{auth.session_id}',
            active_seconds=10,
            end_reason='user_hangup',
            finalize_session=True,
            now=NOW,
        )
        self.assertEqual(debit.wallet.free_expires_at, exp_free)

        # P2-4: Overlapping 2 concurrent execute_tool_call invocations keep PAUSED_TOOL_WAIT until BOTH finish
        # and reset upstream_paused_acked = False upon returning to ACTIVE!
        mono = [1_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=w,
            tool_bridge=CallLioToolBridge(),
            mono_clock=lambda: mono[0],
            utc_clock=lambda: NOW,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_free_exp', tier='paid')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_free_exp')
        # Set upstream_paused_acked=True before tool call to verify reset on exit
        gw.process_heartbeat(session_id=sid, account_id='acct_free_exp', event='upstream_session_paused')
        self.assertTrue(gw._sessions[sid].upstream_paused_acked)

        t1_entered = threading.Event()
        t2_entered = threading.Event()
        allow_t1_finish = threading.Event()
        allow_t2_finish = threading.Event()
        orig_dispatch = gw.tools.dispatch

        def gated_dispatch(**kwargs):
            cid = kwargs.get('call_id')
            if cid == 'c1':
                t1_entered.set()
                allow_t1_finish.wait(timeout=2.0)
            elif cid == 'c2':
                t2_entered.set()
                allow_t2_finish.wait(timeout=2.0)
            return orig_dispatch(**kwargs)

        gw.tools.dispatch = gated_dispatch  # type: ignore[method-assign]
        t1 = threading.Thread(
            target=lambda: gw.execute_tool_call(
                session_id=sid,
                account_id='acct_free_exp',
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': 'Palace Museum'},
                call_id='c1',
            )
        )
        t2 = threading.Thread(
            target=lambda: gw.execute_tool_call(
                session_id=sid,
                account_id='acct_free_exp',
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': 'Palace Museum'},
                call_id='c2',
            )
        )
        t1.start()
        self.assertTrue(t1_entered.wait(timeout=2.0))
        t2.start()
        self.assertTrue(t2_entered.wait(timeout=2.0))
        self.assertEqual(gw._sessions[sid].active_tool_calls, 2)
        # Let tool 1 finish while tool 2 is STILL running -> MUST remain PAUSED_TOOL_WAIT!
        allow_t1_finish.set()
        t1.join(timeout=2.0)
        self.assertEqual(gw._sessions[sid].state, 'PAUSED_TOOL_WAIT')
        self.assertEqual(gw._sessions[sid].active_tool_calls, 1)
        # Now let tool 2 finish -> exits cleanly to ACTIVE and resets upstream_paused_acked = False!
        allow_t2_finish.set()
        t2.join(timeout=2.0)
        self.assertEqual(gw._sessions[sid].state, 'ACTIVE')
        self.assertEqual(gw._sessions[sid].active_tool_calls, 0)
        self.assertFalse(gw._sessions[sid].upstream_paused_acked)
        gw.end_session(session_id=sid, account_id='acct_free_exp')


if __name__ == '__main__':
    unittest.main()
