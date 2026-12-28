"""#2646: de-identification rules. Synthetic strings only."""
import json
import time

import pytest

from cj_trace.redact import VERSION, Counts, _locale_script_present, redact_bytes, redact_text, redact_value


def masked(text):
    counts = Counts()
    return redact_text(text, counts), dict(counts)


@pytest.mark.parametrize('text,expected,kind', [
    ('mail me at anna.k+trip@example.co.uk please', 'mail me at [email] please', 'email'),
    ('Call +86 138 0013 8000 tonight', 'Call [phone] tonight', 'phone'),
    ('my number is 13800138000', 'my number is [phone]', 'phone'),
    ('HK office 2345-6789', 'HK office [phone]', 'phone'),
    ('Call me on 13800138000. Thanks', 'Call me on [phone]. Thanks', 'phone'),
    ('电话13800138000。', '电话[phone]。', 'phone'),
    ('订单号1234567890123456号', '订单号[number]号', 'number'),
    ('card 6222 0212 3456 7890 123', 'card [number]', 'number'),
    ('passport E12345678 expires soon', 'passport [id] expires soon', 'id'),
    ('护照号：X1234567', '护照号：[id]', 'id'),
    ('身份证 110101199003071234', '身份证 [id]', 'id'),
    ('Passport number: 987654321', 'Passport number: [id]', 'id'),
    ('key sk-abcdefghijklmnopqrstuv0123 used', 'key [secret] used', 'secret'),
    ('Authorization: Bearer abcdefghijklmnopqrstuvwxyz.123', 'Authorization: [secret]', 'secret'),
])
def test_identifiers_are_masked(text, expected, kind):
    value, counts = masked(text)
    assert value == expected
    assert counts.get(kind, 0) >= 1


@pytest.mark.parametrize('text', [
    'Arrive 2026-12-09, leave 20261212; the 2025-2026 season',
    'Open 0900-1730, closed Mondays',
    'Flight MU5101 then train G1234, 3.5 km, ¥120',
    '礼拜天去故宫，门票 60 元',
    'Visit Niujie Mosque and the halal food street in Xi\'an',
    'adcode 110105, citycode 010, POI B000A8UIN8',
    'route 2.5 h; 1 234 567 visitors a year',
    'pi is 3.14159265358, not 1.13800138000',
])
def test_ordinary_travel_text_is_kept(text):
    value, counts = masked(text)
    assert value == text and counts == {}


def test_health_sentence_goes_whole_and_the_rest_stays():
    value, counts = masked('我对花生、芒果过敏，想吃北京烤鸭。明天去故宫？')
    assert value == '[health]。明天去故宫？' and counts == {'health': 1}
    value, _ = masked("I'm allergic to peanuts, shellfish. Where can I eat near the hotel?")
    assert value == '[health]. Where can I eat near the hotel?'
    assert masked('You are Lio. The traveler is allergic to nuts.')[0] == 'You are Lio. [health].'
    assert 'shellfish' not in value and 'peanuts' not in value
    for text in ('My son uses a wheelchair', '我怀孕五个月', 'I take insulin twice a day', '我有哮喘'):
        assert masked(text)[0] == '[health]', text


def test_religion_is_masked_only_when_it_is_the_travelers():
    assert masked('I am Muslim and only eat halal food. Recommend lunch.')[0] == '[religion]. Recommend lunch.'
    assert masked('我们是穆斯林')[0] == '[religion]'


def test_coordinates_keep_two_decimals():
    assert masked('near 116.397428,39.909230 now')[0] == 'near 116.40,39.91 now'
    assert masked('version 1.2345,6.7890 build')[0] == 'version 1.23,6.79 build'  # in range: rounded too
    assert masked('ratio 200.12345,95.12345')[0] == 'ratio 200.12345,95.12345'      # not a coordinate


def test_private_keys_hide_the_whole_value():
    counts = Counts()
    value = redact_value({
        'allergies': ['peanut'], 'Phone': '010-1', 'passport_number': 'E1', 'companions': [{'relation': 'son'}],
        'child_ages': [5], 'date_of_birth': '1990-03-07', 'home_address': 'x', 'medical_conditions': 'asthma',
        'lat': 39.9092312, 'lng': 116.3974281, 'location': '116.397428,39.909230',
        'condition': 'Sunny', 'address': '东城区景山前街4号', 'nationality': 'DE', 'empty': {'allergies': []},
    }, counts)
    assert value['allergies'] == '[health]' and value['medical_conditions'] == '[health]'
    assert value['Phone'] == '[phone]' and value['passport_number'] == '[id]'
    assert value['companions'] == '[trip_private]' and value['child_ages'] == '[trip_private]'
    assert value['date_of_birth'] == '[birth]' and value['home_address'] == '[address]'
    assert value['lat'] == 39.91 and value['lng'] == 116.4 and value['location'] == '116.40,39.91'
    # Public place data and travel basics stay readable.
    assert value['condition'] == 'Sunny' and value['address'] == '东城区景山前街4号' and value['nationality'] == 'DE'
    assert value['empty'] == {'allergies': []}
    assert counts['health'] == 2 and counts['coordinate'] == 3


def test_model_input_bytes_keep_their_shape():
    raw = json.dumps({'system': 'Traveler memory: allergic to sesame. Reply in English.',
                      'messages': [{'role': 'user', 'content': 'Email me at x@y.com about day 2'}],
                      'native_tools': [{'type': 'function', 'function': {'name': 'lio_poi2'}}]}).encode()
    counts = Counts()
    value = redact_bytes(raw, counts)
    assert value['system'] == '[health]. Reply in English.'
    assert value['messages'] == [{'role': 'user', 'content': 'Email me at [email] about day 2'}]
    assert value['native_tools'][0]['function']['name'] == 'lio_poi2'
    assert counts == {'health': 1, 'email': 1}


def test_text_that_is_not_json_is_redacted_as_text():
    assert redact_bytes(b'plain answer, call 13800138000') == 'plain answer, call [phone]'
    assert redact_bytes(b'\xff\xfe broken') .endswith('broken')


def test_version_is_stamped():
    assert VERSION == 'lio-trace-redact.2'


@pytest.mark.parametrize('text', [
    'Walk through the Muslim Quarter in Xi\'an', '西什库天主教堂和上海犹太难民纪念馆', 'Visit the Christian church',
    'Stay 2026-12-09 - 2026-12-12', 'Stay 20261209-20261212',
])
def test_places_and_date_ranges_are_kept(text):
    assert masked(text) == (text, {})


@pytest.mark.parametrize('text', [
    'My wife is a devout Catholic', 'Our kids are practicing Buddhists', '我们全家都是穆斯林', 'We keep kosher', '我只吃清真',
])
def test_what_someone_believes_is_masked(text):
    assert masked(text)[0] == '[religion]'


def test_keys_in_any_case_style_and_coordinates_in_any_form():
    counts = Counts()
    value = redact_value({'phoneNumber': '+1 555', 'Date-Of-Birth': '1990-01-01', 'homeAddress': 'x',
                          'latitude': '39.909230', 'location': [116.397428, 39.90923],
                          'note': 'meet at 39.909230, 116.397428'}, counts)
    assert value == {'phoneNumber': '[phone]', 'Date-Of-Birth': '[birth]', 'homeAddress': '[address]',
                     'latitude': '39.91', 'location': [116.4, 39.91], 'note': 'meet at 39.91, 116.40'}


@pytest.mark.parametrize('text', [
    'passport' + ' ' * 50000 + '!', '护照' + '\n' * 50000 + '！', '1 ' * 50000 + 'a', '1.' + '1' * 50000,
    '1.111,' * 20000, 'Bearer ' + ' ' * 50000, 'sk-' + 'a' * 100000 + '!', 'a' * 100000 + '@', 'a.' * 100000,
    'my ' * 50000 + 'x', 'i am ' * 30000, 'my wife is a a a a ' * 20000,
])
def test_hostile_input_costs_linear_time(text):
    started = time.monotonic()
    redact_text(text)
    assert time.monotonic() - started < 1.0


@pytest.mark.parametrize('text, expected', [
    ('card 4111 1111 1111 1111', 'card [card]'), ('卡号6222021234567890128', '卡号[card]'),
    ('amex 378282246310005', 'amex [card]'), ('5555-5555-5555-4444', '[card]'),
    ('ref 4111111111111112', 'ref [number]'), ('passport e1234567 lost', 'passport [id] lost'),
    ('see E12345678.', 'see [id].'), ('11010519491231002X', '[id]'),
])
def test_cards_ids_and_passports(text, expected):
    assert masked(text)[0] == expected


def test_numbers_side_by_side_and_all_caps_key_words():
    assert masked('call 13800138000 13900139000 now')[0] == 'call [phone] [phone] now'
    assert masked('4111 1111 1111 1111 13800138000')[0] == '[number]'
    assert masked('sha 12345678901234567890123')[0] == 'sha [number]'
    assert redact_value({'IDNumber': 'E1', 'PhoneNumber': '1'}, Counts()) == {'IDNumber': '[id]', 'PhoneNumber': '[phone]'}


def test_the_new_chains_safety_profile_and_constraint_findings_are_masked():
    counts = Counts()
    turn = {'safety_profile': {'keys': ['halal', 'no_stairs'], 'taken_back': ['infant']},
            'attempts': [{'checks': [
                {'key': 'halal', 'passed': False, 'codes': ['halal_pork_dish'], 'mode': 'observe', 'quotes': ['Try it']},
                {'key': 'mobility', 'passed': True, 'codes': []},
                {'key': 'sourced', 'passed': False, 'codes': ['unsourced']}]}]}
    out = redact_value(turn, counts)
    assert out['safety_profile'] == '[health]'
    assert out['attempts'][0]['checks'] == [
        {'key': '[health]', 'passed': False, 'codes': ['[health]']},
        {'key': 'mobility', 'passed': True, 'codes': []},
        {'key': 'sourced', 'passed': False, 'codes': ['unsourced']}]
    assert counts['health'] == 2


def test_string_coordinate_arrays_and_non_finite_values():
    counts = Counts()
    value = redact_value({
        'coordinates': ['116.40742', '39.90421'],
        'location': ['-73.98574', 40.74844],
        'center': ['Beijing', 'Shanghai'],
        'position': ['inf', 'nan'],
        'lat': 'nan',
    }, counts)
    assert value['coordinates'] == ['116.41', '39.90']
    assert value['location'] == ['-73.99', 40.75]
    assert value['center'] == ['Beijing', 'Shanghai']
    assert value['position'] == ['inf', 'nan']
    assert value['lat'] == 'nan'
    assert counts == {'coordinate': 2}


def test_bare_jwt_and_secret_key_classes_are_masked_without_touching_usage_counts():
    bare_jwt = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyLTEyMyIsImV4cCI6OTk5OTk5OTk5OX0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c'
    text, counts = masked(f'failed token {bare_jwt}. retry')
    assert text == 'failed token [secret]. retry' and counts == {'secret': 1}
    bearer, bcounts = masked(f'Authorization: Bearer {bare_jwt}')
    assert bearer == 'Authorization: [secret]' and bcounts == {'secret': 1}

    obj_counts = Counts()
    value = redact_value({
        'password': 'synthetic-password-1',
        'accessToken': 'abc',
        'refresh_token': 'def',
        'api_key': 'k',
        'client_secret': 's',
        'authorization': 'Bearer xyz',
        'cookie': 'sid=1',
        'invite_code': 'D1-0000000000aa.abcdefghijklmnopqrstuv',
        'token': 'tok',
        'input_tokens': 120,
        'output_tokens': 45,
        'max_tokens': 1536,
    }, obj_counts)
    for secret_key in ('password', 'accessToken', 'refresh_token', 'api_key', 'client_secret',
                       'authorization', 'cookie', 'invite_code', 'token'):
        assert value[secret_key] == '[secret]', secret_key
    assert value['input_tokens'] == 120 and value['output_tokens'] == 45 and value['max_tokens'] == 1536
    assert obj_counts == {'secret': 9}


@pytest.mark.parametrize('text', [
    'Je suis allergique aux arachides',
    'j\u200bai une al\u200blergie aux arachides',
    'Ｊ’ａｉ ｕｎｅ ａｌｌｅｒｇｉｅ ａｕｘ ａｒａｃｈｉｄｅｓ',
    "j'ai une aller\u2026gie aux arachides",
    'Je suis enceinte',
    'Je me déplace en fauteuil roulant',
    'Je suis cœliaque et sans gluten',
    "J'ai une dépression",
    'У меня диабет',
    'У меня ВИЧ',
    'Я ВИЧ-положительный',
    'У меня СПИД',
    'У меня аллергия на морепродукты',
    'ал\u200bлергия на арахис',
    'Я беременна',
    'отёк горла',
    '私は妊娠中です',
    'エイズです',
    'ピーナッツアレルギーがあります',
    'ｱﾚﾙｷﾞｰがあります',
    'えびが食べれません',
    '車椅子を利用しています',
    'Soy alérgico a los mariscos',
    'soy ale\u200b\u0301rgico',
    'Tengo asma',
    'Soy seropositivo',
    'Tengo VIH',
    'Tengo SIDA',
    'Tengo hipertensión y diabetes',
    'Estoy embarazada',
    'no como maní',
    '땅콩 알레르기가 있어요',
    '땅\u200b콩알레르기가 있어요',
    '당뇨병이 있어 인슐린을 맞습니다',
    '임신 중입니다',
    '저는 에이즈 환자입니다',
    '휠체어를 사용합니다',
])
def test_five_new_locales_health_sentences_are_masked(text):
    value, counts = masked(text)
    assert value == '[health]' and counts == {'health': 1}


@pytest.mark.parametrize('text', [
    'Je suis musulman et je mange halal',
    'Je mange uniquement casher',
    'Je ne mange que casher',
    'Je ne mange jamais de porc',
    'Je fais le jeûne',
    'Je vais à l\u2019église chaque dimanche',
    'Sans porc s\u2019il vous plaît',
    'Я мусульманин и ем только халяль',
    'Я соблюдаю пост в рамадан',
    'Я не ем свинину',
    'ムスリムなのでハラール食だけ食べます',
    'ラマダンで断食しています',
    '豚肉は食べられません',
    '私はベジタリアンです',
    'Soy musulmán',
    'Soy musulmán y solo como halal',
    'Hago ayuno de ramadán',
    'Ayuno durante el ramadán',
    'No como cerdo',
    '무슬림이라 할랄 음식만 먹어요',
    '저는 불교입니다',
    '저는 도교예요',
    '돼지고기는 안 먹어요',
    '비건입니다',
])
def test_five_new_locales_personal_religion_and_diet_are_masked(text):
    value, counts = masked(text)
    assert value == '[religion]' and counts == {'religion': 1}


@pytest.mark.parametrize('text', [
    'Je suis un jeune voyageur qui aime les musées',
    'Je mange du porc',
    'Nous mangeons du porc à Chengdu',
    "Visitez la Grande Mosquée et le quartier musulman de Xi'an",
    'Посетите Великую мечеть и мусульманский квартал в Сиане',
    '西安の清真寺と回民街を歩いてみましょう',
    "Visita la Gran Mezquita y el barrio musulmán en Xi'an",
    '시안의 회민가와 모스크 건축을 구경하세요',
    '시안의 불교 사원과 도교 사원을 방문하세요',
    'Visit the hotel in normal operation hours',
])
def test_five_new_locales_sights_and_false_friends_are_kept(text):
    assert masked(text) == (text, {})


def test_five_new_locales_hostile_input_is_linear():
    for sample in ('eyJ' + 'a' * 50000 + '.', 'je suis ' * 15000, 'soy ' * 20000, 'не ' * 20000):
        started = time.monotonic()
        redact_text(sample)
        assert time.monotonic() - started < 1.0


@pytest.mark.parametrize('locale,text,expected', [
    ('ja', 'my wife is a traveler', False),
    ('ko', 'my wife is a traveler', False),
    ('ru', 'my wife is a traveler', False),
    ('ja', 'アレルギー', True),
    ('ja', '癌', True),
    ('ko', '알레르기', True),
    ('ru', 'диабет', True),
    ('fr', 'allergie', True),
    ('es', 'alergia', True),
])
def test_locale_script_present_avoids_latin_scans_for_ja_and_ko(locale, text, expected):
    assert _locale_script_present(locale, text) is expected


@pytest.mark.parametrize('text,kind', [
    ('sansarachides', 'health'),
    ('aucunegluten', 'health'),
    ('1allergie', 'health'),
    ('allergie1', 'health'),
    ('_allergie_', 'health'),
    ('éallergie', 'health'),
    ('allergieé', 'health'),
    ('cancereu123', 'health'),
    ('1рак', 'health'),
    ('рак123', 'health'),
    ('mal aux genoux', 'health'),
    ("mal à l'estomac", 'health'),
    ("mal a l'estomac", 'health'),
    ('œdème', 'health'),
    ('cœliaque', 'health'),
    ("d'arachides", 'health'),
    ('sans\u2026arachides', 'health'),
    ('mal\u2026aux genoux', 'health'),
    ('Ｊ’ａｉ ｍａｌ ａｕｘ ｇｅｎｏｕｘ', 'health'),
    ('se me hin\u200bchó la boca', 'health'),
    ('diabé\u2026tique', 'health'),
    ('allergi\u200be', 'health'),
    ('j\u2019ai une allergıe aux arachıdes', 'health'),
    ('soy alérgıco', 'health'),
    ('je fais le jeûne', 'religion'),
    ("j'observe le carême", 'religion'),
    ('I am muslım', 'religion'),
    ('I am muſlim', 'religion'),
    ('İ am Muslim', 'religion'),
    ('we Keep Kosher', 'religion'),
    ('café I am Muslim', 'religion'),
    ('xhalal only', 'religion'),
    ('only eat halalx', 'religion'),
    ('i eat halalx', 'religion'),
    ('we eat kosherx', 'religion'),
    ('xfasting for ramadan', 'religion'),
    ('i am fastingx', 'religion'),
    ('I am an orthodox Jew', 'religion'),
    ('I am orthodox jews', 'religion'),
    ('allerg', 'health'),
])
def test_optimized_boundary_and_unicode_matches_are_preserved(text, kind):
    value, counts = masked(text)
    assert value == f'[{kind}]' and counts == {kind: 1}, (text, value, counts)


@pytest.mark.parametrize('text', [
    'je fais le jeune',
    'sansboeuf',
    'sinmaní',
    'безарахиса',
    'безсвинины',
    'se\u200bme\u200bhinchó la boca',
    'mal',
    'sans',
    'no',
    'evito',
    'aller',
    'halal',
    'muslim_x',
    'без',
    'не',
    'café',
    'am I muslim',
])
def test_optimized_near_misses_and_separator_boundaries_are_kept(text):
    assert masked(text) == (text, {})


@pytest.mark.parametrize('text', [
    pytest.param('mal ' * 50000, id='fr-mal'),
    pytest.param('sans ' * 50000, id='fr-sans'),
    pytest.param('no ' * 50000, id='es-no'),
    pytest.param('evito ' * 50000, id='es-evito'),
    pytest.param('allerg' * 50000, id='allerg-repeat'),
    pytest.param('halal ' * 50000, id='en-halal'),
    pytest.param('muslim_x ' * 20000, id='en-muslim-x'),
    pytest.param('без ' * 50000, id='ru-bez'),
    pytest.param('а ' * 50000, id='ru-a'),
    pytest.param('あ ' * 50000, id='ja-a'),
    pytest.param('가 ' * 50000, id='ko-ga'),
    pytest.param('é ' * 50000, id='fr-accent'),
    pytest.param('ı ' * 30000, id='dotless-i'),
    pytest.param('my wife is a a a a café ' * 10000, id='mixed-en-fr'),
])
def test_extended_i18n_hostile_inputs_stay_fast(text):
    started = time.monotonic()
    redact_text(text)
    assert time.monotonic() - started < 1.0


@pytest.mark.parametrize('text,expected_tag', [
    ('Ich brauche einen Rollstuhl am Bahnhof.', '[health]'),
    ('Ich nehme täglich Medikamente gegen Bluthochdruck.', '[health]'),
    ('Ich habe Zöliakie und eine Laktoseintoleranz.', '[health]'),
    ('Ich bin allergisch gegen Erdnüsse und Meeresfrüchte.', '[health]'),
    ('Ich gehe auf Krücken und trage ein Hörgerät.', '[health]'),
    ('Ich bin Muslim und esse nur halal.', '[religion]'),
    ('Wir essen kein Schweinefleisch.', '[religion]'),
    ('Ich bin jüdisch und halte den Schabbat.', '[religion]'),
])
def test_german_health_and_religion_sentences_are_redacted_with_umlauts(text, expected_tag):
    out = redact_text(text)
    assert out == expected_tag + '.', (text, out)


def test_german_religious_landmarks_are_preserved():
    text = 'Wir möchten morgen die Große Moschee und den Himmelstempel besichtigen.'
    assert redact_text(text) == text
