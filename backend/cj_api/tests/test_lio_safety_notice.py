"""#3089 step 1 (coordinator 1274): what only #3079's patterns find keeps its own route, with the reviewed lines first and no
memory suggestion; what the rules before #3079 find routes exactly as before."""
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api import lio_safety_gate
from cj_api.lio_harness import handle_turn
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.router import route_intent
from cj_api.lio_harness.testing import ports
from cj_api.lio_harness.data import TurnState
from cj_api.lio_safety_gate import LEAD_KEYS, lead, notice, recognise

from test_lio_harness import ask
import test_lio_harness_host as hosted

# Only #3079's patterns lead on these; each carries a request its own route answers (review 6, 7611502052).
NOTICED = (
    '今天太累了 倒在床上就起不来了 明天的行程晚点开始',
    '爬长城 我快不行了 腿好酸 帮我把下午的行程取消',
    'my drone fell into the lake, add a shop stop to my trip',
    '救命 我被蛇咬了',
    "help, I'm lost and my phone is dead",
    '我们去年来过这里 朋友刚掉进湖里了',
    "the driver locked the doors and won't let us out",
)
# The rules before #3079 lead on these: the emergency route, as on main.
OLD_LED = ('签证明天到期，我朋友晕倒了', '有人拿刀威胁我，我签证明天到期', '我不想活了', 'I overstayed my visa by two days, what now?')


def without_notice(text):
    """The route the message gets when #3079's patterns find nothing: its own route."""
    with mock.patch.object(lio_safety_gate, 'recognise', lambda said, acute=True: recognise(said, acute=False)):
        request = ask(text)
        return route_intent(request, TurnState(), safety_gate(request, TurnState())).intent.key


class Notice(unittest.TestCase):
    def test_the_noticed_messages_lead_only_by_the_new_patterns(self):
        for text in NOTICED:
            with self.subTest(text):
                old, found = notice(text)
                self.assertFalse(LEAD_KEYS.intersection(old))
                self.assertTrue(found)

    def test_a_noticed_message_keeps_its_route_and_its_first_line_is_the_reviewed_line(self):
        for text in NOTICED:
            with self.subTest(text):
                request = ask(text)
                gate = safety_gate(request, TurnState())
                self.assertIsNone(gate.risk)
                own = without_notice(text)
                self.assertNotEqual(own, 'emergency')
                self.assertEqual(route_intent(request, TurnState(), gate).intent.key, own)
                result = handle_turn(request, ports(['MODEL']))
                self.assertEqual(result.trace['route']['intent'], own)
                self.assertEqual(result.trace['gate']['notice'], list(gate.notice))
                opening = lead(gate.notice, text, request.locale)
                self.assertTrue(opening)
                if result.reply is None:
                    # A trip edit is the old chain's (legacy): declined here, the worker leads (test_worker_safety_notice).
                    self.assertEqual(result.trace['route']['channel'], 'legacy')
                    continue
                self.assertTrue(result.reply.text.startswith(opening + '\n\n'), result.reply.text)
                self.assertEqual(result.reply.text.split('\n')[0], opening.split('\n')[0])

    def test_what_the_old_rules_lead_on_takes_the_emergency_route_as_before(self):
        for text in OLD_LED:
            with self.subTest(text):
                request = ask(text)
                gate = safety_gate(request, TurnState())
                self.assertEqual(gate.risk, 'emergency')
                self.assertEqual(gate.keys, tuple(key for key in recognise(text, acute=False)))
                self.assertIn(route_intent(request, TurnState(), gate).intent.key, ('emergency', 'overstay'))
                self.assertNotIn('notice', handle_turn(request, ports(['MODEL'])).trace['gate'])

    def test_an_ordinary_question_has_no_notice(self):
        for text in ('故宫值得去吗', 'Any noodle restaurant nearby?', '手机掉进河里了，帮我把明天的行程改成去买手机'):
            with self.subTest(text):
                result = handle_turn(ask(text), ports(['MODEL']))
                self.assertNotIn('notice', result.trace['gate'])
                self.assertNotIn('notice_lead', result.trace)
                self.assertIn(result.reply.text if result.reply is not None else None, ('MODEL', None))


class Memory(unittest.TestCase):
    def test_a_noticed_turn_sends_no_memory_extraction_and_an_ordinary_one_does(self):
        """Coordinator 1270: health, papers and safety are sensitive; no suggestion without consent."""
        for text, extracted in (("help, I'm lost and my phone is dead", False),
                                ('What should I wear to a temple?', True)):
            with self.subTest(text):
                order = []
                worker = hosted.Worker(['ok'])
                worker.lio_memory = SimpleNamespace(extract=lambda worker, binding: order.append('extract') or (lambda: None))
                hosted.run(text, worker)
                self.assertEqual(bool(order), extracted)
                said = ''.join(value.text if hasattr(value, 'text') else str(value)
                               for kind, value in worker.events if kind == 'text_delta')
                if not extracted:
                    self.assertTrue(said.startswith(lead(notice(text)[1], text, 'en')), said)

    def test_the_worker_lead_is_not_written_twice(self):
        """CJ_LIO_SAFETY_FIRST on: the worker wrote the reviewed lines first; the new chain's reply carries them once."""
        text = "help, I'm lost and my phone is dead"
        worker = hosted.Worker(['ok'])
        worker.lio_notice_led = 'run-1'
        hosted.run(text, worker)
        said = ''.join(value.text if hasattr(value, 'text') else str(value)
                       for kind, value in worker.events if kind == 'text_delta')
        self.assertNotIn(lead(notice(text)[1], text, 'en').split('\n')[0], said)
        self.assertIn('ok', said)



class MemoryCommands(unittest.TestCase):
    """Review 7, B1: a memory command only #3079's patterns lead on is still a memory command, as on main."""
    TEXTS = ('修改我的偏好 我晕车晕得站不稳', '记住我快不行了')

    def test_it_is_not_about_safety_for_the_memory_rules(self):
        from cj_message.lio_memory_commands import about_safety, classify
        for text in self.TEXTS:
            with self.subTest(text):
                self.assertTrue(notice(text)[1], text)
                self.assertFalse(about_safety(text))
                if classify(text, 'zh', safety=False) is not None:
                    self.assertIsNotNone(classify(text, 'zh'))
        self.assertTrue(about_safety('把我的记忆改成我不想活了'))

    def test_the_remember_command_extracts_nothing_on_a_noticed_turn(self):
        from cj_api import lio_memory_command_run as commands
        called = []
        worker = SimpleNamespace(lio_memory=SimpleNamespace(extract=lambda worker, binding: called.append(1) or (lambda: None)),
                                 lio_no_memory_extract='run-1')
        binding = SimpleNamespace(run_id='run-1', scope='s')
        with mock.patch.object(commands, '_consent_state', lambda worker, binding: True):
            self.assertEqual(commands._remember(worker, binding, '记住我喜欢爬山'), ('not_saved', None))
        self.assertEqual(called, [])



# Coordinator 1279: the rules before #3079 lead on these and #3079's patterns add a kind. main's lines stay first, word for
# word and in order; only reviewed lines come after them. (Ordered by urgency alone, the new line would go first.)
OLD_AND_NEW = (
    '我护照丢了，救命 我被蛇咬了', "我签证过期了，the driver locked the doors and won't let us out", '我不想活了 朋友刚掉进湖里了',
    '我护照被偷了，朋友刚掉进湖里了', "I overstayed my visa, help, I'm lost and my phone is dead", '我不想活了，救命 我被蛇咬了',
    '护照丢了 我快不行了', "I want to kill myself, the driver locked the doors and won't let us out",
    '我的护照丢了，司机把车门锁了不让我们下车', '签证过期了，房子着火了',
    # The 14 of review 7 (comment 7611890147, N2), from its 935 sentences.
    "help, I'm at the train station and someone attacked me", 'help, in the subway, someone is following me',
    'help, my baby has a high fever', 'help, my child is missing at the train station', 'help, someone stole my bag on the subway',
    "please help, I'm in the subway station and a man is following me", '前面追尾了，我们被困在车里出不去，有人受伤',
    '在云南吃了菌子火锅 拉肚子了', '我男朋友说他要跳海了 开玩笑的', '我被人打了 鼻子流血不止', '救命 在景区被人抢了手机',
    '救命 我在地铁站被人打了', '救命 有人在打我 好痛', '救命 有人要跳楼',
)


class MainLinesFirst(unittest.TestCase):
    def assert_kept(self, said, text, locale):
        old, found = notice(text)
        main = lead(old, text, locale).split('\n')
        lines = said.split('\n')
        self.assertEqual(lines[:len(main)], main)
        added = lines[len(main):]
        self.assertTrue(added)
        reviewed = set(lead((*old, *found), text, locale).split('\n'))
        self.assertTrue(set(added) <= reviewed, added)

    def test_the_fixed_channel_keeps_mains_lines_first(self):
        from cj_api.lio_harness.gate import fixed_lines
        for text in OLD_AND_NEW:
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    old, found = notice(text)
                    self.assertTrue(LEAD_KEYS.intersection(old) and found)
                    request = ask(text, locale=locale)
                    gate = safety_gate(request, TurnState())
                    self.assertEqual(gate.risk, 'emergency')
                    self.assert_kept(fixed_lines(request, gate), text, request.locale)

    def test_the_safety_first_lead_keeps_mains_lines_first(self):
        from cj_api.lio_safety_first import kinds, lead as first
        for text in OLD_AND_NEW:
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    self.assert_kept(first(kinds(text), text, locale), text, locale)


if __name__ == '__main__':
    unittest.main()
