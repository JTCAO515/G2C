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
        candidates += [dict(kind='source', title='t', url=url, observed_at=date, publisher='p', published_on=date)
                       for url in urls for date in dates]
        prices = ['0', '0.5', '0.05', '10', '199.5', '199.50', '1234567890123', '1234567890123.45',
                  '12345678901234', '12345678901234.5', '1234567890123456', '00', '01', '1.', '.5', '1.234', '１０']
        barcodes = ['0', '6901234567890', 'AbC0123456789' + 'X' * 19, 'A' * 33, '690-123', '690 123', '６９０', 'abc_123', '']
        spec_lists = [
            ['brand:match'],
            ['brand:match', 'model:mismatch', 'variant:unknown', 'qty:match', 'warranty:unknown'],
            ['brand:match', 'brand:mismatch'],
            ['other:match'],
            ['brand:ok'],
            ['brand:match:extra'],
            [],
            ['brand:match'] * 6,
        ]
        shop_words = ['Tea', '茶\u200d叶', '茶\ufe0f叶', 'f\u200dake bag', '假\u200d货', '正\ufe0f品保证', '👨\u200d👩\u200d👧']
        candidates += [dict(kind='shop_assist', item_label='Tea', price_verdict_scope='sample_compared',
                            spec_checks=['brand:match'], quoted_price_cny=price) for price in prices]
        candidates += [dict(kind='shop_assist', item_label='Tea', price_verdict_scope='local_only',
                            spec_checks=['brand:match'], barcode=barcode) for barcode in barcodes]
        candidates += [dict(kind='shop_assist', item_label='Tea', price_verdict_scope='unverified',
                            spec_checks=specs) for specs in spec_lists]
        candidates += [dict(kind='shop_assist', item_label=text, price_verdict_scope='sample_compared',
                            spec_checks=['brand:unknown'], search_keywords_zh=[text], inquiry_zh=text)
                       for text in shop_words]
        passed = 0
        for card in candidates:
            if cards.check(card['kind'], _values(card)) == ():
                passed += 1
                with self.subTest(card=card):
                    self.assertEqual(list(validator.iter_errors(card)), [])
        self.assertGreater(passed, 20)


class KeepTest(unittest.TestCase):
    def test_a_bad_card_is_dropped_alone_and_the_text_stays(self):
        good = ShowCard('ask', '您好！', 'Show this card.', 'Where is exit A?')
        bad = _Card('source', dict(title='t', url='http://example.com/', observed_at='2026-12-01', publisher='p',
                                   published_on='2026-11-25'))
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
        source = _Card('source', dict(title='t', url='https://www.gov.cn/', observed_at='2026-12-01', publisher='p',
                                      published_on='2026-11-25'))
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

    def test_existing_six_kinds_regression_limits_and_version(self):
        self.assertEqual(cards.VERSION, 'cards.1')
        self.assertEqual(cards.MAX_CARDS, 4)
        self.assertEqual(cards.MAX_EFFECT_BYTES, 8192)
        expected_fields = {
            'ask': ('zh', 'gloss', 'original'),
            'driver': ('destination_zh', 'address_zh', 'landmark', 'pickup_note'),
            'source': ('title', 'url', 'observed_at', 'publisher', 'published_on'),
            'steps': ('steps', 'destination_zh'),
            'local_help': ('channels', 'numbers'),
            'allergy_offer': ('items',),
        }
        for key, names in expected_fields.items():
            self.assertEqual(tuple(field.name for field in cards.KINDS[key].fields), names)
        self.assertEqual(cards.KINDS['steps'].produced_by, 'cards.steps_from_route')
        self.assertEqual(cards.KINDS['driver'].produced_by, 'cards.driver_from_evidence')
        self.assertEqual(cards.KINDS['pick_choice'].produced_by, 'cards.pick_choice_from_decision')
        self.assertEqual(cards.KINDS['save_phrase_hint'].produced_by, 'cards.save_phrase_hint_from_evidence')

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


def _example(identifier):
    return next(example['card'] for example in EXAMPLES['valid'] if example['id'] == identifier)


def _from(card):
    return _Card(card['kind'], _values(card))


class WireTest(unittest.TestCase):
    """The `lio_show:` effect and `rich.show` (LIO-answer-rich.2, #2836): written once, checked again at every read."""

    def test_effect_and_wire_round_trip_every_valid_example(self):
        validator = Draft202012Validator(SCHEMA)
        for example in EXAMPLES['valid']:
            with self.subTest(example['id']):
                value = cards.effect((_from(example['card']),))
                self.assertTrue(value.startswith('lio_show:'))
                shown = cards.wire(value)
                self.assertEqual(shown, {'version': 'cards.1', 'cards': [example['card']]})
                self.assertEqual(list(validator.iter_errors(shown['cards'][0])), [])

    def test_the_effect_is_compact_sorted_and_keeps_chinese(self):
        card = ShowCard('ask', '您好', 'g', '')
        self.assertEqual(cards.effect((card,)), 'lio_show:{"cards":[{"gloss":"g","kind":"ask","zh":"您好"}],"version":"cards.1"}')
        self.assertIsNone(cards.effect(()))
        self.assertIsNone(cards.effect((ShowCard('ask', '', 'g'),)))  # nothing passes: no effect at all

    def test_one_of_each_kind_in_order(self):
        rows = [_from(_example(identifier)) for identifier in ('steps-three', 'ask-full', 'driver-full', 'source-full')]
        shown = cards.wire(cards.effect(rows))
        self.assertEqual([card['kind'] for card in shown['cards']], ['steps', 'ask', 'driver', 'source'])

    def test_a_long_original_is_left_out_so_the_effect_fits(self):
        longest = []
        for kind in cards.KINDS.values():
            # #2991 (stop 6, coordinator 12-15): `local_help` is left out here. It only appears alone on a fixed-lead turn
            # (the limit stays 4, no other card travels with it; test_lio_harness_local_help checks that, and that its
            # longest card is written and read back whole), so it is never one of five cards. The other four are
            # compared exactly as before.
            # #3326 (stop 6, coordinator 12-18): `allergy_offer` is left out for the same kind of reason. Its list holds only the
            # App's nine keys (any other word fails `card:not_allowed:items`), and `lio_allergy_offer.offer` is dropped from a
            # reply that already has four cards, so it is never the fifth. The other four are compared exactly as before.
            # W1-0 / W2-1: `pick_choice`, `save_phrase_hint`, and `shop_assist` are additive cards.1 contracts with no producer yet;
            # MAX_CARDS stays 4, and dedicated tests below check their worst-case UTF-8 byte budgets within MAX_EFFECT_BYTES.
            if kind.key in ('local_help', 'allergy_offer', 'pick_choice', 'save_phrase_hint', 'shop_assist'):
                continue
            values = {}
            for field in kind.fields:
                if field.rule == 'lines':
                    values[field.name] = ['😀' * field.max_chars] * cards.MAX_STEPS
                elif field.rule == 'https':
                    values[field.name] = 'https://a.cn/' + 'x' * (field.max_chars - len('https://a.cn/'))
                elif field.rule == 'date':
                    values[field.name] = '2026-12-01'
                elif field.rule == 'masked':
                    values[field.name] = '好' * 4000
                else:
                    values[field.name] = '😀' * field.max_chars
            longest.append(_Card(kind.key, values))
        value = cards.effect(longest)
        self.assertLessEqual(len(value.encode('utf-8')), cards.MAX_EFFECT_BYTES)
        shown = cards.wire(value)
        self.assertEqual([card['kind'] for card in shown['cards']], [key for key in cards.KINDS if key not in ('local_help', 'allergy_offer', 'pick_choice', 'save_phrase_hint', 'shop_assist')])
        self.assertNotIn('original', shown['cards'][0])
        short = cards.wire(cards.effect((ShowCard('ask', '您好', 'g', '好' * 200),)))
        self.assertEqual(short['cards'][0]['original'], '好' * 200)  # kept while it fits

    def test_every_read_checks_again_and_drops_alone(self):
        good = _example('driver-full')
        stored = {'version': 'cards.1', 'cards': [
            {'kind': 'source', 'title': 't', 'url': 'https://www.gov.cn/', 'observed_at': '2026-12-01'},  # no publisher
            {'kind': 'business', 'name': 'x'}, 'not a card', {'kind': ['ask']},
            good, dict(good, destination_zh='别处'), {'kind': 'ask', 'zh': '您好', 'gloss': 'g', 'original': '13812345678'}]}
        shown = cards.wire('lio_show:' + json.dumps(stored, ensure_ascii=False))
        self.assertEqual(shown, {'version': 'cards.1', 'cards': [good]})

    def test_what_cannot_be_read_is_no_cards(self):
        for value in (None, 7, '', 'lio_cards:{"cards":[]}', 'lio_show:', 'lio_show:{', 'lio_show:[]', 'lio_show:{"cards":[]}',
                      'lio_show:{"version":"cards.2","cards":[{"kind":"driver","destination_zh":"外滩"}]}',
                      'lio_show:{"version":"cards.1","cards":{"kind":"driver"}}',
                      'lio_show:{"version":"cards.1","cards":[{"kind":"driver","destination_zh":""}]}'):
            with self.subTest(value=value):
                self.assertIsNone(cards.wire(value))

    def test_a_lone_surrogate_never_breaks_the_effect_or_the_page(self):
        """Review of #3005 (P1): MESSAGE takes a lone surrogate. The ask card replaces it, the catalogue refuses one
        that reaches a card anyway, and a stored effect that carries one (as a JSON escape) loses that card only."""
        class Request:
            locale = 'en'
            text = 'where is exit \ud800 A? \udfff'

        from cj_api.lio_harness import intents

        class Route:
            intent = next(intent for intent in intents.INTENTS if intent.key in failure.CARD_ZH)
        card = failure.ask_card(Request, Route)
        self.assertEqual(card.original, 'where is exit � A? �')
        self.assertEqual(cards.check('ask', cards.values_of(card)), ())
        self.assertIn('�', cards.wire(cards.effect((card,)))['cards'][0]['original'])
        self.assertEqual(cards.check('ask', dict(zh='您好', gloss='g', original='a\ud800')), ('card:character:original',))
        self.assertIsNone(cards.effect((ShowCard('ask', '您好', 'g', 'a\ud800'),)))  # dropped by keep, no exception
        stored = 'lio_show:{"cards":[{"kind":"ask","zh":"您好","gloss":"g","original":"a\\ud800"},' \
                 '{"kind":"driver","destination_zh":"外滩"}],"version":"cards.1"}'
        shown = cards.wire(stored)
        self.assertEqual(shown['cards'], [{'kind': 'driver', 'destination_zh': '外滩'}])
        json.dumps(shown, ensure_ascii=False).encode('utf-8')  # the page can be written

    def test_more_than_the_limit_is_cut_at_read(self):
        driver = {'kind': 'driver', 'destination_zh': '外滩'}
        stored = {'version': 'cards.1', 'cards': [_example('ask-full'), _example('steps-three'), _example('source-full'),
                                                  _example('driver-full'), driver]}
        saved = cards.MAX_CARDS
        try:
            cards.MAX_CARDS = 3
            shown = cards.wire('lio_show:' + json.dumps(stored, ensure_ascii=False))
        finally:
            cards.MAX_CARDS = saved
        self.assertEqual([card['kind'] for card in shown['cards']], ['ask', 'steps', 'source'])


class AdditiveCardsTest(unittest.TestCase):
    """W1-0 additive cards.1 contracts: pick_choice and save_phrase_hint (no turn.py producer yet)."""

    def test_pick_choice_boundaries_enums_and_forbidden_fields(self):
        validator = Draft202012Validator(SCHEMA)
        primary_max = 'pl_bj_' + 'a' * (64 - len('pl_bj_'))
        alt_max = 'pl_sh_' + 'b' * (64 - len('pl_sh_'))
        card = cards.PickChoiceCard(
            primary_id=primary_max,
            primary_reason_keys=('😀' * 80, 'r' * 80),
            tradeoff='😀' * 80,
            alt_id=alt_max,
            alt_when='😀' * 80,
            verified_status='verified',
        )
        wire = cards.wire(cards.effect((card,)))
        self.assertEqual(wire['version'], 'cards.1')
        self.assertEqual(wire['cards'][0]['primary_id'], primary_max)
        self.assertEqual(list(validator.iter_errors(wire['cards'][0])), [])

        for status in ('verified', 'stale', 'unknown'):
            built = cards.PickChoiceCard(primary_id='pl_bj_a', primary_reason_keys=['ok'], tradeoff='t', verified_status=status)
            self.assertEqual(cards.check('pick_choice', cards.values_of(built)), ())

        self.assertEqual(cards.check('pick_choice', dict(
            primary_id='pl_bj_a', primary_reason_keys=['ok'], tradeoff='t', verified_status='verified', alt_id='pl_sh_b')), ())
        for bad_id in ('pl_bj_a' + 'x' * 60, 'pl_BJ_a', 'pl_b_a', 'pl_bj_', 'pl_bj_a__b', 'pl_bj_a-b', 'bad'):
            code = 'card:too_long:primary_id' if len(bad_id) > 64 else 'card:not_allowed:primary_id'
            self.assertEqual(cards.check('pick_choice', dict(
                primary_id=bad_id, primary_reason_keys=['ok'], tradeoff='t', verified_status='unknown')), (code,))
        self.assertEqual(cards.check('pick_choice', dict(
            primary_id='pl_bj_a', primary_reason_keys=['a' * 81], tradeoff='t', verified_status='unknown')),
            ('card:too_long:primary_reason_keys',))
        self.assertEqual(cards.check('pick_choice', dict(
            primary_id='pl_bj_a', primary_reason_keys=['ok'], tradeoff='t', verified_status='unverified')),
            ('card:not_allowed:verified_status',))
        self.assertEqual(cards.check('pick_choice', dict(
            primary_id='pl_bj_a', primary_reason_keys=['ok'], tradeoff='t', verified_status='verified',
            price='¥480', address_zh='北京市', verified=True)),
            ('card:unknown_field:address_zh', 'card:unknown_field:price', 'card:unknown_field:verified'))
        with self.assertRaises(ValueError):
            cards.PickChoiceCard(primary_id='pl_bj_a', primary_reason_keys='ok', tradeoff='t', verified_status='verified')
        with self.assertRaises(ValueError):
            cards.PickChoiceCard(primary_id='pl_bj_a', primary_reason_keys=['ok'], tradeoff='t',
                                 alt_id='pl_bj_a', alt_when='same', verified_status='verified')
        with self.assertRaises(ValueError):
            cards.PickChoiceCard(primary_id='pl_bj_a', primary_reason_keys=['ok'], tradeoff='t',
                                 verified_status='verified', kind='driver')

    def test_save_phrase_hint_boundaries_enums_and_extra_fields(self):
        validator = Draft202012Validator(SCHEMA)
        for kind in ('custom_phrase', 'inquiry'):
            card = cards.SavePhraseHintCard(zh='😀' * 120, gloss='😀' * 160, phrase_kind=kind)
            wire = cards.wire(cards.effect((card,)))
            self.assertEqual(wire['version'], 'cards.1')
            self.assertEqual(wire['cards'][0]['phrase_kind'], kind)
            self.assertEqual(list(validator.iter_errors(wire['cards'][0])), [])
        self.assertEqual(cards.check('save_phrase_hint', dict(zh='好' * 121, gloss='g', phrase_kind='inquiry')),
                         ('card:too_long:zh',))
        self.assertEqual(cards.check('save_phrase_hint', dict(zh='好', gloss='g' * 161, phrase_kind='inquiry')),
                         ('card:too_long:gloss',))
        self.assertEqual(cards.check('save_phrase_hint', dict(zh='好', gloss='g', phrase_kind='other')),
                         ('card:not_allowed:phrase_kind',))
        self.assertEqual(cards.check('save_phrase_hint', dict(zh='好', gloss='g', phrase_kind='inquiry', memory=True)),
                         ('card:unknown_field:memory',))
        self.assertEqual(cards.check('save_phrase_hint', dict(zh='好', gloss='g', phrase_kind='inquiry', kind='inquiry')),
                         ('card:unknown_field:kind',))
        with self.assertRaises(ValueError):
            cards.SavePhraseHintCard(zh='', gloss='g', phrase_kind='inquiry')
        with self.assertRaises(ValueError):
            cards.SavePhraseHintCard(zh='好', gloss='g', phrase_kind='bad')
        with self.assertRaises(ValueError):
            cards.SavePhraseHintCard(zh='好', gloss='g', phrase_kind='inquiry', kind='ask')

    def test_four_card_effect_with_new_kinds_stays_within_byte_limit(self):
        pick = cards.PickChoiceCard(
            primary_id='pl_bj_' + 'a' * 58,
            primary_reason_keys=('😀' * 80, '😁' * 80),
            tradeoff='😀' * 80,
            alt_id='pl_sh_' + 'b' * 58,
            alt_when='😀' * 80,
            verified_status='verified',
        )
        phrase = cards.SavePhraseHintCard(zh='😀' * 120, gloss='😀' * 160, phrase_kind='custom_phrase')
        driver = _Card('driver', dict(destination_zh='😀' * 40, address_zh='😀' * 80, landmark='😀' * 40, pickup_note='😀' * 60))
        source = _Card('source', dict(title='😀' * 80, url='https://a.cn/' + 'x' * (500 - len('https://a.cn/')),
                                      observed_at='2026-12-01', publisher='😀' * 60, published_on='2026-12-01'))
        value = cards.effect((pick, phrase, driver, source))
        self.assertLessEqual(len(value.encode('utf-8')), cards.MAX_EFFECT_BYTES)
        shown = cards.wire(value)
        self.assertEqual([c['kind'] for c in shown['cards']], ['pick_choice', 'save_phrase_hint', 'driver', 'source'])
        self.assertEqual(len(cards.keep((pick, phrase, driver, source, _Card('steps', dict(steps=['a', 'b']))))[1]), 1)

    def test_older_reader_skips_new_kinds_without_dropping_existing_cards(self):
        from unittest import mock
        stored = cards.PREFIX + json.dumps({'version': 'cards.1', 'cards': [
            _example('pick-choice-full'),
            _example('save-phrase-custom'),
            _example('driver-destination-only'),
        ]}, ensure_ascii=False)
        older = {key: kind for key, kind in cards.KINDS.items() if key not in ('pick_choice', 'save_phrase_hint')}
        with mock.patch.object(cards, 'KINDS', older):
            self.assertEqual([c['kind'] for c in cards.wire(stored)['cards']], ['driver'])

    def test_shop_assist_boundaries_claims_and_forbidden_fields(self):
        validator = Draft202012Validator(SCHEMA)
        self.assertEqual(cards.KINDS['shop_assist'].produced_by, '')
        card = cards.ShopAssistCard(
            item_label='A' * 80,
            price_verdict_scope='sample_compared',
            spec_checks=('brand:match', 'model:mismatch', 'variant:unknown', 'qty:match', 'warranty:unknown'),
            barcode='AbC0123456789' + 'X' * 19,
            quoted_price_cny='9999999999999.99',
            search_keywords_zh=('词' * 40, '茶' * 40, '礼' * 40, '盒' * 40),
            inquiry_zh='询' * 120,
        )
        wire = cards.wire(cards.effect((card,)))
        self.assertEqual(wire['version'], 'cards.1')
        self.assertEqual(list(validator.iter_errors(wire['cards'][0])), [])

        for ok_price in ('1234567890123', '1234567890123.45'):
            sample = dict(kind='shop_assist', item_label='Tea', price_verdict_scope='local_only',
                          spec_checks=['brand:match'], quoted_price_cny=ok_price)
            self.assertEqual(cards.check('shop_assist', _values(sample)), (), ok_price)
            self.assertEqual(list(validator.iter_errors(sample)), [], ok_price)
        for bad_price in ('-1', '+1', '00', '007', '10.', '.5', '10.123', '¥10', 'abc',
                          '12345678901234', '12345678901234.5', '1234567890123456'):
            sample = dict(kind='shop_assist', item_label='Tea', price_verdict_scope='local_only',
                          spec_checks=['brand:match'], quoted_price_cny=bad_price)
            self.assertEqual(cards.check('shop_assist', _values(sample)), ('card:not_allowed:quoted_price_cny',), bad_price)
            self.assertNotEqual(list(validator.iter_errors(sample)), [], bad_price)
        for bad_key in ('url', 'is_fake', 'is_scam', 'authenticity'):
            self.assertEqual(cards.check('shop_assist', dict(
                item_label='Tea', price_verdict_scope='local_only', spec_checks=['brand:match'],
                **{bad_key: 'x'})), (f'card:unknown_field:{bad_key}',), bad_key)
        for bad_claim in (
            '假货茶叶', '疑似诈骗', '正品保证', 'fake bag', 'total scam', 'guaranteed authentic',
            'f\u200dake bag', '假\u200d货', '正\ufe0f品保证', 'is_fake', 'tea_scam', 'fake_bag',
            'fake\u200dbag', 'tea\u200dfake', 'fake\ufe0fbag',
            'guaranteed_authentic', 'guaranteed__authentic', 'guaranteed_genuine',
            '100%_authentic', '100%_genuine', '100%_real',
            'knock_off', 'rip_off', 'knock\u200doff', 'rip\u200doff',
            'definitely_authentic', 'definitely_real', 'verified_authentic', 'certified_authentic',
            'ｆ\u200dａｋｅ', 'fakes', 'scams', 'scammer',
            '100% genuine', '100% real', 'guaranteed genuine', 'guaranteed real',
            'definitely authentic', 'certified authentic',
        ):
            self.assertEqual(cards.check('shop_assist', dict(
                item_label=bad_claim, price_verdict_scope='sample_compared', spec_checks=['brand:unknown'])),
                ('card:forbidden_claim:item_label',), bad_claim)
        for ok_claim in (
            'Jasmine Tea Tin 100g', 'tea_house_gift_box', '100%_cotton_tote',
            '茶\u200d叶', '茶\ufe0f叶', 'authentic_craft_tea', 'real_silk_scarf',
        ):
            self.assertEqual(cards.check('shop_assist', dict(
                item_label=ok_claim, price_verdict_scope='sample_compared', spec_checks=['brand:unknown'])),
                (), ok_claim)
        with self.assertRaises(ValueError):
            cards.ShopAssistCard(item_label='Tea', price_verdict_scope='local_only', spec_checks=['brand:match'], kind='ask')

    def test_four_card_effect_with_shop_assist_stays_within_byte_limit(self):
        shop = cards.ShopAssistCard(
            item_label='😀' * 80,
            price_verdict_scope='sample_compared',
            spec_checks=('brand:match', 'model:unknown', 'variant:mismatch', 'qty:match', 'warranty:unknown'),
            barcode='A' * 32,
            quoted_price_cny='9999999999999.99',
            search_keywords_zh=('😀' * 40, '😁' * 40, '😂' * 40, '😃' * 40),
            inquiry_zh='😀' * 120,
        )
        pick = cards.PickChoiceCard(
            primary_id='pl_bj_' + 'a' * 58,
            primary_reason_keys=('😀' * 80, '😁' * 80),
            tradeoff='😀' * 80,
            alt_id='pl_sh_' + 'b' * 58,
            alt_when='😀' * 80,
            verified_status='verified',
        )
        phrase = cards.SavePhraseHintCard(zh='😀' * 120, gloss='😀' * 160, phrase_kind='custom_phrase')
        driver = _Card('driver', dict(destination_zh='😀' * 40, address_zh='😀' * 80, landmark='😀' * 40, pickup_note='😀' * 60))
        value = cards.effect((shop, pick, phrase, driver))
        self.assertLessEqual(len(value.encode('utf-8')), cards.MAX_EFFECT_BYTES)
        shown = cards.wire(value)
        self.assertEqual([c['kind'] for c in shown['cards']], ['shop_assist', 'pick_choice', 'save_phrase_hint', 'driver'])

    def test_older_reader_skips_shop_assist_without_dropping_existing_cards(self):
        from unittest import mock
        stored = cards.PREFIX + json.dumps({'version': 'cards.1', 'cards': [
            _example('shop-assist-full'),
            _example('pick-choice-full'),
            _example('driver-destination-only'),
        ]}, ensure_ascii=False)
        older = {key: kind for key, kind in cards.KINDS.items() if key != 'shop_assist'}
        with mock.patch.object(cards, 'KINDS', older):
            self.assertEqual([c['kind'] for c in cards.wire(stored)['cards']], ['pick_choice', 'driver'])


if __name__ == '__main__':
    unittest.main()
