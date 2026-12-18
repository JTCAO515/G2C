"""#2735 boxes 2 and 3: lookup_fact, ask_user and make_show_card behind CJ_LIO_HARNESS_F3_TOOLS, and for every tool of
the new chain the four situations (no confirmed city, missing argument, upstream failure, no results)."""
from contextlib import contextmanager
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_api import lio_harness_host as host
from cj_api import lio_harness_tools as runner
from cj_api.lio_harness import intents, loop, switch, tools
from cj_api.lio_harness.cards import keep
from cj_api.lio_harness.data import DriverCard, ToolResult
from cj_api.lio_harness.ports import ToolCall
from cj_api.real_services import canonical_tool

ON = {switch.F3_TOOLS: '1'}
ALL = tools.NAMES + tools.OPTIONAL_NAMES + tools.F3_NAMES


def call_of(name, arguments):
    return ToolCall('c', name, json.dumps(arguments, ensure_ascii=False))


class Worker:
    """Stands in for the registered operation: records what was asked, yields a fixed body or raises."""

    def __init__(self, body=None, error=None):
        self.body, self.error, self.asked = body, error, []

    def _registered_stream(self, binding, key, registration, argument, progress=None):
        self.asked.append((key, registration, argument))
        if self.error is not None:
            raise self.error
        yield json.dumps(self.body, ensure_ascii=False)


def run_of(worker, places=None):
    events = []
    return SimpleNamespace(worker=worker, binding=SimpleNamespace(run_id='run-f3'), lookups=0, model_calls=1, step_tools=0,
                           begun=0, page_unreadable=False, mismatched_place_sources=[], place_refs=places or {},
                           event=lambda *event: events.append(event), events=events)


def context(worker=None, places=None, city=None, chinese=False):
    return runner.ToolContext(run_of(worker or Worker(), places), city=city, chinese=chinese)


def place(name='豫园', address='福佑路168号'):
    return dict(provider='gaode', provider_id='B00155', name_zh=name, address_zh=dict(value=address))


@contextmanager
def environment(**values):
    with patch.dict(os.environ, values):
        for key in (switch.F3_TOOLS, switch.CURRENCY):
            if key not in values:
                os.environ.pop(key, None)
        yield


class Switch(unittest.TestCase):
    def test_off_nothing_is_listed_parsed_or_run(self):
        with environment():
            self.assertEqual(host.WorkerTools(None, None, False).definitions(), tools.TOOLS)
            for name in tools.F3_NAMES:
                with self.assertRaises(KeyError):
                    tools.parse(call_of(name, tools.EXAMPLES[name]))
                ctx = context()
                result = runner.call(name, tools.EXAMPLES[name], ctx)
                self.assertFalse(result.ok)
                self.assertEqual(result.show, ())
                self.assertEqual(ctx.run.worker.asked, [])
                self.assertIsNone(runner.query(name, tools.EXAMPLES[name], ctx))
                route = SimpleNamespace(intent=intents.GENERAL)
                said = loop.gated(call_of(name, {}), route, SimpleNamespace(city=None))
                self.assertEqual(said, loop.NO_SUCH_TOOL.format(name=name, tools=', '.join(tools.NAMES)))

    def test_only_exactly_one_turns_it_on(self):
        for value, on in (('1', True), ('0', False), ('true', False), ('', False)):
            self.assertIs(switch.f3_tools_enabled(environ={switch.F3_TOOLS: value}), on, value)

    def test_each_set_of_optional_tools_has_its_own_switch(self):
        with environment(**ON):
            self.assertFalse(switch.tool_enabled(tools.CURRENCY))
            self.assertTrue(all(switch.tool_enabled(name) for name in tools.F3_NAMES))
        with environment(**{switch.CURRENCY: '1'}):
            self.assertTrue(switch.tool_enabled(tools.CURRENCY))
            self.assertFalse(any(switch.tool_enabled(name) for name in tools.F3_NAMES))


@patch.dict(os.environ, ON)
class Definitions(unittest.TestCase):
    def test_the_order_is_fixed_and_the_base_list_is_untouched(self):
        with environment(**ON):
            self.assertEqual(host.WorkerTools(None, None, False).definitions(), tools.TOOLS + tools.F3_TOOLS)
        with environment(**ON, **{switch.CURRENCY: '1'}):
            self.assertEqual([t['function']['name'] for t in host.WorkerTools(None, None, False).definitions()],
                             ['place_search', 'place_detail', 'place_route', 'weather', 'fact', 'visitor_fact',
                              'convert_currency', 'lookup_fact', 'ask_user', 'make_show_card'])

    def test_every_parameter_is_closed_typed_and_required_or_described(self):
        for tool in tools.F3_TOOLS:
            parameters = tool['function']['parameters']
            self.assertFalse(parameters['additionalProperties'])
            for field, rule in parameters['properties'].items():
                self.assertEqual(rule['type'], 'string')
                self.assertTrue(rule.get('description'), field)
                self.assertTrue('enum' in rule or rule.get('maxLength'), field)

    def test_only_the_general_row_may_use_them(self):
        for intent in intents.INTENTS:
            self.assertEqual(set(tools.F3_NAMES) <= set(intent.tools), intent.key == 'general', intent.key)

    def test_every_example_is_a_call_that_parses(self):
        for name in tools.F3_NAMES:
            self.assertEqual(tools.parse(call_of(name, tools.EXAMPLES[name])), tools.EXAMPLES[name])


@patch.dict(os.environ, ON)
class AskUser(unittest.TestCase):
    def test_each_missing_detail_gives_one_question_and_sends_nothing(self):
        for missing in ('city', 'dates', 'passport_country', 'place', 'starting_point'):
            ctx = context()
            result = runner.call('ask_user', dict(missing=missing), ctx)
            self.assertTrue(result.ok)
            self.assertIn('exactly one short question', result.content)
            self.assertEqual((ctx.run.worker.asked, ctx.run.lookups, result.sources, result.show), ([], 0, (), ()))

    def test_a_value_outside_the_list_and_a_missing_field_are_refused_with_an_example(self):
        for arguments in (dict(missing='budget'), {}, dict(missing='city', why='x')):
            result = tools.parse(call_of('ask_user', arguments))
            self.assertIsInstance(result, ToolResult)
            self.assertFalse(result.ok)
            self.assertIn('ask_user({"missing": "city"})', result.content)


@patch.dict(os.environ, ON)
class ShowCardTool(unittest.TestCase):
    def test_the_card_is_the_place_s_own_chinese_name_and_address(self):
        ctx = context(places={'豫园 (1)': place()})
        result = runner.call('make_show_card', dict(provider_id='豫园 (1)'), ctx)
        self.assertTrue(result.ok)
        self.assertEqual(result.show, (DriverCard('豫园', '福佑路168号'),))
        self.assertEqual(keep(result.show)[1], [])
        self.assertEqual((ctx.run.worker.asked, ctx.run.lookups), ([], 0))
        self.assertNotIn('福佑路', result.content)

    def test_no_address_or_an_address_too_long_for_the_card_leaves_the_name_alone(self):
        for address in (None, '', '路' * 200):
            result = runner.call('make_show_card', dict(provider_id='p'), context(places={'p': place(address=address)}))
            self.assertEqual(result.show, (DriverCard('豫园'),), address)

    def test_a_name_the_card_cannot_carry_makes_no_card(self):
        result = runner.call('make_show_card', dict(provider_id='p'), context(places={'p': place(name='园' * 200)}))
        self.assertEqual((result.ok, result.show, result.content), (False, (), tools.SHOW_CARD_NO_ADDRESS))

    def test_a_label_not_found_in_this_turn_makes_no_card(self):
        result = runner.call('make_show_card', dict(provider_id='Somewhere (9)'), context(places={'p': place()}))
        self.assertFalse(result.ok)
        self.assertIn('place_search', result.content)
        self.assertEqual(result.show, ())

    def test_the_loop_hands_the_card_to_the_draft(self):
        card = DriverCard('豫园', '福佑路168号')
        turns = iter((
            SimpleNamespace(tool_calls=(call_of('make_show_card', dict(provider_id='p')),), text='', finish='tool_calls',
                            usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0, cache_hit_tokens=None, cache_miss_tokens=None),
                            assistant_message=lambda: dict(role='assistant', content=None)),
            SimpleNamespace(tool_calls=(), text='Show this to the driver.', finish='stop',
                            usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0, cache_hit_tokens=None, cache_miss_tokens=None))))
        ports = SimpleNamespace(model=SimpleNamespace(complete=lambda request: next(turns)),
                                tools=SimpleNamespace(call=lambda *a: ToolResult('ok', show=(card,))))
        draft = loop.run_loop(SimpleNamespace(messages=(), system='', tools=()), SimpleNamespace(intent=intents.GENERAL),
                              ports, None, SimpleNamespace(city=None))
        self.assertEqual(draft.show, (card,))


@patch.dict(os.environ, ON)
class ShowCardInTheReply(unittest.TestCase):
    """Review of #3347: what the text says about a driver card and what the reply carries must agree."""
    A, B = DriverCard('豫园', '福佑路168号'), DriverCard('外滩', '中山东一路')

    def test_two_cards_in_one_answer_leave_the_latest(self):
        usage = SimpleNamespace(prompt_tokens=0, completion_tokens=0, cache_hit_tokens=None, cache_miss_tokens=None)
        def calling(label):
            return SimpleNamespace(tool_calls=(call_of('make_show_card', dict(provider_id=label)),), text='', finish='tool_calls',
                                   usage=usage, assistant_message=lambda: dict(role='assistant', content=None))
        turns = iter((calling('a'), calling('b'),
                      SimpleNamespace(tool_calls=(), text='Show the card for the Bund.', finish='stop', usage=usage)))
        cards = {'a': self.A, 'b': self.B}
        ports = SimpleNamespace(model=SimpleNamespace(complete=lambda request: next(turns)),
                                tools=SimpleNamespace(call=lambda call, *a: ToolResult('ok', show=(cards[json.loads(call.arguments)['provider_id']],))))
        draft = loop.run_loop(SimpleNamespace(messages=(), system='', tools=()), SimpleNamespace(intent=intents.GENERAL),
                              ports, None, SimpleNamespace(city=None))
        self.assertEqual(draft.show, (self.B,))
        from cj_api.lio_harness.compose import compose
        self.assertEqual(compose(draft.text, show=draft.show).cards, (self.B,))

    def reply(self, drafts, *, shows=True, lead='', locale='en', problems=()):
        from datetime import date
        from cj_api.lio_harness import TurnRequest, handle_turn, turn
        from cj_api.lio_harness.testing import ports
        queue, verdicts = list(drafts), list(problems)
        def fake_loop(*args, **kwargs):
            return queue.pop(0) if len(queue) > 1 else queue[0]
        def fake_enforced(results):
            return verdicts.pop(0) if verdicts else ()
        request = TurnRequest('run', 'scope', 'message', 'what is a good souvenir from here', locale, date(2026, 12, 16))
        with patch.object(turn, 'run_loop', fake_loop), patch.object(turn, 'enforced', fake_enforced), \
                patch.object(turn, 'notice_lines', lambda *a: lead), \
                patch.object(turn, 'supplement_lines', lambda text, *a: text):
            return handle_turn(request, ports(['unused'] * 4, shows_cards=shows)).reply

    def draft(self, text, show=()):
        from cj_api.lio_harness.data import Draft
        return Draft(text, (), 1, 'stop', (), (), (), show)

    def test_the_card_goes_with_the_answer(self):
        reply = self.reply([self.draft('Show this to the driver.', (self.A,))])
        self.assertEqual((reply.text, reply.cards), ('Show this to the driver.', (self.A,)))

    def test_a_retry_keeps_the_card_the_first_attempt_made(self):
        from cj_api.lio_harness.data import Problem
        reply = self.reply([self.draft('first', (self.A,)), self.draft('Show this to the driver.')],
                           problems=[(Problem('again', 'write it again', 'retry'),)])
        self.assertEqual(reply.cards, (self.A,))

    def test_a_lead_takes_the_card_off_and_the_text_says_so(self):
        for locale in ('zh', 'en'):
            reply = self.reply([self.draft('Show this to the driver.', (self.A,))], lead='Reviewed line.', locale=locale)
            self.assertEqual(reply.cards, ())
            from cj_api.lio_harness.turn import NO_DRIVER_CARD
            self.assertTrue(reply.text.endswith(NO_DRIVER_CARD[locale]), reply.text)

    def test_a_host_that_draws_no_cards_says_so(self):
        reply = self.reply([self.draft('Show this to the driver.', (self.A,))], shows=False)
        self.assertEqual(reply.cards, ())
        self.assertIn('could not attach the driver card', reply.text)

    def test_without_a_made_card_nothing_is_appended(self):
        reply = self.reply([self.draft('Plain answer.')], shows=False)
        self.assertEqual((reply.text, reply.cards), ('Plain answer.', ()))

    def test_a_conservative_answer_carries_no_driver_card(self):
        from cj_api.lio_harness.data import Problem
        block = (Problem('again', 'write it again', 'block'),)
        reply = self.reply([self.draft('Show this to the driver.', (self.A,))], problems=[block] * 6)
        self.assertTrue(reply.conservative)
        self.assertFalse(any(getattr(card, 'kind', None) == 'driver' for card in reply.cards))


@patch.dict(os.environ, ON)
class LookupFact(unittest.TestCase):
    def found(self, arguments, locale='en'):
        """The real registered read, without the worker around it."""
        from cj_api.real_services import RealTools
        _, raw = canonical_tool('lookup_fact', json.dumps(dict(arguments, locale=locale)))
        tool = object.__new__(RealTools)
        tool.services = SimpleNamespace(require_scope=lambda scope: None)
        tool._require_national = lambda scope: None
        tool.tool_evidence = None
        prepared = tool._lookup_fact_input((raw, 'ref'))
        out = prepared.bind_operation(SimpleNamespace(binding=SimpleNamespace(scope='s')), lambda: True)()
        return json.loads(''.join(out))

    def test_a_topic_with_cards_returns_them_with_sources(self):
        data = self.found(dict(topic='entry.arrival_card'))
        self.assertTrue(data['ok'])
        self.assertTrue(data['sources'])

    def test_a_place_without_a_reviewed_rule_is_not_found(self):
        data = self.found(dict(topic='attraction.booking', city='Beijing', place_name='A place nobody reviewed'))
        self.assertEqual((data['ok'], data['content']['status']), (True, 'not_found'))

    def test_a_passport_outside_the_list_is_not_covered(self):
        data = self.found(dict(topic='entry.visa_free', passport_country='Atlantis'))
        self.assertTrue(data['content'].get('status') == 'not_covered' or not data['ok'], data)

    def test_a_passport_outside_the_list_is_exactly_not_covered(self):
        data = self.found(dict(topic='entry.visa_free', passport_country='Atlantis'))
        self.assertEqual((data['ok'], data['content'].get('status')), (True, 'not_covered'))

    def test_unknown_topic_and_each_missing_detail_are_not_ok(self):
        for arguments in (dict(topic='nope'), dict(topic='attraction.booking'), dict(topic='attraction.booking', city='Beijing')):
            data = self.found(arguments)
            self.assertFalse(data['ok'], arguments)
            self.assertIn('error', data['content'])

    def test_request_is_canonical_and_strict(self):
        for value in (dict(topic='x'), dict(topic='x', locale='fr'), dict(topic='', locale='en'), dict(topic='x', locale='en', sql='1')):
            with self.assertRaises(ProviderUnknown):
                canonical_tool('lookup_fact', json.dumps(value))

    def test_runs_on_its_registered_operation_once(self):
        body = dict(ok=True, content=dict(cards=[dict(key='k', text='t')]), sources=[['k:0', 'NIA (checked 2026-12-10)', 'https://www.nia.gov.cn/x']])
        worker = Worker(body)
        result = runner.call('lookup_fact', dict(topic='entry.arrival_card'), context(worker))
        self.assertTrue(result.ok)
        self.assertEqual([asked[1] for asked in worker.asked], ['tool.lookup_fact'])
        self.assertEqual([source.url for source in result.sources], ['https://www.nia.gov.cn/x'])
        self.assertNotIn('next_step', json.loads(result.content))

    def test_no_card_tells_the_model_not_to_answer_from_memory(self):
        for status in ('not_found', 'not_covered'):
            worker = Worker(dict(ok=True, content=dict(status=status, text='none'), sources=[]))
            result = runner.call('lookup_fact', dict(topic='attraction.booking'), context(worker))
            self.assertEqual(json.loads(result.content)['next_step'], tools.FACT_NO_CARD)

    def test_a_refused_lookup_is_a_failed_call_with_what_to_do(self):
        worker = Worker(dict(ok=False, content=dict(error='This topic needs "city": the city the place is in.'), sources=[]))
        result = runner.call('lookup_fact', dict(topic='attraction.booking'), context(worker))
        self.assertFalse(result.ok)
        self.assertIn('needs "city"', result.content)
        self.assertIn('lookup_fact(', result.content)


@patch.dict(os.environ, {**ON, switch.CURRENCY: '1'})
class FourSituations(unittest.TestCase):
    """Box 3: whichever tool, the model reads something it can act on, and nothing is invented."""
    CITY = SimpleNamespace(name='上海市', adcode='310000', province='上海市', city='上海市', level='province', timezone='Asia/Shanghai')

    def test_no_confirmed_city(self):
        for name in tools.CITY_TOOLS:
            worker = Worker()
            result = runner.call(name, tools.EXAMPLES[name], context(worker))
            self.assertEqual((result.ok, result.content, worker.asked), (False, tools.needs_city(name), []))
            self.assertIn('ask the traveler which city', result.content)

    def test_a_required_argument_left_out(self):
        for name in ALL:
            result = tools.parse(call_of(name, {}))
            self.assertIsInstance(result, ToolResult, name)
            self.assertFalse(result.ok)
            self.assertIn('missing', result.content)
            self.assertIn(tools.example(name), result.content)

    def test_upstream_failure(self):
        dated = dict(start_date='2026-12-10', end_date='2026-12-11')
        cases = [('fact', dated), ('visitor_fact', dict(topic='payment')), ('lookup_fact', dict(topic='entry.arrival_card')),
                 ('convert_currency', tools.EXAMPLES['convert_currency'])]
        for name, arguments in cases:
            for error in (ProviderFailed('down'), ProviderUnknown('unknown')):
                result = runner.call(name, arguments, context(Worker(error=error)))
                self.assertEqual((result.ok, result.content, result.sources), (False, tools.upstream_failed(name), ()), name)
        for name in tools.CITY_TOOLS:
            with patch.object(runner, '_canonical', return_value=('place' if name != 'weather' else 'weather', b'{}')):
                result = runner.call(name, tools.EXAMPLES[name], context(Worker(error=ProviderFailed('down')), city=self.CITY))
            self.assertEqual((result.ok, result.content), (False, tools.upstream_failed(name)), name)

    def test_no_results(self):
        for name in tools.NAMES + tools.OPTIONAL_NAMES:
            registration = {'weather': 'weather', 'fact': 'fact', 'visitor_fact': 'visitor_fact',
                            'convert_currency': 'currency.1'}.get(name, 'place')
            data = {'place': dict(outcome='no_results'), 'weather': dict(forecasts=[]), 'fact': dict(excerpts=[]),
                    'visitor_fact': dict(entries=[]), 'currency.1': dict(status='unsupported_currency')}[registration]
            said = runner._next_step(name, registration, data)
            self.assertEqual(said, tools.no_results(name), name)
            self.assertTrue(said.startswith('Nothing matched this call of ' + name), name)
        said = runner._next_step('lookup_fact', 'lookup_fact', dict(content=dict(status='not_found')))
        self.assertIn('do not state the rule from memory', said)


if __name__ == '__main__':
    unittest.main()
