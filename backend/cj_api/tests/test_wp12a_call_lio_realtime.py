"""Plan C WP-12a Comprehensive Regression & Red-Team Verification Suite.

Covers all 6 hard acceptance criteria (zero external paid API spend; $0 local tests):
  1. RT-06: Main `app.py` mounting (`POST /v1/voice/call-lio/ticket`, `WS /api-ws/v1/live`, `/v1/call-lio/*`)
            with real JWT `auth_resolver` (401 fail-closed), real `VoiceWalletPort` balance check (402),
            RFC 6455 HTTP `token` subprotocol auth (query credentials rejected 4001, replay rejected 4001),
            strict fail-closed production mode (zero silent DryRun fallback), and `media.ready` emitted
            ONLY AFTER real upstream Realtime Adapter handshake succeeds (upstream failure -> `session.error`,
            0s billed, wallet lease released, zero fake `media.ready`).
  2. Qwen4 Slot 8 Pluggable Beijing Realtime Adapter + Rolling Long-Call Context Compression:
            Default `cn-beijing` (`wss://dashscope.aliyuncs.com/api-ws/v1/realtime`, ¥1.50/¥6.00/¥4.50/¥12.00
            per 1M), parameterized `ap-southeast-1` (`wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime`,
            650/325 micro-USD/s), zero DeepSeek; 3-model registry (`qwen-audio-3.1-realtime-flash` default
            with `smart_turn`, `qwen3.8-omni-flash-realtime` camera+voice, `qwen-audio-4-live` hot-swap);
            upstream `session.paused`/`session.resumed` ACK forwarding to RT-29 billing; active upstream
            disconnect on 90s heartbeat timeout or balance exhaustion; 160-turn long-call compression hard
            character ceiling with permanent pinned destinations/entities/allergens/medical safety.
  3. RT-07: Unified 5-class visual card JSON schemas (`place_info_card`, `booking_rule_card`, `showcard`,
            `trip_draft_card`, `safety_notice` + top-level `safety_notices`) 1:1 aligned with iOS
            `LioCallLioTransport.swift`, verified both directly and over live WS `tool.call` -> `tool.result`.
  4. RT-26 + RT-04: Full 8-language (`zh/en/fr/ja/ru/es/ko/de`) structured booking spoken summaries
            (not_required / booking_or_on_site / required, localized 7 weekdays, `open_on_public_holidays`,
            official-only 0% commission without self-contradiction) + stale `recheck_required` ZERO old
            release-time/window/limit leakage in both spoken output and `booking_rule_card`.
  5. RT-05: Full 8-language voice safety declarations with regional emergency numbers (China mainland `120`,
            Hong Kong / Macau `999`), dedicated anti-truncation budget reservation (0% clipped even with
            3,000-char body), expired/off-domain top-1 KB gating on pharmacy queries, and visual `safety_notices`.
  6. RT-27: Empirical asyncio event-loop non-blocking verification via `run_in_threadpool` across ALL
            Call Lio HTTP routes (`/ticket`, `/session/start`, `/heartbeat`, `/tool-call`, `/end`).
"""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import os
import re
import struct
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from cj_api.app import create_app
from cj_api.call_lio_audio_context import (
    RollingCallContextCompressor,
    compose_voice_reply_with_reserved_safety,
    get_voice_medical_safety_declaration,
    resolve_voice_emergency_number,
)
from cj_api.call_lio_config import (
    CALL_LIO_DEFAULT_DASHSCOPE_REGION,
    CALL_LIO_DEFAULT_REALTIME_MODEL,
    CALL_LIO_HOT_SWAP_REALTIME_MODEL,
    CALL_LIO_LOCALES,
    CALL_LIO_OMNI_REALTIME_MODEL,
    CALL_LIO_REALTIME_MODEL_REGISTRY,
    CALL_LIO_REGIONAL_REALTIME_CONFIG,
    CALL_LIO_TICKET_PATH,
    CALL_LIO_WS_LIVE_PATH,
    CALL_LIO_WS_SUBPROTOCOL,
    CallLioComplianceError,
    InMemoryVoiceWalletService,
    SWITCH_CALL_LIO_DASHSCOPE_REGION,
    SWITCH_CALL_LIO_ENABLED,
    SWITCH_CALL_LIO_REALTIME_MODEL,
    build_call_lio_upstream_realtime_url,
    is_valid_ws_subprotocol_token,
    normalize_call_lio_vad_mode,
    resolve_call_lio_dashscope_region,
    resolve_call_lio_realtime_model,
)
from cj_api.call_lio_gateway import (
    CallLioGateway,
    CallLioPersistenceRequiredError,
    CallLioUpstreamUnavailableError,
    CallLioWSTicketError,
    DashScopeRealtimeWSAdapter,
    extract_call_lio_ws_ticket,
)
from cj_api.call_lio_routes import CallLioRuntimeService
from cj_api.call_lio_tools import (
    CallLioToolBridge,
    build_safety_notice_card,
    sanitize_spoken_summary,
)
from cj_api.voice_lens_budget import VoiceLensBudgetConfig, VoiceLensBudgetGuard
from cj_api.voice_wallet import VoiceLotRecord, VoiceWalletSnapshot


NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def _seed_wallet(
    account_id: str = 'local:https://auth.g2c.test:user-1',
    *,
    free_sec: int = 300,
    pass_sec: int = 1_200,
    topup_sec: int = 600,
) -> InMemoryVoiceWalletService:
    wallet = InMemoryVoiceWalletService()
    with wallet._lock:
        if pass_sec > 0:
            wallet._lots_by_id[f'lot_pass_{account_id}'] = VoiceLotRecord(
                lot_id=f'lot_pass_{account_id}',
                account_id=account_id,
                bucket='trip_pass',
                source_type='trip_pass_grant',
                source_ledger_id=f'vl_pass_{account_id}',
                apple_transaction_id=None,
                entitlement_id=f'ent_{account_id}',
                initial_seconds=pass_sec,
                remaining_seconds=pass_sec,
                expires_at=NOW + timedelta(days=30),
                revoked_at=None,
                created_at=NOW,
                updated_at=NOW,
            )
        if topup_sec > 0:
            wallet._lots_by_id[f'lot_topup_{account_id}'] = VoiceLotRecord(
                lot_id=f'lot_topup_{account_id}',
                account_id=account_id,
                bucket='iap_topup',
                source_type='iap_topup',
                source_ledger_id=f'vl_topup_{account_id}',
                apple_transaction_id=f'tx_{account_id}',
                entitlement_id=None,
                initial_seconds=topup_sec,
                remaining_seconds=topup_sec,
                expires_at=None,
                revoked_at=None,
                created_at=NOW,
                updated_at=NOW,
            )
        wallet._wallets[account_id] = VoiceWalletSnapshot(
            account_id=account_id,
            free_seconds_remaining=free_sec,
            pass_seconds_remaining=pass_sec,
            topup_seconds_remaining=topup_sec,
            free_expires_at=None,
            pass_expires_at=(NOW + timedelta(days=30)) if pass_sec > 0 else None,
            topup_expires_at=None,
            free_trial_granted_at=NOW if free_sec > 0 else None,
            updated_at=NOW,
        )
    return wallet


def _make_budget(daily_usd: int = 50, mono_fn=None) -> VoiceLensBudgetGuard:
    kwargs = {'mono_fn': mono_fn} if mono_fn is not None else {}
    return VoiceLensBudgetGuard(
        VoiceLensBudgetConfig(
            voice_daily_budget_micro_usd=daily_usd * 1_000_000,
            lens_daily_budget_micro_usd=10_000_000,
            gemini_daily_sublimit_micro_usd=int(daily_usd * 1_000_000 * 0.25),
            per_session_cap_micro_usd=180_000,
            ticket_rpm_limit=30,
        ),
        **kwargs,
    )


@dataclass
class _FakePrincipal:
    issuer: str
    subject: str


@dataclass
class _FakeDecision:
    allowed: bool
    principal: _FakePrincipal | None


class _FakeJWTAdmissionChecker:
    """Simulates real cj_auth.admission.AdmissionChecker with strict token validation."""

    def __init__(self, valid_tokens: dict[str, tuple[str, str]]) -> None:
        self._valid_tokens = dict(valid_tokens)
        self.checked_tokens: list[str] = []

    def check(self, token: str) -> _FakeDecision:
        self.checked_tokens.append(token)
        hit = self._valid_tokens.get(token)
        if hit is None:
            return _FakeDecision(allowed=False, principal=None)
        return _FakeDecision(allowed=True, principal=_FakePrincipal(issuer=hit[0], subject=hit[1]))


class _StubRealtimeUpstreamAdapter:
    """Explicitly injected test upstream Realtime Adapter (never used automatically in production)."""

    def __init__(
        self,
        *,
        model: str = CALL_LIO_DEFAULT_REALTIME_MODEL,
        region: str = CALL_LIO_DEFAULT_DASHSCOPE_REGION,
        fail_connect: bool = False,
        scripted_events: list[dict[str, object]] | None = None,
    ) -> None:
        self._model = model
        self._region = region
        self.fail_connect = fail_connect
        self.connected = False
        self.closed = False
        self.close_reason: str | None = None
        self.received_audio: list[str] = []
        self.committed_count = 0
        self.interrupted_count = 0
        self.pause_requested = 0
        self.resume_requested = 0
        self.tool_outputs: list[tuple[str, str]] = []
        self.context_updates: list[str] = []
        self.vad_updates: list[str] = []
        self._queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
        for ev in (scripted_events or []):
            self._queue.put_nowait(ev)

    @property
    def model_id(self) -> str:
        return self._model

    @property
    def region(self) -> str:
        return self._region

    @property
    def upstream_url(self) -> str:
        return build_call_lio_upstream_realtime_url(region=self._region, model=self._model)

    async def connect(self) -> dict[str, object]:
        if self.fail_connect:
            raise CallLioUpstreamUnavailableError('upstream_connect_failed', 'simulated upstream handshake failure')
        self.connected = True
        return {'media_ready': True, 'model': self._model, 'region': self._region}

    async def send_audio_pcm16(self, pcm16_b64: str) -> None:
        self.received_audio.append(pcm16_b64)

    async def commit_audio(self) -> None:
        self.committed_count += 1

    async def interrupt(self) -> None:
        self.interrupted_count += 1

    async def send_camera_frame(self, image_b64: str, mime_type: str = 'image/jpeg') -> None:
        del image_b64, mime_type

    async def update_context(self, instructions: str) -> None:
        self.context_updates.append(instructions)

    async def update_vad_mode(self, vad_mode: str) -> None:
        self.vad_updates.append(vad_mode)

    async def send_tool_output(self, call_id: str, output_json: str) -> None:
        self.tool_outputs.append((call_id, output_json))

    async def request_pause(self) -> None:
        self.pause_requested += 1

    async def request_resume(self) -> None:
        self.resume_requested += 1

    def push_event(self, ev: dict[str, object] | None) -> None:
        self._queue.put_nowait(ev)

    async def receive_event(self) -> dict[str, object] | None:
        return await self._queue.get()

    async def close(self, reason: str = 'normal') -> None:
        self.closed = True
        self.close_reason = reason
        try:
            self._queue.put_nowait(None)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 1. RT-06: Main App Mounting, Real JWT Auth, 402 Balance, RFC 6455 & media.ready ACK
# ---------------------------------------------------------------------------


class TestRT06MainAppAuthTicketAndLiveWS(unittest.TestCase):
    def test_main_app_mounts_real_jwt_auth_and_forbids_production_dry_run_fallback(self) -> None:
        acct = 'local:https://auth.g2c.test:traveler-jwt-1'
        checker = _FakeJWTAdmissionChecker({'valid-jwt-token': ('https://auth.g2c.test', 'traveler-jwt-1')})
        wallet = _seed_wallet(acct, free_sec=300, pass_sec=0, topup_sec=0)

        class _FakeWalletServices:
            def __init__(self, w):
                self.wallet = w
                self.apple_jws_verifier = None
                self.env_provider = lambda: os.environ
                self.clock = lambda: NOW
                self.catalog = None
                self.auth_verifier = None

        env_on = {'CJ_ENV': 'local', SWITCH_CALL_LIO_ENABLED: 'on'}
        with patch.dict(os.environ, env_on, clear=False):
            for key in ('CJ_DASHSCOPE_CN_API_KEY', 'CJ_DASHSCOPE_API_KEY', 'DASHSCOPE_API_KEY', 'CJ_DASHSCOPE_INTL_API_KEY'):
                os.environ.pop(key, None)
            app = create_app(
                _v4_turns_auth_checker=checker,
                _voice_wallet_services=_FakeWalletServices(wallet),
            )
            client = TestClient(app)

            # 1) Missing or invalid JWT -> strictly 401 (no bare pass-through!)
            self.assertEqual(client.post(CALL_LIO_TICKET_PATH, json={'lang': 'en'}).status_code, 401)
            self.assertEqual(
                client.post(
                    CALL_LIO_TICKET_PATH,
                    headers={'Authorization': 'Bearer forged-token'},
                    json={'lang': 'en'},
                ).status_code,
                401,
            )

            # 2) Valid JWT but NO real DashScope API key in production -> fail-closed 503 (ZERO DryRun fake ticket!)
            r_no_key = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer valid-jwt-token'},
                json={'lang': 'en', 'vad_mode': 'semantic_vad'},
            )
            self.assertEqual(r_no_key.status_code, 503)
            self.assertEqual(r_no_key.json()['code'], 'service_unavailable')
            self.assertEqual(r_no_key.headers.get('cache-control'), 'no-store')
            self.assertIn('valid-jwt-token', checker.checked_tokens)

            # 3) Legacy /v1/call-lio/session/start in production mode also fails closed without DryRun
            r_legacy = client.post(
                '/v1/call-lio/session/start',
                headers={'Authorization': 'Bearer valid-jwt-token'},
                json={'locale': 'en', 'pool_region': 'cn_mainland'},
            )
            self.assertEqual(r_legacy.status_code, 503)

    def test_ticket_402_insufficient_balance_and_rfc6455_contract_alignment(self) -> None:
        acct_empty = 'local:https://auth.g2c.test:broke'
        acct_paid = 'local:https://auth.g2c.test:paid'
        checker = _FakeJWTAdmissionChecker({
            'tok-broke': ('https://auth.g2c.test', 'broke'),
            'tok-paid': ('https://auth.g2c.test', 'paid'),
        })
        wallet = _seed_wallet(acct_paid, free_sec=0, pass_sec=900, topup_sec=300)
        # Seed broke wallet explicitly with 0s
        with wallet._lock:
            wallet._wallets[acct_empty] = VoiceWalletSnapshot(
                account_id=acct_empty,
                free_seconds_remaining=0,
                pass_seconds_remaining=0,
                topup_seconds_remaining=0,
                free_expires_at=None,
                pass_expires_at=None,
                topup_expires_at=None,
                free_trial_granted_at=None,
                updated_at=NOW,
            )

        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        gw = CallLioGateway(
            budget_guard=_make_budget(),
            wallet_port=wallet,
            env=env,
            production_mode=True,
            realtime_adapter_factory=lambda **kw: _StubRealtimeUpstreamAdapter(model=kw['model'], region=kw['region']),
        )
        call_lio_svc = CallLioRuntimeService(gateway=gw, env=env)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=call_lio_svc)
            client = TestClient(app)

            # Insufficient wallet balance -> strict HTTP 402 + free SOS card
            r_402 = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-broke'},
                json={'lang': 'en', 'vad_mode': 'hold_to_talk'},
            )
            self.assertEqual(r_402.status_code, 402)
            self.assertEqual(r_402.json()['code'], 'insufficient_balance')
            self.assertEqual(r_402.json()['remaining_seconds'], 0)
            self.assertTrue(r_402.json()['sos_card']['always_free'])
            self.assertEqual(r_402.headers.get('cache-control'), 'no-store')

            # Funded wallet -> 200 matching iOS LioCallLioLiveTransportClient.parseTicketResponseData 1:1
            r_ok = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-paid'},
                json={'lang': 'zh', 'vad_mode': 'hold_to_talk'},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.headers.get('cache-control'), 'no-store')
            body = r_ok.json()
            self.assertTrue(str(body['session_id']).startswith('vs_'))
            self.assertEqual(body['track'], CALL_LIO_DEFAULT_REALTIME_MODEL)
            self.assertEqual(body['model'], CALL_LIO_DEFAULT_REALTIME_MODEL)
            self.assertEqual(body['provider_region'], 'dashscope_cn')
            self.assertEqual(body['dashscope_region'], 'cn-beijing')
            self.assertEqual(body['ws_subprotocol'], CALL_LIO_WS_SUBPROTOCOL)
            self.assertEqual(body['remaining_seconds'], 1_200)
            self.assertEqual(body['vad_mode'], 'push_to_talk')
            self.assertTrue(is_valid_ws_subprotocol_token(body['ticket']))
            self.assertTrue(body['ws_url'].startswith('wss://') or body['ws_url'].startswith('ws://127.0.0.1'))
            self.assertNotIn('ticket=', body['ws_url'])
            self.assertNotIn('token=', body['ws_url'])

    def test_ws_rejects_query_credentials_and_ticket_replay(self) -> None:
        acct = 'local:https://auth.g2c.test:ws-sec'
        checker = _FakeJWTAdmissionChecker({'tok-sec': ('https://auth.g2c.test', 'ws-sec')})
        wallet = _seed_wallet(acct, free_sec=300, pass_sec=0, topup_sec=0)
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        adapter = _StubRealtimeUpstreamAdapter(scripted_events=[])
        gw = CallLioGateway(
            budget_guard=_make_budget(),
            wallet_port=wallet,
            env=env,
            production_mode=True,
            realtime_adapter_factory=lambda **kw: adapter,
        )
        call_lio_svc = CallLioRuntimeService(gateway=gw, env=env)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=call_lio_svc)
            client = TestClient(app)

            r_ticket = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-sec'},
                json={'lang': 'en'},
            )
            self.assertEqual(r_ticket.status_code, 200)
            ticket = r_ticket.json()['ticket']

            # Query-string ticket/token MUST be rejected fail-closed with 4001!
            for bad_q in (f'ticket={ticket}', f'token={ticket}', 'access_token=abc', 'api_key=sk-1', 'authorization=x', 'key=1'):
                with self.assertRaises(Exception):
                    with client.websocket_connect(
                        f'{CALL_LIO_WS_LIVE_PATH}?{bad_q}',
                        subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{ticket}'],
                    ):
                        pass

            # First valid Sec-WebSocket-Protocol connect succeeds and consumes ticket
            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{ticket}'],
            ) as ws:
                ev = ws.receive_json()
                self.assertEqual(ev['type'], 'media.ready')
                self.assertTrue(ev['media_ready'])
                ws.send_json({'type': 'session.close', 'reason': 'user_hangup'})

            # Second connect replaying the SAME single-use ticket MUST be rejected!
            with self.assertRaises(Exception):
                with client.websocket_connect(
                    CALL_LIO_WS_LIVE_PATH,
                    subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{ticket}'],
                ):
                    pass

    def test_ws_upstream_connect_failure_emits_session_error_zero_media_ready_and_zero_debit(self) -> None:
        acct = 'local:https://auth.g2c.test:ws-fail'
        checker = _FakeJWTAdmissionChecker({'tok-fail': ('https://auth.g2c.test', 'ws-fail')})
        wallet = _seed_wallet(acct, free_sec=300, pass_sec=0, topup_sec=0)
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        failing_adapter = _StubRealtimeUpstreamAdapter(fail_connect=True)
        gw = CallLioGateway(
            budget_guard=_make_budget(),
            wallet_port=wallet,
            env=env,
            production_mode=True,
            realtime_adapter_factory=lambda **kw: failing_adapter,
        )
        call_lio_svc = CallLioRuntimeService(gateway=gw, env=env)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=call_lio_svc)
            client = TestClient(app)

            r_ticket = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-fail'},
                json={'lang': 'en'},
            )
            self.assertEqual(r_ticket.status_code, 200)
            ticket = r_ticket.json()['ticket']

            received: list[dict[str, object]] = []
            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{ticket}'],
            ) as ws:
                received.append(ws.receive_json())

            # MUST receive session.error with media_ready=False, billed_seconds=0, and ZERO media.ready!
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]['type'], 'session.error')
            self.assertFalse(received[0]['media_ready'])
            self.assertEqual(received[0]['billed_seconds'], 0)
            self.assertFalse(any(ev.get('type') == 'media.ready' for ev in received))
            # ZERO seconds debited from wallet & lease released so user can retry immediately!
            self.assertEqual(wallet.get_wallet(acct).total_seconds_remaining, 300)
            r_retry = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-fail'},
                json={'lang': 'en'},
            )
            self.assertEqual(r_retry.status_code, 200)

    def test_ws_full_duplex_audio_upstream_pause_ack_tool_cards_and_watchdog_disconnect(self) -> None:
        acct = 'local:https://auth.g2c.test:ws-live'
        checker = _FakeJWTAdmissionChecker({'tok-live': ('https://auth.g2c.test', 'ws-live')})
        wallet = _seed_wallet(acct, free_sec=0, pass_sec=1_200, topup_sec=0)
        mono = [1_000.0]
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        pcm_down = base64.b64encode(b'\x01\x02' * 40).decode('ascii')
        adapter = _StubRealtimeUpstreamAdapter(
            scripted_events=[
                {'type': 'audio.delta', 'pcm16_b64': pcm_down, 'sample_rate': 24_000, 'response_id': 'resp_1'},
                {'type': 'session.paused', 'half_rate': True, 'upstream_acked': True},
                {'type': 'session.resumed', 'upstream_acked': True},
                {
                    'type': 'tool.call',
                    'call_id': 'tc_1',
                    'tool_name': 'lookup_booking_rule_49',
                    'arguments': {'attraction': 'beijing.palace-museum', 'as_of': '2026-12-31'},
                },
            ]
        )
        gw = CallLioGateway(
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            tool_bridge=CallLioToolBridge(today_fn=lambda: date(2026, 12, 31)),
            mono_clock=lambda: mono[0],
            env=env,
            production_mode=True,
            realtime_adapter_factory=lambda **kw: adapter,
        )
        call_lio_svc = CallLioRuntimeService(gateway=gw, env=env, ws_watchdog_interval_seconds=0.2)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=call_lio_svc)
            client = TestClient(app)

            r_ticket = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-live'},
                json={'lang': 'en'},
            )
            self.assertEqual(r_ticket.status_code, 200)
            ticket = r_ticket.json()['ticket']

            events: list[dict[str, object]] = []
            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{ticket}'],
            ) as ws:
                # 1. Receive media.ready AFTER real upstream handshake
                ev_ready = ws.receive_json()
                self.assertEqual(ev_ready['type'], 'media.ready')
                self.assertTrue(ev_ready['media_ready'])
                self.assertTrue(adapter.connected)

                # 2. Send uplink PCM16 + commit + interrupt
                pcm_up = base64.b64encode(b'\x00\x01' * 160).decode('ascii')
                ws.send_json({'type': 'audio.append', 'pcm16_b64': pcm_up})
                ws.send_json({'type': 'audio.commit'})
                ws.send_json({'type': 'audio.interrupt'})

                # Collect frames until tool.result arrives
                for _ in range(12):
                    ev = ws.receive_json()
                    events.append(ev)
                    if ev.get('type') == 'tool.result':
                        break

                # Trigger 90s heartbeat timeout watchdog -> must actively disconnect upstream!
                mono[0] += 95.0
                for _ in range(4):
                    ev = ws.receive_json()
                    events.append(ev)
                    if ev.get('type') == 'session.error':
                        break

            ev_types = [e.get('type') for e in events]
            self.assertIn('audio.delta', ev_types)
            self.assertIn('audio.clear', ev_types)
            self.assertIn('session.paused', ev_types)
            self.assertIn('session.standby', ev_types)
            self.assertIn('session.resumed', ev_types)
            self.assertIn('tool.start', ev_types)
            self.assertIn('tool.result', ev_types)
            self.assertIn('session.error', ev_types)
            self.assertTrue(adapter.closed)
            self.assertGreaterEqual(len(adapter.received_audio), 1)
            self.assertEqual(adapter.committed_count, 1)
            self.assertEqual(adapter.interrupted_count, 1)
            self.assertEqual(len(adapter.tool_outputs), 1)


# ---------------------------------------------------------------------------
# 2. Qwen4 Slot 8 Pluggable Beijing/SG Registry + Long-Call Compression
# ---------------------------------------------------------------------------


class TestQwen4Slot8RegistryAndLongCallCompression(unittest.TestCase):
    def test_slot8_three_models_beijing_default_singapore_parameterized_and_zero_deepseek(self) -> None:
        self.assertEqual(resolve_call_lio_dashscope_region({}), 'cn-beijing')
        self.assertEqual(resolve_call_lio_dashscope_region({SWITCH_CALL_LIO_DASHSCOPE_REGION: 'ap-southeast-1'}), 'ap-southeast-1')
        self.assertEqual(resolve_call_lio_realtime_model({}), 'qwen-audio-3.1-realtime-flash')
        self.assertEqual(
            resolve_call_lio_realtime_model({SWITCH_CALL_LIO_REALTIME_MODEL: 'qwen3.8-omni-flash-realtime'}),
            'qwen3.8-omni-flash-realtime',
        )
        self.assertEqual(
            resolve_call_lio_realtime_model({SWITCH_CALL_LIO_REALTIME_MODEL: 'qwen-audio-4-live'}),
            'qwen-audio-4-live',
        )

        # Verify all 3 Slot 8 models are registered with expected capabilities
        self.assertEqual(
            set(CALL_LIO_REALTIME_MODEL_REGISTRY.keys()),
            {CALL_LIO_DEFAULT_REALTIME_MODEL, CALL_LIO_OMNI_REALTIME_MODEL, CALL_LIO_HOT_SWAP_REALTIME_MODEL},
        )
        flash_spec = CALL_LIO_REALTIME_MODEL_REGISTRY[CALL_LIO_DEFAULT_REALTIME_MODEL]
        self.assertTrue(flash_spec.supports_smart_turn)
        self.assertTrue(flash_spec.supports_audio_text_dual_out)
        self.assertFalse(flash_spec.supports_camera_frames)
        self.assertEqual(flash_spec.status, 'live')

        omni_spec = CALL_LIO_REALTIME_MODEL_REGISTRY[CALL_LIO_OMNI_REALTIME_MODEL]
        self.assertTrue(omni_spec.supports_camera_frames)
        self.assertEqual(omni_spec.status, 'live')

        qwen4_spec = CALL_LIO_REALTIME_MODEL_REGISTRY[CALL_LIO_HOT_SWAP_REALTIME_MODEL]
        self.assertEqual(qwen4_spec.status, 'reserved_hot_swap')

        # Upstream URLs: Beijing default vs Singapore parameterized
        self.assertEqual(
            build_call_lio_upstream_realtime_url(region='cn-beijing', model='qwen-audio-3.1-realtime-flash'),
            'wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash',
        )
        self.assertEqual(
            build_call_lio_upstream_realtime_url(region='cn-beijing', model='qwen3.8-omni-flash-realtime'),
            'wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime',
        )
        self.assertEqual(
            build_call_lio_upstream_realtime_url(region='ap-southeast-1', model='qwen-audio-3.1-realtime-flash'),
            'wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash',
        )

        # Published Beijing & Singapore rate tables
        bj_cfg = CALL_LIO_REGIONAL_REALTIME_CONFIG['cn-beijing']
        self.assertEqual(bj_cfg.currency, 'CNY')
        self.assertEqual(str(bj_cfg.text_input_per_1m), '1.50')
        self.assertEqual(str(bj_cfg.audio_input_per_1m), '6.00')
        self.assertEqual(str(bj_cfg.text_output_per_1m), '4.50')
        self.assertEqual(str(bj_cfg.audio_output_per_1m), '12.00')

        sg_cfg = CALL_LIO_REGIONAL_REALTIME_CONFIG['ap-southeast-1']
        self.assertEqual(sg_cfg.currency, 'USD')
        self.assertEqual(sg_cfg.active_micro_usd_per_second, 650)
        self.assertEqual(sg_cfg.standby_micro_usd_per_second, 325)

        # DeepSeek or unlisted models/regions MUST fail closed!
        for bad_model in ('deepseek-chat', 'deepseek-realtime', 'gpt-4o-realtime'):
            with self.assertRaises(CallLioComplianceError):
                resolve_call_lio_realtime_model(explicit_model=bad_model)
        with self.assertRaises(CallLioComplianceError):
            resolve_call_lio_dashscope_region(explicit_region='us-west-1')

        # DashScopeRealtimeWSAdapter rejects empty API key fail-closed & configures smart_turn
        with self.assertRaises(CallLioUpstreamUnavailableError):
            DashScopeRealtimeWSAdapter(api_key='   ')
        adapter_bj = DashScopeRealtimeWSAdapter(
            api_key='sk-test-local-only',
            region='cn-beijing',
            model='qwen-audio-3.1-realtime-flash',
            vad_mode='semantic_vad',
        )
        upd = adapter_bj.build_session_update_payload()
        self.assertTrue(upd['session']['turn_detection']['smart_turn'])  # type: ignore[index]
        self.assertEqual(normalize_call_lio_vad_mode('hold_to_talk'), 'push_to_talk')

    def test_rolling_long_call_context_compression_hard_bounds_and_permanent_pins(self) -> None:
        comp = RollingCallContextCompressor(
            locale='en',
            recent_window_turns=6,
            max_summary_chars=500,
            max_total_chars=1_600,
        )
        comp.pin_destination('Beijing')
        comp.pin_itinerary_entity('The Palace Museum')
        comp.pin_allergen('peanut')
        comp.pin_allergen('shellfish')
        comp.pin_medical_safety('non_clinical_boundary(emergency:120)', emergency_number='120')

        # Simulate a 60-minute call with 160 verbose dialogue turns
        for i in range(1, 161):
            speaker = 'user' if i % 2 == 1 else 'assistant'
            comp.append_turn(
                speaker,  # type: ignore[arg-type]
                f'Turn {i}: Asking detailed walking directions, metro exits, food recommendations, and ticket timings around Beijing landmarks.',
            )

        ctx = comp.render_context()
        self.assertEqual(ctx.total_turns_ingested, 160)
        self.assertEqual(ctx.compressed_turns_count, 154)
        self.assertLessEqual(len(ctx.recent_turns), 6)
        # Hard ceiling strictly enforced — ZERO input-token snowball!
        self.assertLessEqual(ctx.char_count, 1_600)
        self.assertLessEqual(len(ctx.summary_text), 500)
        # Permanent pinned constraints NEVER evicted even after 160 turns!
        self.assertIn('Beijing', ctx.rendered_text)
        self.assertIn('The Palace Museum', ctx.rendered_text)
        self.assertIn('peanut', ctx.rendered_text)
        self.assertIn('shellfish', ctx.rendered_text)
        self.assertIn('120', ctx.rendered_text)
        # Newest raw turn is still present verbatim
        self.assertIn('Turn 160', ctx.rendered_text)


# ---------------------------------------------------------------------------
# 3. RT-07: Unified 5-Class Visual Cards 1:1 Parity with iOS LioCallLioTransport
# ---------------------------------------------------------------------------


class TestRT07UnifiedFiveClassVisualCards(unittest.TestCase):
    def test_all_five_visual_card_classes_match_ios_transport_schema_field_by_field(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))

        # 1) place_info_card
        res_place = bridge.dispatch(tool_name='lookup_place_125c', arguments={'place_id': 'pl_bj_gugong'}, locale='en')
        c_place = res_place.visual_blocks[0]
        self.assertEqual(c_place['block_kind'], 'place_info_card')
        self.assertEqual(c_place['kind'], 'place_info_card')
        self.assertEqual(c_place['id'], 'pl_bj_gugong')
        for key in ('place_id', 'title', 'name_zh', 'name_en', 'city', 'address_zh', 'address_en', 'nearest_metro', 'hours_zh', 'intro', 'official_url', 'official_only'):
            self.assertIn(key, c_place)

        # 2) booking_rule_card
        res_book = bridge.dispatch(tool_name='lookup_booking_rule_49', arguments={'attraction': 'beijing.palace-museum'}, locale='en')
        c_book = res_book.visual_blocks[0]
        self.assertEqual(c_book['block_kind'], 'booking_rule_card')
        self.assertEqual(c_book['kind'], 'booking_rule_card')
        self.assertEqual(c_book['id'], 'beijing.palace-museum')
        for key in ('rule_id', 'venue_name', 'requirement', 'closed_weekdays', 'open_on_public_holidays', 'official_only', 'recheck_required', 'official_url'):
            self.assertIn(key, c_book)

        # 3) showcard (allergy + taxi)
        res_show = bridge.dispatch(
            tool_name='build_showcard',
            arguments={'card_type': 'allergy_safety', 'allergens': ['peanut', 'shellfish']},
            locale='fr',
        )
        c_show = res_show.visual_blocks[0]
        self.assertEqual(c_show['block_kind'], 'showcard')
        self.assertEqual(c_show['kind'], 'showcard')
        self.assertTrue(str(c_show['id']).startswith('showcard_allergy_'))
        self.assertEqual(c_show['category'], 'allergy')
        self.assertEqual(c_show['chinese_main'], c_show['zh_large_text'])
        self.assertNotEqual(c_show['localized_meaning'], c_show['chinese_main'])
        self.assertIn('Arachide', str(c_show['localized_meaning']))
        self.assertIsNotNone(c_show['caution_note'])
        self.assertGreaterEqual(len(res_show.safety_notices), 1)

        # 4) trip_draft_card
        res_draft = bridge.dispatch(
            tool_name='propose_trip_draft',
            arguments={'action': 'add_stop', 'day_index': 3, 'title': 'Temple of Heaven', 'time_slot': 'morning'},
            locale='ja',
        )
        c_draft = res_draft.visual_blocks[0]
        self.assertEqual(c_draft['block_kind'], 'trip_draft_card')
        self.assertEqual(c_draft['kind'], 'trip_draft_card')
        self.assertEqual(c_draft['id'], c_draft['draft_id'])
        self.assertEqual(c_draft['status'], 'pending_confirmation')
        self.assertFalse(c_draft['persisted_to_trip'])
        self.assertIn('3日目', str(c_draft['summary']))
        self.assertGreaterEqual(len(c_draft['changes']), 1)  # type: ignore[arg-type]

        # 5) safety_notice + top-level safety_notices
        c_safety = build_safety_notice_card(
            [get_voice_medical_safety_declaration('de', emergency_number='120')],
            locale='de',
            emergency_number='120',
        )
        self.assertEqual(c_safety['block_kind'], 'safety_notice')
        self.assertEqual(c_safety['kind'], 'safety_notice')
        self.assertTrue(str(c_safety['id']).startswith('safety_notice_'))
        self.assertEqual(c_safety['emergency_number'], '120')
        self.assertIn('120', str(c_safety['summary']))


# ---------------------------------------------------------------------------
# 4. RT-26 + RT-04: 8-Lang Structured Booking Spoken & Stale Anti-Leak
# ---------------------------------------------------------------------------


class TestRT26BookingSpoken8LangAndStaleAntiLeak(unittest.TestCase):
    def test_not_required_venue_all_8_langs_zero_false_required_and_zero_english_weekday_leak(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        expected_tuesday = {
            'zh': '周二',
            'en': 'Tuesday',
            'fr': 'mardi',
            'ja': '火曜',
            'ru': 'вторник',
            'es': 'martes',
            'ko': '화요일',
            'de': 'Dienstag',
        }
        expected_holiday = {
            'zh': '法定节假日照常开放',
            'en': 'open on public holidays',
            'fr': 'ouvert les jours fériés',
            'ja': '祝日は開館',
            'ru': 'открыто в государственные праздники',
            'es': 'abierto en festivos oficiales',
            'ko': '공휴일 정상 개관',
            'de': 'an Feiertagen geöffnet',
        }
        for loc in CALL_LIO_LOCALES:
            res = bridge.dispatch(
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': 'shanghai.shanghai-museum-east'},
                locale=loc,
            )
            spoken = res.spoken_summary
            self.assertNotIn('requires advance booking', spoken.lower(), f'false advance booking in {loc}: {spoken!r}')
            if loc != 'en':
                self.assertNotIn('tuesday', spoken.lower(), f'English weekday leaked into {loc}: {spoken!r}')
            self.assertIn(expected_tuesday[loc].lower(), spoken.lower(), f'missing localized Tuesday in {loc}: {spoken!r}')
            self.assertIn(expected_holiday[loc].lower(), spoken.lower(), f'missing holiday exception in {loc}: {spoken!r}')
            # Zero self-contradiction on not_required + official_only venue
            self.assertNotIn('仅支持官方渠道直接实名预约', spoken)

    def test_stale_booking_rule_leaks_zero_old_release_times_windows_or_limits_across_8_langs(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2027, 2, 6))
        old_time_re = re.compile(r'\b\d{1,2}:\d{2}\b|\b(?:7|15)\s+days?\b|提前\s*(?:7|15)\s*天')
        for venue_id in ('beijing.palace-museum', 'xiamen.gulangyu-ferry'):
            for loc in CALL_LIO_LOCALES:
                res = bridge.dispatch(
                    tool_name='lookup_booking_rule_49',
                    arguments={'attraction': venue_id, 'as_of': '2027-02-06'},
                    locale=loc,
                )
                card = res.visual_blocks[0]
                self.assertTrue(card['recheck_required'], f'expected stale on 2027-02-06 for {venue_id}')
                self.assertIsNone(card['window_days'])
                self.assertIsNone(card['release_time'])
                self.assertEqual(card['closed_weekdays'], [])
                self.assertIsNone(card['open_on_public_holidays'])
                self.assertEqual(card['limits'], [])
                self.assertEqual(card['notes'], [])
                self.assertIsNone(
                    old_time_re.search(res.spoken_summary),
                    f'leaked stale schedule in {loc} for {venue_id}: {res.spoken_summary!r}',
                )

    def test_booking_or_on_site_and_required_venues_across_all_8_langs(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2026, 12, 31))
        for loc in CALL_LIO_LOCALES:
            res_req = bridge.dispatch(
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': 'beijing.palace-museum'},
                locale=loc,
            )
            self.assertIn('7', res_req.spoken_summary, f'missing 7-day window in {loc}: {res_req.spoken_summary!r}')
            self.assertIn('20:00', res_req.spoken_summary, f'missing 20:00 release time in {loc}: {res_req.spoken_summary!r}')
            self.assertTrue(res_req.visual_blocks[0]['official_only'])

            # Also verify a booking_or_on_site venue (Summer Palace)
            res_onsite = bridge.dispatch(
                tool_name='lookup_booking_rule_49',
                arguments={'attraction': 'beijing.summer-palace'},
                locale=loc,
            )
            self.assertTrue(res_onsite.ok)
            self.assertEqual(res_onsite.visual_blocks[0]['block_kind'], 'booking_rule_card')
            self.assertNotIn('monday', res_onsite.spoken_summary.lower() if loc != 'en' else '')


# ---------------------------------------------------------------------------
# 5. RT-05: 8-Lang Voice Safety (120 Mainland / 999 HK-Macau) Anti-Truncation
# ---------------------------------------------------------------------------


class TestRT05VoiceSafetyEmergencyNumberAntiTruncation(unittest.TestCase):
    def test_all_8_langs_mainland_120_and_hk_macau_999_never_truncated(self) -> None:
        self.assertEqual(resolve_voice_emergency_number('cold medicine in Beijing', city='beijing'), '120')
        self.assertEqual(resolve_voice_emergency_number('pharmacy in Hong Kong', city='hongkong'), '999')
        self.assertEqual(resolve_voice_emergency_number('澳门药店感冒药'), '999')

        verbose_body = ' '.join([f'Detailed travel guidance sentence number {i} with lots of context.' for i in range(40)])
        self.assertGreater(len(verbose_body), 2_000)

        for loc in CALL_LIO_LOCALES:
            # Mainland 120
            decl_120 = get_voice_medical_safety_declaration(loc, emergency_number='120')
            self.assertIn('120', decl_120)
            composed_120 = compose_voice_reply_with_reserved_safety(
                verbose_body,
                locale=loc,
                mandatory_safety_tail=decl_120,
            )
            self.assertIn(decl_120, composed_120, f'120 safety declaration clipped in {loc}')
            sanitized_120 = sanitize_spoken_summary(verbose_body, locale=loc, mandatory_safety_tail=decl_120)
            self.assertIn('120', sanitized_120)
            self.assertIn(decl_120, sanitized_120)

            # HK / Macau 999
            decl_999 = get_voice_medical_safety_declaration(loc, emergency_number='999')
            self.assertIn('999', decl_999)
            sanitized_999 = sanitize_spoken_summary(verbose_body, locale=loc, mandatory_safety_tail=decl_999)
            self.assertIn('999', sanitized_999)
            self.assertIn(decl_999, sanitized_999)

    def test_search_kb_4676_pharmacy_8_langs_blocks_expired_offdomain_and_keeps_120_and_999(self) -> None:
        bridge = CallLioToolBridge(today_fn=lambda: date(2027, 2, 6))
        pharmacy_queries = {
            'zh': '药店感冒药发烧怎么办',
            'en': 'pharmacy cold medicine fever in Beijing',
            'fr': 'pharmacie médicament rhume fièvre',
            'ja': '薬局で風邪薬と発熱について聞きたい',
            'ru': 'аптека лекарство от простуды и температуры',
            'es': 'farmacia medicamento resfriado fiebre',
            'ko': '약국 감기약 해열제 문의',
            'de': 'Apotheke Medikament Erkältung Fieber',
        }
        for loc, q in pharmacy_queries.items():
            res = bridge.dispatch(
                tool_name='search_kb_4676',
                arguments={'query': q, 'as_of': '2027-02-06'},
                locale=loc,
            )
            self.assertIn('120', res.spoken_summary, f'missing 120 in spoken_summary for {loc}: {res.spoken_summary!r}')
            self.assertTrue(any('120' in n for n in res.safety_notices), f'missing 120 in safety_notices for {loc}')
            self.assertNotIn('清华', res.spoken_summary)
            self.assertNotIn('Tsinghua', res.spoken_summary)
            self.assertTrue(any(b.get('block_kind') == 'safety_notice' for b in res.visual_blocks))

            # Hong Kong pharmacy query -> MUST carry 999 in both spoken_summary and safety_notices!
            res_hk = bridge.dispatch(
                tool_name='search_kb_4676',
                arguments={'query': q, 'city': 'hongkong', 'as_of': '2027-02-06'},
                locale=loc,
            )
            self.assertIn('999', res_hk.spoken_summary, f'missing 999 in HK spoken_summary for {loc}: {res_hk.spoken_summary!r}')
            self.assertTrue(any('999' in n for n in res_hk.safety_notices), f'missing 999 in HK safety_notices for {loc}')


# ---------------------------------------------------------------------------
# 6. RT-27: Empirical Threadpool Non-Blocking Across All Call Lio HTTP Routes
# ---------------------------------------------------------------------------


class TestRT27AsyncThreadpoolNonBlocking(unittest.TestCase):
    def test_all_call_lio_http_routes_offload_blocking_work_off_event_loop(self) -> None:
        loop_thread_id = threading.get_ident()
        observed_threads: dict[str, int] = {}

        class _SlowBlockingGateway(CallLioGateway):
            def issue_live_ws_ticket(self, **kwargs):
                observed_threads['ticket'] = threading.get_ident()
                time.sleep(0.20)
                return super().issue_live_ws_ticket(**kwargs)

            def start_session(self, **kwargs):
                observed_threads['start'] = threading.get_ident()
                time.sleep(0.20)
                return super().start_session(**kwargs)

            def process_heartbeat(self, **kwargs):
                observed_threads['heartbeat'] = threading.get_ident()
                time.sleep(0.20)
                return super().process_heartbeat(**kwargs)

            def execute_tool_call(self, **kwargs):
                observed_threads['tool_call'] = threading.get_ident()
                time.sleep(0.20)
                return super().execute_tool_call(**kwargs)

            def end_session(self, **kwargs):
                observed_threads['end'] = threading.get_ident()
                time.sleep(0.20)
                return super().end_session(**kwargs)

        acct = 'local:https://auth.g2c.test:async-1'
        checker = _FakeJWTAdmissionChecker({'tok-async': ('https://auth.g2c.test', 'async-1')})
        wallet = _seed_wallet(acct, free_sec=300, pass_sec=1_200, topup_sec=0)
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        gw = _SlowBlockingGateway(
            budget_guard=_make_budget(),
            wallet_port=wallet,
            env=env,
            production_mode=False,
            realtime_adapter_factory=lambda **kw: _StubRealtimeUpstreamAdapter(),
        )
        call_lio_svc = CallLioRuntimeService(gateway=gw, env=env)

        async def _run() -> None:
            nonlocal loop_thread_id
            loop_thread_id = threading.get_ident()
            with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
                app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=call_lio_svc)
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8000') as ac:
                    headers = {'Authorization': 'Bearer tok-async'}
                    # Warm up ASGI router & threadpool before timing
                    self.assertEqual((await ac.get('/v1/probe')).status_code, 200)

                    async def _assert_non_blocking(coro):
                        t0 = time.perf_counter()
                        req_task = asyncio.create_task(coro)
                        await asyncio.sleep(0.01)
                        probe_t0 = time.perf_counter()
                        probe_res = await ac.get('/v1/probe')
                        probe_ms = (time.perf_counter() - probe_t0) * 1000.0
                        res = await req_task
                        total_ms = (time.perf_counter() - t0) * 1000.0
                        self.assertEqual(probe_res.status_code, 200)
                        # If event loop were blocked by time.sleep(0.20), probe_ms would be >= 180ms!
                        self.assertLess(probe_ms, 100.0, f'event loop blocked! probe took {probe_ms:.1f}ms (total {total_ms:.1f}ms)')
                        return res

                    # 1. POST /v1/voice/call-lio/ticket
                    r_tkt = await _assert_non_blocking(ac.post(CALL_LIO_TICKET_PATH, headers=headers, json={'lang': 'en'}))
                    self.assertEqual(r_tkt.status_code, 200)
                    sid = r_tkt.json()['session_id']

                    # 2. POST /v1/call-lio/session/{sid}/heartbeat
                    r_hb = await _assert_non_blocking(
                        ac.post(f'/v1/call-lio/session/{sid}/heartbeat', headers=headers, json={'event': 'media_ready'})
                    )
                    self.assertEqual(r_hb.status_code, 200)

                    # 3. POST /v1/call-lio/session/{sid}/tool-call
                    r_tool = await _assert_non_blocking(
                        ac.post(
                            f'/v1/call-lio/session/{sid}/tool-call',
                            headers=headers,
                            json={'tool_name': 'lookup_place_125c', 'arguments': {'place_id': 'pl_bj_gugong'}},
                        )
                    )
                    self.assertEqual(r_tool.status_code, 200)

                    # 4. POST /v1/call-lio/session/{sid}/end
                    r_end = await _assert_non_blocking(
                        ac.post(f'/v1/call-lio/session/{sid}/end', headers=headers, json={'end_reason': 'user_hangup'})
                    )
                    self.assertEqual(r_end.status_code, 200)

                    # 5. POST /v1/call-lio/session/start
                    r_start = await _assert_non_blocking(
                        ac.post('/v1/call-lio/session/start', headers=headers, json={'locale': 'en', 'pool_region': 'cn_mainland'})
                    )
                    # Pool not configured -> 503 fallback, still ran in threadpool!
                    self.assertIn(r_start.status_code, (200, 503))

        asyncio.run(_run())
        for route_name in ('ticket', 'start', 'heartbeat', 'tool_call', 'end'):
            self.assertIn(route_name, observed_threads)
            self.assertNotEqual(
                observed_threads[route_name],
                loop_thread_id,
                f'route {route_name} executed on asyncio event loop thread!',
            )


# ---------------------------------------------------------------------------
# 7. PR #3809 Red-Team R1 Adversarial Regression Suite (2 P0 + 5 P1 + 5 P2)
# ---------------------------------------------------------------------------


def _build_server_ws_frame(*, fin: bool, opcode: int, payload: bytes) -> bytes:
    """Build an unmasked server-to-client RFC 6455 frame for testing DashScopeRealtimeWSAdapter."""
    b0 = (0x80 if fin else 0x00) | (opcode & 0x0F)
    length = len(payload)
    if length < 126:
        return bytes([b0, length]) + payload
    if length < 65_536:
        return bytes([b0, 126]) + struct.pack('!H', length) + payload
    return bytes([b0, 127]) + struct.pack('!Q', length) + payload


class TestPR3809RedTeamR1AdversarialFixes(unittest.TestCase):
    # --- P0-1: Shielded WS teardown & settle-before-close (zero billing escape, zero 409 lock, zero task leak) ---

    def test_p0_1_ws_disconnect_and_cancelled_error_settles_billing_releases_lease_and_allows_immediate_redial(self) -> None:
        acct = 'local:https://auth.g2c.test:p01-user'
        checker = _FakeJWTAdmissionChecker({'tok-p01': ('https://auth.g2c.test', 'p01-user')})
        wallet = _seed_wallet(acct, free_sec=0, pass_sec=0, topup_sec=7_200)
        mono = [2_000.0]
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        adapters: list[_StubRealtimeUpstreamAdapter] = []

        def _factory(**kw):
            ad = _StubRealtimeUpstreamAdapter(model=kw['model'], region=kw['region'])
            adapters.append(ad)
            return ad

        gw = CallLioGateway(
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env=env,
            production_mode=True,
            realtime_adapter_factory=_factory,
        )
        svc = CallLioRuntimeService(gateway=gw, env=env, ws_watchdog_interval_seconds=10.0)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=svc)
            client = TestClient(app)

            # 1) Issue ticket & connect WS -> verify P2-1 real 7200s total wallet remaining on media.ready!
            r1 = client.post(CALL_LIO_TICKET_PATH, headers={'Authorization': 'Bearer tok-p01'}, json={'lang': 'en'})
            self.assertEqual(r1.status_code, 200)
            sid1 = r1.json()['session_id']
            t1 = r1.json()['ticket']

            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{t1}'],
            ) as ws:
                ev = ws.receive_json()
                self.assertEqual(ev['type'], 'media.ready')
                self.assertEqual(ev['remaining_seconds'], 7_200)
                # Advance 15s of live call, then abruptly close WS without sending session.close!
                mono[0] += 15.0

            # Immediately after WS exits: MUST have billed 15s (zero 0s escape!) AND released single-active lease!
            self.assertTrue(adapters[0].closed)
            self.assertEqual(wallet.get_wallet(acct).total_seconds_remaining, 7_185)
            sess1 = wallet.get_session(acct, sid1)
            assert sess1 is not None
            self.assertEqual(sess1.status, 'settled')

            # Immediate redial MUST return 200 (NEVER 409 lockout!)
            r2 = client.post(CALL_LIO_TICKET_PATH, headers={'Authorization': 'Bearer tok-p01'}, json={'lang': 'en'})
            self.assertEqual(r2.status_code, 200)
            t2 = r2.json()['ticket']
            sid2 = r2.json()['session_id']

            # 2) Simulate direct asyncio.CancelledError mid-call via ASGI websocket invocation!
            async def _run_cancelled_asgi() -> None:
                route = next(r for r in app.routes if getattr(r, 'path', None) == CALL_LIO_WS_LIVE_PATH)
                ready_sent = asyncio.Event()
                recv_gate = asyncio.Event()

                first_recv = [True]

                async def _receive():
                    if first_recv[0]:
                        first_recv[0] = False
                        return {'type': 'websocket.connect'}
                    await recv_gate.wait()
                    return {'type': 'websocket.disconnect', 'code': 1006}

                sent_frames: list[dict[str, object]] = []

                async def _send(msg):
                    sent_frames.append(msg)
                    if msg.get('type') == 'websocket.send' and '"media.ready"' in str(msg.get('text', '')):
                        ready_sent.set()

                scope = {
                    'type': 'websocket',
                    'asgi': {'version': '3.0'},
                    'path': CALL_LIO_WS_LIVE_PATH,
                    'raw_path': CALL_LIO_WS_LIVE_PATH.encode('ascii'),
                    'query_string': b'',
                    # P2-5: Also verify multi-line Sec-WebSocket-Protocol headers!
                    'headers': [
                        (b'sec-websocket-protocol', CALL_LIO_WS_SUBPROTOCOL.encode('ascii')),
                        (b'sec-websocket-protocol', f'ticket.{t2}'.encode('ascii')),
                    ],
                    'subprotocols': [CALL_LIO_WS_SUBPROTOCOL, f'ticket.{t2}'],
                }
                task = asyncio.create_task(route.app(scope, _receive, _send))
                await asyncio.wait_for(ready_sent.wait(), timeout=2.0)
                mono[0] += 12.0
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

            asyncio.run(_run_cancelled_asgi())
            # Even after forced CancelledError: MUST have settled 12s, closed adapter, and freed single-active lease!
            self.assertTrue(adapters[1].closed)
            self.assertEqual(wallet.get_wallet(acct).total_seconds_remaining, 7_173)
            sess2 = wallet.get_session(acct, sid2)
            assert sess2 is not None
            self.assertEqual(sess2.status, 'settled')

            # Immediate 3rd redial MUST still succeed with 200!
            r3 = client.post(CALL_LIO_TICKET_PATH, headers={'Authorization': 'Bearer tok-p01'}, json={'lang': 'en'})
            self.assertEqual(r3.status_code, 200)

    # --- P0-2: DashScopeRealtimeWSAdapter RFC 6455 fragmentation, 4 MiB cap & write lock ---

    def test_p0_2_dashscope_ws_fragmentation_reassembly_size_cap_and_write_lock(self) -> None:
        async def _run() -> None:
            # 1) Fragmented JSON message (FIN=0, opcode=0x1) + interleaved Ping (0x9) + Continuation (FIN=1, opcode=0x0)
            adapter = DashScopeRealtimeWSAdapter(api_key='sk-test-p02', max_message_bytes=4096)
            reader = asyncio.StreamReader()
            written_chunks: list[bytes] = []
            active_drains = [0]
            max_concurrent_drains = [0]

            class _FakeWriter:
                def write(self, data: bytes) -> None:
                    written_chunks.append(bytes(data))

                async def drain(self) -> None:
                    active_drains[0] += 1
                    max_concurrent_drains[0] = max(max_concurrent_drains[0], active_drains[0])
                    await asyncio.sleep(0.01)
                    active_drains[0] -= 1

                def close(self) -> None:
                    pass

                async def wait_closed(self) -> None:
                    pass

            adapter._reader = reader
            adapter._writer = _FakeWriter()  # type: ignore[assignment]

            full_json = json.dumps({'type': 'response.audio_transcript.done', 'transcript': 'Fragmented hello Beijing!'}).encode('utf-8')
            mid = len(full_json) // 2
            reader.feed_data(_build_server_ws_frame(fin=False, opcode=0x1, payload=full_json[:mid]))
            reader.feed_data(_build_server_ws_frame(fin=True, opcode=0x9, payload=b'ping1'))
            reader.feed_data(_build_server_ws_frame(fin=True, opcode=0x0, payload=full_json[mid:]))

            ev = await adapter.receive_event()
            self.assertIsNotNone(ev)
            assert ev is not None
            self.assertEqual(ev['type'], 'caption')
            self.assertEqual(ev['text'], 'Fragmented hello Beijing!')
            # Interleaved Ping MUST have triggered a Pong frame (opcode 0xA)
            self.assertTrue(any((chunk[0] & 0x0F) == 0xA for chunk in written_chunks))

            # 2) Concurrent _send_ws_frame writes MUST be serialized by asyncio.Lock (never >1 concurrent drain)
            await asyncio.gather(
                adapter.send_audio_pcm16('AAAA'),
                adapter.send_audio_pcm16('BBBB'),
                adapter.send_audio_pcm16('CCCC'),
            )
            self.assertEqual(max_concurrent_drains[0], 1)

            # 3) Single frame > max_message_bytes MUST raise CallLioUpstreamUnavailableError and close socket!
            adapter_cap = DashScopeRealtimeWSAdapter(api_key='sk-test-p02-cap', max_message_bytes=1024)
            reader_cap = asyncio.StreamReader()
            adapter_cap._reader = reader_cap
            adapter_cap._writer = _FakeWriter()  # type: ignore[assignment]
            reader_cap.feed_data(_build_server_ws_frame(fin=True, opcode=0x1, payload=b'A' * 2048))
            with self.assertRaises(CallLioUpstreamUnavailableError) as ctx_err:
                await adapter_cap.receive_event()
            self.assertEqual(ctx_err.exception.code, 'upstream_frame_too_large')
            self.assertTrue(adapter_cap._closed)

            # 4) Fragmented reassembled message > max_message_bytes MUST also fail closed!
            adapter_frag_cap = DashScopeRealtimeWSAdapter(api_key='sk-test-p02-fcap', max_message_bytes=1024)
            reader_fcap = asyncio.StreamReader()
            adapter_frag_cap._reader = reader_fcap
            adapter_frag_cap._writer = _FakeWriter()  # type: ignore[assignment]
            reader_fcap.feed_data(_build_server_ws_frame(fin=False, opcode=0x1, payload=b'X' * 700))
            reader_fcap.feed_data(_build_server_ws_frame(fin=True, opcode=0x0, payload=b'Y' * 700))
            with self.assertRaises(CallLioUpstreamUnavailableError) as ctx_ferr:
                await adapter_frag_cap.receive_event()
            self.assertEqual(ctx_ferr.exception.code, 'upstream_message_too_large')
            self.assertTrue(adapter_frag_cap._closed)

        asyncio.run(_run())

    # --- P1-1: RT-29 WS Half-Rate Standby Billing Across Multiple Watchdog Cycles ---

    def test_p1_1_ws_upstream_paused_ack_bills_half_rate_across_20s_watchdog_cycles(self) -> None:
        acct = 'local:https://auth.g2c.test:p11-standby'
        checker = _FakeJWTAdmissionChecker({'tok-p11': ('https://auth.g2c.test', 'p11-standby')})
        wallet = _seed_wallet(acct, free_sec=0, pass_sec=1_200, topup_sec=0)
        mono = [5_000.0]
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        adapter = _StubRealtimeUpstreamAdapter()
        gw = CallLioGateway(
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env=env,
            production_mode=True,
            realtime_adapter_factory=lambda **kw: adapter,
        )
        svc = CallLioRuntimeService(gateway=gw, env=env, ws_watchdog_interval_seconds=0.05)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=svc)
            client = TestClient(app)

            r_tkt = client.post(CALL_LIO_TICKET_PATH, headers={'Authorization': 'Bearer tok-p11'}, json={'lang': 'en'})
            self.assertEqual(r_tkt.status_code, 200)
            sid = r_tkt.json()['session_id']
            tkt = r_tkt.json()['ticket']

            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{tkt}'],
            ) as ws:
                ev_ready = ws.receive_json()
                self.assertEqual(ev_ready['type'], 'media.ready')

                # Upstream confirms session.paused ACK -> MUST immediately enter STANDBY_HALF_PRICE @ 0.5x!
                adapter.push_event({'type': 'session.paused', 'half_rate': True, 'upstream_acked': True})
                paused_ev = None
                for _ in range(6):
                    ev = ws.receive_json()
                    if ev.get('type') == 'session.paused':
                        paused_ev = ev
                        break
                self.assertIsNotNone(paused_ev)
                assert paused_ev is not None
                self.assertEqual(paused_ev['billing_rate_multiplier'], 0.5)

                # Advance 20s across 4 watchdog ticks (5s each) while paused!
                for _ in range(4):
                    mono[0] += 5.0
                    # Wait for watchdog wallet.balance frame
                    for _ in range(6):
                        ev = ws.receive_json()
                        if ev.get('type') == 'wallet.balance':
                            break

                self.assertEqual(gw._sessions[sid].state, 'STANDBY_HALF_PRICE')
                self.assertTrue(gw._sessions[sid].upstream_paused_acked)
                ws.send_json({'type': 'session.close', 'reason': 'user_hangup'})

            # 20s in upstream-acked standby MUST debit strictly 10s (0.5x), NOT 20s!
            sess_rec = wallet.get_session(acct, sid)
            assert sess_rec is not None
            self.assertEqual(sess_rec.active_seconds, 0)
            self.assertEqual(sess_rec.standby_seconds, 20)
            self.assertEqual(wallet.get_wallet(acct).total_seconds_remaining, 1_190)

    # --- P1-2 & P1-5: WS session.config, trip_draft.discard & End-Reason Fidelity ---

    def test_p1_2_and_p1_5_ws_session_config_trip_draft_discard_and_end_reason_fidelity(self) -> None:
        acct = 'local:https://auth.g2c.test:p12-cfg'
        checker = _FakeJWTAdmissionChecker({'tok-p12': ('https://auth.g2c.test', 'p12-cfg')})
        wallet = _seed_wallet(acct, free_sec=0, pass_sec=1_200, topup_sec=0)
        mono = [6_000.0]
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}
        adapters: list[_StubRealtimeUpstreamAdapter] = []

        def _factory(**kw):
            ad = _StubRealtimeUpstreamAdapter(model=kw['model'], region=kw['region'])
            adapters.append(ad)
            return ad

        gw = CallLioGateway(
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=wallet,
            mono_clock=lambda: mono[0],
            env=env,
            production_mode=True,
            realtime_adapter_factory=_factory,
        )
        svc = CallLioRuntimeService(gateway=gw, env=env, ws_watchdog_interval_seconds=10.0)

        with patch.dict(os.environ, {'CJ_ENV': 'local'}, clear=False):
            app = create_app(_v4_turns_auth_checker=checker, _call_lio_service=svc)
            client = TestClient(app)

            # Call 1: session.config + trip_draft.discard + iOS silence_60s_auto_hangup
            r1 = client.post(CALL_LIO_TICKET_PATH, headers={'Authorization': 'Bearer tok-p12'}, json={'lang': 'en'})
            self.assertEqual(r1.status_code, 200)
            sid1 = r1.json()['session_id']
            t1 = r1.json()['ticket']

            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{t1}'],
            ) as ws:
                self.assertEqual(ws.receive_json()['type'], 'media.ready')

                # Trigger propose_trip_draft via upstream tool.call
                adapters[0].push_event({
                    'type': 'tool.call',
                    'call_id': 'tc_draft',
                    'tool_name': 'propose_trip_draft',
                    'arguments': {'action': 'add_stop', 'day_index': 2, 'title': 'Jingshan Sunset'},
                })
                draft_id = ''
                for _ in range(6):
                    ev = ws.receive_json()
                    if ev.get('type') == 'tool.result':
                        draft_id = str(ev['visual_blocks'][0]['draft_id'])
                        break
                self.assertTrue(draft_id.startswith('draft_'))

                # Send session.config -> push_to_talk & semantic_vad
                ws.send_json({'type': 'session.config', 'vad_mode': 'push_to_talk'})
                cfg1 = ws.receive_json()
                self.assertEqual(cfg1, {'type': 'session.configured', 'vad_mode': 'push_to_talk'})
                ws.send_json({'type': 'session.config', 'vad_mode': 'semantic_vad'})
                cfg2 = ws.receive_json()
                self.assertEqual(cfg2, {'type': 'session.configured', 'vad_mode': 'semantic_vad'})

                # Discard the trip draft -> must be removed from summary card!
                ws.send_json({'type': 'trip_draft.discard', 'draft_id': draft_id})
                # Close with iOS silence_60s_auto_hangup
                ws.send_json({'type': 'session.close', 'reason': 'silence_60s_auto_hangup'})

            self.assertEqual(adapters[0].vad_updates, ['push_to_talk', 'semantic_vad'])
            self.assertEqual(gw._sessions[sid1].pending_trip_drafts, [])
            self.assertEqual(gw._sessions[sid1].summary_card['pending_trip_drafts'], [])  # type: ignore[index]
            self.assertEqual(gw._sessions[sid1].end_reason, 'silence_60s_auto_hangup')
            rec1 = wallet.get_session(acct, sid1)
            assert rec1 is not None
            self.assertEqual(rec1.end_reason, 'silence_timeout_60s')

            # Call 2: upstream session.error -> MUST preserve 'upstream_error' (NOT overwrite as 'user_hangup'!)
            r2 = client.post(CALL_LIO_TICKET_PATH, headers={'Authorization': 'Bearer tok-p12'}, json={'lang': 'en'})
            self.assertEqual(r2.status_code, 200)
            sid2 = r2.json()['session_id']
            t2 = r2.json()['ticket']

            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{t2}'],
            ) as ws:
                self.assertEqual(ws.receive_json()['type'], 'media.ready')
                adapters[1].push_event({'type': 'session.error', 'code': 'upstream_dropped', 'message': 'boom'})
                err_ev = ws.receive_json()
                self.assertEqual(err_ev['type'], 'session.error')

            self.assertEqual(gw._sessions[sid2].end_reason, 'upstream_error')
            rec2 = wallet.get_session(acct, sid2)
            assert rec2 is not None
            self.assertEqual(rec2.end_reason, 'upstream_error')

    # --- P1-3 & P1-4: Cross-Worker Stateless Ticket + Single-Use Replay + Account Active Gate ---

    def test_p1_3_and_p1_4_multi_worker_ticket_consumption_replay_and_inactive_account_rejection(self) -> None:
        acct = 'local:https://auth.g2c.test:multi-worker-1'
        shared_wallet = _seed_wallet(acct, free_sec=0, pass_sec=1_200, topup_sec=0)
        shared_secret = b'0123456789abcdef0123456789abcdef'
        mono = [8_000.0]
        env = {SWITCH_CALL_LIO_ENABLED: 'on'}

        # Two completely independent CallLioGateway worker instances sharing only wallet + ws_ticket_secret!
        worker_a = CallLioGateway(
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=shared_wallet,
            mono_clock=lambda: mono[0],
            env=env,
            production_mode=True,
            ws_ticket_secret=shared_secret,
            realtime_adapter_factory=lambda **kw: _StubRealtimeUpstreamAdapter(),
        )
        worker_b = CallLioGateway(
            budget_guard=_make_budget(mono_fn=lambda: mono[0]),
            wallet_port=shared_wallet,
            mono_clock=lambda: mono[0],
            env=env,
            production_mode=True,
            ws_ticket_secret=shared_secret,
            realtime_adapter_factory=lambda **kw: _StubRealtimeUpstreamAdapter(),
        )

        # Worker A issues WS ticket
        tkt_res = worker_a.issue_live_ws_ticket(
            account_id=acct,
            locale='zh',
            tier='paid',
            ws_url='wss://api.go2china.space/api-ws/v1/live',
        )
        self.assertTrue(tkt_res['ok'])
        ticket_str = str(tkt_res['ticket'])
        self.assertTrue(is_valid_ws_subprotocol_token(ticket_str))

        # Worker B (different process memory!) verifies & atomically consumes the ticket ONCE -> PASS!
        claims_b = worker_b.verify_and_consume_ws_ticket(ticket_str)
        self.assertEqual(claims_b.session_id, tkt_res['session_id'])
        self.assertEqual(claims_b.account_id, acct)

        # Replay on Worker A OR Worker B MUST fail closed with CallLioWSTicketError!
        with self.assertRaises(CallLioWSTicketError):
            worker_a.verify_and_consume_ws_ticket(ticket_str)
        with self.assertRaises(CallLioWSTicketError):
            worker_b.verify_and_consume_ws_ticket(ticket_str)

        # P2-4: Unconnected AWAITING_MEDIA WS session reaps at ticket TTL (60s), NOT 90s!
        mono[0] += 61.0
        reaped = worker_b.reap_zombie_sessions(account_id=acct)
        self.assertEqual(reaped, [tkt_res['session_id']])

        # P1-3: CJ_API_PROCESSES > 1 without shared ws_ticket_secret MUST fail closed!
        class _PersistentWalletProxy(InMemoryVoiceWalletService):
            is_persistent = True

        pw = _PersistentWalletProxy()
        gw_no_secret = CallLioGateway(
            budget_guard=_make_budget(),
            wallet_port=pw,
            env={SWITCH_CALL_LIO_ENABLED: 'on', 'CJ_API_PROCESSES': '2'},
            production_mode=True,
            realtime_adapter_factory=lambda **kw: _StubRealtimeUpstreamAdapter(),
        )
        gw_no_secret.budget._voice_seconds_store.is_persistent = True  # type: ignore[misc]
        with self.assertRaises(CallLioPersistenceRequiredError):
            gw_no_secret.issue_live_ws_ticket(
                account_id=acct,
                locale='en',
                tier='paid',
                ws_url='wss://api.go2china.space/api-ws/v1/live',
            )

        # P1-4: Main app.py with resolved_account_active=False MUST reject erased/deactivated account (401)!
        checker = _FakeJWTAdmissionChecker({'tok-erased': ('https://auth.g2c.test', 'erased-user')})
        with patch.dict(os.environ, {'CJ_ENV': 'local', SWITCH_CALL_LIO_ENABLED: 'on'}, clear=False):
            app = create_app(
                _v4_turns_auth_checker=checker,
                _v4_turns_account_active_checker=lambda account_id: False,
                _call_lio_service=CallLioRuntimeService(gateway=worker_a, env=env),
            )
            client = TestClient(app)
            r_erased = client.post(
                CALL_LIO_TICKET_PATH,
                headers={'Authorization': 'Bearer tok-erased'},
                json={'lang': 'en'},
            )
            self.assertEqual(r_erased.status_code, 401)

    # --- P2-2 & P2-3: Pinned Safety First + HK/Macau Clean 999 Without 120 Conflict ---

    def test_p2_2_pinned_safety_comes_first_and_p2_3_hk_pharmacy_has_only_999(self) -> None:
        comp = RollingCallContextCompressor(locale='en', max_total_chars=480)
        for i in range(8):
            comp.pin_destination(f'VeryLongDestinationCityNameNumber{i}')
            comp.pin_itinerary_entity(f'VeryLongItineraryLandmarkMuseumNameNumber{i}')
        comp.pin_allergen('peanut')
        comp.pin_medical_safety('non_clinical_boundary(emergency:999)', emergency_number='999')
        ctx = comp.render_context()
        # Even under tight max_total_chars, medical safety & allergen pins MUST appear FIRST and survive intact!
        self.assertIn('999', ctx.rendered_text)
        self.assertIn('peanut', ctx.rendered_text)
        self.assertLess(ctx.rendered_text.index('Pinned medical safety'), ctx.rendered_text.index('Pinned destinations'))

        # P2-3: Hong Kong pharmacy query MUST contain 999 and ZERO conflicting mainland 120 notices!
        bridge = CallLioToolBridge(today_fn=lambda: date(2027, 2, 6))
        res_hk = bridge.dispatch(
            tool_name='search_kb_4676',
            arguments={'query': 'pharmacy cold medicine fever', 'city': 'hongkong', 'as_of': '2027-02-06'},
            locale='en',
        )
        self.assertIn('999', res_hk.spoken_summary)
        self.assertNotIn('120', res_hk.spoken_summary)
        self.assertTrue(any('999' in n for n in res_hk.safety_notices))
        self.assertFalse(any('120' in n for n in res_hk.safety_notices))


class TestEG09BeijingLiveProtocolHardening(unittest.TestCase):
    """Regression tests for real Beijing DashScope Realtime protocol quirks observed in EG-09 live tests."""

    def test_session_created_does_not_emit_ready_only_session_updated_does(self) -> None:
        ev_created = DashScopeRealtimeWSAdapter.normalize_upstream_event({'type': 'session.created'})
        self.assertEqual(ev_created, {'type': 'session.created'})
        self.assertNotEqual(ev_created.get('type'), 'session.ready')

        ev_updated = DashScopeRealtimeWSAdapter.normalize_upstream_event({'type': 'session.updated'})
        self.assertEqual(ev_updated, {'type': 'session.ready', 'media_ready': True})

        # DashScope top-level account/quota errors (e.g. Arrearage) omit `type` and send top-level `code` + `message`
        ev_arrearage = DashScopeRealtimeWSAdapter.normalize_upstream_event({
            'code': 'Arrearage',
            'message': 'Access denied, please make sure your account is in good standing.',
            'request_id': 'req-123',
        })
        self.assertEqual(ev_arrearage['type'], 'session.error')
        self.assertEqual(ev_arrearage['code'], 'Arrearage')

    def test_cancelled_response_done_maps_to_audio_clear_for_barge_in(self) -> None:
        ev_cancel = DashScopeRealtimeWSAdapter.normalize_upstream_event({
            'type': 'response.done',
            'response': {'id': 'resp_123', 'status': 'cancelled'},
        })
        self.assertEqual(ev_cancel, {'type': 'audio.clear', 'response_id': 'resp_123'})

        ev_done = DashScopeRealtimeWSAdapter.normalize_upstream_event({
            'type': 'response.done',
            'response': {'id': 'resp_456', 'status': 'completed'},
        })
        self.assertEqual(ev_done, {'type': 'response.done'})

    def test_request_pause_resume_skipped_on_realtime_ws_and_sent_on_live_ws(self) -> None:
        async def _run() -> None:
            sent_rt: list[dict[str, object]] = []
            ad_rt = DashScopeRealtimeWSAdapter(
                api_key='sk-test-eg09',
                region='cn-beijing',
                model='qwen-audio-3.1-realtime-flash',
            )

            async def _cap_rt(obj):
                sent_rt.append(dict(obj))

            ad_rt._send_json = _cap_rt  # type: ignore[method-assign]
            await ad_rt.request_pause()
            await ad_rt.request_resume()
            # `/api-ws/v1/realtime` rejects `session.pause` with `invalid_value` -> must be safe no-op!
            self.assertEqual(sent_rt, [])

            sent_live: list[dict[str, object]] = []
            ad_live = DashScopeRealtimeWSAdapter(
                api_key='sk-test-eg09',
                region='cn-beijing',
                model='qwen-audio-4-live',
            )

            async def _cap_live(obj):
                sent_live.append(dict(obj))

            ad_live._send_json = _cap_live  # type: ignore[method-assign]
            await ad_live.request_pause()
            await ad_live.request_resume()
            self.assertEqual(sent_live, [{'type': 'session.pause'}, {'type': 'session.resume'}])

        asyncio.run(_run())

    def test_omni_camera_frame_prepends_silence_before_first_audio_and_caps_256kib(self) -> None:
        async def _run() -> None:
            sent: list[dict[str, object]] = []
            ad = DashScopeRealtimeWSAdapter(
                api_key='sk-test-eg09',
                region='cn-beijing',
                model='qwen3.8-omni-flash-realtime',
            )

            async def _cap(obj):
                sent.append(dict(obj))

            ad._send_json = _cap  # type: ignore[method-assign]
            # Oversized (> 256 KiB base64) frame MUST be dropped silently
            await ad.send_camera_frame('A' * 262_145)
            self.assertEqual(sent, [])

            # First valid frame before any audio MUST auto-prepend a 20ms silent PCM16 append!
            await ad.send_camera_frame('AAAA')
            self.assertEqual(len(sent), 2)
            self.assertEqual(sent[0]['type'], 'input_audio_buffer.append')
            self.assertEqual(sent[1], {'type': 'input_image_buffer.append', 'image': 'AAAA'})

            # Second valid frame after audio already sent sends image directly without extra silence
            await ad.send_camera_frame('BBBB')
            self.assertEqual(len(sent), 3)
            self.assertEqual(sent[2], {'type': 'input_image_buffer.append', 'image': 'BBBB'})

        asyncio.run(_run())

    def test_cn_beijing_key_resolution_falls_back_to_cj_model_api_key_isolated_from_sg(self) -> None:
        gw = CallLioGateway(
            budget_guard=_make_budget(),
            wallet_port=_seed_wallet(),
            env={SWITCH_CALL_LIO_ENABLED: 'on', 'CJ_MODEL_API_KEY': 'sk-beijing-only-fallback'},
        )
        key_cn, _ = gw.resolve_dashscope_api_key(region='cn-beijing')
        self.assertEqual(key_cn, 'sk-beijing-only-fallback')

        # Strict regional isolation: `ap-southeast-1` MUST NEVER fall back to CN `CJ_MODEL_API_KEY`!
        key_sg, _ = gw.resolve_dashscope_api_key(region='ap-southeast-1')
        self.assertIsNone(key_sg)

    def test_watchdog_emits_session_error_before_closing_upstream_on_timeout_and_exhaustion(self) -> None:
        from fastapi import FastAPI
        from cj_api.call_lio_routes import register_call_lio_routes

        for case_name, seeded_sec, jump_sec, expected_err in [
            ('balance', 5, 8.0, 'balance_exhausted'),
            ('heartbeat', 300, 95.0, 'heartbeat_timeout'),
        ]:
            acct = f'local:https://auth.g2c.test:eg09-{case_name}'
            now_mono = [500.0]
            wallet = _seed_wallet(acct, free_sec=0, pass_sec=0, topup_sec=seeded_sec)
            env = {SWITCH_CALL_LIO_ENABLED: 'on', 'CJ_DASHSCOPE_REGION': 'cn-beijing'}
            gw = CallLioGateway(
                budget_guard=_make_budget(mono_fn=lambda: now_mono[0]),
                wallet_port=wallet,
                env=env,
                mono_clock=lambda: now_mono[0],
                realtime_adapter_factory=lambda **kw: _StubRealtimeUpstreamAdapter(),
            )
            runtime = CallLioRuntimeService(
                gateway=gw,
                env=env,
                auth_resolver=lambda _req: (acct, 'paid'),
                ws_watchdog_interval_seconds=0.05,
            )
            app = FastAPI()
            register_call_lio_routes(app, service=runtime)
            client = TestClient(app)
            tk = client.post(CALL_LIO_TICKET_PATH, json={'lang': 'en'}).json()['ticket']
            seen: list[dict[str, object]] = []
            with client.websocket_connect(
                CALL_LIO_WS_LIVE_PATH,
                subprotocols=[CALL_LIO_WS_SUBPROTOCOL, f'ticket.{tk}'],
            ) as ws:
                first = ws.receive_json()
                self.assertEqual(first['type'], 'media.ready')
                now_mono[0] += jump_sec
                while True:
                    try:
                        seen.append(ws.receive_json())
                    except Exception:
                        break
            err_codes = [e.get('code') for e in seen if e.get('type') == 'session.error']
            self.assertIn(expected_err, err_codes, f'{case_name} missing {expected_err} in {seen}')


if __name__ == '__main__':
    unittest.main()
