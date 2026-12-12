"""#2657 R-2: signed two-turn conversations with the actual worker, private PG and offline supplier wires.

CJ_ENV=local TMPDIR=/tmp uv run --locked python -B backend/cj_api/tests/lio_harness_city_pg.py
"""
from datetime import datetime, timezone
import json
import os
from unittest.mock import patch

import lio_harness_pg as pg
from cj_api.lio_harness.tools import EXAMPLES
from cj_place.gaode import Response
from cj_place.https_transport import TransportResult
from lio_dispatch_concurrency_pg import city_catalog, confirm_model_write, flow, reject_unmocked_connection
from test_lio_city import node


CASES = (
    ('天津明天下雨吗', '120000'), ('Will it rain in Tianjin tomorrow?', '120000'),
    ('三亚天气', '460200'), ('Weather in Sanya?', '460200'),
    ('哈尔滨天气', '230100'), ('Will it be cold in Harbin in January?', '230100'),
    ('张家界天气', '430800'), ('Weather in Zhangjiajie?', '430800'),
    ('无锡明天会下雨吗', '320200'), ('Weather in Dalian?', '210200'),
    ('明天会下雨吗', '110000'), ('Will it rain tomorrow?', '110000'),
    ('天津和北京天气', None), ('Weather in Suzhou?', None),
    ('天气怎么样，潮州？', None), ('Will it rain in Atlantis?', None),
    ('明天Tianjin天气', '120000'), ('Weather in 三亚?', '460200'),
    ('我不在北京，天津明天有雨吗？', None), ('我不在北京，天津明天下雨吗？', None),
    ('Will it be sunny in Suzhou?', None),  # same ambiguity as Weather in Suzhou, above
)
# The model can supply a plausible but wrong code. Assert what the registered map transport
# actually sees, independently of the city it proposes and of the eventual reply.
PLACES = (
    ('潮州附近有什么好吃的？', '445100', None),
    ('Are there any restaurants in Foshan?', '440600', None),
    ('Are there any places to visit in Foshan?', '440600', None),
    ('我不在北京，天津附近有什么好吃的？', '120000', None),
    ('What about restaurants in Suzhou?', '341300', None),
    ('上海有什么好吃的呢？', '310000', '310000'),
    ('What about restaurants in Shanghai?', '310000', '310000'),
    ('上海有什么好吃的？', '110000', '310000'),
    ('那附近有什么好吃的呢？', '310000', '110000'),
    ('Any restaurants nearby?', '310000', '110000'),
    ('我上周在北京，潮州附近有什么好吃的？', '445100', None),
    ('I am no longer in Beijing. Any restaurants nearby?', '110000', None),
    # The only city recognized by the host belongs to another leg, in either order.
    ('Any restaurants in Foshan before I fly to Beijing?', '440600', None),
    ('请推荐潮州的餐厅，吃完再去北京。', '445100', None),
    ('我想在佛山吃饭，吃完再去上海。', '440600', None),
    ('Before I fly to Beijing, any restaurants in Foshan?', '110000', None),
    ('下一站是上海，先在佛山吃饭，推荐餐厅。', '310000', None),
    ('Restaurants in Shanghai before going to Foshan?', '310000', None),
    ('I will fly to Shanghai. Any restaurants nearby?', '310000', None),
    # Existence questions and explicit single-location requests. Deliberately wrong model codes.
    ('上海有没有餐厅？', '110000', '310000'),
    ('请推荐上海的餐厅。', '110000', '310000'),
    ('Are there any restaurants in Shanghai?', '110000', '310000'),
    ('In Shanghai, are there any restaurants?', '110000', '310000'),
    ('我现在在上海，附近有没有餐厅？', '110000', '310000'),
    # Explicit searches, recommendations and where-questions, with the wrong model code.
    ('Find restaurants in Shanghai.', '110000', '310000'),
    ('上海哪里有餐厅？', '110000', '310000'),
    ('Where can I eat in Shanghai?', '110000', '310000'),
    ('Can you recommend a restaurant in Shanghai?', '110000', '310000'),
    ('请问北京哪儿有博物馆？', '310000', '110000'),
    ('Where can I find a cafe in Beijing?', '310000', '110000'),
    ('Find restaurants in Foshan before I fly to Shanghai.', '310000', None),
    ('Can you recommend a restaurant in Suzhou?', '341300', None),
)
SUBJECTS = [f'm4-synthetic-city-{i}' for i in range((len(CASES) + len(PLACES)) * 2)]


async def catalogue(key, guard, *, send_under_fence):
    await confirm_model_write(guard, send_under_fence)
    response = json.loads(city_catalog())
    provinces = response['districts'][0]['districts']
    provinces.append(node('天津市', '120000', 'province'))
    for province, name, code in [('海南省', '三亚市', '460200'), ('黑龙江省', '哈尔滨市', '230100'),
                                 ('湖南省', '张家界市', '430800'), ('江苏省', '无锡市', '320200'),
                                 ('辽宁省', '大连市', '210200')]:
        existing = next((p for p in provinces if p['name'] == province), None)
        if existing is None:
            existing = node(province, code[:2] + '0000', 'province')
            provinces.append(existing)
        existing['districts'].append(node(name, code, 'city'))
    return pg.encode(response)


@patch('asyncio.open_connection', new=reject_unmocked_connection)
def check(api, _headers, database, auth, _subject, _scope, memory, root):
    scenarios = [(text, None, code) for text, code in CASES] + list(PLACES)
    for index, (question, model_city, expected) in enumerate(scenarios):
        for new in (False, True):
            subject = SUBJECTS[2 * index + new]
            subjects, scope = frozenset({subject}), pg.scope_for(pg.ISSUER, subject)
            headers = {'Authorization': 'Bearer ' + pg.dev_auth.token(auth, subject, 300),
                       'Content-Type': 'application/octet-stream'}
            budget = pg.AuthorizationBudget(root / subject, clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
            model = pg.MeteredDashScopeProvider(pg.DashScopeConfig(pg.M4_BASE, pg.M4_MODEL, 'local-only-fixture'), budget)
            services = pg.RealServices(model, 'local-only-fixture', subjects, demo_subjects=subjects, national_subjects=subjects)
            worker = pg.run_worker._worker_for_scope(
                database, model, auth, scope, pg.checker_for(auth), memory_configuration=memory,
                tools_configuration=pg.RealTools(services, buffered_streaming_subjects=subjects),
                draft_profile='needs-structured.1', assembly_planning=True, demo_planning=True, national_planning=True,
                lio_confirmation=pg.load_confirmation_signer(auth), lio_memory_enabled=False)
            locale = 'en' if question.isascii() else 'zh'
            prior = 'I was in Beijing last week.' if locale == 'en' else '我上周在北京'
            cid = None
            for mid, text in (('history', prior), ('question', question)):
                posted = api.post('/v2/lio/messages', headers=headers, content=pg.encode(dict(
                    version='LIO-message.2', message_id=mid, text=text, locale=locale,
                    **({'conversation_id': cid} if cid else {'new_conversation': True}))))
                assert posted.status_code == 200
                cid = posted.json()['conversation_id']
                codes = exercise(worker, database, scope, subject, new, text, mid, expected, model_city)
            timeline = api.get('/v2/lio/timeline', headers=headers, params={'conversation_id': cid})
            assert timeline.status_code == 200
            assert {m['message_id']: m['status'] for m in timeline.json()['messages']} == {
                'history': 'completed', 'question': 'completed'}
            print('PASS', index, 'new' if new else 'old', codes, flush=True)


def exercise(worker, database, scope, subject, new, text, mid, expected, model_city):
    packets, weather_codes, place_codes = [], [], []
    ask_weather = new and mid == 'question' and model_city is None
    ask_place = new and mid == 'question' and model_city is not None
    name = 'weather' if model_city is None else 'place_search'
    arguments = EXAMPLES[name] if model_city is None else dict(EXAMPLES[name], keyword='restaurant', city=model_city)

    async def wire(config, raw, guard, observation, *, send_under_fence=None):
        await confirm_model_write(guard, send_under_fence)
        packet = json.loads(raw)
        packets.append(packet)
        # Identical policy on both chains. The fixture's old intake returns a plain consult,
        # so without a confirmed city its answer model is offered neither weather nor place search.
        offered = {t['function']['name'] for t in packet.get('tools', [])}
        call = mid == 'question' and name in offered and packet['messages'][-1]['role'] != 'tool'
        if 'response_format' in packet:
            assert not new
            intake = flow(text, city=None, days=None, intent='consult', questions=(), index=int(mid == 'question'))
            intake.update(version='LIO-planning-intake.8', needs_tools=False, planning_request_index=None)
            delta = dict(content=json.dumps(intake))
        elif call:
            delta = dict(tool_calls=[dict(index=0, id=name + '-test', type='function',
                                          function=dict(name=name, arguments=json.dumps(arguments)))])
        else:
            delta = dict(content='I cannot confirm the forecast.' if text.isascii() else '我无法确认天气预报。')
        yield pg._M4_REQUEST_SENT
        observation['http_status'] = 200
        data = dict(id=f'{mid}-{len(packets)}', model=pg.M4_MODEL,
                    choices=[dict(index=0, delta=delta, finish_reason='tool_calls' if call else 'stop')],
                    usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))
        yield ('data: ' + json.dumps(data) + '\n\ndata: [DONE]\n\n').encode()

    async def weather(key, guard, *, adcode, send_under_fence):
        await confirm_model_write(guard, send_under_fence)
        weather_codes.append(adcode)
        return pg.encode(dict(status='1', infocode='10000', count='1', forecasts=[
            dict(adcode=adcode, casts=[dict(date=EXAMPLES['weather']['start_date'], dayweather='rain')])]))

    async def place(config, request, credentials, *, before_send, send_under_fence, **options):
        await confirm_model_write(before_send, send_under_fence)
        place_codes.append(request.query.city)
        payload = pg.encode(dict(status='1', info='OK', infocode='10000', count='0', pois=[]))
        return TransportResult('received', 'fixture', Response(
            request.binding_digest, request.origin, request.path, 200, payload, datetime.now(timezone.utc)))

    old = worker.lio_planning._old
    with (patch.dict(os.environ, {pg.SWITCH: str(int(new)), pg.SUBJECTS: json.dumps([subject])}),
          patch.object(old, 'execute', wraps=old.execute) as legacy,
          patch('cj_agent.provider._m4_wire', wire), patch('cj_api.lio_city.catalog_response', catalogue),
          patch('cj_api.real_services.fetch_candidate', place),
          patch('cj_fact.live_source._weather_exchange', weather)):
        outcome, = worker.process()
    assert outcome.status == 'completed', (text, new, outcome.status, len(packets))
    assert legacy.call_count == int(not new)
    if not new:
        _, binding, state, original_text, original = legacy.call_args.args
        assert binding.message_id == mid and state.status == 'running' and state.sequence == 1
        assert original_text.encode() == text.encode() and original.locale == ('en' if text.isascii() else 'zh')
    if ask_place:
        assert len(packets) == 2 and 'response_format' not in packets[0]
    else:
        assert len(packets) == 1 + int(ask_weather) + int('response_format' in packets[0]), (text, new, len(packets))
    messages = packets[0]['messages']
    assert messages[0]['content'].startswith(pg.prompt.SYSTEM_PROMPT) == new
    assert any(m['role'] == 'user' and text in m['content'] for m in messages)
    assert weather_codes == ([expected] if ask_weather and expected else []), (text, weather_codes)
    assert place_codes == ([expected] if ask_place and expected else []), (text, place_codes)
    with database.connect(scope) as db:
        calls = db.execute('SELECT registration_id FROM cj_run_metered_operation WHERE scope=%s AND run_id=%s',
                           (scope, outcome.run_id)).fetchall()
    assert calls.count(('tool.place',)) == len(place_codes)
    assert calls.count(('tool.weather',)) == len(weather_codes)
    assert calls.count(('tool.lio_city.1',)) <= 1
    if ask_weather or ask_place:
        assert calls.count(('tool.lio_city.1',)) == int(expected is not None or 'Suzhou' in text)
        assert packets[1]['messages'][-1]['role'] == 'tool'
        if not expected:
            assert 'No destination city is confirmed' in packets[1]['messages'][-1]['content']
    return weather_codes if model_city is None else place_codes


if __name__ == '__main__':
    harness = pg.projection.harness
    with patch.object(pg.lio_dispatch_concurrency_pg, 'check_dispatch', check), \
         patch.object(harness, 'exercise', lambda auth, config: pg.projection.exercise(
             auth.parent / 'city', config, dispatch_check=True, extra_subjects=SUBJECTS)):
        harness.main()
