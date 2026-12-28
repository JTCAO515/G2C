"""#2644 P4-e: the JOURNEY@1 App routes over HTTP on restricted PG (run from journey_ops_pg.py).

Real JWT admission (dev_auth keys), the real LocalDatabase with the NEEDS scope bound, the routes as the host
registers them. Synthetic accounts only.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from cj_api.journey_routes import JourneyBoundary, journey_enabled, journey_key, register_journey_routes  # noqa: E402
from cj_api.local_app import AUDIENCE, ISSUER, KEY_ID, InvitedSubjects, LocalDatabase, scope_for  # noqa: E402
from cj_auth.admission import AdmissionChecker  # noqa: E402
from cj_auth.jwt_adapter import JWTConfiguration, PyJWTVerifier, StaticPublicKeys, VerificationKey  # noqa: E402
from cj_trip.confirmation import ConfirmationSigner  # noqa: E402
from cj_trip.domain import Denied  # noqa: E402
from cj_trip.journey_ops import JourneyOps  # noqa: E402

SUBJECT = 'm4-synthetic-demo-journeyhttp07'
OTHER = 'm4-synthetic-demo-journeyhttp08'
FRESH = 'm4-synthetic-demo-journeyhttp09'   # invited, never had a Trip scope


def main(config, conninfo):
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'CJ_ENV': 'local'}):
        exercise(Path(directory) / 'auth', conninfo)


def exercise(auth, conninfo):
    import dev_auth
    dev_auth.init(auth, [SUBJECT, OTHER, FRESH])
    database = LocalDatabase(conninfo, needs_context=True)
    for subject in (SUBJECT, OTHER):
        database.provision(scope_for(ISSUER, subject))
    checker = AdmissionChecker(PyJWTVerifier(JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0),
                               StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth / 'public.pem').read_bytes())})),
                               InvitedSubjects(auth / 'invited.json'))
    signer = ConfirmationSigner(b'synthetic-trip-confirmation-key-0007')

    # --- switch: off (absent or anything else) registers nothing ---------------------------------------------
    for value in (None, 'ON', '1', ''):
        environment = {} if value is None else {'CJ_JOURNEY': value}
        with patch.dict(os.environ, environment):
            if value is None:
                os.environ.pop('CJ_JOURNEY', None)
            off = FastAPI()
            assert not journey_enabled() and register_journey_routes(off, database, checker, signer) is False
            assert not [r for r in off.routes if getattr(r, 'path', '').startswith('/v1/journey')]
    assert journey_key(signer) != signer.key and len(journey_key(signer)) == 32
    app = FastAPI()
    with patch.dict(os.environ, {'CJ_JOURNEY': 'on'}):
        assert register_journey_routes(app, database, checker, signer) is True
    assert {r.path for r in app.routes if r.path.startswith('/v1/journey')} == {
        '/v1/journey', '/v1/journey/history/{journey_id}', '/v1/journey/ensure', '/v1/journey/ops',
        '/v1/journey/proposals/confirmation', '/v1/journey/proposals/accept',
        '/v1/journey/proposals/decline', '/v1/journey/undo', '/v1/journey/end',
        '/v1/journey/actions', '/v1/journey/device-import'}
    print('PASS CJ_JOURNEY off (absent, ON, 1, empty) registers no route; on registers the eleven JOURNEY@1 routes')

    token = dev_auth.token(auth, SUBJECT, 30)
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/octet-stream'}
    other = {'Authorization': 'Bearer ' + dev_auth.token(auth, OTHER, 30), 'Content-Type': 'application/octet-stream'}
    post = lambda api, path, value, h=headers: api.post(path, content=json.dumps(value).encode(), headers=h)
    with TestClient(app) as api:
        # --- admission and request shape ----------------------------------------------------------------------
        assert api.get('/v1/journey').status_code == 401
        assert api.get('/v1/journey', headers={'Authorization': 'Bearer nope'}).status_code == 403
        assert api.get('/v1/journey?x=1', headers=headers).status_code == 400
        empty = api.get('/v1/journey', headers=headers)
        assert empty.status_code == 200 and empty.headers['cache-control'] == 'no-store'
        assert empty.json() == dict(version='journey.1', journey=None, trip=None, facts=None, wishes=[], proposals=[])
        assert api.post('/v1/journey/ensure', content=b'{}', headers=dict(headers, **{'Content-Type': 'application/json'})
                        ).status_code == 415
        assert post(api, '/v1/journey/ensure', {'x': 1}).status_code == 400
        assert api.post('/v1/journey/ensure', content=b'{"a":1,"a":2}', headers=headers).status_code == 400
        journey = post(api, '/v1/journey/ensure', {}).json()
        jid = journey['journey']['journey_id']
        assert journey['journey']['origin'] == 'user' and journey['facts'] == dict(needs_version=0, fields={})
        assert post(api, '/v1/journey/ensure', {}).json()['journey']['journey_id'] == jid
        assert api.get('/v1/journey', headers=other).json()['journey'] is None      # each account its own journey
        fresh = {'Authorization': 'Bearer ' + dev_auth.token(auth, FRESH, 30)}
        first = api.get('/v1/journey', headers=fresh)
        assert first.status_code == 200 and first.json()['journey'] is None, (first.status_code, first.text)
        assert api.get('/v1/journey/actions?id=app-x-1', headers=fresh).status_code == 404
        print('PASS 401 without a token, 403 for a bad one; an admitted account that never had a Trip reads no journey; octet-stream JSON only, duplicate keys refused; ensure '
              'creates one user journey per account and repeats it')

        # --- the traveler's own edit, reconciliation ----------------------------------------------------------
        party = dict(state='known', value=2)
        edit = dict(client_action_id='app-h-1', journey_id=jid, trip_id=None, expected_version=0,
                    expected_needs_version=0, ops=[dict(op='wish_add', text='颐和园'),
                                                   dict(op='set_fact', field='party_size', value=party)])
        saved = post(api, '/v1/journey/ops', edit).json()
        assert saved['state'] == 'saved' and saved['needs_version'] == 1 and saved['trip'] is None, saved
        assert [d['kind'] for d in saved['diff']] == ['wish_add', 'set_fact'] and saved['summary'], saved
        assert post(api, '/v1/journey/ops', edit).json() == saved                    # same id, same input
        assert post(api, '/v1/journey/ops', dict(edit, ops=edit['ops'][:1], expected_needs_version=1)
                    ).json()['reason'] == 'id_reused'
        assert post(api, '/v1/journey/ops', dict(edit, client_action_id='app-h-2')).json()['reason'] == 'version'
        assert post(api, '/v1/journey/ops', dict(edit, client_action_id='x-1')).status_code == 400
        assert post(api, '/v1/journey/ops', dict(edit, extra=1)).status_code == 400
        assert post(api, '/v1/journey/ops', dict(edit, client_action_id='app-h-3', journey_id='j-' + '0' * 32)
                    ).json()['reason'] == 'journey'
        found = api.get('/v1/journey/actions?id=app-h-1', headers=headers)
        assert found.status_code == 200 and found.json()['state'] == 'saved' and found.json()['needs_version'] == 1
        assert api.get('/v1/journey/actions?id=app-h-404', headers=headers).json() == {'failure': 'unknown_action'}
        assert api.get('/v1/journey/actions?id=app-h-404', headers=headers).status_code == 404
        assert api.get('/v1/journey/actions?id=app-h-1', headers=other).status_code == 404   # not the other's
        assert api.get('/v1/journey/actions', headers=headers).status_code == 400
        view = api.get('/v1/journey', headers=headers).json()
        assert [w['text'] for w in view['wishes']] == ['颐和园'] and view['wishes'][0]['origin'] == 'user'
        assert view['facts'] == dict(needs_version=1, fields=dict(party_size=party)), view['facts']
        print('PASS ops save wishes and facts (needs_version), replay the same result, refuse another input as '
              'id_reused, a stale version and another journey; actions reconcile by id within the account only')

        # --- a Lio proposal confirmed and accepted over HTTP --------------------------------------------------
        ops, _owner = JourneyBoundary(database, checker, signer).journey(token)
        proposed = ops.propose(run_id='h', n=1, message_scope='m-h',
                               ops=[dict(op='wish_add', text='景山'), dict(op='wish_add', text='北海')])
        ref = proposed.proposal_ref
        listed = api.get('/v1/journey', headers=headers).json()['proposals']
        assert [p['proposal_ref'] for p in listed] == [ref] and len(listed[0]['ops']) == 2
        ask = dict(journey_id=jid, proposal_ref=ref, op_ids=[1])
        issued = post(api, '/v1/journey/proposals/confirmation', ask).json()
        assert issued['confirmation'].startswith('jc1.') and issued['expires_at'].endswith('Z'), issued
        assert [d['after']['text'] for d in issued['diff']] == ['北海']
        assert post(api, '/v1/journey/proposals/confirmation', dict(ask, op_ids=[9])).json()['reason'] == 'invalid'
        assert post(api, '/v1/journey/proposals/confirmation', dict(ask, proposal_ref='p-' + '0' * 32)
                    ).json()['reason'] == 'unknown_proposal'
        assert post(api, '/v1/journey/proposals/confirmation', ask, other).json()['reason'] == 'journey'
        accept = dict(client_action_id='app-h-4', journey_id=jid, proposal_ref=ref, op_ids=[1],
                      confirmation=issued['confirmation'])
        flipped = issued['confirmation'][:-1] + ('0' if issued['confirmation'][-1] != '0' else '1')
        forged = post(api, '/v1/journey/proposals/accept', dict(accept, confirmation=flipped))
        assert forged.json()['reason'] == 'confirmation', forged.json()
        took = post(api, '/v1/journey/proposals/accept', dict(accept, client_action_id='app-h-5')).json()
        assert took['state'] == 'saved' and [d['after']['text'] for d in took['diff']] == ['北海'], took
        assert post(api, '/v1/journey/proposals/decline', dict(client_action_id='app-h-6', journey_id=jid,
                                                               proposal_ref=ref)).json()['reason'] == 'already_decided'
        print('PASS a Lio proposal is listed, its confirmation names the chosen op diff, a forged reference is '
              'refused, the accepted op saves and the decided proposal cannot be declined')

        # --- an error after the commit may have started is unknown, whatever its type -------------------------
        for kind in (Denied, ValueError):
            def late(self, request, kind=kind):
                error = kind('after the commit started')
                error.commit_possible = True
                raise error
            with patch.object(JourneyOps, 'end', late):
                answer = post(api, '/v1/journey/end', dict(client_action_id='app-h-late', journey_id=jid))
            assert answer.status_code == 200 and answer.json()['state'] == 'unknown', (kind, answer.text)
            assert answer.json()['action_id'] == 'app-h-late'
        print('PASS a write error with commit_possible (Denied or ValueError) is state unknown with the original id')

        # --- device import consent (4.5) and field-level clearing (ADR-0014 §8) -------------------------------
        missing = dict(state='missing')
        empty_event = dict(date=missing, time=missing, timezone=missing, place=missing)
        arrival = dict(date=dict(state='known', value='2027-03-01'), time=missing, timezone=missing, place=missing)
        flight = dict(item_id='flight-1', kind='transport', description='CA1234', applies_to=['party'],
                      locked=dict(state='known', value=True), start=arrival, end=empty_event,
                      booking_status=dict(state='known', value='booked'))
        hotel = dict(item_id='hotel-1', kind='hotel', description='Sample Hotel', applies_to=['party'],
                     locked=dict(state='known', value=True), start=arrival, end=empty_event,
                     booking_status=dict(state='known', value='booked'))
        imp_ops = [dict(op='set_fact', field='arrival', value=arrival),
                   dict(op='set_fact', field='party_size', value=dict(state='known', value=3)),
                   dict(op='fixed_item_upsert', item=flight),
                   dict(op='fixed_item_upsert', item=hotel)]
        imp = dict(client_action_id='app-imp-1', journey_id=jid, consent=True, expected_needs_version=1, ops=imp_ops)
        assert api.post('/v1/journey/device-import', content=b'{}').status_code == 401
        assert api.post('/v1/journey/device-import', content=b'{}',
                        headers={'Authorization': 'Bearer nope', 'Content-Type': 'application/octet-stream'}
                        ).status_code == 400
        assert post(api, '/v1/journey/device-import', imp,
                    {'Authorization': 'Bearer nope', 'Content-Type': 'application/octet-stream'}
                    ).status_code == 403
        assert post(api, '/v1/journey/device-import', dict(imp, consent=False)).status_code == 400
        assert post(api, '/v1/journey/device-import', dict(imp, client_action_id='x-imp-1')).status_code == 400
        assert api.post('/v1/journey/device-import', content=json.dumps(imp).encode(),
                        headers=dict(headers, **{'Content-Type': 'application/json'})).status_code == 415
        assert post(api, '/v1/journey/device-import',
                    dict(imp, client_action_id='app-imp-bad', ops=[dict(op='wish_add', text='nope')])
                    ).json()['reason'] == 'invalid'
        assert post(api, '/v1/journey/device-import', dict(imp, client_action_id='app-imp-stale', expected_needs_version=0)
                    ).json()['reason'] == 'version'
        assert post(api, '/v1/journey/device-import', imp, other).json()['reason'] == 'journey'
        imported = post(api, '/v1/journey/device-import', imp)
        assert imported.status_code == 200 and imported.headers['cache-control'] == 'no-store'
        imp_body = imported.json()
        assert imp_body['state'] == 'saved' and imp_body['needs_version'] == 2, imp_body
        assert imp_body['device_import_at'].endswith('Z'), imp_body
        assert post(api, '/v1/journey/device-import', imp).json() == imp_body
        assert post(api, '/v1/journey/device-import', dict(imp, ops=[]) | {'expected_needs_version': 1}
                    ).json()['reason'] == 'invalid'
        assert post(api, '/v1/journey/device-import', dict(client_action_id='app-imp-1', journey_id=jid, consent=True,
                                                           ops=[])).json()['reason'] == 'id_reused'
        conflict = post(api, '/v1/journey/device-import', dict(imp, client_action_id='app-imp-2'))
        assert conflict.status_code == 409 and conflict.json() == {'failure': 'already_imported'}, conflict.text
        assert api.get('/v1/journey/actions?id=app-imp-1', headers=headers).json()['needs_version'] == 2
        wish_id = api.get('/v1/journey', headers=headers).json()['wishes'][0]['wish_id']
        cleared = post(api, '/v1/journey/ops', dict(
            client_action_id='app-clear-1', journey_id=jid, trip_id=None, expected_version=0,
            expected_needs_version=2, ops=[
                dict(op='set_fact', field='arrival', value=empty_event),
                dict(op='set_fact', field='party_size', value=missing),
                dict(op='fixed_item_remove', item_id='flight-1'),
                dict(op='fixed_item_remove', item_id='hotel-1'),
                dict(op='wish_remove', wish=wish_id)])).json()
        assert cleared['state'] == 'saved' and cleared['needs_version'] == 3, cleared
        after_clear = api.get('/v1/journey', headers=headers).json()
        assert after_clear['facts']['fields']['arrival'] == empty_event
        assert after_clear['facts']['fields']['party_size'] == missing
        assert after_clear['facts']['fields']['fixed_items'] == []
        assert [w['text'] for w in after_clear['wishes']] == ['北海']
        print('PASS device-import enforces consent/auth/RLS/write-once 409/idempotency; ops clear facts, fixed items, and wishes')

        # --- undo, end ----------------------------------------------------------------------------------------
        assert post(api, '/v1/journey/undo', dict(client_action_id='app-h-7', journey_id=jid, trip_id=None,
                                                  expected_version=0, content_sha256='0' * 64)
                    ).json()['reason'] == 'version'                                      # no Trip yet
        end = dict(client_action_id='app-h-8', journey_id=jid)
        assert post(api, '/v1/journey/end', dict(end, client_action_id='app-h-1')).json()['reason'] == 'id_reused'
        assert post(api, '/v1/journey/end', end).json()['state'] == 'saved'
        assert post(api, '/v1/journey/end', end).json()['state'] == 'saved'
        assert api.get('/v1/journey/actions?id=app-h-8', headers=headers).json()['state'] == 'saved'
        assert api.get('/v1/journey', headers=headers).json()['journey'] is None
        assert post(api, '/v1/journey/ops', dict(edit, client_action_id='app-h-9')).json()['reason'] == 'journey'
        # --- P11 / R09: create J2, replay J1 end without harming J2, read ended J1 via history route ----------
        j2 = post(api, '/v1/journey/ensure', {}).json()
        jid2 = j2['journey']['journey_id']
        assert jid2 != jid and j2['journey']['state'] == 'active'
        assert post(api, '/v1/journey/end', end).json()['state'] == 'saved'
        assert api.get('/v1/journey', headers=headers).json()['journey']['journey_id'] == jid2
        assert api.get(f'/v1/journey/history/{jid}').status_code == 401
        assert api.get(f'/v1/journey/history/{jid}', headers={'Authorization': 'Bearer nope'}).status_code == 403
        assert api.get(f'/v1/journey/history/{jid}?x=1', headers=headers).status_code == 400
        assert api.get('/v1/journey/history/bad-id', headers=headers).status_code == 400
        assert api.get(f'/v1/journey/history/{jid}', headers=other).status_code == 404
        assert api.get(f'/v1/journey/history/{jid2}', headers=headers).status_code == 404
        hist = api.get(f'/v1/journey/history/{jid}', headers=headers)
        assert hist.status_code == 200 and hist.headers['cache-control'] == 'no-store'
        hbody = hist.json()
        assert hbody['version'] == 'journey.1' and hbody['journey']['journey_id'] == jid
        assert hbody['journey']['state'] == 'ended' and hbody['journey']['ended_reason'] == 'user_ended'
        assert hbody['journey']['ended_at'].endswith('Z') and hbody['journey']['read_only'] is True
        assert hbody['proposals'] == [] and [w['text'] for w in hbody['wishes']] == ['北海']
        assert api.get('/v1/journey', headers=headers).json()['journey']['journey_id'] == jid2
        print('PASS undo without a Trip is a version refusal; end is idempotent and reconcilable; P11/R09 '
              'J1 replay never affects active J2 and GET /v1/journey/history/{journey_id} reads ended J1 '
              'read-only with strict RLS 404 isolation')
