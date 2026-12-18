"""#2644: edit_trip on a fresh restricted PG with a standard account scope: scripts/pg_suites.py lio_trip_edit.

A saved Trip, one edit_trip call as the new chain makes it, the status line the next turns read, and the traveler's
acceptance through the App's own operations. Synthetic data only; needs migration 0073.
"""
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lio_trip_save_pg as base  # noqa: E402
from cj_api import lio_harness_trip as trip  # noqa: E402
from cj_api.lio_harness.data import Stretch, ToolCall, TurnState, write_action  # noqa: E402
from cj_api.lio_harness.ports import perform  # noqa: E402
from cj_api.local_app import LocalDatabase  # noqa: E402


def main(config, conninfo):
    def one(sql, *args):
        with psycopg.connect(**config, autocommit=True) as conn:
            return conn.execute(sql, args).fetchall()

    database = LocalDatabase(conninfo, needs_context=True)
    port = base.turn(database, 'm4-synthetic-demo-edit00000001', True, ensure=False)
    owner = port.request.account
    create = dict(op='create_trip', title='北京一日', days=[dict(theme='故宫', area='东城')], items=[dict(day=1, text='故宫')],
                  lodging=dict(area='东城', recommendations=[
                      dict(place=dict(state='unconfirmed', amap_id=None, name_zh=n, name_en=n, name_en_source=None,
                                      coordinate=None, coordinate_role=None, address=None, source=None))
                      for n in ('酒店甲', '酒店乙')]))
    plan = write_action(port.request, 'trip_save', '', 'trip:plan', dict(ops=[create]))
    assert perform(port, plan).state == 'proposed'
    base.app_accept(port, plan)
    journeys = port.journey
    assert journeys.store.read_snapshot().trip.version == 1

    started = one('SELECT clock_timestamp()')[0][0]
    snapshot, _ = trip.hooks(database, enabled=lambda: True)
    shown = snapshot(owner, started)
    assert shown.version == '1' and any('d1.1' in line for line in shown.saved), shown
    state = TurnState(trip=shown, stretch=Stretch('message-2', started, 0))
    request = replace(port.request, run_id='run-2', message_id='message-2', text='改个名字叫北京慢游')
    read = trip.write_reader(database, enabled=lambda: True)
    assert read(owner, ('run-2',)) == ()

    def edit(asked, ops):
        run = SimpleNamespace(begun=0)
        result = trip.edit_trip(database, run, ToolCall('c', 'edit_trip', json.dumps(dict(ops=ops))), asked, state)
        return run.begun, result

    begun, result = edit(request, [dict(op='rename_trip', title='北京慢游')])
    assert begun == 1 and result.ok and result.content == trip.PROPOSED, result
    assert journeys.store.read_snapshot().trip.version == 1
    stored = one("SELECT message_scope,run_id,status FROM cj_trip_ops_proposal WHERE status='pending'")
    assert stored == [(owner, 'run-2', 'pending')], stored
    print('PASS an edit_trip call stores one pending proposal under the standard scope; the Trip has not changed')

    _, again = edit(replace(request, run_id='run-3'), [dict(op='rename_trip', title='另一个名字')])
    assert again.ok and again.content == trip.PROPOSED, again
    assert one("SELECT count(*) FROM cj_trip_ops_proposal WHERE status='pending'") == [(1,)]
    print('PASS the same message again, with other words from the model, makes no second proposal')

    lines = read(owner, ('run-2',))
    assert [(line.kind, line.state) for line in lines] == [('trip_save', 'proposed')], lines
    other = base.turn(database, 'm4-synthetic-demo-edit00000002', True)
    assert read(other.request.account, ('run-2',)) == ()
    print('PASS the next turn reads it as a proposal that waits; another account reads none')

    action = write_action(request, 'trip_save', '', trip.EDIT_TARGET, {})
    base.app_accept(replace(port, request=request), action)
    assert journeys.store.read_snapshot().trip.version == 2
    assert [(line.kind, line.state) for line in read(owner, ('run-2',))] == [('trip_save', 'done')]
    _, decided = edit(request, [dict(op='rename_trip', title='北京慢游')])
    assert decided.ok and decided.content == trip.ACCEPTED, decided
    print('PASS only the traveler\'s acceptance changes the Trip; the status line then says done')

    refused = replace(request, run_id='run-4', message_id='message-4')
    _, missing = edit(refused, [dict(op='remove_item', item='d9.9')])
    assert not missing.ok and missing.content.startswith(trip.NOT_SAVED), missing
    assert one("SELECT count(*) FROM cj_trip_ops_proposal WHERE run_id='run-4'") == [(0,)]
    for text in (result.content, missing.content):
        for identifier in ('trip-ops-', owner, journeys.scope):
            assert identifier not in text
    print('PASS a handle that is not on the trip proposes nothing, and no identifier reaches the model')

    # A late edit shown for this journey cannot land on the traveler's next one, and cannot bring a journey back after
    # the next one ends. The old status line is not read against the new journey either.
    store = journeys.store
    first = store.read_snapshot().journey.journey_id
    other = store.start_new('app-edit-start-new')
    assert other.journey_id != first
    made = journeys.apply(dict(client_action_id='app-edit-elsewhere', journey_id=other.journey_id, trip_id=None,
                               expected_version=0, ops=[dict(create, title='新行程')]))
    assert made.state == 'saved', made
    before = store.read_snapshot()
    late = replace(request, run_id='run-5', message_id='message-5', text='加个想去')
    _, moved = edit(late, [dict(op='wish_add', text='旧行程的愿望')])
    after = store.read_snapshot()
    assert not moved.ok and moved.content != trip.PROPOSED, moved
    assert after.journey.journey_id == other.journey_id and after.trip.content == before.trip.content
    assert not after.wishes and not after.proposals, after
    assert one("SELECT count(*) FROM cj_trip_ops_proposal WHERE run_id='run-5'") == [(0,)]
    assert read(owner, ('run-2',)) == (), read(owner, ('run-2',))
    print('PASS an edit shown for an earlier journey proposes nothing on the next one and its status is not carried over')

    store.end(other.journey_id, 'user_ended', 'app-edit-end')
    later = replace(request, run_id='run-6', message_id='message-6', text='再加个想去')
    _, ended = edit(later, [dict(op='wish_add', text='晚到的愿望')])
    assert not ended.ok and ended.content != trip.PROPOSED, ended
    assert store.read_snapshot() is None
    assert one("SELECT count(*) FROM cj_trip_ops_proposal WHERE run_id='run-6'") == [(0,)]
    print('PASS a late edit after the traveler ended the journey does not open another one')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
