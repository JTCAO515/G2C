"""Isolated STOP preparation adapter. No app, flags or decisions registered here."""

from fastapi import Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from cj_auth.interfaces import AdmissionReason, AdmissionStatus
from cj_trip.domain import Conflict, Denied, identifier, packed
from cj_trip.stop_replacement import preparation
from .history_routes import _query
from .message_routes import BodyError, _error, _read_body, _token

PATH = '/v1/trip-stop-replacements'


def _project(trace, review, write):
    if write and review is None:
        raise Denied('missing original preparation')
    # Keep the original inner bytes intact. BASE supplies the server-generated UUID.
    body = (
        b'{"request_id":' + packed(trace) + b',"review":' + (b'null' if review is None else review) + b'}'
    )
    if len(body) > 2_000_000:
        raise Denied('private response too large')
    return body


def register_stop_preparations(app, boundary):
    async def invoke(request, write):
        def unknown():
            return _error(
                request,
                503,
                'TRIP_OUTCOME_UNKNOWN' if write else 'TRIP_UNAVAILABLE',
                'dependency',
                'unknown',
                'reconcile_original' if write else 'retry_safe_read',
            )

        def reject(status):
            return _error(request, status, 'ACCESS_DENIED', 'access', 'failed', 'do_not_retry')

        token = _token(request)
        if token is None:
            return reject(401)
        try:
            if write:
                _query(request, ())
                raw = await _read_body(request, 1_000_000)
                preparation(raw)
            else:
                request_id = identifier(_query(request, ('request_id',))['request_id'])
                async for chunk in request.stream():
                    if chunk:
                        raise ValueError('GET has no body')
        except Denied:
            # A provider selection cannot be prepared by the manual-only host.
            return reject(403)
        except (ValueError, BodyError) as exc:
            if isinstance(exc, BodyError) and exc.status == 503:
                return unknown()
            return _error(request, 400, 'INVALID_INPUT', 'input', 'failed', 'do_not_retry')
        except Exception:
            return unknown()

        def guarded():
            # Trip's Denied alone does not distinguish access denial from uncertainty.
            admission = boundary.checker.check(token)
            if admission.status is AdmissionStatus.DENIED:
                return reject(401 if admission.reason is AdmissionReason.IDENTITY_INVALID else 403)
            if admission.status is not AdmissionStatus.ALLOWED:
                return unknown()

            def encode(ctx):
                if ctx.metadata.principal != admission.principal:
                    raise Denied('identity changed')
                review = ctx.prepare_stop(raw) if write else ctx.stop_preparation(request_id)
                return _project(request.state.request_id, review, write)

            try:
                body = boundary.with_operation(token, encode)
            except Conflict:
                # FencedOperation converts any possible commit into OperationWithheld.
                return _error(request, 409, 'TRIP_CONFLICT', 'conflict', 'failed', 'do_not_retry')
            return Response(content=body, media_type='application/json')

        try:
            return await run_in_threadpool(guarded)
        except Exception:
            # Includes OperationWithheld and unclassified source or access failures.
            return unknown()

    @app.post(PATH, operation_id='prepareTripStopReplacement')
    async def prepare(request: Request):
        return await invoke(request, True)

    @app.get(PATH, operation_id='queryTripStopReplacement')
    async def query(request: Request):
        return await invoke(request, False)
