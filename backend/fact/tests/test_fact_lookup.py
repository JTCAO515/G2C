"""F-2 (#2734): lookup_fact takes one reviewed card by topic; entry rules one policy type at a time."""
from datetime import date, timedelta
import json

import pytest

from cj_fact import card_lookup
from cj_fact.card_lookup import card_for_place, definition, lookup, topics
from cj_fact.policy import FactFailure

TODAY = date(2026, 12, 26)


def call(locale='zh', today=TODAY, **arguments):
    result = lookup(arguments, today=today, locale=locale)
    return result, json.loads(result.content)


def test_the_definition_lists_every_topic_and_takes_only_known_arguments():
    spec = definition()['function']
    assert spec['name'] == 'lookup_fact'
    assert spec['parameters']['properties']['topic']['enum'] == list(topics())
    assert spec['parameters']['additionalProperties'] is False
    assert {'entry.visa_free', 'entry.transit', 'entry.arrival_card', 'entry.country', 'attraction.booking',
            'payment', 'transport', 'emergency'} <= set(topics())


@pytest.mark.parametrize('arguments, message', [
    ({'topic': 'visa'}, 'Unknown topic'),
    ({}, 'Unknown topic'),
    ({'topic': 'entry.country'}, 'needs "passport"'),
    ({'topic': 'attraction.booking', 'city': '北京'}, 'needs "place"'),
    ({'topic': 'attraction.booking', 'place': '故宫'}, 'needs "city"'),
    ({'topic': 'booking.passport_booking.none'}, 'Unknown topic'),
    ({'topic': 'payment', 'when': 'now'}, 'Send an object'),
    ({'topic': 'payment', 'city': ''}, 'short non-empty string'),
    ({'topic': 'payment', 'city': 3}, 'short non-empty string'),
])
def test_errors_the_model_can_act_on(arguments, message):
    result = lookup(arguments, today=TODAY, locale='en')
    body = json.loads(result.content)
    assert not result.ok and message in body['error'] and body['topics'] == list(topics())


def test_entry_rules_one_policy_type_at_a_time():
    unilateral = next(card for card in card_lookup._catalogue()[0] if card.key == 'entry.visa_free.unilateral')
    checked = unilateral.verified_on.isoformat()
    result, body = call(topic='entry.visa_free', passport='Chile')
    assert [card['key'] for card in body['cards']] == ['entry.visa_free.unilateral']
    assert '30 天' in body['cards'][0]['text'] and f'核实于 {checked}' in body['cards'][0]['text']
    assert all(url.startswith('https://') and title.endswith(f'（{checked}核对）') for _, title, url in result.sources)
    _, body = call(topic='entry.transit', passport='智利')
    assert [card['key'] for card in body['cards']] == ['entry.transit.240h']
    # Not on this policy's list: the passport's own card, never a bare "does not apply" (#2821 review B1).
    for passport, key in (('AL', 'entry.country.al'), ('Singapore', 'entry.country.sg'), ('USA', 'entry.country.us')):
        result, body = call(topic='entry.visa_free', passport=passport)
        assert [card['key'] for card in body['cards']] == [key] and result.sources
    _, body = call(topic='entry.arrival_card')
    assert [card['key'] for card in body['cards']] == ['entry.arrival_card']
    _, body = call(topic='entry.country', passport='GB', locale='en')
    assert body['cards'][0]['key'] == 'entry.country.gb' and 'visa-free entry' in body['cards'][0]['text']


def test_a_passport_the_list_does_not_cover_gets_the_embassy_and_12367():
    for topic in ('entry.visa_free', 'entry.transit', 'entry.country'):
        result, body = call(topic=topic, passport='Kenya')
        assert body['status'] == 'not_covered' and '12367' in body['text'] and '使领馆' in body['text']
        assert result.sources


def test_past_the_hard_deadline_there_is_no_conclusion():
    card = next(card for card in card_lookup._catalogue()[0] if card.key == 'entry.visa_free.unilateral')
    _, body = call(today=card.hard_deadline, topic='entry.visa_free', passport='CL')
    text = body['cards'][0]['text']
    assert body['cards'][0]['state'] == 'expired' and '12367' in text and '可免办签证入境' not in text
    palace = card_for_place('北京', '故宫')
    _, body = call(today=palace.review_on, topic='attraction.booking', city='Beijing', place='Forbidden City')
    assert body['cards'][0]['state'] == 'review_due' and '以官方为准' in body['cards'][0]['text']
    _, body = call(today=palace.hard_deadline, topic='attraction.booking', city='北京', place='故宫')
    assert body['cards'][0]['state'] == 'expired' and '需要提前预约' not in body['cards'][0]['text']


def test_places_are_found_by_city_and_name_and_homonyms_are_not():
    assert card_for_place('北京', '故宫').key == 'attraction.booking.beijing-palace-museum'
    assert card_for_place('beijing', 'The Palace Museum').key == 'attraction.booking.beijing-palace-museum'
    assert card_for_place(None, '兵马俑').key == card_for_place('西安', 'Terracotta Warriors').key == \
        'attraction.booking.xian-qin-mausoleum-museum'
    # #2453: same name elsewhere is not this card.
    assert card_for_place('台北', '故宫') is None
    assert card_for_place('上海', '故宫') is None
    _, body = call(topic='attraction.booking', city='台北', place='故宫')
    assert body['status'] == 'not_found' and '未知' in body['text']


def test_city_cards_for_the_city_named_then_nationwide_never_another_city():
    # #2437: a named city gets its own card.
    _, body = call(topic='transport', city='成都')
    keys = [card['key'] for card in body['cards']]
    assert keys[0] == 'transport.chengdu-metro-qr'
    assert not any(key.startswith(('transport.beijing', 'transport.shanghai')) for key in keys)
    _, body = call(topic='booking.passport_booking', city='Beijing', locale='en')
    assert 'booking.passport_booking.beijing-badaling-passport' in [card['key'] for card in body['cards']]
    assert len(body['cards']) <= card_lookup.MAX_CARDS


def test_unknown_items_and_missing_cards_say_unknown():
    _, body = call(topic='attraction.booking', city='北京', place='毛主席纪念堂')
    assert '放票时间：未知' in body['cards'][0]['text']
    _, body = call(topic='attraction.booking', city='北京', place='未收录测试公园')
    assert body['status'] == 'not_found' and '未知' in body['text']


def test_a_bad_call_from_code_is_an_error():
    with pytest.raises(FactFailure):
        lookup({'topic': 'payment'}, today='2026-12-09', locale='zh')
    with pytest.raises(FactFailure):
        lookup({'topic': 'payment'}, today=TODAY, locale='fr')


def test_call_never_raises_and_returns_plain_data():
    ok, payload = card_lookup.call({'topic': 'payment', 'city': 'Beijing'}, TODAY)
    assert ok and payload['status'] == 'found' and json.loads(json.dumps(payload)) == payload
    checked_by_key = {row['key']: row['checked_on'] for row in payload['cards']}
    assert payload['sources'] and all(
        source['title'].endswith(f"(checked {checked_by_key[source['key'].split(':', 1)[0]]})")
        for source in payload['sources']
    )
    for bad in ('payment', None, {'topic': 'nope'}, {'topic': 'payment', 'city': ['x']}):
        ok, payload = card_lookup.call(bad, TODAY, 'zh')
        assert not ok and 'error' in payload
    ok, payload = card_lookup.call({'topic': 'payment'}, '2026-12-09')
    assert not ok and 'not available' in payload['error']
    from unittest import mock
    with mock.patch('cj_fact.card_lookup._catalogue', side_effect=OSError('disk')):
        ok, payload = card_lookup.call({'topic': 'payment'}, TODAY)
    assert not ok and 'not available' in payload['error']


def test_passport_names_people_use():
    for name, key in (('UK', 'entry.country.gb'), ('U.K.', 'entry.country.gb'), ('英国', 'entry.country.gb'),
                      ('US', 'entry.country.us'), ('Korea', 'entry.country.kr'), ('Czechia', 'entry.country.cz')):
        _, body = call(topic='entry.country', passport=name)
        assert body['status'] == 'found' and body['cards'][0]['key'] == key, name


def test_without_a_city_only_nationwide_cards_or_a_request_for_the_city():
    _, body = call(topic='transport')
    assert body['cards'] and all(not card['key'].startswith(('transport.beijing', 'transport.chengdu', 'transport.shanghai'))
                                 for card in body['cards'])
    result = lookup({'topic': 'entry.visa_channel'}, today=TODAY, locale='en')
    body = json.loads(result.content)
    assert not result.ok and body['cities'] == ['guangzhou'] and 'send "city"' in body['error']


def test_a_malformed_catalogue_is_unavailable_not_an_exception():
    from unittest import mock
    with mock.patch('cj_fact.card_lookup._catalogue', side_effect=KeyError('title')):
        ok, payload = card_lookup.call({'topic': 'payment'}, TODAY)
        assert not ok and 'not available' in payload['error']
        assert 'enum' not in definition()['function']['parameters']['properties']['topic']
