"""FastAPI HTTP & WebSocket route registration for Voice Lens 2.0 (fail-closed by default).

Build 114-C (#2969) endpoints:
  - ``POST /v1/voice/realtime/ticket``: 45s single-use HMAC ticket or Track 3 ($0) fallback.
  - ``WS /v1/voice/realtime``: Subprotocol-authenticated (``Sec-WebSocket-Protocol`` ONLY;
    query-string tokens strictly rejected with close 4001) bidirectional street interpreter.
  - ``POST /v1/tools/lens/enhance``: Privacy-gated, <= 1 MiB, ``Cache-Control: no-store``
    Live Lens enhancement endpoint (menu hidden charges, ADR-0018 §2.4 OTC, shop/QR).
  - ``GET /v1/voice/lens/slo``: Zero-PII / zero-secret Latency SLO + pool health + budget view.

All endpoints fail closed with ``503 VOICE_LENS_DISABLED`` (or WS close ``4013``) unless
``CJ_VOICE_LENS_2_ENABLED`` is explicitly enabled (``'1'`` or ``'on'``).
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import math
import os
from typing import Any, Callable, Mapping

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from .commerce.pharmacy.bilingual_meds import MedicalRedlineError
from .voice_lens_budget import UserTier, VoiceLensBudgetGuard, VoiceLensLatencyTracker
from .voice_lens_config import (
    LIVE_LENS_MAX_BODY_BYTES,
    WS_CLOSE_CONCURRENCY_LIMIT,
    WS_CLOSE_NORMAL,
    WS_CLOSE_UNAUTHORIZED,
    WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3,
    WS_SUBPROTOCOL,
    VoiceLensComplianceError,
    VoiceLensDisabledError,
    is_live_lens_enhance_enabled,
    is_voice_lens_2_enabled,
    is_voice_realtime_enabled,
)
from .voice_lens_enhance import (
    LiveLensEnhanceEngine,
    LiveLensPayloadError,
    LiveLensPrivacyViolationError,
)
from .voice_lens_gateway import (
    ThreeTrackVoiceScheduler,
    VoiceConcurrencyError,
    VoiceRealtimeTicketService,
    VoiceTicketError,
    VoiceTicketNotConfiguredError,
    extract_ticket_from_subprotocols,
)

AuthResolver = Callable[[Request], tuple[str, UserTier] | None]


@dataclass
class VoiceLensRuntimeService:
    scheduler: ThreeTrackVoiceScheduler
    lens_engine: LiveLensEnhanceEngine
    env: Mapping[str, str] | None = None
    auth_resolver: AuthResolver | None = None
    call_lio_service: Any = None

    @classmethod
    def default_fail_closed(cls, *, env: Mapping[str, str] | None = None) -> 'VoiceLensRuntimeService':
        budget = VoiceLensBudgetGuard()
        latency = VoiceLensLatencyTracker()
        scheduler = ThreeTrackVoiceScheduler(
            budget_guard=budget,
            latency_tracker=latency,
            env=env,
        )
        lens_engine = LiveLensEnhanceEngine(
            budget_guard=budget,
            latency_tracker=latency,
            env=env,
        )
        return cls(scheduler=scheduler, lens_engine=lens_engine, env=env)

    def resolve_env(self) -> Mapping[str, str]:
        return os.environ if self.env is None else self.env


def _json_response(payload: dict[str, object], *, status_code: int, retry_after: int = 0) -> JSONResponse:
    headers = {'Cache-Control': 'no-store'}
    if retry_after > 0:
        headers['Retry-After'] = str(retry_after)
    return JSONResponse(payload, status_code=status_code, headers=headers)


def _disabled_response(request: Request) -> JSONResponse:
    req_id = getattr(request.state, 'request_id', '')
    return _json_response(
        {
            'request_id': req_id,
            'error': {
                'code': 'VOICE_LENS_DISABLED',
                'category': 'feature_gate',
                'message_en': 'Voice Lens 2.0 is disabled (fail-closed)',
                'message_zh': 'Voice Lens 2.0 开关未开启（默认关闭）',
                'outcome': 'failed',
                'recovery': 'do_not_retry',
            },
            'fallback': 'track3_on_device',
        },
        status_code=503,
    )


def _unauthorized_response(request: Request) -> JSONResponse:
    req_id = getattr(request.state, 'request_id', '')
    return _json_response(
        {
            'request_id': req_id,
            'error': {
                'code': 'UNAUTHORIZED',
                'category': 'auth',
                'message_en': 'Authentication required',
                'message_zh': '需要登录认证',
                'outcome': 'failed',
                'recovery': 'do_not_retry',
            },
        },
        status_code=401,
    )


def _resolve_auth(request: Request, service: VoiceLensRuntimeService) -> tuple[str, UserTier] | None:
    if service.auth_resolver is not None:
        return service.auth_resolver(request)
    # Fail-closed when no auth resolver is configured
    return None


def register_voice_lens_routes(
    app: FastAPI,
    service: VoiceLensRuntimeService | None = None,
) -> None:
    """Mount Voice Lens 2.0 HTTP & WebSocket endpoints onto FastAPI (strictly fail-closed)."""
    runtime = service if service is not None else VoiceLensRuntimeService.default_fail_closed()

    @app.post('/v1/voice/realtime/ticket')
    async def issue_voice_realtime_ticket(request: Request):
        env_src = runtime.resolve_env()
        if not is_voice_realtime_enabled(env_src):
            return _disabled_response(request)
        auth = _resolve_auth(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        scope, tier = auth
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError('json object required')
        except ValueError:
            return _json_response({'ok': False, 'code': 'invalid_json'}, status_code=400)

        try:
            result = runtime.scheduler.issue_ticket_or_fallback(
                scope=scope,
                me_lang=str(body.get('me_lang') or 'en'),
                other_lang=str(body.get('other_lang') or 'zh'),
                scene=str(body.get('scene') or 'street'),
                vad_mode=str(body.get('vad_mode') or 'semantic_vad'),
                client_track_hint=str(body.get('client_track_hint') or 'auto'),
                tier=tier,
                pool_region='cn_mainland' if body.get('pool_region') == 'cn_mainland' else 'overseas',
                env_override=env_src,
            )
        except VoiceLensDisabledError:
            return _disabled_response(request)
        except VoiceTicketNotConfiguredError:
            return _json_response(
                {'ok': False, 'code': 'voice_ticket_secret_unconfigured', 'fallback': 'track3_on_device'},
                status_code=503,
            )
        except (ValueError, VoiceLensComplianceError):
            return _json_response({'ok': False, 'code': 'invalid_request'}, status_code=400)

        if result.get('ok'):
            return _json_response(dict(result['data']), status_code=200)  # type: ignore[arg-type]
        return _json_response(
            {
                'ok': False,
                'code': result.get('code', 'service_budget_paused'),
                'fallback': result.get('fallback', 'track3_on_device'),
                'notice': result.get('notice', ''),
            },
            status_code=int(result.get('status_code', 503)),
            retry_after=int(result.get('retry_after_seconds', 0)),
        )

    @app.websocket('/v1/voice/realtime')
    async def voice_realtime_ws(websocket: WebSocket):
        env_src = runtime.resolve_env()
        if not is_voice_realtime_enabled(env_src):
            await websocket.close(code=WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3)
            return

        # Security redline: NEVER accept credentials or tickets in URL query string (case-insensitive)!
        if any(k.lower() in ('ticket', 'token', 'access_token', 'authorization') for k in websocket.query_params.keys()):
            await websocket.close(code=WS_CLOSE_UNAUTHORIZED)
            return

        raw_proto = websocket.headers.get('sec-websocket-protocol', '')
        subprotocols = [part.strip() for part in raw_proto.split(',') if part.strip()]
        selected_proto, ticket = extract_ticket_from_subprotocols(subprotocols)
        if selected_proto != WS_SUBPROTOCOL or not ticket or runtime.scheduler.tickets is None:
            await websocket.close(code=WS_CLOSE_UNAUTHORIZED)
            return

        tickets: VoiceRealtimeTicketService = runtime.scheduler.tickets
        try:
            claims = tickets.verify_and_consume(ticket)
        except (VoiceTicketError, VoiceTicketNotConfiguredError):
            await websocket.close(code=WS_CLOSE_UNAUTHORIZED)
            return

        try:
            tickets.acquire_stream_slot(claims.scope_hash)
        except VoiceConcurrencyError:
            await websocket.close(code=WS_CLOSE_CONCURRENCY_LIMIT)
            return

        session = None
        try:
            await websocket.accept(subprotocol=WS_SUBPROTOCOL)
            session, init_event = runtime.scheduler.open_session(
                scope=claims.scope_hash,
                claims=claims,
                pool_region=claims.pool_region,
                scope_is_hashed=True,
            )
            await websocket.send_json(init_event)
            if session.closed:
                await websocket.close(code=session.close_code or WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3)
                return

            while not session.closed:
                raw_msg = await websocket.receive_text()
                try:
                    msg = json.loads(raw_msg)
                except ValueError:
                    await websocket.send_json({'type': 'error', 'code': 'invalid_json'})
                    continue
                if not isinstance(msg, dict):
                    await websocket.send_json({'type': 'error', 'code': 'invalid_frame'})
                    continue
                ev_type = msg.get('type')
                if ev_type == 'session.close':
                    runtime.scheduler.close_session(session, close_code=WS_CLOSE_NORMAL)
                    await websocket.close(code=WS_CLOSE_NORMAL)
                    return
                if ev_type == 'audio.append':
                    raw_b64 = msg.get('audio_b64', '')
                    if raw_b64 is not None and type(raw_b64) is not str:
                        await websocket.send_json({'type': 'error', 'code': 'invalid_audio_b64'})
                        continue
                    b64_pcm = raw_b64 or ''
                    if len(b64_pcm) > 450_000:
                        await websocket.send_json({'type': 'error', 'code': 'audio_frame_too_large'})
                        continue
                    is_speech = bool(msg.get('is_speech', True))
                    try:
                        pcm = base64.b64decode(b64_pcm, validate=True) if b64_pcm else b''
                    except ValueError:
                        await websocket.send_json({'type': 'error', 'code': 'invalid_audio_b64'})
                        continue
                    if len(pcm) > 320_000:
                        await websocket.send_json({'type': 'error', 'code': 'audio_frame_too_large'})
                        continue
                    out_events = runtime.scheduler.ingest_audio_chunk(
                        session,
                        pcm_bytes=pcm,
                        is_speech=is_speech,
                    )
                    for ev in out_events:
                        await websocket.send_json(ev)
                    if session.closed:
                        await websocket.close(code=session.close_code or WS_CLOSE_NORMAL)
                        return
                elif ev_type == 'playback.interrupted':
                    raw_ms = msg.get('clear_queue_ms', 25.0)
                    if (
                        type(raw_ms) is bool
                        or not isinstance(raw_ms, (int, float))
                        or not math.isfinite(float(raw_ms))
                        or not (0.0 <= float(raw_ms) <= 5_000.0)
                    ):
                        await websocket.send_json({'type': 'error', 'code': 'invalid_clear_queue_ms'})
                        continue
                    await websocket.send_json(runtime.scheduler.record_barge_in(clear_queue_ms=float(raw_ms)))
                elif ev_type == 'session.config':
                    new_scene = str(msg.get('scene') or session.scene)
                    if new_scene in ('restaurant', 'hotel', 'transport', 'street'):
                        session.scene = new_scene
                    await websocket.send_json({'type': 'session.configured', 'scene': session.scene})
                elif ev_type == 'session.standby':
                    session.in_standby = True
                    await websocket.send_json({'type': 'session.standby', 'reason': 'client_requested'})
                elif ev_type == 'session.resume':
                    session.in_standby = False
                    await websocket.send_json({'type': 'session.resumed'})
        except WebSocketDisconnect:
            pass
        finally:
            if session is not None:
                runtime.scheduler.close_session(session)
            tickets.release_stream_slot(claims.scope_hash)

    @app.post('/v1/tools/lens/enhance')
    async def live_lens_enhance(request: Request):
        env_src = runtime.resolve_env()
        if not is_live_lens_enhance_enabled(env_src):
            return _disabled_response(request)
        auth = _resolve_auth(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        scope, tier = auth

        raw_body = await request.body()
        if len(raw_body) > LIVE_LENS_MAX_BODY_BYTES:
            return _json_response({'ok': False, 'code': 'payload_too_large'}, status_code=413)
        try:
            body: Any = json.loads(raw_body.decode('utf-8'))
            if not isinstance(body, dict):
                raise ValueError('json object required')
        except (ValueError, UnicodeDecodeError):
            return _json_response({'ok': False, 'code': 'invalid_json'}, status_code=400)

        try:
            result = runtime.lens_engine.enhance(
                body,
                scope=scope,
                tier=tier,
                env_override=env_src,
            )
        except VoiceLensDisabledError:
            return _disabled_response(request)
        except LiveLensPrivacyViolationError as exc:
            return _json_response(
                {'ok': False, 'code': str(exc), 'blocked_by_privacy_gate': True, 'training_ineligible': True},
                status_code=422,
            )
        except MedicalRedlineError:
            return _json_response(
                {
                    'ok': False,
                    'code': 'medical_redline_blocked',
                    'emergency_number_cn': '120',
                    'training_ineligible': True,
                },
                status_code=422,
            )
        except LiveLensPayloadError as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=422)
        except VoiceLensComplianceError as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=400)

        return _json_response(
            result,
            status_code=int(result.get('status_code', 200)),
            retry_after=int(result.get('retry_after_seconds', 0)),
        )

    @app.get('/v1/voice/lens/slo')
    async def voice_lens_slo_snapshot(request: Request):
        env_src = runtime.resolve_env()
        if not is_voice_lens_2_enabled(env_src):
            return _disabled_response(request)
        auth = _resolve_auth(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        pools: dict[str, object] = {}
        if runtime.scheduler._track1_overseas is not None:
            pools['track1_overseas'] = runtime.scheduler._track1_overseas.health_snapshot()
        if runtime.scheduler._track1_cn is not None:
            pools['track1_cn_mainland'] = runtime.scheduler._track1_cn.health_snapshot()
        if runtime.scheduler._track2_gemini is not None:
            pools['track2_gemini'] = runtime.scheduler._track2_gemini.health_snapshot()
        return _json_response(
            {
                'ok': True,
                'slo': runtime.scheduler.latency.report_all(),
                'budget': runtime.scheduler.budget.snapshot(),
                'key_pools': pools,
            },
            status_code=200,
        )

    from .call_lio_routes import register_call_lio_routes

    register_call_lio_routes(
        app,
        service=runtime.call_lio_service,
        env=runtime.env,
        auth_resolver=runtime.auth_resolver,
    )
