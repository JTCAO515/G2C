"""#3325: the intake is told that a day without a digit is duration_days=1.

The six sentences below still got "For how many days?" after #3345, whose host rule only takes a whole-message match.
What the model returns cannot be asserted here; these pin the instruction, and that the host keeps a length of 1 quoted
from each of them.
"""
import unittest
from datetime import date
from types import SimpleNamespace

from cj_api.local_lio_national import intake_prompt
from test_lio_missing_duration import missing, parse


SENTENCES = (
    ('Plan a day in Shanghai for me and my wife.', 'Shanghai', 'a day'),
    ('Plan a full day in Shanghai for me, I love food.', 'Shanghai', 'a full day'),
    ('I want to spend a day in Shanghai. Can you plan it?', 'Shanghai', 'a day'),
    ('What should I do with a full day in Shanghai?', 'Shanghai', 'a full day'),
    ('帮我安排上海一整天，带两个孩子', '上海', '一整天'),
    ('我在上海有一天时间，帮我排一下', '上海', '一天'),
)


class OneDayPrompt(unittest.TestCase):
    def test_the_intake_is_told_how_to_read_one_day(self):
        for locale in ('en', 'zh'):
            system = intake_prompt(locale, [SimpleNamespace(question_day=date(2026, 12, 17))])
            self.assertIn('when the length of the requested plan is a day, a full day, one day, 一天 or 一整天, '
                          'return duration_days=1 and quote those exact words.', system)
            self.assertIn('state no length.', system)

    def test_a_quoted_length_of_one_is_kept(self):
        for text, city, quote in SENTENCES:
            with self.subTest(text=text):
                wire = missing(text, city)
                wire['duration_days'] = 1
                wire['field_sources'] = [ref for ref in wire['field_sources'] if ref['field'] != 'duration_days']
                wire['field_sources'].append(dict(field='duration_days', source_index=0, quote=quote))
                intake, _, facts = parse(wire, text)
                self.assertEqual(intake.duration_days, 1)
                self.assertEqual(facts['duration_days'], dict(value=1, sources=[dict(message_id='current', quote=quote)]))


if __name__ == '__main__':
    unittest.main()
