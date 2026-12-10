"""The card catalogue (#2836, U-1): every card is checked by code, a bad one is dropped alone and the text stays."""
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'backend' / 'cj_api'))

from cj_api.lio_harness import cards, failure  # noqa: E402
from cj_api.lio_harness.compose import compose  # noqa: E402
from cj_api.lio_harness.data import ShowCard  # noqa: E402

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / 'lio_card_catalog.schema.v1.json').read_text(encoding='utf-8'))
EXAMPLES = json.loads((HERE / 'lio_card_examples.v1.json').read_text(encoding='utf-8'))


def _values(card):
    return {key: value for key, value in card.items() if key != 'kind'}


@dataclass(frozen=True)
class _Card:
    kind: str
    values: dict


class CatalogueTest(unittest.TestCase):
    def test_every_kind_has_valid_and_invalid_examples(self):
        valid = {example['card']['kind'] for example in EXAMPLES['valid']}
        invalid = {example['card']['kind'] for example in EXAMPLES['invalid']}
        self.assertEqual(valid, set(cards.KINDS))
        self.assertLessEqual(set(cards.KINDS), invalid)
        self.assertEqual(EXAMPLES['version'], cards.VERSION)

    def test_valid_examples_pass_code_and_schema(self):
        validator = Draft202012Validator(SCHEMA)
        for example in EXAMPLES['valid']:
            with self.subTest(example['id']):
                self.assertEqual(cards.check(example['card']['kind'], _values(example['card'])), ())
                self.assertEqual(list(validator.iter_errors(example['card'])), [])

    def test_invalid_examples_fail_with_their_code(self):
        validator = Draft202012Validator(SCHEMA)
        for example in EXAMPLES['invalid']:
            with self.subTest(example['id']):
                problems = cards.check(example['card'].get('kind'), _values(example['card']))
                self.assertEqual(problems[:1], (example['code'],))
                schema_errors = list(validator.iter_errors(example['card']))
                if example.get('code_only'):
                    self.assertEqual(schema_errors, [], 'the schema cannot see this rule; say so in the doc, not here')
                else:
                    self.assertNotEqual(schema_errors, [])

    def test_schema_and_table_name_the_same_fields(self):
        for branch in SCHEMA['oneOf']:
            kind = branch['properties']['kind']['const']
            row = cards.KINDS[kind]
            self.assertEqual(set(branch['properties']) - {'kind'}, {field.name for field in row.fields})
            self.assertEqual(set(branch['required']) - {'kind'}, {field.name for field in row.fields if field.required})
            for field in row.fields:
                if field.rule == 'masked':
                    continue  # no length on the traveler's own words
                prop = branch['properties'][field.name]
                self.assertEqual((prop['items'] if field.rule == 'lines' else prop)['maxLength'], field.max_chars, field.name)

    def test_driver_fields_follow_the_output_contract(self):
        try:
            from cj_api.lio_harness import contracts
        except ImportError:  # contracts.py lands with #2861
            return
        self.assertEqual({field.name for field in cards.KINDS['driver'].fields}, set(contracts.DRIVER_FIELDS))

    def test_the_ask_card_never_fails_for_a_real_message(self):
        # The ask_card tier says "show the card below": its card must go out for any message the traveler can send.
        class Request:
            locale = 'en'

        class Intent:
            key = 'city_transport'

        class Route:
            intent = Intent

        for text in ('How do I get to the Bund?', '外滩怎么走？\n我在南京东路。\t谢谢', '护照号 E12345678，电话 138 1234 5678，邮件 a@b.co',
                     '😀🇨🇳 where is the 地铁 exit?', 'x' * 50000, '   leading and trailing spaces   ',
                     '出口\u3000在哪', 'gate\u00a0B\u202fplease', 'line one\r\nline two', '👨\u200d👩\u200d👧 family ticket?',
                     '🏳️\u200d🌈 🏴\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f', 'zero\u200bwidth\ufeffbom',
                     'new emoji \U0001FAE9\u0378', 'ｐａｓｓｐｏｒｔ Ｅ１２３４５６７８', '\u202eRTL override'):
            Request.text = text
            card = failure.ask_card(Request, Route)
            with self.subTest(text[:20]):
                self.assertEqual(cards.check(card.kind, cards.values_of(card)), ())
        for key, zh in failure.CARD_ZH.items():
            for gloss in failure.CARD_GLOSS.values():
                self.assertEqual(cards.check('ask', dict(zh=zh, gloss=gloss)), (), key)


class AskCardLineTest(unittest.TestCase):
    def test_the_line_points_at_nothing_the_other_person_cannot_see(self):
        """#2934: the other person sees `zh` only; `original` (the traveler's own words) is the traveler's side (UI-2,
        12-09). So no fixed line says the question is below or on the phone, and each fits the catalogue."""
        from cj_api.lio_harness.contracts import CATEGORY_WORDS
        limit = next(field for field in cards.KINDS['ask'].fields if field.name == 'zh').max_chars
        words = {word for group in CATEGORY_WORDS.values() for word in group}
        for key, zh in failure.CARD_ZH.items():
            with self.subTest(key):
                self.assertFalse([word for word in ('下面', '下方', '以下', '写在', '手机上', '屏幕') if word in zh])
                self.assertLessEqual(len(zh), limit)
                self.assertFalse([word for word in words if word.lower() in zh.lower()])
                self.assertEqual(cards.check('ask', dict(zh=zh, gloss=failure.CARD_GLOSS['en'])), ())
        for example in EXAMPLES['valid']:
            if example['card']['kind'] == 'ask':
                self.assertNotIn('下面', example['card']['zh'], example['id'])

    def test_the_reply_text_reads_the_same_with_or_without_the_card(self):
        """M request (12-10): an older App does not read the ask card (`rich.show`, LIO-answer-rich.2 only), and the reply
        text is written before it is known which App reads it. So the ask_card tier's text never points at the card: it
        says what the traveler can do themselves."""
        for language, text in failure.ASK_LEAD.items():
            with self.subTest(language):
                self.assertFalse([word for word in ('卡', '下面', '下方', '以下', 'card', 'below', 'above')
                                  if word in text.lower()], text)
        self.assertEqual(set(failure.ASK_LEAD), {'zh', 'en'})


class SchemaFollowsCodeTest(unittest.TestCase):
    def test_every_card_the_code_lets_through_passes_the_schema(self):
        # The App will read with this schema: a card the server sends must never fail it.
        validator = Draft202012Validator(SCHEMA)
        words = ['\u3164', '\u2800', '\u0301', '\U000e0100', '🏴\U000e0070\U000e0061\U000e0079\U000e007f', '\u200d', '\ufe0f', '\U000e0061', '外\ufffe', '🏴\U000e0067\U000e007f', '🏴\U000e0067', '外滩', '', ' 外滩', '外滩 ', '外 滩', '外\u200b滩', '👨\u200d👩\u200d👧', 'x' * 40, 'x' * 41, '外\u3000滩', '\u0378', 'a\tb']
        urls = ['https://www.gov.cn/', 'https://www.gov.cn', 'https://www.gov.cn?x=1', 'https://www.gov.cn#a', 'https://WWW.gov.cn/',
                'https://www.gov.cn:443/a b', 'https://www.gov.cn:0/', 'https://a-b.gov.cn/x', 'https://-a.gov.cn/', 'https://gov.xn--fiqs8s/',
                'https://www.gov.cn:65536/', 'https://www.gov.cn/\u4e2d', 'https://www.gov.cn:/', 'https://www.gov.cn:/a',
                'https://www.gov.cn:000443/', 'https://www.gov.cn:443/', 'https://www.gov.cn:４４３/']
        dates = ['2026-12-01', '2026-02-30', '1999-12-31', '2100-01-01', '２０２６-１２-０１', '2026-1-01']
        candidates = []
        for word in words:
            candidates += [dict(kind='driver', destination_zh='外滩', landmark=word), dict(kind='ask', zh=word or '好', gloss='g', original=word),
                           dict(kind='steps', steps=['坐地铁', word]), dict(kind='driver', destination_zh=word)]
        candidates += [dict(kind='source', title='t', url=url, observed_at=date) for url in urls for date in dates]
        passed = 0
        for card in candidates:
            if cards.check(card['kind'], _values(card)) == ():
                passed += 1
                with self.subTest(card=card):
                    self.assertEqual(list(validator.iter_errors(card)), [])
        self.assertGreater(passed, 10)


class KeepTest(unittest.TestCase):
    def test_a_bad_card_is_dropped_alone_and_the_text_stays(self):
        good = ShowCard('ask', '您好！', 'Show this card.', 'Where is exit A?')
        bad = _Card('source', dict(title='t', url='http://example.com/', observed_at='2026-12-01'))
        trace = {}
        reply = compose('The answer text.', show=(bad, good), conservative=True, trace=trace)
        self.assertEqual(reply.text, 'The answer text.')
        self.assertEqual(reply.cards, (good,))
        self.assertEqual(trace['show_dropped'], [dict(kind='source', codes=['card:url:url'])])

    def test_every_card_bad_leaves_plain_text(self):
        trace = {}
        reply = compose('Plain.', show=(ShowCard('ask', '', 'g'),), trace=trace)
        self.assertEqual((reply.text, reply.cards), ('Plain.', ()))
        self.assertEqual(trace['show_dropped'][0]['codes'], ['card:blank:zh'])

    def test_no_trace_entry_when_nothing_is_dropped(self):
        trace = {}
        compose('t', show=(ShowCard('ask', '您好', 'g'),), trace=trace)
        compose('t', trace=trace)
        self.assertNotIn('show_dropped', trace)

    def test_unknown_kind_duplicates_and_overflow(self):
        steps = _Card('steps', dict(steps=['a', 'b']))
        driver = _Card('driver', dict(destination_zh='外滩'))
        source = _Card('source', dict(title='t', url='https://www.gov.cn/', observed_at='2026-12-01'))
        ask = ShowCard('ask', '您好', 'g')
        kept, dropped = cards.keep((_Card('business', dict(name='x')), ask, ask, steps, driver, source))
        self.assertEqual(kept, (ask, steps, driver, source))  # one of each kind always fits
        self.assertEqual(dropped, [('business', ('card:unknown_kind',)), ('ask', ('card:duplicate_kind',))])
        saved = cards.MAX_CARDS
        try:
            cards.MAX_CARDS = 2
            self.assertEqual(cards.keep((ask, steps, driver))[1], [('driver', ('card:too_many',))])
        finally:
            cards.MAX_CARDS = saved

    def test_an_unreadable_card_is_dropped(self):
        kept, dropped = cards.keep((object(),))
        self.assertEqual((kept, dropped[0][1]), ((), ('card:unreadable',)))

    def test_the_conservative_ask_tier_goes_through_compose(self):
        # turn.py passes the trace; a good ask card is kept as before (test_lio_harness pins the whole turn).
        card = ShowCard('ask', failure.CARD_ZH['general'], failure.CARD_GLOSS['zh'], '请问厕所在哪里？')
        self.assertEqual(compose('', show=(card,), conservative=True, trace={}).cards, (card,))


class TableTest(unittest.TestCase):
    def test_validate_rejects_a_bad_table(self):
        saved = dict(cards.KINDS)
        try:
            for broken in (cards.Kind('x', (cards.Field('a', False, 5),), ''),
                           cards.Kind('x', (cards.Field('a', True, 5), cards.Field('a', True, 5)), ''),
                           cards.Kind('x', (cards.Field('a', True, 0),), ''),
                           cards.Kind('x', (cards.Field('a', True, 5, 'masked'),), ''),
                           cards.Kind('x', (cards.Field('a', True, 5, 'html'),), '')):
                cards.KINDS.clear()
                cards.KINDS.update(x=broken)
                with self.assertRaises(ValueError):
                    cards.validate()
        finally:
            cards.KINDS.clear()
            cards.KINDS.update(saved)
        cards.validate()


if __name__ == '__main__':
    unittest.main()
