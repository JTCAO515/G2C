"""F-3 step a (#2735): the new chain's tool list (cj_api.lio_harness.tools) and its host side (cj_api.lio_harness_tools).

The list is today's six tools, byte for byte; what the model reads when a call cannot run or finds nothing says what to
do next and shows a call that would pass. The host side runs on the stub worker of test_lio_harness_host, with the real
codecs (canonical_tool, _lio_tool_result) underneath.
"""
import json
from pathlib import Path
import unittest

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_api import lio_harness_host as host
from cj_api import lio_harness_tools as host_tools
from cj_api.lio_city import CityReference
from cj_api.lio_harness import tools
from cj_api.lio_harness.data import ToolCall, ToolResult
from cj_api.lio_harness.intents import TOOL_NAMES
from cj_api.real_services import NATIONAL_TOOLS
from cj_usage.metered_exit import BudgetUnknown

from test_lio_harness_host import SHANGHAI, WEATHER, Worker

CITY = CityReference(**SHANGHAI)
PLACE = dict(query={}, outcome='ok', routes=[], places=[dict(
    provider_id='B0FFFAB6J2', name='豫园', coordinate=dict(value=dict(raw='121.492156,31.227252')))],
    source=dict(endpoint='https://restapi.amap.com/v5/place/text', received_at=dict(iso8601='2026-12-10T08:00:00+08:00')))
NO_PLACE = dict(PLACE, places=[], outcome='no_results')
FACT = dict(source_url='https://en.nia.gov.cn/n147418/n147463/index.html', retrieved_at='2026-12-10T08:00:00+08:00',
            excerpts=[dict(text='240-Hour Visa-Free Transit Policy')])
VISITOR = dict(data_origin='local', status='found', entries=[dict(
    id='payment-1', text_zh='外卡可绑定支付宝。', text_en='Foreign cards can be added to Alipay.',
    source_urls=['https://www.pbc.gov.cn/'], checked_on='2026-12-01', expires_on='2027-03-01')])
TABLE = {'tool.place': PLACE, 'tool.weather': WEATHER, 'tool.fact': FACT, 'tool.visitor_fact': VISITOR}


def context(worker, *, city=CITY, chinese=False):
    run = host._Run(worker, type('Binding', (), {'run_id': 'run-1'})(), type('State', (), {'sequence': 1})())
    run.model_calls = 1
    return host_tools.ToolContext(run, city=city, chinese=chinese)


def one(name, arguments, *, table=TABLE, city=CITY, chinese=False):
    worker = Worker(tools_table=table)
    parsed = tools.parse(ToolCall('c1', name, json.dumps(arguments)))
    if isinstance(parsed, ToolResult):
        return parsed, worker
    return host_tools.call(name, parsed, context(worker, city=city, chinese=chinese)), worker


class TheList(unittest.TestCase):

    def test_step_a_defines_todays_six_tools_byte_for_byte_and_in_order(self):
        self.assertEqual(json.dumps(list(tools.TOOLS), sort_keys=False), json.dumps(NATIONAL_TOOLS, sort_keys=False))
        self.assertEqual(tools.NAMES, TOOL_NAMES)

    def test_every_tool_is_in_exactly_one_of_the_four_groups(self):
        self.assertEqual(set(tools.GROUPS), {'policy_and_facts', 'places_and_routes', 'intercity', 'right_now'})
        grouped = [name for names in tools.GROUPS.values() for name in names]
        self.assertEqual(sorted(grouped), sorted(tools.NAMES))

    def test_every_example_is_a_call_parse_accepts(self):
        for name in tools.NAMES:
            with self.subTest(name=name):
                self.assertEqual(tools.parse(ToolCall('c', name, json.dumps(tools.EXAMPLES[name]))), tools.EXAMPLES[name])


class Parse(unittest.TestCase):

    def refused(self, name, arguments):
        result = tools.parse(ToolCall('c', name, arguments if isinstance(arguments, str) else json.dumps(arguments)))
        self.assertIsInstance(result, ToolResult)
        self.assertFalse(result.ok)
        # Every refusal shows the tool's correct call.
        self.assertIn(name + '(' + json.dumps(tools.EXAMPLES[name], ensure_ascii=False, separators=(', ', ': ')), result.content)
        return result.content

    def test_each_kind_of_wrong_arguments_is_named(self):
        cases = [
            ('place_search', '{"keyword": "Yu', 'were not one JSON object'),
            ('place_search', [1, 2], 'were not one JSON object'),
            ('place_search', dict(keyword='Yu Garden', city='310000'), 'the fields page, page_size are missing'),
            ('place_detail', {}, 'the field provider_id is missing'),
            ('place_detail', dict(provider_id='B0', name='x'), 'name is not part of this tool'),
            ('place_route', dict(tools.EXAMPLES['place_route'], mode='cycling'), 'mode must be one of walking, driving'),
            ('place_search', dict(tools.EXAMPLES['place_search'], page_size=50), 'page_size must be from 1 to 25'),
            ('place_search', dict(tools.EXAMPLES['place_search'], page='1'), 'page must be a whole number'),
            ('place_search', dict(tools.EXAMPLES['place_search'], keyword=''), 'keyword must be 1 to 256 characters'),
            ('weather', dict(start_date='12/10', end_date='2026-12-11'), 'start_date must be a date written YYYY-MM-DD'),
            ('fact', dict(start_date='2026-12-11', end_date='2026-12-10'), 'start_date is after end_date'),
            ('weather', dict(start_date='2026-W50-4', end_date='2026-12-11'), 'start_date must be a date written YYYY-MM-DD'),
            ('visitor_fact', dict(topic='visa'), 'topic must be one of payment, passport_booking'),
            ('visitor_fact', dict(topic=3), 'topic must be a string'),
        ]
        for name, arguments, problem in cases:
            with self.subTest(name=name, arguments=arguments):
                self.assertIn(problem, self.refused(name, arguments))

    def test_optional_fields_may_be_left_out(self):
        self.assertEqual(tools.parse(ToolCall('c', 'visitor_fact', '{"topic": "emergency"}')), dict(topic='emergency'))
        self.assertEqual(tools.parse(ToolCall('c', 'visitor_fact', '{"topic": "emergency", "city": "上海"}')),
                         dict(topic='emergency', city='上海'))
        # null for an optional field is the field left out; for a required one it is still wrong.
        self.assertEqual(tools.parse(ToolCall('c', 'visitor_fact', '{"topic": "emergency", "city": null}')), dict(topic='emergency'))
        self.assertIn('topic must be a string', tools.parse(ToolCall('c', 'visitor_fact', '{"topic": null}')).content)

    def test_a_name_outside_the_list_is_the_loops_to_answer(self):
        with self.assertRaises(KeyError):
            tools.parse(ToolCall('c', 'lookup_fact', '{}'))


class Runs(unittest.TestCase):

    def test_each_tool_runs_on_its_registered_operation_once(self):
        for name, registration in (('place_search', 'tool.place'), ('place_detail', 'tool.place'),
                                   ('place_route', 'tool.place'), ('weather', 'tool.weather'), ('fact', 'tool.fact'),
                                   ('visitor_fact', 'tool.visitor_fact')):
            with self.subTest(name=name):
                result, worker = one(name, tools.EXAMPLES[name])
                self.assertTrue(result.ok, result.content)
                self.assertEqual([op[1] for op in worker.operations], [registration])
                self.assertEqual(worker.operations[0][0], 'tool.0.0')
                body = json.loads(result.content)
                self.assertEqual(body['results'][0]['name'], name)
                self.assertNotIn('next_step', body)

    def test_the_lookup_sent_is_the_one_the_old_tool_port_sent(self):
        from cj_api.real_services import canonical_tool
        for name in tools.NAMES:
            with self.subTest(name=name):
                _, worker = one(name, tools.EXAMPLES[name])
                _, expected = canonical_tool(name, json.dumps(tools.EXAMPLES[name]), city=CITY)
                self.assertEqual(worker.operations[0][2][0], expected)
                self.assertIs(worker.operations[0][2][2], CITY)

    def test_sources_carry_the_provider_and_the_time_it_was_read(self):
        result, _ = one('fact', tools.EXAMPLES['fact'])
        self.assertEqual([(s.title, s.url) for s in result.sources], [('National Immigration Administration', FACT['source_url'])])
        result, _ = one('visitor_fact', tools.EXAMPLES['visitor_fact'], chinese=True)
        self.assertEqual([s.title for s in result.sources], ['旅行信息（2026-12-01核对）'])
        self.assertIn('外卡可绑定支付宝。', result.content)


class SameAsTheOldPort(unittest.TestCase):
    """Every call parse accepts runs exactly as lio_harness_host.WorkerTools.call ran it: the same operations with the
    same arguments, the same events, and the same result apart from the added next_step."""

    def both(self, name, arguments, table, city):
        old_worker, new_worker = Worker(tools_table=table), Worker(tools_table=table)
        old_ctx, new_ctx = context(old_worker, city=city), context(new_worker, city=city)
        old_events, new_events = [], []
        old_ctx.run.event = lambda *event: old_events.append(event)
        new_ctx.run.event = lambda *event: new_events.append(event)
        call = ToolCall('c1', name, json.dumps(arguments))
        old = host.WorkerTools(old_ctx.run, city, False).call(call, None, None)
        parsed = tools.parse(call)
        self.assertNotIsInstance(parsed, ToolResult)
        new = host_tools.call(name, parsed, new_ctx)
        self.assertEqual(new_worker.operations, old_worker.operations)
        self.assertEqual(new_events, old_events)
        self.assertEqual(new.sources, old.sources)
        body = json.loads(new.content)
        body.pop('next_step', None)
        self.assertEqual(body, json.loads(old.content))

    def test_each_tool_with_and_without_a_confirmed_city(self):
        for name in tools.NAMES:
            for city in (CITY, None):
                if city is None and name in tools.CITY_TOOLS:
                    continue  # the loop refuses these before the tool port (loop.gated, NEEDS_CITY)
                with self.subTest(name=name, city=city):
                    self.both(name, tools.EXAMPLES[name], TABLE, city)

    def test_empty_and_failed_results(self):
        for registration, data in (('tool.place', NO_PLACE), ('tool.place', dict(NO_PLACE, outcome='rate_limited')),
                                   ('tool.weather', dict(WEATHER, forecasts=[]))):
            name = 'place_search' if registration == 'tool.place' else 'weather'
            with self.subTest(registration=registration, outcome=data.get('outcome')):
                self.both(name, tools.EXAMPLES[name], dict(TABLE, **{registration: data}), CITY)


PINNED = Path(__file__).with_name('lio_harness_tools_results.v1.json')


def pinned_cases():
    """The calls of lio_harness_tools_results.v1.json: every tool working, with and without a city where it needs
    none, and each way it can come back empty or fail."""
    examples = tools.EXAMPLES
    cases = []
    for name in tools.NAMES:
        cases.append((f'{name}.ok', name, examples[name], TABLE, CITY))
        if name not in tools.CITY_TOOLS:
            cases.append((f'{name}.ok.no_city', name, examples[name], TABLE, None))
    cases += [
        ('place_search.no_results', 'place_search', examples['place_search'], dict(TABLE, **{'tool.place': NO_PLACE}), CITY),
        ('place_search.rate_limited', 'place_search', examples['place_search'],
         dict(TABLE, **{'tool.place': dict(NO_PLACE, outcome='rate_limited')}), CITY),
        ('weather.empty', 'weather', examples['weather'], dict(TABLE, **{'tool.weather': dict(WEATHER, forecasts=[])}), CITY),
        ('weather.provider_failed', 'weather', examples['weather'], dict(TABLE, **{'tool.weather': ProviderFailed('x')}), CITY),
        ('place_route.codec_refuses', 'place_route', dict(examples['place_route'], origin_coordinate='121.49'), TABLE, CITY),
        ('weather.no_city', 'weather', examples['weather'], TABLE, None),
    ]
    return cases


class Pinned(unittest.TestCase):
    """call() against a recorded copy of what it returned when #3027 was reviewed: the whole result, its sources, the
    progress events and the operations run. SameAsTheOldPort checks the same calls against the old host port and goes
    once the host runs on call() (M wiring); this record stays."""

    def test_each_call_returns_what_was_recorded(self):
        recorded = {item['id']: item for item in json.loads(PINNED.read_text(encoding='utf-8'))['results']}
        cases = pinned_cases()
        self.assertEqual([case[0] for case in cases], list(recorded))
        for case_id, name, arguments, table, city in cases:
            with self.subTest(case=case_id):
                worker = Worker(tools_table=table)
                ctx = context(worker, city=city)
                events = []
                ctx.run.event = lambda *event: events.append(list(event))
                with self.assertNoLogs('cj_usage.audit', 'WARNING'):
                    result = host_tools.call(name, tools.parse(ToolCall('c1', name, json.dumps(arguments))), ctx)
                want = recorded[case_id]
                self.assertEqual(result.ok, want['ok'])
                self.assertEqual(result.content, want['content'])
                self.assertEqual([[source.title, source.url] for source in result.sources], want['sources'])
                self.assertEqual(events, want['events'])
                self.assertEqual([operation[1] for operation in worker.operations], want['operations'])


class Query(unittest.TestCase):
    """query(): what call() sends, normalised; the same value the host's WorkerTools.query gives for the raw call."""

    def test_query_is_what_call_sends_and_what_the_host_computes(self):
        for name in tools.NAMES:
            for city in (CITY, None):
                if city is None and name in tools.CITY_TOOLS:
                    continue
                with self.subTest(name=name, city=city):
                    raw = ToolCall('c1', name, json.dumps(tools.EXAMPLES[name]))
                    worker = Worker(tools_table=TABLE)
                    ctx = context(worker, city=city)
                    got = host_tools.query(name, tools.parse(raw), ctx)
                    self.assertEqual(got, host.WorkerTools(ctx.run, city, False).query(raw))
                    host_tools.call(name, tools.parse(raw), ctx)
                    sent = worker.operations[0][2][0]
                    self.assertEqual(got, (worker.operations[0][1].split('.', 1)[1],
                                           json.dumps(sent, sort_keys=True, ensure_ascii=False, default=str)))

    def test_the_same_lookup_written_differently_is_one_query(self):
        ctx = context(Worker(tools_table=TABLE))
        a = dict(start_date='2026-12-10', end_date='2026-12-11')
        b = dict(end_date='2026-12-11', start_date='2026-12-10')
        self.assertEqual(host_tools.query('weather', a, ctx), host_tools.query('weather', b, ctx))
        self.assertEqual(host_tools.query('visitor_fact', dict(topic='payment'), ctx),
                         host_tools.query('visitor_fact', tools.parse(ToolCall('c', 'visitor_fact', '{"city": null, "topic": "payment"}')), ctx))
        self.assertNotEqual(host_tools.query('weather', a, ctx),
                            host_tools.query('weather', dict(a, end_date='2026-12-12'), ctx))

    def test_nothing_sent_is_no_query(self):
        self.assertIsNone(host_tools.query('weather', tools.EXAMPLES['weather'], context(Worker(), city=None)))
        self.assertIsNone(host_tools.query('place_route', dict(tools.EXAMPLES['place_route'], origin_coordinate='121.49'),
                                           context(Worker())))


class WhenItCannot(unittest.TestCase):
    """The four cases #2735 names: no confirmed city, wrong arguments, the provider failing, nothing found."""

    def test_no_confirmed_city_says_to_ask_for_it_and_runs_nothing(self):
        for name in tools.CITY_TOOLS:
            with self.subTest(name=name):
                result, worker = one(name, tools.EXAMPLES[name], city=None)
                self.assertFalse(result.ok)
                self.assertEqual(result.content, tools.needs_city(name))
                self.assertIn('Which city are you in?', result.content)
                self.assertEqual(worker.operations, [])
        # The guidance and the official excerpt need no city.
        self.assertTrue(one('visitor_fact', dict(topic='emergency'), city=None)[0].ok)

    def test_a_provider_failure_says_not_to_repeat_it(self):
        for error in (ProviderUnknown('x'), ProviderFailed('x')):
            with self.subTest(error=type(error).__name__):
                with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                    result, worker = one('weather', tools.EXAMPLES['weather'], table={'tool.weather': error})
                self.assertFalse(result.ok)
                self.assertEqual(result.content, tools.upstream_failed('weather'))
                self.assertIn('Do not send the same call again', result.content)
                self.assertIn('LIO_HARNESS_TOOL_FAILED run_id=run-1 tool=weather error=' + type(error).__name__, logs.output[0])
                self.assertEqual(len(worker.operations), 1)

    def test_nothing_found_comes_back_with_what_to_try_next(self):
        result, _ = one('place_search', tools.EXAMPLES['place_search'], table=dict(TABLE, **{'tool.place': NO_PLACE}))
        self.assertTrue(result.ok)
        body = json.loads(result.content)
        self.assertEqual(body['next_step'], tools.no_results('place_search'))
        self.assertIn('shorter or more common keyword', body['next_step'])
        for name, registration, empty in (('weather', 'tool.weather', dict(WEATHER, forecasts=[])),
                                          ('fact', 'tool.fact', dict(FACT, excerpts=[])),
                                          ('visitor_fact', 'tool.visitor_fact', dict(VISITOR, entries=[]))):
            with self.subTest(name=name):
                result, _ = one(name, tools.EXAMPLES[name], table=dict(TABLE, **{registration: empty}))
                self.assertEqual(json.loads(result.content)['next_step'], tools.no_results(name))

    def test_a_place_lookup_the_provider_could_not_answer_says_not_to_repeat_it(self):
        # The place lookup returns these as data with no places, not as an error: not "nothing matched, try again".
        for outcome in ('rate_limited', 'provider_error', 'unknown', 'invalid_response', 'unavailable'):
            with self.subTest(outcome=outcome):
                result, _ = one('place_search', tools.EXAMPLES['place_search'],
                                table=dict(TABLE, **{'tool.place': dict(NO_PLACE, outcome=outcome)}))
                self.assertEqual(json.loads(result.content)['next_step'], tools.upstream_failed('place_search'))
        for outcome in ('binding_mismatch', 'stale', 'unsupported'):
            with self.subTest(outcome=outcome):
                result, _ = one('place_search', tools.EXAMPLES['place_search'],
                                table=dict(TABLE, **{'tool.place': dict(NO_PLACE, outcome=outcome)}))
                self.assertNotIn('next_step', json.loads(result.content))

    def test_arguments_the_codec_refuses_still_show_a_correct_call(self):
        # Fits the definition but not the route codec: a coordinate that is not "longitude,latitude".
        result, worker = one('place_route', dict(tools.EXAMPLES['place_route'], origin_coordinate='121.49'))
        self.assertFalse(result.ok)
        self.assertIn(tools.example('place_route'), result.content)
        self.assertEqual(worker.operations, [])

    def test_the_allowance_per_run_is_unchanged(self):
        from cj_api.lio_harness.loop import MAX_CALLS_PER_TURN
        worker = Worker(tools_table=TABLE)
        ctx = context(worker)
        ctx.run.lookups = MAX_CALLS_PER_TURN
        result = host_tools.call('weather', tools.EXAMPLES['weather'], ctx)
        self.assertEqual((result.ok, result.content), (False, host_tools.TOO_MANY_LOOKUPS))
        self.assertEqual(worker.operations, [])

    def test_metering_and_authorisation_errors_reach_the_host(self):
        with self.assertRaises(BudgetUnknown):
            one('weather', tools.EXAMPLES['weather'], table={'tool.weather': BudgetUnknown('budget')})
        with self.assertRaises(ProviderFailed):
            one('place_search', tools.EXAMPLES['place_search'], table={'tool.place': dict(PLACE, provider_code='10012')})

    def test_a_place_service_without_permission_leaves_its_audit_line(self):
        """#2878: before the RUN fails on Gaode's 10012 the audit log names the code and the tool, as the old host did."""
        for name in ('place_search', 'place_detail', 'place_route'):
            with self.subTest(name=name), self.assertLogs('cj_usage.audit', 'WARNING') as logs, \
                    self.assertRaises(ProviderFailed):
                one(name, tools.EXAMPLES[name], table={'tool.place': dict(PLACE, provider_code='10012')})
            self.assertEqual(logs.output, [f'WARNING:cj_usage.audit:LIO_TOOL_PROVIDER_DENIED run_id=run-1 code=10012 tool={name}'])


class HostWiring(unittest.TestCase):
    """lio_harness_host.WorkerTools is parse, then lio_harness_tools (F-3 host wiring)."""

    def port(self, worker, city=CITY):
        return host.WorkerTools(context(worker, city=city).run, city, False)

    def test_definitions_are_the_packages_tools(self):
        self.assertIs(self.port(Worker()).definitions(), tools.TOOLS)

    def test_call_gives_the_parse_refusal_and_sends_nothing(self):
        worker = Worker(tools_table=TABLE)
        raw = ToolCall('c1', 'weather', json.dumps(dict(when='tomorrow')))
        expected = tools.parse(raw)
        self.assertIsInstance(expected, ToolResult)
        result = self.port(worker).call(raw, None, None)
        self.assertEqual(result, expected)
        self.assertFalse(result.ok)
        self.assertEqual(worker.operations, [])

    def test_call_runs_a_parsed_call_through_the_host_tools(self):
        worker = Worker(tools_table=TABLE)
        raw = ToolCall('c1', 'weather', json.dumps(tools.EXAMPLES['weather']))
        result = self.port(worker).call(raw, None, None)
        self.assertTrue(result.ok)
        self.assertEqual(json.loads(result.content)['results'][0]['name'], 'weather')
        self.assertEqual(worker.operations[0][0], 'tool.0.0')

    def test_query_is_the_host_tools_query_when_it_has_one(self):
        raw = ToolCall('c1', 'weather', json.dumps(tools.EXAMPLES['weather']))
        worker = Worker(tools_table=TABLE)
        ctx = context(worker)
        self.assertEqual(self.port(worker).query(raw), host_tools.query('weather', tools.EXAMPLES['weather'], ctx))

    def test_query_falls_back_to_the_loops_when_the_host_tools_give_none(self):
        from cj_api.lio_harness.loop import query_of
        worker = Worker(tools_table=TABLE)
        # No confirmed city: lio_harness_tools.query has nothing to send, so the call is just itself.
        raw = ToolCall('c1', 'weather', json.dumps(tools.EXAMPLES['weather']))
        self.assertIsNone(host_tools.query('weather', tools.EXAMPLES['weather'], context(worker, city=None)))
        self.assertEqual(self.port(worker, city=None).query(raw), query_of(raw))
        # Arguments parse refuses, and a name the tools do not have: also just themselves.
        for bad in (ToolCall('c2', 'weather', '{"when": "x"}'), ToolCall('c3', 'nope', '{"a": 1}'),
                    ToolCall('c4', 'weather', '{"start')):
            with self.subTest(arguments=bad.arguments):
                self.assertEqual(self.port(worker).query(bad), query_of(bad))


if __name__ == '__main__':
    unittest.main()
