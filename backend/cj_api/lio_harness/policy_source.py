"""Reviewed page metadata for the entry-rules citation, never for model or tool sources (#2838)."""
from dataclasses import dataclass
from datetime import date

from .data import FactCard


@dataclass(frozen=True)
class SourceCard:
    title: str
    publisher: str
    url: str
    published_on: str
    observed_at: str
    kind: str = 'source'


@dataclass(frozen=True)
class ArrivalCardFact(FactCard):
    page: SourceCard | None = None


# F01 A8: the Beijing Foreign Affairs Office's English republication, not the NIA original.
# Checked against the free filing channels and scam warning on 2026-12-12. A later
# refresh of the rules must not silently extend this independent page review.
_PAGE = 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html'
_CHECKED = date(2026, 12, 12)
_REVIEW = date(2027, 1, 8)


def entry_fact(text, sources, rules, locale, today):
    if len(sources) != 1 or sources[0].key != 'entry-card:0':
        return FactCard('entry-rules', 'entry', text, sources)
    # entry_turn already withholds entry-card citations from review_due(rules) onwards.
    fact = rules['arrival_card']
    row = fact['sources'][0]
    page = None
    if (sources[0].url == _PAGE and row.get('published') == '2025-12-31'
            and fact.get('checked_at') == '2026-12-08' and _CHECKED <= today < _REVIEW):
        title, publisher = (('警惕假冒外国人入境卡填报网站', '北京市人民政府外事办公室') if locale == 'zh' else
                            ('Beware of fraudulent arrival card websites', 'Foreign Affairs Office of Beijing Municipal Government'))
        page = SourceCard(title, publisher, sources[0].url, row['published'], _CHECKED.isoformat())
    return ArrivalCardFact('entry-rules', 'entry', text, sources, page)


def with_source(text, cards, locale):
    for card in cards:
        if isinstance(card, ArrivalCardFact):
            if card.page is not None:
                return text, (card.page,)
            note = '请以官方为准。' if locale == 'zh' else 'Please check the official source.'
            if ('以官方为准' if locale == 'zh' else 'check the official source') not in text.lower():
                text += '\n\n' + note
    return text, ()
