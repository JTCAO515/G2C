"""#2646: de-identification rules. Synthetic strings only."""
import json

import pytest

from cj_trace.redact import VERSION, Counts, redact_bytes, redact_text, redact_value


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
    assert VERSION == 'lio-trace-redact.1'
