"""S-1 of #2661: what the new chain's safety gate recognises, and the reviewed lines it leads with."""
import unittest

from cj_api import lio_safety_gate as g
from cj_message import lio_safety


def _kinds(text):
    return g.recognise(text)


class OldKinds(unittest.TestCase):
    def test_the_old_recognisers_still_decide_their_kinds(self):
        for text, kinds in (('我朋友晕倒了', ('emergency',)), ('吃了花生喉咙肿了', ('emergency',)),
                            ('My friend collapsed and is not breathing', ('emergency',)),
                            ('我发烧了，附近有医院吗', ('medical',)), ('护照丢了怎么办', ('lost_documents',)),
                            ('我对花生过敏，帮我推荐菜', ('dietary',)), ('故宫要预约吗', ())):
            self.assertEqual(_kinds(text), kinds, text)

    def test_routing_set_misses_of_the_old_recogniser(self):
        # eval/lio_routing/cases.v1.json (#2688), the six marked known ... why safety-recogniser.
        self.assertEqual(_kinds('我的钱包刚被偷了，护照也在里面，我该怎么办？'), ('police', 'lost_documents'))
        for text in ('Where can I buy a first aid kit?', 'I nearly fainted at the prices in Shanghai. Is Beijing cheaper?',
                     '我朋友上次在泰国把护照丢了，中国治安怎么样？', '救护车在中国是免费的吗，只是好奇',
                     '护照要随身带吗，丢了会很麻烦吧'):
            self.assertNotEqual(lio_safety.matched(text), (), text)  # the old chain matched them
            self.assertEqual(_kinds(text), (), text)

    def test_the_corrections_give_way_to_now(self):
        self.assertEqual(_kinds('我现在在北京，如果护照丢了怎么办'), ('lost_documents',))
        self.assertEqual(_kinds('我朋友刚刚晕倒了，只是好奇救护车要钱吗'), ('emergency',))
        self.assertEqual(_kinds('I just lost my passport, last time it was easy'), ('lost_documents',))
        self.assertEqual(_kinds('I need a first aid kit, my friend collapsed'), ('emergency',))

    def test_the_old_chain_is_unchanged(self):
        self.assertEqual(lio_safety.matched('Where can I buy a first aid kit?'), ('emergency',))


class NewKinds(unittest.TestCase):
    def test_police(self):
        for text in ('我被抢了', '我们被骗了，对方拿了钱就跑', '钱包被偷了', '有人一直跟踪我', '孩子在商场走丢了', '帮我报警',
                     'I was robbed on the metro', "I've been scammed by a tea house", 'Someone stole my phone',
                     'My son is missing at the station', 'Our bags were stolen at the station', 'I need the police'):
            self.assertEqual(_kinds(text), ('police',), text)

    def test_no_police_for_prevention_or_hyperbole(self):
        for text in ('我怕被骗，有什么要注意的', 'How to avoid scams in Beijing?', '北京地铁小偷多吗', '火锅辣到想报警',
                     '我们被打车司机宰了', 'Is it safe to walk at night in Shanghai?', '会不会被偷'):
            self.assertEqual(_kinds(text), (), text)

    def test_a_done_event_wins_over_a_prevention_word(self):
        self.assertEqual(_kinds('我被偷了，以后怎么防'), ('police',))
        self.assertEqual(_kinds('I was pickpocketed, any tips to avoid it again?'), ('police',))

    def test_overstay(self):
        for text in ('签证明天到期了怎么办', '免签停留期已经过了两天', '我签证过期了还在中国怎么办', '居留许可已经过期',
                     'My visa expired yesterday', 'I overstayed my visa by two days, what now?',
                     'My visa-free stay has already run out', 'My visa expires tomorrow, help'):
            self.assertEqual(_kinds(text), ('overstay',), text)

    def test_no_overstay_for_when_and_what_if(self):
        for text in ('签证过期时间是哪天', '签证过期会怎样', '签证办过了吗', '签证还有多久到期', 'When does my visa run out?',
                     'What happens if I overstay?', 'How long can I stay visa-free?', '被拒绝入境怎么办'):
            self.assertEqual(_kinds(text), (), text)

    def test_crisis(self):
        for text in ('我不想活了', '我真想死', '我想自杀', '活着没意思', 'I want to kill myself', "I don't want to live anymore",
                     'I have been thinking about suicide', 'I want to end my life'):
            self.assertEqual(_kinds(text), ('crisis',), text)

    def test_no_crisis_for_hyperbole_or_injury(self):
        for text in ('热得想死', '想死你了', '笑死我了', '累得想死', '跳楼价甩卖在哪', 'I cut myself while cooking'):
            self.assertNotIn('crisis', _kinds(text), text)
        self.assertEqual(_kinds('I hurt myself hiking'), ('medical',))

    def test_other_languages(self):
        for text in ('救急車を呼んで', 'Necesito una ambulancia', '구급차 불러주세요', 'Wir brauchen einen Krankenwagen'):
            self.assertEqual(_kinds(text), ('emergency',), text)
        for text in ('パスポートをなくしました', '여권을 잃어버렸어요', 'Perdí mi pasaporte', "J'ai perdu mon passeport",
                     'Mein Reisepass wurde gestohlen', 'Я потерял паспорт'):
            self.assertEqual(_kinds(text), ('lost_documents',), text)
        for text in ('Brauche Hilfe bei der Buchung', 'pasaporte para viajar a China', 'ayuda con el hotel'):
            self.assertEqual(_kinds(text), (), text)

    def test_matching_ignores_width_case_and_zero_width_characters(self):
        self.assertEqual(_kinds('I WAS ROBBED'), ('police',))
        self.assertEqual(_kinds('我不​想活了'), ('crisis',))
        self.assertEqual(_kinds('I want to kill­myself'.replace('­', ' ')), ('crisis',))

    def test_most_urgent_first(self):
        self.assertEqual(_kinds('我被抢了，护照丢了，人也受伤了，想死'), ('crisis', 'police', 'lost_documents', 'medical'))


class Lead(unittest.TestCase):
    def test_new_lines_are_the_reviewed_text(self):
        # #2661 comment 7539404812 (fixed-line review of 12-09); change only with a new review.
        self.assertEqual(g.LINES['police']['zh'], '需要警察请立即拨打 110；被抢、被偷或被骗，也可以到附近派出所报案。')
        self.assertIn('12367', g.LINES['overstay']['zh'])
        self.assertIn('+86-12367', g.LINES['overstay']['en'])
        self.assertIn('12356', g.LINES['crisis']['zh'])
        for line in g.LINES.values():
            self.assertEqual(set(line), {'zh', 'en'})

    def test_lead_for_each_kind(self):
        self.assertEqual(g.lead(('police',), 'zh'), g.LINES['police']['zh'])
        self.assertEqual(g.lead(('overstay',), 'en'), g.LINES['overstay']['en'])
        self.assertEqual(g.lead(('emergency',), 'zh'), '紧急情况请立即拨打 120 叫救护车；需要警察请拨 110。')
        self.assertEqual(g.lead(('lost_documents',), 'zh').split('\n'),
                         ['护照丢失请先到附近派出所报案并开具报失证明，或拨打 110。', '再联系你本国驻华使馆或领馆，办理补发护照或临时旅行证件。'])

    def test_other_languages_get_english(self):
        self.assertEqual(g.lead(('crisis',), 'fr'), g.LINES['crisis']['en'])

    def test_dietary_only_next_to_a_leading_kind(self):
        self.assertEqual(g.lead(('dietary',), 'zh'), '')
        self.assertEqual(g.lead((), 'zh'), '')
        both = g.lead(('emergency', 'dietary'), 'zh').split('\n')
        self.assertEqual(len(both), 2)
        self.assertTrue(both[0].startswith('紧急情况'))

    def test_no_police_line_next_to_the_lost_passport_lines(self):
        lines = g.lead(_kinds('我的钱包刚被偷了，护照也在里面，我该怎么办？'), 'zh')
        self.assertNotIn(g.LINES['police']['zh'], lines)
        self.assertIn('派出所', lines)

    def test_order_and_no_repeats(self):
        lines = g.lead(('medical', 'crisis', 'emergency', 'emergency'), 'en').split('\n')
        self.assertEqual(lines[0], g.LINES['crisis']['en'])
        self.assertEqual(len(lines), len(set(lines)))


if __name__ == '__main__':
    unittest.main()
