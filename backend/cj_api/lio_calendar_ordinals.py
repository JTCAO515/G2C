"""Compile explicit fixed-item day ordinals; no calendar dates are invented."""
from datetime import timedelta
import re

from cj_needs.domain import InvalidInput

from .lio_planning_grounding import NUMBERS


# Match the whole number before validating it. Ignoring a bad second endpoint
# would turn a range or an alternative into a confident one-day commitment.
_DAY = re.compile(
    r'第\s*(?P<zh>[+-]?[零〇一二两三四五六七八九十百千万\d]+(?:[.．]\d+)?)\s*天(?P<relative>[后之])?'
    r'|\bday\s+(?P<number>[+-]?\d+(?:\.\d+)?)\b(?P<short_range>\s*[–—-]\s*\d+\b(?!:))?'
    r'|\b(?P<ordinal>first|second|third)\s+day\b'
    r'|(?P<unsupported>最后一天|\b(?:fourth|fifth|sixth|seventh|eighth|ninth|tenth|last)\s+day\b'
    r'|\bday\s+(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b)', re.I)
_ENGLISH_ORDINAL = {'first': 1, 'second': 2, 'third': 3}
_RANGE = re.compile(r'\s*(?:到|至|[–—-]|to|through)\s*', re.I)
_TENS = re.compile(r'([二三四五六七八九]?)十([一二三四五六七八九]?)')


def _ordinal(match):
    if match['unsupported'] or match['relative'] or match['short_range']:
        raise InvalidInput('unsupported fixed day expression')
    if match['ordinal']:
        return _ENGLISH_ORDINAL[match['ordinal'].casefold()]
    raw = match['zh'] or match['number']
    if re.fullmatch(r'[1-9][0-9]?', raw):
        return int(raw)
    if raw in NUMBERS:
        return NUMBERS[raw]
    if parts := _TENS.fullmatch(raw):
        tens, units = parts.groups()
        return 10 * (NUMBERS[tens] if tens else 1) + (NUMBERS[units] if units else 0)
    raise InvalidInput('unsupported fixed day ordinal')


def absolute_fixed_days(text, first):
    """Use the same ordinal vocabulary when comparing original evidence with dated fields."""
    def replace(match):
        return (first + timedelta(days=_ordinal(match) - 1)).isoformat()
    try:
        return _DAY.sub(replace, text)
    except OverflowError:
        raise InvalidInput('fixed day outside calendar') from None


def fixed_ordinals(quote, day_count):
    matches = list(_DAY.finditer(quote))
    values = [_ordinal(match) for match in matches]
    if (len(values) not in (1, 2) or any(index > day_count for index in values)
            or len(values) == 2 and (values[0] >= values[1]
                or _RANGE.fullmatch(quote[matches[0].end():matches[1].start()]) is None)):
        raise InvalidInput('fixed arrangement needs an unambiguous original day range')
    return values[0], values[-1]
