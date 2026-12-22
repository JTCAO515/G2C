"""The card catalogue, v1 (#2836, U-1): the native cards a new-chain reply may carry, each checked by code first.

The model never builds an interface. Code picks a card from this catalogue and fills it; `keep` checks every card
against its row before the reply goes out, and a card that fails is dropped on its own: the reply text stays and the
drop is written to the trace (`show_dropped`). Docs: docs/design/lio-card-catalog.md; schema and examples:
tests/lio_card_catalog.schema.v1.json, tests/lio_card_examples.v1.json (a test keeps the three in step).

This module only checks. It imports nothing of the package at load, so any step may use it.

Rows (`KINDS`):
- `ask` (#2655, made by failure.ask_card): asks a stranger for help. `zh` is the only thing the other person sees
  (#2934), `gloss` tells the traveler what the card is for, `original` is the traveler's message, shown to the traveler
  only (UI-2, 12-09), with numbers, emails and phone numbers masked (`failure.masked`); a card whose `original` would
  change if masked again is dropped.
  `original` is checked for masking and for lone surrogates, and nothing else (no other character rule, no length):
  the conservative ask_card tier is chosen to give the traveler this card, so whatever the traveler sent must never
  fail here. `failure.ask_card` turns a lone surrogate into U+FFFD first; one that still reaches a card (a stored
  effect, another producer) cannot be written as UTF-8, so it fails as `character`. Its text
  (`failure.ASK_LEAD`) does not point at the card, so it still reads right on an App that does not show cards. That tier is offered only on a host that draws cards (`Ports.shows_cards`). The App shows it as plain text.
- `driver`: the destination a driver reads. The fields are the driver whitelist of the output contract (#2837).
- `source` (#2838): where a fact comes from, who published it and when, and when it was checked. https only.
  `publisher` and `published_on` were added before cards.1 ever went out (stop 6, coordinator 969): no producer,
  server or App release had read or written cards.1 then; a later change of fields takes a new version.
- `steps` (how_to_get_there, #2837): numbered steps, 2 to 6, each one line.
- `pick_choice` (W1-0, cards.1 additive): one primary place choice with 1-2 reason keys, a tradeoff, an optional
  alternative with switch condition, and verification status (`verified` | `stale` | `unknown`). Code fills every field
  from the place library / verified overlay; models must never invent prices, addresses, or verification flags.
- `save_phrase_hint` (W1-0, cards.1 additive): a bilingual phrase (`zh`, `gloss`, `phrase_kind`: `custom_phrase` |
  `inquiry`; named `phrase_kind` because top-level `kind` is the cards.1 discriminator) offered for traveler-confirmed
  local saving to per-account `My Cards`. Never written to long-term memory, and never mounted alongside `ask` in the
  same turn (low priority, same tier as `allergy_offer`).
- `shop_assist` (W2-1, cards.1 additive): neutral shopping check card (`item_label`, `price_verdict_scope`,
  `spec_checks`, optional `barcode`, `quoted_price_cny`, `search_keywords_zh`, `inquiry_zh`). Never carries `url`,
  `is_fake`, `is_scam`, or `authenticity`, and rejects absolute fraud/authenticity claims.

On the wire (LIO-answer-rich.2, contracts/message/LIO-ANSWER-RICH-V2.md): the host writes `effect(cards)` as one
`lio_show:` effect of the run, and the timeline reads it back with `wire(value)`, which checks every card again by the
catalogue of that read.

Not here, because they do not travel in `Reply.cards`: the tool cards of LIO-answer-rich.1 (taxi, metro, transport,
currency; checked by cj_message.lio_cards at write and at every read), place entities (same contract), the trip
card and the trip change card (#2839; the App builds them from the trip it already has).
"""
from dataclasses import dataclass, fields as _dataclass_fields
from datetime import date
import json
import unicodedata
from urllib.parse import urlsplit

VERSION = 'cards.1'
MAX_CARDS = 4  # per reply: one per kind, so the order never decides which card goes
PREFIX = 'lio_show:'  # the run effect that carries a reply's cards (LIO-answer-rich.2)
MAX_EFFECT_BYTES = 8192  # every rich effect is at most this (LIO-ANSWER-RICH-V1.md, order of writing)


@dataclass(frozen=True)
class Field:
    name: str
    required: bool
    max_chars: int
    rule: str = 'line'  # 'line' | 'masked' | 'https' | 'date' | 'lines'
    min_items: int = 2  # 'lines' only
    max_items: int = 6


@dataclass(frozen=True)
class Kind:
    key: str
    fields: tuple  # Field
    produced_by: str  # who makes it today; '' while no producer exists


KINDS = {kind.key: kind for kind in (
    Kind('ask', (Field('zh', True, 160), Field('gloss', True, 320), Field('original', False, 0, 'masked')),
         'failure.ask_card'),
    Kind('driver', (Field('destination_zh', True, 40), Field('address_zh', False, 80), Field('landmark', False, 40),
                    Field('pickup_note', False, 60)), ''),
    Kind('source', (Field('title', True, 80), Field('url', True, 500, 'https'), Field('observed_at', True, 10, 'date'),
                    Field('publisher', True, 60), Field('published_on', True, 10, 'date')),
         ''),
    Kind('steps', (Field('steps', True, 80, 'lines'), Field('destination_zh', False, 40)), ''),
    # #2991: the reviewed sentences of a fixed lead, and the numbers they hold. A new kind needs no new version (the App
    # skips a kind it does not know, #2961 and #3034); changing a field of an old kind does. Made only while
    # CJ_LIO_HARNESS_LOCAL_HELP_CARD is 1, and only on a fixed-lead turn, which carries no other card: the limit stays 4.
    Kind('local_help', (Field('channels', True, 420, 'lines', 1, 9), Field('numbers', True, 16, 'lines', 1, 8)),
         'local_help.show_card'),
    # #3326 (旅客确认式, JT 12-18): the allergy offer. Keys of the App's nine foods and nothing else, none of the traveler's
    # words and none of the model's; the App writes every word on its own page. Zero keys is a real card (an allergy was
    # brought up and none of the nine was named), so this is the one kind whose list may be empty.
    Kind('allergy_offer', (Field('items', True, 16, 'lines', 0, 9),), 'lio_allergy_offer.offer'),
    # W1-0 (cards.1 additive, no producer yet): code-filled place recommendation from the place library / verified overlay.
    # No model-invented prices, addresses or verification flags; extra fields are rejected. MAX_CARDS stays 4.
    Kind('pick_choice', (
        Field('primary_id', True, 64),
        Field('primary_reason_keys', True, 80, 'lines', 1, 2),
        Field('tradeoff', True, 80),
        Field('alt_id', False, 64),
        Field('alt_when', False, 80),
        Field('verified_status', True, 16),
    ), ''),
    # W1-0 (cards.1 additive, no producer yet): bilingual phrase hint for traveler-confirmed local saving (My Cards).
    # Named `phrase_kind` because top-level `kind` is the cards.1 card-type discriminator. Never written to memory and
    # never mounted alongside `ask` in turn.py.
    Kind('save_phrase_hint', (
        Field('zh', True, 120),
        Field('gloss', True, 160),
        Field('phrase_kind', True, 16),
    ), ''),
    # W2-1 (cards.1 additive, no producer yet): neutral shopping verification card. Strictly no url, is_fake, is_scam,
    # or authenticity fields; rejects absolute fraud/authenticity claims. MAX_CARDS stays 4.
    Kind('shop_assist', (
        Field('item_label', True, 80),
        Field('price_verdict_scope', True, 16),
        Field('spec_checks', True, 80, 'lines', 1, 5),
        Field('barcode', False, 32),
        Field('quoted_price_cny', False, 16),
        Field('search_keywords_zh', False, 40, 'lines', 1, 4),
        Field('inquiry_zh', False, 120),
    ), ''),
)}
ALLERGY_KEYS = ('peanut', 'treeNuts', 'shellfish', 'fish', 'egg', 'milk', 'wheat', 'soy', 'sesame')
VERIFIED_STATUSES = ('verified', 'stale', 'unknown')
PHRASE_KINDS = ('custom_phrase', 'inquiry')
PRICE_VERDICT_SCOPES = ('local_only', 'sample_compared', 'unverified')
SPEC_CHECK_KEYS = ('brand', 'model', 'variant', 'qty', 'warranty')
SPEC_CHECK_STATUSES = ('match', 'mismatch', 'unknown')
_FORBIDDEN_SHOP_CLAIMS = (
    '假货', '赝品', '高仿', '山寨', '诈骗', '骗局', '骗子', '黑店', '欺诈', '坑人', '宰客',
    '正品保证', '保证正品', '一定是正品', '绝对正品', '肯定是真', '一定是真', '绝对真品',
    '鉴定为真', '鉴定为假', '真伪鉴定', '保真', '假一赔',
    'fake', 'fakes', 'counterfeit', 'knockoff', 'knock-off', 'knock off', 'replica', 'scam', 'scams', 'scammer',
    'fraud', 'fraudulent', 'rip-off', 'rip off', 'ripoff', 'cheat', 'cheated', 'swindle', 'forgery', 'forged',
    'authentic guaranteed', 'guaranteed authentic', 'guaranteed genuine', 'guaranteed real',
    '100% authentic', '100% genuine', '100% real',
    'definitely authentic', 'definitely genuine', 'definitely real',
    'verified authentic', 'verified real',
    'certified authentic', 'certified real',
    'proven fake', 'is fake', 'is a fake', 'is scam', 'is a scam',
)
_SHOP_TOKEN_CHARS = frozenset('abcdefghijklmnopqrstuvwxyz0123456789')
MIN_STEPS, MAX_STEPS = 2, 6

# Control, format (zero-width, bidi), separator and private-use characters never go on a one-line field written by
# code. A plain space does, and so do the joiner and selectors that emoji are built of; tag characters only as one
# of the three subdivision flags Unicode recommends (England, Scotland, Wales), so no hidden text rides along.
# Unassigned code points (Cn) pass, so a newer emoji than this Python knows does not drop a card next to other text;
# noncharacters do not. A one-line field needs at least one visible letter, digit, punctuation or symbol: marks,
# fillers and default-ignorable characters do not count (a field of only a new emoji counts as empty: code fills
# these fields, so that is acceptable).
_BAD_CATEGORIES = {'Cc', 'Cf', 'Cs', 'Co', 'Zl', 'Zp'}
_EMOJI_PARTS = {'\u200d', '\ufe0e', '\ufe0f'}
_FLAG, _TAGS, _CANCEL_TAG = '\U0001F3F4', range(0xE0020, 0xE007F), '\U000E007F'
_FLAG_TAGS = {''.join(chr(0xE0000 + ord(ch)) for ch in name) for name in ('gbeng', 'gbsct', 'gbwls')}
# Letters and symbols that show nothing: Hangul fillers, the braille blank, and the default-ignorable ones that are not
# format characters (variation selectors, the grapheme joiner, Mongolian selectors, Khmer inherent vowels).
_INVISIBLE = {'\u3164', '\u115f', '\u1160', '\uffa0', '\u2800', '\u034f', '\u17b4', '\u17b5',
              *map(chr, range(0x180b, 0x1810)), *map(chr, range(0xfe00, 0xfe10)), *map(chr, range(0xe0100, 0xe01f0))}


def _noncharacter(ch):
    code = ord(ch)
    return 0xFDD0 <= code <= 0xFDEF or code & 0xFFFE == 0xFFFE


def _bad_char(text):
    at = 0
    while at < len(text):
        ch = text[at]
        if ch == _FLAG and at + 1 < len(text) and ord(text[at + 1]) in _TAGS:
            end = at + 1
            while end < len(text) and ord(text[end]) in _TAGS:
                end += 1
            if end >= len(text) or text[end] != _CANCEL_TAG or text[at + 1:end] not in _FLAG_TAGS:
                return True
            at = end + 1
            continue
        if _noncharacter(ch) or (ch != ' ' and ch not in _EMOJI_PARTS and (
                unicodedata.category(ch) in _BAD_CATEGORIES or unicodedata.category(ch) == 'Zs')):
            return True
        at += 1
    return not any(unicodedata.category(ch)[0] in 'LNPS' and ch not in _INVISIBLE for ch in text)


def _line_problem(value, field):
    if not isinstance(value, str):
        return 'type'
    if value != value.strip() or not value:
        return 'blank'
    if len(value) > field.max_chars:
        return 'too_long'
    if _bad_char(value):
        return 'character'
    return None


def _field_problem(value, field):
    if field.rule == 'masked':
        if not isinstance(value, str):
            return 'type'
        if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
            return 'character'
        from .failure import masked  # at call time: failure makes the card, this only checks it
        return 'unmasked' if masked(value) != value else None
    if field.rule == 'lines':
        if not isinstance(value, (list, tuple)):
            return 'type'
        if not field.min_items <= len(value) <= field.max_items:
            return 'count'
        return next((problem for problem in (_line_problem(item, field) for item in value) if problem), None)
    problem = _line_problem(value, field)
    if problem:
        return problem
    if field.rule == 'https':
        return None if _https(value) else 'url'
    if field.rule == 'date':
        return None if _date(value) else 'date'
    return None


_HOST_CHARS = set('abcdefghijklmnopqrstuvwxyz0123456789.-')


def _https(value):
    """An https link to a named host: no user or password, no spaces; host labels of letters, digits and inner
    dashes, the last one letters only (no bare IP, no punycode top level); an optional port 1-65535; then nothing or
    a path starting with '/'."""
    if any(ch.isspace() for ch in value) or not value.isascii():
        return False
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ''
    labels = host.split('.')
    rest = value[len('https://') + len(parts.netloc):]
    _, colon, raw_port = parts.netloc.partition(':')
    if colon and not (1 <= len(raw_port) <= 5 and raw_port.isascii() and raw_port.isdigit()):
        return False  # urlsplit reads 'host:' as no port and '000443' as 443; the schema wants 1-5 digits
    return (parts.scheme == 'https' and value.startswith('https://') and '@' not in parts.netloc
            and set(host) <= _HOST_CHARS and len(labels) >= 2
            and all(label and label[0] != '-' and label[-1] != '-' for label in labels)
            and labels[-1].isalpha() and len(labels[-1]) >= 2 and (port is None or port > 0)
            and (rest == '' or rest.startswith('/')))


def _date(value):
    """A real calendar day written YYYY-MM-DD, in 2000-2099."""
    digits = value[:4] + value[5:7] + value[8:]
    if len(value) != 10 or value[4] != '-' or value[7] != '-' or not (digits.isascii() and digits.isdigit()) \
            or not value.startswith('20'):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def check(kind, values):
    """The problem codes of one card, `()` when it may go out. `values` maps field names to values. A missing optional
    field and None are the same thing; an empty string is `blank`, except for `ask.original` (ShowCard's default)."""
    row = KINDS.get(kind)
    if row is None:
        return ('card:unknown_kind',)
    known = {field.name for field in row.fields}
    problems = [f'card:unknown_field:{name}' for name in sorted(values) if name not in known]
    for field in row.fields:
        value = values.get(field.name)
        if value is None or (value == '' and field.rule == 'masked'):
            if field.required:
                problems.append(f'card:missing:{field.name}')
            continue
        problem = _field_problem(value, field)
        if problem:
            problems.append(f'card:{problem}:{field.name}')
    if kind == 'local_help' and not problems:
        problems.extend(_help_problems(values))
    if kind == 'allergy_offer' and not problems:
        problems.extend(_offer_problems(values))
    if kind == 'pick_choice' and not problems:
        problems.extend(_pick_problems(values))
    if kind == 'save_phrase_hint' and not problems:
        problems.extend(_phrase_problems(values))
    if kind == 'shop_assist' and not problems:
        problems.extend(_shop_assist_problems(values))
    return tuple(problems)


def _help_problems(values):
    """Only a reviewed sentence goes on a local_help card (word for word), and every number on it is in one of them."""
    from .local_help import numbers_in, reviewed_lines  # at call time: the kinds of help come from the gate
    channels, numbers = list(values['channels']), list(values['numbers'])
    reviewed = reviewed_lines()
    problems = ['card:not_reviewed:channels' for line in channels if line not in reviewed][:1]
    if len(set(channels)) != len(channels):
        problems.append('card:duplicate:channels')
    if len(set(numbers)) != len(numbers):
        problems.append('card:duplicate:numbers')
    if not problems:
        # The numbers are exactly those the reviewed sentences hold, as whole numbers, in the order of the sentences.
        expected = list(dict.fromkeys(number for line in channels for number in numbers_in(line)))
        if numbers != expected:
            problems.append('card:number_not_in_text:numbers')
    return problems


def _offer_problems(values):
    """Only the App's nine keys go on an allergy offer, each once, in the order the App lists them."""
    items = list(values['items'])
    if any(item not in ALLERGY_KEYS for item in items):
        return ['card:not_allowed:items']
    if len(set(items)) != len(items):
        return ['card:duplicate:items']
    if items != [key for key in ALLERGY_KEYS if key in items]:
        return ['card:order:items']
    return []


def _place_id(value):
    """True when `value` matches `^pl_[a-z]{2}_[a-z0-9]+(_[a-z0-9]+)*$` (ASCII only, matching LioPlace.id)."""
    parts = value.split('_')
    if len(parts) < 3 or parts[0] != 'pl' or len(parts[1]) != 2:
        return False
    if not all('a' <= ch <= 'z' for ch in parts[1]):
        return False
    return all(part and all(('a' <= ch <= 'z') or ('0' <= ch <= '9') for ch in part) for part in parts[2:])


def _pick_problems(values):
    """Code fills a pick_choice card from the place library / verified overlay only; never model-invented prices,
    addresses, or verification flags."""
    problems = []
    primary_id = values['primary_id']
    if not _place_id(primary_id):
        problems.append('card:not_allowed:primary_id')
    alt_id = values.get('alt_id')
    alt_when = values.get('alt_when')
    if alt_id is not None:
        if not _place_id(alt_id):
            problems.append('card:not_allowed:alt_id')
        elif alt_id == primary_id:
            problems.append('card:duplicate:alt_id')
    elif alt_when is not None:
        problems.append('card:missing:alt_id')
    reasons = list(values['primary_reason_keys'])
    if len(set(reasons)) != len(reasons):
        problems.append('card:duplicate:primary_reason_keys')
    if values['verified_status'] not in VERIFIED_STATUSES:
        problems.append('card:not_allowed:verified_status')
    return problems


def _phrase_problems(values):
    """A save_phrase_hint carries a structured bilingual phrase for traveler-confirmed local saving (My Cards only;
    never written to long-term memory, never mounted alongside `ask` in the same turn)."""
    if values['phrase_kind'] not in PHRASE_KINDS:
        return ['card:not_allowed:phrase_kind']
    return []


def _ascii_alnum(value):
    return all(('a' <= ch <= 'z') or ('A' <= ch <= 'Z') or ('0' <= ch <= '9') for ch in value)


def _price_cny(value):
    """Canonical non-negative decimal string (0, 12, 199.5, 199.50); up to 13 integer digits, max 2 decimals.

    Matches `lio_card_catalog.schema.v1.json`: `^(0|[1-9][0-9]{0,12})(\\.[0-9]{1,2})?$`.
    """
    whole, dot, frac = value.partition('.')
    if not whole or len(whole) > 13 or not (whole.isascii() and whole.isdigit()):
        return False
    if len(whole) > 1 and whole[0] == '0':
        return False
    if dot:
        return 1 <= len(frac) <= 2 and frac.isascii() and frac.isdigit()
    return True


def _matches_forbidden_phrase(text_lower):
    end_limit = len(text_lower)
    for phrase in _FORBIDDEN_SHOP_CLAIMS:
        if not phrase.isascii():
            if phrase in text_lower:
                return True
            continue
        start = 0
        plen = len(phrase)
        while True:
            idx = text_lower.find(phrase, start)
            if idx == -1:
                break
            before_ok = idx == 0 or text_lower[idx - 1] not in _SHOP_TOKEN_CHARS
            after_pos = idx + plen
            after_ok = after_pos >= end_limit or text_lower[after_pos] not in _SHOP_TOKEN_CHARS
            if before_ok and after_ok:
                return True
            start = idx + 1
    return False


def _has_forbidden_shop_claim(text):
    normalized = unicodedata.normalize('NFKC', text)
    stripped = ''.join(ch for ch in normalized if ch not in _EMOJI_PARTS).casefold()
    if _matches_forbidden_phrase(stripped):
        return True
    spaced = ' '.join(''.join(' ' if ch in _EMOJI_PARTS or ch == '_' else ch for ch in normalized).split()).casefold()
    return spaced != stripped and _matches_forbidden_phrase(spaced)


def _shop_assist_problems(values):
    """A shop_assist card gives neutral verification checkpoints only; never fraud/authenticity verdicts or URLs."""
    problems = []
    if _has_forbidden_shop_claim(values['item_label']):
        problems.append('card:forbidden_claim:item_label')
    if values['price_verdict_scope'] not in PRICE_VERDICT_SCOPES:
        problems.append('card:not_allowed:price_verdict_scope')
    spec_keys = []
    for entry in values['spec_checks']:
        key, sep, status = entry.partition(':')
        if not sep or ':' in status or key not in SPEC_CHECK_KEYS or status not in SPEC_CHECK_STATUSES:
            problems.append('card:not_allowed:spec_checks')
            break
        spec_keys.append(key)
    if len(set(spec_keys)) != len(spec_keys):
        problems.append('card:duplicate:spec_checks')
    barcode = values.get('barcode')
    if barcode is not None and not _ascii_alnum(barcode):
        problems.append('card:not_allowed:barcode')
    price = values.get('quoted_price_cny')
    if price is not None and not _price_cny(price):
        problems.append('card:not_allowed:quoted_price_cny')
    keywords = values.get('search_keywords_zh')
    if keywords is not None:
        if len(set(keywords)) != len(keywords):
            problems.append('card:duplicate:search_keywords_zh')
        if any(_has_forbidden_shop_claim(item) for item in keywords):
            problems.append('card:forbidden_claim:search_keywords_zh')
    inquiry = values.get('inquiry_zh')
    if inquiry is not None and _has_forbidden_shop_claim(inquiry):
        problems.append('card:forbidden_claim:inquiry_zh')
    return problems


@dataclass(frozen=True)
class PickChoiceCard:
    """Validated pick_choice card (cards.1). Code fills every field from the place library / verified overlay."""
    primary_id: str
    primary_reason_keys: tuple
    tradeoff: str
    verified_status: str
    alt_id: str | None = None
    alt_when: str | None = None
    kind: str = 'pick_choice'

    def __post_init__(self):
        if self.kind != 'pick_choice':
            raise ValueError(f'invalid pick_choice kind: {self.kind!r}')
        if isinstance(self.primary_reason_keys, (list, tuple)):
            object.__setattr__(self, 'primary_reason_keys', tuple(self.primary_reason_keys))
        problems = check(self.kind, values_of(self))
        if problems:
            raise ValueError(f'invalid pick_choice card: {",".join(problems)}')


@dataclass(frozen=True)
class SavePhraseHintCard:
    """Validated save_phrase_hint card (cards.1). Traveler confirms before saving to per-account local My Cards."""
    zh: str
    gloss: str
    phrase_kind: str
    kind: str = 'save_phrase_hint'

    def __post_init__(self):
        if self.kind != 'save_phrase_hint':
            raise ValueError(f'invalid save_phrase_hint kind: {self.kind!r}')
        problems = check(self.kind, values_of(self))
        if problems:
            raise ValueError(f'invalid save_phrase_hint card: {",".join(problems)}')


@dataclass(frozen=True)
class ShopAssistCard:
    """Validated shop_assist card (cards.1). Neutral shopping checks only; no url, fraud, or authenticity claims."""
    item_label: str
    price_verdict_scope: str
    spec_checks: tuple
    barcode: str | None = None
    quoted_price_cny: str | None = None
    search_keywords_zh: tuple | None = None
    inquiry_zh: str | None = None
    kind: str = 'shop_assist'

    def __post_init__(self):
        if self.kind != 'shop_assist':
            raise ValueError(f'invalid shop_assist kind: {self.kind!r}')
        if isinstance(self.spec_checks, (list, tuple)):
            object.__setattr__(self, 'spec_checks', tuple(self.spec_checks))
        if isinstance(self.search_keywords_zh, (list, tuple)):
            object.__setattr__(self, 'search_keywords_zh', tuple(self.search_keywords_zh))
        problems = check(self.kind, values_of(self))
        if problems:
            raise ValueError(f'invalid shop_assist card: {",".join(problems)}')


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


def _plain(card):
    """One card as the wire carries it: `kind` first, then its fields in table order; an absent optional field (None,
    or ask's empty `original`) is left out."""
    values = values_of(card)
    out = {'kind': card.kind}
    for field in KINDS[card.kind].fields:
        value = values.get(field.name)
        if value is None or (value == '' and field.rule == 'masked'):
            continue
        out[field.name] = list(value) if field.rule == 'lines' else value
    return out


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def effect(cards):
    """The `lio_show:` effect value for cards that `keep` already let through, or None when there is no card.
    Compact, sorted keys, non-ASCII as is (like `lio_cards:`). Every field is bounded except `ask.original` (the
    traveler's own message); when the effect would pass MAX_EFFECT_BYTES, `original` is left out, which is optional
    and the only unbounded field, so the effect always fits."""
    kept, _ = keep(cards)
    if not kept:
        return None
    rows = [_plain(card) for card in kept]
    value = PREFIX + _dump({'cards': rows, 'version': VERSION})
    if len(value.encode('utf-8')) > MAX_EFFECT_BYTES:
        rows = [{key: item for key, item in row.items() if key != 'original'} for row in rows]
        value = PREFIX + _dump({'cards': rows, 'version': VERSION})
    return value


@dataclass(frozen=True)
class _Stored:
    kind: object
    values: dict


def wire(value):
    """`rich.show` for one stored `lio_show:` effect value: {'version', 'cards'} or None. Every card is checked again
    by the catalogue of this read, in order: a card that fails, a second card of a kind and any card past MAX_CARDS
    are dropped alone. None when the value cannot be read, is not this catalogue's version, or leaves no card."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return None
    try:
        stored = json.loads(value[len(PREFIX):])
    except ValueError:
        return None
    if not isinstance(stored, dict) or stored.get('version') != VERSION or not isinstance(stored.get('cards'), list):
        return None
    rows = [_Stored(row.get('kind'), {key: item for key, item in row.items() if key != 'kind'})
            for row in stored['cards'] if isinstance(row, dict)]
    kept, _ = keep(rows)
    if not kept:
        return None
    return {'version': VERSION, 'cards': [_plain(card) for card in kept]}


def validate():
    """Checked at import: the table must make sense."""
    for key, kind in KINDS.items():
        names = [field.name for field in kind.fields]
        if key != kind.key or len(set(names)) != len(names) or not any(field.required for field in kind.fields):
            raise ValueError(f'card kind {key!r} is malformed')
        for field in kind.fields:
            if field.rule not in ('line', 'masked', 'https', 'date', 'lines') \
                    or (field.max_chars <= 0) != (field.rule == 'masked'):
                raise ValueError(f'card field {key}.{field.name} is malformed')


validate()
