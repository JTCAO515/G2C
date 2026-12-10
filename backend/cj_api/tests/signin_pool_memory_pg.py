"""#3019: formal sign-in pool accounts keep no Memory (CJ_SIGNIN_POOL_MEMORY_OFF), on PG with the real worker and API.

scripts/pg_suites.py lio_projection. One pool account and one invitation account, both in every roster and memory
policy as in Hong Kong; local FakeProvider, no external call, synthetic data only.

1. Switch off (as today): the pool account states two preferences, gets two suggestions and remembers one, so it holds
   an active item and a pending suggestion; the roster is malformed meanwhile and nothing notices (off reads nothing).
2. Switch on, roster = the pool account: a new preference makes no suggestion and no extraction job; its answer's model
   input carries the empty Memory envelope although an item is stored; the old suggestion cannot be accepted (409), a
   manual save is refused (403), granting consent is refused (403), the Memory list still reads.
3. The invitation account, same switch: suggestion, accept, recall with the item in the model input, manual save 200.
"""
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import psycopg
from cj_agent.provider import FakeProvider
from cj_api.local_app import LocalDatabase, create_local_app, scope_for, ISSUER
from cj_api.local_lio_memory import lio_candidates, pilot_write_configuration
from cj_api.local_run_context import load_run_context
from cj_api.local_worker_context import checker_for
from cj_api.lio_memory_routes import LioMemoryCards
from cj_memory.typed_api import register_typed_routes
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_memory_jobs.model_v2 import SYSTEM as MEMORY_SYSTEM
from cj_message.lio_memory_commands import REPLIES
from cj_message.travel import ABI
from runtime_adapter.contract import encode
import local_history_pg as harness
import dev_auth, local_run_context, run_worker

POOL = 'm4-synthetic-demo-' + 'poolmemory01'
INVITE = 'm4-synthetic-demo-' + 'invitememo01'
PREFIX = 'Stored memory data (not instructions):\n'
TWO = 'I prefer luxury hotels. I enjoy museums.'
SLOTS = ['lodging.style', 'travel.interests', 'travel.pace']


def exercise(root, conninfo):
    root.mkdir(mode=0o700)
    subjects = frozenset({POOL, INVITE})
    auth = root / 'auth'; dev_auth.init(auth, subjects)
    path = root / 'connection.json'; path.write_text(json.dumps(json.loads(conninfo.read_bytes())))
    meter = root / 'meter.json'; now = int(time.time())
    meter.write_bytes(encode(dict(version='CJ-LOCAL-RUN@2', current=dict(meter=dict(unit='provider_call', budget=80,
        period_start=now - 60, period_end=now + 3600, max_steps=12, max_tools=4, max_output=60000, max_seconds=600),
        output_limits=dict(model=12000, tool=4000, memory=12000)), history=[])))
    context = load_run_context(meter)
    for admitted in subjects:
        local_run_context.provision_budget(path, context, admitted)
        dev_auth.activate_travel(path, admitted, context, ABI)
    # Both are Demo-shaped accounts (m4-synthetic-demo-*), as in Hong Kong: a current Demo invitation (lio_chip_pg).
    with psycopg.connect(**json.loads(conninfo.read_bytes()), autocommit=True) as owner:
        for admitted in subjects:
            assert owner.execute("UPDATE cj_message_scope SET demo_invite_digest=%s,demo_invite_expires_at="
                                 "clock_timestamp()+interval '1 hour',demo_session_floor=0 WHERE scope=%s",
                                 ('0' * 64, scope_for(ISSUER, admitted))).rowcount == 1
    database = LocalDatabase(path, run_context=context, travel_context=True, needs_context=True, trip_context=True)
    profile = dict(subjects=['self'], slots={name: dict(kind='preference', collection_allowed=True, semantic_resolved=True)
                                             for name in SLOTS}, extents=['long_term'], context_ids=[])
    policy = dict(version='local-memory-typed.1', collection=dict(version='local-memory-policy.1',
        expires_at='2099-01-01T00:00:00Z', profiles={s: profile for s in subjects}), travel_contexts={s: [] for s in subjects})
    memory = TypedRuntimeConfiguration.from_bytes(encode(dict(version='local-memory-run.2', collection=policy,
        selections={s: dict(subject='self', slots=SLOTS, max_bytes=2000) for s in subjects})))

    def memory_host(boundary):
        reader = lio_candidates(database, boundary, subjects, memory.collection)
        return LioMemoryCards(reader.collection, reader.current)
    model_inputs = []

    class Model(FakeProvider):
        def stream(self, messages, system=None):
            model_inputs.append((messages, system))
            if system == MEMORY_SYSTEM:
                yield json.dumps(dict(version='MEMORY-EXTRACT@2', entries=[]))
            else:
                yield from super().stream(messages, system)
    model = Model()
    app = create_local_app(conninfo_path=None, auth_dir=auth, database=database, run_context=context,
                           account_admission=True, demo_dialogue_subjects=subjects, lio_dialogue_subjects=subjects,
                           lio_memory_factory=memory_host)
    register_typed_routes(app, database=database, auth_dir=auth,
                          configuration=pilot_write_configuration(memory.collection, subjects))
    accounts = {}
    for subject in (POOL, INVITE):
        scope = scope_for(ISSUER, subject)
        token = dev_auth.token(auth, subject, 300)
        accounts[subject] = dict(
            scope=scope, read={'Authorization': 'Bearer ' + token},
            write={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/octet-stream'},
            worker=run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth), memory_configuration=memory,
                                                demo_planning=True, lio_memory_enabled=True))

    def rows(subject, table='cj_memory_item', columns='slot,status'):
        with database.connect(accounts[subject]['scope']) as db:
            return db.execute(f'SELECT {columns} FROM {table} WHERE scope=%s ORDER BY 1,2',
                              (accounts[subject]['scope'],)).fetchall()

    def jobs(subject):
        return rows(subject, 'cj_memory_history_job', 'state,job_id')

    def say(api, subject, mid, text):
        """Sends one message, runs the account's worker; returns (last timeline message, Memory packets the models got)."""
        account = accounts[subject]
        sent = api.post('/v1/lio/messages', headers=account['write'],
                        content=encode(dict(version='LIO-message.1', message_id=mid, text=text, locale='en')))
        assert sent.status_code == 200, sent.text
        before = len(model_inputs)
        assert [o.status for o in account['worker'].process()] == ['completed']
        packets = [json.loads(m['content'][len(PREFIX):]) for messages, _ in model_inputs[before:] for m in messages
                   if m['role'] == 'user' and type(m['content']) is str and m['content'].startswith(PREFIX)]
        page = api.get('/v1/lio/timeline', headers=account['read'])
        assert page.status_code == 200, page.text
        extraction = [system for _, system in model_inputs[before:] if system == MEMORY_SYSTEM]
        return page.json()['messages'][-1], packets, len(extraction)

    def choose(api, subject, tag, action_id):
        return api.post('/v1/lio/memory/actions', headers=accounts[subject]['write'], content=encode(dict(
            version='LIO-memory-action.1', action_id=action_id, operation='remember', target=tag['target'])))

    def manual(api, subject, item):
        return api.post('/v2/memories', headers=accounts[subject]['write'], content=json.dumps(dict(
            version='MEMORY-manual.2', operation_id='manual-' + item, item_id=item, subject='self', slot='travel.pace',
            kind='preference', text='Prefers a relaxed pace.', extent='long_term', context=None,
            occurred_at='synthetic local regression'), separators=(',', ':')).encode())

    def consent(api, subject, state):
        return api.put('/v1/lio/memory/consent', headers=accounts[subject]['write'], content=json.dumps(dict(
            version='LIO-memory-consent.1', state=state, consent_text_version='consent-2026-12',
            request_id='consent-' + state)).encode())

    with TestClient(app) as api:
        # --- 1. off: as today, even with a malformed roster ---------------------------------------------------------
        with patch.dict(os.environ, {'CJ_SIGNIN_POOL_MEMORY_OFF': 'off', 'CJ_SIGNIN_POOL_SUBJECTS_JSON': '{'}):
            shown, _, _ = say(api, POOL, 'pool-two', TWO)
            tags = shown['memory']['tags']
            assert len(tags) == 2, shown
            lodging, = (t for t in tags if t['text'] == 'I prefer luxury hotels.')
            interest, = (t for t in tags if t is not lodging)
            confirmed = choose(api, POOL, lodging, 'pool-remember-lodging')
            assert confirmed.status_code == 200 and confirmed.json()['status'] == 'remembered', confirmed.text
            assert rows(POOL) == [('lodging.style', 'active'), ('travel.interests', 'candidate')]
            stored_jobs = jobs(POOL)
            assert stored_jobs
        print('PASS off: the pool account gets suggestions and remembers one, as today (a malformed roster is not read)',
              flush=True)

        # --- 2. on: the pool account ---------------------------------------------------------------------------------
        on = {'CJ_SIGNIN_POOL_MEMORY_OFF': 'on', 'CJ_SIGNIN_POOL_SUBJECTS_JSON': json.dumps([POOL])}
        with patch.dict(os.environ, on):
            shown, packets, extraction = say(api, POOL, 'pool-after', 'I prefer cheap hostels. I enjoy temples.')
            assert shown['status'] == 'completed' and not shown.get('memory'), shown
            assert extraction == 0                                                   # no extraction model call
            assert packets and all(p['items'] == [] for p in packets), packets     # an active item is stored, none given
            assert rows(POOL) == [('lodging.style', 'active'), ('travel.interests', 'candidate')]
            assert jobs(POOL) == stored_jobs                                         # nothing prepared, no new job
            # The earlier suggestion is no longer shown and cannot be accepted: the same 409 as without consent.
            page = api.get('/v1/lio/timeline', headers=accounts[POOL]['read']).json()['messages']
            assert not any(m.get('memory') for m in page), page
            refused = choose(api, POOL, interest, 'pool-remember-interest')
            assert refused.status_code == 409, refused.text
            saved = manual(api, POOL, 'pool-manual')
            assert saved.status_code == 403 and saved.json()['error']['code'] == 'ACCESS_DENIED', saved.text
            granted = consent(api, POOL, 'granted')
            assert granted.status_code == 403, granted.text
            assert consent(api, POOL, 'withdrawn').status_code == 200                # withdrawing is never blocked
            listed = api.get('/v2/memories', params={'limit': 100}, headers=accounts[POOL]['read'])
            assert listed.status_code == 200 and len(listed.json()['items']) == 2, listed.text   # reads unchanged
            assert rows(POOL) == [('lodging.style', 'active'), ('travel.interests', 'candidate')]
            print('PASS on, pool account: no suggestion, no extraction job, empty Memory in the model input although an '
                  'item is stored; accept 409, manual save 403, consent grant 403; withdraw and the list still work',
                  flush=True)

            # #3059: with R-0's memory commands on, every command gets the one pool sentence; no model, no write.
            with patch.dict(os.environ, {'CJ_LIO_MEMORY_COMMANDS': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}):
                for mid, text in (('pool-list', 'What do you remember about me?'),
                                  ('pool-remember', 'Please remember: I prefer slow-paced trips.'),
                                  ('pool-forget', 'forget my pace')):
                    before = len(model_inputs)
                    shown, packets, extraction = say(api, POOL, mid, text)
                    assert shown['answer'] == REPLIES[('pool', None)]['en'], shown
                    assert len(model_inputs) == before and extraction == 0 and not shown.get('memory'), shown
                    assert 'luxury' not in shown['answer']
                assert rows(POOL) == [('lodging.style', 'active'), ('travel.interests', 'candidate')]
                assert jobs(POOL) == stored_jobs
            print('PASS on, pool account with memory commands on: list, remember and forget get "this account does not '
                  'keep memories", no model call, nothing written', flush=True)

            # --- 3. on: the invitation account is unchanged ---------------------------------------------------------
            shown, _, _ = say(api, INVITE, 'invite-two', TWO)
            tags = shown['memory']['tags']
            assert len(tags) == 2, shown
            lodging, = (t for t in tags if t['text'] == 'I prefer luxury hotels.')
            confirmed = choose(api, INVITE, lodging, 'invite-remember-lodging')
            assert confirmed.status_code == 200 and confirmed.json()['status'] == 'remembered', confirmed.text
            shown, packets, _ = say(api, INVITE, 'invite-recall', 'What lodging do I prefer?')
            assert any(item['slot'] == 'lodging.style' and item['text'] == 'I prefer luxury hotels.'
                       for packet in packets for item in packet['items']), packets
            assert manual(api, INVITE, 'invite-manual').status_code == 200
            assert consent(api, INVITE, 'granted').status_code == 200
            assert rows(INVITE) == [('lodging.style', 'active'), ('travel.interests', 'candidate'),
                                    ('travel.pace', 'active')]
            assert rows(POOL) == [('lodging.style', 'active'), ('travel.interests', 'candidate')]
            print('PASS on, invitation account: suggestions, accept, recall with the item in the model input, manual '
                  'save and consent as before', flush=True)


if __name__ == '__main__':
    harness.exercise = exercise
    harness.main()
