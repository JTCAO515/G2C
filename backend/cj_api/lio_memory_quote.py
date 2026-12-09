"""Quote check and identifier check for memory candidates (R-1b #2666). Pure functions: no wire, no store, no model.

Nothing calls this module yet; R-1b wires it in after the R-1a data model (ADR-0015) lands.

Quote check: a candidate's quote must really appear in the traveller's turn. Case, width and punctuation are ignored, but
not in ways that change what was said: punctuation between two digits or two Latin letters still separates them (`5、8`
is not `58`, `1.5` is not `15`), a match may not start or end inside a number or a word (`7` is not in `78`,
`vegetarian` is not in `non-vegetarian`), and it may not cross the end of a sentence. `locate` returns the spans of the
original text the quote covers, so a caller can keep the exact half sentence (the span table of ADR-0015).

Identifier check: text that looks like an identity card, passport, phone or bank card number is never stored. The rules
are wide on purpose: a booking code that looks like a passport number, or any code of six characters or more with at least
five digits in a sentence with a word like "passport", "phone" or "卡号", is not stored either. Dates, prices, ages, room numbers and flight or train
numbers stay out because of their length or the way they are grouped. Some Chinese debit cards fail the Luhn check; they
are still caught when the sentence says "card" or "卡号".

`fold_numbers` is the one place that turns how a number may be written (zero-width characters, special spaces and dashes,
full-width or non-ASCII digits) into plain ASCII; other checks that look for numbers should use it too (#2881).
"""
import re
import unicodedata

_SENTENCE_END = frozenset('。！？!?；;\n')
_JOINERS = frozenset("-'‐‑’ʼ")   # one of these alone between two Latin letters joins a word: non-vegetarian, we're
_DASHES = frozenset('‐‑‒–—―−﹘﹣－')


def _clusters(text):
    """`(start, end)` of each base character with the combining marks that follow it."""
    start = 0
    for index in range(1, len(text) + 1):
        if index == len(text) or not unicodedata.combining(text[index]):
            yield start, index
            start = index


def _ignored(char):
    """Ignored by the quote check: punctuation (P*), separators (Z*), control and format characters (Cc, Cf)."""
    category = unicodedata.category(char)
    return category[0] in ('P', 'Z') or category in ('Cc', 'Cf')


def _word(char):
    return char.isascii() and char.isalnum()


# A folded piece: (character, start, end, whole) where start/end are offsets in the original text and `whole` is True
# when a match may begin or end at this piece (it is the first or last piece of what one original character became).
def _fold(text):
    pieces, gap, gap_chars = [], False, ''
    for start, end in _clusters(text):
        cluster = text[start:end]
        if all(_ignored(char) for char in cluster):
            gap, gap_chars = True, gap_chars + cluster
            continue
        digit = unicodedata.digit(cluster[0], None) if len(cluster) == 1 else None
        folded = str(digit) if digit is not None else unicodedata.normalize('NFKC', unicodedata.normalize(
            'NFC', cluster)).casefold()
        folded = ''.join(char for char in folded if not _ignored(char))
        if not folded:
            continue
        if gap and pieces:
            if any(char in _SENTENCE_END for char in gap_chars):
                pieces.append(('|', start, start, False))
            elif _word(pieces[-1][0]) and _word(folded[0]):
                joined = len(gap_chars) == 1 and gap_chars in _JOINERS and not folded[0].isdigit()
                pieces.append(('-' if joined else ' ', start, start, False))
        gap, gap_chars = False, ''
        for index, char in enumerate(folded):
            pieces.append((char, start, end, index == 0 or index == len(folded) - 1))
        if len(folded) > 1:   # inner pieces of an expansion (½ → 1⁄2, ß → ss) cannot be where a match starts or ends
            first, last = pieces[-len(folded)], pieces[-1]
            pieces[-len(folded)] = (first[0], first[1], first[2], 'first')
            pieces[-1] = (last[0], last[1], last[2], 'last')
    return pieces


MAX_SPANS = 16


def locate(quote, original):
    """Spans `(start, end)` of `original` that the quote covers, in order and without repeats; empty when not there.

    A quote left with nothing after folding (only punctuation or space) is never found. Places are reported up to
    `MAX_SPANS`, enough for a caller to tell an ambiguous quote (more than one span) from a unique one.
    """
    if type(quote) is not str or type(original) is not str:
        return ()
    needle = _fold(quote)
    while needle and needle[0][0] in ' -|':
        needle.pop(0)
    while needle and needle[-1][0] in ' -|':
        needle.pop()
    if not needle:
        return ()
    target = ''.join(piece[0] for piece in needle)
    haystack = _fold(original)
    folded = ''.join(piece[0] for piece in haystack)
    spans, at = {}, folded.find(target)
    while at >= 0 and len(spans) < MAX_SPANS:
        end = at + len(target)
        first, last = haystack[at], haystack[end - 1]
        before = folded[at - 1] if at else ''
        after = folded[end] if end < len(folded) else ''
        if (first[3] in (True, 'first') and last[3] in (True, 'last')
                and not (_word(target[0]) and (_word(before) or before == '-'))
                and not (_word(target[-1]) and (_word(after) or after == '-'))):
            spans.setdefault((first[1], last[2]))
        at = folded.find(target, at + 1)
    return tuple(spans)


def verified(quote, original):
    """True only when the quote appears in the original turn (see `locate`)."""
    return bool(locate(quote, original))


# --- numbers ------------------------------------------------------------------------------------------------------
def fold_numbers(text):
    """`(folded, offsets)`: `text` with zero-width and other format characters removed, every decimal digit in any
    script made ASCII, every special space made ' ' and every dash made '-', everything else NFKC; `offsets[i]` is where
    `folded[i]` came from in `text`. Shared with the card masking of #2881 so both see the same numbers."""
    folded, offsets = [], []
    for offset, char in enumerate(text):
        category = unicodedata.category(char)
        if category == 'Cf':
            continue
        if category == 'Nd':
            pieces = str(unicodedata.digit(char))
        elif category == 'Zs' or char == '\t':
            pieces = ' '
        elif char in _DASHES or category == 'Pd':
            pieces = '-'
        else:
            pieces = unicodedata.normalize('NFKC', char)
        for piece in pieces:
            folded.append(piece)
            offsets.append(offset)
    return ''.join(folded), offsets


_GROUP = re.compile(r'[0-9]+(?:[Xx](?![A-Za-z]))?')
_JOIN = re.compile(r' {0,2}[().\-]? {0,2}[()]? {0,2}')   # what may stand between two groups of one number
_PASSPORT = re.compile(r'(?<![0-9A-Za-z])[A-Za-z]{1,2}[ \-]?[0-9]{7,8}(?![0-9A-Za-z])')
_KEYWORDS = (
    ('passport', re.compile(r'passport|护照|reisepass|passeport|pasaporte', re.I)),
    ('id_card', re.compile(r'身份证|证件|\bID\b|identity (?:card|number)|national id', re.I)),
    ('phone', re.compile(r'电话|手机|号码|phone|mobile|\btel\b|cell|whats ?app|wechat|微信|line id', re.I)),
    ('bank_card', re.compile(r'卡号|银行卡|信用卡|card number|credit card|debit card|bank card|account (?:number|no)|账号',
                             re.I)),
)
_CODE = re.compile(r'(?<![0-9A-Za-z])(?=[0-9A-Za-z]*[0-9](?:[0-9A-Za-z]*[0-9]){4})[0-9A-Za-z]{6,20}(?![0-9A-Za-z])')
_LONG_DIGITS = re.compile(r'[0-9](?:[ \-.]?[0-9]){5,}')
_SENTENCES = re.compile(r'[^。！？!?；;\n]+')
_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_ID_CHECK = '10X98765432'
_CN_MOBILE = re.compile(r'(?:86)?1[3-9][0-9]{9}')
_CN_MOBILE_SHAPES = frozenset({(11,), (3, 4, 4), (3, 8), (2, 11), (2, 3, 4, 4), (4, 4, 4)})
_NANP_SHAPES = frozenset({(3, 3, 4), (1, 3, 3, 4), (10,)})
_ID_SHAPES = frozenset({(18,), (6, 8, 4), (6, 8, 3, 1), (4, 4, 4, 4, 2)})
_CARD_SHAPES = frozenset({(4, 6, 5), (4, 6, 4)})   # Amex, Diners


def _id_card(digits):
    """Mainland resident identity card: 18 characters with a valid check character."""
    if len(digits) != 18 or not digits[:17].isdigit():
        return False
    total = sum(int(d) * w for d, w in zip(digits[:17], _ID_WEIGHTS))
    return _ID_CHECK[total % 11] == digits[17].upper()


def _luhn(digits):
    """The Luhn check digit test used by card numbers."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char) * (2 if index % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _kind_of_groups(groups, plus):
    """Kind of one candidate number made of digit groups, as written."""
    digits = ''.join(groups)
    shape = tuple(map(len, groups))
    if shape in _ID_SHAPES and _id_card(digits):
        return 'id_card'
    if digits[-1] in 'Xx':   # an X after the digits only counts for the identity card check character
        groups = (*groups[:-1], groups[-1][:-1]) if len(groups[-1]) > 1 else groups[:-1]
        if not groups:
            return None
        digits, shape = ''.join(groups), tuple(map(len, groups))
    if _CN_MOBILE.fullmatch(digits) and shape in _CN_MOBILE_SHAPES:
        return 'phone'
    if plus and 8 <= len(digits) <= 15:
        return 'phone'
    if shape in _NANP_SHAPES and (len(digits) == 10 or digits[0] == '1') and digits[-10] in '23456789':
        if shape != (10,):   # ten plain digits are an order number as often as a phone; keywords decide those
            return 'phone'
    if digits[0] == '0' and 10 <= len(digits) <= 11 and digits[1] != '0' and len(groups) <= 3:
        return 'phone'   # a national number with its trunk 0: UK 07700 900123, FR 06 12 34 56 78 written whole
    # Card numbers start with 2 to 6 and are written whole, in fours (the last group may be shorter), or Amex/Diners.
    if (13 <= len(digits) <= 19 and digits[0] in '23456' and _luhn(digits)
            and (len(groups) == 1 or all(n == 4 for n in shape[:-1]) or shape in _CARD_SHAPES)):
        return 'bank_card'
    return None


def _numbers(text):
    """Each written number as `(groups, plus)`: digit groups joined by at most a short separator."""
    chain, plus, last_end = [], False, None
    for match in _GROUP.finditer(text):
        if chain and _JOIN.fullmatch(text[last_end:match.start()]):
            chain.append(match[0])
        else:
            if chain:
                yield chain, plus
            chain = [match[0]]
            plus = text[:match.start()].rstrip(' (').endswith('+')
        last_end = match.end()
    if chain:
        yield chain, plus


def _kinds_of_number(groups, plus):
    """Kinds found in the whole number or in any one of its groups (`2026-12-09 13800138000` still finds the phone).

    Stretches of several groups inside a longer run are not tried: lists of years, prices or room numbers would match a
    card or a phone too often. A grouped number glued to other numbers is left to the keyword rule.
    """
    kinds = {_kind_of_groups(groups, plus)}
    if len(groups) > 1:
        kinds |= {_kind_of_groups([group], plus and index == 0) for index, group in enumerate(groups)}
    return kinds - {None}


def identifier_kinds(text):
    """The kinds of identifier found in `text`: a subset of {'id_card', 'passport', 'phone', 'bank_card'}."""
    if type(text) is not str:
        return frozenset()
    text, _ = fold_numbers(text)
    kinds = set()
    for groups, plus in _numbers(text):
        kinds |= _kinds_of_number(groups, plus)
    if _PASSPORT.search(text):
        kinds.add('passport')
    for sentence in _SENTENCES.findall(text):
        if _CODE.search(sentence) or _LONG_DIGITS.search(sentence):
            kinds |= {kind for kind, words in _KEYWORDS if words.search(sentence)}
    return frozenset(kinds)


def has_identifier(text):
    """True when `text` holds anything that looks like an identity, passport, phone or bank card number."""
    return bool(identifier_kinds(text))
