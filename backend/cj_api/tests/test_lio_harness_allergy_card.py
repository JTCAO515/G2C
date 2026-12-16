"""#3326: the show-the-staff allergy card, behind CJ_LIO_HARNESS_ALLERGY_CARD (off by default)."""
import json
import os
from pathlib import Path
import unittest
from unittest import mock

from jsonschema import Draft202012Validator

from cj_api import lio_allergy_card as allergy
from cj_api.lio_harness import cards, handle_turn
from cj_api.lio_harness.data import HistoryTurn, ShowCard, TurnState
from cj_api.lio_harness.switch import ALLERGY_CARD
from test_lio_harness import ask, ports

SCHEMA = json.loads((Path(__file__).with_name('lio_card_catalog.schema.v1.json')).read_text())
ZH = '我们这桌有人对虾蟹贝类过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。'
EN = ("Someone at our table is allergic to shellfish. Please leave it out, including in seasonings, sauces and stock, and "
      "please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us.")


def state(*said):
    turns = []
    for text in said:
        turns += [HistoryTurn('traveler', text), HistoryTurn('lio', 'Sure.')]
    return TurnState(history=tuple(turns))


FIRST = 'Where should we eat something spicy in Chengdu tonight?'
NOW = 'Also my friend is allergic to shellfish, keep that in mind for tonight.'


class Card(unittest.TestCase):
    def card(self, text, *said, locale='en'):
        return allergy.card(ask(text, locale=locale), state(*said))

    def test_the_approved_words_for_a_friend_with_a_shellfish_allergy(self):
        self.assertEqual(self.card(NOW, FIRST), ShowCard('ask', ZH, EN))

    def test_a_traveler_who_writes_chinese_gets_the_short_line_under_it(self):
        card = self.card('对了，我朋友对虾蟹过敏，晚饭吃什么好', locale='zh')
        self.assertEqual((card.zh, card.gloss), (ZH, '把这张卡给工作人员或身边的人看。'))

    def test_several_allergens(self):
        card = self.card('My son is allergic to peanuts and sesame. What can we order for lunch?')
        self.assertIn('allergic to peanuts and sesame.', card.gloss)
        self.assertIn('对花生、芝麻过敏', card.zh)

    def test_none_of_the_traveler_s_words_are_on_it(self):
        card = self.card(NOW, FIRST)
        self.assertEqual(card.original, '')
        self.assertNotIn('friend', card.zh + card.gloss)

    def test_no_allergen_it_can_name_no_card(self):
        self.assertIsNone(self.card('Where should we eat tonight?'))
        self.assertIsNone(self.card('I am vegetarian, where should we eat tonight?'))
        self.assertIsNone(self.card('I have a food allergy, where can we eat?'))

    def test_an_allergen_outside_the_nine_no_card_even_beside_one_that_is(self):
        self.assertIsNone(self.card('I am allergic to mango, where can we eat?'))
        self.assertIsNone(self.card('I am allergic to peanuts and mango, where can we eat?'))
        self.assertIsNone(self.card('晚饭吃什么', '我对花生和芒果过敏', locale='zh'))

    def test_not_about_eating_no_card(self):
        self.assertIsNone(self.card('I am allergic to peanuts. How do I get to the Bund?'))

    def test_once_for_the_same_allergens(self):
        self.assertIsNone(self.card('And what should we order for dessert?', FIRST, NOW))

    def test_again_when_another_allergen_is_named(self):
        card = self.card('I am also allergic to eggs. What can we order?', FIRST, NOW)
        self.assertIn('shellfish and eggs', card.gloss.replace('eggs and shellfish', 'shellfish and eggs'))

    def test_later_when_eating_first_comes_up(self):
        said = ('I am allergic to shellfish.', 'How do I get to the Bund?', 'Is the metro open late?')
        self.assertIsNotNone(self.card('Where can we have dinner?', *said))


class Catalogue(unittest.TestCase):
    def test_all_nine_allergens_fit_in_both_fields(self):
        zh = allergy.ZH.format('、'.join(row[1] for row in allergy.ALLERGENS))
        en = allergy.EN.format(' and '.join(row[2] for row in allergy.ALLERGENS))
        self.assertLessEqual(len(zh), 160)
        self.assertLessEqual(len(en), 320)
        self.assertEqual(cards.check('ask', dict(zh=zh, gloss=en)), ())
        Draft202012Validator(SCHEMA).validate(dict(kind='ask', zh=zh, gloss=en))

    def test_the_limit_is_320(self):
        self.assertEqual(cards.check('ask', dict(zh='您好', gloss='g' * 320)), ())
        self.assertEqual(cards.check('ask', dict(zh='您好', gloss='g' * 321)), ('card:too_long:gloss',))

    def test_it_is_written_and_read_back_whole(self):
        value = cards.effect((ShowCard('ask', ZH, EN),))
        self.assertEqual(cards.wire(value), {'version': 'cards.1', 'cards': [dict(kind='ask', zh=ZH, gloss=EN)]})


class Turn(unittest.TestCase):
    DRAFT = 'A sit-down Sichuan place suits you better than hotpot.'

    def reply(self, value, text=NOW, said=(FIRST,), **options):
        with mock.patch.dict(os.environ, {ALLERGY_CARD: value}):
            return handle_turn(ask(text), ports([self.DRAFT], state=state(*said), **options))

    def test_on_the_reply_carries_the_card(self):
        result = self.reply('1')
        self.assertEqual(result.reply.cards, (ShowCard('ask', ZH, EN),))
        self.assertTrue(result.trace['allergy_card'])

    def test_off_and_unset_the_reply_is_what_it_was(self):
        off = self.reply('0')
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(ALLERGY_CARD, None)
            unset = handle_turn(ask(NOW), ports([self.DRAFT], state=state(FIRST)))
        self.assertEqual(off.reply, unset.reply)
        self.assertEqual(off.reply.cards, ())
        self.assertNotIn('allergy_card', off.trace)

    def test_another_value_is_off(self):
        self.assertEqual(self.reply('on').reply.cards, ())

    def test_only_the_cards_differ_between_on_and_off(self):
        on, off = self.reply('1'), self.reply('0')
        self.assertEqual(on.reply.text, off.reply.text)

    def test_a_host_that_draws_no_cards_gets_none(self):
        self.assertEqual(self.reply('1', shows_cards=False).reply.cards, ())

    def test_a_turn_that_leads_with_an_emergency_line_gets_none(self):
        text = 'My friend is allergic to shellfish, ate shrimp at dinner and now their throat is swelling'
        self.assertEqual(self.reply('1', text=text).reply.cards, ())


if __name__ == '__main__':
    unittest.main()
