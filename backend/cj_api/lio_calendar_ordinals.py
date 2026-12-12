"""Compile explicit fixed-item day ordinals; no calendar dates are invented."""
from datetime import timedelta
import re

from cj_needs.domain import InvalidInput

from .lio_planning_grounding import NUMBERS


# Match the whole number before validating it. Ignoring a bad second endpoint
# would turn a range or an alternative into a confident one-day commitment.
_ZH_NUMBER = r'[+-]?[零〇一二两三四五六七八九十百千万\d]+(?:[.．]\d+)?'
# A shared unit belongs to both endpoints. Keep the separator so that a
# choice cannot be mistaken for a range, even when both numbers are equal.
_ZH_PAIR = re.compile(
    rf'第\s*({_ZH_NUMBER})\s*[天日]?\s*(到|至|或者?|还是|和|、|[–—-])\s*第?\s*({_ZH_NUMBER})\s*[天日]')
_EN_PAIR = re.compile(
    r'\bday\s+([+-]?\d+)\s+(through|to|or|and)\s+([+-]?\d+(?:\.\d+)?)\b(?!:|\s*[ap]\.?m\b)', re.I)
# A number still joined to the outside of the matched days is an unresolved
# endpoint, not permission to shorten the expression. A clock is not a day.
_JOIN = r'(?:到|至|或者?|还是|和|、|[–—-]|\b(?:through|to|or|and)\b)'
_LEFTOVER_BEFORE = re.compile(rf'(?<![\d:：-])(?:第\s*)?{_ZH_NUMBER}\s*{_JOIN}\s*$', re.I)
_LEFTOVER_AFTER = re.compile(rf'\s*{_JOIN}\s*(?:第\s*)?{_ZH_NUMBER}(?![\d:：])', re.I)
_DAY = re.compile(
    rf'第\s*(?P<zh>{_ZH_NUMBER})\s*天(?P<relative>[后之])?'
    r'|\bday\s+(?P<number>[+-]?\d+(?:\.\d+)?)\b'
    r'|\b(?P<ordinal>first|second|third)\s+day\b'
    rf'|(?P<unsupported>第\s*{_ZH_NUMBER}\s*日|最后一天|\b(?:fourth|fifth|sixth|seventh|eighth|ninth|tenth|last)\s+day\b'
    r'|\bday\s+(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b)', re.I)
_ENGLISH_ORDINAL = {'first': 1, 'second': 2, 'third': 3}
_RANGE = re.compile(r'\s*(?:到|至|[–—-]|to|through)\s*', re.I)
_TENS = re.compile(r'([二三四五六七八九]?)十([一二三四五六七八九]?)')


def _ordinal(match):
    if match['unsupported'] or match['relative']:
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


def _day_mentions(text):
    """Recognise one complete day or range before either caller uses a single endpoint."""
    text = _ZH_PAIR.sub(r'第\1天\2第\3天', text)
    text = _EN_PAIR.sub(r'day \1 \2 day \3', text)
    mentions = [(match, _ordinal(match)) for match in _DAY.finditer(text)]
    if mentions and (_LEFTOVER_BEFORE.search(text, 0, mentions[0][0].start())
                     or _LEFTOVER_AFTER.match(text, mentions[-1][0].end())):
        raise InvalidInput('incomplete fixed day expression')
    if len(mentions) > 2:
        raise InvalidInput('fixed arrangement needs a single day range')
    if len(mentions) == 2:
        (start, first), (end, last) = mentions
        if first >= last or not _RANGE.fullmatch(text[start.end():end.start()]):
            raise InvalidInput('fixed arrangement needs an unambiguous original day range')
    return text, mentions


def absolute_fixed_days(text, first):
    """Replace ordinals only after checking the entire original day expression."""
    text, mentions = _day_mentions(text)
    for match, number in reversed(mentions):
        try:
            day = first + timedelta(days=number - 1)
        except OverflowError:
            raise InvalidInput('fixed day outside calendar') from None
        text = text[:match.start()] + day.isoformat() + text[match.end():]
    return text


def fixed_ordinals(quote, day_count):
    _, mentions = _day_mentions(quote)
    if not mentions or mentions[-1][1] > day_count:
        raise InvalidInput('fixed arrangement needs an unambiguous original day range')
    return mentions[0][1], mentions[-1][1]
