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


class Counting(unittest.TestCase):
    """What is acted on and what is shown, with the store faked: the guard and the consent record decide."""

    def run_stop(self, items, consent=True):
        applied = []

        class Tx:
            def __enter__(self_):
                return self_

            def __exit__(self_, *exc):
                return False

            def lock_scope(self_):
                return 1

            def effective(self_, subject, context_id):
                return items

        repository = N(scope='s', transaction=Tx)
        host = N(credential=lambda: 'token', _owned=lambda token, work: work(None),
                 candidates=N(collection=N(_binding=lambda context, token: (repository, None, lambda stage: None))))
        worker = N(lio_memory=host, memory=N(capture=lambda binding: 'recaptured'), memory_history=False, memory_run='before')
        with mock.patch.dict(os.environ, {actions.SWITCH: 'on'}), \
                mock.patch('cj_memory_management.service.query_in_transaction', return_value=None), \
                mock.patch('cj_memory_management.service.apply_in_transaction',
                           side_effect=lambda memory, action, policy, before_change=None: applied.append(action.item_id)), \
                mock.patch('cj_message.lio_plan_memory.kept_item', side_effect=lambda command: command.visible), \
                mock.patch('cj_message.lio_plan_memory._consent_state', return_value=consent):
            sentence, listed = actions.handle(worker, N(run_id='run', scope='s'), N(kind='forget', locale='zh'),
                                              '别再用我的口味偏好')
        return sentence, listed, applied

    @staticmethod
    def item(item_id, slot, text, visible=True):
        return N(version=1, command=N(item_id=item_id, slot=slot, text=text, extent='long_term', source_version=1,
                                      visible=visible))

    def test_two_visible_are_listed_and_neither_is_touched(self):
        items = [self.item('a', 'diet.spicy', '我喜欢吃辣'), self.item('b', 'diet.taste', '我喜欢川菜')]
        self.assertEqual(self.run_stop(items),
                         (actions.REPLIES['several']['zh'] + '\n- 我喜欢吃辣\n- 我喜欢川菜', True, []))

    def test_with_memory_off_or_unreadable_none_of_their_words_are_shown(self):
        items = [self.item('a', 'diet.spicy', '我喜欢吃辣'), self.item('b', 'diet.taste', '我喜欢川菜')]
        for consent in (False, None):
            with self.subTest(consent=consent):
                self.assertEqual(self.run_stop(items, consent), (actions.REPLIES['several']['zh'], False, []))

    def test_a_guarded_item_is_not_counted_and_not_touched(self):
        items = [self.item('a', 'diet.spicy', '我喜欢吃辣'), self.item('b', 'diet.taste', 'guarded', visible=False)]
        self.assertEqual(self.run_stop(items), (actions.REPLIES['stopped']['zh'], False, ['a']))

    def test_only_guarded_items_read_as_none(self):
        items = [self.item('b', 'diet.taste', 'guarded', visible=False)]
        self.assertEqual(self.run_stop(items), (actions.REPLIES['none']['zh'], False, []))

    def test_a_remember_prefix_is_not_stored(self):
        self.assertEqual(actions.parse('change', '把我的住宿偏好改成记住我喜欢精品酒店'),
                         ('edit', ('lodging.style',), '我喜欢精品酒店'))


if __name__ == '__main__':
    unittest.main()
