"""#3325: a trip card cannot confirm a preference. Preserve real trip and memory readbacks."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_api.lio_dialogue_routes import RECEIPT_EFFECT, _message
from cj_api.lio_trip_cards import calendar_card, rich_card
from cj_message.lio_plan_needs import BOUND_EFFECT, EDIT_BOUND_EFFECT
from test_lio_calendar_cards import EXAMPLES, revision
from test_lio_rich_card import CASES
from test_lio_rich_receipt import RECEIPTS, state
from cj_message.lio_context import FOLLOW_THIS_TURN, display_answer


@patch.dict(os.environ, CJ_LIO_MEMORY_STATUS='on')
class CardClaim(unittest.TestCase):
    def test_only_the_false_sentence_changes(self):
        for index, locale, readback, claim, advice in (
                (0, 'zh', '博物馆偏好已在档。', '行程卡会确认这条偏好是否已保存。', '下午可以去外滩。'),
                (1, 'en', 'Your preference is already on file. ',
                 'The trip card will confirm once this preference is saved.', ' Visit the Bund in the afternoon.'),
                (1, 'en', 'Memory is not turned on. ',
                 "I can't store preferences myself; the app keeps them when your trip card confirms a saved plan or change.",
                 ' Visit the Bund in the afternoon.')):
            text = readback + claim + advice
            with self.subTest(locale=locale):
                self.assertEqual(display_answer(text, locale), readback + FOLLOW_THIS_TURN[index] + advice)
                with patch.dict(os.environ, CJ_LIO_MEMORY_STATUS='off'):
                    self.assertEqual(display_answer(text, locale), text)

    def test_pronoun_needs_a_whole_memory_request_and_no_trip(self):
        for index, locale, request, plan, claim in (
                (0, 'zh', '请记住我喜欢博物馆。', '请保存这份行程。', '行程卡会确认它已保存。'),
                (1, 'en', 'Please remember that I like museums and history.', 'Save my itinerary.',
                 "The trip card will confirm once it's saved.")):
            result = state('completed', claim)
            with self.subTest(locale=locale):
                self.assertEqual(display_answer(claim, locale), claim)
                for question, trip, expected in ((request, None, FOLLOW_THIS_TURN[index]),
                                                 (plan, None, claim), (request, calendar_card(revision(EXAMPLES['dated'])), claim)):
                    item = SimpleNamespace(message_id='synthetic', text=question, locale=locale)
                    row = _message(item, result, trip=trip)
                    self.assertEqual(row['answer'], expected)
                    self.assertEqual(row['trip'], trip)

    def test_questions_negation_and_itinerary_confirmation_are_unchanged(self):
        for locale, text in (
                ('zh', '行程卡不会确认偏好是否已保存。'),
                ('zh', '行程卡会确认这条偏好是否已保存？'),
                ('zh', '行程卡会确认行程是否已保存。'),
                ('zh', '素食偏好已保存。行程卡会显示这份行程。'),
                ('en', 'The trip card will not confirm this preference.'),
                ('en', "They wrote 'Hi. The trip card confirms this preference is saved. Is it true?'"),
                ('en', "Your trip card confirms the preference."),
                ('zh', '原话是『第一句。行程卡会确认这条偏好是否已保存。』'),
                ('en', 'The trip card will confirm this preference?'),
                ('en', 'Your trip card confirms a saved plan or change.'),
                ('en', 'The trip card will confirm the itinerary based on your saved preferences.')):
            with self.subTest(text=text):
                self.assertEqual(display_answer(text, locale), text)

    def test_only_unquoted_claim_changes_even_inside_a_multisentence_answer(self):
        for locale, claim, quoted, repeat in (
                ('zh', '行程卡会确认这条偏好是否已保存。', '原话是「好的。{}」', '复述这句话：'),
                ('en', 'The trip card will confirm once this preference is saved.',
                 'They wrote “Hello. {} Is that right?”', 'Quote this: ')):
            with self.subTest(locale=locale):
                original = quoted.format(claim)
                self.assertEqual(display_answer(original, locale), original)
                self.assertEqual(display_answer(original + '\n' + claim, locale),
                                 original + '\n' + FOLLOW_THIS_TURN[0 if locale == 'zh' else 1])
                item = SimpleNamespace(message_id='m', text=repeat + claim, locale=locale)
                self.assertEqual(_message(item, state('completed', claim))['answer'], claim)
                self.assertIsNone(display_answer(original + ' run_id', locale))

    def test_saved_denied_and_unknown_readbacks_survive_a_card_error(self):
        for locale, claim, readbacks in (
                ('en', 'The trip card will confirm once this preference is saved.',
                 ('Your preference is already on file. ', 'Memory is not turned on. ',
                  'I cannot check your saved preferences right now. ')),
                ('zh', '行程卡会确认这条偏好是否已保存。',
                 ('这个偏好已经在档。', '记忆未开启。', '暂时无法查看已保存的偏好。'))):
            for readback in readbacks:
                with self.subTest(readback=readback):
                    self.assertEqual(display_answer(readback + claim, locale),
                                     readback + FOLLOW_THIS_TURN[0 if locale == 'zh' else 1])

    @patch.dict(os.environ, CJ_LIO_ANSWER_RICH='on')
    def test_trip_receipts_are_not_memory_receipts(self):
        item = SimpleNamespace(message_id='m', text='Please remember that I like museums.', locale='en')
        pronoun = "The trip card will confirm once it's saved."
        for effect in (BOUND_EFFECT, EDIT_BOUND_EFFECT, RECEIPT_EFFECT + 'synthetic'):
            self.assertEqual(_message(item, state('completed', pronoun, effect))['answer'], pronoun)
        for name, receipt in RECEIPTS:
            with self.subTest(receipt=name):
                expected = deepcopy(receipt)
                row = _message(item, state('completed', pronoun), declared='rich', receipt=receipt)
                self.assertEqual(row['answer'], pronoun)
                self.assertEqual(row['rich']['trip_receipt'], expected)

    def test_real_card_projection_does_not_confirm_a_preference(self):
        item = SimpleNamespace(message_id='m', text='Save my itinerary.', locale='en')
        confirmation = 'Your trip card confirms a saved plan or change.'
        error = 'The trip card will confirm once this preference is saved.'
        for card in (calendar_card(revision(EXAMPLES['dated'])), rich_card(revision(CASES['matched']['content']))):
            expected = deepcopy(card)
            row = _message(item, state('completed', confirmation + ' ' + error), trip=card)
            self.assertEqual(row['answer'], confirmation + ' ' + FOLLOW_THIS_TURN[1])
            self.assertEqual(row['trip'], expected)
