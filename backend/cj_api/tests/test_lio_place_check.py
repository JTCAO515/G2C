"""CJ_LIO_PLACE_CHECK (off by default): switch, name matching, time budget and degradation of the place check module."""
import json
import os
import unittest
from unittest.mock import patch

from cj_api import lio_place_check as pc
from cj_api.local_app import ISSUER, scope_for

PALACE = dict(id='B000A8UIN8', name='故宫博物院', location='116.397026,39.918058', address='景山前街4号')
SUMMER = dict(id='B000A7O1CU', name='颐和园(东宫门)', location='116.275179,39.999617', address='新建宫门路19号')


class Clock:
    def __init__(self, step=0.0):
        self.now, self.step = 0.0, step

    def __call__(self):
        value = self.now
        self.now += self.step
        return value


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

    def test_a_matched_place_has_the_structured_shape_and_an_incomplete_candidate_is_not_matched(self):
        place = pc.matched(PALACE)
        self.assertEqual(place, dict(state='matched', amap_id='B000A8UIN8', name_zh='故宫博物院',
                                     coordinate=dict(raw='116.397026,39.918058', longitude='116.397026',
                                                     latitude='39.918058', crs='GCJ-02'), address='景山前街4号'))
        for broken in (dict(PALACE, location='116.39'), dict(PALACE, location=None), dict(PALACE, id=''), dict(PALACE, name=7)):
            self.assertIsNone(pc.matched(broken))
        self.assertIsNone(pc.matched(dict(PALACE, address='  '))['address'])       # a blank address is no address
        self.assertEqual(pc.unconfirmed(), dict(state='unconfirmed', amap_id=None, name_zh=None, coordinate=None, address=None))


class Check(unittest.TestCase):
    def test_matched_unconfirmed_and_every_failure_degrade_without_raising(self):
        calls = []

        def lookup(name, timeout):
            calls.append((name, round(timeout, 3)))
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
            raise RuntimeError('provider error that must not escape')
        names = ['故宫博物院', '颐和园', '故宫博物院', '一家小店', '额度', '熔断', '坏', '', None]
        results, counts = pc.check(names, lookup, clock=Clock())
        self.assertEqual(results['故宫博物院']['amap_id'], 'B000A8UIN8')
        self.assertEqual(results['颐和园']['state'], 'matched')
        for name in ('一家小店', '额度', '熔断', '坏'):
            self.assertEqual(results[name], pc.unconfirmed(), name)
        self.assertEqual([c[0] for c in calls], ['故宫博物院', '颐和园', '一家小店', '额度', '熔断', '坏'])   # once per name, in order
        self.assertEqual({k: counts[k] for k in ('matched', 'unconfirmed', 'quota', 'guard', 'error', 'timeout')},
                         dict(matched=2, unconfirmed=1, quota=1, guard=1, error=1, timeout=0))

    def test_the_budget_bounds_the_whole_check_and_each_call_gets_the_time_left(self):
        clock = Clock()
        given = []

        def slow(name, timeout):
            given.append(round(timeout, 2))
            clock.now += 0.5                                             # every search takes half a second
            return [PALACE] if name == '故宫博物院' else []
        results, counts = pc.check(['故宫博物院', 'b', 'c', 'd', 'e'], slow, clock=clock)
        self.assertEqual(given, [1.2, 0.7])                              # the third would start with 0.2 s left: not started
        self.assertEqual(counts['timeout'], 3)
        self.assertEqual(results['故宫博物院']['state'], 'matched')
        self.assertTrue(all(results[n] == pc.unconfirmed() for n in 'bcde'))
        self.assertEqual(counts['elapsed_ms'], 1000)

    def test_the_audit_line_has_counts_only(self):
        results, counts = pc.check(['故宫博物院'], lambda name, timeout: [PALACE], clock=Clock())
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            pc.audit('run-1', counts)
        line = '\n'.join(logs.output)
        self.assertIn('LIO_PLACE_CHECK run_id=run-1 matched=1 unconfirmed=0', line)
        self.assertNotIn('故宫', line)


if __name__ == '__main__':
    unittest.main()
