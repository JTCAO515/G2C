"""P0-2 regression tests: destination lock, Beijing anchor removal, city-switch history isolation,
and deterministic cross-city landmark conflict guard with corrective retry and safe fallback."""
from dataclasses import replace
from datetime import date
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import CompleteUnsettledAnswer, ProviderFailed, ProviderUnknown
from cj_api.lio_city import CityReference
from cj_api.lio_city_guard import (
    canonical_city,
    destination_constraint_prompt,
    detect_cross_city_conflict,
    isolate_destination_turns,
)
from cj_api.local_lio_planning import (
    _ITINERARY_PREVIEW_FORMAT,
    DISCUSSION,
    InvalidDiscussionAnswer,
    PlanningTurn,
    discuss,
    read_itinerary_preview,
)
from cj_message.lio_context import PERSONA
from cj_run.core import Binding, State
from cj_usage.local_provider_exit import BudgetExceeded
from cj_usage.metered_exit import BudgetUnknown
from test_lio_planning_flow import answer, context, flow, original, run


class SequenceDiscussionWorker:
    memory_run = None
    message_context = None
    provider = None

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.prompts = []
        self.messages_sent = []
        self.refs_sent = []

    def _registered_stream(self, binding, key, registration, argument, **kwargs):
        self.calls.append((key, registration))
        self.messages_sent.append(argument[0])
        self.prompts.append(argument[1])
        self.refs_sent.append(kwargs.get('message_refs', ()))
        if not self.responses:
            raise AssertionError('unexpected extra model call')
        next_item = self.responses.pop(0)
        if isinstance(next_item, BaseException):
            raise next_item
        return iter((json.dumps(next_item, ensure_ascii=False) if isinstance(next_item, dict) else next_item,))

    def _event(self, binding, state, kind, value=''):
        if kind == 'text_delta':
            return replace(state, text=state.text + value)
        if kind == 'effect_committed':
            return replace(state, effects=(*state.effects, value))
        return replace(state, status=kind)


GUANGZHOU_CITY = CityReference('440100', '广州市', '广东省', '广州市', 'city', 'Asia/Shanghai')
BEIJING_CITY = CityReference('110000', '北京市', '北京市', None, 'province', 'Asia/Shanghai')

GUANGZHOU_DAYS = [
    dict(day_index=1, activities=[
        dict(place_name='陈家祠', verb='visit', period='morning'),
        dict(place_name='沙面岛', verb='walk', period='afternoon'),
    ]),
    dict(day_index=2, activities=[
        dict(place_name='越秀公园', verb='visit', period='morning'),
        dict(place_name='广州塔', verb='visit', period='evening'),
    ]),
    dict(day_index=3, activities=[
        dict(place_name='永庆坊', verb='explore', period='morning'),
        dict(place_name='北京路步行街', verb='shop', period='afternoon'),
    ]),
]
GUANGZHOU_ANSWER = (
    '**第1天：参观陈家祠，漫步沙面岛**\n'
    '- 上午：陈家祠欣赏岭南建筑与三雕艺术，地铁1号线陈家祠站直达。\n'
    '- 下午：沙面岛感受欧陆风情建筑与江边咖啡。\n\n'
    '**第2天：参观越秀公园与广州塔**\n'
    '- 上午：越秀公园看五羊雕像与古城墙。\n'
    '- 晚上：登广州塔俯瞰珠江夜景。\n\n'
    '**第3天：游览永庆坊，逛北京路步行街**\n'
    '- 上午：永庆坊探访西关骑楼与粤剧艺术博物馆。\n'
    '- 下午：北京路步行街品尝地道广式小吃与早茶。\n\n'
    '你想在第二天多安排珠江夜游还是长隆方向？'
)

BEIJING_CONTAMINATED_DAYS = [
    dict(day_index=1, activities=[
        dict(place_name='故宫博物院', verb='visit', period='morning'),
        dict(place_name='景山公园', verb='visit', period='afternoon'),
        dict(place_name='王府井步行街', verb='walk', period='evening'),
    ]),
    dict(day_index=2, activities=[
        dict(place_name='慕田峪长城', verb='visit', period='morning'),
        dict(place_name='奥林匹克公园', verb='explore', period='afternoon'),
    ]),
    dict(day_index=3, activities=[
        dict(place_name='颐和园', verb='visit', period='morning'),
        dict(place_name='天坛公园', verb='visit', period='afternoon'),
    ]),
]
BEIJING_CONTAMINATED_ANSWER = (
    '**第1天：参观故宫博物院、景山公园、王府井步行街**\n'
    '- 上午：故宫博物院。\n- 下午：景山公园。\n- 晚上：王府井步行街。\n\n'
    '**第2天：登慕田峪长城、奥林匹克公园**\n'
    '- 上午：慕田峪长城。\n- 下午：奥林匹克公园。\n\n'
    '**第3天：游览颐和园与天坛公园**\n'
    '- 上午：颐和园。\n- 下午：天坛公园。\n\n'
    '想调整哪一天的节奏吗？'
)


class PromptAnchorsAndDestinationLock(unittest.TestCase):
    def test_prompts_have_no_hardcoded_beijing_sightseeing_examples(self):
        for term in ('Badaling', 'Mutianyu', '八达岭', '慕田峪', 'Great Wall', '故宫', 'Forbidden City'):
            self.assertNotIn(term, _ITINERARY_PREVIEW_FORMAT)
        for term in ('Forbidden City', '故宫', '八达岭', '慕田峪', '王府井', '景山'):
            self.assertNotIn(term, PERSONA)

    def test_fresh_guangzhou_session_injects_confirmed_destination_at_top_of_system(self):
        binding = Binding('scope', 'conv-fresh', 'gen', 'msg-1', 'run-1', 1)
        for env in ({}, {'CJ_LIO_PROMPT_TEMPLATE': '1'}, {'CJ_LIO_PROMPT_TEMPLATE': '1', 'CJ_LIO_PROMPT_V2': '1'}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=False):
                if 'CJ_LIO_PROMPT_TEMPLATE' not in env:
                    os.environ.pop('CJ_LIO_PROMPT_TEMPLATE', None)
                if 'CJ_LIO_PROMPT_V2' not in env:
                    os.environ.pop('CJ_LIO_PROMPT_V2', None)
                worker = SequenceDiscussionWorker([dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None)])
                state = discuss(
                    worker, binding, State(binding, status='running'), 'zh',
                    (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                    day_count=3, destination='广州', target_hints=('广州市', '广东省'),
                )
                self.assertEqual(worker.calls, [('model.lio_discussion.0', 'model.answer')])
                self.assertEqual(state.status, 'completed')
                self.assertTrue(state.text.startswith('广州 · 未保存建议\n'))
                self.assertIn('陈家祠', state.text)
                self.assertIn('北京路步行街', state.text)
                self.assertIsNotNone(read_itinerary_preview(state, 'zh'))
                prompt = worker.prompts[0]
                self.assertTrue(prompt.startswith('Confirmed destination: 广州.'))
                self.assertIn('Plan and discuss ONLY for 广州.', prompt)
                for forbidden in ('Forbidden City (**故宫**)', 'Badaling', 'Mutianyu', '八达岭', '慕田峪'):
                    self.assertNotIn(forbidden, prompt)

    def test_fresh_english_guangzhou_session_neutralizes_template_forbidden_city_example(self):
        binding = Binding('scope', 'conv-fresh-en', 'gen', 'msg-1', 'run-1', 1)
        en_days = [
            dict(day_index=1, activities=[dict(place_name='Chen Clan Ancestral Hall', verb='visit', period='morning')]),
            dict(day_index=2, activities=[dict(place_name='Canton Tower', verb='visit', period='evening')]),
            dict(day_index=3, activities=[dict(place_name='Shamian Island', verb='walk', period='afternoon')]),
        ]
        with patch.dict(os.environ, {'CJ_LIO_PROMPT_TEMPLATE': '1', 'CJ_LIO_PROMPT_V2': '1'}, clear=False):
            worker = SequenceDiscussionWorker([dict(answer='...', days=en_days, follow_up=None)])
            state = discuss(
                worker, binding, State(binding, status='running'), 'en',
                (PlanningTurn('Plan a 3-day trip to Guangzhou', date(2026, 12, 26)),), (),
                day_count=3, destination='Guangzhou', target_hints=('广州市',),
            )
            self.assertEqual(state.status, 'completed')
            self.assertTrue(worker.prompts[0].startswith('Confirmed destination: Guangzhou (广州市).'))
            self.assertNotIn('Forbidden City', worker.prompts[0])
            self.assertNotIn('故宫', worker.prompts[0])


class CityHistoryIsolation(unittest.TestCase):
    def test_switching_from_beijing_to_guangzhou_prunes_old_beijing_turns_and_refs(self):
        turns = (
            PlanningTurn('帮我规划北京三日游', date(2026, 12, 26)),
            PlanningTurn('第二天想爬慕田峪长城，节奏慢一点', date(2026, 12, 26)),
            PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),
        )
        refs = (
            dict(message_id='m-1', sequence=1),
            dict(message_id='m-2', sequence=2),
        )
        kept_turns, kept_refs = isolate_destination_turns(turns, refs, '广州')
        self.assertEqual([t.text for t in kept_turns], ['规划一个广州三日游'])
        self.assertEqual(kept_refs, ())

        binding = Binding('scope', 'conv-switch', 'gen', 'm-3', 'run-3', 3)
        worker = SequenceDiscussionWorker([dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None)])
        state = discuss(worker, binding, State(binding, status='running'), 'zh', turns, refs,
                        day_count=3, destination='广州')
        self.assertEqual(state.status, 'completed')
        self.assertEqual([m['content'] for m in worker.messages_sent[0]], ['规划一个广州三日游'])
        self.assertEqual(worker.refs_sent[0], ())

    def test_prior_beijing_chat_then_guangzhou_then_same_city_followup_keeps_guangzhou_segment(self):
        turns = (
            PlanningTurn('北京故宫和天安门怎么安排？', date(2026, 12, 26)),
            PlanningTurn('换个城市，规划一个广州三日游', date(2026, 12, 26)),
            PlanningTurn('多安排一些早茶和北京路步行街附近美食，两天还是三天更好？', date(2026, 12, 26)),
        )
        refs = (
            dict(message_id='m-1', sequence=1),
            dict(message_id='m-2', sequence=2),
        )
        kept_turns, kept_refs = isolate_destination_turns(turns, refs, '广州')
        self.assertEqual(
            [t.text for t in kept_turns],
            ['换个城市，规划一个广州三日游', '多安排一些早茶和北京路步行街附近美食，两天还是三天更好？'],
        )
        self.assertEqual(kept_refs, (dict(message_id='m-2', sequence=2),))

    def test_same_city_multiturn_followups_preserve_full_context(self):
        turns = (
            PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),
            PlanningTurn('我们喜欢广式早茶和老建筑，不要太赶', date(2026, 12, 26)),
            PlanningTurn('第三天可以加上北京路步行街和沙面吗？', date(2026, 12, 26)),
        )
        refs = (dict(message_id='m-1', sequence=1), dict(message_id='m-2', sequence=2))
        kept_turns, kept_refs = isolate_destination_turns(turns, refs, '广州')
        self.assertEqual(kept_turns, turns)
        self.assertEqual(kept_refs, refs)

    def test_departure_from_beijing_in_guangzhou_trip_does_not_drop_turn(self):
        turns = (
            PlanningTurn('我从北京出发，想规划一个广州三日游，喜欢慢节奏', date(2026, 12, 26)),
            PlanningTurn('三天，多推荐早茶和陈家祠', date(2026, 12, 26)),
        )
        refs = (dict(message_id='m-1', sequence=1),)
        kept_turns, kept_refs = isolate_destination_turns(turns, refs, '广州')
        self.assertEqual(kept_turns, turns)
        self.assertEqual(kept_refs, refs)

    def test_same_city_multiturn_preserves_allergies_budget_and_mobility_despite_incidental_city_mentions(self):
        """P1-3 regression: once inside target-city segment, incidental comparisons, past visits,
        hometown, transit airports, or regional dishes must NEVER prune earlier target-city turns."""
        incidental_followups = (
            '不要像北京那样太赶，我腿脚不太方便',
            '之前去过北京故宫太累了，这次不要走太多路',
            '我是上海人，不吃辣',
            '在上海虹桥机场中转，下午才到',
            '不想吃重庆小面，吃清淡一点',
        )
        for followup in incidental_followups:
            for closing in ('第三天多安排室内景点', '广州第三天多安排室内景点'):
                with self.subTest(followup=followup, closing=closing):
                    turns = (
                        PlanningTurn('规划一个广州三日游，我对花生严重过敏，预算3000', date(2026, 12, 26)),
                        PlanningTurn(followup, date(2026, 12, 26)),
                        PlanningTurn(closing, date(2026, 12, 26)),
                    )
                    refs = (dict(message_id='m-1', sequence=1), dict(message_id='m-2', sequence=2))
                    kept_turns, kept_refs = isolate_destination_turns(turns, refs, '广州')
                    self.assertEqual(kept_turns, turns)
                    self.assertEqual(kept_refs, refs)

    def test_explicit_switch_away_and_back_still_prunes_abandoned_city_segment(self):
        turns = (
            PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),
            PlanningTurn('算了，改去规划北京三日游', date(2026, 12, 26)),
            PlanningTurn('还是改回规划广州三日游吧', date(2026, 12, 26)),
            PlanningTurn('多安排早茶', date(2026, 12, 26)),
        )
        refs = (
            dict(message_id='m-1', sequence=1),
            dict(message_id='m-2', sequence=2),
            dict(message_id='m-3', sequence=3),
        )
        kept_turns, kept_refs = isolate_destination_turns(turns, refs, '广州')
        self.assertEqual([t.text for t in kept_turns], ['还是改回规划广州三日游吧', '多安排早茶'])
        self.assertEqual(kept_refs, (dict(message_id='m-3', sequence=3),))

    def test_national_flow_prior_beijing_conversation_then_guangzhou_three_days(self):
        """End-to-end NationalLioPlanning flow: prior Beijing context -> '规划一个广州三日游'."""
        first = '帮我规划北京三日游'
        current = '规划一个广州三日游'
        previous = dict(
            authority='plan',
            status='plan_preview',
            city=dict(status='resolved', candidates=[BEIJING_CITY.__dict__], requested_name='北京', source={}),
            facts=dict(
                city=dict(value=dict(query='北京', normalized_name='北京市', province=None, source_index=0, quote='北京'),
                          sources=[dict(message_id='prior-0', quote='北京')]),
                duration_days=dict(value=3, sources=[dict(message_id='prior-0', quote='三日')]),
            ),
            nonplanning_message_ids=[],
        )
        wire = flow(current, city='广州', days=3, intent='plan', index=1, questions=())
        wire['field_sources'] = [dict(field='duration_days', source_index=1, quote='三日')]
        gz_resolution = dict(status='resolved', candidates=[GUANGZHOU_CITY.__dict__], requested_name='广州', source={})
        published, events, lookups, result = run(
            wire, current,
            turns=(original(first), original(current)),
            previous=previous,
            resolution=gz_resolution,
            locale='zh',
            discussion_output=json.dumps(dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None),
                                         ensure_ascii=False),
        )
        self.assertEqual(published, [])
        self.assertEqual(len(lookups), 1)
        self.assertIsNotNone(result)
        self.assertEqual(context(events)['status'], 'plan_preview')
        discussion_inputs = [json.loads(v) for k, v in events if k == 'discussion_input']
        self.assertEqual(len(discussion_inputs), 1)
        sent_messages, sent_system = discussion_inputs[0]
        self.assertEqual([m['content'] for m in sent_messages], [current])
        self.assertTrue(sent_system.startswith('Confirmed destination: 广州.'))
        reply = answer(events)
        self.assertTrue(reply.startswith('广州 · 未保存建议\n'))
        self.assertIn('陈家祠', reply)
        self.assertNotIn('故宫', reply)

    def test_national_flow_bound_beijing_trip_readonly_guangzhou_preview_isolates_history(self):
        """Even when a conversation had a bound Beijing trip and enters read-only preview for Guangzhou,
        earlier Beijing turns are pruned and destination lock is injected."""
        first = '请规划并保存北京三日游'
        current = '规划一个广州三日游'
        previous = dict(
            authority='none',
            status='ready_to_publish',
            authority_barrier_message_id='prior-0',
            city=dict(status='resolved', candidates=[BEIJING_CITY.__dict__], requested_name='北京', source={}),
            facts=dict(
                city=dict(value=dict(query='北京', normalized_name='北京市', province=None, source_index=0, quote='北京'),
                          sources=[dict(message_id='prior-0', quote='北京')]),
            ),
            nonplanning_message_ids=[],
        )
        wire = flow(current, city='广州', days=3, intent='consult', index=1, questions=())
        wire['planning_request_index'] = None
        wire['field_sources'] = [dict(field='duration_days', source_index=1, quote='三日')]
        published, events, lookups, result = run(
            wire, current,
            turns=(original(first), original(current)),
            previous=previous,
            same_destination=False,
            locale='zh',
            discussion_output=json.dumps(dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None),
                                         ensure_ascii=False),
        )
        self.assertEqual((published, lookups), ([], []))
        self.assertIsNotNone(result)
        discussion_inputs = [json.loads(v) for k, v in events if k == 'discussion_input']
        self.assertEqual(len(discussion_inputs), 1)
        sent_messages, sent_system = discussion_inputs[0]
        self.assertEqual([m['content'] for m in sent_messages], [current])
        self.assertTrue(sent_system.startswith('Confirmed destination: 广州.'))
        self.assertTrue(answer(events).startswith('广州 · 未保存建议\n'))

    def test_national_flow_readonly_preview_passes_province_target_hints(self):
        """P1-4 regression: read-only preview passes province/normalized_name and prior resolved city
        hints so district queries like 天河区 (广东省) allow Guangdong landmarks while blocking Beijing bleed."""
        current = '规划一个广东省天河区三日游'
        wire = flow(current, city='天河区', days=3, intent='consult', index=0, questions=())
        wire['planning_request_index'] = None
        wire['city']['province'] = '广东省'
        wire['field_sources'] = [dict(field='duration_days', source_index=0, quote='三日')]
        published, events, lookups, result = run(
            wire, current,
            turns=(original(current),),
            locale='zh',
            discussion_output=json.dumps(dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None),
                                         ensure_ascii=False),
        )
        self.assertEqual((published, lookups), ([], []))
        self.assertIsNotNone(result)
        discussion_inputs = [json.loads(v) for k, v in events if k == 'discussion_input']
        self.assertEqual(len(discussion_inputs), 1)
        self.assertTrue(discussion_inputs[0][1].startswith('Confirmed destination: 天河区 (广东省).'))
        reply = answer(events)
        self.assertTrue(reply.startswith('天河区 · 未保存建议\n'))
        self.assertIn('陈家祠', reply)
        self.assertIn('广州塔', reply)

        # Also verify prior resolved city hints (parent_city='广州市', province='广东省') are passed
        # when the read-only preview continues a previously resolved district.
        yuexiu = CityReference('440104', '越秀区', '广东省', '广州市', 'district', 'Asia/Shanghai')
        prior_text = '我想去越秀区玩'
        followup = '规划一个越秀区三日游'
        previous = dict(
            authority='none',
            status='discussion',
            city=dict(status='resolved', candidates=[yuexiu.__dict__], requested_name='越秀区', source={}),
            facts=dict(
                city=dict(value=dict(query='越秀区', normalized_name='越秀区', province='广东省', source_index=0, quote='越秀区'),
                          sources=[dict(message_id='prior-0', quote='越秀区')]),
            ),
            nonplanning_message_ids=[],
        )
        wire2 = flow(followup, city='越秀区', days=3, intent='consult', index=1, questions=())
        wire2['planning_request_index'] = None
        wire2['field_sources'] = [dict(field='duration_days', source_index=1, quote='三日')]
        published2, events2, lookups2, result2 = run(
            wire2, followup,
            turns=(original(prior_text), original(followup)),
            previous=previous,
            locale='zh',
            discussion_output=json.dumps(dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None),
                                         ensure_ascii=False),
        )
        self.assertEqual((published2, lookups2), ([], []))
        self.assertIsNotNone(result2)
        reply2 = answer(events2)
        self.assertTrue(reply2.startswith('越秀区 · 未保存建议\n'))
        self.assertIn('陈家祠', reply2)


class CrossCityLandmarkGuard(unittest.TestCase):
    def test_detects_major_chinese_city_exclusive_landmarks(self):
        cases = (
            ('广州', '第1天：参观故宫博物院、景山公园、王府井步行街；第2天：登慕田峪长城', ('beijing',)),
            ('Guangzhou', 'Day 1: Visit the Forbidden City and Tiananmen Square. Day 2: Climb Badaling Great Wall.', ('beijing',)),
            ('广州', '第1天：参观兵马俑和大雁塔。', ('xian',)),
            ('北京', '第1天：外滩散步，登东方明珠，游豫园。', ('shanghai',)),
            ('上海', '第1天：宽窄巷子和成都大熊猫繁育研究基地。', ('chengdu',)),
            ('成都', '第1天：打卡洪崖洞和李子坝轻轨。', ('chongqing',)),
            ('重庆', '第1天：游览西湖和灵隐寺。', ('hangzhou',)),
            ('杭州', '第1天：登广州塔（小蛮腰），参观陈家祠和沙面。', ('guangzhou',)),
        )
        for dest, text, expected_foreign in cases:
            with self.subTest(dest=dest, expected=expected_foreign):
                conflict = detect_cross_city_conflict(dest, answer_text=text)
                self.assertIsNotNone(conflict)
                self.assertEqual(conflict.foreign_cities, expected_foreign)

    def test_does_not_false_positive_on_valid_local_names_departures_comparisons_or_side_trips(self):
        safe_cases = (
            ('广州', GUANGZHOU_ANSWER, GUANGZHOU_DAYS, ('规划一个广州三日游',)),
            ('广州', '如果你从北京出发乘高铁到广州，第1天建议先逛陈家祠和北京路步行街。', None, ('我从北京出发规划广州三日游',)),
            ('广州', '相比北京故宫，广州的陈家祠更能体现岭南木雕与砖雕工艺。第1天参观陈家祠，第2天登广州塔。', None, ('规划广州两日游',)),
            ('广州', 'Unlike the Forbidden City in Beijing, Chen Clan Ancestral Hall showcases Lingnan architecture. Day 1: Visit Shamian Island.', None, ('Plan Guangzhou',)),
            ('扬州', '第1天：游览瘦西湖与个园。', None, ('扬州一日游',)),
            ('沈阳', '第1天：参观沈阳故宫与张氏帅府。', None, ('沈阳一日游',)),
            ('上海', '第1天：外滩和豫园；第2天：高铁去苏州游拙政园。', None, ('规划上海两日游，第二天去苏州',)),
            ('北京', BEIJING_CONTAMINATED_ANSWER, BEIJING_CONTAMINATED_DAYS, ('规划北京三日游',)),
        )
        for dest, text, days, traveler_texts in safe_cases:
            with self.subTest(dest=dest, text=text[:30]):
                self.assertIsNone(detect_cross_city_conflict(
                    dest, answer_text=text, days=days, traveler_texts=traveler_texts))

    def test_negated_foreign_city_in_user_turn_does_not_allow_foreign_landmarks(self):
        conflict = detect_cross_city_conflict(
            '广州',
            answer_text='第1天：参观故宫博物院。',
            traveler_texts=('不要北京，规划一个广州三日游',),
        )
        self.assertIsNotNone(conflict)
        self.assertEqual(conflict.foreign_cities, ('beijing',))

    def test_provincial_regional_and_unresolved_destinations_do_not_false_positive(self):
        """P1-4 regression: provincial/regional destinations allow constituent cities while still
        blocking out-of-region bleed; unresolved regions fail open instead of blocking everything."""
        allowed_cases = (
            ('广东', '第1天：广州塔与陈家祠；第2天：深圳湾公园与世界之窗；第3天：惠州西湖，傍晚在西湖散步。'),
            ('云南', '第1天：昆明滇池；第2天：大理洱海；第3天：丽江玉龙雪山。'),
            ('四川', '第1天：成都宽窄巷子与大熊猫繁育研究基地。'),
            ('大湾区', '第1天：广州塔；第2天：深圳湾公园；第3天：香港维多利亚港与澳门大三巴。'),
            ('粤港澳大湾区', '第1天：陈家祠；第2天：太平山顶；第3天：大三巴牌坊。'),
            ('粤西', '第1天：广州塔出发；第2天：湛江湖光岩。'),
            ('某未解析行政区', '第1天：参观陈家祠与广州塔。'),
        )
        for dest, text in allowed_cases:
            with self.subTest(dest=dest):
                self.assertIsNone(detect_cross_city_conflict(dest, answer_text=text))

        blocked_cases = (
            ('广东', '第1天：参观故宫博物院，登慕田峪长城。', ('beijing',)),
            ('云南', '第1天：游览外滩与东方明珠。', ('shanghai',)),
            ('四川', '第1天：参观故宫与天安门广场。', ('beijing',)),
            ('大湾区', '第1天：参观兵马俑与大雁塔。', ('xian',)),
        )
        for dest, text, expected_foreign in blocked_cases:
            with self.subTest(blocked_dest=dest):
                conflict = detect_cross_city_conflict(dest, answer_text=text)
                self.assertIsNotNone(conflict)
                self.assertEqual(conflict.foreign_cities, expected_foreign)

    def test_homonymous_landmarks_and_secondary_short_references_do_not_false_positive(self):
        """P1-4 regression: homonymous landmarks and their subsequent short back-references."""
        safe_cases = (
            ('长沙', '第1天：上午去长沙世界之窗，下午在世界之窗看演出，傍晚逛橘子洲。'),
            ('洛阳', '第1天：前往洛阳白云山避暑，白云山森林覆盖率很高。'),
            ('海宁', '第1天：去海宁钱塘江观潮，钱塘江畔风景壮观。'),
            ('敦煌', '第1天：参观敦煌汉长城遗址，傍晚沿长城看大漠日落。'),
            ('丹东', '第1天：登丹东虎山长城，近距离感受长城起点风光。'),
            ('台北', 'Day 1: Visit Taipei National Palace Museum in the morning. Inside the Palace Museum, see the Jadeite Cabbage.'),
            ('台北', '第1天：参观台北故宫博物院，故宫馆藏非常丰富。'),
            ('沈阳', '第1天：参观沈阳故宫，故宫红墙非常适合拍照。'),
            ('香港', '第1天：参观香港故宫文化博物馆，下午在故宫外维多利亚港海滨散步。'),
            ('惠州', '第1天：漫步惠州西湖，傍晚在西湖边看日落。'),
            ('福州', '第1天：游览福州西湖公园，西湖亭台很适合拍照。'),
        )
        for dest, text in safe_cases:
            with self.subTest(dest=dest):
                self.assertIsNone(detect_cross_city_conflict(dest, answer_text=text))

        # True Beijing bleed into these same cities must still be caught!
        still_blocked = (
            ('敦煌', '第1天：登慕田峪长城、游览颐和园。', ('beijing',)),
            ('丹东', '第1天：登八达岭长城、逛王府井步行街。', ('beijing',)),
            ('沈阳', '第1天：参观天安门广场、登慕田峪长城。', ('beijing',)),
            ('长沙', '第1天：逛深圳湾公园与大梅沙。', ('shenzhen',)),
        )
        for dest, text, expected_foreign in still_blocked:
            with self.subTest(still_blocked_dest=dest):
                conflict = detect_cross_city_conflict(dest, answer_text=text)
                self.assertIsNotNone(conflict)
                self.assertEqual(conflict.foreign_cities, expected_foreign)

    def test_traveler_background_city_mentions_never_allow_foreign_landmarks(self):
        """P1-5 regression: background phrasing ('之前去过/刚从/住在/来自') must NOT whitelist
        the mentioned foreign city; only explicit side-trip/multi-city combos may do so."""
        background_cases = (
            ('之前去过北京，这次想规划广州三日游', '第1天：参观故宫博物院、登慕田峪长城。', ('beijing',)),
            ('我去过北京，这次想规划广州三日游', '第1天：参观故宫博物院。', ('beijing',)),
            ('刚从北京回来，想规划一个广州三日游', '第1天：参观故宫博物院。', ('beijing',)),
            ('我住在上海，帮我规划广州三日游', '第1天：游览外滩与东方明珠。', ('shanghai',)),
            ('我来自北京，想规划广州三日游', '第1天：参观天安门广场与颐和园。', ('beijing',)),
            ('我朋友在北京工作，帮我规划广州三日游', '第1天：参观故宫博物院。', ('beijing',)),
            ('之前去过北京和上海，这次想规划广州三日游', '第1天：游览外滩与豫园。', ('shanghai',)),
            ('I previously visited Beijing and now want a 3-day Guangzhou trip.', 'Day 1: Visit Forbidden City.', ('beijing',)),
        )
        for traveler_text, model_reply, expected_foreign in background_cases:
            with self.subTest(traveler_text=traveler_text):
                conflict = detect_cross_city_conflict(
                    '广州',
                    answer_text=model_reply,
                    traveler_texts=(traveler_text,),
                )
                self.assertIsNotNone(conflict)
                self.assertEqual(conflict.foreign_cities, expected_foreign)

        # Explicit multi-city / side-trip combos MUST allow the requested secondary city
        # while still blocking unrelated background cities!
        combo_allowed = (
            ('广州', '第1天：广州塔；第2天：深圳湾公园。', ('规划广州三日游，顺便去深圳',)),
            ('广州', '第1天：广州塔；第2天：深圳湾公园。', ('帮我规划广州+深圳两日游',)),
            ('上海', '第1天：外滩；第2天：拙政园。', ('规划上海两日游，第二天去苏州',)),
            ('广州', '第1天：广州塔；第2天：深圳湾公园。', ('之前去过北京，这次想规划广州+深圳三日游',)),
        )
        for dest, model_reply, traveler_texts in combo_allowed:
            with self.subTest(combo=traveler_texts[0]):
                self.assertIsNone(detect_cross_city_conflict(
                    dest, answer_text=model_reply, traveler_texts=traveler_texts))

        # In the mixed case ("之前去过北京，这次想规划广州+深圳三日游"), Beijing is STILL blocked!
        mixed_conflict = detect_cross_city_conflict(
            '广州',
            answer_text='第1天：参观故宫博物院。',
            traveler_texts=('之前去过北京，这次想规划广州+深圳三日游',),
        )
        self.assertIsNotNone(mixed_conflict)
        self.assertEqual(mixed_conflict.foreign_cities, ('beijing',))

    def test_guard_blocks_contaminated_output_and_retries_with_correction_prompt(self):
        binding = Binding('scope', 'conv-retry', 'gen', 'msg-1', 'run-retry', 1)
        worker = SequenceDiscussionWorker([
            dict(answer=BEIJING_CONTAMINATED_ANSWER, days=BEIJING_CONTAMINATED_DAYS, follow_up=None),
            dict(answer=GUANGZHOU_ANSWER, days=GUANGZHOU_DAYS, follow_up=None),
        ])
        with self.assertLogs('cj_usage.audit', level='WARNING') as audit:
            state = discuss(
                worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                day_count=3, destination='广州',
            )
        self.assertEqual(worker.calls, [
            ('model.lio_discussion.0', 'model.answer'),
            ('model.lio_discussion.1', 'model.answer'),
        ])
        self.assertIn('CORRECTION REQUIRED:', worker.prompts[1])
        self.assertIn('Confirmed destination: 广州.', worker.prompts[1])
        self.assertEqual(state.status, 'completed')
        self.assertTrue(state.text.startswith('广州 · 未保存建议\n'))
        self.assertIn('陈家祠', state.text)
        self.assertNotIn('故宫', state.text)
        self.assertNotIn('慕田峪', state.text)
        self.assertIsNotNone(read_itinerary_preview(state, 'zh'))
        self.assertTrue(any('LIO_DISCUSSION_CITY_CONFLICT' in line and 'action=retry' in line for line in audit.output))

    def test_guard_degrades_safely_when_retry_conflicts_fails_or_is_malformed(self):
        binding = Binding('scope', 'conv-fallback', 'gen', 'msg-1', 'run-fallback', 1)
        for second_response in (
            dict(answer=BEIJING_CONTAMINATED_ANSWER, days=BEIJING_CONTAMINATED_DAYS, follow_up=None),
            ProviderFailed('retry failed'),
            'not-valid-json',
        ):
            with self.subTest(second=type(second_response).__name__):
                worker = SequenceDiscussionWorker([
                    dict(answer=BEIJING_CONTAMINATED_ANSWER, days=BEIJING_CONTAMINATED_DAYS, follow_up=None),
                    second_response,
                ])
                with self.assertLogs('cj_usage.audit', level='WARNING') as audit:
                    state = discuss(
                        worker, binding, State(binding, status='running'), 'zh',
                        (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                        day_count=3, destination='广州',
                    )
                self.assertEqual(state.status, 'completed')
                self.assertIn(DISCUSSION, state.effects)
                self.assertIsNone(read_itinerary_preview(state, 'zh'))
                self.assertNotIn('故宫', state.text)
                self.assertNotIn('慕田峪', state.text)
                self.assertNotIn('广州 · 未保存建议', state.text)
                self.assertIn('广州', state.text)
                self.assertTrue(any('action=fallback' in line for line in audit.output))

    def test_retry_branch_never_swallows_unknown_or_budget_exceptions(self):
        """P0-2 regression (ADR-0003): retry must never turn ProviderUnknown, clean
        CompleteUnsettledAnswer, BudgetExceeded, or BudgetUnknown into a completed fallback."""
        binding = Binding('scope', 'conv-retry-adr0003', 'gen', 'msg-1', 'run-retry-adr0003', 1)
        propagated_cases = (
            (ProviderUnknown('retry unknown'), ProviderUnknown),
            (BudgetExceeded('budget exceeded'), BudgetExceeded),
            (BudgetUnknown('budget unknown'), BudgetUnknown),
        )
        for exc, expected_type in propagated_cases:
            with self.subTest(exc=type(exc).__name__):
                worker = SequenceDiscussionWorker([
                    dict(answer=BEIJING_CONTAMINATED_ANSWER, days=BEIJING_CONTAMINATED_DAYS, follow_up=None),
                    exc,
                ])
                with self.assertRaises(expected_type) as ctx:
                    discuss(
                        worker, binding, State(binding, status='running'), 'zh',
                        (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                        day_count=3, destination='广州',
                    )
                self.assertIs(type(ctx.exception), expected_type)

        # Clean CompleteUnsettledAnswer on retry propagates with destination presentation.
        clean_worker = SequenceDiscussionWorker([
            dict(answer=BEIJING_CONTAMINATED_ANSWER, days=BEIJING_CONTAMINATED_DAYS, follow_up=None),
            CompleteUnsettledAnswer(GUANGZHOU_ANSWER),
        ])
        with self.assertRaises(CompleteUnsettledAnswer) as clean_ctx:
            discuss(
                clean_worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                day_count=3, destination='广州',
            )
        self.assertTrue(clean_ctx.exception.complete_answer.startswith('广州 · 未保存建议\n'))
        self.assertIn('陈家祠', clean_ctx.exception.complete_answer)

        # Conflicting CompleteUnsettledAnswer on retry raises plain ProviderUnknown (NOT InvalidDiscussionAnswer).
        conflict_worker = SequenceDiscussionWorker([
            dict(answer=BEIJING_CONTAMINATED_ANSWER, days=BEIJING_CONTAMINATED_DAYS, follow_up=None),
            CompleteUnsettledAnswer(BEIJING_CONTAMINATED_ANSWER),
        ])
        with self.assertRaises(ProviderUnknown) as conflict_ctx:
            discuss(
                conflict_worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                day_count=3, destination='广州',
            )
        self.assertIs(type(conflict_ctx.exception), ProviderUnknown)
        self.assertNotIsInstance(conflict_ctx.exception, InvalidDiscussionAnswer)
        self.assertNotIsInstance(conflict_ctx.exception, CompleteUnsettledAnswer)

    def test_guard_blocks_unsettled_cross_city_answer_with_plain_provider_unknown(self):
        """P0-1 regression (ADR-0003): conflicting CompleteUnsettledAnswer raises plain ProviderUnknown
        (never InvalidDiscussionAnswer), so NationalLioPlanning._discuss does NOT swallow it or trigger
        a second paid worker.tools.answer() call."""
        binding = Binding('scope', 'conv-unsettled', 'gen', 'msg-1', 'run-unsettled', 1)
        worker = SequenceDiscussionWorker([
            CompleteUnsettledAnswer('第1天：参观故宫博物院、景山公园。第2天：登慕田峪长城。'),
        ])
        with self.assertLogs('cj_usage.audit', level='WARNING') as audit, self.assertRaises(ProviderUnknown) as ctx:
            discuss(
                worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                day_count=3, destination='广州',
            )
        self.assertIs(type(ctx.exception), ProviderUnknown)
        self.assertNotIsInstance(ctx.exception, InvalidDiscussionAnswer)
        self.assertNotIsInstance(ctx.exception, CompleteUnsettledAnswer)
        self.assertTrue(any('action=block_unsettled' in line for line in audit.output))

        # Verify NationalLioPlanning._discuss lets plain ProviderUnknown propagate (never returns None).
        from cj_api.local_lio_national import NationalLioPlanning
        planning = NationalLioPlanning(database=None, plan_and_save=None)
        worker2 = SequenceDiscussionWorker([
            CompleteUnsettledAnswer('第1天：参观故宫博物院、景山公园。第2天：登慕田峪长城。'),
        ])
        with self.assertRaises(ProviderUnknown) as nat_ctx:
            planning._discuss(
                worker2, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('规划一个广州三日游', date(2026, 12, 26)),), (),
                day_count=3, destination='广州',
            )
        self.assertIs(type(nat_ctx.exception), ProviderUnknown)
        self.assertEqual(len(worker2.calls), 1)

    def test_server_smoke_original_model_attempts_tracks_discussion_retry_key(self):
        """P2-7 regression: Hong Kong smoke reconciles both model.lio_discussion.0 and .1."""
        from contextlib import contextmanager
        from deploy.hk.server_smoke import original_model_attempts
        executed_sql = []

        class FakeDB:
            def execute(self, sql, params=None):
                executed_sql.append(sql)
                return SimpleNamespace(fetchall=lambda: [('attempt-retry',)])

            @contextmanager
            def connect(self, scope):
                yield self

        attempts = original_model_attempts(FakeDB(), 'scope', 'msg-1')
        self.assertEqual(len(attempts), 1)
        query = executed_sql[-1]
        self.assertIn('model.lio_discussion.0', query)
        self.assertIn('model.lio_discussion.1', query)

    def test_real_tools_accepts_discussion_retry_operation_key(self):
        from cj_api.local_app import ISSUER, scope_for
        from cj_api.real_services import RealServices, RealTools
        from cj_message.lio_context import DiscussionPreviewInput
        from cj_usage.metered_exit import BudgetUnknown
        from test_m4_real_services import KEY, Boundaries, sse

        fixture = Boundaries('test_lio_preview_schema_is_bound_to_one_original_discussion')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        subject = 'm4-synthetic-city-guard-retry'
        provider = fixture.provider(sse())
        tools = RealTools(RealServices(provider, KEY, frozenset({subject})))
        binding = Binding(scope_for(ISSUER, subject), 'conv', 'gen', 'msg', 'run', 1)
        prepared = tools.registrations['model.answer'].prepare_input(
            DiscussionPreviewInput([dict(role='user', content='规划一个广州三日游')],
                                   destination_constraint_prompt('广州') + 'Prompt', provider, 3)
        )
        for op_key in ('model.lio_discussion.0', 'model.lio_discussion.1'):
            op = SimpleNamespace(binding=binding, operation_key=op_key, registration_id='model.answer',
                                 command=SimpleNamespace(attempt_id='a-' + op_key, output_limit=12000))
            invoker = prepared.bind_operation(op, lambda: True)
            self.assertTrue(callable(invoker))
        wrong = SimpleNamespace(binding=binding, operation_key='model.lio_discussion.2', registration_id='model.answer',
                                command=SimpleNamespace(attempt_id='a-wrong', output_limit=12000))
        with self.assertRaises(BudgetUnknown):
            prepared.bind_operation(wrong, lambda: True)

    def test_canonical_city_resolves_districts_via_parent_hints(self):
        self.assertEqual(canonical_city('广州'), 'guangzhou')
        self.assertEqual(canonical_city('Canton'), 'guangzhou')
        self.assertEqual(canonical_city('越秀区', hints=('广州市', '广东省')), 'guangzhou')
        self.assertEqual(canonical_city('Shanghai', hints=('北京市',)), 'shanghai')


if __name__ == '__main__':
    unittest.main()
