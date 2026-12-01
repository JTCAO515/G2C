"""LIO-place-check.1 read route on a real private PG: switch, identity, ownership, the trip's effects merged per item_id
(a replan overrides its items, older items' rows stay), limiter, no text, no writes, and the timeline byte for byte the same
with and without the effect.

Local FakeProvider, no external calls. The planning run's effect is written through the real worker event path: the run's
`completed` event is preceded by one `lio_place_check.1` effect (where lio_place_check.after_save puts it). Two accounts send
the same message; only one run gets the effect. The route is mounted on a small app over the same database and Boundary
the timeline uses, as for the status probe (lio_timeline_status_pg.py).
"""
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from cj_agent import worker as worker_module
from cj_agent.provider import FakeProvider
from cj_api import lio_place_check as pc
from cj_api.lio_place_check_route import register_place_checks
from cj_api.lio_timeline_status import AccountLimiter
from cj_api.local_app import ISSUER, LocalDatabase, create_local_app, scope_for
from cj_api.local_run_context import load_run_context
from cj_api.local_worker_context import checker_for
from cj_message.auth_boundary import Boundary
from cj_message.travel import ABI
from runtime_adapter.contract import encode
import local_history_pg as harness  # first: it puts the repository scripts directory on sys.path
import dev_auth
import local_run_context
import run_worker

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'contracts/message'))
import check_lio_place_check as contract  # noqa: E402

URL = '/v4/lio/trip/place-checks'
AT = '2026-12-02T06:30:05Z'
PALACE = dict(id='B000A8UIN8', name='故宫博物院', location='116.397026,39.918058', address='景山前街4号')


def with_effect(value_for):
    """Commit one place-check effect just before the run's `completed`, through the worker's own event path."""
    original = worker_module.RunWorker._event

    def _event(self, binding, state, kind, value='', **kwargs):
        if kind == 'completed':
            state = original(self, binding, state, 'effect_committed', value_for(binding))
        return original(self, binding, state, kind, value, **kwargs)
    return patch.object(worker_module.RunWorker, '_event', _event)


def exercise(root, conninfo):
    root.mkdir(mode=0o700)
    subjects = frozenset({'place-owner', 'place-foreign', 'place-control'})
    auth = root / 'auth'
    dev_auth.init(auth, subjects)
    path = root / 'connection.json'
    path.write_text(json.dumps(json.loads(conninfo.read_bytes())))
    meter = root / 'meter.json'
    now = int(time.time())
    meter.write_bytes(encode(dict(version='CJ-LOCAL-RUN@2', current=dict(meter=dict(unit='provider_call', budget=80,
        period_start=now - 60, period_end=now + 3600, max_steps=12, max_tools=4, max_output=60000, max_seconds=600),
        output_limits=dict(model=12000, tool=4000, memory=12000)), history=[])))
    context = load_run_context(meter)
    for admitted in subjects:
        local_run_context.provision_budget(path, context, admitted)
        dev_auth.activate_travel(path, admitted, context, ABI)
    database = LocalDatabase(path, run_context=context, travel_context=True, needs_context=True, trip_context=True)
    tokens = {s: dev_auth.token(auth, s, 300) for s in subjects}
    headers = {s: {'Authorization': 'Bearer ' + tokens[s], 'Content-Type': 'application/octet-stream'} for s in subjects}
    app = create_local_app(conninfo_path=None, auth_dir=auth, database=database, run_context=context, account_admission=True,
                           demo_dialogue_subjects=subjects, lio_dialogue_subjects=subjects)
    workers = {s: run_worker._worker_for_scope(database, FakeProvider(), auth, scope_for(ISSUER, s), checker_for(auth),
                                               demo_planning=True) for s in ('place-owner', 'place-control')}
    boundary = Boundary(checker_for(auth), lambda p: database.message_repository(scope_for(p.issuer, p.subject)), lambda: 'unused')
    route_app = FastAPI()

    @route_app.middleware('http')
    async def request_id(request, call_next):
        request.state.request_id = str(__import__('uuid').uuid4())  # the real app's middleware sets this for the shared error mapping
        return await call_next(request)
    limiter = AccountLimiter()
    register_place_checks(route_app, boundary, limiter=limiter)
    owner, foreign, control = (headers[s] for s in ('place-owner', 'place-foreign', 'place-control'))
    trip = 'trip-place-check-1'
    checks = [dict(item_id='d1-palace', place_check=pc.matched(PALACE, AT)),
              dict(item_id='d1-shop', place_check=pc.unverified(AT))]

    def send(who, mid, text):
        response = api.post('/v1/lio/messages', headers=headers[who], content=encode(dict(
            version='LIO-message.1', message_id=mid, text=text, locale='en')))
        assert response.status_code == 200, response.text

    with TestClient(app) as api, TestClient(route_app) as reader:
        # --- the switch: off (unset, 0 or anything else) the path does not exist for anybody
        for value in (None, '0', 'yes'):
            with patch.dict(os.environ, {} if value is None else {pc.SWITCH: value}):
                if value is None:
                    os.environ.pop(pc.SWITCH, None)
                r = reader.get(URL + '?trip_id=' + trip, headers=owner)
                assert r.status_code == 404 and r.json() == {'failure': 'unavailable'}, (value, r.text)
        # --- the same message for two accounts; only the owner's run commits the effect
        for who in ('place-owner', 'place-control'):
            send(who, 'place-first', 'Tell me about a park.')
        with with_effect(lambda binding: pc.effect(trip, 1, checks)):
            assert [o.status for o in workers['place-owner'].process()] == ['completed']
        assert [o.status for o in workers['place-control'].process()] == ['completed']
        # --- the timeline ignores the effect: byte for byte the same apart from the account's own conversation id
        owner_timeline = api.get('/v1/lio/timeline', headers=owner)
        control_timeline = api.get('/v1/lio/timeline', headers=control)
        assert owner_timeline.status_code == control_timeline.status_code == 200
        owner_body, control_body = owner_timeline.json(), control_timeline.json()
        assert owner_body['messages'][-1]['status'] == 'completed'
        assert owner_timeline.content.replace(owner_body['conversation_id'].encode(), b'C') == \
            control_timeline.content.replace(control_body['conversation_id'].encode(), b'C'), (owner_body, control_body)
        with patch.dict(os.environ, {pc.SWITCH: '1'}):
            # --- identity and input
            assert reader.get(URL + '?trip_id=' + trip).status_code == 401
            assert reader.get(URL + '?trip_id=' + trip, headers={'Authorization': 'Bearer nonsense'}).status_code in (401, 403)
            for query in ('', '?trip_id=', '?trip_id=a/b', '?trip_id=' + 'a' * 129, '?trip_id=' + trip + '&x=1',
                          '?trip_id=' + trip + '&trip_id=' + trip):
                assert reader.get(URL + query, headers=owner).status_code == 400, query
            # --- the owner reads the checks of the trip
            r = reader.get(URL + '?trip_id=' + trip, headers=owner)
            assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store', r.text
            assert r.json() == dict(version='LIO-place-check.1', trip_id=trip, trip_version=1,
                                    checks=[dict(item_id=row['item_id'], trip_version=1, place_check=row['place_check'])
                                            for row in checks]), r.text
            contract.check_response(r.json())
            assert 'park' not in r.text and 'Tell me' not in r.text   # no message text, only provider fields
            # --- another account, an account without effects, or an unknown trip: the same empty 200
            empty = dict(version='LIO-place-check.1', trip_id=trip, trip_version=None, checks=[])
            for who in (foreign, control):
                r = reader.get(URL + '?trip_id=' + trip, headers=who)
                assert r.status_code == 200 and r.json() == empty, r.text
            r = reader.get(URL + '?trip_id=trip-unknown', headers=owner)
            assert r.status_code == 200 and r.json() == dict(empty, trip_id='trip-unknown'), r.text
            # a trip id that is a prefix of the stored one, or one with LIKE wildcards, matches nothing
            for other in ('trip-place-check', 'trip_place-check-1', 'trip-place-check-%'[:-1] + '_'):
                r = reader.get(URL + '?trip_id=' + other, headers=owner)
                assert r.status_code == 200 and r.json()['checks'] == [], (other, r.text)
            # --- a replan of the same trip: its rows override the same item_id, the older items' rows are still returned
            send('place-owner', 'place-second', 'Replan it.')
            newer = [dict(item_id='d2-museum', place_check=pc.unverified(AT)),
                     dict(item_id='d1-palace', place_check=pc.unverified(AT))]
            with with_effect(lambda binding: pc.effect(trip, 2, newer)):
                assert [o.status for o in workers['place-owner'].process()] == ['completed']
            # an effect of another trip in between changes nothing for this one
            send('place-owner', 'place-third', 'And another trip.')
            with with_effect(lambda binding: pc.effect(trip + '-b', 1, [dict(item_id='x', place_check=pc.unverified(AT))])):
                assert [o.status for o in workers['place-owner'].process()] == ['completed']
            r = reader.get(URL + '?trip_id=' + trip, headers=owner)
            assert r.json() == dict(version='LIO-place-check.1', trip_id=trip, trip_version=2, checks=[
                dict(item_id='d2-museum', trip_version=2, place_check=pc.unverified(AT)),
                dict(item_id='d1-palace', trip_version=2, place_check=pc.unverified(AT)),
                dict(item_id='d1-shop', trip_version=1, place_check=pc.unverified(AT))]), r.text
            contract.check_response(r.json())
            assert reader.get(URL + '?trip_id=' + trip + '-b', headers=owner).json()['checks'][0]['item_id'] == 'x'
            # --- the limiter: a burst beyond 12 is refused for that account only
            limiter._buckets.clear()
            responses = [reader.get(URL + '?trip_id=' + trip, headers=owner) for _ in range(40)]
            refused = [r for r in responses if r.status_code == 429]
            assert refused and all(r.json() == {'failure': 'quota'} for r in refused) and responses[0].status_code == 200
            assert {r.status_code for r in responses} == {200, 429}
            assert reader.get(URL + '?trip_id=' + trip, headers=foreign).status_code == 200
            limiter._buckets.clear()

    scope = scope_for(ISSUER, 'place-owner')

    def rows(db):
        return tuple(db.execute('SELECT count(*) FROM ' + table + ' WHERE scope=%s', (scope,)).fetchone()[0]
                     for table in ('cj_run_event', 'cj_message_receipt', 'cj_run_record'))
    with database.connect(scope) as db:
        before = rows(db)
    with TestClient(route_app) as reader, patch.dict(os.environ, {pc.SWITCH: '1'}):
        for _ in range(5):
            assert reader.get(URL + '?trip_id=' + trip, headers=owner).status_code in (200, 429)
    with database.connect(scope) as db:
        assert rows(db) == before  # a read writes nothing
    print('PASS place check route: switch, identity, ownership, merged effects (replan overrides, older rows kept), no text, '
          'limiter, timeline unchanged', flush=True)


def main():
    harness.exercise = lambda auth, conninfo: exercise(auth.parent / 'place-check', conninfo)
    harness.main()


if __name__ == '__main__':
    main()
