"""R-2 (#2657): check both the city sent to the resolver and what reaches weather, not the model answer."""
import unittest
from unittest.mock import Mock

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_api import lio_city, lio_weather
from cj_api.lio_harness import loop, tools
from cj_run.core import Denied
from cj_usage.metered_exit import BudgetUnknown
from test_lio_city import data
from test_lio_harness_host import Legacy, WEATHER, Worker, call, run, stored


BEIJING = dict(status='discussion', city=dict(status='resolved', candidates=[dict(name='北京市', adcode='110000')]))


def resolve(_worker, _binding, args):
    return lio_city.resolve(data(), args['query'], args['province'], args['normalized_name'])


def exercise(text, history, *, previous=None, failure=None, fenced=(), mask=None, blocked=loop.NEEDS_CITY):
    worker = Worker([[call('weather', tools.EXAMPLES['weather'])], 'Please confirm the city.'],
                    tools_table={'tool.weather': WEATHER})
    legacy = Legacy(texts=history, previous=previous)
    database = stored(legacy, text, fenced=fenced)
    worker.tools.resolve_city = Mock(side_effect=failure or resolve)
    run(text, worker, legacy, database=database, mask=mask, locale='en' if text.isascii() else 'zh')
    assert not legacy.executed
    queries = [c.args[2] for c in worker.tools.resolve_city.call_args_list]
    assert all(q == dict(query=q['query'], normalized_name=None, province=None) for q in queries)
    codes = [lio_weather.decode_query(args[0]).region for _, reg, args in worker.operations if reg == 'tool.weather']
    events = [v for _, v in worker.events if v.startswith(lio_weather.CITY_EFFECT)]
    assert len(events) == len(codes)
    if not codes:
        assert 'No destination city is confirmed.' in worker.operations[0][2].messages[-1]['content']
        assert worker.operations[-1][2].messages[-1]['content'] == blocked
    return [q['query'] for q in queries], codes


class CityBinding(unittest.TestCase):
    def test_no_guess_from_unknown_mixed_or_unrelated_text(self):
        for text in [
            '我不在北京，明天有雨吗？', 'I am not in Beijing. Is it sunny?',
            '我不在北京，天津明天有雨吗？', '我不在北京，天津明天下雨吗？',
            'Weather in Foshan?', '潮州天气', '南京路会下雨吗', 'Is it cold on Nanjing Road?',
            '我不在北京，明天下雨吗', '上海和天津谁更冷', 'Compare the weather in Beijing and Tianjin',
            'Will it rain in Shanghai or Haikou?', '北京和潮州天气', 'Will it rain in Shenzhen or Foshan?',
            '请把我的名字和证件号码交给天气查询', 'What is the exchange rate?',
        ]:
            with self.subTest(text=text):
                assert exercise(text, ['我上周在北京'], previous=BEIJING) == ([], [])

    def test_an_unrelated_intent_does_not_consult_the_previous_city(self):
        for text in ['我想吃北京烤鸭', '怎么用支付宝？']:
            with self.subTest(text=text):
                assert exercise(text, ['我在北京'], previous=BEIJING, blocked=loop.NOT_FOR_THIS) == ([], [])

    def test_place_search_keeps_its_own_city_on_non_weather_followups(self):
        for question in ('上海有什么好吃的呢？', 'What about restaurants in Shanghai?',
                         '那附近有什么好吃的呢？', 'Any restaurants nearby?'):
            with self.subTest(question=question):
                place = dict(query={}, outcome='found', places=[], routes=[], source=None)
                worker = Worker([[call('place_search', tools.EXAMPLES['place_search'])], 'Here are the results.'],
                                tools_table={'tool.place': place})
                worker.tools.resolve_city = Mock(side_effect=resolve)
                history = ['I am in Beijing', 'Now in Shanghai'] if '附近' in question or 'nearby' in question else ['北京']
                run(question, worker, Legacy(texts=history), locale='en' if question.isascii() else 'zh')
                worker.tools.resolve_city.assert_called_once()
                assert worker.tools.resolve_city.call_args.args[2]['query'] == '上海'
                assert [args[2].adcode for _, reg, args in worker.operations if reg == 'tool.place'] == ['310000']

    def test_existence_questions_bind_the_requested_city_not_the_model_code(self):
        for question in ('Find restaurants in Shanghai.', '上海哪里有餐厅？', 'Where can I eat in Shanghai?',
                         'Can you recommend a restaurant in Shanghai?', 'Where in Shanghai should we eat?',
                         'Could you please help me find a hotel in Shanghai?', '帮我在上海找一家餐厅。',
                         '在上海，哪里能吃饭？', '请问上海哪儿有博物馆？', 'Show me some cafes in Shanghai.',
                         '上海有没有餐厅？', '在上海，有没有餐厅？', '请推荐上海的餐厅。',
                         'Are there any restaurants in Shanghai?', 'In Shanghai, are there any restaurants?',
                         'I am in Shanghai. Any restaurants nearby?'):
            with self.subTest(question=question):
                place = dict(query={}, outcome='found', places=[], routes=[], source=None)
                args = dict(tools.EXAMPLES['place_search'], keyword='restaurant', city='110000')
                worker = Worker([[call('place_search', args)], 'Here are the results.'], tools_table={'tool.place': place})
                worker.tools.resolve_city = Mock(side_effect=resolve)
                run(question, worker, Legacy(texts=['I was in Beijing last week.']),
                    locale='en' if question.isascii() else 'zh')
                worker.tools.resolve_city.assert_called_once()
                assert [args[2].adcode for _, reg, args in worker.operations if reg == 'tool.place'] == ['310000']

    def test_context_and_weather_cannot_supply_a_map_binding(self):
        for question in ('Tell me about Shanghai.', 'We will arrive in Shanghai.', 'Will it rain in Shanghai?'):
            with self.subTest(question=question):
                worker = Worker([[call('place_search', tools.EXAMPLES['place_search'])], 'Which city?'])
                worker.tools.resolve_city = Mock(side_effect=resolve)
                run(question, worker)
                assert '310000' in worker.operations[0][2].messages[-1]['content']
                assert [reg for _, reg, _ in worker.operations] == ['model.tool_turn', 'model.tool_turn']
                assert worker.operations[-1][2].messages[-1]['content'] == tools.needs_city('place_search')

    def test_a_next_stop_does_not_become_a_local_reference(self):
        for prior in ('We will arrive in Shanghai.', 'Restaurants in Foshan, then a train to Shanghai',
                      '我想在佛山吃饭，吃完再去上海。'):
            with self.subTest(prior=prior):
                worker = Worker([[call('place_search', tools.EXAMPLES['place_search'])], 'Which city?'])
                worker.tools.resolve_city = Mock(side_effect=resolve)
                run('Any restaurants nearby?', worker, Legacy(texts=['I am in Beijing', prior]))
                worker.tools.resolve_city.assert_not_called()
                assert worker.operations[-1][2].messages[-1]['content'] == loop.NEEDS_CITY

    def test_place_search_requires_a_unique_destination_or_a_complete_local_reference(self):
        for question in (
            'Find restaurants in Shanghai or Beijing.', 'Do not find a restaurant in Shanghai.',
            'Where can I eat in Foshan before I fly to Shanghai?', 'Find restaurants in Foshan.',
            '请帮我在潮州找一家餐厅，吃完再去北京。', '不要在上海找餐厅。', '北京和上海哪里有餐厅？',
            'Where can I eat in Shanghai Road?', 'Find restaurants in the next city.',
            '潮州附近有什么好吃的？', 'Are there any restaurants in Foshan?',
            'Any restaurants in Foshan before I fly to Beijing?',
            'Before I fly to Beijing, any restaurants in Foshan?',
            'After lunch in Foshan I will be in Beijing', 'Hotels in Zhuhai, then a train to Shanghai',
            '请推荐潮州的餐厅，吃完再去北京。', '我想在佛山吃饭，吃完再去上海。',
            '下一站北京，想先在潮州吃饭', '在北京吃饭后去潮州，哪里有餐厅？',
            '我不在上海，附近有没有餐厅？', '我没在北京，推荐附近的餐厅',
            'I am not in Shanghai, are there any restaurants nearby?',
            'Are there any places to visit in Foshan?', '我不在北京，天津附近有什么好吃的？',
            'Are there any restaurants?', 'Any hotels nearby in Nanning?', '附近', 'I am not in Beijing.',
            '我不想去北京，附近有什么好吃的？', '我已经不住在北京', 'I am no longer in Beijing.',
            '我没在北京，附近有什么美食？', '我上周在北京，潮州附近有什么好吃的？',
            'From Beijing to Foshan, any good restaurants nearby?', 'Beijing or Foshan for museums?',
            '我现在在南京路，附近有什么小吃？', 'Any cafes near Beijing Road?',
        ):
            with self.subTest(question=question):
                worker = Worker([[call('place_search', tools.EXAMPLES['place_search'])], 'Which city?'])
                worker.tools.resolve_city = Mock(side_effect=resolve)
                run(question, worker, Legacy(texts=['我上周在北京'], previous=BEIJING),
                    locale='en' if question.isascii() else 'zh')
                worker.tools.resolve_city.assert_not_called()
                assert [reg for _, reg, _ in worker.operations] == ['model.tool_turn', 'model.tool_turn']
                assert 'No destination city is confirmed.' in worker.operations[0][2].messages[-1]['content']

    def test_place_search_preserves_the_ambiguous_spelling_and_does_not_choose_the_model_code(self):
        for question in ('Find restaurants in Suzhou.', 'Where can I eat in Suzhou?',
                         'Can you recommend a restaurant in Suzhou?', 'What about restaurants in Suzhou?', 'Any museums in Suzhou?'):
            with self.subTest(question=question):
                args = dict(tools.EXAMPLES['place_search'], city='341300')
                worker = Worker([[call('place_search', args)], 'Which city?'])
                worker.tools.resolve_city = Mock(side_effect=resolve)
                run(question, worker, Legacy(texts=['I was in Beijing last week.']))
                worker.tools.resolve_city.assert_called_once()
                assert worker.tools.resolve_city.call_args.args[2] == dict(query='Suzhou', normalized_name=None, province=None)
                assert [reg for _, reg, _ in worker.operations] == ['model.tool_turn', 'model.tool_turn']

    def test_recap_is_not_a_place_request_and_an_intervening_turn_blocks_stale_history(self):
        for question, turns, fenced in (
            ('Can you recap our conversation?', ['I am in Shanghai'], set()),
            ('Any restaurants nearby?', ['I am in Beijing', 'Now in Foshan'], set()),
            ('Any restaurants nearby?', ['I am in Beijing', 'I am in Shanghai'], {'m-1'}),
        ):
            with self.subTest(question=question, turns=turns):
                worker = Worker([[call('place_search', tools.EXAMPLES['place_search'])], 'Please confirm.'])
                worker.tools.resolve_city = Mock(side_effect=resolve)
                legacy = Legacy(texts=turns, previous=BEIJING)
                run(question, worker, legacy, database=stored(legacy, question, fenced=fenced))
                assert [reg for _, reg, _ in worker.operations] == ['model.tool_turn', 'model.tool_turn']
                if fenced or len(turns) > 1:
                    worker.tools.resolve_city.assert_not_called()
                else:
                    assert '310000' in worker.operations[0][2].messages[-1]['content']

    def test_general_turn_cannot_spend_a_place_binding_on_weather(self):
        for question in ('Tell me about Shanghai.', 'Can you recap our conversation?', '回顾一下刚才说的内容'):
            with self.subTest(question=question):
                worker = Worker([[call('weather', tools.EXAMPLES['weather'])], 'Please confirm the city.'])
                worker.tools.resolve_city = Mock(side_effect=resolve)
                run(question, worker, Legacy(texts=['We will arrive in Shanghai.']))
                worker.tools.resolve_city.assert_called_once()
                assert '310000' in worker.operations[0][2].messages[-1]['content']
                assert [reg for _, reg, _ in worker.operations] == ['model.tool_turn', 'model.tool_turn']
                assert worker.operations[-1][2].messages[-1]['content'] == tools.needs_city('weather')

    def test_only_visible_unambiguous_weather_destination(self):
        for text, history, queries, codes in [
            ('明天会下雨吗', ['我上周在北京'], ['北京'], ['110000']),
            ('And tomorrow?', ['Weather in Beijing?'], ['北京'], ['110000']),
            ('那后天呢？', ['北京天气', '明天会下雨吗'], ['北京'], ['110000']),
            ('上海呢？', ['北京天气'], ['上海'], ['310000']),
            ('明天呢？', ['北京天气', '上海呢？'], ['上海'], ['310000']),
            ('明天呢？', ['北京天气', '明天呢？', '后天呢？'], ['北京'], ['110000']),
            ('Will it be sunny in Suzhou?', ['I am in Beijing'], ['Suzhou'], []),
            ('Weather in Suzhou?', ['I am in Beijing'], ['Suzhou'], []),
            ('How about Suzhou?', ['Weather in Beijing?'], ['Suzhou'], []),
            ('天气怎么样？', ['我在北京', '我改去潮州'], [], []),
            ('Weather tomorrow?', ['I was in Beijing', 'How about Atlantis?'], [], []),
            ('无锡呢？', ['北京天气', '我想问地铁'], [], []),
            ('天津呢？', ['我没问北京天气'], [], []),
            ('What about Dalian?', ['I am in Beijing'], [], []),
            ('Weather in 上海 tomorrow?', ['I am in Beijing'], ['上海'], ['310000']),
            ('明天Shanghai天气', ['我在北京'], ['上海'], ['310000']),
            ('芜湖天气', ['我在北京'], [], []),
            ('哈尔滨天气', ['我在北京'], ['哈尔滨'], []),  # absent from this catalogue
        ]:
            with self.subTest(text=text):
                assert exercise(text, history, previous=BEIJING) == (queries, codes)

    def test_a_mask_or_erasure_does_not_promote_an_older_city(self):
        history = ['北京天气', '上海天气']
        assert exercise('明天呢？', history, fenced={'m-1'}) == ([], [])
        assert exercise('明天下雨吗', history, mask=lambda text: text.replace('上海', '[hidden]')) == ([], [])
        assert exercise('上海天气', history, mask=lambda text: text.replace('上海', '[hidden]')) == ([], [])

    def test_city_provider_failure_does_not_retry_or_consult_the_plan(self):
        for failure in [ProviderFailed, ProviderUnknown]:
            with self.subTest(failure=failure):
                assert exercise('天津天气', ['我在北京'], previous=BEIJING, failure=failure('fixture')) == (['天津'], [])

    def test_city_authorization_and_metering_errors_propagate(self):
        for failure in [Denied, BudgetUnknown]:
            with self.subTest(failure=failure):
                with self.assertRaises(failure):
                    exercise('天津天气', ['我在北京'], failure=failure('fixture'))
