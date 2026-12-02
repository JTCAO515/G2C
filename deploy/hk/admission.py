"""API admission control (#2196): refuse fast with "busy" instead of letting requests wait on an exhausted pool.

CJ_API_MAX_INFLIGHT=N (default unset = off, the app behaves exactly as before): at most N requests of this API process
run at once. A request that cannot get a slot within CJ_API_ADMIT_WAIT_MS (default 500) is answered at once with
HTTP 503, ``Retry-After`` (CJ_API_BUSY_RETRY_AFTER seconds, default 3) and ``X-G2C-Busy: server``. Nothing behind the
limiter ran, so retrying is safe. Health probes are never limited (a busy API must not be restarted for it).

503 rather than 429 on purpose: shipped App builds read a 429 from the Lio send route as "daily quota used" and
require a ``{"failure":"quota"}`` body, while any other non-200 is an uncertain exchange they reconcile and retry.
"""
import asyncio
import json
import os
import re
from uuid import uuid4

EXEMPT = frozenset({'/health/live', '/health/ready'})
BUSY_STATUS = 503


def _int(name, default, low, high):
    raw = os.environ.get(name)
    if raw is None:
        return default
    if re.fullmatch(r'[0-9]{1,5}', raw) is None or not low <= int(raw) <= high:
        raise ValueError('bounded ' + name + ' required')
    return int(raw)


def configuration():
    """(max in flight, admit wait seconds, retry-after seconds) or None while CJ_API_MAX_INFLIGHT is unset."""
    limit = _int('CJ_API_MAX_INFLIGHT', None, 1, 1000)
    if limit is None:
        return None
    return limit, _int('CJ_API_ADMIT_WAIT_MS', 500, 0, 10000) / 1000, _int('CJ_API_BUSY_RETRY_AFTER', 3, 1, 60)


def busy_body(path, method, retry_after):
    if '/lio/' in path:
        # Same shape as the Lio routes' own failures ({"failure": ...}).
        return {'failure': 'busy', 'retry_after': retry_after, 'busy': 'server'}
    return {'request_id': str(uuid4()), 'error': {
        'code': 'SERVER_BUSY', 'category': 'capacity', 'message_en': 'Many people are asking right now; please retry shortly',
        'message_zh': '人有点多，正在排队，请稍后重试', 'outcome': 'failed',
        'recovery': 'retry_safe_read' if method in ('GET', 'HEAD') else 'reconcile_original'}}


class Admission:
    """Pure ASGI middleware, so a refused request never enters the app (or its database gate)."""

    def __init__(self, app, limit, wait, retry_after):
        self.app, self.limit, self.wait, self.retry_after = app, limit, wait, retry_after
        self.semaphore = None
        self.refused = 0

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope.get('path') in EXEMPT:
            return await self.app(scope, receive, send)
        if self.semaphore is None:
            self.semaphore = asyncio.Semaphore(self.limit)
        if self.semaphore.locked() and not self.wait:
            self.refused += 1
            return await self._busy(scope, send)
        try:
            await asyncio.wait_for(self.semaphore.acquire(), self.wait or None)
        except asyncio.TimeoutError:
            self.refused += 1
            return await self._busy(scope, send)
        try:
            return await self.app(scope, receive, send)
        finally:
            self.semaphore.release()

    async def _busy(self, scope, send):
        body = json.dumps(busy_body(scope.get('path', ''), scope.get('method', 'GET'), self.retry_after),
                          ensure_ascii=False, separators=(',', ':')).encode()
        await send({'type': 'http.response.start', 'status': BUSY_STATUS, 'headers': [
            (b'content-type', b'application/json'), (b'content-length', str(len(body)).encode()),
            (b'retry-after', str(self.retry_after).encode()), (b'x-g2c-busy', b'server'),
            (b'cache-control', b'no-store')]})
        await send({'type': 'http.response.body', 'body': body})


def install(app):
    """Add the limiter if CJ_API_MAX_INFLIGHT is set; a no-op otherwise. Returns the middleware config or None."""
    config = configuration()
    if config is not None:
        app.add_middleware(Admission, limit=config[0], wait=config[1], retry_after=config[2])
    return config
