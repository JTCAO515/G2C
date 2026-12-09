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
                     '😀🇨🇳 where is the 地铁 exit?', 'x' * 3990, '   leading and trailing spaces   '):
            Request.text = text
            card = failure.ask_card(Request, Route)
            with self.subTest(text[:20]):
                self.assertEqual(cards.check(card.kind, cards.values_of(card)), ())
        for key, zh in failure.CARD_ZH.items():
            for gloss in failure.CARD_GLOSS.values():
                self.assertEqual(cards.check('ask', dict(zh=zh, gloss=gloss)), (), key)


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
        self.assertEqual(kept, (ask, steps, driver))
        self.assertEqual(dropped, [('business', ('card:unknown_kind',)), ('ask', ('card:duplicate_kind',)),
                                   ('source', ('card:too_many',))])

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
