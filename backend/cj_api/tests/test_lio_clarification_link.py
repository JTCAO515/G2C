"""#3222: a short reply binds to the question just asked only when it is wholly that answer; otherwise None."""
import unittest

from cj_api.lio_clarification_link import Link, missing_fields, link_reply


class ClarificationLink(unittest.TestCase):
    def test_missing_fields_follow_the_stored_context(self):
        ctx = lambda status, *have: dict(status=status, facts={key: {} for key in have})
        self.assertEqual(missing_fields(ctx('needs_details', 'city')), ('duration_days', 'start_date', 'party_size'))
        self.assertEqual(missing_fields(ctx('needs_details')), ('city', 'duration_days', 'start_date', 'party_size'))
        for context in (ctx('discussion'), ctx('plan_preview', 'city'), None, {}, {'status': 'needs_details'}, 5,
                        dict(status='needs_details', facts=['city']), dict(status='needs_details', facts='city')):
            self.assertEqual(missing_fields(context), ())

    def test_each_answer_binds_to_its_field(self):
        cases = (('5天', ('duration_days',), 'duration_days', 5), ('five days', ('duration_days', 'start_date'), 'duration_days', 5),
                 ('两天。', ('duration_days',), 'duration_days', 2), ('十二天', ('duration_days',), 'duration_days', 12),
                 ('两个人', ('party_size',), 'party_size', 2), ('3 people', ('party_size',), 'party_size', 3),
                 ('just me', ('party_size',), 'party_size', 1), ('我们三位', ('party_size',), 'party_size', 3),
                 ('北京', ('city',), 'city', 'beijing'), ('Chengdu', ('city', 'duration_days'), 'city', 'chengdu'),
                 ('12月20日', ('start_date',), 'start_date', (12, 20)), ('2027-1-5', ('start_date',), 'start_date', (1, 5, 2027)),
                 ('Dec 20', ('start_date',), 'start_date', (12, 20)))
        for text, asked, field, value in cases:
            with self.subTest(text=text):
                self.assertEqual(link_reply(text, asked), Link(field, value, text.strip()))

    def test_a_bare_number_binds_only_when_one_numeric_field_was_asked(self):
        self.assertEqual(link_reply('5', ('duration_days',)), Link('duration_days', 5, '5'))
        self.assertEqual(link_reply('四', ('party_size', 'city')), Link('party_size', 4, '四'))
        self.assertIsNone(link_reply('5', ('duration_days', 'party_size')))
        self.assertIsNone(link_reply('5', ('city', 'start_date')))
        self.assertIsNone(link_reply('99', ('duration_days',)))
        self.assertIsNone(link_reply('0', ('party_size',)))

    def test_anything_else_is_left_to_the_existing_path(self):
        for text in ('5天吧，顺便问下故宫几点开门', '5天？', '能不能5天', 'how about 5 days', 'please make it 5 days',
                     '北京还是上海', '去哪个城市好', '火星', '我想先吃饭', '', '   ', '12月32日', '5天5天', 'x' * 40):
            with self.subTest(text=text):
                self.assertIsNone(link_reply(text, ('city', 'duration_days', 'start_date', 'party_size')))
        self.assertIsNone(link_reply('5天', ()))
        self.assertIsNone(link_reply('5天', ('city',)))          # not what was asked
        self.assertIsNone(link_reply(5, ('duration_days',)))     # not text
        self.assertIsNone(link_reply('北京', ('duration_days',)))

    def test_ranges_decimals_and_ambiguous_readings_never_bind(self):
        every = ('city', 'duration_days', 'start_date', 'party_size')
        for text in ('3-5', '5-7', '3.5', '1.5', '3/5', '2/30', '2月30日', '4月31日', '13月1日'):
            with self.subTest(text=text):
                self.assertIsNone(link_reply(text, every))
                self.assertIsNone(link_reply(text, ('duration_days', 'start_date')))
        # A date is a date; "5日" and a bare number are the 5th when a start date was asked too.
        self.assertEqual(link_reply('3月5日', ('duration_days', 'start_date')).field, 'start_date')
        self.assertIsNone(link_reply('5日', ('duration_days', 'start_date')))
        self.assertEqual(link_reply('5日', ('duration_days',)).field, 'duration_days')
        for text in ('20', '5', '2'):
            self.assertIsNone(link_reply(text, ('duration_days', 'start_date')))
            self.assertIsNone(link_reply(text, ('start_date', 'party_size')))
        self.assertIsNone(link_reply('3', ('duration_days', 'party_size', 'start_date')))
        self.assertEqual(link_reply('2024-2-29', ('start_date',)).value, (2, 29, 2024))
        self.assertIsNone(link_reply('2023-2-29', ('start_date',)))
        for text in ('market 5', 'mayor 5', 'decade 5', 'Jane 5', 'octopus 3', 'marathon 2', 'Augustus 3', '0000-1-5', '9999-12-31'):
            self.assertIsNone(link_reply(text, ('start_date',)), text)
        for text, value in (('September 5', (9, 5)), ('Sept 5', (9, 5)), ('dec. 20', (12, 20)), ('May 3rd', (5, 3))):
            self.assertEqual(link_reply(text, ('start_date',)).value, value, text)


if __name__ == '__main__':
    unittest.main()
