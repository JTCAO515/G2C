"""F1 (#2374): behind CJ_LIO_PRACTICAL_STANDALONE a stand-alone travel or payment question is answered from itself
alone; off (the default), the ordinary answer's context is exactly as before.

The traveler wording below is constructed by C2 after the 12-02 seat report (no screenshot or original text exists)."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_api.lio_practical_question import practical_question, practical_standalone, practical_standalone_enabled

PRACTICAL = (
    # both ends named: the only shape this first version lets stand alone
    '从人民广场怎么去外滩？',
    '人民广场到外滩怎么去',
    '浦东机场到人民广场坐地铁要多久？',
    '虹桥火车站到外滩坐几号线',
    '成都东站到春熙路坐地铁要多久',
    '怎么从首都机场去天安门',
    '从上海到杭州怎么去',
    "How do I get from Pudong Airport to People's Square by metro?",
    "How do I get to the Bund from People's Square?",
    'How do I get from Shanghai to Hangzhou by train?',
)
KEEPS_CONTEXT = (
    # one end only, a payment or taxi question: kept in the narrow first version (review of #2375)
    '去迪士尼坐几号线',
    '外国人怎么用支付宝付款？',
    '上海打车用滴滴还是高德？',
    'Can I pay with Visa on the metro?',
    'Is Didi available in English?',
    '怎么去故宫',
    '去上海博物馆坐几号线',
    # Opus review of #2375: pointing words a list never ends with, city-level generics, capitals that are not names
    '去该餐厅怎么走',
    '去另一家店怎么走',
    '最后一站怎么去',
    '景点之间怎么坐地铁',
    '去上述地点怎么打车',
    '从浦东机场怎么去会场',
    '怎么去火车站',
    '怎么去市中心',
    '从火车站到外滩怎么去',
    '从广场到外滩怎么去',
    '从该站到外滩怎么去',
    '从那个广场到外滩怎么去',
    '从酒店到外滩怎么去',
    'How do I get to the Airbnb by taxi?',
    'Can I take a taxi to the Italian place?',
    'How do I get to the venue from Pudong Airport?',
    'How do I get to the latter from Pudong?',
    'How to get to the remaining sights from Xintiandi?',
    'How do I get from the Airport to the Bund?',
    'How do I get to the Italian Place from Pudong Airport?',
    "How do I get to the Thursday Market from People's Square?",
    'How do I get from the Hotel to the Bund?',
    'How do I get to Day Two Museum from Pudong Airport?',
    '"How do I get to the venue by taxi?',
    # second Opus review of #2375: a place suffix says "a place", not which one
    '从第二站到外滩怎么去',
    '从上一站到外滩怎么去',
    '从终点站到外滩要多久',
    '从本站到外滩怎么走',
    '从附近地铁站到外滩怎么走',
    '从东门到西门怎么走',
    '从北站到南站坐几号线',
    '从当地机场到外滩坐地铁要多久',
    '从隔壁街到外滩怎么走',
    'How do I get from the Nearest Station to the Bund?',
    'How do I get from Main Gate to South Gate by taxi?',
    'How do I get from the Local Airport to the Bund?',
    'How do I get to the Bund from the Back Gate?',
    # names or leans on the plan
    '第二天从酒店怎么去外滩？',
    '行程里的景点之间怎么坐地铁？',
    '那里怎么去？',
    '你推荐的那家店怎么打车过去',
    '从我的酒店去机场要多久',
    '上海三天怎么坐地铁最方便',
    'How do I get there by metro?',
    'On day 2 how do I get to the Bund?',
    'Is there a metro near the hotel you suggested?',
    'Plan my metro route for the 3-day trip',
    # review of #2375: earlier places named only by 这/那, an ordinal, "the <noun>", or the hotel
    'How do I get to the second place?',
    'How do I get to the first one?',
    'How do I get to the other one by subway?',
    'Is it far to the second stop by bus?',
    'how do I get to Tianzifang from the hotel',
    '去那家馆子怎么走',
    '到第二个地方怎么坐地铁',
    '从酒店打车去那家店要多久',
    '那家餐厅能用支付宝吗',
    '从人民广场坐地铁去外滩，按这个顺序',
    '去外滩怎么坐地铁，顺便把酒店也订了',
    'How do I get to the restaurant by metro?',
    'Can I pay with Alipay there?',
    '下一个景点怎么去',
    # second review of #2375: a generic place with no name, "my place", going back
    '怎么去餐厅',
    '去博物馆怎么走',
    '从景点怎么去外滩',
    '去博物馆坐几号线',
    '打车去博物馆',
    '怎么去商场',
    '怎么去酒吧',
    '怎么回去',
    '坐地铁回酒店',
    'How do I get to the Bund from my place?',
    'How do I go back by metro?',
    'How do I get to the hospital?',
    'How do I get to a museum by subway?',
    # third review of #2375: a pronoun, or a place the traveler booked or chose earlier
    '它怎么去',
    '怎么去我们刚订的餐馆',
    '去我们约好的地方怎么打车',
    '到我朋友家怎么走',
    'How do I get to the restaurant we booked?',
    'How do I get to the museum I picked by metro?',
    '怎么去吃饭的地方',
    'How do I get to dinner by taxi?',
    # fourth review of #2375: a place pinned down by a clause instead of a name
    'How do I get to what you showed me?',
    '怎么去我们说好的地点',
    'How do I get to where we are meeting?',
    '怎么去我想去的餐厅',
    '我们要去的怎么走',
    '怎么去朋友推荐的店',
    'How do I get to the café we talked about?',
    'How do I get to the zoo?',                       # no name at all
    '怎么坐车去市中心的老街',
    # a planning request, even with a transit word
    '帮我规划一下坐地铁的上海一日游',
    'Plan a trip with the metro',
    # not about getting somewhere or paying, even with a transit or payment word in it (review of #2375)
    '外滩晚上几点亮灯？',
    'What should I eat in Shanghai?',
    'Payment of tuition fees in China',
    'How to pay my phone bill',
    '银行卡怎么办理',
    '扫码点餐是什么',
    'pay attention to what?',
    'Uber stock price',
    'airport lounge reviews',
    '机场附近有什么好吃的',
    '公交卡怎么办',
    'how to transfer money to my bank card',
    '',
    # long messages carry more than one ask
    '从人民广场怎么去外滩？' + '另外想问问附近有什么好吃的，还有晚上几点亮灯，人多不多，要不要提前去占位置，' * 2,
)


class PracticalQuestion(unittest.TestCase):
    def test_short_travel_and_payment_questions_stand_alone(self):
        for text in PRACTICAL:
            with self.subTest(text=text):
                self.assertTrue(practical_question(text))

    def test_anything_that_could_lean_on_earlier_words_keeps_its_context(self):
        for text in KEEPS_CONTEXT:
            with self.subTest(text=text):
                self.assertFalse(practical_question(text))

    def test_switch_is_off_by_default_and_rejects_bad_values(self):
        with patch.dict(os.environ):
            os.environ.pop('CJ_LIO_PRACTICAL_STANDALONE', None)
            self.assertFalse(practical_standalone_enabled())
            self.assertFalse(practical_standalone(PRACTICAL[0]))
        with patch.dict(os.environ, {'CJ_LIO_PRACTICAL_STANDALONE': 'on'}):
            self.assertTrue(practical_standalone(PRACTICAL[0]))
            self.assertFalse(practical_standalone(KEEPS_CONTEXT[0]))
        with patch.dict(os.environ, {'CJ_LIO_PRACTICAL_STANDALONE': '1'}), self.assertRaises(ValueError):
            practical_standalone(PRACTICAL[0])


def ref(mid):
    return dict(conversation_id='c', generation='g', message_id=mid, sequence=int(mid[1:]), input_sha256='0' * 64)


class NationalAnswerContext(unittest.TestCase):
    """The ordinary answer's context after a planned "上海三日" (B2, B3) and a transit question (B4)."""

    def planner(self):
        from cj_api.local_lio_national import NationalLioPlanning
        planner = NationalLioPlanning.__new__(NationalLioPlanning)
        planner.database = object()
        planner.calls = []

        def context(binding, current, answer_only=False):
            planner.calls.append(current.text)
            return ('帮我规划上海三日游', '第二天想去迪士尼', current.text), (ref('m1'), ref('m2')), None
        planner.context = context
        return planner

    def answer(self, question, env):
        planner = self.planner()
        binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=3)
        messages = [dict(role='system', content='MEMORY'), dict(role='user', content=question)]
        with patch.dict(os.environ, env):
            os.environ.pop('CJ_LIO_ASSISTANT_CONTEXT', None)
            context, refs = planner.readonly_answer_context(binding, messages)
        return messages, context, refs, planner.calls

    def test_off_the_plan_turns_stay_in_the_context(self):
        for env in ({}, {'CJ_LIO_PRACTICAL_STANDALONE': 'off'}):
            with self.subTest(env=env), patch.dict(os.environ):
                os.environ.pop('CJ_LIO_PRACTICAL_STANDALONE', None)
                messages, context, refs, _ = self.answer('从人民广场怎么去外滩？', env)
                self.assertEqual(context, [messages[0], dict(role='user', content='帮我规划上海三日游'),
                                           dict(role='user', content='第二天想去迪士尼'), messages[1]])
                self.assertEqual(refs, (ref('m1'), ref('m2')))

    def test_on_a_stand_alone_transit_question_gets_only_itself(self):
        messages, context, refs, calls = self.answer('从人民广场怎么去外滩？', {'CJ_LIO_PRACTICAL_STANDALONE': 'on'})
        self.assertEqual(context, messages)   # memory and the question itself, nothing from the plan
        self.assertEqual(refs, ())
        self.assertEqual(calls, [])           # the earlier originals are not even read

    def test_on_a_question_that_leans_on_the_plan_keeps_the_context(self):
        messages, context, refs, _ = self.answer('第二天从酒店怎么去迪士尼？', {'CJ_LIO_PRACTICAL_STANDALONE': 'on'})
        self.assertEqual(context[1:3], [dict(role='user', content='帮我规划上海三日游'),
                                        dict(role='user', content='第二天想去迪士尼')])
        self.assertEqual(refs, (ref('m1'), ref('m2')))


if __name__ == '__main__':
    unittest.main()
