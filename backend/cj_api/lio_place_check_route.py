"""LIO-place-check.1 read: GET /v4/lio/trip/place-checks?trip_id=<id> (switch CJ_LIO_PLACE_CHECK, off by default).

Only the 58.2 App asks; older builds never request it. It merges the newest READ_LIMIT `lio_place_check.1` effects the
caller's planning runs wrote for that trip (lio_place_check.after_save): per item_id the newest row, with the trip version
it was made for, and the provider fields. Items no longer in the current trip are returned too: the route does not read the
trip; the App filters by each row's trip_version and item_id. No message text, no item text. Same bearer identity, owner isolation, revocation, per-account limiter,
error mapping and `Cache-Control: no-store` as the status probe (lio_timeline_status.py). Contract:
contracts/message/LIO-PLACE-CHECK-V1.md.

The route is gated by the switch alone: effects are only ever written for accounts on CJ_LIO_PLACE_CHECK_SUBJECTS_JSON, so
an account off the list reads `checks: []`.
"""
import os

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from cj_message.domain import InvalidInput, Unavailable
from cj_message.lio_timeline import PLACE_CHECK_EFFECT

from .lio_dialogue_routes import _failure, _json, _query
from .lio_place_check import EFFECT, SWITCH, VERSION, _IDENTIFIER_128, read_effect
from .lio_timeline_status import AccountLimiter, RateLimited
from .message_routes import _token, message_failure

READ_LIMIT = 20   # at most the 20 newest effects of the trip are read and merged (contract)
if EFFECT != PLACE_CHECK_EFFECT:
    raise ImportError('the writer and the reader must agree on the place check effect prefix')


def route_enabled():
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        raise ValueError('explicit place check switch value required')
    return value == '1'


def merge(trip_id, stored):
    """The response from the trip's stored effects, newest run first: per item_id the newest row wins, each row carries the
    trip version it was made for; rows of the newest effect first, then older rows not overridden, each in effect order."""
    checks, seen = [], set()
    for value in stored:
        try:
            payload = read_effect(value)
        except (ValueError, TypeError, RecursionError):
            raise Unavailable('stored place check unreadable') from None
        if payload['trip_id'] != trip_id:
            raise Unavailable('stored place check belongs to another trip')
        for row in payload['checks']:
            if row['item_id'] not in seen:
                seen.add(row['item_id'])
                checks.append(dict(item_id=row['item_id'], trip_version=payload['trip_version'], place_check=row['place_check']))
    return dict(version=VERSION, trip_id=trip_id, trip_version=max((row['trip_version'] for row in checks), default=None),
                checks=checks)


def place_checks_value(boundary, limiter, token, trip_id):
    def read(context):
        limiter.take(context.scope)
        # The effect JSON has a fixed key order, so the trip is matched by an exact prefix.
        stored = context.lio_place_checks(EFFECT + '{"version":"' + VERSION + '","trip_id":"' + trip_id + '",', READ_LIMIT)
        return merge(trip_id, stored)
    return boundary.with_history_context(token, read)


def register_place_checks(app, boundary, *, limiter=None):
    limiter = AccountLimiter() if limiter is None else limiter

    @app.get('/v4/lio/trip/place-checks')
    async def place_checks(request: Request):
        try:
            enabled = route_enabled()
        except ValueError:
            enabled = False  # an invalid switch value never turns a new path on
        if not enabled:
            return _failure(404)
        token = _token(request)
        if token is None:
            return _failure(401)
        try:
            trip_id = _query(request, ('trip_id',))['trip_id']
            if _IDENTIFIER_128.fullmatch(trip_id) is None:
                raise InvalidInput('invalid trip identifier')
        except (ValueError, UnicodeError):
            return _failure(400)
        try:
            return _json(await run_in_threadpool(place_checks_value, boundary, limiter, token, trip_id))
        except RateLimited:
            return _failure(429)
        except Exception as exc:
            return _failure(message_failure(request, exc, False).status_code)
