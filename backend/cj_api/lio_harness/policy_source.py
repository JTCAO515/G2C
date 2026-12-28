"""Reviewed page metadata for the entry-rules citation, never for model or tool sources (#2838)."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

from cj_strict_json import compact

from .cards import KINDS, check, values_of
from .data import FactCard, pick_localized


CHECK_OFFICIAL_NOTE = {'zh': '请以官方为准。', 'en': 'Please check the official source.'}
CHECK_OFFICIAL_NOTE_I18N = {
    'fr': 'Veuillez consulter la source officielle.',
    'ja': '公式情報をご確認ください。',
    'ru': 'Пожалуйста, проверьте официальный источник.',
    'es': 'Por favor, consulta la fuente oficial.',
    'ko': '공식 출처를 확인해 주세요.',
    'de': 'Bitte prüfen Sie die offizielle Quelle.',
}
REVIEW_OVERDUE_NOTE = {
    'zh': '核实日期已超复核期，请以官方为准。',
    'en': 'This check date is past its review period. Please check the official source.',
}
REVIEW_OVERDUE_NOTE_I18N = {
    'fr': 'Cette date de vérification a dépassé la période de révision. Veuillez consulter la source officielle.',
    'ja': '確認日が再確認期限を過ぎています。公式情報をご確認ください。',
    'ru': 'Дата проверки превысила срок пересмотра. Пожалуйста, проверьте официальный источник.',
    'es': 'Esta fecha de verificación superó el periodo de revisión. Por favor, consulta la fuente oficial.',
    'ko': '확인 날짜가 재검토 기한을 지났습니다. 공식 출처를 확인해 주세요.',
    'de': 'Dieses Prüfdatum liegt nach dem Überprüfungszeitraum. Bitte prüfen Sie die offizielle Quelle.',
}
REQUIRED_SOURCE_FIELDS = ('publisher', 'published_on', 'observed_at', 'url')
NON_ENTRY_POLICY_DOMAINS = frozenset({
    'payment', 'booking', 'attraction', 'business', 'transport', 'travel', 'internet', 'emergency',
})


def check_official_note(locale):
    return pick_localized(CHECK_OFFICIAL_NOTE, CHECK_OFFICIAL_NOTE_I18N, locale)


def review_overdue_note(locale):
    return pick_localized(REVIEW_OVERDUE_NOTE, REVIEW_OVERDUE_NOTE_I18N, locale)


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


@dataclass(frozen=True, kw_only=True)
class PolicyCardFact(FactCard):
    summary: str
    page: SourceCard | None
    review_due: str | None = None
    overdue: bool = False
    missing_fields: tuple = ()


# F01 A8: the Beijing Foreign Affairs Office's English republication, not the NIA original.
# Re-checked against the free filing channels and scam warning (both Beijing FAO republication and
# NIA original c1755806) on 2026-12-26 (batch 2, #3653). A later refresh of the rules must not
# silently extend this independent page review. Renew the digest only after reviewing a changed record.
_A8_DIGEST = '6c45ee2d878b84209fa208b63400dd284c1033361a468adbbb31ebc634517e18'
_PAGE = 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html'
_CHECKED = date(2026, 12, 26)
_REVIEW = date(2027, 1, 25)


_TITLE_MAX = next(field.max_chars for field in KINDS['source'].fields if field.name == 'title')


def _day(value, today):
    """`value` as an ISO day that is not in the future, or None."""
    if type(today) is not date:
        return None
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return value if day.isoformat() == value and day <= today else None


def is_review_overdue(review_due, today):
    """True when `today` (a calendar date) is on or after `review_due` (`date` or ISO YYYY-MM-DD)."""
    if type(today) is not date or review_due is None:
        return False
    if type(review_due) is date:
        due = review_due
    elif isinstance(review_due, str):
        try:
            due = date.fromisoformat(review_due)
        except ValueError:
            return False
        if due.isoformat() != review_due:
            return False
    else:
        return False
    return today >= due


def _iso_day_or_raw(value):
    return value.isoformat() if type(value) is date else value


def _source_row(card, locale, source_index=0):
    """(title, publisher, url, published_on, observed_at) from an F-1 FactCard without guessing missing fields."""
    source_locale = _source_locale(locale)
    sources = getattr(card, 'sources', ()) or ()
    if not isinstance(source_index, int) or isinstance(source_index, bool) or not 0 <= source_index < len(sources):
        return None, None, None, None, None
    source = sources[source_index]
    titles = getattr(card, 'title', None)
    raw_title = titles.get(source_locale) if isinstance(titles, dict) else None
    title = raw_title.strip() if isinstance(raw_title, str) else None
    publishers = getattr(source, 'publisher', None)
    raw_publisher = publishers.get(source_locale) if isinstance(publishers, dict) else None
    publisher = raw_publisher.strip() if isinstance(raw_publisher, str) else None
    url = getattr(source, 'url', None)
    published_on = _iso_day_or_raw(getattr(source, 'published', None))
    observed_at = _iso_day_or_raw(getattr(card, 'verified_on', None))
    return title, publisher, url, published_on, observed_at


def _source_field_problems(title, publisher, url, published_on, observed_at, today):
    """Validate candidate SourceCard values against cards.1 rules and today's calendar bound."""
    values = {
        'title': title,
        'publisher': publisher,
        'url': url,
        'published_on': published_on,
        'observed_at': observed_at,
    }
    problems = list(check('source', values))
    if isinstance(published_on, str) and _day(published_on, today) is None and not any(
            code.endswith(':published_on') for code in problems):
        problems.append('card:future:published_on')
    if isinstance(observed_at, str) and _day(observed_at, today) is None and not any(
            code.endswith(':observed_at') for code in problems):
        problems.append('card:future:observed_at')
    return tuple(problems)


def missing_source_fields(card, locale, today, *, source_index=0):
    """Missing or invalid fields among `REQUIRED_SOURCE_FIELDS` (plus `title` when invalid) for an F-1 FactCard source row."""
    title, publisher, url, published_on, observed_at = _source_row(card, locale, source_index)
    if title is None and publisher is None and url is None and published_on is None and observed_at is None:
        return REQUIRED_SOURCE_FIELDS
    problems = _source_field_problems(title, publisher, url, published_on, observed_at, today)
    bad = {code.rsplit(':', 1)[-1] for code in problems}
    return tuple(field for field in (*REQUIRED_SOURCE_FIELDS, 'title') if field in bad)


def visitor_policy_source(card, locale, today, *, source_index=0):
    """Build a cards.1-valid SourceCard for a non-entry F-1 FactCard, or None when any field is missing or invalid.

    Never invents a publisher from a hostname, never falls back across zh/en for reviewed metadata, and rejects
    future dates, non-HTTPS URLs, and anything rejected by `cards.check('source', ...)`.
    """
    title, publisher, url, published_on, observed_at = _source_row(card, locale, source_index)
    if title is None and publisher is None and url is None and published_on is None and observed_at is None:
        return None
    if _source_field_problems(title, publisher, url, published_on, observed_at, today):
        return None
    return SourceCard(title, publisher, url, published_on, observed_at)


def policy_fact(card, kind, text, sources, locale, today, *, source_index=0):
    """Wrap a non-entry F-1 FactCard with reviewed source-card metadata, strict citation matching, and overdue state."""
    from cj_fact.card_lookup import checked_title

    source_locale = _source_locale(locale)
    conclusions = getattr(card, 'conclusion', None)
    summary = (conclusions[source_locale]
               if isinstance(conclusions, dict) and isinstance(conclusions.get(source_locale), str) else '')
    missing = missing_source_fields(card, source_locale, today, source_index=source_index)
    page = visitor_policy_source(card, source_locale, today, source_index=source_index)
    valid_index = isinstance(source_index, int) and not isinstance(source_index, bool) and source_index >= 0
    expected_key = f'{card.key}:source-{source_index}' if valid_index else None
    expired = is_review_overdue(getattr(card, 'hard_deadline', None), today)
    if expired:
        # Expired cards withhold any conclusion even when official[0].url matches sources[0].url.
        page = None
        summary = ''
    elif page is not None:
        expected_title = checked_title(page.publisher, page.observed_at, source_locale)
        matched = expected_key is not None and any(
            source.key == expected_key and source.url == page.url and source.title == expected_title
            for source in sources
        )
        if not matched:
            page = None
            summary = ''
    elif expected_key is None or not any(source.key == expected_key for source in sources):
        summary = ''
    review_on = getattr(card, 'review_on', None)
    review_due = _iso_day_or_raw(review_on)
    if review_due is not None and not isinstance(review_due, str):
        review_due = None
    overdue = is_review_overdue(review_on, today)
    return PolicyCardFact(
        card.key, kind, text, sources,
        summary=summary, page=page, review_due=review_due, overdue=overdue, missing_fields=missing,
    )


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
            and fact.get('checked_at') == '2026-12-26' and _CHECKED <= today < _REVIEW
            and sha256(compact(fact, sort_keys=True, ensure_ascii=True, allow_nan=False)).hexdigest() == _A8_DIGEST
            and row['publisher'][source_locale] == sources[0].title):
        title, publisher = (('警惕假冒外国人入境卡填报网站', '北京市人民政府外事办公室') if source_locale == 'zh' else
                            ('Beware of fraudulent arrival card websites', 'Foreign Affairs Office of Beijing Municipal Government'))
        page = SourceCard(title, publisher, sources[0].url, row['published'], _CHECKED.isoformat())
    return ArrivalCardFact('entry-rules', 'entry', text, sources, summary=fact['summary'][source_locale], page=page)


def _notice_locale(locale):
    """Effective locale matching pick_localized() for same-language notice deduplication."""
    from ..i18n_locales import FALLBACK_LOCALE, i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return 'zh' if locale == 'zh' else FALLBACK_LOCALE
    return normalize_locale(locale)


def _has_official_notice(body, note, locale):
    """Deduplicate same-language official notices; enabled non-zh/en locales may annotate English card.text."""
    if note in body:
        return True
    effective = _notice_locale(locale)
    if effective == 'zh':
        return '以官方为准' in body
    if effective == 'en':
        lowered = body.lower()
        return 'check the official source' in lowered or 'official source decides' in lowered
    return False


def _has_overdue_notice(body, note, locale):
    """Deduplicate same-language overdue notices; enabled non-zh/en locales may annotate English EXPIRED card.text."""
    if note in body:
        return True
    effective = _notice_locale(locale)
    if effective == 'zh':
        return '已过复核期' in body or '已超复核期' in body
    if effective == 'en':
        return 'past its review' in body.lower()
    return False


def with_source(text, cards, locale):
    # A fact in the prompt alone says nothing about the model's claims. Only the
    # complete reviewed summary or entry_reply's version with its check line qualifies.
    body = text.strip()
    for card in cards:
        if isinstance(card, ArrivalCardFact):
            if body not in (card.summary, card.text):
                continue
            if card.page is not None:
                return text, (card.page,)
            if body == card.summary:
                return body + '\n\n' + check_official_note(locale), ()
            continue
        if isinstance(card, PolicyCardFact):
            if not body or body not in (card.summary, card.text):
                continue
            if card.page is not None:
                if card.overdue:
                    note = review_overdue_note(locale)
                    return (text, (card.page,)) if _has_overdue_notice(body, note, locale) else (body + '\n\n' + note, (card.page,))
                return text, (card.page,)
            if card.overdue:
                note = review_overdue_note(locale)
                return (text, ()) if _has_overdue_notice(body, note, locale) else (body + '\n\n' + note, ())
            note = check_official_note(locale)
            return (text, ()) if _has_official_notice(body, note, locale) else (body + '\n\n' + note, ())
    return text, ()
