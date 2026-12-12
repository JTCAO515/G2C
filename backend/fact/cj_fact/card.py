"""The unified fact card (F-1, #2733): one view over the reviewed fact data, for the new chain only.

Fields, who fills them and what happens when one is missing: docs/design/fact-card.md. A card is read from the
existing data by cj_fact.card_adapters; the data files and the old readers are not changed.

Two expiry levels, on the Beijing calendar day:
- current     (today < review_on): the conclusion, with "checked on <day>".
- review_due  (review_on <= today < hard_deadline): the same conclusion, but "may have changed, the official
  source decides", with the official channel. Only medium and low risk cards have such days (card_keys.GRACE_DAYS).
- expired     (today >= hard_deadline): no conclusion, only the official channel and hotline.
"""
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from . import card_keys
from .policy import FactFailure

CURRENT, REVIEW_DUE, EXPIRED = 'current', 'review_due', 'expired'
LOCALES = ('zh', 'en')


@dataclass(frozen=True)
class CardSource:
    url: str
    publisher: dict | None = None   # {'zh','en'}; None when the data does not name the publisher
    published: date | None = None    # None when the data does not give the publication day


@dataclass(frozen=True)
class FactCard:
    key: str
    source_id: str
    title: dict            # {'zh','en'}
    conclusion: dict       # {'zh','en'}
    applies: dict          # {'zh': (...), 'en': (...)}
    exceptions: dict
    covers: dict
    unknown: dict          # items this card should state but the data does not: each rendered as 未知 / unknown
    sources: tuple         # CardSource
    official: tuple        # CardSource: the channel left when the card gives no conclusion
    hotline: str | None
    verified_on: date
    verified_by: str | None
    review_on: date
    hard_deadline: date
    values: dict = None     # card_keys.VALUE_KEYS -> typed value; read through values_on, never past the hard deadline
    place_ids: tuple = ()   # AMap ids of the place a card is about; empty until F-8 adds them to the data
    # What lookup_fact (F-2) selects on; empty means not tied to one: nationwide, or every passport.
    cities: tuple = ()      # city slugs: beijing, xian, guangzhou ...
    countries: tuple = ()   # ISO codes of the passports the card is about
    names: tuple = ()       # place names and aliases (attraction cards), matched as attraction.normalized does

    @property
    def domain(self):
        return self.key.split('.')[0]

    @property
    def risk(self):
        return card_keys.RISK[self.domain]

    def __post_init__(self):
        card_keys.check(self.key)
        for name in ('title', 'conclusion'):
            value = getattr(self, name)
            if type(value) is not dict or value.keys() != set(LOCALES) or not all(type(value[k]) is str and value[k].strip() for k in LOCALES):
                raise FactFailure('invalid_fact_card')
        for name in ('applies', 'exceptions', 'covers', 'unknown'):
            value = getattr(self, name)
            if (type(value) is not dict or value.keys() != set(LOCALES) or type(value['zh']) is not tuple
                    or type(value['en']) is not tuple or len(value['zh']) != len(value['en'])):
                raise FactFailure('invalid_fact_card')
        if not self.covers['zh'] or not self.sources or not self.official:
            raise FactFailure('invalid_fact_card')
        if not self.verified_on < self.review_on <= self.hard_deadline:
            raise FactFailure('invalid_fact_card_dates')
        object.__setattr__(self, 'values', card_keys.check_values({} if self.values is None else dict(self.values)))
        for name in ('place_ids', 'cities', 'countries', 'names'):
            value = getattr(self, name)
            if type(value) is not tuple or not all(type(item) is str and item for item in value):
                raise FactFailure('invalid_fact_card')


def state(card, today):
    if type(today) is not date:
        raise FactFailure('invalid_fact_card_date')
    if today >= card.hard_deadline:
        return EXPIRED
    return REVIEW_DUE if today >= card.review_on else CURRENT


def values_on(card, today):
    """The card's machine-readable values on `today`; none once it is past its hard deadline (then all unknown)."""
    return {} if state(card, today) == EXPIRED else dict(card.values)


@dataclass(frozen=True)
class Rendered:
    key: str
    state: str
    text: str
    citations: tuple  # (key, title, url), as LioCitation and lio_harness.Source take them


def _publisher(source, locale):
    return source.publisher[locale] if source.publisher else urlsplit(source.url).hostname


def _cite(card, prefix, sources, locale):
    return tuple((f'{card.key}:{prefix}{index}', _publisher(source, locale), source.url) for index, source in enumerate(sources))


def _official(card, locale):
    names = ('、' if locale == 'zh' else ', ').join(_publisher(source, locale) for source in card.official)
    if card.hotline:
        names += (f'，或拨打 {card.hotline}' if locale == 'zh' else f', or call {card.hotline}')
    return names


def render(card, locale, today):
    """The card as text for one locale on one day, with its citations."""
    if locale not in LOCALES:
        raise FactFailure('invalid_fact_card_locale')
    zh = locale == 'zh'
    level = state(card, today)
    if level == EXPIRED:
        # A title can itself state the stay limit or where to clear immigration.
        text = (f'这条资料已过复核期限，我先不下结论。请以官方为准：{_official(card, locale)}。' if zh else
                'This information is past its review deadline, so I will not draw a conclusion. '
                f'Please check the official source: {_official(card, locale)}.')
        return Rendered(card.key, level, text, _cite(card, 'official-', card.official, locale))
    title = card.title[locale]
    parts = [f'{title}：{card.conclusion[locale]}' if zh else f'{title}: {card.conclusion[locale]}']
    sep = '；' if zh else '; '
    if card.applies[locale]:
        parts.append(('适用：' if zh else 'Applies: ') + sep.join(card.applies[locale]))
    if card.exceptions[locale]:
        parts.append(('例外与限制：' if zh else 'Exceptions and limits: ') + sep.join(card.exceptions[locale]))
    if card.unknown[locale]:
        parts.append(('未核实：' if zh else 'Not confirmed: ')
                     + sep.join(f'{item}：未知' if zh else f'{item}: unknown' for item in card.unknown[locale]))
    listed = []
    for source in card.sources:
        day = (source.published.isoformat() if source.published else ('发布日期未知' if zh else 'publication date unknown'))
        listed.append(f'{_publisher(source, locale)}（{day}）' if zh else f'{_publisher(source, locale)} ({day})')
    parts.append(('来源：' if zh else 'Sources: ') + ('、' if zh else ', ').join(listed))
    checked = card.verified_on.isoformat()
    citations = _cite(card, 'source-', card.sources, locale)
    if level == CURRENT:
        parts.append(f'（核实于 {checked}）' if zh else f'(Checked {checked}.)')
    else:
        parts.append(f'（核实于 {checked}，可能已有变化，以官方为准：{_official(card, locale)}）' if zh else
                     f'(Checked {checked}; this may have changed, and the official source decides: {_official(card, locale)}.)')
        citations += _cite(card, 'official-', card.official, locale)
    return Rendered(card.key, level, '\n'.join(parts), citations)
