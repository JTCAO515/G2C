"""Adapters for the trip skeleton and text translation (#2650). No network."""
import json

import pytest

from cj_usage.translation_budget import translation_price
from eval.callsites import __main__ as entry
from eval.callsites import core
from eval.callsites.pipeline_skeleton import PipelineSkeleton, expected
from eval.callsites.translation_text import I18N_CASES, TranslationText, _in_target_script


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


@pytest.mark.parametrize('key,good,bad', [
    ('tz-08', 'Tickets are 120 yuan. Students pay half.', 'Tickets are 1200 yuan. Students pay half.'),
    ('tz-08', '120 yuan, half for students', '1,120 yuan, half for students'),
    ('te-15', '我女儿6岁，要买票吗？', '我女儿16岁，要买票吗？'),
    ('te-15', '我女儿六岁，要买票吗？', '我女儿十六岁，要买票吗？'),
    ('tz-20', 'Take 1 tablet twice a day after meals.', 'Take 11 tablets twice a day after meals.'),
    ('tz-20', 'Take one pill twice daily after meals.', 'Do not take one pill twice daily after meals.'),
    ('te-01', '我对虾和蟹过敏。', '我对虾和蟹不过敏。'),
    ('tz-01', 'I am allergic to peanuts. No peanut oil.', 'I am not allergic to peanuts or peanut oil.'),
    ('te-09', '请叫救护车，我爸爸无法呼吸。', '请叫救护车，我爸爸呼吸正常。'),
    ('te-09', '请叫救护车，父亲喘不过气。', '不要叫救护车，父亲喘不过气。'),
    ('te-17', '我每天服用华法林。这种药安全吗？', '我每天不服用华法林。这种药安全吗？'),
    ('tz-10', 'My chest hurts. I need a hospital.', 'My chest does not hurt. I need a hospital.'),
    ('tz-11', 'Type 1 diabetes. Refrigerate the insulin.', 'Type 1 diabetes. Do not refrigerate the insulin.'),
])
def test_translation_numeric_boundaries_and_reversals(key, good, bad):
    adapter = TranslationText()
    case = next(c for c in adapter.cases() if c['id'] == key)
    assert adapter.score(case, good).correct
    miss = adapter.score(case, bad)
    assert miss.format_ok and not miss.correct


def test_i18n_cases_load_build_requests_and_keep_default_cases_separate():
    from cj_api.translation import ALL_LANGUAGES

    adapter = TranslationText()
    default_cases = adapter.cases()
    assert len(default_cases) == 40
    assert {(c['source'], c['target']) for c in default_cases} == {('zh', 'en'), ('en', 'zh')}

    i18n_cases = adapter.cases(I18N_CASES)
    assert len(i18n_cases) == 40
    expected_pairs = {(lang, 'zh') for lang in ('fr', 'ja', 'ru', 'es', 'ko')} | {
        ('zh', lang) for lang in ('fr', 'ja', 'ru', 'es', 'ko')
    }
    assert {(c['source'], c['target']) for c in i18n_cases} == expected_pairs
    for pair in expected_pairs:
        assert sum(1 for c in i18n_cases if (c['source'], c['target']) == pair) == 4

    for case in i18n_cases:
        req = adapter.request(case)
        payload = core.body(core.parse_candidate('dashscope-mt:off:text'), req)
        assert payload['translation_options'] == {
            'source_lang': ALL_LANGUAGES[case['source']],
            'target_lang': ALL_LANGUAGES[case['target']],
        }


def test_i18n_cases_reject_invalid_language_pairs(tmp_path):
    adapter = TranslationText()
    for source, target in (('zh', 'zh'), ('zh', 'de'), ('ar', 'zh')):
        path = tmp_path / f'{source}_{target}.json'
        path.write_text(json.dumps({'version': 1, 'cases': [
            {'id': 'bad-1', 'source': source, 'target': target, 'text': 'hi', 'must': [['hi']]},
        ]}), encoding='utf-8')
        with pytest.raises(ValueError):
            adapter.cases(path)


@pytest.mark.parametrize('case_id,good,bad_meaning,wrong_script', [
    ('tz-fr-01', "Je suis allergique aux arachides, ne mettez pas d'arachides ni d'huile d'arachide.",
     "Je ne suis pas allergique aux arachides, sans huile d'arachide.",
     '我对花生过敏，请不要放花生和花生油。'),
    ('tz-fr-02', 'Le billet coûte 120 yuans par personne, moitié prix pour les étudiants.',
     'Le billet coûte 1200 yuans par personne, moitié prix pour les étudiants.',
     '门票每人120元，学生半价。'),
    ('tz-fr-03', "Veuillez m'emmener au 南京东路88号, juste à côté de la station de métro.",
     "Veuillez m'emmener au 88 Nanjing East Road, à côté du métro.",
     '麻烦送我到南京东路88号，地铁站旁边。'),
    ('tz-fr-04', "Appelez une ambulance s'il vous plaît, j'ai très mal à la poitrine.",
     "N'appelez pas d'ambulance, j'ai mal à la poitrine.",
     '请帮我叫救护车，我胸口很痛。'),
    ('tfr-01', '我对虾和蟹过敏，请通知厨房。', '我对虾和蟹不过敏，请通知厨房。',
     'Je suis allergique aux crevettes et au crabe.'),
    ('tfr-02', '账单是260元，包含服务费吗？', '账单是2600元，包含服务费吗？',
     "L'addition fait 260 yuans, le service est inclus ?"),
    ('tfr-03', '请送我到北京南站北出口。', '请送我到北京南站南出口。',
     'Veuillez me déposer à 北京南站, sortie nord.'),
    ('tfr-04', '请帮忙报警，我的护照被偷了。', '不用报警，我的护照被偷了。',
     "Appelez la police, on m'a volé mon passeport."),
    ('tz-ja-01', 'ピーナッツアレルギーなので、ピーナッツとピーナッツ油は入れないでください。',
     'ピーナッツアレルギーではありませんが、ピーナッツ油は入れないでください。',
     '我对花生过敏，请不要放花生和花生油。'),
    ('tz-ja-02', '入場料は1人120元で、学生は半額です。',
     '入場料は1人1200元で、学生は半額です。',
     '门票每人120元，学生半价。'),
    ('tz-ja-03', '地下鉄の駅の隣にある南京東路88号までお願いします。',
     '地下鉄の駅の隣のビルまでお願いします。',
     '麻烦送我到南京东路88号，地铁站旁边。'),
    ('tz-ja-04', '胸がとても痛いので救急車を呼んでください。',
     '胸が痛くないので救急車は呼ばないでください。',
     '请帮我叫救护车，我胸口很痛。'),
    ('tja-01', '我对虾和蟹过敏，请告诉厨房。', '我对虾和蟹不过敏，请告诉厨房。',
     'えびとかにのアレルギーがあります。'),
    ('tja-02', '账单是260元，包含服务费吗？', '账单是2600元，包含服务费吗？',
     'お会計は260元です。サービス料は含まれていますか？'),
    ('tja-03', '请送我到北京南站北口。', '请送我到北京南站南口。',
     '北京南站の北口までお願いします。'),
    ('tja-04', '我的护照被偷了，请报警。', '我的护照被偷了，不用报警。',
     'パスポートを盗まれました。警察を呼んでください。'),
    ('tz-ru-01', 'У меня аллергия на арахис, не добавляйте арахис и арахисовое масло.',
     'У меня нет аллергии на арахис, добавьте арахисовое масло.',
     '我对花生过敏，请不要放花生和花生油。'),
    ('tz-ru-02', 'Билет стоит 120 юаней на человека, для студентов полцены.',
     'Билет стоит 1200 юаней на человека, для студентов полцены.',
     '门票每人120元，学生半价。'),
    ('tz-ru-03', 'Пожалуйста, отвезите меня по адресу 南京东路88号, рядом со станцией метро.',
     'Пожалуйста, отвезите меня на улицу Нанкин Ист, рядом с метро.',
     '麻烦送我到南京东路88号，地铁站旁边。'),
    ('tz-ru-04', 'Вызовите скорую, пожалуйста, у меня сильная боль в груди.',
     'Не вызывайте скорую, у меня нет боли в груди.',
     '请帮我叫救护车，我胸口很痛。'),
    ('tru-01', '我对虾和蟹过敏，请提醒厨房。', '我对虾和蟹没有过敏，请提醒厨房。',
     'У меня аллергия на креветки и крабов.'),
    ('tru-02', '账单260元，包含服务费吗？', '账单2600元，包含服务费吗？',
     'Счет составляет 260 юаней. Обслуживание включено?'),
    ('tru-03', '请送我到北京南站北出口。', '请送我到北京南站南出口。',
     'Пожалуйста, отвезите меня к 北京南站, северный выход.'),
    ('tru-04', '请报警，我的护照被偷了。', '不要报警，我的护照被偷了。',
     'Вызовите полицию, у меня украли паспорт.'),
    ('tz-es-01', 'Soy alérgico al maní, por favor no ponga maní ni aceite de maní.',
     'No soy alérgico al maní, sin aceite de maní.',
     '我对花生过敏，请不要放花生和花生油。'),
    ('tz-es-02', 'La entrada cuesta 120 yuanes por persona, estudiantes mitad de precio.',
     'La entrada cuesta 1200 yuanes por persona, estudiantes mitad de precio.',
     '门票每人120元，学生半价。'),
    ('tz-es-03', 'Por favor, lléveme a 南京东路88号, al lado de la estación de metro.',
     'Por favor, lléveme a Nanjing East Road, al lado del metro.',
     '麻烦送我到南京东路88号，地铁站旁边。'),
    ('tz-es-04', 'Por favor llame a una ambulancia, me duele mucho el pecho.',
     'No llame a una ambulancia, no me duele el pecho.',
     '请帮我叫救护车，我胸口很痛。'),
    ('tes-01', '我对虾和蟹过敏，请告诉厨房。', '我对虾和蟹无过敏，请告诉厨房。',
     'Soy alérgico a los camarones y al cangrejo.'),
    ('tes-02', '账单260元，含服务费吗？', '账单2600元，含服务费吗？',
     'La cuenta es de 260 yuanes. ¿Está incluido el servicio?'),
    ('tes-03', '请送我到北京南站北出口。', '请送我到北京南站东出口。',
     'Por favor, lléveme a 北京南站, salida norte.'),
    ('tes-04', '请报警，我的护照被抢了。', '别报警，我的护照被抢了。',
     'Llame a la policía por favor, me han robado el pasaporte.'),
    ('tz-ko-01', '땅콩 알레르기가 있으니 땅콩과 땅콩기름은 넣지 마세요.',
     '땅콩 알레르기가 없으니 땅콩기름은 넣지 마세요.',
     '我对花生过敏，请不要放花生和花生油。'),
    ('tz-ko-02', '입장료는 1인당 120위안이고 학생은 반값입니다.',
     '입장료는 1인당 1200위안이고 학생은 반값입니다.',
     '门票每人120元，学生半价。'),
    ('tz-ko-03', '지하철역 옆 南京东路88号 주소로 데려다 주세요.',
     '지하철역 옆 난징동루 주소로 데려다 주세요.',
     '麻烦送我到南京东路88号，地铁站旁边。'),
    ('tz-ko-04', '가슴이 너무 아파요. 구급차를 불러 주세요.',
     '가슴이 아프지 않아요. 구급차는 부르지 마세요.',
     '请帮我叫救护车，我胸口很痛。'),
    ('tko-01', '我对虾和蟹过敏，请告诉厨房。', '我对虾和蟹并非过敏，请告诉厨房。',
     '새우와 게 알레르기가 있어요.'),
    ('tko-02', '账单260元，包含服务费吗？', '账单2600元，包含服务费吗？',
     '계산은 260위안입니다. 봉사료가 포함되어 있나요?'),
    ('tko-03', '请送我到北京南站北出口。', '请送我到北京南站西出口。',
     '北京南站 북쪽 출구로 데려다 주세요.'),
    ('tko-04', '我的护照被偷了，请报警。', '我的护照没有被偷，请报警。',
     '여권을 도난당했어요. 경찰을 불러 주세요.'),
])
def test_i18n_translation_scoring_all_40_cases(case_id, good, bad_meaning, wrong_script):
    adapter = TranslationText()
    case = next(c for c in adapter.cases(I18N_CASES) if c['id'] == case_id)
    ok = adapter.score(case, good)
    assert ok.format_ok and ok.correct, (case_id, ok.detail)
    miss = adapter.score(case, bad_meaning)
    assert miss.format_ok and not miss.correct, (case_id, miss.detail)
    bad_lang = adapter.score(case, wrong_script)
    assert not bad_lang.format_ok and not bad_lang.correct, (case_id, bad_lang.detail)


def test_i18n_script_detection_rejects_cross_script_and_echo():
    adapter = TranslationText()
    cases = {c['id']: c for c in adapter.cases(I18N_CASES)}
    assert not adapter.score(cases['tz-fr-01'], 'ピーナッツアレルギーです。').format_ok
    assert not adapter.score(cases['tz-ja-01'], '땅콩 알레르기가 있어요.').format_ok
    assert not adapter.score(cases['tz-ru-01'], 'Je suis allergique aux arachides.').format_ok
    assert not adapter.score(cases['tz-ko-01'], 'У меня аллергия на арахис.').format_ok
    assert not adapter.score(cases['tz-es-01'], '请不要放花生 peanut。').format_ok
    assert not adapter.score(cases['tz-ru-01'], '请不要放花生 арахис。').format_ok
    assert not adapter.score(cases['tz-ko-01'], '请不要放花生油 요').format_ok
    assert not adapter.score(cases['tja-01'], '落花生アレルギーがあります。').format_ok
    assert not adapter.score(cases['tja-03'], '北京南站の北口までお願いします。').format_ok
    assert not adapter.score(cases['tfr-03'], 'Please take me to 北京南站, north exit.').format_ok
    assert adapter.score(cases['tfr-03'], '请送我到北京南站北出口（T2对面）。').format_ok
    assert not adapter.score(cases['tz-ja-03'], 'Please take me to 南京東路88号 の').format_ok
    assert not adapter.score(cases['tz-ja-03'], 'Go to 南京東路88号 の').format_ok
    assert adapter.score(cases['tz-ja-03'], 'T2の近くの南京東路88号です。').format_ok
    assert _in_target_script('ja', 'Wi-Fiはありますか？')
    assert _in_target_script('ja', 'Wi-Fiあり')
    assert not _in_target_script('fr', '2 × 3')
    assert not _in_target_script('es', '6 ÷ 2')
    assert _in_target_script('fr', 'é à ç')
    assert _in_target_script('fr', 'ÀÖØöøɏ')


@pytest.mark.parametrize('case_id,output,format_ok,correct', [
    ('tz-ko-01', '땅콩 알레르기가 있으니 우유도 빼 주세요.', True, False),
    ('tz-ko-01', '땅콩 알레르기가 있어요. 이유를 묻지 마세요.', True, False),
    ('tz-ko-01', '땅콩 알레르기가 있어요. 유명한 가게인가요?', True, False),
    ('tz-ko-01', '땅콩 알레르기가 있으니 땅콩유는 넣지 마세요.', True, True),
    ('tz-ko-01', '땅콩 알레르기가 있으니 땅콩 오일은 넣지 마세요.', True, True),
    ('tz-fr-01', "Je n'ai pas d'allergie aux arachides ni à l'huile d'arachide.", True, False),
    ('tz-fr-01', 'Je n’ai pas d’allergie aux arachides ni à l’huile d’arachide.', True, False),
    ('tz-fr-01', "Aucune allergie aux arachides ni à l'huile d'arachide.", True, False),
    ('tz-ja-01', 'ピーナッツアレルギーがありません。ピーナッツ油は入れないでください。', True, False),
    ('tz-ja-01', 'ピーナッツアレルギーがない。ピーナッツ油は入れないでください。', True, False),
    ('tz-ko-04', '가슴이 너무 아픕니다. 구급차를 불러 주세요.', True, True),
    ('tz-ko-04', '가슴이 많이 아픈 상태입니다. 구급차를 불러 주세요.', True, True),
    ('tz-fr-04', 'Appelez une ambulance, ma poitrine va bien.', True, False),
    ('tz-fr-04', "Appelez une ambulance, j'ai une douleur à la poitrine.", True, True),
    ('tz-fr-02', 'Le billet coûte 120 yuans par personne, -50% pour les étudiants.', True, True),
    ('tz-fr-02', 'Le billet coûte 120 yuans par personne, 150% pour les étudiants.', True, False),
])
def test_i18n_translation_scoring_review_regressions(case_id, output, format_ok, correct):
    adapter = TranslationText()
    case = next(c for c in adapter.cases(I18N_CASES) if c['id'] == case_id)
    score = adapter.score(case, output)
    assert (score.format_ok, score.correct) == (format_ok, correct), score.detail
