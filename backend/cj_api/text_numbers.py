"""Text folded for finding numbers, with the way back to the original (#2881, R-1b #2666).

A number written to slip past a pattern still reads as a number to a person: digits split by a no-break or ideographic
space, a tab or a line break, a zero-width space, a soft hyphen, a variation selector or a combining mark, joined by an
en dash or a non-breaking hyphen, or written in Arabic-Indic, full-width or circled digits. `fold_numbers` turns each of
those into the plain form a pattern looks for, and remembers, for every folded character, which character of the
original it came from, so a match found in the folded text can be hidden in the original and everything else is shown
exactly as written.

Pure and standard library only. Shared on purpose: the ask card's masking (lio_harness.failure.masked, #2881) and the
memory line's identifier check (R-1b, lio_memory_quote) fold with this one function and keep their own rules for what
counts as a number to hide or not to store.
"""
import unicodedata

# Read as a hyphen though not dash punctuation (Pd): the minus sign U+2212. (Small and full-width hyphen-minus, U+FE63
# and U+FF0D, are listed too; NFKC already turns them into '-'.)
_DASHES = frozenset('\u2212\ufe63\uff0d')
# Shows nothing of its own: format characters and combining marks (nonspacing, enclosing).
_INVISIBLE = frozenset(('Cf', 'Mn', 'Me'))
# Hangul fillers are letters (Lo) that print as blank space.
_FILLERS = frozenset('\u115f\u1160\u3164\uffa0')
_SPACES = frozenset(('Zs', 'Zl', 'Zp'))


def fold_numbers(text):
    """(folded, offsets). Each character of `text` goes through NFKC on its own, then:
    - dropped: anything that shows nothing between two digits: format characters (Cf: zero-width space and joiners,
      soft hyphen, word joiner, byte order mark, direction marks), combining marks (Mn, Me: variation selectors, the
      combining grapheme joiner, accents, the keycap) and the Hangul fillers;
    - ' ': any whitespace (space separators such as no-break, ideographic and narrow no-break space; tab, line and
      paragraph breaks);
    - '-': any dash (Pd: en dash, non-breaking hyphen, ...) and the minus sign;
    - its ASCII digit: any character that stands for one digit (decimal digits of any script, full-width, and digits
      such as the dingbat circled ones).
    `offsets[i]` is the index in `text` of the character that folded character `i` came from; a run folded[a:b]
    (b > a) covers text[offsets[a]:offsets[b - 1] + 1], including whatever was dropped inside it."""
    folded, offsets = [], []
    for index, ch in enumerate(text):
        for part in unicodedata.normalize('NFKC', ch):
            category = unicodedata.category(part)
            if category in _INVISIBLE or part in _FILLERS:
                continue
            if category in _SPACES or part.isspace():
                part = ' '
            elif category == 'Pd' or part in _DASHES:
                part = '-'
            else:
                digit = unicodedata.decimal(part, None)
                if digit is None:
                    digit = unicodedata.digit(part, None)
                if digit is not None:
                    part = str(digit)
            folded.append(part)
            offsets.append(index)
    return ''.join(folded), offsets
