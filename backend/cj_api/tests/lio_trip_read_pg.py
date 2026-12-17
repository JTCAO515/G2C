"""#2644: the new chain's journey read on a fresh restricted PG: scripts/pg_suites.py lio_trip_read.

Runtime SQL runs as cj_m1_runtime through the real LocalDatabase connection and a standard account scope. Synthetic data
only. The journey, its Trip and its trip facts are written through the App's own operations.
"""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from cj_agent.draft import trip_scope_for  # noqa: E402
from cj_api.lio_harness.context import assemble  # noqa: E402
from cj_api.lio_harness.data import TurnRequest, TurnState  # noqa: E402
from cj_api.lio_harness.gate import safety_gate  # noqa: E402
from cj_api.lio_harness.router import route_intent  # noqa: E402
from cj_api.lio_harness_trip import hooks  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, local_confirmation, scope_for  # noqa: E402
from cj_message.needs_binding import needs_scope_for  # noqa: E402
from cj_trip.journey import JourneyConfirm, JourneyStore  # noqa: E402
from cj_trip.journey_ops import JourneyOps  # noqa: E402
from cj_trip.postgres import Repository  # noqa: E402


def main(config, conninfo):
    def now():
        with psycopg.connect(**config, autocommit=True) as conn:
            return conn.execute('SELECT clock_timestamp()').fetchone()[0]

    def counts():
        with psycopg.connect(**config, autocommit=True) as conn:
            return conn.execute('SELECT (SELECT count(*) FROM cj_journey),(SELECT count(*) FROM cj_trip_record),'
                                '(SELECT count(*) FROM cj_trip_ops_basis),(SELECT count(*) FROM cj_needs_revision)').fetchone()

    database = LocalDatabase(conninfo, needs_context=True)
    alice, bob = (scope_for(ISSUER, 'm4-synthetic-demo-' + c * 12) for c in 'ab')
    for owner in (alice, bob):
        database.provision(owner)
    snapshot, changes = hooks(database, enabled=lambda: True)

    before = now()
    empty = snapshot(alice, before)
    assert empty.saved == ('还没有进行中的出行。',) and empty.preview == () and empty.version is None, empty
    assert changes(alice, before, 'zh') == () and counts()[0] == 0
    print('PASS no journey: said so, and reading creates none')

    repository = Repository(lambda: database.connect(alice), trip_scope_for(alice),
                            confirm=JourneyConfirm(local_confirmation), structured=True, calendar=True, rich=True)
    store = JourneyStore(repository)
    ops = JourneyOps(store, key=b'synthetic-trip-read-pg-test-key-000001', verify_place=lambda place: True,
                     needs_scope=needs_scope_for(alice))
    journey = store.ensure()
    assert snapshot(alice, before).saved == ('还没有进行中的出行。',)
    bare_at = now()
    bare = snapshot(alice, bare_at)
    for line in ('行程：还没有。', '抵达：未知', '离开：未知', '人数：未知', '节奏：未知', '已定的安排（住宿、城际交通等）：没看到记录'):
        assert line in bare.saved, (line, bare.saved)
    print('PASS a journey with nothing filled in: every trip fact is written as unknown')

    known = lambda value: dict(state='known', value=value)
    missing = dict(state='missing')
    arrival = dict(date=known('2027-03-01'), time=known('14:30'), timezone=known('Asia/Shanghai'), place=known('北京'))
    hotel = dict(item_id='hotel-1', kind='hotel', description='王府井的酒店', applies_to=['party'], locked=known(True),
                 start=dict(date=known('2027-03-01'), time=missing, timezone=missing, place=missing),
                 end=dict(date=known('2027-03-04'), time=missing, timezone=missing, place=missing),
                 booking_status=known('booked'))
    result = ops.apply(dict(client_action_id='app-read-1', journey_id=journey.journey_id, trip_id=journey.trip_id,
                            expected_version=0, expected_needs_version=0,
                            ops=[dict(op='set_fact', field='party_size', value=known(3)),
                                 dict(op='set_fact', field='arrival', value=arrival),
                                 dict(op='fixed_item_upsert', item=hotel)]))
    assert result.state == 'saved', result
    filled_at = now()
    filled = snapshot(alice, filled_at)
    text = '\n'.join(filled.saved)
    for part in ('2027-03-01', '北京', '人数：3', '王府井的酒店', '已订', '离开：未知'):
        assert part in text, (part, text)
    for identifier in ('hotel-1', journey.journey_id, alice, trip_scope_for(alice)):
        assert identifier not in text, identifier
    print('PASS dates, city, hotel and party size from the trip page are read; no internal id in the lines')

    assert snapshot(alice, filled_at) == filled
    result = ops.apply(dict(client_action_id='app-read-2', journey_id=journey.journey_id, trip_id=journey.trip_id,
                            expected_version=0, expected_needs_version=1,
                            ops=[dict(op='set_fact', field='party_size', value=known(4))]))
    assert result.state == 'saved', result
    assert snapshot(alice, filled_at) == filled
    assert '人数：4' in snapshot(alice, now()).saved
    since = changes(alice, filled_at, 'en')
    assert len(since) == 1 and '人数' in since[0] and '4' in since[0], since
    print('PASS as of the stretch start the section does not move; a later App edit arrives as a change line')

    held = counts()
    other = snapshot(bob, now())
    assert other.saved == ('还没有进行中的出行。',) and changes(bob, before, 'zh') == ()
    snapshot(alice, now()), changes(alice, before, 'zh')
    assert counts() == held
    print('PASS another account sees none of it, and reading wrote nothing')

    def propose(n, text, engine):
        made = engine.propose(run_id='read', n=n, message_scope='m-read', ops=[dict(op='wish_add', text=text)])
        assert made.state == 'proposed', made
        return made.proposal_ref

    start = now()
    declined = propose(1, '景山', ops)
    assert ops.decline(dict(client_action_id='app-read-3', journey_id=journey.journey_id,
                            proposal_ref=declined)).state == 'saved'
    lapsing = propose(2, '北海', ops)
    waiting = changes(alice, start, 'zh')
    assert not any('已过期' in line for line in waiting), waiting
    assert any('没有采用' in line and '景山' in line for line in waiting), waiting
    with psycopg.connect(**config, autocommit=True) as conn:
        # The 30 minutes are the database's own (0068): end them here instead of waiting.
        with conn.transaction():
            conn.execute('ALTER TABLE cj_trip_ops_proposal DISABLE TRIGGER USER')
            assert conn.execute('UPDATE cj_trip_ops_proposal SET expires_at=clock_timestamp() WHERE proposal_id=%s',
                                (lapsing,)).rowcount == 1
            conn.execute('ALTER TABLE cj_trip_ops_proposal ENABLE TRIGGER USER')
    after = changes(alice, start, 'zh')
    assert [line for line in after if '已过期' in line] == [line for line in after if '已过期' in line and '北海' in line], after
    assert sum('已过期' in line for line in after) == 1, after
    assert not any('已过期' in line for line in changes(alice, now(), 'zh'))
    print('PASS a declined proposal and one that ran out of time each get a line; a waiting one gets none')

    # ADR-0014 §8: the segment is still open. The hooks must not restore what the App has removed,
    # even from an earlier change or a proposal. Inspect the messages actually assembled for the model.
    def messages(at):
        request = TurnRequest('read', alice, 'm-read', '我的行程？', 'zh', at.date())
        state = TurnState(trip=snapshot(alice, at), updates=changes(alice, at, 'zh'))
        route = route_intent(request, state, safety_gate(request, state))
        return '\n'.join(m['content'] for m in assemble(request, state, route, ()).messages)

    def edit(n, operations, **versions):
        result = ops.apply(dict(client_action_id=f'app-clear-{n}', journey_id=journey.journey_id,
                                trip_id=journey.trip_id, expected_version=0, ops=operations, **versions))
        assert result.state == 'saved', result
        return result.diff

    first, kept = edit(1, [dict(op='wish_add', text='甲地遗迹'), dict(op='wish_add', text='乙地遗迹')])
    proposal = ops.propose(run_id='earlier', n=1, message_scope='m-read', ops=[
        dict(op='wish_remove', wish='w1'), dict(op='set_fact', field='arrival', value=dict(arrival, time=missing))])
    assert proposal.state == 'proposed', proposal
    segment = now()
    visible = messages(segment)
    assert '甲地遗迹' in visible and '北京' in visible and '王府井的酒店' in visible and 'Preview, not saved' in visible
    late, = edit(2, [dict(op='wish_add', text='丙地遗迹')])
    assert '丙地遗迹' in messages(segment)
    edit(3, [dict(op='wish_remove', wish=first['item']), dict(op='wish_remove', wish=late['item']),
             dict(op='set_fact', field='arrival', value=dict(arrival, place=missing)),
             dict(op='fixed_item_remove', item_id='hotel-1')], expected_needs_version=2)
    removed = ('甲地遗迹', '丙地遗迹', '北京', '王府井的酒店')
    for at in (segment, bare_at):
        sent = messages(at)
        assert not any(value in sent for value in removed), sent
        assert '乙地遗迹' in sent and '2027-03-01' in sent, sent
    assert '- w2 乙地遗迹' in messages(segment), 'deleting w1 must not renumber handles in the same stretch'
    with patch.object(JourneyStore, 'changes_since', side_effect=RuntimeError('unavailable')):
        sent = messages(segment)
        assert '乙地遗迹' in sent and not any(value in sent for value in removed), sent
    edit(4, [dict(op='set_fact', field='arrival', value=dict(arrival, place=known('上海')))],
         expected_needs_version=3)
    sent = messages(segment)
    assert '上海' in sent and not any(value in sent for value in removed), sent
    with patch.object(JourneyOps, '_visibility', side_effect=RuntimeError('unavailable')):
        sent = messages(segment)
        assert 'Saved trip:' not in sent and 'Noted during this chat:' not in sent, sent
    assert store.read_snapshot(as_of=segment).wishes[0].wish_id == first['item']
    assert store.read_snapshot().wishes[0].wish_id == kept['item']
    print('PASS removed wishes, cleared event place and removed hotel stay out of the assembled prompt, '
          'including proposals, changes and a failed change read; visible handles keep their numbers')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
