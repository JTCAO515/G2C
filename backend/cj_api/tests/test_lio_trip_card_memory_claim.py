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
from cj_message.lio_context import FOLLOW_THIS_TURN, UNSETTLED_VISIBLE_ANSWER, display_answer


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

    @patch.dict(os.environ, CJ_LIO_SAVE_WORDING='1')
    def test_visible_claims_change_without_changing_run_or_trip_evidence(self):
        for locale, request, claim, prefix, neutral in (
                ('zh', '请记住我喜欢博物馆。', '行程卡会确认它已保存。', '好的，', FOLLOW_THIS_TURN[0]),
                ('zh', '请记住我喜欢博物馆。', '行程卡会确认它已保存，你可以在那里查看。', '好的，', FOLLOW_THIS_TURN[0]),
                ('en', 'Please remember that I like museums and history.',
                 "The trip card will confirm once it's saved.", 'Got it, ', FOLLOW_THIS_TURN[1]),
                ('en', 'Please remember that I like museums and history.',
                 'The trip card will confirm once it’s been saved.', 'Got it, ', FOLLOW_THIS_TURN[1]),
                ('en', 'Please remember that I like museums and history.',
                 "The trip card will confirm once it's saved, so you can check it there.", 'Got it, ', FOLLOW_THIS_TURN[1])):
            item = SimpleNamespace(message_id='m', text=request, locale=locale)
            for status, effects, visible in (('running', (), 'answering'), ('completed', (), 'completed'),
                                              ('unknown', (UNSETTLED_VISIBLE_ANSWER,), 'completed')):
                for text in (claim, prefix + claim[0].lower() + claim[1:]):
                    with self.subTest(status=status, text=text):
                        result = state(status, text, *effects)
                        row = _message(item, result)
                        self.assertEqual((row['status'], row['answer'], row['trip']), (visible, neutral, None))
                        self.assertEqual((result.status, result.text, result.effects), (status, text, effects))
                        with patch.dict(os.environ, CJ_LIO_MEMORY_STATUS='off'):
                            self.assertEqual(_message(item, result)['answer'], text)
                        for effect in (BOUND_EFFECT, EDIT_BOUND_EFFECT, RECEIPT_EFFECT + 'synthetic'):
                            backed = state(status, text, *effects, effect)
                            self.assertEqual(_message(item, backed)['answer'], text)
            for status in ('unknown', 'failed'):
                row = _message(item, state(status, claim))
                self.assertEqual((row['status'], row['answer']), ('failed', ''))

    @patch.dict(os.environ, CJ_LIO_SAVE_WORDING='1')
    def test_card_cannot_confirm_a_preference_after_saving(self):
        item = SimpleNamespace(message_id='m', text='请记住我喜欢博物馆。', locale='zh')
        for status, effects in (('running', ()), ('completed', ()), ('unknown', (UNSETTLED_VISIBLE_ANSWER,))):
            row = _message(item, state(status, '行程卡会在偏好保存后确认。下午去外滩。', *effects))
            self.assertEqual(row['answer'], FOLLOW_THIS_TURN[0] + '下午去外滩。')

    def test_a_memory_request_preserves_a_negation_a_quote_and_a_real_trip_receipt(self):
        item = SimpleNamespace(message_id='m', text='Please remember that I like museums.', locale='en')
        for text in ("The trip card won't confirm once it's been saved.",
                     "The trip card will confirm once it's saved, so you can check it there?",
                     "You wrote “The trip card will confirm once it’s been saved.”"):
            self.assertEqual(_message(item, state('completed', text))['answer'], text)
        text = "The trip card will confirm once it's saved, so you can check it there."
        card = calendar_card(revision(EXAMPLES['dated']))
        row = _message(item, state('completed', text), trip=card)
        self.assertEqual((row['answer'], row['trip']), (text, card))

    @patch.dict(os.environ, CJ_LIO_SAVE_WORDING='1')
    def test_chinese_followup_keeps_trip_receipts_negation_and_translated_or_quoted_text(self):
        claim = '行程卡会确认它已保存，你可以在那里查看。'
        item = SimpleNamespace(message_id='m', text='请记住我喜欢博物馆。', locale='zh')
        for text in ('行程卡不会确认它已保存，你可以在那里查看。', '引用「' + claim + '」'):
            self.assertEqual(_message(item, state('completed', text))['answer'], text)
        card = calendar_card(revision(EXAMPLES['dated']))
        self.assertEqual(_message(item, state('completed', claim), trip=card)['answer'], claim)
        item.text = "Translate: The trip card will confirm once it's saved, so you can check it there."
        self.assertEqual(_message(item, state('completed', claim))['answer'], claim)

    def test_translations_across_languages_are_not_memory_promises(self):
        en = 'The trip card will confirm once this preference is saved.'
        zh = '行程卡会确认这条偏好是否已保存。'
        for locale, question, translated in (
                ('en', 'Translate into Chinese: ' + en, zh),
                ('en', 'Translate into Chinese: ' + en, '行程卡会在偏好保存后确认。'),
                ('zh', '请把「' + zh + '」翻译成英文。', en),
                ('en', 'How do you say "' + zh + '" in English?', en),
                ('zh', '把这句翻成中文：' + en, zh)):
            item = SimpleNamespace(message_id='m', text=question, locale=locale)
            for status, effects in (('running', ()), ('completed', ()), ('unknown', (UNSETTLED_VISIBLE_ANSWER,))):
                with self.subTest(question=question, status=status):
                    self.assertEqual(_message(item, state(status, translated, *effects))['answer'], translated)
            self.assertIsNone(display_answer(translated + ' run_id', locale, question=question))
        self.assertEqual(display_answer(zh, 'zh', question='我喜欢翻译小说。'), FOLLOW_THIS_TURN[0])
        self.assertEqual(display_answer(en, 'en', question='Can you translate a menu?'), FOLLOW_THIS_TURN[1])
        self.assertEqual(display_answer(zh, 'zh', question='Translate the title on my trip card.'), FOLLOW_THIS_TURN[0])
        self.assertEqual(display_answer(en, 'en', question='翻译行程卡上的地名。'), FOLLOW_THIS_TURN[1])

    def test_questions_negation_and_itinerary_confirmation_are_unchanged(self):
        for locale, text in (
                ('zh', '行程卡不会确认偏好是否已保存。'),
                ('zh', '行程卡不会在偏好保存后确认。'),
                ('zh', '行程卡会在行程保存后确认。'),
                ('zh', '行程卡会在偏好保存后确认吗？'),
                ('en', "The trip card will not confirm once it's been saved."),
                ('en', "The trip card will confirm once the itinerary has been saved, so you can check it there."),
                ('zh', '行程卡会确认这条偏好是否已保存？'),
                ('zh', '行程卡会确认行程是否已保存。'),
                ('zh', '素食偏好已保存。行程卡会显示这份行程。'),
                ('en', 'The trip card will not confirm this preference.'),
                ('en', "They wrote 'Hi. The trip card confirms this preference is saved. Is it true?'"),
                ('en', "Your trip card confirms the preference."),
                ('zh', '原话是『第一句。行程卡会确认这条偏好是否已保存。』'),
                ('zh', '原话是「好的。行程卡会在偏好保存后确认。」'),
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
