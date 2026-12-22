"""Quote check and identifier check for memory candidates (R-1b #2666). Pure functions: no wire, no store, no model.

Nothing calls this module yet; R-1b wires it in after the R-1a data model (ADR-0015) lands.

Quote check: a candidate's quote must really appear in the traveller's turn. Case, width and punctuation are ignored, but
not in ways that change what was said: punctuation between two digits or two letters still separates them (`5、8`
is not `58`, `1.5` is not `15`), a match may not start or end inside a number or a word (`7` is not in `78`,
`vegetarian` is not in `non-vegetarian`), and it may not join across a stop: a comma, enumeration comma, full stop,
semicolon, question or exclamation mark, ellipsis, dash or colon, in any width or script, or a line break (reminders 594,
654). Where the original has a stop, the quote must have one at the same place (any stop stands for any other). A dot,
comma or colon between two digits is part of the number (1.5, 3,500, 10:30), not a stop. `locate` returns the spans of
the original text the quote covers, so a caller can keep the exact half sentence (the span table of ADR-0015).

Identifier check: text that looks like an identity card, passport, phone or bank card number is never stored. The rules
are wide on purpose: a booking code that looks like a passport number, or any code of six characters or more with at least
five digits in a sentence with a word like "passport", "phone" or "卡号", is not stored either. Dates, prices, ages, room numbers and flight or train
numbers stay out because of their length or the way they are grouped. Some Chinese debit cards fail the Luhn check; they
are still caught when the sentence says "card" or "卡号".

`text_numbers.fold_numbers` is the one place that turns how a number may be written (zero-width characters, special
spaces and dashes, full-width or non-ASCII digits) into plain ASCII; the card masking of #2881 uses it too.
"""
import re
import unicodedata

from .text_numbers import fold_numbers

# Hard stops (reminders 594, 654): a quote never joins across a comma, enumeration comma, full stop, semicolon, question
# or exclamation mark, ellipsis (…, ...), dash (—, ——) or colon, nor across a line break. A mark counts when it or its
# NFKC form holds one of these, so full-width, small, vertical and compatibility forms count too (，．‼ ⁉ … ﹕ ︙ ;).
# Space, quotes and brackets stay ignored.
_STOPS = frozenset(',、。.;?!:\n\r\x0b\x0c\x85\u2028\u2029'
                   '،؛؟۔'          # Arabic comma, semicolon, question mark, full stop
                   '।॥'            # Devanagari danda and double danda
                   '\u2014\u2015\u2e3a\u2e3b')   # em dash, horizontal bar, two- and three-em dash
# Other dashes (Pd: - – ‐ 〜 ...) are a stop too, except where they join: between two digits, with space or without,
# they are a range (3-5, 3 - 5 people; reminders 674), and one dash alone with no space between two letters or digits
# of a spaced script joins a word (non-vegetarian, COVID-19). So "No - spicy", "No--spicy", "不--辣", "不-辣" all stop.


def _stop(gap_chars, before, after):
    """Whether the ignored characters between two folded pieces (`before` and `after`) hold a stop."""
    for char in gap_chars:
        if char in _STOPS or any(part in _STOPS for part in unicodedata.normalize('NFKC', char)):
            return True
    dashes = sum(unicodedata.category(char) == 'Pd' for char in gap_chars)
    if not dashes or (before.isdigit() and after.isdigit()):
        return False
    spaced = any(char.isspace() or unicodedata.category(char)[0] == 'Z' for char in gap_chars)
    return dashes > 1 or spaced or not (_word(before) and _word(after))


def _number_mark(gap_chars):
    """A single dot or comma (as written, half-width) or a single colon of any width: part of a number between digits."""
    if gap_chars in ('.', ','):
        return True
    return len(gap_chars) == 1 and unicodedata.normalize('NFKC', gap_chars) == ':'


_JOINERS = frozenset("-'‐‑‒–’ʼ")   # one of these alone between two letters joins a word: non-vegetarian, we're
# Marks put into the folded text. They are control characters, which `_ignored` drops from any quote, so a quote can
# never spell one out: a gap between two words or numbers, a joiner inside a word, the end of a sentence.
_GAP, _JOINED, _STOP = '\x00', '\x01', '\x02'
_MARKS = frozenset((_GAP, _JOINED, _STOP))
# Scripts written without spaces between words: a match may start or end next to any of their characters.
_UNSPACED = ('CJK', 'HIRAGANA', 'KATAKANA', 'HANGUL', 'THAI', 'LAO', 'KHMER', 'MYANMAR', 'TIBETAN', 'IDEOGRAPHIC',
             'HALFWIDTH KATAKANA', 'HALFWIDTH HANGUL', 'BOPOMOFO', 'YI ')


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


# Inline CJK separators collapsed in detection views: legacy separators (kept for strictness, including -, ., 、, —, ―)
# plus every character ignored by `_ignored()` that is not a hard stop in `_STOPS` (e.g. •, ‣, /, *, (, 「, ", ').
_LEGACY_CJK_SEP = frozenset('-·.、_‐‑‒–—―－．・･‧')


def _is_cjk_char(char):
    return '\u3400' <= char <= '\u9fff'


def _is_cjk_sep(char):
    if char.isspace() or char in _LEGACY_CJK_SEP:
        return True
    return char not in _STOPS and _ignored(char)


def _collapse_cjk_sep(text):
    """Collapse runs of inline CJK separators strictly between two CJK characters."""
    if not text:
        return text
    out, i, length = [], 0, len(text)
    while i < length:
        if _is_cjk_sep(text[i]):
            j = i + 1
            while j < length and _is_cjk_sep(text[j]):
                j += 1
            if i > 0 and _is_cjk_char(text[i - 1]) and j < length and _is_cjk_char(text[j]):
                i = j
                continue
            out.append(text[i:j])
            i = j
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


def _word(char):
    """A letter or digit of a script that puts spaces between words (Latin, Cyrillic, Greek, Arabic, ...)."""
    if char and unicodedata.category(char)[0] == 'M':   # Indic vowel signs: inside a word, not after it
        return not unicodedata.name(char, '').startswith(_UNSPACED)
    if not char or not char.isalnum():
        return False
    return char.isascii() or not unicodedata.name(char, '').startswith(_UNSPACED)


# A folded piece: (character, start, end, whole) where start/end are offsets in the original text and `whole` is True
# when a match may begin or end at this piece (it is the first or last piece of what one original character became).
def _fold(text):
    pieces, gap, gap_chars = [], False, ''
    for start, end in _clusters(text):
        cluster = text[start:end]
        if all(_ignored(char) for char in cluster):
            if not all(unicodedata.category(char) == 'Cf' for char in cluster):   # a soft hyphen splits nothing
                gap, gap_chars = True, gap_chars + cluster
            continue
        digit = unicodedata.digit(cluster[0], None) if len(cluster) == 1 else None
        folded = str(digit) if digit is not None else unicodedata.normalize('NFKC', unicodedata.normalize(
            'NFC', cluster)).casefold()
        folded = ''.join(char for char in folded if not _ignored(char))
        if not folded:
            continue
        if gap and pieces:
            # A dot, comma or colon between two digits is part of the number (1.5, 3,500, 10:30): a gap, not a stop.
            in_number = _number_mark(gap_chars) and pieces[-1][0].isdigit() and folded[0].isdigit()
            if not in_number and _stop(gap_chars, pieces[-1][0], folded[0]):
                pieces.append((_STOP, start, start, False))
            elif _word(pieces[-1][0]) and _word(folded[0]):
                joined = len(gap_chars) == 1 and gap_chars in _JOINERS and not folded[0].isdigit()
                pieces.append((_JOINED if joined else _GAP, start, start, False))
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
    while needle and needle[0][0] in _MARKS:
        needle.pop(0)
    while needle and needle[-1][0] in _MARKS:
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
                and not (_word(target[0]) and (_word(before) or before == _JOINED))
                and not (_word(target[-1]) and (_word(after) or after == _JOINED))):
            spans.setdefault((first[1], last[2]))
        at = folded.find(target, at + 1)
    return tuple(spans)


def verified(quote, original):
    """True only when the quote appears in the original turn (see `locate`)."""
    return bool(locate(quote, original))


# --- numbers ------------------------------------------------------------------------------------------------------
_GROUP = re.compile(r'[0-9]+(?:[Xx](?![A-Za-z]))?')
_JOIN = re.compile(r' {0,2}[().\-]? {0,2}[()]? {0,2}')   # what may stand between two groups of one number
_PASSPORT = re.compile(r'(?<![0-9A-Za-z])[A-Za-z]{1,2}[ \-]?[0-9]{7,8}(?![0-9A-Za-z])')
_KEYWORDS = (
    ('passport', re.compile(r'护照|護照|\b(?:passport|reisepass|passeport|pasaporte)\b', re.I)),
    ('id_card', re.compile(r'身份证|身份證|身分證|证件|證件|\b(?:ID|identity (?:card|number)|national id)\b', re.I)),
    ('phone', re.compile(r'电话|電話|手机|手機|号码|號碼|微信|\b(?:phone|mobile|tel|cell|whats ?app|wechat|line id)\b', re.I)),
    ('bank_card', re.compile(r'卡号|卡號|银行卡|銀行卡|信用卡|[账帳賬][号號户戶]|\b(?:card number|credit card|debit card|bank card|'
                             r'account (?:number|no\.?))(?![A-Za-z])', re.I)),
)
_DATE = re.compile(r'(?<![0-9])[0-9]{4}[-./][0-9]{1,2}[-./][0-9]{1,2}(?![0-9])')   # 2027-05-01 is not an identifier
_HK_ID = re.compile(r'(?<![0-9A-Za-z])[A-Za-z]{1,2}[0-9]{6} ?\([0-9Aa]\)')
_CODE = re.compile(r'(?<![0-9A-Za-z])(?=[0-9A-Za-z]*[0-9](?:[0-9A-Za-z]*[0-9]){4})[0-9A-Za-z]{6,20}(?![0-9A-Za-z])')
_LONG_DIGITS = re.compile(r'[0-9](?:[ \-.]?[0-9]){5,}')
# fold_numbers has already turned line breaks into spaces: a line break does not end a sentence here, so a keyword on
# one line still reaches a number on the next (wider on purpose).
_SENTENCES = re.compile(r'[^。！？!?；;]+')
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


def _kind_of_groups(groups, plus, marked=False):
    """Kind of one candidate number made of digit groups, as written; `marked`: brackets, or only `-`/`.` between."""
    digits = ''.join(groups)
    shape = tuple(map(len, groups))
    if shape in _ID_SHAPES and _id_card(digits):
        return 'id_card'
    if digits[-1] in 'Xx':   # an X after the digits only counts for the identity card check character
        groups = (*groups[:-1], groups[-1][:-1]) if len(groups[-1]) > 1 else groups[:-1]
        if not groups:
            return None
        digits, shape = ''.join(groups), tuple(map(len, groups))
    if not digits.isdigit():   # an X anywhere else: `3x 1500` is three nights at 1500, not a number
        return None
    if digits.startswith('00') and 8 <= len(digits) - 2 <= 15 and digits[2] != '0':
        digits, plus = digits[2:], True   # 0086 138 0013 8000: the international prefix written as 00
        shape = (len(digits),)
    if _CN_MOBILE.fullmatch(digits) and shape in _CN_MOBILE_SHAPES:
        return 'phone'
    if plus and 8 <= len(digits) <= 15:
        return 'phone'
    # 415-555-0100, (415) 555-0100. Spaces alone are left out (`预算 300 500 1000`), and so are ten plain digits: both
    # are lists or order numbers as often as phones, and a word like "phone" next to them still catches them.
    if (shape in _NANP_SHAPES and shape != (10,) and (len(digits) == 10 or digits[0] == '1')
            and digits[-10] in '23456789' and (plus or marked)):
        return 'phone'
    # A national number with its trunk 0: UK 07700 900123, FR 06 12 34 56 78 (in pairs), or written whole.
    if digits[0] == '0' and 10 <= len(digits) <= 11 and digits[1] != '0' and (len(groups) <= 3 or set(shape) == {2}):
        return 'phone'
    # Card numbers start with 2 to 6 and are written whole, in fours (the last group may be shorter), or Amex/Diners.
    if (13 <= len(digits) <= 19 and digits[0] in '23456' and _luhn(digits)
            and (len(groups) == 1 or all(n == 4 for n in shape[:-1]) or shape in _CARD_SHAPES)):
        return 'bank_card'
    return None


def _numbers(text):
    """Each written number as `(groups, plus, marked)`: digit groups joined by at most a short separator."""
    chain, plus, joins, last_end = [], False, [], None
    for match in _GROUP.finditer(text):
        join = text[last_end:match.start()] if chain else None
        if chain and _JOIN.fullmatch(join):
            chain.append(match[0])
            joins.append(join)
        else:
            if chain:
                yield chain, plus, _marked(joins)
            chain, joins = [match[0]], []
            before = text[:match.start()]
            plus = before.rstrip(' (').endswith('+')
            if before.rstrip(' ').endswith('('):
                joins.append('(')
        last_end = match.end()
    if chain:
        yield chain, plus, _marked(joins)


def _marked(joins):
    """Brackets anywhere, or every separator a `-` or a `.`: written like a phone, not a list."""
    return any('(' in join or ')' in join for join in joins) or (
        bool(joins) and all(join.strip() in ('-', '.') for join in joins))


def _kinds_of_number(groups, plus, marked):
    """Kinds found in the whole number or in any one of its groups (`2026-12-09 13800138000` still finds the phone).

    Stretches of several groups inside a longer run are not tried: lists of years, prices or room numbers would match a
    card or a phone too often. A grouped number glued to other numbers is left to the keyword rule.
    """
    kinds = {_kind_of_groups(groups, plus, marked)}
    if len(groups) > 1:
        kinds |= {_kind_of_groups([group], plus and index == 0) for index, group in enumerate(groups)}
    return kinds - {None}


def identifier_kinds(text):
    """The kinds of identifier found in `text`: a subset of {'id_card', 'passport', 'phone', 'bank_card'}."""
    if type(text) is not str:
        return frozenset()
    text, _ = fold_numbers(text)
    kinds = set()
    for groups, plus, marked in _numbers(text):
        kinds |= _kinds_of_number(groups, plus, marked)
    if _PASSPORT.search(text):
        kinds.add('passport')
    if _HK_ID.search(text):
        kinds.add('id_card')
    for sentence in _SENTENCES.findall(text):
        sentence = _DATE.sub(' ', sentence)
        if _CODE.search(sentence) or _LONG_DIGITS.search(sentence):
            folded_sentence = _collapse_cjk_sep(sentence)
            kinds |= {
                kind for kind, words in _KEYWORDS
                if words.search(sentence) or (folded_sentence != sentence and words.search(folded_sentence))
            }
    return frozenset(kinds)


def has_identifier(text):
    """True when `text` holds anything that looks like an identity, passport, phone or bank card number."""
    return bool(identifier_kinds(text))
