"""#2626 Part 2: the timeline row follows the verdict stored with its own RUN, not the words or the current memory."""
from types import SimpleNamespace
import unittest

from cj_api.lio_dialogue_routes import _message
from cj_message.lio_context import FOLLOW_THIS_TURN


def answer(text, locale, effects):
    item = SimpleNamespace(message_id='m1', text='我的博物馆偏好存了吗' if locale == 'zh' else 'Is it saved?', locale=locale)
    state = SimpleNamespace(status='completed', text=text, effects=effects, draft_outcome=None)
    return _message(item, state)['answer']


class Row(unittest.TestCase):
    def test_two_runs_with_the_same_words_follow_their_own_verdicts(self):
        for locale, text, fixed in (('en', 'Your museum preference is now saved.', FOLLOW_THIS_TURN[1]),
                                    ('zh', '已将喜欢博物馆添加到你的偏好中。', FOLLOW_THIS_TURN[0])):
            with self.subTest(locale=locale):
                self.assertEqual(answer(text, locale, ('lio_memory_save_unproved.1:0',)), fixed)
                self.assertEqual(answer(text, locale, ()), text)

    def test_the_rest_of_the_answer_is_kept(self):
        self.assertEqual(answer('Sure. Your museum preference is now saved. Try the Capital Museum.', 'en',
                                ('lio_memory_save_unproved.1:1',)),
                         "Sure. I'll go with that in this chat. Try the Capital Museum.")


if __name__ == '__main__':
    unittest.main()
