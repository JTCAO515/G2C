"""Comprehensive unit, contract, FastAPI integration, and red-team tests for Call Lio (Build 115-B, #2969).

Zero paid external network calls ($0 spend). Verifies:
  1. Fail-closed switches (``CJ_CALL_LIO_ENABLED=off`` default), zero disallowed vendors across
     all ``voice_lens_*.py`` and ``call_lio_*.py``, zero ``Unlimited`` copy, zero medical/companionship.
  2. Three-track gateway: Track 1 ``qwen-audio-4-live`` (``/api-ws/v1/live`` + WebRTC ephemeral
     direct-media tokens, audio NEVER proxied through HK server), strict ``cn-beijing``
     (``dashscope.aliyuncs.com``) vs ``ap-southeast-1`` (``dashscope-intl.aliyuncs.com``) isolation,
     Track 2 ``gemini-live-1`` Live Interactions ``v1beta`` WebRTC ``auth_tokens`` (overseas only),
     and Track 3 iOS 26 ``SpeechAnalyzer`` + always-free static SOS card.
  3. Strict pre-flight gate order (switch -> budget breaker -> VoiceWalletPort -> concurrency)
     BEFORE any paid upstream token minting, plus SOS 110/120/consulate NEVER blocked at 0 balance.
  4. Anti-burn-seconds & micro-USD guardrails: 30s half-price standby (exact active vs standby
     accounting), 60s server+client auto-hangup, tool-wait & reconnect billing pause (0 burn),
     single-session micro-USD hard circuit breaker, >70dB 3s push-to-talk hint, idempotent settlement.
  5. Client-mode Harness v4 tool callback bridge: closed 5-tool allowlist (``search_kb_4676``,
     ``lookup_place_125c``, ``lookup_booking_rule_49`` with 30/30 ADR-0018 official-only guard,
     ``build_showcard``, draft-only ``propose_trip_draft``), dual-channel ``spoken_summary``
     (0 URLs / 0 IDs / 0 audit tokens) + ``visual_blocks``.
  6. 15-city GPS audio-guide context injection (all 15 cities, true 8-language flagship overlays,
     anti-path-traversal & cross-city guards) and single collapsible hangup Summary Card (0 raw audio,
     0 PII).
  7. End-to-end FastAPI integration through ``create_app()`` (zero edits to ``app.py``).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from cj_fact import attraction as cj_attraction
from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_api.audio_guide import load_kb33_audio_guide_corpus
from cj_api.call_lio_audio_context import (
    CALL_SUMMARY_RESUME_HINT_I18N,
    CALL_SUMMARY_TITLE_I18N,
    CallLioAudioContextError,
    build_audio_guide_session_context,
    build_call_summary_card,
)
from cj_api.call_lio_config import (
    CALL_LIO_ALLOWED_TOOLS,
    CALL_LIO_BCP47_BY_LOCALE,
    CALL_LIO_LOCALES,
    CALL_LIO_NOTICES_I18N,
    CALL_LIO_PROTOCOL_V1,
    CALL_LIO_TRACK_LABELS_I18N,
    CallLioComplianceError,
    CallLioDisabledError,
    InMemoryVoiceWalletAdapter,
    SOS_GUIDANCE_I18N,
    SOS_TITLE_I18N,
    SWITCH_CALL_LIO_ENABLED,
    SWITCH_CALL_LIO_SESSION_CAP_USD,
    VoiceSessionSettlement,
    VoiceWalletBalance,
    VoiceWalletPort,
    assert_no_forbidden_call_lio_copy,
    build_static_sos_card,
    compute_billable_wallet_seconds,
    is_call_lio_enabled,
    require_call_lio_enabled,
)
from cj_api.call_lio_gateway import (
    CallLioConcurrencyError,
    CallLioGateway,
    CallLioSessionNotFoundError,
    DryRunEphemeralTokenMinter,
    EphemeralTokenMintError,
    MintedDirectMediaTicket,
)
from cj_api.call_lio_routes import CallLioRuntimeService
from cj_api.call_lio_tools import (
    CallLioToolBridge,
    CallLioToolNotAllowedError,
    CallLioToolValidationError,
    get_call_lio_tool_declarations,
    sanitize_spoken_summary,
)
from cj_api.commerce.orders.pii_guard import SensitiveDataError
from cj_api.commerce.pharmacy.bilingual_meds import MedicalRedlineError
from cj_api.voice_lens_budget import (
    QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND,
    QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND,
    VoiceLensBudgetConfig,
    VoiceLensBudgetGuard,
    compute_gemini_live_call_micro_usd,
    compute_qwen_audio_4_live_micro_usd,
)
from cj_api.voice_lens_config import (
    GEMINI_LIVE_API_VERSION,
    GEMINI_LIVE_BIDI_MODEL,
    PROVIDER_DASHSCOPE_CN,
    PROVIDER_DASHSCOPE_SG,
    PROVIDER_GEMINI_LIVE,
    QWEN_AUDIO_4_LIVE_MODEL,
    VoiceLensComplianceError,
    build_gemini_live_interaction_urls,
    build_qwen_live_ws_url,
    build_qwen_webrtc_token_url,
)
from cj_api.voice_lens_gateway import ThreeTrackVoiceScheduler, Track2GeminiPolicy
from cj_api.voice_lens_key_pool import (
    CrossRegionFallbackError,
    KeyHealthState,
    KeySlotConfig,
    ProviderKeyPool,
)
from cj_api.voice_lens_routes import VoiceLensRuntimeService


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
            KeySlotConfig(
                alias='sg-backup',
                provider=PROVIDER_DASHSCOPE_SG,
                api_key='sk-sg-secret-backup-8888',
                pool_region='overseas',
                priority=2,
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
    gemini_pool = ProviderKeyPool(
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
    return sg_pool, cn_pool, gemini_pool


def _make_budget(daily_usd: int = 50, session_cap_micro: int = 180_000) -> VoiceLensBudgetGuard:
    return VoiceLensBudgetGuard(
        VoiceLensBudgetConfig(
            voice_daily_budget_micro_usd=daily_usd * 1_000_000,
            lens_daily_budget_micro_usd=10_000_000,
            gemini_daily_sublimit_micro_usd=int(daily_usd * 1_000_000 * 0.25),
            per_session_cap_micro_usd=session_cap_micro,
        )
    )


def _make_wallet(
    account_id: str = 'acct_traveler_1',
    *,
    free_sec: int = 300,
    pass_sec: int = 1_800,
    topup_sec: int = 1_800,
    pass_expires_at: datetime | None = None,
    topup_expires_at: datetime | None = None,
) -> InMemoryVoiceWalletAdapter:
    wallet = InMemoryVoiceWalletAdapter()
    wallet.set_balance(
        VoiceWalletBalance(
            account_id=account_id,
            free_seconds_remaining=free_sec,
            pass_seconds_remaining=pass_sec,
            pass_expires_at=pass_expires_at,
            topup_seconds_remaining=topup_sec,
            topup_expires_at=topup_expires_at,
        )
    )
    return wallet


class TestCallLioConfigComplianceAndI18n(unittest.TestCase):
    def test_fail_closed_switch_defaults_off_and_rejects_invalid_values(self) -> None:
        self.assertFalse(is_call_lio_enabled({}))
        for bad in ('0', 'off', 'OFF', '', 'true', 'yes', 'enabled', '2', 'on ' + 'x'):
            self.assertFalse(is_call_lio_enabled({SWITCH_CALL_LIO_ENABLED: bad}), f'should fail closed for {bad!r}')
        with self.assertRaises(CallLioDisabledError):
            require_call_lio_enabled({})
        self.assertTrue(is_call_lio_enabled({SWITCH_CALL_LIO_ENABLED: '1'}))
        self.assertTrue(is_call_lio_enabled({SWITCH_CALL_LIO_ENABLED: 'on'}))
        self.assertTrue(is_call_lio_enabled({SWITCH_CALL_LIO_ENABLED: ' ON '}))

    def test_zero_disallowed_vendor_residue_across_all_voice_and_call_lio_modules(self) -> None:
        api_dir = Path(__file__).resolve().parents[1]
        disallowed_vendor = 'anthr' + 'opic'
        disallowed_model = 'clau' + 'de'
        targets = sorted(list(api_dir.glob('voice_lens_*.py')) + list(api_dir.glob('call_lio_*.py')))
        self.assertGreaterEqual(len(targets), 11)
        for py_file in targets:
            text = py_file.read_text(encoding='utf-8').lower()
            self.assertNotIn(disallowed_vendor, text, f'disallowed vendor found in {py_file.name}')
            self.assertNotIn(disallowed_model, text, f'disallowed model found in {py_file.name}')

    def test_forbidden_copy_guards_block_unlimited_companionship_and_medical(self) -> None:
        for bad in (
            'Get Unlimited voice calls in China!',
            '升级畅享无限时长语音通话',
            'Stay on the line with me, I miss you so much',
            '别挂电话，再陪我聊会儿做你的情感伴侣',
            'Take 2 tablets of 500mg every 6 hours',
            '诊断结果：急性肠胃炎，建议剂量每次2片',
        ):
            with self.assertRaises((CallLioComplianceError, MedicalRedlineError)):
                assert_no_forbidden_call_lio_copy(bad)

        # Clean travel copy passes
        assert_no_forbidden_call_lio_copy('The Palace Museum opens 7 days ahead at 20:00 Beijing time.')

    def test_all_call_lio_i18n_tables_have_8_distinct_locales_and_zero_unlimited(self) -> None:
        self.assertEqual(len(CALL_LIO_LOCALES), 8)
        self.assertIn('de', CALL_LIO_LOCALES)
        tables = [
            *CALL_LIO_TRACK_LABELS_I18N.values(),
            *CALL_LIO_NOTICES_I18N.values(),
            SOS_TITLE_I18N,
            SOS_GUIDANCE_I18N,
            CALL_SUMMARY_TITLE_I18N,
            CALL_SUMMARY_RESUME_HINT_I18N,
            CALL_LIO_BCP47_BY_LOCALE,
        ]
        for table in tables:
            self.assertEqual(set(table.keys()), set(CALL_LIO_LOCALES))
            for loc, val in table.items():
                self.assertTrue(isinstance(val, str) and val.strip(), f'blank value for {loc}')
                self.assertNotIn('unlimited', val.lower(), f'forbidden unlimited term in {loc}')
                assert_no_forbidden_call_lio_copy(val, context=f'i18n.{loc}')
        # Verify 8-lang static SOS card builds cleanly in all 8 locales
        for loc in CALL_LIO_LOCALES:
            sos = build_static_sos_card(loc)
            self.assertTrue(sos['always_free'])
            self.assertTrue(sos['bypasses_wallet_zero'])
            self.assertTrue(sos['bypasses_budget_breaker'])
            self.assertEqual(sos['showcard_zh'].count('谢谢'), 1)
            nums = {h['number'] for h in sos['hotlines']}  # type: ignore[union-attr]
            self.assertTrue({'110', '120', '119', '122', '12308', '12367'}.issubset(nums))

    def test_qwen_live_and_gemini_interactions_urls_strict_region_isolation(self) -> None:
        sg_ws = build_qwen_live_ws_url(region='ap-southeast-1')
        cn_ws = build_qwen_live_ws_url(region='cn-beijing')
        self.assertEqual(sg_ws, 'wss://dashscope-intl.aliyuncs.com/api-ws/v1/live?model=qwen-audio-4-live')
        self.assertEqual(cn_ws, 'wss://dashscope.aliyuncs.com/api-ws/v1/live?model=qwen-audio-4-live')
        self.assertIn('dashscope-intl.aliyuncs.com', build_qwen_webrtc_token_url(region='ap-southeast-1'))
        self.assertIn('dashscope.aliyuncs.com', build_qwen_webrtc_token_url(region='cn-beijing'))
        with self.assertRaises(VoiceLensComplianceError):
            build_qwen_live_ws_url(region='us-east-1')
        with self.assertRaises(VoiceLensComplianceError):
            build_qwen_live_ws_url(region='ap-southeast-1', workspace='../evil')

        gem_urls = build_gemini_live_interaction_urls('int_abc123')
        self.assertEqual(gem_urls['auth_tokens_url'], 'https://generativelanguage.googleapis.com/v1beta/interactions/int_abc123/auth_tokens')
        self.assertEqual(gem_urls['webrtc_url'], 'https://generativelanguage.googleapis.com/v1beta/interactions/int_abc123:webrtc')
        with self.assertRaises(VoiceLensComplianceError):
            build_gemini_live_interaction_urls('../admin')

        self.assertEqual(CALL_LIO_PROTOCOL_V1['audio_media_proxied'], False)
        self.assertEqual(CALL_LIO_PROTOCOL_V1['raw_audio_stored'], False)


class TestVoiceWalletPortAndDeductionPriority(unittest.TestCase):
    def test_wallet_port_protocol_priority_expiry_free_cap_and_idempotency(self) -> None:
        now = datetime(2026, 12, 31, 13, 0, tzinfo=timezone.utc)
        wallet = InMemoryVoiceWalletAdapter()
        self.assertIsInstance(wallet, VoiceWalletPort)

        # Free-trial only: 300s total, single-call cap MUST be 120s (2 min)
        wallet.set_balance(VoiceWalletBalance(account_id='acct_free', free_seconds_remaining=300))
        bal_free = wallet.get_balance('acct_free', now=now)
        self.assertEqual(bal_free.total_remaining_seconds(now), 300)
        self.assertEqual(bal_free.single_call_cap_seconds(now), 120)

        # Mixed buckets: free(30s) -> pass(50s, active) -> topup(100s, active)
        wallet.set_balance(
            VoiceWalletBalance(
                account_id='acct_mix',
                free_seconds_remaining=30,
                pass_seconds_remaining=50,
                pass_expires_at=now + timedelta(days=7),
                topup_seconds_remaining=100,
                topup_expires_at=now + timedelta(days=365),
            )
        )
        # 80s active + 30s standby -> billable = 80 + ceil(30/2) = 95s
        billable = compute_billable_wallet_seconds(active_seconds=80, standby_seconds=30)
        self.assertEqual(billable, 95)

        settlement = VoiceSessionSettlement(
            call_session_id='clio_sess_001',
            account_id='acct_mix',
            active_seconds=80,
            standby_seconds=30,
            billable_wallet_seconds=billable,
            track='track1_qwen_audio_4_live',
            micro_usd_cost=compute_qwen_audio_4_live_micro_usd(active_seconds=80, standby_seconds=30),
            end_reason='user_hangup',
            settled_at=now,
        )
        first = wallet.settle_call_session(settlement)
        self.assertFalse(first.idempotent_replay)
        self.assertEqual((first.from_free_seconds, first.from_pass_seconds, first.from_topup_seconds), (30, 50, 15))
        self.assertEqual(first.remaining_total_seconds, 85)

        # Idempotent replay NEVER double-debits
        replay = wallet.settle_call_session(settlement)
        self.assertTrue(replay.idempotent_replay)
        self.assertEqual(replay.debited_seconds, 95)
        self.assertEqual(wallet.get_balance('acct_mix', now=now).total_remaining_seconds(now), 85)

        # Expired pass bucket is skipped cleanly (deducts from topup only)
        wallet.set_balance(
            VoiceWalletBalance(
                account_id='acct_exp',
                free_seconds_remaining=0,
                pass_seconds_remaining=500,
                pass_expires_at=now - timedelta(seconds=1),
                topup_seconds_remaining=60,
                topup_expires_at=now + timedelta(days=30),
            )
        )
        self.assertEqual(wallet.get_balance('acct_exp', now=now).total_remaining_seconds(now), 60)


class TestCallLioGatewayRoutingGuardrailsAndAntiBurn(unittest.TestCase):
    def test_preflight_gates_block_before_any_paid_token_mint_while_sos_stays_free(self) -> None:
        mint_calls = []
        dry = DryRunEphemeralTokenMinter()

        def spy_qwen(**kwargs):
            mint_calls.append(('qwen', kwargs['lease'].alias))
            return dry.mint_qwen(**kwargs)

        def spy_gemini(**kwargs):
            mint_calls.append(('gemini', kwargs['lease'].alias))
            return dry.mint_gemini(**kwargs)

        sg, cn, gem = _make_pools()
        # 1. Switch OFF -> CallLioDisabledError, 0 mints, SOS still works!
        gw_off = CallLioGateway(
            track1_overseas_pool=sg,
            track1_cn_pool=cn,
            track2_gemini_pool=gem,
            budget_guard=_make_budget(daily_usd=50),
            wallet_port=_make_wallet('acct_1'),
            qwen_token_minter=spy_qwen,
            gemini_token_minter=spy_gemini,
            env={SWITCH_CALL_LIO_ENABLED: 'off'},
        )
        with self.assertRaises(CallLioDisabledError):
            gw_off.start_session(account_id='acct_1')
        self.assertEqual(mint_calls, [])
        self.assertTrue(gw_off.get_sos_card(locale='de')['always_free'])

        # 2. Daily budget == 0 -> Track 3 fallback, 0 mints!
        gw_zero_budget = CallLioGateway(
            track1_overseas_pool=sg,
            track2_gemini_pool=gem,
            budget_guard=VoiceLensBudgetGuard(),  # default 0 USD fail-closed
            wallet_port=_make_wallet('acct_1'),
            qwen_token_minter=spy_qwen,
            gemini_token_minter=spy_gemini,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        res_zb = gw_zero_budget.start_session(account_id='acct_1', locale='ja')
        self.assertFalse(res_zb['ok'])
        self.assertEqual(res_zb['track'], 'track3_offline_ios26')
        self.assertTrue(res_zb['sos_card']['always_free'])
        self.assertEqual(mint_calls, [])

        # 3. Wallet remaining == 0 -> HTTP 402 Track 3 fallback + free SOS, 0 mints!
        gw_zero_wallet = CallLioGateway(
            track1_overseas_pool=sg,
            track2_gemini_pool=gem,
            budget_guard=_make_budget(daily_usd=50),
            wallet_port=_make_wallet('acct_broke', free_sec=0, pass_sec=0, topup_sec=0),
            qwen_token_minter=spy_qwen,
            gemini_token_minter=spy_gemini,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        res_zw = gw_zero_wallet.start_session(account_id='acct_broke', locale='zh')
        self.assertFalse(res_zw['ok'])
        self.assertEqual(res_zw['status_code'], 402)
        self.assertEqual(res_zw['code'], 'wallet_insufficient_balance')
        self.assertTrue(res_zw['sos_card']['bypasses_wallet_zero'])
        self.assertEqual(mint_calls, [])

        # 4. Explicit zero session cap -> fail closed, 0 mints!
        gw_zero_cap = CallLioGateway(
            track1_overseas_pool=sg,
            track2_gemini_pool=gem,
            budget_guard=_make_budget(daily_usd=50),
            wallet_port=_make_wallet('acct_1'),
            qwen_token_minter=spy_qwen,
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_CALL_LIO_SESSION_CAP_USD: '0'},
        )
        res_zc = gw_zero_cap.start_session(account_id='acct_1')
        self.assertFalse(res_zc['ok'])
        self.assertEqual(mint_calls, [])

    def test_track1_key_skip_track2_gemini_v1beta_failover_and_cn_strict_isolation(self) -> None:
        sg, cn, gem = _make_pools()
        dry = DryRunEphemeralTokenMinter()
        attempts = []

        def flaky_qwen(**kwargs):
            alias = kwargs['lease'].alias
            attempts.append(alias)
            if alias == 'sg-primary':
                raise EphemeralTokenMintError('Arrearage', http_status=402, error_code='Arrearage')
            return dry.mint_qwen(**kwargs)

        gw = CallLioGateway(
            track1_overseas_pool=sg,
            track1_cn_pool=cn,
            track2_gemini_pool=gem,
            budget_guard=_make_budget(daily_usd=50),
            wallet_port=_make_wallet('acct_overseas'),
            qwen_token_minter=flaky_qwen,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        # Skip sg-primary (402 Arrearage) -> sg-backup seamlessly
        started = gw.start_session(account_id='acct_overseas', locale='en', pool_region='overseas')
        self.assertTrue(started['ok'])
        data = started['data']
        self.assertEqual(data['track'], 'track1_qwen_audio_4_live')
        self.assertEqual(data['key_alias'], 'sg-backup')
        self.assertFalse(data['audio_media_proxied'])
        self.assertEqual(data['media_plane'], 'client_direct')
        ticket = data['direct_media_ticket']
        self.assertEqual(ticket['ws_live_url'], 'wss://dashscope-intl.aliyuncs.com/api-ws/v1/live?model=qwen-audio-4-live')
        self.assertNotIn('sk-sg-secret', ticket['ephemeral_token'])
        self.assertEqual(attempts, ['sg-primary', 'sg-backup'])
        self.assertEqual(sg.health_snapshot()[0]['state'], KeyHealthState.QUARANTINED_ARREARS.value)
        gw.end_session(session_id=data['session_id'], account_id='acct_overseas')

        # Now exhaust sg-backup too -> overseas fails over to Track 2 gemini-live-1 Live Interactions v1beta!
        def always_fail_qwen(**kwargs):
            raise EphemeralTokenMintError('QuotaExceeded', http_status=402, error_code='QuotaExceeded')

        gw._qwen_minter = always_fail_qwen
        res_t2 = gw.start_session(account_id='acct_overseas', locale='fr', pool_region='overseas')
        self.assertTrue(res_t2['ok'])
        d2 = res_t2['data']
        self.assertEqual(d2['track'], 'track2_gemini_live_1')
        self.assertEqual(d2['model'], GEMINI_LIVE_BIDI_MODEL)
        t2_ticket = d2['direct_media_ticket']
        self.assertEqual(t2_ticket['api_version'], GEMINI_LIVE_API_VERSION)
        self.assertFalse(t2_ticket['store'])
        self.assertTrue(t2_ticket['ephemeral_token'].startswith('auth_tokens/'))
        self.assertNotIn('AIza-secret', t2_ticket['ephemeral_token'])
        self.assertIn(':webrtc', t2_ticket['webrtc_url'])
        gem_cfg = d2['gemini_live_interactions_config']
        self.assertEqual(gem_cfg['generation_config']['thinking_level'], 'low')  # lowercase for Live Interactions!
        self.assertIsInstance(gem_cfg['generation_config']['speech_config'], list)
        self.assertEqual(gem_cfg['generation_config']['speech_config'][0]['language'], 'fr-FR')
        gw.end_session(session_id=d2['session_id'], account_id='acct_overseas')

        # Strict CN Mainland isolation: when cn-beijing fails, NEVER cross to overseas SG or Gemini Live!
        gw.wallet.set_balance(VoiceWalletBalance(account_id='acct_cn', pass_seconds_remaining=600))  # type: ignore[attr-defined]
        res_cn = gw.start_session(
            account_id='acct_cn',
            locale='zh',
            pool_region='cn_mainland',
            client_track_hint='track2_gemini_live_1',  # must be ignored for cn_mainland!
        )
        self.assertFalse(res_cn['ok'])
        self.assertEqual(res_cn['track'], 'track3_offline_ios26')

        # Healthy cn_mainland uses dashscope.aliyuncs.com strictly
        sg2, cn2, gem2 = _make_pools()
        gw_cn = CallLioGateway(
            track1_overseas_pool=sg2,
            track1_cn_pool=cn2,
            track2_gemini_pool=gem2,
            budget_guard=_make_budget(daily_usd=50),
            wallet_port=_make_wallet('acct_cn_ok'),
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        ok_cn = gw_cn.start_session(account_id='acct_cn_ok', locale='zh', pool_region='cn_mainland')
        self.assertTrue(ok_cn['ok'])
        self.assertEqual(
            ok_cn['data']['direct_media_ticket']['ws_live_url'],
            'wss://dashscope.aliyuncs.com/api-ws/v1/live?model=qwen-audio-4-live',
        )

    def test_raw_api_key_leak_from_buggy_minter_is_blocked_fail_closed(self) -> None:
        sg, _, _ = _make_pools()

        def leaky_minter(**kwargs):
            lease = kwargs['lease']
            return MintedDirectMediaTicket(
                provider=lease.provider,
                model=QWEN_AUDIO_4_LIVE_MODEL,
                region=lease.region,
                transport='webrtc',
                ephemeral_token=lease.api_key,  # BUGGY raw key leak!
                expires_at=kwargs['now'] + timedelta(seconds=300),
                ttl_seconds=300,
                ws_live_url=lease.live_endpoint_url(),
                webrtc_url=lease.webrtc_token_url(),
            )

        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(),
            wallet_port=_make_wallet('acct_leak'),
            qwen_token_minter=leaky_minter,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        with self.assertRaises(CallLioComplianceError):
            gw.start_session(account_id='acct_leak')

    def test_30s_half_price_standby_60s_auto_hangup_and_tool_reconnect_pause(self) -> None:
        mono = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_burn', free_sec=20, pass_sec=600, topup_sec=0)
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=500_000),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        started = gw.start_session(account_id='acct_burn', locale='en')
        sid = started['data']['session_id']

        # Concurrent second session rejected
        with self.assertRaises(CallLioConcurrencyError):
            gw.start_session(account_id='acct_burn', locale='en')

        # 1. Active speech 10s with >70dB noise -> triggers push-to-talk hint
        hb1 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='speech_active', delta_seconds=10, noise_db=76.5)
        self.assertEqual(hb1['state'], 'ACTIVE')
        self.assertEqual(hb1['active_seconds'], 10)
        self.assertEqual(hb1['standby_seconds'], 0)
        self.assertEqual(hb1['micro_usd_cost'], 10 * QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND)
        self.assertTrue(any(n['code'] == 'noise_suggest_push_to_talk' for n in hb1['notices']))

        # 2. Tool wait pause 25s -> ZERO active, ZERO standby, ZERO micro-USD burn!
        gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='tool_wait_start', delta_seconds=0)
        hb_tool = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence', delta_seconds=25)
        self.assertEqual(hb_tool['state'], 'PAUSED_TOOL_WAIT')
        self.assertTrue(hb_tool['billing_paused'])
        self.assertEqual(hb_tool['billing_rate_multiplier'], 0.0)
        self.assertEqual(hb_tool['paused_seconds'], 25)
        self.assertEqual(hb_tool['active_seconds'], 10)
        self.assertEqual(hb_tool['micro_usd_cost'], 6_000)
        gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='tool_wait_end', delta_seconds=5)

        # 3. Network reconnect pause 20s -> ZERO billing & ZERO silence hangup!
        gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='reconnect_start', delta_seconds=0)
        hb_rec = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence', delta_seconds=20)
        self.assertEqual(hb_rec['state'], 'PAUSED_RECONNECTING')
        self.assertEqual(hb_rec['paused_seconds'], 50)
        self.assertEqual(hb_rec['active_seconds'], 10)
        gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='reconnect_end', delta_seconds=0)

        # 4. Continuous 30s silence -> enters half-price standby!
        hb_30 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence', delta_seconds=30)
        self.assertEqual(hb_30['state'], 'STANDBY_HALF_PRICE')
        self.assertTrue(hb_30['standby_entered'])
        self.assertEqual(hb_30['billing_rate_multiplier'], 0.5)
        self.assertEqual(hb_30['active_seconds'], 40)  # 10 + 30
        self.assertEqual(hb_30['standby_seconds'], 0)
        self.assertTrue(any(n['code'] == 'standby_30s_half_price' for n in hb_30['notices']))

        # 5. Another 20s silence -> billed at EXACT half-price standby!
        hb_50 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence', delta_seconds=20)
        self.assertEqual(hb_50['state'], 'STANDBY_HALF_PRICE')
        self.assertEqual(hb_50['active_seconds'], 40)
        self.assertEqual(hb_50['standby_seconds'], 20)
        expected_50_micro = (
            40 * QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND
            + 20 * QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND
        )
        self.assertEqual(hb_50['micro_usd_cost'], expected_50_micro)
        self.assertEqual(hb_50['billable_wallet_seconds'], 40 + 10)

        # 6. Another 25s silence (crosses 60s cutoff!) -> caps billing at 60s (adds only 10s standby) & auto-hangup!
        hb_60 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence', delta_seconds=25)
        self.assertEqual(hb_60['state'], 'ENDED')
        self.assertTrue(hb_60['auto_hangup'])
        self.assertTrue(hb_60['client_auto_hangup_directive'])
        self.assertEqual(hb_60['end_reason'], 'inactivity_60s_auto_hangup')
        self.assertEqual(hb_60['active_seconds'], 40)
        self.assertEqual(hb_60['standby_seconds'], 30)  # capped at 60s!
        self.assertEqual(hb_60['paused_seconds'], 50)
        self.assertEqual(hb_60['billable_wallet_seconds'], 55)  # 40 + ceil(30/2)
        self.assertEqual(
            hb_60['micro_usd_cost'],
            40 * QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND + 30 * QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND,
        )
        self.assertEqual(hb_60['wallet_settlement']['from_free_seconds'], 20)
        self.assertEqual(hb_60['wallet_settlement']['from_pass_seconds'], 35)
        self.assertIsNotNone(hb_60['summary_card'])
        self.assertFalse(hb_60['summary_card']['raw_audio_stored'])

        # 7. Calling end_session after auto-hangup is idempotent (no double debit!)
        end_res = gw.end_session(session_id=sid, account_id='acct_burn')
        self.assertTrue(end_res['wallet_settlement']['idempotent_replay'])
        self.assertEqual(wallet.get_balance('acct_burn').total_remaining_seconds(), 565)  # 620 - 55

    def test_single_session_micro_usd_hard_cap_trips_and_ends_call(self) -> None:
        sg, _, _ = _make_pools()
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50),
            wallet_port=_make_wallet('acct_cap'),
            session_cap_micro_usd=12_000,  # $0.012 -> 20 active seconds max
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_cap')['data']['session_id']
        hb = gw.process_heartbeat(session_id=sid, account_id='acct_cap', event='speech_active', delta_seconds=20)
        self.assertEqual(hb['state'], 'ENDED')
        self.assertEqual(hb['end_reason'], 'session_micro_usd_cap')
        self.assertEqual(hb['micro_usd_cost'], 12_000)
        self.assertTrue(hb['auto_hangup'])

    def test_cross_account_idor_rejected(self) -> None:
        sg, _, _ = _make_pools()
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(),
            wallet_port=_make_wallet('acct_owner'),
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_owner')['data']['session_id']
        with self.assertRaises(CallLioSessionNotFoundError):
            gw.process_heartbeat(session_id=sid, account_id='acct_attacker', event='silence', delta_seconds=5)
        with self.assertRaises(CallLioSessionNotFoundError):
            gw.execute_tool_call(session_id=sid, account_id='acct_attacker', tool_name='lookup_booking_rule_49', arguments={'attraction': '故宫'})
        with self.assertRaises(CallLioSessionNotFoundError):
            gw.end_session(session_id=sid, account_id='acct_attacker')


class TestHarnessV4ToolBridgeAndDualChannel(unittest.TestCase):
    def test_tool_declarations_and_strict_allowlist_fail_closed(self) -> None:
        decls = get_call_lio_tool_declarations()
        self.assertEqual(tuple(d['name'] for d in decls), CALL_LIO_ALLOWED_TOOLS)
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        for bad_tool in ('write_trip', 'delete_trip', 'commit_itinerary', 'execute_sql', 'prescribe_med', '__import__'):
            with self.assertRaises(CallLioToolNotAllowedError):
                bridge.dispatch(tool_name=bad_tool, arguments={})

    def test_spoken_summary_sanitizer_strips_urls_ids_and_audit_words_while_keeping_prose(self) -> None:
        noisy = (
            'Visit pl_bj_gugong (beijing.palace-museum) [Official Fact · S1] ADR-0018 KB33 BM25F '
            'at https://ticket.dpm.org.cn/ for draft_1234abcd. St. Sophia Cathedral opens at 8:30 a.m. '
            'Third sentence should be truncated away.'
        )
        clean = sanitize_spoken_summary(noisy, locale='en')
        for forbidden in ('https://', 'dpm.org.cn', 'pl_bj_gugong', 'beijing.palace-museum', 'ADR-0018', 'S1', 'KB33', 'BM25', 'draft_1234'):
            self.assertNotIn(forbidden, clean)
        self.assertIn('St. Sophia Cathedral opens at 8:30 a.m.', clean)
        self.assertNotIn('Third sentence', clean)

    def test_search_kb_4676_real_corpus_grounding_and_safety_notices(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        res_visa = bridge.dispatch(
            tool_name='search_kb_4676',
            arguments={'query': '240 hour visa free transit', 'limit': 3},
            locale='en',
        )
        self.assertTrue(res_visa.ok)
        self.assertGreaterEqual(len(res_visa.visual_blocks), 1)
        self.assertNotIn('https://', res_visa.spoken_summary)
        self.assertNotIn('S1', res_visa.spoken_summary)

        # Allergen query attaches cross-contamination anti-guarantee notice
        res_allergy = bridge.dispatch(
            tool_name='search_kb_4676',
            arguments={'query': 'peanut allergy restaurant Sichuan hotpot', 'limit': 2},
            locale='zh',
        )
        self.assertTrue(res_allergy.ok)
        self.assertTrue(any('交叉污染' in n for n in res_allergy.safety_notices))

        # Medical query attaches non-clinical + 120 notice without raising MedicalRedlineError
        res_med = bridge.dispatch(
            tool_name='search_kb_4676',
            arguments={'query': 'pharmacy medicine OTC cold fever', 'limit': 2},
            locale='zh',
        )
        self.assertTrue(res_med.ok)
        self.assertTrue(any('120' in n for n in res_med.safety_notices))

    def test_lookup_place_125c_real_places_and_official_only_flag(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        res = bridge.dispatch(
            tool_name='lookup_place_125c',
            arguments={'place_id': 'pl_bj_gugong'},
            locale='en',
        )
        self.assertTrue(res.ok)
        self.assertEqual(len(res.visual_blocks), 1)
        card = res.visual_blocks[0]
        self.assertEqual(card['place_id'], 'pl_bj_gugong')
        self.assertTrue(card['official_only'])
        self.assertFalse(card['partner_links'])
        self.assertFalse(card['affiliate_allowed'])
        self.assertNotIn('pl_bj_gugong', res.spoken_summary)
        self.assertNotIn('https://', res.spoken_summary)

        # City + Chinese query
        res_sh = bridge.dispatch(
            tool_name='lookup_place_125c',
            arguments={'city': '上海', 'query': '外滩'},
            locale='zh',
        )
        self.assertTrue(res_sh.ok)
        self.assertGreaterEqual(len(res_sh.visual_blocks), 1)

    def test_lookup_booking_rule_49_preserves_all_30_official_only_adr0018_and_stale_guard(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        doc = cj_attraction.load_rules()
        self.assertEqual(len(doc['rules']), 49)
        official_rules = [r for r in doc['rules'] if r['official_only']]
        self.assertEqual(len(official_rules), 30)

        # Verify ALL 30 official-only venues enforce zero-commission / partner_links=False / official https URL!
        for rule in official_rules:
            res = bridge.dispatch(
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': rule['id']},
                locale='en',
            )
            self.assertEqual(len(res.visual_blocks), 1, f'missing rule for {rule["id"]}')
            card = res.visual_blocks[0]
            self.assertTrue(card['official_only'], f'official_only dropped for {rule["id"]}')
            self.assertFalse(card['partner_links'], f'partner_links leaked for {rule["id"]}')
            self.assertFalse(card['affiliate_allowed'], f'affiliate allowed for {rule["id"]}')
            self.assertEqual(card['commission_links'], [])
            self.assertTrue(str(card['official_url']).startswith('https://'))
            self.assertNotIn('https://', res.spoken_summary)
            self.assertNotIn(rule['id'], res.spoken_summary)

        # 8-language alias lookup (German / Korean / Russian / French -> Palace Museum)
        for alias, loc in (('Verbotene Stadt', 'de'), ('자금성', 'ko'), ('Запретный город', 'ru'), ('Cité interdite', 'fr')):
            r_alias = bridge.dispatch(tool_name='lookup_booking_rule_49', arguments={'attraction': alias}, locale=loc)
            self.assertEqual(r_alias.visual_blocks[0]['rule_id'], 'beijing.palace-museum')
            self.assertTrue(r_alias.visual_blocks[0]['official_only'])

        # Past review period -> flags recheck_required=True and withholds stale release_time!
        stale_res = bridge.dispatch(
            tool_name='lookup_booking_rule_49',
            arguments={'attraction': '故宫', 'as_of': '2027-06-01'},
            locale='en',
        )
        stale_card = stale_res.visual_blocks[0]
        self.assertTrue(stale_card['recheck_required'])
        self.assertIsNone(stale_card['release_time'])
        self.assertTrue(stale_card['official_only'])

    def test_build_showcard_taxi_allergy_closed_list_and_medical_pii_blocks(self) -> None:
        bridge = CallLioToolBridge()

        # Taxi driver card from place_id
        taxi = bridge.dispatch(
            tool_name='build_showcard',
            arguments={'card_type': 'taxi_driver', 'place_id': 'pl_bj_gugong'},
            locale='en',
        )
        tcard = taxi.visual_blocks[0]
        self.assertIn('故宫', str(tcard['zh_large_text']))
        self.assertEqual(str(tcard['zh_large_text']).count('谢谢'), 1)
        self.assertNotIn('pl_bj_gugong', taxi.spoken_summary)

        # Allergy safety card (closed 9-allergen list)
        allergy = bridge.dispatch(
            tool_name='build_showcard',
            arguments={'card_type': 'allergy_safety', 'allergens': ['peanut', 'shellfish']},
            locale='de',
        )
        acard = allergy.visual_blocks[0]
        self.assertIn('花生、虾蟹贝类', str(acard['zh_large_text']))
        self.assertIn('keine Garantie', str(acard['allergen_warning']))

        # Unmapped allergen MUST fail closed (never emit incomplete allergy card!)
        with self.assertRaises(CallLioToolValidationError):
            bridge.dispatch(
                tool_name='build_showcard',
                arguments={'card_type': 'allergy_safety', 'allergens': ['peanut', 'mango']},
                locale='en',
            )

        # Medical dosage/diagnosis MUST fail closed
        with self.assertRaises(MedicalRedlineError):
            bridge.dispatch(
                tool_name='build_showcard',
                arguments={'card_type': 'custom_phrase', 'chinese_text': '请给我开阿莫西林每次服用2片'},
                locale='zh',
            )

        # PII (phone/passport) MUST fail closed
        with self.assertRaises(SensitiveDataError):
            bridge.dispatch(
                tool_name='build_showcard',
                arguments={'card_type': 'custom_phrase', 'chinese_text': '我的护照号 E12345678'},
                locale='zh',
            )

    def test_propose_trip_draft_never_persists_directly_and_uses_code_phrasing(self) -> None:
        bridge = CallLioToolBridge()
        for loc in CALL_LIO_LOCALES:
            res = bridge.dispatch(
                tool_name='propose_trip_draft',
                arguments={
                    'action': 'move_stop',
                    'day_index': 2,
                    'title': 'Temple of Heaven morning visit',
                    'place_id': 'pl_bj_tiantan',
                    'time_slot': 'morning',
                },
                locale=loc,
            )
            self.assertTrue(res.ok)
            self.assertIsNotNone(res.draft_record)
            draft = res.draft_record
            assert draft is not None
            self.assertTrue(str(draft['draft_id']).startswith('draft_'))
            self.assertEqual(draft['status'], 'pending_confirmation')
            self.assertFalse(draft['persisted_to_trip'])
            self.assertTrue(draft['requires_user_confirmation'])
            self.assertTrue(draft['direct_write_blocked'])
            # Spoken summary NEVER speaks draft_id aloud
            self.assertNotIn('draft_', res.spoken_summary)
            self.assertNotIn('pl_bj_tiantan', res.spoken_summary)


class Test15CityAudioGuideContextAndSummaryCard(unittest.TestCase):
    def test_all_15_cities_and_8_languages_load_verified_context(self) -> None:
        corpus = load_kb33_audio_guide_corpus()
        self.assertEqual(len(corpus.city_packs), 15)
        for city, pack in corpus.city_packs.items():
            tour = pack.tours[0]
            wp = tour.waypoints[0]
            ctx = build_audio_guide_session_context(
                tour_id=tour.tour_id,
                waypoint_id=wp.waypoint_id,
                place_id=wp.place_id,
                locale='en',
            )
            self.assertEqual(ctx.city, city)
            self.assertEqual(ctx.tour_id, tour.tour_id)
            self.assertEqual(ctx.waypoint_id, wp.waypoint_id)
            self.assertFalse(ctx.ticket_included)
            self.assertFalse(ctx.partner_links)
            self.assertLessEqual(len(ctx.system_context_text), 1_800)

        # True 8-language overlays (including German 'de') on flagship tour
        for loc in CALL_LIO_LOCALES:
            ctx_loc = build_audio_guide_session_context(
                tour_id='tour_bj_forbidden_city',
                waypoint_id='wp_bj_fc_01',
                locale=loc,
            )
            self.assertEqual(ctx_loc.script_locale, loc)
            self.assertFalse(ctx_loc.is_script_fallback)
            self.assertTrue(ctx_loc.official_only_venue)

    def test_path_traversal_illegal_ids_and_cross_city_mismatch_blocked_fail_closed(self) -> None:
        for bad_tour in (
            '../beijing-audio-guide',
            'tour_bj_forbidden_city/../../etc/passwd',
            'tour_bj_forbidden_city%2f..',
            'tour_bj_forbidden_city\x00',
            'tour_nonexistent_999',
        ):
            with self.assertRaises(CallLioAudioContextError):
                build_audio_guide_session_context(tour_id=bad_tour)

        for bad_wp in ('../wp_01', 'wp_bj_fc_01\\..\\secret', 'wp_nonexistent_999'):
            with self.assertRaises(CallLioAudioContextError):
                build_audio_guide_session_context(waypoint_id=bad_wp)

        # Waypoint not in tour
        with self.assertRaises(CallLioAudioContextError):
            build_audio_guide_session_context(tour_id='tour_sh_bund', waypoint_id='wp_bj_fc_01')

        # Cross-city place_id mismatch
        with self.assertRaises(CallLioAudioContextError):
            build_audio_guide_session_context(tour_id='tour_sh_bund', place_id='pl_bj_gugong')

    def test_collapsible_summary_card_redacts_pii_and_stores_zero_raw_audio(self) -> None:
        ctx = build_audio_guide_session_context(tour_id='tour_bj_forbidden_city', waypoint_id='wp_bj_fc_01', locale='en')
        card = build_call_summary_card(
            session_id='clio_test_999',
            locale='en',
            duration_seconds=95,
            active_seconds=45,
            standby_seconds=30,
            paused_seconds=20,
            track_used='track1_qwen_audio_4_live',
            end_reason='user_hangup',
            pending_trip_drafts=[{'draft_id': 'draft_abc123', 'title': 'Add Jingshan Park', 'day_index': 2, 'action': 'add_stop'}],
            linked_official_cards=[
                {'block_kind': 'booking_rule_card', 'title': 'The Palace Museum', 'official_url': 'https://ticket.dpm.org.cn/', 'official_only': True},
                {'block_kind': 'booking_rule_card', 'title': 'The Palace Museum', 'official_url': 'https://ticket.dpm.org.cn/', 'official_only': True},
            ],
            transcript_turns=['My email is traveler@example.com and phone +86 13800138000, asked about Meridian Gate.'],
            audio_guide_context=ctx,
        )
        self.assertTrue(card['collapsed_by_default'])
        self.assertFalse(card['raw_audio_stored'])
        self.assertTrue(card['training_ineligible'])
        self.assertEqual(len(card['linked_official_cards']), 1)  # deduplicated
        self.assertIsNotNone(card['audio_guide_resume'])
        self.assertNotIn('traveler@example.com', str(card['transcript_summary']))
        self.assertNotIn('13800138000', str(card['transcript_summary']))
        self.assertEqual(card['aigc_provenance']['ContentProducer'], 'Go2China')


class TestCallLioFastAPIIntegration(unittest.TestCase):
    def test_default_create_app_call_lio_fails_closed_503_while_sos_returns_200(self) -> None:
        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            os.environ.pop(SWITCH_CALL_LIO_ENABLED, None)
            app = create_app()
            client = TestClient(app)

            # Call Lio start strictly fails closed 503
            r_start = client.post('/v1/call-lio/session/start', json={'locale': 'en'})
            self.assertEqual(r_start.status_code, 503)
            self.assertEqual(r_start.json()['error']['code'], 'CALL_LIO_DISABLED')
            self.assertTrue(r_start.json()['sos_card']['always_free'])

            # Static SOS ALWAYS returns 200 even when switch is OFF and unauthenticated!
            r_sos = client.get('/v1/call-lio/sos?locale=zh')
            self.assertEqual(r_sos.status_code, 200)
            self.assertTrue(r_sos.json()['sos_card']['always_free'])
            self.assertEqual(r_sos.headers.get('cache-control'), 'no-store')

    def test_full_call_lio_http_lifecycle_gps_context_tools_standby_hangup_and_summary(self) -> None:
        sg, cn, gem = _make_pools()
        wallet = _make_wallet('acct_http_1', free_sec=100, pass_sec=1_200, topup_sec=0)
        budget = _make_budget(daily_usd=50)
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        gateway = CallLioGateway(
            track1_overseas_pool=sg,
            track1_cn_pool=cn,
            track2_gemini_pool=gem,
            budget_guard=budget,
            wallet_port=wallet,
            tool_bridge=CallLioToolBridge(today_fn=lambda: date(2026, 12, 31)),
            env=env,
        )

        def auth_resolver(request):
            tok = request.headers.get('authorization', '')
            if tok == 'Bearer user-1':
                return ('acct_http_1', 'paid')
            if tok == 'Bearer user-2':
                return ('acct_http_2', 'free')
            return None

        vl_service = VoiceLensRuntimeService.default_fail_closed(env=env)
        vl_service.auth_resolver = auth_resolver
        vl_service.call_lio_service = CallLioRuntimeService(
            gateway=gateway,
            env=env,
            auth_resolver=auth_resolver,
        )

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_voice_lens_service=vl_service)
            client = TestClient(app)

            # Unauthenticated rejected 401
            self.assertEqual(client.post('/v1/call-lio/session/start', json={}).status_code, 401)

            # Start with Forbidden City GPS waypoint in German ('de')
            r_start = client.post(
                '/v1/call-lio/session/start',
                headers={'Authorization': 'Bearer user-1'},
                json={
                    'locale': 'de',
                    'pool_region': 'overseas',
                    'transport_mode': 'webrtc',
                    'audio_context': {
                        'tour_id': 'tour_bj_forbidden_city',
                        'waypoint_id': 'wp_bj_fc_01',
                        'place_id': 'pl_bj_gugong',
                    },
                },
            )
            self.assertEqual(r_start.status_code, 200)
            body = r_start.json()
            self.assertTrue(body['ok'])
            sid = body['data']['session_id']
            self.assertEqual(body['data']['track'], 'track1_qwen_audio_4_live')
            self.assertFalse(body['data']['audio_media_proxied'])
            self.assertEqual(body['data']['audio_guide_context']['script_locale'], 'de')

            # Disallowed tool -> 403
            r_bad_tool = client.post(
                f'/v1/call-lio/session/{sid}/tool-call',
                headers={'Authorization': 'Bearer user-1'},
                json={'tool_name': 'write_trip', 'arguments': {'day': 1}},
            )
            self.assertEqual(r_bad_tool.status_code, 403)

            # Allowed tool: lookup_booking_rule_49 -> official-only + dual-channel!
            r_book = client.post(
                f'/v1/call-lio/session/{sid}/tool-call',
                headers={'Authorization': 'Bearer user-1'},
                json={'tool_name': 'lookup_booking_rule_49', 'arguments': {'attraction': 'Verbotene Stadt'}},
            )
            self.assertEqual(r_book.status_code, 200)
            book_data = r_book.json()
            self.assertTrue(book_data['billing_paused_during_tool'])
            self.assertNotIn('https://', book_data['spoken_summary'])
            self.assertTrue(book_data['visual_blocks'][0]['official_only'])
            self.assertFalse(book_data['visual_blocks'][0]['partner_links'])

            # Allowed tool: propose_trip_draft -> draft only!
            r_draft = client.post(
                f'/v1/call-lio/session/{sid}/tool-call',
                headers={'Authorization': 'Bearer user-1'},
                json={
                    'tool_name': 'propose_trip_draft',
                    'arguments': {'action': 'add_stop', 'day_index': 2, 'title': 'Jingshan Park sunset'},
                },
            )
            self.assertEqual(r_draft.status_code, 200)
            self.assertFalse(r_draft.json()['draft']['persisted_to_trip'])
            self.assertTrue(r_draft.json()['draft']['draft_id'].startswith('draft_'))

            # Medical redline ShowCard -> 422 with free SOS card
            r_med = client.post(
                f'/v1/call-lio/session/{sid}/tool-call',
                headers={'Authorization': 'Bearer user-1'},
                json={
                    'tool_name': 'build_showcard',
                    'arguments': {'card_type': 'custom_phrase', 'chinese_text': 'take 2 tablets 500mg'},
                },
            )
            self.assertEqual(r_med.status_code, 422)
            self.assertEqual(r_med.json()['code'], 'medical_redline_blocked')

            # Cross-account IDOR attempt -> 404
            r_idor = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-2'},
                json={'event': 'silence', 'delta_seconds': 5},
            )
            self.assertEqual(r_idor.status_code, 404)

            # Heartbeat: 30s silence -> STANDBY_HALF_PRICE, then +30s -> 60s auto-hangup!
            r_hb1 = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-1'},
                json={'event': 'silence', 'delta_seconds': 30},
            )
            self.assertEqual(r_hb1.status_code, 200)
            self.assertEqual(r_hb1.json()['state'], 'STANDBY_HALF_PRICE')

            r_hb2 = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-1'},
                json={'event': 'silence', 'delta_seconds': 30},
            )
            self.assertEqual(r_hb2.status_code, 200)
            self.assertTrue(r_hb2.json()['auto_hangup'])
            self.assertEqual(r_hb2.json()['end_reason'], 'inactivity_60s_auto_hangup')

            # Idempotent /end returns single collapsible summary card without double debit
            r_end = client.post(
                f'/v1/call-lio/session/{sid}/end',
                headers={'Authorization': 'Bearer user-1'},
                json={'end_reason': 'user_hangup'},
            )
            self.assertEqual(r_end.status_code, 200)
            end_json = r_end.json()
            self.assertTrue(end_json['wallet_settlement']['idempotent_replay'])
            self.assertFalse(end_json['raw_audio_stored'])
            summary = end_json['summary_card']
            self.assertTrue(summary['collapsed_by_default'])
            self.assertEqual(len(summary['pending_trip_drafts']), 1)
            self.assertGreaterEqual(len(summary['linked_official_cards']), 1)
            self.assertEqual(summary['audio_guide_resume']['tour_id'], 'tour_bj_forbidden_city')

    def test_adversarial_end_validation_atomicity_free_trial_cap_and_bad_heartbeat_inputs(self) -> None:
        sg, _, _ = _make_pools()
        wallet = _make_wallet('acct_free_cap', free_sec=300, pass_sec=0, topup_sec=0)
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=500_000),
            wallet_port=wallet,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        started = gw.start_session(account_id='acct_free_cap', locale='en')
        sid = started['data']['session_id']
        self.assertEqual(started['data']['guardrails']['max_session_seconds'], 120)

        # Invalid heartbeat deltas rejected cleanly
        for bad_delta in (True, -5, float('nan'), float('inf'), 999, '30'):
            with self.assertRaises(ValueError):
                gw.process_heartbeat(
                    session_id=sid,
                    account_id='acct_free_cap',
                    event='speech_active',
                    delta_seconds=bad_delta,  # type: ignore[arg-type]
                )

        # Invalid end_session transcript (forbidden Unlimited claim) fails BEFORE mutating state or debiting wallet!
        with self.assertRaises(CallLioComplianceError):
            gw.end_session(
                session_id=sid,
                account_id='acct_free_cap',
                transcript_turns=['Buy our Unlimited voice plan'],
            )
        self.assertEqual(wallet.get_balance('acct_free_cap').total_remaining_seconds(), 300)

        # Exceeding free-trial 120s single-call cap clamps wallet settlement strictly to 120s (never over-debits!)
        gw.process_heartbeat(session_id=sid, account_id='acct_free_cap', event='speech_active', delta_seconds=70)
        hb2 = gw.process_heartbeat(session_id=sid, account_id='acct_free_cap', event='speech_active', delta_seconds=60)
        self.assertEqual(hb2['state'], 'ENDED')
        self.assertEqual(hb2['end_reason'], 'wallet_or_call_limit_reached')
        self.assertEqual(hb2['wallet_settlement']['debited_seconds'], 120)
        self.assertEqual(wallet.get_balance('acct_free_cap').total_remaining_seconds(), 180)


if __name__ == '__main__':
    unittest.main()
