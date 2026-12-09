"""The card catalogue, v1 (#2836, U-1): the native cards a new-chain reply may carry, each checked by code first.

The model never builds an interface. Code picks a card from this catalogue and fills it; `keep` checks every card
against its row before the reply goes out, and a card that fails is dropped on its own: the reply text stays and the
drop is written to the trace (`show_dropped`). Docs: docs/design/lio-card-catalog.md; schema and examples:
tests/lio_card_catalog.schema.v1.json, tests/lio_card_examples.v1.json (a test keeps the three in step).

This module only checks. It imports nothing of the package at load, so any step may use it.

Rows (`KINDS`):
- `ask` (#2655, made by failure.ask_card): asks a stranger to help with the question below. `zh` is what the other
  person reads, `gloss` tells the traveler what the card is for, `original` is the traveler's message with numbers,
  emails and phone numbers masked (`failure.masked`); a card whose `original` would change if masked again is dropped.
  `original` is the one field that keeps line breaks and tabs, and its limit is wide (4000): the conservative ask_card
  tier says "show the card below", so a real message must never fail here (a test runs failure.ask_card on long,
  multi-line and emoji messages).
- `driver`: the destination a driver reads. The fields are the driver whitelist of the output contract (#2837).
- `source` (#2838): where a fact comes from and when it was checked. https only.
- `steps` (how_to_get_there, #2837): numbered steps, 2 to 6, each one line.

Not here, because they do not travel in `Reply.cards`: the tool cards of LIO-answer-rich.1 (taxi, metro, transport,
currency; checked by cj_message.lio_cards at write and at every read), place entities (same contract), the trip
card and the trip change card (#2839; the App builds them from the trip it already has).
"""
from dataclasses import dataclass, fields as _dataclass_fields
from datetime import date
import unicodedata
from urllib.parse import urlsplit

VERSION = 'cards.1'
MAX_CARDS = 3  # per reply; one per kind


@dataclass(frozen=True)
class Field:
    name: str
    required: bool
    max_chars: int
    rule: str = 'line'  # 'line' | 'masked' | 'https' | 'date' | 'lines'


@dataclass(frozen=True)
class Kind:
    key: str
    fields: tuple  # Field
    produced_by: str  # who makes it today; '' while no producer exists


KINDS = {kind.key: kind for kind in (
    Kind('ask', (Field('zh', True, 160), Field('gloss', True, 200), Field('original', False, 4000, 'masked')),
         'failure.ask_card'),
    Kind('driver', (Field('destination_zh', True, 40), Field('address_zh', False, 80), Field('landmark', False, 40),
                    Field('pickup_note', False, 60)), ''),
    Kind('source', (Field('title', True, 80), Field('url', True, 500, 'https'), Field('observed_at', True, 10, 'date')),
         ''),
    Kind('steps', (Field('steps', True, 80, 'lines'), Field('destination_zh', False, 40)), ''),
)}
MIN_STEPS, MAX_STEPS = 2, 6

# Control, format (zero-width, bidi), separator and private-use characters never go on a card; a plain space does.
_BAD_CATEGORIES = {'Cc', 'Cf', 'Cs', 'Co', 'Cn', 'Zl', 'Zp'}


def _bad_char(text, breaks=False):
    allowed = ' \n\t' if breaks else ' '
    return any(ch not in allowed and (unicodedata.category(ch) in _BAD_CATEGORIES or unicodedata.category(ch) == 'Zs')
               for ch in text)


def _line_problem(value, field):
    if not isinstance(value, str):
        return 'type'
    if value != value.strip() or not value:
        return 'blank'
    if len(value) > field.max_chars:
        return 'too_long'
    if _bad_char(value, breaks=field.rule == 'masked'):
        return 'character'
    return None


def _field_problem(value, field):
    if field.rule == 'lines':
        if not isinstance(value, (list, tuple)):
            return 'type'
        if not MIN_STEPS <= len(value) <= MAX_STEPS:
            return 'count'
        return next((problem for problem in (_line_problem(item, field) for item in value) if problem), None)
    problem = _line_problem(value, field)
    if problem:
        return problem
    if field.rule == 'masked':
        from .failure import masked  # at call time: failure makes the card, this only checks it
        return 'unmasked' if masked(value) != value else None
    if field.rule == 'https':
        return None if _https(value) else 'url'
    if field.rule == 'date':
        return None if _date(value) else 'date'
    return None


_HOST_CHARS = set('abcdefghijklmnopqrstuvwxyz0123456789.-')


def _https(value):
    """An https link to a named host: no user or password, no spaces, a dotted host of letters, digits, dots and
    dashes ending in a letter label (no bare IP), an optional numeric port."""
    if any(ch.isspace() for ch in value) or not value.isascii():
        return False
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ''
    labels = host.split('.')
    return (parts.scheme == 'https' and value.startswith('https://') and '@' not in parts.netloc
            and set(host) <= _HOST_CHARS and len(labels) >= 2 and all(labels)
            and labels[-1].isalpha() and len(labels[-1]) >= 2 and (port is None or port > 0))


def _date(value):
    """A real calendar day written YYYY-MM-DD."""
    if len(value) != 10 or value[4] != '-' or value[7] != '-' or not (value[:4] + value[5:7] + value[8:]).isdigit():
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def check(kind, values):
    """The problem codes of one card, `()` when it may go out. `values` maps field names to values; a missing optional
    field and an empty optional string are the same thing (`ShowCard.original` defaults to '')."""
    row = KINDS.get(kind)
    if row is None:
        return ('card:unknown_kind',)
    known = {field.name for field in row.fields}
    problems = [f'card:unknown_field:{name}' for name in sorted(values) if name not in known]
    for field in row.fields:
        value = values.get(field.name)
        if value is None or (value == '' and not field.required):
            if field.required:
                problems.append(f'card:missing:{field.name}')
            continue
        problem = _field_problem(value, field)
        if problem:
            problems.append(f'card:{problem}:{field.name}')
    return tuple(problems)


def values_of(card):
    """A card object's fields without `kind`: a dataclass (ShowCard) or anything with a `values` mapping."""
    if hasattr(card, 'values') and isinstance(card.values, dict):
        return dict(card.values)
    return {field.name: getattr(card, field.name) for field in _dataclass_fields(card) if field.name != 'kind'}


def keep(cards):
    """(kept cards, dropped [(kind, codes)]): every card checked on its own, in order; a second card of a kind and any
    card past MAX_CARDS are dropped too."""
    kept, dropped, seen = [], [], set()
    for card in cards:
        kind = getattr(card, 'kind', None)
        try:
            problems = check(kind, values_of(card))
        except Exception:  # a card that cannot even be read is a card that fails
            problems = ('card:unreadable',)
        if not problems and kind in seen:
            problems = ('card:duplicate_kind',)
        if not problems and len(kept) >= MAX_CARDS:
            problems = ('card:too_many',)
        if problems:
            dropped.append((kind if isinstance(kind, str) else repr(kind), problems))
            continue
        seen.add(kind)
        kept.append(card)
    return tuple(kept), dropped


def validate():
    """Checked at import: the table must make sense."""
    for key, kind in KINDS.items():
        names = [field.name for field in kind.fields]
        if key != kind.key or len(set(names)) != len(names) or not any(field.required for field in kind.fields):
            raise ValueError(f'card kind {key!r} is malformed')
        for field in kind.fields:
            if field.rule not in ('line', 'masked', 'https', 'date', 'lines') or field.max_chars <= 0:
                raise ValueError(f'card field {key}.{field.name} is malformed')


validate()
