"""#2690: isolated trip_save PG checks. Run with CJ_ENV=local and no PG* or LIBPQ* variables.

Default: two synthetic MESSAGE scopes compatible with 0068, restricted role and real scope binding.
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
from unittest.mock import patch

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


def turn(database, subject, host_scope):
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
    journey = store.ensure()
    engine = JourneyOps(store, key=b'synthetic-trip-save-pg-test-key-00001')
    request = TurnRequest('run-1', owner, 'message-1', '保存', 'zh', date(2026, 12, 12))
    return TripSavePort(request, engine, n=1, handles_as_of=journey.created_at)


def wish(port, text):
    return write_action(port.request, 'trip_save', text, 'trip:wishes', {'ops': [{'op': 'wish_add', 'text': text}]})


def exercise(database, host_scope):
    port = turn(database, 'm4-synthetic-demo-w0201', host_scope)
    action = wish(port, '景山')
    key = 'trip-ops-' + action.key[:32]
    engine = port.journey
    assert port.query(action).state == 'submitted_unknown'

    # The first response disappears AFTER the transaction committed. perform must only read from here.
    def lose_response(stage):
        if stage == 'return':
            engine.repository.guard = guard
            raise ConnectionResetError()

    guard = engine.repository.guard
    engine.repository.guard = lose_response
    with patch.object(engine, 'propose', wraps=engine.propose) as propose:
        try:
            pending = perform(port, action)
        except CompositionUnavailable as failure:
            engine.repository.guard = guard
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

    with patch.object(engine.repository, 'guard', revoke_after_conflict):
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
            exercise(LocalDatabase(conninfo), args.host_scope)


if __name__ == '__main__':
    main()
