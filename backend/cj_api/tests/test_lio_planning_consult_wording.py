"""#2807: fact questions the fence used to send back to planning because of a request word. Thanks after a question vouches for nothing."""
import unittest

from cj_api.lio_planning_consult import plain_fact_question


class Wording(unittest.TestCase):
    def check(self, expected, sentences):
        for text in sentences:
            with self.subTest(text=text):
                self.assertIs(plain_fact_question(text), expected)

    def test_thanks_does_not_vouch_for_an_edit(self):
        self.check(False, (
            '门票多少钱？晚饭换这家餐厅行吗？谢谢', '门票多少钱？谢谢，改成下午去吧', '门票多少钱？谢谢！换个酒店可以吗？',
            '改坐飞机多少钱？谢谢', '改坐飞机 多少钱？谢谢', '去乐山 门票多少钱？谢谢', '晚饭换火锅 门票多少钱？谢谢',
            '提前一天回 门票多少钱？🙏', 'Can I go to Leshan how much are tickets? Thanks!',
            '熊猫基地放在早上可以吗？谢谢', '能不能多玩一天？🙏',
            'Can we skip the zoo? Thanks', 'How much are tickets? Thanks, add it to day 2',
            'How much are tickets? Thanksgiving instead?', 'Could we stay longer? Thank you',
        ))

    def test_whole_questions_with_a_request_word(self):
        self.check(True, (
            "What's the weather like next week?", 'What\u2019s the weather like next week?', '高铁几点出发？',
            'Do we need passports for the high-speed train?', "What's the best way to get to Leshan?",
        ))

    def test_the_same_words_with_an_edit_stay_in_planning(self):
        self.check(False, (
            "What's the weather like next week? Move the zoo there", "What's the best way to get to Leshan instead?",
            "What's the best way to get to Leshan and add it to day 2?", '高铁几点出发？改早一点',
            '我们几点出发？', '几点出发比较好？', '高铁几点出发合适，能改到下午吗？',
            'Do we need passports for the high-speed train? Can we fly instead?', 'Do we need to go next week?',
            'What should we do next week?', "What's the best day to get to Leshan?", "What's the best way to get to Leshan-instead?",
            "What's the best way to get to LeshanInstead?",
        ))


if __name__ == '__main__':
    unittest.main()
