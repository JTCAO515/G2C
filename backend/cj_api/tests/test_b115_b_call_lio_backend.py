"""Comprehensive unit, contract, FastAPI integration, and red-team PoC tests for Call Lio (Build 115-B, #2969).

Zero paid external network calls ($0 spend). Verifies core requirements plus full R2 red-team regressions:
  - P0-1: HTTP /heartbeat forbids client delta_seconds; server mono_clock ONLY; /end catches up un-reported time.
  - P0-2: Non-paused reconnect_end raises 400 without dropping elapsed time or resetting silence timer.
  - P0-3: Client tool_wait_* forbidden on /heartbeat; server-side tool pause & reconnect pause capped (<=30s/60s) + wall-clock cap.
  - P0-4: Hostile / everyday user transcripts ("unlimited metro day pass", medical phrases) NEVER abort teardown,
          wallet debit, KeyLease release, or concurrency slot cleanup.
  - P1-1: Real 2-thread concurrency test proving zero TOCTOU dual-mint / dual-lease on /start.
  - P1-2: RPM rate limit (429 + Retry-After), direct-media ttl_seconds clamped to <= max_session_seconds,
          zombie session auto-reaper, and bounded ended-session LRU eviction.
  - P1-3: build_showcard blocks Chinese/English prescription/dosage bypasses, email/phone PII, and non-str types.
  - P1-4: 64 KiB body size limit (HTTP 413) across Call Lio POST endpoints + bounded transcript deque(maxlen=64).
  - P2-1..P2-4: Bare-domain / code-token / REDACTED / CJK no-space sentence sanitizer, forged place_id rejection,
                minted ticket URL host/scheme secondary check, and unified clamped wallet/budget seconds.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import threading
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
    CALL_LIO_MAX_BODY_BYTES,
    CALL_LIO_NOTICES_I18N,
    CALL_LIO_PROTOCOL_V1,
    CALL_LIO_TRACK_LABELS_I18N,
    CallLioComplianceError,
    CallLioDisabledError,
    InMemoryVoiceWalletService,
    SOS_GUIDANCE_I18N,
    SOS_TITLE_I18N,
    SWITCH_CALL_LIO_ENABLED,
    SWITCH_CALL_LIO_SESSION_CAP_USD,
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
    CallLioStateError,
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
    SWITCH_DASHSCOPE_REGION,
    VoiceLensBudgetConfig,
    VoiceLensBudgetGuard,
)
from cj_api.voice_wallet import VoiceLotRecord, VoiceWalletSnapshot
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
from cj_api.voice_lens_key_pool import (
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


def _make_budget(
    daily_usd: int = 50,
    session_cap_micro: int = 180_000,
    ticket_rpm_limit: int = 10,
    mono_fn=None,
) -> VoiceLensBudgetGuard:
    kwargs = {}
    if mono_fn is not None:
        kwargs['mono_fn'] = mono_fn
    return VoiceLensBudgetGuard(
        VoiceLensBudgetConfig(
            voice_daily_budget_micro_usd=daily_usd * 1_000_000,
            lens_daily_budget_micro_usd=10_000_000,
            gemini_daily_sublimit_micro_usd=int(daily_usd * 1_000_000 * 0.25),
            per_session_cap_micro_usd=session_cap_micro,
            ticket_rpm_limit=ticket_rpm_limit,
        ),
        **kwargs,
    )


def _seed_wallet_balance(
    wallet: InMemoryVoiceWalletService,
    account_id: str,
    *,
    free_sec: int = 300,
    pass_sec: int = 1_800,
    topup_sec: int = 1_800,
    free_expires_at: datetime | None = None,
    pass_expires_at: datetime | None = None,
    topup_expires_at: datetime | None = None,
    now: datetime | None = None,
) -> InMemoryVoiceWalletService:
    ts = now or datetime.now(timezone.utc)
    lots: list[VoiceLotRecord] = []
    if pass_sec > 0:
        lots.append(
            VoiceLotRecord(
                lot_id=f'lot_pass_{account_id}',
                account_id=account_id,
                bucket='trip_pass',
                source_type='trip_pass_grant',
                source_ledger_id=f'vl_seed_pass_{account_id}',
                apple_transaction_id=None,
                entitlement_id=f'ent_seed_{account_id}',
                initial_seconds=pass_sec,
                remaining_seconds=pass_sec,
                expires_at=pass_expires_at or (ts + timedelta(days=30)),
                revoked_at=None,
                created_at=ts,
                updated_at=ts,
            )
        )
    if topup_sec > 0:
        lots.append(
            VoiceLotRecord(
                lot_id=f'lot_topup_{account_id}',
                account_id=account_id,
                bucket='iap_topup',
                source_type='iap_topup',
                source_ledger_id=f'vl_seed_topup_{account_id}',
                apple_transaction_id=f'tx_seed_{account_id}',
                entitlement_id=None,
                initial_seconds=topup_sec,
                remaining_seconds=topup_sec,
                expires_at=topup_expires_at,
                revoked_at=None,
                created_at=ts,
                updated_at=ts,
            )
        )
    with wallet._lock:
        for existing_id in [lid for lid, lot in wallet._lots_by_id.items() if lot.account_id == account_id]:
            wallet._lots_by_id.pop(existing_id, None)
        for lot in lots:
            wallet._lots_by_id[lot.lot_id] = lot
        wallet._wallets[account_id] = VoiceWalletSnapshot(
            account_id=account_id,
            free_seconds_remaining=free_sec,
            pass_seconds_remaining=pass_sec,
            topup_seconds_remaining=topup_sec,
            free_expires_at=free_expires_at,
            pass_expires_at=(pass_expires_at or (ts + timedelta(days=30))) if pass_sec > 0 else None,
            topup_expires_at=topup_expires_at,
            free_trial_granted_at=ts if free_sec > 0 else None,
            updated_at=ts,
        )
    return wallet


def _make_wallet(
    account_id: str = 'acct_traveler_1',
    *,
    free_sec: int = 300,
    pass_sec: int = 1_800,
    topup_sec: int = 1_800,
    pass_expires_at: datetime | None = None,
    topup_expires_at: datetime | None = None,
    now: datetime | None = None,
) -> InMemoryVoiceWalletService:
    wallet = InMemoryVoiceWalletService()
    return _seed_wallet_balance(
        wallet,
        account_id,
        free_sec=free_sec,
        pass_sec=pass_sec,
        topup_sec=topup_sec,
        pass_expires_at=pass_expires_at,
        topup_expires_at=topup_expires_at,
        now=now,
    )


class TestCallLioConfigComplianceAndI18n(unittest.TestCase):
    def test_fail_closed_switch_defaults_off_and_rejects_invalid_values(self) -> None:
        self.assertFalse(is_call_lio_enabled({}))
        for bad in ('0', 'off', 'OFF', '', 'true', 'yes', 'enabled', '2', 'on x'):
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

    def test_forbidden_copy_guards_block_unlimited_companionship_and_medical_variants(self) -> None:
        for bad in (
            'Get Unlimited voice calls in China!',
            '升级畅享无限时长语音通话',
            'Stay on the line with me, I miss you so much',
            '别挂电话，再陪我聊会儿做你的情感伴侣',
            'Take 2 tablets of 500mg every 6 hours',
            '诊断结果：急性肠胃炎，建议剂量每次2片',
            '开处方药阿莫西林',
            'prescribe me ibuprofen 400mg twice a day',
            '每天吃三次，一次三粒布洛芬',
        ):
            with self.assertRaises((CallLioComplianceError, MedicalRedlineError), msg=f'failed to block {bad!r}'):
                assert_no_forbidden_call_lio_copy(bad)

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
        wallet = InMemoryVoiceWalletService()
        self.assertIsInstance(wallet, VoiceWalletPort)

        _seed_wallet_balance(wallet, 'acct_free', free_sec=300, pass_sec=0, topup_sec=0, now=now)
        bal_free = wallet.get_wallet('acct_free', now=now)
        self.assertEqual(bal_free.total_seconds_remaining, 300)
        free_auth = wallet.authorize_call_session('acct_free', track='track1_qwen', auto_grant_free_trial=False, now=now)
        self.assertTrue(free_auth.allowed)
        self.assertEqual(free_auth.max_session_seconds, 120)

        _seed_wallet_balance(
            wallet,
            'acct_mix',
            free_sec=30,
            pass_sec=50,
            pass_expires_at=now + timedelta(days=7),
            topup_sec=100,
            topup_expires_at=None,
            now=now,
        )
        billable = compute_billable_wallet_seconds(active_seconds=80, standby_seconds=30)
        self.assertEqual(billable, 95)

        auth = wallet.authorize_call_session('acct_mix', track='track1_qwen', auto_grant_free_trial=False, now=now)
        self.assertTrue(auth.allowed)
        assert auth.session_id is not None and auth.session_id.startswith('vs_')

        micro_cost = (
            80 * QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND
            + 30 * QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND
        )
        first = wallet.debit_call_usage(
            account_id='acct_mix',
            session_id=auth.session_id,
            idempotency_key=f'call_end:{auth.session_id}',
            active_seconds=80,
            standby_seconds=30,
            micro_usd_cost=micro_cost,
            track='track1_qwen',
            end_reason='user_hangup',
            finalize_session=True,
            now=now,
        )
        self.assertTrue(first.created)
        self.assertEqual((first.free_debited, first.pass_debited, first.topup_debited), (30, 50, 15))
        self.assertEqual(first.wallet.total_seconds_remaining, 85)

        replay = wallet.debit_call_usage(
            account_id='acct_mix',
            session_id=auth.session_id,
            idempotency_key=f'call_end:{auth.session_id}',
            active_seconds=80,
            standby_seconds=30,
            micro_usd_cost=micro_cost,
            track='track1_qwen',
            end_reason='user_hangup',
            finalize_session=True,
            now=now,
        )
        self.assertFalse(replay.created)
        self.assertEqual(wallet.get_wallet('acct_mix', now=now).total_seconds_remaining, 85)

        _seed_wallet_balance(
            wallet,
            'acct_exp',
            free_sec=0,
            pass_sec=500,
            pass_expires_at=now - timedelta(seconds=1),
            topup_sec=60,
            topup_expires_at=None,
            now=now,
        )
        self.assertEqual(wallet.get_wallet('acct_exp', now=now).total_seconds_remaining, 60)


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

        gw_zero_budget = CallLioGateway(
            track1_overseas_pool=sg,
            track2_gemini_pool=gem,
            budget_guard=VoiceLensBudgetGuard(),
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
        started = gw.start_session(account_id='acct_overseas', locale='en', pool_region='overseas')
        self.assertTrue(started['ok'])
        data = started['data']
        self.assertEqual(data['track'], 'track1_qwen_audio_4_live')
        self.assertEqual(data['key_alias'], 'sg-backup')
        self.assertFalse(data['audio_media_proxied'])
        ticket = data['direct_media_ticket']
        self.assertEqual(ticket['ws_live_url'], 'wss://dashscope-intl.aliyuncs.com/api-ws/v1/live?model=qwen-audio-4-live')
        self.assertNotIn('sk-sg-secret', ticket['ephemeral_token'])
        self.assertEqual(attempts, ['sg-primary', 'sg-backup'])
        self.assertEqual(sg.health_snapshot()[0]['state'], KeyHealthState.QUARANTINED_ARREARS.value)
        gw.end_session(session_id=data['session_id'], account_id='acct_overseas')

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
        self.assertEqual(gem_cfg['generation_config']['thinking_level'], 'low')
        self.assertIsInstance(gem_cfg['generation_config']['speech_config'], list)
        self.assertEqual(gem_cfg['generation_config']['speech_config'][0]['language'], 'fr-FR')
        gw.end_session(session_id=d2['session_id'], account_id='acct_overseas')

        _seed_wallet_balance(gw.wallet, 'acct_cn', free_sec=0, pass_sec=600, topup_sec=0)  # type: ignore[arg-type]
        res_cn = gw.start_session(
            account_id='acct_cn',
            locale='zh',
            pool_region='cn_mainland',
            client_track_hint='track2_gemini_live_1',
        )
        self.assertFalse(res_cn['ok'])
        self.assertEqual(res_cn['track'], 'track3_offline_ios26')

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

    def test_raw_api_key_leak_and_p2_3_evil_url_from_minter_blocked_fail_closed(self) -> None:
        sg, _, _ = _make_pools()

        def leaky_minter(**kwargs):
            lease = kwargs['lease']
            return MintedDirectMediaTicket(
                provider=lease.provider,
                model=QWEN_AUDIO_4_LIVE_MODEL,
                region=lease.region,
                transport='webrtc',
                ephemeral_token=lease.api_key,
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
        self.assertEqual(sg.health_snapshot()[0]['active_streams'], 0)

        # P2-3: compromised minter returning evil or cross-region URL rejected fail-closed!
        def evil_url_minter(**kwargs):
            lease = kwargs['lease']
            return MintedDirectMediaTicket(
                provider=lease.provider,
                model=QWEN_AUDIO_4_LIVE_MODEL,
                region=lease.region,
                transport='webrtc',
                ephemeral_token='qwen_eph_ok_1234',
                expires_at=kwargs['now'] + timedelta(seconds=60),
                ttl_seconds=60,
                ws_live_url='wss://dashscope.aliyuncs.com/api-ws/v1/live?model=qwen-audio-4-live',  # CN host on SG lease!
                webrtc_url='https://evil.attacker.com/webrtc',
            )

        gw._qwen_minter = evil_url_minter
        with self.assertRaises(CallLioComplianceError):
            gw.start_session(account_id='acct_leak')
        self.assertEqual(sg.health_snapshot()[0]['active_streams'], 0)

    def test_30s_half_price_standby_60s_auto_hangup_server_tool_pause_and_bounded_reconnect(self) -> None:
        mono = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_burn', free_sec=20, pass_sec=600, topup_sec=0)
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=500_000, mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            tool_bridge=CallLioToolBridge(today_fn=lambda: date(2026, 12, 31)),
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'},
        )
        started = gw.start_session(account_id='acct_burn', locale='en')
        sid = started['data']['session_id']
        self.assertTrue(sid.startswith('vs_'))
        # RT-09: confirm trusted media_ready ACK to start the billing clock!
        gw.confirm_media_ready(session_id=sid, account_id='acct_burn')

        with self.assertRaises(CallLioConcurrencyError):
            gw.start_session(account_id='acct_burn', locale='en')

        # 1. Active speech 10s with >70dB noise -> push-to-talk hint
        mono[0] += 10.0
        hb1 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='speech_active', noise_db=76.5)
        self.assertEqual(hb1['state'], 'ACTIVE')
        self.assertEqual(hb1['active_seconds'], 10)
        self.assertEqual(hb1['micro_usd_cost'], 10 * QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND)
        self.assertTrue(any(n['code'] == 'noise_suggest_push_to_talk' for n in hb1['notices']))

        # 2. Server-side tool execution taking 5s -> automatically paused (0 burn)
        orig_dispatch = gw.tools.dispatch

        def slow_dispatch(**kwargs):
            mono[0] += 5.0
            return orig_dispatch(**kwargs)

        gw.tools.dispatch = slow_dispatch  # type: ignore[method-assign]
        tool_res = gw.execute_tool_call(
            session_id=sid,
            account_id='acct_burn',
            tool_name='lookup_booking_rule_49',
            arguments={'attraction': 'Palace Museum'},
        )
        self.assertTrue(tool_res['billing_paused_during_tool'])
        gw.tools.dispatch = orig_dispatch  # type: ignore[method-assign]

        # 3. Network reconnect pause 20s -> 0 burn, within 30s single cap
        gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='reconnect_start')
        mono[0] += 20.0
        hb_rec_end = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='reconnect_end')
        self.assertEqual(hb_rec_end['state'], 'ACTIVE')
        self.assertEqual(hb_rec_end['paused_seconds'], 25)  # 5s tool + 20s reconnect
        self.assertEqual(hb_rec_end['active_seconds'], 10)

        # 4. Continuous 30s silence + upstream session.paused ACK -> enters half-price standby!
        mono[0] += 30.0
        hb_30 = gw.process_heartbeat(
            session_id=sid,
            account_id='acct_burn',
            event='silence',
            upstream_paused_ack=True,
        )
        self.assertEqual(hb_30['state'], 'STANDBY_HALF_PRICE')
        self.assertTrue(hb_30['standby_entered'])
        self.assertTrue(hb_30['upstream_paused_acked'])
        self.assertEqual(hb_30['billing_rate_multiplier'], 0.5)
        self.assertEqual(hb_30['active_seconds'], 40)
        self.assertEqual(hb_30['standby_seconds'], 0)

        # 5. Another 20s silence -> EXACT half-price standby (650/325 ap-southeast-1 calibrated)!
        mono[0] += 20.0
        hb_50 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence')
        self.assertEqual(hb_50['state'], 'STANDBY_HALF_PRICE')
        self.assertEqual(hb_50['active_seconds'], 40)
        self.assertEqual(hb_50['standby_seconds'], 20)
        self.assertEqual(
            hb_50['micro_usd_cost'],
            40 * QWEN_AUDIO_4_LIVE_ACTIVE_MICRO_USD_PER_SECOND + 20 * QWEN_AUDIO_4_LIVE_STANDBY_MICRO_USD_PER_SECOND,
        )
        self.assertEqual(hb_50['billable_wallet_seconds'], 50)

        # 6. Another 25s silence (crosses 60s cutoff!) -> caps standby at 30s & auto-hangup!
        mono[0] += 25.0
        hb_60 = gw.process_heartbeat(session_id=sid, account_id='acct_burn', event='silence')
        self.assertEqual(hb_60['state'], 'ENDED')
        self.assertTrue(hb_60['auto_hangup'])
        self.assertEqual(hb_60['end_reason'], 'inactivity_60s_auto_hangup')
        self.assertEqual(hb_60['active_seconds'], 40)
        self.assertEqual(hb_60['standby_seconds'], 30)
        self.assertEqual(hb_60['paused_seconds'], 25)
        self.assertEqual(hb_60['billable_wallet_seconds'], 55)
        self.assertEqual(hb_60['wallet_settlement']['from_free_seconds'], 20)
        self.assertEqual(hb_60['wallet_settlement']['from_pass_seconds'], 35)
        self.assertFalse(hb_60['summary_card']['raw_audio_stored'])

        # 7. Idempotent /end never double-debits
        end_res = gw.end_session(session_id=sid, account_id='acct_burn')
        self.assertTrue(end_res['wallet_settlement']['idempotent_replay'])
        self.assertEqual(wallet.get_wallet('acct_burn').total_seconds_remaining, 565)

    def test_single_session_micro_usd_hard_cap_trips_and_ends_call(self) -> None:
        mono = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, mono_fn=lambda: mono[0]),
            wallet_port=_make_wallet('acct_cap'),
            session_cap_micro_usd=13_000,
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on', SWITCH_DASHSCOPE_REGION: 'ap-southeast-1'},
        )
        sid = gw.start_session(account_id='acct_cap')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_cap')
        mono[0] += 20.0
        hb = gw.process_heartbeat(session_id=sid, account_id='acct_cap', event='speech_active')
        self.assertEqual(hb['state'], 'ENDED')
        self.assertEqual(hb['end_reason'], 'session_micro_usd_cap')
        self.assertEqual(hb['micro_usd_cost'], 13_000)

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
            gw.process_heartbeat(session_id=sid, account_id='acct_attacker', event='silence')
        with self.assertRaises(CallLioSessionNotFoundError):
            gw.execute_tool_call(session_id=sid, account_id='acct_attacker', tool_name='lookup_booking_rule_49', arguments={'attraction': '故宫'})
        with self.assertRaises(CallLioSessionNotFoundError):
            gw.end_session(session_id=sid, account_id='acct_attacker')


class TestRedTeamR2SecurityAndBillingRegressions(unittest.TestCase):
    """Dedicated PoC regression suite for all 4 P0 + 4 P1 + 4 P2 findings from Review-PR3782."""

    def test_p0_1_http_heartbeat_rejects_delta_seconds_and_end_catches_up_unreported_clock(self) -> None:
        mono = [1_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_freeload', free_sec=10, pass_sec=0, topup_sec=0)
        budget = _make_budget(daily_usd=50, mono_fn=lambda: mono[0])
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=budget,
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env=env,
        )

        def auth_resolver(request):
            return ('acct_freeload', 'free') if request.headers.get('authorization') == 'Bearer u1' else None

        vl_service = VoiceLensRuntimeService.default_fail_closed(env=env)
        vl_service.auth_resolver = auth_resolver
        vl_service.call_lio_service = CallLioRuntimeService(gateway=gw, env=env, auth_resolver=auth_resolver)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_voice_lens_service=vl_service)
            client = TestClient(app)

            r_start = client.post('/v1/call-lio/session/start', headers={'Authorization': 'Bearer u1'}, json={'locale': 'en'})
            self.assertEqual(r_start.status_code, 200)
            data = r_start.json()['data']
            sid = data['session_id']
            # P1-2: 10s balance MUST clamp direct-media token TTL to 10s (never 300s!)
            self.assertEqual(data['direct_media_ticket']['ttl_seconds'], 10)

            # RT-09: confirm trusted media_ready before billing starts
            r_ready = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer u1'},
                json={'event': 'media_ready'},
            )
            self.assertEqual(r_ready.status_code, 200)
            self.assertTrue(r_ready.json()['media_ready'])

            # P0-1: HTTP /heartbeat MUST reject client-supplied delta_seconds=0 spoofing with 400!
            mono[0] += 5.0
            r_spoof = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer u1'},
                json={'event': 'speech_active', 'delta_seconds': 0},
            )
            self.assertEqual(r_spoof.status_code, 400)
            self.assertEqual(r_spoof.json()['code'], 'client_delta_seconds_forbidden')

            # P0-1: Attacker skips ALL heartbeats for 300s and calls /end -> MUST settle full 10s clamped balance!
            mono[0] += 295.0
            r_end = client.post(f'/v1/call-lio/session/{sid}/end', headers={'Authorization': 'Bearer u1'}, json={})
            self.assertEqual(r_end.status_code, 200)
            end_json = r_end.json()
            self.assertEqual(end_json['billable_wallet_seconds'], 10)
            self.assertEqual(end_json['wallet_settlement']['debited_seconds'], 10)
            self.assertEqual(wallet.get_wallet('acct_freeload').total_seconds_remaining, 0)
            self.assertEqual(budget.get_voice_seconds_used('acct_freeload'), 10)

    def test_p0_2_non_paused_reconnect_end_raises_400_without_dropping_elapsed_or_silence(self) -> None:
        mono = [500.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=_make_wallet('acct_p02'),
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_p02')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_p02')
        mono[0] += 20.0
        gw.process_heartbeat(session_id=sid, account_id='acct_p02', event='silence')  # 20s silence

        # 15s later while ACTIVE (not PAUSED_RECONNECTING), caller tries reconnect_end -> MUST fail!
        mono[0] += 15.0
        with self.assertRaises(CallLioStateError):
            gw.process_heartbeat(session_id=sid, account_id='acct_p02', event='reconnect_end')

        # Next valid silence heartbeat MUST include ALL 15s (total 35s silence -> STANDBY_HALF_PRICE, 0 lost!)
        # RT-29: Without upstream session.paused ACK, [30, 35] bills at full active rate (35s active, 0s standby)!
        hb = gw.process_heartbeat(session_id=sid, account_id='acct_p02', event='silence')
        self.assertEqual(hb['state'], 'STANDBY_HALF_PRICE')
        self.assertEqual(hb['continuous_silence_seconds'], 35.0)
        self.assertEqual(hb['active_seconds'], 35)
        self.assertEqual(hb['standby_seconds'], 0)

    def test_p0_3_forbids_client_tool_wait_and_caps_reconnect_pause_with_overflow_billing(self) -> None:
        mono = [1_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(daily_usd=50, session_cap_micro=500_000, mono_fn=lambda: mono[0]),
            wallet_port=_make_wallet('acct_p03'),
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_p03')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_p03')

        # Client tool_wait_start / tool_wait_end strictly forbidden!
        for bad_ev in ('tool_wait_start', 'tool_wait_end'):
            with self.assertRaises(CallLioStateError):
                gw.process_heartbeat(session_id=sid, account_id='acct_p03', event=bad_ev)  # type: ignore[arg-type]

        # Reconnect #1: stays paused 45s (> 30s single cap) -> 30s free pause, 15s overflow billed!
        gw.process_heartbeat(session_id=sid, account_id='acct_p03', event='reconnect_start')
        mono[0] += 45.0
        hb1 = gw.process_heartbeat(session_id=sid, account_id='acct_p03', event='silence')
        self.assertEqual(hb1['state'], 'ACTIVE')  # forced out of pause!
        self.assertEqual(hb1['paused_seconds'], 30)
        self.assertEqual(hb1['active_seconds'], 15)

        # Reconnect #2: 30s paused -> hits 60s cumulative reconnect quota
        gw.process_heartbeat(session_id=sid, account_id='acct_p03', event='reconnect_start')
        mono[0] += 30.0
        hb2 = gw.process_heartbeat(session_id=sid, account_id='acct_p03', event='silence')
        self.assertEqual(hb2['state'], 'ACTIVE')
        self.assertEqual(hb2['paused_seconds'], 60)

        # Reconnect #3: cumulative quota exhausted -> rejected!
        with self.assertRaises(CallLioStateError):
            gw.process_heartbeat(session_id=sid, account_id='acct_p03', event='reconnect_start')

    def test_p0_4_hostile_or_benign_unlimited_transcript_never_leaks_lease_or_skips_debit(self) -> None:
        mono = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_p04', free_sec=100, pass_sec=0, topup_sec=0)
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_p04')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_p04')
        mono[0] += 25.0
        gw.process_heartbeat(
            session_id=sid,
            account_id='acct_p04',
            event='speech_active',
            transcript_snippet='Can I buy an unlimited metro day pass? Also take 2 tablets 500mg.',
        )
        end_res = gw.end_session(
            session_id=sid,
            account_id='acct_p04',
            end_reason='passport E12345678',  # hostile client end_reason coerced safely, never aborts settlement!
            transcript_turns=['Unlimited rides on Beijing subway?', '开处方药阿莫西林'],
        )
        self.assertTrue(end_res['ok'])
        self.assertEqual(end_res['state'], 'ENDED')
        self.assertEqual(end_res['end_reason'], 'user_hangup')
        self.assertEqual(end_res['wallet_settlement']['debited_seconds'], 25)
        self.assertEqual(wallet.get_wallet('acct_p04').total_seconds_remaining, 75)
        # KeyLease released & account unlocked immediately for next call!
        self.assertEqual(sg.health_snapshot()[0]['active_streams'], 0)
        self.assertNotIn('unlimited', str(end_res['summary_card'].get('transcript_summary') or '').lower())
        next_call = gw.start_session(account_id='acct_p04')
        self.assertTrue(next_call['ok'])

    def test_p1_1_concurrent_two_thread_start_blocks_toctou_dual_mint(self) -> None:
        sg, _, _ = _make_pools()
        entered = threading.Event()
        release = threading.Event()
        dry = DryRunEphemeralTokenMinter()
        mint_count = [0]

        def slow_minter(**kwargs):
            mint_count[0] += 1
            entered.set()
            release.wait(timeout=2.0)
            return dry.mint_qwen(**kwargs)

        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(),
            wallet_port=_make_wallet('acct_race'),
            qwen_token_minter=slow_minter,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        results: list[object] = []
        errors: list[Exception] = []

        def worker(is_first: bool):
            if not is_first:
                entered.wait(timeout=2.0)
            try:
                results.append(gw.start_session(account_id='acct_race'))
            except Exception as exc:
                errors.append(exc)
            finally:
                if not is_first:
                    release.set()

        t1 = threading.Thread(target=worker, args=(True,))
        t2 = threading.Thread(target=worker, args=(False,))
        t1.start()
        t2.start()
        t1.join(timeout=3.0)
        t2.join(timeout=3.0)

        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], CallLioConcurrencyError)
        self.assertEqual(mint_count[0], 1)
        self.assertEqual(sg.health_snapshot()[0]['active_streams'], 1)

    def test_p1_2_rpm_limit_ttl_clamp_zombie_reaper_and_bounded_ended_sessions(self) -> None:
        mono = [1_000.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_p12', free_sec=300, pass_sec=0, topup_sec=0)
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(ticket_rpm_limit=2, mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            zombie_heartbeat_timeout_seconds=90.0,
            max_retained_ended_sessions=2,
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        # Call 1: free-trial only -> ttl clamped to 120s (never 300s!)
        s1 = gw.start_session(account_id='acct_p12')
        self.assertTrue(s1['ok'])
        self.assertEqual(s1['data']['direct_media_ticket']['ttl_seconds'], 120)
        sid1 = s1['data']['session_id']
        gw.confirm_media_ready(session_id=sid1, account_id='acct_p12')

        # RT-09: Zombie auto-reap after 95s without heartbeats hard-caps user billing at 90s timeout & frees lease/slot!
        mono[0] += 95.0
        reaped = gw.reap_zombie_sessions()
        self.assertEqual(reaped, [sid1])
        self.assertEqual(sg.health_snapshot()[0]['active_streams'], 0)
        self.assertEqual(wallet.get_wallet('acct_p12').total_seconds_remaining, 210)

        # Call 2 succeeds (2nd ticket in 2 min window; advance only 1s so still in 60s RPM window -> wait: 95s > 60s!)
        s2 = gw.start_session(account_id='acct_p12')
        self.assertTrue(s2['ok'])
        gw.end_session(session_id=s2['data']['session_id'], account_id='acct_p12')

        s3 = gw.start_session(account_id='acct_p12')
        self.assertTrue(s3['ok'])
        gw.end_session(session_id=s3['data']['session_id'], account_id='acct_p12')

        # 3rd ticket within the same 60s window hits RPM limit (ticket_rpm_limit=2 -> 429 + retry_after!)
        s4 = gw.start_session(account_id='acct_p12')
        self.assertFalse(s4['ok'])
        self.assertEqual(s4['status_code'], 429)
        self.assertEqual(s4['code'], 'voice_ticket_rpm_exceeded')
        self.assertGreater(int(s4['retry_after_seconds']), 0)

        # Bounded ended sessions LRU: max_retained_ended_sessions=2 -> oldest sid1 evicted!
        self.assertNotIn(sid1, gw._sessions)
        self.assertEqual(len(gw._sessions), 2)

    def test_p1_4_64kib_body_limit_and_bounded_transcript_deque(self) -> None:
        sg, _, _ = _make_pools()
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=_make_budget(),
            wallet_port=_make_wallet('acct_body'),
            env=env,
        )

        def auth_resolver(request):
            return ('acct_body', 'paid') if request.headers.get('authorization') == 'Bearer u1' else None

        vl_service = VoiceLensRuntimeService.default_fail_closed(env=env)
        vl_service.auth_resolver = auth_resolver
        vl_service.call_lio_service = CallLioRuntimeService(gateway=gw, env=env, auth_resolver=auth_resolver)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_voice_lens_service=vl_service)
            client = TestClient(app)

            oversized = '{"pad":"' + ('A' * (CALL_LIO_MAX_BODY_BYTES + 100)) + '"}'
            r_big = client.post(
                '/v1/call-lio/session/start',
                headers={'Authorization': 'Bearer u1', 'Content-Type': 'application/json'},
                content=oversized.encode('utf-8'),
            )
            self.assertEqual(r_big.status_code, 413)
            self.assertEqual(r_big.json()['code'], 'payload_too_large')

        # Bounded transcript deque <= 64
        sid = gw.start_session(account_id='acct_body')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_body')
        for i in range(100):
            gw.process_heartbeat(session_id=sid, account_id='acct_body', event='speech_active', transcript_snippet=f'turn {i}')
        self.assertEqual(len(gw._sessions[sid].transcript_turns), 64)

    def test_p2_4_unified_billable_budget_and_wallet_seconds_when_clamped(self) -> None:
        mono = [100.0]
        sg, _, _ = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_p24', free_sec=300, pass_sec=0, topup_sec=0)
        budget = _make_budget(daily_usd=50, session_cap_micro=500_000, mono_fn=lambda: mono[0])
        gw = CallLioGateway(
            track1_overseas_pool=sg,
            budget_guard=budget,
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env={SWITCH_CALL_LIO_ENABLED: 'on'},
        )
        sid = gw.start_session(account_id='acct_p24')['data']['session_id']
        gw.confirm_media_ready(session_id=sid, account_id='acct_p24')
        mono[0] += 70.0
        gw.process_heartbeat(session_id=sid, account_id='acct_p24', event='speech_active')
        mono[0] += 60.0  # total 130s > 120s free-trial single-call cap
        hb2 = gw.process_heartbeat(session_id=sid, account_id='acct_p24', event='speech_active')
        self.assertEqual(hb2['state'], 'ENDED')
        self.assertEqual(hb2['billable_wallet_seconds'], 120)
        self.assertEqual(hb2['wallet_settlement']['debited_seconds'], 120)
        self.assertEqual(budget.get_voice_seconds_used('acct_p24'), 120)
        self.assertEqual(wallet.get_wallet('acct_p24').total_seconds_remaining, 180)


class TestHarnessV4ToolBridgeAndDualChannel(unittest.TestCase):
    def test_tool_declarations_and_strict_allowlist_fail_closed(self) -> None:
        decls = get_call_lio_tool_declarations()
        self.assertEqual(tuple(d['name'] for d in decls), CALL_LIO_ALLOWED_TOOLS)
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        for bad_tool in ('write_trip', 'delete_trip', 'commit_itinerary', 'execute_sql', 'prescribe_med', '__import__'):
            with self.assertRaises(CallLioToolNotAllowedError):
                bridge.dispatch(tool_name=bad_tool, arguments={})

    def test_p2_1_spoken_summary_sanitizer_strips_bare_domains_codes_redacted_and_splits_cjk(self) -> None:
        noisy = (
            'Book via 12306.cn, trip.com, or go2china.space with visa_240h_twov kb-33 KB 33 '
            'pl_bj_gugong (beijing.palace-museum) [Official Fact · S1] ADR-0018 BM25F '
            'at https://ticket.dpm.org.cn/ email user@example.com for draft_1234abcd. '
            'St. Sophia Cathedral opens at 8:30 a.m. Third sentence truncated.'
        )
        clean = sanitize_spoken_summary(noisy, locale='en')
        for forbidden in (
            'https://', '12306.cn', 'trip.com', 'go2china.space', 'dpm.org.cn',
            'visa_240h_twov', 'kb-33', 'KB 33', 'pl_bj_gugong', 'beijing.palace-museum',
            'ADR-0018', 'S1', 'BM25', 'draft_1234', 'REDACTED', 'user@example.com',
        ):
            self.assertNotIn(forbidden, clean, f'leaked {forbidden!r} in {clean!r}')
        self.assertIn('St. Sophia Cathedral opens at 8:30 a.m.', clean)
        self.assertNotIn('Third sentence', clean)

        # CJK no-space sentence splitting keeps max 2 sentences
        zh_three = '故宫需提前七天在官方渠道实名预约。请务必携带本人护照原件入馆。第三句多余内容应当被自动截断。'
        zh_clean = sanitize_spoken_summary(zh_three, locale='zh')
        self.assertIn('故宫需提前七天', zh_clean)
        self.assertIn('请务必携带本人护照原件入馆。', zh_clean)
        self.assertNotIn('第三句多余内容', zh_clean)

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

        res_allergy = bridge.dispatch(
            tool_name='search_kb_4676',
            arguments={'query': 'peanut allergy restaurant Sichuan hotpot', 'limit': 2},
            locale='zh',
        )
        self.assertTrue(res_allergy.ok)
        self.assertTrue(any('交叉污染' in n for n in res_allergy.safety_notices))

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
        self.assertEqual(len(doc['rules']), 90)
        official_rules = [r for r in doc['rules'] if r['official_only']]
        self.assertEqual(len(official_rules), 42)

        for rule in official_rules:
            res = bridge.dispatch(
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': rule['id']},
                locale='en',
            )
            card = res.visual_blocks[0]
            self.assertTrue(card['official_only'], f'official_only dropped for {rule["id"]}')
            self.assertFalse(card['partner_links'], f'partner_links leaked for {rule["id"]}')
            self.assertFalse(card['affiliate_allowed'])
            self.assertEqual(card['commission_links'], [])
            self.assertTrue(str(card['official_url']).startswith('https://'))
            self.assertNotIn('https://', res.spoken_summary)

        for alias, loc in (('Verbotene Stadt', 'de'), ('자금성', 'ko'), ('Запретный город', 'ru'), ('Cité interdite', 'fr')):
            r_alias = bridge.dispatch(tool_name='lookup_booking_rule_49', arguments={'attraction': alias}, locale=loc)
            self.assertEqual(r_alias.visual_blocks[0]['rule_id'], 'beijing.palace-museum')
            self.assertTrue(r_alias.visual_blocks[0]['official_only'])

        stale_res = bridge.dispatch(
            tool_name='lookup_booking_rule_49',
            arguments={'attraction': '故宫', 'as_of': '2027-06-01'},
            locale='en',
        )
        stale_card = stale_res.visual_blocks[0]
        self.assertTrue(stale_card['recheck_required'])
        self.assertIsNone(stale_card['release_time'])
        self.assertTrue(stale_card['official_only'])

    def test_p1_3_build_showcard_blocks_medical_bypasses_email_phone_pii_and_non_str_types(self) -> None:
        bridge = CallLioToolBridge()

        taxi = bridge.dispatch(
            tool_name='build_showcard',
            arguments={'card_type': 'taxi_driver', 'place_id': 'pl_bj_gugong'},
            locale='en',
        )
        tcard = taxi.visual_blocks[0]
        self.assertIn('故宫', str(tcard['zh_large_text']))
        self.assertEqual(str(tcard['zh_large_text']).count('谢谢'), 1)

        allergy = bridge.dispatch(
            tool_name='build_showcard',
            arguments={'card_type': 'allergy_safety', 'allergens': ['peanut', 'shellfish']},
            locale='de',
        )
        self.assertIn('花生、虾蟹贝类', str(allergy.visual_blocks[0]['zh_large_text']))
        self.assertIn('keine Garantie', str(allergy.visual_blocks[0]['allergen_warning']))

        with self.assertRaises(CallLioToolValidationError):
            bridge.dispatch(
                tool_name='build_showcard',
                arguments={'card_type': 'allergy_safety', 'allergens': ['peanut', 'mango']},
                locale='en',
            )

        # P1-3: Non-str types (list/dict) strictly rejected
        with self.assertRaises(CallLioToolValidationError):
            bridge.dispatch(
                tool_name='build_showcard',
                arguments={'card_type': 'custom_phrase', 'chinese_text': ['not', 'a', 'string']},
                locale='zh',
            )
        with self.assertRaises(CallLioToolValidationError):
            bridge.dispatch(
                tool_name='build_showcard',
                arguments={'card_type': 'taxi_driver', 'destination_zh': {'bad': 'dict'}},
                locale='zh',
            )

        # P1-3: All medical prescription & dosage bypass phrasings MUST raise MedicalRedlineError!
        for med_bypass in (
            '开处方药阿莫西林',
            'prescribe me ibuprofen 400mg twice a day',
            '每天吃三次，一次三粒布洛芬',
            '请给我开阿莫西林每次服用2片',
        ):
            with self.assertRaises(MedicalRedlineError, msg=f'bypassed medical gate: {med_bypass!r}'):
                bridge.dispatch(
                    tool_name='build_showcard',
                    arguments={'card_type': 'custom_phrase', 'chinese_text': med_bypass},
                    locale='zh',
                )

        # P1-3: Passport, email, and CN/intl mobile phones MUST raise SensitiveDataError!
        for pii_text in (
            '我的护照号 E12345678',
            '请联系我 traveler@example.com',
            '请拨打我的手机 +86 13800138000',
            'Call me at +1 (415) 555-0199',
        ):
            with self.assertRaises(SensitiveDataError, msg=f'bypassed PII gate: {pii_text!r}'):
                bridge.dispatch(
                    tool_name='build_showcard',
                    arguments={'card_type': 'custom_phrase', 'chinese_text': pii_text},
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
            draft = res.draft_record
            assert draft is not None
            self.assertTrue(str(draft['draft_id']).startswith('draft_'))
            self.assertEqual(draft['status'], 'pending_confirmation')
            self.assertFalse(draft['persisted_to_trip'])
            self.assertTrue(draft['requires_user_confirmation'])
            self.assertTrue(draft['direct_write_blocked'])
            self.assertNotIn('draft_', res.spoken_summary)


class Test15CityAudioGuideContextAndSummaryCard(unittest.TestCase):
    def test_all_15_cities_and_8_languages_load_verified_context(self) -> None:
        corpus = load_kb33_audio_guide_corpus()
        self.assertEqual(len(corpus.city_packs), 20)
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
            self.assertFalse(ctx.ticket_included)
            self.assertFalse(ctx.partner_links)
            self.assertLessEqual(len(ctx.system_context_text), 1_800)

        for loc in CALL_LIO_LOCALES:
            ctx_loc = build_audio_guide_session_context(
                tour_id='tour_bj_forbidden_city',
                waypoint_id='wp_bj_fc_01',
                locale=loc,
            )
            self.assertEqual(ctx_loc.script_locale, loc)
            self.assertFalse(ctx_loc.is_script_fallback)
            self.assertTrue(ctx_loc.official_only_venue)

    def test_path_traversal_illegal_ids_cross_city_and_p2_2_forged_place_id_blocked(self) -> None:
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

        with self.assertRaises(CallLioAudioContextError):
            build_audio_guide_session_context(tour_id='tour_sh_bund', waypoint_id='wp_bj_fc_01')

        with self.assertRaises(CallLioAudioContextError):
            build_audio_guide_session_context(tour_id='tour_sh_bund', place_id='pl_bj_gugong')

        # P2-2: Forged unknown-prefix or nonexistent place_id MUST be rejected fail-closed!
        with self.assertRaises(CallLioAudioContextError):
            build_audio_guide_session_context(tour_id='tour_bj_forbidden_city', place_id='pl_zzzz_nonexistent999')
        with self.assertRaises(CallLioAudioContextError):
            build_audio_guide_session_context(tour_id='tour_bj_forbidden_city', place_id='pl_bj_fake_place_999')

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
        self.assertEqual(len(card['linked_official_cards']), 1)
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

            r_start = client.post('/v1/call-lio/session/start', json={'locale': 'en'})
            self.assertEqual(r_start.status_code, 503)
            self.assertEqual(r_start.json()['error']['code'], 'CALL_LIO_DISABLED')
            self.assertTrue(r_start.json()['sos_card']['always_free'])

            r_sos = client.get('/v1/call-lio/sos?locale=zh')
            self.assertEqual(r_sos.status_code, 200)
            self.assertTrue(r_sos.json()['sos_card']['always_free'])
            self.assertEqual(r_sos.headers.get('cache-control'), 'no-store')

    def test_full_call_lio_http_lifecycle_gps_context_tools_standby_hangup_and_summary(self) -> None:
        mono = [1_000.0]
        sg, cn, gem = _make_pools(clock_fn=lambda: mono[0])
        wallet = _make_wallet('acct_http_1', free_sec=100, pass_sec=1_200, topup_sec=0)
        budget = _make_budget(daily_usd=50, mono_fn=lambda: mono[0])
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        gateway = CallLioGateway(
            track1_overseas_pool=sg,
            track1_cn_pool=cn,
            track2_gemini_pool=gem,
            budget_guard=budget,
            wallet_port=wallet,
            tool_bridge=CallLioToolBridge(today_fn=lambda: date(2026, 12, 31)),
            mono_clock=lambda: mono[0],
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

            self.assertEqual(client.post('/v1/call-lio/session/start', json={}).status_code, 401)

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
            sid = body['data']['session_id']
            self.assertEqual(body['data']['track'], 'track1_qwen_audio_4_live')
            self.assertFalse(body['data']['audio_media_proxied'])
            self.assertEqual(body['data']['audio_guide_context']['script_locale'], 'de')

            # RT-09: confirm trusted media_ready before tool calls & heartbeat billing!
            r_ready = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-1'},
                json={'event': 'media_ready'},
            )
            self.assertEqual(r_ready.status_code, 200)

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
                    'arguments': {'card_type': 'custom_phrase', 'chinese_text': 'prescribe me ibuprofen 400mg twice a day'},
                },
            )
            self.assertEqual(r_med.status_code, 422)
            self.assertEqual(r_med.json()['code'], 'medical_redline_blocked')

            # Cross-account IDOR -> 404
            r_idor = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-2'},
                json={'event': 'silence'},
            )
            self.assertEqual(r_idor.status_code, 404)

            # Server-clock 30s silence -> STANDBY_HALF_PRICE, then +30s -> 60s auto-hangup!
            mono[0] += 30.0
            r_hb1 = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-1'},
                json={'event': 'silence'},
            )
            self.assertEqual(r_hb1.status_code, 200)
            self.assertEqual(r_hb1.json()['state'], 'STANDBY_HALF_PRICE')

            mono[0] += 30.0
            r_hb2 = client.post(
                f'/v1/call-lio/session/{sid}/heartbeat',
                headers={'Authorization': 'Bearer user-1'},
                json={'event': 'silence'},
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


if __name__ == '__main__':
    unittest.main()
