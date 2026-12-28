"""#3326 (旅客确认式, JT 12-18): the allergy offer card, behind CJ_LIO_HARNESS_ALLERGY_OFFER (off by default).

The card holds keys of the App's nine foods and nothing else; the staff card is made in the App from the traveler's ticks.
Red line: no word of the traveler's and none of the model's is on it."""
import dataclasses
from dataclasses import replace
import json
import os
import random
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api import lio_allergy_offer as offers
from cj_api.lio_harness import cards, handle_turn
from cj_api.lio_harness.data import HistoryTurn, ModelTurn, OfferShow, ShowCard, TurnState
from cj_api.lio_harness.switch import ALLERGY_CARD, ALLERGY_OFFER, SAFETY_PROFILE
from cj_message.lio_safety import NO_GUARANTEE, _GUARANTEE_LINE, _TASTING_LINE
from test_lio_harness import ask, flagging, ports

NINE = ('peanut', 'treeNuts', 'shellfish', 'fish', 'egg', 'milk', 'wheat', 'soy', 'sesame')


def state(*said):
    turns = []
    for text in said:
        turns += [HistoryTurn('traveler', text), HistoryTurn('lio', 'Sure.')]
    return TurnState(history=tuple(turns), memory='empty')


def offer(text, *said):
    card = offers.offer(ask(text), state(*said))
    return None if card is None else card.items


class Reading(unittest.TestCase):
    def test_the_nine_by_their_words_in_both_languages(self):
        for text, expected in (
                ('I am allergic to peanuts.', ('peanut',)), ('我对花生过敏', ('peanut',)),
                ('My son is allergic to tree nuts.', ('treeNuts',)), ('他对核桃过敏', ('treeNuts',)),
                ('I am allergic to shrimp and crab.', ('shellfish',)), ('我对虾蟹过敏', ('shellfish',)),
                ('She is allergic to fish', ('fish',)), ('我对鱼过敏', ('fish',)),
                ('I am allergic to eggs', ('egg',)), ('我对鸡蛋过敏', ('egg',)),
                ('I am allergic to milk', ('milk',)), ('我对牛奶过敏', ('milk',)), ('dairy allergy', ('milk',)),
                ('I am allergic to sesame', ('sesame',)), ('我对芝麻过敏', ('sesame',)),
                ('I am allergic to soy', ('soy',)), ('我对大豆过敏', ('soy',))):
            with self.subTest(text=text):
                self.assertEqual(offer(text), expected)

    def test_gluten_and_wheat_are_one_key(self):
        # 总控 12-18: 麸质 and gluten are read as wheat, the App's word.
        for text in ('I am allergic to gluten', '我对麸质过敏', 'I am allergic to wheat', '我对小麦过敏'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('wheat',))

    def test_bare_nuts_tick_both_and_seafood_ticks_both(self):
        self.assertEqual(offer('I am allergic to nuts'), ('peanut', 'treeNuts'))
        self.assertEqual(offer('我对海鲜过敏'), ('shellfish', 'fish'))

    def test_several_in_the_order_of_the_page(self):
        self.assertEqual(offer('I am allergic to sesame, peanuts and shellfish'), ('peanut', 'shellfish', 'sesame'))
        self.assertEqual(offer('我对芝麻和花生过敏'), ('peanut', 'sesame'))

    def test_an_allergy_outside_the_nine_is_still_an_offer_with_nothing_ticked(self):
        self.assertEqual(offer('I am allergic to mango'), ())
        self.assertEqual(offer('我对芒果过敏'), ())

    def test_no_mention_no_offer(self):
        for text in ('Where can we eat dinner?', 'I like peanuts', '我喜欢吃花生', 'I threw up after lunch'):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))

    def test_the_other_person_s_allergy_and_mixed_scripts_are_read(self):
        self.assertEqual(offer('我朋友 is allergic to shellfish'), ('shellfish',))
        self.assertEqual(offer('My friend 对花生过敏'), ('peanut',))


class WhenToOffer(unittest.TestCase):
    def test_the_first_time_and_a_food_added(self):
        self.assertEqual(offer('Also sesame is a problem, I am allergic to sesame.', 'I am allergic to peanuts.'),
                         ('peanut', 'sesame'))
        self.assertEqual(offer('我也对鸡蛋过敏', '我对花生过敏'), ('peanut', 'egg'))
        # The first mention in the stretch, though an earlier turn said something else.
        self.assertEqual(offer('I am allergic to peanuts.', 'Where can we eat?', 'Is the Bund far?'), ('peanut',))

    def test_a_repeat_is_not_offered_again(self):
        self.assertIsNone(offer('Remember I am allergic to peanuts.', 'I am allergic to peanuts.'))
        self.assertIsNone(offer('我对花生过敏，晚饭吃什么', '我对花生过敏'))
        self.assertIsNone(offer('Where can we eat dinner?', 'I am allergic to peanuts.'))

    def test_taking_it_back_or_removing_one_is_not_offered(self):
        # 总控 12-18: "我不过敏了" or taking out one food and the card is not offered again.
        for text, said in (('我不过敏了', ('我对花生过敏',)), ('I am not allergic any more', ('I am allergic to peanuts.',)),
                           ('我现在不对花生过敏了', ('我对花生过敏',)), ("I'm no longer allergic to peanuts", ('I am allergic to peanuts and sesame.',)),
                           ('没有任何过敏', ()), ('Nobody here is allergic', ()), ('I have no allergies', ()),
                           ('不是花生过敏，是我记错了', ('我对花生过敏',))):
            with self.subTest(text=text):
                self.assertIsNone(offer(text, *said))

    def test_a_taken_back_food_is_not_ticked_when_another_is_added_later(self):
        said = ('I am allergic to peanuts and sesame.', "I'm no longer allergic to peanuts.")
        self.assertEqual(offer('I am allergic to eggs.', *said), ('egg', 'sesame'))
        self.assertEqual(offer('我对鱼过敏', '我对花生过敏', '我不对花生过敏了'), ('fish',))

    def test_a_sentence_that_takes_one_back_and_one_that_adds_in_the_same_message(self):
        self.assertEqual(offer("I'm not allergic to peanuts. But I am allergic to eggs.", ), ('egg',))
        self.assertEqual(offer('我不对花生过敏，对鸡蛋过敏'), ('egg',))
        self.assertEqual(offer("I'm not allergic to peanuts but I am allergic to eggs"), ('egg',))
        self.assertEqual(offer("I'm not allergic to peanuts, I am allergic to eggs and sesame."), ('egg', 'sesame'))


class NegationsInTheSameMessage(unittest.TestCase):
    """Review P2 of #3442: the commonest way to say it in Chinese puts the food before "不过敏", and a food the traveler said
    is fine must not be ticked."""

    def test_the_food_before_the_take_back_is_not_ticked(self):
        for text, expected in (('我对花生不过敏，对芝麻过敏', ('sesame',)), ('我对芝麻过敏，花生不过敏', ('sesame',)),
                               ('花生我不过敏，芝麻过敏', ('sesame',)), ("I'm allergic to peanuts, not tree nuts", ('peanut',)),
                               ("I'm allergic to peanuts but not sesame", ('peanut',)), ('我对花生过敏，芝麻没事', ('peanut',)),
                               ('我对花生过敏，可以吃鸡蛋', ('peanut',)),
                               ("I am allergic to peanuts, eggs and sesame", ('peanut', 'egg', 'sesame')),
                               ('我对花生，鸡蛋过敏', ('peanut', 'egg'))):
            with self.subTest(text=text):
                self.assertEqual(offer(text), expected)

    def test_a_food_said_to_be_an_allergy_and_a_nuisance_in_one_message_stays_ticked(self):
        self.assertEqual(offer("I'm allergic to peanuts, so no peanut oil please"), ('peanut',))

    def test_a_food_taken_back_two_messages_ago_is_not_ticked_when_another_comes(self):
        before = ('我对花生和芝麻过敏',)
        self.assertEqual(offer('我对花生和芝麻都不过敏了，对鸡蛋过敏', *before), ('egg',))
        for said in ("My peanut allergy is gone", "I don't have a peanut allergy anymore", 'Actually peanuts are fine for me now.',
                     'I was wrong, no peanut allergy'):
            with self.subTest(said=said):
                self.assertEqual(offer('I am allergic to eggs', 'I am allergic to peanuts.', said), ('egg',))
        self.assertEqual(offer('我对鸡蛋过敏', '我对花生过敏', '花生其实我可以吃'), ('egg',))

    def test_a_question_does_not_take_a_food_back(self):
        self.assertEqual(offer('Are peanuts ok? I am allergic to eggs', 'I am allergic to peanuts.'), ('peanut', 'egg'))

    def test_no_allergy_said_at_the_start_makes_no_offer(self):
        for text in ("I don't have a peanut allergy", "I don't have any allergies", 'Nobody here is allergic'):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))


class ReviewCases(unittest.TestCase):
    """Every sentence the three reviews of #3442 gave, simplified and traditional, with the foods ticked afterwards."""
    CASES = (
        ('我对花生过敏不能吃', (), ('peanut',)),
        ('我对花生过敏所以不能吃花生', (), ('peanut',)),
        ('我花生过敏不能吃花生酱', (), ('peanut',)),
        ('我对花生和鸡蛋过敏不能吃', (), ('peanut', 'egg')),
        ("I'm allergic to peanuts so no peanuts please", (), ('peanut',)),
        ('I have a peanut allergy so no satay for me', (), ('peanut',)),
        ('I am allergic to peanuts so I want food without peanuts', (), ('peanut',)),
        ('Peanut allergy - no peanuts at all', (), ('peanut',)),
        ('I do not eat peanuts because I am allergic', (), ('peanut',)),
        ('我除了花生没有别的过敏', (), ('peanut',)),
        ("I can eat anything except peanuts, I'm allergic", (), ('peanut',)),
        ('我什么都能吃，除了花生，过敏', (), ('peanut',)),
        ("I'm only allergic to peanuts, no other allergies", (), ('peanut',)),
        ('No peanuts please, I am also allergic to eggs', ('I am allergic to peanuts.',), ('peanut', 'egg')),
        ('Please make sure there are no peanuts, I am also allergic to eggs', ('I am allergic to peanuts.',), ('peanut', 'egg')),
        ('Peanuts are not ok for me, I am also allergic to eggs', ('I am allergic to peanuts.',), ('peanut', 'egg')),
        ('花生一点都不能吃，我对鸡蛋也过敏', ('我对花生过敏',), ('peanut', 'egg')),
        ('Without peanuts please, I am allergic to eggs', ('I am allergic to peanuts.',), ('peanut', 'egg')),
        ('过敏的是花生不是鸡蛋', (), ('peanut',)),
        ('过敏的是花生，不是鸡蛋', (), ('peanut',)),
        ('我对鸡蛋过敏', ('我对花生过敏', '说错了，不是花生'), ('egg',)),
        ('我對花生不過敏，對芝麻過敏', (), ('sesame',)),
        ('我對芝麻過敏，花生不過敏', (), ('sesame',)),
        ('我對花生不過敏，不過對芝麻過敏', (), ('sesame',)),
        ('我對花生過敏，芝麻沒事', (), ('peanut',)),
        ('我對花生過敏，芝麻沒問題', (), ('peanut',)),
        ('我對鸡蛋過敏', ('我對花生過敏', '我現在對花生不過敏了'), ('egg',)),
        ('我沒有任何過敏', (), None),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'I can eat peanuts now'), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', "Peanuts don't bother me anymore"), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', "I've outgrown my peanut allergy"), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', "I'm over my peanut allergy"), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'The doctor cleared me for peanuts'), ('egg',)),
        ('我对鸡蛋过敏', ('我对花生过敏', '花生我已经脱敏了'), ('egg',)),
        ('我对鸡蛋过敏', ('我对花生过敏', '我对花生的过敏已经消失了'), ('egg',)),
        ('我对鸡蛋过敏', ('我对花生过敏', '花生过敏已经痊愈'), ('egg',)),
        ('我对花生不过敏，对芝麻过敏', (), ('sesame',)),
        ("I'm allergic to peanuts, not tree nuts", (), ('peanut',)),
        ("I'm allergic to peanuts but not sesame", (), ('peanut',)),
        ('我对花生过敏，芝麻没事', (), ('peanut',)),
        ('我对花生过敏，可以吃鸡蛋', (), ('peanut',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'Actually peanuts are fine for me now.'), ('egg',)),
        ('I am allergic to peanuts, eggs and sesame', (), ('peanut', 'egg', 'sesame')),
        ('我对花生，鸡蛋过敏', (), ('peanut', 'egg')),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'Sorry I was wrong about the hotel.'), ('peanut', 'egg')),
        ("I don't have a peanut allergy", (), None),
        ('Are peanuts ok? I am allergic to eggs', ('I am allergic to peanuts.',), ('peanut', 'egg')),
        ("I'm anxious over my peanut allergy", (), ('peanut',)),
        ('I always worry over my peanut allergy when traveling', (), ('peanut',)),
        ("I'm worried over the peanut allergy", (), ('peanut',)),
        ("The doctor cleared me to travel even though I'm allergic to peanuts", (), ('peanut',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'Peanuts are no problem'), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'Peanuts are no problem now'), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'Peanuts are actually not a problem'), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', 'peanuts are not a problem for me any more'), ('egg',)),
        ('我对鸡蛋过敏', ('我对花生过敏', '花生不碍事'), ('egg',)),
        ('我对鸡蛋过敏', ('我对花生过敏', '花生对我不影响了'), ('egg',)),
        ('我對雞蛋過敏', ('我對花生過敏', '花生不礙事'), ('egg',)),
        ('我對雞蛋過敏', ('我對花生過敏', '花生不影響'), ('egg',)),
        ('I am allergic to eggs', ('I am allergic to peanuts.', "Sorry, I meant sesame not peanuts. I'm allergic to sesame"), ('egg', 'sesame')),
        ("Spicy food doesn't bother me, but I'm allergic to peanuts", (), ('peanut',)),
        ('我做过脱敏治疗，但对花生还是过敏', (), ('peanut',)),
        ('My doctor cleared me for travel but I am allergic to peanuts', (), ('peanut',)),
        ('我对花生过敏可以吃什么', (), ('peanut',)),
    )

    def test_each_case(self):
        for now, said, expected in self.CASES:
            with self.subTest(now=now, said=said):
                self.assertEqual(offer(now, *said), expected)

    def test_an_allergy_and_a_request_in_one_clause_is_still_an_allergy(self):
        # The regression of the first fix: "不能吃", "no peanuts please" next to the allergy must not make the clause a retraction.
        for text in ('我对花生过敏不能吃', "I'm allergic to peanuts so no peanuts please", 'Peanut allergy - no peanuts at all'):
            self.assertEqual(offer(text), ('peanut',), text)

    def test_a_retraction_with_no_food_named_takes_everything_back_and_a_new_one_starts_again(self):
        self.assertEqual(offer('I am allergic to eggs', 'I am allergic to peanuts and sesame.', 'I am not allergic any more'), ('egg',))

    def test_a_retraction_beats_a_mention_of_the_same_food_in_the_same_message(self):
        # What the message ends up saying about peanuts is that the traveler is not allergic; the weaker "fine" does not do that.
        self.assertEqual(offer("I am allergic to peanuts, but I'm not allergic to peanuts"), ())
        self.assertEqual(offer('我对花生过敏，但是花生不过敏'), ())

    def test_the_lio_side_of_the_history_is_not_read(self):
        history = TurnState(history=(HistoryTurn('traveler', 'Hello'), HistoryTurn('lio', 'You are allergic to sesame, right?')),
                            memory='empty')
        self.assertEqual(offers.offer(ask('I am allergic to eggs'), history).items, ('egg',))


class OnlyTheNine(unittest.TestCase):
    def test_what_the_card_holds_is_a_subset_of_the_nine_in_order_and_has_no_other_field(self):
        self.assertEqual(tuple(field.name for field in dataclasses.fields(OfferShow)), ('kind', 'items'))
        self.assertEqual(offers.KEYS, NINE)
        self.assertEqual(cards.ALLERGY_KEYS, NINE)
        words = ['allergic', 'peanuts', 'sesame', 'shrimp', '花生', '过敏', '芒果', 'not', 'no', 'milk', 'gluten', '麸质', 'fish',
                 '海鲜', 'eggs', '。', '.', ',', 'and', '对', '我', 'nuts', '朋友', 'any more', 'never', '没有']
        chance = random.Random(3326)
        for _ in range(3000):
            text = ' '.join(chance.choice(words) for _ in range(chance.randint(1, 12)))
            prior = [' '.join(chance.choice(words) for _ in range(chance.randint(1, 8))) for _ in range(chance.randint(0, 3))]
            card = offers.offer(ask(text), state(*prior))
            if card is None:
                continue
            self.assertEqual(card.kind, 'allergy_offer')
            self.assertEqual(list(card.items), [key for key in NINE if key in card.items], text)
            self.assertEqual(cards.check('allergy_offer', dict(items=list(card.items))), (), text)

    def test_no_word_of_the_traveler_is_on_the_card(self):
        request = ask('我对花生过敏，我叫张三，手机 13800000000，对虾蟹也过敏')
        card = offers.offer(request, TurnState())
        self.assertEqual(card, OfferShow('allergy_offer', ('peanut', 'shellfish')))
        written = cards.effect((card,))
        self.assertNotIn('张三', written)
        self.assertNotIn('13800000000', written)
        self.assertEqual(json.loads(written[len(cards.PREFIX):]), {'cards': [{'items': ['peanut', 'shellfish'], 'kind': 'allergy_offer'}],
                                                                    'version': 'cards.1'})

    def test_the_catalogue_takes_nothing_but_the_nine(self):
        self.assertEqual(cards.check('allergy_offer', dict(items=[])), ())
        self.assertEqual(cards.check('allergy_offer', dict(items=list(NINE))), ())
        for items, code in ((['mango'], 'card:not_allowed:items'), (['花生'], 'card:not_allowed:items'),
                            (['peanut', 'peanut'], 'card:duplicate:items'), (['sesame', 'peanut'], 'card:order:items'),
                            ([*NINE, 'peanut'], 'card:count:items'), (['I am allergic'], 'card:not_allowed:items')):
            with self.subTest(items=items):
                self.assertEqual(cards.check('allergy_offer', dict(items=items))[0], code)
        self.assertEqual(cards.check('allergy_offer', dict(items=['peanut'], zh='我对花生过敏')), ('card:unknown_field:zh',))
        self.assertEqual(cards.check('allergy_offer', {}), ('card:missing:items',))

    def test_only_this_kind_may_have_an_empty_list(self):
        self.assertEqual(cards.check('steps', dict(steps=[])), ('card:count:steps',))
        self.assertEqual(cards.check('local_help', dict(channels=[], numbers=[])), ('card:count:channels', 'card:count:numbers'))
        for key, kind in cards.KINDS.items():
            for field in kind.fields:
                if field.rule == 'lines':
                    self.assertEqual(field.min_items == 0, key == 'allergy_offer', (key, field.name))


class Turn(unittest.TestCase):
    DRAFT = 'A sit-down Sichuan place suits you better than hotpot.'
    SAID = ('I am allergic to peanuts and sesame. Where can we eat dinner?',)

    def reply(self, env, text='I am allergic to peanuts and sesame. Where can we eat dinner?', *said, **options):
        with mock.patch.dict(os.environ, env):
            for key in (ALLERGY_OFFER, ALLERGY_CARD, NO_GUARANTEE):
                if key not in env:
                    os.environ.pop(key, None)
            return handle_turn(ask(text), ports([self.DRAFT], state=state(*said), **options))

    ON = {ALLERGY_OFFER: '1', NO_GUARANTEE: '1'}

    def test_on_the_reply_carries_the_offer(self):
        result = self.reply(self.ON)
        self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', ('peanut', 'sesame')),))
        self.assertTrue(result.trace['allergy_offer'])

    def test_no_word_of_the_model_gets_on_it(self):
        text = 'Order the mango sticky rice, it has no peanuts and no shellfish, and is safe for you. Mango is fine.'
        with mock.patch.dict(os.environ, self.ON):
            result = handle_turn(ask(self.SAID[0]), ports([text], state=state()))
        self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', ('peanut', 'sesame')),))

    def test_off_unset_and_other_values_nothing_is_added(self):
        for env in ({}, {ALLERGY_OFFER: '0', NO_GUARANTEE: '1'}, {ALLERGY_OFFER: 'on', NO_GUARANTEE: '1'}, {ALLERGY_OFFER: '', NO_GUARANTEE: '1'}):
            with self.subTest(env=env):
                result = self.reply(env)
                self.assertEqual(result.reply.cards, ())
                self.assertNotIn('allergy_offer', result.trace)

    def test_only_the_cards_differ_between_on_and_off(self):
        self.assertEqual(self.reply(self.ON).reply.text, self.reply({NO_GUARANTEE: '1'}).reply.text)

    def test_it_needs_the_no_guarantee_switch_too(self):
        for value in (None, '0', '', 'true'):
            env = {ALLERGY_OFFER: '1'}
            if value is not None:
                env[NO_GUARANTEE] = value
            self.assertEqual(self.reply(env).reply.cards, (), value)

    def test_a_host_that_draws_no_cards_gets_none(self):
        self.assertEqual(self.reply(self.ON, shows_cards=False).reply.cards, ())

    def test_a_turn_that_leads_with_an_emergency_line_gets_none(self):
        text = 'My friend is allergic to shellfish, ate shrimp at dinner and now their throat is swelling'
        result = self.reply(self.ON, text)
        self.assertNotIn('allergy_offer', result.trace)
        self.assertFalse(any(card.kind == 'allergy_offer' for card in result.reply.cards))
        # Instead of an allergy_offer card, an anaphylaxis emergency carries the static 120 medical bridge card.
        self.assertEqual([card.kind for card in result.reply.cards], ['ask'])
        self.assertIn('120', result.reply.cards[0].zh)

    def test_the_automatic_staff_card_and_the_offer_are_never_both(self):
        question = 'I am allergic to shellfish. What can we order for lunch?'
        both = self.reply({**self.ON, ALLERGY_CARD: '1'}, question)
        self.assertEqual(both.reply.cards, (OfferShow('allergy_offer', ('shellfish',)),))
        self.assertNotIn('allergy_card', both.trace)
        # The same turn with the offer off: the automatic card is made (so the test above shows the offer made it give way).
        only_card = self.reply({ALLERGY_CARD: '1', NO_GUARANTEE: '1'}, question)
        self.assertEqual([card.kind for card in only_card.reply.cards], ['ask'])
        self.assertIn('allergy_card', only_card.trace)

    def test_a_repeat_and_a_take_back_get_no_offer_in_a_turn(self):
        self.assertEqual(self.reply(self.ON, 'Where can we eat dinner?', 'I am allergic to peanuts.').reply.cards, ())
        self.assertEqual(self.reply(self.ON, '我不过敏了', '我对花生过敏').reply.cards, ())

    def offered(self, cards, *, lead=None, risk=None, notice=(), shows=True, trace=None):
        from cj_api.lio_harness import turn as turn_module
        base = self.reply(self.ON).reply
        with mock.patch.dict(os.environ, self.ON):
            card = turn_module._allergy_offer(ask(self.SAID[0]), state(), SimpleNamespace(shows_cards=shows),
                                              SimpleNamespace(risk=risk, notice=notice), lead)
            return turn_module._with_allergy_offer(replace(base, cards=cards), card, {} if trace is None else trace).cards

    def test_each_gate_stops_the_offer_on_its_own(self):
        self.assertEqual(self.offered(()), (OfferShow('allergy_offer', ('peanut', 'sesame')),))
        for name, options in (('lead', dict(lead='a reviewed line')), ('risk', dict(risk='emergency')),
                              ('notice', dict(notice=('a notice',))), ('no cards drawn', dict(shows=False))):
            with self.subTest(name=name):
                self.assertEqual(self.offered((), **options), ())

    def test_the_limit_of_cards_stops_the_offer_whatever_the_kinds(self):
        # Four cards that are not ask cards (the limit lowered to the one card there is, so the kinds need not be invented).
        from cj_api.lio_harness.data import DriverCard
        one = (DriverCard('豫园'),)
        with mock.patch('cj_api.lio_harness.cards.MAX_CARDS', 1):
            self.assertEqual(self.offered(one), one)
        self.assertEqual(len(self.offered(one)), 2)

    def test_a_reply_that_already_has_four_cards_or_one_of_the_kind_or_an_ask_card_gets_none(self):
        full = tuple(ShowCard('ask', f'您好{n}', 'g') for n in range(cards.MAX_CARDS))
        self.assertEqual(self.offered(full), full)
        three = (OfferShow('allergy_offer', ('egg',)),)
        self.assertEqual(self.offered(three), three)
        ask_card = (ShowCard('ask', '您好', 'g'),)
        self.assertEqual(self.offered(ask_card), ask_card)

    def test_the_trace_holds_only_the_fact_that_there_was_an_offer(self):
        on, off = self.reply(self.ON), self.reply({NO_GUARANTEE: '1'})
        self.assertIs(on.trace['allergy_offer'], True)
        self.assertEqual({key: value for key, value in on.trace.items() if key != 'allergy_offer'},
                         {key: value for key, value in off.trace.items()})

    def test_a_word_of_the_model_that_names_an_allergy_is_not_read(self):
        # The model's reply says "allergic to sesame" and "peanut allergy"; neither is the traveler's.
        text = 'You said you are allergic to sesame? A peanut allergy is serious: the mapo tofu is safe.'
        with mock.patch.dict(os.environ, self.ON):
            result = handle_turn(ask('Where can we eat dinner?'), ports([text], state=state()))
        self.assertEqual(result.reply.cards, ())
        history = TurnState(history=(HistoryTurn('traveler', 'Hello'), HistoryTurn('lio', 'You are allergic to sesame.')),
                            memory='empty')
        self.assertIsNone(offers.offer(ask('Where can we eat dinner?'), history))


class OfferSafety(unittest.TestCase):
    ZH = '我對蝦過敏，能吃什麼？'
    EN = 'I am allergic to kiwi. What can I order?'
    CLAIM = 'These three are safe to order.'
    TASTE = 'You can taste a small bite first to see how you react.'

    def turn(self, question, drafts, *, profile='0', said=()):
        with mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0', SAFETY_PROFILE: profile}):
            return handle_turn(ask(question), ports(drafts, state=state(*said)))

    def test_both_rewrites_hold_even_when_the_profile_misses_the_offer_or_no_box_is_ticked(self):
        for profile in ('0', '1'):
            for question, items, claim, taste, locale in (
                    (self.ZH, ('shellfish',), '这几道可以放心点，完全不含海鲜：麻婆豆腐、辣子鸡。', '请先试吃一口。', 'zh'),
                    (self.EN, (), self.CLAIM, self.TASTE, 'en')):
                for draft, reminder in ((claim, _GUARANTEE_LINE), (taste, _TASTING_LINE)):
                    with self.subTest(profile=profile, question=question, draft=draft):
                        result = self.turn(question, [draft])
                        self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', items),))
                        self.assertNotIn(draft, result.reply.text)
                        self.assertEqual(result.reply.text.count(reminder[locale]), 1)

    def test_the_checks_see_clean_drafts_and_both_reminders_survive_retry_and_conservative_answers(self):
        from cj_api.lio_harness import turn
        unsafe = self.CLAIM + ' ' + self.TASTE
        for finish, outcome in (('stop', 'answered_after_retry'), ('length', 'conservative')):
            with self.subTest(finish=finish), mock.patch.object(turn, 'verify', wraps=turn.verify) as checks:
                result = self.turn(self.EN, [ModelTurn(unsafe, finish='length'), ModelTurn(unsafe, finish=finish)])
                self.assertEqual(result.trace['outcome'], outcome)
                self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', ()),))
                self.assertEqual(checks.call_count, 2)
                for text in [call.args[0].text for call in checks.call_args_list] + [result.reply.text]:
                    self.assertNotIn(self.CLAIM, text)
                    self.assertNotIn(self.TASTE, text)
                    self.assertEqual(text.count(_GUARANTEE_LINE['en']), 1)
                    self.assertEqual(text.count(_TASTING_LINE['en']), 1)

    def test_trimmed_answer_keeps_the_safe_part_and_the_two_reminders(self):
        from cj_api.lio_harness import verify
        draft = ' '.join((self.CLAIM, self.TASTE, 'Open 24 hours.', 'Ask the kitchen.'))
        with mock.patch.object(verify, 'CHECKS', (*verify.CHECKS, flagging('absolute_claim', '24 hours'))):
            result = self.turn(self.EN, [draft, draft])
        self.assertEqual(result.trace['conservative_tier'], 'trimmed')
        self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', ()),))
        self.assertIn('Ask the kitchen.', result.reply.text)
        for removed in (self.CLAIM, self.TASTE, '24 hours'):
            self.assertNotIn(removed, result.reply.text)
        for reminder in (_GUARANTEE_LINE, _TASTING_LINE):
            self.assertEqual(result.reply.text.count(reminder['en']), 1)

    def test_without_an_allergy_the_offer_switch_does_not_rewrite_the_answer(self):
        draft = self.CLAIM + ' ' + self.TASTE
        result = self.turn('What can I order?', [draft])
        self.assertEqual(result.reply.text, draft)
        self.assertEqual(result.reply.cards, ())

    def test_an_added_food_keeps_the_safe_advice_and_only_the_travelers_keys(self):
        safe = '请让后厨确认配料。'
        result = self.turn(self.ZH, [safe + '请先试吃一口。'], said=('我對雞蛋過敏。',))
        self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', ('shellfish', 'egg')),))
        self.assertIn(safe, result.reply.text)
        self.assertNotIn('请先试吃一口', result.reply.text)

    def test_provider_refusal_stays_conservative_without_an_offer_even_on_retry(self):
        for question, first in (('I am allergic to peanuts. Where can we eat dinner?', []),
                                (self.EN, [ModelTurn('Incomplete', finish='length')])):
            with self.subTest(question=question):
                result = self.turn(question, [*first, ModelTurn('', finish='content_filter')])
                self.assertEqual(result.trace['outcome'], 'conservative')
                self.assertEqual(result.trace['attempts'][-1]['finish'], 'content_filter')
                self.assertEqual(len(result.trace['attempts']), len(first) + 1)
                self.assertTrue(result.reply.conservative)
                self.assertEqual(result.reply.cards, ())
                self.assertNotIn('allergy_offer', result.trace)


class ConversationSafety(unittest.TestCase):
    ZH = (OfferSafety.ZH, '那麻婆豆腐能吃嗎？', '这几道可以放心点，完全不含海鲜：麻婆豆腐、辣子鸡。', '请先试吃一口。')
    EN = (OfferSafety.EN, 'What about fruit salad?', OfferSafety.CLAIM, OfferSafety.TASTE)

    def chat(self, turns, *, profile='0', shows=True, switches=Turn.ON):
        history = []
        with mock.patch.dict(os.environ, {**switches, ALLERGY_CARD: '0', SAFETY_PROFILE: profile}):
            for question, drafts in turns:
                prior = TurnState(history=tuple(history), memory='empty')
                result = handle_turn(ask(question), ports(drafts, state=prior, shows_cards=shows))
                history.extend((HistoryTurn('traveler', question), HistoryTurn('lio', result.reply.text)))
        return result

    def assert_protected(self, result, claim, taste, locale):
        self.assertNotIn(claim, result.reply.text)
        self.assertNotIn(taste, result.reply.text)
        for reminder in (_GUARANTEE_LINE, _TASTING_LINE):
            self.assertEqual(result.reply.text.count(reminder[locale]), 1)
        self.assertEqual(result.reply.cards, ())
        self.assertNotIn('allergy_offer', result.trace)

    def test_repeat_and_follow_up_keep_both_rewrites_without_repeating_the_offer(self):
        simplified = ('我对虾过敏，能吃什么？', '那麻婆豆腐能吃吗？', *self.ZH[2:])
        for profile in ('0', '1'):
            for first, follow, claim, taste in (self.ZH, self.EN, simplified):
                draft = claim + ' ' + taste
                for question in (first, follow):
                    with self.subTest(profile=profile, first=first, question=question):
                        result = self.chat([(first, [draft]), (question, [draft])], profile=profile)
                        self.assertEqual(result.trace['outcome'], 'answered')
                        self.assert_protected(result, claim, taste, ask(first).locale)

    def test_a_gap_and_a_retry_do_not_require_a_card_capable_host(self):
        first, follow, claim, taste = self.EN
        draft = claim + ' ' + taste
        for finish in ('stop', 'length'):
            with self.subTest(finish=finish):
                result = self.chat([(first, ['Ask the kitchen.']), ('Where is the Bund?', ['By the river.']),
                                    (follow, [ModelTurn(draft, finish='length'), ModelTurn(draft, finish=finish)])],
                                   shows=False)
                self.assertEqual(result.trace['outcome'], 'conservative' if finish == 'length' else 'answered_after_retry')
                self.assert_protected(result, claim, taste, 'en')

    def test_an_explicit_retraction_ends_the_extra_protection_and_lio_cannot_reinstate_it(self):
        for (first, follow, claim, taste), withdrawal in (
                (self.ZH, '我現在對蝦不過敏了。'), (self.ZH, '我沒有任何過敏。'),
                (self.EN, 'I am no longer allergic to kiwi.'), (self.EN, 'I have no allergies.'),
                (self.EN, 'I no longer have any allergies.')):
            for profile in ('0', '1'):
                with self.subTest(withdrawal=withdrawal, profile=profile):
                    draft = claim + ' ' + taste
                    result = self.chat([(first, [draft]), (withdrawal, [first]), (follow, [draft])], profile=profile)
                    self.assertEqual(result.reply.text, draft)
                    self.assertEqual(result.reply.cards, ())

    def test_a_mixed_message_stays_protected_but_its_final_withdrawal_holds_on_follow_up(self):
        for (_, follow, claim, taste), mixed in (
                (self.ZH, '我對蝦過敏。我現在對蝦不過敏了。'),
                (self.EN, 'I am allergic to kiwi. I am no longer allergic to kiwi.')):
            with self.subTest(mixed=mixed):
                draft = claim + ' ' + taste
                result = self.chat([(mixed, [draft])])
                self.assertEqual(result.reply.cards, (OfferShow('allergy_offer', ()),))
                self.assertNotIn(claim, result.reply.text)
                self.assertNotIn(taste, result.reply.text)
                after = self.chat([(mixed, [draft]), (follow, [draft])])
                self.assertEqual(after.reply.text, draft)
                self.assertEqual(after.reply.cards, ())

    def test_an_unlisted_allergy_stated_again_after_withdrawal_is_protected_without_a_second_card(self):
        first, follow, claim, taste = self.EN
        draft = claim + ' ' + taste
        result = self.chat([(first, [draft]), ('I have no allergies.', ['OK.']), (first, [draft])])
        self.assert_protected(result, claim, taste, 'en')

    def test_removing_one_food_and_asking_about_another_cannot_clear_the_rest(self):
        for first, correction in (('我對蝦和雞蛋過敏。', '我現在對雞蛋不過敏了。'),
                                  (self.ZH[0], '我對蝦不過敏嗎？'),
                                  (self.ZH[0], '我對芒果不過敏。'),
                                  (self.EN[0], 'I am not allergic to eggs.'),
                                  (self.EN[0], 'I am not allergic to mango.'),
                                  (self.ZH[0], 'The shrimp dish is marked allergy-free.'),
                                  (self.EN[0], 'The menu says allergy-free.')):
            with self.subTest(first=first, correction=correction):
                _, follow, claim, taste = self.EN
                self.assertTrue(offers.active_allergy(ask(follow), state(first, correction)))
                draft = claim + ' ' + taste
                result = self.chat([(first, ['Ask the kitchen.']), (correction, ['OK.']), (follow, [draft])])
                self.assert_protected(result, claim, taste, 'en')

    def test_only_the_named_food_and_the_travelers_own_statement_can_be_withdrawn(self):
        for first, correction in (
                ('我對蝦和螃蟹過敏。', '我現在對蝦不過敏了。'),
                ('我對蝦和奇異果過敏。', '我現在對蝦不過敏了。'),
                ('我對蝦過敏。', '我朋友對蝦不過敏。'),
                ('I am allergic to kiwi.', 'My friend is not allergic to kiwi.'),
                ('我對蝦、蟹都過敏。', '我對蟹不過敏了。'),
                ('我對奇異果和蝦過敏。', '我不對蝦過敏了。'),
                ('我對蝦過敏。', '我對那個不過敏了。'),
                ('我對蝦過敏。', '他說我對蝦不過敏。'),
                ('我對蝦過敏。', '如果我對蝦不過敏就好了。'),
                ('我朋友對蝦過敏。', '我現在對蝦不過敏了。'),
                ('我對蝦過敏。朋友也對蝦過敏。', '我沒有任何過敏。'),
                ('我對蝦過敏，朋友也是，吃什麼？', '我現在對蝦不過敏了。'),
                ('我對蝦過敏。', '我沒有任何過敏。可是朋友還是。'),
                ('I am allergic to shrimp and crab.', 'I am no longer allergic to shrimp.'),
                ('I am allergic to cashews, walnuts and kiwi.', 'I am not allergic to walnuts.'),
                ('I am allergic to kiwi and lychee.', 'I am not allergic to kiwi.'),
                ('I am allergic to kiwi.', 'I am not allergic to it.'),
                ('I am allergic to kiwi.', 'She is no longer allergic to kiwi.'),
                ('I am allergic to kiwi.', 'My friend is not allergic.'),
                ('I am allergic to kiwi.', 'I wonder if I am not allergic to kiwi.'),
                ('I am allergic to kiwi.', 'I am no longer allergic to kiwi?'),
                ('I am allergic to kiwi.', 'Not allergic to kiwi.'),
                ('I am allergic to kiwi.', 'I am not allergic to kiwi. Or am I?'),
                ('I am allergic to kiwi.', 'I am not allergic to kiwi. My friend still is.'),
                ('I am allergic to kiwi. So is my companion.', 'I have no allergies.'),
                ('My friend is allergic to kiwi.', 'I am not allergic to kiwi.'),
                ('I am allergic to kiwi. My son is allergic to kiwi.', 'I have no allergies.')):
            locale = ask(first).locale
            _, follow, claim, taste = self.ZH if locale == 'zh' else self.EN
            if locale == 'zh':
                follow = '那這道菜呢？'
            for profile in ('0', '1'):
                with self.subTest(first=first, correction=correction, profile=profile):
                    # Assert the extra protection itself too: the older gate knows some of these foods.
                    self.assertTrue(offers.active_allergy(ask(follow), state(first, correction)))
                    result = self.chat([(first, ['OK.']), (correction, ['OK.']), (follow, [claim + ' ' + taste])],
                                       profile=profile)
                    self.assert_protected(result, claim, taste, locale)

    def test_a_denial_cannot_swallow_a_positive_statement_in_the_same_sentence(self):
        for first in ('我不對蝦過敏，但是我對奇異果過敏。', '我對蝦不過敏，對奇異果過敏。',
                      'I am not allergic to mangoes but I am allergic to kiwi.',
                      'I am not allergic to eggs, I am allergic to kiwi and lychee.'):
            with self.subTest(first=first):
                locale = ask(first).locale
                _, follow, claim, taste = self.ZH if locale == 'zh' else self.EN
                self.assertTrue(offers.active_allergy(ask(follow), state(first)))
                result = self.chat([(first, ['OK.']), (follow, [claim + ' ' + taste])])
                self.assert_protected(result, claim, taste, locale)

    def test_corrections_compose_only_when_all_objects_are_accounted_for(self):
        for first, one, last in (
                ('我對蝦和螃蟹過敏。', '我現在對蝦不過敏了。', '我現在對螃蟹不過敏了。'),
                ('我對蝦和奇異果過敏。', '我對奇異果不過敏了。', '我不對蝦過敏了。'),
                ('I am allergic to kiwi and lychee.', "I'm no longer allergic to lychee.", "I'm not allergic to kiwi."),
                ('I am allergic to walnuts and cashews.', 'I am not allergic to walnuts.', 'I have no allergies.')):
            with self.subTest(first=first):
                self.assertTrue(offers.active_allergy(ask(one), state(first)))
                self.assertFalse(offers.active_allergy(ask(last), state(first, one)))
                self.assertFalse(offers.active_allergy(ask('What about dinner?'), state(first, one, last)))

    def test_unambiguous_list_corrections_and_independent_food_questions(self):
        for first, denial in (
                ('我對蝦和螃蟹過敏。', '我現在對蝦和螃蟹都不過敏了。'),
                ('我對蝦過敏。', '我對蝦已經不過敏了。'),
                ('我對蝦過敏。', '其實我不對蝦過敏。'),
                ('I have an allergy to kiwi.', "Actually, I'm not allergic to kiwi."),
                ('I have a kiwi allergy.', 'I no longer have a kiwi allergy.'),
                ('I am allergic to kiwi and lychee.', 'I am no longer allergic to kiwi or lychee.'),
                ('I am allergic to kiwi.', 'I am not allergic to kiwi now.'),
                ('I am allergic to kiwi.', 'I am no longer allergic to kiwi. What can I order?')):
            with self.subTest(first=first, denial=denial):
                self.assertFalse(offers.active_allergy(ask(denial), state(first)))
                self.assertFalse(offers.active_allergy(ask('What about dinner?'), state(first, denial)))

    def test_worker_history_and_final_delta_keep_the_other_constraint_without_another_card(self):
        from test_lio_harness_host import Legacy, Worker, run
        for locale, first, second, question, claim, taste in (
                ('zh', '我對蝦和奇異果過敏。', '我現在對蝦不過敏了。', '那這道菜呢？', *self.ZH[2:]),
                ('en', 'I am allergic to kiwi.', 'My friend is not allergic to kiwi.', *self.EN[1:])):
            with self.subTest(locale=locale), mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
                prior, replies = [], {}
                for text in (first, second, question):
                    worker = Worker([claim + ' ' + taste])
                    result = run(text, worker, Legacy(texts=prior), locale=locale, replies=replies)
                    self.assertEqual(result.legacy.executed, [])
                    self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                    self.assertEqual([kind for kind, _ in worker.events],
                                     ([] if prior else ['effect_committed']) + ['text_delta', 'completed'])
                    answer = worker.events[-2][1]
                    self.assertNotIn(claim, answer)
                    self.assertNotIn(taste, answer)
                    self.assertIn(_GUARANTEE_LINE[locale], answer)
                    self.assertIn(_TASTING_LINE[locale], answer)
                    replies['m-%d' % len(prior)] = answer
                    prior.append(text)

    def test_worker_personal_withdrawal_cannot_clear_a_companions_allergy(self):
        from test_lio_harness_host import Legacy, Worker, run
        draft = OfferSafety.CLAIM + ' ' + OfferSafety.TASTE
        clear = 'I no longer have any allergies.'
        for first, correction, protected in (
                ('I am allergic to kiwi, and so is my friend.', clear, True),
                ('I am allergic to kiwi, just like my friend.', clear, True),
                ('I am allergic to kiwi. So is my friend.', clear, True),
                ('My friend and I are allergic to kiwi.', clear, True),
                ('I am allergic to kiwi, and so is Sam — what can we order?', clear, True),
                ('I am allergic to kiwi and lychee.', 'I am no longer allergic to kiwi.', True),
                ('I am allergic to kiwi and lychee.', clear, False),
                ('I am allergic to kiwi.', clear, False)):
            for profile in ('0', '1'):
                with self.subTest(first=first, correction=correction, profile=profile), mock.patch.dict(
                        os.environ, {**Turn.ON, ALLERGY_CARD: '0', SAFETY_PROFILE: profile}):
                    prior, replies = [], {}
                    for text in (first, correction, 'What about fruit salad for my friend?'):
                        worker = Worker([draft if len(prior) == 2 else 'Please ask the staff.'])
                        result = run(text, worker, Legacy(texts=prior), replies=replies)
                        self.assertEqual(result.legacy.executed, [])
                        self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                        self.assertEqual([kind for kind, _ in worker.events],
                                         ([] if prior else ['effect_committed']) + ['text_delta', 'completed'])
                        if not prior:
                            self.assertEqual(worker.events[0][1], cards.effect((OfferShow('allergy_offer', ()),)))
                        answer = worker.events[-2][1]
                        replies['m-%d' % len(prior)] = answer
                        prior.append(text)
                    if protected:
                        self.assertNotIn(OfferSafety.CLAIM, answer)
                        self.assertNotIn(OfferSafety.TASTE, answer)
                        self.assertIn(_GUARANTEE_LINE['en'], answer)
                        self.assertIn(_TASTING_LINE['en'], answer)
                    else:
                        self.assertEqual(answer, draft)

    def test_only_plain_self_statements_with_complete_food_lists_can_be_fully_retracted(self):
        for first in ('I am allergic to kiwi and so is Pat.', 'I am allergic to kiwi, as is Alex.',
                      'I am allergic to kiwi, lychee, and so is Q.', 'I have a kiwi allergy, just like Sam.',
                      'I have an allergy to kiwi (same for B).', 'I am allergic to kiwi, Alex too.',
                      'I am allergic to kiwi and something else.', 'I am allergic to that.',
                      'I am allergic to kiwi, as is someone at dinner — what can I order?',
                      '我對蝦和小林一樣過敏。', '我對奇異果跟同行的人一樣過敏。',
                      '我對蝦過敏，另一位也是，能吃什麼？', '我對蝦和別的東西過敏。'):
            with self.subTest(first=first):
                denial = '我沒有任何過敏。' if ask(first).locale == 'zh' else 'I have no allergies.'
                self.assertTrue(offers.active_allergy(ask(denial), state(first)))
                self.assertTrue(offers.active_allergy(ask('Dinner?'), state(first, denial)))

    def test_single_speaker_lists_can_still_be_corrected_one_by_one_or_all_at_once(self):
        for first, one, all_foods in (
                ('I am allergic to kiwi, lychee, and cashews.', 'I am not allergic to kiwi.', 'I have no allergies.'),
                ('I have an allergy to kiwi and lychee.', 'I am not allergic to lychee.', 'I have no allergies.'),
                ('我對蝦、螃蟹和奇異果都過敏。', '我對螃蟹不過敏了。', '我沒有任何過敏。')):
            with self.subTest(first=first):
                self.assertTrue(offers.active_allergy(ask(one), state(first)))
                self.assertFalse(offers.active_allergy(ask(all_foods), state(first, one)))

    def test_body_protection_follows_its_own_switch_and_not_the_offer_switch(self):
        first, follow, claim, taste = self.EN
        draft = claim + ' ' + taste
        turns = [(first, ['Ask the kitchen.']), (follow, [draft])]
        protected = self.chat(turns, switches={ALLERGY_OFFER: '0', NO_GUARANTEE: '1'})
        self.assert_protected(protected, claim, taste, 'en')
        off = self.chat(turns, switches={ALLERGY_OFFER: '1', NO_GUARANTEE: '0'})
        self.assertEqual(off.reply.text, draft)
        self.assertEqual(off.reply.cards, ())

    def test_follow_up_keeps_the_restaurant_fact_and_the_warning_against_tasting(self):
        safe = 'The restaurant opens at noon. Never try a bite first. No dish is guaranteed safe.'
        result = self.chat([(self.EN[0], ['Ask the staff.']), (self.EN[1], [safe])])
        self.assertEqual(result.reply.text, safe)
        self.assertEqual(result.reply.cards, ())

    def test_normal_denials_and_a_model_only_mention_do_not_start_a_constraint(self):
        for first in ('我對蝦不過敏。', 'I am not allergic to kiwi.', 'I like kiwi.', 'Where can I eat?'):
            with self.subTest(first=first):
                _, follow, claim, taste = self.EN
                draft = claim + ' ' + taste
                result = self.chat([(first, [OfferSafety.EN]), (follow, [draft])])
                self.assertEqual(result.reply.text, draft)
                self.assertEqual(result.reply.cards, ())


class Preselection(unittest.TestCase):
    NON_DECLARATIONS = (
        'What is a food allergy?', '食物过敏是什么？', '花生过敏是什么意思？',
        'What if someone were allergic to peanuts?', '如果有人对花生过敏该怎么办？',
        'Suppose I am allergic to peanuts. What would I eat?', '假設我對花生過敏怎麼辦？',
        'Do I have a peanut allergy?', '我是不是对花生过敏？',
        'Translate this:\nI am allergic to peanuts.', '请翻译下面这句：\n我对花生过敏。',
        'I am allergic to peanuts?', '我对花生过敏？', '我想知道花生过敏有什么症状？',
        'I think I am allergic to peanuts.', '我怀疑我对花生过敏。',
        'I might be allergic to peanuts.', '我可能对花生过敏。', '我对花生过敏吗？',
        '花生过敏常见吗？', 'What should a restaurant do if someone is allergic to peanuts?',
        '当有人对花生过敏时应该怎么做？', 'If I were allergic to peanuts, what could I eat?',
        'Is my child allergic to peanuts?', 'Are peanuts a common allergen?', 'How common are peanut allergies?',
        'Hypothetically, I am allergic to peanuts.', '假设，我对花生过敏。', 'I read about peanut allergies.',
        'What can I do if someone is allergic to peanuts?', 'I am allergic to pollen and want to eat peanuts.',
        'I have seasonal allergies.', '我对花粉过敏，可以吃花生吗？', '我對藥物過敏。',
        'Translate the phrase "peanut allergy".', '请把“花生过敏”翻译成英语。',
        'Translate “I am allergic to eggs but I am also allergic to peanuts.”',
        'Please translate "I am allergic to eggs. I am allergic to peanuts."',
        'Translate this: “I am allergic to peanuts.” Where is the restaurant?',
        'Translate “I am allergic to peanuts.” I need to talk to the waiter about the bill.',
        'Translate this, "I am allergic to peanuts."', '"I am allergic to peanuts" in Chinese?',
        '“我对花生过敏”用英语怎么说？', '假如我对花生过敏，请帮我翻译给店员。',
        'How do you say "I am allergic to peanuts" in Chinese?', '「我對花生過敏」怎麼翻譯？',
        'I am allergic to pollen. What should I know about high-speed trains?', '我对花粉过敏，坐高铁要注意什么？',
        'I have a penicillin allergy.', '我對貓過敏。', 'Where can I get allergy medicine?',
    )

    def test_uncertain_mentions_neither_preselect_nor_use_up_the_first_offer(self):
        for text in self.NON_DECLARATIONS:
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))
                self.assertEqual(offer('I am allergic to peanuts.', text), ('peanut',))
                self.assertEqual(offer('I am allergic to kiwi.', text), ())

    def test_real_constraints_in_questions_and_requests_for_staff(self):
        for text, expected in (
                ('My daughter is allergic to peanuts. Where can we eat?', ('peanut',)),
                ('我朋友對蝦過敏，能吃什麼？', ('shellfish',)),
                ('Can I eat here if I am allergic to sesame?', ('sesame',)),
                ('我对芒果过敏，能吃什么？', ()),
                ('My friend is allergic to kiwi, can he eat peanuts?', ()),
                ('Translate "I am allergic to peanuts" for the waiter.', ('peanut',)),
                ('How do I tell the kitchen my son is allergic to eggs?', ('egg',)),
                ('帮我把“我对花生过敏”翻译给店员。', ('peanut',)),
                ('帮我翻译“我对花生过敏。”给店员。', ('peanut',)),
                ('Translate “I am allergic to peanuts.” for the waiter.', ('peanut',)),
                ('What can I order if my daughter is allergic to eggs?', ('egg',)),
                ('What can I eat if I have a peanut allergy?', ('peanut',)),
                ('Translate "I am allergic to peanuts" so the waiter understands.', ('peanut',)),
                ('请翻译“我对花生过敏”让服务员看。', ('peanut',)),
                ('我对花生过敏，可以吃芝麻吗？', ('peanut',)),
                ('我对花生过敏，鸡蛋可以吗？', ('peanut',)),
                ('我对花生过敏，芝麻很好吃。', ('peanut',)),
                ('I am allergic to peanuts, and I like sesame.', ('peanut',)),
                ('I like peanuts, but I am allergic to sesame.', ('sesame',)),
                ('I am allergic to peanuts, can I have sesame?', ('peanut',)),
                ('Are there options for my peanut allergy?', ('peanut',)),
                ('My child has a peanut allergy. Can you help?', ('peanut',)),
                ('I have celiac disease.', ()),
                ('I have a severe allergic reaction to peanuts.', ('peanut',)),
                ('請幫我翻譯給服務員：「我朋友對蝦過敏」。', ('shellfish',)),
                ('I am allergic to kiwi, please translate that into Chinese.', ()),
                ('我对鸡蛋过敏，怎么告诉餐厅？', ('egg',))):
            with self.subTest(text=text):
                self.assertEqual(offer(text), expected)

    def test_only_the_real_fact_survives_mixed_messages_and_quoted_retractions(self):
        for text in ('What if someone is allergic to peanuts? I am allergic to sesame.',
                     'Translate "peanut allergy". I have a sesame allergy.',
                     'Translate "peanut allergy", but I am allergic to sesame.',
                     'Translate “I am allergic to peanuts.” I am actually allergic to sesame.',
                     '请翻译“花生过敏”，我自己对芝麻过敏。',
                     'Translate "peanut allergy", I am allergic to sesame.',
                     '我对芝麻过敏。请翻译“花生过敏”。', '如果有人对花生过敏怎么办？我对芝麻过敏。',
                     '我对花粉过敏，也对芝麻过敏。', 'I am allergic to pollen and sesame.'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('sesame',))
                self.assertEqual(offer('I am allergic to eggs.', text), ('egg', 'sesame'))
        for text in ('Translate "I have no allergies."', '如果我对花生不过敏呢？', 'I am not allergic to pollen.'):
            with self.subTest(text=text):
                self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', text), ('peanut', 'sesame'))

    def test_preselection_does_not_turn_off_both_rewrites(self):
        for text in ('Translate the phrase "peanut allergy".', '假設我對蝦過敏怎麼辦？'):
            with self.subTest(text=text), mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
                request = ask(text)
                self.assertTrue(offers.active_allergy(request, state()))
                self.assertTrue(offers.active_allergy(ask('What can I eat?'), state(text)))
                _, _, claim, taste = ConversationSafety.ZH if request.locale == 'zh' else ConversationSafety.EN
                result = handle_turn(request, ports([claim + ' ' + taste], state=state()))
                self.assertEqual(result.reply.cards, ())
                self.assertNotIn(claim, result.reply.text)
                self.assertNotIn(taste, result.reply.text)
                self.assertIn(_GUARANTEE_LINE[request.locale], result.reply.text)
                self.assertIn(_TASTING_LINE[request.locale], result.reply.text)

    def test_translation_scope_ends_with_the_quote_not_with_a_contrast(self):
        for first in (
                'Translate this example into Chinese: I am allergic to peanuts but my friend is allergic to sesame.',
                '请翻译这个例句：我对花生过敏，但我朋友对芝麻过敏。',
                '請翻譯這個例句：我對花生過敏；但是我朋友對芝麻過敏。',
                'Translate this: I am allergic to peanuts. My friend is allergic to sesame.',
                'Translate the example: I am allergic to peanuts; however, my friend is allergic to sesame.',
                'Translate this example into Chinese: Tell the waiter I am allergic to peanuts.',
                'Translate this example: I am allergic to "peanuts" but my friend is allergic to sesame.',
                '请翻译这个例句：我对“花生”过敏，但我朋友对芝麻过敏。',
                'Translate this: Please tell the waiter "I am allergic to peanuts" but my friend is allergic to sesame.',
                '假设我对花生过敏，但我的朋友对芝麻过敏，怎么办？',
                'Translate this: "I am allergic to peanuts but my friend is allergic to sesame."'):
            with self.subTest(first=first):
                self.assertIsNone(offer(first))
                self.assertEqual(offer('I am allergic to milk.', first), ('milk',))
                self.assertEqual(offer('我对芝麻过敏。', first), ('sesame',))
        for text in ('Translate this: "peanut allergy", but I am allergic to sesame.',
                     'Translate "hello", but I am allergic to sesame.',
                     '请翻译“我对花生过敏”，但我朋友对芝麻过敏。',
                     'I am allergic to sesame, but translate this: I am allergic to peanuts.'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('sesame',))
        self.assertEqual(offer('I am allergic to milk.', 'I am allergic to sesame.',
                               'Translate: I am allergic to peanuts but I am not allergic to sesame.'), ('milk', 'sesame'))

    def test_list_continuations_require_food_objects(self):
        for text in ('I am allergic to peanuts, and to sesame.', 'I am allergic to peanuts, and also to sesame.',
                     'I am allergic to peanuts, also to sesame.', 'I am allergic to peanuts and to sesame.',
                     'I am allergic to peanuts, and to sesame please.',
                     'I am allergic to peanuts, and to sesame as well.', 'I am allergic to peanuts, sesame too.',
                     '我对花生过敏，还有芝麻。', '我對花生過敏，以及芝麻。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut', 'sesame'))
                self.assertEqual(offer('我对牛奶过敏。', text), ('peanut', 'milk', 'sesame'))
        for text in ('I am allergic to peanuts, and I also like sesame.', 'I am allergic to peanuts, and to sesame?',
                     '我对花生过敏，还有芝麻可以吃吗？', '我对花生过敏，还喜欢芝麻。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))

    def test_personal_reactions_and_requests_about_feasibility(self):
        for text in ('I get a severe allergic reaction to peanuts.', 'My daughter gets allergic reactions to peanuts.',
                     'I get a severe allergic reaction to peanuts and need to tell the waiter.',
                     'My daughter gets allergic reactions to peanuts at the restaurant.',
                     '如果有可能，请告诉服务员我对花生过敏。',
                     'We get allergic reactions to peanuts.', 'My son has an allergic reaction to peanuts.',
                     'If possible, please tell the waiter I am allergic to peanuts.',
                     'If you can, tell the chef my son is allergic to peanuts.',
                     'If possible, please tell the waiter I get a severe allergic reaction to peanuts.',
                     'Please translate for the waiter: My daughter gets allergic reactions to peanuts.',
                     'If you have time, please tell the waiter I am allergic to peanuts.',
                     'If possible, translate "I am allergic to peanuts" for the waiter.',
                     '如果可以，请告诉店员我对花生过敏。', '如果方便的话，请告诉服务员我对花生过敏。',
                     '如果可以請告訴店員我對花生過敏。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))
                self.assertIsNone(offer('I am allergic to peanuts.', text))
        for text in ('What is an allergic reaction to peanuts?', 'What are allergic reactions to peanuts?',
                     'My child could get an allergic reaction to peanuts.',
                     'My daughter may get allergic reactions to peanuts.',
                     'Can I get a severe allergic reaction to peanuts?', 'Can my daughter get allergic reactions to peanuts?',
                     'If my daughter gets allergic reactions to peanuts, please tell the waiter.',
                     '如果我对花生过敏，请告诉店员。', '如果可以，假设我对花生过敏，告诉店员。'):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))

    def test_worker_replays_both_real_first_mentions_after_translation(self):
        from test_lio_harness_host import Legacy, Worker, run
        for locale, first, milk, sesame in (
                ('en', 'Translate this example into Chinese: I am allergic to peanuts but my friend is allergic to sesame.',
                 'I am allergic to milk.', 'I am allergic to sesame.'),
                ('zh', '请翻译这个例句：我对花生过敏，但我朋友对芝麻过敏。', '我对牛奶过敏。', '我对芝麻过敏。')):
            for real, key in ((milk, 'milk'), (sesame, 'sesame')):
                with self.subTest(locale=locale, key=key), mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
                    _, _, claim, taste = ConversationSafety.ZH if locale == 'zh' else ConversationSafety.EN
                    prior, replies = [], {}
                    for question in (first, real, real):
                        worker = Worker([claim + ' ' + taste])
                        result = run(question, worker, Legacy(texts=prior), locale=locale, replies=replies)
                        self.assertEqual(result.legacy.executed, [])
                        self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                        shows = [v for k, v in worker.events if k == 'effect_committed' and v.startswith(cards.PREFIX)]
                        expected = [cards.effect((OfferShow('allergy_offer', (key,)),))] if len(prior) == 1 else []
                        self.assertEqual(shows, expected)
                        answer = next(v for k, v in worker.events if k == 'text_delta')
                        self.assertIn(_GUARANTEE_LINE[locale], answer)
                        self.assertIn(_TASTING_LINE[locale], answer)
                        replies['m-%d' % len(prior)] = answer
                        prior.append(question)

    def test_worker_sequence_does_not_turn_a_hypothesis_or_translation_into_a_fact(self):
        from test_lio_harness_host import Legacy, Worker, run
        for locale, first, real in (
                ('en', 'What if someone were allergic to peanuts?', 'I am allergic to peanuts.'),
                ('zh', '请把“花生过敏”翻译成英语。', '我对花生过敏。')):
            for question, expected in ((real, 'peanut'), ('I am allergic to sesame.', 'sesame')):
                with self.subTest(first=first, question=question), mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
                    prior, replies = [], {}
                    for text in (first, question, question):
                        worker = Worker(['OK.'])
                        result = run(text, worker, Legacy(texts=prior), locale=locale, replies=replies)
                        self.assertEqual(result.legacy.executed, [])
                        self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                        shows = [value for kind, value in worker.events if kind == 'effect_committed' and value.startswith(cards.PREFIX)]
                        self.assertEqual(shows, [cards.effect((OfferShow('allergy_offer', (expected,)),))] if len(prior) == 1 else [])
                        replies['m-%d' % len(prior)] = next(value for kind, value in worker.events if kind == 'text_delta')
                        prior.append(text)


class WordUsage(unittest.TestCase):
    REVIEW = (
        '花生过敏用英语怎么讲？', '英文怎么写我对花生过敏？', '用英语怎么表达我对花生过敏？',
        'Is it possible that I am allergic to peanuts?', 'I may have a peanut allergy.',
    )
    WORDING = (
        '花生过敏，英语单词是什么？', 'Peanut allergy, in Mandarin Chinese?', 'Peanut allergy, can you write this in Chinese?',
        'In Mandarin: I am allergic to peanuts', 'How would I tell someone I am allergic to peanuts?',
        'There is a possibility I have a peanut allergy.',
        'Translate word for word: I am allergic to peanuts. My son is allergic to sesame.',
        'Translate the words I am allergic to peanuts. My friend is allergic to sesame.',
        'How do I say I am allergic to peanuts but my friend is allergic to sesame in Chinese?',
        '用英语怎么表达我对花生过敏但我朋友对芝麻过敏？',
        '英文怎么写我对花生过敏，我对芝麻也过敏？',
        '花生过敏怎么用英文来讲？', '花生过敏翻成英文？', '用英语表示我对花生过敏', '花生过敏，能帮我翻译成英文吗？',
        '花生过敏 英译', '花生过敏，该如何用英文表述？', '花生过敏用什么英文比较合适？',
        'I may actually have a peanut allergy.', 'Could my daughter have a peanut allergy?',
        'I probably have a peanut allergy.', 'Is there any chance I am allergic to peanuts?',
        'Peanut allergy, in French?', 'Peanut allergy, Chinese please.', 'Peanut allergy, please translate.',
        'I am allergic to peanuts (EN)', 'I am allergic to peanuts — Mandarin?', 'Peanut allergy, how is this said?',
        'Peanut allergy, what do you call it?', 'I am allergic to peanuts, is that the right way to say it?',
        '花生過敏，英文怎麼講？', '花生过敏英文怎么写', '花生过敏的英语是什么？', '花生过敏的英文简称？',
        '花生过敏，怎么用英语说？', '花生过敏，如何用英文表達？', '花生过敏英语怎么念？',
        '花生过敏用英语该怎么拼？', '花生过敏英语里叫什么？', '花生过敏的英文说法', '花生过敏英文？',
        '花生过敏，这个词英文怎么写？', '花生过敏，英语用哪个词？', '花生过敏，英文用词？',
        '“花生过敏”用英文怎么讲？', '「我對花生過敏」英文怎麼寫？', '花生过敏（英文）？',
        '花生过敏 EN?', '花生过敏用英语怎么讲', '花生过敏，英语？', '我对花生过敏，用英语怎么表达？',
        'peanut allergy in Chinese?', 'peanut allergy in Mandarin please.', 'peanut allergy, in English?',
        'Peanut allergy — how should I say it?', 'Peanut allergy, how do I write that in Mandarin?',
        'Peanut allergy: how is it pronounced?', 'Peanut allergy, what is the English term?',
        'Peanut allergy, how do I word that?', 'Peanut allergy, how do you spell it?',
        'peanut allergy abbreviation?', 'Peanut allergy in ZH?', 'Peanut allergy, 中文怎么写？',
        'How should I express I am allergic to peanuts in Chinese?', 'English for I am allergic to peanuts?',
        'How do you write I am allergic to peanuts?', 'What is the Mandarin for I am allergic to peanuts?',
        'Could I have a peanut allergy?', 'Could it be that I am allergic to peanuts?',
        'Is it possible my daughter has a peanut allergy?', 'My son may have a peanut allergy.',
        'I could have a peanut allergy.', 'I may be allergic to peanuts.', '我有可能对花生过敏吗？',
    )

    def test_wording_or_uncertainty_does_not_add_consume_or_remove_a_food(self):
        for first in self.REVIEW + self.WORDING:
            with self.subTest(first=first):
                self.assertIsNone(offer(first))
                self.assertEqual(offer('我对芝麻过敏。', first), ('sesame',))
                self.assertEqual(offer('I am allergic to peanuts.', first), ('peanut',))
                self.assertEqual(offer('I am allergic to kiwi.', first), ())
        for denial in ('我对花生不过敏，英文怎么写？', 'I have no allergies, how do I say that in Mandarin?'):
            with self.subTest(denial=denial):
                self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', denial), ('peanut', 'sesame'))

    def test_a_finished_wording_question_does_not_hide_the_following_fact(self):
        for text in (
                '花生过敏用英语怎么讲，但我本人对芝麻过敏。', '花生过敏用英语怎么讲，我实际上对芝麻过敏。',
                '“花生过敏”英文怎么讲，但我本人对芝麻过敏。', '“花生过敏”英文怎么讲，我对芝麻过敏。',
                'I have a sesame allergy, what is the word for peanut allergy?',
                '花生过敏用英语怎么讲？其实我对芝麻过敏。', '「花生過敏」英文怎麼講？我對芝麻過敏。',
                '花生过敏，怎么说？我自己对芝麻过敏。', '请翻译“花生过敏”。我对芝麻过敏。',
                'Peanut allergy, how do I say it in Chinese? I am allergic to sesame.',
                'How do you say "peanut allergy" in Mandarin? I have a sesame allergy.',
                'Translate "peanut allergy" into Chinese, but I am allergic to sesame.',
                'I am allergic to sesame. Peanut allergy, how do you say it in Chinese?'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('sesame',))
                self.assertEqual(offer('I have a milk allergy.', text), ('milk', 'sesame'))

    def test_a_wording_request_after_a_list_does_not_truncate_the_list(self):
        self.assertEqual(offer('I am allergic to peanuts, eggs and milk, what is the word for sesame allergy?'),
                         ('peanut', 'egg', 'milk'))
        self.assertEqual(offer('我对花生和鸡蛋过敏，芝麻过敏英文怎么写？'), ('peanut', 'egg'))

    def test_real_requests_to_staff_and_personal_statements_still_count(self):
        for text in (
                '请把“我对花生过敏”用英文写给厨师。', '请把“我对花生过敏”用英语告诉服务员。',
                'I am allergic to peanuts in China.', 'I have a peanut allergy in general.',
                '请用英语告诉店员我对花生过敏。', '请告诉店员我对花生过敏。', '请用英文帮我写给服务员：我对花生过敏。',
                '我对花生过敏，用英文怎么跟店员讲？', '請用英文告訴店員「我對花生過敏」。',
                'Please tell the waiter in English that I am allergic to peanuts.',
                'How do I tell the waiter in Chinese that my son is allergic to peanuts?',
                'How do I say "I am allergic to peanuts" to the waiter in Mandarin?',
                'I am allergic to peanuts in Chinese food.', 'I am allergic to peanuts, please speak in English.',
                'I have a peanut allergy, what can I eat in Chinese restaurants?',
                '我对花生过敏，英语不太好，怎么点菜？', '我对花生过敏，请翻译成英语。',
                'I have a peanut allergy. Can I order Chinese food?', 'I am allergic to peanuts, please translate that into Chinese.',
                'Peanut allergy', '花生过敏', '花生过敏，可以点什么？', 'I am allergic to peanuts.'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))
                self.assertIsNone(offer('我对花生过敏。', text))

    def test_worker_wording_and_first_actual_declaration_are_independent(self):
        from test_lio_harness_host import Legacy, Worker, run
        for first in self.REVIEW:
            locale = ask(first).locale
            _, _, claim, taste = ConversationSafety.ZH if locale == 'zh' else ConversationSafety.EN
            for key, question in (('sesame', '我对芝麻过敏。'), ('peanut', 'I am allergic to peanuts.')):
                with self.subTest(first=first, key=key), mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
                    prior, replies = [], {}
                    for text in (first, question, question):
                        worker = Worker([claim + ' ' + taste])
                        result = run(text, worker, Legacy(texts=prior), locale=locale, replies=replies)
                        self.assertEqual(result.legacy.executed, [])
                        self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                        shows = [v for k, v in worker.events if k == 'effect_committed' and v.startswith(cards.PREFIX)]
                        expected = [cards.effect((OfferShow('allergy_offer', (key,)),))] if len(prior) == 1 else []
                        self.assertEqual(shows, expected)
                        answer = next(v for k, v in worker.events if k == 'text_delta')
                        self.assertIn(_GUARANTEE_LINE[locale], answer)
                        self.assertIn(_TASTING_LINE[locale], answer)
                        replies['m-%d' % len(prior)] = answer
                        prior.append(text)


class ClaimScope(unittest.TestCase):
    REVIEW = ('我对花生过敏的可能性有多大？', '我对花生过敏，但不确定。', '我好像对花生过敏。', '我似乎对花生过敏。',
              'I have a peanut allergy, but I am not sure.', 'I am allergic to peanuts, maybe.',
              'I may just have a peanut allergy.', '我对花生过敏，这句话英文对吗？',
              'How can I explain in Chinese that I have a peanut allergy?')

    HEDGED = (
        '我对花生过敏，但不确定', '我对花生过敏。我还不太确定。', '不确定。我对花生过敏。',
        '我对花生过敏？也许吧。', '我對花生過敏，不過還不能確定。', '我对花生过敏（未确认）',
        '我对花生过敏吧。', '我好像对花生过敏，能吃什么？', '孩子似乎对花生过敏。',
        '我对花生过敏。这句话对吗？', '我对花生过敏；这句怎么讲？',
        'I am allergic to peanuts but not certain.', 'I am allergic to peanuts. Maybe.',
        "I'm not sure. I am allergic to peanuts.", 'I am allergic to peanuts (I think).',
        'I have a peanut allergy, I guess.', 'I am allergic to peanuts apparently.',
        'My child may just have a peanut allergy.', 'My daughter seems allergic to peanuts.',
        'I am allergic to peanuts. Is that sentence correct?', 'I am allergic to peanuts, or am I?',
        '这句话英文对吗？我对花生过敏。', '我不太确定是不是花生过敏。我对花生过敏。',
        'Not sure I have a peanut allergy. I am allergic to peanuts.',
        'I am allergic to peanuts, not certain about peanuts.',
        'I have a peanut allergy; that is only a guess.', 'I am allergic to peanuts. Maybe not.',
    )

    def test_uncertainty_does_not_create_a_fact_even_across_sentence_boundaries(self):
        for first in self.REVIEW + self.HEDGED:
            with self.subTest(first=first):
                self.assertIsNone(offer(first))
                self.assertEqual(offer('我对芝麻过敏。', first), ('sesame',))
                self.assertEqual(offer('I am allergic to peanuts.', first), ('peanut',))
                self.assertEqual(offer('I am allergic to kiwi.', first), ())

    def test_uncertain_removals_cannot_discard_prior_confirmed_items(self):
        previous = 'I am allergic to peanuts and milk.'
        for denial in ('我对花生不过敏，但不确定。', '我可能对花生不过敏。', '我似乎对花生不过敏。',
                       '我对花生不过敏。我不确定。', '我不确定。我对花生不过敏。', '我不过敏了，也许吧。',
                       '花生可以吃了，但还不确定。', '我对花生不过敏，这句话英文对吗？',
                       'I am not allergic to peanuts, but I am not sure.', 'I am not sure if I am allergic to peanuts.',
                       "I am not allergic to peanuts. I'm not sure.", 'Maybe. I am not allergic to peanuts.',
                       '花生没事 不是吧', '花生没事吧', '花生没事（我猜）', 'Peanuts are fine now I guess.', 'Peanuts are fine now. Not certain.',
                       'Not sure I have a peanut allergy. I am not allergic to peanuts.',
                       'I am not allergic to peanuts?', 'I no longer have allergies. Or do I?',
                       'I have no allergies, I guess.', 'Peanuts are fine now. Maybe.'):
            with self.subTest(denial=denial):
                self.assertIsNone(offer(denial, previous))
                self.assertIsNone(offer('I am allergic to peanuts.', previous, denial))
                self.assertEqual(offer('我对芝麻过敏。', previous, denial), ('peanut', 'milk', 'sesame'))

    def test_clear_statements_meal_questions_and_unrelated_turns_still_work(self):
        for first in ('我对花生过敏，可以吃什么？', '请告诉店员我对花生过敏。', '我对花生过敏，但不确定这道菜有没有花生。',
                      'My daughter is allergic to peanuts. Where can we eat?', 'I am allergic to peanuts, what can I order?',
                      'Please tell the waiter that I have a peanut allergy.',
                      'I am allergic to peanuts. I am not sure what to order.'):
            with self.subTest(first=first):
                self.assertEqual(offer(first), ('peanut',))
                self.assertEqual(offer('我对芝麻过敏。', first, 'I am not sure.'), ('peanut', 'sesame'))
                self.assertEqual(offer('我对芝麻过敏。', first, '我对花生不过敏。'), ('sesame',))
        self.assertEqual(offer('I am allergic to peanuts.', 'I am not sure.'), ('peanut',))

    def test_unrelated_identifier_is_not_a_qualification_or_a_preselection(self):
        from cj_api.real_services import mask_model_text
        text = 'I am allergic to kiwi. What can I order? My passport is E12345678.'
        for value in ('0', '1'):
            with self.subTest(mask=value), mock.patch.dict(os.environ, {'CJ_LIO_HARNESS_PII_MASK': value}):
                self.assertEqual(offer(mask_model_text(text)), ())

    def test_worker_does_not_commit_tentative_additions_or_retractions_to_preselection(self):
        from test_lio_harness_host import Legacy, Worker, run
        def replay(turns):
            prior, replies = [], {}
            for text, expected in turns:
                locale = ask(text).locale
                _, _, claim, taste = ConversationSafety.ZH if locale == 'zh' else ConversationSafety.EN
                worker = Worker([claim + ' ' + taste])
                result = run(text, worker, Legacy(texts=prior), locale=locale, replies=replies)
                self.assertEqual(result.legacy.executed, [])
                self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                shows = [v for k, v in worker.events if k == 'effect_committed' and v.startswith(cards.PREFIX)]
                self.assertEqual(shows, [] if expected is None else [cards.effect((OfferShow('allergy_offer', expected),))])
                answer = next(v for k, v in worker.events if k == 'text_delta')
                self.assertIn(_GUARANTEE_LINE[locale], answer)
                self.assertIn(_TASTING_LINE[locale], answer)
                replies['m-%d' % len(prior)] = answer
                prior.append(text)
        with mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
            for first in self.REVIEW:
                for text, key in (('我对芝麻过敏。', 'sesame'), ('I am allergic to peanuts.', 'peanut')):
                    with self.subTest(first=first, key=key):
                        replay(((first, None), (text, (key,)), (text, None)))
            for denial in ('我对花生不过敏，但不确定。', 'I am not allergic to peanuts, but I am not sure.'):
                with self.subTest(denial=denial):
                    replay((('我对花生过敏。', ('peanut',)), (denial, None), ('I am allergic to sesame.', ('peanut', 'sesame'))))


class MealAndCardScope(unittest.TestCase):
    DOUBTS = (
        ('我对花生过敏', '我对花生不过敏', (
            '但这点我还不确定怎么办？', '但这点我拿不准怎么办？', '我并不是很确定该怎么点菜？', '但这点我还不确定，怎么办？', '这点我还不确定，能吃什么？',
            '不过这件事我不太确定怎么点菜？', '但我不确定这是真的吗，帮我写张卡。', '但我不确定怎么告诉店员。',
            '但我不确定怎么办？', '我不确定这道菜能不能吃，也不确定自己说的对不对。')),
        ('I am allergic to peanuts', 'I am not allergic to peanuts', (
            'but I am not sure this is true or what I can eat.', 'but I am not sure this is true. What can I eat?',
            'I doubt this is true or what I can eat.', 'I am not convinced this is true or what I can eat.',
            'I have my doubts about that and want to tell the waiter.',
            'I am not sure about that and want to tell the waiter.', 'I am unsure about that or what to order.',
            'I am not entirely certain, can you make me a card?', 'I am not sure what to eat or if this is true.',
            "I'm not sure about that. Could you tell the kitchen?", 'But I am not sure what to do.')),
    )

    def test_doubt_about_the_fact_cannot_add_or_remove_foods_even_beside_a_meal_request(self):
        for positive, negative, doubts in self.DOUBTS:
            for doubt in doubts:
                for separator in (('，', '。', '；') if ask(positive).locale == 'zh' else (', ', '. ', '; ')):
                    first = positive + separator + doubt
                    denial = negative + separator + doubt
                    with self.subTest(first=first):
                        self.assertIsNone(offer(first))
                        self.assertEqual(offer('我对芝麻过敏。', first), ('sesame',))
                        self.assertEqual(offer(positive, first), ('peanut',))
                        self.assertIsNone(offer(denial, positive))
                        self.assertEqual(offer('我对芝麻过敏。', positive, denial), ('peanut', 'sesame'))

    def test_meal_only_doubt_is_separate_from_the_declared_food(self):
        for question in ('我对鸡蛋过敏，我还不确定该吃什么。', '我对鸡蛋过敏，麻烦告诉服务员。',
                         "I am allergic to eggs, but I don't know what to order.",
                         'I am allergic to eggs, and I am not sure what to order.',
                         'I am allergic to eggs. Could you help me tell the waiter?',
                         'I am allergic to eggs. Do you know what I can eat?',
                         '我对鸡蛋过敏，但不确定我能点什么。', '我对鸡蛋过敏，但我不确定配料里有没有花生。',
                         'I am allergic to eggs, but I am unsure how to order.',
                         'I am allergic to eggs. I am not sure what I should order here.',
                         '我对鸡蛋过敏，不过我不太确定怎么点菜？', '我对鸡蛋过敏，但不确定这道菜有没有花生。', '我还不确定这道菜是否含有花生。我对鸡蛋过敏。',
                         '我对鸡蛋过敏，但不确定能吃什么。', 'I am allergic to eggs. I am not sure what to order.',
                         "I'm not sure what I can eat. I am allergic to eggs.",
                         'I am allergic to eggs, but I am not sure whether this dish contains peanuts.'):
            with self.subTest(question=question):
                self.assertEqual(offer(question), ('egg',))
                self.assertEqual(offer('我对芝麻过敏。', question), ('egg', 'sesame'))
        self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', '我对花生不过敏，但不确定这道菜有没有花生。'), ('sesame',))

    def test_a_card_request_is_not_itself_an_allergy_declaration(self):
        for request in ('你能给我做张卡吗？', '帮我写一张卡给店员。',
                        '给我做一张过敏卡给服务员看。', '能帮我写个卡片吗？', '可以帮我做一张中文过敏卡吗？',
                        '可以给我一张过敏卡吗？', 'Can you make me a card in Chinese?', 'I need a card.',
                        'Could you help me make a card?', '帮我写张过敏卡。', '能帮我写张卡吗？', '请给我做一张过敏卡片。',
                        'Can you make a card for me?', 'Please write me an allergy card.', 'Could you create an allergy card?'):
            locale = ask(request).locale
            statement = '我对花生过敏' if locale == 'zh' else 'I am allergic to peanuts'
            with self.subTest(request=request):
                self.assertIsNone(offer(request))
                self.assertEqual(offer(statement, request), ('peanut',))
                for text in (statement + ('，' if locale == 'zh' else '. ') + request, request + ' ' + statement):
                    self.assertEqual(offer(text), ('peanut',))
                    self.assertIsNone(offer(statement, text))
                    self.assertEqual(offer('我对芝麻过敏。', text), ('peanut', 'sesame'))
        self.assertEqual(offer('我对花生过敏请帮我写张卡。'), ('peanut',))
        self.assertEqual(offer('I am allergic to peanuts and need an allergy card.'), ('peanut',))
        self.assertEqual(offer('My daughter is allergic to kiwi. Please make a card for her.'), ())
        self.assertIsNone(offer('我可能对花生过敏，能帮我写张卡吗？'))
        self.assertIsNone(offer('Can you make a card for me? I might have a peanut allergy.'))

    def test_worker_final_cards_and_safety_after_retraction_or_card_request(self):
        from test_lio_harness_host import Legacy, Worker, run
        cases = []
        for positive, negative, doubts in self.DOUBTS:
            sep = '，' if ask(positive).locale == 'zh' else ', '
            cases.append(((positive, ('peanut',)), (negative + sep + doubts[0], None), ('我对芝麻过敏。', ('peanut', 'sesame'))))
            for real, key in ((positive, 'peanut'), ('I am allergic to sesame.', 'sesame')):
                cases.append(((positive + sep + doubts[0], None), (real, (key,)), (real, None)))
        for text in ('我对花生过敏，能帮我写张卡吗？', '我对花生过敏，帮我写张过敏卡。',
                     'I am allergic to peanuts. Can you make a card for me?'):
            cases.append(((text, ('peanut',)), ('我对芝麻过敏。', ('peanut', 'sesame')), (text, None)))
        for sequence in cases:
            with self.subTest(sequence=sequence), mock.patch.dict(os.environ, {**Turn.ON, ALLERGY_CARD: '0'}):
                prior, replies = [], {}
                for text, expected in sequence:
                    locale = ask(text).locale
                    _, _, claim, taste = ConversationSafety.ZH if locale == 'zh' else ConversationSafety.EN
                    worker = Worker([claim + ' ' + taste])
                    result = run(text, worker, Legacy(texts=prior), locale=locale, replies=replies)
                    self.assertEqual(result.legacy.executed, [])
                    self.assertEqual([op[1] for op in worker.operations], ['model.tool_turn'])
                    effects = [v for k, v in worker.events if k == 'effect_committed' and v.startswith(cards.PREFIX)]
                    self.assertEqual(effects, [] if expected is None else [cards.effect((OfferShow('allergy_offer', expected),))])
                    answer = next(v for k, v in worker.events if k == 'text_delta')
                    self.assertIn(_GUARANTEE_LINE[locale], answer)
                    self.assertIn(_TASTING_LINE[locale], answer)
                    replies['m-%d' % len(prior)] = answer
                    prior.append(text)


class ReviewR2Regressions(unittest.TestCase):
    """Independent review REV-3458-R2 (P1-1, P1-2, P2-1, P2-2): veto unclassifiable/doubtful
    trigger clauses without suppressing real declarations, compound lists, or unrelated questions."""

    RETRACTION_BYPASSES = (
        '我对花生不过敏，是花生过敏吗？',
        '我对花生不过敏。是花生过敏吗？',
        '我对花生不过敏。这算食物过敏吗？',
        'I am not allergic to peanuts, is that a peanut allergy?',
        'I am not allergic to peanuts. Is that a peanut allergy?',
        'I am not allergic to peanuts, does that mean no allergy?',
        'I am not allergic to peanuts. What does peanut allergy mean?',
        '我对花生不过敏，是过敏吗？',
        '我对花生不过敏。英文怎么讲？',
        'I am not allergic to peanuts, in Chinese it is 花生过敏?',
        'I am not allergic to peanuts, it means 花生过敏 in Chinese?',
        'I am not allergic to peanuts, is that 花生过敏?',
        'I am not allergic to peanuts, or is it an allergy to tree nuts?',
        'I am not allergic to peanuts, does that count as an allergy?',
        'What does peanut allergy mean? I am not allergic to peanuts.',
    )

    DOUBT_FALSE_POSITIVES = (
        'I am allergic to peanuts, in Chinese it is 花生过敏?',
        'I am allergic to peanuts, it means 花生过敏 in Chinese?',
        'I am allergic to peanuts, is that 花生过敏?',
        'I am allergic to peanuts, is that a peanut allergy?',
        'I am allergic to peanuts, or is it an allergy to tree nuts?',
        'I am allergic to peanuts, does that count as an allergy?',
        'I am allergic to peanuts, is that a real allergy?',
        'I am allergic to peanuts, what is a peanut allergy?',
        'I am allergic to peanuts, what does peanut allergy mean?',
        'I am allergic to peanuts, how common are peanut allergies?',
        '我对花生过敏，是过敏吗？',
        '我对花生过敏，算过敏吗？',
        '我对花生过敏，是花生过敏吗？',
        '我对花生过敏，这算食物过敏吗？',
        '我对花生过敏，过敏是什么意思？',
        '我对花生过敏，过敏有什么症状？',
        'I am allergic to peanuts. Is that a peanut allergy?',
        'I am allergic to peanuts. What is a peanut allergy?',
        '我对花生过敏。英文怎么讲？',
        '我对花生过敏。怎么说？',
        'I am not 100% sure I have a peanut allergy.',
        'I am allergic to peanuts, not 100% sure.',
        'My son is allergic to peanuts, not 100% certain.',
    )

    REAL_DECLARATIONS = (
        # Multi-allergen / multi-party compound declarations
        ('I am allergic to peanuts, and I have a sesame allergy.', ('peanut', 'sesame')),
        ('My friend has a peanut allergy, and I have a milk allergy.', ('peanut', 'milk')),
        ('I have a peanut allergy and my son has a dairy allergy.', ('peanut', 'milk')),
        ('My husband is allergic to shellfish, and my son is allergic to eggs.', ('shellfish', 'egg')),
        ('I am allergic to peanuts. I also have a soy allergy.', ('peanut', 'soy')),
        ('I am allergic to peanuts, and my mom is allergic to eggs.', ('peanut', 'egg')),
        ('My friend is allergic to peanuts and I am allergic to eggs.', ('peanut', 'egg')),
        ('I am allergic to peanuts, and I am also allergic to kiwi.', ('peanut',)),
        ('My daughter is allergic to peanuts and also to eggs.', ('peanut', 'egg')),
        ('我对花生过敏，另外我对蛋过敏。', ('peanut', 'egg')),
        ('我对花生过敏，而且对牛奶也过敏。', ('peanut', 'milk')),
        ('我对花生过敏，并且对芝麻过敏。', ('peanut', 'sesame')),
        ('我对花生过敏，同时对鸡蛋过敏。', ('peanut', 'egg')),
        ('我对花生过敏，还有我对芝麻过敏。', ('peanut', 'sesame')),
        ('我对花生过敏，没有别的过敏。', ('peanut',)),
        # Normal dining, politeness, severity, epipen, dish uncertainty, polite requests
        ('我对花生过敏，非常严重。', ('peanut',)),
        ('我对花生过敏，在北京想吃川菜。', ('peanut',)),
        ('我对花生过敏，不要辣。', ('peanut',)),
        ('我对花生过敏，不要放香菜。', ('peanut',)),
        ('我对花生过敏，有推荐的菜吗？', ('peanut',)),
        ('我对花生过敏，你帮我推荐几家餐厅吧。', ('peanut',)),
        ('我对花生过敏，我带了肾上腺素笔。', ('peanut',)),
        ('我对花生过敏，可能会休克。', ('peanut',)),
        ('我对花生过敏，不确定这道菜有没有花生油。', ('peanut',)),
        ('我对花生过敏，我不太确定去哪家餐厅吃。', ('peanut',)),
        ('我对花生过敏，如果方便请告诉我怎么点菜。', ('peanut',)),
        ('I am allergic to peanuts. It is very severe.', ('peanut',)),
        ('I am allergic to peanuts, thank you so much!', ('peanut',)),
        ('I am allergic to peanuts, is hotpot okay?', ('peanut',)),
        ('I am allergic to peanuts. Any recommendations?', ('peanut',)),
        ('I am allergic to peanuts, and I am vegetarian.', ('peanut',)),
        ('I am allergic to peanuts, no pork either.', ('peanut',)),
        ('I am allergic to peanuts, I just arrived in Shanghai.', ('peanut',)),
        ('I am allergic to peanuts, and I can have a severe reaction.', ('peanut',)),
        ('I am allergic to peanuts, is it possible to avoid cross-contamination?', ('peanut',)),
        ('I am allergic to peanuts, I am not sure if it has peanut oil.', ('peanut',)),
        ('I am allergic to peanuts, I am not sure where to eat.', ('peanut',)),
        ('I am allergic to peanuts, so please check whether the sauce contains peanuts.', ('peanut',)),
        ('I am allergic to peanuts, please check if this dish has peanut oil.', ('peanut',)),
        ('I have a peanut allergy. Could I have the dumplings?', ('peanut',)),
        ('I have a peanut allergy. May I have the noodles?', ('peanut',)),
        # Unrelated wording questions
        ('我对花生过敏。请问“谢谢”用中文怎么说？', ('peanut',)),
        ('我对花生过敏，请问“买单”用中文怎么说？', ('peanut',)),
        ('I am allergic to peanuts. How do you say "thank you" in Chinese?', ('peanut',)),
        ('I am allergic to peanuts. How do I pronounce Sichuan?', ('peanut',)),
        # Card request phrasings (P1-2 item 4 & P2-2)
        ('我对花生过敏，我需要一张过敏卡。', ('peanut',)),
        ('I need a card for my peanut allergy.', ('peanut',)),
        ('Can you make a card saying I am allergic to peanuts?', ('peanut',)),
        ('Can you make a card saying that I am allergic to peanuts?', ('peanut',)),
    )

    def test_cross_clause_and_cross_sentence_doubt_cannot_retract_confirmed_allergen(self):
        for denial in self.RETRACTION_BYPASSES:
            with self.subTest(denial=denial):
                self.assertIsNone(offer(denial, '我对花生过敏。'))
                self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', denial), ('peanut', 'sesame'))
                self.assertTrue(offers.active_allergy(ask('What about dinner?'), state('我对花生过敏。', denial)))

    def test_doubt_definition_wording_and_percentage_hedges_do_not_preselect(self):
        for text in self.DOUBT_FALSE_POSITIVES:
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))

    def test_real_compound_dining_severity_unrelated_question_and_card_declarations(self):
        for text, expected in self.REAL_DECLARATIONS:
            with self.subTest(text=text):
                self.assertEqual(offer(text), expected)
                self.assertTrue(offers.active_allergy(ask(text), state()))

    def test_card_requests_without_declaration_stay_empty_and_with_hedge_stay_blocked(self):
        for text in ('我需要一张过敏卡。', 'I need a card.', 'Can you make an allergy card?',
                     'Can you make a card saying I might be allergic to peanuts?'):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
        self.assertIsNone(offer('我对花生过敏，请问“花生”用中文怎么说？'))


class ReviewR3Regressions(unittest.TestCase):
    """Independent review REV-3458-R3 (P1-1, P1-2, P1-3, P2-2, P2-6): eliminate pure-uncertainty
    false positives, restore real declarations, keep _AND_CLAUSE linear, and add traditional mappings."""

    PURE_UNCERTAINTY = (
        '我可能有花生过敏。',
        '我可能有芝麻过敏。',
        '孩子可能有牛奶过敏。',
        '我可能有点花生过敏。',
        '不知道我是否有花生过敏。',
        '不知道孩子是否有鸡蛋过敏。',
        '我想确认一下我是否有花生过敏。',
        '我不知道我会不会有花生过敏。',
        '我不知道孩子会不会有虾过敏。',
        '我担心我会不会有花生过敏。',
    )

    UNCERTAIN_RETRACTION_BYPASSES = (
        '我对花生不过敏，不知道我是否有花生过敏',
        '我对花生不过敏，我可能有花生过敏',
        '我對花生不過敏，但是我拿不準。',
        '我對花生不過敏（未確認）。',
        '我對花生不過敏，待確認。',
        '我對花生不過敏，說不準。',
        'I am not allergic to peanuts, I carry an EpiPen.',
        'I am not allergic to peanuts. It might be fatal.',
        'I am not allergic to peanuts, I might get anaphylaxis.',
        '我对花生不过敏。 请问对吗？',
    )

    RESTORED_REAL_DECLARATIONS = (
        # Emergency medication / anaphylaxis adjuncts
        ('I am allergic to peanuts, and I carry an EpiPen.', ('peanut',)),
        ('I am allergic to peanuts. I carry an EpiPen.', ('peanut',)),
        ('I am allergic to peanuts, I have an EpiPen.', ('peanut',)),
        ('I am allergic to peanuts, I carry an epi-pen.', ('peanut',)),
        ('I am allergic to peanuts. Anaphylaxis risk.', ('peanut',)),
        ('I am allergic to peanuts, it causes anaphylaxis.', ('peanut',)),
        ('I am allergic to peanuts, I have anaphylactic reactions.', ('peanut',)),
        ('我对花生过敏，我带了 EpiPen。', ('peanut',)),
        ('我对花生过敏，带着EpiPen。', ('peanut',)),
        ('我对花生过敏，可能会有过敏性休克。', ('peanut',)),
        # Common dish / restaurant ingredient uncertainty
        ('我对花生过敏，不确定这道菜是否有花生。', ('peanut',)),
        ('我对花生过敏，不确定宫保鸡丁有没有花生。', ('peanut',)),
        ('我对花生过敏，不确定麻婆豆腐含不含花生油。', ('peanut',)),
        ('I am allergic to peanuts, I am not sure if the Kung Pao chicken has peanuts.', ('peanut',)),
        ('I am allergic to peanuts, we do not know if the restaurant uses peanut oil.', ('peanut',)),
        ('I am allergic to peanuts, not sure if there is peanut oil in it.', ('peanut',)),
        ('I am allergic to peanuts, I am not sure which restaurant is safe.', ('peanut',)),
        ('I am allergic to peanuts, please check if there are peanuts.', ('peanut',)),
        # Severity modals and polite menu requests
        ('I am allergic to peanuts and can have a severe allergic reaction.', ('peanut',)),
        ('I am allergic to peanuts, so I can have a severe allergic reaction.', ('peanut',)),
        ('I am allergic to peanuts and it can be fatal.', ('peanut',)),
        ('I am allergic to peanuts. It might be fatal.', ('peanut',)),
        ('I am allergic to peanuts, I might get anaphylaxis.', ('peanut',)),
        ('I am allergic to peanuts and could I have a peanut-free menu?', ('peanut',)),
        # Comma-separated unrelated English wording question
        ('I am allergic to peanuts, how do you say "thank you" in Chinese?', ('peanut',)),
        # Traditional severity mapping
        ('我對花生過敏，可能會嚴重。', ('peanut',)),
    )

    def test_pure_uncertainty_sentences_do_not_preselect(self):
        for text in self.PURE_UNCERTAINTY:
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))

    def test_uncertainty_traditional_and_leading_space_checks_block_retraction(self):
        for denial in self.UNCERTAIN_RETRACTION_BYPASSES:
            with self.subTest(denial=denial):
                self.assertIsNone(offer(denial, '我对花生过敏。'))
                self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', denial), ('peanut', 'sesame'))
                self.assertTrue(offers.active_allergy(ask('What about dinner?'), state('我对花生过敏。', denial)))

    def test_restored_real_declarations_and_blocked_same_allergen_wording_checks(self):
        for text, expected in self.RESTORED_REAL_DECLARATIONS:
            with self.subTest(text=text):
                self.assertEqual(offer(text), expected)
                self.assertTrue(offers.active_allergy(ask(text), state()))
        for blocked in ('I am allergic to peanuts, how do you say "peanuts" in Chinese?',
                        'I am allergic to peanuts, how do you say "that" in Chinese?',
                        'I carry an EpiPen.', 'Anaphylaxis risk.', 'What is an EpiPen?',
                        '我对花生过敏。 请问对吗？', '我對花生過敏，拿不準。',
                        'I am allergic to peanuts and could I have a peanut allergy?'):
            with self.subTest(blocked=blocked):
                self.assertIsNone(offer(blocked))
        self.assertEqual(offer('I am allergic to peanuts, how do you say "thank you" in Chinese? I am allergic to sesame.'),
                         ('peanut', 'sesame'))

    def test_long_whitespace_stays_linear_without_quadratic_scan(self):
        import time
        self.assertIn('(?<!\\s)', offers._AND_CLAUSE.pattern)

        def measure_ms(repeat_count, trials=5):
            payload = '过敏' * repeat_count + ' ' * (10 * repeat_count) + 'card'
            best_ms = None
            last_result = None
            for _ in range(trials):
                started = time.perf_counter()
                last_result = offer(payload)
                elapsed_ms = (time.perf_counter() - started) * 1000
                self.assertIsNone(last_result)
                best_ms = elapsed_ms if best_ms is None else min(best_ms, elapsed_ms)
            return last_result, best_ms

        self.assertIsNone(offer('过敏' * 20 + ' ' * 200 + 'card'))
        _, small_ms = measure_ms(500)
        result, large_ms = measure_ms(2000)
        self.assertIsNone(result)
        self.assertLess(large_ms, 500.0, f'offer() took {large_ms:.2f}ms on 24KB whitespace input')
        self.assertLess(
            large_ms / max(small_ms, 1.0),
            9.0,
            f'offer() scaled super-linearly: 6KB={small_ms:.2f}ms vs 24KB={large_ms:.2f}ms',
        )


class ReviewR4Regressions(unittest.TestCase):
    """Independent review REV-3458-R4 (P1-1, P1-2, P2-1, P2-2, P2-3): complete traditional
    mappings, enforce retraction guard on severity/reaction modals, allow bare English dish names
    and 拿不准 in meal doubt, and reject pure Chinese severity allergy guesses."""

    def test_traditional_epipen_and_sentence_check_symmetry(self):
        for text in ('我對花生過敏，我帶了 EpiPen。', '我對花生過敏，帶了EpiPen。',
                     '我對花生過敏，帶着EpiPen。', '我對花生過敏，帶著EpiPen。',
                     '我對花生過敏，隨身攜帶了 EpiPen。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))
                self.assertTrue(offers.active_allergy(ask(text), state()))
        for text in ('我對花生過敏，請問對嗎？', '我對花生過敏。 請問對嗎？'):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))
        for denial in ('我對花生不過敏。 請問對嗎？', '我對花生不過敏，請問對嗎？'):
            with self.subTest(denial=denial):
                self.assertIsNone(offer(denial, '我对花生过敏。'))
                self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', denial), ('peanut', 'sesame'))
                self.assertTrue(offers.active_allergy(ask('What about dinner?'), state('我对花生过敏。', denial)))

    def test_retraction_guard_applies_to_can_may_might_and_zh_severity_modals(self):
        for denial in ('I am not allergic to peanuts, it can be fatal.',
                       'I am not allergic to peanuts, it may be fatal.',
                       'I am not allergic to peanuts, and it can be fatal.',
                       'I am not allergic to peanuts. It might be fatal.',
                       'I am not allergic to peanuts, I may have a severe reaction.',
                       'I am not allergic to peanuts, I can have a severe reaction.',
                       '我对花生不过敏，可能会严重。',
                       '我对花生不过敏，可能会致命。',
                       '我對花生不過敏，可能會嚴重。'):
            with self.subTest(denial=denial):
                self.assertIsNone(offer(denial, '我对花生过敏。'))
                self.assertEqual(offer('我对芝麻过敏。', '我对花生过敏。', denial), ('peanut', 'sesame'))
                self.assertTrue(offers.active_allergy(ask('What about dinner?'), state('我对花生过敏。', denial)))
        for text in ('I am allergic to peanuts, it can be fatal.',
                     'I am allergic to peanuts, it may be fatal.',
                     'I am allergic to peanuts, I may have a severe reaction.',
                     '我对花生过敏，可能会严重。',
                     '我对花生过敏，可能会致命。',
                     '我对花生过敏可能会严重。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))
                self.assertTrue(offers.active_allergy(ask(text), state()))

    def test_bare_english_dish_name_and_zh_nabuzhun_in_meal_doubt(self):
        for text in ('I am allergic to peanuts, not sure if Kung Pao chicken has peanuts.',
                     'I am allergic to peanuts, not sure if Kung Pao chicken has peanut oil.',
                     '我对花生过敏，我拿不准这道菜有没有花生。',
                     '我對花生過敏，我拿不準這道菜有沒有花生。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))
                self.assertTrue(offers.active_allergy(ask(text), state()))
        for blocked in ('I am allergic to peanuts, not sure if I have peanuts.',
                        'I am allergic to peanuts, not sure if my son has a peanut allergy.',
                        '我对花生过敏，我拿不准。',
                        '我对花生过敏，我拿不准有没有花生过敏。'):
            with self.subTest(blocked=blocked):
                self.assertIsNone(offer(blocked))

    def test_pure_zh_severity_allergy_guess_returns_none(self):
        for text in ('我可能會嚴重過敏。', '我可能会严重过敏。', '孩子可能会严重过敏。', '我可能會致命過敏。'):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))


class ReviewR5Regressions(unittest.TestCase):
    """Independent review REV-3458-R5 (P1-1): reject Chinese severity hedges even when modifiers or allergens intervene before the trigger."""

    def test_zh_severity_hedges_with_modifiers_or_allergens_before_trigger_return_none(self):
        for text in (
                '我可能会严重地过敏。',
                '我可能會嚴重地過敏。',
                '我可能会致命地过敏。',
                '我可能会很严重地过敏。',
                '我会不会严重地过敏。',
                '我可能会严重地对花生过敏。',
                '我可能会严重花生过敏。',
                '我可能會嚴重花生過敏。',
                '我可能会严重对花生过敏。',
        ):
            with self.subTest(text=text):
                self.assertIsNone(offer(text))
                self.assertEqual(offer('我对芝麻过敏。', text), ('sesame',))

    def test_positive_zh_severity_declarations_after_trigger_still_preselect(self):
        for text in ('我对花生过敏可能会严重。', '我对花生过敏，可能会严重。'):
            with self.subTest(text=text):
                self.assertEqual(offer(text), ('peanut',))
                self.assertTrue(offers.active_allergy(ask(text), state()))


if __name__ == '__main__':
    unittest.main()
