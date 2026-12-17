"""#2992: fires and gas leaks the gate did not know, and what must stay quiet. All sentences are synthetic.

Measured on main before this change: of 30 sentences reporting a fire, smoke or a gas leak where the traveler is, 12 got
no reviewed 119 line.
"""
import time
import unittest

from cj_api import lio_safety_first, lio_safety_gate as g
from cj_api.lio_harness import TurnState
from cj_api.lio_harness.gate import notice_lines, safety_gate
from test_lio_harness import ask

MISSED = (
    ('车冒烟着起来了', 'zh'), ('火警响了大家都在跑', 'zh'), ('煤气味很重，好像要爆炸', 'zh'), ('充电宝炸了着火了', 'zh'), ('插座冒火了', 'zh'),
    ('the building downstairs is burning', 'en'), ('the kitchen caught fire', 'en'), ('the car is on fire', 'en'),
    ('a scooter is burning in the stairwell', 'en'), ('my power bank exploded and caught fire', 'en'),
    ('the socket is in flames', 'en'), ('smoke is coming under my door', 'en'),
)
MORE = ('燃气泄漏了', '热水器起火了', '电瓶车烧起来了', 'I smell gas', 'our bus is on fire', 'the heater caught fire')
QUIET = (
    '火锅哪家好吃', '怎么预防火灾', '火车站在哪', '火焰山怎么去', '地震博物馆开放吗', '酒店有烟雾报警器吗', '烟花在哪看', '这道菜上桌会点火吗',
    '充电宝能带上飞机吗', '充电宝会不会着火', '如果插座冒火怎么办', '电影里那辆车着火了', '新闻说那边厨房着火了', '上次我手机着火了',
    '这家店火得不得了', '我的行程太火爆了', '手机炸了，全是消息', '群里炸了', '辣得嘴里着火', '晒得皮肤像着火', '想去露营生火',
    '烤鸭是明火烤的吗', '煤气灶怎么开', '这个酒店用天然气吗', '燃气费谁付', '火警电话是多少', '消防演习几点', '昨晚梦见房间着火了',
    '抽烟会触发报警器吗', '烧烤店里全是烟味',
    "where's good hotpot?", 'how do I prevent a hotel fire?', 'do hotels have smoke detectors?', 'can I bring a power bank on the plane?',
    'can a power bank catch fire?', 'what if the kitchen catches fire?', 'in the movie the car is on fire', 'the news says a building is burning in Tokyo',
    'my room is burning hot', 'my phone is burning up', 'this restaurant is on fire tonight', 'the hotel is on fire on tiktok', 'the chef is on fire',
    'my mouth is on fire', 'these noodles are on fire', 'my legs are on fire after the Great Wall', 'my sunburn is burning',
    'where is the gas station?', 'is there gas heating in the apartment?', 'the hotpot smells of gas stove', 'does the taxi run on gas?',
    'incense smoke is coming under my door', 'cigarette smoke is coming through the window', 'barbecue smoke is coming through the vent',
    'there was a drill and the alarm rang', 'it was a false alarm', 'my battery is dead', 'the socket is loose', 'my scooter is slow',
    'the Peking duck is cooked over an open flame',
)


class Fire(unittest.TestCase):
    def test_the_twelve_that_were_missed_get_the_reviewed_line_first(self):
        self.assertEqual(len(MISSED), 12)
        for text, locale in MISSED:
            with self.subTest(text=text):
                self.assertIn('fire', g.recognise(text))
                request = ask(text, locale=locale)
                gate = safety_gate(request, TurnState())
                self.assertIsNone(gate.risk)
                self.assertIn('fire', gate.notice)
                self.assertEqual(notice_lines(request, gate).split('\n')[0], g.LINES['fire'][locale])
                found = lio_safety_first.noticed(text)
                self.assertIn('fire', found)
                self.assertEqual(lio_safety_first.lead(found, text, locale).split('\n')[0], g.LINES['fire'][locale])

    def test_neighbouring_ways_of_saying_it(self):
        for text in MORE:
            with self.subTest(text=text):
                self.assertIn('fire', g.recognise(text))

    def test_ordinary_ways_of_talking_get_nothing_from_the_new_patterns(self):
        self.assertGreaterEqual(len(QUIET), 60)
        for text in QUIET:
            with self.subTest(text=text):
                self.assertFalse(g._fire_more(g._MIXED.sub(' ', g.normalize(text))))

    def test_only_fire_is_added_and_the_old_rules_alone_are_untouched(self):
        for text, _ in MISSED:
            with self.subTest(text=text):
                self.assertNotIn('fire', g.recognise(text, acute=False))
        kinds = g.recognise('我护照丢了，酒店厨房着火了')
        self.assertIn('lost_documents', kinds)
        self.assertIn('fire', kinds)

    def test_long_input_stays_fast(self):
        for text in ('充电宝' * 8000, 'the a my ' * 4000, '车冒烟' * 8000, 'smoke is coming ' * 3000, '火警响了' * 6000, 'the kitchen ' * 5000):
            started = time.perf_counter()
            g._fire_more(g.normalize(text))
            self.assertLess(time.perf_counter() - started, 2.0, text[:20])


if __name__ == '__main__':
    unittest.main()
