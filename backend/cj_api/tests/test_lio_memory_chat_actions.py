"""#2667: which messages the chat actions take. The writes are covered on PG by lio_memory_commands_pg."""
import os
from types import SimpleNamespace as N
import unittest
from unittest import mock

from cj_api import lio_memory_chat_actions as actions
from cj_message.lio_memory_commands import classify


class Parse(unittest.TestCase):
    def test_stop(self):
        for text, slots in (('别再用我的节奏偏好了', ('travel.pace',)), ('停用我的住宿偏好', ('lodging.style',)),
                            ('不要再用我的口味偏好', ('diet.taste', 'diet.spicy')),
                            ('stop using my pace preference', ('travel.pace',)),
                            ('Please stop using my hotel preference.', ('lodging.style',)),
                            ("don't use my budget preference", ('travel.budget',))):
            with self.subTest(text=text):
                self.assertEqual(actions.parse('forget', text), ('pause', slots, None))

    def test_delete_words_and_unnamed_targets_are_never_taken(self):
        for text in ('删除我的节奏偏好', '忘掉我的节奏偏好', '清除我的记忆', '清空我的偏好', '别再用我的记忆了', '停用我的记忆',
                     'delete my pace preference', 'forget my pace preference', 'erase my hotel preference',
                     'remove my budget preference', 'stop using my memories', 'forget everything about me',
                     '别再用我的节奏偏好，删掉它', 'stop using my pace preference and delete it'):
            with self.subTest(text=text):
                self.assertIsNone(actions.parse('forget', text))

    def test_change(self):
        for text, slot, new in (('把我的节奏偏好改成我喜欢快节奏的旅行', 'travel.pace', '我喜欢快节奏的旅行'),
                                ('把我的住宿偏好改为我喜欢精品酒店。', 'lodging.style', '我喜欢精品酒店'),
                                ('change my hotel preference to I prefer boutique hotels', 'lodging.style', 'I prefer boutique hotels')):
            with self.subTest(text=text):
                self.assertEqual(actions.parse('change', text), ('edit', (slot,), new))

    def test_a_new_value_the_pilot_rule_would_not_store_is_not_taken(self):
        for text in ('把我的节奏偏好改成随便', '把我的节奏偏好改成我喜欢精品酒店', '把我的口味偏好改成我吃素',
                     '把我的节奏偏好改成我喜欢快节奏的旅行，再订个酒店', '改一下我的记忆',
                     'change my pace preference to whatever', 'change my food preference to halal food',
                     'update my preferences'):
            with self.subTest(text=text):
                self.assertIsNone(actions.parse('change', text))

    def test_other_kinds_are_not_taken(self):
        for kind in ('list', 'remember', 'pause', 'resume'):
            self.assertIsNone(actions.parse(kind, '别再用我的节奏偏好了'))

    def test_the_messages_reach_this_module_as_the_right_command(self):
        for text, kind in (('别再用我的节奏偏好了', 'forget'), ('stop using my pace preference', 'forget'),
                           ('把我的节奏偏好改成我喜欢快节奏的旅行', 'change'),
                           ('change my hotel preference to I prefer boutique hotels', 'change')):
            with self.subTest(text=text):
                self.assertEqual(classify(text).kind, kind)


class Switch(unittest.TestCase):
    def test_only_on_is_on(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(actions.SWITCH, None)
            self.assertFalse(actions.enabled())
        for value, expected in (('on', True), ('off', False), ('1', False), ('', False)):
            with self.subTest(value=value), mock.patch.dict(os.environ, {actions.SWITCH: value}):
                self.assertIs(actions.enabled(), expected)

    def test_off_nothing_is_read_or_written(self):
        class Untouchable:
            def __getattr__(self, name):
                raise AssertionError('touched ' + name)
        with mock.patch.dict(os.environ, {actions.SWITCH: 'off'}):
            self.assertIsNone(actions.handle(Untouchable(), Untouchable(), N(kind='forget', locale='zh'), '别再用我的节奏偏好了'))


if __name__ == '__main__':
    unittest.main()
