"""Reviewed page metadata for the entry-rules citation, never for model or tool sources (#2838)."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

from cj_strict_json import compact

from .cards import KINDS
from .data import FactCard, pick_localized


CHECK_OFFICIAL_NOTE = {'zh': '请以官方为准。', 'en': 'Please check the official source.'}
CHECK_OFFICIAL_NOTE_I18N = {
    'fr': 'Veuillez consulter la source officielle.',
    'ja': '公式情報をご確認ください。',
    'ru': 'Пожалуйста, проверьте официальный источник.',
    'es': 'Por favor, consulta la fuente oficial.',
    'ko': '공식 출처를 확인해 주세요.',
}


def _source_locale(locale):
    """Reviewed policy/arrival metadata stays authoritative in zh/en; unknown/new locales fall back to 'en'."""
    from ..i18n_locales import i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return locale
    return 'zh' if normalize_locale(locale) == 'zh' else 'en'


@dataclass(frozen=True)
class SourceCard:
    title: str
    publisher: str
    url: str
    published_on: str
    observed_at: str
    kind: str = 'source'


@dataclass(frozen=True, kw_only=True)
class ArrivalCardFact(FactCard):
    summary: str
    page: SourceCard | None


# F01 A8: the Beijing Foreign Affairs Office's English republication, not the NIA original.
# Checked against the free filing channels and scam warning on 2026-12-12. A later
# refresh of the rules must not silently extend this independent page review.
# F01 A8 reviewed the arrival_card object at 5160afc15, including both summaries and
# the complete source row. Renew the digest only after reviewing a changed record.
_A8_DIGEST = '30f7e4674483edb3b11ec96f64ceaebcc4b2b60a4b298c816d777381fa8580c6'
_PAGE = 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html'
_CHECKED = date(2026, 12, 12)
_REVIEW = date(2027, 1, 8)


_TITLE_MAX = next(field.max_chars for field in KINDS['source'].fields if field.name == 'title')


def _day(value, today):
    """`value` as an ISO day that is not in the future, or None."""
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return value if day.isoformat() == value and day <= today else None


def _policy_page(sources, rules, locale, today):
    """The source card of a country's policy answer: the first cited policy's first reviewed source.

    The card says four things, and each comes from the reviewed row or there is no card: who published it and under
    what title (the row's label is "publisher: title"), the day it was published, and the day the policy was checked.
    """
    if not sources:
        return None
    locale = _source_locale(locale)
    first = sources[0]
    policy = next((row for row in rules['policies'] if first.key == 'entry-' + row['id'] + ':0'), None)
    if policy is None or not policy['sources']:
        return None
    row = policy['sources'][0]
    publisher, separator, title = (row.get('publisher') or {}).get(locale, '').partition('：' if locale == 'zh' else ': ')
    published, checked = _day(row.get('published'), today), _day(policy.get('checked_at'), today)
    if not (separator and publisher.strip() and title.strip() and published and checked) or first.url != row.get('url'):
        return None
    title = title.strip()
    if len(title) > _TITLE_MAX and title.endswith(')') and ' (' in title:
        title = title.rsplit(' (', 1)[0]  # the reviewer's note in brackets goes before the title does
    return SourceCard(title, publisher.strip(), first.url, published, checked)


def entry_fact(text, sources, rules, locale, today):
    source_locale = _source_locale(locale)
    if len(sources) != 1 or sources[0].key != 'entry-card:0':
        page = _policy_page(sources, rules, source_locale, today)
        if page is None:
            return FactCard('entry-rules', 'entry', text, sources)
        # No summary: only the complete code-written answer qualifies for the card (with_source).
        return ArrivalCardFact('entry-rules', 'entry', text, sources, summary='', page=page)
    # entry_turn already withholds entry-card citations from review_due(rules) onwards.
    fact = rules['arrival_card']
    row = fact['sources'][0]
    page = None
    if (sources[0].url == _PAGE and row.get('published') == '2025-12-31'
            and fact.get('checked_at') == '2026-12-08' and _CHECKED <= today < _REVIEW
            and sha256(compact(fact, sort_keys=True, ensure_ascii=True, allow_nan=False)).hexdigest() == _A8_DIGEST
            and row['publisher'][source_locale] == sources[0].title):
        title, publisher = (('警惕假冒外国人入境卡填报网站', '北京市人民政府外事办公室') if source_locale == 'zh' else
                            ('Beware of fraudulent arrival card websites', 'Foreign Affairs Office of Beijing Municipal Government'))
        page = SourceCard(title, publisher, sources[0].url, row['published'], _CHECKED.isoformat())
    return ArrivalCardFact('entry-rules', 'entry', text, sources, summary=fact['summary'][source_locale], page=page)


def with_source(text, cards, locale):
    # A fact in the prompt alone says nothing about the model's claims. Only the
    # complete reviewed summary or entry_reply's version with its check line qualifies.
    body = text.strip()
    for card in cards:
        if not isinstance(card, ArrivalCardFact) or body not in (card.summary, card.text):
            continue
        if card.page is not None:
            return text, (card.page,)
        if body == card.summary:
            note = pick_localized(CHECK_OFFICIAL_NOTE, CHECK_OFFICIAL_NOTE_I18N, locale)
            return body + '\n\n' + note, ()
    return text, ()
