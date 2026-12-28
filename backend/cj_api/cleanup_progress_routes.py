"""Existing operation progress GET for CURRENT valid account (and original post-logout credential when gateway-backed)."""
import re
from fastapi import Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from .generated import CurrentAccountCleanupProgressResponse
from .history_routes import _query
from .message_routes import _error,_read_admission_error,_sanitized_read,_token
from .cleanup_progress_composition import CleanupProgressConfiguration
from .cleanup_progress_projection import encode_response

_TARGET_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,191}\Z')
_GATEWAY_MAX_STEPS = 128
_GATEWAY_MAX_RESPONSE_BYTES = 65536


def _scheme_credential(request, scheme):
    headers = request.headers.getlist('authorization')
    if len(headers) != 1:
        return None
    kind, sep, value = headers[0].partition(' ')
    if not sep or kind.lower() != scheme.lower() or not value or any(c.isspace() for c in value):
        return None
    return value


def _is_canonical_gateway(gateway):
    return (
        gateway is not None
        and getattr(gateway, 'checker', None) is not None
        and callable(getattr(gateway, 'resolve_principal', None))
        and callable(getattr(gateway, 'resolve_subject', None))
        and getattr(gateway, 'issuer', None) is not None
    )


def attach_cleanup_progress_gateway(app, gateway):
    """Attach the host's canonical cleanup Gateway to `/v1/account-cleanup-progress` (T07).

    Called by `account_cleanup_routes.register_account_cleanup_routes` (and optionally
    `composition.create_composed_app`) so `create_local_app(..., cleanup_configuration=...)`
    serves cross-device signed-in Bearer queries and post-logout original Cleanup-token tracking
    without modifying any pinned recovery source files.
    """
    if _is_canonical_gateway(gateway):
        app.state._cleanup_progress_gateway = gateway


def _project_gateway_snapshot(binding, operation_id, request_id, *, expected_binding_id=None):
    from cj_cleanup import core
    from cj_cleanup.gateway_store import GatewayStore
    from cj_cleanup.store import _load_operation

    metadata = GatewayStore(binding.store)
    with binding.store.snapshot(operation_id) as cur:
        cur.execute('SELECT operation_id FROM cj_account_fence WHERE subject_digest=%s',
                    (binding.store.subject_digest,))
        fence = cur.fetchone()
        if fence is not None and fence[0] != operation_id:
            raise core.Denied('query original operation only')
        prepared = metadata._load(cur, operation_id)
        if expected_binding_id is not None and prepared.binding_id != expected_binding_id:
            raise core.Denied('original progress credential required')
        cur.execute('SELECT 1 FROM cj_cleanup_operation WHERE subject_digest=%s AND operation_id=%s',
                    (binding.store.subject_digest, operation_id))
        has_operation = cur.fetchone() is not None
        if not has_operation:
            targets = prepared.inventory
            if not targets or len(targets) > _GATEWAY_MAX_STEPS:
                raise RuntimeError('original progress unavailable')
            steps = []
            for idx, target in enumerate(targets):
                if not _TARGET_RE.fullmatch(target):
                    raise RuntimeError('original progress unavailable')
                reason = 'pending_original_result' if idx == 0 else 'revocation_unconfirmed'
                steps.append(dict(target=target, state='pending', reason=reason))
            payload = dict(
                operation_id=operation_id,
                revision=prepared.revision,
                status='awaiting_revocation',
                steps=steps,
                reasons=[],
            )
        else:
            _purpose, manifest, blocked, _plan, _targets = _load_operation(cur, binding.store.subject_digest, operation_id)
            progress = binding.store.read_progress(cur, operation_id)
            cur.execute('SELECT reason FROM cj_cleanup_account_gate WHERE subject_digest=%s AND operation_id=%s',
                        (binding.store.subject_digest, operation_id))
            gate_row = cur.fetchone()
            gate_reason = None if gate_row is None else gate_row[0]
            raw_steps = progress['steps']
            if not raw_steps or len(raw_steps) > _GATEWAY_MAX_STEPS:
                raise RuntimeError('original progress unavailable')
            entry_by_target = {e.registry_id: e for e in manifest.entries}
            hook_names = set(binding.hooks) if isinstance(getattr(binding, 'hooks', None), dict) and binding.hooks else None
            steps = []
            any_hook_unavailable = False
            for idx, step in enumerate(raw_steps):
                target = step['target']
                state = step['state']
                if not _TARGET_RE.fullmatch(target):
                    raise RuntimeError('original progress unavailable')
                entry = entry_by_target.get(target)
                hook_ok = (entry is not None and entry.hook_available is True
                           and (hook_names is None or target in hook_names))
                if not hook_ok:
                    any_hook_unavailable = True
                if state == 'confirmed':
                    reason = 'original_result_confirmed'
                elif state == 'unknown':
                    reason = 'original_result_unknown'
                elif state == 'failed':
                    reason = 'original_result_failed'
                elif not hook_ok:
                    reason = 'hook_unavailable'
                elif state == 'in_progress':
                    reason = 'original_call_in_progress'
                elif gate_reason == 'original_tasks_not_yet_stopped':
                    reason = 'task_stop_unconfirmed'
                elif prepared.phase == 'prepared' and idx > 0:
                    reason = 'revocation_unconfirmed'
                else:
                    reason = 'pending_original_result'
                steps.append(dict(target=target, state=state, reason=reason))
            reasons = []
            if manifest.gaps:
                reasons.append('coverage_incomplete')
            if any_hook_unavailable or blocked:
                reasons.append('hook_unavailable')
            if any(s['state'] == 'unknown' for s in steps) or (gate_reason is not None and progress['status'] == 'in_progress'):
                reasons.append('original_result_unknown')
            if any(s['state'] == 'failed' for s in steps):
                reasons.append('original_result_failed')
            status = progress['status']
            if status == 'in_progress' and gate_reason is not None:
                status = 'unknown'
            payload = dict(
                operation_id=operation_id,
                revision=prepared.revision,
                status=status,
                steps=steps,
                reasons=reasons,
            )
    raw = core.encode(payload)
    encoded = encode_response(raw, request_id, operation_id)
    if type(encoded) is not bytes or len(encoded) > _GATEWAY_MAX_RESPONSE_BYTES:
        raise RuntimeError('progress response too large')
    return encoded


def register_cleanup_progress(app,configuration=None,dependencies=None):
    if dependencies is None:
        if configuration is not None:raise ValueError('Complete progress configuration required')
    elif type(configuration) is not CleanupProgressConfiguration or type(dependencies) is not tuple or len(dependencies)!=4:
        raise ValueError('Canonical progress dependencies required')
    modules=dependencies[3] if dependencies else None
    if not hasattr(app.state, '_cleanup_progress_gateway'):
        app.state._cleanup_progress_gateway = None
    def unavailable(request):return _error(request,503,'CLEANUP_PROGRESS_UNAVAILABLE','dependency','unknown','retry_safe_read')
    @app.get('/v1/account-cleanup-progress',response_model=CurrentAccountCleanupProgressResponse)
    async def read(request:Request):
        if dependencies is not None:
            token=_token(request)
            if token is None:return _error(request,401,'ACCESS_DENIED','access','failed','do_not_retry')
            try:
                oid=_query(request,('operation_id',))['operation_id'];modules['cj_cleanup.core'].identifier(oid)
            except (ValueError,UnicodeError,modules['cj_cleanup.core'].Invalid):return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
            request_id=request.state.request_id
            def invoke():
                checker,resolve,host,_=dependencies
                boundary=modules['cj_auth.read_context'].ProtectedReadBoundary(checker,max_response_bytes=host.max_response_bytes)
                reader=modules['cj_cleanup.protected_progress'].ProgressReader(boundary,resolve,configuration=host)
                return reader.read(token,oid,project=lambda raw:encode_response(raw,request_id,oid))
            try:return Response(content=await run_in_threadpool(_sanitized_read,invoke),media_type='application/json')
            except modules['cj_auth.read_context'].ReadAdmissionFailure as exc:
                return _read_admission_error(request,exc,modules['cj_auth.interfaces'])
            except Exception:return unavailable(request)

        gateway = getattr(app.state, '_cleanup_progress_gateway', None)
        if gateway is None:
            return unavailable(request)
        token = _token(request)
        capability = None if token is not None else _scheme_credential(request, 'Cleanup')
        if token is None and capability is None:
            return _error(request,401,'ACCESS_DENIED','access','failed','do_not_retry')
        from cj_auth import interfaces as auth_interfaces
        from cj_auth.read_context import ProtectedReadBoundary, ReadAdmissionFailure
        from cj_cleanup import core as cleanup_core
        from cj_cleanup.capabilities import CapabilityUnavailable
        try:
            oid = _query(request, ('operation_id',))['operation_id']
            cleanup_core.identifier(oid)
        except (ValueError, UnicodeError, cleanup_core.Invalid):
            return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
        request_id = request.state.request_id

        def invoke_gateway():
            if token is not None:
                boundary = ProtectedReadBoundary(gateway.checker, max_response_bytes=_GATEWAY_MAX_RESPONSE_BYTES)
                verifier_cfg = getattr(getattr(gateway.checker, 'verifier', None), 'config', None)

                def operation(ctx):
                    principal = ctx.principal
                    if verifier_cfg is not None and (
                        principal.issuer != verifier_cfg.issuer or principal.audience != verifier_cfg.audience
                    ):
                        raise cleanup_core.Denied('host identity profile mismatch')
                    binding = gateway.resolve_principal(principal)
                    return _project_gateway_snapshot(binding, oid, request_id)

                return boundary.with_read_context(token, operation)
            claims = gateway.issuer.verify(capability, purpose='progress', operation_id=oid)
            binding = gateway.resolve_subject(claims.subject_digest)
            return _project_gateway_snapshot(binding, oid, request_id, expected_binding_id=claims.binding_id)

        try:
            return Response(content=await run_in_threadpool(_sanitized_read, invoke_gateway), media_type='application/json')
        except ReadAdmissionFailure as exc:
            return _read_admission_error(request, exc, auth_interfaces)
        except (cleanup_core.Denied, CapabilityUnavailable):
            return _error(request,403,'CLEANUP_ACCESS_UNAVAILABLE','access','failed','do_not_retry')
        except Exception:
            return unavailable(request)
