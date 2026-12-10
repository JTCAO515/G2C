"""F-3 step a (#2735): the new chain's tool list (cj_api.lio_harness.tools) and its host side (cj_api.lio_harness_tools).

The list is today's six tools, byte for byte; what the model reads when a call cannot run or finds nothing says what to
do next and shows a call that would pass. The host side runs on the stub worker of test_lio_harness_host, with the real
codecs (canonical_tool, _lio_tool_result) underneath.
"""
import json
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
PLACE = dict(query={}, outcome='found', routes=[], places=[dict(
    provider_id='B0FFFAB6J2', name='豫园', coordinate=dict(value=dict(raw='121.492156,31.227252')))],
    source=dict(endpoint='https://restapi.amap.com/v5/place/text', received_at=dict(iso8601='2026-12-10T08:00:00+08:00')))
NO_PLACE = dict(PLACE, places=[])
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


if __name__ == '__main__':
    unittest.main()
