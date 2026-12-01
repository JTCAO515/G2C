"""#2196 API admission limit: off by default; when on, excess requests get an immediate, retry-safe 503 'busy'."""
import asyncio
import json

import pytest

from deploy.hk import admission


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ('CJ_API_MAX_INFLIGHT', 'CJ_API_ADMIT_WAIT_MS', 'CJ_API_BUSY_RETRY_AFTER'):
        monkeypatch.delenv(name, raising=False)


def test_default_off_installs_nothing():
    class App:
        added = []
        def add_middleware(self, *a, **k):
            self.added.append(a)
    app = App()
    assert admission.install(app) is None and app.added == []


@pytest.mark.parametrize('name,value', [('CJ_API_MAX_INFLIGHT', '0'), ('CJ_API_MAX_INFLIGHT', 'x'), ('CJ_API_MAX_INFLIGHT', '1001'),
                                        ('CJ_API_ADMIT_WAIT_MS', '10001'), ('CJ_API_BUSY_RETRY_AFTER', '0')])
def test_bounds(monkeypatch, name, value):
    monkeypatch.setenv('CJ_API_MAX_INFLIGHT', '4')
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        admission.configuration()


def run(limit, wait, paths, hold):
    """Start one request per path at once; the inner app holds each for `hold` seconds."""
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope['path'])
        await asyncio.sleep(hold)
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        await send({'type': 'http.response.body', 'body': b'ok'})

    middleware = admission.Admission(inner, limit, wait, 3)

    async def one(path, method='GET'):
        out = []
        async def send(message):
            out.append(message)
        await middleware(dict(type='http', path=path, method=method), None, send)
        start = out[0]
        return start['status'], dict(start['headers']), out[1]['body']

    async def main():
        return await asyncio.gather(*(one(p) for p in paths))
    return asyncio.run(main()), seen, middleware


def test_excess_requests_are_refused_at_once_with_retry_after():
    results, seen, middleware = run(2, 0.05, ['/v1/lio/timeline', '/v1/lio/timeline', '/v1/lio/timeline', '/v1/trip'], 0.3)
    statuses = sorted(status for status, _, _ in results)
    assert statuses == [200, 200, 503, 503] and len(seen) == 2 and middleware.refused == 2
    busy = [r for r in results if r[0] == 503]
    for status, headers, body in busy:
        assert headers[b'retry-after'] == b'3' and headers[b'x-g2c-busy'] == b'server'
    bodies = [json.loads(body) for _, _, body in busy]
    assert {'failure': 'busy', 'retry_after': 3, 'busy': 'server'} in bodies or bodies[0]['error']['code'] == 'SERVER_BUSY'


def test_a_short_queue_admits_requests_that_free_up_in_time():
    results, seen, _ = run(1, 1.0, ['/v1/trip', '/v1/trip'], 0.1)
    assert [status for status, _, _ in results] == [200, 200] and len(seen) == 2


def test_health_is_never_limited():
    results, seen, _ = run(1, 0, ['/v1/trip', '/health/ready', '/health/live'], 0.2)
    assert [status for status, _, _ in results] == [200, 200, 200]


def test_generic_routes_get_the_standard_error_envelope():
    body = admission.busy_body('/v1/trip-structured-list', 'GET', 5)
    assert body['error']['code'] == 'SERVER_BUSY' and body['error']['recovery'] == 'retry_safe_read'
    assert admission.busy_body('/v2/trip', 'POST', 5)['error']['recovery'] == 'reconcile_original'
    assert admission.busy_body('/v2/lio/messages', 'POST', 5) == {'failure': 'busy', 'retry_after': 5, 'busy': 'server'}
