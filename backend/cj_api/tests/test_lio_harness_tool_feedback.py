"""#2735: check the tool feedback on the next model request, using the offline worker."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import (DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider,
                               ProviderFailed, ProviderUnknown)
from cj_api.lio_harness import loop, tools
from cj_api.real_services import RealServices, RealTools
from cj_place.gaode import Response
from cj_usage.authorization_budget import AuthorizationBudget
from cj_usage.metered_exit import GuardedWireWrite

from test_lio_harness_host import SHANGHAI, SUBJECT, WEATHER, Worker, call, run
from test_lio_harness_tools import FACT, NO_PLACE, VISITOR
from test_m4_real_services import KEY, NOW

GUIDANCE = dict(VISITOR, data_origin='maintainer_summary', status='matched')

TRANSPORT = 'How do I get to the Bund in Shanghai by metro?'
RESTAURANTS = 'Find restaurants in Shanghai.'
SEARCH_ARGS = dict(keyword='park', city='310000', page=1, page_size=2)
CASES = {
    # Traveler question, registered operation, empty response, actionable part of the hint.
    'place_search': (TRANSPORT, 'tool.place', NO_PLACE, 'shorter or more common keyword'),
    'place_detail': (TRANSPORT, 'tool.place', NO_PLACE, 'Search the place again'),
    'place_route': (TRANSPORT, 'tool.place', NO_PLACE, 'answer without a route'),
    'weather': ('Will it rain in Shanghai tomorrow?', 'tool.weather', dict(WEATHER, forecasts=[]),
                'ask for dates'),
    'fact': ("I'm German. Do I need a visa for a two-week trip?", 'tool.fact', dict(FACT, excerpts=[]),
             'point the traveler to the National Immigration Administration'),
    'visitor_fact': ('How do I pay for things in China?', 'tool.visitor_fact', dict(GUIDANCE, status='no_match', entries=[]),
                     'say what to check where'),
}


POINTS = [dict(id='park-east', name='East Park', entr_location='121.49,31.23'),
          dict(id='park-west', name='West Park', location='121.48,31.24')]


class SearchFirst(Worker):
    """Run the search on the registered codec with offline transport. Only then script the failed lookup."""
    def __init__(self, name, city, table):
        search = call('place_search', SEARCH_ARGS, id='search')
        super().__init__([[search], 'I cannot confirm.'], city=city, tools_table=table)
        self.name = name

    def _registered_stream(self, binding, key, registration, argument, **options):
        if key == 'tool.0.0' and registration == 'tool.place':
            self.search_binding = binding
            result = self.search(binding, key, argument)
            with patch.dict(self.table, {registration: result}):
                yield from super()._registered_stream(binding, key, registration, argument, **options)
            return
        if key in ('model.tool_turn.1', 'tool.1.0', 'model.tool_turn.2'):
            assert binding is self.search_binding
        if key == 'model.tool_turn.1':
            message = argument.messages[-1]
            first, second = json.loads(message['content'])['results'][0]['result']['places']
            if self.name == 'place_detail':
                args = dict(provider_id=first['provider_id'])
            else:
                args = dict(origin_provider_id=first['provider_id'], origin_coordinate_role='entrance',
                            origin_coordinate=first['entrance_coordinate']['value']['raw'],
                            destination_provider_id=second['provider_id'], destination_coordinate_role='poi_center',
                            destination_coordinate=second['coordinate']['value']['raw'], mode='walking')
            self.script.insert(0, [call(self.name, args)])
        yield from super()._registered_stream(binding, key, registration, argument, **options)

    def search(self, binding, key, argument):
        async def reply(config, request, credentials, *, before_send, send_under_fence, **options):
            def send():
                assert before_send() is True and request.request_ref == argument[1]
            await send_under_fence(send)
            raw = json.dumps(dict(status='1', info='OK', infocode='10000', count='2', pois=POINTS)).encode()
            return SimpleNamespace(state='received', response=Response(
                request.binding_digest, request.origin, request.path, 200, raw, datetime.now(timezone.utc)))

        with TemporaryDirectory() as folder, patch('cj_api.real_services.fetch_candidate', reply):
            budget = AuthorizationBudget(Path(folder), clock=lambda: NOW)
            provider = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, KEY), budget)
            subjects = frozenset({SUBJECT})
            registry = RealTools(RealServices(provider, KEY, subjects, subjects, subjects)).registrations
            prepared = registry['tool.place'].prepare_input(argument)
            operation = SimpleNamespace(binding=binding, operation_key=key, command=SimpleNamespace(attempt_id=argument[1]))
            pieces = []
            for part in prepared.bind_operation(operation, lambda: operation.binding is self.search_binding)():
                if isinstance(part, GuardedWireWrite):
                    part.write()
                else:
                    pieces.append(part)
            record, = budget.inspect()
            assert record['state'] == 'RECEIVED' and record['attempt_id'] == argument[1]
            return json.loads(''.join(pieces))


class ToolFeedback(unittest.TestCase):
    def feedback(self, name, *, city=SHANGHAI, arguments=None, response=None):
        question, registration, _, _ = CASES[name]
        args = tools.EXAMPLES[name] if arguments is None else arguments
        table = {} if response is None else {registration: response}
        followup = name in ('place_detail', 'place_route') and response is not None
        worker = SearchFirst(name, city, table) if followup else Worker(
            [[call(name, args)], 'I cannot confirm.'], city=city, tools_table=table)
        run(question, worker)
        rounds = worker.operations
        if followup:
            self.assertEqual([(key, op) for key, op, _ in rounds], [
                ('model.tool_turn.0', 'model.tool_turn'), ('tool.0.0', 'tool.place'),
                ('model.tool_turn.1', 'model.tool_turn'), ('tool.1.0', 'tool.place'), ('model.tool_turn.2', 'model.tool_turn')])
            self.assertEqual(rounds[2][2].messages[-1]['tool_call_id'], 'search')
            self.assertEqual(json.loads(rounds[1][2][0])['query']['kind'], 'Search')
            sent = json.loads(rounds[3][2][0])['query']
            if name == 'place_detail':
                self.assertEqual(sent['kind'], 'Detail')
                self.assertEqual(sent['provider_id'], POINTS[0]['id'])
            else:
                self.assertEqual(sent['kind'], 'RouteQuery')
                for end, point, role, field in [('origin', POINTS[0], 'entrance', 'entr_location'),
                                                 ('destination', POINTS[1], 'poi_center', 'location')]:
                    self.assertEqual(sent[end]['provider_id'], point['id'])
                    self.assertEqual(sent[end]['coordinate_role'], role)
                    self.assertEqual(sent[end]['coordinate']['raw'], point[field])
            rounds = rounds[2:]
        first, *operations, second = rounds
        self.assertEqual((first[1], second[1]), ('model.tool_turn', 'model.tool_turn'))
        self.assertEqual([op for _, op, _ in operations], list(table))
        message = second[2].messages[-1]
        self.assertEqual((message['role'], message['tool_call_id']), ('tool', 'call_1'))
        return message['content']

    def test_unconfirmed_city_prompts_one_question_without_dispatch(self):
        for name in tools.CITY_TOOLS:
            with self.subTest(tool=name):
                self.assertIn('ask the traveler which city in one question', self.feedback(name, city=None))

    def test_missing_field_names_the_field_and_shows_an_example_without_dispatch(self):
        for name in tools.NAMES:
            with self.subTest(tool=name):
                args = tools.EXAMPLES[name].copy()
                field = next(iter(args))
                del args[field]
                content = self.feedback(name, arguments=args)
                self.assertIn(f'the field {field} is missing', content)
                self.assertIn(tools.example(name), content)

    def test_failed_lookup_says_not_to_repeat_and_does_not_echo_the_exception(self):
        for name in tools.NAMES:
            for error in (ProviderUnknown, ProviderFailed):
                with self.subTest(tool=name, error=error.__name__):
                    content = self.feedback(name, response=error('private-reference'))
                    self.assertIn('Do not send the same call again', content)
                    self.assertIn('say what you could not confirm', content)
                    self.assertNotIn('private-reference', content)

    def test_empty_lookup_suggests_a_next_step_for_that_tool(self):
        for name in tools.NAMES:
            with self.subTest(tool=name):
                _, _, empty, hint = CASES[name]
                body = json.loads(self.feedback(name, response=empty))
                self.assertIn(hint, body['next_step'])
                if name == 'visitor_fact':
                    self.assertEqual(body['results'][0]['result'], empty)
                    self.assertIn('Do not cite this lookup', body['next_step'])
                    self.assertIn('Which city are you in?', body['next_step'])
                if name == 'place_detail':
                    self.assertIn('provider_id label', body['next_step'])

    def test_empty_detail_can_be_answered_on_the_last_turn(self):
        worker = SearchFirst('place_detail', SHANGHAI, {'tool.place': NO_PLACE})
        run(RESTAURANTS, worker)
        self.assertEqual([key for key, _, _ in worker.operations], [
            'model.tool_turn.0', 'tool.0.0', 'model.tool_turn.1', 'tool.1.0', 'model.tool_turn.2'])
        final = worker.operations[-1][2]
        self.assertTrue(final.final_answer)
        hint = json.loads(final.messages[-1]['content'])['next_step']
        self.assertIn('Answer from this turn’s search results', hint)
        self.assertLess(hint.index('Answer from'), hint.index('Search the place again'))
        self.assertIn('could not verify', hint)
        self.assertIn('Do not invent details or show IDs or labels', hint)
        self.assertIn('only if another tool call is available', hint)
        self.assertIn('different keyword', hint)
        self.assertIn('Never repeat the same search', hint)
        self.assertIn(tools.example('place_detail'), hint)

    def test_repeated_search_after_empty_detail_is_not_dispatched(self):
        worker = SearchFirst('place_detail', SHANGHAI, {'tool.place': NO_PLACE})
        worker.script.insert(1, [call('place_search', SEARCH_ARGS, id='again')])
        run(TRANSPORT, worker)
        self.assertEqual([key for key, _, _ in worker.operations], [
            'model.tool_turn.0', 'tool.0.0', 'model.tool_turn.1', 'tool.1.0', 'model.tool_turn.2', 'model.tool_turn.3'])
        detail, final = [op[2] for op in worker.operations[-2:]]
        self.assertFalse(detail.final_answer)
        self.assertEqual(json.loads(detail.messages[-1]['content'])['next_step'], tools.no_results('place_detail'))
        self.assertTrue(final.final_answer)
        self.assertEqual(final.messages[-1], dict(role='tool', tool_call_id='again', content=loop.ALREADY_LOOKED_UP))

    def test_guidance_keeps_the_readable_text_without_the_catalogue_id(self):
        content = self.feedback('visitor_fact', response=GUIDANCE)
        result = json.loads(content)['results'][0]['result']
        self.assertEqual((result['data_origin'], result['status']), ('maintainer_summary', 'matched'))
        entry, = VISITOR['entries']
        self.assertIn(entry['text_en'], content)
        self.assertNotIn(entry['id'], content)

    def test_visitor_fact_empty_and_matched_strip_internal_metadata(self):
        entry, = VISITOR['entries']
        matched = dict(
            version='FACT-result.3',
            request_ref='op-visitor-secret',
            catalogue_sha256='a' * 64,
            evaluated_at='2026-12-10T08:00:00+00:00',
            query=dict(version='FACT-query.3', topic='payment'),
            data_origin='maintainer_summary',
            status='matched',
            entries=[dict(entry, topic='payment', cities=['shanghai'])],
        )
        no_match = dict(matched, status='no_match', entries=[])
        for response, city, expected_status in ((matched, SHANGHAI, 'matched'), (no_match, None, 'no_match')):
            with self.subTest(status=expected_status, city=city is not None):
                content = self.feedback('visitor_fact', city=city, response=response)
                body = json.loads(content)
                result = body['results'][0]['result']
                self.assertEqual((result['data_origin'], result['status']), ('maintainer_summary', expected_status))
                for marker in ('op-visitor-secret', 'catalogue_sha256', 'request_ref', 'evaluated_at',
                               'FACT-result', 'FACT-query', entry['id'], '"topic"', '"cities"'):
                    self.assertNotIn(marker, content)
                if expected_status == 'no_match':
                    self.assertEqual(result['entries'], [])
                    self.assertIn('Do not cite this lookup', body['next_step'])
                    self.assertIn('Which city are you in?', body['next_step'])
                else:
                    self.assertIn(entry['text_en'], content)
                    self.assertNotIn('next_step', body)
