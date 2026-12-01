"""LIO-timeline-status.1 on a real private PG: switch, identity, ownership, limiter, state progression and cost against the full timeline.

Local FakeProvider, no external calls. The probe routes are mounted on a small app over the same database and Boundary the
timeline uses (the v4 composition is not needed for what is checked here).
"""
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import psycopg
from fastapi import FastAPI
from fastapi.testclient import TestClient
from cj_agent.provider import FakeProvider
from cj_api.lio_timeline_status import AccountLimiter, register_timeline_status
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

COUNT = []


def counted(real):
    def execute(self, *args, **kwargs):
        COUNT.append(1)
        return real(self, *args, **kwargs)
    return execute


def exercise(root, conninfo):
    root.mkdir(mode=0o700)
    subjects = frozenset({'status-owner', 'status-foreign'})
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
    owner = dev_auth.token(auth, 'status-owner', 300)
    foreign = dev_auth.token(auth, 'status-foreign', 300)
    scope = scope_for(ISSUER, 'status-owner')
    headers = {'Authorization': 'Bearer ' + owner, 'Content-Type': 'application/octet-stream'}
    other = {'Authorization': 'Bearer ' + foreign}
    app = create_local_app(conninfo_path=None, auth_dir=auth, database=database, run_context=context, account_admission=True,
                           demo_dialogue_subjects=subjects, lio_dialogue_subjects=subjects)
    worker = run_worker._worker_for_scope(database, FakeProvider(), auth, scope, checker_for(auth), demo_planning=True)
    boundary = Boundary(checker_for(auth), lambda p: database.message_repository(scope_for(p.issuer, p.subject)), lambda: 'unused')
    probe_app = FastAPI()

    @probe_app.middleware('http')
    async def request_id(request, call_next):
        request.state.request_id = str(__import__('uuid').uuid4())  # the real app's middleware sets this for the shared error mapping
        return await call_next(request)
    limiter = AccountLimiter()
    register_timeline_status(probe_app, boundary, database.run_repository, limiter=limiter)
    URL = '/v4/lio/timeline/status'
    with TestClient(app) as api, TestClient(probe_app) as probe:
        # --- the switch: off (unset) the path does not exist for anybody
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CJ_LIO_TIMELINE_STATUS', None)
            r = probe.get(URL, headers=headers)
            assert r.status_code == 404 and r.json() == {'failure': 'unavailable'}, r.text
        with patch.dict(os.environ, {'CJ_LIO_TIMELINE_STATUS': 'yes'}):
            assert probe.get(URL, headers=headers).status_code == 404  # an invalid value never turns it on
        with patch.dict(os.environ, {'CJ_LIO_TIMELINE_STATUS': '1'}):
            # --- identity and input
            assert probe.get(URL).status_code == 401
            assert probe.get(URL, headers={'Authorization': 'Bearer nonsense'}).status_code in (401, 403)
            assert probe.get(URL + '?conversation_id=not-a-conversation', headers=headers).status_code == 400
            assert probe.get(URL + '?before=x', headers=headers).status_code == 400
            assert probe.get(URL + '?conversation_id=lio-dialogue-' + '0' * 32, headers=headers).status_code == 400
            # --- before the first message
            empty = probe.get(URL, headers=headers)
            assert empty.status_code == 200 and empty.headers['Cache-Control'] == 'no-store'
            assert empty.json() == dict(version='LIO-timeline-status.1', conversation_id=None, latest=None), empty.text
            # --- a queued message, then the worker's progress
            assert api.post('/v1/lio/messages', headers=headers, content=encode(dict(version='LIO-message.1',
                message_id='status-first', text='Tell me about a park.', locale='en'))).status_code == 200
            queued = probe.get(URL, headers=headers).json()
            assert queued['version'] == 'LIO-timeline-status.1' and queued['conversation_id'].startswith('lio-dialogue-')
            assert queued['latest'] == dict(message_id='status-first', position=1, revision=0, settled=False), queued
            assert probe.get(URL, headers=headers).json() == queued  # nothing happened: nothing changed
            assert probe.get(URL + '?conversation_id=' + queued['conversation_id'], headers=headers).json() == queued
            # another account never sees this conversation, neither by default nor by its identifier
            assert probe.get(URL, headers=other).json()['latest'] is None
            assert probe.get(URL + '?conversation_id=' + queued['conversation_id'], headers=other).status_code == 400
            assert [o.status for o in worker.process()] == ['completed']
            done = probe.get(URL, headers=headers).json()
            assert done['latest']['message_id'] == 'status-first' and done['latest']['settled'] is True, done
            assert done['latest']['revision'] > queued['latest']['revision'] and done['latest']['position'] == 1
            full = api.get('/v1/lio/timeline', headers=headers).json()
            assert full['messages'][-1]['status'] == 'completed' and full['messages'][-1]['message_id'] == 'status-first'
            # a second message moves the pair even though the first one is final
            assert api.post('/v1/lio/messages', headers=headers, content=encode(dict(version='LIO-message.1',
                message_id='status-second', text='And a museum?', locale='en'))).status_code == 200
            second = probe.get(URL, headers=headers).json()['latest']
            assert (second['message_id'], second['position'], second['settled']) == ('status-second', 2, False), second
            third = api.post('/v1/lio/messages', headers=headers, content=encode(dict(version='LIO-message.1',
                message_id='status-third', text='And a market?', locale='en')))
            assert third.status_code == 200
            limiter.burst, limiter.per_second = 10 ** 6, 10 ** 6
            progress = probe.get(URL, headers=headers).json()['latest']
            # two answers are waiting: the probe follows the older one until it is final
            assert (progress['message_id'], progress['position'], progress['settled']) == ('status-second', 2, False), progress
            limiter.burst, limiter.per_second = 12, 6.0
            limiter._buckets.clear()
            # --- the response carries no message text
            assert 'park' not in json.dumps(done) and 'museum' not in json.dumps(second)
            # --- the limiter: a burst beyond 12 is refused for that account only
            responses = [probe.get(URL, headers=headers) for _ in range(40)]
            refused = [r for r in responses if r.status_code == 429]
            assert refused and all(r.json() == {'failure': 'quota'} for r in refused) and responses[0].status_code == 200
            assert {r.status_code for r in responses} == {200, 429}
            assert probe.get(URL, headers=other).status_code == 200
            # --- cost against the full timeline (limiter relaxed so it does not interfere)
            limiter.burst, limiter.per_second = 10 ** 6, 10 ** 6
            statements = {}
            times = {}
            real = psycopg.Cursor.execute
            with patch.object(psycopg.Cursor, 'execute', counted(real)):
                for label, call in (('status', lambda: probe.get(URL, headers=headers)),
                                    ('timeline', lambda: api.get('/v1/lio/timeline', headers=headers))):
                    COUNT.clear()
                    assert call().status_code == 200
                    statements[label] = len(COUNT)
            for label, call in (('status', lambda: probe.get(URL, headers=headers)),
                                ('timeline', lambda: api.get('/v1/lio/timeline', headers=headers))):
                samples = []
                for _ in range(40):
                    t = time.perf_counter()
                    call()
                    samples.append((time.perf_counter() - t) * 1000)
                times[label] = (statistics.median(samples), sorted(samples)[int(len(samples) * 0.95)])
            assert statements['status'] < statements['timeline'], statements
            # --- concurrency: many probes at once keep answering and add no write
            def one(_):
                return probe.get(URL, headers=headers).status_code
            started = time.perf_counter()
            with ThreadPoolExecutor(max_workers=24) as pool:
                results = list(pool.map(one, range(240)))
            elapsed = time.perf_counter() - started
            assert set(results) == {200}, set(results)
            print(f'COST statements/probe={statements["status"]} statements/timeline={statements["timeline"]} '
                  f'median_ms probe={times["status"][0]:.1f} timeline={times["timeline"][0]:.1f} '
                  f'p95_ms probe={times["status"][1]:.1f} timeline={times["timeline"][1]:.1f} '
                  f'24 threads x 240 probes: {240 / elapsed:.0f}/s, {240 * statements["status"] / elapsed:.0f} statements/s', flush=True)
    def rows(db):
        return tuple(db.execute('SELECT count(*) FROM ' + table + ' WHERE scope=%s', (scope,)).fetchone()[0]
                     for table in ('cj_run_event', 'cj_message_receipt', 'cj_run_record'))
    with database.connect(scope) as db:
        before = rows(db)
    with TestClient(probe_app) as probe, patch.dict(os.environ, {'CJ_LIO_TIMELINE_STATUS': '1'}):
        for _ in range(5):
            assert probe.get(URL, headers=headers).status_code in (200, 429)
    with database.connect(scope) as db:
        assert rows(db) == before  # a probe writes nothing
    print('PASS timeline status probe: switch, identity, ownership, no text, progress, limiter, cost vs full timeline', flush=True)


def main():
    harness.exercise = lambda auth, conninfo: exercise(auth.parent / 'status-probe', conninfo)
    harness.main()


if __name__ == '__main__':
    main()
