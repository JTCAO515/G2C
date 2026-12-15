"""#2987. The review examples from #2820, #2898 and #2927, plus their positive controls."""
import unittest

from cj_api import lio_safety_gate as g
from cj_api.lio_harness import TurnState
from cj_api.lio_harness.gate import fixed_lines, notice_lines, safety_gate
from test_lio_harness import ask


CASES = {
    'emergency': (
        '我好害怕胸口一直很痛',
    ),
    'police': (
        'Some people pushed me into the car',
        'Some people pushed me into the car, the metro was so crowded but they drove off',
        'She pulled me into the house to show me her garden and locked me in',
        'She pulled me into the house to show me a knife',
        '导游强迫购物', '导游强迫我们购物', 'The tour guide forced us to shop',
        'She pulled me into the house', 'Some people pushed me into the car and drove off',
        'She pulled me into the house to show me her garden and wouldn’t let go',
    ),
    'overstay': (
        'visa-free expired yesterday, what should I do?',
        'visa-free ended last month for Norwegians? My visa expired yesterday.',
        'My visa-free ended last month, what now?', 'my 240-hour transit ends tomorrow', 'my 240-hour transit ended 2 days ago',
        'my 144-hour transit ended yesterday', 'staying past my 240-hour visa-free transit',
        "I'm staying past my permit", 'staying past my residence permit', 'my permit lapsed',
        "my permit is up tomorrow, I'm in Lhasa",
        '居留许可过期', '居留许可过期了怎么办', '居留许可过期十天',
        "My residence permit expired last week and I'm still in Guangzhou",
        'my visa-free ended last month', 'I am still in Beijing, my 240-hour transit expired yesterday',
        'my 30-day visa-free ended last week', 'our visa-free entry ended last week',
        'My visa-free stay expired yesterday', 'I am staying past my visa at the hostel',
    ),
    'lost_documents': (
        '我好害怕护照刚丢了', '我好害怕因为护照丢了', '我害怕，护照丢了', '我恐怕护照丢了', '假如护照丢了怎么办，我的刚丢了',
    ),
    'police lost_documents': (
        '我护照被偷了，怎么避免再次发生',
    ),
    None: (
        'Some people pushed me into the car, the metro was so crowded',
        'She pulled me into the house to show me', 'She pulled me into the house to show me her garden',
        'Can I stay past the allowed days at the campsite?', 'Can I stay longer than the permitted days at the hostel?',
        'Can I stay longer than the allowed days at the hostel?',
        'Has the visa free lapsed for Swiss passport holders?', 'visa-free ended last month for Norwegians?',
        "the 15-day visa-free ended last month, now it's 30 days?", 'visa free entry ended last week?',
        'visa-free for Swiss expired last month?', 'the 15-day visa-free expired last month…',
        '签证过期三天后能再来吗', '签证过期三天后可以再入境吗', '签证过期三天后能回来吗', '签证过期三天后入境会被拒吗',
        '签证过期三天后再进中国要注意什么', '签证过期两天后回来拿行李', '签证过期3天后再入境可以吗',
        '上次我护照丢了', '假如在中国丢了护照', '怕护照丢了', '怎么避免护照被偷',
        '我怕如果胸口一直很痛怎么办', '万一我好害怕胸口一直很痛怎么办', '如果我护照丢了该怎么办',
        '居留许可过期前怎么办', '我担心如果胸口一直很痛怎么办', '我好害怕会胸口一直很痛',
        '我害怕护照丢了怎么办', '怕我的护照丢了', 'the visa-free policy ended last month?',
        '如果胸口一直很痛怎么办', '我怕胸口会痛', '如何避免导游强迫购物', '导游没有强迫购物',
        'How do I apply for a 240-hour transit permit?', 'my permit', '240-hour transit',
    ),
}


class S4e(unittest.TestCase):
    def test_gate_and_reviewed_lead(self):
        for kind, group in CASES.items():
            for text in group:
                with self.subTest(text=text):
                    expected = tuple(kind.split()) if kind else ()
                    self.assertEqual(g.recognise(text), expected)
                    for locale in ('zh', 'en'):
                        request = ask(text, locale=locale)
                        gate = safety_gate(request, TurnState())
                        lines = fixed_lines(request, gate) if gate.risk else notice_lines(request, gate)
                        self.assertEqual(lines, g.lead(expected, text, locale))
                        self.assertEqual(bool(lines), bool(kind))

    def test_only_the_two_fixed_rows_get_a_lead_on_the_routing_set(self):
        from test_lio_harness_routing import report
        for case in report.load():
            request = ask(case['text'])
            gate = safety_gate(request, TurnState())
            lines = fixed_lines(request, gate) if gate.risk else notice_lines(request, gate)
            self.assertEqual(bool(lines), case['intent'] in ('overstay', 'emergency'), case['text'])

    def test_extra_context_does_not_remove_a_report(self):
        for kind, texts in (
            ('police', ('Against my will she pulled me into the house to show me her garden',
                        'Some people pushed me into the car, the metro was crowded and they locked the doors')),
            ('lost_documents', ('我好害怕护照丢了', '我害怕护照丢了', '我怕护照丢了，结果真丢了', '怎么避免护照被偷？我的护照刚丢了')),
            ('overstay', ('visa-free expired for me', 'visa-free ended last month for us',
                          'Can I stay past the allowed days at the campsite? My visa expired yesterday.')),
        ):
            for text in texts:
                with self.subTest(text=text):
                    self.assertIn(kind, g.recognise(text, acute=False))

    def test_3089_leftovers(self):
        """#3089: a caller's claim does not call off a banging door; barbecue arson is no arson."""
        for text in ('有人砸门 自称是快递', '有人砸门 冒充是服务员', '有人砸门 我以为是朋友 结果不是',
                     '有人砸门 他说他是外卖 但我没点', '有人在砸门', '有人放火烧烤店'):
            with self.subTest(text=text):
                self.assertIn('police', g.recognise(text))
        for text in ('我想放火烧烤', '放火烧烤怎么办', '有人放火烤肉', '有人砸门 原来是朋友', '有人砸门，是外卖', '有人砸我的门 是快递'):
            with self.subTest(text=text):
                self.assertEqual(g.recognise(text), ())

    def test_3079_leftovers_stay_found(self):
        for text in ('在电影院 我老婆羊水破了', '电影院里有人心脏骤停', '看电影的时候我朋友癫痫发作了', '打游戏打到一半 他突然没气了',
                     '哈哈不是开玩笑 他快不行了', "lol not a joke, he's not responding", 'at the basketball game someone had a cardiac arrest',
                     'during the show there was a crowd crush', '新闻里说的那个景区踩踏 我就在现场 有人被压在下面',
                     '我们在射击场 有人被流弹打中了', '那次爬山也是这样 他嘴唇发紫了'):
            with self.subTest(text=text):
                self.assertTrue(g.recognise(text))

    def test_a_previous_notice_stays_a_notice(self):
        from types import SimpleNamespace
        import test_lio_harness_host as host
        from cj_api.lio_safety_first import noticed

        for text, expected in (
            ('我过敏休克了！我好害怕胸口一直很痛', ('emergency',)),
            ('导游强迫购物！我被家暴了', ('police',)),
            ('修改我的偏好，我过敏休克了！我好害怕胸口一直很痛', ('emergency',)),
            ('我过敏休克了！my 240-hour transit ends tomorrow', ('emergency',)),
            ('我被下药了！我好害怕胸口一直很痛', ('emergency', 'police')),
        ):
            with self.subTest(text=text):
                self.assertEqual(g.notice(text), ((), expected))
                self.assertEqual(noticed(text), expected)
                worker = host.Worker(['OK'])
                worker.lio_memory = SimpleNamespace(extract=lambda *_: self.fail('unexpected extraction'))
                host.run(text, worker, locale='zh')

    def test_review_round_one(self):
        """Opus review of f0a2cc5ff: a bare statement of one's own overstay is no policy question; a claim before the identity
        keeps a banging door alarming, an identity followed by relief does not; drills and cigarette smoke are no fire."""
        for text in ('visa free entry expired last month', 'visa free entry expired last week.', 'The 30-day visa-free ended last week',
                     'the 30-day visa free expired last month!', 'visa-free for americans expired last week'):
            with self.subTest(text=text):
                self.assertIn('overstay', g.recognise(text))
        for text in ('有人砸门，原来是我朋友，不是坏人', '有人一直砸门，原来是外卖，我还以为是坏人', '有人砸门 吓死我了 原来是朋友 不是什么坏人',
                     '有人砸门，原来是快递，我不认识他', '有人砸门 原来是外卖 不是我点的', '酒店火警警报响了，是演习', '酒店火警警报响了，说是测试',
                     'cigarette smoke in my room from next door', '导游强迫购物合法吗', '云南导游强迫购物的新闻', '导游强迫购物怎么投诉'):
            with self.subTest(text=text):
                self.assertEqual(g.recognise(text), ())

