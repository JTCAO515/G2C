"""#2735: inspect the next model request on the signed private PG harness with offline wires."""
from datetime import datetime, timezone
from functools import partial
import json
import os
from unittest.mock import patch

import lio_harness_pg as pg
from lio_dispatch_concurrency_pg import city_catalog, confirm_model_write, reject_unmocked_connection
from cj_api.lio_harness import tools
from cj_usage.metered_exit import BudgetUnknown
from cj_place.gaode import Response
from cj_place.https_transport import TransportResult

SUBJECT = 'm4-synthetic-place-privacy'
POI = dict(id='POI_PRIVATE_A', name='合成公园', location='121.49,31.23', parent='PARENT_PRIVATE',
           navi_poiid='NAV_PRIVATE', typecode='050000')
SECOND = dict(id='POI_PRIVATE_B', name='合成广场', location='121.5,31.24')


@patch('asyncio.open_connection', new=reject_unmocked_connection)
def check(api, _headers, database, auth, _subject, _scope, memory, root, *, followup=False, revoke=False, conflict=False):
    subjects = frozenset({SUBJECT})
    scope = pg.scope_for(pg.ISSUER, SUBJECT)
    headers = {'Authorization': 'Bearer ' + pg.dev_auth.token(auth, SUBJECT, 300),
               'Content-Type': 'application/octet-stream'}
    revoked = False
    sent = []

    def authority():
        if revoked:
            raise BudgetUnknown('synthetic authorization withdrawn')

    budget = pg.AuthorizationBudget(root / 'place-budget', authorization_guard=authority,
                                    clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
    model = pg.MeteredDashScopeProvider(pg.DashScopeConfig(pg.M4_BASE, pg.M4_MODEL, 'local-only-fixture'), budget)
    services = pg.RealServices(model, 'local-only-fixture', subjects, demo_subjects=subjects, national_subjects=subjects)
    worker = pg.run_worker._worker_for_scope(
        database, model, auth, scope, pg.checker_for(auth), memory_configuration=memory,
        tools_configuration=pg.RealTools(services, buffered_streaming_subjects=subjects),
        draft_profile='needs-structured.1', assembly_planning=True, demo_planning=True, national_planning=True,
        lio_confirmation=pg.load_confirmation_signer(auth), lio_memory_enabled=False)
    mid = 'place-privacy'
    received = api.post('/v2/lio/messages', headers=headers, content=pg.encode(dict(
        version='LIO-message.2', message_id=mid, text='How do I get to the Bund in Shanghai by metro?',
        locale='en', new_conversation=True)))
    assert received.status_code == 200
    packets = []

    async def catalogue(key, guard, *, send_under_fence):
        await confirm_model_write(guard, send_under_fence)
        return city_catalog()

    async def place(config, request, credentials, *, before_send, basic, send_under_fence, coordinate_only=False):
        nonlocal revoked
        if revoke and request.path.endswith('/detail'):
            revoked = True  # After the search and the second model response, before the detail write.
        await confirm_model_write(before_send, send_under_fence)
        sent.append(request.path)
        if coordinate_only:
            query = request.query
            assert (query.origin.provider_id, query.destination.provider_id) == (POI['id'], SECOND['id'])
            start, end = POI['location'], SECOND['location']
            path = dict(distance='2350', duration='1800', steps=[dict(polyline=start + ';' + end)])
            payload = dict(count='1', route=dict(origin=start, destination=end, paths=[path]))
        elif request.path.endswith('/detail'):
            assert request.query.provider_id == POI['id']
            detail = dict(POI, location='121.48,31.24') if conflict else POI
            payload = dict(count='1', pois=[detail])
        else:
            payload = dict(count='2', pois=[POI, SECOND])
        raw = pg.encode(dict(status='1', info='OK', infocode='10000', **payload))
        response = Response(request.binding_digest, request.origin, request.path, 200, raw, datetime.now(timezone.utc))
        return TransportResult('received', 'fixture', response)

    async def wire(config, raw, guard, observation, *, send_under_fence=None):
        await confirm_model_write(guard, send_under_fence)
        packets.append(json.loads(raw))
        step = len(packets)
        called = step < (4 if followup else 2)
        if step == 1:
            name, args = 'place_search', dict(keyword='park', city='310000', page=1, page_size=2)
        elif called:
            search = json.loads(packets[1]['messages'][-1]['content'])['results'][0]['result']
            a, b = search['places']
            if step == 2:
                name, args = 'place_detail', dict(provider_id=a['provider_id'])
            else:
                name = 'place_route'
                args = dict(origin_provider_id=a['provider_id'], destination_provider_id=b['provider_id'],
                            origin_coordinate=a['coordinate']['value']['raw'], origin_coordinate_role='poi_center',
                            destination_coordinate=b['coordinate']['value']['raw'], destination_coordinate_role='poi_center',
                            mode='walking')
        if called:
            turn = dict(index=0, id=f'lookup-{step}', type='function', function=dict(name=name, arguments=json.dumps(args)))
        yield pg._M4_REQUEST_SENT
        observation['http_status'] = 200
        value = dict(id=mid + '-' + str(len(packets)), model=pg.M4_MODEL,
                     choices=[dict(index=0, delta={'tool_calls': [turn]} if called else {'content': pg.ANSWER},
                                   finish_reason='tool_calls' if called else 'stop')],
                     usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                prompt_tokens_details=dict(cached_tokens=64)))
        yield ('data: ' + json.dumps(value) + '\n\ndata: [DONE]\n\n').encode()

    with patch.dict(os.environ, {pg.SWITCH: '1', pg.SUBJECTS: json.dumps([SUBJECT])}), \
         patch('cj_api.lio_city.catalog_response', catalogue), patch('cj_api.real_services.fetch_candidate', place), \
         patch('cj_agent.provider._m4_wire', wire):
        outcome, = worker.process()
    entries = budget.inspect()
    journal = [(row['kind'], row['state']) for row in entries]
    assert len({row['attempt_id'] for row in entries}) == len(entries)
    with database.connect(scope) as db:
        operations = [row[0] for row in db.execute(
            'SELECT operation_key FROM cj_run_metered_operation WHERE scope=%s AND run_id=%s ORDER BY operation_key',
            (scope, outcome.run_id)).fetchall()]
    expected = ['place', 'model', 'place', 'model']
    keys = ['tool.lio_city.0', 'model.tool_turn.0', 'tool.0.0', 'model.tool_turn.1']
    if revoke:
        assert revoked and outcome.status == 'unknown' and len(packets) == 2, (revoked, outcome.status, journal)
        assert sent == ['/v3/place/text'], sent
        assert entries[-1]['receipt'] is None
        assert journal == [(kind, 'RECEIVED') for kind in expected] + [('place', 'INTENT')], journal
        assert operations == sorted(keys + ['tool.1.0']), operations
        print('PASS local revocation, detail write blocked, no retry, unsettled INTENT, RUN unknown')
        return
    assert outcome.status == 'completed' and len(packets) == (4 if followup else 2), (outcome.status, len(packets))
    if conflict:
        assert sent == ['/v3/place/text', '/v3/place/detail'], sent
        expected += ['place', 'model', 'model']
        keys += ['tool.1.0', 'model.tool_turn.2', 'model.tool_turn.3']
    elif followup:
        expected += ['place', 'model', 'route', 'model']
        keys += ['tool.1.0', 'model.tool_turn.2', 'tool.2.0', 'model.tool_turn.3']
    assert operations == sorted(keys), operations
    assert journal == [(kind, 'RECEIVED') for kind in expected], journal
    assert all(row['receipt'] is not None for row in entries)
    for packet in packets[1:]:
        assert 'PRIVATE' not in json.dumps(packet['messages'])
    message = packets[1]['messages'][-1]
    assert message['role'] == 'tool' and message['tool_call_id'] == 'lookup-1'
    content = message['content']
    assert POI['name'] in content
    result = json.loads(content)['results'][0]['result']
    assert result['places'][0]['typecode']['value'] == POI['typecode']  # Safety checks consume the public category.
    for key in ('id', 'parent', 'navi_poiid'):
        assert POI[key] not in content, key
    if conflict:
        assert packets[-1]['tool_choice'] == 'none'
        refused = packets[-1]['messages'][-1]
        assert (refused['role'], refused['tool_call_id']) == ('tool', 'lookup-3')
        text = refused['content']
        assert 'Send the call again' not in text
        assert 'conflict' in text and 'do not retry' in text
        assert 'could not verify' in text and 'do not invent' in text
        assert tools.example('place_route') in text
    elif followup:
        assert '2350' in packets[3]['messages'][-1]['content']
    expected_tools = {t['function']['name']: t['function'] for t in tools.TOOLS}
    for step, packet in enumerate(packets, 1):
        offered = {t['function']['name']: t['function'] for t in packet['tools']}
        mismatches = {name: offered[name]['description'] for name in ('place_detail', 'place_route')
                      if offered[name] != expected_tools[name]}
        assert not mismatches, (step, mismatches)
    print('PASS private PG, model requests:', len(packets), 'settled operations:', len(journal))


def main(*, followup=False, revoke=False, conflict=False):
    harness = pg.projection.harness
    scenario = partial(check, followup=followup, revoke=revoke, conflict=conflict)
    with patch.object(pg.lio_dispatch_concurrency_pg, 'check_dispatch', scenario), \
         patch.object(harness, 'exercise', lambda auth, config: pg.projection.exercise(
             auth.parent / 'place', config, dispatch_check=True, extra_subjects=[SUBJECT])):
        harness.main()


if __name__ == '__main__':
    main()
    main(followup=True)
    main(followup=True, revoke=True)
    main(followup=True, conflict=True)
