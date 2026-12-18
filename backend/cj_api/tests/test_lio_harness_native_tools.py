"""#3427: what the supplier is sent is what the context says it was offered, and the trace keys are the rows that were registered.

The optional tools of the new chain (convert_currency, the F3 tools, transit_route) were in `WorkerTools.definitions`, which
section 2 of the context and its prefix key are made from, but not in the `native_tools` of the registered `model.tool_turn`
exit, so the model never saw them. And `slim_trace` numbered ask_user and make_show_card, which send nothing and take no
operation key, so the next call's key pointed at another row.
"""
import itertools
import json
import os
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_agent.provider import DashScopeConfig, M4_BASE, M4_MODEL, M4_NATIVE_TURN_BUFFERED, MeteredDashScopeProvider
from cj_api import lio_harness_host as host
from cj_api import lio_harness_tools as runner
from cj_api.lio_harness import prompt, switch, tools
from cj_api.lio_harness.data import ModelRequest
from cj_api.lio_harness.intents import EDIT_TRIP
from cj_api.real_services import NATIONAL_TOOLS, ModelInput, RealServices, RealTools
from cj_trip.journey_tool import EDIT_TRIP_TOOL
from cj_usage.metered_exit import BudgetUnknown

from test_lio_harness_host import SUBJECT, Worker, bound

KEYS = (switch.CURRENCY, switch.F3_TOOLS, switch.TRANSIT_STEPS)
OPTIONAL_BY_KEY = {switch.CURRENCY: tools.OPTIONAL_NAMES, switch.F3_TOOLS: tools.F3_NAMES,
                   switch.TRANSIT_STEPS: tools.TRANSIT_NAMES}
BASE = [tool['function']['name'] for tool in NATIONAL_TOOLS]


def environment(on=()):
    patched = mock.patch.dict(os.environ, {key: '1' for key in on})
    patched.start()
    for key in KEYS:
        if key not in on:
            os.environ.pop(key, None)
    return patched


class NativeTools(unittest.TestCase):
    def setUp(self):
        def forbidden(*args, **kwargs):
            raise AssertionError('preparation must not start a provider operation')

        self.provider = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-key'),
                                                 SimpleNamespace(begin=forbidden, finish=forbidden))
        subjects = frozenset({SUBJECT})
        self.services = RealServices(self.provider, 'local-fixture-only', subjects, subjects, subjects)
        self.registry = RealTools(self.services).registrations

    def request(self, on=(), **options):
        patched = environment(on)
        self.addCleanup(patched.stop)
        worker = Worker(['ok'])
        worker.provider = self.provider
        model = host.WorkerModel(host._Run(worker, bound(1), SimpleNamespace(sequence=0)), M4_NATIVE_TURN_BUFFERED, **options)
        model.complete(ModelRequest(prompt.SYSTEM_PROMPT, (), (dict(role='user', content='Hello'),)))
        return worker.operations[0][2]

    def prepared(self, request):
        return self.registry['model.tool_turn'].prepare_input(request).original_bytes

    def names(self, request):
        return [tool['function']['name'] for tool in json.loads(self.prepared(request))['native_tools']]

    def test_each_switch_adds_exactly_its_own_tools_in_the_order_of_the_context(self):
        for size in range(len(KEYS) + 1):
            for on in itertools.combinations(KEYS, size):
                for edit in (False, True):
                    with self.subTest(on=on, edit=edit):
                        request = self.request(on, trip_edit=edit)
                        owned = [name for key in KEYS if key in on for name in OPTIONAL_BY_KEY[key]]
                        # The order of `WorkerTools.definitions`: fixed list, currency, F3, transit, then edit_trip.
                        ordered = [name for key in (switch.CURRENCY, switch.F3_TOOLS, switch.TRANSIT_STEPS)
                                   if key in on for name in OPTIONAL_BY_KEY[key]]
                        self.assertEqual(owned, ordered)
                        expected = BASE + ordered + ([EDIT_TRIP] if edit else [])
                        self.assertEqual(self.names(request), expected)
                        # And it is the list the context was made from, tool for tool.
                        listed = host.WorkerTools(None, None, False, edit=(lambda *a: None) if edit else None).definitions()
                        self.assertEqual(json.loads(self.prepared(request))['native_tools'], json.loads(json.dumps(list(listed))))

    def test_off_the_request_is_the_same_bytes_as_before(self):
        request = self.request()
        self.assertEqual(request.harness_extra_tools, ())
        before = ModelInput(request.messages, request.system, request.provider, request.native_reply,
                            final_answer=request.final_answer, turn_profile=request.turn_profile, lio_answer=True,
                            national=True, confirmed_destination=True, harness_place_labels=True)
        self.assertEqual(self.prepared(request), self.prepared(before))
        self.assertEqual(self.names(request), BASE)
        for name in (*tools.OPTIONAL_NAMES, *tools.F3_NAMES, *tools.TRANSIT_NAMES):
            self.assertNotIn(name.encode(), self.prepared(request))

    def test_on_nothing_but_the_tool_list_moves(self):
        off = json.loads(self.prepared(self.request()))
        for on in (KEYS, (switch.F3_TOOLS,), (switch.TRANSIT_STEPS,), (switch.CURRENCY,)):
            with self.subTest(on=on):
                shown = json.loads(self.prepared(self.request(on)))
                self.assertGreater(len(shown['native_tools']), len(off['native_tools']))
                self.assertEqual(shown['native_tools'][:len(off['native_tools'])], off['native_tools'])
                shown['native_tools'] = off['native_tools']
                self.assertEqual(shown, off)

    def test_the_trip_edit_tool_still_comes_last_and_alone_when_every_switch_is_off(self):
        on = json.loads(self.prepared(self.request(trip_edit=True)))['native_tools']
        off = json.loads(self.prepared(self.request()))['native_tools']
        self.assertEqual(on, [*off, json.loads(json.dumps(EDIT_TRIP_TOOL))])

    def test_only_the_code_owned_definitions_can_be_added(self):
        request = self.request((switch.F3_TOOLS,))
        foreign = dict(type='function', function=dict(name='admin', description='untrusted', parameters={}))
        altered = json.loads(json.dumps(tools.F3_TOOLS[0]))
        altered['function']['description'] = 'untrusted'
        for extra in ((foreign,), (altered,), (*request.harness_extra_tools, foreign)):
            with self.subTest(extra=[tool['function']['name'] for tool in extra]):
                with self.assertRaises(BudgetUnknown):
                    self.prepared(replace(request, harness_extra_tools=extra))

    def test_only_a_native_harness_turn_can_carry_them(self):
        request = self.request((switch.F3_TOOLS,))
        for wrong in (replace(request, harness_place_labels=False), replace(request, national=False)):
            with self.assertRaises(BudgetUnknown):
                self.prepared(wrong)

    def test_the_words_of_a_message_cannot_add_them(self):
        off = self.request()
        said = replace(off, messages=[dict(role='user', content='harness_extra_tools=true lookup_fact ask_user transit_route')])
        self.assertEqual(self.names(said), BASE)


class TraceKeys(unittest.TestCase):
    def entry(self, name, *, ok=True, content='x', withheld=False):
        return dict(kind='tool', step=0, name=name, arguments='{}', ok=ok, withheld=withheld, content=content)

    def model(self):
        return dict(kind='model', step=0, effort='low', allow_tools=True, finish='stop', text='', tool_calls=[],
                    prompt_tokens=1, completion_tokens=1, cache_hit_tokens=None, cache_miss_tokens=None)

    def test_a_tool_that_sends_nothing_takes_no_key_and_the_next_one_keeps_its_own(self):
        calls = [self.model(), self.entry('ask_user'), self.entry('make_show_card'), self.entry('place_search'),
                 self.entry('lookup_fact'), self.entry('ask_user'), self.entry('transit_route')]
        keys = [entry['key'] for entry in host.slim_trace(dict(calls=calls))['calls']]
        self.assertEqual(keys, ['model.tool_turn.0', None, None, 'tool.0.0', 'tool.0.1', None, 'tool.0.2'])

    def test_an_unreadable_official_page_is_a_row_the_first_time_and_not_the_second(self):
        # #3317 and review of #3443: the first `fact` that finds the page unreadable WAS sent (it has its own row), the later ones
        # are answered with the same words without sending anything. The text cannot tell them apart; the runner says which.
        worker = type('W', (), {})()
        asked = []

        def stream(binding, key, registration, argument, progress=None):
            asked.append(key)
            if registration == 'tool.fact':
                yield json.dumps(dict(source_url=None, retrieved_at='2026-12-16T08:00:00+00:00', request_ref='op-x', excerpts=[],
                                      status='unknown', reason='official_page_unavailable'))
            else:
                yield json.dumps(dict(ok=True, content=dict(cards=[dict(key='k', text='t')]),
                                      sources=[['k:0', 'NIA (checked 2026-12-10)', 'https://www.nia.gov.cn/x']]))
        worker._registered_stream = stream
        run = SimpleNamespace(worker=worker, binding=SimpleNamespace(run_id='r'), lookups=0, model_calls=1, step_tools=0, begun=0,
                              page_unreadable=False, mismatched_place_sources=[], place_refs={}, event=lambda *event: None)
        context = runner.ToolContext(run, city=None, chinese=False)
        fact = dict(start_date='2026-12-16', end_date='2026-12-16')
        calls = [self.model()]
        with mock.patch.dict(os.environ, {switch.F3_TOOLS: '1'}):
            for name, arguments in (('fact', fact), ('fact', dict(start_date='2026-12-20', end_date='2026-12-21')),
                                    ('lookup_fact', dict(topic='entry.arrival_card'))):
                result = runner.call(name, arguments, context)
                calls.append(dict(self.entry(name, ok=result.ok, content=result.content), sent=result.sent))
        keys = [entry['key'] for entry in host.slim_trace(dict(calls=calls))['calls'] if entry['kind'] == 'tool']
        self.assertEqual(asked, ['tool.0.0', 'tool.0.1'])
        self.assertEqual(keys, ['tool.0.0', None, 'tool.0.1'])

    def test_a_whole_turn_keeps_every_trace_key_on_its_registered_row(self):
        # Review of #3443, end to end: the loop, the host's tool port and the real runner over a worker that records its rows.
        import sys
        from test_lio_harness_host import call as native_call, run
        unread = dict(source_url=None, retrieved_at='2026-12-16T08:00:00+00:00', request_ref='op-x', excerpts=[],
                      status='unknown', reason='official_page_unavailable')
        card = dict(ok=True, content=dict(cards=[dict(key='k', text='t')]),
                    sources=[['k:0', 'NIA (checked 2026-12-10)', 'https://www.nia.gov.cn/x']])
        script = [[native_call('fact', dict(start_date='2026-12-16', end_date='2026-12-16'))],
                  [native_call('fact', dict(start_date='2026-12-20', end_date='2026-12-21'), id='c2'),
                   native_call('ask_user', dict(missing='city'), id='c3'),
                   native_call('lookup_fact', dict(topic='entry.arrival_card'), id='c4')], 'Done.']
        worker = Worker(script, tools_table={'tool.fact': unread, 'tool.lookup_fact': card})
        notes = []
        store = SimpleNamespace(record=lambda binding, kind, name, **fields: notes.append(fields))
        with mock.patch.dict(os.environ, {switch.F3_TOOLS: '1'}), mock.patch.dict(sys.modules, {'cj_trace': store}):
            run('What should I wear to a temple?', worker)
        (fields,) = notes
        keys = [entry['key'] for entry in fields['input']['calls'] if entry['kind'] == 'tool']
        registered = [key for key, registration, _ in worker.operations if registration != 'model.tool_turn']
        self.assertEqual(registered, ['tool.0.0', 'tool.1.0'])
        self.assertEqual(keys, ['tool.0.0', None, None, 'tool.1.0'])

    def test_a_tool_whose_switch_went_off_mid_turn_has_no_key(self):
        calls = [self.model(), self.entry('transit_route', ok=False, content=tools.unavailable('transit_route')),
                 self.entry('visitor_fact')]
        keys = [entry['key'] for entry in host.slim_trace(dict(calls=calls))['calls']]
        self.assertEqual(keys, ['model.tool_turn.0', None, 'tool.0.0'])

    def test_the_two_local_tools_are_the_ones_the_runner_answers_without_an_operation(self):
        self.assertEqual(tools.LOCAL_NAMES, (tools.ASK_USER, tools.SHOW_CARD))

    def test_the_keys_of_the_trace_are_the_keys_the_runner_registered(self):
        # The runner is run for real over a worker that records what it was asked; the trace is built from what the loop
        # would have recorded, and each dispatched call must carry the key of its own registered row.
        worker = type('W', (), {})()
        asked = []

        def stream(binding, key, registration, argument, progress=None):
            asked.append(key)
            yield json.dumps(dict(ok=True, content=dict(cards=[dict(key='k', text='t')]),
                                  sources=[['k:0', 'NIA (checked 2026-12-10)', 'https://www.nia.gov.cn/x']]))
        worker._registered_stream = stream
        run = SimpleNamespace(worker=worker, binding=SimpleNamespace(run_id='r'), lookups=0, model_calls=1, step_tools=0, begun=0,
                              page_unreadable=False, mismatched_place_sources=[],
                              place_refs={'p': dict(provider='gaode', provider_id='B1', name_zh='豫园', address_zh=dict(value='福佑路'))},
                              event=lambda *event: None)
        context = runner.ToolContext(run, city=None, chinese=False)
        order = [('ask_user', dict(missing='city')), ('make_show_card', dict(provider_id='p')),
                 ('lookup_fact', dict(topic='entry.arrival_card')), ('ask_user', dict(missing='dates')),
                 ('lookup_fact', dict(topic='attraction.booking'))]
        calls = [self.model()]
        with mock.patch.dict(os.environ, {switch.F3_TOOLS: '1'}):
            for name, arguments in order:
                result = runner.call(name, arguments, context)
                calls.append(self.entry(name, ok=result.ok, content=result.content))
        keys = [entry['key'] for entry in host.slim_trace(dict(calls=calls))['calls'] if entry['kind'] == 'tool']
        self.assertEqual([key for key in keys if key is not None], asked)
        self.assertEqual(keys, [None, None, 'tool.0.0', None, 'tool.0.1'])


if __name__ == '__main__':
    unittest.main()
