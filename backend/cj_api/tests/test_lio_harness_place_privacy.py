"""#2735: local labels in model content, real identities only inside the registered operation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_api import lio_harness_tools as port
from cj_api.lio_harness import tools
from cj_api.lio_harness.data import ToolCall
from cj_api.lio_harness_host import WorkerTools, _Run
from cj_api.lio_harness.safety_checks import _places
from cj_usage.metered_exit import BudgetUnknown

from test_lio_harness_host import SHANGHAI, Worker, call, run
from test_lio_harness_tools import CITY, NO_PLACE, PLACE, context


def row(identifier, point):
    return dict(provider_id=identifier, name_zh='合成公园', coordinate=dict(value=dict(raw=point)),
                address_zh=dict(value='合成街'), entrance_coordinate=dict(value=None), exit_coordinate=dict(value=None),
                parent_id=dict(value='PARENT_PRIVATE'), navigation_id=dict(value='NAV_PRIVATE'),
                typecode=dict(value='050000'), official_name_en=dict(value=None), official_address_en=dict(value=None))


A = row('POI_PRIVATE_A', '121.49,31.23')
B = row('POI_PRIVATE_B', '121.5,31.24')
SEARCH = dict(PLACE, places=[A, B])


class PlacePrivacy(unittest.TestCase):
    def setUp(self):
        self.worker = Worker(tools_table={'tool.place': SEARCH})
        self.ctx = context(self.worker)
        result = port.call('place_search', tools.EXAMPLES['place_search'], self.ctx)
        self.check_public(result)
        self.assertEqual(_places([result.content]), [(('合成公园',), '050000')])
        places = json.loads(result.content)['results'][0]['result']['places']
        self.a, self.b = [p['provider_id'] for p in places]
        self.assertNotEqual(self.a, self.b)
        self.route = dict(origin_provider_id=self.a, destination_provider_id=self.b, mode='walking',
                          origin_coordinate_role='poi_center', destination_coordinate_role='poi_center',
                          origin_coordinate='121.49,31.23', destination_coordinate='121.5,31.24')

    def check_public(self, result):
        self.assertTrue(result.ok)
        self.assertNotIn('PRIVATE', result.content)
        self.assertNotIn('parent_id', result.content)
        self.assertNotIn('navigation_id', result.content)

    def test_first_descriptions_require_this_turn_labels(self):
        definitions = {t['function']['name']: t['function'] for t in tools.TOOLS}
        for name in ('place_detail', 'place_route'):
            description = definitions[name]['description']
            self.assertIn('provider_id label', description)
            self.assertIn('this turn', description)
            self.assertIn('Do not send', description)

    def test_query_and_dispatch_use_the_same_bound_place(self):
        self.worker.table['tool.place'] = dict(PLACE, places=[A], query=dict(provider_id=A['provider_id']))
        args = dict(provider_id=self.a)
        followup = replace(self.ctx)
        normalized = port.query('place_detail', args, followup)
        result = port.call('place_detail', args, followup)
        self.check_public(result)
        _, registration, (raw, _, _) = self.worker.operations[-1]
        self.assertEqual(registration, 'tool.place')
        self.assertEqual(json.loads(raw)['query']['provider_id'], A['provider_id'])
        self.assertEqual(normalized, ('place', json.dumps(raw, default=str)))
        again = json.loads(result.content)['results'][0]['result']['places'][0]['provider_id']
        self.assertEqual(port.query('place_detail', dict(provider_id=again), followup), normalized)

    def test_route_keeps_measurements_but_neither_copy_of_the_private_query(self):
        def endpoint(place):
            return dict(provider_id=place['provider_id'], coordinate=place['coordinate']['value'])

        query = dict(mode='walking', origin=endpoint(A), destination=endpoint(B))
        route = dict(query=query, distance=dict(value='2350'), duration=dict(value='1800'),
                     time_semantics='provider_estimate_at_query_time', future_guaranteed=False)
        self.worker.table['tool.place'] = dict(PLACE, query=query, places=[], routes=[route])
        result = port.call('place_route', self.route, replace(self.ctx))
        self.check_public(result)
        self.assertIn('2350', result.content)
        self.assertIn('1800', result.content)
        sent = json.loads(self.worker.operations[-1][2][0])['query']
        self.assertEqual((sent['origin']['provider_id'], sent['destination']['provider_id']),
                         (A['provider_id'], B['provider_id']))

    def test_bound_places_still_propagate_permission_and_budget_failures(self):
        for name, args in (('place_detail', dict(provider_id=self.a)), ('place_route', self.route)):
            with self.subTest(name=name):
                self.worker.table['tool.place'] = dict(PLACE, provider_code='10012')
                with self.assertLogs('cj_usage.audit', 'WARNING') as audit, self.assertRaises(ProviderFailed):
                    port.call(name, args, self.ctx)
                self.assertIn('code=10012 tool=' + name, audit.output[0])
                self.worker.table['tool.place'] = BudgetUnknown('unsettled')
                with self.assertRaises(BudgetUnknown):
                    port.call(name, args, self.ctx)
        self.assertEqual((len(self.worker.operations), self.ctx.run.lookups), (5, 5))

    def detail_label(self, place):
        self.worker.table['tool.place'] = dict(PLACE, places=[place], query=dict(provider_id=A['provider_id']))
        result = port.call('place_detail', dict(provider_id=self.a), self.ctx)
        self.check_public(result)
        return json.loads(result.content)['results'][0]['result']['places'][0]['provider_id']

    def test_conflicting_points_block_both_labels_and_either_endpoint(self):
        self.assertIsNotNone(port.query('place_route', self.route, self.ctx))
        changed = row(A['provider_id'], '121.48,31.24')
        alias = self.detail_label(changed)
        repeated = self.detail_label(A)
        for label, point in ((self.a, A), (alias, changed), (repeated, A)):
            raw = point['coordinate']['value']['raw']
            for args in (dict(self.route, origin_provider_id=label, origin_coordinate=raw),
                         dict(self.route, origin_provider_id=self.b, origin_coordinate=self.route['destination_coordinate'],
                              destination_provider_id=label, destination_coordinate=raw)):
                with self.subTest(label=label, origin=args['origin_provider_id']):
                    self.assertIsNone(port.query('place_route', args, self.ctx))
                    result = port.call('place_route', args, self.ctx)
                    self.assertFalse(result.ok)
                    self.assertNotIn('PRIVATE', result.content)
                    self.assertIn('do not retry or switch labels', result.content)
                    self.assertIn('do not invent a route', result.content)
                    self.assertIn(tools.example('place_route'), result.content)
        self.assertEqual((len(self.worker.operations), self.ctx.run.lookups, self.ctx.run.begun), (3, 3, 3))

    def test_missing_role_can_be_supplied_without_changing_the_original_label(self):
        # A and B have the same name and different IDs. A's entrance is missing in the search.
        original = port.query('place_route', self.route, self.ctx)
        self.assertIsNotNone(original)
        entrance = dict(self.route, origin_coordinate_role='entrance', origin_coordinate='121.48,31.24')
        alias = self.detail_label(dict(A, entrance_coordinate=dict(value=dict(raw=entrance['origin_coordinate']))))
        self.assertEqual(original, port.query('place_route', dict(self.route, origin_provider_id=alias), self.ctx))
        self.assertIsNone(port.query('place_route', entrance, self.ctx))
        self.assertFalse(port.call('place_route', entrance, self.ctx).ok)
        args = dict(entrance, origin_provider_id=alias)
        normalized = port.query('place_route', args, self.ctx)
        self.worker.table['tool.place'] = NO_PLACE
        self.check_public(port.call('place_route', args, self.ctx))
        raw = self.worker.operations[-1][2][0]
        self.assertEqual(normalized, ('place', json.dumps(raw, default=str)))
        start = json.loads(raw)['query']['origin']
        self.assertEqual((start['provider_id'], start['coordinate_role'], start['coordinate']['raw']),
                         (A['provider_id'], 'entrance', entrance['origin_coordinate']))
        self.assertEqual((len(self.worker.operations), self.ctx.run.lookups), (3, 3))

    def test_unbound_or_mismatched_points_are_refused_before_dispatch(self):
        other = context(Worker())
        for ctx, name, args in (
            (other, 'place_detail', dict(provider_id=self.a)),
            (other, 'place_route', self.route),
            (self.ctx, 'place_route', dict(self.route, origin_provider_id=A['provider_id'])),
            (self.ctx, 'place_route', dict(self.route, destination_provider_id=B['provider_id'])),
            (self.ctx, 'place_detail', dict(provider_id=A['provider_id'])),
            (self.ctx, 'place_route', dict(self.route, origin_coordinate_role='exit')),
            (self.ctx, 'place_route', dict(self.route, origin_coordinate=self.route['destination_coordinate'])),
        ):
            with self.subTest(name=name, arguments=args):
                self.assertIsNone(port.query(name, args, ctx))
                result = port.call(name, args, ctx)
                self.assertFalse(result.ok)
                self.assertNotIn('PRIVATE', result.content)
        self.assertEqual((len(self.worker.operations), self.ctx.run.lookups), (1, 1))
        self.assertEqual((other.run.worker.operations, other.run.lookups), ([], 0))


class PlaceScope(unittest.TestCase):
    def port(self, account, run_id, supplier_id):
        table = {'tool.place': dict(PLACE, places=[dict(A, provider_id=supplier_id)])}
        run = _Run(Worker(tools_table=table), SimpleNamespace(scope=account, run_id=run_id), SimpleNamespace(sequence=1))
        run.model_calls = 1
        return WorkerTools(run, CITY, False)

    def search(self, service):
        search = ToolCall('first', 'place_search', json.dumps(tools.EXAMPLES['place_search']))
        result = service.call(search, None, None)
        self.assertNotIn('PRIVATE', result.content)
        label = json.loads(result.content)['results'][0]['result']['places'][0]['provider_id']
        return ToolCall('second', 'place_detail', json.dumps(dict(provider_id=label)))

    def test_same_account_new_run_and_other_account_cannot_reuse_a_label(self):
        owner = self.port('a', 'one', 'PRIVATE_OWNER')
        detail = self.search(owner)
        for account, run_id in [('a', 'two'), ('b', 'one')]:
            with self.subTest(account=account, run=run_id):
                other = self.port(account, run_id, 'PRIVATE_OTHER')
                result = other.call(detail, None, None)
                self.assertFalse(result.ok)
                self.assertNotIn('PRIVATE', result.content)
                self.assertEqual(other.run.worker.operations, [])
                self.assertEqual(other.run.lookups, 0)
        self.assertTrue(owner.call(detail, None, None).ok)

    def test_parallel_runs_resolve_the_same_display_name_only_against_their_own_search(self):
        cases = [('a', 'one', 'PRIVATE_A1'), ('a', 'two', 'PRIVATE_A2'), ('b', 'one', 'PRIVATE_B1')]
        barrier = Barrier(len(cases))

        def check(case):
            service = self.port(*case)
            detail = self.search(service)
            barrier.wait(timeout=10)
            original = service.query(detail)
            result = service.call(detail, None, None)
            self.assertTrue(result.ok)
            self.assertNotIn('PRIVATE', result.content)
            self.assertEqual(service.run.lookups, 2)
            first, second = service.run.worker.operations
            self.assertEqual((first[1], second[1]), ('tool.place', 'tool.place'))
            sent = second[2][0]
            self.assertEqual(original, ('place', json.dumps(sent, default=str)))
            return json.loads(sent)['query']['provider_id']

        with ThreadPoolExecutor(max_workers=len(cases)) as pool:
            self.assertEqual(list(pool.map(check, cases)), [case[2] for case in cases])


class BoundFeedback(unittest.TestCase):
    def test_provider_errors_and_empty_results_after_a_search(self):
        class FollowupWorker(Worker):
            def _registered_stream(self, binding, key, registration, argument, **options):
                if registration == 'tool.place' and key == 'tool.0.0':
                    with patch.dict(self.table, {'tool.place': SEARCH}):
                        yield from super()._registered_stream(binding, key, registration, argument, **options)
                else:
                    yield from super()._registered_stream(binding, key, registration, argument, **options)

        a, b = '合成公园 (1)', '合成公园 (2)'
        route = dict(origin_provider_id=a, destination_provider_id=b, mode='walking',
                     origin_coordinate_role='poi_center', destination_coordinate_role='poi_center',
                     origin_coordinate='121.49,31.23', destination_coordinate='121.5,31.24')
        for name, args in [('place_detail', dict(provider_id=a)), ('place_route', route)]:
            for response in [ProviderUnknown('PRIVATE'), ProviderFailed('PRIVATE'), NO_PLACE]:
                with self.subTest(tool=name, response=type(response).__name__):
                    script = [[call('place_search', tools.EXAMPLES['place_search'])],
                              [call(name, args, id='again')], 'I cannot confirm.']
                    worker = FollowupWorker(script, city=SHANGHAI, tools_table={'tool.place': response})
                    run('How do I get to the Bund in Shanghai by metro?', worker)
                    self.assertEqual([key for key, _, _ in worker.operations],
                                     ['model.tool_turn.0', 'tool.0.0', 'model.tool_turn.1', 'tool.1.0', 'model.tool_turn.2'])
                    message = worker.operations[-1][2].messages[-1]
                    self.assertEqual((message['role'], message['tool_call_id']), ('tool', 'again'))
                    content = message['content']
                    self.assertNotIn('PRIVATE', content)
                    if response is NO_PLACE:
                        self.assertEqual(json.loads(content)['next_step'], tools.no_results(name))
                    else:
                        self.assertIn('Do not send the same call again', content)
                        self.assertIn('say what you could not confirm', content)
