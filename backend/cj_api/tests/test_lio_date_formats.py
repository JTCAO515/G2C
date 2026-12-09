"""Build31 literal source dates; old profiles, missing sources and ambiguity stay closed."""
from datetime import date
import json
import unittest

from cj_agent.lio_intake_optional_schema import OptionalIntake
from cj_api.lio_national_intake import literal_dates
from cj_api.lio_flow_intake import parse_flow
from cj_api.lio_planning_grounding import PlanningTurn
from cj_needs.domain import InvalidInput
from test_lio_planning_flow import flow


def parsed(text,expected,*,quote=None):
    value=flow(text,city='北京' if '北京'in text else 'Beijing',days=3,start=expected,party=2,questions=())
    value['version']='LIO-planning-intake.8'
    for source in value['field_sources']:
        if source['field']=='start_date':source['quote']=quote or text
    return parse_flow(json.dumps(value),(PlanningTurn(text,date(2026,11,13)),),(),'date-original',None,schema=OptionalIntake)[0]


class DateFormats(unittest.TestCase):
    def test_jt_date_forms_and_year_first_variants(self):
        for notation in ('26.12.01','26年12月1日','2026.12.1','2026/12/01','2026-12-01'):
            for text in ('规划三天北京豪华游 '+notation+'出发 两个人',
                         'Plan a three-day luxury trip to Beijing starting '+notation+' for two people.'):
                with self.subTest(text=text):
                    result=parsed(text,'2026-12-01',quote=notation)
                    self.assertEqual(result.start_date,dict(state='known',value='2026-12-01'))
                    self.assertEqual(result.duration_days,3)

    def test_invalid_dates_and_model_changed_dates_are_not_repaired(self):
        for notation in ('26.13.01','26.02.30','26年0月1日','2026/12/32'):
            with self.subTest(notation=notation),self.assertRaises(InvalidInput):
                parsed('规划北京三天 '+notation+'出发 两个人','2026-12-01',quote=notation)
        for wrong in ('1926-12-01','2126-12-01','2026-11-01','2026-12-02'):
            with self.subTest(wrong=wrong),self.assertRaises(InvalidInput):
                parsed('规划北京三天 26.12.01出发 两个人',wrong,quote='26.12.01')

    def test_clipped_denials_alternatives_and_repeated_dates_cannot_grant_a_start(self):
        for text,quote in (('规划北京三天，两个人，不是26.12.01出发','26.12.01'),
                           ('规划北京三天，两个人，26.12.01不行','26.12.01'),
                           ('规划北京三天，两个人，26.12.01或26.12.02出发','26.12.01或26.12.02'),
                           ('Plan Beijing for three days, two people, not 26.12.01.','26.12.01')):
            with self.subTest(text=text),self.assertRaises(InvalidInput):parsed(text,'2026-12-01',quote=quote)

    def test_original_source_index_and_day_do_not_shift_on_continuation(self):
        first='规划北京三天 26年12月1日出发 两个人'
        value=flow(first,city='北京',days=3,start='2026-12-01',party=2,questions=())
        value.update(version='LIO-planning-intake.8',current_source_index=1)
        result=parse_flow(json.dumps(value),(PlanningTurn(first,date(2026,11,13)),PlanningTurn('继续',date(2026,11,20))),
                          (dict(message_id='original-date'),),'continuation',None,schema=OptionalIntake)[0]
        self.assertEqual(result.start_date['value'],'2026-12-01')

    def test_missing_duration_source_stays_rejected(self):
        text='规划三天北京豪华游 26.12.01出发 两个人'
        value=flow(text,city='北京',days=3,start='2026-12-01',party=2,questions=())
        value.update(version='LIO-planning-intake.8')
        value['field_sources']=[ref for ref in value['field_sources']if ref['field']!='duration_days']
        with self.assertRaisesRegex(InvalidInput,'original bounded duration required'):
            parse_flow(json.dumps(value),(PlanningTurn(text,date(2026,11,13)),),(),'source-missing',None,schema=OptionalIntake)

    def test_only_complete_year_first_calendar_literals_are_recognized(self):
        for text in ('26.12','12.01','126.12.01','26.12.011','2026.12/01'):
            with self.subTest(text=text):self.assertEqual(literal_dates(text),[])

    def test_start_range_uses_first_endpoint_even_when_model_quotes_the_end(self):
        for text,quote in (
            ('规划北京三天，两个人，从26.12.01到26.12.03','从26.12.01到26.12.03'),
            ('Plan Beijing for three days from 26.12.01 to 26.12.03 for two people.','26.12.01 to 26.12.03'),
            ('规划北京三天，两个人，从26.12.01到26.12.03','26.12.03'),
        ):
            with self.subTest(text=text,quote=quote),self.assertRaises(InvalidInput):
                parsed(text,'2026-12-03',quote=quote)
        self.assertEqual(parsed('规划北京三天，两个人，从26.12.01到26.12.03','2026-12-01',
                                quote='从26.12.01到26.12.03').start_date['value'],'2026-12-01')

    def test_quotes_cannot_clip_the_original_year_or_relative_modifier(self):
        for text,quote,wrong in (
            ('规划北京三天，两个人，2028年12月1日出发','12月1日','2026-12-01'),
            ('Plan Beijing for three days starting Dec 1, 2028 for two people.','Dec 1','2026-12-01'),
            ('规划北京三天，两个人，大后天出发','后天','2026-11-15'),
            ('Plan Beijing for three days, two people, the day after tomorrow.','tomorrow','2026-11-14'),
            ('Plan Beijing for three days, two people, Dec 1, 2026 is not possible.','Dec 1, 2026','2026-12-01'),
        ):
            with self.subTest(text=text),self.assertRaises(InvalidInput):parsed(text,wrong,quote=quote)

    def test_explicit_unsupported_modifiers_cannot_be_discarded_for_a_bare_date(self):
        for expression,quote,wrong in (
            ('明年12月1日','12月1日','2026-12-01'),('明年12月1日','明年12月1日','2026-12-01'),
            ('2028年的12月1日','12月1日','2026-12-01'),
            ('上周二','周二','2026-11-17'),('last Tuesday','Tuesday','2026-11-17'),
            ('下月底','月底','2026-11-30'),('下个月底','月底','2026-11-30'),
            ('next year Dec 1','Dec 1','2026-12-01'),
            ('明年下周二','下周二','2026-11-17'),
            ('大约12月1日','12月1日','2026-12-01'),('12月1日左右','12月1日','2026-12-01'),
        ):
            with self.subTest(expression=expression),self.assertRaises(InvalidInput):
                parsed('规划北京三天，两个人，'+expression,wrong,quote=quote)
        self.assertEqual(parsed('规划北京三天，两个人，2028年的12月1日出发','2028-12-01',
                                quote='12月1日').start_date['value'],'2028-12-01')


class DayBeforeMonth(unittest.TestCase):
    """#2625: "14 December 2026" (day before month) was read as "December 20" plus a stray "14", so every later turn
    of that conversation answered "which date does that expression mean?"."""

    def test_day_before_month_dates_are_read(self):
        for text,quote,expected in (
            ('Plan Beijing for three days for two people. I arrive on Monday, 14 December 2026, around 4 pm.',
             'Monday, 14 December 2026','2026-12-14'),
            ('Plan Beijing for three days for two people. I arrive on Monday, 14 December 2026, around 4 pm.',
             '14 December 2026','2026-12-14'),
            ('Plan Beijing for three days for two people, starting the 14th of December.','14th of December','2026-12-14'),
            ('Plan Beijing for three days for two people from 3 Jan 2027.','3 Jan 2027','2027-01-03'),
            ('Plan Beijing for three days for two people from 2 May.','2 May','2027-05-02'),
        ):
            with self.subTest(text=text,quote=quote):
                self.assertEqual(parsed(text,expected,quote=quote).start_date,dict(state='known',value=expected))

    def test_the_month_day_order_still_works(self):
        self.assertEqual(parsed('Plan Beijing for three days for two people from December 14, 2026.','2026-12-14',
                                quote='December 14, 2026').start_date['value'],'2026-12-14')

    def test_a_month_and_year_or_a_verb_is_not_a_day(self):
        from cj_api.lio_national_intake import _MONTH_DAY
        self.assertEqual([m[0] for m in _MONTH_DAY.finditer('in December 2026; we 2 may come; 3 MAY 2027')],['3 MAY 2027'])
        with self.assertRaises(InvalidInput):
            parsed('Plan Beijing for three days for two people in December 2026.','2026-12-20',quote='December 2026')

    def test_modifiers_alternatives_and_clipped_years_stay_closed(self):
        for text,quote,wrong in (
            ('Plan Beijing for three days for two people, around 14 December.','14 December','2026-12-14'),
            ('Plan Beijing for three days for two people, 14 December or 15 December.','14 December or 15 December','2026-12-14'),
            ('Plan Beijing for three days for two people from 14 December 2028.','14 December','2026-12-14'),
            ('Plan Beijing for three days for two people, not 14 December.','14 December','2026-12-14'),
        ):
            with self.subTest(text=text),self.assertRaises(InvalidInput):parsed(text,wrong,quote=quote)

    def test_a_later_memory_request_keeps_the_earlier_date(self):
        first='Plan Beijing for three days for two people. I arrive on Monday, 14 December 2026, around 4 pm.'
        value=flow(first,city='Beijing',days=3,start='2026-12-14',party=2,questions=())
        value.update(version='LIO-planning-intake.8',current_source_index=1)
        for source in value['field_sources']:
            if source['field']=='start_date':source['quote']='14 December 2026'
        turns=(PlanningTurn(first,date(2026,12,9)),PlanningTurn('Please remember: I prefer slow-paced trips.',date(2026,12,9)))
        result=parse_flow(json.dumps(value),turns,(dict(message_id='t05'),),'t08',None,schema=OptionalIntake)[0]
        self.assertEqual(result.start_date,dict(state='known',value='2026-12-14'))


if __name__=='__main__':unittest.main()
