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
from cj_trip.journey_ops import FACT_OPS, LIO_OPS, JourneyOps, Refused  # noqa: E402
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

    def account(name):  # verify_place: synthetic places count as verified
        owner = scope_for(ISSUER, name)
        database.provision(owner)
        repo = Repository(lambda: database.connect(owner), trip_scope_for(owner), confirm=JourneyConfirm(local_confirmation),
                          structured=True, calendar=True, rich=True)
        base = int(name[-2:]) * 1000                                  # distinct journey ids per account
        ids = iter(f'j-{n:032x}' for n in range(base, base + 1000))
        store = JourneyStore(repo, new_id=lambda: next(ids))
        return repo, store, JourneyOps(store, key=KEY, verify_place=lambda place: True)

    repo, store, ops = account('m4-synthetic-demo-journeyops01')
    scope = repo.scope
    old_pid = 'p-old' + str(time.time_ns())
    repo.act(Action('a-old', 'accept', old_pid, repo.publish(Proposal(old_pid, 'trip-old', 0, 'needs-manual.2',
                                                                       int(time.time()) + 3600, packed(BASE))), 'ref'))
    journey = store.ensure(adopt_trip_id='trip-old')
    jid, tid = journey.journey_id, journey.trip_id
    # #2831 review: the read names the adopted Trip, so the App does not list the phone's copy of it as well.
    assert ops.view()['journey']['adopted_from'] == dict(trip_id='trip-old', version=1), ops.view()['journey']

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

    # ======================================================================= P4-d2
    repo3, store3, ops3 = account('m4-synthetic-demo-journeyops03')
    scope3 = repo3.scope
    pid3 = 'p-old3' + str(time.time_ns())
    repo3.act(Action('a-old3', 'accept', pid3, repo3.publish(Proposal(pid3, 'trip-old', 0, 'needs-manual.2',
                                                                    int(time.time()) + 3600, packed(BASE))), 'ref'))
    j3 = store3.ensure(adopt_trip_id='trip-old')
    jid3, tid3 = j3.journey_id, j3.trip_id

    def db_now():
        with owner_db() as conn:
            return conn.execute('SELECT clock_timestamp()').fetchone()[0]

    def edit(action_id, version, op_list):
        result = ops3.apply(dict(client_action_id=action_id, journey_id=jid3, trip_id=tid3, expected_version=version,
                                 ops=op_list))
        assert result.state == 'saved', result
        return result

    def accept3(action_id, proposal_ref, confirmation, op_ids=None, journey_id=None, through=None):
        return (through or ops3).accept(dict(client_action_id=action_id, journey_id=journey_id or jid3,
                                             proposal_ref=proposal_ref, op_ids=op_ids, confirmation=confirmation))

    # --- tombstone and user marks; origin user after acceptance --------------------------------------------
    removed_place = next(i['place'] for i in BASE['items'] if i['id'] == 'item-1')
    edit('app-d2-1', 1, [dict(op='remove_item', item='item-1')])
    back = ops3.propose(run_id='d2', n=1, message_scope='m-3', ops=[
        dict(op='add_item', day=1, after_item='d1.1', text='回来的点', place=removed_place, start='13:30', end='13:45'),
        dict(op='remove_item', item='d2.1')])
    assert back.state == 'proposed', back
    assert back.diff[0]['marks'] == ['tombstone'] and back.diff[1]['marks'] == ['user'], back.diff
    print('PASS marks: a removed place coming back is tombstone, a traveler point is user')

    # --- same diff on a changed version is accepted; new item ids do not depend on unrelated edits ----------
    c_back = ops3.confirmation(jid3, back.proposal_ref)
    edit('app-d2-2', 2, [dict(op='rename_trip', title='改过名字')])
    done = accept3('app-d2-3', back.proposal_ref, c_back.confirmation)
    assert done.state == 'saved' and done.trip['version'] == 4, done
    new_id = done.diff[0]['item']
    assert rows('SELECT origin FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s AND trip_version=4 AND item_id=%s',
                (scope3, tid3, new_id)) == [('user',)]
    print('PASS an unrelated edit after confirmation keeps the diff (stable new ids); accepted items are origin user')

    # --- jc1: expired, other key, other account, tc1-shaped --------------------------------------------------
    p_k = ops3.propose(run_id='d2', n=2, message_scope='m-3', ops=[dict(op='rename_trip', title='北京')])
    other_key = JourneyOps(store3, key=b'another-synthetic-confirmation-key-0002')
    c_other = other_key.confirmation(jid3, p_k.proposal_ref)
    assert accept3('app-d2-4', p_k.proposal_ref, c_other.confirmation).reason == 'confirmation'
    c_k = ops3.confirmation(jid3, p_k.proposal_ref)
    assert accept3('app-d2-5', p_k.proposal_ref, 'tc1' + c_k.confirmation[3:]).reason == 'confirmation'
    short = JourneyOps(store3, key=KEY, lifetime_seconds=1)
    c_short = short.confirmation(jid3, p_k.proposal_ref)
    time.sleep(1.5)
    assert accept3('app-d2-6', p_k.proposal_ref, c_short.confirmation).reason == 'confirmation'
    repo4, store4, ops4 = account('m4-synthetic-demo-journeyops04')
    j4 = store4.ensure()
    stolen = accept3('app-d2-7', p_k.proposal_ref, c_k.confirmation, journey_id=j4.journey_id, through=ops4)
    assert stolen.reason == 'unknown_proposal', stolen
    assert accept3('app-d2-8', p_k.proposal_ref, c_k.confirmation).state == 'saved'
    print('PASS jc1 refused with another key, as tc1, after expiry, and from another account')

    # --- accepting one op alone stores the wish under the id shown in the proposal ------------------------
    p_w = ops3.propose(run_id='d2', n=3, message_scope='m-3', ops=[dict(op='wish_add', text='甲'), dict(op='wish_add', text='乙')])
    c_w = ops3.confirmation(jid3, p_w.proposal_ref, [1])
    assert accept3('app-d2-9', p_w.proposal_ref, c_w.confirmation, op_ids=[1]).state == 'saved'
    assert rows('SELECT wish_id,text FROM cj_journey_wish WHERE scope=%s', (scope3,)) == [(p_w.diff[1]['item'], '乙')]
    print('PASS a partial acceptance keeps the proposal wish id')

    # --- Lio retry after the traveler changed the Trip returns the stored proposal --------------------------
    p_r = ops3.propose(run_id='d2', n=4, message_scope='m-3', ops=[dict(op='remove_item', item='d2.2')])
    version = repo3.detail(tid3).version
    edit('app-d2-10', version, [dict(op='remove_item', item=p_r.diff[0]['item'])])
    again = ops3.propose(run_id='d2', n=4, message_scope='m-3', ops=[dict(op='remove_item', item='d2.2')])
    assert (again.state, again.proposal_ref) == ('proposed', p_r.proposal_ref), again
    print('PASS a retried proposal is matched on its own snapshot, not the changed Trip')

    # --- snapshot as_of, changes_since and handles_as_of -----------------------------------------------------
    t0 = db_now()
    shown = store3.read_snapshot(as_of=t0)
    current_version = repo3.detail(tid3).version
    assert shown.trip.version == current_version
    from cj_trip.journey import handles
    names = handles(shown)
    victim = names['d2.1']
    edit('app-d2-11', current_version, [dict(op='remove_item', item=victim)])
    assert store3.read_snapshot(as_of=t0).trip.version == current_version
    assert store3.read_snapshot().trip.version == current_version + 1
    gone = ops3.propose(run_id='d2', n=5, message_scope='m-3', handles_as_of=t0, ops=[dict(op='remove_item', item='d2.1')])
    assert (gone.state, gone.reason) == ('not_saved', 'stale'), gone
    kept = ops3.propose(run_id='d2', n=6, message_scope='m-3', handles_as_of=t0, ops=[dict(op='remove_item', item='d2.2')])
    assert kept.state == 'proposed' and kept.diff[0]['item'] == names['d2.2'], kept
    lines = store3.changes_since(t0)
    assert len(lines) == 2 and lines[0].startswith('你在 App 里改了：删除') and lines[1].startswith('Lio 提议修改'), lines
    assert not any('item-' in line or 'op-' in line for line in lines)
    assert store3.read_snapshot(as_of=j3.created_at.replace(year=2000)) is None
    print('PASS read_snapshot(as_of) gives the version then; changes_since lists what came after; handles_as_of '
          'numbers handles on the shown snapshot and refuses a gone item as stale')

    # --- undo ----------------------------------------------------------------------------------------------
    def undo(action_id):
        detail = repo3.detail(tid3)
        from hashlib import sha256
        return ops3.undo(dict(client_action_id=action_id, journey_id=jid3, trip_id=tid3, expected_version=detail.version,
                              content_sha256=sha256(detail.content).hexdigest())), detail
    before_edit = repo3.detail(tid3)
    edit('app-d2-12', before_edit.version, [dict(op='set_time', item=names['d2.2'], start='20:00', end='21:00')])
    undone, latest = undo('app-d2-13')
    assert undone.state == 'saved' and undone.trip['version'] == latest.version + 1, undone
    assert repo3.detail(tid3).content == before_edit.content
    assert rows("SELECT count(*) FROM cj_trip_item_tombstone WHERE scope=%s AND trip_id=%s AND trip_version=%s",
                (scope3, tid3, undone.trip['version'])) == [(0,)]
    from hashlib import sha256
    same = ops3.undo(dict(client_action_id='app-d2-13', journey_id=jid3, trip_id=tid3, expected_version=latest.version,
                          content_sha256=sha256(latest.content).hexdigest()))
    assert same.trip == undone.trip, same
    assert ops3.undo(dict(client_action_id='app-d2-13', journey_id=jid3, trip_id=tid3, expected_version=latest.version - 1,
                          content_sha256='0' * 64)).reason == 'id_reused'
    assert ops3.query('app-d2-13').trip == undone.trip                       # reconciled by its receipt
    assert ops3.undo(dict(client_action_id='app-d2-13', journey_id=j4.journey_id, trip_id=tid3,
                          expected_version=latest.version, content_sha256=sha256(latest.content).hexdigest())
                     ).reason == 'id_reused'                                   # same id, another journey
    redo, _ = undo('app-d2-13b')
    assert redo.reason == 'undo_unavailable', redo                            # no redo (ADR-0012)
    reused, _ = undo('app-d2-1')
    assert reused.reason == 'id_reused', reused                                # an App edit's id
    edit('app-d2-14', undone.trip['version'], [dict(op='wish_add', text='丙'), dict(op='rename_trip', title='再改名')])
    blocked, _ = undo('app-d2-15')
    assert blocked.reason == 'undo_unavailable', blocked
    repo5, store5, ops5 = account('m4-synthetic-demo-journeyops05')
    pid5 = 'p-old5' + str(time.time_ns())
    repo5.act(Action('a-old5', 'accept', pid5, repo5.publish(Proposal(pid5, 'trip-old', 0, 'needs-manual.2',
                                                                    int(time.time()) + 3600, packed(BASE))), 'ref'))
    j5 = store5.ensure(adopt_trip_id='trip-old')
    copy5 = repo5.detail(j5.trip_id)
    first = ops5.undo(dict(client_action_id='app-d2-17', journey_id=j5.journey_id, trip_id=j5.trip_id, expected_version=1,
                           content_sha256=sha256(copy5.content).hexdigest()))
    assert first.reason == 'undo_unavailable', first                          # the adoption copy, version 1
    stale_undo = ops3.undo(dict(client_action_id='app-d2-16', journey_id=jid3, trip_id=tid3, expected_version=1,
                                content_sha256='0' * 64))
    assert stale_undo.reason == 'version'
    assert any('撤销' in line for line in store3.changes_since(t0))
    print('PASS undo commits the previous bytes (journey-undo.1, no tombstone), same id same result, reconciled by '
          'query; refused for another journey, a reused id, a redo, version 1 and a version that also changed wishes; '
          'changes_since lists it')


    # ======================================================================= P4-d3: trip facts through NEEDS
    from cj_message.needs_binding import needs_scope_for
    fact_db = LocalDatabase(conninfo, needs_context=True)
    owner6 = scope_for(ISSUER, 'm4-synthetic-demo-journeyops06')
    fact_db.provision(owner6)
    repo6 = Repository(lambda: fact_db.connect(owner6), trip_scope_for(owner6),
                       confirm=JourneyConfirm(local_confirmation), structured=True, calendar=True, rich=True)
    ids6 = iter(f'j-{n:032x}' for n in range(6000, 7000))
    store6 = JourneyStore(repo6, new_id=lambda: next(ids6))
    nscope6 = needs_scope_for(owner6)
    ops6 = JourneyOps(store6, key=KEY, verify_place=lambda place: True, needs_scope=nscope6)
    j6 = store6.ensure()
    known = lambda value: dict(state='known', value=value)
    missing = dict(state='missing')
    arrival = dict(date=known('2027-03-01'), time=known('14:30'), timezone=known('Asia/Shanghai'), place=known('PEK'))
    hotel = dict(item_id='hotel-1', kind='hotel', description='王府井的酒店', applies_to=['party'],
                 locked=known(True), start=dict(date=known('2027-03-01'), time=missing, timezone=missing, place=missing),
                 end=dict(date=known('2027-03-04'), time=missing, timezone=missing, place=missing),
                 booking_status=known('booked'))

    def needs_row():
        found = rows('SELECT version,content FROM cj_needs_record WHERE scope=%s AND needs_id=%s',
                     (nscope6, j6.needs_id))
        return (found[0][0], json.loads(bytes(found[0][1]))) if found else (0, {})

    def facts(action_id, op_list, needs_version, trip_version=0, through=None):
        return (through or ops6).apply(dict(client_action_id=action_id, journey_id=j6.journey_id, trip_id=j6.trip_id,
                                            expected_version=trip_version, ops=op_list,
                                            expected_needs_version=needs_version))

    # --- App fact edit: NEEDS revision under the NEEDS fence, CAS on its own version, idempotent ----------
    first = facts('app-d3-1', [dict(op='set_fact', field='party_size', value=known(3)),
                               dict(op='set_fact', field='arrival', value=arrival)], 0)
    assert first.state == 'saved' and first.needs_version == 1 and first.trip is None, first
    assert needs_row() == (1, dict(party_size=known(3), arrival=arrival)), needs_row()
    assert [d['kind'] for d in first.diff] == ['set_fact', 'set_fact'] and first.diff[0]['before'] is None
    assert rows("SELECT operation,source_kind FROM cj_needs_revision WHERE scope=%s AND needs_id=%s",
                (nscope6, j6.needs_id)) == [('manual_patch', 'user_provided')]
    again = facts('app-d3-1', [dict(op='set_fact', field='party_size', value=known(3)),
                               dict(op='set_fact', field='arrival', value=arrival)], 0)
    assert again.state == 'saved' and again.needs_version == 1, again
    assert ops6.query('app-d3-1').needs_version == 1
    assert facts('app-d3-2', [dict(op='set_fact', field='pace', value=known('慢'))], 0).reason == 'version'
    assert needs_row()[0] == 1
    print('PASS fact ops write a NEEDS revision (one per action), CAS on the NEEDS version, same id same result')

    # --- shape: needs version goes with fact ops only; unsupported fields, bad values, no NEEDS scope ------
    assert facts('app-d3-3', [dict(op='set_fact', field='budget_total', value=known(1))], 1).reason == 'invalid'
    assert facts('app-d3-4', [dict(op='set_fact', field='party_size', value=known(0))], 1).reason == 'invalid'
    assert facts('app-d3-5', [dict(op='fixed_item_remove', item_id='nope')], 1).reason == 'invalid'
    no_version = ops6.apply(dict(client_action_id='app-d3-6', journey_id=j6.journey_id, trip_id=j6.trip_id,
                                 expected_version=0, ops=[dict(op='set_fact', field='pace', value=known('慢'))]))
    assert no_version.reason == 'invalid', no_version
    stray = ops6.apply(dict(client_action_id='app-d3-7', journey_id=j6.journey_id, trip_id=j6.trip_id,
                            expected_version=0, ops=[dict(op='wish_add', text='颐和园')], expected_needs_version=1))
    assert stray.reason == 'invalid', stray
    plain6 = JourneyOps(store6, key=KEY, verify_place=lambda place: True)
    assert facts('app-d3-8', [dict(op='set_fact', field='pace', value=known('慢'))], 1, through=plain6).reason == 'invalid'
    assert needs_row()[0] == 1
    print('PASS fact shape: unsupported field, invalid value, unknown item, missing or stray expected_needs_version '
          'and a JourneyOps without NEEDS scope are not saved')

    # --- fixed items: upsert, replace, remove; whole list written --------------------------------------------
    up = facts('app-d3-9', [dict(op='fixed_item_upsert', item=hotel)], 1)
    assert up.state == 'saved' and up.needs_version == 2 and up.diff[0]['before'] is None, up
    moved = dict(hotel, description='换到前门的酒店')
    up2 = facts('app-d3-10', [dict(op='fixed_item_upsert', item=moved)], 2)
    assert up2.needs_version == 3 and up2.diff[0]['before']['description'] == '王府井的酒店', up2
    assert needs_row()[1]['fixed_items'] == [moved]
    gone = facts('app-d3-11', [dict(op='fixed_item_remove', item_id='hotel-1')], 3)
    assert gone.needs_version == 4 and needs_row()[1]['fixed_items'] == [], gone
    print('PASS fixed items: add, change and remove one item; the NEEDS list is replaced as a whole')

    # --- a trip edit and a fact in one action: one transaction, both or neither -------------------------------
    t6 = db_now()
    create6 = dict(op='create_trip', title='北京三日', days=[dict(theme='故宫', area='东城')],
                   items=[dict(day=1, text='故宫', start='09:00', end='12:00')],
                   lodging=dict(area='东城', recommendations=[HOTEL('酒店甲'), HOTEL('酒店乙')]))
    both = facts('app-d3-12', [create6, dict(op='set_fact', field='pace', value=known('慢'))], 4)
    assert both.state == 'saved' and both.trip['version'] == 1 and both.needs_version == 5, both
    j6 = store6.ensure()
    fail = facts('app-d3-13', [dict(op='set_fact', field='pace', value=known('快')), dict(op='remove_day', day=9)], 5,
                 trip_version=1)
    assert fail.state == 'not_saved' and needs_row()[0] == 5, fail
    mix = facts('app-d3-13b', [dict(op='rename_trip', title='北京慢游'), dict(op='set_fact', field='pace', value=known('中'))],
                5, trip_version=1)
    assert mix.trip['version'] == 2 and mix.needs_version == 6, mix
    undo6 = ops6.undo(dict(client_action_id='app-d3-14', journey_id=j6.journey_id, trip_id=j6.trip_id,
                           expected_version=2, content_sha256=sha256(repo6.detail(j6.trip_id).content).hexdigest()))
    assert undo6.reason == 'undo_unavailable', undo6
    changes6 = store6.changes_since(t6)
    assert any('节奏' in line for line in changes6), changes6
    print('PASS a trip edit with a fact op commits both; a refused op writes neither; undo refuses fact versions; '
          'changes_since says the fact change')

    # --- Lio proposal with facts: jc1 binds the NEEDS version; a fact change after it is stale ---------------
    p6 = ops6.propose(run_id='d3', n=1, message_scope='m-6', ops=[dict(op='set_fact', field='party_size', value=known(4))])
    assert p6.state == 'proposed' and p6.diff[0]['before'] == known(3), p6
    assert rows("SELECT base_needs_version FROM cj_trip_ops_proposal WHERE scope=%s AND run_id='d3'",
                (repo6.scope,)) == [(6,)]
    c6 = ops6.confirmation(j6.journey_id, p6.proposal_ref)
    assert c6.confirmation.split('.')[3] == '6', c6.confirmation
    facts('app-d3-15', [dict(op='set_fact', field='pace', value=known('快'))], 6, trip_version=2)
    stale6 = ops6.accept(dict(client_action_id='app-d3-16', journey_id=j6.journey_id, proposal_ref=p6.proposal_ref,
                              op_ids=None, confirmation=c6.confirmation))
    assert stale6.reason == 'stale', stale6
    c6b = ops6.confirmation(j6.journey_id, p6.proposal_ref)
    ok6 = ops6.accept(dict(client_action_id='app-d3-17', journey_id=j6.journey_id, proposal_ref=p6.proposal_ref,
                           op_ids=None, confirmation=c6b.confirmation))
    assert ok6.state == 'saved' and ok6.needs_version == 8 and needs_row()[1]['party_size'] == known(4), ok6
    print('PASS a fact proposal: jc1 binds the NEEDS version, a NEEDS change after confirmation is stale, a fresh '
          'confirmation is accepted (trip-ops-confirmed.1)')


    # --- one action, two writes: since = its Trip commit time still lists the wish part (P3-A) ----------------
    split = ops6.apply(dict(client_action_id='app-d3-18', journey_id=j6.journey_id, trip_id=j6.trip_id, expected_version=2,
                            ops=[dict(op='rename_trip', title='北京再慢一点'), dict(op='wish_add', text='景山公园')]))
    assert split.state == 'saved' and split.trip['version'] == 3, split
    t_trip = rows('SELECT committed_at FROM cj_trip_commit_time WHERE scope=%s AND action_id=%s',
                  (repo6.scope, 'app-d3-18'))[0][0]
    shown = store6.read_snapshot(as_of=t_trip)
    assert shown.trip.version == 3 and '景山公园' not in [w.text for w in shown.wishes], shown
    later = store6.changes_since(t_trip)
    assert any('景山公园' in line for line in later), later
    print('PASS an action is timed by its last write: since its Trip commit, the wish written after it is listed')


    # --- review r1: commit-time NEEDS checks refused at planning; Lio fixed items; NEEDS-free proposals ------
    friend = dict(hotel, item_id='hotel-2', applies_to=['companion:bob'])
    lonely = facts('app-d3-19', [dict(op='fixed_item_upsert', item=friend)], 8, trip_version=3)
    assert lonely.state == 'not_saved' and lonely.reason == 'invalid', lonely      # no companion bob in NEEDS
    assert needs_row()[0] == 8
    # #2827 (stop point 6 approved, reminders 455): Lio's fixed-item ops need an explicit lio_ops; tests only.
    lio_all = JourneyOps(store6, key=KEY, verify_place=lambda place: True, needs_scope=nscope6,
                         lio_ops=LIO_OPS | FACT_OPS)
    p7 = lio_all.propose(run_id='d3', n=2, message_scope='m-6', ops=[dict(op='fixed_item_upsert', item=hotel)])
    assert p7.state == 'proposed' and p7.diff[0]['item'] == 'hotel-1', p7
    c7 = ops6.confirmation(j6.journey_id, p7.proposal_ref)
    take = dict(client_action_id='app-d3-20', journey_id=j6.journey_id, proposal_ref=p7.proposal_ref, op_ids=None,
                confirmation=c7.confirmation)
    took = ops6.accept(take)
    assert took.state == 'saved' and took.needs_version == 9 and needs_row()[1]['fixed_items'] == [hotel], took
    assert ops6.accept(take).needs_version == 9                                  # same id, same result
    p8 = ops6.propose(run_id='d3', n=3, message_scope='m-6', ops=[dict(op='rename_trip', title='北京九日')])
    c8 = ops6.confirmation(j6.journey_id, p8.proposal_ref)
    facts('app-d3-21', [dict(op='set_fact', field='pace', value=known('慢'))], 9, trip_version=3)
    # Build 109 WS-4: journey_ops.py unconditionally verifies needs_version even when plan.needs_changes is empty,
    # guarding read-only NEEDS dependencies (e.g., hotel branch or arrival fact changes after confirmation).
    stale8 = ops6.accept(dict(client_action_id='app-d3-22', journey_id=j6.journey_id, proposal_ref=p8.proposal_ref,
                              op_ids=None, confirmation=c8.confirmation))
    assert stale8.state == 'not_saved' and stale8.reason == 'stale', stale8
    c8b = ops6.confirmation(j6.journey_id, p8.proposal_ref)
    assert c8b.confirmation.split('.')[3] == '10', c8b.confirmation
    trip_only = ops6.accept(dict(client_action_id='app-d3-22b', journey_id=j6.journey_id, proposal_ref=p8.proposal_ref,
                                 op_ids=None, confirmation=c8b.confirmation))
    assert trip_only.state == 'saved' and trip_only.trip['version'] == 4 and trip_only.needs_version is None, trip_only
    # Explicit hotel branch change while user only edits departure time (set_time, empty needs_changes) -> stale.
    p8_time = ops6.propose(run_id='d3', n=4, message_scope='m-6',
                           ops=[dict(op='set_time', item='d1.1', start='08:30', end='11:30')])
    c8_time = ops6.confirmation(j6.journey_id, p8_time.proposal_ref)
    hotel_branch_b = dict(hotel, description='前门分店酒店')
    facts('app-d3-22c', [dict(op='fixed_item_upsert', item=hotel_branch_b)], 10, trip_version=4)
    stale_time = ops6.accept(dict(client_action_id='app-d3-22d', journey_id=j6.journey_id,
                                  proposal_ref=p8_time.proposal_ref, op_ids=None, confirmation=c8_time.confirmation))
    assert stale_time.state == 'not_saved' and stale_time.reason == 'stale', stale_time
    c8_time_b = ops6.confirmation(j6.journey_id, p8_time.proposal_ref)
    ok_time = ops6.accept(dict(client_action_id='app-d3-22e', journey_id=j6.journey_id,
                               proposal_ref=p8_time.proposal_ref, op_ids=None, confirmation=c8_time_b.confirmation))
    assert ok_time.state == 'saved' and ok_time.trip['version'] == 5 and ok_time.needs_version is None, ok_time
    assert facts('app-d3-23', [dict(op='set_fact', field='pace', value=known('快'))], True, trip_version=5).reason \
        == 'version'
    assert needs_row()[0] == 11
    print('PASS a companion the NEEDS record lacks is refused at planning; Lio proposes a fixed item and its '
          'acceptance replays with needs_version; unconditional needs_version check refuses stale confirmations '
          'even when plan.needs_changes is empty (e.g. hotel branch swap during set_time)')


    # ======================================================================= P4-e: App entry points
    from cj_trip.domain import Conflict
    from cj_trip.journey_ops import retryable
    j6 = store6.read_snapshot().journey
    current = lambda: ops6.view()['trip']['version']
    pace = lambda action_id, value, needs: ops6.apply(dict(
        client_action_id=action_id, journey_id=j6.journey_id, trip_id=j6.trip_id, expected_version=current(),
        ops=[dict(op='set_fact', field='pace', value=known(value))], expected_needs_version=needs))

    # --- a NEEDS fence held elsewhere (Lio's revision lease) times out as not_saved/busy, nothing written ----
    before = needs_row()
    with owner_db() as holder:
        holder.execute('SELECT pg_catalog.pg_advisory_xact_lock(public.cj_needs_fence_key(%s))', (nscope6,))
        started = time.monotonic()
        busy = pace('app-e-1', '慢', before[0])
        waited = time.monotonic() - started
        holder.rollback()
    assert busy.state == 'not_saved' and busy.reason == 'busy' and busy.action_id == 'app-e-1', busy
    assert 4.5 <= waited < 9, waited                                     # the 5 s lock timeout, not the 10 s statement one
    assert needs_row() == before and ops6.query('app-e-1') is None       # nothing written, nothing to reconcile
    again = pace('app-e-1', '慢', before[0])                             # same id, same input: now saved
    assert again.state == 'saved' and again.needs_version == before[0] + 1, again
    with owner_db() as holder:
        holder.execute('SELECT pg_catalog.pg_advisory_xact_lock(public.cj_needs_fence_key(%s))', (nscope6,))
        p10 = ops6.propose(run_id='e', n=1, message_scope='m-6', ops=[dict(op='rename_trip', title='北京十日')])
        c10 = ops6.confirmation(j6.journey_id, p10.proposal_ref)         # no fence for a proposal or its reference
        took10 = ops6.accept(dict(client_action_id='app-e-2', journey_id=j6.journey_id, proposal_ref=p10.proposal_ref,
                                  op_ids=None, confirmation=c10.confirmation))
        holder.rollback()
    assert took10.state == 'not_saved' and took10.reason == 'busy', took10   # accept takes the fence
    assert ops6.accept(dict(client_action_id='app-e-2', journey_id=j6.journey_id, proposal_ref=p10.proposal_ref,
                            op_ids=None, confirmation=c10.confirmation)).state == 'saved'

    class Timeout(Exception):
        sqlstate = '55P03'
    late = Timeout()
    late.commit_possible = True
    assert retryable(Timeout()) and not retryable(late) and not retryable(ValueError())
    print('PASS a held NEEDS fence: the App fact edit and the acceptance answer not_saved/busy after the 5 s lock '
          'timeout with nothing written; the same id and input then save')

    # --- GET /v1/journey shape ------------------------------------------------------------------------------
    p11 = ops6.propose(run_id='e', n=2, message_scope='m-6', ops=[dict(op='rename_trip', title='北京'),
                                                                   dict(op='wish_add', text='景山')])
    view = ops6.view()
    assert view['version'] == 'journey.1' and view['journey']['journey_id'] == j6.journey_id, view['journey']
    assert view['journey']['state'] == 'active' and view['journey']['created_at'].endswith('Z')
    assert view['journey']['adopted_from'] is None, view['journey']                 # not an adopted journey
    assert view['facts'] == dict(needs_version=needs_row()[0], fields=needs_row()[1]), view['facts']
    trip6 = view['trip']
    assert trip6['version'] == current() and set(trip6['origins']) == {i['id'] for i in trip6['content']['items']}
    assert set(trip6['origins'].values()) <= {'lio', 'user'} and len(trip6['content_sha256']) == 64
    shown = {p['proposal_ref']: p for p in view['proposals']}
    assert p11.proposal_ref in shown and p10.proposal_ref not in shown, list(shown)
    p11v = shown[p11.proposal_ref]
    assert [o['op'] for o in p11v['ops']] == [0, 1] and all(o['depends_on'] == [] for o in p11v['ops'])
    assert [d['kind'] for d in p11v['ops'][1]['diff']] == ['wish_add'] and p11v['expires_at'].endswith('Z')
    assert p11v['summary'] and p11v['base_version'] == current(), p11v
    print('PASS view: journey head, Trip with content hash and origins of every item, facts as the NEEDS record, '
          'pending proposals with per-op diffs')

    # --- the Trip scope row lock held elsewhere: decline, undo and end (no NEEDS fence) also answer busy -------
    trip_now = ops6.view()['trip']
    waits = dict(
        decline=lambda: ops6.decline(dict(client_action_id='app-e-3', journey_id=j6.journey_id,
                                          proposal_ref=p11.proposal_ref)),
        undo=lambda: ops6.undo(dict(client_action_id='app-e-4', journey_id=j6.journey_id, trip_id=trip_now['trip_id'],
                                    expected_version=trip_now['version'], content_sha256=trip_now['content_sha256'])),
        end=lambda: ops6.end(dict(client_action_id='app-e-5', journey_id=j6.journey_id)))
    with owner_db() as holder:
        holder.execute('SELECT 1 FROM cj_trip_scope WHERE scope=%s FOR UPDATE', (repo6.scope,))
        for name, call in waits.items():
            result = call()
            assert result.state == 'not_saved' and result.reason == 'busy', (name, result)
        holder.rollback()
    assert all(ops6.query(f'app-e-{n}') is None for n in (3, 4, 5))
    assert ops6.view()['journey']['journey_id'] == j6.journey_id and ops6.view()['trip'] == trip_now
    print('PASS a held Trip scope lock: decline, undo and end answer not_saved/busy with nothing written')

    # --- end (4.4), ensure (4.0), and ids reused across entries --------------------------------------------
    end = dict(client_action_id='app-e-end', journey_id=j6.journey_id)
    assert ops6.end(dict(end, client_action_id='app-d3-1')).reason == 'id_reused'   # an ops id is not an end id
    assert ops6.end(end).state == 'saved' and ops6.end(end).state == 'saved'
    assert ops6.query('app-e-end').state == 'saved'
    assert ops6.view() == dict(version='journey.1', journey=None, trip=None, facts=None, wishes=[], proposals=[])
    assert ops6.end(dict(end, client_action_id='app-e-end2')).reason == 'journey'
    fresh = ops6.ensure()
    assert fresh['journey']['origin'] == 'user' and fresh['journey']['journey_id'] != j6.journey_id, fresh
    assert fresh['trip'] is None and fresh['facts'] == dict(needs_version=0, fields={}), fresh
    assert ops6.ensure()['journey']['journey_id'] == fresh['journey']['journey_id']        # no second journey
    assert ops6.apply(dict(client_action_id='app-e-end', journey_id=fresh['journey']['journey_id'], trip_id=None,
                           expected_version=0, ops=[dict(op='wish_add', text='景山')])).reason == 'id_reused'
    newer = store6.start_new('app-e-new')
    assert store6.start_new('app-e-new') == newer
    replaced = newer.journey_id
    store6.start_new('app-e-new2')                                   # ends `newer` with reason new_journey
    assert ops6.end(dict(client_action_id='app-e-new2', journey_id=replaced)).reason == 'id_reused'   # not a user end
    for reused, origin in (('app-e-new', 'auto'), ('app-e-end', 'user'), ('app-d3-1', 'user'), ('app-e-2', 'user'),
                           ('trip-ops-e-1', 'user')):   # an end, an ops basis, a decision, a Lio proposal
        try:
            store6.start_new(reused, origin=origin)
        except Conflict:
            continue
        raise AssertionError(f'start_new({reused!r}, origin={origin!r}) must be a Conflict')
    print('PASS end is idempotent and reconcilable; ensure creates one user journey; an id another entry used is '
          'id_reused or a Conflict, never a unique-key error; start_new compares the origin')

    # ======================================================================= P4-f: the new chain's entry points
    with owner_db() as clock:
        started = clock.execute('SELECT clock_timestamp()').fetchone()[0]
    jf = store6.read_snapshot().journey
    saved0, preview0, version0 = ops6.prompt_file()
    assert version0 is None and preview0 == () and '行程：还没有。' in saved0 and '人数：未知' in saved0, saved0
    assert ops6.apply(dict(client_action_id='app-f-1', journey_id=jf.journey_id, trip_id=None, expected_version=0,
                           ops=[dict(op='set_fact', field='party_size', value=known(2))],
                           expected_needs_version=0)).state == 'saved'
    key = 'trip-ops-' + '5' * 32                                         # the new chain's own write key
    wish = [dict(op='wish_add', text='景山')]
    pf = ops6.propose(run_id='f', n=1, message_scope='m-6', ops=wish, action_id=key)
    assert pf.state == 'proposed' and pf.action_id == key, pf
    assert ops6.propose(run_id='f2', n=7, message_scope='m-6', ops=wish, action_id=key).proposal_ref == pf.proposal_ref
    reused = ops6.propose(run_id='f', n=1, message_scope='m-6', ops=[dict(op='wish_add', text='北海')], action_id=key)
    assert reused.state == 'not_saved' and reused.reason == 'id_reused'
    back = ops6.query(key)
    assert back.state == 'proposed' and back.proposal_ref == pf.proposal_ref and back.diff == pf.diff
    for bad in ('app-x', 'trip-ops-', 'trip-ops-' + 'a' * 120, 'trip-ops-a b', 7):
        try:
            ops6.propose(run_id='f', n=1, message_scope='m-6', ops=wish, action_id=bad)
        except ValueError:
            continue
        raise AssertionError(f'action id {bad!r} must be refused')
    saved1, preview1, _ = ops6.prompt_file()
    assert '人数：2' in saved1 and preview1 == ('修改建议 1（基于第 0 版，等旅客确认）：', '- 想去：加「景山」'), preview1
    assert ops6.prompt_file() == (saved1, preview1, None)                # same state, same lines
    assert ops6.prompt_file(as_of=started) == (saved0, preview0, version0)   # the segment start: before both
    assert '5' * 32 not in '\n'.join(saved1 + preview1) and pf.proposal_ref not in '\n'.join(saved1 + preview1)
    with owner_db() as clock:                                            # review P3: the edges of the as_of reads
        created = clock.execute('SELECT created_at FROM cj_journey WHERE journey_id=%s', (jf.journey_id,)).fetchone()[0]
        recorded = clock.execute("SELECT recorded_at FROM cj_needs_revision WHERE action_id=%s",
                                 (ops6._needs_action('app-f-1'),)).fetchone()[0]
        now = clock.execute('SELECT clock_timestamp()').fetchone()[0]
    import datetime as _dt
    assert ops6.prompt_file(as_of=created - _dt.timedelta(microseconds=1)) == (('还没有进行中的出行。',), (), None)
    assert '人数：2' in ops6.prompt_file(as_of=recorded)[0]                # recorded exactly then: already there
    assert '人数：2' not in ops6.prompt_file(as_of=recorded - _dt.timedelta(microseconds=1))[0]
    assert ops6.apply(dict(client_action_id='app-f-3', journey_id=jf.journey_id, trip_id=None, expected_version=0,
                           ops=[dict(op='set_fact', field='party_size', value=known(3))],
                           expected_needs_version=1)).state == 'saved'
    with owner_db() as clock:
        now = clock.execute('SELECT clock_timestamp()').fetchone()[0]
    assert '人数：3' in ops6.prompt_file(as_of=now)[0]                    # the latest revision, not the first
    assert ops6.prompt_file(as_of=now) == ops6.prompt_file()
    # #2827: Lio's propose refuses the ops the tool does not offer (the NEEDS fixed items), whatever the schema said.
    # Both ops are ones the engine would plan (a held item to remove, a complete new item): without the check in
    # propose they would be stored as a proposal and this part fails.
    stay = ops6.apply(dict(client_action_id='app-f-4', journey_id=jf.journey_id, trip_id=None, expected_version=0,
                           ops=[dict(op='fixed_item_upsert', item=hotel)], expected_needs_version=2))
    assert stay.state == 'saved' and stay.needs_version == 3, stay
    held_view = ops6.prompt_file()
    for k, op in enumerate((dict(op='fixed_item_remove', item_id='hotel-1'),
                            dict(op='fixed_item_upsert', item=dict(hotel, item_id='hotel-9')))):
        lio_only = ops6.propose(run_id='f2827', n=k + 1, message_scope='m-6', ops=[dict(op='wish_add', text='x'), op])
        assert lio_only.state == 'not_saved' and lio_only.reason == 'invalid' and lio_only.detail == dict(index=1), \
            lio_only
        assert ops6.query(lio_only.action_id) is None                    # never stored
        opened = lio_all.propose(run_id='f2827o', n=k + 1, message_scope='m-6',
                                 ops=[dict(op='wish_add', text='x'), op])   # the same ops, explicitly opened
        assert opened.state == 'proposed', opened
    assert ops6.prompt_file()[0] == held_view[0]                           # nothing saved
    assert pf.feasibility is None                                        # wishes only: the Trip is not touched
    print('PASS P4-f: propose takes the caller\'s trip-ops- key (same key same proposal, other ops id_reused, '
          'query reconciles); prompt_file says unknown facts, lists pending proposals and reads the segment start')

    # Both cases need an empty journey: places commits a Trip, while F5-b leaves pending proposals.
    def fresh_journey(action_id):
        store6.start_new(action_id)
        snapshot = store6.read_snapshot()
        assert snapshot.journey.created_action_id == action_id
        assert snapshot.trip is None and not snapshot.wishes and not snapshot.proposals
        return snapshot.journey

    # ============================================ F5-b: the feasibility check of a Lio proposal (#2737)
    from cj_feasibility.plan_check import FactValues
    fresh_journey('app-f5b-new')
    shut = lambda topic, subject: FactValues('test.closed', dict(closed_weekdays=(1, 2, 3, 4, 5, 6, 7))) \
        if topic == 'closed' else None
    ops6c = JourneyOps(store6, key=KEY, verify_place=lambda place: True, needs_scope=nscope6, plan_facts=shut)
    plan = [dict(op='create_trip', title='北京一日', days=[dict(theme='故宫', area='东城')],
                 items=[dict(day=1, text='故宫', start='09:00', end='12:00'), dict(day=1, text='景山', start='13:00',
                                                                                end='14:00')],
                 lodging=dict(area='东城', recommendations=[HOTEL('酒店甲'), HOTEL('酒店乙')]))]
    fb = ops6c.propose(run_id='f5b', n=1, message_scope='m-6', ops=plan)
    assert fb.state == 'proposed' and fb.feasibility['state'] == 'checked', fb
    assert [f.code for f in fb.feasibility['findings'] if f.check == 'closed'] == ['closed_weekdays'] * 2, fb.feasibility
    assert fb.feasibility['fact_keys'] == ('test.closed',) and len(fb.feasibility['notes']['zh']) >= 1
    assert fb.feasibility['notes']['zh'] != fb.feasibility['notes']['en']
    again = ops6c.propose(run_id='f5b', n=1, message_scope='m-6', ops=plan)   # a retry gets the same check
    assert again.proposal_ref == fb.proposal_ref and again.feasibility == fb.feasibility, again
    plain = ops6.propose(run_id='f5b', n=2, message_scope='m-6', ops=plan)    # no fact cards: not verified
    assert {f.code for f in plain.feasibility['findings'] if f.check == 'closed'} == {'closed_unverified'}
    assert 'feasibility' not in fb.wire() and ops6.query(fb.action_id).state == 'proposed'
    print('PASS F5-b: a proposal that changes the Trip carries the feasibility check (code-written zh/en notes, '
          'a conflict never refuses); a retry gets the same check; wishes-only proposals carry none')

    # ============================== P4-f: Gaode place provenance (observed records only; held places pass)
    from hashlib import sha256 as _sha256
    from cj_trip.journey_places import observed_place_verifier, place_from_record, resolve_places
    jf = fresh_journey('app-f-places-new')
    seen = dict(amap_id='B000A8UIN8', name_zh='故宫博物院', address='景山前街4号', coordinate_role='poi_center',
                coordinate=dict(raw='116.397029,39.917839', longitude='116.397029', latitude='39.917839', crs='GCJ-02'))
    rec = dict(provider='amap', kind='place', reference='op-1:poi:B000A8UIN8',
               sha256=_sha256(packed(seen)).hexdigest(), payload=seen)
    palace = place_from_record(rec)
    lio = JourneyOps(store6, key=KEY, needs_scope=nscope6, verify_place=observed_place_verifier([rec]))
    bare = JourneyOps(store6, key=KEY, needs_scope=nscope6)                # no verifier: the App's JourneyOps
    wish = resolve_places([dict(op='wish_add', text='故宫', place='B000A8UIN8')], [rec])
    assert lio.propose(run_id='fp', n=1, message_scope='m-6', ops=wish).state == 'proposed'
    assert bare.propose(run_id='fp', n=2, message_scope='m-6', ops=wish).reason == 'place'   # not held, not observed
    forged = [dict(op='wish_add', text='故宫', place=dict(palace, address='别处'))]
    assert lio.propose(run_id='fp', n=3, message_scope='m-6', ops=forged).reason == 'place'
    unseen = resolve_places([dict(op='wish_add', text='故宫', place='B0NOTSEEN')], [rec])
    assert lio.propose(run_id='fp', n=4, message_scope='m-6', ops=unseen).reason == 'place'
    held = lio.apply(dict(client_action_id='app-f-p1', journey_id=jf.journey_id, trip_id=None, expected_version=0,
                          ops=wish))
    assert held.state == 'saved', held
    wid = next(w.wish_id for w in store6.read_snapshot().wishes if w.text == '故宫')
    create = dict(op='create_trip', title='北京一日', days=[dict(theme='景山', area='东城')],
                  items=[dict(day=1, text='景山', start='13:00', end='14:00')],
                  lodging=dict(area='东城', recommendations=[HOTEL('酒店甲'), HOTEL('酒店乙')]))
    moved = bare.apply(dict(client_action_id='app-f-p2', journey_id=jf.journey_id, trip_id=None, expected_version=0,
                            ops=[create, dict(op='wish_to_day', wish=wid, day=1)]))
    assert moved.state == 'saved', moved                                # the held wish place needs no record
    snap = store6.read_snapshot()
    assert [i['place'] for i in snap.document['items'] if i['text'] == '故宫'] == [palace], snap.document['items']
    # Held places pass only byte for byte (review P2-4): the wish is gone, the Trip item now holds the place.
    trip_id, version = snap.trip.trip_id, snap.trip.version
    def app_add(cid, place):
        return bare.apply(dict(client_action_id=cid, journey_id=jf.journey_id, trip_id=trip_id,
                               expected_version=version, ops=[dict(op='add_item', day=1, text='故宫', place=place)]))
    for k, near in enumerate((dict(palace, address='别处'), dict(palace, name_en='Temple of Heaven'),
                              dict(palace, source=dict(palace['source'], sha256='0' * 64)))):
        assert app_add(f'app-f-p3{k}', near).reason == 'place', near
    again = app_add('app-f-p4', palace)                                   # held by a Trip item: passes
    assert again.state == 'saved', again
    version = again.trip['version']
    one = JourneyOps(store6, key=KEY, needs_scope=nscope6, verify_place=lambda place: 1)   # truthy is not True
    assert one.propose(run_id='fp', n=5, message_scope='m-6',
                       ops=[dict(op='wish_add', text='x', place=place_from_record(dict(rec, reference='op-9:poi:B0')))]
                       ).reason == 'place'
    # The real path (review P2-1): Lio proposes an observed place, the App (no records) confirms and accepts it.
    other = dict(seen, amap_id='B0JINGSHAN', name_zh='景山公园', address='景山西街44号',
                 coordinate=dict(raw='116.396920,39.925350', longitude='116.396920', latitude='39.925350', crs='GCJ-02'))
    rec2 = dict(provider='amap', kind='place', reference='op-2:poi:B0JINGSHAN', sha256=_sha256(packed(other)).hexdigest(),
                payload=other)
    lio2 = JourneyOps(store6, key=KEY, needs_scope=nscope6, verify_place=observed_place_verifier([rec2]))
    offer = lio2.propose(run_id='fp', n=6, message_scope='m-6', ops=resolve_places(
        [dict(op='add_item', day=1, text='景山', place='B0JINGSHAN'), dict(op='wish_add', text='景山', place='B0JINGSHAN')],
        [rec2]))
    assert offer.state == 'proposed', offer
    shown = bare.confirmation(jf.journey_id, offer.proposal_ref)
    taken = bare.accept(dict(client_action_id='app-f-p5', journey_id=jf.journey_id, proposal_ref=offer.proposal_ref,
                             op_ids=None, confirmation=shown.confirmation))
    assert taken.state == 'saved', taken
    snap = store6.read_snapshot()
    assert place_from_record(rec2) in [i['place'] for i in snap.document['items']]
    assert place_from_record(rec2) in [w.place for w in snap.wishes]
    print('PASS P4-f places: a matched place passes only as this run observed it, pinyin name included (forged, '
          'unseen or renamed: place); a held place passes byte for byte only; the App confirms and accepts a Lio '
          'proposal with observed places; a verifier must return exactly True')

    # --- P12: Plan E incremental upgrade keeps items[] / items[].id intact with 0 new PG tombstones ---------
    from cj_trip.plan_e_migration import upgrade_document_plan_e_compat, verify_zero_tombstone_upgrade
    before_doc = json.loads(repo6.detail(trip_id).content)
    before_tombstones = rows('SELECT count(*) FROM cj_trip_item_tombstone WHERE scope=%s AND trip_id=%s',
                             (repo6.scope, trip_id))[0][0]
    upgraded_doc = upgrade_document_plan_e_compat(before_doc)
    p12_report = verify_zero_tombstone_upgrade(before_doc, upgraded_doc)
    assert p12_report['new_tombstones'] == 0 and 'items' in upgraded_doc and 'stops' not in upgraded_doc
    after_tombstones = rows('SELECT count(*) FROM cj_trip_item_tombstone WHERE scope=%s AND trip_id=%s',
                            (repo6.scope, trip_id))[0][0]
    assert after_tombstones == before_tombstones
    print(f'PASS P12 PG gate: items[] and all {p12_report["upgraded_count"]} item ids preserved with 0 new tombstones')

    import journey_http_pg
    journey_http_pg.main(config, conninfo)


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
