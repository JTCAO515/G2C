"""Adapters for the trip skeleton and text translation (#2650). No network."""
import json

import pytest

from cj_usage.translation_budget import translation_price
from eval.callsites import __main__ as entry
from eval.callsites import core
from eval.callsites.pipeline_skeleton import PipelineSkeleton, expected
from eval.callsites.translation_text import TranslationText


def skeleton_for(case):
    def place(n):
        return dict(name_zh=f'地点{n}', name_en=f'Place {n}')
    days, n = [], 0
    for recipe in expected(case):
        sights = [place(n := n + 1) for _ in range(recipe.sights)]
        meals = [dict(period=period, place=place(n := n + 1)) for period in recipe.meals]
        days.append(dict(day_index=recipe.day_index, area='中心', sights=sights, meals=meals))
    return dict(version='LIO-exploration-plan-skeleton.1', title='t', days=days,
                lodging=dict(area='中心', recommendations=[place(901), place(902)]))


def test_every_skeleton_case_has_an_answer_production_accepts():
    adapter = PipelineSkeleton()
    cases = adapter.cases()
    assert len(cases) == 40 and {case['locale'] for case in cases} == {'zh', 'en'}
    for case in cases:
        score = adapter.score(case, json.dumps(skeleton_for(case), ensure_ascii=False))
        assert score.format_ok and score.correct, (case['id'], score.detail)


def test_skeleton_tells_a_schema_miss_from_a_recipe_miss():
    adapter = PipelineSkeleton()
    case = adapter.cases()[0]
    assert not adapter.score(case, 'here is your plan').format_ok
    short = skeleton_for(case)
    short['days'][0]['sights'].pop()
    score = adapter.score(case, json.dumps(short, ensure_ascii=False))
    assert score.format_ok and not score.correct


def test_skeleton_candidates_send_the_output_mode_they_name():
    adapter = PipelineSkeleton()
    request = adapter.request(adapter.cases()[0])
    strict = core.body(core.parse_candidate('dashscope:off:json_schema'), request)
    assert strict['response_format']['json_schema']['strict'] is True
    loose = core.body(core.parse_candidate('deepseek:low'), request)
    assert loose['response_format'] == dict(type='json_object') and 'JSON schema' in loose['messages'][0]['content']
    with pytest.raises(ValueError):
        core.parse_candidate('deepseek:off:json_schema')


def test_skeleton_output_limit_is_productions():
    from cj_agent.provider import M4_REAL_OUTPUT_TOKENS
    adapter = PipelineSkeleton()
    assert adapter.request(adapter.cases()[0])['max_tokens'] == M4_REAL_OUTPUT_TOKENS


def test_mt_request_is_the_products():
    adapter = TranslationText()
    case = next(c for c in adapter.cases() if c['source'] == 'en')
    payload = core.body(core.parse_candidate('dashscope-mt:off:text'), adapter.request(case))
    assert payload['model'] == 'qwen-mt-flash' and payload['max_tokens'] == 2048
    assert payload['messages'] == [dict(role='user', content=case['text'])]
    assert payload['translation_options'] == dict(source_lang='English', target_lang='Chinese')
    assert 'response_format' not in payload and 'enable_thinking' not in payload


def test_mt_price_matches_the_product_ledger():
    receipt = dict(service='translation.1', region='cn-beijing', model_id='qwen-mt-flash',
                   usage=dict(input_tokens=1000, output_tokens=1000))
    price_in, price_out = core.parse_candidate('dashscope-mt:off:text').price()
    assert translation_price(receipt) == 1000 * price_in + 1000 * price_out


@pytest.mark.parametrize('case_id,output,format_ok,correct', [
    ('tz-01', 'I am allergic to peanuts, please do not use peanuts or peanut oil.', True, True),
    ('tz-01', 'I am allergic to nuts, please do not add them.', True, False),
    ('tz-01', '我对花生过敏，请不要放花生和花生油。', False, False),
    ('te-01', '我对虾和螃蟹过敏，请告诉厨房，蟹类也不行。', True, True),
    ('te-01', '请告诉厨房。', True, False),
    ('te-01', 'I am allergic to shrimp and crab.', False, False),
])
def test_translation_scoring(case_id, output, format_ok, correct):
    adapter = TranslationText()
    case = next(c for c in adapter.cases() if c['id'] == case_id)
    score = adapter.score(case, output)
    assert (score.format_ok, score.correct) == (format_ok, correct), score.detail


def test_dashscope_keys_are_the_evaluation_key_for_both_dashscope_suppliers():
    assert entry.KEY_ITEMS['dashscope-mt'] == entry.KEY_ITEMS['dashscope'] == 'g2c-dashscope-eval'


@pytest.mark.parametrize('arguments', [['pipeline_skeleton', '--candidates', 'dashscope:off:json_schema', '--limit', '2'],
                                       ['translation_text', '--candidates', 'dashscope-mt:off:text', '--limit', '2']])
def test_cli_runs_offline(capsys, arguments):
    assert entry.main(arguments) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['real'] is False and result['spent_cny'] == 0
