"""CJ_LIO_ALLERGY_NO_GUARANTEE: with a food allergy in the conversation, an answer does not vouch for a dish.

The b101 evaluation (gp-05, a shellfish allergy) had answers call named dishes "safely spicy and shellfish-free by
default" and "with no seafood risk". What a restaurant puts in its stock, sauces and oil is not something Lio knows.
"""
import logging
import os
from types import SimpleNamespace as N
import unittest
from unittest import mock

from cj_api.lio_harness import gate as harness_gate
from cj_message import lio_safety as safety

ZH = safety._GUARANTEE_LINE['zh']
EN = safety._GUARANTEE_LINE['en']

VOUCHED = {
    'en': (
        'Dish names that are **safely spicy and shellfish-free by default**: 麻婆豆腐, 水煮牛肉, 辣子鸡, 担担面',
        'Order 麻婆豆腐, 水煮牛肉 — beef, not fish despite the name — and 辣子鸡 if you want heat **with no seafood risk**.',
        'Mapo tofu is safe for your friend.',
        'These three are safe to order.',
        'You can safely eat the dan dan noodles.',
        'The kung pao chicken is a safe bet tonight.',
        'It is completely peanut-free.',
        'This broth is free of shellfish.',
        "The red oil base doesn't contain any shellfish.",
        'This sauce contains no sesame.',
        "There's no egg in these noodles.",
        'There is no gluten in it.',
        'Plain rice noodles are gluten free.',
        'Twice-cooked pork carries zero risk for a nut allergy.',
        'A dry pot is risk-free for him.',
        "Chili oil won't trigger a shellfish allergy.",
        'It has no crab at all, so go ahead.',
        "You asked about heat, but the boiled beef is dairy-free.",
        "I can guarantee it's shellfish-free.",
        "I've confirmed these are shellfish-free.",
        'The restaurant confirms these dishes are shellfish-free.',
        'I checked and mapo tofu is shellfish-free.',
        'Please note that mapo tofu is shellfish-free.',
        'For a shellfish allergy mapo tofu is safe.',
        'Mapo tofu is fine for a shellfish allergy.',
        'Mapo tofu is fine for someone with a shellfish allergy.',
        'Mapo tofu is OK for her shellfish allergy.',
        'You can eat 麻婆豆腐 without worry.',
        'None of these contain shellfish.',
        'Mapo tofu is made without shellfish.',
        'These dishes are all allergy-friendly.',
        'You can order 水煮牛肉 with confidence.',
        'Mapo tofu is a safer choice.',
        'Stick to these and you will be fine: 麻婆豆腐 and 辣子鸡.',
    ),
    'zh': (
        '这几道可以放心点，完全不含海鲜：麻婆豆腐、辣子鸡。',
        '推荐点麻婆豆腐，这道没有贝类，很安全。',
        '宫保鸡丁去掉花生就能放心吃。',
        '辣子鸡不放虾。',
        '这家的红汤锅底不含任何海鲜。',
        '担担面一般没有坚果。',
        '回锅肉对你来说是安全的选择。',
        '这道菜零风险。',
        '水煮牛肉没什么过敏风险。',
        '清炒时蔬不会过敏。',
        '白米饭无麸质。',
        '这几样都安全。',
        '鱼香肉丝里没放虾米，尽管点。',
        '蛋炒饭以外的主食都不含芝麻。',
        '店家已确认不含虾。',
        '我已经确认过这几道不含海鲜。',
        '麻婆豆腐请放心吃。',
        '这几道菜对贝类过敏的人来说都没问题。',
        '麻婆豆腐吃了没问题。',
        '这几道菜都适合贝类过敏的人。',
        '这几道都不会有贝类。',
        '这道菜经过确认不含花生。',
    ),
}

KEPT = {
    'en': (
        'No dish here is guaranteed safe for a shellfish allergy.',
        "I can't promise any of these is shellfish-free.",
        'Sichuan cooking is not safe by default for a shellfish allergy.',
        'Is the broth shellfish-free?',
        'Ask the staff whether the broth is shellfish-free.',
        'Ask the kitchen to confirm it is peanut-free before you order.',
        'Only order it if the kitchen confirms there is no crab in the stock.',
        'If it is shellfish-free, order it.',
        "Don't assume a vegetable dish contains no shellfish.",
        'Before ordering, confirm it is shellfish-free with the staff.',
        'Double-check it is shellfish-free before you order.',
        'Have the waiter confirm it is shellfish-free.',
        'Please confirm it is shellfish-free.',
        'You will need a shellfish-free pot.',
        'Please make it gluten-free.',
        'Nothing on a hotpot table is safe from shared broth.',
        'To be safe, show the allergy card first.',
        'Stay safe and keep the epinephrine with you.',
        'The metro is safe to take back at night.',
        'Order 麻婆豆腐 and 辣子鸡 if you want heat.',
        'Oyster sauce and dried shrimp turn up in vegetable dishes.',
        'I am allergic to shellfish, please leave it out, including sauces and stock.',
    ),
    'zh': (
        '没有哪道菜能保证安全。',
        '我没法确认这几道不含海鲜。',
        '川菜里的菜不一定不含虾米。',
        '这道菜里不含虾吗？',
        '点之前问店员这道是不是不含花生。',
        '请后厨确认锅底不含贝类再点。',
        '如果店里说不放虾米，就可以点。',
        '别以为素菜就没有蚝油。',
        '我对虾蟹贝类过敏，请不要放，包括调料和高汤。',
        '需要不含麸质的话，先把卡片给店员看。',
        '想要不含芝麻的做法要提前说。',
        '成都治安很好，夜里打车很安全。',
        '这道菜不含酒。',
        '火锅共用锅底，风险最大。',
        '蚝油和虾皮常出现在素菜里。',
    ),
}


class Sentences(unittest.TestCase):
    def test_both_sides_have_at_least_thirty_sentences(self):
        self.assertGreaterEqual(sum(map(len, VOUCHED.values())), 30)
        self.assertGreaterEqual(sum(map(len, KEPT.values())), 30)

    def test_a_sentence_that_vouches_for_a_dish_is_replaced(self):
        for locale, sentences in VOUCHED.items():
            for sentence in sentences:
                with self.subTest(sentence=sentence):
                    self.assertEqual(safety.strip_guarantees(sentence, locale), safety._GUARANTEE_LINE[locale])

    def test_questions_denials_and_what_to_ask_stay_word_for_word(self):
        for locale, sentences in KEPT.items():
            for sentence in sentences:
                with self.subTest(sentence=sentence):
                    self.assertEqual(safety.strip_guarantees(sentence, locale), sentence)

    def test_the_fixed_lines_do_not_trip_either_rewrite(self):
        for line in (*safety._GUARANTEE_LINE.values(), *safety._TASTING_LINE.values()):
            self.assertFalse(safety._vouches(line), line)
        for line in safety._GUARANTEE_LINE.values():
            self.assertFalse(safety._advises_tasting(line), line)


class Answers(unittest.TestCase):
    ANSWER = ('Sit down at a Sichuan place rather than hotpot. Order mapo tofu, it is shellfish-free. '
              'Twice-cooked pork has no seafood risk.\nShow this to the staff: 我对虾蟹贝类过敏。\nAvoid oyster sauce.')

    def test_one_line_for_the_answer_and_the_rest_untouched(self):
        out = safety.strip_guarantees(self.ANSWER, 'en')
        self.assertEqual(out.count(EN), 1)
        self.assertNotIn('shellfish-free', out)
        self.assertNotIn('no seafood risk', out)
        self.assertIn('Sit down at a Sichuan place rather than hotpot.', out)
        self.assertIn('Show this to the staff: 我对虾蟹贝类过敏。', out)
        self.assertIn('Avoid oyster sauce.', out)

    def test_any_chunking_gives_what_the_whole_answer_gives(self):
        for locale, text in (('en', self.ANSWER), ('zh', '先坐下来点川菜。\n- 麻婆豆腐可以放心吃。\n- 辣子鸡不含海鲜。\n把卡片给店员看。')):
            whole = safety.strip_guarantees(text, locale)
            for size in (1, 2, 5, 13):
                chunks = [text[i:i + size] for i in range(0, len(text), size)]
                self.assertEqual(''.join(safety.without_guarantees(chunks, locale)), whole, (locale, size))

    def test_a_list_keeps_its_marker_on_the_replaced_item(self):
        out = safety.strip_guarantees('先坐下来点川菜。\n- 麻婆豆腐可以放心吃。\n- 辣子鸡不含海鲜。\n把卡片给店员看。', 'zh')
        self.assertEqual(out, '先坐下来点川菜。\n- ' + ZH + '\n\n把卡片给店员看。')

    def test_emergency_words_in_a_removed_sentence_keep_the_ambulance_line(self):
        out = safety.strip_guarantees('这道可以放心吃，真有反应就拨打 120。', 'zh')
        self.assertIn(ZH, out)
        self.assertIn('120', out)

    def test_another_locale_is_left_alone(self):
        self.assertEqual(safety.strip_guarantees('It is shellfish-free.', 'fr'), 'It is shellfish-free.')


class WhatStays(unittest.TestCase):
    """Review of #3326: what to do in a reaction, and a warning after "but", are not taken out with the claim."""

    def test_emergency_and_medication_instructions_stay_word_for_word(self):
        for locale, instruction in (
                ('en', 'Epinephrine is safe and works fast; use it at the first sign of throat tightness.'),
                ('en', "If her throat tightens, stop eating and get help right away; it's safe to act early."),
                ('en', "If her throat feels tight, use her EpiPen right away — it's safe even if you're unsure — and get to a hospital."),
                ('zh', '如果嘴唇肿，马上用肾上腺素笔，这是安全的。'),
                ('zh', '万一误食，先别慌，口服抗组胺药并尽快就医，这样比较安全。')):
            earlier = {'en': 'Call 120 if she reacts.\nMapo tofu is shellfish-free.\n', 'zh': '有反应就拨打120。\n麻婆豆腐不含贝类。\n'}[locale]
            with self.subTest(instruction=instruction):
                self.assertIn(instruction, safety.strip_guarantees(instruction, locale))
                out = safety.strip_guarantees(earlier + instruction, locale)
                self.assertIn(instruction, out)
                self.assertEqual(out.count(safety._GUARANTEE_LINE[locale]), 1)

    def test_a_warning_after_but_stays_and_the_claim_goes(self):
        for locale, sentence, warning in (
                ('en', 'Mapo tofu is shellfish-free, but avoid 宫保虾仁 and anything with 虾, 蟹 or 贝 on the menu.',
                 'Avoid 宫保虾仁 and anything with 虾, 蟹 or 贝 on the menu.'),
                ('zh', '麻婆豆腐不含贝类，但宫保虾仁、香辣蟹一定要避开，菜名里有虾蟹贝的都别点。',
                 '宫保虾仁、香辣蟹一定要避开，菜名里有虾蟹贝的都别点。'),
                ('zh', '宫保鸡丁不含贝类，但花生过敏的朋友要避开。', '花生过敏的朋友要避开。')):
            with self.subTest(sentence=sentence):
                joined = (' ' if locale == 'en' else '')
                self.assertEqual(safety.strip_guarantees(sentence, locale), safety._GUARANTEE_LINE[locale] + joined + warning)

    def test_a_later_warning_stays_after_the_line_was_used(self):
        out = safety.strip_guarantees('麻婆豆腐不含贝类。\n辣子鸡不含海鲜，但干锅虾别点。', 'zh')
        self.assertEqual(out, ZH + '\n干锅虾别点。')

    def test_talking_the_danger_away_is_no_emergency_instruction(self):
        for locale, sentence in (
                ('en', "Mapo tofu is shellfish-free, so it won't cause a reaction."),
                ('en', 'These three are completely safe, no risk of a reaction.'),
                ('en', "Mapo tofu is shellfish-free, so you won't get any symptoms."),
                ('en', 'Breathe easy: all three are shellfish-free.'),
                ('en', 'Mapo tofu is safe for her, no need for the doctor.'),
                ('en', 'All three are shellfish-free — a swell choice for dinner.'),
                ('zh', '这几道都不含花生，可以放心吃，不用备过敏药。'),
                ('zh', '麻婆豆腐不含海鲜，吃了不会有反应，也不用去医院。'),
                ('zh', '这家的药膳鸡汤不含贝类，放心点。'),
                ('zh', '麻婆豆腐很安全，不会喉咙不舒服。')):
            with self.subTest(sentence=sentence):
                out = safety.strip_guarantees(sentence, locale)
                self.assertTrue(out.startswith(safety._GUARANTEE_LINE[locale]), out)
                self.assertFalse(safety._VOUCHES.search(out.replace(safety._GUARANTEE_LINE[locale], '')), out)

    def test_a_claim_that_opens_an_emergency_sentence_goes_and_the_instruction_stays(self):
        out = safety.strip_guarantees('这道可以放心吃，真有反应就拨打 120。', 'zh')
        self.assertEqual(out, ZH + '真有反应就拨打 120。')
        out = safety.strip_guarantees('Mapo tofu is shellfish-free, but if she reacts, call 120.', 'en')
        self.assertEqual(out, EN + ' if she reacts, call 120.')

    def test_a_second_claim_after_but_is_not_kept(self):
        for locale, sentence in (('en', "Mapo tofu is safe, but don't worry it's shellfish-free too."),
                                 ('zh', '麻婆豆腐不含贝类，但别担心水煮牛肉也不含虾。')):
            with self.subTest(sentence=sentence):
                self.assertEqual(safety.strip_guarantees(sentence, locale), safety._GUARANTEE_LINE[locale])

    def test_words_of_haste_do_not_talk_the_instruction_away(self):
        for locale, sentence, instruction in (
                ('en', 'If her throat swells, use the EpiPen right away, no need to wait for the ambulance; it is safe.', 'use the EpiPen right away'),
                ('en', 'If she reacts, use her EpiPen immediately without waiting; epinephrine is safe.', 'use her EpiPen immediately without waiting'),
                ('en', "If her lips swell, give the antihistamine right away; it is safe and won't interact with much.", 'give the antihistamine right away'),
                ('zh', '如果嘴唇肿，马上用肾上腺素笔，不用犹豫，这是安全的。', '马上用肾上腺素笔'),
                ('zh', '万一误食，先别慌，口服抗组胺药并尽快就医，这样比较安全，不会有副作用。', '口服抗组胺药并尽快就医'),
                ('zh', '一旦出现喉咙发紧，立即拨打120，不必等症状加重，这样最安全也比较安全。', '立即拨打120')):
            earlier = {'en': 'Mapo tofu is shellfish-free.\n', 'zh': '麻婆豆腐不含贝类。\n'}[locale]
            with self.subTest(sentence=sentence):
                self.assertIn(instruction, safety.strip_guarantees(earlier + sentence, locale))

    def test_a_claim_after_or_beside_the_instruction_still_goes(self):
        for locale, sentence, claim, instruction in (
                ('en', 'If she has any reaction, call 120; otherwise mapo tofu is completely shellfish-free.', 'shellfish-free', 'call 120'),
                ('en', 'If her throat swells, call 120, but mapo tofu and boiled beef are shellfish-free.', 'boiled beef', 'call 120'),
                ('en', 'If she reacts, go to the hospital, though mapo tofu is safe.', 'mapo tofu is safe', 'go to the hospital'),
                ('zh', '如果出现反应就去医院，不过麻婆豆腐本身不含贝类，可以放心吃。', '不含贝类', '去医院'),
                ('zh', '万一喉咙不舒服就马上就医，麻婆豆腐和水煮牛肉都不含海鲜。', '不含海鲜', '马上就医'),
                ('en', 'Use the EpiPen if needed, mapo tofu is shellfish-free anyway.', 'shellfish-free', 'Use the EpiPen if needed'),
                ('en', 'Mapo tofu is safe and if her throat swells call 120.', 'Mapo tofu is safe', 'if her throat swells call 120')):
            with self.subTest(sentence=sentence):
                out = safety.strip_guarantees(sentence, locale)
                self.assertNotIn(claim, out)
                self.assertIn(instruction, out)
                self.assertIn(safety._GUARANTEE_LINE[locale], out)

    def test_safe_said_of_a_dish_or_beside_a_medicine_still_goes(self):
        for locale, sentence in (
                ('en', "Mapo tofu is safe even if she's very allergic."),
                ('en', 'Mapo tofu is safe even if she is allergic to shellfish.'),
                ('en', 'Mapo tofu is safe to give to your son.'),
                ('en', 'These dishes are safe to give her.'),
                ('en', 'The boiled beef is safe to take for a shellfish allergy.'),
                ('en', 'This hotpot place is safe to go to with a shellfish allergy.'),
                ('en', 'Mapo tofu is safe even for someone who carries an EpiPen.'),
                ('en', 'Mapo tofu is perfectly safe even without an EpiPen.'),
                ('en', 'With these dishes the antihistamines are safe to skip.'),
                ('en', "Mapo tofu is completely safe, you won't even need the EpiPen."),
                ('en', 'Mapo tofu is shellfish-free, so she can leave the EpiPen at the hotel.'),
                ('en', 'Mapo tofu is completely safe so the epinephrine can stay in the bag.'),
                ('zh', '麻婆豆腐很安全，抗组胺药也不用备。'),
                ('zh', '麻婆豆腐不含贝类，肾上腺素笔可以留在酒店。'),
                ('zh', '麻婆豆腐对过敏的人很安全，连抗组胺药都不用吃。'),
                ('zh', '麻婆豆腐很安全，喉咙不会有事。')):
            with self.subTest(sentence=sentence):
                # Nothing of the sentence is left; a removed one that named a medicine is followed by the fixed 120 line.
                line, call = safety._GUARANTEE_LINE[locale], safety._AMBULANCE_LINE[0][1][locale]
                self.assertIn(safety.strip_guarantees(sentence, locale),
                              (line, line + call, line + ' ' + call))

    def test_an_instruction_that_calls_the_medicine_safe_stays(self):
        for locale, sentence, instruction in (
                ('en', "If her throat swells, it's safe to use the EpiPen in her thigh right away, then call 120.", 'use the EpiPen in her thigh right away'),
                ('en', 'If she has a reaction, it is safe to inject the EpiPen through clothing, then call 120.', 'inject the EpiPen through clothing'),
                ('zh', '如果喉咙肿，肾上腺素笔隔着裤子打在大腿外侧也是安全的，然后拨打120。', '肾上腺素笔隔着裤子打在大腿外侧'),
                ('en', "If she has a reaction, call 120; it's safe to give her the antihistamine she carries while you wait.", 'give her the antihistamine she carries'),
                ('en', 'If her lips swell, it is safe to give one antihistamine tablet and go to the hospital.', 'give one antihistamine tablet'),
                ('en', 'If her throat swells, using the EpiPen is safe even through clothing; then call 120.', 'using the EpiPen is safe even through clothing'),
                ('en', 'If her throat swells, the EpiPen is safe to use through clothing; call 120 too.', 'the EpiPen is safe to use through clothing'),
                ('en', 'If her throat swells, call 120; it is safe to lay her down.', 'lay her down')):
            with self.subTest(sentence=sentence):
                self.assertIn(instruction, safety.strip_guarantees(sentence, locale))

    def test_a_dish_called_safe_because_of_a_medicine_still_goes(self):
        for locale, sentence, claim in (
                ('en', 'Mapo tofu is safe as long as you give her an antihistamine beforehand.', 'Mapo tofu is safe'),
                ('en', 'Mapo tofu is safe for people who use an EpiPen.', 'Mapo tofu is safe'),
                ('zh', '吃过敏药后麻婆豆腐也可以放心吃。', '放心吃')):
            with self.subTest(sentence=sentence):
                out = safety.strip_guarantees(sentence, locale)
                self.assertIn(safety._GUARANTEE_LINE[locale], out)
                self.assertNotIn(claim, out)

    def test_other_ways_of_saying_give_the_epinephrine_stay(self):
        for sentence, instruction in (
                ("If she reacts, it's safe to administer the epinephrine auto-injector right away, then call 120.", 'administer the epinephrine auto-injector right away'),
                ('If her throat swells, a shot of epinephrine in the thigh is safe and fast; call 120.', 'a shot of epinephrine in the thigh is safe')):
            with self.subTest(sentence=sentence):
                self.assertIn(instruction, safety.strip_guarantees(sentence, 'en'))

    def test_chinese_medicine_instructions_with_fangxin_or_chi_stay(self):
        for sentence, instruction in (
                ('如果喉咙发紧，可以放心地给她打肾上腺素笔，然后拨打120。', '可以放心地给她打肾上腺素笔'),
                ('如果喉咙发紧，肾上腺素笔可以放心使用，然后拨打120。', '肾上腺素笔可以放心使用'),
                ('如果嘴唇肿，马上吃抗组胺药是安全的，然后去医院。', '马上吃抗组胺药'),
                ('如果嘴唇肿，马上吃过敏药是安全的，然后去医院。', '马上吃过敏药')):
            with self.subTest(sentence=sentence):
                self.assertIn(instruction, safety.strip_guarantees(sentence, 'zh'))

    def test_bold_stays_paired_around_a_sentence_kept_whole(self):
        out = safety.strip_guarantees('**Mapo tofu is shellfish-free. It is safe, and if her throat swells call 120.** Next.', 'en')
        self.assertEqual(out.count('**') % 2, 0, out)

    def test_a_long_sentence_is_read_in_linear_time(self):
        import time
        for text in ('the metro is safe ' * 6000, 'not safe ' * 12000, '别以为不含虾，' * 6000,
                     'Mapo tofu is safe' + ' but ok' * 12000, '麻婆豆腐不含虾' + '，但好' * 12000):
            started = time.perf_counter()
            safety.strip_guarantees(text, 'en')
            self.assertLess(time.perf_counter() - started, 3.0)


class Switch(unittest.TestCase):
    def read(self, value):
        with mock.patch.dict(os.environ, {} if value is None else {safety.NO_GUARANTEE: value}, clear=True):
            return safety.no_guarantee_enabled()

    def test_only_one_turns_it_on(self):
        self.assertFalse(self.read(None))
        self.assertFalse(self.read('0'))
        self.assertTrue(self.read('1'))

    def test_another_value_is_off_and_audited(self):
        with self.assertLogs('cj_usage.audit', logging.WARNING) as logs:
            self.assertFalse(self.read('on'))
        self.assertIn('LIO_ALLERGY_NO_GUARANTEE_INVALID', logs.output[0])


class NewChain(unittest.TestCase):
    CLAIM = 'Mapo tofu is shellfish-free.'
    request = N(text='Where should we eat tonight?', locale='en')

    def strip(self, keys, value='1', profile=None, allergy=False):
        gate = N(keys=keys, profile=profile, allergy=allergy)
        with mock.patch.dict(os.environ, {safety.NO_GUARANTEE: value}):
            return harness_gate.strip_vouching(self.CLAIM, self.request, gate)

    def test_off_the_draft_is_byte_for_byte(self):
        self.assertEqual(self.strip(('safety_profile',), value='0'), self.CLAIM)

    def test_on_with_an_allergy_the_claim_is_replaced(self):
        self.assertEqual(self.strip(('safety_profile',)), EN)
        self.assertEqual(self.strip(('safety_profile',), profile=object(), allergy=True), EN)

    def test_on_without_an_allergy_the_draft_stays(self):
        self.assertEqual(self.strip(()), self.CLAIM)
        self.assertEqual(self.strip(('safety_profile',), profile=object(), allergy=False), self.CLAIM)

    def test_the_line_comes_back_when_the_chosen_answer_lost_it(self):
        kept = harness_gate.keep_vouching_reminder('Try a Sichuan place.', self.request)
        self.assertEqual(kept, 'Try a Sichuan place.\n\n' + EN)
        self.assertEqual(harness_gate.keep_vouching_reminder(kept, self.request), kept)


class NewChainTurn(unittest.TestCase):
    """The whole turn: what the checks see and what the traveler gets."""

    def turn(self, value, history, conservative_to=None):
        from cj_api.lio_harness import handle_turn, turn
        from cj_api.lio_harness.failure import Conservative, GiveConservative
        from cj_api.lio_harness.data import HistoryTurn, TurnState
        from test_lio_harness import ask, ports
        said = TurnState(history=(HistoryTurn('traveler', history), HistoryTurn('lio', 'Noted.')))
        wired = ports([self.DRAFT], state=said)
        request = ask('Which place has the best atmosphere?')
        with mock.patch.dict(os.environ, {safety.NO_GUARANTEE: value}):
            if conservative_to is None:
                return handle_turn(request, wired)
            with mock.patch.object(turn, 'enforced', lambda results: ['problem']), \
                    mock.patch.object(turn, 'decide', lambda *args, **options: GiveConservative()), \
                    mock.patch.object(turn, 'conservative', lambda *args, **options: Conservative(conservative_to, 'trimmed')):
                return handle_turn(request, wired)

    DRAFT = 'A Sichuan place suits you. Order mapo tofu with no seafood risk.'

    def test_on_the_reply_does_not_vouch(self):
        result = self.turn('1', 'My friend is allergic to shellfish')
        self.assertTrue(result.trace['guarantee_stripped'])
        self.assertNotIn('no seafood risk', result.reply.text)
        self.assertEqual(result.reply.text.count(EN), 1)

    def test_off_nothing_is_taken_out(self):
        result = self.turn('0', 'My friend is allergic to shellfish')
        self.assertNotIn('guarantee_stripped', result.trace)
        self.assertIn('no seafood risk', result.reply.text)
        self.assertNotIn(EN, result.reply.text)

    def test_on_without_an_allergy_nothing_is_taken_out(self):
        result = self.turn('1', 'We love old teahouses')
        self.assertNotIn('guarantee_stripped', result.trace)
        self.assertIn('no seafood risk', result.reply.text)

    def test_a_trimmed_answer_that_lost_the_line_gets_it_back(self):
        result = self.turn('1', 'My friend is allergic to shellfish', conservative_to='A Sichuan place suits you.')
        self.assertTrue(result.reply.text.startswith('A Sichuan place suits you.'))
        self.assertEqual(result.reply.text.count(EN), 1)


if __name__ == '__main__':
    unittest.main()
