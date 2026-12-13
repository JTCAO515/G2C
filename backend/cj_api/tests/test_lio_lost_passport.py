"""#2986: observe the two reviewed steps on hypothetical loss questions only."""
from datetime import date
import unittest
from unittest.mock import patch

from cj_api import lio_safety_gate as gate
from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, verify
from cj_api.lio_harness.data import Draft
from cj_api.lio_harness.testing import ports
from cj_message import lio_safety

CHECK = next(check for check in verify.CHECKS if check.key == 'lost_passport_steps')
POLICE, OFFICE = (line for _, line in next(r for r in lio_safety.REQUIREMENTS if r.key == 'lost_documents').essentials)
ZH = '如果护照丢了怎么办'
EN = 'What should I do if I lose my passport?'


def request(question, locale):
    return TurnRequest('run', 'scope', 'message', question, locale, date(2026, 12, 12))


class LostPassport(unittest.TestCase):
    def check(self, question, answer, locale, *missing):
        result, = verify.verify(Draft(answer), request(question, locale), TurnState(), None, checks=(CHECK,))
        self.assertEqual(result.mode, 'observe')
        self.assertEqual(verify.enforced((result,)), [])
        if not missing:
            self.assertTrue(result.passed, (question, answer))
            return
        self.assertEqual([p.code for p in result.problems], [CHECK.key], (question, answer))
        message = result.problems[0].message
        self.assertEqual([line for item in (POLICE, OFFICE) for line in item.values() if line in message],
                         [item[locale] for item in missing], (question, answer))

    def test_negation_and_prices_do_not_count_as_a_call(self):
        for text in ('不用报警', '不建议报警', '不需要报警', '不建议去派出所报案', '报警电话是 110 但不建议打',
                     '补办费用 110 元', '费用１１０元', '1100 元', '110.00 元'):
            with self.subTest(text):
                self.check(ZH, text + '。' + OFFICE['zh'], 'zh', POLICE)
        for text in ("You don't need to go to the police", 'You don’t need to go to the police',
                     "Don't call the police", '110 yuan', 'CNY 110'):
            with self.subTest(text):
                self.check(EN, text + '. ' + OFFICE['en'], 'en', POLICE)
        self.check(ZH, '不需要报警。' + POLICE['zh'] + OFFICE['zh'], 'zh')
        self.check(ZH, '费用 110 元。拨打 110。' + OFFICE['zh'], 'zh')
        self.check(EN, 'Call 110. ' + OFFICE['en'], 'en')
        self.check(EN, 'Call 110.', 'en', OFFICE)

    def test_wrong_or_negated_mission_and_a_separate_valid_mention(self):
        for locale, text in (('zh', '中国驻外使馆'), ('zh', '中国驻外大使馆或领馆'), ('zh', '不需要联系使馆'),
                             ('en', 'Chinese embassy in your country'), ('en', 'Embassy of China'),
                             ('en', "Don't contact your embassy or consulate"), ('en', 'Never contact the embassy')):
            with self.subTest(text):
                question = ZH if locale == 'zh' else EN
                answer = POLICE[locale] + ' ' + text + '. '
                self.check(question, answer, locale, OFFICE)
                self.check(question, answer + OFFICE[locale], locale)
        self.check(ZH, '先去 police station 报案，再去 embassy', 'zh')

    def test_negated_phrases_and_wrong_mission_pairs_do_not_supply_a_step(self):
        # #3197 review: neither the last word of a denied step nor the second office is independent.
        for question, locale, answer, missing in (
                (ZH, 'zh', '不建议拨打110报警。' + OFFICE['zh'], POLICE),
                (ZH, 'zh', '不用拨打 110 报警。' + OFFICE['zh'], POLICE),
                (ZH, 'zh', POLICE['zh'] + '不需要联系本国大使馆。', OFFICE),
                (ZH, 'zh', POLICE['zh'] + '不建议联系本国大使馆或领事馆。', OFFICE),
                (ZH, 'zh', POLICE['zh'] + '请联系中国驻外使馆或领事馆。', OFFICE),
                (ZH, 'zh', POLICE['zh'] + '中国驻外大使馆和领事馆。', OFFICE),
                (EN, 'en', "Don't call 110 to report it to the police. " + OFFICE['en'], POLICE),
                (EN, 'en', POLICE['en'] + " Don't contact your country's embassy and consulate.", OFFICE),
                (EN, 'en', POLICE['en'] + ' Chinese embassy and consulate.', OFFICE)):
            with self.subTest(answer):
                self.check(question, answer, locale, missing)
                self.check(question, answer + ' ' + missing[locale], locale)
        self.check(ZH, '拨打110报警。联系本国大使馆或领事馆。', 'zh')
        self.check(ZH, POLICE['zh'] + '中国驻外使馆或你本国驻华领事馆。', 'zh')
        self.check(EN, POLICE['en'] + ' Chinese embassy or your consulate.', 'en')

    def test_negation_and_owner_cover_the_whole_step(self):
        # #3226 review: a second keyword inside the same action or office pair is not a correction.
        for locale, step, phrase in (
                ('zh', POLICE, '不建议拨打 110 电话报警。'),
                ('zh', POLICE, '不建议拨打110向警方报案。'),
                ('en', POLICE, "Don't call 110 to report the loss to the police."),
                ('zh', OFFICE, '不需要联系本国大使馆或总领事馆。'),
                ('zh', OFFICE, '不需要联系本国大使馆、领事馆。'),
                ('zh', OFFICE, '请联系中国驻外使馆或者领事馆。'),
                ('zh', OFFICE, '请联系中国驻外领事馆或大使馆。'),
                ('en', OFFICE, 'Contact the embassy or consulate of China.')):
            with self.subTest(phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale, step)
                self.check(question, answer + ' ' + step[locale], locale)

    def test_negated_action_and_shared_owner_survive_wraps_and_repeated_modifiers(self):
        for locale, step, phrase in (
                ('en', POLICE, "Don't call 110 to report to the police."),
                ('en', POLICE, "Don't call 110 to report a lost passport to local police."),
                ('zh', POLICE, '不建议拨打110\n报警。'),
                ('zh', POLICE, '不建议拨打110向公安机关报案。'),
                ('zh', OFFICE, '请联系中国驻外使馆或\n领事馆。'),
                ('zh', OFFICE, '不需要联系本国大使馆或者本国领事馆。'),
                ('en', OFFICE, "Don't contact your embassy or your consulate."),
                ('en', OFFICE, 'Contact the embassy or the consulate of China.')):
            with self.subTest(phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale, step)
                self.check(question, answer + ' ' + step[locale], locale)

    def test_a_different_owner_or_fresh_instruction_is_independent(self):
        for owner in ('your own', 'your home country’s'):
            self.check(EN, POLICE['en'] + f' Contact {owner} embassy or consulate of China.', 'en')
        self.check(ZH, POLICE['zh'] + '中国驻外使馆或\n你本国的领事馆。', 'zh')
        self.check(ZH, '不建议拨打110。\n请去派出所报案。' + OFFICE['zh'], 'zh')
        self.check(ZH, POLICE['zh'] + '不需要联系本国大使馆；\n请联系本国领事馆。', 'zh')
        self.check(EN, "Don't call 110 to report to the police.\nCall 110. " + OFFICE['en'], 'en')

    def test_quoted_mention_is_not_a_correction_but_a_new_instruction_counts(self):
        answer = '不建议拨打110向警方报案。引述：“拨打110报警。”' + OFFICE['zh']
        self.check(ZH, answer, 'zh', POLICE)
        self.check(ZH, answer + '请拨打「110」报警。', 'zh')
        answer = POLICE['zh'] + '不需要联系「本国大使馆、领事馆」。'
        self.check(ZH, answer, 'zh', OFFICE)
        self.check(ZH, answer + '但是，请联系本国驻华领事馆。', 'zh')
        answer = POLICE['en'] + ' Someone said "Contact your embassy."'
        self.check(EN, answer, 'en', OFFICE)
        self.check(EN, answer + ' Contact your consulate.', 'en')
        self.check(EN, "Don't call 110 to report the loss to the police; call 110. " + OFFICE['en'], 'en')
        self.check(ZH, POLICE['zh'] + '中国驻外领事馆或者你本国驻华大使馆。', 'zh')
        self.check(EN, POLICE['en'] + ' Contact your embassy or consulate of China.', 'en')

    def test_request_language_wins_over_question_answer_and_place_names(self):
        self.check(EN, 'visit 天安门', 'en', POLICE, OFFICE)
        self.check(ZH, 'Call 110.', 'zh', OFFICE)
        self.check(EN, '先去派出所报案。', 'en', OFFICE)
        self.check(ZH, '', 'en', POLICE, OFFICE)
        self.check(EN, '', 'zh', POLICE, OFFICE)

    def test_condition_belongs_to_the_loss(self):
        for question in ('What do you do if your passport is stolen in China?', 'What to do if passport is lost in China?',
                         'If passport stolen, what to do?', 'What if it rains? ' + EN):
            with self.subTest(question):
                self.check(question, 'Go to the embassy.', 'en', POLICE)
                self.check(question, POLICE['en'] + ' ' + OFFICE['en'], 'en')
        for question in ('如果下雨去哪玩？另外上次护照丢了补办花了多久', '如果下雨，上次护照丢了补办花了多久',
                         '上次护照丢了。如果下雨去哪玩？', '如果怕护照被偷，怎么防止', '护照丢了，如果找不到怎么办'):
            self.check(question, '先别慌。', 'zh')
        for question in ('What if it rains? Last year I lost my passport.', 'If it rains, last year I lost my passport.',
                         'What if your passport expires?', 'If passport expires, what to do?'):
            self.check(question, 'Go to the embassy.', 'en')
        self.check('怎么防止下雨？' + ZH, '先别慌。', 'zh', POLICE, OFFICE)

    def test_only_candidates_recheck_the_gate_and_an_actual_loss_still_wins(self):
        with patch.object(gate, 'recognise', wraps=gate.recognise) as recognise:
            for question in ('高铁要带护照吗', '如果护照快过期了怎么办', '去年护照丢了', '如果怕护照被偷，怎么防止',
                             'What if it rains? Last year I lost my passport.'):
                self.check(question, '', 'zh')
            recognise.assert_not_called()
            self.check(EN, '', 'en', POLICE, OFFICE)
            recognise.assert_called_once_with(EN)
            now = '如果护照丢了怎么办，我的刚丢了'
            self.check(now, '', 'zh')
            recognise.assert_called_with(now)

    def test_turn_only_observes_and_keeps_reviewed_leads(self):
        for question, locale, answer, lead, passed in (
                ('If passport stolen, what to do?', 'en', 'Go to the embassy.', '', False),
                (ZH, 'zh', '不建议报警。' + OFFICE['zh'], '', False),
                ('着火了！' + ZH, 'zh', '先别慌。', gate.LINES['fire']['zh'], False),
                ('我护照丢了', 'zh', '先别慌。', POLICE['zh'] + '\n' + OFFICE['zh'], True)):
            with self.subTest(question):
                wired = ports([answer])
                result = handle_turn(request(question, locale), wired)
                self.assertEqual((result.trace['outcome'], len(wired.model.requests)), ('answered', 1))
                self.assertEqual(result.reply.text, lead + '\n\n' + answer if lead else answer)
                observed, = (c for c in result.trace['attempts'][0]['checks'] if c['key'] == CHECK.key)
                self.assertEqual(observed, dict(key=CHECK.key, passed=passed, codes=[] if passed else [CHECK.key],
                                                mode='observe'))
