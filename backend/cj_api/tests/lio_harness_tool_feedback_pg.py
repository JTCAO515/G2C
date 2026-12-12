"""#2735: signed messages through the new chain, its registered exits and private PG.
Only the model, city, map, forecast and official page transports use offline responses.
Run with CJ_ENV=local TMPDIR=/tmp uv run --locked python -B backend/cj_api/tests/lio_harness_tool_feedback_pg.py
"""
from datetime import datetime, timezone
import json
import logging
import os
from types import SimpleNamespace
from unittest.mock import patch

import lio_harness_pg as pg
from cj_api.lio_harness import loop, tools
from cj_api.lio_harness.data import ToolCall
from cj_fact.live_source import NOTICE_URL
from cj_message.lio_context import SOURCE_EFFECT
from cj_place.gaode import Response
from cj_place.https_transport import TransportResult
from lio_dispatch_concurrency_pg import city_catalog, confirm_model_write, reject_unmocked_connection
from lio_harness_place_privacy_pg import POI, SECOND
from test_lio_harness_tool_feedback import CASES, RESTAURANTS, SEARCH_ARGS

ENTRY = dict(id='visitor.private-fixture', topic='payment', cities=['shanghai'],
             text_en='Synthetic city-only guidance.', text_zh='合成城市须知。',
             source_urls=['https://www.pbc.gov.cn/fixture'], checked_on='2025-01-01', expires_on='2099-01-01')
EXCERPT = 'Synthetic official page excerpt for the tool test.'
SCENARIOS = (
    ('visitor_fact', 'empty'), ('visitor_fact', 'other-city'), ('visitor_fact', 'matched'), ('visitor_fact', 'invalid'),
    *((name, 'city') for name in tools.CITY_TOOLS),
    *((name, 'missing') for name in tools.NAMES),
    *((name, case) for name in ('place_search', 'place_detail', 'place_route') for case in ('empty', 'upstream')),
    ('place_search', 'denied'), ('weather', 'matched'), ('weather', 'empty'), ('weather', 'invalid'),
    ('fact', 'matched'), ('fact', 'empty'),
    ('place_detail', 'final'), ('place_detail', 'duplicate'), ('place_detail', 'reworded'),
    ('place_search', 'last-search'),
    ('place_detail', 'mismatch'), ('place_route', 'mismatch'),
)
SUBJECTS = [f'm4-synthetic-feedback-{i}' for i in range(len(SCENARIOS))]


async def catalogue(key, guard, *, send_under_fence):
    await confirm_model_write(guard, send_under_fence)
    return city_catalog()


def followup(name, message):
    first, second = json.loads(message['content'])['results'][0]['result']['places']
    if name == 'place_detail':
        return dict(provider_id=first['provider_id'])
    return dict(origin_provider_id=first['provider_id'], destination_provider_id=second['provider_id'],
                origin_coordinate=first['coordinate']['value']['raw'], origin_coordinate_role='poi_center',
                destination_coordinate=second['coordinate']['value']['raw'], destination_coordinate_role='poi_center',
                mode='walking')


@patch('asyncio.open_connection', new=reject_unmocked_connection)
def check(api, _headers, database, auth, _subject, _scope, memory, root):
    audit = pg.Lines()
    logger = logging.getLogger('cj_usage.audit')
    logger.addHandler(audit)
    try:
        for subject, (name, case) in zip(SUBJECTS, SCENARIOS, strict=True):
            print('Checking', name, case, flush=True)
            audit.stopped.clear()
            exercise(api, database, auth, memory, root, subject, name, case, audit)
    finally:
        logger.removeHandler(audit)
    print('PASS signed PG tool feedback:', len(SCENARIOS), 'cases')


def exercise(api, database, auth, memory, root, subject, name, case, audit):
    question, registration, _, _ = CASES[name]
    detail_case = case if case in ('final', 'duplicate', 'reworded') else None
    if detail_case:
        case = 'empty'
        if detail_case == 'final':
            question = RESTAURANTS
    retry = detail_case in ('duplicate', 'reworded')
    if case == 'last-search':
        question = RESTAURANTS
    if case == 'city':
        question = question.replace(' in Shanghai', '')
    if name == 'visitor_fact' and case in ('matched', 'other-city'):
        question = 'How do I pay in Shanghai?' if case == 'matched' else 'How do I pay in Beijing?'
    # A valid directory with only one local entry. Without a confirmed city there is no nationwide match.
    directory = root / subject
    directory.mkdir()
    if name == 'visitor_fact':
        (directory / 'catalogue.json').write_bytes(pg.encode([] if case == 'invalid' else [ENTRY]))
    subjects, scope = frozenset({subject}), pg.scope_for(pg.ISSUER, subject)
    budget = pg.AuthorizationBudget(directory / 'budget', clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
    model = pg.MeteredDashScopeProvider(pg.DashScopeConfig(pg.M4_BASE, pg.M4_MODEL, 'local-only-fixture'), budget)
    services = pg.RealServices(model, 'local-only-fixture', subjects, demo_subjects=subjects, national_subjects=subjects)
    registry = pg.RealTools(services, buffered_streaming_subjects=subjects, visitor_catalogue_directory=directory)
    worker = pg.run_worker._worker_for_scope(
        database, model, auth, scope, pg.checker_for(auth), memory_configuration=memory,
        tools_configuration=registry, draft_profile='needs-structured.1', assembly_planning=True, demo_planning=True,
        national_planning=True, lio_confirmation=pg.load_confirmation_signer(auth), lio_memory_enabled=False)
    headers = {'Authorization': 'Bearer ' + pg.dev_auth.token(auth, subject, 300),
               'Content-Type': 'application/octet-stream'}
    request_body = pg.encode(dict(
        version='LIO-message.2', message_id='tool-feedback', text=question, locale='en', new_conversation=True))
    posted = api.post('/v2/lio/messages', headers=headers, content=request_body)
    assert posted.status_code == 200
    packets = []
    dispatched = case not in ('city', 'missing')
    prior = (dispatched and name in ('place_detail', 'place_route')) or case == 'last-search'
    target_step = 2 if prior else 1
    args = tools.EXAMPLES[name].copy()
    if case == 'missing':
        missing = next(iter(args))
        del args[missing]

    async def wire(config, raw, guard, observation, *, send_under_fence=None):
        await confirm_model_write(guard, send_under_fence)
        packet = json.loads(raw)
        packets.append(packet)
        step = len(packets)
        assert packet['tools'] == list(tools.TOOLS)
        if prior and step == 1:
            target, values = 'place_search', SEARCH_ARGS if detail_case else tools.EXAMPLES['place_search']
        elif case == 'last-search' and step == 2:
            target, values = 'place_search', dict(SEARCH_ARGS, keyword='garden')
        elif step == target_step:
            target, values = name, followup(name, packet['messages'][-1]) if prior else args
        elif retry and step == 3:
            # Deliberately challenge deduplication, then contrast with a different keyword in a separate RUN.
            target = 'place_search'
            values = SEARCH_ARGS if detail_case == 'duplicate' else dict(SEARCH_ARGS, keyword='garden')
        else:
            target = None
        if target:
            call = dict(index=0, id='call-' + str(step), type='function',
                        function=dict(name=target, arguments=json.dumps(values)))
            delta = dict(tool_calls=[call])
        else:
            delta = dict(content='I cannot confirm that.')
        yield pg._M4_REQUEST_SENT
        observation['http_status'] = 200
        data = dict(id=f'feedback-{step}', model=pg.M4_MODEL,
                    choices=[dict(index=0, delta=delta, finish_reason='tool_calls' if target else 'stop')],
                    usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))
        yield b'data: ' + pg.encode(data) + b'\n\ndata: [DONE]\n\n'

    async def place(config, request, credentials, *, before_send, send_under_fence, **options):
        await confirm_model_write(before_send, send_under_fence)
        if case == 'last-search':
            assert request.query.keyword == ('Yu Garden' if len(packets) == 1 else 'garden')
            payload = dict(status='1', info='OK', infocode='10000', count='0', pois=[])
        elif prior and request.path.endswith('/text'):
            if detail_case:
                assert request.query.keyword == ('garden' if len(packets) == 3 else 'park')
            payload = dict(status='1', info='OK', infocode='10000', count='2', pois=[POI, SECOND])
        else:
            if name == 'place_detail':
                assert request.query.provider_id == POI['id']
            if name == 'place_route':
                assert (request.query.origin.provider_id, request.query.destination.provider_id) == (POI['id'], SECOND['id'])
            if case == 'mismatch':
                # Valid supplier response, but for a different place or different route origin.
                if name == 'place_detail':
                    payload = dict(status='1', info='OK', infocode='10000', count='1', pois=[SECOND])
                else:
                    payload = dict(status='1', info='OK', infocode='10000', count='0',
                                   route=dict(origin='121.50,31.27', destination=SECOND['location'], paths=[]))
            elif case == 'empty':
                payload = dict(status='1', info='OK', infocode='10000', count='0')
                if name == 'place_route':
                    payload['route'] = dict(origin=POI['location'], destination=SECOND['location'], paths=[])
                else:
                    payload['pois'] = []
            else:
                payload = dict(status='0', infocode='10012' if case == 'denied' else '10003')
        return TransportResult('received', 'fixture', Response(
            request.binding_digest, request.origin, request.path, 200, pg.encode(payload), datetime.now(timezone.utc)))

    async def weather(key, guard, *, adcode, send_under_fence):
        await confirm_model_write(guard, send_under_fence)
        assert adcode == '310000'
        day = args['start_date'] if case == 'matched' else '2026-12-25'
        return pg.encode(dict(status='1', infocode='10000', count='1', forecasts=[
            dict(adcode=adcode, casts=[] if case == 'invalid' else [dict(date=day, dayweather='rain')])]))

    async def dns(*args, **kwargs):
        return [(2, 1, 6, '', ('93.184.216.34', 443))]

    async def page(transport, target):
        await confirm_model_write(transport.before_send, transport.send_under_fence)

        async def body():
            yield b'<p></p>' if case == 'empty' else EXCERPT.encode()

        async def close():
            pass

        return SimpleNamespace(status=200, content_encoding='identity', body=body(), close=close)

    with (patch.dict(os.environ, {pg.SWITCH: '1', pg.SUBJECTS: json.dumps([subject])}),
          patch('cj_agent.provider._m4_wire', wire), patch('cj_api.lio_city.catalog_response', catalogue),
          patch('cj_api.real_services.fetch_candidate', place), patch('cj_fact.live_source._weather_exchange', weather),
          patch('asyncio.BaseEventLoop.getaddrinfo', dns), patch('cj_fact.live_source.PinnedHTTPSTransport.__call__', page)):
        outcome, = worker.process()
    journal = budget.inspect()
    with database.connect(scope) as db:
        operations = db.execute('SELECT operation_key,registration_id,attempt_id FROM cj_run_metered_operation '
                                'WHERE scope=%s AND run_id=%s ORDER BY operation_key', (scope, outcome.run_id)).fetchall()
        effects = db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND kind='effect_committed' "
                             "ORDER BY sequence", (scope, outcome.run_id)).fetchall()
    # Only the registered tool's own sources count here; the same reply can cite independent fact cards.
    sources = [json.loads(s[len(SOURCE_EFFECT):]) for s, in effects if s.startswith(SOURCE_EFFECT)]
    unknown = case == 'invalid' or (name == 'fact' and case == 'empty')
    stopped = unknown or case == 'denied'
    expected_status = 'unknown' if unknown else 'failed' if stopped else 'completed'
    assert outcome.status == expected_status, (outcome.status, len(packets))
    if retry:
        assert len(packets) == 4
    else:
        assert len(packets) == (target_step if stopped else target_step + 1), len(packets)
    expected = {}
    if 'Shanghai' in question or 'Beijing' in question:
        expected['tool.lio_city.0'] = 'tool.lio_city.1'
    expected['model.tool_turn.0'] = 'model.tool_turn'
    if prior:
        expected.update({'tool.0.0': 'tool.place', 'model.tool_turn.1': 'model.tool_turn'})
    key = 'tool.1.0' if prior else 'tool.0.0'
    if dispatched:
        expected[key] = registration
    if not stopped:
        expected[f'model.tool_turn.{target_step}'] = 'model.tool_turn'
    if retry:
        if detail_case == 'reworded':
            expected['tool.2.0'] = 'tool.place'
        expected['model.tool_turn.3'] = 'model.tool_turn'
    assert [(k, reg) for k, reg, _ in operations] == sorted(expected.items()), operations
    attempts = {k: attempt for k, _, attempt in operations}
    assert [e['attempt_id'] for e in journal] == [attempts[k] for k in expected if expected[k] != 'tool.visitor_fact']
    for entry in journal:
        pending = unknown and entry['attempt_id'] == attempts[key]
        assert entry['state'] == ('INTENT' if pending else 'RECEIVED')
        assert (entry['receipt'] is None) == pending
    serialized = json.dumps(packets)
    assert 'PRIVATE' not in serialized and ENTRY['id'] not in serialized
    if stopped:
        reason = 'BudgetUnknown' if unknown else 'ProviderFailed'
        line, = audit.stopped
        assert f'run_id={outcome.run_id} status={expected_status} error={reason} ' in line, line
        assert not sources
        return
    if detail_case:
        choices = ['auto', 'auto', 'auto', 'none'] if retry else ['auto', 'auto', 'none']
        assert [packet['tool_choice'] for packet in packets] == choices
        hint = json.loads(packets[2]['messages'][-1]['content'])['next_step']
        assert hint == tools.no_results('place_detail')
        if retry:
            feedback = packets[3]['messages'][-1]
            assert (feedback['role'], feedback['tool_call_id']) == ('tool', 'call-3')
            if detail_case == 'duplicate':
                assert feedback['content'] == loop.ALREADY_LOOKED_UP
            else:
                result, = json.loads(feedback['content'])['results']
                assert result['name'] == 'place_search' and result['result']['query']['keyword'] == 'garden'
    last = packets[target_step]['messages'][-1]
    assert (last['role'], last['tool_call_id']) == ('tool', f'call-{target_step}')
    cited = [s for s in sources if s['key'] == key or s['key'].startswith(key + ':')]
    text = last['content']
    if case == 'mismatch':
        # The successful search and the mismatched follow-up both have an Amap source without a URL.
        search = json.loads(packets[1]['messages'][-1]['content'])['results'][0]['result']['source']
        assert search['title'] == 'Amap' and search['url'] is None
        assert [s for s in sources if s['key'].startswith('tool.')] == [dict(search, key='tool.0.0')]
        assert not cited
        replay = api.post('/v2/lio/messages', headers=headers, content=request_body)
        assert replay.status_code == 200 and replay.json() == posted.json()
        assert worker.process() == [] and budget.inspect() == journal
    if not dispatched:
        assert not cited
    if case == 'city':
        assert 'ask the traveler which city' in text
    elif case == 'missing':
        assert f'the field {missing} is missing' in text and tools.example(name) in text, text
        assert tools.parse(ToolCall('example', name, json.dumps(tools.EXAMPLES[name]))) == tools.EXAMPLES[name]
        assert 'Send the call again' not in text and 'only if another tool call is available' in text
        if name in ('weather', 'fact', 'visitor_fact'):
            assert packets[-1]['tool_choice'] == 'none'
            assert 'could not verify' in text
    else:
        if case == 'last-search':
            assert packets[-1]['tool_choice'] == 'none'
            hint = json.loads(text)['next_step']
            assert 'only if another tool call is available' in hint and 'could not find' in hint
            case = 'empty'
        check_result(name, case, text, cited, key)


def check_result(name, case, text, cited, key):
    _, registration, _, empty_hint = CASES[name]
    empty = case in ('empty', 'other-city')
    body = json.loads(text)
    row, = body['results']
    assert (row['name'], row['tool']) == (name, registration.removeprefix('tool.'))
    result = row['result']
    if case == 'mismatch':
        assert result['outcome'] == 'binding_mismatch' and result['places'] == result['routes'] == []
        assert result['source']['title'] == 'Amap' and result['source']['url'] is None
        assert '121.50,31.27' not in text
        target = 'place details' if name == 'place_detail' else 'route'
        assert 'could not verify the ' + target in body['next_step']
        assert 'Do not invent' in body['next_step'] and 'Do not repeat the same call' in body['next_step']
    elif case == 'upstream':
        assert result['outcome'] == 'rate_limited'
        assert 'Do not send the same call again' in body['next_step']
        assert 'say what you could not confirm' in body['next_step']
    elif empty:
        assert empty_hint in body['next_step'], body
        if name == 'place_detail':
            assert tools.example(name) in body['next_step']
    else:
        assert 'next_step' not in body
    if name == 'visitor_fact':
        assert result['data_origin'] == 'maintainer_summary'
        if empty:
            assert result['status'] == 'no_match' and result['entries'] == []
            assert ENTRY['text_en'] not in text and not cited
            assert 'Do not cite this lookup' in body['next_step']
            assert 'city is unknown' in body['next_step'] and 'Which city are you in?' in body['next_step']
        else:
            assert result['status'] == 'matched'
            entry, = result['entries']
            assert entry['text'] == ENTRY['text_en'] and entry['source_urls'] == ENTRY['source_urls']
            assert entry['checked_on'] == ENTRY['checked_on'] and entry['expires_on'] == ENTRY['expires_on']
            citation, = cited
            assert citation['url'] == entry['source_urls'][0] and ENTRY['checked_on'] in citation['title']
    else:
        source = result['source']
        assert source['observed_at']
        if case == 'matched':
            assert cited == [dict(source, key=key)], cited
    if registration == 'tool.place' and empty:
        assert result['outcome'] == 'no_results' and result['places'] == result['routes'] == []
    if name == 'weather':
        assert len(result['forecasts']) == (1 if case == 'matched' else 0)
    if name == 'fact':
        assert result['excerpts'][0]['text'] == EXCERPT and result['source']['url'] == NOTICE_URL


if __name__ == '__main__':
    harness = pg.projection.harness
    with patch.object(pg.lio_dispatch_concurrency_pg, 'check_dispatch', check), patch.object(
            harness, 'exercise', lambda auth, config: pg.projection.exercise(
                auth.parent / 'feedback', config, dispatch_check=True, extra_subjects=SUBJECTS)):
        harness.main()
