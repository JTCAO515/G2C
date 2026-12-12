"""#2737: three days, one closed sight, one bounded edit_trip correction, real confirmation."""
from datetime import date
import json
import os
from pathlib import Path
import time

from cj_feasibility.plan_check import FactValues, check_plan
from cj_trip.domain import Action, Proposal, packed
from cj_trip.journey import JourneyConfirm, JourneyStore
from cj_trip.journey_ops import JourneyOps
from cj_trip.journey_tool import tool_result
from cj_trip.postgres import Repository
from journey_ops_pg import HOTEL, ISSUER, KEY, LocalDatabase, local_confirmation, scope_for, trip_scope_for


def test_repair_on_private_pg():
    # The legacy trip database has no journeys. Use the full migration chain and the restricted runtime role.
    import pg_suites
    assert pg_suites._fresh_runtime_check('f5repair', 55897, 'cj2737_repair',
                                          f'/tmp/cj2737-{os.getpid()}', __file__) == 0


def facts(topic, item):
    if topic == 'closed':
        return FactValues('test.closed', dict(closed_weekdays=(1,) if item['text'] == '闭馆点' else ()))
    if topic == 'hours':
        return FactValues('test.hours', dict(opens='08:00', closes='18:00'))
    if topic == 'booking':
        return FactValues('test.booking', dict(requirement='not_required'))


def six_checks(repo):
    """Two synthetic legacy Trips through the local repository, with synthetic transit times."""
    from test_trip_ops import doc4

    for bad in (False, True):
        trip_id = 'trip-negative' if bad else 'trip-positive'
        plan = doc4([[('a', '甲', '09:00', '11:00'), ('b', '乙', '10:30' if bad else '12:00', '13:00')],
                     [('c', '丙', '09:00', '11:00'), ('d', '丁', '11:15' if bad else '12:00', '13:00')],
                     [('e', '戊', '14:00', '15:00')]], start_date='2027-03-14')
        for leg in plan['legs']:
            leg.update(state='estimated', mode='transit', duration_seconds=1800, distance_m=1000,
                       source=dict(provider='amap', kind='route', reference='synthetic', sha256='1' * 64))
        proposal = Proposal('p-' + trip_id, trip_id, 0, 'needs-manual.2', int(time.time()) + 3600, packed(plan))
        digest = repo.publish(proposal)
        repo.act(Action('a-' + trip_id, 'accept', 'p-' + trip_id, digest, 'ref'))
        stored = json.loads(repo.detail(trip_id).content)
        assert packed(stored) == packed(plan)
        cards = dict(hours=dict(opens='10:00' if bad else '08:00', closes='18:00'),
                     booking=dict(requirement='required', window_days=7, min_lead_days=5 if bad else 1),
                     closed=dict(closed_weekdays=(1,) if bad else ()),
                     last_service=dict(last_service='11:10' if bad else '11:20'))
        result = check_plan(stored, today=date(2027, 3, 12),
                            facts=lambda topic, item: FactValues('test.' + topic, cards[topic]))
        expected = {'overlap', 'transfer', 'hours', 'booking', 'closed', 'last_service'}
        assert set(result.checked) == expected and not result.unverified
        assert {f.check for f in result.conflicts} == (expected if bad else set()), result
    print('PASS six checks on two PG readbacks, all six positive and all six negative')


def exercise(conninfo):
    database = LocalDatabase(conninfo)
    owner = scope_for(ISSUER, 'm4-synthetic-demo-journeyops37')
    database.provision(owner)
    repo = Repository(lambda: database.connect(owner), trip_scope_for(owner), confirm=JourneyConfirm(local_confirmation),
                      structured=True, calendar=True, rich=True)
    six_checks(repo)
    store = JourneyStore(repo)
    store.ensure()
    closed_card = facts('closed', dict(text='闭馆点'))

    def current_facts(topic, item):
        if topic == 'closed' and item['text'] == '闭馆点':
            return closed_card
        return facts(topic, item)

    ops = JourneyOps(store, key=KEY, plan_facts=current_facts)
    create = dict(op='create_trip', title='三日行程', start_date='2027-03-14',
                  days=[dict(theme=f'第{day}天', area='东城') for day in (1, 2, 3)],
                  items=[dict(day=day, text=f'地点{day}-{hour}', start=f'{hour:02}:00', end=f'{hour+1:02}:00')
                         for day in (1, 2, 3) for hour in (9, 12, 15)],
                  lodging=dict(area='东城', recommendations=[HOTEL('酒店甲'), HOTEL('酒店乙')]))

    def accept(proposal, action):
        ref = proposal.proposal_ref
        signed = ops.confirmation(jid, ref)
        return ops.accept(dict(client_action_id=action, journey_id=jid, proposal_ref=ref, op_ids=None,
                               confirmation=signed.confirmation))

    # A fresh draft is resubmitted as a whole, with no item handles yet.
    def draft(n, *updates):
        specs = create['items'].copy()
        for index, text in updates:
            specs[index] = dict(specs[index], text=text)
        return ops.propose(run_id='draft', n=n, message_scope='m-37', ops=[dict(create, items=specs)])

    first_draft = draft(1, (4, '闭馆点'))
    assert 'items[4] closed_on_date' in tool_result(first_draft)
    assert draft(2, (4, '开放点'), (7, '无关修改')).reason == 'out_of_scope'
    assert draft(2, (4, '开放点')).state == 'proposed'
    assert store.read_snapshot().trip is None
    jid = store.start_new('app-next').journey_id
    print('PASS initial draft repair confined to one input item')

    initial = ops.propose(run_id='initial', n=1, message_scope='m-37', ops=[create])
    assert initial.state == 'proposed' and initial.feasibility['state'] == 'checked', initial
    assert {f.day_index for f in initial.feasibility['findings'] if f.code == 'transfer_unverified'} == {1, 2, 3}
    assert not any(f.level == 'conflict' for f in initial.feasibility['findings'])
    assert accept(initial, 'app-initial').state == 'saved'
    before = store.read_snapshot()
    assert before.trip.version == 1
    print('PASS three-day check, unconfirmed transfers remain unverified')

    def suggest(n, *changes):
        return ops.propose(run_id='repair', n=n, message_scope='m-37', ops=list(changes))

    closed = dict(op='replace_item', item='d2.2', text='闭馆点')
    alternative = dict(closed, text='开放点')
    first = suggest(1, closed)
    assert first.state == 'proposed' and first.feasibility['state'] == 'checked', first
    conflicts = [f for f in first.feasibility['findings'] if f.level == 'conflict']
    assert [(f.day_index, f.code, f.item_ids) for f in conflicts] == [(2, 'closed_on_date', (first.diff[0]['item'],))]
    text = tool_result(first)
    assert 'd2.2 closed_on_date (conflict)' in text and 'transfer_unverified (unverified)' in text
    assert all(value not in text for value in (first.proposal_ref, first.action_id, first.diff[0]['item'],
                                                first.diff[0]['replaced'], 'test.closed'))
    assert 'feasibility' not in first.wire()
    assert store.read_snapshot().trip == before.trip
    print('PASS day 2 conflict, no Trip commit')
    # Same run and resolver, but the original card disappears, expires, or now says open on Monday.
    original_card = closed_card
    for closed_card in (None, FactValues('test.closed', {}), FactValues('test.closed', dict(closed_weekdays=()))):
        escaped = suggest(2, alternative, dict(op='remove_item', item='d1.1'))
        assert (escaped.state, escaped.reason) == ('not_saved', 'out_of_scope'), (closed_card, escaped.state)
        assert ops.query(escaped.action_id) is None
        unchanged = store.read_snapshot()
        assert unchanged.trip == before.trip and len(unchanged.document['items']) == 9
        assert [p.proposal_id for p in unchanged.proposals] == [first.proposal_ref]
    closed_card = original_card
    # A new service instance sees the same number of conflicts, but on a different item.
    def shifted(topic, item):
        if topic == 'closed':
            return original_card if item['id'] == before.document['items'][3]['id'] else None
        return facts(topic, item)

    restarted = JourneyOps(store, key=KEY, plan_facts=shifted)
    drift = restarted.propose(run_id='repair', n=2, message_scope='m-37',
                              ops=[closed, dict(op='remove_item', item='d2.1')])
    assert (drift.state, drift.reason) == ('not_saved', 'out_of_scope')
    assert restarted.query(drift.action_id) is None and store.read_snapshot().trip == before.trip
    print('PASS missing, expired, changed or shifted evidence never expands the original repair scope')

    for extra in (dict(op='remove_item', item='d1.1'), dict(op='remove_item', item='d3.3'),
                  dict(op='set_time', item='d2.1', start='08:00'), dict(op='rename_trip', title='别的行程')):
        bad = suggest(2, alternative, extra)
        assert (bad.state, bad.reason) == ('not_saved', 'out_of_scope'), (extra, bad)
        assert ops.query(bad.action_id) is None
        assert '冲突范围' in json.loads(tool_result(bad))['reason']
    assert suggest(2, dict(op='set_time', item='d2.2', start='09:30')).reason == 'overlap'
    assert store.read_snapshot().trip == before.trip
    assert [p.proposal_id for p in store.read_snapshot().proposals] == [first.proposal_ref]
    print('PASS unrelated operations and overlap rejected atomically')
    correction = suggest(2, alternative)
    assert correction.state == 'proposed' and correction.feasibility['state'] == 'checked', correction
    assert not any(f.level == 'conflict' for f in correction.feasibility['findings'])
    assert {f.day_index for f in correction.feasibility['findings']} == {2}
    assert suggest(2, alternative) == correction
    assert store.read_snapshot().trip == before.trip
    assert accept(correction, 'app-confirm').state == 'saved'
    after = store.read_snapshot()
    assert after.trip.version == 2 and after.document['items'][4]['text'] == '开放点'
    assert len(after.document['items']) == len(before.document['items']) == 9
    for key in ('calendar', 'days', 'title', 'lodging'):
        assert packed(before.document[key]) == packed(after.document[key])
    for index, item in enumerate(before.document['items']):
        if index != 4:
            assert packed(item) == packed(after.document['items'][index])
    assert len(after.document['legs']) == len(before.document['legs']) == 6
    for index, leg in enumerate(before.document['legs']):
        if leg['day_index'] != 2:
            assert packed(leg) == packed(after.document['legs'][index])
    assert suggest(3, alternative).reason == 'stale'
    assert store.read_snapshot().trip == after.trip
    print('PASS confirmation commits once, eight other items and four other legs byte-identical')

    # A real time change, with a separate already-planned operation that must not be dropped or rewritten.
    keep = dict(op='set_time', item='d1.3', start='15:30', end='16:30')
    late = dict(op='set_time', item='d2.3', start='17:30', end='18:30')
    earlier = dict(late, start='16:30', end='17:30')

    def retime(n, *changes):
        return ops.propose(run_id='retime', n=n, message_scope='m-37', ops=list(changes))

    assert 'd2.3 after_closing' in tool_result(retime(1, keep, late))
    assert retime(2, earlier).reason == 'out_of_scope'
    assert retime(2, dict(keep, start='15:45'), earlier).reason == 'out_of_scope'
    adjusted = retime(2, keep, earlier)
    assert adjusted.state == 'proposed' and adjusted.feasibility['state'] == 'checked'
    assert not any(f.level == 'conflict' for f in adjusted.feasibility['findings'])
    assert store.read_snapshot().trip == after.trip
    print('PASS hours conflict retimed, independent operation retained exactly')

    def unavailable(topic, item):
        raise ValueError('synthetic unavailable card')

    broken = JourneyOps(store, key=KEY, plan_facts=unavailable)
    unchecked = broken.propose(run_id='unavailable', n=1, message_scope='m-37', ops=[closed])
    assert unchecked.state == 'proposed'
    assert json.loads(tool_result(unchecked))['feasibility'] == {'state': 'unchecked'}
    refused = broken.propose(run_id='unavailable', n=2, message_scope='m-37', ops=[alternative])
    assert (refused.state, refused.reason) == ('not_saved', 'stale')
    assert store.read_snapshot().trip == after.trip
    print('PASS failed check never reported as a pass, unavailable replay never expands scope')

    saved = ops.apply(dict(client_action_id='app-wishes', journey_id=jid, trip_id=after.trip.trip_id,
                           expected_version=after.trip.version, ops=[dict(op='wish_add', text='想去甲'),
                                                                    dict(op='wish_add', text='想去乙')]))
    assert saved.state == 'saved'
    wishes = store.read_snapshot()

    def schedule(n, *changes):
        return ops.propose(run_id='schedule', n=n, message_scope='m-37', ops=list(changes))

    placement = dict(op='wish_to_day', wish='w1', day=2, after_item='d2.3', start='17:30', end='18:30')
    assert 'ops[0] after_closing' in tool_result(schedule(1, placement))
    corrected = dict(placement, start='16:30', end='17:30')
    for changes in ([dict(corrected, wish='w2')], [dict(corrected, day=3, after_item='d3.3')],
                    [dict(corrected, after_item='d2.1', start='10:30', end='11:30')],
                    [corrected, dict(op='remove_item', item='d1.1')]):
        rejected = schedule(2, *changes)
        assert (rejected.state, rejected.reason) == ('not_saved', 'out_of_scope')
        assert ops.query(rejected.action_id) is None
    proposed = schedule(2, corrected)
    assert proposed.state == 'proposed' and proposed.feasibility['state'] == 'checked', proposed
    assert not any(f.level == 'conflict' for f in proposed.feasibility['findings'])
    assert schedule(2, corrected) == proposed
    pending = store.read_snapshot()
    assert pending.trip == wishes.trip and pending.wishes == wishes.wishes
    assert accept(proposed, 'app-accept-wish').state == 'saved'
    placed = store.read_snapshot()
    assert placed.wishes == wishes.wishes[1:]
    assert placed.document['items'][6]['text'] == wishes.wishes[0].text
    assert placed.document['items'][6]['schedule']['start']['time']['value'] == '16:30'
    print('PASS only the original wish at the original position may be retimed, then confirmed')


if __name__ == '__main__':
    exercise(Path(os.environ['CJ_E2E_CONNINFO']))
