"""#2740: preserve the reviewed exception to a regular closing day in both F-1 texts."""
import pytest

from cj_fact.card import render, values_on
from cj_fact.card_adapters import from_attractions


CARDS = {card.source_id.removeprefix('attraction:'): card for card in from_attractions()}


@pytest.mark.parametrize('venue', [
    'beijing.palace-museum', 'beijing.national-museum', 'beijing.prince-gong-mansion',
    'xian.shaanxi-history-museum', 'chengdu.museum', 'shanghai.museum-peoples-square', 'shanghai.museum-east',
])
def test_regular_closure_keeps_its_exception_until_the_hard_deadline(venue):
    card = CARDS[venue]
    east = venue == 'shanghai.museum-east'
    assert card.values['closed_weekdays'] == ((2,) if east else (1,))
    for locale, day, exception in (
        ('zh', '闭馆：周二' if east else '闭馆：周一', '（法定节假日除外，假期安排请查馆方公告）'),
        ('en', 'closed on Tuesday' if east else 'closed on Monday',
         " except on Chinese public holidays. Check the venue's notice for holiday hours"),
    ):
        for today in (card.verified_on, card.review_on):
            text = render(card, locale, today).text
            assert text.count(day + exception) == 1
        expired = render(card, locale, card.hard_deadline)
        assert day not in expired.text and exception not in expired.text
        assert [url for _, _, url in expired.citations] == [s.url for s in card.official]
    assert values_on(card, card.hard_deadline) == {}


@pytest.mark.parametrize('venue,zh,en', [
    ('beijing.tiananmen-square', '固定闭馆日：未知', 'regular closing days: unknown'),
    ('beijing.badaling', '没有固定闭馆日', 'no regular closing day'),
    ('beijing.mao-mausoleum', '闭馆：周一', 'closed on Monday'),
])
def test_unknown_empty_and_unqualified_closures_do_not_gain_an_exception(venue, zh, en):
    card = CARDS[venue]
    for locale, phrase, exception in (('zh', zh, '法定节假日'), ('en', en, 'public holidays')):
        text = render(card, locale, card.verified_on).text
        assert phrase in text and exception not in text
