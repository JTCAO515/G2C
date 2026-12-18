"""#2690 boxes 3 and 4 with a standard account on a fresh restricted PG: scripts/pg_suites.py lio_trip_writes.

On top of the edit_trip wiring of #2644 (migration 0073), against the real proposal store:
- box 3: a proposal that was stored while its reply was lost is found by its original action and not submitted again,
  and "your trip is updated" passes the answer check only when the status line read from the store says done;
- box 4: no internal identifier of any of these writes is in any of the seven sections, the messages or the tool results
  the model reads, with a proposal waiting, accepted, and past its expiry (declined and superseded are not run here).
Synthetic data only; no model and no network.
"""
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lio_trip_save_pg as base  # noqa: E402
from cj_api import lio_harness_trip as trip  # noqa: E402
from cj_api.lio_harness import checks, context  # noqa: E402
from cj_api.lio_harness.data import Draft, HistoryTurn, Stretch, ToolCall, TurnState, write_action  # noqa: E402
from cj_api.lio_harness.intents import BY_KEY  # noqa: E402
from cj_api.lio_harness.ports import perform  # noqa: E402
from cj_api.lio_harness.router import Route  # noqa: E402
from cj_api.local_app import LocalDatabase  # noqa: E402
from cj_trip.journey import handles  # noqa: E402
from cj_trip.journey_ops import JourneyOps  # noqa: E402

CLAIMS = ('I have updated your trip.', '我已经改好你的行程了。')


def main(config, conninfo):
    def rows(sql, *args):
        with psycopg.connect(**config, autocommit=True) as conn:
            return conn.execute(sql, args).fetchall()

    database = LocalDatabase(conninfo, needs_context=True)
    port = base.turn(database, 'm4-synthetic-demo-write0000001', True, ensure=False)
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
    snapshot, changes = trip.hooks(database, enabled=lambda: True)
    read = trip.write_reader(database, enabled=lambda: True)
    # The chat segment opens here: whatever the traveler accepts later reaches section 6 as a change, as on the host.
    opened = rows('SELECT clock_timestamp()')[0][0]

    def message(number, text='改个名字'):
        return replace(port.request, run_id=f'run-write-{number}', message_id=f'message-write-{number}', text=text)

    def state_for(request, runs):
        started = rows('SELECT clock_timestamp()')[0][0]
        return TurnState(trip=snapshot(owner, started), writes=read(owner, runs), updates=changes(owner, started, 'zh'),
                         history=(HistoryTurn('traveler', '把名字改一下'), HistoryTurn('lio', '好的。')),
                         stretch=Stretch('stretch-write', started, 1))

    def edit(request, title, state):
        run = SimpleNamespace(begun=0)
        call = ToolCall('c', 'edit_trip', json.dumps(dict(ops=[dict(op='rename_trip', title=title)])))
        return trip.edit_trip(database, run, call, request, state)

    def stopped(request, state):
        route = Route(BY_KEY['general'])
        return [bool(tuple(checks.write_claims(Draft(claim), request, state, route, ()))) for claim in CLAIMS]

    def identifiers(*requests):
        found = {owner, journeys.scope, 'trip-ops-'}
        for request in requests:
            found |= {request.run_id, request.message_id, write_action(request, 'trip_save', '', trip.EDIT_TARGET, {}).key}
        found |= {write_action(request, 'trip_save', '', trip.EDIT_TARGET, {}).key[:32] for request in requests}
        found |= {port.request.run_id, port.request.message_id, plan.key, plan.key[:32]}
        with journeys.repository.transaction() as cur:
            # The item and wish ids section 4 turns into d1.1 / w1 handles: those must not reach the model either.
            journey = journeys.store.active_in(cur)
            found |= set(handles(journeys.store.snapshot_in(cur, journey, None)).values())
        for row in rows('SELECT proposal_id,journey_id,trip_id,lio_action_id,ops_sha256,base_sha256 '
                        'FROM cj_trip_ops_proposal WHERE scope=%s', journeys.scope):
            found |= {str(value) for value in row if value}
        return found

    def scanned(request, state, results, *requests):
        assembled = context.assemble(request, state, Route(BY_KEY['general']), (trip.edit_tool(),))
        assert [section.number for section in assembled.sections] == ['1', '2', '3', '4', '5a', '5', '6', '7']
        everything = json.dumps([[section.text for section in assembled.sections], list(assembled.messages), list(results)],
                                ensure_ascii=False, default=str)
        # Section 4 must hold the trip: an empty one would make the scan below pass without reading anything.
        assert state.trip is not None and '北京' in assembled.sections[3].text, assembled.sections[3].text
        hidden = identifiers(request, *requests)
        assert len(hidden) >= 6, hidden
        leaked = sorted(value for value in hidden if value in everything)
        assert not leaked, leaked
        # Shortened or reshaped ids are not in `hidden`: no id-like string may reach the model at all.
        shaped = sorted({match.group(0) for pattern in (checks._UUID, checks._HEX) for match in pattern.finditer(everything)})
        assert not shaped, shaped

    none = message(0)
    before = state_for(none, ())
    assert before.writes == () and stopped(none, before) == [True, True]
    scanned(none, before, ())
    print('PASS with no write at all a claim that the trip was changed is stopped', flush=True)

    # The proposal commits and its reply is lost on the way back.
    lost = message(1)
    real, calls = JourneyOps.propose, []

    def propose_then_drop(self, *args, **kwargs):
        calls.append(kwargs.get('action_id'))
        made = real(self, *args, **kwargs)
        if len(calls) == 1:
            raise ConnectionResetError('synthetic: the reply was lost after the commit')
        return made

    with patch.object(JourneyOps, 'propose', propose_then_drop):
        first = edit(lost, '北京慢游', state_for(lost, ()))
        stored = rows('SELECT proposal_id,status FROM cj_trip_ops_proposal WHERE run_id=%s', lost.run_id)
        assert len(calls) == 1 and [status for _, status in stored] == ['pending'], (calls, stored)
        # The same call already answers from the original action: unknown outcome, then a query, no second submit.
        assert first.ok and first.content == trip.PROPOSED, first
        again = edit(replace(lost, run_id='run-write-1-again'), '另一个名字', state_for(lost, ()))
    assert len(calls) == 1, ('the original action must be read, not submitted again', calls)
    assert rows('SELECT count(*) FROM cj_trip_ops_proposal WHERE scope=%s AND status=%s', journeys.scope, 'pending') == [(1,)]
    assert again.ok and again.content == trip.PROPOSED, again
    print('PASS a proposal whose reply was lost is found by its original action; it is submitted once', flush=True)

    waiting = state_for(lost, (lost.run_id,))
    assert [write.state for write in waiting.writes] == ['proposed'], waiting.writes
    assert stopped(lost, waiting) == [True, True]
    scanned(lost, waiting, (first.content, again.content))
    print('PASS while the proposal waits for the traveler the claim is stopped, and no identifier reaches the model', flush=True)

    action = write_action(lost, 'trip_save', '', trip.EDIT_TARGET, {})
    base.app_accept(replace(port, request=lost), action)
    done = state_for(lost, (lost.run_id,))
    assert [write.state for write in done.writes] == ['done'], done.writes
    assert any('北京慢游' in line for line in done.updates), ('the accepted rename reaches section 6', done.updates)
    assert stopped(lost, done) == [False, False]
    decided = edit(lost, '北京慢游', done)
    assert decided.ok and decided.content == trip.ACCEPTED, decided
    scanned(lost, done, (decided.content,))
    print('PASS only after the traveler accepts does the status line say done and the claim pass', flush=True)

    refused = message(2)
    made = edit(refused, '北京快游', state_for(refused, ()))
    assert made.ok, made
    with psycopg.connect(**config, autocommit=True) as conn:
        with conn.transaction():
            # The 30 minutes are the database's own (0068): end them here instead of waiting.
            conn.execute('ALTER TABLE cj_trip_ops_proposal DISABLE TRIGGER USER')
            assert conn.execute('UPDATE cj_trip_ops_proposal SET expires_at=clock_timestamp() WHERE run_id=%s',
                                (refused.run_id,)).rowcount == 1
            conn.execute('ALTER TABLE cj_trip_ops_proposal ENABLE TRIGGER USER')
    lapsed = state_for(refused, (refused.run_id,))
    assert [write.state for write in lapsed.writes] == ['failed'], lapsed.writes
    assert stopped(refused, lapsed) == [True, True]
    scanned(refused, lapsed, (made.content,), lost)
    print('PASS a proposal that ran out of time reads as failed, the claim is stopped, and no identifier reaches the model',
          flush=True)


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
