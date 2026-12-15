"""#2690: isolated trip_save PG checks. Run with CJ_ENV=local and no PG* or LIBPQ* variables.

Default: synthetic MESSAGE scopes compatible with 0068, restricted role and real scope binding.
--host-scope: independently exercise LocalDatabase's actual issuer, including its slashes. Until the
proposal message_scope constraint accepts that format, this probe MUST fail, without rewriting the scope.
"""
import argparse
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import DEFAULT, patch

import psycopg

from cj_agent.draft import trip_scope_for
from cj_api.composition import CompositionUnavailable
from cj_api.lio_harness.data import TurnRequest, write_action
from cj_api.lio_harness.ports import perform
from cj_api.lio_trip_save import TripSavePort
from cj_api.local_app import ISSUER, LocalDatabase, _ScopedConnection, _require_runtime_role, local_confirmation, scope_for
from cj_trip.domain import Denied
from cj_trip.journey import JourneyConfirm, JourneyStore
from cj_trip.journey_ops import JourneyOps
from cj_trip.postgres import Repository

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import migrate
import pg_suites


def turn(database, subject, host_scope, ensure=True):
    if host_scope:
        owner = scope_for(ISSUER, subject)
        database.provision(owner)
        connect = lambda: database.connect(owner)
    else:
        owner = scope_for('fixture', subject)

        def connect():
            return _ScopedConnection(psycopg.connect(**database.conninfo), owner)

        with connect() as conn:
            _require_runtime_role(conn)
            conn.execute('INSERT INTO cj_trip_scope(scope) VALUES (%s)', (trip_scope_for(owner),))
    repo = Repository(connect, trip_scope_for(owner), confirm=JourneyConfirm(local_confirmation),
                      structured=True, calendar=True, rich=True)
    store = JourneyStore(repo)
    journey = store.ensure() if ensure else None
    engine = JourneyOps(store, key=b'synthetic-trip-save-pg-test-key-00001')
    request = TurnRequest('run-1', owner, 'message-1', '保存', 'zh', date(2026, 12, 12))
    return TripSavePort(request, engine, n=1, handles_as_of=journey.created_at if journey else None)


def wish(port, text):
    return write_action(port.request, 'trip_save', text, 'trip:wishes', {'ops': [{'op': 'wish_add', 'text': text}]})


def exercise(database, host_scope):
    port = turn(database, 'm4-synthetic-demo-w0201', host_scope)
    action = wish(port, '景山')
    key = 'trip-ops-' + action.key[:32]
    engine = port.journey
    assert port.query(action).state == 'submitted_unknown'

    # The first response disappears AFTER the transaction committed. perform must only read from here.
    submit_proposal = engine.propose

    def lose_response(**kwargs):
        assert submit_proposal(**kwargs).state == 'proposed'
        raise ConnectionResetError()

    with patch.object(engine, 'propose', side_effect=lose_response) as propose:
        try:
            pending = perform(port, action)
        except CompositionUnavailable as failure:
            cause = failure.__context__
            if isinstance(cause, psycopg.errors.CheckViolation):
                assert engine.store.read_snapshot().proposals == ()
                print('FAIL', cause.sqlstate, cause.diag.constraint_name, 'zero proposals after rollback')
            raise
        propose.assert_called_once()
    assert pending.state == 'proposed'
    original = engine.query(key)
    assert original.detail['status'] == 'pending'
    assert original.diff[0]['after']['text'] == '景山'
    print('PASS lost proposal reply recovered by the original id, one submission, pending only')

    retry = replace(port, request=replace(port.request, run_id='run-2'), n=7)
    changed = wish(retry, '北海')
    assert changed.key == action.key
    assert retry.submit(action) == pending
    assert retry.submit(changed) == pending
    assert retry.query(changed) == pending

    # Revoke access between the conflict and the read. The original result must not be disclosed.
    def revoke_after_conflict(stage):
        if stage == 'return':
            engine.repository.guard = denied

    def denied(stage):
        raise Denied('revoked')

    # Simulate a miss just before a competing request commits. All subsequent reads use the real guard.
    with (patch.object(engine.repository, 'guard', revoke_after_conflict),
          patch.object(engine, 'query', wraps=engine.query, side_effect=[None, DEFAULT])):
        try:
            retry.submit(changed)
        except Denied:
            pass
        else:
            raise AssertionError('conflict read without current authorization')
    print('PASS revoked authorization stops conflict readback')
    assert '北海' not in pending.label
    assert engine.query(key) == original
    snapshot = engine.store.read_snapshot()
    assert snapshot.trip is None and snapshot.wishes == () and len(snapshot.proposals) == 1
    with engine.repository.transaction() as cur:
        cur.execute('SELECT message_scope,run_id,lio_action_id,status FROM cj_trip_ops_proposal')
        assert cur.fetchall() == [(port.request.account, 'run-1', key, 'pending')]
        cur.execute('SELECT count(*) FROM cj_trip_ops_basis')
        assert cur.fetchone() == (0,)
    print('PASS replay and changed ops keep one original proposal, no Trip, wish or committed operation')

    other = turn(database, 'm4-synthetic-demo-w0202', host_scope)
    assert other.journey.query(key) is None
    for method in (other.submit, other.query):
        try:
            method(action)
        except Denied:
            continue
        raise AssertionError('cross-account action allowed')
    own = wish(other, '北海')
    assert own.key != action.key and other.submit(own).state == 'proposed'
    assert other.journey.store.read_snapshot().proposals[0].diff[0]['after']['text'] == '北海'
    print('PASS RLS hides the other proposal and the port refuses foreign keys on both paths')

    for op in ('fixed_item_remove', 'fixed_item_upsert'):
        forbidden = write_action(port.request, 'trip_save', '', 'trip:fixed', dict(ops=[dict(op=op)]))
        assert port.submit(forbidden).state == 'failed'
    assert len(engine.store.read_snapshot().proposals) == 1
    assert engine.decline(dict(client_action_id='app-decline-w02', journey_id=snapshot.journey.journey_id,
                               proposal_ref=original.proposal_ref)).state == 'saved'
    assert port.query(action).state == retry.submit(action).state == retry.submit(changed).state == 'failed'
    assert other.query(own).state == 'proposed'
    assert engine.store.read_snapshot().wishes == ()
    print('PASS fixed items refused, App decline survives same and conflicting replay, other account unchanged')


def refreshed(port, msg, run):
    with port.journey.repository.transaction() as cur:
        cur.execute('SELECT clock_timestamp()')
        instant = cur.fetchone()[0]
    return replace(port, request=replace(port.request, message_id=msg, run_id=run), n=port.n + 1, handles_as_of=instant)


def app_accept(port, action, op_ids=None):
    # Only the test's simulated traveler issues and uses the App confirmation, outside TripSavePort.
    engine = port.journey
    jid = engine.store.read_snapshot().journey.journey_id
    ref = engine.query('trip-ops-' + action.key[:32]).proposal_ref
    shown = engine.confirmation(jid, ref, op_ids)
    saved = engine.accept(dict(client_action_id='app-accept-' + port.request.message_id,
                               journey_id=jid, proposal_ref=ref, op_ids=op_ids, confirmation=shown.confirmation))
    assert saved.state == 'saved'
    return saved


def replay(database, host_scope):
    first = turn(database, 'm4-synthetic-demo-w0203', host_scope)
    engine = first.journey
    add = wish(first, '景山')
    remove_ops = dict(ops=[dict(op='wish_remove', wish='w1')])
    invalid = write_action(first.request, 'trip_save', '移除', add.target, remove_ops)
    assert perform(first, invalid).state == 'failed'
    assert engine.query('trip-ops-' + invalid.key[:32]) is None
    pending = perform(first, add)
    assert pending.state == 'proposed'
    with patch.object(engine, 'propose', wraps=engine.propose) as propose:
        assert perform(first, invalid) == pending
        propose.assert_not_called()
    app_accept(first, add)
    with patch.object(engine, 'propose', wraps=engine.propose) as propose:
        assert perform(first, invalid).state == first.query(add).state == 'done'
        propose.assert_not_called()
    assert [w.text for w in engine.store.read_snapshot().wishes] == ['景山']
    print('PASS invalid replacement handle cannot override a pending or accepted proposal')

    second = refreshed(first, 'message-2', 'run-2')
    remove = write_action(second.request, 'trip_save', '移除', add.target, remove_ops)
    assert perform(second, remove).state == 'proposed'
    app_accept(second, remove)
    assert engine.store.read_snapshot().wishes == ()
    retry = refreshed(second, 'message-2', 'run-3')
    with patch.object(engine, 'propose', wraps=engine.propose) as propose:
        assert perform(retry, remove).state == retry.query(remove).state == 'done'
        assert perform(first, add).state == 'done'
        propose.assert_not_called()
    assert engine.store.read_snapshot().wishes == ()
    with engine.repository.transaction() as cur:
        cur.execute('SELECT status FROM cj_trip_ops_proposal')
        assert cur.fetchall() == [('accepted',), ('accepted',)]
    print('PASS fresh snapshot without w1 still reads the original removal and never re-adds the wish')

    def hotel(name):
        return dict(place=dict(state='unconfirmed', amap_id=None, name_zh=name, name_en=name, name_en_source=None,
                               coordinate=None, coordinate_role=None, address=None, source=None))

    third = refreshed(first, 'message-3', 'run-4')
    create = dict(op='create_trip', title='北京一日', days=[dict(theme='故宫', area='东城')],
                  items=[dict(day=1, text='故宫')],
                  lodging=dict(area='东城', recommendations=[hotel('酒店甲'), hotel('酒店乙')]))
    plan = write_action(third.request, 'trip_save', '', 'trip:plan', dict(ops=[create]))
    assert perform(third, plan).state == 'proposed'
    app_accept(third, plan)
    fourth = refreshed(first, 'message-4', 'run-5')
    edits = [dict(op='rename_trip', title='东城一日'), dict(op='wish_add', text='北海')]
    change = write_action(fourth.request, 'trip_save', '加北海', 'trip:plan', dict(ops=edits))
    assert perform(fourth, change).state == 'proposed'
    accepted = app_accept(fourth, change, op_ids=[0])
    current = engine.store.read_snapshot()
    assert current.document['title'] == '东城一日' and current.wishes == ()
    with patch.object(engine, 'propose', wraps=engine.propose) as propose:
        status = perform(fourth, change)
        assert status.state == 'done' and '北海' not in status.label
        assert engine.store.read_snapshot().wishes == ()
        # Explicit App undo is a separate action. Reconciliation reports the original decision only.
        undone = engine.undo(dict(client_action_id='app-undo-w02', journey_id=current.journey.journey_id,
                                  trip_id=accepted.trip['trip_id'], expected_version=accepted.trip['version'],
                                  content_sha256=accepted.trip['content_sha256']))
        assert undone.state == 'saved'
        assert perform(fourth, change) == fourth.query(change) == status
        propose.assert_not_called()
    after = engine.store.read_snapshot()
    assert after.trip.version == 3 and after.document['title'] == '北京一日'
    assert after.wishes == () and after.proposals == ()
    print('PASS partial acceptance and explicit undo: replay reads the receipt without restoring undone edits')


def first_turn(database, host_scope):
    """#2644: a traveler with no journey. The first travel turn gets an undated one (origin auto) with no
    Trip; the Trip itself exists only after the traveler accepts the proposal."""
    port = turn(database, 'm4-synthetic-demo-w0204', host_scope, ensure=False)
    engine = port.journey
    assert engine.store.read_snapshot() is None
    create = dict(op='create_trip', title='北京一日', days=[dict(theme='故宫', area='东城')], items=[dict(day=1, text='故宫')],
                  lodging=dict(area='东城', recommendations=[
                      dict(place=dict(state='unconfirmed', amap_id=None, name_zh=n, name_en=n, name_en_source=None,
                                      coordinate=None, coordinate_role=None, address=None, source=None))
                      for n in ('酒店甲', '酒店乙')]))
    plan = write_action(port.request, 'trip_save', '', 'trip:plan', dict(ops=[create]))
    assert perform(port, plan).state == 'proposed'
    snapshot = engine.store.read_snapshot()
    assert snapshot.journey.origin == 'auto' and snapshot.trip is None, snapshot
    assert len(snapshot.proposals) == 1
    assert perform(port, plan).state == 'proposed'   # the same turn again: no second journey or proposal
    assert len(engine.store.read_snapshot().proposals) == 1
    with engine.repository.transaction() as cur:
        cur.execute('SELECT count(*) FROM cj_journey')
        assert cur.fetchone() == (1,)
    app_accept(port, plan)
    assert engine.store.read_snapshot().trip.version == 1
    print('PASS first travel turn: auto journey without a Trip, saved only after the App accepts')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host-scope', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='w02-', dir='/tmp') as directory:
        root = Path(directory)
        with pg_suites.cluster('trip-save', port=55899, role='cj_trip_save_init', root=root/'pg', socket=root/'s') as config:
            with psycopg.connect(**config, autocommit=True) as db:
                migrations = migrate.load()
                migrate.up(db, migrations, migrations[-1]['version'])
            conninfo = root / 'connection.json'
            conninfo.write_text(json.dumps(config))
            database = LocalDatabase(conninfo)
            exercise(database, args.host_scope)
            replay(database, args.host_scope)
            first_turn(database, args.host_scope)


if __name__ == '__main__':
    main()
