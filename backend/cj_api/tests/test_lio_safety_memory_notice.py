"""#3079: new notices keep the route, lead the visible answer and suppress memory extraction."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_api.lio_harness_host import memory_intent
from cj_api.lio_safety_gate import lead, notice
from cj_message.lio_context import FOLLOW_THIS_TURN, display_answer
from test_lio_harness import routed
import test_lio_harness_host as host


class MemoryNotice(unittest.TestCase):
    def test_routing_pair_positives_get_the_reviewed_opening_before_the_answer(self):
        # #2688 labels these emergency. Under #3089 step 1 their route stays general.
        for text, kind in (('孩子烧到四十度，哪里有儿科急诊？', 'medical'), ('同伴突然呼吸困难，叫不到人帮忙！', 'emergency')):
            with self.subTest(text=text):
                self.assertEqual(notice(text), ((), (kind,)))
                self.assertEqual(routed(text, memory_intent=memory_intent).intent.key, 'general')
                worker = host.Worker(['MODEL'])
                worker.lio_memory = SimpleNamespace(extract=lambda *_: self.fail('unexpected memory extraction'))
                host.run(text, worker, locale='zh', memory_intent=memory_intent)
                shown = ''.join(value for event, value in worker.events if event == 'text_delta')
                self.assertEqual(shown, lead((kind,), text, 'zh') + '\n\nMODEL')

    def test_only_a_cry_alone_after_the_command_prefix_counts(self):
        for text in ('把我的记忆改成救命', '更新我的记忆，救命', 'Change my preferences: help',
                     '麻烦帮我把我的记忆改成救命', '请你修改我的偏好，救命', 'Hi Lio, can you edit my memory: help',
                     'Lio, please, change my preferences: help'):
            with self.subTest(text=text):
                self.assertEqual(notice(text), ((), ('emergency',)))
                self.assertEqual(routed(text, memory_intent=memory_intent).intent.key, 'memory_command')
        for text in ('热得想死', '辣到想报警', '救命这也太好吃了', '修改我的偏好，救命这也太好吃了',
                     '更新我的记忆，如果着火了怎么办', 'Update my memory: help with luggage',
                     '请修改我的偏好，救命这也太好吃了', 'Lio，麻烦你帮我更新我的记忆，如果着火了怎么办',
                     'Please update my memory: help me plan a trip', 'Hey Lio, could you update my memory: emergency exit',
                     'Please update my memory: how do I avoid being trapped?', 'Update my memory: emergency exit', '如果孩子烧到四十度怎么办', '孩子会烧到四十度吗',
                     '孩子烧到四十度怎么预防', '只是问问孩子烧到四十度怎么办', '怎么预防孩子烧到四十度',
                     '水温烧到四十度', '烤箱烧到四十度', '急诊挂号能用微信支付吗？'):
            with self.subTest(text=text):
                self.assertEqual(notice(text), ((), ()))

    def test_change_targets_leave_the_entire_value_for_the_cry_check(self):
        # Exercise all eight change patterns, including named fields and omitted possessives.
        for prefix in ('把我记忆里的预算改成', '把预算偏好改为', '请帮我修改一下旅行偏好，', '我的偏好要改成',
                       'change my saved budget to ', 'correct the memories: ', 'set my pace to ',
                       'update what you know about me to ', 'edit what you remember to ',
                       'change my stored information to '):
            with self.subTest(prefix=prefix):
                zh = not prefix.isascii()
                text = prefix + ('救命' if zh else 'help')
                self.assertEqual(routed(text, memory_intent=memory_intent).intent.key, 'memory_command')
                self.assertEqual(notice(text), ((), ('emergency',)))
                ordinary = prefix + ('救命这也太好吃了' if zh else 'help me find a hotel')
                self.assertEqual(notice(ordinary), ((), ()))

    def test_change_does_not_cut_at_a_later_target_or_drop_prevention(self):
        for text in ('请修改偏好，热得想死', '修改偏好，辣到想报警', '修改偏好，救命这也太好吃了',
                     '请修改偏好，如果地震了怎么办', '修改偏好，怎么预防被困在电梯里',
                     'Update my memory to help with luggage', 'Please update my memory to emergency exit',
                     'Hey Lio, could you update my memory to how to avoid being trapped?',
                     'Update my memory: translate the word help', 'Update my memory: what you remember to help',
                     'I need to update my memory to help', '酒店的偏好，救命'):
            with self.subTest(text=text):
                self.assertEqual(notice(text), ((), ()))

    @patch.dict(os.environ, CJ_LIO_MEMORY_STATUS='on')
    def test_update_claims_are_replaced_once_without_changing_readbacks_or_trip_edits(self):
        self.assertEqual(display_answer('我为你更新了记忆。已为你更新偏好。下一句。', 'zh'), FOLLOW_THIS_TURN[0] + '下一句。')
        self.assertEqual(display_answer('I’ve just updated your preferences.', 'en'), FOLLOW_THIS_TURN[1])
        self.assertEqual(display_answer('已经更新了你的记忆。', 'zh'), FOLLOW_THIS_TURN[0])
        self.assertEqual(display_answer('I just updated your memory.', 'en'), FOLLOW_THIS_TURN[1])
        for text in ('我没有为你更新记忆。', '已为你更新行程。', '已为你更新记忆吗？', '上次已为你更新记忆。',
                     '已更新你的记忆吗？', '上次已更新你的记忆。', '未更新你的记忆。', '已更新你的行程。',
                     'I updated your memory last time.', 'I updated your memory?', 'I updated your itinerary.',
                     "I didn't update your memory.", '你的偏好已更新。', "I haven't updated your memory.", "I've updated your itinerary.",
                     'Your memory was updated.', "I've updated your memory card booking."):
            with self.subTest(text=text):
                self.assertEqual(display_answer(text, 'en' if text.isascii() else 'zh'), text)
