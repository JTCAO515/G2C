"""FastAPI HTTP control-plane & live WebSocket realtime relay routes for Call Lio (WP-12a).

Endpoints:
  - ``GET  /v1/call-lio/sos`` — permanently free static 110/120/consulate SOS card (NEVER gated).
  - ``POST /v1/voice/call-lio/ticket`` — RT-06 single-contract ticket endpoint (aligned 1:1 with iOS WP-12b):
      * Real JWT authentication (401 on missing/invalid bearer token).
      * Real ``VoiceWalletPort`` / ``PostgresVoiceWalletService`` balance check (402 on insufficient balance).
      * Strict fail-closed upstream readiness (503 when disabled or real DashScope credentials missing;
        NEVER silently falls back to DryRun fake tickets).
      * RFC 6455 / RFC 9110 HTTP ``token`` single-use ticket + ``Cache-Control: no-store``.
  - ``WS   /api-ws/v1/live`` — full-duplex realtime voice relay:
      * Strictly rejects URL query credentials (``ticket``/``token``/``access_token``/``authorization``/``api_key``/``key``).
      * Authenticates strictly via ``Sec-WebSocket-Protocol: g2c.voice.v2, ticket.<single_use_token>``.
      * Connects to real pluggable Slot 8 Realtime Adapter (default Beijing ``cn-beijing``
        ``qwen-audio-3.1-realtime-flash``, multimodal ``qwen3.8-omni-flash-realtime``, hot-swap ``qwen-audio-4-live``).
      * Emits ``media.ready`` ONLY AFTER real upstream handshake succeeds; on upstream failure emits
        structured ``session.error``, bills 0s / $0, releases wallet lease, and closes cleanly.
      * Forwards upstream ``session.paused`` / ``session.resumed`` ACKs to billing state machine (RT-29),
        executes allowlisted 5 tools in threadpool with unified 5-class cards (RT-07), preserves RT-05
        voice safety (120/999), compresses long-call context, and actively disconnects upstream on 90s
        heartbeat timeout or balance exhaustion.
  - ``POST /v1/call-lio/session/{start,heartbeat,tool-call,end}`` — control-plane HTTP routes, all
    offloaded off the asyncio event loop via ``starlette.concurrency.run_in_threadpool`` (RT-27).
"""
from __future__ import annotations

import anyio
import asyncio
import base64
from dataclasses import dataclass
import inspect
import json
import os
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .call_lio_audio_context import CallLioAudioContextError
from .call_lio_config import (
    CALL_LIO_MAX_BODY_BYTES,
    CALL_LIO_TICKET_PATH,
    CALL_LIO_WS_CLOSE_BALANCE_EXHAUSTED,
    CALL_LIO_WS_CLOSE_NORMAL,
    CALL_LIO_WS_CLOSE_SERVICE_UNAVAILABLE,
    CALL_LIO_WS_CLOSE_UNAUTHORIZED,
    CALL_LIO_WS_CLOSE_UPSTREAM_FAILED,
    CALL_LIO_WS_FORBIDDEN_QUERY_KEYS,
    CALL_LIO_WS_LIVE_PATH,
    CALL_LIO_WS_SUBPROTOCOL,
    CallLioComplianceError,
    CallLioDisabledError,
    SWITCH_CALL_LIO_LIVE_WS_BASE_URL,
    VoiceWalletPort,
    is_call_lio_enabled,
)
from .call_lio_gateway import (
    CallLioConcurrencyError,
    CallLioGateway,
    CallLioPersistenceRequiredError,
    CallLioSessionNotFoundError,
    CallLioStateError,
    CallLioUpstreamUnavailableError,
    CallLioWSTicketError,
    RealtimeUpstreamAdapter,
    extract_call_lio_ws_ticket,
)
from .call_lio_tools import (
    CallLioToolNotAllowedError,
    CallLioToolValidationError,
)
from .commerce.orders.pii_guard import SensitiveDataError
from .commerce.pharmacy.bilingual_meds import MedicalRedlineError
from .voice_lens_budget import UserTier
from .voice_lens_config import VoiceLensComplianceError
from .voice_lens_key_pool import CrossRegionFallbackError

CallLioAuthResolver = Callable[[Request], tuple[str, UserTier] | None]

_MAX_CONFIRMED_CHANGES_IN_BODY = 20
_MAX_TRANSCRIPT_TURNS_IN_BODY = 64
_MAX_WS_PCM16_DECODED_BYTES = 524_288
_MAX_WS_PCM16_B64_CHARS = 720_000
_MAX_CONCURRENT_SYNC_OPS = 32


@dataclass
class CallLioRuntimeService:
    gateway: CallLioGateway
    env: Mapping[str, str] | None = None
    auth_resolver: CallLioAuthResolver | None = None
    ws_watchdog_interval_seconds: float = 5.0

    @classmethod
    def default_fail_closed(
        cls,
        *,
        env: Mapping[str, str] | None = None,
        auth_resolver: CallLioAuthResolver | None = None,
        wallet_port: VoiceWalletPort | None = None,
        production_mode: bool = True,
    ) -> 'CallLioRuntimeService':
        return cls(
            gateway=CallLioGateway(
                wallet_port=wallet_port,
                env=env,
                production_mode=production_mode,
            ),
            env=env,
            auth_resolver=auth_resolver,
        )

    def resolve_env(self) -> Mapping[str, str]:
        return os.environ if self.env is None else self.env


def _json_response(payload: dict[str, object], *, status_code: int, retry_after: int = 0) -> JSONResponse:
    headers = {'Cache-Control': 'no-store'}
    if retry_after > 0:
        headers['Retry-After'] = str(retry_after)
    return JSONResponse(payload, status_code=status_code, headers=headers)


def _disabled_response(request: Request, *, locale: str = 'en', gateway: CallLioGateway) -> JSONResponse:
    req_id = getattr(request.state, 'request_id', '')
    return _json_response(
        {
            'request_id': req_id,
            'error': {
                'code': 'CALL_LIO_DISABLED',
                'category': 'feature_gate',
                'message_en': 'Call Lio is disabled (fail-closed)',
                'message_zh': 'Call Lio 开关未开启（默认关闭）',
                'outcome': 'failed',
                'recovery': 'do_not_retry',
            },
            'fallback': 'track3_offline_ios26',
            'sos_card': gateway.get_sos_card(locale=locale),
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


async def _resolve_auth_async(request: Request, runtime: CallLioRuntimeService) -> tuple[str, UserTier] | None:
    """Resolve JWT/account identity off the asyncio event loop (fail-closed -> None)."""
    resolver = runtime.auth_resolver
    if resolver is None:
        return None
    if inspect.iscoroutinefunction(resolver):
        return await resolver(request)
    return await run_in_threadpool(resolver, request)


def _resolve_public_live_ws_url(request: Request, env_src: Mapping[str, str]) -> str:
    """Derive compliant `wss://.../api-ws/v1/live` (or loopback `ws://127.0.0.1...`) with zero query credentials."""
    configured = (env_src.get(SWITCH_CALL_LIO_LIVE_WS_BASE_URL) or '').strip()
    if configured:
        parsed = urlsplit(configured)
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or '').lower()
        if (
            host
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and (scheme == 'wss' or (scheme == 'ws' and host == '127.0.0.1'))
        ):
            base = configured.rstrip('/')
            if base.endswith(CALL_LIO_WS_LIVE_PATH):
                return base
            return f'{base}{CALL_LIO_WS_LIVE_PATH}'

    base_parsed = urlsplit(str(request.base_url))
    host = (base_parsed.hostname or '').lower() or 'api.go2china.space'
    port_part = f':{base_parsed.port}' if base_parsed.port is not None else ''
    ws_scheme = 'ws' if (base_parsed.scheme.lower() == 'http' and host == '127.0.0.1') else 'wss'
    return f'{ws_scheme}://{host}{port_part}{CALL_LIO_WS_LIVE_PATH}'


async def _read_bounded_json_dict(
    request: Request,
    *,
    allow_empty: bool = False,
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    """P1-4: enforce 64 KiB body size limit BEFORE JSON parsing on every Call Lio POST endpoint."""
    raw = await request.body()
    if len(raw) > CALL_LIO_MAX_BODY_BYTES:
        return None, _json_response({'ok': False, 'code': 'payload_too_large'}, status_code=413)
    if not raw:
        if allow_empty:
            return {}, None
        return None, _json_response({'ok': False, 'code': 'invalid_json'}, status_code=400)
    try:
        parsed = json.loads(raw.decode('utf-8'))
        if not isinstance(parsed, dict):
            raise ValueError('json object required')
    except (ValueError, UnicodeDecodeError):
        return None, _json_response({'ok': False, 'code': 'invalid_json'}, status_code=400)
    return parsed, None


def register_call_lio_routes(
    app: FastAPI,
    service: CallLioRuntimeService | None = None,
    *,
    env: Mapping[str, str] | None = None,
    auth_resolver: CallLioAuthResolver | None = None,
) -> None:
    """Mount Call Lio HTTP control-plane + live WS relay routes onto FastAPI (strictly fail-closed except SOS)."""
    runtime = (
        service
        if service is not None
        else CallLioRuntimeService.default_fail_closed(env=env, auth_resolver=auth_resolver)
    )
    if runtime.auth_resolver is None and auth_resolver is not None:
        runtime.auth_resolver = auth_resolver

    sync_sem = asyncio.Semaphore(_MAX_CONCURRENT_SYNC_OPS)

    async def _run_sync(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        async with sync_sem:
            return await run_in_threadpool(fn, *args, **kwargs)

    @app.get('/v1/call-lio/sos')
    async def call_lio_static_sos(request: Request):
        # Compliance redline: SOS 110/120/consulate static card is ALWAYS free & NEVER blocked!
        loc = str(request.query_params.get('locale') or 'en')
        sos_card = await _run_sync(runtime.gateway.get_sos_card, locale=loc)
        return _json_response({'ok': True, 'sos_card': sos_card}, status_code=200)

    # -----------------------------------------------------------------------
    # WP-12a Single-Contract Ticket Endpoint (RT-06, aligned 1:1 with iOS)
    # -----------------------------------------------------------------------

    @app.post(CALL_LIO_TICKET_PATH)
    async def issue_call_lio_ticket(request: Request):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            return _disabled_response(request, gateway=runtime.gateway)
        auth = await _resolve_auth_async(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        account_id, tier = auth

        body, err = await _read_bounded_json_dict(request, allow_empty=True)
        if err is not None or body is None:
            return err

        raw_ctx = body.get('audio_guide') if 'audio_guide' in body else body.get('audio_context')
        if raw_ctx is not None and not isinstance(raw_ctx, dict):
            return _json_response({'ok': False, 'code': 'invalid_audio_context'}, status_code=400)
        ctx = raw_ctx if isinstance(raw_ctx, dict) else {}

        locale = str(body.get('locale') or body.get('lang') or 'en')
        vad_mode = str(body.get('vad_mode') or 'semantic_vad')
        raw_region = body.get('dashscope_region') or body.get('region')
        raw_model = body.get('model')
        if raw_region is not None and type(raw_region) is not str:
            return _json_response({'ok': False, 'code': 'invalid_region'}, status_code=400)
        if raw_model is not None and type(raw_model) is not str:
            return _json_response({'ok': False, 'code': 'invalid_model'}, status_code=400)

        ws_url = _resolve_public_live_ws_url(request, env_src)
        try:
            result = await _run_sync(
                runtime.gateway.issue_live_ws_ticket,
                account_id=account_id,
                locale=locale,
                tier=tier,
                vad_mode=vad_mode,
                ws_url=ws_url,
                region=raw_region,
                model=raw_model,
                tour_id=ctx.get('tour_id') if 'tour_id' in ctx else body.get('tour_id'),
                waypoint_id=ctx.get('waypoint_id') if 'waypoint_id' in ctx else body.get('waypoint_id'),
                place_id=ctx.get('place_id') if 'place_id' in ctx else body.get('place_id'),
                env_override=env_src,
            )
        except CallLioDisabledError:
            return _disabled_response(request, locale=locale, gateway=runtime.gateway)
        except CallLioPersistenceRequiredError as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=503)
        except CallLioConcurrencyError:
            return _json_response({'ok': False, 'code': 'concurrent_call_limit_exceeded'}, status_code=409)
        except CallLioUpstreamUnavailableError as exc:
            return _json_response({'ok': False, 'code': exc.code}, status_code=503)
        except (CallLioAudioContextError, CallLioComplianceError, VoiceLensComplianceError, CrossRegionFallbackError, ValueError) as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=400)

        return _json_response(
            result,
            status_code=int(result.get('status_code', 200)),
            retry_after=int(result.get('retry_after_seconds', 0)),
        )

    # -----------------------------------------------------------------------
    # WP-12a Live Full-Duplex WebSocket Endpoint (/api-ws/v1/live, RT-06)
    # -----------------------------------------------------------------------

    @app.websocket(CALL_LIO_WS_LIVE_PATH)
    async def call_lio_live_ws(websocket: WebSocket):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            await websocket.close(code=CALL_LIO_WS_CLOSE_SERVICE_UNAVAILABLE)
            return

        # RT-06 Security Iron Law: NEVER accept tickets/tokens/keys in URL query parameters!
        if any(k.lower() in CALL_LIO_WS_FORBIDDEN_QUERY_KEYS for k in websocket.query_params.keys()):
            await websocket.close(code=CALL_LIO_WS_CLOSE_UNAUTHORIZED)
            return

        # P2-5: Support multi-header Sec-WebSocket-Protocol per RFC 6455 / RFC 9110
        raw_proto = ','.join(websocket.headers.getlist('sec-websocket-protocol'))
        subprotocols = [part.strip() for part in raw_proto.split(',') if part.strip()]
        selected_proto, ticket_val = extract_call_lio_ws_ticket(subprotocols)
        if selected_proto != CALL_LIO_WS_SUBPROTOCOL or not ticket_val:
            await websocket.close(code=CALL_LIO_WS_CLOSE_UNAUTHORIZED)
            return

        try:
            # P1-3: Cross-worker stateless HMAC + durable optimistic-locked single-use consumption
            claims = await _run_sync(runtime.gateway.verify_and_consume_ws_ticket, ticket_val)
        except CallLioWSTicketError:
            await websocket.close(code=CALL_LIO_WS_CLOSE_UNAUTHORIZED)
            return

        await websocket.accept(subprotocol=CALL_LIO_WS_SUBPROTOCOL)

        adapter: RealtimeUpstreamAdapter | None = None
        adapter_lease = None
        media_ready_confirmed = False
        session_ended = False
        end_reason = 'user_hangup'
        last_compressed_pushed = 0

        async def _shielded_finalize() -> None:
            """P0-1: Shielded teardown settling billing & releasing PG17 lease BEFORE WS close or on cancellation."""
            nonlocal session_ended, adapter_lease
            with anyio.CancelScope(shield=True):
                if adapter is not None:
                    try:
                        await asyncio.shield(adapter.close(end_reason))
                    except BaseException:
                        pass
                if adapter_lease is not None:
                    lease_ref = adapter_lease
                    adapter_lease = None
                    runtime.gateway.release_adapter_lease(lease_ref)
                if not session_ended:
                    session_ended = True
                    try:
                        if media_ready_confirmed:
                            await asyncio.shield(
                                run_in_threadpool(
                                    runtime.gateway.end_session,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    end_reason=end_reason,
                                    allow_server_end_reason=True,
                                )
                            )
                        else:
                            await asyncio.shield(
                                run_in_threadpool(
                                    runtime.gateway.abort_unconnected_session,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    reason='upstream_error',
                                )
                            )
                    except asyncio.CancelledError:
                        # Last-resort synchronous fallback if outer asyncio Task is forcefully cancelled
                        try:
                            if media_ready_confirmed:
                                runtime.gateway.end_session(
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    end_reason=end_reason,
                                    allow_server_end_reason=True,
                                )
                            else:
                                runtime.gateway.abort_unconnected_session(
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    reason='upstream_error',
                                )
                        except Exception:
                            pass
                    except Exception:
                        pass

        try:
            # RT-06 IRON LAW: Connect to REAL upstream Realtime Adapter BEFORE sending media.ready!
            try:
                adapter, adapter_lease = await _run_sync(
                    runtime.gateway.create_realtime_adapter_for_ticket,
                    claims,
                    env_override=env_src,
                )
                await adapter.connect()
            except Exception as exc:
                err_code = exc.code if isinstance(exc, CallLioUpstreamUnavailableError) else 'upstream_connect_failed'
                await _shielded_finalize()
                try:
                    await websocket.send_json({
                        'type': 'session.error',
                        'code': err_code,
                        'message': 'Real upstream voice channel unavailable; zero minutes charged.',
                        'session_id': claims.session_id,
                        'media_ready': False,
                        'billed_seconds': 0,
                    })
                except Exception:
                    pass
                await websocket.close(code=CALL_LIO_WS_CLOSE_UPSTREAM_FAILED)
                return

            # Upstream handshake succeeded -> start billing clock via confirm_media_ready and emit media.ready ACK!
            ready_hb = await _run_sync(
                runtime.gateway.confirm_media_ready,
                session_id=claims.session_id,
                account_id=claims.account_id,
            )
            media_ready_confirmed = True
            # P2-1: Push real total wallet remaining seconds (not clamped to 30:00 single-call cap)
            rem_sec = int(ready_hb.get('wallet_total_remaining_seconds', claims.remaining_seconds))
            await websocket.send_json({
                'type': 'media.ready',
                'media_ready': True,
                'session_id': claims.session_id,
                'track': claims.model,
                'model': claims.model,
                'provider_region': claims.provider_region,
                'dashscope_region': claims.region,
                'remaining_seconds': rem_sec,
            })

            stop_event = asyncio.Event()
            client_last_activity = [float(runtime.gateway._mono())]
            client_muted = [False]
            upstream_in_standby = [False]

            async def _safe_send(payload: Mapping[str, object]) -> None:
                if stop_event.is_set():
                    return
                try:
                    await websocket.send_json(dict(payload))
                except Exception:
                    stop_event.set()

            async def _client_to_upstream() -> None:
                nonlocal end_reason
                assert adapter is not None
                try:
                    while not stop_event.is_set():
                        raw_msg = await websocket.receive_text()
                        client_last_activity[0] = float(runtime.gateway._mono())
                        try:
                            msg = json.loads(raw_msg)
                        except ValueError:
                            await _safe_send({'type': 'session.error', 'code': 'invalid_json'})
                            continue
                        if not isinstance(msg, dict):
                            await _safe_send({'type': 'session.error', 'code': 'invalid_frame'})
                            continue
                        ev_type = str(msg.get('type') or '')

                        if ev_type == 'session.close':
                            raw_r = str(msg.get('reason') or 'user_hangup')
                            end_reason = raw_r
                            stop_event.set()
                            return

                        if ev_type == 'audio.append':
                            b64_pcm = msg.get('pcm16_b64')
                            if type(b64_pcm) is not str or not b64_pcm or len(b64_pcm) > _MAX_WS_PCM16_B64_CHARS:
                                await _safe_send({'type': 'session.error', 'code': 'invalid_audio_frame'})
                                continue
                            try:
                                decoded = base64.b64decode(b64_pcm, validate=True)
                            except ValueError:
                                await _safe_send({'type': 'session.error', 'code': 'invalid_audio_frame'})
                                continue
                            if len(decoded) > _MAX_WS_PCM16_DECODED_BYTES:
                                await _safe_send({'type': 'session.error', 'code': 'audio_frame_too_large'})
                                continue
                            # P1-1: Real client speech exits half-rate standby cleanly
                            if upstream_in_standby[0]:
                                upstream_in_standby[0] = False
                                await _run_sync(
                                    runtime.gateway.process_heartbeat,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    event='speech_active',
                                )
                            await adapter.send_audio_pcm16(b64_pcm)

                        elif ev_type == 'audio.commit':
                            await adapter.commit_audio()

                        elif ev_type in ('audio.interrupt', 'playback.interrupted'):
                            await adapter.interrupt()
                            await _safe_send({'type': 'audio.clear', 'response_id': msg.get('response_id')})

                        elif ev_type == 'audio.mute':
                            client_muted[0] = bool(msg.get('muted', False))

                        elif ev_type == 'session.config':
                            # P1-2: Handle iOS session.config (semantic_vad / push_to_talk / hold_to_talk)
                            raw_vad = msg.get('vad_mode')
                            if isinstance(raw_vad, str) and raw_vad.strip():
                                try:
                                    norm_vad = await _run_sync(
                                        runtime.gateway.update_session_vad_mode,
                                        session_id=claims.session_id,
                                        account_id=claims.account_id,
                                        vad_mode=raw_vad,
                                    )
                                except ValueError:
                                    await _safe_send({'type': 'session.error', 'code': 'unsupported_vad_mode'})
                                    continue
                                if hasattr(adapter, 'update_vad_mode'):
                                    await adapter.update_vad_mode(norm_vad)
                                await _safe_send({'type': 'session.configured', 'vad_mode': norm_vad})

                        elif ev_type == 'session.standby':
                            # RT-29: Forward pause request to upstream; half-rate billing ONLY activates on upstream ACK!
                            await adapter.request_pause()

                        elif ev_type == 'session.resume':
                            upstream_in_standby[0] = False
                            await adapter.request_resume()

                        elif ev_type == 'trip_draft.confirm':
                            draft_id = str(msg.get('draft_id') or '').strip()
                            if draft_id:
                                await _run_sync(
                                    runtime.gateway.record_confirmed_trip_draft,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    draft_id=draft_id,
                                )

                        elif ev_type == 'trip_draft.discard':
                            # P1-2: Handle iOS trip_draft.discard so discarded drafts never appear in summary card
                            draft_id = str(msg.get('draft_id') or '').strip()
                            if draft_id:
                                await _run_sync(
                                    runtime.gateway.discard_trip_draft,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    draft_id=draft_id,
                                )

                        elif ev_type == 'image.append':
                            img_b64 = msg.get('image_b64')
                            mime = str(msg.get('mime_type') or 'image/jpeg')
                            # DashScope Qwen-Omni-Realtime hard ceiling: 256 KiB Base64 per frame
                            if isinstance(img_b64, str) and img_b64 and len(img_b64) <= 262_144:
                                await adapter.send_camera_frame(img_b64, mime_type=mime)

                except WebSocketDisconnect:
                    end_reason = 'network_lost'
                    stop_event.set()
                except Exception:
                    stop_event.set()

            async def _upstream_to_client() -> None:
                nonlocal end_reason, last_compressed_pushed
                assert adapter is not None
                try:
                    while not stop_event.is_set():
                        ev = await adapter.receive_event()
                        if ev is None:
                            stop_event.set()
                            return
                        ev_type = str(ev.get('type') or '')

                        if ev_type in ('audio.delta', 'audio.clear', 'avatar.state'):
                            await _safe_send(ev)

                        elif ev_type == 'caption':
                            text = str(ev.get('text') or '')
                            is_final = bool(ev.get('is_final', True))
                            speaker = 'user' if ev.get('speaker') == 'user' else 'assistant'
                            if is_final and text.strip():
                                compressed = await _run_sync(
                                    runtime.gateway.record_dialogue_turn,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    speaker=speaker,
                                    text=text,
                                )
                                if compressed.compressed_turns_count >= last_compressed_pushed + 4:
                                    last_compressed_pushed = compressed.compressed_turns_count
                                    updated_instructions = (
                                        f'{claims.system_instruction}\n\n{compressed.rendered_text}'
                                    )
                                    await adapter.update_context(updated_instructions)
                            await _safe_send(ev)

                        elif ev_type == 'session.paused':
                            # P1-1 / RT-29: ONLY upstream `session.paused` ACK enables half-rate standby billing!
                            upstream_in_standby[0] = True
                            hb = await _run_sync(
                                runtime.gateway.process_heartbeat,
                                session_id=claims.session_id,
                                account_id=claims.account_id,
                                event='upstream_session_paused',
                            )
                            await _safe_send({
                                'type': 'session.paused',
                                'half_rate': True,
                                'upstream_acked': True,
                                'billing_rate_multiplier': hb.get('billing_rate_multiplier', 0.5),
                            })
                            await _safe_send({
                                'type': 'session.standby',
                                'half_rate': True,
                                'upstream_acked': True,
                            })
                            if hb.get('auto_hangup'):
                                end_reason = str(hb.get('end_reason') or 'wallet_exhausted')
                                await _safe_send({'type': 'wallet.balance', 'remaining_seconds': 0})
                                await _safe_send({'type': 'session.error', 'code': 'balance_exhausted'})
                                stop_event.set()
                                return

                        elif ev_type == 'session.resumed':
                            upstream_in_standby[0] = False
                            await _run_sync(
                                runtime.gateway.process_heartbeat,
                                session_id=claims.session_id,
                                account_id=claims.account_id,
                                event='upstream_session_resumed',
                            )
                            await _safe_send({'type': 'session.resumed', 'upstream_acked': True})

                        elif ev_type == 'tool.call':
                            tool_name = str(ev.get('tool_name') or '')
                            call_id = str(ev.get('call_id') or '') or None
                            raw_args = ev.get('arguments')
                            if raw_args is None and isinstance(ev.get('arguments_raw'), str):
                                try:
                                    raw_args = json.loads(str(ev['arguments_raw']))
                                except ValueError:
                                    raw_args = {}
                            await _safe_send({'type': 'tool.start', 'tool': tool_name})
                            try:
                                tool_res = await _run_sync(
                                    runtime.gateway.execute_tool_call,
                                    session_id=claims.session_id,
                                    account_id=claims.account_id,
                                    tool_name=tool_name,
                                    arguments=raw_args if isinstance(raw_args, Mapping) else {},
                                    call_id=call_id,
                                )
                                ws_tool_ev = runtime.gateway.build_tool_result_ws_event(tool_res)
                                await _safe_send(ws_tool_ev)
                                await adapter.send_tool_output(
                                    str(tool_res.get('call_id') or call_id or ''),
                                    json.dumps(
                                        {
                                            'spoken_summary': tool_res.get('spoken_summary', ''),
                                            'safety_notices': tool_res.get('safety_notices', []),
                                        },
                                        ensure_ascii=False,
                                    ),
                                )
                            except (CallLioToolNotAllowedError, CallLioToolValidationError, MedicalRedlineError, SensitiveDataError) as exc:
                                err_payload = {'ok': False, 'error': type(exc).__name__}
                                await adapter.send_tool_output(call_id or '', json.dumps(err_payload))

                        elif ev_type == 'session.error':
                            end_reason = 'upstream_error'
                            await _safe_send(ev)
                            stop_event.set()
                            return
                except Exception:
                    stop_event.set()

            async def _watchdog() -> None:
                nonlocal end_reason
                assert adapter is not None
                interval = max(0.05, float(runtime.ws_watchdog_interval_seconds))
                while not stop_event.is_set():
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=interval)
                        return
                    except asyncio.TimeoutError:
                        pass
                    now_mono = float(runtime.gateway._mono())
                    idle_for = now_mono - client_last_activity[0]
                    if idle_for >= runtime.gateway._zombie_timeout_seconds:
                        end_reason = 'zombie_heartbeat_timeout'
                        # Deliver structured session.error BEFORE closing upstream so _upstream_to_client
                        # EOF cannot race ahead and drop the client error notification.
                        await _safe_send({'type': 'session.error', 'code': 'heartbeat_timeout'})
                        await adapter.close('zombie_heartbeat_timeout')
                        stop_event.set()
                        return
                    # P1-1: Never overwrite upstream-acked STANDBY_HALF_PRICE with speech_active!
                    if upstream_in_standby[0]:
                        hb_ev = 'standby_tick'
                    elif client_muted[0]:
                        hb_ev = 'silence'
                    else:
                        hb_ev = 'speech_active'
                    try:
                        hb = await _run_sync(
                            runtime.gateway.process_heartbeat,
                            session_id=claims.session_id,
                            account_id=claims.account_id,
                            event=hb_ev,
                        )
                    except Exception:
                        stop_event.set()
                        return
                    # P2-1: Push real total wallet remaining seconds (not clamped to 30:00 single-call cap)
                    rem = int(hb.get('wallet_total_remaining_seconds', hb.get('remaining_session_seconds', 0)))
                    await _safe_send({'type': 'wallet.balance', 'remaining_seconds': rem})
                    if hb.get('auto_hangup'):
                        end_reason = str(hb.get('end_reason') or 'wallet_exhausted')
                        err_code = (
                            'balance_exhausted'
                            if 'wallet' in end_reason or 'limit' in end_reason or 'cap' in end_reason
                            else end_reason
                        )
                        await _safe_send({'type': 'session.error', 'code': err_code})
                        await adapter.close(end_reason)
                        stop_event.set()
                        return

            # P0-1: Wrap all 3 background tasks in try/finally with shielded cancel+gather so zero tasks leak!
            tasks = [
                asyncio.create_task(_client_to_upstream()),
                asyncio.create_task(_upstream_to_client()),
                asyncio.create_task(_watchdog()),
            ]
            try:
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                stop_event.set()
                with anyio.CancelScope(shield=True):
                    for task in tasks:
                        if not task.done():
                            task.cancel()
                    try:
                        await asyncio.shield(asyncio.gather(*tasks, return_exceptions=True))
                    except BaseException:
                        pass

            # P0-1: ALWAYS settle billing & release PG17 single-active lease BEFORE closing client WebSocket!
            await _shielded_finalize()

            close_code = (
                CALL_LIO_WS_CLOSE_BALANCE_EXHAUSTED
                if 'wallet' in end_reason or 'balance' in end_reason or 'cap' in end_reason
                else CALL_LIO_WS_CLOSE_NORMAL
            )
            try:
                await websocket.close(code=close_code)
            except Exception:
                pass
        finally:
            await _shielded_finalize()

    # -----------------------------------------------------------------------
    # Control-Plane HTTP Session Routes (RT-27: All 4 Offloaded via Threadpool)
    # -----------------------------------------------------------------------

    @app.post('/v1/call-lio/session/start')
    async def start_call_lio_session(request: Request):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            return _disabled_response(request, gateway=runtime.gateway)
        auth = await _resolve_auth_async(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        account_id, tier = auth

        body, err = await _read_bounded_json_dict(request)
        if err is not None or body is None:
            return err

        raw_ctx = body.get('audio_context')
        if raw_ctx is not None and not isinstance(raw_ctx, dict):
            return _json_response({'ok': False, 'code': 'invalid_audio_context'}, status_code=400)
        ctx = raw_ctx if isinstance(raw_ctx, dict) else {}

        raw_region = body.get('pool_region', 'overseas')
        if raw_region not in ('overseas', 'cn_mainland'):
            return _json_response({'ok': False, 'code': 'unsupported_pool_region'}, status_code=400)

        try:
            result = await _run_sync(
                runtime.gateway.start_session,
                account_id=account_id,
                locale=str(body.get('locale') or 'en'),
                tier=tier,
                pool_region=raw_region,
                transport_mode=str(body.get('transport_mode') or 'webrtc'),
                vad_mode=str(body.get('vad_mode') or 'semantic_vad'),
                client_track_hint=str(body.get('client_track_hint') or 'auto'),
                tour_id=ctx.get('tour_id') if 'tour_id' in ctx else body.get('tour_id'),
                waypoint_id=ctx.get('waypoint_id') if 'waypoint_id' in ctx else body.get('waypoint_id'),
                place_id=ctx.get('place_id') if 'place_id' in ctx else body.get('place_id'),
                env_override=env_src,
            )
        except CallLioDisabledError:
            return _disabled_response(request, gateway=runtime.gateway)
        except CallLioPersistenceRequiredError as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=503)
        except CallLioUpstreamUnavailableError as exc:
            return _json_response({'ok': False, 'code': exc.code}, status_code=503)
        except CallLioConcurrencyError:
            return _json_response({'ok': False, 'code': 'concurrent_call_limit_exceeded'}, status_code=409)
        except (CallLioAudioContextError, CallLioComplianceError, VoiceLensComplianceError, CrossRegionFallbackError, ValueError) as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=400)

        return _json_response(
            result,
            status_code=int(result.get('status_code', 200)),
            retry_after=int(result.get('retry_after_seconds', 0)),
        )

    @app.post('/v1/call-lio/session/{session_id}/heartbeat')
    async def call_lio_heartbeat(session_id: str, request: Request):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            return _disabled_response(request, gateway=runtime.gateway)
        auth = await _resolve_auth_async(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        account_id, _ = auth

        body, err = await _read_bounded_json_dict(request)
        if err is not None or body is None:
            return err

        # P0-1: NEVER accept client-supplied delta_seconds over HTTP (server monotonic clock ONLY!)
        if 'delta_seconds' in body and body['delta_seconds'] is not None:
            return _json_response({'ok': False, 'code': 'client_delta_seconds_forbidden'}, status_code=400)

        raw_snippet = body.get('transcript_snippet')
        if raw_snippet is not None and type(raw_snippet) is not str:
            return _json_response({'ok': False, 'code': 'invalid_transcript_snippet'}, status_code=400)

        raw_paused_ack = body.get('upstream_paused_ack')
        if raw_paused_ack is not None and type(raw_paused_ack) is not bool:
            return _json_response({'ok': False, 'code': 'invalid_upstream_paused_ack'}, status_code=400)

        try:
            result = await _run_sync(
                runtime.gateway.process_heartbeat,
                session_id=session_id,
                account_id=account_id,
                event=str(body.get('event') or ''),
                noise_db=body.get('noise_db'),
                transcript_snippet=raw_snippet,
                upstream_paused_ack=raw_paused_ack,
            )
        except CallLioSessionNotFoundError:
            return _json_response({'ok': False, 'code': 'session_not_found'}, status_code=404)
        except (CallLioStateError, CallLioComplianceError, ValueError) as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=400)

        return _json_response(result, status_code=200)

    @app.post('/v1/call-lio/session/{session_id}/tool-call')
    async def call_lio_tool_callback(session_id: str, request: Request):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            return _disabled_response(request, gateway=runtime.gateway)
        auth = await _resolve_auth_async(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        account_id, _ = auth

        body, err = await _read_bounded_json_dict(request)
        if err is not None or body is None:
            return err

        try:
            result = await _run_sync(
                runtime.gateway.execute_tool_call,
                session_id=session_id,
                account_id=account_id,
                tool_name=str(body.get('tool_name') or ''),
                arguments=body.get('arguments'),
                call_id=body.get('call_id'),
            )
        except CallLioSessionNotFoundError:
            return _json_response({'ok': False, 'code': 'session_not_found'}, status_code=404)
        except CallLioToolNotAllowedError as exc:
            return _json_response({'ok': False, 'code': 'tool_not_allowed', 'detail': str(exc)}, status_code=403)
        except MedicalRedlineError:
            sos_card = await _run_sync(runtime.gateway.get_sos_card, locale=str(body.get('locale') or 'en'))
            return _json_response(
                {
                    'ok': False,
                    'code': 'medical_redline_blocked',
                    'sos_card': sos_card,
                },
                status_code=422,
            )
        except (CallLioToolValidationError, CallLioComplianceError, CallLioStateError, SensitiveDataError, ValueError) as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=422)

        return _json_response(result, status_code=200)

    @app.post('/v1/call-lio/session/{session_id}/end')
    async def end_call_lio_session(session_id: str, request: Request):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            return _disabled_response(request, gateway=runtime.gateway)
        auth = await _resolve_auth_async(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        account_id, _ = auth

        body, err = await _read_bounded_json_dict(request, allow_empty=True)
        if err is not None or body is None:
            return err

        confirmed = body.get('confirmed_changes')
        if confirmed is not None and not isinstance(confirmed, list):
            return _json_response({'ok': False, 'code': 'confirmed_changes_must_be_list'}, status_code=400)
        turns = body.get('transcript_turns')
        if turns is not None and not isinstance(turns, list):
            return _json_response({'ok': False, 'code': 'transcript_turns_must_be_list'}, status_code=400)

        # P1-4: strictly truncate incoming lists BEFORE handing off to gateway/sanitizer
        bounded_confirmed = (confirmed or [])[:_MAX_CONFIRMED_CHANGES_IN_BODY]
        bounded_turns = (turns or [])[:_MAX_TRANSCRIPT_TURNS_IN_BODY]

        try:
            result = await _run_sync(
                runtime.gateway.end_session,
                session_id=session_id,
                account_id=account_id,
                end_reason=str(body.get('end_reason') or 'user_hangup'),
                confirmed_changes=bounded_confirmed,
                transcript_turns=bounded_turns,
            )
        except CallLioSessionNotFoundError:
            return _json_response({'ok': False, 'code': 'session_not_found'}, status_code=404)
        except (CallLioComplianceError, ValueError) as exc:
            return _json_response({'ok': False, 'code': str(exc)}, status_code=400)

        return _json_response(result, status_code=200)
