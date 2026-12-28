"""Offline unit tests for POST /v1/journey/device-import and field-level clearing (PR-TRIPS-B, ADR-0014 §8)."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cj_api.journey_routes import JourneyBoundary, journey_enabled, register_journey_routes
from cj_trip.confirmation import ConfirmationSigner
from cj_trip.domain import Denied, packed
from cj_trip.journey import Journey, JourneyConfirm, JourneyStore, Wish
from cj_trip.journey_ops import DeviceImportConflict, JourneyOps


class _MemoryState:
    def __init__(self, scope='trip-scope-a'):
        self.scope = scope
        self.journeys = {}
        self.needs = {}
        self.needs_revisions = {}
        self.basis = {}
        self.wishes = {}
        self.proposals = {}
        self.receipts = {}
        self.tx_count = 0
        self.fence_calls = []
        self.clock = datetime(2026, 12, 22, 8, 30, 0, tzinfo=timezone.utc)

    def add_journey(self, journey_id='j-' + 'a' * 32, *, scope=None, state='active', origin='user',
                    device_import_action_id=None, device_import_at=None):
        s = scope or self.scope
        j = Journey(journey_id=journey_id, state=state, origin=origin, trip_id=None,
                    adopted_trip_id=None, adopted_trip_version=None,
                    created_at=self.clock, last_active_at=self.clock,
                    ended_at=None if state == 'active' else self.clock,
                    ended_reason=None if state == 'active' else 'user_ended',
                    ended_action_id=None,
                    device_import_at=device_import_at,
                    device_import_action_id=device_import_action_id)
        self.journeys[(s, journey_id)] = j
        return j


class _FakeCursor:
    def __init__(self, state):
        self.state = state
        self._rows = []
        self.rowcount = 0

    @staticmethod
    def _journey_row(j):
        return (j.journey_id, j.state, j.origin, j.trip_id, j.adopted_trip_id, j.adopted_trip_version,
                j.created_at, j.last_active_at, j.ended_at, j.ended_reason, j.ended_action_id,
                j.device_import_at, j.device_import_action_id, j.created_action_id)

    def execute(self, sql, params=()):
        s = ' '.join(sql.split())
        self._rows = []
        self.rowcount = 0
        if s.startswith("SELECT set_config('cj.needs_runtime_abi'"):
            self.state.fence_calls.append('abi')
            return
        if 'pg_advisory_xact_lock(public.cj_needs_fence_key(' in s:
            self.state.fence_calls.append('lock')
            return
        if s.startswith('INSERT INTO cj_needs_scope'):
            self.state.fence_calls.append('scope')
            return
        if s.startswith('SELECT journey_id,state,origin,trip_id') and 'AND state=%s' in s:
            scope, st = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and j.state == st:
                    self._rows = [self._journey_row(j)]
                    return
            return
        if s.startswith('SELECT journey_id,state,origin,trip_id') and 'AND journey_id=%s' in s:
            scope, jid = params
            j = self.state.journeys.get((scope, jid))
            if j is not None:
                self._rows = [self._journey_row(j)]
            return
        if s.startswith('SELECT request_sha256,trip_id,trip_version,diff FROM cj_trip_ops_basis'):
            row = self.state.basis.get(params)
            if row is not None:
                self._rows = [(row['request_sha256'], row['trip_id'], row['trip_version'], row['diff'])]
            return
        if s.startswith("SELECT proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND decided_action_id=%s"):
            return
        if s.startswith('SELECT proposal_id,diff,status FROM cj_trip_ops_proposal WHERE scope=%s AND lio_action_id=%s'):
            return
        if s.startswith('SELECT r.trip_id,r.committed_version,p.content FROM cj_trip_receipt r JOIN cj_trip_proposal p'):
            return
        if s.startswith('SELECT 1 FROM cj_journey WHERE scope=%s AND %s IN (ended_action_id,created_action_id,device_import_action_id)'):
            scope, aid, _s2, _a2 = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and aid in (j.ended_action_id, j.created_action_id, j.device_import_action_id):
                    self._rows = [(1,)]
                    return
            if (scope, aid) in self.state.receipts:
                self._rows = [(1,)]
            return
        if s.startswith('SELECT 1 FROM cj_trip_ops_basis WHERE scope=%s AND action_id=%s UNION ALL SELECT 1 FROM cj_trip_ops_proposal'):
            scope, aid = params[0], params[1]
            if (scope, aid) in self.state.basis or (scope, aid) in self.state.receipts:
                self._rows = [(1,)]
                return
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and aid in (j.ended_action_id, j.created_action_id):
                    self._rows = [(1,)]
                    return
            return
        if s.startswith('SELECT 1 FROM cj_journey WHERE scope=%s AND ended_action_id=%s'):
            scope, aid = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and j.ended_action_id == aid:
                    self._rows = [(1,)]
                    return
            return
        if s.startswith('SELECT device_import_at FROM cj_journey WHERE scope=%s AND device_import_action_id=%s'):
            scope, aid = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and j.device_import_action_id == aid:
                    self._rows = [(j.device_import_at,)]
                    return
            return
        if s.startswith('UPDATE cj_journey SET device_import_action_id=%s'):
            aid, scope, jid = params
            j = self.state.journeys[(scope, jid)]
            if j.device_import_action_id is not None:
                raise RuntimeError('write-once violated')
            self.state.journeys[(scope, jid)] = Journey(
                **{**j.__dict__, 'device_import_action_id': aid, 'device_import_at': self.state.clock})
            self.rowcount = 1
            return
        if s.startswith('UPDATE cj_journey SET last_active_at=last_active_at'):
            scope, jid, st = params
            j = self.state.journeys.get((scope, jid))
            if j is not None and j.state == st:
                self.rowcount = 1
            return
        if s.startswith('SELECT version,content FROM cj_needs_record'):
            row = self.state.needs.get(params)
            if row is not None:
                self._rows = [row]
            return
        if s.startswith('SELECT needs_id,version,content FROM cj_needs_record'):
            scope, nid = params
            row = self.state.needs.get((scope, nid))
            if row is not None:
                self._rows = [(nid, row[0], row[1])]
            return
        if s.startswith('SELECT action_id,needs_id,version,original_input FROM cj_needs_revision'):
            scope, op, aid = params
            row = self.state.needs_revisions.get((scope, op, aid))
            if row is not None:
                self._rows = [row]
            return
        if s.startswith("SELECT version FROM cj_needs_revision WHERE scope=%s AND operation='manual_patch' AND action_id=%s"):
            scope, aid = params
            row = self.state.needs_revisions.get((scope, 'manual_patch', aid))
            if row is not None:
                self._rows = [(row[2],)]
            return
        if s.startswith('INSERT INTO cj_needs_record'):
            scope, nid, version, content = params
            self.state.needs[(scope, nid)] = (version, content)
            self.rowcount = 1
            return
        if s.startswith('INSERT INTO cj_needs_revision'):
            scope, nid, version, aid, op, raw, content, _kind = params
            self.state.needs_revisions[(scope, op, aid)] = (aid, nid, version, raw)
            self.rowcount = 1
            return
        if s.startswith('INSERT INTO cj_trip_ops_basis'):
            (scope, aid, jid, basis, pid, tid, tv, req_sha, ops_b, ops_sha, diff_b) = params
            self.state.basis[(scope, aid)] = dict(
                journey_id=jid, basis=basis, proposal_id=pid, trip_id=tid, trip_version=tv,
                request_sha256=req_sha, ops=ops_b, ops_sha256=ops_sha, diff=diff_b)
            self.rowcount = 1
            return
        if s.startswith('SELECT wish_id,text,place,note,origin,added_at FROM cj_journey_wish'):
            scope, jid = params
            self._rows = [(w.wish_id, w.text, packed(w.place) if w.place is not None else None,
                           w.note, w.origin, w.added_at)
                          for (sc, jj, _), w in self.state.wishes.items()
                          if sc == scope and jj == jid and w.added_at is not None and not getattr(w, '_removed', False)]
            return
        if s.startswith('UPDATE cj_journey SET state=%s,ended_reason=%s,ended_action_id=%s'):
            st, reason, aid, scope, jid = params
            j = self.state.journeys[(scope, jid)]
            self.state.journeys[(scope, jid)] = Journey(
                **{**j.__dict__, 'state': st, 'ended_reason': reason, 'ended_action_id': aid,
                   'ended_at': self.state.clock})
            self.rowcount = 1
            return
        if s.startswith('UPDATE cj_journey_wish SET removed_action_id=%s'):
            aid, scope, jid, wid = params
            key = (scope, jid, wid)
            w = self.state.wishes.get(key)
            if w is not None and not getattr(w, '_removed', False):
                w._removed = True
                w._removed_action_id = aid
                self.rowcount = 1
            return
        if s.startswith('SELECT item_id,amap_id FROM cj_trip_item_tombstone'):
            return
        raise AssertionError(f'Unexpected SQL in fake cursor: {s}')

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeRepo:
    def __init__(self, state, scope='trip-scope-a'):
        self.state = state
        self.scope = scope
        self.confirm = JourneyConfirm()
        self.rich = True

    @contextmanager
    def transaction(self, before_lock=None):
        self.state.tx_count += 1
        snapshot = (dict(self.state.journeys), dict(self.state.needs),
                    dict(self.state.needs_revisions), dict(self.state.basis),
                    dict(self.state.wishes), list(self.state.fence_calls))
        cur = _FakeCursor(self.state)
        if before_lock is not None:
            before_lock(cur)
        try:
            yield cur
        except BaseException:
            (self.state.journeys, self.state.needs, self.state.needs_revisions,
             self.state.basis, self.state.wishes, self.state.fence_calls) = snapshot
            raise


def _make_ops(state=None, *, scope='trip-scope-a', needs_scope='needs-scope-a'):
    state = state or _MemoryState(scope)
    repo = _FakeRepo(state, scope)
    ops = JourneyOps(JourneyStore(repo), key=b'k' * 32, needs_scope=needs_scope)
    return state, ops


def _missing_event():
    m = dict(state='missing')
    return dict(date=m, time=m, timezone=m, place=m)


def _arrival(day='2027-03-01'):
    m = dict(state='missing')
    return dict(date=dict(state='known', value=day), time=m, timezone=m, place=m)


def _fixed(item_id, kind, desc):
    return dict(item_id=item_id, kind=kind, description=desc, applies_to=['party'],
                locked=dict(state='known', value=True), start=_arrival(), end=_missing_event(),
                booking_status=dict(state='known', value='booked'))


@contextmanager
def _make_app(ops_by_token, *, enabled='on'):
    class FakeDB:
        needs_context = True

    signer = ConfirmationSigner(b'synthetic-trip-confirmation-key-0009')
    app = FastAPI()
    env = {} if enabled is None else {'CJ_JOURNEY': enabled}
    with patch.dict(os.environ, env):
        if enabled is None:
            os.environ.pop('CJ_JOURNEY', None)
        with patch.object(JourneyBoundary, '__init__', lambda self, *a, **kw: None):
            with patch.object(JourneyBoundary, 'journey', side_effect=lambda token: _resolve_token(ops_by_token, token)):
                registered = register_journey_routes(app, FakeDB(), None, signer)
                yield app, registered


def _resolve_token(ops_by_token, token):
    if token not in ops_by_token:
        raise Denied('invalid token')
    return ops_by_token[token]


def test_switch_defaults_off_and_registers_device_import_only_when_on():
    for value in (None, 'off', 'ON', '1', ''):
        env = {} if value is None else {'CJ_JOURNEY': value}
        with patch.dict(os.environ, env):
            if value is None:
                os.environ.pop('CJ_JOURNEY', None)
            assert journey_enabled() is False
        with _make_app({}, enabled=value) as (app, registered):
            assert registered is False
            assert not [r for r in app.routes if getattr(r, 'path', '').startswith('/v1/journey')]
            with TestClient(app) as client:
                assert client.post('/v1/journey/device-import', content=b'{}').status_code == 404
    with _make_app({}, enabled='on') as (app, registered):
        assert registered is True
        assert {r.path for r in app.routes if r.path.startswith('/v1/journey')} == {
            '/v1/journey', '/v1/journey/history/{journey_id}', '/v1/journey/ensure', '/v1/journey/ops',
            '/v1/journey/proposals/confirmation', '/v1/journey/proposals/accept',
            '/v1/journey/proposals/decline', '/v1/journey/undo', '/v1/journey/end',
            '/v1/journey/actions', '/v1/journey/device-import'}


def test_device_import_atomic_idempotent_conflict_and_auth():
    state_a, ops_a = _make_ops(scope='trip-scope-a', needs_scope='needs-scope-a')
    j_a = state_a.add_journey()
    state_b, ops_b = _make_ops(scope='trip-scope-b', needs_scope='needs-scope-b')
    state_b.add_journey(journey_id='j-' + 'b' * 32)
    headers_a = {'Authorization': 'Bearer tok-a', 'Content-Type': 'application/octet-stream'}
    headers_b = {'Authorization': 'Bearer tok-b', 'Content-Type': 'application/octet-stream'}
    imp_ops = [dict(op='set_fact', field='arrival', value=_arrival()),
               dict(op='set_fact', field='party_size', value=dict(state='known', value=2)),
               dict(op='fixed_item_upsert', item=_fixed('flight-1', 'transport', 'CA1234')),
               dict(op='fixed_item_upsert', item=_fixed('hotel-1', 'hotel', 'Park Hotel'))]
    req = dict(client_action_id='app-imp-1', journey_id=j_a.journey_id, consent=True,
               expected_needs_version=0, ops=imp_ops)
    with _make_app({'tok-a': (ops_a, 'owner-a'), 'tok-b': (ops_b, 'owner-b')}) as (app, _), TestClient(app) as client:
        post = lambda body, h=headers_a: client.post('/v1/journey/device-import', content=json.dumps(body).encode(), headers=h)
        assert client.post('/v1/journey/device-import', content=b'{}').status_code == 401
        assert client.post('/v1/journey/device-import', content=b'{}',
                           headers={'Authorization': 'Bearer bad', 'Content-Type': 'application/octet-stream'}).status_code == 400
        assert client.post('/v1/journey/ops', content=b'{}',
                           headers={'Authorization': 'Bearer bad', 'Content-Type': 'application/octet-stream'}).status_code == 400
        assert client.post('/v1/journey/device-import', content=json.dumps(req).encode(),
                           headers={'Authorization': 'Bearer bad', 'Content-Type': 'application/json'}).status_code == 415
        assert post(req, {'Authorization': 'Bearer bad', 'Content-Type': 'application/octet-stream'}).status_code == 403
        assert post(dict(client_action_id='app-imp-0', journey_id=j_a.journey_id, consent=True, ops=[]),
                    {'Authorization': 'Bearer bad', 'Content-Type': 'application/octet-stream'}).status_code == 403
        assert post(dict(req, consent=False)).status_code == 400
        assert post(dict(req, consent=1)).status_code == 400
        assert post(dict(req, client_action_id='other-1')).status_code == 400
        assert post(dict(req, extra=1)).status_code == 400
        assert client.post('/v1/journey/device-import?x=1', content=json.dumps(req).encode(), headers=headers_a).status_code == 400
        assert client.post('/v1/journey/device-import', content=b'{"a":1,"a":2}', headers=headers_a).status_code == 400
        assert client.post('/v1/journey/device-import', content=json.dumps(req).encode(),
                           headers={'Authorization': 'Bearer tok-a', 'Content-Type': 'application/json'}).status_code == 415
        # Refused before any write: disallowed op, stale/missing/stray expected_needs_version, other account's journey.
        assert post(dict(req, ops=[dict(op='wish_add', text='x')])).json()['reason'] == 'invalid'
        assert post(dict(req, ops=[dict(op='fixed_item_remove', item_id='hotel-1')])).json()['reason'] == 'invalid'
        assert post({k: v for k, v in req.items() if k != 'expected_needs_version'}).json()['reason'] == 'invalid'
        assert post(dict(req, expected_needs_version=True)).json()['reason'] == 'invalid'
        assert post(dict(req, expected_needs_version=9)).json()['reason'] == 'version'
        assert post(req, headers_b).json()['reason'] == 'journey'
        assert state_a.journeys[(state_a.scope, j_a.journey_id)].device_import_action_id is None
        assert not state_a.needs and not state_a.basis

        # Valid atomic import in one transaction under the NEEDS fence.
        state_a.tx_count = 0
        state_a.fence_calls.clear()
        res = post(req)
        assert res.status_code == 200 and res.headers['cache-control'] == 'no-store'
        body = res.json()
        assert body['state'] == 'saved' and body['needs_version'] == 1
        assert body['device_import_at'] == '2026-12-22T08:30:00Z'
        assert [d['kind'] for d in body['diff']] == ['set_fact', 'set_fact', 'fixed_item_upsert', 'fixed_item_upsert']
        assert state_a.tx_count == 1 and state_a.fence_calls == ['abi', 'lock', 'scope']
        assert state_a.journeys[(state_a.scope, j_a.journey_id)].device_import_action_id == 'app-imp-1'

        # Idempotent replay with same action_id and input returns recorded result.
        assert post(req).json() == body
        # Same action_id with different input -> not_saved/id_reused.
        assert post({k: v for k, v in req.items() if k != 'expected_needs_version'} | {'ops': []}).json()['reason'] == 'id_reused'
        # Different action_id -> HTTP 409 already_imported (no internal id leak).
        conflict = post(dict(req, client_action_id='app-imp-2'))
        assert conflict.status_code == 409 and conflict.json() == {'failure': 'already_imported'}
        assert 'app-imp-1' not in conflict.text
        # Reconcile via GET /v1/journey/actions.
        found = client.get('/v1/journey/actions?id=app-imp-1', headers=headers_a)
        assert found.status_code == 200 and found.json()['state'] == 'saved' and found.json()['needs_version'] == 1
        assert client.get('/v1/journey/actions?id=app-imp-1', headers=headers_b).status_code == 404


def test_device_import_consent_only_and_direct_store_replay_and_faults():
    state, ops = _make_ops()
    j = state.add_journey()
    # Consent-only via HTTP route
    req = dict(client_action_id='app-c-1', journey_id=j.journey_id, consent=True, ops=[])
    saved = ops.device_import(req)
    assert saved.state == 'saved' and saved.needs_version is None and saved.detail['device_import_at'].endswith('Z')
    assert ops.device_import(req) == saved
    try:
        ops.device_import(dict(req, client_action_id='app-c-2'))
    except DeviceImportConflict:
        pass
    else:
        raise AssertionError('expected DeviceImportConflict')

    # Direct JourneyStore.record_device_import row (no basis row)
    state2, ops2 = _make_ops()
    j2 = state2.add_journey(device_import_action_id='app-direct-1', device_import_at=state2.clock)
    direct = ops2.device_import(dict(client_action_id='app-direct-1', journey_id=j2.journey_id, consent=True, ops=[]))
    assert direct.state == 'saved' and direct.detail['device_import_at'] == '2026-12-22T08:30:00Z'
    assert ops2.query('app-direct-1').state == 'saved'
    reused = ops2.device_import(dict(client_action_id='app-direct-1', journey_id=j2.journey_id, consent=True,
                                     expected_needs_version=0,
                                     ops=[dict(op='set_fact', field='party_size', value=dict(state='known', value=2))]))
    assert reused.state == 'not_saved' and reused.reason == 'id_reused'

    # commit_possible -> state unknown; retryable lock timeout -> not_saved/busy.
    with _make_app({'tok': (ops2, 'owner')}) as (app, _), TestClient(app) as client:
        headers = {'Authorization': 'Bearer tok', 'Content-Type': 'application/octet-stream'}
        late = ValueError('late failure')
        late.commit_possible = True
        with patch.object(JourneyOps, 'device_import', side_effect=late):
            ans = client.post('/v1/journey/device-import', content=json.dumps(req).encode(), headers=headers)
        assert ans.status_code == 200 and ans.json()['state'] == 'unknown' and ans.json()['action_id'] == 'app-c-1'

        class BusyError(Exception):
            sqlstate = '55P03'
        with patch.object(ops2.store, 'active_in', side_effect=BusyError('lock timeout')):
            busy = ops2.device_import(dict(req, client_action_id='app-busy-1', journey_id=j2.journey_id))
        assert busy.state == 'not_saved' and busy.reason == 'busy'


def test_ops_clear_arrival_departure_flight_hotel_party_pace_and_wish():
    state, ops = _make_ops()
    j = state.add_journey()
    wid = 'w-' + '1' * 32
    class _WishRow:
        def __init__(self, wish_id, text, added_at):
            self.wish_id, self.text, self.place, self.note, self.origin, self.added_at = (
                wish_id, text, None, None, 'user', added_at)
    state.wishes[(state.scope, j.journey_id, wid)] = _WishRow(wid, '颐和园', state.clock)
    seed = ops.apply(dict(
        client_action_id='app-seed-1', journey_id=j.journey_id, trip_id=None, expected_version=0,
        expected_needs_version=0, ops=[
            dict(op='set_fact', field='arrival', value=_arrival()),
            dict(op='set_fact', field='departure', value=_arrival('2027-03-07')),
            dict(op='set_fact', field='party_size', value=dict(state='known', value=4)),
            dict(op='set_fact', field='pace', value=dict(state='known', value='慢')),
            dict(op='fixed_item_upsert', item=_fixed('flight-1', 'transport', 'MU5101')),
            dict(op='fixed_item_upsert', item=_fixed('hotel-1', 'hotel', 'Hutong Inn'))]))
    assert seed.state == 'saved' and seed.needs_version == 1

    cleared = ops.apply(dict(
        client_action_id='app-clear-1', journey_id=j.journey_id, trip_id=None, expected_version=0,
        expected_needs_version=1, ops=[
            dict(op='set_fact', field='arrival', value=_missing_event()),
            dict(op='set_fact', field='departure', value=_missing_event()),
            dict(op='set_fact', field='party_size', value=dict(state='missing')),
            dict(op='set_fact', field='pace', value=dict(state='missing')),
            dict(op='fixed_item_remove', item_id='flight-1'),
            dict(op='fixed_item_remove', item_id='hotel-1'),
            dict(op='wish_remove', wish=wid)]))
    assert cleared.state == 'saved' and cleared.needs_version == 2
    saved_fields = json.loads(bytes(state.needs[('needs-scope-a', j.needs_id)][1]))
    assert saved_fields['arrival'] == _missing_event()
    assert saved_fields['departure'] == _missing_event()
    assert saved_fields['party_size'] == dict(state='missing')
    assert saved_fields['pace'] == dict(state='missing')
    assert saved_fields['fixed_items'] == []
    assert state.wishes[(state.scope, j.journey_id, wid)]._removed is True
    assert '未填' in '\n'.join(cleared.summary)
    assert '去掉' in '\n'.join(cleared.summary)


def test_end_idempotency_and_readonly_history_query_r09_p11():
    """P11 / R09: ending J1 + creating J2 + replaying J1 end never disturbs J2;
    GET /v1/journey/history/{journey_id} reads ended J1 read-only with strict account 404 isolation."""
    state_a, ops_a = _make_ops(scope='trip-scope-a', needs_scope='needs-scope-a')
    j1 = state_a.add_journey(journey_id='j-' + '1' * 32)
    state_b, ops_b = _make_ops(scope='trip-scope-b', needs_scope='needs-scope-b')
    state_b.add_journey(journey_id='j-' + 'b' * 32)
    headers_a = {'Authorization': 'Bearer tok-a', 'Content-Type': 'application/octet-stream'}
    headers_b = {'Authorization': 'Bearer tok-b', 'Content-Type': 'application/octet-stream'}

    with _make_app({'tok-a': (ops_a, 'owner-a'), 'tok-b': (ops_b, 'owner-b')}) as (app, _), TestClient(app) as client:
        # While J1 is still active, history endpoint returns 404 (not ended yet).
        assert client.get(f'/v1/journey/history/{j1.journey_id}', headers=headers_a).status_code == 404
        assert client.get(f'/v1/journey/history/{j1.journey_id}').status_code == 401
        assert client.get(f'/v1/journey/history/{j1.journey_id}',
                          headers={'Authorization': 'Bearer bad'}).status_code == 403
        assert client.get('/v1/journey/history/not-a-journey', headers=headers_a).status_code == 400
        assert client.get(f'/v1/journey/history/{j1.journey_id}?x=1', headers=headers_a).status_code == 400

        # End J1; GET /v1/journey now returns None (active journey absent).
        end_req = dict(client_action_id='app-end-j1', journey_id=j1.journey_id)
        ended = client.post('/v1/journey/end', content=json.dumps(end_req).encode(), headers=headers_a)
        assert ended.status_code == 200 and ended.json()['state'] == 'saved'
        assert client.get('/v1/journey', headers=headers_a).json()['journey'] is None
        assert client.get('/v1/journey/actions?id=app-end-j1', headers=headers_a).json()['state'] == 'saved'

        # Create active J2 on the same account.
        j2 = state_a.add_journey(journey_id='j-' + '2' * 32, state='active')

        # Replay J1's end action (simulating lost receipt retry after J2 started): returns saved, J2 stays active!
        replay = client.post('/v1/journey/end', content=json.dumps(end_req).encode(), headers=headers_a)
        assert replay.status_code == 200 and replay.json()['state'] == 'saved'
        assert state_a.journeys[(state_a.scope, j2.journey_id)].state == 'active'
        # A different action id targeting already-ended J1 is refused without affecting J2.
        other_end = client.post('/v1/journey/end',
                                content=json.dumps(dict(client_action_id='app-end-j1-other',
                                                        journey_id=j1.journey_id)).encode(),
                                headers=headers_a)
        assert other_end.json()['state'] == 'not_saved' and other_end.json()['reason'] == 'journey'
        assert state_a.journeys[(state_a.scope, j2.journey_id)].state == 'active'

        # Read-only historical query returns ended J1 with read_only=True, proposals=[], no side effects.
        hist = client.get(f'/v1/journey/history/{j1.journey_id}', headers=headers_a)
        assert hist.status_code == 200 and hist.headers['cache-control'] == 'no-store'
        body = hist.json()
        assert body['version'] == 'journey.1'
        assert body['journey']['journey_id'] == j1.journey_id
        assert body['journey']['state'] == 'ended'
        assert body['journey']['ended_reason'] == 'user_ended'
        assert body['journey']['ended_at'].endswith('Z')
        assert body['journey']['read_only'] is True
        assert body['proposals'] == []
        # Cross-account isolation: account B gets 404 unknown_journey.
        cross = client.get(f'/v1/journey/history/{j1.journey_id}', headers=headers_b)
        assert cross.status_code == 404 and cross.json() == {'failure': 'unknown_journey'}
        # Active J2 is NOT returned by history endpoint and remains active.
        assert client.get(f'/v1/journey/history/{j2.journey_id}', headers=headers_a).status_code == 404
        assert state_a.journeys[(state_a.scope, j2.journey_id)].state == 'active'
