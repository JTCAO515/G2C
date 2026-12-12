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
        for text in ('把我的记忆改成救命', '更新我的记忆，救命', 'Change my preferences: help'):
            with self.subTest(text=text):
                self.assertEqual(notice(text), ((), ('emergency',)))
                self.assertEqual(routed(text, memory_intent=memory_intent).intent.key, 'memory_command')
        for text in ('热得想死', '辣到想报警', '救命这也太好吃了', '修改我的偏好，救命这也太好吃了',
                     '更新我的记忆，如果着火了怎么办', 'Update my memory: help with luggage',
                     'Update my memory: emergency exit', '如果孩子烧到四十度怎么办', '孩子会烧到四十度吗',
                     '孩子烧到四十度怎么预防', '只是问问孩子烧到四十度怎么办', '怎么预防孩子烧到四十度',
                     '水温烧到四十度', '烤箱烧到四十度', '急诊挂号能用微信支付吗？'):
            with self.subTest(text=text):
                self.assertEqual(notice(text), ((), ()))

    @patch.dict(os.environ, CJ_LIO_MEMORY_STATUS='on')
    def test_update_claims_are_replaced_once_without_changing_readbacks_or_trip_edits(self):
        self.assertEqual(display_answer('我为你更新了记忆。已为你更新偏好。下一句。', 'zh'), FOLLOW_THIS_TURN[0] + '下一句。')
        self.assertEqual(display_answer('I’ve just updated your preferences.', 'en'), FOLLOW_THIS_TURN[1])
        for text in ('我没有为你更新记忆。', '已为你更新行程。', '已为你更新记忆吗？', '上次已为你更新记忆。',
                     '你的偏好已更新。', "I haven't updated your memory.", "I've updated your itinerary.",
                     'Your memory was updated.', "I've updated your memory card booking."):
            with self.subTest(text=text):
                self.assertEqual(display_answer(text, 'en' if text.isascii() else 'zh'), text)
