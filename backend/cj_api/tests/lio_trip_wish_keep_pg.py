"""#2211 and #2426 on the new chain, fresh restricted PG, standard account scope: scripts/pg_suites.py lio_trip_wish_keep.

#2211: something the traveler wants but has no day for becomes a pending wish_add, and after they confirm it in the App it
is read back from the server, also by a new connection; another account reads nothing.
#2426: a re-plan that would drop several items the traveler settled, without them naming those, proposes nothing.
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
    port = base.turn(database, 'm4-synthetic-demo-keep00000001', True, ensure=False)
    owner, journeys = port.request.account, port.journey
    create = dict(op='create_trip', title='北京三点', days=[dict(theme='城内', area='东城')],
                  items=[dict(day=1, text=name) for name in ('故宫', '景山', '北海')],
                  lodging=dict(area='东城', recommendations=[
                      dict(place=dict(state='unconfirmed', amap_id=None, name_zh=n, name_en=n, name_en_source=None,
                                      coordinate=None, coordinate_role=None, address=None, source=None))
                      for n in ('酒店甲', '酒店乙')]))
    plan = write_action(port.request, 'trip_save', '', 'trip:plan', dict(ops=[create]))
    assert perform(port, plan).state == 'proposed'
    base.app_accept(port, plan)
    before = journeys.store.read_snapshot()
    assert before.trip.version == 1 and set(before.origins.values()) == {'user'}, before

    def edit(n, text, ops):
        started = one('SELECT clock_timestamp()')[0][0]
        request = replace(port.request, run_id=f'run-{n}', message_id=f'message-{n}', text=text)
        state = TurnState(stretch=Stretch(request.message_id, started, 0))
        result = trip.edit_trip(database, SimpleNamespace(begun=0),
                                ToolCall('c', 'edit_trip', json.dumps(dict(ops=ops))), request, state)
        return request, result

    def rows(n):
        return one('SELECT count(*) FROM cj_trip_ops_proposal WHERE run_id=%s', f'run-{n}')[0][0]

    swap = [dict(op='replace_item', item='d1.1', text='天坛'), dict(op='replace_item', item='d1.2', text='前门')]
    for n, text in ((2, '重新帮我出一版行程'), (3, 'Plan my trip again'), (4, '把故宫之外的行程重新排一下')):
        _, kept = edit(n, text, [*swap, dict(op='replace_item', item='d1.3', text='什刹海')])
        assert not kept.ok and kept.content == trip.NOT_SAVED + trip.KEEP, (text, kept)
        assert rows(n) == 0
    assert journeys.store.read_snapshot().trip.content == before.trip.content
    print('PASS #2426 a re-plan that would replace two settled items the traveler did not name proposes nothing')

    _, named = edit(5, '把故宫和景山换成天坛和前门', swap)
    assert named.ok and rows(5) == 1, named
    _, single = edit(6, '第三个换一个', [dict(op='replace_item', item='d1.3', text='什刹海')])
    assert single.ok and rows(6) == 1, single
    _, added = edit(7, '行程里再加一个钟鼓楼', [dict(op='add_item', day=1, text='钟鼓楼')])
    assert added.ok and rows(7) == 1, added
    assert journeys.store.read_snapshot().trip.content == before.trip.content
    print('PASS #2426 items the traveler names, one item pointed at, and additions are proposed as before')

    request, wished = edit(8, '颐和园想去，还没定哪天，放进行程里备着', [dict(op='wish_add', text='颐和园')])
    assert wished.ok and wished.content == trip.PROPOSED, wished
    assert journeys.store.read_snapshot().wishes == ()
    print('PASS #2211 a place with no day yet is a pending wish_add; nothing is stored as a wish before confirmation')

    action = write_action(request, 'trip_save', '', trip.EDIT_TARGET, {})
    base.app_accept(replace(port, request=request), action)
    after = journeys.store.read_snapshot()
    assert [wish.text for wish in after.wishes] == ['颐和园'] and after.trip.content == before.trip.content
    snapshot, _ = trip.hooks(LocalDatabase(conninfo, needs_context=True), enabled=lambda: True)
    reread = snapshot(owner, one('SELECT clock_timestamp()')[0][0])
    assert any('w1' in line and '颐和园' in line for line in reread.saved), reread
    other = base.turn(database, 'm4-synthetic-demo-keep00000002', True)
    assert not any('颐和园' in line for line in snapshot(other.request.account, one('SELECT clock_timestamp()')[0][0]).saved)
    print('PASS #2211 after confirmation the wish is read back on a new connection, the Trip is unchanged, another account sees none')

    # The duplicate message still owns its original proposal even if the new model call would be refused.
    _, replay = edit(7, '行程里再加一个钟鼓楼', swap)
    assert replay.ok and replay.content == trip.PROPOSED and rows(7) == 1
    assert journeys.store.read_snapshot().trip.content == before.trip.content
    print('PASS an unnamed replacement on replay cannot invalidate an existing proposal')

    # An old model call may return after a user switches or ends a journey. Even an op without handles
    # must not write to the next journey or recreate an ended one.
    at = one('SELECT clock_timestamp()')[0][0]
    held = TurnState(trip=snapshot(owner, at), stretch=Stretch('held', at, 0))
    fresh = journeys.store.start_new('app-new-journey')
    read = trip.write_reader(database, enabled=lambda: True)
    assert read(owner, ('run-7', 'run-8')) == ()
    call = ToolCall('late', 'edit_trip', json.dumps(dict(ops=[dict(op='wish_add', text='天坛')])))
    for n in (9, 10):
        late = replace(port.request, run_id=f'run-{n}', message_id=f'message-{n}', text='先记在想去')
        status = trip.edit_trip(database, SimpleNamespace(begun=0), call, late, held)
        assert not status.ok and status.content.startswith(trip.NOT_SAVED) and rows(n) == 0
        if n == 9:
            untouched = journeys.store.read_snapshot()
            assert untouched.journey.journey_id == fresh.journey_id and not untouched.proposals and not untouched.wishes
            journeys.store.end(fresh.journey_id, 'user_ended', 'app-finish')
    assert journeys.store.read_snapshot() is None
    print('PASS switching hides old status and rejects late proposals; ending does not recreate a journey')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
