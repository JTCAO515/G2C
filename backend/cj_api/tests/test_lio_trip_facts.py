"""Lab hr-b76be6f2 / dispatch B (2026-12-03): travel month and A→B route facts computed by code, behind CJ_LIO_TRIP_FACTS."""
import json
import os
from pathlib import Path
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from cj_api import lio_fact_blocks as blocks
from cj_api import lio_route_facts as routes

RESOURCES = Path(__file__).resolve().parents[3] / 'ios/Modules/CJShell/Sources/CJLioUser/Resources'


class TravelMonth(unittest.TestCase):
    def test_next_month_is_the_next_calendar_month_of_the_request_day(self):
        self.assertEqual(blocks.planned_travel_month('I am going to the Canton Fair next month', date(2026, 12, 2)), (2027, 1))
        self.assertEqual(blocks.planned_travel_month('我下个月去广交会', date(2026, 12, 2)), (2027, 1))
        self.assertEqual(blocks.planned_travel_month('下月初到广州', date(2026, 12, 2)), (2027, 1))
        # Calendar month, not 30 days: 2027-01-31 + 30 days would land in March.
        self.assertEqual(blocks.planned_travel_month('Next month I fly to Guangzhou', date(2027, 1, 31)), (2027, 2))

    def test_no_trusted_base_gives_nothing(self):
        self.assertIsNone(blocks.planned_travel_month('next month', None))
        self.assertIsNone(blocks.planned_travel_month('next month', datetime(2026, 12, 2, 9, 0)))  # naive timestamp
        self.assertIsNone(blocks.planned_travel_month('next month', '2026-12-02'))

    def test_an_aware_timestamp_counts_from_its_beijing_day(self):
        # 2026-12-31 17:00 UTC is already 2027-01-01 in Beijing.
        self.assertEqual(blocks.planned_travel_month('下个月', datetime(2026, 12, 31, 17, tzinfo=timezone.utc)), (2027, 2))

    def test_other_wording_gives_nothing(self):
        for text in ('下下个月去广州', '上个月我去过', 'the month after next', '广交会什么时候开'):
            with self.subTest(text=text):
                self.assertIsNone(blocks.planned_travel_month(text, date(2026, 12, 2)))

    def test_the_block_is_the_travel_month_only_and_keeps_event_dates_unknown(self):
        text = blocks.travel_month_text((2027, 1))
        self.assertTrue(text.startswith('\ntraveler_travel_month: 2027-01 '))
        self.assertIn('never the date of an event, fair or exhibition', text)
        self.assertIn('do not say whether an event is on, open or closed', text)
        self.assertIn('keep helping prepare the visit', text)
        self.assertNotIn('2026-12', text)

    def test_switch_is_off_by_default_and_accepts_only_zero_or_one(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(blocks.trip_facts_enabled())
        with patch.dict(os.environ, {'CJ_LIO_TRIP_FACTS': '1'}):
            self.assertTrue(blocks.trip_facts_enabled())
        with patch.dict(os.environ, {'CJ_LIO_TRIP_FACTS': 'yes'}), self.assertRaises(ValueError):
            blocks.trip_facts_enabled()


class RouteFacts(unittest.TestCase):
    def test_a_found_route_is_a_compact_block_with_lines_transfers_and_a_time_range(self):
        for question in ('白云机场到琶洲怎么走？', 'How do I get from Baiyun Airport to Pazhou?',
                         'How do I get to the Canton Fair Complex from Baiyun Airport?'):
            with self.subTest(question=question):
                text = routes.route_facts_text(question)
                self.assertTrue(text.startswith('\nroute_facts: computed by code from the Guangzhou Metro'))
                self.assertIn('checked on 2026-11-24', text)
                self.assertIn('board at 机场北（T2）', text)
                self.assertIn('alight at 琶洲 (Pazhou)', text)
                self.assertIn('3号线', text)
                self.assertRegex(text, r'transfers: \d')
                self.assertRegex(text, r'estimated ride time \d+–\d+ min')
                self.assertIn('Airport note', text)  # Terminal 3 has no metro station of its own
                self.assertIn('give no exit letter', text)

    def test_no_route_gives_the_single_none_line(self):
        for question in ('从酒店怎么去琶洲', '浦东机场到外滩怎么走', 'How do I get to my hotel from the airport?'):
            with self.subTest(question=question):
                self.assertEqual(routes.route_facts_text(question), '\nroute_facts: none')

    def test_a_lookup_past_the_timeout_gives_the_none_line(self):
        def slow(city, origin, destination):
            time.sleep(0.5)
            return routes.plan(city, origin, destination)
        started = time.monotonic()
        self.assertEqual(routes.route_facts_text('白云机场到琶洲', timeout=0.05, planner=slow), '\nroute_facts: none')
        self.assertLess(time.monotonic() - started, 0.4)
        self.assertEqual(routes.TIMEOUT_SECONDS, 2.0)

    def test_a_station_name_inside_the_airport_name_is_the_airport(self):
        # 广州白云站 (the railway station) is not 广州白云机场.
        city, origin, destination, hub = routes.detect('从广州白云机场去琶洲展馆怎么走最快？')
        self.assertEqual((city, origin, destination, hub['name_en']),
                         ('guangzhou', 'gz069', 'gz185', 'Guangzhou Baiyun International Airport'))

    def test_other_questions_add_nothing(self):
        for question in ('广州有什么好吃的', '琶洲附近有什么吃的', '我住在琶洲', '广交会下个月开吗', '你好',
                         '我下个月去广交会', '下周去北京天气怎么样，要带什么衣服？', 'Can I use Uber in China? How do I get a taxi?',
                         "I'm going to the Canton Fair in Guangzhou next month. What should I prepare?"):
            with self.subTest(question=question):
                self.assertEqual(routes.route_facts_text(question), '')

    def test_a_pair_named_in_two_cities_needs_the_city(self):
        # 动物园 and 沙河 are stations in both Beijing and Guangzhou.
        self.assertIsNone(routes.detect('动物园到沙河'))
        self.assertEqual(routes.route_facts_text('动物园到沙河'), '\nroute_facts: none')
        self.assertEqual(routes.detect('广州动物园到沙河怎么走')[0], 'guangzhou')
        self.assertEqual(routes.detect('动物园到沙河', city_name='北京市')[0], 'beijing')

    def test_routes_are_cached_per_pair(self):
        routes.plan.cache_clear()
        city, origin, destination, _ = routes.detect('白云机场到琶洲')
        first = routes.plan(city, origin, destination)
        second = routes.plan(city, origin, destination)
        self.assertIs(first, second)
        self.assertEqual(routes.plan.cache_info().hits, 1)

    def test_a_route_on_one_line_has_no_transfer(self):
        text = routes.route_facts_text('人民广场到陆家嘴')
        self.assertIn('2号线', text)
        self.assertIn('transfers: 0', text)

    @unittest.skipUnless(RESOURCES.is_dir(), 'App resources not in this checkout')
    def test_the_table_matches_the_app_metro_maps(self):
        built = json.loads(json.dumps(routes.build_table(RESOURCES), ensure_ascii=False))
        self.assertEqual(built, json.loads(routes.TABLE.read_text(encoding='utf-8')),
                         'run: python3 -B backend/cj_api/lio_route_facts.py ' + str(RESOURCES.relative_to(RESOURCES.parents[5])))


class RealAnswerPath(unittest.TestCase):
    def run_answer(self, question, *, switch, day=date(2026, 12, 2)):
        from test_m4_real_services import KEY, Boundaries, sse
        from cj_api.local_app import ISSUER, scope_for
        from cj_api.real_services import RealServices, RealTools
        fixture = Boundaries('test_native_tool_and_original_receipt')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        provider = fixture.provider(sse())
        subjects = frozenset({'m4-synthetic-one'})
        tools = RealTools(RealServices(provider, KEY, subjects, demo_subjects=subjects, national_subjects=subjects))
        binding = SimpleNamespace(scope=scope_for(ISSUER, 'm4-synthetic-one'), run_id='trip-facts-original')
        systems = []

        class Worker:
            lio_planning = None
            def _model_history(self, *args, **kwargs): pass
            def _registered_stream(self, original, key, registration, argument, **kwargs):
                systems.append(argument.system)
                yield json.dumps(dict(version='MODEL-tool-turn.1', kind='answer', answer=dict(zh='好。', en='OK.'), calls=[]))
        worker = Worker()
        worker.provider = provider
        with patch.dict(os.environ, {'CJ_LIO_TRIP_FACTS': switch, 'CJ_LIO_FACT_BLOCKS': '0'}):
            list(tools.answer(worker, binding, [dict(role='user', content=question)], lio_locale='zh',
                              lio_question_day=day))
        return systems[0]

    def test_switch_on_adds_the_travel_month_and_the_route(self):
        system = self.run_answer('我下个月去广交会，从白云机场怎么去琶洲？', switch='1')
        self.assertEqual(system.count('traveler_travel_month: 2027-01 '), 1)
        self.assertEqual(system.count('\nroute_facts: computed by code'), 1)

    def test_switch_on_without_a_route_writes_route_facts_none(self):
        system = self.run_answer('从酒店怎么去琶洲？', switch='1')
        self.assertIn('\nroute_facts: none', system)
        self.assertNotIn('traveler_travel_month', system)

    def test_no_request_day_no_travel_month(self):
        self.assertNotIn('traveler_travel_month', self.run_answer('我下个月去广交会', switch='1', day=None))

    def test_switch_off_changes_nothing(self):
        system = self.run_answer('我下个月去广交会，从白云机场怎么去琶洲？', switch='0')
        self.assertNotIn('traveler_travel_month', system)
        self.assertNotIn('route_facts', system)


if __name__ == '__main__':
    unittest.main()
