"""CJ_LIO_WISH_ITEMS_WIDE (off by default): the wider day-by-day wish rule, its per-account switch and its place in parse_flow."""
import json
import os
import unittest
from unittest.mock import patch

from cj_agent.lio_intake_optional_schema import OptionalIntake
from cj_api.lio_flow_intake import _drop_wide_wish_items, _drop_wish_items, _wide_wish, parse_flow
from cj_api.lio_wish_switch import wide_wishes_enabled
from cj_api.local_app import ISSUER, scope_for
from test_lio_empty_field_source import NullQuote, wish
from test_lio_planning_flow import original


class WideWishRule(unittest.TestCase):
    def test_the_hong_kong_shapes_are_wishes_under_the_wide_rule_only(self):
        for kind in ('intent', 'appointment', 'hotel'):
            item = wish('故宫和景山', '第一天故宫和景山', kind=kind, locked=False, detail_refs=[dict(source_index=1, quote='直接出方案')])
            with self.subTest(kind=kind):
                self.assertTrue(_wide_wish(item))
                if kind != 'intent':
                    self.assertEqual(_drop_wish_items([dict(item)]), 0)        # the narrow rule of #2123 keeps them
        self.assertEqual(_drop_wide_wish_items([wish('颐和园', '第二天颐和园', kind='appointment', locked=False)]), 1)

    def test_a_real_arrangement_is_never_a_wish(self):
        for changes in (dict(locked=True), dict(start_time='09:00'), dict(start_place='东门'), dict(start_date='2026-12-20'),
                        dict(booking_evidence=dict(status='booked', source_index=0, quote='x')), dict(kind='transport')):
            with self.subTest(changes=changes):
                self.assertFalse(_wide_wish(wish('故宫', '第一天故宫', **{**dict(kind='appointment', locked=False), **changes})))
        self.assertFalse(_wide_wish(wish('故宫', '故宫', kind='appointment', locked=False)))        # no day prefix
        self.assertFalse(_wide_wish(wish('故宫', '第一天故宫', kind='appointment', locked=False,
                                         detail_refs=[dict(source_index=1, quote='上午九点')])))   # a later clock
        self.assertFalse(_wide_wish('?'))


class Switch(unittest.TestCase):
    def test_off_unless_exactly_one_and_the_list_narrows_it(self):
        named, other = scope_for(ISSUER, 'named-account'), scope_for(ISSUER, 'other-account')
        with patch.dict(os.environ, {}, clear=False):
            for name in ('CJ_LIO_WISH_ITEMS_WIDE', 'CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON'):
                os.environ.pop(name, None)
            self.assertFalse(wide_wishes_enabled(named))
        with patch.dict(os.environ, {'CJ_LIO_WISH_ITEMS_WIDE': 'on'}):
            self.assertFalse(wide_wishes_enabled(named))
        with patch.dict(os.environ, {'CJ_LIO_WISH_ITEMS_WIDE': '1'}):
            os.environ.pop('CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON', None)
            self.assertTrue(wide_wishes_enabled(other))                    # no list: everybody
            with patch.dict(os.environ, {'CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON': '["named-account"]'}):
                self.assertTrue(wide_wishes_enabled(named))
                self.assertFalse(wide_wishes_enabled(other))
            for closed in ('[]', 'not json', '{"a":1}', '[1]', '[""]', 'null', '[' * 100000):
                with patch.dict(os.environ, {'CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON': closed}):
                    self.assertFalse(wide_wishes_enabled(named), closed[:20])
        with patch.dict(os.environ, {'CJ_LIO_WISH_ITEMS_WIDE': '0', 'CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON': '["named-account"]'}):
            self.assertFalse(wide_wishes_enabled(named))


class InParseFlow(unittest.TestCase):
    TEXT = NullQuote.TEXT

    def run_parse(self, wide):
        value = NullQuote().logged()
        value['fixed_items'] = [wish('故宫和景山', '第一天故宫和景山', kind='appointment', locked=False,
                                     detail_refs=[dict(source_index=0, quote='第一天故宫和景山')]),
                                wish('颐和园', '第二天颐和园', kind='hotel', locked=False)]
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            try:
                parse_flow(json.dumps(value), (original(self.TEXT),), (), 'current', None, schema=OptionalIntake, wide_wishes=wide)
            except Exception:
                pass                                           # a later check may refuse the rest of the fixture; the log is what matters
        return logs.output

    def test_default_keeps_the_items_and_the_wide_rule_drops_them_with_one_log_line(self):
        off = self.run_parse(False)
        self.assertFalse(any('WIDE_WISH_ITEMS_DROPPED' in line for line in off))
        on = self.run_parse(True)
        line, = [line for line in on if 'LIO_INTAKE_WIDE_WISH_ITEMS_DROPPED' in line]
        self.assertIn('count=2', line)
        self.assertFalse(any(word in line for word in ('故宫', '颐和园', '第一天')))
