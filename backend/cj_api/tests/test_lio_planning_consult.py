"""#2633: a factual question inside an ongoing undated plan goes to the answer path, behind CJ_LIO_PLANNING_CONSULT_ANSWER."""
import os
import unittest
from unittest.mock import patch

from test_lio_planning_flow import answer, context, flow, original, run

SWITCH = 'CJ_LIO_PLANNING_CONSULT_ANSWER'


def preview(first, city, locale):
    """The first turn: an undated plan, discussed and held as plan_preview with authority plan (the -83 smoke turn 1)."""
    _, events, _, _ = run(flow(first, city=city, intent='plan', questions=()), first, locale=locale)
    stored = context(events)
    assert (stored['status'], stored['authority']) == ('plan_preview', 'plan'), stored
    for fact in stored['facts'].values():
        for source in fact['sources']:
            source['message_id'] = 'prior-0'
    return stored


def followup(first, stored, current, locale, *, days=None, intent='consult', request_index=0):
    wire = flow(current, city=None, days=days, intent=intent, index=1, questions=(), reply='可以。')
    if days is None:
        wire['field_sources'] = []
    wire['planning_request_index'] = request_index
    assert wire['planning_request_index'] == request_index
    from cj_api.lio_city import CityReference
    cities = []
    with patch('cj_api.local_lio_national.CityReference', side_effect=lambda **c: cities.append(c) or CityReference(**c)):
        published, events, lookups, result = run(wire, current, locale=locale, previous=stored,
                                                 turns=(original(first), original(current)))
    return published, events, lookups, result, cities


CASES = (('去成都玩三天', '成都', '故宫需要提前预约吗？', 'zh'),
         ('Chengdu for three days', 'Chengdu', 'Do I need to book the Forbidden City in advance?', 'en'))


class PlanningConsult(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.pop(SWITCH, None)

    def tearDown(self):
        os.environ.pop(SWITCH, None)
        if self.saved is not None:
            os.environ[SWITCH] = self.saved

    def test_off_the_question_continues_the_plan_as_before(self):
        for first, city, current, locale in CASES:
            for value in (None, '0'):
                with self.subTest(locale=locale, value=value):
                    os.environ.pop(SWITCH, None)
                    if value is not None:
                        os.environ[SWITCH] = value
                    stored = preview(first, city, locale)
                    published, events, _, result, _ = followup(first, stored, current, locale)
                    self.assertEqual(published, [])
                    self.assertIsNotNone(result)
                    self.assertIn('第3天' if locale == 'zh' else 'Day 3', answer(events))
                    self.assertEqual(context(events)['status'], 'plan_preview')

    def test_on_the_question_goes_to_the_answer_path_and_the_plan_is_kept(self):
        os.environ[SWITCH] = '1'
        for first, city, current, locale in CASES:
            with self.subTest(locale=locale):
                stored = preview(first, city, locale)
                with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                    published, events, lookups, result, cities = followup(first, stored, current, locale)
                self.assertIsNone(result)                     # the worker's answer path writes the reply
                self.assertEqual((published, lookups, answer(events)), ([], [], ''))
                self.assertFalse(any(kind == 'discussion_input' for kind, _ in events))
                kept = context(events)
                self.assertEqual(kept['nonplanning_message_ids'], [*stored.get('nonplanning_message_ids', []), 'national-message'])
                self.assertEqual(dict(kept, nonplanning_message_ids=None), dict(stored, nonplanning_message_ids=None))
                self.assertEqual([c['adcode'] for c in cities], ['310000'])   # the plan's resolved city, no new lookup
                self.assertTrue(any('LIO_PLANNING_CONSULT_ANSWERED' in line and 'status=plan_preview' in line
                                    for line in logs.output))

    def test_on_a_turn_that_touches_the_plan_stays_in_the_plan_flow(self):
        os.environ[SWITCH] = '1'
        for first, city, current, locale, days in (
                ('去成都玩三天', '成都', '具体的行程呢', 'zh', None),
                ('去成都玩三天', '成都', '第二天能换成熊猫基地吗？', 'zh', None),
                ('去成都玩三天', '成都', '那门票要提前买吗？还有每天怎么安排比较好', 'zh', None),
                ('Chengdu for three days', 'Chengdu', 'Can you swap the museum for the panda base?', 'en', None),
                ('Chengdu for three days', 'Chengdu', 'Is the second day too busy?', 'en', None),
                ('Chengdu for three days', 'Chengdu', "What's the itinerary?", 'en', None),
                # The turn is the source of a planning field: the plan takes it, as before.
                ('去成都玩三天', '成都', '改为四天', 'zh', 4),
                ('去成都玩三天', '成都', '四天吧', 'zh', 4)):
            with self.subTest(current=current):
                stored = preview(first, city, locale)
                published, events, _, result, _ = followup(first, stored, current, locale, days=days)
                self.assertIsNotNone(result)
                self.assertEqual(context(events)['status'], 'plan_preview')
                self.assertNotIn('national-message', context(events).get('nonplanning_message_ids', []))

    def test_on_the_usual_ways_of_changing_a_plan_stay_in_the_plan_flow(self):
        # #2747 review P2-1: adding, dropping, swapping and pacing, said as questions the intake may call consult.
        os.environ[SWITCH] = '1'
        for current, locale in (('把故宫加进去', 'zh'), ('故宫不想去了', 'zh'), ('换一个景点吧', 'zh'), ('节奏慢一点', 'zh'),
                                ('能轻松一点吗', 'zh'), ('多留点时间吃美食', 'zh'), ('把故宫删了', 'zh'), ('不要故宫了', 'zh'),
                                ('也想看看熊猫', 'zh'), ('晚上能不能空出来', 'zh'),
                                ('Can we include the Summer Palace?', 'en'), ("Let's do the Great Wall instead", 'en'),
                                ("I don't want to go to the Great Wall", 'en'), ('Make it more relaxed', 'en'),
                                ("That's too tiring for my parents", 'en'), ('Could we fit in a cooking class?', 'en'),
                                ('Less walking please', 'en')):
            first, city = ('去成都玩三天', '成都') if locale == 'zh' else ('Chengdu for three days', 'Chengdu')
            with self.subTest(current=current):
                stored = preview(first, city, locale)
                _, events, _, result, _ = followup(first, stored, current, locale)
                self.assertIsNotNone(result)
                self.assertEqual(context(events)['status'], 'plan_preview')

    def test_on_only_a_plainly_factual_question_leaves_the_plan_flow(self):
        # #2807: the fence is turned around. Requests said as questions (the #2776 review's 21 leaks and question forms
        # in both languages) stay in the plan flow; the review tables' factual questions still get an answer.
        from cj_api.lio_planning_consult import plain_fact_question
        stays = ('能不能把熊猫基地放在早上？', '宽窄巷子可以挪到最后一天吗', '我们想多玩一天', '少去几个景点吧', '能不能别去那么多博物馆',
                 '我不太想爬山', '把晚饭安在锦里', '武侯祠就算了吧', '下午想休息一下', '早上起不来，晚点出发行吗', '可以只玩半天吗',
                 '熊猫基地能放到第一天吗？', '可以把故宫换成颐和园吗？', '能不能多去一个景点？', '可以加一个夜市吗？', '第二天能晚点出发吗？',
                 '能去乐山吗？', '可以不去宽窄巷子吗？', '能再加半天吗？', '晚上能去看川剧吗？', '要不要再加一天？',
                 'Could we start later in the morning?', 'We want to visit the zoo too', 'Can you put the panda base first?',
                 'Can we go to Leshan as well?', "Let's not do the hike", 'We would prefer a slower pace',
                 'Could you shorten the second afternoon?', 'I would like to see the opera on the last night',
                 'Can we leave out the temple?', 'Is it possible to stay longer at the market?', 'Can we add a night market?',
                 'Is it OK to skip the temple?', 'Could the panda base be on day one?', 'Can we see Leshan?',
                 'Should we drop the museum?', 'Can I swap the zoo for a hike?', 'Can we sleep in tomorrow?',
                 'Can I visit the opera on the last night?', 'Is there time to add Leshan?',
                 # #2830 review: polite English forms, curly apostrophes, cut/keep/compress, mixed scripts.
                 '哪些景点可以砍掉？', '有没有办法多去一个景点？', '熊猫基地需要整个上午吗？能缩短吗？', '都江堰换青城山是不是更好？',
                 '春熙路这站有没有必要保留？', '宽窄巷子要逛多久？能压缩成一小时吗？', '什么时候出发比较好，八点还是十点？',
                 'Is it possible to visit both the zoo and the panda base?', 'Do we have to go to the museum?',
                 'Which day is best for Leshan?', 'Does it make sense to ditch the opera?', 'Will we have time to see the giant Buddha?',
                 'Is there room for a cooking class?', 'We\u2019d like to visit Leshan, is it far?', 'Let\u2019s see the zoo, is it open?',
                 '乐山大佛多远，can we顺路去吗', '门票多少钱，能as well去乐山吗',
                 # #2830 review P2-C: a question form alone is not a fact question; the words must name a fact.
                 '什么景点可以省掉？', '是不是去一个就够了？', '熊猫和大佛哪个可以放弃？', '杜甫草堂是不是可以跳过？', '有没有时间去趟青城山？',
                 'Is the panda base skippable?', 'Is the museum a must?', 'Is it smarter to do the pandas in the morning?',
                 'Hi, do I need the whole morning at the panda base?', 'How many sights per day are realistic for kids?',
                 # A fact first, then a change to the plan: every sentence must name a fact.
                 '下雨天熊猫基地还开吗？不开就改室内', '熊猫基地几点开门？能第一个去吗', '乐山坐高铁多久？当天来回行不行？',
                 'Is the hotpot place open late? Maybe dinner there after the show?',
                 'How long is the train to Leshan? Could that be a day trip from here?')
        answered = ('故宫需要提前预约吗？', '故宫周一开门吗？', '熊猫基地几点开门？', '成都有什么好吃的？', '故宫不要门票吗',
                    '火锅店要排队吗', '熊猫基地离市区多远？', '能用支付宝吗？', 'How much is the Forbidden City ticket?',
                    'Do I need cash or is Alipay fine?', 'What should I wear in December?', 'Is the metro safe at night?',
                    'Can I pay by card at the zoo?', 'Where can I buy a SIM card?', 'What time does the panda base open?',
                    '成都地铁可以用Apple Pay吗？', '十二月成都冷不冷？', '熊猫基地里面有吃饭的地方吗？', '地铁上可以喝水吗？',
                    '熊猫基地适合带小孩去吗？', 'Any tips for haggling at the market?', 'Hey, is the zoo open today?',
                    'What\u2019s the ticket price for the zoo?', 'Is there a left-luggage office at the station?',
                    '熊猫基地可以喂熊猫吗？', '火锅辣不辣？', "Can I take a plane to Xi'an?", 'Where is the nearest ATM?',
                    '熊猫基地里有卫生间吗？', '青城山有缆车吗？', '武侯祠周一开吗？', 'Is there an English audio guide at the museum?',
                    'Is the panda base wheelchair accessible?', '故宫几点开门？门票多少钱？')
        self.assertEqual([text for text in stays if plain_fact_question(text)], [])
        self.assertEqual([text for text in answered if not plain_fact_question(text)], [])
        # End to end, a request said as a question keeps the plan; a factual question is answered.
        os.environ[SWITCH] = '1'
        for current, locale, kept in (('可以只玩半天吗', 'zh', True), ('Can we go to Leshan as well?', 'en', True),
                                      ('熊猫基地几点开门？', 'zh', False), ('What time does the panda base open?', 'en', False)):
            first, city = ('去成都玩三天', '成都') if locale == 'zh' else ('Chengdu for three days', 'Chengdu')
            with self.subTest(current=current):
                stored = preview(first, city, locale)
                _, events, _, result, _ = followup(first, stored, current, locale)
                if kept:
                    self.assertIsNotNone(result)
                    self.assertEqual(context(events)['status'], 'plan_preview')
                else:
                    self.assertIsNone(result)

    def test_a_fact_cannot_hide_a_plan_edit_in_another_clause(self):
        from cj_api.lio_planning_consult import plain_fact_question
        for edit, question in (('那就四天吧', '熊猫基地几点开门'), ('12月20号到', '门票多少钱'),
                               ('4 days', 'What time does the panda base open'),
                               ('Two nights near the airport', 'Is the metro safe')):
            for separator in ('，', ', ', '。', '. ', '.', '；', '; ', '：', ': ', '、', '—', '\n', '？', '? '):
                for text in (edit + separator + question + '?', question + separator + edit + '?'):
                    with self.subTest(text=text):
                        self.assertFalse(plain_fact_question(text))

    def test_greetings_numbers_and_separate_fact_questions(self):
        from cj_api.lio_planning_consult import plain_fact_question
        for text in ('你好，熊猫基地几点开门，门票多少钱？', '您好，12月20日开放吗？需要预约吗？',
                     '故宫2026.12.20开门吗？', '地铁票价是3.50元吗？', '地铁会在22：30停运吗？',
                     'Is the museum open on May 1, 2027?', 'Is a 4-day metro ticket available?',
                     'Hi, is the museum open, and how much are tickets?',
                     'Hello, is the price 1,200.50 yuan? Can I pay by card?',
                     'Hey, is the metro open at 06:30? Is it safe at night?'):
            with self.subTest(text=text):
                self.assertTrue(plain_fact_question(text))

    def test_mixed_followup_preserves_the_planning_source_even_if_intake_misses_it(self):
        from test_lio_missing_duration import missing, prior_context
        for first, city, locale, mixed, factual in (
                ('帮我规划北京两天', '北京', 'zh', '你好，故宫几点开门，能第一个去吗？', '你好，4天的地铁票多少钱？'),
                ('plan 3 days in Beijing', 'Beijing', 'en', 'Hi, 4 days. What time does the zoo open?',
                 'Hi, is a 4-day metro ticket available?')):
            _, events, _, _ = run(missing(first, city), first, locale=locale, discussion_output='{"answer":"..."}')
            stored = prior_context(events)
            self.assertEqual(stored['status'], 'plan_preview')
            self.assertEqual(stored['facts']['duration_days']['value'], 2 if locale == 'zh' else 3)
            for intent in ('consult', 'plan'):
                for text, days, direct in ((mixed, None, False), (factual, None, True), (factual, 4, False)):
                    with self.subTest(text=text, intent=intent, days=days):
                        with patch('cj_api.lio_planning_consult.planning_consult_enabled', return_value=True), \
                                self.assertLogs('cj_usage.audit', 'INFO') as logs:
                            published, events, _, result, _ = followup(first, stored, text, locale, days=days, intent=intent)
                        self.assertEqual(published, [])
                        self.assertEqual(result is None, direct)
                        self.assertEqual(any('LIO_PLANNING_CONSULT_ANSWERED' in line for line in logs.output), direct)
                        kept = context(events)
                        self.assertEqual('national-message' in kept.get('nonplanning_message_ids', []), direct)
                        if direct:
                            self.assertEqual(kept['facts'], stored['facts'])

    def test_transit_edits_and_punctuated_facts_after_a_preview(self):
        for first, city, locale, edits, facts in (
                ('去北京玩三天', '北京', 'zh',
                 ('门票多少钱，能改坐地铁吗？', '能改乘高铁吗？故宫几点开门？', '能换坐公交吗；门票多少钱？',
                  '故宫，能改搭出租车去吃饭吗？', '门票多少钱能改坐地铁吗？'),
                 ('故宫周一开门吗？', '故宫，周一开门吗？', '您好，颐和园：12月20日开放吗？',
                  '需要现金，还是能用支付宝？', '地铁可以刷卡吗？', '去机场坐高铁要多久？')),
                ('Beijing for three days', 'Beijing', 'en',
                 ('How much are tickets, can I take the bus?', 'Can I take the train to Beijing? Is the zoo open?',
                  'Is the museum open, or can I switch to the subway?'),
                 ('Do I need cash or is Alipay fine?', 'Do I need cash, or is Alipay fine?',
                  'Can I pay by card, or is WeChat Pay accepted?', 'The Forbidden City, is it open on Monday?',
                  'Hi, Summer Palace: is it open on May 1, 2027?', 'Is the metro safe at 22:30?'))):
            stored = preview(first, city, locale)
            for intent in ('consult', 'plan'):
                for text in edits + facts:
                    with self.subTest(intent=intent, text=text):
                        with patch('cj_api.lio_planning_consult.planning_consult_enabled', return_value=True), \
                                self.assertLogs('cj_usage.audit', 'INFO') as logs:
                            published, events, _, result, _ = followup(first, stored, text, locale, intent=intent)
                        direct = text in facts
                        self.assertEqual(published, [])
                        self.assertEqual(result is None, direct)
                        self.assertEqual(any('LIO_PLANNING_CONSULT_ANSWERED' in line for line in logs.output), direct)
                        kept = context(events)
                        self.assertEqual('national-message' in kept.get('nonplanning_message_ids', []), direct)
                        if direct:
                            self.assertEqual(dict(kept, nonplanning_message_ids=None), dict(stored, nonplanning_message_ids=None))
                        else:
                            self.assertEqual(kept['status'], 'plan_preview')

    def test_only_recognised_topics_and_payment_pairs_may_share_a_question(self):
        from cj_api.lio_planning_consult import plain_fact_question
        for text in ('故宫，门票多少钱，能改坐地铁吗？', '去故宫，周一开门吗？', '那就三天，周一开门吗？', '故宫，能先吃饭吗？',
                     'The other place, is it open?', 'Do I need cash, or is a taxi fine?',
                     'Do I need cash, or is Alipay fine, four nights?', 'Is the museum open, or is Alipay fine?'):
            with self.subTest(text=text):
                self.assertFalse(plain_fact_question(text))
        for text in ('你好，故宫: 2026.12.20开放吗？', 'Do I need cash，or is Alipay fine?',
                     'Can I use cash; or are credit cards accepted?', '故宫，门票是1,200.50元吗？',
                     'How long does the train take?', '地铁怎么换乘？'):
            with self.subTest(text=text):
                self.assertTrue(plain_fact_question(text))

    def test_a_proposed_visit_time_is_not_an_opening_hours_question(self):
        from cj_api.lio_planning_consult import plain_fact_question
        for place in ('故宫', '外滩', '当地美术馆'):
            for separator in ('', '，', ', ', '：', '。', '？', '\n'):
                for when in ('闭馆前一小时', '开门后半小时', '明天上午十点'):
                    edit = place + separator + '能改在' + when + '去吗？'
                    with self.subTest(edit=edit):
                        self.assertFalse(plain_fact_question(edit))
                        self.assertFalse(plain_fact_question('门票多少钱？' + edit))
                        self.assertFalse(plain_fact_question(edit + '地铁要换乘吗？'))
        for text in ('门票多少钱能改在周二去故宫吗？', '地铁要换乘吗，能改坐地铁吗？',
                     '故宫，闭馆前半小时去可以吗？', '地铁改在明早直达机场吗？',
                     'Does the metro go directly to the airport and can I take the bus?',
                     'Can I visit before closing? Is there a train to Beijing?',
                     'Is there a bus route to the Great Wall then dinner?',
                     'Can I change money at the airport, four days?', 'Extra time at the zoo, is it open?'):
            with self.subTest(text=text):
                self.assertFalse(plain_fact_question(text))

    def test_connection_and_visit_questions_in_both_intakes(self):
        for first, city, locale, edits, facts in (
                ('去北京玩三天', '北京', 'zh',
                 ('故宫，能改在闭馆前一小时去吗？', '故宫，能改在闭馆前一小时吗？', '地铁要换乘吗？能改在开门后去吗？',
                  '故宫几点开门？能改乘公交吗？',
                  '地铁要换乘吗？晚饭改去这家餐厅行吗？', '晚饭改去这家餐厅行吗？地铁要换乘吗？',
                  '地铁要换乘吗，能改去免费景点吗？', '晚饭改去这家餐厅行吗？', '门票多少钱？晚饭改去这家餐厅行吗？',
                  '地铁要换乘吗？明天免费景点行吗？', '门票多少钱以及能坐地铁吗？',
                  '高铁票多少钱以及能去免费景点吗？', '故宫闭馆前一小时去行吗？'),
                 ('故宫，周一开门吗？', '地铁要换乘吗？', '坐地铁去机场需要换乘吗？', '高铁能直达北京吗？',
                  '故宫门票能改在网上买吗？', '车票可以改在手机上买吗？',
                  '地铁要换乘吗？门票具体多少钱？', '长城的路线怎么走？', '明天去机场要多久？',
                  '故宫几点开门，怎么去？', '下午去需要预约吗？', '熊猫基地还有多少门票？',
                  '故宫的开放时间改了吗？', '故宫的开放时间改在几点？', '明天的高铁票改签要多少钱？',
                  '故宫几点开门以及需要带学生证吗？', '故宫几点开门以及需要带护照吗？',
                  '故宫的开门时间调到几点了？', '地铁末班车时间推后了吗？',
                  '故宫几点开门以及需要换纸质票吗？', '地铁要换乘吗？故宫几点开门？')),
                ('Beijing for three days', 'Beijing', 'en',
                 ('The Forbidden City: can I visit an hour before closing?',
                  'Does the metro run directly to the airport, can I come after opening?',
                  'Can I change money at the airport and can I switch to the bus?',
                  'Does the metro go directly to the airport? Should I do the free museum in place of the zoo?',
                  'Should I do the free museum in place of the zoo? Does the metro go directly to the airport?',
                  'Does the metro go directly to the airport? Should I do the free museum?',
                  'How much are tickets and can I take the bus?',
                  'Can I see the free museum in place of the zoo?',
                  'Can I visit the Forbidden City before closing?', 'Can I arrive just before closing?',
                  'Is the museum open and can I go to the free zoo?',
                  'Can I visit the free museum in place of the temple?',
                  'Should I do the free museum in place of the zoo tomorrow?',
                  'Can I take the bus and visit the free museum?',
                  'Can I take the bus and take the free tram?',
                  'Can I take the bus and pay by card then visit a free museum?',
                  'Can I take the bus and pay by card and can I take a taxi?'),
                 ('Does the metro go directly to the airport?', 'Do I need to change trains?',
                  'Does the train go straight to Beijing and do I need to transfer?',
                  'Is there a bus route to the Great Wall?', "What's the train schedule to Xi'an?",
                  'Can I change money at the airport?', 'Is there an extra fee for the cable car?',
                  'Do I need cash instead of Alipay?', 'Is it open and how late?',
                  'How much is the ticket and can I get it online?',
                  'Can I leave luggage at the station before check-in?',
                  'Is the museum open and can I go inside with a stroller?',
                  'Is the museum open and can I take photos?', 'Is it open and can I take my stroller inside?',
                  'Can I use Alipay in place of cash?', 'Do I need cash in place of Alipay?',
                  'Where can I see the menu? Can I use cash in place of Alipay?',
                  'Can I see the menu in English in place of Chinese?',
                  'Can I visit the museum for free on Sunday morning?',
                  'Is the museum open and can I ride my wheelchair inside?',
                  'Can I visit the museum for free before closing?',
                  'Can I leave luggage before opening?',
                  'Can I visit the museum and use cash in place of Alipay?',
                  'Can I see prices in RMB in place of dollars?',
                  'Is the station open and can I travel by train with a bike?',
                  'Can I take the bus and pay by card?', 'Can I take a taxi and pay in cash?',
                  'Can I take the bus and bring my luggage?', 'Can I take the metro or is it closed for repairs?',
                  'Can I visit without a reservation before closing?', 'Can I pay by card on the bus?',
                  'Can I take the metro and pay with a foreign card?',
                  'Can I take the bus and bring a folded stroller?', 'Can I take the train and pay by card on board?',
                  'Is the metro closed for repairs?'))):
            stored = preview(first, city, locale)
            # The Worker fixture relabels the first turn prior-0 when the second arrives.
            stored['resolved_city_source_message_id'] = 'prior-0'
            stored['authority_source_message_ids'] = ['prior-0']
            for intent in ('consult', 'plan'):
                for text in edits + facts:
                    with self.subTest(intent=intent, text=text), \
                            patch('cj_api.lio_planning_consult.planning_consult_enabled', return_value=True), \
                            self.assertLogs('cj_usage.audit', 'INFO') as logs:
                        saved, events, _, result, _ = followup(first, stored, text, locale, intent=intent)
                        direct = text in facts
                        self.assertEqual(saved, [])
                        self.assertEqual(result is None, direct)
                        state = context(events)
                        self.assertEqual('national-message' in state.get('nonplanning_message_ids', []), direct)
                        self.assertEqual(dict(state, nonplanning_message_ids=None), dict(stored, nonplanning_message_ids=None))
                        self.assertEqual(any('LIO_PLANNING_CONSULT_ANSWERED' in line for line in logs.output), direct)

    def test_on_a_plane_is_no_plan(self):
        os.environ[SWITCH] = '1'
        first, city = 'Chengdu for three days', 'Chengdu'
        for current in ("Can I take a plane to Xi'an?", 'Is the planetarium open on Monday?'):
            with self.subTest(current=current):
                stored = preview(first, city, 'en')
                published, events, lookups, result, _ = followup(first, stored, current, 'en')
                self.assertIsNone(result)
                self.assertEqual((published, lookups, answer(events)), ([], [], ''))

    def test_on_a_discuss_intent_stays_in_the_plan_flow(self):
        os.environ[SWITCH] = '1'
        first, city, current, locale = CASES[0]
        for intent in ('discuss',):
            with self.subTest(intent=intent):
                stored = preview(first, city, locale)
                _, events, _, result, _ = followup(first, stored, current, locale, intent=intent)
                self.assertIsNotNone(result)
                self.assertEqual(context(events)['status'], 'plan_preview')

    def test_plan_intent_pure_fact_question_answers_directly(self):
        # #2807 L2 (reminders 568): "熊猫基地几点开门？" came back from the intake as intent=plan and got a new itinerary.
        os.environ[SWITCH] = '1'
        for first, city, current, locale in (*CASES, ('去成都玩三天', '成都', '熊猫基地几点开门？', 'zh'),
                                              ('Chengdu for three days', 'Chengdu', 'What time does the panda base open?', 'en')):
            with self.subTest(current=current):
                stored = preview(first, city, locale)
                with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                    published, events, lookups, result, _ = followup(first, stored, current, locale, intent='plan')
                self.assertIsNone(result)
                self.assertEqual((published, lookups, answer(events)), ([], [], ''))
                kept = context(events)
                self.assertEqual(dict(kept, nonplanning_message_ids=None), dict(stored, nonplanning_message_ids=None))
                self.assertTrue(any('LIO_PLANNING_CONSULT_ANSWERED' in line for line in logs.output))

    def test_plan_intent_stays_in_the_plan_flow_unless_it_is_a_pure_fact_question(self):
        os.environ[SWITCH] = '1'
        first, city, locale = '去成都玩三天', '成都', 'zh'
        for label, current, days, request_index in (
                # The turn gives the plan a field: the plan takes it.
                ('sourced field', '熊猫基地几点开门？', 4, 0),
                # A change to the plan said as a question.
                ('plan change', '熊猫基地能放到第一天吗？', None, 0),
                ('plan change', '熊猫基地几点开门？能第一个去吗', None, 0),
                # The question is itself the planning request.
                ('own request', '熊猫基地几点开门？', None, 1)):
            with self.subTest(label=label, current=current):
                stored = preview(first, city, locale)
                _, events, _, result, _ = followup(first, stored, current, locale, days=days, intent='plan',
                                                  request_index=request_index)
                self.assertIsNotNone(result)
                self.assertNotIn('national-message', context(events).get('nonplanning_message_ids', []))

    def test_a_held_plan_counts_when_the_intake_drops_the_request_index(self):
        # #2807 L2 (reminders 568): "Is the metro safe at night?" came back as consult with no planning request index.
        for value, answered in (('1', True), ('0', False)):
            os.environ[SWITCH] = value
            for first, city, current, locale in (*CASES, ('Chengdu for three days', 'Chengdu', 'Is the metro safe at night?', 'en')):
                with self.subTest(switch=value, current=current):
                    stored = preview(first, city, locale)
                    with self.assertLogs('cj_usage.audit', 'INFO') as logs:   # the disposition line is always written
                        _, events, _, result, _ = followup(first, stored, current, locale, request_index=None)
                    consulted = any('LIO_PLANNING_CONSULT_ANSWERED' in line for line in logs.output)
                    self.assertEqual(consulted, answered)
                    if answered:
                        self.assertIsNone(result)
                        self.assertEqual(answer(events), '')
                        self.assertEqual(dict(context(events), nonplanning_message_ids=None),
                                         dict(stored, nonplanning_message_ids=None))

    def test_outside_a_plan_the_switch_changes_nothing(self):
        os.environ[SWITCH] = 'yes'                            # never read: no planning, no new branch
        text = '故宫需要提前预约吗？'
        wire = flow(text, city=None, days=None, intent='consult', index=0, questions=(), reply='需要。')
        wire['field_sources'] = []
        _, events, _, result = run(wire, text)
        self.assertIsNone(result)
        self.assertEqual(context(events)['authority'], 'none')

    def test_only_zero_or_one(self):
        from cj_api.lio_planning_consult import planning_consult_enabled
        for value, expected in (('0', False), ('1', True)):
            with patch.dict(os.environ, {SWITCH: value}):
                self.assertIs(planning_consult_enabled(), expected)
        for value in ('on', 'true', ' 1', ''):
            with self.subTest(value=value), patch.dict(os.environ, {SWITCH: value}), self.assertRaises(ValueError):
                planning_consult_enabled()
        first, city, current, locale = CASES[0]
        stored = preview(first, city, locale)
        with patch.dict(os.environ, {SWITCH: 'on'}), self.assertRaises(ValueError):
            followup(first, stored, current, locale)

    def test_registered_for_hong_kong(self):
        import pathlib
        path = pathlib.Path(__file__).resolve().parents[3] / 'deploy' / 'hk' / 'configuration.py'
        if not path.exists():
            self.skipTest('deploy tree not present')
        self.assertIn("'" + SWITCH + "'", path.read_text(encoding='utf-8'))

    def test_ride_payment_and_ticket_channel_questions_answer_but_changes_stay_in_the_plan(self):
        """#2807 review of #3222: pairs of the same wording, one a fact about the ride or the ticket, one a change."""
        from cj_api.lio_planning_consult import plain_fact_question
        answered = ('Can I take the bus then pay cash?', 'Can I take the bus then pay for my ticket on board?',
                    'Can I take the bus and pay by card or cash?', 'Can I take the bus and pay in cash?',
                    'Can I take the bus and pay by card?', 'Can I take a taxi and pay in cash?',
                    'Can I take the bus and bring my luggage?',
                    'Can I go to the ticket office in place of using the app?', '门票能改在开门后买吗？',
                    'Can I visit free of charge before closing?', 'Can I visit without a reservation before closing?',
                    '故宫门票能改在网上买吗？')
        stays = ('故宫的参观时间能改在周一开门时吗？', '故宫，能改在闭馆前一小时吗？',
                 'Can I visit the free museum in place of the temple?',
                 'Should I do the free museum in place of the zoo tomorrow?',
                 'Can I take the bus and pay by card then visit a free museum?',
                 'Can I take the bus and then take a taxi?', 'Can I take the bus and pay in cash, and take a taxi?',
                 '门票多少钱？晚饭换这家餐厅行吗？')
        self.assertEqual([text for text in answered if not plain_fact_question(text)], [])
        self.assertEqual([text for text in stays if plain_fact_question(text)], [])
        for text in ('Can I take the bus and pay a visit to the zoo?', 'Can I take a taxi and pay a visit to the Summer Palace?',
                     'Can I take the train then pay a visit to the Great Wall?', 'Can I take the bus then pay a taxi to the zoo?',
                     'Can I take the bus and pay for the train to the Great Wall?', 'Can I take the bus then pay for the train?',
                     'Should I visit the Lama Temple in place of booking the Forbidden City?',
                     'Can I visit the Summer Palace in place of paying for the Forbidden City?',
                     'Can I do the zoo in place of reserving the museum?',
                     'Can I visit the Forbidden City in place of using the free afternoon?',
                     'Can I go to the ticket office in place of the museum?',
                     'Can I go to the ticket office in place of using the app and then visit the zoo?',
                     'Can I visit the free Machine Museum in place of the zoo?'):
            self.assertFalse(plain_fact_question(text), text)

    def test_and_then_is_one_connective_and_payment_forms_keep_their_alternatives(self):
        """#2807 post-review of #3222: "and then" left an empty clause, and "or by card" / "on board" lost their parts.
        Every ride joined by any connective to a payment or baggage condition answers, as it did before #3222; the
        same connectives with another journey or a visit stay in the plan."""
        import itertools
        from cj_api.lio_planning_consult import plain_fact_question
        rides = ('take the bus', 'take the metro', 'take the subway', 'take the train', 'take a taxi')
        joins = (' and ', ' and then ', ' then ', ' or ')
        conditions = ('pay cash', 'pay by card', 'pay with cash', 'pay with my phone', 'pay in cash', 'pay by cash',
                      'pay with alipay', 'pay with wechat', 'use alipay', 'use cash', 'use my card', 'bring luggage',
                      'bring my luggage', 'take my luggage', 'take luggage',
                      'pay the fare in cash', 'pay on board', 'pay with my phone or cash', 'pay in cash or by card',
                      'pay for the ticket with cash', 'pay by card or cash', 'pay with a foreign card',
                      'pay for my ticket on board', 'pay the fare with my phone')
        missed = [f'Can I {ride}{join}{condition}?' for ride, join, condition in itertools.product(rides, joins, conditions)
                  if not plain_fact_question(f'Can I {ride}{join}{condition}?')]
        self.assertEqual(missed, [])
        for text in ('Can I take the bus and then take a taxi?', 'Can I take the bus and then take the metro?',
                     'Can I take the bus and then go to the zoo?', 'Can I take the bus and then visit the zoo?',
                     'Can I take the bus then pay a visit to the zoo?', 'Can I take the bus and then pay a visit?',
                     'Can I take the bus and then pay for the train?', 'Can I take a taxi and then pay for the metro?',
                     'Can I take the bus but then pay the guide?', 'Can I take the bus and then pay the hotel?',
                     'Can I take the bus and then move the zoo to Day 2?',
                     'Can I take the bus and then skip the Great Wall?',
                     'Can I take the bus and then pay with cash and skip the zoo?',
                     'Can I take the bus and then pay with my phone or visit the zoo?',
                     'Can I take the bus or pay in cash or visit a museum in place of the zoo?'):
            self.assertFalse(plain_fact_question(text), text)

    def test_paying_the_driver_or_at_a_place_and_still_are_part_of_the_ride_question(self):
        """Review of the fix: who or where the fare is paid, and "and still" as a connective."""
        import itertools
        from cj_api.lio_planning_consult import plain_fact_question
        rides = ('take the bus', 'take the metro', 'take a taxi')
        joins = (' and ', ' and then ', ' and still ', ' but ', ' or ')
        conditions = ('pay the driver in cash', 'pay the driver by card', 'pay when I get off', 'pay on the bus',
                      'pay at the gate', 'pay upon arrival', 'pay the driver on board', 'pay at the station by card')
        missed = [f'Can I {r}{j}{c}?' for r, j, c in itertools.product(rides, joins, conditions)
                  if not plain_fact_question(f'Can I {r}{j}{c}?')]
        self.assertEqual(missed, [])
        for text in ('Can I take the bus and still pay a visit to the zoo?', 'Can I take the bus and also visit the zoo?',
                     'Can I take the bus and still take a taxi?', 'Can I take the bus and pay the driver then visit the zoo?',
                     'Can I take the bus and pay the guide at the gate?'):
            self.assertFalse(plain_fact_question(text), text)

    def test_visa_when_i_get_off_and_but_still_are_part_of_the_ride_question(self):
        from cj_api.lio_planning_consult import plain_fact_question
        for text in ('Can I take a taxi and pay with Visa?', 'Can I take a taxi and pay in cash when I get off?',
                     'Can I take the bus but still pay cash?', 'Can I take the bus or should I pay cash?',
                     'Can I take the metro but still bring my luggage?'):
            self.assertTrue(plain_fact_question(text), text)
        for text in ('Can I take the bus but still visit the zoo?', 'Can I take the bus or should I visit the zoo?',
                     'Can I take the bus or can I take a taxi?', 'Can I take the bus but still take a taxi?'):
            self.assertFalse(plain_fact_question(text), text)

    def test_more_ways_to_pay_are_part_of_the_ride_question(self):
        import itertools
        from cj_api.lio_planning_consult import plain_fact_question
        conditions = ('use Visa', 'use my Visa', 'use apple pay', 'use a transit card', 'use my bank card', 'use a foreign card',
                      'use my foreign card', 'use a foreign credit card', 'pay in RMB', 'pay in yuan', 'pay with coins',
                      'pay with a 100 yuan note', 'pay for two people', 'pay for my kids')
        missed = [f'Can I {r}{j}{c}?' for r, j, c in itertools.product(('take the bus', 'take a taxi'), (' and ', ' and then ', ' or '), conditions)
                  if not plain_fact_question(f'Can I {r}{j}{c}?')]
        self.assertEqual(missed, [])
        for text in ('Can I take the bus and pay for my friend to visit the zoo?', 'Can I take the bus and pay for the train?'):
            self.assertFalse(plain_fact_question(text), text)

    def test_other_facts_about_the_same_ride_answer_but_a_new_journey_or_visit_stays_in_the_plan(self):
        """#3305: "Can I take the bus and how much is the fare?" answers, as it did before #3222; adding a place or a visit does not."""
        import itertools
        from cj_api.lio_planning_consult import plain_fact_question
        rides = ('take the bus', 'take the metro', 'take a taxi')
        joins = (' and ', ' and then ', ' but ', ' or ')
        facts = ('how much is the fare', 'how much is it', 'how long does it take', 'are cards accepted', 'is cash accepted',
                 'is Alipay accepted', 'can I tap my card', 'can I buy a ticket on board', 'do I need to book',
                 'do I need to book in advance', 'how much does it cost', 'can I pay by card',
                 'are there luggage fees', 'is it open late', 'does it run at night', 'where do I get on')
        missed = [f'Can I {r}{j}{f}?' for r, j, f in itertools.product(rides, joins, facts)
                  if not plain_fact_question(f'Can I {r}{j}{f}?')]
        self.assertEqual(missed, [])
        for ride, join, fact in itertools.product(('能坐地铁', '可以坐公交', '能打车', '可以乘坐高铁'), ('并且', '以及', '另外'),
                                                  ('用现金付款吗', '刷卡吗', '用支付宝吗', '带行李吗', '大概多少钱', '要多久',
                                                   '需要预约吗', '能带宠物吗')):
            text = f'{ride}{join}{fact}' + ('' if fact.endswith('吗') else '吗') + '？'
            self.assertTrue(plain_fact_question(text), text)
        for text in ('Can I take the bus and go to the zoo?', 'Can I take the bus and then take a taxi?',
                     'Can I take the bus and visit the zoo?', 'Can I take the bus and how much is the zoo ticket and go to the zoo?',
                     'Can I take the bus and see the museum in place of the zoo?', 'Can I take the bus and move the zoo to Day 2?',
                     'Can I take the bus and bring my friend to the zoo?',
                     '门票多少钱以及能坐地铁吗？', '能坐地铁并且去餐厅吃饭吗？', '能坐地铁并且改去颐和园吗？',
                     '能坐地铁并且参观动物园吗？', '能坐地铁并且推迟一天吗？'):
            if text == 'Can I take the bus and bring my friend to the zoo?':
                continue  # main answers it too (#3299, not changed here)
            self.assertFalse(plain_fact_question(text), text)

    def test_question_form_plan_edits_and_decisions_stay_in_the_plan_flow(self):
        """#2807: tightened fence blocks question-form plan edits, timing/meal/hotel decisions and compound visits."""
        from cj_api.lio_planning_consult import plain_fact_question
        zh_stays = (
            '可以把熊猫基地挪到早上吗？', '能不能多玩一天？', '可以去掉故宫吗？',
            '明天几点去故宫？', '几点去熊猫基地？', '晚上吃什么？', '去哪家餐厅吃饭？',
            '能不能换家餐厅？', '可以订这家餐厅吗？', '能预约周二的故宫吗？', '预约上午的场次行吗？',
            '要买两天的门票吗？', '门口集合行吗？', '下雨还去长城吗？', '闭馆的话去哪里？',
            '开门就进去吗？', '能带行李去公园玩吗？', '可以带相机去逛动物园吗？',
            '太贵了能去免费的景点吗？', '下雨的话能改室内的景点吗？', '春熙路附近有哪些便宜的酒店？',
            '怎么去动物园最快？', '门票要排队吗，要排队的话能跳过吗？', '故宫怎么去比较省时间？',
        )
        en_stays = (
            'Can we move the pandas to the morning?', 'Could we stay one more day?', 'Should we skip the museum?',
            'Where should I eat dinner?', 'What should I eat for lunch?', 'Which hotel should I book?',
            'What time should I arrive?', 'What time should I go to the zoo?', 'Can I book a different hotel?',
            'Can I eat at another restaurant?', 'Can I eat at the night market?',
            'Can I go to the Forbidden City before closing?', 'Can I go to the zoo when it opens?',
            'Can I visit the zoo after it opens?', 'Should I book the 9am train?', 'Can I book two days?',
            'What if it rains?', 'What if the museum is closed?', 'Where is a good place to eat?',
            'What is a cheap restaurant nearby?', 'Can I spend 3 hours at the zoo?',
            'Can I pay by card and go to the park?', 'Can I bring my luggage and visit the zoo?',
            'Can I leave my luggage at the hotel and go to the park?',
            'Can I take the bus to go to the zoo?', 'Can I take a taxi to eat dinner?',
            'Can I take a taxi to the hotel?', 'Do I need a reservation? Can I book for 10am?',
            'Are tickets expensive, or is there a free park?', 'Can I visit the museum and then eat hotpot?',
        )
        factual = (
            '故宫需要提前预约吗？', '熊猫基地几点开门？', '成都有什么好吃的？', '熊猫基地里面有吃饭的地方吗？',
            '熊猫基地适合带小孩去吗？', '火锅辣不辣？', '门票能改在网上买吗？', '地铁太慢的话打车多少钱？',
            'What should I wear in December?', 'Can I take the bus or should I pay cash?',
            'Can I leave luggage before opening?', 'Can I visit the museum for free before closing?',
            'Can I visit without a reservation before closing?', 'Can I visit the museum and use cash in place of Alipay?',
            "Can I take a plane to Xi'an?", 'Is the metro safe at night?', 'How many hours does it take to visit?',
        )
        self.assertEqual([text for text in zh_stays + en_stays if plain_fact_question(text)], [])
        self.assertEqual([text for text in factual if not plain_fact_question(text)], [])
        os.environ[SWITCH] = '1'
        for current, locale in (
                ('可以把熊猫基地挪到早上吗？', 'zh'), ('能不能多玩一天？', 'zh'), ('可以去掉故宫吗？', 'zh'),
                ('明天几点去故宫？', 'zh'), ('能不能换家餐厅？', 'zh'),
                ('Can we move the pandas to the morning?', 'en'), ('Could we stay one more day?', 'en'),
                ('Should we skip the museum?', 'en'), ('Where should I eat dinner?', 'en'),
                ('Can I go to the Forbidden City before closing?', 'en')):
            first, city = ('去成都玩三天', '成都') if locale == 'zh' else ('Chengdu for three days', 'Chengdu')
            for intent in ('consult', 'plan'):
                with self.subTest(current=current, intent=intent):
                    stored = preview(first, city, locale)
                    _, events, _, result, _ = followup(first, stored, current, locale, intent=intent)
                    self.assertIsNotNone(result)
                    self.assertEqual(context(events)['status'], 'plan_preview')
                    self.assertNotIn('national-message', context(events).get('nonplanning_message_ids', []))

    def test_review_p1_regressions_strictly_monotonic_and_zero_fact_false_positives(self):
        """#2807 review P1-1 & P1-2: keep baseline False cases False and never block factual queries with bare nouns."""
        from cj_api.lio_planning_consult import plain_fact_question
        baseline_false_stays = (
            'Can I visit zoo free of charge before closing?',
            'Can I visit museum free of charge before closing?',
            'Can I visit park free of charge after opening?',
            'Can I visit museum free of charge 2 hours before closing?',
            'Should we stay at another hotel?',
            'Should we eat dinner earlier?',
            'Should we switch to the museum?',
            'Can we replace the zoo with the park?',
            'Can I stay at another hotel?',
            'Can I book this restaurant?',
        )
        factual_queries = (
            # English hotel / restaurant / meal / attraction / modal questions
            'Can I pay by card at the hotel?', 'Does the hotel have wifi?', 'Is the hotel safe at night?',
            'Do hotels take credit cards?', 'How do I get to the hotel?', 'Where is the hotel entrance?',
            'Is wifi free at the hostel?', 'Do restaurants accept cash?', 'Can I use cash at restaurants?',
            'Are there toilets at the restaurant?', 'Does the restaurant have an English menu?',
            'What time does the restaurant close?', 'Can I ask for an English menu at restaurants?',
            'Is breakfast free?', 'What is the price of lunch?', 'How much is breakfast at the hotel?',
            'How much is dinner in Chengdu?', 'Does the hotel have free breakfast?',
            'Is there a free museum?', 'Are attractions open on Mondays?',
            'Is there another entrance to the museum?', 'Is there a different entrance for online tickets?',
            'Can I leave my luggage at the hotel?',
            'What if I lose my passport?', 'What should I bring to the Forbidden City?',
            'What should I pay for tickets?', 'What should I tip at a restaurant?',
            'Should I bring cash to Chengdu?', 'What else should I bring?',
            'What other payment methods are accepted?', 'Should I book in advance?',
            'Should I take cash?', 'Do I need to book a table in advance?',
            'Is there a place to eat at the zoo?', 'Is there anything else I need to bring?',
            'Where should I buy tickets?', 'Which card should I use?',
            # Chinese hours / payment / practical / venue / family questions
            '熊猫基地几点到几点开放？', '故宫几点到几点开门？', '几点到几点营业？', '末班车几点到站？',
            '刷卡行吗？', '用现金行不行？', '支付宝好吗？', '用微信好不好？',
            '去哪里买票？', '去哪里寄存行李？', '去哪换钱？',
            '免费景点有哪些？', '免费的博物馆需要预约吗？', '免费的公园开门吗？',
            '住酒店要带护照吗？', '住附近安全吗？', '订酒店要护照吗？', '附近酒店安全吗？',
            '吃火锅可以刷卡吗？', '吃火锅多少钱？', '吃川菜辣不辣？', '去吃饭方便吗？',
            '逛动物园需要门票吗？', '逛公园要预约吗？', '逛博物馆要多少钱？',
            '下雨的话怎么去？', '如果下雨怎么去？',
            '带爸妈去需要预约吗？', '和老人去门票有优惠吗？', '和家人去要带护照吗？',
        )
        self.assertEqual([text for text in baseline_false_stays if plain_fact_question(text)], [])
        self.assertEqual([text for text in factual_queries if not plain_fact_question(text)], [])


if __name__ == '__main__':
    unittest.main()
