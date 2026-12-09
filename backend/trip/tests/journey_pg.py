"""#2644 P4-c (ADR-0014): migration 0068 journey tables and the journey store on restricted PG.

scripts/pg_suites.py trip_journey. Fresh restricted PG with the whole migration chain. Journey SQL runs as
cj_m1_runtime through the real LocalDatabase connection and the Trip scope transaction; only clock forgery
and inspection use the cluster owner. Synthetic data only.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
from cj_agent.draft import trip_scope_for  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, local_confirmation, scope_for  # noqa: E402
from cj_trip.domain import Action, Conflict, Denied, Proposal, packed  # noqa: E402
from cj_trip.journey import (ADOPT_BASIS, JourneyConfirm, JourneyStore, handles, prompt_lines,  # noqa: E402
                             trip_id_for)
from cj_trip.postgres import Repository  # noqa: E402

EXAMPLES = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_bytes())['cases']
BASE = EXAMPLES['matched']['content']
USER_EDIT = 'needs-manual.2'


def sqlstate(expected, fn):
    try:
        fn()
    except psycopg.Error as error:
        assert error.sqlstate == expected, (expected, error.sqlstate, str(error)[:300])
        return str(error)
    raise AssertionError('statement was allowed: ' + expected)


def refused(kind, fn):
    try:
        fn()
    except kind:
        return
    raise AssertionError(f'{kind.__name__} expected')


def main(config, conninfo):
    owner_db = lambda: psycopg.connect(**config)
    database = LocalDatabase(conninfo)
    owner = scope_for(ISSUER, 'm4-synthetic-demo-journey0001')
    database.provision(owner)
    scope = trip_scope_for(owner)
    confirm = JourneyConfirm(local_confirmation)
    repo = Repository(lambda: database.connect(owner), scope, confirm=confirm, structured=True, calendar=True, rich=True)
    ids = iter(f'j-{n:032x}' for n in range(1, 1000))
    store = JourneyStore(repo, new_id=lambda: next(ids))

    def in_tx(statement, args=()):
        with repo.transaction() as cur:
            cur.execute(statement, args)

    def commit(trip_id, content, basis=USER_EDIT, action_id=None):
        current = repo.detail(trip_id)
        pid = 'p-' + (action_id or trip_id + str(time.time_ns()))
        proposal = Proposal(pid, trip_id, current.version if current else 0, basis, int(time.time()) + 3600,
                            packed(content))
        return repo.act(Action(action_id or 'a-' + pid, 'accept', pid, repo.publish(proposal), 'ref'))

    # --- the store needs the journey confirmation adapter and a structured.4 consumer ----------------
    refused(ValueError, lambda: JourneyStore(Repository(lambda: database.connect(owner), scope,
                                                        confirm=local_confirmation, structured=True, calendar=True,
                                                        rich=True)))
    print('PASS store requires JourneyConfirm')

    # --- adoption copies: the old Trip and its bytes are untouched -----------------------------------
    old = commit('trip-old', BASE)
    old_bytes = repo.detail('trip-old').content
    with repo.transaction() as cur:
        assert store._can_adopt(cur, 'trip-missing') is False         # ensure would start a plain journey
    journey = store.ensure(adopt_trip_id='trip-old')
    assert (journey.state, journey.origin, journey.adopted_trip_id, journey.adopted_trip_version) == (
        'active', 'adopted', 'trip-old', old.committed_version)
    assert journey.trip_id == trip_id_for(journey.journey_id) and journey.needs_id == 'journey-' + journey.journey_id
    copy = repo.detail(journey.trip_id)
    assert copy.version == 1 and copy.content == old_bytes
    assert repo.detail('trip-old').content == old_bytes and repo.detail('trip-old').version == old.committed_version
    with owner_db() as conn:
        basis = conn.execute('SELECT p.basis_version FROM cj_trip_receipt r JOIN cj_trip_proposal p USING(scope,proposal_id) '
                             'WHERE r.scope=%s AND r.trip_id=%s', (scope, journey.trip_id)).fetchall()
        origins = set(r[0] for r in conn.execute('SELECT origin FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s',
                                                (scope, journey.trip_id)).fetchall())
    assert basis == [(ADOPT_BASIS,)] and origins == {'user'}
    again = store.ensure(adopt_trip_id='trip-old')
    assert again.journey_id == journey.journey_id and again.last_active_at >= journey.last_active_at
    print('PASS adoption copies the current bytes as version 1 (journey-adopt.1, origins user); old Trip unchanged; '
          'ensure returns the active journey')

    # --- the adoption basis is accepted only for a copy registered in the same transaction ------------
    forged = Proposal('p-forged', 'trip-forged', 0, ADOPT_BASIS, int(time.time()) + 3600, old_bytes)
    refused(Denied, lambda: repo.act(Action('a-forged', 'accept', 'p-forged', repo.publish(forged), 'ref')))
    for basis in ('trip-ops-user.1', 'trip-ops-confirmed.1'):
        p = Proposal('p-' + basis, 'trip-forged', 0, basis, int(time.time()) + 3600, old_bytes)
        refused(Denied, lambda: repo.act(Action('a-' + basis, 'accept', p.proposal_id, repo.publish(p), 'ref')))
    assert repo.detail('trip-forged') is None
    print('PASS journey bases refused without in-transaction evidence (adopt copy) or until P4-d (ops)')

    # --- one active journey per scope; identity, Trip link and state rules -----------------------------
    sqlstate('23505', lambda: in_tx('INSERT INTO cj_journey(scope,journey_id,state,origin) VALUES(%s,%s,%s,%s)',
                                    (scope, 'j-' + 'f' * 32, 'active', 'auto')))
    jid = journey.journey_id
    for statement in ("UPDATE cj_journey SET origin='user' WHERE journey_id=%s",
                      "UPDATE cj_journey SET created_at=created_at-interval '1 day' WHERE journey_id=%s",
                      "UPDATE cj_journey SET adopted_trip_version=adopted_trip_version+1 WHERE journey_id=%s",
                      "UPDATE cj_journey SET trip_id=NULL WHERE journey_id=%s"):
        sqlstate('42501', lambda: in_tx(statement, (jid,)))
    sqlstate('42501', lambda: in_tx("UPDATE cj_journey SET state='ended',ended_reason='user_ended' WHERE journey_id=%s", (jid,)))
    before = store.ensure().last_active_at
    in_tx("UPDATE cj_journey SET last_active_at='2000-01-01' WHERE journey_id=%s", (jid,))
    assert store.ensure().last_active_at >= before   # the database keeps the later time
    print('PASS one active journey; identity, adoption source and Trip link fixed; user end needs its action; '
          'last activity never goes back')

    # --- device import consent: once, database time ------------------------------------------------------
    consented = store.record_device_import(jid, 'app-import-1')
    assert consented.device_import_action_id == 'app-import-1' and consented.device_import_at is not None
    assert store.record_device_import(jid, 'app-import-1') == consented
    refused(Conflict, lambda: store.record_device_import(jid, 'app-import-2'))
    sqlstate('42501', lambda: in_tx("UPDATE cj_journey SET device_import_at='2000-01-01' WHERE journey_id=%s", (jid,)))
    print('PASS device import consent recorded once with the database clock')

    # --- wishes ---------------------------------------------------------------------------------------------
    place = packed(dict(state='unconfirmed', name_zh='颐和园'))
    in_tx('INSERT INTO cj_journey_wish(scope,journey_id,wish_id,text,place,origin,added_action_id,added_at) '
          "VALUES(%s,%s,%s,%s,%s,%s,%s,'2000-01-01')", (scope, jid, 'w-' + '1' * 32, '颐和园', place, 'user', 'app-w1'))
    in_tx('INSERT INTO cj_journey_wish(scope,journey_id,wish_id,text,origin,added_action_id) VALUES(%s,%s,%s,%s,%s,%s)',
          (scope, jid, 'w-' + '2' * 32, '景山公园', 'lio', 'app-w2'))
    sqlstate('42501', lambda: in_tx("UPDATE cj_journey_wish SET text='x' WHERE wish_id=%s", ('w-' + '1' * 32,)))
    sqlstate('42501', lambda: in_tx("UPDATE cj_journey_wish SET removed_at=now() WHERE wish_id=%s", ('w-' + '1' * 32,)))
    in_tx("UPDATE cj_journey_wish SET removed_action_id='app-w3' WHERE wish_id=%s", ('w-' + '2' * 32,))
    sqlstate('42501', lambda: in_tx("UPDATE cj_journey_wish SET removed_action_id='app-w4' WHERE wish_id=%s",
                                    ('w-' + '2' * 32,)))
    with owner_db() as conn:
        assert conn.execute("SELECT added_at>now()-interval '1 hour' FROM cj_journey_wish WHERE wish_id=%s",
                            ('w-' + '1' * 32,)).fetchone() == (True,)
    print('PASS wishes: database time, removed once, content fixed')

    # --- proposals ---------------------------------------------------------------------------------------------
    trip_now = repo.detail(journey.trip_id)
    def propose(pid, lio_action):
        in_tx('INSERT INTO cj_trip_ops_proposal(scope,proposal_id,journey_id,trip_id,base_version,base_sha256,ops,'
              'ops_sha256,diff,message_scope,run_id,lio_action_id,status,expires_at,base_needs_version) VALUES(%s,%s,%s,'
              "%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending','2999-01-01',0)",
              (scope, pid, jid, journey.trip_id, trip_now.version, sha256(trip_now.content).hexdigest(), b'[]',
               sha256(b'[]').hexdigest(), b'[]', 'n-message', 'run-1', lio_action))
    p1, p2 = 'p-' + 'a' * 32, 'p-' + 'b' * 32
    propose(p1, 'trip-ops-run-1-1')
    propose(p2, 'trip-ops-run-1-2')
    sqlstate('23505', lambda: propose('p-' + 'c' * 32, 'trip-ops-run-1-1'))
    sqlstate('42501', lambda: in_tx('INSERT INTO cj_trip_ops_proposal(scope,proposal_id,journey_id,trip_id,base_version,'
                                    'base_sha256,ops,ops_sha256,diff,message_scope,run_id,lio_action_id,status,base_needs_version) '
                                    "VALUES(%s,%s,%s,NULL,0,NULL,'[]',%s,'[]','n','r','x','pending',0)",
                                    (scope, 'p-' + 'd' * 32, jid, sha256(b'[]').hexdigest())))  # not the journey's Trip
    with owner_db() as conn:
        assert conn.execute("SELECT expires_at-created_at=interval '30 minutes' FROM cj_trip_ops_proposal WHERE proposal_id=%s",
                            (p1,)).fetchone() == (True,)
    snapshot = store.read_snapshot()
    assert [p.proposal_id for p in snapshot.proposals] == [p1, p2]
    sqlstate('23514', lambda: in_tx("UPDATE cj_trip_ops_proposal SET status='accepted' WHERE proposal_id=%s", (p1,)))
    in_tx("UPDATE cj_trip_ops_proposal SET status='declined',decided_action_id='app-d1' WHERE proposal_id=%s", (p1,))
    sqlstate('42501', lambda: in_tx("UPDATE cj_trip_ops_proposal SET status='expired',decided_action_id=NULL WHERE proposal_id=%s", (p1,)))
    with owner_db() as conn:
        conn.execute('SET session_replication_role=replica')   # test-only forgery of the expiry
        conn.execute("UPDATE cj_trip_ops_proposal SET expires_at=clock_timestamp()-interval '1 second' WHERE proposal_id=%s", (p2,))
    sqlstate('42501', lambda: in_tx("UPDATE cj_trip_ops_proposal SET status='accepted',decided_action_id='app-a2' "
                                    'WHERE proposal_id=%s', (p2,)))
    assert store.read_snapshot().proposals == ()
    print('PASS proposals: pending for the journey Trip, 30 minutes by the clock, decided once, not accepted after expiry')

    # --- operations basis: own receipt and current version, confirmed only for the proposal it accepted --------
    receipt_action = 'app-ops-1'
    commit(journey.trip_id, BASE, action_id=receipt_action)
    v2 = repo.detail(journey.trip_id)
    def basis(action_id, version, kind='trip-ops-user.1', proposal=None, trip=journey.trip_id):
        in_tx('INSERT INTO cj_trip_ops_basis(scope,action_id,journey_id,basis,proposal_id,trip_id,trip_version,'
              'request_sha256,ops,ops_sha256,diff) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
              (scope, action_id, jid, kind, proposal, trip, version, '0' * 64, b'[]', '0' * 64, b'[]'))
    sqlstate('42501', lambda: basis('app-unknown', v2.version))                     # no receipt for that action
    sqlstate('42501', lambda: basis(receipt_action, v2.version - 1))                # not the current version
    sqlstate('23514', lambda: basis(receipt_action, v2.version, 'trip-ops-confirmed.1'))
    sqlstate('42501', lambda: basis(receipt_action, v2.version, 'trip-ops-confirmed.1', p1))  # declined, other action
    basis(receipt_action, v2.version)
    basis('app-wish-only', None, trip=None)                                          # wish/fact-only action
    sqlstate('42501', lambda: in_tx("UPDATE cj_trip_ops_basis SET diff='[1]' WHERE action_id=%s", (receipt_action,)))
    with owner_db() as conn:
        assert conn.execute("SELECT count(*) FROM cj_trip_ops_basis WHERE scope=%s AND committed_at>now()-interval '1 hour'",
                            (scope,)).fetchone() == (2,)
    print('PASS operations basis: own accepted receipt on the current version, wish-only actions recorded, '
          'confirmed needs its accepted proposal, append-only, database time')

    # --- snapshot and prompt text -------------------------------------------------------------------------------
    snapshot = store.read_snapshot()
    assert snapshot.trip.version == v2.version and set(snapshot.origins) == {i['id'] for i in snapshot.document['items']}
    assert [w.text for w in snapshot.wishes] == ['颐和园'] and snapshot.wishes[0].place == dict(state='unconfirmed', name_zh='颐和园')
    names = handles(snapshot)
    assert set(names.values()) == {i['id'] for i in snapshot.document['items']} | {'w-' + '1' * 32}
    lines = prompt_lines(snapshot)
    assert lines == prompt_lines(store.read_snapshot()) and '- w1 颐和园' in lines[0]
    text = '\n'.join(lines[0] + lines[1])
    assert not any(item_id in text for item_id in names.values()) and jid not in text
    print('PASS snapshot (origins cover every item, present wishes) and byte-stable prompt text without internal ids')

    # --- RLS, no delete, no truncate --------------------------------------------------------------------------------
    other_owner = scope_for(ISSUER, 'm4-synthetic-demo-journey0002')
    database.provision(other_owner)
    other = Repository(lambda: database.connect(other_owner), trip_scope_for(other_owner), confirm=JourneyConfirm(),
                       structured=True, calendar=True, rich=True)
    other_store = JourneyStore(other, new_id=lambda: next(ids))
    assert other_store.read_snapshot() is None
    with other.transaction() as cur:
        assert other_store._can_adopt(cur, 'trip-old') is False      # another scope's Trip
    with other.transaction() as cur:
        for table in ('cj_journey', 'cj_journey_wish', 'cj_trip_ops_proposal', 'cj_trip_ops_basis'):
            cur.execute(f'SELECT count(*) FROM {table}')
            assert cur.fetchone() == (0,), table
    for table in ('cj_journey', 'cj_journey_wish', 'cj_trip_ops_proposal', 'cj_trip_ops_basis'):
        sqlstate('42501', lambda: in_tx(f'DELETE FROM {table}'))
        sqlstate('42501', lambda: in_tx(f'TRUNCATE {table} CASCADE'))
    with owner_db() as conn:
        sqlstate('42501', lambda: conn.execute('TRUNCATE cj_journey CASCADE'))
    print('PASS RLS by Trip scope; runtime cannot delete; truncate refused for every role')

    # --- end, start a new one, ended journeys are read-only ----------------------------------------------------------
    refused(ValueError, lambda: store.end(jid, 'withdrawn', 'app-end-0'))
    p3 = 'p-' + 'e' * 32
    propose(p3, 'trip-ops-run-1-3')                                    # still pending when the journey ends
    fresh = store.start_new('app-new-1')
    assert fresh.journey_id != jid and fresh.origin == 'user' and fresh.trip_id is None
    assert fresh.created_action_id == 'app-new-1'
    assert store.start_new('app-new-1') == fresh                       # the same action again: no second journey
    sqlstate('42501', lambda: in_tx("UPDATE cj_trip_ops_proposal SET status='accepted',decided_action_id='app-a3' "
                                    'WHERE proposal_id=%s', (p3,)))   # its journey ended
    sqlstate('42501', lambda: in_tx('UPDATE cj_journey SET created_action_id=%s WHERE journey_id=%s', ('app-x', fresh.journey_id)))
    with owner_db() as conn:
        ended = conn.execute('SELECT state,ended_reason,ended_action_id,ended_at IS NOT NULL FROM cj_journey WHERE journey_id=%s',
                             (jid,)).fetchone()
    assert ended == ('ended', 'new_journey', 'app-new-1', True)
    sqlstate('42501', lambda: in_tx("UPDATE cj_journey SET last_active_at=now() WHERE journey_id=%s", (jid,)))
    sqlstate('42501', lambda: in_tx('INSERT INTO cj_journey_wish(scope,journey_id,wish_id,text,origin,added_action_id) '
                                    'VALUES(%s,%s,%s,%s,%s,%s)', (scope, jid, 'w-' + '3' * 32, 'x', 'user', 'app-w5')))
    sqlstate('23514', lambda: in_tx('UPDATE cj_journey SET trip_id=%s WHERE journey_id=%s', ('trip-old', fresh.journey_id)))
    done = store.end(fresh.journey_id, 'user_ended', 'app-end-1')
    assert store.end(fresh.journey_id, 'user_ended', 'app-end-1') == done
    refused(Conflict, lambda: store.end(fresh.journey_id, 'user_ended', 'app-end-2'))
    assert store.read_snapshot() is None and prompt_lines(None) == (('还没有进行中的出行。',), ())
    plain = store.ensure()
    assert plain.origin == 'auto' and plain.trip_id is None and store.read_snapshot().trip is None
    # The old Trip is adopted once: a later journey does not copy it again; the old chain keeps its Trip.
    plain_again = store.end(plain.journey_id, 'user_ended', 'app-end-3')
    assert plain_again.state == 'ended'
    once = store.ensure(adopt_trip_id='trip-old')
    assert once.origin == 'auto' and once.trip_id is None and once.adopted_trip_id is None
    current_old = repo.detail('trip-old').version
    sqlstate('23505', lambda: in_tx('INSERT INTO cj_journey(scope,journey_id,state,origin,adopted_trip_id,adopted_trip_version) '
                                    "VALUES(%s,%s,'active','adopted','trip-old',%s)", (scope, 'j-' + 'e' * 32, current_old)))
    in_tx('UPDATE cj_journey SET state=%s,ended_reason=%s,ended_action_id=%s WHERE journey_id=%s',
          ('ended', 'user_ended', 'app-end-4', once.journey_id))
    if current_old > 1:
        sqlstate('42501', lambda: in_tx('INSERT INTO cj_journey(scope,journey_id,state,origin,adopted_trip_id,adopted_trip_version) '
                                        "VALUES(%s,%s,'active','adopted','trip-old',1)", (scope, 'j-' + 'd' * 32)))
    sqlstate('23514', lambda: in_tx('INSERT INTO cj_journey(scope,journey_id,state,origin,adopted_trip_id,adopted_trip_version) '
                                    "VALUES(%s,%s,'active','adopted',%s,%s)",
                                    (scope, 'j-' + 'd' * 32, journey.trip_id, repo.detail(journey.trip_id).version)))
    in_tx('INSERT INTO cj_journey(scope,journey_id,state,origin) VALUES(%s,%s,%s,%s)', (scope, 'j-' + 'c' * 32, 'active', 'auto'))
    sqlstate('23505', lambda: in_tx('UPDATE cj_journey SET state=%s,ended_reason=%s,ended_action_id=%s WHERE journey_id=%s',
                                    ('ended', 'user_ended', 'app-end-4', 'j-' + 'c' * 32)))   # an end action ends one journey
    old_after = commit('trip-old', BASE, action_id='old-chain-write')      # old chain still writes its Trip
    assert old_after.committed_version == old.committed_version + 1 and repo.detail('trip-old').version == old_after.committed_version
    assert repo.detail(journey.trip_id).version == v2.version          # the copy is unaffected
    listed = [t.trip_id for t in repo.list_trips(limit=100)]
    assert 'trip-old' in listed and journey.trip_id not in listed      # the legacy list shows the old Trip only
    print('PASS adoption happens once (unique key; asking again gives a plain journey, no second copy); after the '
          'copy was edited the old chain still reads and writes the old Trip; the legacy list omits journey Trips')
    print('PASS end and start new (reason and action kept, database time); ended journeys read-only; '
          'end and start_new idempotent by action id; no acceptance after the journey ended; adoption names the '
          'current version and never a journey Trip; a plain journey has no Trip')

    # --- structured.1/.2 Trips are not adopted ------------------------------------------------------------------------
    from test_structured import document as structured1
    third = Repository(lambda: database.connect(other_owner), trip_scope_for(other_owner),
                       confirm=JourneyConfirm(local_confirmation), structured=True, calendar=True, rich=True)
    legacy = Proposal('p-legacy1', 'trip-legacy1', 0, USER_EDIT, int(time.time()) + 3600, packed(structured1()))
    third.act(Action('a-legacy1', 'accept', 'p-legacy1', third.publish(legacy), 'ref'))
    plain3 = JourneyStore(third, new_id=lambda: next(ids)).ensure(adopt_trip_id='trip-legacy1')
    assert plain3.origin == 'auto' and plain3.trip_id is None and plain3.adopted_trip_id is None
    assert [t.trip_id for t in third.list_trips(limit=100)] == ['trip-legacy1']   # no copy written
    print('PASS a structured.1 Trip is not adopted: a plain journey, no copy written')

    # --- down refused while rows exist ----------------------------------------------------------------------------------
    with owner_db() as conn:
        conn.autocommit = True
        try:
            migrate.down(conn, migrate.load(), 67)
        except psycopg.Error as error:
            assert 'journey down refused: retained private data' in str(error)
        else:
            raise AssertionError('0068 down ran with journey rows present')
        assert conn.execute("SELECT to_regclass('public.cj_journey')").fetchone()[0] is not None
    print('PASS 0068 down refused while journey rows exist')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
