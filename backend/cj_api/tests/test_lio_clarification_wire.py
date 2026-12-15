"""#3222: CJ_LIO_CLARIFICATION_LINK fills only a MISSING length from the traveler's whole reply to the days question."""
import json
import os
import unittest
from unittest.mock import patch

from cj_api.lio_clarification_link import KEY, SWITCH, asked_marker, enabled, linked_days
from test_lio_planning_flow import context, flow, original, run

ASKED = dict(authority='none', status='needs_details', facts={}, nonplanning_message_ids=[],
             **asked_marker('prior-0', ('duration_days',)))


class ClarificationWire(unittest.TestCase):
    def test_the_switch_is_off_unless_exactly_one(self):
        self.assertFalse(enabled(environ={}))
        self.assertFalse(enabled(environ={SWITCH: '0'}))
        self.assertTrue(enabled(environ={SWITCH: '1'}))
        with self.assertLogs('cj_usage.audit', 'WARNING') as logs:
            for bad in ('on', 'true', '2', ' 1', ''):
                self.assertFalse(enabled(environ={SWITCH: bad}))
        self.assertEqual(len(logs.output), 5)

    def test_only_the_marker_of_the_message_right_before_binds(self):
        self.assertEqual(linked_days(ASKED, '5天', 'prior-0').value, 5)
        self.assertEqual(linked_days(ASKED, '5', 'prior-0').value, 5)
        self.assertIsNone(linked_days(ASKED, '5天', 'prior-1'))     # copied forward past another message
        self.assertIsNone(linked_days(ASKED, '5天', None))
        for previous in (None, {}, dict(status='needs_details', facts=dict(city={})),
                         dict(ASKED, **{KEY: dict(message_id='prior-0', fields=['start_date'])}),
                         dict(ASKED, **{KEY: dict(message_id='prior-0', fields=['duration_days', 'party_size'])}),
                         dict(ASKED, **{KEY: dict(message_id='prior-0', fields=['duration_days'], extra=1)}),
                         dict(ASKED, **{KEY: 'prior-0'}), dict(ASKED, **{KEY: None})):
            self.assertIsNone(linked_days(previous, '5天', 'prior-0'), previous)
        for text in ('5天吧，顺便问下故宫几点开门', '北京', '两个人', '3-5', '？', '8日号'):
            self.assertIsNone(linked_days(ASKED, text, 'prior-0'))

    def asked(self, first, city, locale, *, on=True):
        wire = flow(first, city=city, days=None, intent='plan', questions=('duration_days',),
                    reply='想玩几天？' if locale == 'zh' else 'How many days would you like?')
        wire.update(planning_request_index=0, needs_tools=False)
        with patch.dict(os.environ, {SWITCH: '1'} if on else {}, clear=False):
            if not on:
                os.environ.pop(SWITCH, None)
            previous = context(run(wire, first, locale=locale)[1])
        self.assertEqual(previous['status'], 'needs_details')
        self.assertEqual(KEY in previous, on)       # off: the stored context is what it always was
        for item in previous['facts'].values():
            for reference in item['sources']:
                reference['message_id'] = 'prior-0'
        if on:
            self.assertEqual(previous[KEY], dict(message_id='national-message', fields=['duration_days']))
            previous[KEY]['message_id'] = 'prior-0'
        return previous

    def follow_up(self, first, last, city, locale, *, on, previous_on=None):
        previous = self.asked(first, city, locale, on=on if previous_on is None else previous_on)
        wire = flow(last, city=None, days=None, intent='plan', index=1, questions=('duration_days',),
                    reply='想玩几天？' if locale == 'zh' else 'How many days would you like?')
        wire.update(planning_request_index=0, needs_tools=False)
        with patch.dict(os.environ, {SWITCH: '1'} if on else {}, clear=False):
            if not on:
                os.environ.pop(SWITCH, None)
            places = ('故宫博物院', '颐和园', '天坛公园', '长城', '胡同') if locale == 'zh' else ('Forbidden City', 'Summer Palace', 'Temple of Heaven', 'Great Wall', 'Hutong')
            days = [dict(day_index=i, activities=[dict(place_name=name, verb='visit', period='morning')]) for i, name in enumerate(places, 1)]
            return run(wire, last, turns=(original(first), original(last)), previous=previous, locale=locale,
                       discussion_output=json.dumps(dict(answer='...', days=days)))

    def test_a_reply_the_model_left_without_a_length_is_filled_when_the_switch_is_on(self):
        for first, last, city, locale, days in (('去成都', '5天', '成都', 'zh', 5), ('Go to Chengdu', 'Five days', 'Chengdu', 'en', 5)):
            with self.subTest(locale=locale):
                with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                    published, events, lookups, _ = self.follow_up(first, last, city, locale, on=True)
                state = context(events)
                self.assertEqual((published, state['status']), ([], 'plan_preview'))
                self.assertEqual(state['facts']['duration_days']['value'], days)
                self.assertEqual(state['facts']['duration_days']['sources'], [dict(message_id='national-message', quote=last)])
                self.assertIn('LIO_CLARIFICATION_LINKED', ' '.join(logs.output))
                self.assertEqual(len(lookups), 1)

    def test_switch_off_or_not_the_whole_reply_changes_nothing(self):
        for first, last, city, locale, on in (('去成都', '5天', '成都', 'zh', False),
                                              ('去成都', '5天，顺便问下故宫几点开门', '成都', 'zh', True),
                                              ('去成都', '北京', '成都', 'zh', True)):
            with self.subTest(last=last, on=on):
                published, events, lookups, _ = self.follow_up(first, last, city, locale, on=on)
                state = context(events)
                self.assertEqual((published, state['status'], lookups), ([], 'needs_details', []))
                self.assertNotIn('duration_days', state['facts'])

    def test_a_context_stored_while_the_switch_was_off_has_no_marker_and_never_binds(self):
        published, events, lookups, _ = self.follow_up('去成都', '5天', '成都', 'zh', on=True, previous_on=False)
        state = context(events)
        self.assertEqual((published, state['status'], lookups), ([], 'needs_details', []))
        self.assertNotIn('duration_days', state['facts'])

    def test_a_message_the_model_already_used_for_another_field_is_not_also_the_length(self):
        first, last = '去成都', '5'
        previous = self.asked(first, '成都', 'zh')
        wire = flow(last, city=None, days=None, party=5, intent='plan', index=1, questions=('duration_days',), reply='想玩几天？')
        wire.update(planning_request_index=0, needs_tools=False)
        with patch.dict(os.environ, {SWITCH: '1'}):
            _, events, _, _ = run(wire, last, turns=(original(first), original(last)), previous=previous, locale='zh')
        self.assertNotIn('duration_days', context(events)['facts'])


if __name__ == '__main__':
    unittest.main()
