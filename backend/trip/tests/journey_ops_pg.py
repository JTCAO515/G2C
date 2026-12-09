"""#2644 P4-d (ADR-0014 decisions 3-6): journey operation writes on restricted PG.

scripts/pg_suites.py trip_journey_ops. Fresh restricted PG with the whole migration chain; every write runs as
cj_m1_runtime through the real LocalDatabase connection and the Trip scope transaction. Inspection uses the
cluster owner. Synthetic data only.
"""
import json
import os
from pathlib import Path
import sys
import time

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from cj_agent.draft import trip_scope_for  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, local_confirmation, scope_for  # noqa: E402
from cj_trip.domain import Action, Proposal, packed  # noqa: E402
from cj_trip.journey import JourneyConfirm, JourneyStore  # noqa: E402
from cj_trip.journey_ops import JourneyOps, Refused  # noqa: E402
from cj_trip.postgres import Repository  # noqa: E402

EXAMPLES = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_bytes())['cases']
BASE = EXAMPLES['matched']['content']
KEY = b'synthetic-journey-confirmation-key-0001'
HOTEL = lambda name: dict(place=dict(state='unconfirmed', amap_id=None, name_zh=name, name_en=name,
                                     name_en_source=None, coordinate=None, coordinate_role=None, address=None,
                                     source=None))


def refused(reason, fn):
    try:
        fn()
    except Refused as error:
        assert error.reason == reason, (reason, error.reason, str(error))
        return error
    raise AssertionError(f'Refused({reason}) expected')


def main(config, conninfo):
    owner_db = lambda: psycopg.connect(**config)
    database = LocalDatabase(conninfo)

    def account(name):
        owner = scope_for(ISSUER, name)
        database.provision(owner)
        repo = Repository(lambda: database.connect(owner), trip_scope_for(owner), confirm=JourneyConfirm(local_confirmation),
                          structured=True, calendar=True, rich=True)
        base = int(name[-2:]) * 1000                                  # distinct journey ids per account
        ids = iter(f'j-{n:032x}' for n in range(base, base + 1000))
        store = JourneyStore(repo, new_id=lambda: next(ids))
        return repo, store, JourneyOps(store, key=KEY)

    repo, store, ops = account('m4-synthetic-demo-journeyops01')
    scope = repo.scope
    old_pid = 'p-old' + str(time.time_ns())
    repo.act(Action('a-old', 'accept', old_pid, repo.publish(Proposal(old_pid, 'trip-old', 0, 'needs-manual.2',
                                                                       int(time.time()) + 3600, packed(BASE))), 'ref'))
    journey = store.ensure(adopt_trip_id='trip-old')
    jid, tid = journey.journey_id, journey.trip_id

    def rows(sql, args=()):
        with owner_db() as conn:
            return conn.execute(sql, args).fetchall()

    def doc():
        return json.loads(repo.detail(tid).content)

    # --- App edit: saved through the sole commit point, basis trip-ops-user.1, idempotent by id ------------
    request = dict(client_action_id='app-edit-1', journey_id=jid, trip_id=tid, expected_version=1,
                   ops=[dict(op='remove_item', item='item-3'), dict(op='set_time', item='item-4', start='17:00', end='18:00')])
    result = ops.apply(request)
    assert result.state == 'saved' and result.trip['version'] == 2, result
    assert [e['kind'] for e in result.diff] == ['remove_item', 'set_time'] and result.diff[0]['marks'] == ['user']
    assert 'item-3' not in [i['id'] for i in doc()['items']]
    assert rows('SELECT basis,trip_version FROM cj_trip_ops_basis WHERE scope=%s AND action_id=%s', (scope, 'app-edit-1')) == [
        ('trip-ops-user.1', 2)]
    assert rows('SELECT p.basis_version FROM cj_trip_receipt r JOIN cj_trip_proposal p USING(scope,proposal_id) '
                'WHERE r.scope=%s AND r.action_id=%s', (scope, 'app-edit-1')) == [('trip-ops-user.1',)]
    assert rows("SELECT item_id FROM cj_trip_item_tombstone WHERE scope=%s AND trip_id=%s", (scope, tid)) == [('item-3',)]
    again = ops.apply(request)
    assert (again.state, again.trip, again.diff) == ('saved', result.trip, result.diff), again
    assert ops.apply(dict(request, ops=[dict(op='remove_item', item='item-4')])).reason == 'id_reused'
    assert ops.query('app-edit-1').trip == result.trip and ops.query('app-unknown') is None
    print('PASS App edit commits through _act_in_tx (trip-ops-user.1, tombstone, basis row); same id same result; '
          'other input id_reused; query reconciles')

    # --- refusals leave everything unchanged -----------------------------------------------------------------
    stale = ops.apply(dict(request, client_action_id='app-edit-2', ops=[dict(op='remove_item', item='item-5')]))
    assert (stale.state, stale.reason) == ('not_saved', 'version')
    clash = ops.apply(dict(request, client_action_id='app-edit-3', expected_version=2,
                           ops=[dict(op='set_time', item='item-5', start='12:30', end='13:30')]))
    assert (clash.state, clash.reason, clash.detail['index']) == ('not_saved', 'overlap', 0), clash
    fact = ops.apply(dict(request, client_action_id='app-edit-4', expected_version=2, ops=[dict(op='set_fact', field='party')]))
    assert fact.reason == 'invalid'
    other = ops.apply(dict(request, client_action_id='app-edit-5', journey_id='j-' + 'f' * 32, expected_version=2,
                           ops=[dict(op='remove_item', item='item-5')]))
    assert other.reason == 'journey'
    assert repo.detail(tid).version == 2 and rows('SELECT count(*) FROM cj_trip_ops_basis WHERE scope=%s', (scope,)) == [(1,)]
    print('PASS refusals (version, overlap with op index, fact ops until P4-d2, other journey) write nothing')

    # --- wishes: add (no Trip change), then into a day ----------------------------------------------------------
    wish = ops.apply(dict(client_action_id='app-wish-1', journey_id=jid, trip_id=tid, expected_version=2,
                          ops=[dict(op='wish_add', text='景山公园', note='看日落')]))
    assert wish.state == 'saved' and wish.trip is None and repo.detail(tid).version == 2, wish
    (wish_id,), = rows('SELECT wish_id FROM cj_journey_wish WHERE scope=%s AND removed_at IS NULL', (scope,))
    placed = ops.apply(dict(client_action_id='app-wish-2', journey_id=jid, trip_id=tid, expected_version=2,
                            ops=[dict(op='wish_to_day', wish=wish_id, day=2, after_item='item-8', start='20:00', end='21:00')]))
    assert placed.state == 'saved' and placed.trip['version'] == 3, placed
    assert [e['kind'] for e in placed.diff] == ['add_item', 'wish_to_day']
    assert any(i['text'] == '景山公园' and i.get('note') == '看日落' for i in doc()['items'])
    assert rows('SELECT removed_action_id FROM cj_journey_wish WHERE scope=%s', (scope,)) == [('app-wish-2',)]
    print('PASS wish_add keeps the Trip; wish_to_day adds the item and removes the wish in one commit')

    # --- Lio proposal: handles resolved, nothing committed, idempotent by trip-ops-<run>-<n> --------------------
    before = repo.detail(tid)
    proposed = ops.propose(run_id='run1', n=1, message_scope='m-1',
                           ops=[dict(op='remove_item', item='d2.1'), dict(op='add_item', day=1, after_item='d1.2', text='北海公园', start='15:00', end='16:00')])
    assert proposed.state == 'proposed' and proposed.proposal_ref.startswith('p-'), proposed
    assert proposed.diff[0]['item'] == 'item-5' and proposed.diff[0]['marks'] == ['user']
    assert repo.detail(tid) == before
    assert ops.propose(run_id='run1', n=1, message_scope='m-1', ops=[dict(op='remove_item', item='d2.1'),
                       dict(op='add_item', day=1, after_item='d1.2', text='北海公园', start='15:00', end='16:00')]).proposal_ref == proposed.proposal_ref
    assert ops.propose(run_id='run1', n=1, message_scope='m-1', ops=[dict(op='remove_item', item='d2.2')]).reason == 'id_reused'
    bad = ops.propose(run_id='run1', n=2, message_scope='m-1', ops=[dict(op='remove_item', item='item-5')])
    assert (bad.state, bad.reason) == ('not_saved', 'invalid')            # raw ids are not handles
    print('PASS propose resolves handles, stores pending ops with marked diff, changes no Trip; same id same proposal')

    # --- confirmation and acceptance -------------------------------------------------------------------------
    pref = proposed.proposal_ref
    confirmation = ops.confirmation(jid, pref)
    assert confirmation.confirmation.startswith('jc1.') and [e['op'] for e in confirmation.diff] == [0, 1]
    accept = dict(client_action_id='app-accept-1', journey_id=jid, proposal_ref=pref, op_ids=None,
                  confirmation=confirmation.confirmation)
    forged = confirmation.confirmation[:-1] + ('0' if confirmation.confirmation[-1] != '0' else '1')
    assert ops.accept(dict(accept, client_action_id='app-accept-x', confirmation=forged)).reason == 'confirmation'
    assert ops.accept(dict(accept, client_action_id='app-accept-y', confirmation='tc1.1.2.3')).reason == 'confirmation'
    only_first = ops.confirmation(jid, pref, [0])
    assert ops.accept(dict(accept, client_action_id='app-accept-z', confirmation=only_first.confirmation)).reason == 'confirmation'
    done = ops.accept(accept)
    assert done.state == 'saved' and done.trip['version'] == 4, done
    assert rows('SELECT status,decided_action_id FROM cj_trip_ops_proposal WHERE scope=%s AND proposal_id=%s', (scope, pref)) == [
        ('accepted', 'app-accept-1')]
    assert rows('SELECT basis,proposal_id FROM cj_trip_ops_basis WHERE scope=%s AND action_id=%s', (scope, 'app-accept-1')) == [
        ('trip-ops-confirmed.1', pref)]
    assert ops.accept(accept).trip == done.trip
    assert ops.accept(dict(accept, client_action_id='app-accept-2')).reason == 'already_decided'
    print('PASS jc1 binds proposal, chosen ops and diff (forged, tc1 and other-selection refs refused); accept commits '
          'trip-ops-confirmed.1 and decides the proposal once; same id same result')

    # --- stale: the Trip changed under the confirmed diff -----------------------------------------------------
    p2 = ops.propose(run_id='run2', n=1, message_scope='m-1', ops=[dict(op='set_time', item='d1.1', start='08:00', end='09:00')])
    c2 = ops.confirmation(jid, p2.proposal_ref)
    ops.apply(dict(client_action_id='app-edit-6', journey_id=jid, trip_id=tid, expected_version=4,
                   ops=[dict(op='set_time', item='item-1', start='07:00', end='08:30')]))
    s2 = ops.accept(dict(client_action_id='app-accept-3', journey_id=jid, proposal_ref=p2.proposal_ref, op_ids=None,
                         confirmation=c2.confirmation))
    assert (s2.state, s2.reason) == ('not_saved', 'stale'), s2
    fresh = ops.confirmation(jid, p2.proposal_ref)                       # re-fetch: the new diff to show
    assert fresh.diff != c2.diff and fresh.diff[0]['before']['time'] == '07:00-08:30', fresh.diff
    p2b = ops.propose(run_id='run2', n=2, message_scope='m-1', ops=[dict(op='remove_item', item='d2.1')])
    ops.apply(dict(client_action_id='app-edit-7', journey_id=jid, trip_id=tid, expected_version=5,
                   ops=[dict(op='remove_item', item=p2b.diff[0]['item'])]))
    refused('stale', lambda: ops.confirmation(jid, p2b.proposal_ref))     # the item is gone: wait for Lio
    declined = ops.decline(dict(client_action_id='app-decline-1', journey_id=jid, proposal_ref=p2.proposal_ref))
    assert declined.state == 'saved' and ops.decline(dict(client_action_id='app-decline-1', journey_id=jid,
                                                          proposal_ref=p2.proposal_ref)).state == 'saved'
    assert rows('SELECT status FROM cj_trip_ops_proposal WHERE scope=%s AND proposal_id=%s', (scope, p2.proposal_ref)) == [('declined',)]
    print('PASS a changed Trip gives stale at accept and at confirmation; decline is recorded once, idempotent by id')

    # --- a subset of independent ops ---------------------------------------------------------------------------
    p3 = ops.propose(run_id='run3', n=1, message_scope='m-1', ops=[dict(op='add_item', day=2, text='簋街'),
                     dict(op='wish_add', text='南锣鼓巷')])
    assert p3.state == 'proposed'
    c3 = ops.confirmation(jid, p3.proposal_ref, [1])
    assert [e['kind'] for e in c3.diff] == ['wish_add']
    s3 = ops.accept(dict(client_action_id='app-accept-4', journey_id=jid, proposal_ref=p3.proposal_ref, op_ids=[1],
                         confirmation=c3.confirmation))
    assert s3.state == 'saved' and s3.trip is None and repo.detail(tid).version == 6
    print('PASS a subset of ops is confirmed and accepted alone (wish only, no Trip version)')

    # --- create_trip for a journey without a Trip -----------------------------------------------------------
    repo2, store2, ops2 = account('m4-synthetic-demo-journeyops02')
    j2 = store2.ensure()
    assert j2.trip_id is None
    create = dict(op='create_trip', title='北京两日', days=[dict(theme='故宫', area='东城'), dict(theme='长城', area='延庆')],
                  items=[dict(day=1, text='故宫', start='09:00', end='12:00'), dict(day=2, text='八达岭长城')],
                  lodging=dict(area='东城', recommendations=[HOTEL('酒店甲'), HOTEL('酒店乙')]))
    p4 = ops2.propose(run_id='run4', n=1, message_scope='m-2', ops=[create])
    assert p4.state == 'proposed' and [e['kind'] for e in p4.diff] == ['add_item', 'add_item'], p4
    c4 = ops2.confirmation(j2.journey_id, p4.proposal_ref)
    s4 = ops2.accept(dict(client_action_id='app-accept-5', journey_id=j2.journey_id, proposal_ref=p4.proposal_ref,
                          op_ids=None, confirmation=c4.confirmation))
    assert s4.state == 'saved' and s4.trip['version'] == 1 and s4.trip['trip_id'].startswith('trip-j-'), s4
    with repo2.transaction() as cur:
        assert store2.active_in(cur).trip_id == s4.trip['trip_id']
    created = json.loads(repo2.detail(s4.trip['trip_id']).content)
    assert created['content_version'] == 'structured.4' and len(created['lodging']['recommendations']) == 2
    print('PASS create_trip proposal builds a structured.4 Trip with lodging and links it to the journey on accept')

    # --- the other account cannot see or accept the first account's proposal --------------------------------
    p5 = ops.propose(run_id='run5', n=1, message_scope='m-1', ops=[dict(op='rename_trip', title='北京之行')])
    refused('journey', lambda: ops2.confirmation(jid, p5.proposal_ref))
    refused('unknown_proposal', lambda: ops2.confirmation(j2.journey_id, p5.proposal_ref))
    print('PASS proposals are scoped to their account and journey')

    # --- an ended journey: proposals cannot be accepted -------------------------------------------------------
    c5 = ops.confirmation(jid, p5.proposal_ref)
    store.end(jid, 'user_ended', 'app-end-1')
    s5 = ops.accept(dict(client_action_id='app-accept-6', journey_id=jid, proposal_ref=p5.proposal_ref, op_ids=None,
                         confirmation=c5.confirmation))
    assert s5.reason == 'journey', s5
    print('PASS an ended journey refuses acceptance')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
