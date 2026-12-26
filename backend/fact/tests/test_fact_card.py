"""F-1 (#2733): every entry of the five fact data shapes reads as a unified fact card, with two expiry levels."""
import copy
import glob
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from cj_fact import arrival, attraction, business, card_keys, travel, visitor
from cj_fact.card import CURRENT, EXPIRED, REVIEW_DUE, render, state, values_on
from cj_fact.card_adapters import all_cards, from_arrival
from cj_fact.policy import FactFailure

ROOT = Path(__file__).resolve().parents[3]
VISITOR = ROOT / 'knowledge/visitor/entries'
CARDS = all_cards(visitor_dir=VISITOR)
BY_KEY = {card.key: card for card in CARDS}


def test_every_entry_of_every_shape_is_a_card():
    rules, booking = arrival.load_rules(), attraction.load_rules()
    visitor_entries = [entry for path in sorted(glob.glob(str(VISITOR / '*.json'))) for entry in json.loads(Path(path).read_text())]
    expected = (len(rules['policies']) + len(rules['countries']) + 1 + len(booking['rules'])
                + len(travel.load_catalogue()['entries']) + len(business.load_catalogue()['entries']) + len(visitor_entries))
    assert len(CARDS) == expected
    source_ids = {card.source_id for card in CARDS}
    assert {f'visitor:{entry["id"]}' for entry in visitor_entries} <= source_ids
    assert {f'attraction:{rule["id"]}' for rule in booking['rules']} <= source_ids
    assert {f'arrival:country:{row["code"]}' for row in rules['countries']} <= source_ids


@pytest.mark.parametrize('card', CARDS, ids=lambda card: card.key)
def test_each_card_renders_in_both_locales_on_each_level(card):
    days = [card.verified_on, card.review_on - timedelta(days=1), card.review_on, card.hard_deadline,
            card.hard_deadline + timedelta(days=400)]
    for locale in ('zh', 'en'):
        texts = {}
        for day in days:
            rendered = render(card, locale, day)
            assert rendered.state == state(card, day)
            if day >= card.hard_deadline:
                # A venue name may still appear as part of the official channel.
                assert rendered.text.startswith('这条资料已过复核期限' if locale == 'zh' else 'This information is past its review deadline')
            else:
                assert rendered.text.startswith(card.title[locale])
            assert rendered.citations and all(url.startswith(('https://', 'http://')) for _, _, url in rendered.citations)
            texts.setdefault(rendered.state, set()).add(rendered.text)
        assert all(len(group) == 1 for group in texts.values())
        current, expired = texts[CURRENT].pop(), texts[EXPIRED].pop()
        assert card.conclusion[locale] in current and card.conclusion[locale] not in expired
        assert (card.verified_on.isoformat() in current) and (card.verified_on.isoformat() not in expired)
        assert ('以官方为准' if locale == 'zh' else 'official source') in expired
        if REVIEW_DUE in texts:
            due = texts[REVIEW_DUE].pop()
            assert card.conclusion[locale] in due and due != current
            assert ('可能已有变化，以官方为准' if locale == 'zh' else 'may have changed') in due
        if card.hotline:
            assert card.hotline in expired


def test_the_three_levels_by_date():
    card = BY_KEY['attraction.booking.beijing-palace-museum']
    assert card.risk == 'medium'
    assert state(card, card.review_on - timedelta(days=1)) == CURRENT
    assert state(card, card.review_on) == REVIEW_DUE
    assert state(card, card.review_on + timedelta(days=6)) == REVIEW_DUE
    assert state(card, card.review_on + timedelta(days=7)) == EXPIRED
    low = next(card for card in CARDS if card.risk == 'low')
    assert low.hard_deadline - low.review_on == timedelta(days=30)
    texts = {render(card, 'zh', day).text for day in (card.verified_on, card.review_on, card.hard_deadline)}
    assert len(texts) == 3


def test_high_risk_cards_give_no_conclusion_from_the_review_date():
    high = [card for card in CARDS if card.risk == 'high']
    assert {card.domain for card in high} == {'entry', 'payment', 'emergency'}
    for card in high:
        assert card.review_on == card.hard_deadline
        assert state(card, card.review_on - timedelta(days=1)) == CURRENT
        assert state(card, card.review_on) == EXPIRED


def test_review_on_is_the_day_the_old_chain_stops():
    rules, booking = arrival.load_rules(), attraction.load_rules()
    assert BY_KEY['entry.country.cl'].review_on == arrival.review_due(rules)
    for rule in booking['rules']:
        card = BY_KEY['attraction.booking.' + rule['id'].replace('.', '-')]
        assert attraction.match(booking, rule['name']['zh'], today=card.review_on - timedelta(days=1)) is rule
        assert attraction.match(booking, rule['name']['zh'], today=card.review_on) is None
    doc = travel.load_catalogue()
    for entry in doc['entries']:
        card = next(card for card in CARDS if card.source_id == f'travel:{entry["id"]}')
        assert entry in travel.by_topic(doc, entry['topic'], today=card.review_on - timedelta(days=1))
        assert entry not in travel.by_topic(doc, entry['topic'], today=card.review_on)


def test_unknown_items_are_written_as_unknown():
    with_unknown = [card for card in CARDS if card.unknown['zh']]
    assert with_unknown
    for card in with_unknown:
        for locale, word in (('zh', '未知'), ('en', 'unknown')):
            text = render(card, locale, card.verified_on).text
            assert text.count(word) >= len(card.unknown[locale])
    mausoleum = BY_KEY['attraction.booking.beijing-mao-mausoleum']
    assert '放票时间：未知' in render(mausoleum, 'zh', mausoleum.verified_on).text
    assert 'ticket release time: unknown' in render(mausoleum, 'en', mausoleum.verified_on).text
    albania = BY_KEY['entry.country.al']
    assert '其他情况（不符合以上政策时要不要签证）：未知' in render(albania, 'zh', albania.verified_on).text
    metro = BY_KEY['transport.beijing-metro-bank-card']
    assert '其他城市的情况：未知' in render(metro, 'zh', metro.verified_on).text
    # A source without a publication date says so.
    assert '发布日期未知' in render(metro, 'zh', metro.verified_on).text


def test_keys_follow_the_rule_and_are_unique():
    assert len(BY_KEY) == len(CARDS)
    for card in CARDS:
        assert card_keys.check(card.key) == card.key
        assert card.risk in card_keys.GRACE_DAYS
    for key in ('entry.visa_free.unilateral', 'entry.visa_free.uk-canada', 'entry.transit.240h', 'entry.arrival_card',
                'attraction.booking.beijing-palace-museum', 'payment.mainland-payment-options',
                'business.trade_fair_registration.guangzhou-canton-fair-buyer-preregistration'):
        assert key in BY_KEY
    for bad in ('Entry.x', 'entry', 'unknown.x', 'entry.a.b.c.d', 'entry..x', 'entry.x y', 'entry.' + 'x' * 49):
        with pytest.raises(FactFailure):
            card_keys.check(bad)


def test_every_topic_and_domain_is_mapped():
    assert set(card_keys.TOPIC_DOMAIN) == visitor.TOPICS | travel.TOPICS | business.TOPICS
    assert set(card_keys.TOPIC_DOMAIN.values()) <= card_keys.DOMAINS
    assert set(card_keys.RISK.values()) == set(card_keys.GRACE_DAYS) == {'high', 'medium', 'low'}
    assert card_keys.GRACE_DAYS == {'high': 0, 'medium': 7, 'low': 30}


def test_an_entry_policy_ends_the_day_after_valid_until():
    rules = copy.deepcopy(arrival.load_rules())
    end = arrival.review_due(rules) - timedelta(days=10)
    rules['policies'][0]['valid_until'] = end.isoformat()
    card = next(card for card in from_arrival(rules) if card.source_id == f'arrival:policy:{rules["policies"][0]["id"]}')
    assert card.hard_deadline == card.review_on == end + timedelta(days=1)
    assert state(card, end) == CURRENT and state(card, end + timedelta(days=1)) == EXPIRED


def test_verified_by_is_not_shown_and_missing_today_is_an_error():
    unreviewed = next(c for c in CARDS if c.verified_by is None)
    assert unreviewed.verified_by is None
    card = BY_KEY['entry.country.cl']
    assert card.verified_by and card.verified_by.split(' · ')[0] not in render(card, 'zh', card.verified_on).text
    with pytest.raises(FactFailure):
        state(card, '2026-12-09')
    with pytest.raises(FactFailure):
        render(card, 'fr', date(2026, 12, 9))


def test_machine_readable_values_for_trip_checks():
    palace = BY_KEY['attraction.booking.beijing-palace-museum']
    assert palace.values == {'requirement': 'required', 'passport_accepted': True, 'window_days': 7,
                             'release_time': '20:00', 'closed_weekdays': (1,)}
    assert values_on(palace, palace.review_on) == palace.values
    assert values_on(palace, palace.hard_deadline) == {}
    mausoleum = BY_KEY['attraction.booking.beijing-mao-mausoleum']
    assert 'release_time' not in mausoleum.values and 'passport_accepted' not in mausoleum.values
    assert BY_KEY['attraction.booking.beijing-badaling'].values['closed_weekdays'] == ()
    for rule in attraction.load_rules()['rules']:
        card = BY_KEY['attraction.booking.' + rule['id'].replace('.', '-')]
        for name in ('window_days', 'release_time', 'closed_weekdays'):
            assert (name in card.values) == (rule[name] is not None)
        assert card.values.get('passport_accepted') == (True if rule['passport'] == 'accepted' else None)
    for card in CARDS:
        assert card_keys.check_values(card.values) == card.values and card.place_ids == ()
    good = {'min_lead_days': 1, 'visit_minutes': 90, 'walking_load': 'high', 'stairs': True, 'outdoor': False,
            'opens': '08:30', 'closes': '17:00', 'last_entry': '16:10', 'last_service': '23:00'}
    assert card_keys.check_values(good) == good
    for bad in ({'window_days': '7'}, {'release_time': '25:00'}, {'closed_weekdays': (0,)}, {'hours': '9'},
                {'walking_load': 'extreme'}, {'stairs': 1}, {'min_lead_days': -1}, {'visit_minutes': True}):
        with pytest.raises(FactFailure):
            card_keys.check_values(bad)


def test_country_cards_follow_policy_dates():
    rules = copy.deepcopy(arrival.load_rules())
    uk = next(row for row in rules['policies'] if row['id'] == 'uk-canada-visa-free-2026')
    # The policy's own check day: the file's can be later once another policy is re-checked.
    checked = date.fromisoformat(uk['checked_at'])
    gb = next(row for row in rules['countries'] if row['code'] == 'GB')
    # Not yet in force on the check day: listed with its start day.
    uk['valid_from'] = (checked + timedelta(days=60)).isoformat()
    card = next(card for card in from_arrival(rules) if card.key == 'entry.country.gb')
    assert f'自 {uk["valid_from"]} 起' in card.conclusion['zh'] and f'from {uk["valid_from"]}' in card.conclusion['en']
    # Ending before the file's review date: the country card ends with it.
    uk['valid_from'] = None
    uk['valid_until'] = (checked + timedelta(days=5)).isoformat()
    card = next(card for card in from_arrival(rules) if card.key == 'entry.country.gb')
    assert card.review_on == card.hard_deadline == checked + timedelta(days=6)
    # Already over when checked: no policy card, the country card leaves it out, and loading does not fail.
    uk['valid_until'] = (checked - timedelta(days=1)).isoformat()
    cards = {card.key: card for card in from_arrival(rules)}
    assert 'entry.visa_free.uk-canada' not in cards
    assert '免签入境' not in cards['entry.country.gb'].conclusion['zh']
    assert '过境免签' in cards['entry.country.gb'].conclusion['zh']


def test_transit_only_countries_keep_the_transit_warning():
    rules = arrival.load_rules()
    transit_only = [row for row in rules['countries'] if row['policies'] == ['transit-240h']]
    assert transit_only
    for row in transit_only:
        card = BY_KEY[f'entry.country.{row["code"].lower()}']
        assert any('不能用来判断单纯来华旅游' in line for line in card.exceptions['zh'])


def test_policy_titles_are_distinct():
    titles = [card.title['zh'] for card in CARDS if card.source_id.startswith('arrival:policy:')]
    assert len(set(titles)) == len(titles)


def test_the_overstay_card_is_high_risk_with_no_grace_and_the_hotline():
    from datetime import timedelta
    card, = (card for card in all_cards() if card.key == 'entry.stay_overstay.stay-overstay')
    assert (card.domain, card.risk, card.hotline) == ('entry', 'high', '12367')
    assert card.hard_deadline == card.review_on
    assert render(card, 'zh', card.review_on - timedelta(days=1)).state == 'current'
    gone = render(card, 'zh', card.review_on)
    assert gone.state == 'expired' and '非法居留' not in gone.text and '12367' in gone.text
