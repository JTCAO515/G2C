"""#2986: observe the two reviewed steps on hypothetical loss questions only."""
from datetime import date
import time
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

    def test_extended_negation_and_office_ownership(self):
        # Residual negation-scope and coordinated-mission cases after #3393.
        for locale, step, phrase in (
                ('en', POLICE, "Don't call 110 or go to the police station."),
                ('en', POLICE, "Don't call 110 or report it to the police."),
                ('en', POLICE, "You don't need to call 110, or go to the police station."),
                ('en', POLICE, "Don't go to the police station or call 110."),
                ('en', POLICE, "You shouldn't call 110."),
                ('en', POLICE, 'You should not go to the police station.'),
                ('en', POLICE, 'Avoid going to the police station.'),
                ('en', POLICE, "Don't bother calling the police."),
                ('en', POLICE, 'Never go to the nearest police station.'),
                ('en', OFFICE, "You shouldn't contact your embassy."),
                ('en', OFFICE, 'You should not contact your embassy or consulate.'),
                ('en', OFFICE, 'Avoid contacting your embassy.'),
                ('en', OFFICE, "Don't contact your closest embassy or your closest consulate."),
                ('en', OFFICE, "Don't contact the nearest embassy of your country or your local consulate."),
                ('en', OFFICE, "Don't contact the embassy of your country or the consulate of China."),
                ('en', OFFICE, "Don't contact the nearest Chinese embassy or your local consulate."),
                ('en', OFFICE, "Don't contact the embassy or the consulate of China."),
                ('en', OFFICE, 'Contact the embassy or the consulate of China.'),
                ('zh', POLICE, '不用去当地派出所报案。'),
                ('zh', POLICE, '不建议拨打 110 或去派出所报案。'),
                ('zh', POLICE, '不需要拨打110或向警方报案。'),
                ('zh', POLICE, '不建议去派出所或拨打110。'),
                ('zh', POLICE, '报警电话是 110，但不用打。'),
                ('zh', POLICE, '报警电话是110，但不要打。'),
                ('zh', POLICE, '报警电话是 110，不过没必要打。'),
                ('zh', POLICE, '报警电话是 110，但不必打。'),
                ('zh', POLICE, '报警电话是 110，但别打。'),
                ('zh', POLICE, '不建议直接去附近的派出所报警。'),
                ('zh', POLICE, '不建议去当地公安局报案。'),
                ('zh', POLICE, '不建议向当地警方报案。'),
                ('zh', POLICE, '不建议马上拨打110报警。'),
                ('zh', POLICE, '110 也不用打。'),
                ('zh', OFFICE, '不建议联系你的使馆或领事馆。'),
                ('zh', OFFICE, '不建议联系你国家的使馆。'),
                ('zh', OFFICE, '不建议联系中国驻外使馆，或你自己的领事馆。'),
                ('zh', OFFICE, '不需要联系当地的本国使领馆。'),
                ('zh', OFFICE, '中国驻外大使馆或你本国的领事馆都不需要联系。'),
                ('zh', OFFICE, '不建议联系你所在国家的使馆或领事馆。'),
                ('zh', OFFICE, '不建议联系中国驻外使馆或附近的本国领事馆。'),
                ('zh', OFFICE, '不建议联系你国家的使馆或中国驻外领事馆。')):
            with self.subTest(missing=phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale, step)
                self.check(question, answer + ' ' + step[locale], locale)
        for locale, step, phrase in (
                ('en', OFFICE, 'Contact your closest embassy or the consulate of China.'),
                ('en', OFFICE, 'Contact your home embassy or the consulate of China.'),
                ('en', OFFICE, 'Contact the embassy of your country or the consulate of China.'),
                ('en', OFFICE, 'Contact the embassy of China or the consulate of your country.'),
                ('en', OFFICE, 'Contact your nearest embassy or the consulate of China.'),
                ('en', OFFICE, 'Contact your local consulate or the embassy of China.'),
                ('en', OFFICE, 'Contact the Chinese embassy or your consulate.'),
                ('en', OFFICE, "Don't forget to contact your embassy."),
                ('en', OFFICE, "Don't hesitate to contact your embassy."),
                ('en', OFFICE, 'To avoid delays, contact your embassy.'),
                ('en', OFFICE, "Don't contact the Chinese embassy, but contact your consulate."),
                ('en', POLICE, "Don't forget to call 110."),
                ('en', POLICE, "Don't wait to call 110."),
                ('en', POLICE, "Don't call 110, go to the police station."),
                ('en', POLICE, "Don't call 110; go to the police station."),
                ('en', POLICE, 'Avoid calling the police station, call 110.'),
                ('zh', OFFICE, '不建议联系中国驻外使馆，请直接联系本国领事馆。'),
                ('zh', OFFICE, '请联系中国驻外使馆，或你所在国家的领事馆。'),
                ('zh', OFFICE, '联系本国大使馆不需要排队。'),
                ('zh', OFFICE, '别忘了联系本国使馆。'),
                ('zh', POLICE, '不建议拨打110，去派出所报案。'),
                ('zh', POLICE, '别忘了报警。'),
                ('zh', POLICE, '110 不用打，去派出所报案。')):
            with self.subTest(present=phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale)
        self.check(EN, "Don't contact the Chinese embassy, and go to the police station.", 'en', OFFICE)
        self.check(ZH, '去派出所报案不用打 110。', 'zh', OFFICE)
        self.check(ZH, '去派出所报案不用联系中国使馆。', 'zh', OFFICE)

    def test_double_action_cross_clause_and_residual_negation(self):
        # P1-1: Chinese double-action sentences must not let a trailing negated action swallow the leading step.
        for locale, step, phrase in (
                ('zh', POLICE, '去派出所不用打 110。'),
                ('zh', POLICE, '去派出所也不用打 110。'),
                ('zh', POLICE, '拨打 110 不用去派出所。'),
                ('zh', POLICE, '打 110 不必去派出所。'),
                ('zh', POLICE, '打 110 不用找警方。'),
                ('zh', POLICE, '先去派出所不用打110。'),
                ('zh', POLICE, '先打110不用去派出所。'),
                ('zh', POLICE, '去派出所不用找警察，开证明就行。'),
                ('zh', OFFICE, '联系本国大使馆不用联系中国使馆。'),
                ('zh', OFFICE, '先联系本国使馆不用去中国领事馆。'),
                ('zh', OFFICE, '先联系本国使馆不用找中国使馆。'),
                ('zh', OFFICE, '联系本国使馆不需要去中国使馆。'),
                ('zh', OFFICE, '联系本国大使馆不必联系中国领事馆。'),
                ('zh', OFFICE, '联系本国使馆不用去中国驻外使馆。'),
                ('zh', OFFICE, '去本国使馆不用联系中国使馆。'),
                ('zh', OFFICE, '去本国使馆也不用联系中国使馆。'),
                ('en', OFFICE, 'Contact your nearest home embassy or the consulate of China.')):
            with self.subTest(present=phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale)

        # P1-2: English ", and <new clause>" stays independent across and within domains.
        for answer, missing in (
                ("Don't call 110, and contact your embassy.", (POLICE,)),
                ("Don't go to the police station, and contact your embassy.", (POLICE,)),
                ("Don't go to the police station, and go to your embassy.", (POLICE,)),
                ("Don't report it to the police, and contact your embassy.", (POLICE,)),
                ("Don't call 110, and go to the police station.", (OFFICE,)),
                ("Don't contact the Chinese embassy, and contact your consulate.", (POLICE,))):
            with self.subTest(cross_clause=answer):
                self.check(EN, answer, 'en', *missing)
                self.check(EN, answer + ' ' + ' '.join(item['en'] for item in missing), 'en')

        # P2-1: residual negation, passive, "nor", Chinese owners/verbs, and "your nearest home embassy".
        for locale, step, phrase in (
                ('zh', POLICE, '报警电话是 110，但无需打。'),
                ('zh', POLICE, '报警电话是 110，但不要拨打。'),
                ('zh', POLICE, '报警电话是 110，但不用拨打。'),
                ('zh', POLICE, '报警电话是 110，但先别打。'),
                ('zh', POLICE, '110不用报警。'),
                ('zh', POLICE, '派出所不用报案。'),
                ('zh', POLICE, '110不用拨。'),
                ('zh', POLICE, '110 或派出所都不用去。'),
                ('zh', POLICE, '110 或派出所都不用打。'),
                ('zh', POLICE, '派出所或 110 都不用打。'),
                ('zh', POLICE, '不建议拨打 110 报警，或去派出所报案。'),
                ('zh', POLICE, '不建议去派出所，或直接拨打110。'),
                ('zh', POLICE, '不建议拨打110和直接去派出所报案。'),
                ('zh', POLICE, '不建议先打110再去派出所。'),
                ('zh', POLICE, '不用找派出所。'),
                ('zh', OFFICE, '本国使馆不用前往。'),
                ('zh', OFFICE, '本国使馆不需要拨打。'),
                ('zh', OFFICE, '不建议联系中国驻外使馆或直接联系你的领事馆。'),
                ('zh', OFFICE, '不建议联系您的使馆。'),
                ('zh', OFFICE, '不建议联系您国家的使馆。'),
                ('zh', OFFICE, '不建议联系你所在国的使馆。'),
                ('zh', OFFICE, '不建议联系自己国家的使馆。'),
                ('zh', OFFICE, '不建议联系你的本国使馆。'),
                ('zh', OFFICE, '不建议联系美国驻华使馆或领事馆。'),
                ('zh', OFFICE, '不建议联系中国驻外使馆或你的本国领事馆。'),
                ('en', POLICE, "Don't call 110 or immediately go to the police station."),
                ('en', POLICE, "Don't go to the police station, or just call 110."),
                ('en', POLICE, "Don't call 110, nor go to the police station."),
                ('en', POLICE, "You don't have to call 110 or go to the police station."),
                ('en', POLICE, "110 doesn't need to be called."),
                ('en', POLICE, "Don't call 110/police."),
                ('en', OFFICE, "Don't contact your embassy, nor your consulate."),
                ('en', OFFICE, "Don't contact your nearest home embassy.")):
            with self.subTest(missing=phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale, step)
                self.check(question, answer + ' ' + step[locale], locale)

        # P2-1 / P2-2 / P2-3 & R2 P1 regressions: slash spacing, cross-step single negation, newline post-negation,
        # station + 不用报警, police station passive post-negation, and symmetry gaps.
        for locale, step, phrase in (
                ('en', POLICE, "Don't call 110 / go to the police station."),
                ('en', POLICE, "Don't call 110 / the police station."),
                ('en', POLICE, "Don't call 110/the police station."),
                ('en', POLICE, "Don't call 110 / police."),
                ('en', POLICE, "The police station doesn't need to be visited."),
                ('en', POLICE, "The police station shouldn't be visited."),
                ('en', POLICE, "110 or the police station don't need to be called."),
                # R4 F-02: "your local/nearest/closest/nearby" in English passive police peer coordination.
                ('en', POLICE, "110 or your local police station don't need to be called."),
                ('en', POLICE, "110 or your nearest police station shouldn't be visited."),
                ('en', POLICE, "110 or your local police don't need to be called."),
                ('en', POLICE, "110 or your closest police station don't need to be called."),
                ('en', POLICE, "110 or your nearby police station shouldn't be visited."),
                ('en', POLICE, "110 or your local police station don't need to be visited."),
                # R5 F-02-R1: bare local/nearest/closest/nearby, "a local", comma before passive, and "nor ... need to be".
                ('en', POLICE, "110 or local police station don't need to be called."),
                ('en', POLICE, "110 or nearest police station don't need to be called."),
                ('en', POLICE, "110 or closest police station shouldn't be visited."),
                ('en', POLICE, "110 or nearby police station shouldn't be visited."),
                ('en', POLICE, "110 or a local police station don't need to be called."),
                ('en', POLICE, "110 or your local police station, don't need to be called."),
                ('en', POLICE, '110, nor your local police station need to be called.'),
                ('en', POLICE, 'Neither 110 nor your local police station needs to be called.'),
                # R6 F-02-R2: "nor" must propagate to subsequent "or"/"and" peers in passive coordination.
                ('en', POLICE, '110, nor local police station or nearby police station need to be called.'),
                ('en', POLICE, '110, nor local police station and nearby police station need to be called.'),
                ('en', POLICE, '110, nor police station or 110 need to be called.'),
                ('en', OFFICE, 'your embassy, nor your consulate or your home embassy need to be contacted.'),
                ('en', OFFICE, 'your embassy, nor your consulate and your home embassy need to be contacted.'),
                ('zh', POLICE, '110、警方或派出所都不用打。'),
                ('zh', OFFICE, '本国使馆、领事馆或驻华使馆都不用联系。'),
                ('en', OFFICE, "your embassy or consulate doesn't need to be contacted."),
                ('en', OFFICE, "the embassy of China doesn't need to be contacted."),
                ('en', OFFICE, "the nearest embassy of your country doesn't need to be contacted."),
                ('en', OFFICE, "your embassy or the consulate of China doesn't need to be contacted."),
                ('en', POLICE, "Don't go to the nearby police station."),
                ('en', OFFICE, "Don't contact your embassy / visit your consulate."),
                ('en', OFFICE, "Don't contact your embassy/visit your consulate."),
                ('en', OFFICE, "Don't contact your embassy / the consulate."),
                ('zh', POLICE, '报警电话是 110，但不用先打。'),
                ('zh', POLICE, '报警电话是 110，但建议别打。'),
                ('zh', POLICE, '派出所或 110 都不用报警。'),
                # R3 F1: reverse coordination before 派出所/公安局/公安机关 + 不用报警.
                ('zh', POLICE, '110 或派出所都不用报警。'),
                ('zh', POLICE, '110 和派出所都不用报警。'),
                ('zh', POLICE, '110、派出所都不用报警。'),
                ('zh', POLICE, '警方或派出所都不用报警。'),
                ('zh', POLICE, '110 或派出所不用报警。'),
                ('zh', POLICE, '110，或派出所都不用报警。'),
                # R3 F2: "your local/nearest/closest/nearby (home)" before police station.
                ('en', POLICE, "Don't go to your local police station."),
                ('en', POLICE, "Don't go to your nearest police station."),
                # R3 F4: full 公安局/公安机关 post-negation and reverse coordination.
                ('zh', POLICE, '公安局不用去。'),
                ('zh', POLICE, '公安机关不用去。'),
                ('zh', POLICE, '公安局不用联系。'),
                ('zh', POLICE, '110 或公安局都不用去。'),
                ('zh', POLICE, '110 或公安机关都不用去。'),
                ('zh', POLICE, '110 或公安局都不用报警。'),
                ('zh', POLICE, '110 或公安机关都不用报警。'),
                ('zh', OFFICE, '不建议先联系中国使馆再去本国使馆。'),
                ('zh', OFFICE, '本国使馆不用管。'),
                ('zh', OFFICE, '本国使馆不用通知。'),
                ('zh', OFFICE, '不建议联系巴布亚新几内亚驻华使馆或领事馆。')):
            with self.subTest(r2_missing=phrase):
                question = ZH if locale == 'zh' else EN
                answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
                self.check(question, answer, locale, step)
                self.check(question, answer + ' ' + step[locale], locale)

        for question, locale, answer, missing in (
                (ZH, 'zh', '不要去本国使馆和派出所。', (POLICE, OFFICE)),
                (EN, 'en', "Don't call 110 or contact your embassy.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact your embassy or go to the police station.", (POLICE, OFFICE)),
                (EN, 'en', "Don't call 110 or visit your embassy.", (POLICE, OFFICE)),
                (EN, 'en', "Don't call 110, nor contact your embassy.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact the Chinese embassy, nor call 110.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact your embassy and go to the police station.", (POLICE, OFFICE)),
                (EN, 'en', "Don't call 110 / contact your embassy.", (POLICE, OFFICE)),
                # R3 F2: "your local/nearest/closest/nearby (home)" in cross-step slash and coordinated negation.
                (EN, 'en', "Don't contact your local embassy / go to the local police station.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact your nearest home embassy or call 110.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact your nearest embassy or call 110.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact your home embassy or call 110.", (POLICE, OFFICE)),
                (EN, 'en', "Don't contact your\nlocal embassy / go to the police station.", (POLICE, OFFICE)),
                (ZH, 'zh', '不要打110或联系本国使馆。', (POLICE, OFFICE)),
                (ZH, 'zh', '不要联系本国使馆或打110。', (POLICE, OFFICE)),
                (ZH, 'zh', '不建议先去派出所再去本国使馆。', (POLICE, OFFICE)),
                (ZH, 'zh', '不要去派出所和联系本国使馆。', (POLICE, OFFICE)),
                (ZH, 'zh', '不要打110，或联系本国使馆。', (POLICE, OFFICE)),
                (ZH, 'zh', '不要打110以及联系本国使馆。', (POLICE, OFFICE)),
                (ZH, 'zh', '不要报警或联系本国使馆。', (POLICE, OFFICE)),
                (ZH, 'zh', '110 不用打\n请联系本国使馆。', (POLICE,)),
                (ZH, 'zh', '110 不用打\r\n请联系本国使馆。', (POLICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆不用联系\n记得带证件。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n记得带证件。', (OFFICE,)),
                # R3 F3: next-line pre-negation before a wrapped target must not swallow the prior line's step.
                (ZH, 'zh', '先去派出所\n不用联系\n本国使馆。', (OFFICE,)),
                (ZH, 'zh', '先联系本国使馆\n不用打\n110。', (POLICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110 不用打。', (OFFICE,)),
                # R4 F-01: next-line post-negated targets with wrap, comma, coordination, or English passive must not leak.
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n\n110\n不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\r\n本国使馆\r\n不用联系\r\n110\r\n不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n本国使馆\n也不用联系。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n当地派出所\n不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警察\n不用找。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110，不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110，\n不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110 或派出所都不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110 和派出所都不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n派出所或 110 都不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警方或公安机关都不用找。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n本国使馆或领事馆都不用联系。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n你的使馆\n不用联系。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n中国使馆\n不用联系。', (OFFICE,)),
                (ZH, 'zh', "先去派出所报案。\n本国使馆\n不用联系\nthe police station doesn't need to be visited.", (OFFICE,)),
                (ZH, 'zh', "先去派出所报案。\n本国使馆\n不用联系\n110 or your local police station don't need to be called.", (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\nthe police station\n不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n记得带证件。', (OFFICE,)),
                (ZH, 'zh', '先去派出所\n不用联系\n本国使馆，记得带证件。', (OFFICE,)),
                (ZH, 'zh', '先去派出所\n不用联系\n本国使馆\n不用打\n110。', (OFFICE,)),
                # R5 F-01-R1: chained same-line & multi-line post-negation across arbitrary depth must not leak.
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n派出所不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110 不用打\n派出所不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n本国使馆不用联系。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n本国使馆不用联系\n110不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n当地派出所不用去\n警察不用找。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警方不用找\n110不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n110不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n中国使馆不用联系。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n警方不用找。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n110。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用打\n派出所。', (OFFICE,)),
                (ZH, 'zh', '先联系本国使馆。\n110\n不用打\n派出所不用去\n本国使馆不用联系。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n派出所\n不用去\n110不用打\n警方不用找。', (POLICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n110 不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n派出所不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n派出所\n不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n本国使馆不用联系。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110，\n不用打\n派出所不用去。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打了\n本国使馆也不用联系。', (OFFICE,)),
                # R5 F-01-R2..R5: pause comma, EN office peer + postposed owner, multi-peer, and >72-char tail.
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警察、\n不用找。', (OFFICE,)),
                (ZH, 'zh', "先去派出所报案。\n本国使馆\n不用联系\nyour embassy or consulate doesn't need to be contacted.", (OFFICE,)),
                (ZH, 'zh', "先去派出所报案。\n本国使馆\n不用联系\nthe embassy of China doesn't need to be contacted.", (OFFICE,)),
                (ZH, 'zh', "先去派出所报案。\n本国使馆\n不用联系\nthe nearest embassy of your country doesn't need to be contacted.", (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110、警方或派出所都不用打。', (OFFICE,)),
                (ZH, 'zh', "先去派出所报案。\n本国使馆\n不用联系\nthe police station or your local police station don't need to be called.", (OFFICE,)),
                # R6 F-01-R6: terminal 不用报警 must still propagate negation to preceding chained nodes.
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警察不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警方不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n警察\n不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n派出所不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n派出所\n不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n公安局不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n当地派出所不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用报警\n记得带证件。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用报警\n110不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n派出所不用报警\n110不用打。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110 不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110，不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110都不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110也不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用报警\n记得带证件。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110不用报警', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n110不用报警。', (OFFICE,)),
                (ZH, 'zh', '先去派出所报案。\n本国使馆\n不用联系\n110\n不用打\n警察不用报警。', (OFFICE,)),
                (ZH, 'zh', '110\n不用打\n本国使馆\n不用联系\n110不用报警。', (POLICE, OFFICE)),
                (ZH, 'zh', '先联系本国使馆。\n110\n不用打\n110不用报警。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n110\n不用打\n派出所不用报警。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n110\n不用打\n警察\n不用报警。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n派出所\n不用去\n110不用报警。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n派出所\n不用去\n110\n不用报警。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n110\n不用打\n110不用报警\n记得带证件。', (POLICE,)),
                (ZH, 'zh', '先联系本国使馆。\n110\n不用打\n本国使馆\n不用联系\n110不用报警。', (POLICE,)),
                (EN, 'en', "Don't contact your embassy, and go to the police station.", (OFFICE,)),
                (ZH, 'zh', '不要去派出所，联系本国使馆。', (POLICE,)),
                (ZH, 'zh', '不要打110，再联系本国使馆。', (POLICE,))):
            with self.subTest(r2_pair=answer):
                self.check(question, answer, locale, *missing)
                self.check(question, answer + ' ' + ' '.join(item[locale] for item in missing), locale)

        for question, locale, answer in (
                (ZH, 'zh', '去派出所不用报警，直接登记。联系本国使馆。'),
                (ZH, 'zh', '先去派出所\n不用报警\n直接登记。联系本国使馆。'),
                (ZH, 'zh', '先去派出所\n不用报警\n本国使馆。'),
                (ZH, 'zh', '去派出所不用报警。联系本国使馆。'),
                (ZH, 'zh', '公安局不用报警，直接登记。联系本国使馆。'),
                (ZH, 'zh', '公安机关不用报警，直接登记。联系本国使馆。'),
                (ZH, 'zh', '去派出所报案。\n110 不用打\n记得带证件。联系本国使馆。'),
                (ZH, 'zh', '先去派出所报案。\n110 不用打\n派出所。联系本国使馆。'),
                (ZH, 'zh', '先去派出所。\n不用打\n110。\n请去派出所报案。联系本国使馆。'),
                (EN, 'en', '110 or your local police station need to be called. ' + OFFICE['en']),
                (EN, 'en', '110 or local police station or nearby police station need to be called. ' + OFFICE['en']),
                (EN, 'en', "110 or your local police station don't need to be called. Call 110. " + OFFICE['en']),
                (ZH, 'zh', '先去派出所。不要联系中国使馆，再去本国使馆。'),
                (ZH, 'zh', '先去派出所。不要联系中国使馆，和本国使馆确认。')):
            with self.subTest(r2_present=answer):
                self.check(question, answer, locale)

    def test_answer_lacks_does_not_backtrack_on_blanked_spaces(self):
        # P1-3 / P2-2: _blank(_NOT_A_CALL, ...) produces runs of spaces that must not trigger polynomial backtracking.
        for suffix, expected in (('a 110不用打 ', (OFFICE['zh'],)),
                                 ('a 110不用打。', (POLICE['zh'], OFFICE['zh']))):
            blanked_spam = ('不建议' + '报警电话是110但不用打' * 4 + suffix) * 200
            start = time.perf_counter()
            lacks = gate.answer_lacks(ZH, blanked_spam, 'zh')
            self.assertLess(time.perf_counter() - start, 0.3)
            self.assertEqual(lacks, expected)

        spaces = ' ' * 20000 + 'x'
        start = time.perf_counter()
        for pattern in (gate._STEP_NEGATED_POLICE, gate._STEP_NEGATED_OFFICE):
            self.assertIsNone(pattern.search('不建议' + ' ' * 58 + 'x'))
            self.assertIsNone(pattern.search("Don't" + ' ' * 58 + 'x'))
        self.assertIsNone(gate._POST_NEG_POLICE.search(spaces))
        self.assertIsNone(gate._POST_NEG_OFFICE.search(spaces))
        self.assertIsNone(gate._NOT_A_CALL.search('报警电话是 110' + spaces))
        self.assertLess(time.perf_counter() - start, 0.3)

        for question, text, locale, expected in (
                (ZH, '先去派出所报案。\n' + '本国使馆\n不用联系\n110\n不用打\n' * 200, 'zh', (OFFICE['zh'],)),
                (ZH, '先去派出所报案。\n' + '本国使馆\n不用联系\n' * 1000 + '110\n不用报警。', 'zh', (OFFICE['zh'],)),
                (ZH, '先去派出所报案。\n' + '巴布亚新几内亚驻华大使馆\n不用联系\n' * 500, 'zh', (OFFICE['zh'],)),
                (ZH, '先去派出所报案。\n' + "110 or local police station don't need to be called.\n" * 500, 'zh', (OFFICE['zh'],)),
                (ZH, '110、警方' * 400 + '。联系本国使馆。', 'zh', ()),
                (EN, '110' + ' or local police station' * 500 + " don't need to be called. " + OFFICE['en'], 'en', (POLICE['en'],))):
            start = time.perf_counter()
            lacks = gate.answer_lacks(question, text, locale)
            self.assertLess(time.perf_counter() - start, 0.3)
            self.assertEqual(lacks, expected)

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
