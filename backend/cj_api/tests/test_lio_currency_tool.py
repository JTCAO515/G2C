"""#2735 F3-c and #2905: the new chain's convert_currency tool (ECB reference rates, `tool.currency.1`, no cost, off by
default) and a place request the transport refused before any connection (a definite failure, not an unknown outcome).

Offline: the supplier read is a fake, no key, no network, no model.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider, ProviderFailed, ProviderUnknown
from cj_api import currency_tools, lio_harness_host as host
from cj_api.lio_city import CityReference
from cj_api.lio_harness import intents, switch, tools
from cj_api.lio_harness.data import ToolCall
from cj_api.lio_harness_tools import ToolContext
from cj_api.local_app import ISSUER, scope_for
from cj_api.plugin_tools import PluginError
from cj_api.real_services import RealServices, RealTools, canonical_tool
from cj_fact.policy import FactFailure
from cj_usage.authorization_budget import LIMITS, AuthorizationBudget, authorization_usage, canonical
from cj_usage.metered_exit import BudgetUnknown, GuardedWireWrite

from test_lio_harness_host import SHANGHAI, SUBJECT, Worker, call, run
from test_m4_real_services import KEY, NOW

ECB = (b"<?xml version='1.0' encoding='UTF-8'?><gesmes:Envelope xmlns:gesmes='http://www.gesmes.org/xml/2002-08-01' "
       b"xmlns='http://www.ecb.int/vocabulary/2002-08-01/eurofxref'><gesmes:subject>Reference rates</gesmes:subject>"
       b"<Cube><Cube time='2026-12-12'><Cube currency='USD' rate='1.0500'/><Cube currency='CNY' rate='7.5600'/>"
       b"<Cube currency='JPY' rate='160.00'/></Cube></Cube></gesmes:Envelope>")
SNAPSHOT = dict(version='CURRENCY.1', source='ECB', base='EUR', date='2026-12-12',
                rates={'EUR': '1', 'USD': '1.0500', 'CNY': '7.5600', 'JPY': '160.00'})
ASK = dict(amount='100', from_currency='USD', to_currency='CNY')
ON = {switch.CURRENCY: '1'}


@contextmanager
def switched(value):
    with patch.dict(os.environ, {switch.CURRENCY: value} if value is not None else {}):
        if value is None:
            os.environ.pop(switch.CURRENCY, None)
        yield


class Definitions(unittest.TestCase):
    def test_the_tool_is_outside_the_fixed_list_and_the_switch_is_off_unless_exactly_one(self):
        self.assertNotIn(tools.CURRENCY, tools.NAMES)
        self.assertNotIn(tools.CURRENCY, [name for names in tools.GROUPS.values() for name in names])
        self.assertEqual(tools.OPTIONAL_NAMES, (tools.CURRENCY,))
        for value in (None, '0', 'on', 'true', ' 1', ''):
            with self.subTest(value=value), switched(value):
                self.assertEqual(host.WorkerTools(None, None, False).definitions(), tools.TOOLS)
        with switched('1'):
            self.assertEqual(host.WorkerTools(None, None, False).definitions(), tools.TOOLS + tools.OPTIONAL_TOOLS)

    def test_the_general_intent_may_use_it_and_no_other_row_changes(self):
        expected_with_currency = {'city_transport', 'payment', 'food', 'general'}
        for intent in intents.INTENTS:
            if intent.key in expected_with_currency:
                self.assertIn(tools.CURRENCY, intent.tools, intent.key)
            else:
                self.assertNotIn(tools.CURRENCY, intent.tools, intent.key)
        for trip_intent in intents.HARNESS_TRIP_INTENTS:
            self.assertIn(tools.CURRENCY, trip_intent.tools, trip_intent.key)

    def test_arguments_are_checked_and_the_example_is_itself_a_correct_call(self):
        parsed = tools.parse(ToolCall('c', tools.CURRENCY, json.dumps(tools.EXAMPLES[tools.CURRENCY])))
        self.assertEqual(parsed, tools.EXAMPLES[tools.CURRENCY])
        for problem, arguments in (
                ('amount must look like', dict(ASK, amount='1,000')), ('amount must look like', dict(ASK, amount='-5')),
                ('amount must look like', dict(ASK, amount='$100')), ('amount must look like', dict(ASK, amount='1.1234567')),
                ('amount must look like', dict(ASK, amount='')), ('amount must be greater than zero', dict(ASK, amount='0.00')),
                ('from_currency must look like', dict(ASK, from_currency='usd')),
                ('to_currency must look like', dict(ASK, to_currency='RMB1')),
                ('same currency', dict(ASK, to_currency='USD')), ('is missing', dict(amount='1', from_currency='USD')),
                ('not part of this tool', dict(ASK, city='310000')), ('must be a string', dict(ASK, amount=100))):
            with self.subTest(arguments=arguments):
                result = tools.parse(ToolCall('c', tools.CURRENCY, json.dumps(arguments)))
                self.assertFalse(result.ok)
                self.assertIn(problem, result.content)
                self.assertIn('convert_currency({"amount": "100"', result.content)

    def test_off_the_unknown_tool_answer_never_names_the_optional_tool(self):
        from types import SimpleNamespace
        from cj_api.lio_harness import loop
        route, state = SimpleNamespace(intent=intents.GENERAL), SimpleNamespace(city=None)
        for name in ('bogus', tools.CURRENCY):
            with switched(None):
                text = loop.gated(ToolCall('c', name, '{}'), route, state)
                self.assertEqual(text, loop.NO_SUCH_TOOL.format(name=name, tools=', '.join(tools.NAMES)))
                self.assertNotIn(tools.CURRENCY, text.split('tools for this question are:')[1])
        with switched('1'):
            self.assertIsNone(loop.gated(ToolCall('c', tools.CURRENCY, '{}'), route, state))
            self.assertIn(tools.CURRENCY, loop.gated(ToolCall('c', 'bogus', '{}'), route, state))

    def test_the_tool_does_not_need_a_city(self):
        self.assertNotIn(tools.CURRENCY, tools.CITY_TOOLS)

    def test_the_unsupported_hint_says_not_to_guess_a_rate(self):
        text = tools.no_results(tools.CURRENCY)
        self.assertIn('do not estimate a rate', text)
        self.assertIn('Do not repeat the same call', text)


class Conversion(unittest.TestCase):
    def test_decimal_arithmetic_and_rounding(self):
        query = currency_tools.conversion_query(ASK)
        got = currency_tools.convert(SNAPSHOT, query, retrieved_at='2026-12-15T00:00:00+00:00')
        self.assertEqual((got['status'], got['converted'], got['rate'], got['rate_date']),
                         ('ok', '720.00', '7.20000000', '2026-12-12'))
        got = currency_tools.convert(SNAPSHOT, currency_tools.conversion_query(dict(amount='1000', from_currency='JPY',
                                                                                    to_currency='CNY')), retrieved_at='x')
        self.assertEqual((got['converted'], got['rate']), ('47.25', '0.04725000'))
        got = currency_tools.convert(SNAPSHOT, currency_tools.conversion_query(dict(amount='0.01', from_currency='JPY',
                                                                                    to_currency='EUR')), retrieved_at='x')
        self.assertEqual(got['converted'], '0.00')
        self.assertIn('not live', got['note'])

    def test_a_code_the_ecb_does_not_publish_is_a_status_not_a_guess(self):
        got = currency_tools.convert(SNAPSHOT, currency_tools.conversion_query(dict(ASK, to_currency='ZZZ')), retrieved_at='x')
        self.assertEqual(got, dict(status='unsupported_currency', source=currency_tools.SOURCE_NAME, rate_date='2026-12-12'))

    def test_the_strict_form_refuses_what_the_tool_definition_refuses(self):
        for bad in (dict(ASK, amount='0'), dict(ASK, amount='1e3'), dict(ASK, amount='1.'), dict(ASK, to_currency='USD'),
                    dict(ASK, extra=1), dict(amount='1', from_currency='USD'), ['USD'], dict(ASK, amount=1)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                currency_tools.conversion_query(bad)

    def test_the_window_is_the_one_the_plugin_uses(self):
        berlin = currency_tools.ECB_ZONE
        self.assertEqual(currency_tools.rate_window(datetime(2026, 12, 15, 16, 59, tzinfo=berlin)), '2026-12-14')
        self.assertEqual(currency_tools.rate_window(datetime(2026, 12, 15, 17, 0, tzinfo=berlin)), '2026-12-15')


class ThroughTheHarness(unittest.TestCase):
    QUESTION = 'How much is 100 US dollars in yuan?'

    def ask(self, table, *, enabled='1', arguments=ASK):
        worker = Worker([[call(tools.CURRENCY, arguments)], 'About 720 yuan.'], city=SHANGHAI, tools_table=table)
        with switched(enabled):
            outcome = run(self.QUESTION, worker)
        return worker, outcome

    def test_an_answer_with_the_rate_date_as_the_source(self):
        data = currency_tools.convert(SNAPSHOT, currency_tools.conversion_query(ASK), retrieved_at='2026-12-15T00:00:00+00:00')
        worker, outcome = self.ask({'tool.currency.1': data})
        self.assertEqual([op for _, op, _ in worker.operations], ['model.tool_turn', 'tool.currency.1', 'model.tool_turn'])
        _, _, argument = worker.operations[1]
        self.assertEqual(json.loads(argument[0]), dict(ASK, version=currency_tools.CONVERSION))
        self.assertEqual(len(argument), 2)   # no city goes with it
        message = worker.operations[2][2].messages[-1]
        body = json.loads(message['content'])
        self.assertEqual(body['results'][0]['name'], tools.CURRENCY)
        self.assertEqual(body['results'][0]['result']['converted'], '720.00')
        self.assertNotIn('next_step', body)
        self.assertTrue(any('"activity":"checking_travel_information"' in value for _, value in worker.events))

    def test_an_unsupported_code_tells_the_model_what_to_do(self):
        data = currency_tools.convert(SNAPSHOT, currency_tools.conversion_query(dict(ASK, to_currency='ZZZ')), retrieved_at='x')
        worker, _ = self.ask({'tool.currency.1': data}, arguments=dict(ASK, to_currency='ZZZ'))
        body = json.loads(worker.operations[2][2].messages[-1]['content'])
        self.assertIn('do not estimate a rate', body['next_step'])
        self.assertEqual(body['results'][0]['result']['status'], 'unsupported_currency')

    def test_supplier_trouble_is_the_do_not_retry_message(self):
        worker, _ = self.ask({'tool.currency.1': ProviderUnknown('synthetic')})
        content = worker.operations[2][2].messages[-1]['content']
        self.assertIn('Do not send the same call again', content)

    def test_off_nothing_is_sent_and_the_model_is_told_to_answer_without_it(self):
        for value in (None, '0'):
            with self.subTest(value=value):
                worker, _ = self.ask({}, enabled=value)
                self.assertEqual([op for _, op, _ in worker.operations], ['model.tool_turn', 'model.tool_turn'])
                self.assertIn('There is no tool called "convert_currency"', worker.operations[1][2].messages[-1]['content'])
                from cj_api import lio_harness_tools
                with switched(value):   # the host refuses it too, should a call ever get past the loop
                    refused = lio_harness_tools.call(tools.CURRENCY, ASK, ToolContext(SimpleNamespace(), city=None))
                self.assertFalse(refused.ok)
                self.assertIn('is not available right now', refused.content)

    def test_a_bad_call_never_reaches_the_exit(self):
        worker, _ = self.ask({}, arguments=dict(ASK, amount='1,000'))
        self.assertEqual([op for _, op, _ in worker.operations], ['model.tool_turn', 'model.tool_turn'])
        self.assertIn('amount must look like', worker.operations[1][2].messages[-1]['content'])

    def test_the_run_context_query_is_none_while_off(self):
        ctx = ToolContext(SimpleNamespace(), city=None)
        from cj_api import lio_harness_tools
        with switched(None):
            self.assertIsNone(lio_harness_tools.query(tools.CURRENCY, ASK, ctx))
        with switched('1'):
            registration, sent = lio_harness_tools.query(tools.CURRENCY, ASK, ctx)
            # As for every tool, the same lookup written in another order is the same value.
            self.assertEqual(lio_harness_tools.query(tools.CURRENCY, dict(reversed(list(ASK.items()))), ctx),
                             (registration, sent))
        self.assertEqual(registration, 'currency.1')
        self.assertIn('USD', sent)


class Exit(unittest.TestCase):
    """The registered operation itself, on a real ledger and a fake supplier read."""

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.budget = AuthorizationBudget(Path(self.temp.name), clock=lambda: NOW)
        provider = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, KEY), self.budget)
        subjects = frozenset({SUBJECT})
        self.registry = RealTools(RealServices(provider, KEY, subjects, subjects, subjects)).registrations
        self.reads = []
        self.scope = scope_for(ISSUER, SUBJECT)

    def fake(self, xml=ECB, error=None):
        reads = self.reads

        async def read(*, guard, send_under_fence=None, after_send=None):
            def send():
                assert guard() is True
                reads.append('sent')
            await send_under_fence(send)
            if error is not None:
                raise error
            return xml
        return patch('cj_api.real_services.ecb_reference', read)

    def run_exit(self, ref, *, arguments=ASK, scope=None, guard=lambda: True):
        name, raw = canonical_tool(tools.CURRENCY, json.dumps(arguments))
        self.assertEqual(name, 'currency.1')
        prepared = self.registry['tool.currency.1'].prepare_input((raw, ref))
        operation = SimpleNamespace(binding=SimpleNamespace(scope=scope or self.scope),
                                    command=SimpleNamespace(attempt_id=ref), operation_key='tool.0.0', registration_id='tool.currency.1')
        pieces = []
        for part in prepared.bind_operation(operation, guard)():
            if isinstance(part, GuardedWireWrite):
                part.write()
            else:
                pieces.append(part)
        return json.loads(''.join(pieces))

    def test_one_supplier_read_per_window_and_every_call_is_a_free_original_receipt(self):
        with self.fake():
            first = self.run_exit('op-1')
            second = self.run_exit('op-2', arguments=dict(amount='5', from_currency='CNY', to_currency='JPY'))
        self.assertEqual(self.reads, ['sent'])
        self.assertEqual([r['receipt']['supplier_read'] for r in self.budget.inspect()], [True, False])
        self.assertEqual((first['status'], first['converted'], first['rate_date']), ('ok', '720.00', '2026-12-12'))
        self.assertEqual(second['converted'], '105.82')
        rows = self.budget.inspect()
        self.assertEqual([(r['kind'], r['state']) for r in rows], [('currency', 'RECEIVED')] * 2)
        receipt = rows[0]['receipt']
        self.assertEqual((receipt['endpoint'], receipt['actual_cost_cny'], receipt['result_status']),
                         ('https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml', '0', 'ok'))
        self.assertNotIn(KEY, json.dumps(rows))
        with AuthorizationBudget(Path(self.temp.name), clock=lambda: NOW).connect() as db:
            counts, estimates, holds = authorization_usage(db)
        self.assertEqual((counts['currency'], estimates['currency'], holds['currency']), (2, 0, 0))
        self.assertEqual(LIMITS['currency'][1], 0)

    def test_an_unsupported_code_is_a_receipt_with_that_status(self):
        with self.fake():
            got = self.run_exit('op-1', arguments=dict(ASK, to_currency='ZZZ'))
        self.assertEqual(got['status'], 'unsupported_currency')
        self.assertEqual(self.budget.inspect()[0]['receipt']['result_status'], 'unsupported_currency')

    def test_a_failed_read_is_unknown_and_the_intent_stays(self):
        for error in (FactFailure('ecb_transport_unknown'), TimeoutError(), OSError()):
            with self.subTest(error=type(error).__name__), self.fake(error=error):
                with self.assertRaises(BudgetUnknown):
                    self.run_exit('op-' + type(error).__name__)
        self.assertEqual({r['state'] for r in self.budget.inspect()}, {'INTENT'})

    def test_an_unreadable_document_is_unknown_and_is_not_kept_for_the_window(self):
        with self.fake(xml=b'<not-ecb/>'):
            with self.assertRaises(BudgetUnknown):
                self.run_exit('op-bad')
        with self.fake():
            self.assertEqual(self.run_exit('op-good')['status'], 'ok')
        self.assertEqual(self.reads, ['sent', 'sent'])

    def test_a_scope_that_is_not_invited_or_a_lost_guard_sends_nothing(self):
        with self.fake():
            with self.assertRaises(BudgetUnknown):
                self.run_exit('op-foreign', scope=scope_for(ISSUER, 'm4-synthetic-foreign'))
            with self.assertRaises(BudgetUnknown):
                self.run_exit('op-guard', guard=lambda: False)
        self.assertEqual(self.reads, [])

    def test_the_arguments_are_checked_again_at_the_exit(self):
        for bad in (dict(ASK, amount='0'), dict(ASK, to_currency='USD'), dict(ASK, extra='x')):
            with self.subTest(bad=bad), self.assertRaises(ProviderUnknown):
                canonical_tool(tools.CURRENCY, json.dumps(bad))
        with self.assertRaises(ProviderUnknown):
            self.registry['tool.currency.1'].prepare_input((canonical(dict(ASK, amount='0')).decode(), 'op-1'))
        with self.assertRaises(ProviderUnknown):   # not the canonical text of a valid query
            self.registry['tool.currency.1'].prepare_input((json.dumps(dict(ASK, version=currency_tools.CONVERSION)), 'op-1'))


class PlaceRejectedBeforeSend(unittest.TestCase):
    """#2905: the transport refused the request before any connection; nothing was sent, so nothing is unknown."""

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        budget = AuthorizationBudget(Path(self.temp.name), clock=lambda: NOW)
        provider = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, KEY), budget)
        subjects = frozenset({SUBJECT})
        self.registry = RealTools(RealServices(provider, KEY, subjects, subjects, subjects)).registrations
        self.budget = budget
        self.city = CityReference('310000', '上海市', '上海市', '上海市', 'city', 'Asia/Shanghai')

    def run_place(self, state, reason):
        async def reply(config, request, credentials, *, before_send, send_under_fence, **options):
            return SimpleNamespace(state=state, reason=reason, response=None)
        name, raw = canonical_tool('place_search', json.dumps(dict(keyword='park', city='x', page=1, page_size=2)), city=self.city)
        prepared = self.registry['tool.place'].prepare_input((raw, 'op-1', self.city))
        operation = SimpleNamespace(binding=SimpleNamespace(scope=scope_for(ISSUER, SUBJECT)),
                                    command=SimpleNamespace(attempt_id='op-1'), operation_key='tool.0.0', registration_id='tool.place')
        with patch('cj_api.real_services.fetch_candidate', reply):
            for part in prepared.bind_operation(operation, lambda: True)():
                if isinstance(part, GuardedWireWrite):
                    part.write()

    def test_rejected_is_a_definite_failure_with_the_reason_logged(self):
        for reason in ('credentials_expired', 'request_binding_invalid', 'request_deadline_expired',
                       'transport_configuration_invalid', 'original_source_guard_required'):
            with self.subTest(reason=reason):
                self.budget = AuthorizationBudget(Path(self.temp.name) / reason, clock=lambda: NOW)
                provider = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, KEY), self.budget)
                subjects = frozenset({SUBJECT})
                self.registry = RealTools(RealServices(provider, KEY, subjects, subjects, subjects)).registrations
                with self.assertLogs('cj_usage.audit', level='WARNING') as logs, self.assertRaises(ProviderFailed):
                    self.run_place('rejected', reason)
                self.assertEqual(logs.output, ['WARNING:cj_usage.audit:M4_PLACE_REQUEST_REJECTED reason=%s kind=place' % reason])
                self.assertNotIn(KEY, '\n'.join(logs.output))
                self.assertEqual([(r['kind'], r['state']) for r in self.budget.inspect()], [('place', 'INTENT')])

    def test_a_sent_request_without_a_complete_answer_is_still_unknown(self):
        with self.assertRaises(BudgetUnknown):
            self.run_place('unknown', 'transport_unknown')

    def test_the_new_chain_tells_the_model_not_to_retry_and_the_run_goes_on(self):
        worker = Worker([[call('place_search', tools.EXAMPLES['place_search'])], 'I could not look that up.'], city=SHANGHAI,
                        tools_table={'tool.place': ProviderFailed('original live PLACE request rejected before send')})
        run('Find restaurants in Shanghai.', worker)
        content = worker.operations[2][2].messages[-1]['content']
        self.assertIn('Do not send the same call again', content)
        self.assertEqual(worker.operations[-1][1], 'model.tool_turn')


class CurrencyDisambiguationAndBindingTests(unittest.TestCase):
    """P0-FIX-4 (#A05 UX-01): convert_currency binding on payment/food/city_transport & ¥/$ disambiguation."""

    def test_convert_currency_runs_on_payment_food_and_city_transport_when_enabled(self):
        cases = (
            ('payment', 'ja', '上海でディナーの予算は¥5000なのですが、アリペイに日本のクレジットカードを紐づけて払うと3%の手数料がかかりますか？',
             dict(amount='5000', from_currency='JPY', to_currency='CNY'), '236.25'),
            ('food', 'en', 'Where can I eat dinner in Shanghai for around $30?',
             dict(amount='30', from_currency='USD', to_currency='CNY'), '216.00'),
            ('city_transport', 'en', 'How much is a taxi from Pudong Airport to People Square in USD if the fare is 180 yuan?',
             dict(amount='180', from_currency='CNY', to_currency='USD'), '25.00'),
        )
        for expected_intent, locale, text, args, expected_converted in cases:
            with self.subTest(intent=expected_intent):
                data = currency_tools.convert(
                    SNAPSHOT, currency_tools.conversion_query(args), retrieved_at='2026-12-28T00:00:00+00:00'
                )
                self.assertEqual(data['converted'], expected_converted)
                worker = Worker([[call(tools.CURRENCY, args)], f'Converted amount: {expected_converted}.'],
                                city=SHANGHAI, tools_table={'tool.currency.1': data})
                with switched('1'):
                    outcome = run(text, worker, locale=locale)
                self.assertEqual([op for _, op, _ in worker.operations], ['model.tool_turn', 'tool.currency.1', 'model.tool_turn'])
                body = json.loads(worker.operations[2][2].messages[-1]['content'])
                self.assertEqual(body['results'][0]['name'], tools.CURRENCY)
                self.assertEqual(body['results'][0]['result']['converted'], expected_converted)

    def test_yen_and_dollar_context_disambiguation_rules(self):
        # 1. Japanese ¥5000 (Alipay fee threshold devil case #01) -> likely JPY, NOT CNY
        ja_mentions = currency_tools.disambiguate_currency_mentions(
            '上海でディナーの予算は¥5000くらいなのですが、アリペイで3%の手数料がかかりますか？',
            locale='ja',
        )
        self.assertEqual(len(ja_mentions), 1)
        self.assertEqual((ja_mentions[0].symbol, ja_mentions[0].amount, ja_mentions[0].inferred_currency, ja_mentions[0].confidence),
                         ('¥', '5000', 'JPY', 'likely'))
        ja_note = currency_tools.currency_disambiguation_note(
            '上海でディナーの予算は¥5000くらいなのですが、アリペイで3%の手数料がかかりますか？',
            locale='ja',
        )
        self.assertIsNotNone(ja_note)
        self.assertIn('JPY', ja_note)
        self.assertIn('NOT Chinese yuan (CNY)', ja_note)
        # Closed-vocabulary security invariant (§2.5): never echoes traveler words or raw numbers!
        self.assertNotIn('5000', ja_note)
        self.assertNotIn('ディナー', ja_note)

        # 2. Chinese ¥500 -> likely CNY; English bare ¥5000 -> ambiguous (CNY vs JPY)
        zh_mentions = currency_tools.disambiguate_currency_mentions('这顿饭大约¥500', locale='zh')
        self.assertEqual((zh_mentions[0].inferred_currency, zh_mentions[0].confidence), ('CNY', 'likely'))
        en_yen = currency_tools.disambiguate_currency_mentions('My dinner budget is ¥5000.', locale='en')
        self.assertEqual((en_yen[0].inferred_currency, en_yen[0].confidence, en_yen[0].candidates),
                         (None, 'ambiguous', ('CNY', 'JPY')))

        # 3. Explicit JPY/CNY markers
        self.assertEqual(currency_tools.disambiguate_currency_mentions('JP¥5000', locale='en')[0].inferred_currency, 'JPY')
        self.assertEqual(currency_tools.disambiguate_currency_mentions('CN¥500', locale='ja')[0].inferred_currency, 'CNY')
        self.assertEqual(currency_tools.disambiguate_currency_mentions('¥5000円', locale='en')[0].inferred_currency, 'JPY')

        # 4. Bare $65 -> ambiguous across USD/AUD/CAD/SGD/HKD (devil case #02 turn 1)
        bare_usd = currency_tools.disambiguate_currency_mentions(
            'Should I stay near Wangfujing or Sanlitun? My budget is around $65 a night.', locale='en'
        )
        self.assertEqual((bare_usd[0].symbol, bare_usd[0].confidence, bare_usd[0].candidates),
                         ('$', 'ambiguous', ('USD', 'AUD', 'CAD', 'SGD', 'HKD')))
        bare_note = currency_tools.currency_disambiguation_note(
            'Should I stay near Wangfujing or Sanlitun? My budget is around $65 a night.', locale='en'
        )
        self.assertIsNotNone(bare_note)
        for code in ('USD', 'AUD', 'CAD', 'SGD', 'HKD'):
            self.assertIn(code, bare_note)
        self.assertNotIn('65', bare_note)
        self.assertNotIn('Wangfujing', bare_note)

        # 5. Turn-2 correction "$65 AUD, not USD" -> explicit AUD (ignores negated "not USD")
        aud_fix = currency_tools.disambiguate_currency_mentions(
            'Sorry, I meant $65 AUD, not USD—does that change which area makes more sense?', locale='en'
        )
        self.assertEqual((aud_fix[0].inferred_currency, aud_fix[0].confidence), ('AUD', 'explicit'))

        # 6. Prefix variants & follow-up currency-only correction
        for sample, exp_code in (('A$65', 'AUD'), ('C$80', 'CAD'), ('S$90', 'SGD'), ('HK$500', 'HKD'), ('US$100', 'USD')):
            with self.subTest(sample=sample):
                got = currency_tools.disambiguate_currency_mentions(f'Budget is {sample}.', locale='en')
                self.assertEqual((got[0].inferred_currency, got[0].confidence), (exp_code, 'explicit'))

        followup_cad = currency_tools.disambiguate_currency_mentions(
            'Sorry, I meant CAD, not USD.',
            locale='en',
            history=('My budget is around $65 a night.',),
        )
        self.assertEqual((followup_cad[0].inferred_currency, followup_cad[0].confidence), ('CAD', 'explicit'))

        # 7. R1 P1-2 regressions:
        #    (a) Word-attached '$' / '¥' MUST NOT steal trailing letter as currency prefix (costs$65 != SGD, extra$65 != AUD, basic$65 != CAD)
        for glued in ('It costs$65 per night.', 'Pay extra$65 for breakfast.', 'The basic$65 room works.'):
            with self.subTest(glued=glued):
                got = currency_tools.disambiguate_currency_mentions(glued, locale='en')
                self.assertEqual(len(got), 1, got)
                self.assertEqual((got[0].symbol, got[0].amount, got[0].confidence, got[0].reason),
                                 ('$', '65', 'ambiguous', 'bare_dollar_ambiguous'))
        glued_yen = currency_tools.disambiguate_currency_mentions('It cost¥500 in Tokyo.', locale='en')
        self.assertEqual((glued_yen[0].symbol, glued_yen[0].inferred_currency, glued_yen[0].confidence), ('¥', 'JPY', 'likely'))

        #    (b) CJK suffixes immediately after ¥ without word boundary (e.g. "¥5000人民元ですか？", "¥5000元够吗") -> explicit CNY
        for cny_cjk in ('¥5000人民元ですか？', '¥5000元够吗', '¥500人民币'):
            with self.subTest(cny_cjk=cny_cjk):
                got = currency_tools.disambiguate_currency_mentions(cny_cjk, locale='ja')
                self.assertEqual((got[0].inferred_currency, got[0].confidence), ('CNY', 'explicit'))
        jpy_cjk = currency_tools.disambiguate_currency_mentions('¥5000日本円ですか？', locale='zh')
        self.assertEqual((jpy_cjk[0].inferred_currency, jpy_cjk[0].confidence), ('JPY', 'explicit'))

        #    (c) History-inferred dollar currency (Sydney -> likely AUD) preserved in currency_disambiguation_note()
        sydney_hist = ('I am flying from Sydney to Beijing next week.',)
        sydney_mentions = currency_tools.disambiguate_currency_mentions('My budget is around $65 a night.', locale='en', history=sydney_hist)
        self.assertEqual((sydney_mentions[0].inferred_currency, sydney_mentions[0].confidence), ('AUD', 'likely'))
        sydney_note = currency_tools.currency_disambiguation_note('My budget is around $65 a night.', locale='en', history=sydney_hist)
        self.assertIsNotNone(sydney_note)
        self.assertIn('likely means AUD', sydney_note)
        self.assertNotIn('Sydney', sydney_note)
        self.assertNotIn('65', sydney_note)

        # 8. Non-currency messages return None (zero context perturbation)
        self.assertIsNone(currency_tools.currency_disambiguation_note('How do I get to the Bund?', locale='en'))

    def test_sourced_check_catches_unsourced_foreign_currency_amounts(self):
        from datetime import date
        from cj_api.lio_harness import checks
        from cj_api.lio_harness.data import Draft, TurnRequest, TurnState
        from cj_api.lio_harness.router import Route

        req = TurnRequest('r', 'acct', 'm', 'Recommend a hotel in Beijing.', 'en', date(2026, 12, 28))
        state = TurnState()
        route = Route(intents.BY_KEY['general'])
        for unsourced_draft in (
            'Rooms start at $250 per night.',
            'Expect to pay 65 AUD per night.',
            'Dinner costs 5,000 JPY.',
            'It is about €90.',
            'Admission is £50 or 50 British pounds.',
            'Tickets are 50000 KRW or 50000 South Korean won.',
        ):
            with self.subTest(draft=unsourced_draft):
                problems = checks.sourced(Draft(unsourced_draft), req, state, route, ())
                self.assertTrue(any(p.code == 'unsourced_fact' for p in problems), problems)

        # R1 P1-3: non-currency weight 'pounds' and verb 'won' MUST NOT be flagged as money
        for non_money_draft in (
            'The carry-on luggage limit is 20 pounds.',
            'China won 51 gold medals at the Games.',
        ):
            with self.subTest(non_money=non_money_draft):
                self.assertEqual(checks.sourced(Draft(non_money_draft), req, state, route, ()), ())

        # Sourced amount from traveler message passes cleanly
        req_with_amt = TurnRequest('r', 'acct', 'm', 'My budget is $65 AUD per night.', 'en', date(2026, 12, 28))
        self.assertEqual(checks.sourced(Draft('With a 65 AUD budget, consider outer subway hubs.'), req_with_amt, state, route, ()), ())


if __name__ == '__main__':
    unittest.main()
