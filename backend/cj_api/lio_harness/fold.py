"""Text folded for finding numbers, with the way back to the original (#2881).

A number written to slip past a pattern still reads as a number to a person: digits split by a no-break or ideographic
space, a zero-width space or a soft hyphen, joined by an en dash or a non-breaking hyphen, or written in Arabic-Indic or
full-width digits. `fold` turns each of those into the plain form a pattern looks for, and remembers, for every folded
character, which character of the original it came from, so a match found in the folded text can be hidden in the
original and everything else is shown exactly as written.

Pure and standard library only: anything that looks for numbers in traveler text can fold first (#2881; R-1b's format
checks may use the same).
"""
import unicodedata

# A minus sign is a dash to a reader (U+2212 is a math symbol, not a dash punctuation character).
_DASHES = frozenset('−')


def fold(text):
    """(folded, origin). Each character of `text` goes through NFKC on its own, then: a format character (zero-width
    space and joiners, soft hyphen, word joiner, byte order mark, direction marks) is dropped; any space separator
    (no-break, ideographic, narrow no-break) becomes ' '; any dash (en dash, non-breaking hyphen, minus sign) becomes
    '-'; any decimal digit (Arabic-Indic, Devanagari, full-width, ...) becomes its ASCII digit. `origin[i]` is the index
    in `text` of the character that folded character `i` came from; a run folded[a:b] (b > a) covers
    text[origin[a]:origin[b - 1] + 1], including whatever was dropped inside it."""
    folded, origin = [], []
    for index, ch in enumerate(text):
        for part in unicodedata.normalize('NFKC', ch):
            category = unicodedata.category(part)
            if category == 'Cf':
                continue
            if category == 'Zs':
                part = ' '
            elif category == 'Pd' or part in _DASHES:
                part = '-'
            else:
                digit = unicodedata.decimal(part, None)
                if digit is not None:
                    part = str(digit)
            folded.append(part)
            origin.append(index)
    return ''.join(folded), origin
