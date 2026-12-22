"""One-screen layout switch, per-answer layout and fixed follow-up actions (W2-1, #1727). No wire, no model."""
import json
import os
import re
import unittest
from unittest import mock

from cj_api import lio_answer_layout as layout
from cj_message import lio_followups as followups
from cj_message.lio_context import answer_prompt

ONE, TWO, OTHER = 'm4-synthetic-demo-aaaaaaaaaaaa', 'm4-synthetic-demo-bbbbbbbbbbbb', 'm4-synthetic-demo-cccccccccccc'
LISTED = '["%s","%s"]' % (ONE, TWO)


def env(mode=None, subjects=None):
    values = {}
    if mode is not None:
        values['CJ_LIO_ANSWER_LAYOUT'] = mode
    if subjects is not None:
        values['CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON'] = subjects
    return mock.patch.dict(os.environ, values, clear=False)


class Switch(unittest.TestCase):
    def setUp(self):
        for name in ('CJ_LIO_ANSWER_LAYOUT', 'CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON'):
            patcher = mock.patch.dict(os.environ)
            patcher.start()
            self.addCleanup(patcher.stop)
            os.environ.pop(name, None)

    def test_default_is_flat_and_never_reads_the_list(self):
        self.assertEqual(layout.layout_mode(), 'flat')
        self.assertEqual(layout.subjects(), frozenset())
        with env('flat', 'not json'):
            self.assertEqual(layout.subjects(), frozenset())

    def test_value_must_be_explicit(self):
        for value in ('', 'one_screen', 'ONE-SCREEN', '1', 'on'):
            with self.subTest(value=value), env(value):
                with self.assertRaises(ValueError):
                    layout.layout_mode()

    def test_subject_list_is_strict_when_the_switch_is_on(self):
        with env('one-screen', LISTED):
            self.assertEqual(layout.subjects(), frozenset({ONE, TWO}))
        for bad in ('', 'null', '[]', '{}', '"%s"' % ONE, '["G2C@01"]', '["m4-synthetic-demo-short"]',
                    '["%s","%s"]' % (ONE, ONE), '["M4-SYNTHETIC-DEMO-AAAAAAAAAAAA"]', '[1]', '["%s", null]' % ONE,
                    '["%s "]' % ONE, '["m4-synthetic-one"]', 'nope',
                    '[' * 100000, '[' * 100000 + ']' * 100000, '[' * 500 + ']' * 500, '[["%s"]]' % ONE, '[[],[]]'):
            with self.subTest(bad=bad), env('one-screen', bad):
                with self.assertRaises(ValueError):
                    layout.subjects()
        with env('one-screen'):
            with self.assertRaises(ValueError):
                layout.subjects()  # the list variable is required once the switch is on

    def test_the_whole_invite_cohort_is_a_valid_list(self):
        # #1977 (P0-3) prep: turning the layout on for the internal cohort is one JSON list of up to 99 names.
        names = ['m4-synthetic-demo-%012x' % index for index in range(1, 100)]
        with env('one-screen', json.dumps(names)):
            self.assertEqual(layout.subjects(), frozenset(names))
            self.assertEqual(layout.answer_layout(names[-1], 'How do I pay with Alipay?'), 'split')
            self.assertEqual(layout.answer_layout(OTHER, 'How do I pay with Alipay?'), 'single')

    def test_answer_layout_is_none_when_flat_and_split_only_for_a_listed_account(self):
        with env('flat', LISTED):
            self.assertIsNone(layout.answer_layout(ONE, 'How do I pay with Alipay?'))
        with env('one-screen', LISTED):
            self.assertEqual(layout.answer_layout(ONE, 'How do I pay with Alipay?'), 'split')
            self.assertEqual(layout.answer_layout(OTHER, 'How do I pay with Alipay?'), 'single')   # not listed
            self.assertEqual(layout.answer_layout(None, 'How do I pay with Alipay?'), 'single')
            # an emergency is an ordinary answer and splits; the code-written self description does not
            self.assertEqual(layout.answer_layout(ONE, 'My friend collapsed on the street, call an ambulance'), 'split')
            for question in ('who are you', '你是谁', '你能做什么', 'what can you do'):
                self.assertEqual(layout.answer_layout(ONE, question), 'single', question)

    def test_prompt_layout_changes_the_prompt_only_for_split(self):
        self.assertEqual(layout.prompt_layout('split'), 'one-screen')
        for value in ('single', None):
            self.assertEqual(layout.prompt_layout(value), 'flat')
            self.assertEqual(answer_prompt('zh', layout=layout.prompt_layout(value)), answer_prompt('zh'))
        self.assertNotEqual(answer_prompt('zh', layout='one-screen'), answer_prompt('zh'))

    def test_all_enables_one_screen_for_every_account_only_when_exact(self):
        with env('flat', 'all'):
            self.assertEqual(layout.subjects(), frozenset())
            self.assertIsNone(layout.answer_layout(ONE, 'How do I pay with Alipay?'))
        with env('one-screen', 'all'):
            self.assertEqual(layout.subjects(), layout.EVERYONE)
            self.assertEqual(layout.answer_layout(ONE, 'How do I pay with Alipay?'), 'split')
            self.assertEqual(layout.answer_layout(OTHER, 'How do I pay with Alipay?'), 'split')
            self.assertEqual(layout.answer_layout('m4-synthetic-cohort-01', 'How do I pay with Alipay?'), 'split')
            self.assertEqual(layout.answer_layout(None, 'How do I pay with Alipay?'), 'single')
            self.assertEqual(layout.answer_layout('', 'How do I pay with Alipay?'), 'single')
            self.assertEqual(layout.answer_layout(ONE, 'who are you'), 'single')
        for bad in ('ALL', ' all ', 'all ', ' all', '["all"]', '"all"', '[]', '', 'not json'):
            with self.subTest(bad=bad), env('one-screen', bad):
                with self.assertRaises(ValueError):
                    layout.subjects()


class Actions(unittest.TestCase):
    def test_payment_and_taxi_questions_get_fixed_buttons(self):
        payment = followups.allowed_actions('外国游客在中国怎么用支付宝？', 'zh')
        self.assertEqual([a.wire() for a in payment], [dict(tool='payment-guide', parameters={}, label='打开支付开通指南')])
        self.assertEqual(followups.allowed_actions('支付宝绑卡失败了怎么办', 'zh')[0].label, '打开支付开通指南')
        self.assertEqual([a.label for a in followups.allowed_actions('How do I pay with Alipay?', 'en')], ['Payment setup guide'])
        taxi = followups.allowed_actions('怎么打车去机场', 'zh')
        self.assertEqual([a.wire() for a in taxi], [dict(tool='taxi', parameters={}, label='打车')])
        for question in ('Where can I get a taxi?', 'Are taxis expensive?', 'How do I hail a cab', 'Can I use Uber?', '怎么叫个车', '附近怎么打的'):
            self.assertEqual(followups.allowed_actions(question, 'en')[0].tool, 'taxi', question)

    def test_other_questions_and_look_alike_words_get_no_buttons(self):
        for question in ('成都有什么必吃的？', 'What is the weather in Beijing?', '你好', 'My visa application failed',
                         'Is visa-free entry available for me?', 'Do I need a visa for Chengdu?', '签证怎么办'):
            self.assertEqual(followups.allowed_actions(question, 'zh'), [], question)
        self.assertEqual(followups.allowed_actions('Can I use my Visa card in China?', 'en')[0].tool, 'payment-guide')

    def test_taxi_destination_comes_only_from_server_evidence_in_the_apps_parameter_names(self):
        place = followups.Destination('故宫博物院', '116.397026,39.918058', '景山前街4号', 'The Palace Museum')
        action, = followups.allowed_actions('怎么打车去故宫', 'zh', destination=place)
        self.assertEqual(action.label, '打车去这里')
        self.assertEqual(action.parameters, {'destination': '故宫博物院', 'lat': '39.918058', 'lng': '116.397026',
                                             'address': '景山前街4号', 'destinationEN': 'The Palace Museum'})
        # No coordinate, or one outside China or with too many decimals: the plain taxi page.
        for location in ('', '116.397026', '2.0,39.9', '116.4,60.0', '116.3970261,39.9', '0,0', 'x,y', '116.4,39.9,1'):
            with self.subTest(location=location):
                action, = followups.allowed_actions('打车去故宫', 'zh', destination=followups.Destination('故宫', location))
                self.assertEqual((action.label, action.parameters), ('打车', {}))
        bare = followups.Destination('故宫博物院', '116.397026,39.918058')
        parameters = followups.allowed_actions('打车去故宫', 'zh', destination=bare)[0].parameters
        self.assertEqual(set(parameters), {'destination', 'lat', 'lng'})

    def test_at_most_two_buttons_and_labels_fit_the_limits(self):
        place = followups.Destination('故宫', '116.4,39.9')
        actions = followups.allowed_actions('支付宝失败了，怎么打车去故宫', 'zh', destination=place)
        self.assertEqual([a.tool for a in actions], ['payment-guide', 'taxi'])
        for locale, cap in (('zh', 12), ('en', 24)):
            for label in followups.LABELS.values():
                self.assertLessEqual(len(label[0 if locale == 'zh' else 1]), cap)

    def test_arrival_button_only_when_the_switch_is_on(self):
        # #1595: landing and border questions get the Arrival Mode button, only while CJ_LIO_ARRIVAL_BUTTON=on.
        questions = ('我是英国人，入境中国需要签证吗？', '入境卡在哪里填', '刚落地上海，接下来怎么办', '过边检要排多久', '入关要多久',
                     '下周到达中国，落地要准备什么', 'I just landed in China, what now?', 'Where do I fill in the arrival card?',
                     'How long does immigration take at Pudong?', 'What are the entry rules for China?',
                     'I arrive in China tomorrow, what should I prepare?', 'How long is the customs check at Pudong?')
        for question in questions:
            locale = 'zh' if re.search(r'[\u4e00-\u9fff]', question) else 'en'
            with self.subTest(question=question):
                self.assertEqual(followups.allowed_actions(question, locale, arrival=False), [])
                self.assertEqual([a.wire() for a in followups.allowed_actions(question, locale, arrival=True)],
                                 [dict(tool='arrival', parameters={}, label='打开落地模式' if locale == 'zh' else 'Arrival Mode')])

    def test_visa_questions_leaving_china_and_look_alikes_get_no_arrival_button(self):
        # A visa or visa-free question on its own is answered by the facts; leaving China and a tax refund at customs
        # are not arriving (C2 review).
        for question in ('签证怎么办', '免签可以待几天', 'Is visa-free entry available for me?', 'Do I need a visa for Chengdu?',
                         '离境退税要海关盖章吗', 'Can I get a tax refund at customs when I leave?', '出境的时候要注意什么',
                         '成都有什么必吃的？', 'Can I use my Visa card in China?', 'What is the arrival time of train G1?',
                         'What is the weather in Beijing?', 'My brand plan is customised',
                         # Opus review of cd04642d: manners, domestic arrivals and crossing to Hong Kong are not arriving.
                         'What are the local customs in Tibet?', 'Chinese dining customs?', '高铁几点抵达成都',
                         '我刚到酒店，附近有什么吃的', 'My flight lands in Chengdu from Beijing', '从深圳过关到香港',
                         '入境香港要什么', 'Can I fly to Hong Kong from Shenzhen without immigration hassle?'):
            with self.subTest(question=question):
                self.assertNotIn('arrival', [a.tool for a in followups.allowed_actions(question, 'zh', arrival=True)])

    def test_word_list_follow_ups_from_the_second_review(self):
        # #1595 follow-up (coordinator 12-07): 通关, "flew into China", "just landed" needs China, and a plan to go to
        # Hong Kong after entering China is not leaving.
        def tools(question):
            return [a.tool for a in followups.allowed_actions(question, 'zh', arrival=True)]
        for question in ('通关要多久', '通关需要什么材料', '浦东机场通关排队久吗', 'I flew into China via Hong Kong, what now?',
                         'We flew to mainland China yesterday', 'I just landed in China, where do I get a SIM?',
                         'Just arrived in mainland China', '入境以后去香港玩，需要注意什么', '入境之后去澳门方便吗'):
            with self.subTest(question=question):
                self.assertEqual(tools(question), ['arrival'])
        for question in ('这个游戏怎么通关', 'I flew into Chengdu from Beijing', 'I flew to Hong Kong last week',
                         'I just landed in Chengdu from Beijing', 'I just arrived at my hotel', 'Just landed, where is the taxi?',
                         '从深圳去香港要过海关吗', '入境香港要什么', '入境以后可以退税吗'):
            with self.subTest(question=question):
                self.assertNotIn('arrival', tools(question))

    def test_arrival_switch_takes_only_off_and_on(self):
        question = '入境中国要注意什么'
        for value, expected in ((None, []), ('off', []), ('on', ['arrival'])):
            with self.subTest(value=value), mock.patch.dict(os.environ, {} if value is None else {followups.ARRIVAL_SWITCH: value}):
                if value is None:
                    os.environ.pop(followups.ARRIVAL_SWITCH, None)
                self.assertEqual([a.tool for a in followups.allowed_actions(question, 'zh')], expected)
        for value in ('ON', '1', 'true', ''):
            with self.subTest(value=value), mock.patch.dict(os.environ, {followups.ARRIVAL_SWITCH: value}):
                with self.assertRaises(ValueError):
                    followups.allowed_actions(question, 'zh')
        # A question without the arrival topic does not read the switch at all.
        with mock.patch.dict(os.environ, {followups.ARRIVAL_SWITCH: 'bad'}):
            self.assertEqual(followups.allowed_actions('成都有什么必吃的？', 'zh'), [])

    def test_arrival_comes_after_payment_and_taxi_and_the_cap_still_holds(self):
        actions = followups.allowed_actions('刚落地，怎么打车去酒店？', 'zh', arrival=True)
        self.assertEqual([a.tool for a in actions], ['taxi', 'arrival'])
        actions = followups.allowed_actions('刚入境，支付宝付不了，怎么打车？', 'zh', arrival=True)
        self.assertEqual([a.tool for a in actions], ['payment-guide', 'taxi'])

    def test_parameter_rules_match_the_app_registry(self):
        check = followups.checked_parameters
        place = {'destination': '故宫', 'lat': '39.9', 'lng': '116.4'}
        self.assertEqual(check('payment-guide', {}), {})
        self.assertEqual(check('arrival', {}), {})
        self.assertEqual(check('taxi', {}), {})
        self.assertEqual(check('taxi', {'destination': ' 故宫 ', 'lat': '39.9', 'lng': '116.4'}), place)
        for tool, parameters in (
                ('payment-guide', {'section': 'troubleshooting'}), ('payment-guide', {'x': 'y'}), ('arrival', {'step': 'entry'}), ('unknown', {}), ('trip', {'trip_id': 'a'}),
                ('taxi', {'destination': '故宫'}), ('taxi', {'lat': '39.9', 'lng': '116.4'}),            # half a destination
                ('taxi', {**place, 'lat': 'bad'}), ('taxi', {**place, 'lng': '200'}), ('taxi', {**place, 'lat': '39.1234567'}),
                ('taxi', {**place, 'destination': '故宫\n'}), ('taxi', {**place, 'destination': 'x' * 201}),
                ('taxi', {**place, 'destination': '   '}), ('taxi', {**place, 'address': '\u200b'}),
                ('taxi', {**place, 'address': 'a\x85b'}), ('taxi', {**place, 'destination_name_zh': 'old name'}),
                ('taxi', {**place, 'lat': 39.9}), ('taxi', 'destination=x'), ('taxi', None)):
            with self.subTest(tool=tool, parameters=parameters):
                self.assertIsNone(check(tool, parameters))

    def test_parameter_size_limits_are_enforced_at_their_boundaries(self):
        check = followups.checked_parameters
        place = {'destination': '故', 'lat': '39.9', 'lng': '116.4'}
        self.assertEqual(check('taxi', {**place, 'destination': 'x' * 200}), {**place, 'destination': 'x' * 200})
        self.assertIsNone(check('taxi', {**place, 'destination': 'x' * 201}))
        # 600 bytes of compact JSON in all: a long Chinese address pushes it over, 190 characters stay under.
        self.assertIsNotNone(check('taxi', {**place, 'address': '街' * 150}))
        self.assertIsNone(check('taxi', {**place, 'address': '街' * 200}))
        # more than eight parameters can never happen with five names, but the cap is checked first
        with mock.patch.object(followups, 'MAX_PARAMETERS', 2):
            self.assertIsNone(check('taxi', place))

    def test_the_model_can_only_pick_from_the_offered_list(self):
        offered = followups.allowed_actions('支付宝怎么打车', 'zh')
        self.assertEqual(len(offered), 2)
        self.assertEqual(followups.pick_actions(offered, [1]), [offered[1]])
        self.assertEqual(followups.pick_actions(offered, [1, 1, 0, 0]), [offered[1], offered[0]])
        for chosen in ([2], [-1], ['0'], [True], [None], 0, 'all', None, [{'tool': 'taxi'}]):
            with self.subTest(chosen=chosen):
                self.assertEqual(followups.pick_actions(offered, chosen), [])

    def test_chips_are_bounded_and_clean(self):
        self.assertEqual(followups.chips(['付不了怎么办', '哪些地方不能用', '怎么开通地铁码', '第四个'], 'zh'),
                         ['付不了怎么办', '哪些地方不能用', '怎么开通地铁码'])
        self.assertEqual(followups.chips(['一二三四五六七八九十一二', '一二三四五六七八九十一二三'], 'zh'), ['一二三四五六七八九十一二'])  # 12 ok, 13 not
        self.assertEqual(followups.chips(['x' * 24, 'y' * 25], 'en'), ['x' * 24])
        self.assertEqual(followups.chips(['What if my card is declined?', 'Short one', 'Short one'], 'en'), ['Short one'])
        self.assertEqual(followups.chips(['a\nb', '正常', '', 5, None, '  多  余   空格  ', 'a\u200bb'], 'zh'), ['正常', '多 余 空格'])
        self.assertEqual(followups.chips(['打车'], 'zh', forbidden=('打车',)), [])
        for raw in (None, 'text', {'label': 'x'}, 7):
            self.assertEqual(followups.chips(raw, 'zh'), [])


class Chips(unittest.TestCase):
    def test_every_reviewed_chip_fits_the_limits_in_both_languages(self):
        for topic, rows in followups.CHIP_TABLE.items():
            self.assertLessEqual(len(rows), followups.MAX_CHIPS)
            for zh, en in rows:
                self.assertLessEqual(len(zh), 12, zh)
                self.assertLessEqual(len(en), 24, en)
            for index, locale in ((0, 'zh'), (1, 'en')):
                labels = [row[index] for row in rows]
                self.assertEqual(followups.chips(labels, locale), labels, topic)   # none is dropped by the checks

    def test_chips_follow_the_first_topic_that_has_some(self):
        self.assertEqual(followups.chips_for('外国游客在中国怎么用支付宝？', 'zh'), ['付不了怎么办', '哪些地方不能用', '怎么开通地铁乘车码'])
        self.assertEqual(followups.chips_for('How do I pay with Alipay?', 'en')[0], 'What if payment fails?')
        self.assertEqual(followups.chips_for('怎么打车去机场', 'zh')[0], '打车怎么付款')
        self.assertEqual(followups.chips_for('支付宝怎么打车', 'zh')[0], '付不了怎么办')   # payment comes first
        # #1978: a question with no payment or taxi topic is no longer left without chips; its topic rows come
        # from the reviewed table (more in test_lio_chip_table.py), so a normal answer always has two or three.
        for question in ('成都有什么必吃的？', '你好', ''):
            self.assertTrue(followups.MIN_CHIPS <= len(followups.chips_for(question, 'zh')) <= followups.MAX_CHIPS, question)

    def test_tickets_are_random_43_character_base64url_and_labels_hash_exactly(self):
        tickets = followups.new_tickets(3)
        self.assertEqual(len(set(tickets)), 3)
        self.assertTrue(all(followups.valid_ticket(t) and len(t) == 43 for t in tickets))
        for bad in ('', 'a' * 42, 'a' * 44, 'a' * 42 + '=', 'a' * 42 + '+', 'é' * 43, 7, None, ['a' * 43]):
            self.assertFalse(followups.valid_ticket(bad), bad)
        self.assertEqual(followups.label_sha256('付不了怎么办'), __import__('hashlib').sha256('付不了怎么办'.encode()).hexdigest())
        self.assertNotEqual(followups.label_sha256('付不了怎么办'), followups.label_sha256('付不了怎么办 '))   # no normalisation
        self.assertNotEqual(followups.label_sha256('Pay'), followups.label_sha256('pay'))


class TaxiDestination(unittest.TestCase):
    PLACE = dict(name_zh='故宫博物院', address_zh=dict(state='present', value='景山前街4号'),
                 coordinate=dict(state='present', value=dict(raw='116.397026,39.918058', longitude='116.397026', latitude='39.918058', crs='GCJ-02')),
                 official_name_en=dict(state='present', value='The Palace Museum'))

    def result(self, *places, routes=()):
        return dict(places=list(places), routes=list(routes), provider_count=len(places))

    def test_exactly_one_place_with_a_coordinate_is_the_destination(self):
        from cj_api.real_services import _taxi_destination
        found = _taxi_destination(self.result(self.PLACE))
        self.assertEqual((found.name_zh, found.location, found.address_zh, found.name_en),
                         ('故宫博物院', '116.397026,39.918058', '景山前街4号', 'The Palace Museum'))
        absent = dict(self.PLACE, address_zh=dict(state='absent', value=None), official_name_en=dict(state='absent', value=None))
        found = _taxi_destination(self.result(absent))
        self.assertEqual((found.address_zh, found.name_en), (None, None))

    def test_several_places_routes_or_no_coordinate_give_no_destination(self):
        from cj_api.real_services import _taxi_destination
        no_point = dict(self.PLACE, coordinate=dict(state='absent', value=None))
        cut_off = dict(self.result(self.PLACE), provider_count=12)        # page_size 1 of a longer list
        unknown_total = dict(places=[self.PLACE], routes=[])
        for data in (self.result(), self.result(self.PLACE, self.PLACE), self.result(no_point), self.result(self.PLACE, routes=[{}]),
                     cut_off, unknown_total, dict(places='x', routes=[]), dict(routes=[]), {}):
            with self.subTest(data=str(data)[:40]):
                self.assertIsNone(_taxi_destination(data))

    def test_the_destination_feeds_the_taxi_button_through_the_same_checks(self):
        from cj_api.real_services import _taxi_destination
        action, = followups.allowed_actions('怎么打车去故宫', 'zh', destination=_taxi_destination(self.result(self.PLACE)))
        self.assertEqual(action.label, '打车去这里')
        self.assertEqual(action.parameters, {'destination': '故宫博物院', 'lat': '39.918058', 'lng': '116.397026',
                                             'address': '景山前街4号', 'destinationEN': 'The Palace Museum'})
        outside = dict(self.PLACE, coordinate=dict(state='present', value=dict(raw='2.0,39.9', longitude='2.0', latitude='39.9', crs='GCJ-02')))
        action, = followups.allowed_actions('怎么打车去故宫', 'zh', destination=_taxi_destination(self.result(outside)))
        self.assertEqual((action.label, action.parameters), ('打车', {}))


if __name__ == '__main__':
    unittest.main()
