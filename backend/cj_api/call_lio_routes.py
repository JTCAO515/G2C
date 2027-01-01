"""FastAPI control-plane HTTP routes for Call Lio (Build 115-B, #2969).

Control-plane ONLY — audio media streams NEVER transit or proxy through the HK server
(clients connect directly to DashScope ``qwen-audio-4-live`` WebRTC / ``/api-ws/v1/live`` or
Google ``gemini-live-1`` Live Interactions ``v1beta`` WebRTC using short-lived ephemeral tokens).

Security & anti-DoS hardening:
  - Strict 64 KiB body size cap on ALL Call Lio POST endpoints (HTTP 413 on oversized bodies).
  - HTTP ``/heartbeat`` strictly rejects client-forged ``delta_seconds`` and client ``tool_wait_*``
    (billing clock is strictly server-owned monotonic clock!).
  - Bounded list sizes on ``/end`` (``confirmed_changes <= 20``, ``transcript_turns <= 64``).
  - Permanently free ``GET /v1/call-lio/sos`` (110/120/consulates) NEVER gated by balance or switch.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from typing import Any, Callable, Mapping

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .call_lio_audio_context import CallLioAudioContextError
from .call_lio_config import (
    CALL_LIO_MAX_BODY_BYTES,
    CallLioComplianceError,
    CallLioDisabledError,
    is_call_lio_enabled,
)
from .call_lio_gateway import (
    CallLioConcurrencyError,
    CallLioGateway,
    CallLioPersistenceRequiredError,
    CallLioSessionNotFoundError,
    CallLioStateError,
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


@dataclass
class CallLioRuntimeService:
    gateway: CallLioGateway
    env: Mapping[str, str] | None = None
    auth_resolver: CallLioAuthResolver | None = None

    @classmethod
    def default_fail_closed(
        cls,
        *,
        env: Mapping[str, str] | None = None,
        auth_resolver: CallLioAuthResolver | None = None,
    ) -> 'CallLioRuntimeService':
        return cls(
            gateway=CallLioGateway(env=env),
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


def _resolve_auth(request: Request, runtime: CallLioRuntimeService) -> tuple[str, UserTier] | None:
    if runtime.auth_resolver is not None:
        return runtime.auth_resolver(request)
    return None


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
    """Mount Call Lio control-plane HTTP routes onto FastAPI (strictly fail-closed except free SOS)."""
    runtime = (
        service
        if service is not None
        else CallLioRuntimeService.default_fail_closed(env=env, auth_resolver=auth_resolver)
    )

    @app.get('/v1/call-lio/sos')
    async def call_lio_static_sos(request: Request):
        # Compliance redline: SOS 110/120/consulate static card is ALWAYS free & NEVER blocked!
        loc = str(request.query_params.get('locale') or 'en')
        return _json_response({'ok': True, 'sos_card': runtime.gateway.get_sos_card(locale=loc)}, status_code=200)

    @app.post('/v1/call-lio/session/start')
    async def start_call_lio_session(request: Request):
        env_src = runtime.resolve_env()
        if not is_call_lio_enabled(env_src):
            return _disabled_response(request, gateway=runtime.gateway)
        auth = _resolve_auth(request, runtime)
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
            result = runtime.gateway.start_session(
                account_id=account_id,
                locale=str(body.get('locale') or 'en'),
                tier=tier,
                pool_region=raw_region,
                transport_mode=str(body.get('transport_mode') or 'webrtc'),  # type: ignore[arg-type]
                vad_mode=str(body.get('vad_mode') or 'semantic_vad'),  # type: ignore[arg-type]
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
        auth = _resolve_auth(request, runtime)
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
            result = runtime.gateway.process_heartbeat(
                session_id=session_id,
                account_id=account_id,
                event=str(body.get('event') or ''),  # type: ignore[arg-type]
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
        auth = _resolve_auth(request, runtime)
        if auth is None:
            return _unauthorized_response(request)
        account_id, _ = auth

        body, err = await _read_bounded_json_dict(request)
        if err is not None or body is None:
            return err

        try:
            result = runtime.gateway.execute_tool_call(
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
            return _json_response(
                {
                    'ok': False,
                    'code': 'medical_redline_blocked',
                    'sos_card': runtime.gateway.get_sos_card(locale=str(body.get('locale') or 'en')),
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
        auth = _resolve_auth(request, runtime)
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
            result = runtime.gateway.end_session(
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
