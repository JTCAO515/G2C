"""W2-6 (#1733): the v4 practical answer gets the same fixed safety lines before display."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_api.local_lio_exploration import ExplorationPlanning
from cj_api.lio_exploration_policy import Scene


class ExplorationSafetyLines(unittest.TestCase):
    def answer(self, question, model_text, switch, earlier=(), locale='zh', no_guarantee='0'):
        planner = ExplorationPlanning.__new__(ExplorationPlanning)
        planner._input = lambda worker, binding, view, text, extra: [dict(role='user', content=text)]
        finished = []
        planner._finish = lambda worker, binding, state, body, scene, loc: finished.append(body) or 'done'
        worker = SimpleNamespace(tools=SimpleNamespace(answer=lambda *args, **kwargs: iter((model_text,))),
                                 runs=SimpleNamespace(snapshot=lambda binding: 'state'))
        original = SimpleNamespace(locale=locale, question_day=None)
        view = SimpleNamespace(references=(), originals=tuple(SimpleNamespace(text=text) for text in (*earlier, question)))
        with patch.dict(os.environ, {'CJ_LIO_SAFETY_LINES': switch, 'CJ_LIO_ALLERGY_NO_GUARANTEE': no_guarantee}):
            planner._answer(worker, 'binding', 'state', question, original, view, Scene.PRACTICAL)
        return finished[0]

    def test_v4_non_zh_en_locales_append_english_essentials_and_strip_mixed_en(self):
        for locale in ('fr', 'ja', 'ru', 'es', 'ko'):
            with self.subTest(locale=locale):
                lost = self.answer('I lost my passport', 'Stay calm.', '1', locale=locale)
                self.assertIn('police', lost.casefold())
                self.assertIn('embassy', lost.casefold())
                emg = self.answer('My friend collapsed', 'Stay calm.', '1', locale=locale)
                self.assertIn('120', emg)
                stripped = self.answer(
                    'Can we order this?',
                    'Try a small bite first. It is shellfish-free.',
                    '1',
                    earlier=('My child has a peanut allergy.',),
                    locale=locale,
                    no_guarantee='1',
                )
                self.assertNotIn('small bite', stripped)
                self.assertNotIn('shellfish-free', stripped)

    def test_switch_on_appends_missing_essentials(self):
        body = self.answer('护照丢了怎么办', '别着急。', '1')
        self.assertTrue(body.startswith('别着急。\n\n'))
        self.assertIn('派出所', body)
        self.assertIn('使馆', body)

    def test_switch_off_keeps_the_model_text(self):
        self.assertEqual(self.answer('护照丢了怎么办', '别着急。', '0'), '别着急。')

    def test_tasting_advice_is_replaced_when_an_earlier_message_names_a_food_allergy(self):
        # P0-4 (12-08 drill, persona 04 t21-t22).
        model_text = '不建议点。\n1. 换成清蒸的菜。\n2. 上菜时再确认一次，并且让孩子先少量试吃、你们在旁边观察。'
        body = self.answer('厨师说菜里不放花生，但是会共用炸油。这样这道菜还能点吗？', model_text, '1',
                           earlier=('For lunch, my child has a peanut allergy.',))
        self.assertEqual(body, '不建议点。\n1. 换成清蒸的菜。\n2. 有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。')
        self.assertNotIn('试吃、', body)

    def test_tasting_advice_without_an_allergy_or_with_the_switch_off_is_kept(self):
        self.assertEqual(self.answer('这家小吃怎么样', '这家小吃可以先试吃。', '1'), '这家小吃可以先试吃。')
        self.assertEqual(self.answer('还能点吗', '先少量试吃。', '0', earlier=('孩子花生过敏',)), '先少量试吃。')



class SafetyOriginals(unittest.TestCase):
    """P0-4: the allergy context reuses the answer context's own reader of the traveler's originals."""
    def test_national_reads_answer_only_originals_and_drops_the_current_message(self):
        from datetime import date
        from cj_api.local_lio_national import NationalLioPlanning
        planning = NationalLioPlanning.__new__(NationalLioPlanning)
        calls = []
        planning.context = lambda binding, current, *, answer_only=False: calls.append((binding, current, answer_only)) or (
            ('孩子花生过敏', '共用炸油还能点吗'), (), None)
        self.assertEqual(planning.safety_originals('binding', '共用炸油还能点吗', date(2026, 12, 8)), ('孩子花生过敏',))
        (binding, current, answer_only), = calls
        self.assertEqual((binding, current.text, current.question_day, answer_only), ('binding', '共用炸油还能点吗', date(2026, 12, 8), True))

    def test_exploration_dispatch_delegates_to_the_national_reader(self):
        from cj_api.local_lio_exploration import ExplorationDispatch
        legacy = SimpleNamespace(safety_originals=lambda binding, text, day: (binding, text, day))
        self.assertEqual(ExplorationDispatch(legacy, None).safety_originals('b', 't', 'd'), ('b', 't', 'd'))


if __name__ == '__main__':
    unittest.main()
