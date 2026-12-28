"""JOURNEY@1 App routes (#2644 P4-e, contracts/journey/V1.md), behind CJ_JOURNEY on the API.

`CJ_JOURNEY` is `off` by default: the host registers none of these routes (they stay 404 as today). `on`
registers them for the native4 Lio accounts (the exploration list). Any other value is `off` with one audit line.

Every route runs in the authenticated TRIP boundary of the caller's own account (the scope comes from the
verified principal, never from the request). Writes answer JOURNEY@1 WriteResult; a timeout before the commit
started is `not_saved/busy`, an error after the commit may have started is `state: unknown` (reconcile with
`GET /v1/journey/actions`). Request bodies are JSON bytes sent as application/octet-stream, like the other
App routes.

The `jc1.` MAC key is derived from the existing confirmation key (HMAC with its own label), so no new secret
is needed and a `tc1.` key never signs a `jc1.` reference directly.
"""
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import json
import logging
import os

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from cj_message.demo_dialogue import lio_conversation
from cj_message.domain import unique_fields
from cj_message.lio_plan_needs import lio_needs_id
from cj_message.needs_binding import needs_scope_for
from cj_trip.auth_boundary import Boundary
from cj_trip.domain import Conflict, Denied
from cj_trip.journey import JourneyConfirm, JourneyStore
from cj_trip.journey_ops import DeviceImportConflict, JourneyOps, Refused, WriteResult, _iso, retryable

from .history_routes import _query
from .lio_dialogue_routes import _json
from .local_app import scope_for, trip_resolver
from .message_routes import BodyError, _read_body, _token


SWITCH = 'CJ_JOURNEY'
MODES = ('off', 'on')
KEY_LABEL = b'cj-journey-jc1.v1'
MAX_BODY_BYTES = 262144      # 50 ops, or one NEEDS record (131072) with room for the request around it
RETRY_AFTER = 5
_audit = logging.getLogger('cj_usage.audit')


class UnknownAction(Exception):
    """No action with that id (JOURNEY@1 4.3); a KeyError must never read as this."""


class UnknownJourney(Exception):
    """No ended historical journey with that id in caller scope (JOURNEY@1 2.1, P11/R09)."""


def journey_enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in MODES:
        _audit.warning('JOURNEY_SWITCH_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def journey_key(signer):
    """The ``jc1.`` key: HMAC-SHA256 of the label under the TRIP confirmation key (32 bytes)."""
    return hmac.new(signer.key, KEY_LABEL, sha256).digest()


class JourneyBoundary(Boundary):
    """The caller's Trip repository with the journey confirmation adapter (structured.4 consumer).

    The routes bind with ``_bind`` instead of ``with_operation``: a journey action is one
    ``Repository.transaction`` whose guard re-checks the token at the transaction, commit and return stages
    (a failed return check is ``commit_possible``, answered as ``unknown``). ``OperationContext`` has no
    journey methods; the per-operation entry and serialized-return checks it adds are not used here.
    """

    def __init__(self, database, checker, signer, *, provision=False):
        self.database = database
        self.key = journey_key(signer)
        super().__init__(checker, trip_resolver(database, provision=provision), JourneyConfirm(signer),
                         structured=True, calendar=True, rich=True)

    def journey(self, token):
        """(JourneyOps, owner scope) for the authenticated caller."""
        repository, principal, _guard = self._bind(token)
        owner = scope_for(principal.issuer, principal.subject)
        # Trip facts need the NEEDS scope bound on the connection; without it fact ops are refused as invalid.
        needs_scope = needs_scope_for(owner) if self.database.needs_context else None
        return JourneyOps(JourneyStore(repository), key=self.key, needs_scope=needs_scope), owner


def default_trip_id(ops, owner):
    """The Trip the default Lio conversation has selected (the adoption candidate of 4.0), or None."""
    if ops.needs_scope is None:
        return None
    with ops.repository.transaction() as cur:
        cur.execute('SELECT trip_id FROM cj_trip_needs_current WHERE scope=%s AND needs_scope=%s AND needs_id=%s',
                    (ops.scope, ops.needs_scope, lio_needs_id(owner, lio_conversation(owner))))
        row = cur.fetchone()
    return row[0] if row else None


def _error(status, code):
    response = _json({'failure': code}, status)
    if code == 'busy':
        response.headers['Retry-After'] = str(RETRY_AFTER)
    return response


def _unknown(action_id):
    return _json(WriteResult(action_id, 'unknown').wire())


def _wire(result):
    if isinstance(result, WriteResult):
        return result.wire()
    return result


def _device_import_wire(result):
    data = result.wire()
    if result.state == 'saved' and 'device_import_at' in result.detail:
        data['device_import_at'] = result.detail['device_import_at']
    return data


def register_journey_routes(app, database, checker, signer):
    """Register the JOURNEY@1 routes, only while CJ_JOURNEY is `on` (otherwise nothing changes)."""
    if not journey_enabled():
        return False
    # Every route registers the caller's Trip scope first (idempotent): an admitted account that never had a
    # Trip reads "no journey", not a denial (JOURNEY@1 2).
    boundary = JourneyBoundary(database, checker, signer, provision=True)

    async def run(token, work, *, action_id=None):
        """Run ``work(ops, owner)`` in a worker thread and map failures. ``action_id``: a write's own id."""
        def perform():
            ops, owner = boundary.journey(token)
            return work(ops, owner)
        try:
            return _json(_wire(await run_in_threadpool(perform)))
        except Exception as error:
            # First: a write whose commit may have started is unknown, whatever the exception type.
            if action_id is not None and getattr(error, 'commit_possible', False):
                return _unknown(action_id)
            return failure(error)

    def failure(error):
        if isinstance(error, UnknownAction):
            return _error(404, 'unknown_action')
        if isinstance(error, UnknownJourney):
            return _error(404, 'unknown_journey')
        if isinstance(error, DeviceImportConflict):
            return _error(409, 'already_imported')
        if isinstance(error, Refused):   # confirmation: no action id of its own
            if error.reason == 'dependency_missing':
                return _error(400, 'dependency_missing')
            return _json(dict(action_id=None, state='not_saved', reason=error.reason, trip=None,
                              needs_version=None, diff=[], summary=''))
        if isinstance(error, ValueError):
            return _error(400, 'invalid_request')
        if retryable(error):
            return _error(503, 'busy')
        if isinstance(error, (Denied, Conflict)):
            return _error(403, 'denied')
        return _error(503, 'unavailable')

    async def body(request, required, optional=()):
        raw = await _read_body(request, MAX_BODY_BYTES)
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
        if type(value) is not dict or not set(required) <= set(value) <= set(required) | set(optional):
            raise ValueError('exact request fields required')
        return value

    def ensure(ops, owner):
        return ops.ensure(adopt_trip_id=default_trip_id(ops, owner))

    async def write(request, required, method, optional=()):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        if request.scope['query_string']:
            return _error(400, 'invalid_request')
        try:
            value = await body(request, required, optional)
        except BodyError as error:
            return _error(error.status, 'invalid_request' if error.status < 500 else 'unavailable')
        except (ValueError, UnicodeError, RecursionError):
            return _error(400, 'invalid_request')
        action_id = value.get('client_action_id') if type(value.get('client_action_id')) is str else None
        return await run(token, lambda ops, owner: method(ops)(value), action_id=action_id)

    @app.get('/v1/journey')
    async def read(request: Request):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        if request.scope['query_string']:
            return _error(400, 'invalid_request')
        return await run(token, lambda ops, owner: ops.view())

    @app.get('/v1/journey/history/{journey_id}')
    async def read_history(journey_id: str, request: Request):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        if request.scope['query_string']:
            return _error(400, 'invalid_request')

        def lookup(ops, owner):
            found = ops.view_history(journey_id)
            if found is None:
                raise UnknownJourney()
            return found
        return await run(token, lookup)

    @app.post('/v1/journey/ensure')
    async def ensure_route(request: Request):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        if request.scope['query_string']:
            return _error(400, 'invalid_request')
        try:
            await body(request, ())
        except BodyError as error:
            return _error(error.status, 'invalid_request' if error.status < 500 else 'unavailable')
        except (ValueError, UnicodeError, RecursionError):
            return _error(400, 'invalid_request')
        return await run(token, ensure)

    @app.post('/v1/journey/ops')
    async def apply(request: Request):
        return await write(request, ('client_action_id', 'journey_id', 'trip_id', 'expected_version', 'ops'),
                           lambda ops: ops.apply, ('expected_needs_version',))

    @app.post('/v1/journey/proposals/confirmation')
    async def confirmation(request: Request):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        if request.scope['query_string']:
            return _error(400, 'invalid_request')
        try:
            value = await body(request, ('journey_id', 'proposal_ref'), ('op_ids',))
        except BodyError as error:
            return _error(error.status, 'invalid_request' if error.status < 500 else 'unavailable')
        except (ValueError, UnicodeError, RecursionError):
            return _error(400, 'invalid_request')

        def issue(ops, owner):
            if type(value['journey_id']) is not str:
                raise Refused('journey')
            issued = ops.confirmation(value['journey_id'], value['proposal_ref'], value.get('op_ids'))
            return dict(confirmation=issued.confirmation, expires_at=_iso_epoch(issued.expires_at),
                        diff=list(issued.diff))
        return await run(token, issue)

    @app.post('/v1/journey/proposals/accept')
    async def accept(request: Request):
        return await write(request, ('client_action_id', 'journey_id', 'proposal_ref', 'op_ids', 'confirmation'),
                           lambda ops: ops.accept)

    @app.post('/v1/journey/proposals/decline')
    async def decline(request: Request):
        return await write(request, ('client_action_id', 'journey_id', 'proposal_ref'), lambda ops: ops.decline)

    @app.post('/v1/journey/undo')
    async def undo(request: Request):
        return await write(request, ('client_action_id', 'journey_id', 'trip_id', 'expected_version',
                                     'content_sha256'), lambda ops: ops.undo)

    @app.post('/v1/journey/end')
    async def end(request: Request):
        return await write(request, ('client_action_id', 'journey_id'), lambda ops: ops.end)

    @app.post('/v1/journey/device-import')
    async def device_import(request: Request):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        if request.scope['query_string']:
            return _error(400, 'invalid_request')
        try:
            value = await body(request, ('client_action_id', 'journey_id', 'consent', 'ops'),
                               ('expected_needs_version',))
        except BodyError as error:
            return _error(error.status, 'invalid_request' if error.status < 500 else 'unavailable')
        except (ValueError, UnicodeError, RecursionError):
            return _error(400, 'invalid_request')
        action_id = value.get('client_action_id') if type(value.get('client_action_id')) is str else None
        return await run(token, lambda ops, owner: _device_import_wire(ops.device_import(value)), action_id=action_id)

    @app.get('/v1/journey/actions')
    async def actions(request: Request):
        token = _token(request)
        if token is None:
            return _error(401, 'unauthenticated')
        try:
            action_id = _query(request, ('id',))['id']
            if len(action_id.encode('utf-8')) > 128:
                raise ValueError('bounded action id required')
        except (ValueError, UnicodeError):
            return _error(400, 'invalid_request')

        def lookup(ops, owner):
            found = ops.query(action_id)
            if found is None:
                raise UnknownAction()
            return found
        return await run(token, lookup)

    return True


def _iso_epoch(seconds):
    return _iso(datetime.fromtimestamp(seconds, timezone.utc))
