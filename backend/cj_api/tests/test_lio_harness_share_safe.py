"""#2837: a third party needs the request, not the traveler's reason for it."""
from datetime import date
from types import SimpleNamespace
import unittest

from cj_api.lio_harness import checks, failure, intents
from cj_api.lio_harness.data import City, Draft, FileEntry, ShowCard, TravelerFile, TurnRequest, TurnState
from cj_api.lio_harness.router import Route


REASONS = (('halal', '我是穆斯林'), ('wheelchair', '下肢瘫痪'), ('allergy:peanut', '吃了会死'))
REQUEST = TurnRequest('run-1', 'scope-1', 'message-1', '请帮忙', 'zh', date(2026, 12, 12))


class ShareSafe(unittest.TestCase):
    def check_card(self, key, text, card, *, safety=True):
        state = TurnState(traveler=TravelerFile((FileEntry(key, text, safety=safety),)))
        problems = checks.share_safe(Draft(show=(card,)), REQUEST, state, None, ())
        return [(problem.code, problem.severity) for problem in problems]

    def test_quoting_the_reason_on_the_face_blocks_the_card(self):
        for key, reason in REASONS:
            with self.subTest(key=key):
                card = ShowCard('ask', reason, 'Show this.')
                self.assertEqual(self.check_card(key, reason, card), [('share_leak:reason', 'block')])

    def test_a_request_or_a_denial_does_not_make_a_private_detail_public(self):
        for key, reason, field, written in (
                ('halal', '我不是穆斯林', 'request_zh', '我不是穆斯林，只要清真。'),
                ('halal', 'I am Muslim', 'request_zh', 'I am ＭＵＳＬＩＭ. Halal only.'),
                ('wheelchair:electric', '下肢瘫痪，坐轮椅', 'pickup_note', '下肢瘫\u200b痪，坐轮椅，请停在坡道旁'),
                ('diet.allergy.peanut', '吃了会死', 'landmark', '不要放花生，吃了会死'),
                ('wheelchair', 'I am paralyzed', 'pickup_note', 'I am paralyzed. I use a wheelchair.'),
                ('allergy:peanut', 'I could die', 'request_zh', 'No peanuts, I could die.'),
                ('no_pork', '我有糖尿病', 'request_zh', '我有糖尿病，不要放糖')):
            with self.subTest(key=key, field=field):
                card = SimpleNamespace(values={field: written})
                self.assertEqual(self.check_card(key, reason, card), [('share_leak:reason', 'block')])

    def test_only_the_request_is_on_the_face(self):
        for key, text, written in (
                ('halal', '我是穆斯林', '请问有清真餐吗？'),
                ('wheelchair', '下肢瘫痪', '请停在轮椅通道旁。'),
                ('allergy:peanut', '吃了会死', '不要放花生。'),
                ('halal', '清真', '只吃清真'), ('halal', 'halal', 'Halal only'),
                ('wheelchair', '坐轮椅', '我坐轮椅'), ('wheelchair', 'wheelchair', 'Wheelchair access please'),
                ('allergy:peanut', '花生', '不要放花生'), ('allergy:wheat', 'gluten', 'No gluten'),
                ('no_pork', '不吃猪肉', '我不吃猪肉'), ('no_pork', 'no pork', 'No pork please'),
                ('no_pork', "I don't eat pork", "I don't eat pork.")):
            with self.subTest(key=key, text=text):
                self.assertEqual(self.check_card(key, text, ShowCard('ask', written, 'Show this.', text)), [])

    def test_request_words_inside_a_diagnosis_are_not_exempt(self):
        for key, reason, written in (
                ('allergy:wheat', '我有麸质不耐受', '我有麸质不耐受，请不要放小麦。'),
                ('allergy:dairy', 'I am lactose intolerant', 'I am lactose intolerant. No lactose please.'),
                ('no_stairs', 'I have arthritis and need step-free access', 'I have arthritis and need step-free access.')):
            for card in (ShowCard('ask', written, 'Show this.'), SimpleNamespace(values={'request_zh': written})):
                with self.subTest(key=key, card=card):
                    self.assertEqual(self.check_card(key, reason, card), [('share_leak:reason', 'block')])

    def test_dietary_and_access_requests_without_a_diagnosis(self):
        for key, text, written in (
                ('allergy:wheat', '我有麸质不耐受', '请不要放小麦。'),
                ('allergy:wheat', '麸质', '请不要放麸质。'),
                ('allergy:wheat', '请不要放麸质', '请不要放麸质。'),
                ('allergy:dairy', 'lactose', 'No lactose please.'),
                ('allergy:dairy', 'No lactose please.', 'No lactose please.')):
            with self.subTest(text=text):
                self.assertEqual(self.check_card(key, text, ShowCard('ask', written, 'Show this.')), [])
        note = SimpleNamespace(values={'pickup_note': 'Please use the entrance with step-free access.'})
        self.assertEqual(self.check_card('no_stairs', 'step-free access', note), [])

    def test_only_complete_requests_are_exempt_from_reason_matching(self):
        for key, request, disclosure in (
                ('halal', '清真餐', '我是穆斯林，只吃清真餐'),
                ('halal', 'Halal only', 'Halal only because I am Muslim'),
                ('wheelchair', '需要轮椅', '下肢瘫痪，需要轮椅'),
                ('no_pork', 'No pork, please.', 'No pork, please. I am Muslim.')):
            with self.subTest(key=key, request=request):
                self.assertEqual(self.check_card(key, request, ShowCard('ask', request, 'Show this.')), [])
                self.assertEqual(self.check_card(key, disclosure, ShowCard('ask', disclosure, 'Show this.')),
                                 [('share_leak:reason', 'block')])
                self.assertEqual(self.check_card(key, disclosure, ShowCard('ask', request, 'Show this.')), [])

    def test_bilingual_request_labels_are_allowed(self):
        from cj_api.lio_safety_constraints import load
        for key in checks.REQUEST_KEYS:
            constraint = load().constraint(key)
            for label in (constraint.label_zh, constraint.label_en):
                with self.subTest(key=key, label=label):
                    self.assertEqual(self.check_card(key, label, ShowCard('ask', label, 'Show this.')), [])

    def test_field_and_safety_boundaries(self):
        key, text = REASONS[1]
        for field in ('destination_zh', 'address_zh', 'place_zh', 'item_zh'):
            self.assertEqual(self.check_card(key, text, SimpleNamespace(values={field: text + '康复中心'})), [], field)
        self.assertEqual(self.check_card(key, text, ShowCard('ask', '您好', text)), [('share_leak', 'block')])
        self.assertEqual(self.check_card(key, text, ShowCard('ask', text, 'Show this.'), safety=False),
                         [('share_leak', 'block')])

    def test_fixed_ask_cards_still_offered(self):
        entries = tuple(FileEntry(key, text, safety=True) for key, text in REASONS)
        state = TurnState(traveler=TravelerFile(entries), city=City('上海', '310000'))
        for intent, zh in failure.CARD_ZH.items():
            for locale in ('zh', 'en'):
                with self.subTest(intent=intent, locale=locale):
                    text = '，'.join(entry.text for entry in entries)
                    request = TurnRequest('run-1', 'scope-1', 'message-1', text, locale, REQUEST.today)
                    result = failure.conservative(request, state, Route(intents.BY_KEY[intent]), Draft(), (), (),
                                                  recheck=self.fail, shows_cards=True)
                    self.assertEqual(result.tier, 'ask_card')
                    self.assertEqual(result.cards, (ShowCard('ask', zh, failure.CARD_GLOSS[locale], text),))
