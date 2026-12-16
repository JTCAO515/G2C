"""#2644: the new chain's journey read on a fresh restricted PG: scripts/pg_suites.py lio_trip_read.

Runtime SQL runs as cj_m1_runtime through the real LocalDatabase connection and a standard account scope. Synthetic data
only. The journey, its Trip and its trip facts are written through the App's own operations.
"""
import json
import os
from pathlib import Path
import sys

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from cj_agent.draft import trip_scope_for  # noqa: E402
from cj_api.lio_harness_trip import first_journey, hooks  # noqa: E402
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
    bare = snapshot(alice, now())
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

    def journeys(owner):
        with psycopg.connect(**config, autocommit=True) as conn:
            return conn.execute('SELECT journey_id,origin,state,trip_id IS NULL FROM cj_journey WHERE scope=%s',
                                (trip_scope_for(owner),)).fetchall()

    mine = journeys(alice)
    first_journey(database, bob, 'emergency', enabled=lambda: True)
    first_journey(database, bob, 'general', enabled=lambda: False)
    assert journeys(bob) == []
    first_journey(database, bob, 'general', enabled=lambda: True)
    made = journeys(bob)
    assert len(made) == 1 and made[0][1:3] == ('auto', 'active'), made
    first_journey(database, bob, 'food', enabled=lambda: True)
    first_journey(database, alice, 'general', enabled=lambda: True)
    assert journeys(bob) == made and journeys(alice) == mine
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT count(*) FROM cj_trip_record WHERE scope=%s', (trip_scope_for(bob),)).fetchone() == (0,)
    print('PASS first message about travel: one auto journey without a Trip; again, other rows and an existing journey change nothing')

    # An account that never had a Trip scope row (no Trip, no journey page opened) still gets its journey.
    carol = scope_for(ISSUER, 'm4-synthetic-demo-' + 'c' * 12)
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT count(*) FROM cj_trip_scope WHERE scope=%s', (trip_scope_for(carol),)).fetchone() == (0,)
    first_journey(database, carol, 'payment', enabled=lambda: True)
    assert [row[1:3] for row in journeys(carol)] == [('auto', 'active')]
    print('PASS an account without a Trip scope row gets its journey too')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
