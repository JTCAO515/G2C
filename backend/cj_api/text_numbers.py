"""How a number may be written, folded to plain ASCII (#2881, R-1b #2666). Pure function, no other imports.

Meant to be shared by the card masking of `lio_harness.failure` (#2881) and the identifier check of `lio_memory_quote`,
so both see the same digits: change it only in a PR that runs both test suites.
"""
import unicodedata

_DASHES = frozenset('\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d')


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
