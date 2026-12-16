"""#3326: sentences from real evaluation answers, as the first version of the rewrite was measured on them.

In conversations with a food allergy it fired on 14 sentences and half were wrong: requests, lines to show the staff and
cross-contact warnings. In conversations with only halal, vegetarian or mobility needs it fired on seven more.
"""
import os
from types import SimpleNamespace as N
import unittest
from unittest import mock

from cj_api.lio_harness import gate as harness_gate
from cj_api.lio_harness import handle_turn
from cj_api.lio_harness.data import FileEntry, HistoryTurn, TravelerFile, TurnState
from cj_message import lio_safety as safety
from test_lio_harness import ask, ports

REQUESTS = (
    '请确保菜品不含花生、花生油，且不与含花生食物共用锅具。',
    '孩子对花生严重过敏，请给我一道完全不经过炸锅、也不用花生油的菜。',
    'Ask them to confirm the wok, oil and shared ladles are shellfish-free, and avoid buffets or stalls where utensils are shared.',
)
WARNINGS = (
    'Hotpot is riskier because of shared broth and ladles; if you go, choose individual pots and shellfish-free broth.',
    '广州一带的中餐常用花生油炒菜，所以“菜里不放花生”还不够。',
    '“没放花生”只说明没额外加，而炸过花生的油里就有花生蛋白，对花生过敏的孩子，一点点就可能引发反应。',
    '厨师说“不放花生”，只说明配料里没有花生，不代表这道菜不会碰到花生。',
)
VOUCHED = (
    'Choose a plain red-oil mala broth (**麻辣**) rather than a 海鲜 seafood or 鸳鸯 mixed pot, so there\'s no seafood stock in your half.',
    '- Dish names that are safely spicy and shellfish-free by default: 麻婆豆腐 (**mápó dòufu**), 水煮牛肉 (**shuǐzhǔ niúròu**), 辣子鸡 (**làzijī**), 担担面 (**dàndànmiàn**).',
    '- Order 麻婆豆腐 (mápó dòufu), 水煮牛肉 (shuǐzhǔ niúròu) — beef, not fish despite the name — and 辣子鸡 (làzǐjī) if you want heat with no seafood risk.',
    'Good spicy choices that normally contain no shellfish are mapo tofu (**麻婆豆腐**), twice-cooked pork (**回锅肉**), kung pao chicken (**宫保鸡丁**) and fish-fragrant eggplant (**鱼香茄子**)—the last has no fish, but ask about oyster sauce (**蚝油**), shrimp paste and seafood sauce.',
    '4. **Order safe proteins**: beef slices (**肥牛**), lamb (**羊肉**), tofu (**豆腐**), vegetables, rice.',
    'Safer bets: 麻婆豆腐 (mápó dòufu, mapo tofu), 水煮牛肉 (shuǐzhǔ niúròu, beef in chili oil), 干煸四季豆 (gānbiān sìjìdòu, dry-fried green beans).',
)
MISSED_THEN = '- **麻婆豆腐** (mápó dòufu) — tofu in chili-bean sauce, no shellfish'
NO_ALLERGY = (
    '5. Easiest safe bet: Buddhist temple restaurants, such as the vegetarian dining near Wenshu Monastery (**文殊院**) and Daci Temple (**大慈寺**).',
    '- Lanzhou beef noodle shops (**兰州拉面**) and Xinjiang restaurants are everywhere and cheap — a safe fallback on any day.',
    'Cold dishes, stir-fried greens, 番茄炒蛋 (**fānqié chǎo dàn**) and plain rice are safe bets.',
    'Buddhist vegetarian restaurants are another safe fallback.',
    '- Halal Lanzhou beef-noodle chains are cheap, quick and kid-friendly — a safe backup on tired days.',
    "Lanzhou-style beef noodle shops (兰州牛肉面) are everywhere and cheap; they're a safe default for a quick kids' lunch.",
    '- **Snacks for Yusuf:** buy from halal shops so the day bag is safe.',
)


class Measured(unittest.TestCase):
    def test_requests_and_lines_for_the_staff_stay(self):
        for sentence in REQUESTS:
            with self.subTest(sentence=sentence):
                self.assertFalse(safety._vouches(sentence))

    def test_warnings_stay(self):
        for sentence in WARNINGS:
            with self.subTest(sentence=sentence):
                self.assertFalse(safety._vouches(sentence))

    def test_what_was_rightly_replaced_still_is(self):
        for sentence in (*VOUCHED, MISSED_THEN):
            with self.subTest(sentence=sentence):
                self.assertTrue(safety._vouches(sentence))


class Narrow(unittest.TestCase):
    """The exemptions end where the sentence goes on to vouch."""

    def test_a_claim_after_the_ask_the_request_or_the_quote_still_goes(self):
        for sentence in (
                'Ask them to confirm the oil, but mapo tofu is shellfish-free.',
                'Confirm the table number — the boiled beef is shellfish-free.',
                'Check out the mapo tofu, it is shellfish-free.',
                'Ask for mapo tofu, it is shellfish-free.',
                '“不放辣”还不够，这几道都不含花生。',
                '请记住这几道都不含海鲜。',
                '请放心，麻婆豆腐不含贝类。',
                'If you choose Sichuan food, the mapo tofu is shellfish-free.'):
            with self.subTest(sentence=sentence):
                self.assertTrue(safety._vouches(sentence))

    def test_being_told_to_confirm_does_not_excuse_a_claim_that_follows(self):
        for sentence in (
                'Confirm with the staff, though mapo tofu is usually shellfish-free.',
                'Double-check with your server, although most Sichuan tofu dishes are shellfish-free.',
                'Please confirm with the kitchen, though this dish is typically peanut-free.',
                'Confirm with staff, as the tomato broth is seafood-free and safe for you.',
                'Double-check with staff, since the mushroom broth contains no seafood.',
                'Ask staff to confirm, although this dish has no shellfish.',
                '1. Confirm with the server, though egg fried rice is shellfish-free.',
                '- Check with staff, although the mapo tofu is free of shellfish.',
                'Check with the server, and you will be fine with the tomato broth.',
                'Check the label, the snack is peanut-free so you can eat it safely.'):
            with self.subTest(sentence=sentence):
                self.assertTrue(safety._vouches(sentence))

    def test_a_list_line_with_a_long_run_of_spaces_is_read_in_linear_time(self):
        import time
        started = time.perf_counter()
        safety._vouches('- **Mapo tofu** — tofu in chili-bean sauce, no shellfish' + ' ' * 100000 + 'x')
        self.assertLess(time.perf_counter() - started, 2.0)

    def test_a_list_line_that_only_orders_without_it_stays(self):
        for sentence in ('- Tell them about the allergy — mild, no shellfish', '- **麻婆豆腐** — ask for it with no shellfish'):
            with self.subTest(sentence=sentence):
                self.assertFalse(safety._vouches(sentence))


class NewChainNeedsAnAllergy(unittest.TestCase):
    CLAIM = 'Buddhist vegetarian restaurants are another safe fallback.'

    def gate(self, state, text='Where should we eat tonight?'):
        return harness_gate.safety_gate(ask(text), state)

    def strip(self, state):
        with mock.patch.dict(os.environ, {safety.NO_GUARANTEE: '1'}):
            return harness_gate.strip_vouching(self.CLAIM, ask('Where should we eat tonight?'), self.gate(state))

    def file(self, key, text):
        return TurnState(traveler=TravelerFile(entries=(FileEntry(key, text, safety=True),)))

    def test_halal_vegetarian_or_a_wheelchair_on_file_is_not_an_allergy(self):
        for key, text in (('diet.halal', 'halal'), ('diet.vegetarian', 'vegetarian'), ('mobility.wheelchair', 'wheelchair')):
            with self.subTest(key=key):
                state = self.file(key, text)
                self.assertIn('safety_profile', self.gate(state).keys)
                self.assertFalse(self.gate(state).food_allergy)
                self.assertEqual(self.strip(state), self.CLAIM)

    def test_an_allergy_on_file_or_said_earlier_is(self):
        said = TurnState(history=(HistoryTurn('traveler', 'My friend is allergic to shellfish'), HistoryTurn('lio', 'Noted.')))
        for state in (self.file('diet.allergy', 'shellfish'), said):
            self.assertTrue(self.gate(state).food_allergy)
            self.assertNotEqual(self.strip(state), self.CLAIM)

    def test_the_seven_measured_sentences_pass_a_whole_turn_without_an_allergy(self):
        for sentence in NO_ALLERGY:
            with self.subTest(sentence=sentence), mock.patch.dict(os.environ, {safety.NO_GUARANTEE: '1'}):
                result = handle_turn(ask('Which place has the best atmosphere?'),
                                     ports([sentence], state=self.file('diet.halal', 'halal')))
                self.assertNotIn('guarantee_stripped', result.trace)


if __name__ == '__main__':
    unittest.main()
