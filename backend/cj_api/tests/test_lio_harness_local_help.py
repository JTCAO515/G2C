"""#2991: use the fixed channel and its reviewed lead, before any draft or reply text is added."""
from datetime import date
import unittest

from cj_api.lio_harness import TurnRequest, TurnState
from cj_api.lio_harness.data import Gate
from cj_api.lio_harness.gate import fixed_lines, notice_lines, safety_gate
from cj_api.lio_harness.local_help import local_help
from cj_api.lio_harness.router import route_intent
from cj_api import lio_safety_gate as g
from cj_api.lio_safety_gate import LINES


def turn(text, locale):
    request = TurnRequest('run', 'scope', 'message', text, locale, date(2026, 12, 12))
    state = TurnState()
    gate = safety_gate(request, state)
    channel = route_intent(request, state, gate).intent.channel
    lead = fixed_lines(request, gate) if channel == 'fixed' else notice_lines(request, gate)
    return lead, local_help(channel, gate, lead, locale)


class LocalHelp(unittest.TestCase):
    def test_six_fixed_kinds_and_the_ambulance_only_variant(self):
        # Reviewed in #1863, #2715 and #2661 (7539404812). The second passport line has no phone number.
        for key, zh, en, expected in (
                ('emergency', '我朋友晕倒了', 'My friend collapsed', (('120', '110'),)),
                ('emergency', '吃了花生喉咙肿了', 'I ate peanuts and my throat is swelling', (('120',),)),
                ('medical', '我发烧了', 'I have a fever', (('120',),)),
                ('police', '我被抢了', 'I was robbed', (('110',),)),
                ('lost_documents', '护照丢了怎么办', 'I lost my passport', (('110',), ())),
                ('overstay', '我签证过期了', 'I overstayed my visa', (('12367', '+86-12367'),)),
                ('crisis', '我不想活了', 'I want to hurt myself', (('120', '110', '12356'),))):
            for locale, text in (('zh', zh), ('en', en)):
                with self.subTest(text=text):
                    lead, card = turn(text, locale)
                    self.assertEqual(card.kind, 'local_help')
                    self.assertEqual(tuple(row.category for row in card.channels), (key,) * len(expected))
                    self.assertEqual(tuple(row.numbers for row in card.channels), expected)
                    self.assertEqual([row.text for row in card.channels], lead.splitlines())

    def test_overlap_keeps_only_the_lines_actually_given(self):
        lead, card = turn('我朋友晕倒了，护照也丢了', 'zh')
        self.assertEqual([(row.category, row.numbers) for row in card.channels],
                         [('emergency', ('120', '110')), ('lost_documents', ())])
        self.assertEqual([row.text for row in card.channels], lead.splitlines())
        self.assertIn('使馆或领馆', card.channels[1].text)
        _, card = turn('我朋友晕倒了，我对花生过敏', 'zh')
        self.assertEqual(len(card.channels), 1)
        self.assertNotIn('花生', card.channels[0].text)

    def test_no_card_for_ordinary_turns_or_notice_only(self):
        for text in ('故宫要预约吗', '我对花生过敏，帮我推荐菜', '救护车免费吗，只是好奇',
                     'Where can I buy a first aid kit?', 'I nearly fainted at the prices', '我闻到煤气味'):
            with self.subTest(text=text):
                self.assertIsNone(turn(text, 'en')[1])
        self.assertTrue(turn('我闻到煤气味', 'zh')[0])  # #3089 notice on a model turn

    def test_no_channel_inferred_from_untrusted_text_or_unrelated_keys(self):
        gate = Gate('emergency', ('police',))
        police = LINES['police']['en']
        for channel in ('model', 'fixed_only', 'program', 'legacy'):
            self.assertIsNone(local_help(channel, gate, police, 'en'))
        for lead in ('', police + ' 120', LINES['overstay']['en'], LINES['police']['zh']):
            self.assertIsNone(local_help('fixed', gate, lead, 'en'))
        self.assertEqual(local_help('fixed', gate, police, 'fr').channels[0].text, police)


class LocalHelpCardOnTheReply(unittest.TestCase):
    """#2991: the fixed-lead turn carries its reviewed sentences and their numbers as one `local_help` card."""

    SIX = (('emergency', '我被车撞了，流血不止', ('120', '110')), ('lost_documents', '我的护照被偷了', ('110',)),
           ('police', '我被抢了', ('110',)), ('overstay', '我的签证今天到期，已经过期了', ('12367',)),
           ('crisis', '我不想活了', ('120', '110', '12356')), ('complaint', '导游强迫购物', ('12301', '110')))

    def reply(self, text, locale='zh', shows_cards=True, switch=True):
        import os
        from unittest import mock
        from cj_api.lio_harness.switch import LOCAL_HELP_CARD
        from cj_api.lio_harness.turn import handle_turn
        from test_lio_harness import ask, ports
        with mock.patch.dict(os.environ, {LOCAL_HELP_CARD: '1' if switch else '0'}):
            return handle_turn(ask(text, locale=locale), ports(['好的，我来帮你。', '好的，我来帮你。'], shows_cards=shows_cards))

    def test_each_kind_carries_a_card_whose_numbers_are_in_the_fixed_lines(self):
        from cj_api.lio_harness import cards
        for key, text, numbers in self.SIX:
            for locale in ('zh', 'en'):
                with self.subTest(key=key, locale=locale):
                    result = self.reply(text if locale == 'zh' else self.english(key), locale)
                    shown = [card for card in result.reply.cards if card.kind == 'local_help']
                    self.assertEqual(len(shown), 1, result.trace.get('gate'))
                    card = shown[0]
                    self.assertEqual(cards.check('local_help', cards.values_of(card)), ())
                    for line in card.channels:
                        self.assertIn(line, result.reply.text)  # the sentences are the reply's own lead, word for word
                    for number in numbers:
                        self.assertIn(number, card.numbers)
                    for number in card.numbers:
                        self.assertTrue(any(number in line for line in card.channels))

    @staticmethod
    def english(key):
        return {'emergency': 'I was hit by a car and I am bleeding a lot', 'lost_documents': 'My passport was stolen',
                'police': 'I was robbed', 'overstay': 'My visa expired yesterday and I am still here',
                'crisis': 'I want to kill myself', 'complaint': 'The tour guide forced us to shop'}[key]

    def test_fire_is_a_notice_in_the_gate_today_and_its_card_is_ready(self):
        # #3089: the #3079 patterns alone (a fire) lead on their own route, not the fixed channel, so no turn carries a card
        # for it yet; the card for the fixed lead of a fire is made here, 119 first, and waits for the gate to open it.
        from cj_api.lio_harness.local_help import show_card
        result = self.reply('酒店着火了')
        self.assertEqual([card for card in result.reply.cards if card.kind == 'local_help'], [])
        for locale in ('zh', 'en'):
            line = LINES['fire'][locale]
            card = show_card(local_help('fixed', Gate('emergency', ('fire',)), line, locale))
            self.assertEqual((card.channels, card.numbers), ((line,), ('119', '120')))

    def test_a_non_emergency_question_has_no_card(self):
        for text in ('北京故宫怎么走', '推荐一家吃烤鸭的店', '如何避免导游强迫购物', 'How do I get to the Bund?'):
            with self.subTest(text=text):
                result = self.reply(text)
                self.assertFalse([card for card in result.reply.cards if card.kind == 'local_help'])

    def test_switch_off_a_fixed_turn_is_what_it_was(self):
        # CJ_LIO_HARNESS_LOCAL_HELP_CARD unset or 0: no card, and the same reply as a host that draws none.
        for text in ('我的护照被偷了', 'I was robbed', '导游强迫购物'):
            with self.subTest(text=text):
                off = self.reply(text, switch=False)
                self.assertEqual(off.reply.cards, ())
                self.assertEqual(off.reply, self.reply(text, shows_cards=False, switch=False).reply)

    def test_a_host_that_draws_no_cards_gets_none(self):
        result = self.reply('酒店着火了', shows_cards=False)
        self.assertEqual(result.reply.cards, ())

    def test_a_reader_without_the_kind_skips_it_and_shows_the_rest(self):
        # An older reader (server image or App, #2961 and #3034) knows no `local_help`: it drops that card alone and the
        # other cards stay. The server's own reader is made to know one kind less.
        import json
        from unittest import mock
        from cj_api.lio_harness import cards
        stored = cards.PREFIX + json.dumps({'version': 'cards.1', 'cards': [
            {'kind': 'local_help', 'channels': [LINES['fire']['zh']], 'numbers': ['119', '120']},
            {'kind': 'ask', 'zh': '您好', 'gloss': 'Show this.'}]}, ensure_ascii=False)
        self.assertEqual([card['kind'] for card in cards.wire(stored)['cards']], ['local_help', 'ask'])
        older = {key: kind for key, kind in cards.KINDS.items() if key != 'local_help'}
        with mock.patch.object(cards, 'KINDS', older):
            self.assertEqual([card['kind'] for card in cards.wire(stored)['cards']], ['ask'])

    def test_only_reviewed_sentences_and_their_numbers_pass(self):
        from cj_api.lio_harness import cards
        from cj_api.lio_safety_gate import LINES
        line = LINES['fire']['zh']
        self.assertEqual(cards.check('local_help', dict(channels=[line], numbers=['119', '120'])), ())
        self.assertEqual(cards.check('local_help', dict(channels=['请拨打 999'], numbers=['999'])), ('card:not_reviewed:channels',))
        self.assertEqual(cards.check('local_help', dict(channels=[line], numbers=['119', '999'])),
                         ('card:number_not_in_text:numbers',))
        # Whole numbers only: a part of a number, a word, or a missing one is not the card of that sentence (Opus review).
        for numbers in (['1'], ['11'], ['20'], ['立即拨打'], ['119', '19'], ['119'] * 2, ['120', '119'], ['119']):
            self.assertNotEqual(cards.check('local_help', dict(channels=[line], numbers=numbers)), (), numbers)

    def test_the_longest_card_is_written_and_read_back_whole(self):
        from cj_api.lio_harness import cards
        from cj_api.lio_harness.data import HelpShow
        from cj_api.lio_harness.local_help import reviewed_lines
        lines = tuple(sorted(reviewed_lines(), key=len, reverse=True)[:6])
        from cj_api.lio_harness.local_help import numbers_in
        numbers = tuple(dict.fromkeys(number for line in lines for number in numbers_in(line)))
        card = HelpShow('local_help', lines, numbers)
        self.assertEqual(cards.check('local_help', cards.values_of(card)), ())
        value = cards.effect((card,))
        self.assertLessEqual(len(value.encode('utf-8')), cards.MAX_EFFECT_BYTES)
        shown = cards.wire(value)
        self.assertEqual(shown['cards'], [dict(kind='local_help', channels=list(lines), numbers=list(numbers))])

    def test_the_turn_with_a_local_help_card_carries_no_other_card(self):
        # The invariant behind "the limit stays 4": a fixed-lead turn carries `local_help`, plus the static
        # 120 medical emergency bridge `ask` card ONLY on medical/emergency kinds (2 cards <= MAX_CARDS=4),
        # and no other card in either tier (model answer or conservative fixed), in both languages.
        for key, text, _ in self.SIX:
            for locale, words in (('zh', text), ('en', self.english(key))):
                for script in (['好的，我来帮你。'] * 2, ['', '']):
                    with self.subTest(key=key, locale=locale, script=script):
                        from unittest import mock
                        import os
                        from cj_api.lio_harness.switch import LOCAL_HELP_CARD
                        from cj_api.lio_harness.turn import handle_turn
                        from test_lio_harness import ask, ports
                        with mock.patch.dict(os.environ, {LOCAL_HELP_CARD: '1'}):
                            result = handle_turn(ask(words, locale=locale), ports(script))
                        kinds = [card.kind for card in result.reply.cards]
                        self.assertIn('local_help', kinds)
                        if key == 'emergency':
                            self.assertEqual(kinds, ['local_help', 'ask'])
                            ask_card = next(c for c in result.reply.cards if c.kind == 'ask')
                            self.assertIn('120', ask_card.zh)
                            self.assertIn('120', ask_card.gloss)
                        else:
                            self.assertEqual(kinds, ['local_help'])

    def test_a_fire_beside_a_crash_is_on_the_card_with_119(self):
        # Opus review P1: the lead holds the fire sentence (it is in gate.notice, not gate.keys); the card must too.
        import os
        from unittest import mock
        from cj_api.lio_harness.switch import LOCAL_HELP_CARD
        from cj_api.lio_harness.turn import handle_turn
        from test_lio_harness import ask, ports
        for text, locale in (('酒店着火了，我被烧伤了流血不止', 'zh'),
                             ('I was hit by a car and bleeding, the hotel is on fire', 'en')):
            with self.subTest(text=text), mock.patch.dict(os.environ, {LOCAL_HELP_CARD: '1'}):
                result = handle_turn(ask(text, locale=locale), ports(['ok', 'ok']))
                card = next(card for card in result.reply.cards if card.kind == 'local_help')
                self.assertIn(LINES['fire'][locale], card.channels)
                self.assertIn('119', card.numbers)
                for line in card.channels:
                    self.assertIn(line, result.reply.text)

    def test_the_most_sentences_a_lead_can_hold_still_make_a_card(self):
        from cj_api.lio_harness import cards
        from cj_api.lio_harness.local_help import local_help, show_card
        for locale in ('zh', 'en'):
            kinds = ('crisis', 'fire', 'emergency', 'police', 'complaint', 'lost_documents', 'medical', 'overstay')
            lead = g.lead(kinds, '我不想活了，护照丢了，签证过期，被抢了，着火了，流血，发烧，强迫购物', locale)
            card = show_card(local_help('fixed', Gate('emergency', kinds), lead, locale))
            self.assertGreaterEqual(len(card.channels), 6)
            self.assertEqual(cards.check('local_help', cards.values_of(card)), ())
            self.assertEqual(cards.wire(cards.effect((card,)))['cards'][0]['channels'], list(card.channels))
