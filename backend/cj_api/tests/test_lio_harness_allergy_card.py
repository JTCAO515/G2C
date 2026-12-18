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


class OnlyAWholeList(unittest.TestCase):
    """Review of #3326: a card with one allergen missing reads as the whole list, so anything not read in full is no card."""

    def test_no_card_when_part_of_what_was_said_cannot_be_read(self):
        for said in (
                ('My kid has peanut, egg and sesame allergies and mango ones. Lunch?',),
                ('我对花生过敏，还有鸡蛋，晚饭吃什么',),
                ('我对花生过敏，鸡蛋也不能吃。晚饭吃什么',),
                ('我对花生过敏，芒果，晚饭吃什么',),
                ('I am allergic to: peanuts, shrimp. Also eggs. dinner?',),
                ('I am allergic to peanuts, penicillin and eggs. dinner?',),
                ('I am allergic to peanuts, squid. dinner?',),
                ("I am allergic to peanuts. My wife can't eat shellfish either. dinner?",),
                ('我对花生过敏', '鸡蛋也是。晚饭吃什么'),
                ('我对花生过敏', '还有芒果。晚饭吃什么'),
                ('I am allergic to peanuts.', 'Eggs too. Where can we eat dinner?'),
                ('I am allergic to peanuts.', 'Mango too. Where can we eat dinner?'),
                ('I am allergic to peanuts.', 'Shellfish as well. dinner?')):
            with self.subTest(said=said):
                self.assertIsNone(allergy.card(ask(said[-1]), state(*said[:-1])))

    def test_no_card_for_an_allergen_outside_the_nine_alone_or_beside_one(self):
        for food in ('squid', 'octopus', 'crayfish', 'salmon', 'chestnuts', 'cheese', 'tofu', 'lychee', 'barley', 'banana'):
            with self.subTest(food=food):
                self.assertIsNone(allergy.card(ask(f'I am allergic to peanuts and {food}. Where can we eat?'), state()))
        for food in ('豆腐', '花椒', '辣椒', '荔枝', '海参', '栗子', '面粉', '榴莲'):
            with self.subTest(food=food):
                self.assertIsNone(allergy.card(ask(f'我对花生和{food}过敏，晚饭吃什么', locale='zh'), state()))

    def test_squid_and_its_kind_are_not_fish(self):
        for food in ('鱿鱼', '鲍鱼', '墨鱼', '章鱼', '甲鱼'):
            with self.subTest(food=food):
                self.assertIsNone(allergy.card(ask(f'我对{food}过敏，晚饭吃什么', locale='zh'), state()))

    def test_whole_lists_are_read(self):
        for text, zh in (('My kid has peanut, egg and sesame allergies. Where can we have lunch?', '花生、鸡蛋、芝麻'),
                         ('I am allergic to eggs, soy and sesame. What can we order?', '鸡蛋、大豆、芝麻'),
                         ('我对花生、鸡蛋和芝麻过敏，晚饭吃什么', '花生、鸡蛋、芝麻')):
            with self.subTest(text=text):
                card = allergy.card(ask(text), state())
                self.assertIsNotNone(card)
                for word in zh.split('、'):
                    self.assertIn(word, card.zh)

    def test_no_card_when_something_is_added_after_the_list(self):
        for said in (
                ("I am allergic to peanuts, can't eat squid either. dinner?",),
                ("I'm allergic to peanuts, can you also keep mango out?",),
                ('I am allergic to peanuts, so no mango please.',),
                ('I am allergic to peanuts, which restaurants avoid squid too?',),
                ('我对花生过敏，请也别放芒果。晚饭吃什么',),
                ('我对花生过敏，想吃饭但芒果也不能碰',),
                ('I am allergic to peanuts. And shellfish. Where can we eat dinner?',),
                ('I am allergic to peanuts.', 'Yes, eggs. Where for dinner?'),
                ('I am allergic to peanuts.', 'Just shellfish. Where can we eat dinner?'),
                ('I am allergic to peanuts.', 'Mango. Where can we eat dinner?'),
                ('我对花生过敏', '鸡蛋。晚饭吃什么'), ('我对花生过敏', '以及芒果。晚饭吃什么'), ('我对花生过敏', '和虾。晚饭吃什么'),
                ('My son is allergic to peanuts; my daughter to squid. dinner?',)):
            with self.subTest(said=said):
                self.assertIsNone(allergy.card(ask(said[-1]), state(*said[:-1])))

    def test_no_card_when_another_person_s_problem_food_is_said_without_the_word(self):
        for text in ('I am allergic to peanuts. My daughter is coeliac. Where can we eat?',
                     '我对花生过敏。我老婆乳糖不耐。晚饭吃什么',
                     'I am allergic to peanuts. I react badly to shrimp. Where can we eat?',
                     'I am allergic to peanuts. Shellfish makes my throat swell. Where can we eat?',
                     'I am allergic to peanuts. My wife is intolerant to dairy. Where can we eat?'):
            with self.subTest(text=text):
                self.assertIsNone(allergy.card(ask(text), state()))

    def test_no_card_when_someone_s_reaction_was_told_before_or_behind_a_polite_opening(self):
        later = 'I am allergic to peanuts. Where can we eat dinner?'
        for said in (
                ('我儿子吃鸡蛋会起疹子。', '我对花生过敏，晚饭吃什么'),
                ('Eggs make my son sick.', later),
                ('Soy alérgico a los mariscos.', later),
                ('海鲜アレルギーです', later),
                ('I am allergic to peanuts.', 'Thanks, my wife gets a rash from mango. Where can we eat dinner?'),
                ('I am allergic to peanuts.', 'What about my wife, she gets hives from mango. Where can we eat dinner?'),
                ('我对花生过敏', '谢谢，我老婆吃芒果会起疹子。晚饭吃什么'),
                ('I am allergic to peanuts.', 'Any place with no mango for my wife?'),
                ('我对花生过敏', '哪里有不放芒果的店？')):
            with self.subTest(said=said):
                self.assertIsNone(allergy.card(ask(said[-1]), state(*said[:-1])))

    def test_earlier_quotes_may_hold_another_allergen(self):
        request = ask('I am allergic to shellfish. Where can we eat lunch?')
        for earlier in ('I am allergic to peanuts.', 'I cannot eat mango.', 'Mango makes my lips swollen.', '吃芒果後我的嘴脣會腫。'):
            with self.subTest(earlier=earlier):
                self.assertIsNone(allergy.card(request, TurnState(earlier=earlier)))
        self.assertIsNotNone(allergy.card(request, TurnState(earlier='I like museums.')))

    def test_complete_non_food_preference_only(self):
        request = ask('I am allergic to shellfish. Where can we eat lunch?')
        self.assertIsNotNone(allergy.card(request, state('I like long walks.')))
        self.assertIsNone(allergy.card(request, state('I like long walks, mango is a problem.')))

    def test_other_reactions_and_ordinary_activities(self):
        for text in ('我对虾过敏。晚饭吃什么才合适，朋友吃芒果後嘴脣會腫？',
                     'I am allergic to shellfish. Where can we eat if mango leaves my son with swollen lips?',
                     'I am allergic to shellfish. Where can we get a rash guard if my son gets a rash after mango?',
                     'I am allergic to shellfish. Where can we eat if my son needs an EpiPen for mango?'):
            with self.subTest(text=text):
                self.assertIsNone(allergy.card(ask(text), state()))
        for activity in ('buy a rash guard', 'see bee hives'):
            request = ask('I am allergic to shellfish. Where can we eat lunch and ' + activity + '?')
            self.assertEqual(allergy.card(request, state()), ShowCard('ask', ZH, EN))

    def test_mixed_script_reactions_block_in_questions_and_earlier_quotes(self):
        from cj_api.lio_memory_preferences import sensitive
        for reaction in ('吃芒果会起hives', '吃芒果会起RASHES', '吃芒果后出现rash', '吃芒果会有anaphylaxis',
                         '我吃芒果需要EpiPen', '吃芒果后我会休克'):
            with self.subTest(reaction=reaction):
                self.assertTrue(sensitive(reaction))
                self.assertIsNone(allergy.card(ask('我对虾过敏。晚饭吃什么，孩子' + reaction + '？'), state()))
                self.assertIsNone(allergy.card(ask('我对虾过敏，晚饭吃什么？'), TurnState(earlier=reaction)))
        for item in ('archives', 'trash bins', 'rash guards', 'bee hives'):
            self.assertIsNotNone(allergy.card(ask('我对虾过敏。晚饭后去哪看' + item + '？'), state()))

    def test_earlier_summary_with_a_food_of_the_nine_or_a_severe_reaction_no_card(self):
        # Review P1-1: the summary used to be checked only for allergy words, so "peanuts put my son in hospital" let a
        # card through that named shellfish alone.
        request = ask('I am allergic to shellfish. Where can we eat lunch?')
        for earlier in ('Peanuts put my son in hospital last year.', '我儿子吃花生会进医院', '孩子碰了芝麻就喘不上气',
                        'My wife: eggs = ER visit.', 'My daughter carries adrenaline for sesame.'):
            with self.subTest(earlier=earlier):
                self.assertIsNone(allergy.card(request, TurnState(earlier=earlier)))
        for earlier in ('I like museums.', '我们喜欢博物馆和长城。'):
            self.assertEqual(allergy.card(request, TurnState(earlier=earlier)), ShowCard('ask', ZH, EN))

    def test_a_question_that_names_someone_a_reaction_or_a_food_of_the_nine_by_another_name_no_card(self):
        # Review P1-2: a sentence that opens like a question was waved through as "about something else" even when it
        # carried who gets ill from what. The control is the same content with an opening the old rule did not wave through.
        for said in (('我对花生过敏', '晚饭吃什么，我老婆一吃生蚝就进医院'),
                     ('我对花生过敏', '有没有不含蛤蜊的菜？晚饭吃什么'),
                     ('I am allergic to peanuts.', "Which restaurants don't use lobster or clams for my son? Where can we eat dinner?"),
                     ('I am allergic to peanuts.', 'Are oysters and scallops ok for my wife, she ends up in hospital? Where can we eat dinner?'),
                     ('I am allergic to peanuts.', 'Any kiwi gives my son trouble breathing. Where can we eat dinner?'),
                     ('我对花生过敏', '今晚吃什么，我儿子碰了芒果就喘不上气'),
                     ('我对花生过敏', '今晚孩子不吃芒果，去哪吃'),
                     ('我对花生过敏', '哪里吃饭，孩子吃芒果会喉咙发紧')):
            with self.subTest(said=said):
                self.assertIsNone(allergy.card(ask(said[-1]), state(*said[:-1])))
        # Plain questions still get the card.
        self.assertIsNotNone(allergy.card(ask('Where can we eat dinner near the Bund?'), state('I am allergic to peanuts.')))
        self.assertIsNotNone(allergy.card(ask('晚饭吃什么好，附近有火锅吗？'), state('我对花生过敏')))

    def test_an_entry_on_the_traveler_file_no_card(self):
        from cj_api.lio_harness.data import FileEntry, TravelerFile
        held = TurnState(traveler=TravelerFile(entries=(FileEntry('diet.allergy', 'Allergic to shellfish', safety=True),)))
        self.assertIsNone(allergy.card(ask('I am allergic to peanuts. Where can we eat dinner?'), held))

    def test_bare_nuts_name_peanuts_too_and_tree_nuts_do_not(self):
        for text in ('I am allergic to nuts. Where can we eat dinner?', 'I have a nut allergy. Where can we eat dinner?',
                     '我对坚果过敏，晚饭吃什么'):
            with self.subTest(text=text):
                self.assertIn('花生、坚果', allergy.card(ask(text), state()).zh)
        only = allergy.card(ask('I am allergic to tree nuts. Where can we eat dinner?'), state())
        self.assertIn('对坚果过敏', only.zh)

    def test_a_long_conversation_is_read_in_linear_time(self):
        import time
        said = ['I am allergic to shellfish.'] + ['How do I get to the station number seven by metro?'] * 400
        started = time.perf_counter()
        allergy.card(ask('Is the Bund far?'), state(*said))
        self.assertLess(time.perf_counter() - started, 1.0)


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

    def test_only_memory_handed_to_the_model_blocks_the_card_and_the_warning_stays(self):
        from cj_message import lio_safety
        question = ask('I am allergic to shellfish. What can we order for lunch?')
        with mock.patch.dict(os.environ, {ALLERGY_CARD: '1', lio_safety.NO_GUARANTEE: '1'}):
            for memory in ('given', '', 'empty', 'withheld', 'not_granted'):
                with self.subTest(memory=memory):
                    result = handle_turn(question, ports(['Order mapo tofu with no seafood risk.'],
                                                        state=TurnState(memory=memory)))
                    self.assertIn(lio_safety._GUARANTEE_LINE['en'], result.reply.text)
                    self.assertNotIn('no seafood risk', result.reply.text)
                    self.assertEqual(result.reply.cards, () if memory == 'given' else (ShowCard('ask', ZH, EN),))
                    self.assertEqual('allergy_card' in result.trace, memory != 'given')

    def test_an_active_profile_can_veto_but_never_supply_an_allergen(self):
        from cj_api.lio_harness.safety_profile import Profile, Stated
        question = ask('I am allergic to shellfish. Where can we eat dinner?')
        for keys, expected in ((('allergy:shellfish',), ShowCard('ask', ZH, EN)),
                               (('allergy:shellfish', 'allergy:peanut'), None)):
            with self.subTest(keys=keys):
                profile = Profile(tuple(Stated(key, 'message') for key in keys))
                self.assertEqual(allergy.card(question, TurnState(safety_profile=profile)), expected)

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
