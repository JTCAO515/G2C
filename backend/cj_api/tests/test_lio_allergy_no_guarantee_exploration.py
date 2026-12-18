"""#3326: the exploration path reads CJ_LIO_ALLERGY_NO_GUARANTEE too; off, its answer is byte for byte the model's."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_api.lio_exploration_policy import Scene
from cj_api.local_lio_exploration import ExplorationPlanning
from cj_message.lio_safety import strip_guarantees

ANSWER = '这道菜是宫保鸡丁。\n这道菜没有花生，可以放心吃。\n点之前请把过敏告诉店员。'


class ExplorationNoGuarantee(unittest.TestCase):
    def answer(self, switch, earlier=('我对花生过敏',)):
        question = '这道菜能点吗'
        planner = ExplorationPlanning.__new__(ExplorationPlanning)
        planner._input = lambda worker, binding, view, text, extra: [dict(role='user', content=text)]
        finished = []
        planner._finish = lambda worker, binding, state, body, scene, locale: finished.append(body) or 'done'
        worker = SimpleNamespace(tools=SimpleNamespace(answer=lambda *args, **kwargs: iter((ANSWER,))),
                                 runs=SimpleNamespace(snapshot=lambda binding: 'state'))
        original = SimpleNamespace(locale='zh', question_day=None)
        view = SimpleNamespace(references=(), originals=tuple(SimpleNamespace(text=text) for text in (*earlier, question)))
        env = {'CJ_LIO_SAFETY_LINES': '0'}
        if switch is not None:
            env['CJ_LIO_ALLERGY_NO_GUARANTEE'] = switch
        with patch.dict(os.environ, env):
            if switch is None:
                os.environ.pop('CJ_LIO_ALLERGY_NO_GUARANTEE', None)
            planner._answer(worker, 'binding', 'state', question, original, view, Scene.PRACTICAL)
        return finished[0]

    def test_unset_or_off_the_text_is_byte_for_byte(self):
        for switch in (None, '0', '', 'true'):
            with self.subTest(switch=switch):
                self.assertEqual(self.answer(switch), ANSWER)

    def test_on_with_a_food_allergy_the_vouching_is_taken_out(self):
        body = self.answer('1')
        self.assertEqual(body, strip_guarantees(ANSWER, 'zh'))
        self.assertNotIn('可以放心吃', body)

    def test_on_without_a_food_allergy_the_text_is_byte_for_byte(self):
        self.assertEqual(self.answer('1', earlier=('我们想吃川菜',)), ANSWER)


if __name__ == '__main__':
    unittest.main()
