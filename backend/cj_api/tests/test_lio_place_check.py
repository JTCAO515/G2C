"""CJ_LIO_PLACE_CHECK (off by default): switch, name matching, time budget, per-call timing and degradation of the place
check module; results in the trip lane's side-table shape."""
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from cj_api import lio_place_check as pc
from cj_api.local_app import ISSUER, scope_for

PALACE = dict(id='B000A8UIN8', name='故宫博物院', location='116.397026,39.918058', address='景山前街4号')
SUMMER = dict(id='B000A7O1CU', name='颐和园(东宫门)', location='116.275179,39.999617', address='新建宫门路19号')
NOW = datetime(2026, 12, 2, 6, 30, 5, tzinfo=timezone.utc)
AT = '2026-12-02T06:30:05Z'


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Switch(unittest.TestCase):
    def test_off_unless_one_and_the_list_names_the_account(self):
        named, other = scope_for(ISSUER, 'named-account'), scope_for(ISSUER, 'other-account')
        with patch.dict(os.environ, {}, clear=False):
            for name in (pc.SWITCH, pc.SUBJECTS):
                os.environ.pop(name, None)
            self.assertFalse(pc.place_check_enabled(named))
        with patch.dict(os.environ, {pc.SWITCH: '1'}):
            os.environ.pop(pc.SUBJECTS, None)
            self.assertFalse(pc.place_check_enabled(named))
            for closed in ('[]', 'not json', '{"a":1}', '[1]', '[""]', 'null', '["a","a"]', '[' * 100000):
                with patch.dict(os.environ, {pc.SUBJECTS: closed}):
                    self.assertFalse(pc.place_check_enabled(named), closed[:20])
            with patch.dict(os.environ, {pc.SUBJECTS: '["named-account"]'}):
                self.assertTrue(pc.place_check_enabled(named))
                self.assertFalse(pc.place_check_enabled(other))
                self.assertFalse(pc.place_check_enabled(None))
        for value in ('on', '0'):
            with patch.dict(os.environ, {pc.SWITCH: value, pc.SUBJECTS: '["named-account"]'}):
                self.assertFalse(pc.place_check_enabled(named))


class Matching(unittest.TestCase):
    def test_same_name_or_one_trailing_branch_only(self):
        self.assertTrue(pc.same_place('故宫博物院', '故宫博物院'))
        self.assertTrue(pc.same_place('颐和园', '颐和园(东宫门)'))
        self.assertTrue(pc.same_place('颐和园', '颐和园（东宫门）'))
        self.assertTrue(pc.same_place('Temple of Heaven', 'temple  of heaven'))
        self.assertTrue(pc.same_place('南锣鼓巷', '南锣鼓巷 '))
        self.assertFalse(pc.same_place('故宫', '故宫博物院'))            # a longer name is not assumed to be it
        self.assertFalse(pc.same_place('景山', '景山公园'))
        self.assertFalse(pc.same_place('颐和园', '颐和园宾馆'))
        self.assertFalse(pc.same_place('颐和园', None))
        self.assertFalse(pc.same_place('', ''))

    def test_a_station_entrance_or_car_park_in_brackets_is_another_place(self):
        # Sonnet review of #2241: the coordinate would be the station's, not the sight's.
        for candidate in ('朝阳门(地铁站)', '颐和园(地铁站)', '故宫(停车场)', '颐和园(北宫门出入口)', '天坛(公交站)',
                          'Temple of Heaven (Metro Station)'):
            name = candidate.split('(')[0].strip()
            self.assertFalse(pc.same_place(name, candidate), candidate)

    def test_symbols_are_part_of_a_name(self):
        self.assertFalse(pc.same_place('11', '1+1'))
        self.assertFalse(pc.same_place('C', 'C++'))
        self.assertTrue(pc.same_place('7-11', '7-11'))

    def test_the_results_have_the_side_table_shape_and_an_incomplete_candidate_is_not_matched(self):
        self.assertEqual(pc.matched(PALACE, AT), dict(
            state='matched', provider='amap', checked_at=AT, amap_id='B000A8UIN8', name='故宫博物院',
            coordinate=dict(raw='116.397026,39.918058', longitude='116.397026', latitude='39.918058', crs='GCJ-02'),
            address='景山前街4号'))
        self.assertEqual(pc.unverified(AT), dict(state='unverified', provider='amap', checked_at=AT))
        self.assertEqual(pc.checked_at(NOW), AT)
        for broken in (dict(PALACE, location='116.39'), dict(PALACE, location=None), dict(PALACE, location='200.1,39.9'),
                       dict(PALACE, location='116.3,99.1'), dict(PALACE, id=''), dict(PALACE, id='bad id!'),
                       dict(PALACE, name=7), dict(PALACE, name='  ')):
            self.assertIsNone(pc.matched(broken, AT), broken)
        self.assertIsNone(pc.matched(dict(PALACE, address='  '), AT)['address'])       # a blank address is no address


class Generic(unittest.TestCase):
    def test_generic_labels_are_not_places(self):
        for label in ('早餐', '午餐', '晚餐', '早饭', '午饭', '晚饭', '用餐', '自由活动', '休息', '返回酒店', '回酒店', '酒店休息',
                      '入住', '退房', '出发', '抵达', '到达', 'breakfast', 'Lunch', 'DINNER', 'meal', 'Free time', 'rest',
                      'Back to hotel', 'hotel', 'check in', 'Check-in', 'check out', 'check-out', 'Departure', 'arrival',
                      # a colon or spaces with nothing after them, full-width forms, the PG fixture's bilingual shape
                      '午餐：', '午餐: ', 'Lunch ', 'Lunch:', 'Ｌｕｎｃｈ', 'Lunch（午餐）', 'Dinner（晚餐）', 'Breakfast (早餐)', '  晚餐  '):
            self.assertTrue(pc.generic(label), label)
        for label in ('午餐：鼎泰丰', 'Lunch: Din Tai Fung', '晚餐 全聚德', '故宫博物院', 'People Park（人民公园）', 'Lunch（鼎泰丰）',
                      'Hotel Jen', '酒店', 'Restaurant', '', '  ', '（）', None, 7):
            self.assertFalse(pc.generic(label), label)


class Check(unittest.TestCase):
    def test_matched_unverified_and_every_failure_degrade_without_raising(self):
        calls = []

        def lookup(name, timeout):
            calls.append(name)
            if name == '故宫博物院':
                return [dict(PALACE, name='故宫博物院-午门'), PALACE]      # the second candidate is the place
            if name == '颐和园':
                return [SUMMER]
            if name == '一家小店':
                return [PALACE]                                           # a different place: not matched
            if name == '额度':
                raise pc.LookupSkipped('quota')
            if name == '熔断':
                raise pc.LookupSkipped('guard')
            if name == '怪形状':
                return 5                                                  # not a list: an error, never raised
            if name == '半路坏':
                return (x for x in [{'name': None}, 1 / 0])
            raise RuntimeError('provider error that must not escape')
        names = ['故宫博物院', '颐和园', '故宫博物院', '一家小店', '额度', '熔断', '怪形状', '半路坏', '坏', '', None]
        results, counts = pc.check(names, lookup, clock=Clock(), now=NOW)
        self.assertEqual(results['故宫博物院']['amap_id'], 'B000A8UIN8')
        self.assertEqual(results['颐和园']['state'], 'matched')
        for name in ('一家小店', '额度', '熔断', '怪形状', '半路坏', '坏'):
            self.assertEqual(results[name], pc.unverified(AT), name)
        self.assertEqual(calls, ['故宫博物院', '颐和园', '一家小店', '额度', '熔断', '怪形状', '半路坏', '坏'])
        self.assertEqual({k: counts[k] for k in ('matched', 'unverified', 'quota', 'guard', 'error', 'timeout')},
                         dict(matched=2, unverified=1, quota=1, guard=1, error=3, timeout=0))
        self.assertEqual(len(counts['call_ms']), 6)                       # skipped lookups made no request

    def test_the_budget_bounds_the_whole_check_and_each_call_gets_the_time_left(self):
        clock = Clock()
        given = []

        def fast_then_slow(name, timeout):
            given.append(round(timeout, 2))
            clock.now += 0.25 if not given[1:] else 0.5                  # the first search takes 0.25 s, the next 0.5 s
            return [PALACE] if name == '故宫博物院' else []
        results, counts = pc.check(['故宫博物院', 'b', 'c', 'd', 'e'], fast_then_slow, clock=clock, now=NOW)
        self.assertEqual(given, [1.2, 0.95])                             # the third would start with 0.45 s left: not started
        self.assertEqual(counts['timeout'], 3)
        self.assertEqual(results['故宫博物院']['state'], 'matched')
        self.assertTrue(all(results[n] == pc.unverified(AT) for n in 'bcde'))
        self.assertEqual(counts['elapsed_ms'], 750)
        self.assertEqual(counts['call_ms'], [250, 500])

    def test_no_request_is_started_with_less_than_the_minimum_and_every_request_gets_at_least_it(self):
        # Opus review of #2244 P1: 0.79 s left starts nothing; 0.8 s left starts a request whose timeout is 0.8 s.
        self.assertEqual(pc.MIN_REQUEST_SECONDS, 0.8)
        for spent, expected in ((0.21, []), (0.2, [0.8])):
            with self.subTest(left=round(1.0 - spent, 2)):
                clock, given = Clock(), []

                def first(name, timeout):
                    if name == 'warm-up':
                        clock.now += spent
                        return []
                    given.append(timeout)
                    return []
                results, counts = pc.check(['warm-up', 'next'], first, budget=1.0, clock=clock, now=NOW)
                self.assertEqual(given, expected)
                self.assertTrue(all(timeout >= pc.MIN_REQUEST_SECONDS for timeout in given))
                self.assertEqual(counts['timeout'], 0 if expected else 1)

    def test_an_unknown_place_outcome_is_counted_and_stops_further_lookups(self):
        calls = []

        def lookup(name, timeout):
            calls.append(name)
            if name == 'b':
                raise pc.PlaceOutcomeUnknown('original place check outcome unknown')
            return [PALACE] if name == '故宫博物院' else []
        results, counts = pc.check(['故宫博物院', 'b', 'c', 'd'], lookup, clock=Clock(), now=NOW)
        self.assertEqual(calls, ['故宫博物院', 'b'])                       # never retried, nothing after it is started
        self.assertEqual((counts['matched'], counts['unknown'], counts['error']), (1, 3, 0))
        self.assertTrue(all(results[n] == pc.unverified(AT) for n in 'bcd'))
        self.assertEqual(len(counts['call_ms']), 2)
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            pc.audit('run-1', counts)
        self.assertIn('error=0 unknown=3', '\n'.join(logs.output))

    def test_what_the_worker_never_swallows_is_raised(self):
        from cj_agent.worker import _NEVER_SWALLOWED, _Stopped
        from cj_needs.revision_lease import LeaseUnavailable
        from cj_run.core import Denied
        from cj_usage.metered_exit import BudgetUnknown
        for error in (BudgetUnknown('original budget outcome unavailable'), BudgetUnknown('M4 original receipt unavailable'),
                      _Stopped(None), Denied('context invalid'), LeaseUnavailable('lease')):
            with self.subTest(error=type(error).__name__):
                self.assertIsInstance(error, _NEVER_SWALLOWED)

                def lookup(name, timeout):
                    raise error
                with self.assertRaises(type(error)):
                    pc.check(['故宫博物院', 'b'], lookup, clock=Clock(), now=NOW)
        self.assertTrue(issubclass(pc.PlaceOutcomeUnknown, BudgetUnknown))

    def test_a_lookup_that_overruns_its_timeout_stops_further_lookups(self):
        # The caller must use the timeout; if one call overruns anyway, nothing more is started.
        clock = Clock()

        def stuck(name, timeout):
            clock.now += 5
            return []
        results, counts = pc.check(['a', 'b'], stuck, clock=clock, now=NOW)
        self.assertEqual((counts['unverified'], counts['timeout'], counts['call_ms']), (1, 1, [5000]))

    def test_the_audit_line_has_counts_and_milliseconds_only(self):
        results, counts = pc.check(['故宫博物院'], lambda name, timeout: [PALACE], clock=Clock(), now=NOW)
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            pc.audit('run-1', counts)
        line = '\n'.join(logs.output)
        self.assertIn('LIO_PLACE_CHECK run_id=run-1 matched=1 unverified=0', line)
        self.assertIn('call_ms=0 skipped_generic=0', line)
        self.assertNotIn('故宫', line)


if __name__ == '__main__':
    unittest.main()
