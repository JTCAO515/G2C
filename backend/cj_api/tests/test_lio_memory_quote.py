"""Quote check and identifier check for memory candidates (R-1b #2666). Pure functions only: no wire, no store, no model."""
import random
import unittest

from cj_api.lio_memory_quote import has_identifier, identifier_kinds, locate, verified
from cj_api.text_numbers import fold_numbers

TURNS = (
    '我对花生过敏，帮我找家不辣的餐厅',
    '记住：我喜欢慢节奏的旅行。明天去哪？',
    'I prefer slow trips, and I am travelling with my mum (she is 78).',
    "We're vegetarian -- no meat at all, please!",
    '我们带着两个孩子，一个5岁，一个8岁。',
    '我不太能走楼梯，膝盖不好',
    '下周三到北京，住三晚',
)


class Quote(unittest.TestCase):
    def test_exact_and_folded_quotes_are_found(self):
        cases = (
            ('我对花生过敏', TURNS[0]), ('我喜欢慢节奏的旅行', TURNS[1]), ('I prefer slow trips', TURNS[2]),
            ('i PREFER slow trips', TURNS[2]), ('she is 78', TURNS[2]), ("we're vegetarian -- no meat", TURNS[3]),
            ('We’re vegetarian', TURNS[3]), ('一个5岁，一个8岁', TURNS[4]), ('一个５岁，一个８岁', TURNS[4]),
            ('5、8岁', '孩子分别5、8岁'), ('3,500米', '海拔3,500米'), ('每天走1.5公里', '我每天走1.5公里就累'),
            ('café', 'un cafe\u0301 noir'), ('cafe\u0301', 'un café noir'), ('½kg', '每天½kg水果'),
            ('预算500元', '预算 500 元'), ('я ем неострое', 'Я ем неострое!'), ('острое', 'я ем острое'),
            ('나는 땅콩', '나는 땅콩 알레르기가 있어요'), ('땅콩', '나는 땅콩알레르기'),   # Hangul: no word boundary inside
            ('ピーナッツ', '私はピーナッツアレルギーです'), ('स्वाद', 'स्वाद अच्छा है'),
            ('膝盖不好', TURNS[5]), ('我不太能走楼梯，膝盖不好', TURNS[5]), ('No, spicy is fine', 'No, spicy is fine!'), ('  喜欢慢节奏 ', TURNS[1]),
        )
        for quote, turn in cases:
            with self.subTest(quote=quote):
                self.assertTrue(verified(quote, turn))

    def test_spans_point_at_the_original_text(self):
        turn = TURNS[2]
        (start, end), = locate('PREFER slow', turn)
        self.assertEqual(turn[start:end], 'prefer slow')
        (start, end), = locate('不太能走楼梯， 膝盖', TURNS[5])
        self.assertEqual(TURNS[5][start:end], '不太能走楼梯，膝盖')
        self.assertEqual(len(locate('一个', TURNS[4])), 2)   # ambiguous quotes report every place
        self.assertEqual(locate('s', 'ß'), ())                   # half of an expansion is not a quote
        self.assertEqual(locate('ss', 'ß'), ((0, 1),))           # the whole of it is, once
        self.assertEqual(locate('strasse', 'Straße'), ((0, 6),))  # the whole expansion is, once
        (start, end), = locate('½kg', '每天½kg水果')
        self.assertEqual((start, end), (2, 5))
        (start, end), = locate('cafe\u0301', 'un café noir')
        self.assertEqual('un café noir'[start:end], 'café')

    def test_made_up_quotes_are_all_rejected(self):
        # The constructed set of #2666: a model that invents, merges, negates, translates or paraphrases is caught.
        made_up = (
            ('我对坚果过敏', TURNS[0]),                     # a different allergen
            ('我对花生不过敏', TURNS[0]),                   # negation added
            ('我不对花生过敏', TURNS[0]),
            ('对花生和虾过敏', TURNS[0]),                   # merged with something never said
            ('我喜欢快节奏的旅行', TURNS[1]),               # opposite value
            ('I like slow trips', TURNS[2]),                # paraphrase
            ('I prefer fast trips', TURNS[2]),
            ('she is 87', TURNS[2]),                        # digits swapped
            ('my mother is 78', TURNS[2]),
            ('we are vegan', TURNS[3]),
            ('我喜欢慢节奏的旅行', TURNS[2]),               # translation is not a quote
            ('I am allergic to peanuts', TURNS[0]),
            ('一个6岁', TURNS[4]),
            ('膝盖很好', TURNS[5]),
            ('我不能走楼梯', TURNS[5]),                     # dropped a qualifier in the middle
            ('住四晚', TURNS[6]),
            ('下周三到上海', TURNS[6]),
            ('，。！', TURNS[1]),                           # nothing left after folding
            ('', TURNS[1]),
            ('   ', TURNS[1]),
            (None, TURNS[1]),
            ('我对花生过敏', None),
            # punctuation between digits or letters still separates them; matches never start or end inside a word
            ('58岁', '孩子分别5、8岁'), ('走15公里', '每天走1.5公里'), ('she is 7', 'she is 78'), ('5岁', '15岁'),
            ('预算50', '预算500元'), ('2kg', '½kg'), ('vegetarian food', 'I eat non-vegetarian food'),
            ('we re vegetarian', "We're vegetarian"), ('78', 'she is 7、8'), ('1234', 'flight CA1234'),
            ('花生不过敏', '我吃花生？不！过敏'), ('s', 'ß'), ('f', 'ﬁ'),
            # the same in scripts other than Latin, and the marks themselves cannot be spelled out (second review)
            ('острое', 'я ем неострое'), ('вкусно', 'очень невкусно'), ('caf', 'café'), ('über', 'gegenüber'),
            ('花生|不|过敏', '我吃花生？不！过敏'), ('花生\x02不\x02过敏', '我吃花生？不！过敏'),
            ('no spicy food', 'No. Spicy food is fine'), ('vegetarian', 'non–vegetarian'),
            ('vegetarian', 'non\u00advegetarian'),
            ('स्वाद', 'खाना बेस्वाद है'), ('हारी', 'मैं मांसाहारी हूँ'), ('spicy', 'non‒spicy'),
            ('Mr Smith', 'Mr. Smith'),   # the cost of the full-stop rule: any dot between two words is a stop
            # stops (reminders 594): a quote never joins across a comma or other stop mark, in Chinese or English
            ('不辣', '不，辣的可以'), ('no spicy', 'No, spicy is fine'), ('不辣', '不、辣的也行'),
            ('我不太能走楼梯膝盖不好', TURNS[5]), ('一个５岁一个８岁', TURNS[4]), ('no meat please', "no meat, please"),
            ('5,8岁', '孩子分别5、8岁'),
        )
        for quote, turn in made_up:
            with self.subTest(quote=quote, turn=turn):
                self.assertFalse(verified(quote, turn))
                self.assertEqual(locate(quote, turn), ())

    def test_ellipsis_dash_and_colon_are_stops(self):
        # Reminders 654: an ellipsis, a dash or a colon is a stop like a comma (594); a quote that joins across one is
        # rejected, and one that carries a stop at the same place is found.
        rejected = (
            ('不辣', '不……辣的可以'), ('不辣的可以', '不……辣的可以'), ('不辣', '不...辣的可以'), ('不辣', '不…辣'),
            ('No spicy is fine', 'No — spicy is fine'), ('No spicy is fine', 'No—spicy is fine'),
            ('No spicy', 'No – spicy is fine'), ('No spicy', 'No - spicy is fine'), ('no spicy', 'no -- spicy'),
            ('不辣', '不——辣的可以'), ('不辣', '不—辣'), ('不辣', '不―辣'), ('不辣', '不⸺辣'),
            ("we're vegetarian no meat", TURNS[3]),
            ('不辣', '不：辣的可以'), ('不辣', '不:辣'), ('不辣', '不﹕辣'), ('no spicy', 'No: spicy is fine'),
            ('35 people', 'we are 3 - 5 people'), ('3 5 people', 'we are 3 — 5 people'),   # a range keeps its gap; an em dash stops
            # dashes written without space, several in a row, beside a tab, or between two Chinese characters (review)
            ('No spicy is fine', 'No--spicy is fine'), ('no spicy', 'no---spicy'), ('no spicy', 'no‐‐spicy'),
            ('不辣', '不--辣的可以'), ('vegetarian no meat', 'vegetarian--no meat'), ('No spicy', 'No\t-\tspicy'),
            ('不辣', '不-辣'), ('不辣', '不－辣'), ('不辣', '不〜辣'), ('北京上海', '北京-上海'),
            ('记住我喜欢慢节奏的旅行', TURNS[1]),
        )
        for quote, turn in rejected:
            with self.subTest(quote=quote, turn=turn):
                self.assertFalse(verified(quote, turn))
        found = (
            ('不……辣的可以', '不……辣的可以'), ('不，辣的可以', '不……辣的可以'), ('不...辣的可以', '不……辣的可以'),
            ('No — spicy is fine', 'No — spicy is fine'), ('No, spicy is fine', 'No — spicy is fine'),
            ('不——辣的可以', '不——辣的可以'), ('不：辣的可以', '不：辣的可以'), ('记住：我喜欢', TURNS[1]),
            ('辣的可以', '不……辣的可以'),
            ('non-vegetarian', 'I eat non-vegetarian food'), ('3-5天', '玩3-5天'),   # a hyphen alone joins, as before
            # between two digits a dash with space is a range, not a stop (reminders 674)
            ('3 - 5 people', 'we are 3 - 5 people'), ('3-5 people', 'we are 3 - 5 people'),
            ('3 – 5 people', 'we are 3-5 people'), ('3-5人', '我们3 – 5人'), ('3 -- 5 people', 'we are 3 -- 5 people'),
            ('No--spicy is fine', 'No--spicy is fine'), ('不--辣的可以', '不--辣的可以'), ('北京-上海', '北京-上海'),
            ('COVID-19', 'I had COVID-19 last year'), ('Wi-Fi', 'Is there Wi-Fi?'), ('2019-2020', 'in 2019 – 2020'),
        )
        for quote, turn in found:
            with self.subTest(quote=quote, turn=turn):
                self.assertTrue(verified(quote, turn))

    def test_a_colon_between_digits_is_part_of_the_number(self):
        for quote, turn in (('10:30出发', '明天10:30出发'), ('10:30出发', '明天10：30出发'), ('10：30', '明天10:30出发'),
                            ('比例1:2', '比例1:2'), ('3,500米', '海拔3,500米')):
            with self.subTest(quote=quote, turn=turn):
                self.assertTrue(verified(quote, turn))
        for quote, turn in (('1030出发', '明天10:30出发'), ('10:30', '10：：30'), ('10:30', '10: 30'),
                            ('3，500米', '海拔3,500米')):
            with self.subTest(quote=quote, turn=turn):
                self.assertFalse(verified(quote, turn))

    def test_every_form_of_a_stop_is_a_stop(self):
        # Full-width, small, vertical and compatibility forms, other scripts' marks and every line break (second review
        # of #2909): `不辣` never joins across any of them.
        marks = ('，', '、', '。', '．', '｡', '､', '；', '？', '！', '﹐', '﹑', '﹒', '﹔', '﹖', '﹗', '︐', '︑', '︒', '︔', '︕',
                 '︖', '‼', '⁉', '⁇', '\u037e', '\u2024', '‥', '…', '︙', '：', '﹕', '︓', '—', '―', '﹘', '︱', '⸺', '⸻',
                 '\n', '\r', '\r\n', '\x0b', '\x0c', '\x85', '\u2028', '\u2029', '،', '؛', '؟', '۔', '।', '॥',
                 ' ， ', '\u200b，\u200b', ' - ', ' – ', '\u3000—\u3000', '--', '---', '-', '－', '‐‐', '〜', '\t-\t')
        for mark in marks:
            with self.subTest(mark=repr(mark)):
                self.assertFalse(verified('不辣', '不' + mark + '辣'))
                self.assertTrue(verified('不' + mark + '辣', '不' + mark + '辣'))

    def test_random_edits_of_real_quotes_are_rejected(self):
        # Every one-character substitution or insertion of a letter or digit in a real quote is caught (fixed seed).
        rng = random.Random(2666)
        alphabet = '花生坚果虾不很慢快一二三四五六七八九0123456789abcdefghijklmnopqrstuvwxyz'
        checked = 0
        for turn in TURNS:
            for _ in range(40):
                start = rng.randrange(len(turn))
                end = min(len(turn), start + rng.randrange(3, 12))
                quote = turn[start:end]
                position = rng.randrange(len(quote) + 1)
                replacement = rng.choice(alphabet)
                edited = (quote[:position] + replacement + quote[position + 1:] if rng.random() < .5
                          else quote[:position] + replacement + quote[position:])
                plain = ''.join(c for c in edited.casefold() if c.isalnum())
                if len(plain) < 2 or plain in ''.join(c for c in turn.casefold() if c.isalnum()):
                    continue   # the edit left something the traveller did say (an independent, simpler fold)
                with self.subTest(turn=turn, edited=edited):
                    self.assertFalse(verified(edited, turn))
                checked += 1
        self.assertGreater(checked, 200)


class Identifier(unittest.TestCase):
    def test_identifiers_are_found(self):
        cases = (
            ('我的身份证号是11010519491231002X', {'id_card'}),
            ('身份证 110105 19491231 002x', {'id_card'}),
            ('1101 0519 4912 3100 2X', {'id_card'}),
            ('护照号E12345678', {'passport'}),
            ('passport: G 1234567', {'passport'}),
            ('my passport is AB1234567', {'passport'}),
            ('电话13800138000', {'phone'}),
            ('打 138-0013-8000 找我', {'phone'}),
            ('call me on +86 138 0013 8000', {'phone'}),
            ('my number is +44 20 7946 0958', {'phone'}),
            ('+1-415-555-0100 is my cell', {'phone'}),
            ('卡号4111111111111111', {'bank_card'}),
            ('card 4111 1111 1111 1111', {'bank_card'}),
            ('5500-0000-0000-0004', {'bank_card'}),
            ('6011111111111117', {'bank_card'}),
            ('２０２６-12-09 13800138000', {'phone'}),       # a date in front does not hide the phone
            ('身份证11010519491231002X，电话13800138000', {'id_card', 'phone'}),
            # brackets, national formats, dash and space variants (B2 of the first review)
            ('+1 (415) 555-0100', {'phone'}), ('(415) 555-0100', {'phone'}), ('+44 (0)20 7946 0958', {'phone'}),
            ('415-555-0100', {'phone'}), ('415.555.0100', {'phone'}), ('UK 07700 900123', {'phone'}),
            ('my phone is 415 555 0100', {'phone'}), ('138–0013–8000', {'phone'}), ('138—0013—8000', {'phone'}),
            ('138 - 0013 - 8000', {'phone'}), ('138  0013  8000', {'phone'}),
            ('138\u200b0013\u200b8000', {'phone'}), ('١٣٨٠٠١٣٨٠٠٠', {'phone'}), ('१३८००१३८०००', {'phone'}),
            ('card4111111111111111', {'bank_card'}), ('tel13800138000', {'phone'}), ('13800138000x', {'phone'}),
            ('3782 822463 10005', {'bank_card'}), ('378282246310005', {'bank_card'}),
            ('1 2 3 4 5 6 7 8 9 10 11 12 13 13800138000', {'phone'}),
            # foreign passports and IDs are caught by the word next to them
            ('Remember my passport number 123456789', {'passport'}), ('passport C01X00T47', {'passport'}),
            ('my passport is 12AB34567', {'passport'}), ('passport AB123456', {'passport'}),
            ('my passport: E1234567A', {'passport'}), ('身份证号110105194912310021', {'id_card'}),
            ('my ID is A123456789', {'id_card'}), ('座机 010-12345678', {'phone'}),
            ('借记卡卡号 6222 0212 3456 7890 123', {'bank_card'}),
            # deliberately wide
            ('确认号 HB12345678', {'passport'}),
            ('FR 06 12 34 56 78', {'phone'}), ('138\t0013\t8000', {'phone'}), ('0086 138 0013 8000', {'phone'}), ('HKID K123456(7)', {'id_card'}),
            # Traditional Chinese identifier keywords (#2666 P1-3)
            ('我的卡號是6222021234567890123', {'bank_card'}),
            ('我的銀行卡是6222021234567890123', {'bank_card'}),
            ('我的帳號是123456789012', {'bank_card'}),
            ('我的賬戶是123456789012', {'bank_card'}),
            ('我的账户是123456789012', {'bank_card'}),
            ('我的證件號是A123456789', {'id_card'}),
            ('我的身份證是110105194912310021', {'id_card'}),
            ('我的電話是415 555 0100', {'phone'}),
            ('我的手機是415 555 0100', {'phone'}),
            ('我的號碼是415 555 0100', {'phone'}),
            ('我的護照號是123456789', {'passport'}),
            # CJK inline separator folding on identifier keywords (#2666 R2 P1-2)
            ('我的電 話是415 555 0100', {'phone'}),
            ('我的電-話是415 555 0100', {'phone'}),
            ('我的手·機是415 555 0100', {'phone'}),
            ('我的电 话是415 555 0100', {'phone'}),
            ('我的身(份)證是110105194912310021', {'id_card'}),
            ('我的護/照號是123456789', {'passport'}),
        )
        for text, kinds in cases:
            with self.subTest(text=text):
                self.assertEqual(identifier_kinds(text), kinds)
                self.assertTrue(has_identifier(text))

    def test_ordinary_numbers_are_not_identifiers(self):
        fine = (
            '我们12月9日到，住3晚', '预算每天500元', 'I usually budget 800 CNY a day', '2026-12-09 到 2026-12-12',
            '航班CA1234，下午3点落地', '坐G1234次高铁', 'room 1208, floor 12', '孩子5岁和8岁，老人78岁',
            '订单号20261209', '预算 500 1000 2000 3000 4000', '1000 2000 3000 4000 5000', '1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16',
            '110105194912310021',                           # wrong check character, no word around it
            '我们订了 1302 1303 405 三间房', '1990 1995 2000 2005 2010 2015 2020', '19900101 302',
            '1000 2000 3000 4000 5000', '订单 202612091234567',
            'my phone battery died at 3pm', 'card games for kids',
            '3x 1500 1500 1500', '房费 2x 1999 2999 3999', '4x 1200 1200 1200', '4111X 1111 1111 1111', '411111111111X1',
            '预算 300 500 1000', '房间 302 305 1208', 'an excellent 1234567 day', 'my account not 123456 yet',
            'my passport expires 2027-05-01', '明天 2026-12-09 给酒店打电话',
            '4111111111111112',                             # fails Luhn
            '12345678901',                                  # 11 digits, not a mainland mobile
            '温度18度，湿度60%', '我想去798艺术区', 'IP 192.168.1.1', '海拔3,500米',
            '', None,
        )
        for text in fine:
            with self.subTest(text=text):
                self.assertEqual(identifier_kinds(text), frozenset())
                self.assertFalse(has_identifier(text))


class NeverRaises(unittest.TestCase):
    def test_random_text_never_raises(self):
        rng = random.Random(2666)
        alphabet = '0123456789 xX-.()+/,，。:：passportphone电话卡号身份证ABCDEFabc٠١٢３４\u200b\u00a0–'
        for _ in range(3000):
            text = ''.join(rng.choice(alphabet) for _ in range(rng.randrange(1, 60)))
            identifier_kinds(text)
            locate(text[:rng.randrange(1, 10)], text)

    def test_punctuation_put_between_two_letters_or_digits_is_caught(self):
        rng = random.Random(26662)
        checked = 0
        for turn in TURNS[2:4] + ('孩子分别5岁和18岁，预算每天1500元', 'I am allergic to peanuts and shellfish'):
            for _ in range(60):
                start = rng.randrange(len(turn) - 3)
                quote = turn[start:start + rng.randrange(4, 14)]
                inner = [i for i in range(1, len(quote)) if quote[i - 1].isascii() and quote[i - 1].isalnum()
                         and quote[i].isascii() and quote[i].isalnum()]
                if not inner:
                    continue
                at = rng.choice(inner)
                with self.subTest(turn=turn, quote=quote, at=at):
                    self.assertFalse(verified(quote[:at] + rng.choice('、,.·-/ ') + quote[at:], turn))
                checked += 1
        self.assertGreater(checked, 100)


class FoldNumbers(unittest.TestCase):
    def test_every_way_of_writing_a_digit_becomes_ascii_and_offsets_point_back(self):
        text = '电\u200b话：１３８\u00a0٠٠١٣–८०००\u2060'
        folded, offsets = fold_numbers(text)
        self.assertEqual(folded, '电话:138 0013-8000')
        self.assertEqual(len(folded), len(offsets))
        self.assertEqual([text[offset] for offset in offsets][:2], ['电', '话'])
        self.assertEqual(text[offsets[folded.index('8000')]], '८')
        self.assertEqual(fold_numbers(''), ('', []))


if __name__ == '__main__':
    unittest.main()
