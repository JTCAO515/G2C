"""#2510: a month/day without a year means its next occurrence; a model that wrote that month/day one year earlier
(a day already past at the question) no longer refuses the whole plan (LIO_INTAKE_REJECTED code=date_notation).

Hong Kong 12-07 20:58Z: 「12月5日出发」 asked on 2026-12-07 meant 2027-12-05, the model wrote 2026-12-05 and the plan was
refused. December is when travelers ask about January and February. Any other difference is still refused.
"""
from datetime import date
import json
import unittest

from cj_agent.lio_intake_optional_schema import OptionalIntake
from cj_api.lio_flow_intake import parse_flow
from cj_api.lio_national_intake import _current_date_value, _year_slip
from cj_api.lio_plan_understanding import parse_plan_understanding, parse_plan_understanding_degraded
from cj_api.lio_planning_grounding import PlanningTurn
from cj_message.lio_plan_input_schema import PLAN_UNDERSTANDING
from cj_trip.domain import packed
from cj_needs.domain import InvalidInput
from test_lio_diagnostic_dates import intake


def start_of(text, quote, written, asked, *, city=None, days=4, party=1):
    city = city or ('成都' if '成都' in text else 'Chengdu')
    value = intake(text, city, days, party, written, quote)
    return parse_flow(json.dumps(value), (PlanningTurn(text, asked),), (), 'year-slip', None, schema=OptionalIntake)[0].start_date


DECEMBER = date(2026, 12, 8)


class YearSlip(unittest.TestCase):
    def test_december_question_about_january_and_february_gets_next_year(self):
        for text, quote, written, meant in (
            ('帮我规划成都4天，1月4日出发，一个人', '1月4日', '2026-01-04', '2027-01-04'),
            ('帮我规划成都4天，2月10号出发，一个人', '2月10号', '2026-02-10', '2027-02-10'),
            ('Plan Chengdu 4 days from Jan 4, just me', 'Jan 4', '2026-01-04', '2027-01-04'),
            ('Plan Chengdu 4 days from 2/10, just me', '2/10', '2026-02-10', '2027-02-10'),
        ):
            with self.subTest(quote=quote), self.assertLogs('cj_usage.audit', level='INFO') as logs:
                self.assertEqual(start_of(text, quote, written, DECEMBER), dict(state='known', value=meant))
            self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_DATE_YEAR_ROLLED departure=False'])   # no date, no text

    def test_the_right_year_is_unchanged_and_not_logged(self):
        for text, quote, written in (('帮我规划成都4天，1月4日出发，一个人', '1月4日', '2027-01-04'),
                                     ('帮我规划成都4天，12月20日出发，一个人', '12月20日', '2026-12-20')):
            with self.subTest(quote=quote), self.assertNoLogs('cj_usage.audit', level='INFO'):
                self.assertEqual(start_of(text, quote, written, DECEMBER), dict(state='known', value=written))

    def test_a_month_day_already_past_this_year_means_next_year(self):
        # The s60 plan2d case of 12-07: 「12月5日」 after December 5.
        self.assertEqual(start_of('帮我规划一个北京2天的行程，12月5日出发，1个人', '12月5日', '2026-12-05', date(2026, 12, 7),
                                  city='北京', days=2),
                         dict(state='known', value='2027-12-05'))

    def test_year_boundary(self):
        for asked, text, quote, written, meant in (
            (date(2026, 12, 31), '帮我规划成都4天，1月1日出发，一个人', '1月1日', '2026-01-01', '2027-01-01'),
            (date(2026, 12, 31), '帮我规划成都4天，12月31日出发，一个人', '12月31日', '2026-12-31', '2026-12-31'),   # today
            (date(2027, 1, 1), '帮我规划成都4天，12月31日出发，一个人', '12月31日', '2026-12-31', '2027-12-31'),
            (date(2027, 1, 1), '帮我规划成都4天，1月1日出发，一个人', '1月1日', '2027-01-01', '2027-01-01'),     # today
        ):
            with self.subTest(asked=asked, quote=quote):
                self.assertEqual(start_of(text, quote, written, asked), dict(state='known', value=meant))

    def test_any_other_difference_is_still_refused(self):
        for written in ('2027-01-05', '2025-01-04', '2028-01-04', '2026-01-05', '2027-02-04'):
            with self.subTest(written=written), self.assertRaises(InvalidInput):
                start_of('帮我规划成都4天，1月4日出发，一个人', '1月4日', written, DECEMBER)
        # A later month/day this year written one year early is a date already past: it means this year's day.
        self.assertEqual(start_of('帮我规划成都4天，12月20日出发，一个人', '12月20日', '2025-12-20', DECEMBER),
                         dict(state='known', value='2026-12-20'))
        # Written one year late is never moved back.
        with self.assertRaises(InvalidInput):
            start_of('帮我规划成都4天，12月20日出发，一个人', '12月20日', '2027-12-20', DECEMBER)

    def test_an_explicit_past_year_is_never_moved(self):
        # The traveler's own year stands: a model writing a year earlier than the traveler's past year is refused, and the
        # traveler's past year is never moved to a later one.
        for text, quote in (('帮我规划成都4天，2025年1月4日出发，一个人', '2025年1月4日'),
                            ('帮我规划成都4天，25年1月4日出发，一个人', '25年1月4日'),
                            ('Plan Chengdu 4 days from Jan 4, 2025, just me', 'Jan 4, 2025')):
            turns = (PlanningTurn(text, DECEMBER),)
            reference = [dict(source_index=0, quote=quote)]
            with self.subTest(quote=quote), self.assertRaises(InvalidInput):
                start_of(text, quote, '2024-01-04', DECEMBER)
            with self.subTest(quote=quote, direct=True), self.assertRaises(InvalidInput):
                _current_date_value('2024-01-04', reference, turns)
            with self.subTest(quote=quote, later=True), self.assertRaises(InvalidInput):
                _current_date_value('2027-01-04', reference, turns)

    def test_other_date_notations_without_and_with_a_year(self):
        # 27.1.4 names next year itself; 26.12.01 / 2026/12/01 / Jan 4, 25 name a past year: never moved.
        turns = lambda text: (PlanningTurn(text, DECEMBER),)
        self.assertEqual(_current_date_value('2026-01-04', [dict(source_index=0, quote='27.1.4')], turns('27.1.4出发去成都')),
                         '2027-01-04')
        for quote, written in (('26.12.01', '2025-12-01'), ('2026/12/01', '2025-12-01'), ('Jan 4, 25', '2024-01-04')):
            with self.subTest(quote=quote), self.assertRaises(InvalidInput):
                _current_date_value(written, [dict(source_index=0, quote=quote)], turns(quote + ' Chengdu 4 days'))

    def test_a_range_corrects_its_departure_and_logs_it(self):
        text = '12月30日到1月2日去成都，玩四天'
        turns = (PlanningTurn(text, DECEMBER),)
        reference = [dict(source_index=0, quote='12月30日到1月2日')]
        self.assertEqual(_current_date_value('2026-12-30', reference, turns), '2026-12-30')
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            self.assertEqual(_current_date_value('2026-01-02', reference, turns, departure=True), '2027-01-02')
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_DATE_YEAR_ROLLED departure=True'])
        with self.assertRaises(InvalidInput):
            _current_date_value('2027-01-03', reference, turns, departure=True)

    def test_slip_rule_alone(self):
        days = [DECEMBER]
        self.assertEqual(_year_slip('2026-01-04', {'2027-01-04'}, days), '2027-01-04')
        self.assertIsNone(_year_slip('2026-01-04', {'2027-01-04', '2027-01-05'}, days))   # two meanings
        self.assertIsNone(_year_slip('2026-01-04', set(), days))
        self.assertIsNone(_year_slip('2026-01-04', {'2027-01-04'}, []))
        self.assertIsNone(_year_slip('not a date', {'2027-01-04'}, days))
        self.assertIsNone(_year_slip('2026-01-04', {'2027-01-05'}, days))
        self.assertIsNone(_year_slip('2025-01-04', {'2027-01-04'}, days))
        self.assertIsNone(_year_slip('2026-12-08', {'2027-12-08'}, days))   # the written day is today, not past
        self.assertIsNone(_year_slip('2025-12-05', {'2026-12-05'}, days))   # the meant day is past too

    def test_value_check_matches_the_strict_check_when_nothing_slipped(self):
        turns = (PlanningTurn('帮我规划成都4天，1月4日出发，一个人', DECEMBER),)
        reference = [dict(source_index=0, quote='1月4日')]
        self.assertEqual(_current_date_value('2027-01-04', reference, turns), '2027-01-04')
        self.assertEqual(_current_date_value('2026-01-04', reference, turns), '2027-01-04')
        with self.assertRaises(InvalidInput):
            _current_date_value('2027-01-06', reference, turns)



class PlanUnderstandingYearSlip(unittest.TestCase):
    """The planning pipeline re-reads the same original date (lio_plan_understanding): it keeps the meant year too."""

    @staticmethod
    def packet(value):
        return packed(dict(version=PLAN_UNDERSTANDING, current_source_index=1, observations=[dict(
            field='start_date', state='known', value=value, note=None, sources=[dict(source_index=0, quote='1月4日出发')])],
            companions=[], fixed_items=[], temporary_conditions=[]))

    turns = (PlanningTurn('北京三天，1月4日出发', DECEMBER), PlanningTurn('直接出方案', DECEMBER))

    def start(self, observations):
        (observation,) = [o for o in observations if o.field == 'start_date']
        return observation.value

    def test_strict_and_degraded_parsers_take_the_meant_year(self):
        self.assertEqual(self.start(parse_plan_understanding(self.packet('2026-01-04'), self.turns).observations), '2027-01-04')
        self.assertEqual(self.start(parse_plan_understanding(self.packet('2027-01-04'), self.turns).observations), '2027-01-04')
        value, dropped = parse_plan_understanding_degraded(self.packet('2026-01-04'), self.turns)
        self.assertEqual(self.start(value.observations), '2027-01-04')
        self.assertNotIn('start_date', dropped)

    def test_another_day_is_still_refused_or_left_out(self):
        with self.assertRaises(InvalidInput):
            parse_plan_understanding(self.packet('2027-01-05'), self.turns)
        value, dropped = parse_plan_understanding_degraded(self.packet('2027-01-05'), self.turns)
        self.assertIn('start_date', dropped)
        self.assertEqual([o for o in value.observations if o.field == 'start_date'], [])

if __name__ == '__main__':
    unittest.main()
