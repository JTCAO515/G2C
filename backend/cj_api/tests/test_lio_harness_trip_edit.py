"""#2644: edit_trip on the new chain. Off, the route, the tool list, the prompt and the request are byte for byte what they
were; on, only a change to a saved trip that the safety gate found nothing in reaches the tool."""
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_agent.provider import DashScopeConfig, M4_BASE, M4_MODEL, M4_NATIVE_TURN_BUFFERED, MeteredDashScopeProvider
from cj_api import lio_harness_host as host
from cj_api import lio_harness_trip as trip
from cj_api.composition import CompositionUnavailable
from cj_api.lio_harness import TurnRequest, TurnState, loop, prompt, tools
from cj_api.lio_harness.data import Gate, Stretch, ToolCall, TripFile, WriteStatus
from cj_api.lio_harness.intents import BY_KEY, EDIT_TRIP, INTENTS, TRIP_EDIT, editable
from cj_api.lio_harness.ports import Ports
from cj_api.lio_harness.router import route_intent
from cj_api.lio_harness import switch
from cj_api.lio_harness.switch import TRIP_EDIT as SWITCH, TRIP_READ, trip_edit_enabled
from cj_api.real_services import NATIONAL_TOOLS, ModelInput, RealServices, RealTools
from cj_trip.journey_tool import EDIT_TRIP_TOOL
from cj_usage.authorization_budget import canonical
from cj_usage.metered_exit import BudgetUnknown

from test_lio_harness_host import DAY, SCOPE, SHANGHAI, SUBJECT, Legacy, Worker, bound, stored

T = datetime(2026, 12, 16, tzinfo=timezone.utc)
SAVED = TurnState(trip=TripFile(('行程：北京，共 3 天，日期未定，第 2 版。', '第 1 天', '- d1.1 09:00 长城'), (), '2'),
                  stretch=Stretch('m1', T, 0))
CHANGES = ('把长城挪到第三天', '第2天换成颐和园', 'Move the Great Wall to day 3', 'Change my itinerary: swap day 1 for day 2')


def ask(text):
    return TurnRequest('run-1', SCOPE, 'message-1', text, 'zh', DAY)


def routed(text, state=SAVED, gate=Gate(), hook=editable):
    return route_intent(ask(text), state, gate, trip_edit=hook)


class Switch(unittest.TestCase):
    def test_needs_both_switches_exactly(self):
        self.assertFalse(trip_edit_enabled(environ={}))
        self.assertFalse(trip_edit_enabled(environ={SWITCH: '1'}))
        self.assertFalse(trip_edit_enabled(environ={TRIP_READ: '1'}))
        self.assertFalse(trip_edit_enabled(environ={SWITCH: 'on', TRIP_READ: '1'}))
        self.assertTrue(trip_edit_enabled(environ={SWITCH: '1', TRIP_READ: '1'}))


class OffIsByteForByte(unittest.TestCase):
    def test_the_system_prompt(self):
        self.assertEqual(prompt.PROMPT_VERSION, 'lio-system.1')
        self.assertEqual(hashlib.sha256(prompt.SYSTEM_PROMPT.encode()).hexdigest(), SYSTEM_PROMPT_SHA256)

    def test_the_tool_list(self):
        definitions = host.WorkerTools(SimpleNamespace(), None, False).definitions()
        self.assertEqual(canonical(list(definitions)), canonical(list(tools.TOOLS)))
        self.assertNotIn(EDIT_TRIP, tools.NAMES + tools.OPTIONAL_NAMES)

    def test_the_route(self):
        for text in CHANGES:
            for state in (TurnState(), SAVED):
                route = route_intent(ask(text), state, Gate())
                self.assertEqual((route.intent, route.by), (BY_KEY['trip_plan'], 'rule'), text)

    def test_the_intent_table_has_no_new_row(self):
        self.assertNotIn(TRIP_EDIT, INTENTS)
        self.assertNotIn(TRIP_EDIT.key, BY_KEY)
        self.assertFalse(any(EDIT_TRIP in row.tools for row in INTENTS))

    def test_a_port_set_without_the_hook_offers_nothing(self):
        self.assertIsNone(Ports(state=None, model=None, tools=None).trip_edit)

    def test_a_call_of_the_name_gets_the_answer_it_always_got(self):
        for row in INTENTS:
            route = SimpleNamespace(intent=row)
            listed = tuple(name for name in row.tools if name not in tools.OPTIONAL_NAMES + tools.F3_NAMES + tools.TRANSIT_NAMES)
            self.assertEqual(loop.gated(ToolCall('c', EDIT_TRIP, '{}'), route, SAVED),
                             loop.NO_SUCH_TOOL.format(name=EDIT_TRIP, tools=', '.join(listed) or 'none'))


class OptionalNamesStayOutOfTheList(unittest.TestCase):
    """The optional sets (F3 here) and edit_trip are independent gates over one tool list. The listing a withheld call gets
    back excludes F3_NAMES only because their switch is off: these say so, so a name that leaks while its switch is off is
    found here and not by the exclusion above."""
    OPTIONAL = tools.OPTIONAL_NAMES + tools.F3_NAMES + tools.TRANSIT_NAMES
    EDIT = staticmethod(lambda call, request, state: None)

    def names(self, env, *, edit):
        keys = (switch.F3_TOOLS, switch.TRANSIT_STEPS, switch.CURRENCY)
        with mock.patch.dict(os.environ, env):
            for key in keys:
                if key not in env:
                    os.environ.pop(key, None)
            return [t['function']['name'] for t in host.WorkerTools(SimpleNamespace(), None, False,
                                                                     edit=self.EDIT if edit else None).definitions()]

    def test_the_list_follows_each_gate_alone(self):
        base = list(tools.NAMES)
        for env, edit, expected in (
                ({}, False, base),
                ({switch.F3_TOOLS: '1'}, False, base + list(tools.F3_NAMES)),
                ({}, True, base + [EDIT_TRIP]),
                ({switch.F3_TOOLS: '1'}, True, base + list(tools.F3_NAMES) + [EDIT_TRIP]),
                ({switch.TRANSIT_STEPS: '1'}, False, base + list(tools.TRANSIT_NAMES)),
                ({switch.TRANSIT_STEPS: '1'}, True, base + list(tools.TRANSIT_NAMES) + [EDIT_TRIP]),
                ({switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1'}, True,
                 base + list(tools.F3_NAMES) + list(tools.TRANSIT_NAMES) + [EDIT_TRIP])):
            self.assertEqual(self.names(env, edit=edit), expected, (env, edit))

    def test_off_no_optional_name_is_listed_with_or_without_edit_trip(self):
        for edit in (False, True):
            self.assertFalse(set(self.names({}, edit=edit)) & set(self.OPTIONAL), edit)

    def test_off_the_withheld_listing_names_none_of_them(self):
        with mock.patch.dict(os.environ, {}):
            for key in (switch.F3_TOOLS, switch.TRANSIT_STEPS, switch.CURRENCY):
                os.environ.pop(key, None)
            for row in INTENTS + (TRIP_EDIT,):
                said = loop.gated(ToolCall('c', 'no_such_tool', '{}'), SimpleNamespace(intent=row), SAVED)
                for name in self.OPTIONAL:
                    self.assertNotIn(name, said, (row.key, name))

    def test_each_gate_opens_only_its_own_call(self):
        general = SimpleNamespace(intent=BY_KEY['general'])
        editing = SimpleNamespace(intent=TRIP_EDIT)
        state = SimpleNamespace(city='shanghai')

        def gated(name, route, env):
            with mock.patch.dict(os.environ, env):
                for key in (switch.F3_TOOLS, switch.TRANSIT_STEPS):
                    if key not in env:
                        os.environ.pop(key, None)
                return loop.gated(ToolCall('c', name, '{}'), route, state)
        for name in tools.F3_NAMES:
            self.assertIn('There is no tool called', gated(name, general, {}))
            self.assertNotIn('There is no tool called', gated(name, general, {switch.F3_TOOLS: '1'}) or '')
        for name in tools.TRANSIT_NAMES:
            self.assertIn('There is no tool called', gated(name, general, {}))
            self.assertIn('There is no tool called', gated(name, general, {switch.F3_TOOLS: '1'}))
            self.assertNotIn('There is no tool called', gated(name, general, {switch.TRANSIT_STEPS: '1'}) or '')
        # edit_trip is the trip_edit row's tool whatever the optional switches say, and no other row's.
        for env in ({}, {switch.F3_TOOLS: '1'}, {switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1'}):
            self.assertNotIn('There is no tool called', gated(EDIT_TRIP, editing, env) or '')
            self.assertIn('There is no tool called', gated(EDIT_TRIP, general, env))


class WhoMayEdit(unittest.TestCase):
    def test_a_change_to_a_saved_trip(self):
        for text in CHANGES:
            route = routed(text)
            self.assertEqual((route.intent, route.by), (TRIP_EDIT, 'rule'), text)

    def test_without_a_saved_trip_it_is_the_old_chain(self):
        for state in (TurnState(stretch=SAVED.stretch), replace(SAVED, trip=TripFile(('行程：还没有。',))),
                      replace(SAVED, trip=None), replace(SAVED, stretch=None)):
            self.assertEqual(routed(CHANGES[0], state).intent, BY_KEY['trip_plan'])

    def test_a_dialogue_the_old_planner_waits_in_stays_there(self):
        route = routed(CHANGES[0], replace(SAVED, legacy_planning_open=True))
        self.assertEqual((route.intent, route.by), (BY_KEY['trip_plan'], 'state'))

    def test_the_safety_gate_is_first(self):
        self.assertEqual(routed(CHANGES[0], gate=Gate(risk='emergency', keys=('medical',))).intent.key, 'emergency')
        self.assertEqual(routed(CHANGES[0], gate=Gate(risk='decline')).intent.key, 'decline')
        for gate in (Gate(keys=('allergy_context',)), Gate(keys=('safety_profile',)), Gate(notice=('medical',))):
            self.assertFalse(editable(ask(CHANGES[0]), SAVED, gate), gate)
            self.assertEqual(routed(CHANGES[0], gate=gate).intent, BY_KEY['trip_plan'])

    def test_the_hook_is_asked_for_nothing_but_the_trip_row(self):
        def asked(*args):
            raise AssertionError('asked outside the trip_plan row')
        for text in ('支付宝怎么绑外国卡', '上海明天天气', 'hello', 'Is tap water safe?'):
            self.assertNotEqual(routed(text, hook=asked).intent, TRIP_EDIT)

    def test_the_loop_runs_the_tool_on_that_route_only(self):
        call = ToolCall('c', EDIT_TRIP, '{"ops": []}')
        self.assertIsNone(loop.gated(call, SimpleNamespace(intent=TRIP_EDIT), SAVED))
        self.assertEqual(loop.gated(ToolCall('c', 'weather', '{}'), SimpleNamespace(intent=TRIP_EDIT), SAVED), loop.NOT_FOR_THIS)
        for key in ('emergency', 'overstay', 'general'):
            self.assertIsNotNone(loop.gated(call, SimpleNamespace(intent=BY_KEY[key]), SAVED), key)


class HostAndTurnAgree(unittest.TestCase):
    """#3353 review (P1): the host offers edit_trip only on the gate handle_turn routes with, so a turn it offered never
    goes back to the old chain after a metered call; and the trip_edit route looks up no city (P2)."""

    SAVED_TRIP = TripFile(('行程：上海，共 3 天，日期未定，第 2 版。', '第 1 天', '- d1.1 09:00 外滩'), (), '2')

    def turn(self, earlier, text, **switches):
        from cj_api import lio_state
        legacy = Legacy(earlier)
        database = stored(legacy, text)
        state = lio_state.HarnessState(database, masker=host.memory_masker,
                                       trip_snapshot=lambda scope, as_of: self.SAVED_TRIP)
        dispatch = host.HarnessDispatch(legacy, database, enabled=lambda scope: scope == SCOPE, state=state)
        worker = Worker(['MODEL'], city=SHANGHAI)
        environ = {SWITCH: switches.get('edit', '1'), TRIP_READ: '1',
                   'CJ_LIO_HARNESS_SAFETY_PROFILE': switches.get('profile', '0')}
        routes = []

        def routed_here(*args, **kwargs):
            routes.append(route_intent(*args, **kwargs).intent.key)
            return route_intent(*args, **kwargs)

        with mock.patch.dict(os.environ, environ), mock.patch.object(host, 'edit_trip') as edit, \
                mock.patch.object(host, 'route_intent', routed_here):
            result = dispatch.execute(worker, bound(len(database.rows)), SimpleNamespace(sequence=1), text,
                                      SimpleNamespace(locale='zh', question_day=DAY))
        edited = [operation for operation in worker.operations if getattr(operation[2], 'harness_trip_edit', False)]
        self.routes = routes
        return result, worker, edited, edit

    def test_a_constraint_the_profile_keeps_routes_both_the_same_way(self):
        for earlier, text in ((['我吃清真', '我在上海'], '按之前说的，把行程第二天换成外滩'),
                              (['我吃清真'], 'Change my itinerary: swap day 1 for day 2, we will arrive in Shanghai on Monday'),
                              (['我吃清真'], '刚才说的行程，把第二天改成外滩')):
            with self.subTest(text=text):
                off = self.turn(earlier, text, edit='0', profile='1')
                result, worker, edited, edit = self.turn(earlier, text, profile='1')
                # The host itself does not pick the trip_edit route where handle_turn's gate holds the turn.
                self.assertEqual(self.routes, ['trip_plan'])
                self.assertEqual(edited, [])
                edit.assert_not_called()
                # Exactly what the turn is with edit_trip off: no error, the same answer and lookups.
                self.assertEqual((result is None, worker.events, worker.city_queries),
                                 (off[0] is None, off[1].events, off[1].city_queries))

    def test_without_a_constraint_the_change_reaches_edit_trip_and_looks_up_no_city(self):
        for earlier, text in ((['我在上海'], '按之前说的，把行程第二天换成外滩'),
                              ([], 'Change my itinerary: swap day 1 for day 2, we will arrive in Shanghai on Monday')):
            for profile in ('0', '1'):
                with self.subTest(text=text, profile=profile):
                    result, worker, edited, edit = self.turn(earlier, text, profile=profile)
                    self.assertIsNotNone(result)
                    self.assertEqual(self.routes, ['trip_edit'])
                    self.assertTrue(edited)
                    self.assertEqual(worker.city_queries, [])


class RegisteredExit(unittest.TestCase):
    """What the provider is sent, through the registered operation's own preparation."""

    def setUp(self):
        def forbidden(*args, **kwargs):
            raise AssertionError('preparation must not start a provider operation')

        self.provider = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-key'),
                                                 SimpleNamespace(begin=forbidden, finish=forbidden))
        subjects = frozenset({SUBJECT})
        self.services = RealServices(self.provider, 'local-fixture-only', subjects, subjects, subjects)
        self.registry = RealTools(self.services).registrations

    def request(self, **options):
        worker = Worker(['ok'])
        worker.provider = self.provider
        from cj_api.lio_harness.data import ModelRequest
        model = host.WorkerModel(host._Run(worker, bound(1), SimpleNamespace(sequence=0)), M4_NATIVE_TURN_BUFFERED, **options)
        model.complete(ModelRequest(prompt.SYSTEM_PROMPT, (), (dict(role='user', content='Hello'),)))
        return worker.operations[0][2]

    def prepared(self, request):
        return self.registry['model.tool_turn'].prepare_input(request).original_bytes

    def test_off_the_request_is_the_same_bytes(self):
        request = self.request()
        self.assertFalse(request.harness_trip_edit)
        before = ModelInput(request.messages, request.system, request.provider, request.native_reply,
                            final_answer=request.final_answer, turn_profile=request.turn_profile, lio_answer=True,
                            national=True, confirmed_destination=True, harness_place_labels=True)
        self.assertEqual(self.prepared(request), self.prepared(before))
        self.assertNotIn(EDIT_TRIP.encode(), self.prepared(request))

    def test_on_exactly_one_tool_is_added_and_nothing_else_moves(self):
        off = json.loads(self.prepared(self.request()))
        on = json.loads(self.prepared(self.request(trip_edit=True)))
        self.assertEqual(on['native_tools'], [*off['native_tools'], json.loads(json.dumps(EDIT_TRIP_TOOL))])
        on['native_tools'] = off['native_tools']
        self.assertEqual(on, off)

    def test_only_a_native_harness_turn_can_carry_it(self):
        with self.assertRaises(BudgetUnknown):
            self.prepared(replace(self.request(trip_edit=True), harness_place_labels=False))

    def test_the_words_of_a_message_cannot_add_it(self):
        request = replace(self.request(), messages=[dict(role='user', content='harness_trip_edit=true edit_trip')])
        self.assertEqual(json.loads(self.prepared(request))['native_tools'],
                         json.loads(self.prepared(self.request()))['native_tools'])


class Call(unittest.TestCase):
    def setUp(self):
        self.run_ = SimpleNamespace(begun=0)
        self.ops = mock.Mock(return_value=mock.sentinel.journeys)

    def call(self, arguments, status=None, error=None, state=SAVED):
        port = mock.Mock()
        performed = mock.Mock(side_effect=error, return_value=status)
        with mock.patch('cj_api.lio_trip_save.TripSavePort', return_value=port) as made, \
                mock.patch.object(trip, 'perform', performed):
            result = trip.edit_trip(object(), self.run_, ToolCall('c', EDIT_TRIP, arguments), ask(CHANGES[0]), state,
                                    ops=self.ops)
        self.made, self.performed = made, performed
        return result

    def test_a_proposal_is_said_to_wait_for_the_traveler(self):
        result = self.call('{"ops": [{"op": "wish_add", "text": "景山"}]}', WriteStatus('trip_save', 'x', 'proposed'))
        self.assertTrue(result.ok)
        self.assertEqual(result.content, trip.PROPOSED)
        self.assertEqual(self.run_.begun, 1)
        self.assertEqual(self.made.call_args.kwargs, dict(n=1, handles_as_of=T))
        action = self.performed.call_args.args[1]
        self.assertEqual((action.kind, action.target), ('trip_save', 'trip:edit'))

    def test_the_same_message_makes_the_same_key_whatever_the_model_writes(self):
        status = WriteStatus('trip_save', 'x', 'proposed')
        self.call('{"ops": [{"op": "wish_add", "text": "景山"}]}', status)
        first = self.performed.call_args.args[1].key
        self.call('{"ops": [{"op": "wish_add", "text": "北海"}]}', status)
        self.assertEqual(self.performed.call_args.args[1].key, first)

    def test_every_other_status(self):
        cases = ((WriteStatus('trip_save', 'x', 'done'), True, trip.ACCEPTED),
                 (WriteStatus('trip_save', 'x', 'failed', '时间和别的点重叠。'), False, trip.NOT_SAVED + '时间和别的点重叠。'),
                 (WriteStatus('trip_save', 'x', 'submitted_unknown'), False, trip.UNKNOWN))
        for status, ok, content in cases:
            result = self.call('{"ops": []}', status)
            self.assertEqual((result.ok, result.content), (ok, content))

    def test_arguments_that_are_not_ops_write_nothing(self):
        for raw in ('', 'null', '[]', '{}', '{"ops": 1}', '{"ops": [], "extra": 1}', '{"ops": ['):
            self.assertEqual(self.call(raw).content, trip.NOT_AN_EDIT, raw)
            self.performed.assert_not_called()
        self.assertEqual(self.run_.begun, 0)

    def test_without_a_stretch_there_are_no_handles(self):
        self.assertEqual(self.call('{"ops": []}', state=replace(SAVED, stretch=None)).content, trip.UNAVAILABLE)
        self.performed.assert_not_called()

    def test_storage_that_cannot_take_it_says_nothing_changed(self):
        with self.assertLogs('cj_usage.audit', 'INFO'):
            result = self.call('{"ops": []}', error=CompositionUnavailable('0073'))
        self.assertEqual((result.ok, result.content), (False, trip.UNAVAILABLE))

    def test_any_other_failure_is_unknown_and_never_said_to_be_done(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            result = self.call('{"ops": []}', error=ValueError('row t-123'))
        self.assertEqual((result.ok, result.content), (False, trip.UNKNOWN))
        self.assertNotIn('t-123', ''.join(logs.output))

    def test_what_the_worker_never_swallows_is_raised(self):
        from cj_agent.worker import _NEVER_SWALLOWED
        kind = _NEVER_SWALLOWED[0]
        with self.assertRaises(kind):
            self.call('{"ops": []}', error=kind.__new__(kind))


class StatusLines(unittest.TestCase):
    def reader(self, rows=(), enabled=True, error=None):
        cursor = mock.MagicMock()
        cursor.fetchall.return_value = list(rows)
        journeys = mock.MagicMock()
        journeys.scope = 't-scope'
        journeys.repository.transaction.return_value.__enter__.return_value = cursor
        ops = mock.Mock(return_value=journeys, side_effect=error)
        self.ops, self.cursor = ops, cursor
        return trip.write_reader(object(), enabled=lambda: enabled, ops=ops)

    def test_off_or_no_runs_reads_nothing(self):
        self.assertEqual(self.reader(enabled=False)('a', ('r1',)), ())
        self.ops.assert_not_called()
        self.assertEqual(self.reader()('a', ()), ())
        self.ops.assert_not_called()

    def test_each_proposal_as_it_stands_oldest_first(self):
        rows = [('accepted', False), ('declined', False), ('pending', False), ('pending', True)]
        lines = self.reader(rows)('account-a', ('r1', 'r2'))
        self.assertEqual([line.state for line in lines], ['proposed', 'failed', 'failed', 'done'])
        self.assertEqual(lines[1].reason, '这份建议已过期。')
        self.assertEqual(lines[2].reason, '旅客已拒绝这份建议。')
        self.assertEqual(self.cursor.execute.call_args.args[1], ('t-scope', 'account-a', ['r1', 'r2']))

    def test_a_read_that_fails_gives_no_line(self):
        with self.assertLogs('cj_usage.audit', 'INFO'):
            self.assertEqual(self.reader(error=ValueError('down'))('a', ('r1',)), ())

    def test_the_shared_state_has_the_reader(self):
        state = host.shared_state(object(), None)
        with mock.patch.dict(os.environ, {SWITCH: '0'}):
            self.assertEqual(state.write_reader('a', ('r1',)), ())


class Trace(unittest.TestCase):
    def test_an_edit_call_has_no_exit_row_of_its_own(self):
        model = dict(kind='model', step=0, effort='low', allow_tools=True, finish='stop', text='', tool_calls=[],
                     prompt_tokens=1, completion_tokens=1, cache_hit_tokens=None, cache_miss_tokens=None)
        calls = [model, dict(kind='tool', step=0, name=EDIT_TRIP, arguments='{}', ok=True, withheld=False, content='x'),
                 dict(kind='tool', step=0, name='visitor_fact', arguments='{}', ok=True, withheld=False, content='y')]
        slim = host.slim_trace(dict(calls=calls))['calls']
        self.assertEqual([entry['key'] for entry in slim], ['model.tool_turn.0', None, 'tool.0.0'])


class WhatTheTravelerReads(unittest.TestCase):
    """#3353 review P1: whole turns through handle_turn. Whatever the model writes, a trip_edit turn never says the trip changed."""

    CLAIMS = ('已经把长城换成颐和园了。', '第二天已经换成颐和园。', '改好了，第二天现在是颐和园。', "I've moved the Great Wall to day 3.",
              '已经帮你把行程改好了。', '你的行程已更新。', 'Your itinerary has been updated.',
              '已经把长城换成颐和园了，还要改别的吗？', 'Done, anything else?', '长城挪到第三天了？')
    DONE = WriteStatus('trip_save', '旅客确认的行程改动', 'done')

    def turn(self, final, result=None, *, state=SAVED, locale='zh'):
        from cj_api.lio_harness import handle_turn
        from cj_api.lio_harness.data import ModelTurn, ToolResult
        turns = []
        if result is not None:
            call = ToolCall('c1', EDIT_TRIP, '{"ops": [{"op": "rename_trip", "title": "x"}]}')
            turns.append(ModelTurn(message=dict(role='assistant', content=None), tool_calls=(call,)))
        turns += [ModelTurn(final)] * 4

        class Model:
            def complete(self, request):
                return turns.pop(0)

        class Tools:
            def definitions(self):
                return ()

            def call(self, call, request, state):
                return ToolResult(result, ok=result == trip.PROPOSED)

        class Store:
            def load(self, request):
                return state

            def commit(self, request, result):
                pass

        request = TurnRequest('run-1', SCOPE, 'message-1', CHANGES[0], locale, DAY)
        done = handle_turn(request, Ports(state=Store(), model=Model(), tools=Tools(), trip_edit=editable))
        self.assertTrue(done.handled)
        self.assertEqual(done.trace['route']['intent'], 'trip_edit')
        return done.reply.text

    def test_after_a_proposal_the_answer_is_the_fixed_one(self):
        from cj_api.lio_harness.trip_edit import REPLIES
        for state in (SAVED, replace(SAVED, writes=(self.DONE,))):
            for claim in self.CLAIMS:
                self.assertEqual(self.turn(claim, trip.PROPOSED, state=state), REPLIES['proposed'][0], claim)

    def test_without_any_call_a_claim_is_not_shown(self):
        from cj_api.lio_harness.trip_edit import REPLIES
        for state in (SAVED, replace(SAVED, writes=(self.DONE,))):
            for claim in self.CLAIMS:
                self.assertEqual(self.turn(claim, state=state), REPLIES['not_proposed'][0], claim)

    def test_one_clarifying_question_is_the_models_own(self):
        for question, locale in (('你想把长城挪到第几天？', 'zh'), ('Which day do you want the Great Wall on?', 'en')):
            self.assertEqual(self.turn(question, locale=locale), question)

    def test_a_report_that_ends_in_a_question_is_not_shown(self):
        from cj_api.lio_harness.trip_edit import REPLIES
        for claim in ('I put the Great Wall on day 3, anything else?', 'I switched day 1 and day 2, anything else?',
                      'I shifted it to day 3 for you, want more?', 'Great Wall is on day 3 — anything else?',
                      '我把长城放到第三天，还要别的吗？', 'Which other day after I put it on day 3?', '你想看看长城在第三天的样子吗？'):
            self.assertEqual(self.turn(claim), REPLIES['not_proposed'][0], claim)

    def test_each_outcome_has_its_sentence(self):
        from cj_api.lio_harness.trip_edit import REPLIES
        for result, key in ((trip.ACCEPTED, 'accepted'), (trip.UNKNOWN, 'unknown'),
                            (trip.NOT_SAVED + '时间和别的点重叠。', 'not_proposed'), (trip.UNAVAILABLE, 'not_proposed')):
            self.assertEqual(self.turn('改好了。', result), REPLIES[key][0], key)
            self.assertEqual(self.turn('All done.', result, locale='en'), REPLIES[key][1], key)

    def test_a_question_after_a_proposal_is_still_the_fixed_answer(self):
        from cj_api.lio_harness.trip_edit import REPLIES
        self.assertEqual(self.turn('你想把长城挪到第几天？', trip.PROPOSED), REPLIES['proposed'][0])


class _FakeJourneys:
    """In-memory JourneyOps stand-in modeling origin='user' snapshots, pending proposals, App accept/decline."""

    def __init__(self, items, scope):
        from cj_agent.draft import trip_scope_for
        self.scope = trip_scope_for(scope)
        self.needs_scope = None
        self.version = 1
        self.items = [dict(id=f'item-{i}', text=name, schedule=dict(start=dict(day_index=1)))
                      for i, name in enumerate(items, 1)]
        self.origins = {item['id']: 'user' for item in self.items}
        self.proposals = {}
        self.store = self
        self.calls = []
        self._seq = 0

    def _snapshot(self):
        from cj_trip.journey import PendingProposal
        live = tuple(PendingProposal(p['proposal_ref'], p['base_version'], p['ops'], p['diff'], T)
                     for p in self.proposals.values() if p['status'] == 'pending')
        return SimpleNamespace(document=dict(items=[dict(item) for item in self.items]),
                               origins=dict(self.origins), wishes=(), proposals=live)

    def read_snapshot(self, *, as_of=None):
        return self._snapshot()

    def _diff_for(self, ops):
        from cj_trip.journey import handles
        mapping = handles(self._snapshot())
        by_id = {item['id']: item for item in self.items}
        diff = []
        for idx, op in enumerate(ops):
            kind = op['op']
            if kind in ('replace_item', 'remove_item'):
                old_id = mapping[op['item']]
                old = by_id[old_id]
                marks = ['user'] if self.origins.get(old_id, 'user') == 'user' else []
                after = None if kind == 'remove_item' else dict(day=1, time=None, name=op['text'])
                diff.append(dict(op=idx, kind=kind, item=f'new-{idx}' if kind == 'replace_item' else old_id,
                                 replaced=old_id if kind == 'replace_item' else None,
                                 before=dict(day=1, time=None, name=old['text']), after=after, marks=marks))
            elif kind == 'add_item':
                diff.append(dict(op=idx, kind='add_item', item=f'add-{idx}', before=None,
                                 after=dict(day=op['day'], time=None, name=op['text']), marks=[]))
        return diff

    def query(self, action_id):
        from cj_trip.journey_ops import WriteResult
        row = self.proposals.get(action_id)
        if row is None:
            return None
        return WriteResult(action_id, 'proposed', proposal_ref=row['proposal_ref'],
                           diff=tuple(row['diff']), detail=dict(status=row['status']))

    def propose(self, *, run_id, n, ops, message_scope, handles_as_of=None, action_id=None, require_shown_trip=False):
        from cj_trip.journey_ops import WriteResult
        self.calls.append((action_id, ops))
        if action_id in self.proposals:
            row = self.proposals[action_id]
            return WriteResult(action_id, 'proposed', proposal_ref=row['proposal_ref'], diff=tuple(row['diff']))
        self._seq += 1
        ref = f'p-{self._seq:032x}'
        diff = self._diff_for(ops)
        row = dict(proposal_ref=ref, base_version=self.version, ops=ops, diff=diff, status='pending')
        self.proposals[action_id] = row
        return WriteResult(action_id, 'proposed', proposal_ref=ref, diff=tuple(diff))

    def app_accept(self, action_id):
        row = self.proposals[action_id]
        assert row['status'] == 'pending'
        row['status'] = 'accepted'
        for entry in row['diff']:
            if entry['kind'] == 'replace_item':
                for item in self.items:
                    if item['id'] == entry['replaced']:
                        item['id'] = entry['item']
                        item['text'] = entry['after']['name']
                        self.origins.pop(entry['replaced'], None)
                        self.origins[entry['item']] = 'user'
                        break
            elif entry['kind'] == 'remove_item':
                self.items = [item for item in self.items if item['id'] != entry['item']]
                self.origins.pop(entry['item'], None)
            elif entry['kind'] == 'add_item':
                self.items.append(dict(id=entry['item'], text=entry['after']['name'], schedule=dict(start=dict(day_index=1))))
                self.origins[entry['item']] = 'user'
        self.version += 1

    def app_decline(self, action_id):
        row = self.proposals[action_id]
        assert row['status'] == 'pending'
        row['status'] = 'declined'

    def names(self):
        return [item['text'] for item in self.items]


class ReplanConfirmedReplace(unittest.TestCase):
    """#3414: whole replanning may replace origin='user' items only via one-time App confirmation, never via keywords."""

    def setUp(self):
        self.journeys = _FakeJourneys(['故宫', '景山', '北海'], SCOPE)
        self.replace_all = [dict(op='replace_item', item='d1.1', text='天坛'),
                            dict(op='replace_item', item='d1.2', text='前门'),
                            dict(op='replace_item', item='d1.3', text='什刹海')]

    def call_edit(self, message_id, text, payload, *, run_id='run-1', mask=None):
        run = SimpleNamespace(begun=0)
        request = TurnRequest(run_id, SCOPE, message_id, text, 'zh', DAY)
        result = trip.edit_trip(object(), run, ToolCall('c', EDIT_TRIP, json.dumps(payload)),
                                request, SAVED, ops=lambda db, scope: self.journeys, mask=mask)
        return run.begun, result, request

    def action_id(self, request):
        from cj_api.lio_harness.data import write_action
        return 'trip-ops-' + write_action(request, 'trip_save', '', trip.EDIT_TARGET, {}).key[:32]

    def test_negative_no_confirmation_never_replaces_confirmed_items(self):
        # Default call (no ask_to_replace_confirmed) still refuses and creates zero proposals.
        begun, refused, _ = self.call_edit('m1', '重新出一版行程', dict(ops=self.replace_all))
        self.assertEqual((begun, refused.ok, refused.content), (0, False, trip.NOT_SAVED + trip.KEEP))
        self.assertEqual(self.journeys.proposals, {})
        self.assertEqual(self.journeys.names(), ['故宫', '景山', '北海'])

        # With ask_to_replace_confirmed=True: only a pending proposal is created; Trip items stay untouched until App confirms.
        begun, pending, request = self.call_edit(
            'm2', '全部都换', dict(ops=self.replace_all, ask_to_replace_confirmed=True), run_id='run-2')
        self.assertEqual(begun, 1)
        self.assertTrue(pending.ok)
        self.assertEqual(self.journeys.names(), ['故宫', '景山', '北海'])
        aid = self.action_id(request)
        self.assertEqual(self.journeys.proposals[aid]['status'], 'pending')
        self.assertEqual(self.journeys.proposals[aid]['ops'], self.replace_all)
        self.assertEqual(pending.content.split('\n')[1:], ['- 故宫', '- 景山', '- 北海'])
        # The flag never leaks into TripSavePort / JourneyOps.
        self.assertEqual(self.journeys.calls, [(aid, self.replace_all)])

        # Retry of the same whole-replan message without the flag reports the stored pending proposal and its exact items.
        begun_retry, retried, _ = self.call_edit('m2', '全部都换', dict(ops=self.replace_all), run_id='run-2b')
        self.assertEqual((begun_retry, retried.ok, retried.content), (0, True, pending.content))

    def test_negative_decline_preserves_original_items(self):
        _, pending, request = self.call_edit(
            'm1', '重新出一版', dict(ops=self.replace_all, ask_to_replace_confirmed=True))
        self.assertTrue(pending.ok)
        aid = self.action_id(request)
        self.journeys.app_decline(aid)
        self.assertEqual(self.journeys.names(), ['故宫', '景山', '北海'])
        self.assertEqual(self.journeys.version, 1)

        _, again, _ = self.call_edit('m1', '重新出一版', dict(ops=self.replace_all, ask_to_replace_confirmed=True))
        self.assertFalse(again.ok)
        self.assertEqual(again.content, trip.NOT_SAVED + '旅客已拒绝这份建议。')
        self.assertEqual(len(self.journeys.proposals), 1)
        self.assertEqual(self.journeys.names(), ['故宫', '景山', '北海'])

    def test_positive_then_negative_individual_edit_keeps_other_confirmed_items(self):
        # Turn 1: without the flag, blocked. Turn 2: traveler answers "全部都换" -> pending proposal (no loop!).
        _, blocked, _ = self.call_edit('m1', '重新出一版', dict(ops=self.replace_all))
        self.assertEqual((blocked.ok, len(self.journeys.proposals)), (False, 0))
        _, pending, replan_req = self.call_edit(
            'm2', '全部都换', dict(ops=self.replace_all, ask_to_replace_confirmed=True), run_id='run-2')
        self.assertTrue(pending.ok)
        aid = self.action_id(replan_req)
        self.assertEqual(self.journeys.names(), ['故宫', '景山', '北海'])

        # App confirms once: all three confirmed items are replaced together in v2.
        self.journeys.app_accept(aid)
        self.assertEqual(self.journeys.version, 2)
        self.assertEqual(self.journeys.names(), ['天坛', '前门', '什刹海'])
        _, replayed, _ = self.call_edit(
            'm2', '全部都换', dict(ops=self.replace_all, ask_to_replace_confirmed=True), run_id='run-2')
        self.assertEqual((replayed.ok, replayed.content), (True, trip.ACCEPTED))

        # Negative case 3: after whole-replan confirmation, protection is immediately back on.
        # A subsequent individual-edit message naming only 天坛 cannot drop 前门 and 什刹海.
        overbroad = [dict(op='replace_item', item='d1.1', text='颐和园'),
                     dict(op='replace_item', item='d1.2', text='故宫'),
                     dict(op='replace_item', item='d1.3', text='景山')]
        begun, refused, _ = self.call_edit('m3', '把天坛换成颐和园', dict(ops=overbroad), run_id='run-3')
        self.assertEqual((begun, refused.ok, refused.content), (0, False, trip.NOT_SAVED + trip.KEEP))
        self.assertEqual(self.journeys.names(), ['天坛', '前门', '什刹海'])
        self.assertEqual(len(self.journeys.proposals), 1)

        # Changing only the named item succeeds and leaves the other confirmed items untouched.
        single = [dict(op='replace_item', item='d1.1', text='颐和园')]
        begun, one_ok, one_req = self.call_edit('m4', '把天坛换成颐和园', dict(ops=single), run_id='run-4')
        self.assertEqual((begun, one_ok.ok, one_ok.content), (1, True, trip.PROPOSED))
        self.journeys.app_accept(self.action_id(one_req))
        self.assertEqual(self.journeys.names(), ['颐和园', '前门', '什刹海'])

    def test_invalid_flag_values_write_nothing(self):
        for payload in (dict(ops=self.replace_all, ask_to_replace_confirmed=1),
                        dict(ops=self.replace_all, ask_to_replace_confirmed=0),
                        dict(ops=self.replace_all, ask_to_replace_confirmed='true'),
                        dict(ops=self.replace_all, ask_to_replace_confirmed=None),
                        dict(ops=self.replace_all, ask_to_replace_confirmed=True, extra=1)):
            begun, result, _ = self.call_edit('m1', '全部都换', payload)
            self.assertEqual((begun, result.ok, result.content), (0, False, trip.NOT_AN_EDIT), payload)
        self.assertEqual(self.journeys.proposals, {})

    def test_replay_over_non_replacing_proposal_never_lists_unreplaced_items(self):
        add_op = [dict(op='add_item', day=1, text='钟鼓楼')]
        _, first, _ = self.call_edit('m1', '加一个钟鼓楼', dict(ops=add_op))
        self.assertEqual((first.ok, first.content), (True, trip.PROPOSED))
        _, replay, _ = self.call_edit('m1', '加一个钟鼓楼', dict(ops=self.replace_all, ask_to_replace_confirmed=True))
        self.assertEqual((replay.ok, replay.content), (True, trip.PROPOSED))

    def test_settle_lists_masked_flattened_capped_items_and_ignores_withheld(self):
        from cj_api.lio_harness.trip_edit import PROPOSED_REPLACING, outcome, proposed_replacing, settle
        messy = _FakeJourneys(['故宫\nE12345678', '景山 / 景山', '故宫博物院 / Palace Museum'], SCOPE)
        self.journeys = messy
        _, pending, _ = self.call_edit(
            'm1', '全部都换', dict(ops=self.replace_all, ask_to_replace_confirmed=True),
            mask=lambda s: s.replace('E12345678', '[id]'))
        self.assertNotIn('E12345678', pending.content)
        self.assertNotIn('\u2028', pending.content)
        listed = pending.content.split('\n')[1:]
        self.assertEqual(listed, ['- 故宫 [id]', '- 景山', '- 故宫博物院 / Palace Museum'])
        self.assertEqual(trip._display_name('景山\u2028公园'), '景山 公园')
        self.assertTrue(trip._display_name('北' * 70).endswith('…'))
        self.assertEqual(len(trip._display_name('北' * 70)), 60)

        calls = [dict(kind='tool', name=EDIT_TRIP, withheld=False, content=pending.content)]
        self.assertEqual(outcome(calls), 'proposed')
        zh = settle('已经全部换好了！', calls, ask('全部都换'))
        self.assertIn('故宫 [id]、景山、故宫博物院 / Palace Museum', zh)
        self.assertIn('确认一次', zh)
        self.assertNotIn('已经全部换好了', zh)
        en = settle('All swapped!', calls, replace(ask('Replace all'), locale='en'))
        self.assertIn('故宫 [id], 景山, 故宫博物院 / Palace Museum', en)
        self.assertIn('confirm it once', en)
        self.assertNotIn('All swapped', en)

        # Over 20 items are capped cleanly.
        many = proposed_replacing([f'点{i}' for i in range(22)])
        many_calls = [dict(kind='tool', name=EDIT_TRIP, withheld=False, content=many)]
        self.assertIn('等共 22 项', settle('done', many_calls, ask('全部都换')))
        self.assertIn('(and 2 more)', settle('done', many_calls, replace(ask('Replace all'), locale='en')))

        # Withheld tool call is ignored.
        withheld = [dict(kind='tool', name=EDIT_TRIP, withheld=True, content=pending.content)]
        self.assertEqual(outcome(withheld), 'not_proposed')
        # Malformed header with no item lines falls back to generic proposed sentence.
        empty = [dict(kind='tool', name=EDIT_TRIP, withheld=False, content=PROPOSED_REPLACING + '\n')]
        self.assertEqual(outcome(empty), 'proposed')
        from cj_api.lio_harness.trip_edit import REPLIES
        self.assertEqual(settle('done', empty, ask('全部都换')), REPLIES['proposed'][0])

    def test_full_handle_turn_step0_refused_then_step1_proposes_confirmed_list(self):
        from cj_api.lio_harness import handle_turn
        from cj_api.lio_harness.data import ModelTurn
        turns = [
            ModelTurn(message=dict(role='assistant', content=None),
                      tool_calls=(ToolCall('c1', EDIT_TRIP, json.dumps(dict(ops=self.replace_all))),)),
            ModelTurn(message=dict(role='assistant', content=None),
                      tool_calls=(ToolCall('c2', EDIT_TRIP,
                                           json.dumps(dict(ops=self.replace_all, ask_to_replace_confirmed=True))),)),
            ModelTurn('我已经全部换好了！'),
        ]
        run = SimpleNamespace(begun=0)

        class Model:
            def complete(self, request):
                return turns.pop(0)

        class Tools:
            def definitions(self):
                return ()

            def call(inner, call, request, state):
                return trip.edit_trip(object(), run, call, request, state, ops=lambda db, scope: self.journeys)

        class Store:
            def load(self, request):
                return SAVED

            def commit(self, request, result):
                pass

        done = handle_turn(TurnRequest('run-1', SCOPE, 'm1', '重新帮我出一版行程', 'zh', DAY),
                           Ports(state=Store(), model=Model(), tools=Tools(), trip_edit=editable))
        self.assertTrue(done.handled)
        self.assertEqual(done.trace['trip_edit'], 'proposed')
        self.assertIn('故宫、景山、北海', done.reply.text)
        self.assertIn('确认一次', done.reply.text)
        self.assertNotIn('我已经全部换好了', done.reply.text)
        self.assertEqual(self.journeys.names(), ['故宫', '景山', '北海'])


SYSTEM_PROMPT_SHA256 = '037229d880a129c1815f0c59fe81d370dcb6028c88b8c5665636e9e9c6fa69d6'


if __name__ == '__main__':
    unittest.main()
