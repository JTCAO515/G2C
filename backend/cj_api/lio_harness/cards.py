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
- `steps` (how_to_get_there, #2837): numbered steps, 2 to 6, each one line. Code builds it deterministically from a
  trusted `place_route` or `transit_route` result (`steps_from_route` / `steps_from_evidence`), never from model text,
  and rejects internal IDs, coordinates, and unverified fares.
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
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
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
                    Field('pickup_note', False, 60)), 'cards.driver_from_evidence'),
    Kind('source', (Field('title', True, 80), Field('url', True, 500, 'https'), Field('observed_at', True, 10, 'date'),
                    Field('publisher', True, 60), Field('published_on', True, 10, 'date')),
         ''),
    Kind('steps', (Field('steps', True, 80, 'lines'), Field('destination_zh', False, 40)), 'cards.steps_from_route'),
    # #2991: the reviewed sentences of a fixed lead, and the numbers they hold. A new kind needs no new version (the App
    # skips a kind it does not know, #2961 and #3034); changing a field of an old kind does. Made only while
    # CJ_LIO_HARNESS_LOCAL_HELP_CARD is 1, and only on a fixed-lead turn, which carries no other card: the limit stays 4.
    Kind('local_help', (Field('channels', True, 420, 'lines', 1, 9), Field('numbers', True, 16, 'lines', 1, 8)),
         'local_help.show_card'),
    # #3326 (旅客确认式, JT 12-18): the allergy offer. Keys of the App's nine foods and nothing else, none of the traveler's
    # words and none of the model's; the App writes every word on its own page. Zero keys is a real card (an allergy was
    # brought up and none of the nine was named), so this is the one kind whose list may be empty.
    Kind('allergy_offer', (Field('items', True, 16, 'lines', 0, 9),), 'lio_allergy_offer.offer'),
    # W1-0 / #3587 Milestone A: code-filled place recommendation from decision.py + place library / verified overlay.
    # No model-invented prices, addresses or verification flags; extra fields are rejected. MAX_CARDS stays 4.
    Kind('pick_choice', (
        Field('primary_id', True, 64),
        Field('primary_reason_keys', True, 80, 'lines', 1, 2),
        Field('tradeoff', True, 80),
        Field('alt_id', False, 64),
        Field('alt_when', False, 80),
        Field('verified_status', True, 16),
    ), 'cards.pick_choice_from_decision'),
    # W1-0 / #3587 Milestone A: bilingual phrase hint for traveler-confirmed local saving (My Cards).
    # Named `phrase_kind` because top-level `kind` is the cards.1 card-type discriminator. Never written to memory and
    # never mounted alongside `ask` in turn.py.
    Kind('save_phrase_hint', (
        Field('zh', True, 120),
        Field('gloss', True, 160),
        Field('phrase_kind', True, 16),
    ), 'cards.save_phrase_hint_from_evidence'),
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
_ASCII_LETTERS = frozenset('abcdefghijklmnopqrstuvwxyz')
_FORBIDDEN_STEPS_SUBSTRINGS = (
    'provider_id', 'parent_id', 'navigation_id', 'binding_digest', 'recording_ref',
    'raw_response_sha256', 'source_sha256', 'http://', 'https://',
    'gcj-02', 'gcj02', 'wgs84', 'wgs-84', 'bd09', 'bd-09',
    '¥', '￥', '$', '€', '£', '₩', '₽',
    '票价', '车费', '打车费', '起步价', '单价', '块钱', '人民币',
)
_FORBIDDEN_STEPS_TOKENS = (
    'rmb', 'cny', 'usd', 'eur', 'fare', 'fares', 'ticket price',
    'lat:', 'lng:', 'lon:', 'latitude:', 'longitude:',
)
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
    if kind == 'steps' and not problems:
        problems.extend(_steps_problems(values))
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


def _has_token_phrase(text_lower, phrases, token_chars=_SHOP_TOKEN_CHARS):
    end_limit = len(text_lower)
    for phrase in phrases:
        start = 0
        plen = len(phrase)
        check_before = phrase[0] in token_chars
        check_after = phrase[-1] in token_chars
        while True:
            idx = text_lower.find(phrase, start)
            if idx == -1:
                break
            before_ok = not check_before or idx == 0 or text_lower[idx - 1] not in token_chars
            after_pos = idx + plen
            after_ok = not check_after or after_pos >= end_limit or text_lower[after_pos] not in token_chars
            if before_ok and after_ok:
                return True
            start = idx + 1
    return False


def _has_coordinate_pair(text):
    """True when `text` holds `<num>,<num>` with at least two decimal digits on each side (e.g. `121.49,31.22`)."""
    start = 0
    while True:
        comma = text.find(',', start)
        if comma == -1:
            return False
        left = comma - 1
        while left >= 0 and text[left] == ' ':
            left -= 1
        left_end = left + 1
        while left >= 0 and (text[left].isascii() and text[left].isdigit() or text[left] in '.-'):
            left -= 1
        left_num = text[left + 1:left_end]
        right = comma + 1
        while right < len(text) and text[right] == ' ':
            right += 1
        right_start = right
        while right < len(text) and (text[right].isascii() and text[right].isdigit() or text[right] in '.-'):
            right += 1
        right_num = text[right_start:right]
        if _is_coord_number(left_num) and _is_coord_number(right_num):
            return True
        start = comma + 1


def _is_coord_number(token):
    if token.startswith('-'):
        token = token[1:]
    whole, dot, frac = token.partition('.')
    return bool(dot and whole and frac and len(frac) >= 2 and whole.isascii() and whole.isdigit()
                and frac.isascii() and frac.isdigit())


def _has_internal_id_token(text):
    """Detect supplier POI IDs (`B0...`), `op-...` refs, and `pl_xx_...` place keys without flagging transit lines."""
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isascii() and (ch.isalnum() or ch in '_-'):
            j = i
            while j < n and text[j].isascii() and (text[j].isalnum() or text[j] in '_-'):
                j += 1
            token = text[i:j]
            low = token.casefold()
            if low.startswith('op-') and len(low) >= 6:
                return True
            if _place_id(low):
                return True
            for part in token.replace('-', '_').split('_'):
                if (8 <= len(part) <= 16 and part.casefold().startswith('b0')
                        and _ascii_alnum(part) and any('0' <= c <= '9' for c in part)):
                    return True
            i = j
        else:
            i += 1
    return False


def _has_digit_yuan(text):
    """Flag numeric CNY amounts like `15元` or `4.5 元`, while allowing place names such as `三元桥`."""
    start = 0
    while True:
        idx = text.find('元', start)
        if idx == -1:
            return False
        prev = idx - 1
        while prev >= 0 and text[prev] == ' ':
            prev -= 1
        if prev >= 0 and text[prev].isascii() and text[prev].isdigit():
            return True
        start = idx + 1


def _has_forbidden_steps_content(text):
    normalized = unicodedata.normalize('NFKC', text)
    lowered = normalized.casefold()
    if any(marker in lowered for marker in _FORBIDDEN_STEPS_SUBSTRINGS):
        return True
    if _has_token_phrase(lowered, _FORBIDDEN_STEPS_TOKENS, _ASCII_LETTERS):
        return True
    if _has_coordinate_pair(normalized) or _has_internal_id_token(normalized) or _has_digit_yuan(normalized):
        return True
    return False


def _steps_problems(values):
    """A steps card holds deterministic route steps only: no internal IDs, coordinates, or unverified fares."""
    problems = []
    if any(_has_forbidden_steps_content(line) for line in values['steps']):
        problems.append('card:not_allowed:steps')
    dest = values.get('destination_zh')
    if dest is not None and _has_forbidden_steps_content(dest):
        problems.append('card:not_allowed:destination_zh')
    return problems


def _cards_locale(locale):
    from ..i18n_locales import SUPPORTED_LOCALES, normalize_locale
    return normalize_locale(locale, enabled=SUPPORTED_LOCALES)


def _is_chinese(locale):
    return _cards_locale(locale) == 'zh'


def _read_observed_quantity(observed, unit):
    """Return non-negative Decimal value for `unit`, `None` when absent/unobserved, or `False` when invalid."""
    if observed is None:
        return None
    if not isinstance(observed, dict):
        return False
    if 'state' in observed:
        if observed['state'] != 'present':
            return None
        inner = observed.get('value')
    else:
        inner = observed.get('value')
    if inner is None:
        return None
    if isinstance(inner, dict):
        if 'unit' in inner and inner['unit'] != unit:
            return False
        raw = inner.get('value', inner.get('raw'))
    else:
        raw = inner
    if isinstance(raw, bool) or not isinstance(raw, (str, int)):
        return False
    text = str(raw).strip()
    if not text or not text.isascii():
        return False
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return False
    if not amount.is_finite() or amount < 0:
        return False
    return amount


_UNIT_METERS = {
    'zh': '{n}米', 'en': '{n} m', 'fr': '{n} m', 'ja': '{n}m', 'ru': '{n} м', 'es': '{n} m', 'ko': '{n}m', 'de': '{n} m',
}
_UNIT_KM = {
    'zh': '{n}公里', 'en': '{n} km', 'fr': '{n} km', 'ja': '{n}km', 'ru': '{n} км', 'es': '{n} km', 'ko': '{n}km', 'de': '{n} km',
}
_UNIT_MIN = {
    'zh': '{m}分钟', 'en': '{m} min', 'fr': '{m} min', 'ja': '{m}分', 'ru': '{m} мин', 'es': '{m} min', 'ko': '{m}분', 'de': '{m} Min.',
}
_UNIT_HR = {
    'zh': ('{h}小时{m}分钟', '{h}小时'),
    'en': ('{h} hr {m} min', '{h} hr'),
    'fr': ('{h} h {m} min', '{h} h'),
    'ja': ('{h}時間{m}分', '{h}時間'),
    'ru': ('{h} ч {m} мин', '{h} ч'),
    'es': ('{h} h {m} min', '{h} h'),
    'ko': ('{h}시간 {m}분', '{h}시간'),
    'de': ('{h} Std. {m} Min.', '{h} Std.'),
}


def _format_distance(meters, lang):
    if isinstance(lang, bool):
        lang = 'zh' if lang else 'en'
    if meters is None or meters == 0:
        return None
    if meters < 1000:
        whole = int(meters.to_integral_value(rounding=ROUND_HALF_UP))
        if whole < 1000:
            return _UNIT_METERS.get(lang, _UNIT_METERS['en']).format(n=whole)
        return _UNIT_KM.get(lang, _UNIT_KM['en']).format(n='1.0')
    km = (meters / Decimal('1000')).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
    km_text = str(km)[:-2] if str(km).endswith('.0') else str(km)
    return _UNIT_KM.get(lang, _UNIT_KM['en']).format(n=km_text)


def _format_duration(seconds, lang):
    if isinstance(lang, bool):
        lang = 'zh' if lang else 'en'
    if seconds is None or seconds == 0:
        return None
    total_mins = max(1, int(((seconds + Decimal('30')) // Decimal('60'))))
    if total_mins < 60:
        return _UNIT_MIN.get(lang, _UNIT_MIN['en']).format(m=total_mins)
    hours, mins = divmod(total_mins, 60)
    both_tpl, hr_tpl = _UNIT_HR.get(lang, _UNIT_HR['en'])
    return both_tpl.format(h=hours, m=mins) if mins else hr_tpl.format(h=hours)


def _place_name_from_map(provider_id, places):
    if not isinstance(provider_id, str) or not isinstance(places, dict):
        return None
    entry = places.get(provider_id)
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        name = entry.get('name_zh')
        return name if isinstance(name, str) else None
    return None


def _checked_steps_card(lines, destination_zh):
    from .data import StepsCard
    if not MIN_STEPS <= len(lines) <= MAX_STEPS:
        return None
    card = StepsCard(tuple(lines), destination_zh)
    return card if check(card.kind, values_of(card)) == () else None


_TRANSIT_RIDE_TPL = {
    'zh': '在{board}乘{line}，到{alight}下车',
    'en': 'Take {line} from {board} to {alight}',
    'fr': 'Prendre {line} de {board} à {alight}',
    'ja': '{board}から{line}に乗り、{alight}で下車',
    'ru': 'Сесть на {line} на {board} до {alight}',
    'es': 'Toma {line} desde {board} hasta {alight}',
    'ko': '{board}에서 {line} 탑승 후 {alight} 하차',
    'de': '{line} ab {board} bis {alight} nehmen',
}
_TRANSIT_EXIT_DEST_TPL = {
    'zh': ('从{exit}出站，前往{dest}', '在{alight}下车后，前往{dest}'),
    'en': ('Leave by {exit} and walk to {dest}', 'From {alight} and walk to {dest}'),
    'fr': ('Sortir par {exit} puis marcher vers {dest}', 'Depuis {alight}, marcher vers {dest}'),
    'ja': ('{exit}から出て{dest}へ歩く', '{alight}で降りて{dest}へ歩く'),
    'ru': ('Выйти через {exit} и пройти к {dest}', 'От {alight} пройти пешком к {dest}'),
    'es': ('Sal por {exit} y camina hasta {dest}', 'Desde {alight} camina hasta {dest}'),
    'ko': ('{exit}로 나와 {dest}까지 도보 이동', '{alight}에서 내려 {dest}까지 도보 이동'),
    'de': ('Über {exit} verlassen und zu {dest} gehen', 'Ab {alight} zu Fuß nach {dest}'),
}
_TRANSIT_EXIT_ONLY_TPL = {
    'zh': '从{exit}出站',
    'en': 'Leave by {exit}',
    'fr': 'Sortir par {exit}',
    'ja': '{exit}から出る',
    'ru': 'Выйти через {exit}',
    'es': 'Sal por {exit}',
    'ko': '{exit}로 나가기',
    'de': 'Über {exit} verlassen',
}


def _steps_from_transit(result, lang, destination_zh):
    if 'outcome' in result and result['outcome'] != 'ok':
        return None
    rides = result.get('rides')
    if not isinstance(rides, (list, tuple)) or not rides:
        return None
    if destination_zh is not None and (not isinstance(destination_zh, str) or not destination_zh.strip()):
        return None
    lines = []
    last_exit = None
    last_alight = None
    ride_tpl = _TRANSIT_RIDE_TPL.get(lang, _TRANSIT_RIDE_TPL['en'])
    for ride in rides:
        if not isinstance(ride, dict):
            return None
        line, board, alight = ride.get('line'), ride.get('board'), ride.get('alight')
        if not all(isinstance(part, str) and part and part == part.strip() for part in (line, board, alight)):
            return None
        exit_name = ride.get('exit')
        if exit_name is not None and exit_name != '':
            if not isinstance(exit_name, str) or exit_name != exit_name.strip():
                return None
        else:
            exit_name = None
        lines.append(ride_tpl.format(line=line, board=board, alight=alight))
        last_exit, last_alight = exit_name, alight
    if destination_zh is not None:
        with_exit, from_alight = _TRANSIT_EXIT_DEST_TPL.get(lang, _TRANSIT_EXIT_DEST_TPL['en'])
        tail = (
            with_exit.format(exit=last_exit, dest=destination_zh)
            if last_exit
            else from_alight.format(alight=last_alight, dest=destination_zh)
        )
        lines.append(tail)
    elif last_exit is not None:
        lines.append(_TRANSIT_EXIT_ONLY_TPL.get(lang, _TRANSIT_EXIT_ONLY_TPL['en']).format(exit=last_exit))
    return _checked_steps_card(lines, destination_zh)


_PLACE_ROUTE_TEMPLATES = {
    'zh': ('步行', '驾车', '从{origin}出发，{mode}{metric}', '前往{dest}（查询时估算）'),
    'en': ('walk', 'drive', 'Start from {origin}, {mode}{metric}', 'Head to {dest} (estimate at query time)'),
    'fr': ('marcher', 'rouler', 'Départ de {origin}, {mode}{metric}', 'Vers {dest} (estimation au moment de la recherche)'),
    'ja': ('徒歩', '車', '{origin}から{mode}{metric}', '{dest}へ向かう（検索時点の目安）'),
    'ru': ('пешком', 'на авто', 'От {origin} {mode}{metric}', 'К {dest} (оценка на момент запроса)'),
    'es': ('caminar', 'en coche', 'Desde {origin}, {mode}{metric}', 'Hacia {dest} (estimación al consultar)'),
    'ko': ('도보', '차량', '{origin}에서 {mode}{metric}', '{dest}로 이동(조회 시점 기준)'),
    'de': ('zu Fuß', 'per Auto', 'Ab {origin} {mode}{metric}', 'Richtung {dest} (Schätzung bei Abfrage)'),
}


def _format_route_metric(parts, lang):
    if not parts:
        return ''
    if lang == 'zh':
        return '约' + '、约'.join(parts)
    if lang == 'ja':
        return '約' + '・約'.join(parts)
    if lang == 'ko':
        return ' 약 ' + ' / 약 '.join(parts)
    approx = {
        'en': 'about', 'fr': 'env.', 'ru': 'ок.', 'es': 'unos', 'de': 'ca.',
    }.get(lang, 'about')
    if len(parts) == 2:
        return f' {approx} {parts[0]} ({approx} {parts[1]})'
    return f' {approx} {parts[0]}'


def _steps_from_place_route(result, lang, origin_name, destination_zh, places):
    if result.get('outcome') != 'ok':
        return None
    routes = result.get('routes')
    if not isinstance(routes, (list, tuple)) or not routes or not isinstance(routes[0], dict):
        return None
    for container in (result, routes[0]):
        if 'time_semantics' in container and container['time_semantics'] != 'provider_estimate_at_query_time':
            return None
        if 'future_guaranteed' in container and container['future_guaranteed'] is not False:
            return None
    top_raw = result.get('query')
    if 'query' in result and not isinstance(top_raw, dict):
        return None
    route_raw = routes[0].get('query')
    if 'query' in routes[0] and not isinstance(route_raw, dict):
        return None
    top_query = top_raw if isinstance(top_raw, dict) else None
    route_query = route_raw if isinstance(route_raw, dict) else None
    if top_query is not None and route_query is not None:
        if top_query.get('mode') != route_query.get('mode'):
            return None
        for end in ('origin', 'destination'):
            top_end, route_end = top_query.get(end), route_query.get(end)
            if not isinstance(top_end, dict) or not isinstance(route_end, dict):
                return None
            for field in ('provider_id', 'coordinate_role', 'coordinate'):
                if top_end.get(field) != route_end.get(field):
                    return None
    query = route_query if route_query is not None else top_query
    if not isinstance(query, dict):
        return None
    mode = query.get('mode')
    if mode not in ('walking', 'driving'):
        return None
    origin, dest = query.get('origin'), query.get('destination')
    if not isinstance(origin, dict) or not isinstance(dest, dict):
        return None
    origin_label = origin_name if origin_name is not None else _place_name_from_map(origin.get('provider_id'), places)
    dest_label = destination_zh if destination_zh is not None else _place_name_from_map(dest.get('provider_id'), places)
    if not isinstance(origin_label, str) or not origin_label or origin_label != origin_label.strip():
        return None
    if not isinstance(dest_label, str) or not dest_label or dest_label != dest_label.strip():
        return None
    meters = _read_observed_quantity(routes[0].get('distance'), 'm')
    seconds = _read_observed_quantity(routes[0].get('duration'), 's')
    if meters is False or seconds is False:
        return None
    dist_text = _format_distance(meters, lang)
    dur_text = _format_duration(seconds, lang)
    parts = [part for part in (dist_text, dur_text) if part is not None]
    walk_w, drive_w, line1_tpl, line2_tpl = _PLACE_ROUTE_TEMPLATES.get(lang, _PLACE_ROUTE_TEMPLATES['en'])
    mode_text = walk_w if mode == 'walking' else drive_w
    metric = _format_route_metric(parts, lang)
    lines = [
        line1_tpl.format(origin=origin_label, mode=mode_text, metric=metric),
        line2_tpl.format(dest=dest_label),
    ]
    return _checked_steps_card(lines, dest_label)


def steps_from_route(route, *, locale='zh', origin_name=None, destination_zh=None, places=None):
    """Build a validated `StepsCard` deterministically from a trusted `place_route` or `transit_route` result.

    Accepts either the raw result dict (`{'rides': [...]}` or `{'outcome': 'ok', 'query': ..., 'routes': [...]}`)
    or the wrapped `ToolResult.content` payload (`{'results': [{'name': ..., 'result': ...}]}`). Returns `None`
    when endpoints/rides are missing, empty, mismatched, out of catalogue bounds, or contain forbidden content.
    """
    if not isinstance(route, dict):
        return None
    lang = _cards_locale(locale)
    if 'results' in route and isinstance(route['results'], list):
        latest_transit = None
        latest_place = None
        for entry in route['results']:
            if not isinstance(entry, dict):
                continue
            name, tool = entry.get('name'), entry.get('tool')
            payload = entry.get('result')
            if not isinstance(payload, dict):
                continue
            if name == 'transit_route' and tool in (None, 'transit.1'):
                card = _steps_from_transit(payload, lang, destination_zh)
                if card is not None:
                    latest_transit = card
            elif name == 'place_route' and tool in (None, 'place'):
                if payload.get('outcome') == 'binding_mismatch':
                    latest_place = None
                else:
                    card = _steps_from_place_route(payload, lang, origin_name, destination_zh, places)
                    if card is not None:
                        latest_place = card
        return latest_transit if latest_transit is not None else latest_place
    if 'rides' in route:
        return _steps_from_transit(route, lang, destination_zh)
    if 'routes' in route:
        return _steps_from_place_route(route, lang, origin_name, destination_zh, places)
    return None


def steps_from_evidence(evidence, *, locale='zh'):
    """Build the turn's `StepsCard` from trusted `ToolResult.content` JSON strings collected by the loop.

    Resolves `place_route` endpoints strictly via `place_search` / `place_detail` results from the same turn
    (never using raw supplier IDs or model text). Prefers the latest valid `transit_route` card over `place_route`;
    a `place_route` `binding_mismatch` clears any earlier `place_route` candidate.
    """
    if not evidence:
        return None
    parsed = []
    places = {}
    conflicting = set()
    for raw in evidence:
        if not isinstance(raw, str):
            continue
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get('results'), list):
            continue
        for entry in payload['results']:
            if not isinstance(entry, dict) or not isinstance(entry.get('result'), dict):
                continue
            name, tool, result = entry.get('name'), entry.get('tool'), entry['result']
            if name in ('place_search', 'place_detail') and tool in (None, 'place') and result.get('outcome') == 'ok':
                rows = result.get('places')
                if not isinstance(rows, list):
                    continue
                for place in rows:
                    if not isinstance(place, dict):
                        continue
                    label, name_zh = place.get('provider_id'), place.get('name_zh')
                    if isinstance(label, str) and isinstance(name_zh, str) and name_zh:
                        if label in places and places[label] != name_zh:
                            conflicting.add(label)
                        else:
                            places[label] = name_zh
            elif (name == 'transit_route' and tool in (None, 'transit.1')) or (
                name == 'place_route' and tool in (None, 'place')
            ):
                parsed.append((name, result))
    for label in conflicting:
        places.pop(label, None)
    lang = _cards_locale(locale)
    latest_transit = None
    latest_place = None
    for name, result in parsed:
        if name == 'transit_route':
            card = _steps_from_transit(result, lang, None)
            if card is not None:
                latest_transit = card
        elif result.get('outcome') == 'binding_mismatch':
            latest_place = None
        else:
            card = _steps_from_place_route(result, lang, None, None, places)
            if card is not None:
                latest_place = card
    return latest_transit if latest_transit is not None else latest_place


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


def _observed_str(value):
    if isinstance(value, dict):
        if value.get('state') not in (None, 'present'):
            return None
        value = value.get('value')
    return value.strip() if isinstance(value, str) and value.strip() else None


_DRIVER_ENTITY_KINDS = frozenset(('place', 'hotel', 'tripStop'))


def driver_from_evidence(evidence=(), *, target_provider_id=None, target_name=None, attached_entity=None):
    """Build a validated `DriverCard` deterministically from trusted place results or an attached entity chip.

    Never reads model free text. Drops optional fields that fail catalogue checks; drops the whole card if
    `destination_zh` is missing or fails validation.
    """
    from .data import DriverCard
    candidates = []
    for raw in evidence or ():
        if not isinstance(raw, str):
            continue
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        results = payload.get('results') if isinstance(payload, dict) else None
        for entry in results if isinstance(results, list) else ():
            if not isinstance(entry, dict) or entry.get('name') not in ('place_search', 'place_detail'):
                continue
            body = entry.get('result')
            if not isinstance(body, dict) or body.get('outcome') != 'ok':
                continue
            for place in body.get('places') if isinstance(body.get('places'), list) else ():
                if isinstance(place, dict):
                    candidates.append(place)
    chosen = None
    if target_provider_id is not None:
        chosen = next((p for p in candidates if p.get('provider_id') == target_provider_id), None)
    elif target_name is not None:
        chosen = next((p for p in candidates if _observed_str(p.get('name_zh')) == target_name), None)
    elif candidates:
        chosen = candidates[-1]
    if chosen is not None:
        dest = _observed_str(chosen.get('name_zh'))
        addr = _observed_str(chosen.get('address_zh'))
        if dest is not None:
            full = DriverCard(dest, addr)
            if check(full.kind, values_of(full)) == ():
                return full
            minimal = DriverCard(dest)
            if check(minimal.kind, values_of(minimal)) == ():
                return minimal
            return None
    if attached_entity is not None and getattr(attached_entity, 'kind', None) in _DRIVER_ENTITY_KINDS:
        dest = _observed_str(getattr(attached_entity, 'label_zh', None))
        addr = _observed_str(getattr(attached_entity, 'address_zh', None))
        if dest is not None:
            full = DriverCard(dest, addr)
            if check(full.kind, values_of(full)) == ():
                return full
            minimal = DriverCard(dest)
            if check(minimal.kind, values_of(minimal)) == ():
                return minimal
    return None


def pick_choice_from_decision(outcome):
    """Build a validated `PickChoiceCard` strictly from a `decided` `DecisionOutcome`, else `None`."""
    if outcome is None:
        return None
    card = outcome.to_pick_choice()
    if card is None:
        return None
    return card if check(card.kind, values_of(card)) == () else None


def pick_choice_from_evidence(evidence, hard_constraints, *, as_of, overlay=None):
    """Run deterministic candidate evaluation over tool evidence + overlay and return `PickChoiceCard | None`."""
    from .decision import decide_from_evidence
    return pick_choice_from_decision(decide_from_evidence(evidence, hard_constraints, as_of=as_of, overlay=overlay))


_INQUIRY_TEMPLATES = {
    'english_front_desk': (
        '请问今晚晚点到店的话，有会英语的前台吗？',
        'Ask if English-speaking front desk staff are available for late check-in.',
    ),
    'step_free_entry': (
        '请问这里有没有无障碍电梯或坡道？',
        'Ask whether there is step-free access, an elevator, or a ramp.',
    ),
    'price_cny': (
        '请问含税和手续费的总价是多少？',
        'Ask the total price including taxes and any fees.',
    ),
    'allergen_safe': (
        '请问这道菜是否含有花生、坚果或海鲜？',
        'Ask whether this dish contains peanuts, nuts, or shellfish.',
    ),
    'halal': (
        '请问这家店是清真餐厅吗？',
        'Ask whether this restaurant is halal.',
    ),
    'default': (
        '请问这个信息现在还准确吗？谢谢。',
        'Ask staff to confirm whether this detail is still current.',
    ),
}


_INQUIRY_GLOSS_I18N = {
    'english_front_desk': {
        'zh': '询问晚点到店时是否有会英语的前台。',
        'en': 'Ask if English-speaking front desk staff are available for late check-in.',
        'fr': 'Demander si la réception parle anglais pour une arrivée tardive.',
        'ja': '深夜チェックイン時に英語対応のフロントがいるか尋ねる。',
        'ru': 'Уточнить, есть ли англоговорящий администратор при позднем заезде.',
        'es': 'Preguntar si hay personal de recepción que hable inglés para llegar tarde.',
        'ko': '늦은 체크인 시 영어 가능한 프런트 직원이 있는지 묻기.',
        'de': 'Fragen, ob beim späten Check-in englischsprachiges Personal an der Rezeption ist.',
    },
    'step_free_entry': {
        'zh': '询问这里是否有无障碍电梯或坡道。',
        'en': 'Ask whether there is step-free access, an elevator, or a ramp.',
        'fr': 'Demander s’il existe un accès sans marches, un ascenseur ou une rampe.',
        'ja': 'バリアフリーのエレベーターやスロープがあるか尋ねる。',
        'ru': 'Уточнить, есть ли безбарьерный вход, лифт или пандус.',
        'es': 'Preguntar si hay acceso sin escalones, ascensor o rampa.',
        'ko': '무장애 엘리베이터나 경사로가 있는지 묻기.',
        'de': 'Fragen, ob es stufenlosen Zugang, einen Aufzug oder eine Rampe gibt.',
    },
    'price_cny': {
        'zh': '询问含税和手续费在内的总价。',
        'en': 'Ask the total price including taxes and any fees.',
        'fr': 'Demander le prix total, taxes et frais compris.',
        'ja': '税・手数料込みの合計金額を尋ねる。',
        'ru': 'Уточнить итоговую стоимость с учётом налогов и сборов.',
        'es': 'Preguntar el precio total con impuestos y cargos incluidos.',
        'ko': '세금과 수수료를 포함한 총 금액 묻기.',
        'de': 'Nach dem Gesamtpreis inklusive Steuern und Gebühren fragen.',
    },
    'allergen_safe': {
        'zh': '询问这道菜是否含有花生、坚果或海鲜。',
        'en': 'Ask whether this dish contains peanuts, nuts, or shellfish.',
        'fr': 'Demander si ce plat contient des arachides, des noix ou des crustacés.',
        'ja': 'この料理にピーナッツ、ナッツ類、甲殻類が含まれるか尋ねる。',
        'ru': 'Уточнить, содержит ли блюдо арахис, орехи или морепродукты.',
        'es': 'Preguntar si este plato contiene cacahuetes, frutos secos o marisco.',
        'ko': '이 요리에 땅콩, 견과류 또는 해산물이 들어 있는지 묻기.',
        'de': 'Fragen, ob dieses Gericht Erdnüsse, Nüsse oder Schalentiere enthält.',
    },
    'halal': {
        'zh': '询问这家餐厅是否为清真餐厅。',
        'en': 'Ask whether this restaurant is halal.',
        'fr': 'Demander si ce restaurant est halal.',
        'ja': 'このレストランがハラル対応か尋ねる。',
        'ru': 'Уточнить, является ли этот ресторан халяльным.',
        'es': 'Preguntar si este restaurante es halal.',
        'ko': '이 식당이 할랄 식당인지 묻기.',
        'de': 'Fragen, ob dieses Restaurant halal ist.',
    },
    'default': {
        'zh': '请工作人员确认这项信息目前是否仍然准确。',
        'en': 'Ask staff to confirm whether this detail is still current.',
        'fr': 'Demander au personnel de confirmer si cette information est toujours à jour.',
        'ja': 'この情報が現在も最新かどうかスタッフに確認する。',
        'ru': 'Попросить персонал подтвердить, актуальна ли эта информация сейчас.',
        'es': 'Pedir al personal que confirme si este dato sigue vigente.',
        'ko': '이 정보가 현재도 정확한지 직원에게 확인하기.',
        'de': 'Das Personal bitten zu bestätigen, ob diese Angabe noch aktuell ist.',
    },
}


def save_phrase_hint_from_evidence(evidence=(), *, outcome=None, phrase_kind='inquiry', locale='en',
                                   zh=None, gloss=None, topic=None):
    """Build a validated `SavePhraseHintCard` deterministically (local My Cards only; never written to memory).

    Never reads model free text. Falls back to reviewed inquiry templates keyed by stale/unknown decision constraints.
    """
    del evidence  # Reserved for future structured overlay phrases; never scrapes raw model text.
    if phrase_kind not in PHRASE_KINDS:
        return None
    if zh is None or gloss is None:
        key = topic
        if key is None and outcome is not None:
            stale = getattr(outcome, 'stale_keys', ()) or ()
            if stale:
                key = stale[0]
            else:
                q = getattr(outcome, 'discriminating_question', None)
                if isinstance(q, str) and q in _INQUIRY_TEMPLATES:
                    key = q
                else:
                    for row in getattr(outcome, 'matrix', {}).values():
                        unknown_key = next((k for k, v in row.items() if v == 'unknown'), None)
                        if unknown_key in _INQUIRY_TEMPLATES:
                            key = unknown_key
                            break
        resolved_key = key if key in _INQUIRY_TEMPLATES else 'default'
        pair = _INQUIRY_TEMPLATES[resolved_key]
        zh = pair[0] if zh is None else zh
        if gloss is None:
            lang = _cards_locale(locale)
            gloss_map = _INQUIRY_GLOSS_I18N.get(resolved_key, _INQUIRY_GLOSS_I18N['default'])
            gloss = gloss_map.get(lang, pair[1])
    if not isinstance(zh, str) or not isinstance(gloss, str):
        return None
    card_values = {'zh': zh.strip(), 'gloss': gloss.strip(), 'phrase_kind': phrase_kind}
    if check('save_phrase_hint', card_values) != ():
        return None
    return SavePhraseHintCard(zh=card_values['zh'], gloss=card_values['gloss'], phrase_kind=phrase_kind)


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
