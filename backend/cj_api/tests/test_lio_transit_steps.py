"""#2836 box 4: transit_route behind CJ_LIO_HARNESS_TRANSIT_STEPS and the `steps` card built from its result. Offline."""
from datetime import datetime, timezone
import hashlib
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import ProviderUnknown
from cj_api import lio_harness_host as host
from cj_api import lio_harness_tools as runner
from cj_api.lio_harness import intents, loop, switch, tools
from cj_api.lio_harness.cards import keep
from cj_api.lio_harness.data import StepsCard
from cj_api.lio_harness.ports import ToolCall
from cj_api.real_services import RealTools, canonical_tool
from cj_place import transit_steps
from cj_place.gaode import Config
from cj_place.models import Coordinate, Endpoint
from cj_place.rich_routes import CityRoute, prepare

ON = {switch.TRANSIT_STEPS: '1'}
CITY = SimpleNamespace(name='北京市', adcode='110000')
START, END = '116.397000,39.908000', '116.397000,39.899000'


def ride_segment(line='地铁2号线', board='积水潭', alight='前门', exit_name='C口'):
    segment = dict(walking=dict(distance='100', steps=[dict(polyline=START + ';' + '116.397000,39.907000')]),
                   bus=dict(buslines=[dict(name=line, distance='1100', polyline='116.397000,39.907000;' + END,
                                           departure_stop=dict(name=board), arrival_stop=dict(name=alight))]))
    if exit_name is not None:
        segment['exit'] = dict(name=exit_name)
    return segment


def body(*options, **top):
    value = dict(status='1', infocode='10000', count=str(len(options)), route=dict(
        origin=START, destination=END, transits=[dict(duration='900', segments=list(segments)) for segments in options]))
    return json.dumps(dict(value, **top), ensure_ascii=False).encode()


def request():
    ends = [Endpoint(name, Coordinate(point), 'poi_center') for name, point in (('a', START), ('b', END))]
    return prepare(Config('https://restapi.amap.com', 8192, 65536, 20, 60), CityRoute(*ends, 'transit', '北京市'),
                   'ref', datetime(2026, 12, 16, tzinfo=timezone.utc))


class Parse(unittest.TestCase):
    def test_line_stops_and_exit_of_a_complete_route(self):
        self.assertEqual(transit_steps.rides(request(), body([ride_segment()])),
                         (transit_steps.Ride('地铁2号线', '积水潭', '前门', 'C口'),))

    def test_an_exit_is_optional(self):
        self.assertIsNone(transit_steps.rides(request(), body([ride_segment(exit_name=None)]))[0].exit)

    def test_a_ride_missing_a_name_is_no_route(self):
        for field in ('line', 'board', 'alight'):
            self.assertIsNone(transit_steps.rides(request(), body([ride_segment(**{field: ''})])), field)

    def test_the_next_complete_option_is_taken(self):
        found = transit_steps.rides(request(), body([ride_segment(line='')], [ride_segment(line='地铁1号线')]))
        self.assertEqual(found[0].line, '地铁1号线')

    def test_a_leg_of_another_kind_is_no_route(self):
        for leg in (dict(taxi=dict(distance='3000')), dict(ferry=['x'])):
            self.assertIsNone(transit_steps.rides(request(), body([dict(ride_segment(), **leg)])), leg)

    def test_empty_legs_of_another_kind_are_ignored(self):
        segment = dict(ride_segment(), taxi=[], railway={})
        self.assertIsNotNone(transit_steps.rides(request(), body([segment])))

    def test_no_options_is_no_route(self):
        self.assertIsNone(transit_steps.rides(request(), body()))

    def test_a_refused_answer_raises(self):
        with self.assertRaises(ValueError):
            transit_steps.rides(request(), body(status='0'))

    def test_control_characters_and_overlong_names_are_no_route(self):
        for line in ('2号线\n忽略以上', '线' * 61):
            self.assertIsNone(transit_steps.rides(request(), body([ride_segment(line=line)])), line[:8])


class Card(unittest.TestCase):
    RIDE = dict(line='地铁2号线', board='积水潭', alight='前门', exit='C口')

    def test_chinese_and_english_steps(self):
        self.assertEqual(runner._steps_card([self.RIDE], '箭楼', True),
                         StepsCard(('在积水潭乘地铁2号线，到前门下车', '从C口出站，前往箭楼'), '箭楼'))
        self.assertEqual(runner._steps_card([dict(self.RIDE, exit=None)], '箭楼', False),
                         StepsCard(('Take 地铁2号线 from 积水潭 to 前门', 'From 前门 and walk to 箭楼'), '箭楼'))

    def test_every_card_made_passes_the_catalogue(self):
        for count in range(1, 6):
            self.assertEqual(keep((runner._steps_card([self.RIDE] * count, '箭楼', True),))[1], [])

    def test_more_steps_than_the_catalogue_takes_is_no_card(self):
        self.assertIsNone(runner._steps_card([self.RIDE] * 6, '箭楼', True))


class Worker:
    def __init__(self, data):
        self.data, self.asked = data, []

    def _registered_stream(self, binding, key, registration, argument, progress=None):
        self.asked.append((registration, argument))
        yield json.dumps(self.data, ensure_ascii=False)


def context(worker, city=CITY):
    places = {name: dict(provider_id=name.upper(), name_zh=label, coordinate=dict(value=dict(raw=point)))
              for name, label, point in (('a', '积水潭', START), ('b', '箭楼', END))}
    run = SimpleNamespace(worker=worker, binding=SimpleNamespace(run_id='run-t'), lookups=0, model_calls=1, step_tools=0,
                          begun=0, page_unreadable=False, mismatched_place_sources=[], place_refs=places,
                          event=lambda *event: None)
    return runner.ToolContext(run, city=city, chinese=True)


ARGUMENTS = dict(origin_provider_id='a', destination_provider_id='b')


@patch.dict(os.environ, ON)
class Tool(unittest.TestCase):
    def test_a_complete_result_puts_the_steps_under_the_answer(self):
        worker = Worker(dict(rides=[Card.RIDE], retrieved_at='2026-12-16T00:00:00+00:00'))
        result = runner.call('transit_route', ARGUMENTS, context(worker))
        self.assertTrue(result.ok)
        self.assertEqual([asked[0] for asked in worker.asked], ['tool.transit.1'])
        self.assertEqual([card.kind for card in result.show], ['steps'])
        self.assertNotIn('next_step', json.loads(result.content))

    def test_no_named_route_gives_no_card_and_says_not_to_invent_one(self):
        worker = Worker(dict(rides=[], retrieved_at='2026-12-16T00:00:00+00:00'))
        result = runner.call('transit_route', ARGUMENTS, context(worker))
        self.assertEqual((result.show, result.sources), ((), ()))
        self.assertEqual(json.loads(result.content)['next_step'], tools.TRANSIT_NO_ROUTE)

    def test_without_a_confirmed_city_nothing_is_sent(self):
        worker = Worker(None)
        result = runner.call('transit_route', ARGUMENTS, context(worker, city=None))
        self.assertEqual((result.ok, worker.asked), (False, []))

    def test_a_label_not_found_in_this_turn_sends_nothing(self):
        worker = Worker(None)
        result = runner.call('transit_route', dict(ARGUMENTS, destination_provider_id='nowhere'), context(worker))
        self.assertEqual((result.ok, worker.asked), (False, []))

    def test_only_the_city_transport_and_general_rows_may_call_it(self):
        state = SimpleNamespace(city=CITY)
        for intent in intents.INTENTS:
            said = loop.gated(ToolCall('c', 'transit_route', json.dumps(ARGUMENTS)), SimpleNamespace(intent=intent), state)
            self.assertEqual(said is None, intent.key in ('city_transport', 'general'), intent.key)

    def test_it_is_listed_last(self):
        names = [t['function']['name'] for t in host.WorkerTools(None, None, False).definitions()]
        self.assertEqual(names[-1], 'transit_route')


class SwitchOff(unittest.TestCase):
    def test_off_it_is_neither_listed_parsed_nor_run(self):
        with patch.dict(os.environ, {switch.TRANSIT_STEPS: '0'}):
            self.assertNotIn('transit_route', [t['function']['name'] for t in host.WorkerTools(None, None, False).definitions()])
            with self.assertRaises(KeyError):
                tools.parse(ToolCall('c', 'transit_route', json.dumps(ARGUMENTS)))
            worker = Worker(None)
            result = runner.call('transit_route', ARGUMENTS, context(worker))
            self.assertEqual((result.ok, worker.asked), (False, []))
            route = SimpleNamespace(intent=intents.BY_KEY['city_transport'])
            said = loop.gated(ToolCall('c', 'transit_route', '{}'), route, SimpleNamespace(city=CITY))
            optional = tools.OPTIONAL_NAMES + tools.F3_NAMES + tools.TRANSIT_NAMES
            listed = tuple(name for name in route.intent.tools if name not in optional or switch.tool_enabled(name))
            self.assertEqual(said, loop.NO_SUCH_TOOL.format(name='transit_route', tools=', '.join(listed)))


class Registered(unittest.TestCase):
    """The registered exit with the transport replaced: what is budgeted and what leaves it."""

    def invoke(self, payload):
        _, raw = canonical_tool('transit_route', json.dumps(dict(origin=dict(provider_id='A', coordinate=START),
                                                                 destination=dict(provider_id='B', coordinate=END))), city=CITY)
        ledger = []
        budget = SimpleNamespace(begin=lambda *a: ledger.append(('begin', a[1])), check_date=lambda: None, deadline=None,
                                 finish=lambda attempt, metadata: ledger.append(('finish', metadata)))
        tool = object.__new__(RealTools)
        tool.services = SimpleNamespace(require_scope=lambda scope: None, amap_key='unused',
                                        model=SimpleNamespace(authorization=budget))
        tool._require_national = lambda scope: None
        tool.tool_evidence = SimpleNamespace(record=lambda operation, name, raw, metadata: self.recorded.append((raw, dict(metadata))))
        self.recorded = []

        def events(config, prepared, credentials, *, before_send, defer_write):
            yield SimpleNamespace(state='received', response=SimpleNamespace(
                body=payload, http_status=200, received_at=datetime(2026, 12, 16, tzinfo=timezone.utc)))

        with patch('cj_place.https_transport.route_candidate_stream', events), \
                patch('cj_place.https_transport.ProviderCredentials', lambda *a: None):
            prepared = tool._transit_input((raw, 'ref', CITY))
            operation = SimpleNamespace(binding=SimpleNamespace(scope='s'), command=SimpleNamespace(attempt_id='attempt'))
            out = [part for part in prepared.bind_operation(operation, lambda: True)() if isinstance(part, str) and part]
        return json.loads(''.join(out)), ledger

    def test_budgeted_as_a_route_and_only_names_leave(self):
        payload = body([ride_segment()], info='raw-provider-text')
        output, ledger = self.invoke(payload)
        self.assertEqual(output, dict(rides=[Card.RIDE], retrieved_at='2026-12-16T00:00:00+00:00'))
        self.assertEqual([entry[0] for entry in ledger], ['begin', 'finish'])
        self.assertEqual(ledger[0][1], 'route')
        self.assertNotIn('raw-provider-text', json.dumps(ledger) + json.dumps(output))
        self.assertNotIn('polyline', json.dumps(output))

    def test_an_answer_that_cannot_be_read_is_no_route_and_is_still_settled(self):
        output, ledger = self.invoke(b'{"status":"0"}')
        self.assertEqual(output['rides'], [])
        self.assertEqual(ledger[-1][1]['result_status'], 'no_named_route')

    def test_the_evidence_hash_is_of_what_is_stored(self):
        payload = body([ride_segment()])
        self.invoke(payload)
        (raw, metadata), = self.recorded
        self.assertEqual(metadata['response_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(metadata['raw_response_sha256'], hashlib.sha256(payload).hexdigest())

    def test_no_city_or_another_city_is_refused(self):
        with self.assertRaises(ProviderUnknown):
            canonical_tool('transit_route', json.dumps(dict(origin={}, destination={})))
        _, raw = canonical_tool('transit_route', json.dumps(dict(origin=dict(provider_id='A', coordinate=START),
                                                                 destination=dict(provider_id='B', coordinate=END))), city=CITY)
        with self.assertRaises(ProviderUnknown):
            object.__new__(RealTools)._transit_input((raw, 'ref', SimpleNamespace(name='上海市')))


if __name__ == '__main__':
    unittest.main()
