"""#2740: check both venues in the rendered Shaanxi History Museum card."""
import pytest

from cj_fact.card import render, values_on
from cj_fact.card_adapters import from_attractions
from cj_fact.card_lookup import call


CARD = next(c for c in from_attractions() if c.source_id == 'attraction:xian.shaanxi-history-museum')


@pytest.mark.parametrize('locale,main,branch,terms', [
    ('zh', '小寨本馆', '秦汉馆', ('散客', '出示本人有效证件正本', '免预约', '周二', '国家法定节假日除外', '公告')),
    ('en', 'Xiaozhai', 'Qinhan Gallery', ('individual visitors', 'original', 'valid ID', 'without a reservation',
                                        'Tuesdays', 'except on Chinese public holidays', 'notice')),
])
def test_qinhan_exception_is_in_its_own_note_and_expires_with_the_card(locale, main, branch, terms):
    assert CARD.values['requirement'] == 'required'
    assert CARD.values['closed_weekdays'] == (1,)
    note, = (line for line in CARD.exceptions[locale] if branch in line)
    assert all(term in note for term in terms)
    assert '17:00' not in note
    for today in (CARD.verified_on, CARD.review_on):
        text = render(CARD, locale, today).text
        assert main in text and note in text
        assert ('闭馆：周一' if locale == 'zh' else 'closed on Monday') in text
    expired = render(CARD, locale, CARD.hard_deadline)
    assert main not in expired.text and branch not in expired.text
    assert [url for _, _, url in expired.citations] == ['https://www.sxhm.com/guide.html']
    assert not values_on(CARD, CARD.hard_deadline)


@pytest.mark.parametrize('locale,prefill,unconfirmed', [
    ('zh', '每份预填信息最多填 5 人', '每单最多'),
    ('en', 'prefill details for up to 5 visitors per form', 'visitors per order'),
])
def test_prefill_is_not_an_order_and_no_disputed_penalty_is_given(locale, prefill, unconfirmed):
    ok, result = call({'topic': 'attraction.booking', 'city': 'xian', 'place': CARD.title[locale]},
                      CARD.verified_on, locale)
    assert ok
    row, = result['cards']
    assert prefill in row['text'] and unconfirmed not in row['text']
    assert '180' not in row['text']
    assert any(s['url'] == 'https://www.sxhm.com/guide.html' for s in result['sources'])


@pytest.mark.parametrize('place', ['秦汉馆', '陕西历史博物馆秦汉馆', 'Qinhan Gallery'])
def test_qinhan_name_does_not_select_the_main_building_rules(place):
    ok, result = call({'topic': 'attraction.booking', 'city': 'xian', 'place': place}, CARD.verified_on)
    assert ok and result['status'] == 'not_found'
