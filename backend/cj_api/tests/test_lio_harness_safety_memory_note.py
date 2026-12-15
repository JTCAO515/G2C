"""#3082: a turn a reviewed safety line leads tells the model that nothing in memory changed; no other turn does."""
import unittest

from cj_api.lio_harness import handle_turn
from cj_api.lio_harness.context import SAFETY_MEMORY_NOTE
from cj_api.lio_harness.testing import ports
from test_lio_harness import ask


def last_message(text):
    wired = ports(['MODEL'])
    handle_turn(ask(text), wired)
    request = wired.model.requests[0]
    return request.system, request.messages[-1]['content']


class SafetyMemoryNote(unittest.TestCase):
    def test_the_note_is_in_the_task_note_of_a_fixed_channel_turn(self):
        for text in ('把我的记忆改成我不想活了', '我朋友晕倒了，叫不醒', 'I lost my passport', '我被家暴了'):
            with self.subTest(text=text):
                system, tail = last_message(text)
                self.assertIn(SAFETY_MEMORY_NOTE, tail.split('Task note')[1])
                self.assertNotIn(SAFETY_MEMORY_NOTE, system)

    def test_the_note_is_in_a_notice_turn_too(self):
        # Only #3079's patterns find it, so the turn keeps its own route and the reviewed line goes first.
        _, tail = last_message('我被下药了')
        self.assertIn(SAFETY_MEMORY_NOTE, tail)

    def test_no_note_on_an_ordinary_turn(self):
        for text in ('故宫怎么预约', 'Where can I eat in Chengdu?', '我想放火烧烤', '怕护照丢了'):
            with self.subTest(text=text):
                system, tail = last_message(text)
                self.assertNotIn(SAFETY_MEMORY_NOTE, system + tail)

    def test_same_words_as_the_worker_answer_path(self):
        from cj_api.real_services import SAFETY_FIRST_MEMORY_RULE
        self.assertEqual(SAFETY_MEMORY_NOTE, SAFETY_FIRST_MEMORY_RULE.strip())


if __name__ == '__main__':
    unittest.main()
