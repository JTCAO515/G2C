"""F-3 step a (#2735): the new chain's tool list (cj_api.lio_harness.tools) and its host side (cj_api.lio_harness_tools).

Only the two RUN-local label descriptions differ; what the model reads when a call cannot run or finds nothing says what to
do next and shows a call that would pass. The host side runs on the stub worker of test_lio_harness_host, with the real
codecs (canonical_tool, _lio_tool_result) underneath.
"""
import dataclasses
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_api import lio_harness_host as host
from cj_api import lio_harness_tools as host_tools
from cj_api.lio_city import CityReference
from cj_api.lio_harness import switch, tools
from cj_api.lio_harness.data import ToolCall, ToolResult
from cj_api.lio_harness.intents import TOOL_NAMES
from cj_api.real_services import NATIONAL_TOOLS
from cj_usage.metered_exit import BudgetUnknown

from test_lio_harness_host import SHANGHAI, WEATHER, Worker

CITY = CityReference(**SHANGHAI)
PLACE = dict(query={}, outcome='ok', routes=[], places=[dict(
    provider_id='B0FFFAB6J2', name='豫园', name_zh='豫园', coordinate=dict(value=dict(raw='121.492156,31.227252')))],
    source=dict(endpoint='https://restapi.amap.com/v5/place/text', received_at=dict(iso8601='2026-12-10T08:00:00+08:00')))
NO_PLACE = dict(PLACE, places=[], outcome='no_results')
FACT = dict(source_url='https://en.nia.gov.cn/n147418/n147463/index.html', retrieved_at='2026-12-10T08:00:00+08:00',
            excerpts=[dict(text='240-Hour Visa-Free Transit Policy')])
VISITOR = dict(data_origin='local', status='found', entries=[dict(
    id='payment-1', text_zh='外卡可绑定支付宝。', text_en='Foreign cards can be added to Alipay.',
    source_urls=['https://www.pbc.gov.cn/'], checked_on='2026-12-01', expires_on='2027-03-01')])
# Matches cj_fact.visitor.lookup's real empty shape; VISITOR above stays unchanged for lio_harness_tools_results.v1.json.
VISITOR_EMPTY = dict(data_origin='maintainer_summary', status='no_match', entries=[])
TABLE = {'tool.place': PLACE, 'tool.weather': WEATHER, 'tool.fact': FACT, 'tool.visitor_fact': VISITOR}


# A prior search in the same RUN. Keep the provider inputs independent of the model's examples.
PRIOR = {
    'Yu Garden (1)': dict(provider_id='B0FFFAB6J2', entrance_coordinate=dict(value=dict(raw='121.492156,31.227252'))),
    'The Bund (2)': dict(provider_id='B00155LJ6V', coordinate=dict(value=dict(raw='121.490317,31.240018'))),
}


def context(worker, *, city=CITY, chinese=False, followup=None):
    run = host._Run(worker, type('Binding', (), {'run_id': 'run-1'})(), type('State', (), {'sequence': 1})())
    if followup in ('place_detail', 'place_route'):
        run.place_refs.update(PRIOR)
    run.model_calls = 1
    return host_tools.ToolContext(run, city=city, chinese=chinese)


def one(name, arguments, *, table=TABLE, city=CITY, chinese=False):
    worker = Worker(tools_table=table)
    parsed = tools.parse(ToolCall('c1', name, json.dumps(arguments)))
    if isinstance(parsed, ToolResult):
        return parsed, worker
    return host_tools.call(name, parsed, context(worker, city=city, chinese=chinese, followup=name)), worker


class TheList(unittest.TestCase):

    def test_only_the_two_place_label_descriptions_differ_from_the_national_tools(self):
        expected = json.loads(json.dumps(NATIONAL_TOOLS))
        changed = []
        for tool in expected:
            fn = tool['function']
            if fn['name'] in ('place_detail', 'place_route'):
                description = tools.PLACE_LABEL_DESCRIPTIONS[fn['name']]
                self.assertNotEqual(description, fn['description'])
                fn['description'] = description
                changed.append(fn['name'])
        self.assertEqual(changed, ['place_detail', 'place_route'])
        self.assertEqual(json.dumps(list(tools.TOOLS), sort_keys=False), json.dumps(expected, sort_keys=False))
        self.assertEqual(tools.NAMES, TOOL_NAMES)

    def test_every_tool_is_in_exactly_one_of_the_four_groups(self):
        self.assertEqual(set(tools.GROUPS), {'policy_and_facts', 'places_and_routes', 'intercity', 'right_now'})
        grouped = [name for names in tools.GROUPS.values() for name in names]
        self.assertEqual(sorted(grouped), sorted(tools.NAMES))

    def test_every_example_is_a_call_parse_accepts(self):
        for name in tools.NAMES:
            with self.subTest(name=name):
                self.assertEqual(tools.parse(ToolCall('c', name, json.dumps(tools.EXAMPLES[name]))), tools.EXAMPLES[name])
        with patch.dict(os.environ, {switch.CURRENCY: '1', switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1'}):
            for name in tools.OPTIONAL_NAMES + tools.F3_NAMES + tools.TRANSIT_NAMES:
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
                internal = tools.EXAMPLES[name].copy()
                if name == 'place_detail':
                    internal['provider_id'] = 'B0FFFAB6J2'
                elif name == 'place_route':
                    internal.update(origin_provider_id='B0FFFAB6J2', destination_provider_id='B00155LJ6V')
                _, expected = canonical_tool(name, json.dumps(internal), city=CITY)
                self.assertEqual(worker.operations[0][2][0], expected)
                self.assertIs(worker.operations[0][2][2], CITY)

    def test_sources_carry_the_provider_and_the_time_it_was_read(self):
        result, _ = one('fact', tools.EXAMPLES['fact'])
        self.assertEqual([(s.title, s.url) for s in result.sources], [('National Immigration Administration', FACT['source_url'])])
        result, _ = one('visitor_fact', tools.EXAMPLES['visitor_fact'], chinese=True)
        self.assertEqual([s.title for s in result.sources], ['旅行信息（2026-12-01核对）'])
        self.assertIn('外卡可绑定支付宝。', result.content)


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


def recorded_sources(result):
    """Every field of each source: the key ties a citation to its trace line, observed_at is when it was read."""
    return [dataclasses.asdict(source) for source in result.sources]


def recorded_operations(worker):
    """Each registered operation run: its key, registration, the lookup sent, the operation reference and the city
    (a lookup without a confirmed city passes none)."""
    return [dict(key=key, registration=registration, sent=json.loads(passed[0]), reference=passed[1],
                 city=[None if city is None else city.adcode for city in passed[2:]])
            for key, registration, passed in worker.operations]


class Pinned(unittest.TestCase):
    """call() against a recorded copy of what it returned when #3027 was reviewed: the whole result, every field of its
    sources, the progress events and each operation run with the lookup it sent (#3039 review P2). The old-port
    comparison is gone now that the host runs on call() (M wiring); this record stays."""

    def test_each_call_returns_what_was_recorded(self):
        recorded = {item['id']: item for item in json.loads(PINNED.read_text(encoding='utf-8'))['results']}
        cases = pinned_cases()
        self.assertEqual([case[0] for case in cases], list(recorded))
        for case_id, name, arguments, table, city in cases:
            with self.subTest(case=case_id):
                worker = Worker(tools_table=table)
                ctx = context(worker, city=city, followup=name)
                events = []
                ctx.run.event = lambda *event: events.append(list(event))
                with self.assertNoLogs('cj_usage.audit', 'WARNING'):
                    result = host_tools.call(name, tools.parse(ToolCall('c1', name, json.dumps(arguments))), ctx)
                want = recorded[case_id]
                self.assertEqual(result.ok, want['ok'])
                self.assertEqual(result.content, want['content'])
                if name.startswith('place_'):
                    for entry in PRIOR.values():
                        self.assertNotIn(entry['provider_id'], result.content)
                    if case_id.endswith('.ok'):
                        row, = json.loads(result.content)['results'][0]['result']['places']
                        self.assertEqual(ctx.run.place_refs[row['provider_id']], PLACE['places'][0])
                self.assertEqual(recorded_sources(result), want['sources'])
                self.assertEqual(events, want['events'])
                self.assertEqual(recorded_operations(worker), want['operations'])


class Query(unittest.TestCase):
    """query(): what call() sends, normalised."""

    def test_query_is_what_call_sends_and_what_the_host_computes(self):
        for name in tools.NAMES:
            for city in (CITY, None):
                if city is None and name in tools.CITY_TOOLS:
                    continue
                with self.subTest(name=name, city=city):
                    raw = ToolCall('c1', name, json.dumps(tools.EXAMPLES[name]))
                    worker = Worker(tools_table=TABLE)
                    ctx = context(worker, city=city, followup=name)
                    got = host_tools.query(name, tools.parse(raw), ctx)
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
        self.assertIsNone(host_tools.query('place_route', dict(tools.EXAMPLES['place_route'], origin_coordinate='121.49'),
                                           context(Worker(), followup='place_route')))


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
                                          ('visitor_fact', 'tool.visitor_fact', VISITOR_EMPTY)):
            with self.subTest(name=name):
                result, _ = one(name, tools.EXAMPLES[name], table=dict(TABLE, **{registration: empty}))
                body = json.loads(result.content)
                self.assertEqual(body['next_step'], tools.no_results(name))
                if name == 'visitor_fact':
                    self.assertEqual(body['results'][0]['result'], VISITOR_EMPTY)
                    self.assertEqual(result.sources, ())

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

    def test_only_mismatched_details_and_routes_get_the_new_guidance(self):
        for name, target in [('place_detail', 'place details'), ('place_route', 'route')]:
            for outcome in ('binding_mismatch', 'stale', 'unsupported'):
                with self.subTest(tool=name, outcome=outcome):
                    data = dict(NO_PLACE, outcome=outcome)
                    result, worker = one(name, tools.EXAMPLES[name], table={'tool.place': data})
                    self.assertTrue(result.ok)  # The registered call returned an outcome.
                    self.assertEqual([op[1] for op in worker.operations], ['tool.place'])
                    body = json.loads(result.content)
                    row, = body['results']
                    self.assertEqual(row['result']['outcome'], outcome)
                    if outcome == 'binding_mismatch':
                        self.assertIn('could not verify the ' + target, body['next_step'])
                        self.assertIn('Do not invent', body['next_step'])
                        self.assertIn('cite this result as confirmation', body['next_step'])
                        self.assertIn('Do not repeat the same call', body['next_step'])
                    else:
                        self.assertNotIn('next_step', body)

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

    def test_transit_route_without_city_is_neither_dispatched_nor_queried(self):
        with patch.dict(os.environ, {switch.TRANSIT_STEPS: '1'}):
            worker = Worker(tools_table=TABLE)
            ctx = context(worker, city=None)
            ctx.run.place_refs.update(PRIOR)
            self.assertIsNone(host_tools.query(tools.TRANSIT, tools.EXAMPLES[tools.TRANSIT], ctx))
            result = host_tools.call(tools.TRANSIT, tools.EXAMPLES[tools.TRANSIT], ctx)
            self.assertFalse(result.ok)
            self.assertEqual(result.content, tools.needs_city(tools.TRANSIT))
            self.assertEqual(worker.operations, [])

    def test_lookup_fact_error_keeps_public_topics_and_cities_with_example(self):
        error_payload = dict(
            ok=False,
            content=dict(
                error='This topic is city by city: send "city".',
                cities=['guangzhou', ''],
                topics=['entry.arrival_card', 'attraction.booking'],
            ),
            sources=[],
        )
        with patch.dict(os.environ, {switch.F3_TOOLS: '1'}):
            result, _ = one(tools.LOOKUP_FACT, dict(topic='business.trade_fair_registration'),
                            table={'tool.lookup_fact': error_payload})
        self.assertFalse(result.ok)
        self.assertIn('Cities: guangzhou.', result.content)
        self.assertIn('Topics: entry.arrival_card, attraction.booking.', result.content)
        self.assertIn(tools.example(tools.LOOKUP_FACT), result.content)


class PayloadIsolation(unittest.TestCase):
    """Internal IDs, table PKs, hashes and internal paths never enter model-facing tool payloads."""

    def test_internal_fields_are_stripped_from_every_registered_tool_payload(self):
        place_with_internals = dict(
            PLACE,
            request_ref='op-secret-place',
            provider_code='10000',
            provider_count=1,
            source=dict(
                endpoint='https://restapi.amap.com/v5/place/text',
                received_at=dict(iso8601='2026-12-10T08:00:00+08:00'),
                request_ref='op-secret-place',
                binding_digest='a' * 64,
                recording_ref='/internal/recordings/place.json',
            ),
            places=[dict(
                provider_id='B0PRIVATEID',
                name='豫园',
                name_zh='豫园',
                parent_id=dict(state='present', value='PARENT_PK'),
                navigation_id=dict(state='present', value='NAV_PK'),
                coordinate=dict(value=dict(raw='121.492156,31.227252')),
            )],
        )
        weather_with_internals = dict(
            WEATHER,
            original_sha256='b' * 64,
            request_ref='op-secret-weather',
            region_adcode='310000',
            actual_cost_cny='0.01',
        )
        fact_with_internals = dict(
            FACT,
            original_sha256='c' * 64,
            original_bytes=512,
            request_ref='op-secret-fact',
        )
        visitor_with_internals = dict(
            version='FACT-result.2',
            request_ref='op-secret-visitor',
            catalogue_sha256='d' * 64,
            evaluated_at='2026-12-10T08:00:00+00:00',
            data_origin='maintainer_summary',
            status='matched',
            entries=[dict(
                id='visitor.internal-pk-1',
                topic='payment',
                cities=['shanghai'],
                text_zh='外卡可绑定支付宝。',
                text_en='Foreign cards can be added to Alipay.',
                source_urls=['https://www.pbc.gov.cn/'],
                checked_on='2026-12-01',
                expires_on='2027-03-01',
            )],
        )
        currency_with_internals = dict(
            status='ok',
            source='ECB euro foreign exchange reference rates',
            rate_date='2026-12-12',
            source_url='https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html',
            retrieved_at='2026-12-15T00:00:00+00:00',
            amount='100',
            from_currency='USD',
            to_currency='CNY',
            rate='7.20000000',
            converted='720.00',
            note='A daily reference rate.',
            request_ref='op-secret-currency',
            source_sha256='e' * 64,
            supplier_read=True,
            cache_path='/internal/ecb.sqlite',
        )
        transit_with_internals = dict(
            rides=[dict(line='地铁2号线', board='积水潭', alight='前门', exit='C口',
                        provider_id='LINE_PK', polyline='116.3,39.9;116.4,39.9',
                        internal_path='/internal/transit')],
            retrieved_at='2026-12-16T00:00:00+00:00',
            request_ref='op-secret-transit',
            raw_response_sha256='f' * 64,
        )
        lookup_with_internals = dict(
            ok=True,
            content=dict(
                status='found',
                more=0,
                request_ref='op-secret-lookup',
                catalogue_path='/internal/cards.json',
                cards=[dict(
                    key='attraction.booking.beijing-palace-museum',
                    source_id='attraction:beijing.palace-museum',
                    state='current',
                    checked_on='2026-12-15',
                    text='The Palace Museum: Booking ahead is required.',
                )],
            ),
            sources=[['attraction.booking.beijing-palace-museum:source-0',
                      'Palace Museum (checked 2026-12-15)', 'https://www.dpm.org.cn/']],
        )
        table = {
            'tool.place': place_with_internals,
            'tool.weather': weather_with_internals,
            'tool.fact': fact_with_internals,
            'tool.visitor_fact': visitor_with_internals,
            'tool.currency.1': currency_with_internals,
            'tool.transit.1': transit_with_internals,
            'tool.lookup_fact': lookup_with_internals,
        }
        place_detail_with_internals = dict(
            place_with_internals,
            query=dict(kind='Detail', provider_id='B0FFFAB6J2'),
        )
        route_query = dict(
            kind='RouteQuery',
            mode='walking',
            origin=dict(provider_id='B0FFFAB6J2', coordinate_role='entrance',
                        coordinate=dict(raw='121.492156,31.227252')),
            destination=dict(provider_id='B00155LJ6V', coordinate_role='poi_center',
                             coordinate=dict(raw='121.490317,31.240018')),
        )
        place_route_with_internals = dict(
            place_with_internals,
            query=route_query,
            places=[],
            routes=[dict(query=route_query, distance=dict(value='2350'), duration=dict(value='1800'),
                         time_semantics='provider_estimate_at_query_time', future_guaranteed=False)],
        )
        refs = {
            'Yu Garden (1)': dict(
                provider_id='B0FFFAB6J2',
                name_zh='豫园',
                coordinate=dict(value=dict(raw='121.492156,31.227252')),
                entrance_coordinate=dict(value=dict(raw='121.492156,31.227252')),
            ),
            'The Bund (2)': dict(
                provider_id='B00155LJ6V',
                name_zh='外滩',
                coordinate=dict(value=dict(raw='121.490317,31.240018')),
            ),
        }
        forbidden = (
            'op-secret-', 'B0PRIVATEID', 'B0FFFAB6J2', 'B00155LJ6V', 'PARENT_PK', 'NAV_PK', 'parent_id', 'navigation_id',
            'binding_digest', 'recording_ref', 'original_sha256', 'original_bytes',
            'visitor.internal-pk-1', 'catalogue_sha256', 'source_sha256', 'supplier_read',
            'cache_path', 'LINE_PK', 'polyline', 'internal_path', 'raw_response_sha256',
            'catalogue_path', 'attraction.booking.beijing-palace-museum', 'attraction:beijing.palace-museum',
            'source_id', '/internal/', 'restapi.amap.com', 'provider_code', 'provider_count',
        )
        tables = {
            'place_detail': dict(table, **{'tool.place': place_detail_with_internals}),
            'place_route': dict(table, **{'tool.place': place_route_with_internals}),
        }
        with patch.dict(os.environ, {switch.CURRENCY: '1', switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1'}):
            for name in ('place_search', 'place_detail', 'place_route', 'weather', 'fact', 'visitor_fact',
                         tools.CURRENCY, tools.TRANSIT, tools.LOOKUP_FACT):
                with self.subTest(name=name):
                    worker = Worker(tools_table=tables.get(name, table))
                    ctx = context(worker)
                    ctx.run.place_refs.update(refs)
                    result = host_tools.call(name, tools.EXAMPLES[name], ctx)
                    self.assertTrue(result.ok, result.content)
                    for marker in forbidden:
                        self.assertNotIn(marker, result.content, (name, marker))
                    if name == 'visitor_fact':
                        self.assertEqual(result.sources[0].key, 'tool.0.0:visitor.internal-pk-1')
                    if name == tools.LOOKUP_FACT:
                        self.assertEqual(result.sources[0].key, 'tool.0.0:attraction.booking.beijing-palace-museum:source-0')


class UnreadablePage(unittest.TestCase):
    """#3317: the official page could not be read."""

    def test_the_model_is_told_it_was_not_read_and_the_page_is_not_asked_for_again(self):
        unread = dict(source_url=None, retrieved_at='2026-12-16T08:00:00+00:00', request_ref='op-x', excerpts=[],
                      status='unknown', reason='official_page_unavailable')
        worker = Worker(tools_table=dict(TABLE, **{'tool.fact': unread}))
        ctx = context(worker)
        first = host_tools.call('fact', dict(start_date='2026-12-16', end_date='2026-12-16'), ctx)
        self.assertEqual(first, ToolResult(tools.PAGE_UNREADABLE, ok=False))
        self.assertEqual(first.sources, ())
        self.assertIn('could not be opened', first.content)
        self.assertIn('Do not say or imply that you checked it', first.content)
        self.assertNotIn('Nothing matched', first.content)
        self.assertNotIn('nia.gov.cn', first.content)
        again = host_tools.call('fact', dict(start_date='2026-12-20', end_date='2026-12-21'), ctx)
        self.assertEqual(again, first)
        self.assertEqual([op[1] for op in worker.operations], ['tool.fact'])
        # Another tool of the same RUN is not affected.
        self.assertTrue(host_tools.call('visitor_fact', dict(topic='payment'), ctx).ok)

    def test_a_page_that_was_read_and_held_nothing_is_still_no_results(self):
        result, _ = one('fact', tools.EXAMPLES['fact'], table=dict(TABLE, **{'tool.fact': dict(FACT, excerpts=[])}))
        self.assertTrue(result.ok)
        self.assertIn('Nothing matched this call of fact', result.content)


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
