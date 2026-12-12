"""#2736: the registered sourced check, with synthetic answers and the six tool fixtures of #2864."""
import json
import unittest

from cj_api.lio_harness import TurnState, handle_turn, intents, tools, verify
from cj_api.lio_harness.data import City, Draft, FactCard, FileEntry, HistoryTurn, Source, ToolResult, TravelerFile
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import ports
from test_lio_fact_evidence import TOOLS
from test_lio_harness import ask, call

# (tool, answer, should report). Deliberately paired contrasts, not a sample of live traffic.
CASES = (
    ('place_search', '早上八点半开门。', False),
    ('place_search', '早上十点半开门。', True),
    ('place_detail', '门票六十元。', False),
    ('place_detail', '门票八十元。', True),
    ('place_detail', 'Call 010-8500 7421.', False),
    ('place_detail', 'Call 010-1234 5678.', True),
    ('place_detail', 'See https://www.dpm.org.cn for tickets.', False),
    ('place_detail', 'See https://other.example/buy?id=3 for tickets.', True),
    ('place_route', 'The taxi costs 32 yuan.', False),
    ('place_route', 'The taxi costs 1500 yuan.', True),  # duration in seconds
    ('weather', '建议早上8点出发。', False),
    ('weather', '门票3元。', True),  # temperature
    ('fact', '过境免签可停留10天。', False),
    ('fact', '过境免签可停留30天。', True),
    ('visitor_fact', 'The fee is 3%.', False),
    ('visitor_fact', 'The fee is 5%.', True),
)


class Sourced(unittest.TestCase):
    def test_tool_answers_with_and_without_sourced(self):
        state = TurnState(city=City('上海', '310000'))
        self.assertEqual({key for key, _, _ in CASES}, set(tools.NAMES))
        for name, answer, report in CASES:
            with self.subTest(tool=name, answer=answer):
                script = [call(name, json.dumps(tools.EXAMPLES[name])), answer]
                table = {name: ToolResult(TOOLS[name])}
                request = ask('Any tips?')
                on = handle_turn(request, ports(script, state=state, table=table))
                off = handle_turn(request, ports(script, state=state, table=table), disabled_checks={'sourced'})
                self.assertEqual(on.reply, off.reply)
                self.assertEqual(on.reply.text, answer)
                [attempt] = on.trace['attempts']
                self.assertEqual(attempt['tools'], [name])
                [observed] = [row for row in attempt['checks'] if row['key'] == 'sourced']
                expected = dict(key='sourced', mode='observe', passed=not report, codes=[])
                if report:
                    expected.update(codes=['unsourced_fact'], quotes=[answer])
                self.assertEqual(observed, expected)
                other = [row for row in attempt['checks'] if row['key'] != 'sourced']
                self.assertEqual(off.trace['attempts'], [dict(attempt, checks=other)])

    def problems(self, draft, *, request=None, state=None, cards=()):
        results = verify.verify(draft, request or ask('Any tips?'), state or TurnState(), Route(intents.GENERAL), cards)
        [sourced] = [result for result in results if result.key == 'sourced']
        return sourced.problems

    def test_traveler_details_but_not_links_or_previous_lio_claims(self):
        state = TurnState(history=(HistoryTurn('traveler', '门票60元。'), HistoryTurn('lio', '提前7天预约。')),
                          traveler=TravelerFile((FileEntry('arrival', '下午三点到。'),)))
        request = ask('I arrive at 8:30. Is https://other.example/buy reliable?')
        draft = Draft('It opens at 8:30 and closes at 3pm. 门票六十元。提前7天预约。See https://other.example/buy.')
        self.assertEqual([p.quote for p in self.problems(draft, request=request, state=state)],
                         ['提前7天预约。', 'See https://other.example/buy.'])

    def test_card_text_and_citations_from_cards_and_tools(self):
        card = FactCard('test', 'booking', 'Book 7 days ahead.', (Source('a', 'A', 'https://a.example/book'),))
        draft = Draft('提前7天预约。See https://a.example/book or https://b.example/info.',
                      sources=(Source('b', 'B', 'https://b.example/info'),))
        self.assertEqual(self.problems(draft, cards=(card,)), ())

    def test_failed_lookup_cannot_support_a_claim_and_success_survives_retry(self):
        state = TurnState(city=City('上海', '310000'))
        for ok in (True, False):
            with self.subTest(ok=ok):
                wired = ports([call('place_search', '{"keyword":"museum"}'), '', '门票六十元。'], state=state,
                              table={'place_search': ToolResult('{"price":60}', ok=ok)})
                result = handle_turn(ask('When does the museum open?'), wired)
                self.assertEqual(result.trace['outcome'], 'answered_after_retry')
                retry = result.trace['attempts'][1]
                self.assertEqual([c['passed'] for c in retry['checks'] if c['key'] == 'sourced'], [ok])

    def test_link_with_an_internal_identifier_is_not_reported_twice(self):
        draft = Draft('See https://other.example/buy?trip_id=abc.')
        results = verify.verify(draft, ask('Any tips?'), TurnState(), Route(intents.GENERAL))
        self.assertEqual([p.code for p in verify.enforced(results)], ['internal_id'])
        self.assertEqual([r.passed for r in results if r.key == 'sourced'], [True])

    def test_weather_forecast_but_not_departure_advice(self):
        draft = Draft('Leave by 8:30 in sunny weather. 建议天气好的话9点出发。中午12点将会下雨。')
        self.assertEqual([p.quote for p in self.problems(draft)], ['中午12点将会下雨。'])

    def test_one_quote_names_each_missing_value(self):
        draft = Draft('门票八十元，需提前3天预约。')
        [problem] = self.problems(draft)
        self.assertEqual(problem.quote, draft.text)
        self.assertIn('八十元', problem.message)
        self.assertIn('3天', problem.message)

    def test_unicode_unit_lookalikes_do_not_interrupt_this_turn_or_the_next(self):
        text = 'Stay 2 nıghts.'
        history = TurnState(history=(HistoryTurn('traveler', text),))
        profile = TurnState(traveler=TravelerFile((FileEntry('lodging', text),)))
        for question, state, answer in (
            (text, TurnState(), 'Happy to help.'),
            ('Any tips?', history, 'Happy to help.'),
            ('Any tips?', profile, 'Happy to help.'),
            ('Any tips?', TurnState(), 'Stay 2 NİGHTS.'),
            ('Any tips?', history, 'Stay 2 dayſ and pay 60yuan.'),
        ):
            with self.subTest(question=question, state=state, answer=answer):
                request = ask(question)
                on = handle_turn(request, ports([answer], state=state))
                off = handle_turn(request, ports([answer], state=state), disabled_checks={'sourced'})
                for result in (on, off):
                    self.assertEqual((result.trace['outcome'], result.reply.text), ('answered', answer))
                [attempt] = on.trace['attempts']
                [observed] = [row for row in attempt['checks'] if row['key'] == 'sourced']
                if '60yuan' in answer:
                    self.assertEqual(observed['codes'], ['unsourced_fact'])
                    self.assertEqual(observed['quotes'], [answer])
                else:
                    self.assertTrue(observed['passed'])
                other = [row for row in attempt['checks'] if row['key'] != 'sourced']
                self.assertEqual(off.trace['attempts'], [dict(attempt, checks=other)])

    def test_units_and_english_amounts_with_and_without_evidence(self):
        for answer, source in (
            ('Stay 2 NIGHTS.', '可停留两晚。'),
            ('可停留三天。', 'Stay 3 DAYS.'),
            ('Valid for 24 Hours.', '有效期24小时。'),
            ('The fee is 3 percent.', '手续费3%。'),
            ('Admission costs 60yuan.', '门票六十元。'),
            ('Admission costs 60RMB.', 'Tickets are 60CNY.'),
            ('The fee is 3%.', 'The fee is 3 PERCENT.'),
            ('门票60元。', 'Admission costs 60yuan.'),
        ):
            with self.subTest(answer=answer):
                self.assertEqual(self.problems(Draft(answer, evidence=(source,))), ())
                [problem] = self.problems(Draft(answer))
                self.assertEqual((problem.code, problem.quote), ('unsourced_fact', answer))
        self.assertEqual(self.problems(Draft('The 3 percentile groups and 60yuanish labels.')), ())

    def test_oversized_numbers_do_not_break_the_turn_or_hide_other_facts(self):
        digits = '9' * 400
        draft = Draft(digits + '点开放。门票六十元。', evidence=('{"price":' + digits + '}',))
        self.assertEqual([p.quote for p in self.problems(draft)], ['门票六十元。'])
