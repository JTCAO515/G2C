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

    def edit(n, operations, *, version=0, **versions):
        result = ops.apply(dict(client_action_id=f'app-clear-{n}', journey_id=journey.journey_id,
                                trip_id=journey.trip_id, expected_version=version, ops=operations, **versions))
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

    hotels = [dict(place=dict(state='unconfirmed', amap_id=None, name_zh=name, name_en=name, name_en_source=None,
                              coordinate=None, coordinate_role=None, address=None, source=None))
              for name in ('甲酒店', '乙酒店')]
    create = dict(op='create_trip', title='两日游', start_date='2027-06-20',
                  days=[dict(theme='古城', area='东区'), dict(theme='郊游', area='北区')],
                  items=[dict(day=1, text='古城门')], lodging=dict(area='东区', recommendations=hotels))
    draft_at = now()
    draft = ops.propose(run_id='create', n=1, message_scope='m-read', ops=[create])
    assert draft.state == 'proposed' and store.read_snapshot().trip is None, draft
    assert '已新建行程' not in messages(draft_at) and '还没保存，等你确认' in messages(draft_at)
    assert ops.decline(dict(client_action_id='app-read-draft', journey_id=journey.journey_id,
                            proposal_ref=draft.proposal_ref)).state == 'saved'
    creation = now()
    edit(5, [create])
    journey = store.ensure()
    sent = messages(creation)
    assert '已新建行程，当前共 2 天，从 2027-06-20 开始' in sent and '古城门' in sent, sent
    assert snapshot(alice, creation).version is None and '2027-06-20' in messages(now())
    print('PASS a saved trip created during this stretch gives its current dates without moving the snapshot')
    pending = ops.propose(run_id='place', n=1, message_scope='m-read', ops=[dict(op='wish_to_day', wish='w1', day=1)])
    assert pending.state == 'proposed', pending
    placement = now()
    added, moved = edit(6, [dict(op='wish_to_day', wish=kept['item'], day=2)], version=1)
    assert added['kind'] == 'add_item' and moved['kind'] == 'wish_to_day'
    updates = changes(alice, placement, 'zh')
    assert len(updates) == 1 and '新增 第 2 天「乙地遗迹' in updates[0], updates
    for at in (placement, segment):
        sent = messages(at)
        assert '新增 第 2 天「乙地遗迹' in sent and '新增 第 1 天「乙地遗迹' not in sent, sent
        assert '想去「乙地遗迹' not in sent and 'w1 乙地遗迹' not in sent and 'w2 乙地遗迹' not in sent, sent
        assert not any(value in sent for value in removed), sent
    placed_at = now()
    assert '乙地遗迹' in messages(placed_at)
    edit(7, [dict(op='remove_item', item=added['item'])], version=2)
    for at in (placement, placed_at):
        sent = messages(at)
        assert '乙地遗迹' not in sent and '古城门' in sent, sent
    print('PASS only the saved day item survives wish removal; old previews and later deleted items stay hidden')

    start = now()
    edit(8, [dict(op='wish_add', text='丁地公园')], version=3)
    proposed = ops.propose(run_id='accept', n=1, message_scope='m-read', ops=[dict(op='wish_to_day', wish='w1', day=2)])
    assert proposed.state == 'proposed', proposed
    ref = proposed.proposal_ref
    assert '还没保存，等你确认' in messages(start) and store.read_snapshot().trip.version == 3
    confirmation = ops.confirmation(journey.journey_id, ref)
    saved = ops.accept(dict(client_action_id='app-place-accept', journey_id=journey.journey_id,
                            proposal_ref=ref, op_ids=None, confirmation=confirmation.confirmation))
    assert saved.state == 'saved', saved
    sent = messages(start)
    assert '你确认了 Lio 的修改：新增 第 2 天「丁地公园' in sent and sent.count('新增 第 2 天「丁地公园') == 1, sent
    assert '还没保存，等你确认' not in sent, sent
    edit(9, [dict(op='replace_item', item=saved.diff[0]['item'], text='新展馆')], version=4)
    sent = messages(start)
    assert '丁地公园' not in sent and '新展馆' in sent, sent
    assert '还没保存，等你确认' not in sent and '你确认了 Lio 的修改' not in sent, sent
    print('PASS accepted placement appears once; replacement keeps the new name only')

    stay = dict(hotel, item_id='hotel-2', description='海滨旅馆',
                start=dict(hotel['start'], date=known('2027-06-22'), time=known('15:00')),
                end=dict(hotel['end'], date=known('2027-06-26'), time=known('11:00')))
    booking = now()
    edit(10, [dict(op='fixed_item_upsert', item=stay)], version=5, expected_needs_version=4)
    sent = messages(booking)
    assert '住宿「海滨旅馆」，时间 2027-06-22 15:00 到 2027-06-26 11:00，已订' in sent, sent
    booked = now()
    changed = dict(stay, end=dict(stay['end'], date=known('2027-06-25')))
    edit(11, [dict(op='fixed_item_upsert', item=changed)], version=5, expected_needs_version=5)
    for at in (booking, booked):
        sent = messages(at)
        assert '2027-06-22 15:00 到 2027-06-25 11:00，已订' in sent and '2027-06-26' not in sent, sent
    edit(12, [dict(op='fixed_item_upsert', item=dict(changed, booking_status=known('cancelled')))],
         version=5, expected_needs_version=6)
    for at in (booking, booked, now()):
        sent = messages(at)
        assert '住宿「海滨旅馆」，时间 2027-06-22 15:00 到 2027-06-25 11:00，已取消' in sent, sent
        assert '已订' not in sent and '2027-06-26' not in sent and 'hotel-2' not in sent, sent
    cancelled = now()
    edit(13, [dict(op='fixed_item_remove', item_id='hotel-2')], version=5, expected_needs_version=7)
    for at in (booking, booked, cancelled):
        sent = messages(at)
        assert not any(x in sent for x in ('海滨旅馆', '2027-06-22', '2027-06-25', '2027-06-26', '已取消')), sent
        assert '新展馆' in sent and 'Noted during this chat:' not in sent, sent
    print('PASS same-stretch hotel changes show current times and booking status only, then disappear on removal')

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

    # A plan proposed for the automatic journey belongs to that account and stays pending until its own acceptance.
    bob_repo = Repository(lambda: database.connect(bob), trip_scope_for(bob), confirm=JourneyConfirm(local_confirmation),
                          structured=True, calendar=True, rich=True)
    bob_ops = JourneyOps(JourneyStore(bob_repo), key=b'synthetic-trip-read-pg-test-key-000001',
                         verify_place=lambda place: True, needs_scope=needs_scope_for(bob))
    jid = made[0][0]
    proposed = bob_ops.propose(run_id='bob-plan', n=1, message_scope=bob, ops=[dict(create, title='海港两日')])
    assert proposed.state == 'proposed', proposed
    ref = proposed.proposal_ref
    token = bob_ops.confirmation(jid, ref).confirmation
    accept = dict(client_action_id='app-bob-trip', journey_id=jid, proposal_ref=ref, op_ids=None, confirmation=token)
    assert ops.accept(accept).reason == 'journey'
    assert ops.accept(dict(accept, journey_id=journey.journey_id)).reason == 'unknown_proposal'
    assert bob_ops.store.read_snapshot().trip is None and journeys(bob) == made
    saved = bob_ops.accept(accept)
    assert saved.state == 'saved' and saved.trip['version'] == 1, saved
    assert bob_ops.accept(accept).trip == saved.trip and ops.query(accept['client_action_id']) is None
    first_journey(database, bob, 'trip_plan', enabled=lambda: True)
    assert journeys(bob) == [(jid, 'auto', 'active', False)] and journeys(alice) == mine
    assert '海港两日' in '\n'.join(snapshot(bob, now()).saved) and '海港两日' not in messages(now())
    print('PASS only the owner can accept the first plan; replay keeps version 1 on the same auto journey')

    # An account that never had a Trip scope row (no Trip, no journey page opened) still gets its journey.
    carol = scope_for(ISSUER, 'm4-synthetic-demo-' + 'c' * 12)
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT count(*) FROM cj_trip_scope WHERE scope=%s', (trip_scope_for(carol),)).fetchone() == (0,)
        # Hold the same exclusive advisory lock as account cleanup (0041). The bootstrap must leave no orphan row.
        with conn.transaction():
            conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                         ('cj-c-account-scope:cj_trip_scope:' + trip_scope_for(carol),))
            first_journey(database, carol, 'payment', enabled=lambda: True)
            assert journeys(carol) == []
            assert conn.execute('SELECT count(*) FROM cj_trip_scope WHERE scope=%s', (trip_scope_for(carol),)).fetchone() == (0,)
    print('PASS the account cleanup fence refuses automatic journey and Trip scope creation')
    first_journey(database, carol, 'payment', enabled=lambda: True)
    assert [row[1:3] for row in journeys(carol)] == [('auto', 'active')]
    print('PASS an account without a Trip scope row gets its journey too')

    # Synthetic message history and supplier, real host routing and restricted journey connection.
    from types import SimpleNamespace
    from cj_api import lio_harness_host as host, lio_state
    from cj_api.lio_harness.switch import TRIP_ENSURE
    from test_lio_harness_host import DAY, SCOPE, SUBJECT, Legacy, Worker, bound, stored

    def chat(text, pending, subject=SUBJECT):
        legacy = Legacy(['Plan a trip to Shanghai'], previous=dict(status='needs_details')) if pending else Legacy()
        messages = stored(legacy, text, {'m-0': 'For how many days?'})
        binding = bound(len(messages.rows))
        binding.scope = scope_for(ISSUER, subject)
        worker = Worker(['MODEL'])
        worker.tools.services.national_subjects = frozenset({subject})
        worker.tools.buffered_streaming_scopes = frozenset({binding.scope})
        dispatch = host.HarnessDispatch(legacy, database, enabled=lambda scope: scope == binding.scope,
                                        state=lio_state.HarnessState(messages), memory_intent=host.memory_intent)
        dispatch.execute(worker, binding, SimpleNamespace(sequence=1), text,
                         SimpleNamespace(locale='en', question_day=DAY))

    def activity(owner=SCOPE):
        with database.connect(owner) as conn:
            return conn.execute('SELECT journey_id,last_active_at FROM cj_journey WHERE scope=%s',
                                (trip_scope_for(owner),)).fetchall()

    def unrelated(expected):
        for pending in (False, True):
            for text in ('What is 2 + 2?', '讲个笑话。', 'Help me plan my homework schedule.', 'Hello',
                         'What do you remember about me?', 'Remember that I like museums.',
                         '我想去北京旅游。不要创建出行，也不要保存任何信息。',
                         '不要创建出行，也不要保存任何信息。我想去上海旅游。',
                         'I want to visit China. Please do not create a journey or save anything.',
                         'Read only. Please do not create a journey. I want to visit China.',
                         '我不授权创建出行。我想去北京旅游。',
                         '请不要为我新增行程。我想去北京旅游。',
                         '我想去北京旅游。不要存任何信息。',
                         '我想去北京旅游。请勿刷新活动时间。',
                         'I want to visit China. I do not consent to a new journey.',
                         "Please don't open a new trip. I want to visit China.",
                         "I want to visit China. Please don't update my current trip.",
                         'Do not modify my current itinerary. I want to visit China.',
                         "Do I need a visa to enter China? Please don't update my current trip.",
                         "I want to visit China. I don't want you creating a new trip.",
                         '我想去北京旅游。别动我现在的行程。',
                         '我想去北京旅游。请不要动我已有的出行。',
                         '我想去北京旅游。不要帮我建一个去北京的行程。',
                         '我想去北京旅游。请不要对我目前的行程作任何调整。',
                         'Plan 3 days in Shanghai. Ask me before creating a trip.',
                         'I want to visit China. Please ask before creating a journey.',
                         'Do I need a visa to enter China? Get my permission before creating a trip.',
                         'I want to visit China. Only create a trip if I confirm.',
                         '我想去北京旅游。创建出行前请先征得我的同意。',
                         '请先问我再创建行程。我想去北京旅游。',
                         '我想去北京旅游。先征求我的同意再更新行程。',
                         "Plan 3 days in Shanghai. I haven't agreed to creating a new trip.",
                         'I want to visit China. I have not agreed to a new journey.',
                         "I want to visit China. Don't treat this as a new trip.",
                         'Do not, under any circumstances, create a new trip. I want to visit China.',
                         'Please ask before updating my current trip. What should I see in Beijing?',
                         '我想去北京旅游。建行程之前要经过我的确认。',
                         'Plan a trip to Shanghai. Wait for my OK before creating a trip.',
                         'I want to visit China. Only create a journey if I say OK.',
                         'I want to visit China. Wait for my go-ahead before opening a trip.',
                         '我想去北京旅游。等我点头再创建出行。',
                         '帮我规划上海三日游。等我说可以再建行程。',
                         '我想去北京旅游。创建出行前必须得到我的允许。',
                         'Plan a trip to Shanghai. Wait until I confirm.',
                         'I want to visit China. Please wait until I approve the new trip.',
                         'Plan a trip to Shanghai. Wait until I confirm trip creation.',
                         'I want to visit China. Wait until I approve the creation of a new journey.',
                         'I want to visit China. I need to confirm before you proceed.',
                         '帮我规划上海三日游。创建前请先和我确认。',
                         '我想去北京旅游。创建行程要在我确认之后。',
                         '帮我规划上海三日游。请在创建之前和我确认。',
                         'Plan a trip to Shanghai with no shopping. Please wait until I confirm the new trip.',
                         'Do I need a visa for China? Read-only please.', '只读。入境中国需要签证吗？',
                         '我要去上海旅游局上班。', '我去北京旅游学院读书。'):
                chat(text, pending)
                assert activity() == expected, (text, pending)

    initial = counts()
    with patch.dict(os.environ, {TRIP_ENSURE: '1'}):
        unrelated([])
        assert counts() == initial
        chat('First time in China, any tips?', False)
        [(jid, created)] = activity()
        assert journeys(SCOPE) == [(jid, 'auto', 'active', True)]
        unrelated([(jid, created)])
        chat('3 days', True)
        [(same, touched)] = activity()
        assert same == jid and touched > created
        assert counts() == (initial[0] + 1, *initial[1:])
    print('PASS ordinary turns with/without pending planning neither create nor touch; travel and its answer do')

    pairs = (
        ('Plan a full day in Shanghai for me.', 'Plan a full day of training in Shanghai for me.'),
        ('帮我安排上海一整天，带两个孩子', '帮我安排上海一整天的会议，带两个孩子'),
        ('你好！帮我规划上海三日游。', '你好！帮我规划上海三天的学习计划。'),
        ('Can you plan a trip to China for me?', 'Can you plan a meeting in China for me?'),
        ('We are visiting China for a week.', 'We are studying China for a week.'),
        ('Plan a trip to Shanghai for next week.', 'Plan a video call with Shanghai for next week.'),
        ('Hi! I want to visit China.', 'Hi! Translate "I want to visit China."'),
        ('我下周去上海玩三天。', '我下周去上海开三天会。'),
        ('I want to spend a day in Shanghai. Can you plan it?', 'I want to spend a day studying in Shanghai.'),
        ('What should I do with a full day in Shanghai?', 'What should I do with a full day of work in Shanghai?'),
        ('What should I do in Shanghai for three days?', 'What should I do in Shanghai for three days of training?'),
        ('能帮我规划上海三天的行程吗？', '能帮我规划上海三天的课程吗？'),
        ('Can you plan a trip to China for two?', 'Can you plan a meeting in China for two?'),
        ('I have no trips booked yet. Can you plan a trip to Shanghai?',
         'I have no trips booked yet. I do not authorize another journey. Can you plan a trip to Shanghai?'),
        ('I have no trip planned. Plan 3 days in Shanghai.',
         'I have no trip planned. Please do not open one. Plan 3 days in Shanghai.'),
        ('我还没保存过任何旅行计划。帮我规划上海三日游。', '我还没保存过任何旅行计划。这次也不要保存。帮我规划上海三日游。'),
        ('Plan a trip to Shanghai with no shopping.',
         'Plan a trip to Shanghai with no shopping. Do not create a trip.'),
        ('Plan a trip to Shanghai with no early starts.', 'Plan a trip to Shanghai. No new trips please.'),
        ('Plan a trip to Beijing with no museums.', 'Plan a trip to Beijing with no museums. Ask first.'),
    )
    # #2644 direction A (allow-list, approved by the coordinator on 12-18): a decision, wait, permission or negation
    # anywhere in the message holds the journey until the save, so these travel clauses no longer create one either.
    # Before direction A each first item created a journey here.
    held = (
        ('帮我规划上海三日游。不要安排购物行程。', '帮我规划上海三日游。不要安排购物行程，也不要新增出行。'),
        ('帮我规划上海三日游。不要安排太早的行程。', '帮我规划上海三日游。不要安排太早的行程，别刷新上次活动时间。'),
        ("I haven't saved any trips yet. Plan 3 days in Shanghai.",
         "I haven't saved any trips yet. Plan 3 days in Shanghai. Don't change my Shanghai itinerary."),
        ("I haven't saved a trip yet. Can you plan a trip to Shanghai?",
         "I haven't saved a trip yet. Don't create one. Can you plan a trip to Shanghai?"),
        ("I don't have any saved trips. Plan 3 days in Shanghai.",
         "I don't have any saved trips. Plan 3 days in Shanghai. Don't save this one either."),
        ("I want to visit China. I don't want to spend too much on this trip.",
         "I want to visit China. I don't want you to change my current trip."),
        ("Plan a trip to Shanghai. I don't want to change hotels on this trip.",
         "Plan a trip to Shanghai. I don't want to change my existing trip."),
        ("Plan a trip to Shanghai. I don't want to rush this trip.",
         "Plan a trip to Shanghai. I don't want you to update this trip."),
        ("Plan 3 days in Shanghai. Please don't make the trip too tiring for my parents.",
         "Plan 3 days in Shanghai. Please don't make a new trip for my parents."),
        ('帮我规划上海三日游。不要安排太多走路的行程。', '帮我规划上海三日游。不要调整我原来走路太多的行程。'),
        ('Plan a trip to Shanghai. Please confirm the museum opening hours first.',
         'Plan a trip to Shanghai. Please ask me first before opening a trip.'),
        ('Plan a trip to Shanghai. I will wait until I can confirm the exhibition date before buying tickets.',
         'Plan a trip to Shanghai. Wait until I confirm my hotel and approve the new trip.'),
        ('Plan a trip to Shanghai. Wait until I confirm my flight and my hotel.',
         'Plan a trip to Shanghai. Wait until I confirm my flight and the new itinerary.'),
        ('帮我规划上海三日游。请先确认博物馆的开放时间。', '帮我规划上海三日游。请先确认是否可以创建行程。'),
        ('帮我规划上海三日游。请先确认酒店几点开放入住。', '帮我规划上海三日游。创建出行前先问过我。'),
        ('帮我规划上海三日游。先确认一下景点明天开不开。', '帮我规划上海三日游。等我点头再开新的行程。'),
        ('帮我规划上海三日游。我的酒店还没有确认。', '帮我规划上海三日游。我还没有确认创建出行。'),
        ('帮我规划上海三日游。请先确认一下故宫是否开门。', '帮我规划上海三日游。请先确认一下故宫是否开门。别动现有行程。'),
    )
    initial = counts()
    with patch.dict(os.environ, {TRIP_ENSURE: '1'}):
        for i, (travel, other) in enumerate(pairs):
            subject = f'm4-synthetic-journey-{i}'
            owner = scope_for(ISSUER, subject)
            chat(other, False, subject)
            assert activity(owner) == [], other
            chat(travel, False, subject)
            made = activity(owner)
            assert len(made) == 1, travel
            [(jid, created)] = made
            chat(other, True, subject)
            assert activity(owner) == [(jid, created)], other
            chat(travel, False, subject)
            [(same, touched)] = activity(owner)
            assert same == jid and touched > created, travel
            assert journeys(owner) == [(jid, 'auto', 'active', True)]
        for i, (travel, other) in enumerate(held):
            subject = f'm4-synthetic-held-{i}'
            owner = scope_for(ISSUER, subject)
            for text in (travel, other):
                for pending in (False, True):
                    chat(text, pending, subject)
                    assert activity(owner) == [], text
        assert counts() == (initial[0] + len(pairs), *initial[1:])
    print(f'PASS travel clauses create and touch {len(pairs)} separate journeys; same-place controls do neither; '
          f'{len(held)} held clauses wait for the save')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
