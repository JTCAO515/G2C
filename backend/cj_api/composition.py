"""Explicit local-only composition of AUTH and MESSAGE internal modules.

No public routes, environment credentials, identity defaults, policy cache, database
provisioning, implicit repository partition or paid/provider dispatch is created here.
"""
import importlib


class CompositionUnavailable(RuntimeError):
    pass


# Internal modules each composition consumes. Plain imports from this repository:
# the Git commit is the pin; CI verifies the combination (ADR-0004).
_AUTH = ('cj_auth', 'cj_auth.admission', 'cj_auth.interfaces', 'cj_auth.jwt_adapter')
_READ_AUTH = ('cj_auth', 'cj_auth.interfaces', 'cj_auth.admission', 'cj_auth.jwt_adapter',
              'cj_auth.read_context')
_MEMORY = ('cj_memory', 'cj_memory.consumption', 'cj_memory.domain', 'cj_memory.lifecycle',
           'cj_memory.manual', 'cj_memory.operation', 'cj_memory.postgres')
_MESSAGE = ('cj_message', 'cj_message.auth_boundary', 'cj_message.domain', 'cj_message.postgres')
_NEEDS = ('cj_needs', 'cj_needs.boundary', 'cj_needs.domain', 'cj_needs.postgres',
          'cj_needs.protected_read')
_RUN = ('cj_run', 'cj_run.usage_binding', 'cj_run.core', 'cj_run.postgres', 'cj_run.diagnostics')
_TRIP = ('cj_trip', 'cj_trip.domain', 'cj_trip.auth_boundary', 'cj_trip.postgres', 'cj_trip.operation')
MODULE_SETS = {
    'cleanup_progress': (*_READ_AUTH, 'cj_cleanup', 'cj_cleanup.core', 'cj_cleanup.postgres',
                         'cj_cleanup.protected_progress'),
    'composition': (*_AUTH, *_MESSAGE),
    'feasibility': (*_READ_AUTH, *_NEEDS, 'cj_feasibility', 'cj_feasibility.current_read',
                    'cj_feasibility.protected_current', 'cj_feasibility.validator'),
    'feedback': (*_AUTH, *_MESSAGE, *_RUN, 'cj_feedback.domain', 'cj_feedback.postgres',
                 'cj_feedback.sources', 'cj_feedback.boundary', 'cj_feedback'),
    'manual_preview': (*_AUTH, *_TRIP, 'cj_manual_edit', 'cj_manual_edit.core'),
    'memory_management': (*_READ_AUTH, *_MEMORY, 'cj_memory_management', 'cj_memory_management.domain',
                          'cj_memory_management.guarded', 'cj_memory_management.postgres',
                          'cj_memory_management.service'),
    'memory': (*_AUTH, *_MEMORY),
    'needs': (*_READ_AUTH, *_NEEDS),
    'original_usage': (*_AUTH, *_MESSAGE, *_RUN, 'cj_run.display_snapshot', 'cj_run.original_usage_read'),
    'run_display': (*_AUTH, *_MESSAGE, *_RUN, 'cj_run.display_snapshot'),
    'session_auth': ('cj_auth', 'cj_auth.interfaces', 'cj_auth.admission', 'cj_auth.jwt_adapter',
                     'cj_auth.composition', 'cj_auth.read_context', 'cj_auth.session_binding',
                     'cj_auth.session_admission'),
    'trip': (*_AUTH, *_TRIP),
    'usage_status': (*_READ_AUTH, 'cj_usage', 'cj_usage.core', 'cj_usage.codec', 'cj_usage.postgres',
                     'cj_usage.read_status', 'cj_usage.protected_status'),
}


def _internal_modules(set_name='composition'):
    loaded = {}
    for module in MODULE_SETS[set_name]:
        try:
            loaded[module] = importlib.import_module(module)
        except ImportError:
            raise CompositionUnavailable('Internal dependencies are required') from None
    return loaded


def _strict_admission_checker(modules, jwt_configuration, verification_keys, access_provider):
    """The fixed STRICT_V1 verifier and admission checker shared by the local wire boundaries."""
    auth = modules['cj_auth.jwt_adapter']
    if (not isinstance(jwt_configuration, auth.JWTConfiguration)
            or jwt_configuration.profile is not auth.JWTProfile.STRICT_V1):
        raise CompositionUnavailable('Fixed strict AUTH profile required')
    return modules['cj_auth.admission'].AdmissionChecker(
        auth.PyJWTVerifier(jwt_configuration, verification_keys), access_provider)


def build_message_boundary(*, environment, jwt_configuration, verification_keys,
                           access_provider, resolve_repository, new_run_id, resolve_travel_repository=None):
    """Host-provided dependencies only; caller request fields cannot configure this.

    Repository resolution must bind approved environment/profile and verified
    issuer/subject to stable storage. Token timestamps are not a storage partition.
    Gate rechecks do not implement a DB-linked atomic revocation fence.
    """
    if (environment != 'local' or jwt_configuration is None or verification_keys is None
            or access_provider is None or resolve_repository is None or new_run_id is None):
        raise CompositionUnavailable('Explicit local JWT, policy and repository configuration required')
    try:
        modules = _internal_modules()
    except CompositionUnavailable:
        raise
    except (ImportError, OSError, ValueError):
        raise CompositionUnavailable('Internal dependencies are unavailable') from None
    auth = modules['cj_auth.jwt_adapter']
    if not isinstance(jwt_configuration, auth.JWTConfiguration):
        raise CompositionUnavailable('Fixed AUTH JWTConfiguration required')
    if jwt_configuration.profile is not auth.JWTProfile.STRICT_V1:
        raise CompositionUnavailable('This composition slice requires the strict JWT profile')
    verifier = auth.PyJWTVerifier(jwt_configuration, verification_keys)
    checker = modules['cj_auth.admission'].AdmissionChecker(verifier, access_provider)
    return modules['cj_message.auth_boundary'].Boundary(checker, resolve_repository, new_run_id,
                                                      resolve_travel_repository=resolve_travel_repository)


def create_composed_app(*, environment, jwt_configuration, verification_keys,
                        access_provider, resolve_repository, new_run_id, max_body_bytes, history_configuration=None,
                        memory_configuration=None, resolve_memory_binding=None, memory_source_policy=None,
                        trip_configuration=None, resolve_trip=None, trip_confirmation_validator=None, trip_confirmation_signer=None,
                        needs_configuration=None, resolve_needs=None, needs_repository_factory=None,
                        feedback_configuration=None, resolve_feedback=None, resolve_feedback_run=None,feedback_scope_binder=None,feedback_scope_current=None,
                        run_display_configuration=None, resolve_run_display=None, run_display_message_boundary=None,
                        manual_preview_configuration=None,
                        usage_status_configuration=None,resolve_usage_status=None,
                        original_usage_configuration=None,resolve_original_usage_run=None,
                        cleanup_progress_configuration=None,resolve_cleanup_progress=None,cleanup_gateway=None,
                        run_events_configuration=None, resolve_travel_repository=None,formal_memory_producer=None,
                        ops_console=None, ops_roster=None,
                        v4_turns_engine=None, v4_turns_auth_checker=None, v4_turns_scope_resolver=None,
                        v4_turns_execution_bridge=None, v4_turns_plan_request_factory=None,
                        voice_wallet_services=None, call_lio_service=None, commerce_services=None):
    """No zero-argument/public production configuration exists."""
    if type(max_body_bytes) is not int or max_body_bytes <= 0:
        raise CompositionUnavailable('Explicit positive body byte limit required')

    def checked_run_id():
        value = new_run_id()
        if not isinstance(value, str) or not value.strip():
            raise CompositionUnavailable('Host run ID factory returned invalid value')
        return value  # no trim/normalization of valid opaque IDs

    if new_run_id is None:
        raise CompositionUnavailable('Explicit run ID factory required')
    boundary = build_message_boundary(environment=environment, jwt_configuration=jwt_configuration,
        verification_keys=verification_keys, access_provider=access_provider,
        resolve_repository=resolve_repository, new_run_id=checked_run_id,
        resolve_travel_repository=resolve_travel_repository)
    from .history_config import HistoryWireConfiguration
    if history_configuration is not None and not isinstance(history_configuration,HistoryWireConfiguration):
        raise CompositionUnavailable('Explicit history configuration required')
    memory_boundary = None
    if any(value is not None for value in (memory_configuration,resolve_memory_binding,memory_source_policy)):
        from .memory_boundary import MemoryWireConfiguration, build_memory_boundary
        if type(memory_configuration) is not MemoryWireConfiguration:
            raise CompositionUnavailable('Explicit memory configuration/binding/domain policy required')
        memory_boundary = build_memory_boundary(environment=environment,jwt_configuration=jwt_configuration,
            verification_keys=verification_keys,access_provider=access_provider,
            resolve_binding=resolve_memory_binding,source_policy=memory_source_policy)
    if trip_confirmation_signer is not None:
        from cj_trip.confirmation import ConfirmationSigner
        if type(trip_confirmation_signer) is not ConfirmationSigner or trip_confirmation_validator is not None:
            raise CompositionUnavailable("One explicit confirmation issuer/validator required")
        trip_confirmation_validator = trip_confirmation_signer
    trip_boundary = trip_modules = None
    if any(value is not None for value in (trip_configuration,resolve_trip,trip_confirmation_validator)):
        from .trip_composition import TripWireConfiguration, build_trip_boundary
        if type(trip_configuration) is not TripWireConfiguration:
            raise CompositionUnavailable('Explicit TRIP configuration/resolver required')
        trip_boundary,trip_modules = build_trip_boundary(environment=environment,jwt_configuration=jwt_configuration,
            verification_keys=verification_keys,access_provider=access_provider,
            resolve=resolve_trip,confirmation_validator=trip_confirmation_validator)
    needs_boundary = needs_modules = None
    if needs_configuration is not None or resolve_needs is not None or needs_repository_factory is not None:
        from .needs_composition import NeedsWireConfiguration, build_needs_boundary
        if type(needs_configuration) is not NeedsWireConfiguration:
            raise CompositionUnavailable('Explicit NEEDS configuration/resolver required')
        needs_boundary,needs_modules = build_needs_boundary(environment=environment,jwt_configuration=jwt_configuration,
            verification_keys=verification_keys,access_provider=access_provider,resolve=resolve_needs,
            repository_factory=needs_repository_factory)
    feedback_boundary = feedback_modules = None
    if any(value is not None for value in (feedback_configuration,resolve_feedback,resolve_feedback_run,feedback_scope_binder,feedback_scope_current)):
        from .feedback_composition import FeedbackWireConfiguration, _feedback_with_shared_message
        if type(feedback_configuration) is not FeedbackWireConfiguration:
            raise CompositionUnavailable('Explicit FEEDBACK configuration/resolver required')
        feedback_boundary,feedback_modules = _feedback_with_shared_message(boundary,resolve_feedback,resolve_feedback_run,scope_binder=feedback_scope_binder,scope_current=feedback_scope_current)
    run_display_reader = run_display_modules = run_events_reader = None
    if run_display_configuration is not None or resolve_run_display is not None or run_display_message_boundary is not None:
        from .run_display_composition import _attach_run_display
        run_display_reader,run_display_modules = _attach_run_display(boundary,resolve_run_display,run_display_configuration)
        if run_display_message_boundary is not None:
            # The events reader is also the source of the original cancellation boundary.
            run_events_reader = run_display_reader
            run_display_reader,run_display_modules = _attach_run_display(
                run_display_message_boundary,resolve_run_display,run_display_configuration)
    preview_boundary = preview_modules = None
    if manual_preview_configuration is not None:
        if trip_boundary is None:raise CompositionUnavailable('Manual preview requires the existing configured TRIP boundary')
        from .manual_preview_composition import _attach_manual_preview
        preview_boundary,preview_modules = _attach_manual_preview(trip_boundary,manual_preview_configuration)
    usage_status_dependencies = None
    if usage_status_configuration is not None or resolve_usage_status is not None:
        from .usage_status_composition import _usage_status_from_checker
        usage_status_dependencies = _usage_status_from_checker(boundary.checker,resolve_usage_status,usage_status_configuration,
            environment=environment,issuer=jwt_configuration.issuer,audience=jwt_configuration.audience)
    original_usage_reader = original_usage_modules = None
    if original_usage_configuration is not None or resolve_original_usage_run is not None:
        from .original_usage_composition import _attach_original_usage
        original_usage_reader,original_usage_modules = _attach_original_usage(boundary,resolve_original_usage_run,original_usage_configuration)
    cleanup_progress_dependencies = None
    if cleanup_progress_configuration is not None or resolve_cleanup_progress is not None:
        from .cleanup_progress_composition import _cleanup_progress_from_checker
        cleanup_progress_dependencies = _cleanup_progress_from_checker(boundary.checker,resolve_cleanup_progress,cleanup_progress_configuration,
            environment=environment,issuer=jwt_configuration.issuer,audience=jwt_configuration.audience)
    if (v4_turns_execution_bridge is not None or v4_turns_plan_request_factory is not None) and v4_turns_engine is None:
        raise CompositionUnavailable('v4_turns_engine required when wiring v4 execution bridge or plan request factory')
    from .app import create_app
    from .lio_v4_turns import derive_account_active_checker
    from dataclasses import replace as _replace_dc
    from cj_auth.interfaces import AdmissionStatus

    account_active_checker = derive_account_active_checker(
        auth_checker=v4_turns_auth_checker,
        message_boundary=boundary,
        engine=v4_turns_engine,
    )

    def _extract_strict_bearer_token(request):
        values = request.headers.getlist('authorization')
        if len(values) != 1:
            return None
        scheme, sep, tok = values[0].partition(' ')
        if scheme.lower() != 'bearer' or not sep or not tok or ',' in tok or any(c.isspace() for c in tok):
            return None
        return tok

    def _verify_boundary_principal(request):
        token = _extract_strict_bearer_token(request)
        if token is None:
            return None
        try:
            decision = boundary.checker.check(token)
        except Exception:
            return None
        principal = getattr(decision, 'principal', None)
        if getattr(decision, 'status', None) is not AdmissionStatus.ALLOWED or principal is None:
            return None
        acct_id = f'local:{principal.issuer}:{principal.subject}'
        if account_active_checker is not None:
            try:
                active = bool(account_active_checker(acct_id))
            except Exception:
                active = False
            if not active:
                return None
        return principal

    resolved_voice_wallet_services = voice_wallet_services
    if resolved_voice_wallet_services is not None and resolved_voice_wallet_services.auth_verifier is None:
        from .voice_wallet import VoiceWalletCaller

        def _wallet_auth_from_boundary(request):
            principal = _verify_boundary_principal(request)
            if principal is None:
                return None
            return VoiceWalletCaller(account_id=f'local:{principal.issuer}:{principal.subject}', is_admin=False)

        resolved_voice_wallet_services = _replace_dc(
            resolved_voice_wallet_services,
            auth_verifier=_wallet_auth_from_boundary,
        )

    resolved_call_lio_service = call_lio_service
    if resolved_call_lio_service is not None and resolved_call_lio_service.auth_resolver is None:
        wallet_svc = (
            resolved_voice_wallet_services.wallet
            if resolved_voice_wallet_services is not None
            else getattr(resolved_call_lio_service.gateway, 'wallet', None)
        )

        def _call_lio_auth_from_boundary(request):
            principal = _verify_boundary_principal(request)
            if principal is None:
                return None
            acct_id = f'local:{principal.issuer}:{principal.subject}'
            tier = 'free'
            if wallet_svc is not None:
                try:
                    snap = wallet_svc.get_wallet(acct_id)
                    if snap.pass_seconds_remaining > 0 or snap.topup_seconds_remaining > 0:
                        tier = 'paid'
                except Exception:
                    pass
            return acct_id, tier

        resolved_call_lio_service = _replace_dc(
            resolved_call_lio_service,
            auth_resolver=_call_lio_auth_from_boundary,
        )

    resolved_commerce_services = commerce_services
    if resolved_commerce_services is not None and resolved_commerce_services.auth_verifier is None:
        from .commerce.api import CallerIdentity

        def _commerce_auth_from_boundary(request):
            principal = _verify_boundary_principal(request)
            if principal is None:
                return None
            return CallerIdentity(
                user_id=f'local:{principal.issuer}:{principal.subject}',
                subject=principal.subject,
                is_admin=False,
            )

        resolved_commerce_services = _replace_dc(
            resolved_commerce_services,
            auth_verifier=_commerce_auth_from_boundary,
        )

    def formal_receive(token,raw,project):return boundary.receive_formal_memory(token,raw,formal_memory_producer,project)
    app=create_app(_message_boundary=boundary, _max_body_bytes=max_body_bytes,
                      _formal_message_receiver=None if formal_memory_producer is None else formal_receive,
                      _history_configuration=history_configuration, _history_environment=environment,
                      _memory_boundary=memory_boundary, _memory_configuration=memory_configuration,
                      _trip_boundary=trip_boundary, _trip_configuration=trip_configuration, _trip_modules=trip_modules,
                      _trip_confirmation_signer=trip_confirmation_signer,
                      _needs_boundary=needs_boundary, _needs_configuration=needs_configuration, _needs_modules=needs_modules,
                      _feedback_boundary=feedback_boundary, _feedback_configuration=feedback_configuration, _feedback_modules=feedback_modules,
                      _run_display_reader=run_display_reader, _run_display_configuration=run_display_configuration, _run_display_modules=run_display_modules,
                      _manual_preview_boundary=preview_boundary,_manual_preview_configuration=manual_preview_configuration,_manual_preview_modules=preview_modules,
                      _usage_status_configuration=usage_status_configuration,_usage_status_dependencies=usage_status_dependencies,
                      _original_usage_reader=original_usage_reader,_original_usage_configuration=original_usage_configuration,_original_usage_modules=original_usage_modules,
                      _cleanup_progress_configuration=cleanup_progress_configuration,_cleanup_progress_dependencies=cleanup_progress_dependencies,
                      _run_events_configuration=run_events_configuration, _run_events_reader=run_events_reader,
                      _v4_turns_engine=v4_turns_engine, _v4_turns_auth_checker=v4_turns_auth_checker,
                      _v4_turns_scope_resolver=v4_turns_scope_resolver,
                      _v4_turns_execution_bridge=v4_turns_execution_bridge,
                      _v4_turns_plan_request_factory=v4_turns_plan_request_factory,
                      _call_lio_service=resolved_call_lio_service,
                      _commerce_services=resolved_commerce_services,
                      _voice_wallet_services=resolved_voice_wallet_services)
    if cleanup_gateway is not None:
        from .cleanup_progress_routes import attach_cleanup_progress_gateway
        attach_cleanup_progress_gateway(app, cleanup_gateway)
    if feedback_scope_binder is not None:
        from cj_feedback.diagnostics import DiagnosticReader
        from .feedback_diagnostic_routes import register_feedback_diagnostic_routes
        register_feedback_diagnostic_routes(app,DiagnosticReader(feedback_boundary,boundary,resolve_feedback_run))
    if ops_console is not None or ops_roster is not None:
        # #1771 internal operations console: the App's own admission checker + server roster;
        # CJ_OPS_CONSOLE_ENABLED (default off) gates mounting and every request.
        from cj_service_request.ops import console_enabled
        from .ops_console_routes import register_ops_console_routes
        if ops_console is None or ops_roster is None:
            raise CompositionUnavailable('Complete operations console configuration required')
        if console_enabled():
            register_ops_console_routes(app, boundary.checker, ops_console, ops_roster, enabled=console_enabled)
    return app


def build_verified_session_checker(*, environment, jwt_configuration, verification_keys,
                                   session_access_provider):
    """Explicit local opt-in; no real authority/target/provider is supplied by root.

    None keys/provider stays canonical UNKNOWN. A principal-only access provider
    is not a session provider and cannot be silently adapted into one.
    """
    modules = _internal_modules('session_auth')
    auth = modules['cj_auth.jwt_adapter']
    if (environment != 'local' or not isinstance(jwt_configuration, auth.JWTConfiguration)
            or jwt_configuration.profile is not auth.JWTProfile.SUPABASE_ACCESS_RC1
            or verification_keys is not None and not callable(getattr(verification_keys, 'resolve', None))
            or session_access_provider is not None and not callable(getattr(session_access_provider, 'evaluate_session', None))):
        raise CompositionUnavailable('Explicit canonical Supabase session profile/keys/session provider required')
    return modules['cj_auth.session_admission'].SessionAdmissionChecker(
        auth.PyJWTVerifier(jwt_configuration, verification_keys), session_access_provider)


def with_verified_session_read(*, checker, token, max_response_bytes, project):
    """Trusted host read only: encode final bytes in the canonical original lifetime.

    This adds no route, scope, token or authority. Existing business factories and
    legacy checker defaults are not changed. Never use it as a write/retry permit.
    """
    modules = _internal_modules('session_auth')
    if (type(checker) is not modules['cj_auth.session_admission'].SessionAdmissionChecker
            or type(max_response_bytes) is not int or not 1 <= max_response_bytes <= 1048576):
        raise CompositionUnavailable('Explicit canonical session checker and bounded read required')
    return modules['cj_auth.read_context'].ProtectedReadBoundary(
        checker, max_response_bytes=max_response_bytes).with_read_context(token, project)
