"""STOP-REPLACEMENT-V1 on an isolated ASGI host with a signed native4 fixture and private PG."""

from contextlib import contextmanager
import json
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

import stop_replacement_pg as fixture
import lio_exploration_flow_pg as native
from cj_api.app import create_app
from cj_api import stop_routes
from cj_api.local_app import ISSUER, scope_for
from cj_api.local_account_admission_v2 import account_checker_for
from cj_api.lio_trip_routes import LioTripBoundary
from cj_api.stop_routes import PATH, register_stop_preparations, _project
from cj_auth.interfaces import AdmissionDecision, AdmissionStatus, AdmissionReason
from cj_trip.domain import packed, Denied, Conflict
from cj_trip import stop_store
from contracts.trip import check_stop_replacement_v1 as stop

ROOT = Path(__file__).resolve().parents[3]
ERROR = Draft202012Validator(
    {'$ref': stop.API_URI + '#/components/schemas/ErrorResponse'},
    registry=stop.REGISTRY,
    format_checker=FormatChecker(),
)


def check(api, headers, cid, kw):
    db = kw['database']
    checker = account_checker_for(kw['auth_dir'], db, selected_subjects=kw['lio_exploration_subjects'])

    def reopen():
        boundary = LioTripBoundary(
            db,
            checker,
            kw['confirmation_signer'],
            calendar=True,
            rich_undo_sources=kw['lio_rich_undo_sources'],
        )
        app = create_app()
        register_stop_preparations(app, boundary)
        return TestClient(app, follow_redirects=False)

    client = reopen()
    owner = scope_for(ISSUER, native.SUBJECT)

    def count():
        with db.connect(owner) as con:
            assert con.execute('SELECT current_user').fetchone() == ('cj_m1_runtime',)
            return con.execute(
                'SELECT (SELECT count(*) FROM cj_trip_proposal),(SELECT count(*) FROM cj_trip_needs_basis),'
                '(SELECT count(*) FROM cj_trip_needs_edit),(SELECT count(*) FROM cj_trip_receipt),'
                '(SELECT count(*) FROM cj_trip_commit_time),(SELECT count(*) FROM cj_trip_needs_action)'
            ).fetchone()

    start = count()
    assert api.request('POST', PATH, headers=headers, content=b'{}').status_code == 404
    assert api.request('GET', PATH + '?request_id=prep-9', headers=headers).status_code == 404
    assert (
        client.request('POST', '/v1/trip-stop-decisions', headers=headers, content=b'{}').status_code == 404
    )

    def history():
        res = api.request('GET', '/v4/lio/trip', params={'conversation_id': cid}, headers=headers)
        assert res.status_code == 200, res.status_code
        return res.content

    before = history()
    tid = json.loads(before)['current']['trip_id']

    def detail():
        res = api.request('GET', '/v7/trip-structured', params={'trip_id': tid}, headers=headers)
        assert res.status_code == 200, res.status_code
        return res

    trip = detail().json()['trip']
    item = next(x for x in trip['content']['items'] if x['kind'] == 'sight')
    req = dict(
        version='TRIP-stop-replace.1',
        request_id='prep-9',
        conversation_id=cid,
        trip_id=tid,
        expected_version=trip['version'],
        original_hash=trip['content_sha256'],
        item_id=item['id'],
        replacement=dict(state='unconfirmed', text='演示地点2'),
    )
    raw = packed(req)
    original = '?request_id=' + req['request_id']
    calls = []
    traces = set()

    def send(method, expected, query='', body=None, auth=headers):
        calls.append((method, query))
        h = dict(auth, **{'X-Request-ID': '11111111-1111-4111-8111-111111111111'})
        if method == 'GET':
            h.pop('Content-Type', None)
        resp = client.request(method, PATH + query, headers=h, content=body)
        assert resp.status_code == expected, (method, expected, resp.status_code)
        (trace,) = resp.headers.get_list('x-request-id')
        assert str(UUID(trace)) == trace and trace not in traces and trace != h['X-Request-ID']
        traces.add(trace)
        assert resp.headers.get_list('cache-control') == ['no-store']
        assert resp.headers.get_list('content-type') == ['application/json']
        assert resp.json()['request_id'] == trace
        if expected == 200:
            return stop.read_preparation(method, 200, [trace], resp.content)
        # The legacy offline reader treats *any* 409 as a conflict. On GET
        # only this read failed. Validate BASE without deciding the earlier POST.
        ERROR.validate(resp.json())
        assert 'review' not in resp.json() and tid not in resp.text
        error = resp.json()['error']
        if expected == 503:
            assert (error['outcome'], error['recovery']) == (
                'unknown',
                'reconcile_original' if method == 'POST' else 'retry_safe_read',
            )
        else:
            assert (error['outcome'], error['recovery']) == ('failed', 'do_not_retry')
        if expected == 403:
            assert error['code'] == 'ACCESS_DENIED' and error['category'] == 'access'
        if expected == 409:
            assert error['code'] == 'TRIP_CONFLICT' and error['category'] == 'conflict'

    for q in (
        '',
        original + '&request_id=duplicate',
        original + '&owner=bad',
        '?request_id=%xx',
        '?request_id=x%2Fy',
    ):
        send('GET', 400, q)
    send('GET', 400, original, b'not empty')
    send('POST', 400, original, raw)
    for payload in (b'', raw + b' ', b'{"item_id":"extra",' + raw[1:], b'x' * 1000001):
        send('POST', 400, body=payload)
    send('POST', 400, body=raw, auth=dict(headers, **{'Content-Type': 'application/json'}))
    send('GET', 401, original, auth={})
    send('POST', 401, body=raw, auth={})
    outsider = native.dev_auth.token(kw['auth_dir'], native.OUTSIDE, 3600)
    outside = dict(headers, Authorization='Bearer ' + outsider)
    send('POST', 403, body=raw, auth=outside)
    send('POST', 403, body=packed(stop.REQUEST))
    with patch.object(
        checker,
        'check',
        return_value=AdmissionDecision(AdmissionStatus.UNKNOWN, AdmissionReason.FACTS_UNKNOWN),
    ):
        send('GET', 503, original)
        send('POST', 503, body=raw)
    assert send('GET', 200, original) is None
    assert count() == start
    print(
        'PASS malformed wire, signed foreign denial, uncertain access, only a traced GET can be unobserved',
        flush=True,
    )

    first = send('POST', 200, body=raw)
    assert json.loads(first)['request'] == req and json.loads(first)['status'] == 'pending'
    after_prepare = count()
    # Cross-type reuse must conflict only for an authorized original, never by global ID.
    choice = stop.REQUEST['replacement']
    matched = packed(dict(req, replacement=choice))
    fresh = packed(dict(req, request_id='prep-unused', replacement=choice))
    stop.decode(matched)
    with patch.object(
        stop_store, 'prepare_stop', side_effect=AssertionError('no matched publication')
    ) as publish:
        send('POST', 409, body=matched)
        send('POST', 403, body=fresh)
        with patch.object(
            stop_store, '_original', side_effect=AssertionError('no foreign lookup')
        ) as lookup:
            send('POST', 403, body=matched, auth=outside)
            send('POST', 403, body=fresh, auth=outside)
            send('POST', 401, body=matched, auth={})
            send('POST', 400, body=packed(dict(req, replacement=dict(choice, text='invalid'))))
            with patch.object(
                checker,
                'check',
                return_value=AdmissionDecision(AdmissionStatus.UNKNOWN, AdmissionReason.FACTS_UNKNOWN),
            ):
                send('POST', 503, body=matched)
            lookup.assert_not_called()
        with patch.object(stop_store, '_stored', side_effect=Conflict('unverified lookup')):
            send('POST', 503, body=matched)
        # Lose the holder after reading the owner's pending review but before
        # the serialized-return guard. Even the presence of a conflict is private.
        read_original = stop_store.stop_preparation
        extra = kw['lio_rich_undo_sources']

        def revoke_after_read(*args):
            review = read_original(*args)
            assert review == first
            extra.memory_holder = None
            return review

        with patch.object(extra, 'memory_holder', extra.memory_holder):
            with patch.object(stop_store, 'stop_preparation', revoke_after_read):
                send('POST', 503, body=matched)
                assert extra.memory_holder is None
        publish.assert_not_called()
    assert send('GET', 200, '?request_id=prep-unused') is None
    assert send('GET', 200, original) == first and count() == after_prepare
    print('PASS protected matched conflict only for own original, new selection refused, no publication')
    client = reopen()
    with patch.object(stop_store, '_publish', side_effect=AssertionError('no republish')):
        assert first == send('GET', 200, original) == send('POST', 200, body=raw)
    changed = packed(dict(req, replacement=dict(state='unconfirmed', text='另一个站点')))
    send('POST', 409, body=changed)
    send('GET', 403, original, auth=outside)
    calls.clear()
    with patch.object(stop_store, '_stored', side_effect=Conflict('GET does not settle POST')):
        send('GET', 409, original)
    assert send('GET', 200, original) == first
    assert calls == [('GET', original), ('GET', original)] and count() == after_prepare
    print('PASS GET 409 failed only that read; same ID still pending, no POST or change')
    extra = kw['lio_rich_undo_sources']
    holder = extra.memory_holder

    def revoke(trace, review, write):
        result = _project(trace, review, write)
        assert review == first
        extra.memory_holder = None
        return result

    try:
        with patch.object(stop_routes, '_project', revoke):
            send('GET', 503, original)
            assert extra.memory_holder is None
    finally:
        extra.memory_holder = holder
    assert first == send('GET', 200, original)
    print(
        'PASS post-projection revocation withholds the complete GET, fresh binding reads original',
        flush=True,
    )
    print(
        'PASS POST/GET protected original, byte-exact replay without publication, 409 and read failures isolated',
        flush=True,
    )

    # Inject loss only after the real preparation transaction has finished.
    held = stop_store._held

    @contextmanager
    def lost(*args):
        with held(*args) as sources:
            yield sources
        raise Denied('synthetic postcommit loss')

    uncertain = dict(req, request_id='prep-10')
    calls.clear()
    with patch.object(stop_store, '_held', lost):
        send('POST', 503, body=packed(uncertain))
    client = reopen()
    with patch.object(stop_store, '_publish', side_effect=AssertionError('no write during recovery')):
        recovered = send('GET', 200, '?request_id=prep-10')
    assert json.loads(recovered)['request'] == uncertain
    assert calls == [('POST', ''), ('GET', '?request_id=prep-10')]
    assert count() == tuple(x + y for x, y in zip(start, (2, 2, 2, 0, 0, 0), strict=True))
    assert before == history() and detail().json()['trip'] == trip
    print(
        'PASS real pending transaction then 503 unknown, original GET only, no receipt, version, pointer or history change',
        flush=True,
    )
    print('PASS distinct per-attempt traces', len(traces))


if __name__ == '__main__':
    # The merged Swift fixture exercises the frozen trip schema, independently
    # of any future OpenAPI registration or generated SDK.
    vector = json.loads(
        (ROOT / 'ios/Modules/CJTripClient/Tests/CJTripClientTests/Fixtures/stop-preview.json').read_bytes()
    )
    review = packed(vector['review'])
    trace = str(uuid4())
    for method in ('POST', 'GET'):
        body = _project(trace, review, method == 'POST')
        assert stop.read_preparation(method, 200, [trace], body) == review
    print('PASS original Swift review bytes preserved in both envelopes')
    # Reuse only the fixture constructor. The original PG group still runs separately.
    with patch.object(fixture, 'check', check):
        fixture.main()
