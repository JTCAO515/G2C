"""F-8 (#2740): lookup_fact must not repeat time-sensitive facts from an expired title."""
from datetime import timedelta
import re

import pytest

from cj_fact.card_adapters import all_cards
from cj_fact.card_lookup import call


CARDS = {card.key: card for card in all_cards()}


@pytest.mark.parametrize('key', [
    'entry.visa_free.unilateral',
    'entry.visa_free.uk-canada',
    'entry.visa_free.brunei',
    'entry.transit.240h',
    'entry.cross_border_rail_immigration.xwk-co-location',
])
@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_lookup_withholds_title_facts_from_the_hard_deadline(key, locale):
    card = CARDS[key]
    topic = key.rsplit('.', 1)[0]
    for offset in (-1, 0, 1):
        ok, payload = call({'topic': topic}, card.hard_deadline + timedelta(days=offset), locale)
        assert ok
        row, = (item for item in payload['cards'] if item['key'] == key)
        text = row['text']
        if offset < 0:
            assert row['state'] == 'current'
            assert text.startswith(card.title[locale])
            continue
        assert row['state'] == 'expired'
        assert card.title[locale] not in text
        assert '12367' in text
        urls = [s['url'] for s in payload['sources'] if s['key'].startswith(key + ':')]
        assert urls == [source.url for source in card.official]
        if topic == 'entry.cross_border_rail_immigration':
            assert ('西九龙' if locale == 'zh' else 'West Kowloon') not in text
        else:
            assert not re.search(r'\d+\s*(?:天|国|days?|countries|country)', text, re.I)
