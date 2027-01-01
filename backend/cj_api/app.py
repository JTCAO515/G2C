"""Local foundation only: no business data or external provider access."""
import os
from pathlib import Path
import json
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from fastapi.responses import JSONResponse
from .generated import ProbeResponse, ErrorResponse

ROOT = Path(__file__).resolve().parents[2]

def error_body(request_id, code, category, en, zh, recovery="do_not_retry"):
    return ErrorResponse.model_validate({"request_id": request_id, "error": {
        "code": code, "category": category, "message_en": en, "message_zh": zh,
        "outcome": "failed", "recovery": recovery
    }}).model_dump(mode="json")

def create_app(*, _message_boundary=None, _max_body_bytes=None, _history_configuration=None, _history_environment=None,
               _formal_message_receiver=None,
               _memory_boundary=None, _memory_configuration=None,
               _trip_boundary=None, _trip_configuration=None, _trip_modules=None, _trip_confirmation_signer=None,
               _needs_boundary=None, _needs_configuration=None, _needs_modules=None,
               _feedback_boundary=None, _feedback_configuration=None, _feedback_modules=None,
               _run_display_reader=None, _run_display_configuration=None, _run_display_modules=None,
               _manual_preview_boundary=None, _manual_preview_configuration=None, _manual_preview_modules=None,
               _usage_status_configuration=None, _usage_status_dependencies=None,
               _original_usage_reader=None, _original_usage_configuration=None, _original_usage_modules=None,
               _cleanup_progress_configuration=None, _cleanup_progress_dependencies=None,
               _memory_management_boundary=None, _memory_management_configuration=None,
               _feasibility_dependencies=None, _run_events_configuration=None, _run_events_reader=None,
               _v4_turns_engine=None, _v4_turns_auth_checker=None, _v4_turns_scope_resolver=None,
               _v4_turns_execution_bridge=None, _v4_turns_plan_request_factory=None,
               _v4_turns_sse_token_service=None, _v4_turns_direct_sse_base_url=None,
               _v4_turns_account_active_checker=None,
               _live_pulse_repository=None,
               _voice_lens_service=None,
               _call_lio_service=None,
               _commerce_services=None,
               _voice_wallet_services=None):
    if os.environ.get("CJ_ENV") != "local":
        raise RuntimeError("CJ_ENV must explicitly be local; other environments are not configured")
    # Load the required native solver before creating/serving the API. Fail-fast
    # here keeps one-time dependency loading out of the first request's budget.
    from cj_feasibility import solver as _solver_runtime
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.openapi = lambda: json.loads((ROOT / "contracts/api/openapi.json").read_text())

    @app.middleware("http")
    async def trace(request: Request, call_next):
        # Do not echo untrusted IDs or log request URLs, headers, bodies or exception strings.
        request.state.request_id = str(uuid4())
        try:
            response = await call_next(request)
        except Exception:
            response = JSONResponse(error_body(request.state.request_id, "INTERNAL_ERROR", "internal",
                                               "Request failed", "请求失败"), status_code=500)
        response.headers["X-Request-ID"] = request.state.request_id
        if "no-store" not in (response.headers.get("Cache-Control") or ""):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        return JSONResponse(error_body(request.state.request_id, code, "routing",
                                      "Request unavailable", "请求不可用"), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return JSONResponse(error_body(request.state.request_id, "INVALID_INPUT", "input",
                                      "Invalid request", "请求无效"), status_code=422)

    @app.get("/v1/probe", response_model=ProbeResponse)
    async def probe(request: Request):
        return ProbeResponse.model_validate({"contract_version": "1.0.0", "status": "ok",
                                             "request_id": request.state.request_id})
    from .message_routes import register_message_routes
    register_message_routes(app, _message_boundary, _max_body_bytes,_formal_message_receiver)
    from .history_routes import register_history_routes
    register_history_routes(app, _message_boundary, _history_configuration, _history_environment)
    from .memory_routes import register_memory_routes
    register_memory_routes(app, _memory_boundary, _memory_configuration)
    from .trip_routes import register_trip_routes
    register_trip_routes(app, _trip_boundary, _trip_configuration, _trip_modules)
    from .trip_confirmation_routes import register_trip_confirmations
    register_trip_confirmations(app, _trip_boundary, _trip_configuration, _trip_modules, _trip_confirmation_signer)
    from .needs_routes import register_needs_routes
    register_needs_routes(app, _needs_boundary, _needs_configuration, _needs_modules)
    from .feedback_routes import register_feedback_routes
    register_feedback_routes(app, _feedback_boundary, _feedback_configuration, _feedback_modules)
    from .run_display_routes import register_run_display_route
    register_run_display_route(app, _run_display_reader, _run_display_configuration, _run_display_modules)
    from .run_draft_status_routes import register_run_draft_status_route
    register_run_draft_status_route(app, _run_display_reader, _run_display_configuration, _run_display_modules)
    from .manual_preview_routes import register_manual_preview
    register_manual_preview(app, _manual_preview_boundary, _manual_preview_configuration, _manual_preview_modules)
    from .usage_status_routes import register_usage_status
    register_usage_status(app, _usage_status_configuration, _usage_status_dependencies)
    from .original_usage_routes import register_original_usage
    register_original_usage(app, _original_usage_reader, _original_usage_configuration, _original_usage_modules)
    from .cleanup_progress_routes import register_cleanup_progress
    register_cleanup_progress(app, _cleanup_progress_configuration, _cleanup_progress_dependencies)
    from .memory_management_routes import register_memory_management
    register_memory_management(app, _memory_management_boundary, _memory_management_configuration)
    from .feasibility_routes import register_feasibility
    register_feasibility(app, _feasibility_dependencies)
    from .run_events_routes import register_run_events_route
    events_reader = _run_display_reader if _run_events_reader is None else _run_events_reader
    register_run_events_route(app, events_reader, _run_display_configuration, _run_events_configuration,
                              travel_reader=_run_display_reader,legacy_reader=_run_display_reader)
    from .lio_v4_turns import derive_account_active_checker, register_v2_turns_routes
    from .sse_direct_token import ENV_SSE_DIRECT_BASE_URL, SseDirectTokenService
    resolved_sse_tokens = (
        _v4_turns_sse_token_service
        if _v4_turns_sse_token_service is not None
        else SseDirectTokenService.from_env(os.environ)
    )
    resolved_direct_sse_base = (
        _v4_turns_direct_sse_base_url
        if _v4_turns_direct_sse_base_url is not None
        else ((os.environ.get(ENV_SSE_DIRECT_BASE_URL) or '').strip() or None)
    )
    resolved_account_active = (
        _v4_turns_account_active_checker
        if _v4_turns_account_active_checker is not None
        else derive_account_active_checker(
            auth_checker=_v4_turns_auth_checker,
            message_boundary=_message_boundary,
            engine=_v4_turns_engine,
        )
    )
    register_v2_turns_routes(
        app,
        _v4_turns_engine,
        auth_checker=_v4_turns_auth_checker,
        message_boundary=_message_boundary,
        scope_resolver=_v4_turns_scope_resolver,
        execution_bridge=_v4_turns_execution_bridge,
        plan_request_factory=_v4_turns_plan_request_factory,
        sse_token_service=resolved_sse_tokens,
        direct_sse_base_url=resolved_direct_sse_base,
        account_active_checker=resolved_account_active,
    )
    from .live_pulse.routes import register_live_pulse_routes
    register_live_pulse_routes(
        app,
        boundary=_message_boundary,
        repository=_live_pulse_repository,
    )
    from .call_lio_routes import CallLioRuntimeService
    from .voice_lens_routes import VoiceLensRuntimeService, register_voice_lens_routes

    def _extract_strict_bearer(req: Request) -> str | None:
        values = req.headers.getlist('authorization')
        if len(values) != 1:
            return None
        scheme, sep, tok = values[0].partition(' ')
        if scheme.lower() != 'bearer' or not sep or not tok or ',' in tok or any(c.isspace() for c in tok):
            return None
        return tok

    def _derive_call_lio_jwt_auth_resolver():
        checker = _v4_turns_auth_checker or getattr(_message_boundary, 'checker', None)
        wallet_svc = _voice_wallet_services.wallet if _voice_wallet_services is not None else None
        wallet_auth = (
            _voice_wallet_services.auth_verifier
            if _voice_wallet_services is not None and _voice_wallet_services.auth_verifier is not None
            else None
        )

        def _resolve_tier(acct_id: str) -> str:
            if wallet_svc is not None:
                try:
                    snap = wallet_svc.get_wallet(acct_id)
                    if snap.pass_seconds_remaining > 0 or snap.topup_seconds_remaining > 0:
                        return 'paid'
                except Exception:
                    pass
            return 'free'

        def _is_account_active(acct_id: str) -> bool:
            if resolved_account_active is None:
                return True
            try:
                return bool(resolved_account_active(acct_id))
            except Exception:
                return False

        if checker is not None:
            def _jwt_resolver(req: Request):
                token = _extract_strict_bearer(req)
                if token is None:
                    return None
                try:
                    decision = checker.check(token)
                except Exception:
                    return None
                principal = getattr(decision, 'principal', None)
                if not getattr(decision, 'allowed', False) or principal is None:
                    return None
                acct_id = f'local:{principal.issuer}:{principal.subject}'
                # P1-4: Fail-closed when account is erased/deactivated in account_active_checker
                if not _is_account_active(acct_id):
                    return None
                return acct_id, _resolve_tier(acct_id)

            return _jwt_resolver

        if wallet_auth is not None:
            def _wallet_auth_resolver(req: Request):
                try:
                    caller = wallet_auth(req)
                except Exception:
                    return None
                if caller is None or not getattr(caller, 'account_id', None):
                    return None
                acct_id = str(caller.account_id)
                if not _is_account_active(acct_id):
                    return None
                return acct_id, _resolve_tier(acct_id)

            return _wallet_auth_resolver

        return None

    derived_jwt_auth = _derive_call_lio_jwt_auth_resolver()
    resolved_vl = _voice_lens_service if _voice_lens_service is not None else VoiceLensRuntimeService.default_fail_closed()
    if resolved_vl.auth_resolver is None and derived_jwt_auth is not None:
        resolved_vl.auth_resolver = derived_jwt_auth
    if _call_lio_service is not None:
        if _call_lio_service.auth_resolver is None and resolved_vl.auth_resolver is not None:
            _call_lio_service.auth_resolver = resolved_vl.auth_resolver
        resolved_vl.call_lio_service = _call_lio_service
    elif resolved_vl.call_lio_service is None:
        resolved_vl.call_lio_service = CallLioRuntimeService.default_fail_closed(
            env=resolved_vl.env,
            auth_resolver=resolved_vl.auth_resolver,
            wallet_port=(_voice_wallet_services.wallet if _voice_wallet_services is not None else None),
            production_mode=True,
        )
    register_voice_lens_routes(app, resolved_vl)
    # RT-10: Mount commerce (Trip Pass StoreKit 2 IAP sync) and voice_wallet IAP sync routes
    # directly on the primary FastAPI app (strictly fail-closed behind switches & auth verifier).
    from .commerce.api import CommerceServices, register_commerce_routes
    if _commerce_services is not None:
        if _voice_wallet_services is not None:
            if _commerce_services.voice_wallet_service is None:
                _commerce_services.voice_wallet_service = _voice_wallet_services.wallet
            if _commerce_services.voice_pack_jws_verifier is None and _voice_wallet_services.apple_jws_verifier is not None:
                _commerce_services.voice_pack_jws_verifier = _voice_wallet_services.apple_jws_verifier
            if _commerce_services.sku_catalog is None and _voice_wallet_services.catalog is not None:
                _commerce_services.sku_catalog = _voice_wallet_services.catalog
        register_commerce_routes(app, _commerce_services)
    else:
        default_commerce = CommerceServices(
            voice_wallet_service=(
                _voice_wallet_services.wallet
                if _voice_wallet_services is not None
                else None
            ),
            voice_pack_jws_verifier=(
                _voice_wallet_services.apple_jws_verifier
                if _voice_wallet_services is not None
                else None
            ),
            env_provider=(
                _voice_wallet_services.env_provider
                if _voice_wallet_services is not None
                else (lambda: os.environ)
            ),
            clock=(
                _voice_wallet_services.clock
                if _voice_wallet_services is not None
                else CommerceServices().clock
            ),
            sku_catalog=(
                _voice_wallet_services.catalog
                if _voice_wallet_services is not None
                else None
            ),
        )
        if _voice_wallet_services is not None and _voice_wallet_services.auth_verifier is not None:
            from .commerce.api import CallerIdentity

            def _bridge_wallet_auth(req: Request) -> CallerIdentity | None:
                caller = _voice_wallet_services.auth_verifier(req)
                if caller is None or not caller.account_id:
                    return None
                return CallerIdentity(user_id=caller.account_id, is_admin=caller.is_admin)

            default_commerce.auth_verifier = _bridge_wallet_auth
        register_commerce_routes(app, default_commerce)
    return app
