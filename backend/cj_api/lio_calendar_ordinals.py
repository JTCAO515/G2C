"""Compile explicit fixed-item day ordinals; no calendar dates are invented."""
from datetime import timedelta
import re

from cj_needs.domain import InvalidInput

from .lio_planning_grounding import CLAUSE_BREAK, EN_FIXED_EVENT, ISO, NUMBERS


# Match the whole number before validating it. Ignoring a bad second endpoint
# would turn a range or an alternative into a confident one-day commitment.
_NUMERAL = r'零〇一二两三四五六七八九十百千万\d'
_ZH_NUMBER = rf'[+-]?[{_NUMERAL}]+(?:[.．]\d+)?'
_DASH = r'[–—－-]'
_ZH_RANGE = rf'(?:到|至|{_DASH})'
_EN_RANGE = r'(?:through|to)'
_RANGE = re.compile(rf'\s*(?:{_ZH_RANGE}|{_EN_RANGE})\s*', re.I)

# Expand only supported ranges with a shared unit. Alternatives and unfamiliar
# endpoints must never be collapsed to whichever single day we can read.
_ZH_PAIR = re.compile(
    rf'第\s*({_ZH_NUMBER})\s*[天日]?\s*({_ZH_RANGE})\s*第?\s*({_ZH_NUMBER})\s*[天日]')
_EN_PAIR = re.compile(
    rf'\bday\s+([+-]?\d+)\s+({_EN_RANGE})\s+([+-]?\d+(?:\.\d+)?)\b(?!:|\s*[ap]\.?m\b)', re.I)

# A fixed date phrase may have a daypart, a clock or a clock interval.
# These qualify a day but must not hide an operator on either side of it.
_CLOCK = r'(?:[01]?\d|2[0-3])(?:[:：][0-5]\d(?!\d)|\s*[ap]\.?m\b\.?|[点时時])'
_CLOCK_SPAN = rf'{_CLOCK}(?:\s*(?:{_DASH}|[~～〜]|到|至|\bto\b)\s*{_CLOCK})?'
_CLAUSE_CLOCK = re.compile(
    rf'\b\d{{1,2}}\s*-\s*\d{{1,2}}\s*[ap]\.?m\b|{_CLOCK_SPAN}|[{_NUMERAL}]{{1,3}}[点时時](?:钟|半)?', re.I)
_DAYPART = (r'(?:凌晨|早晨|早上|上午|中午|下午|傍晚|晚上|夜间|晚间|清晨|午后'
            r'|\b(?:morning|noon|afternoon|evening|night|midnight)\b)')
# Accept a whole date slot: [event label] [time] [on] DAY(S) [daypart]
# [clock] [event]. Never strip arbitrary prose from around a numeral.
# Only the transition into event prose belongs here. The caller separately
# verifies the actual event, participants, clock values and source quotes.
_ZH_VENUE = r'(?:酒店|机场|车站|博物馆|火车站)'
_ZH_ACTIVITY = r'(?:集合|会议|会面|预订|预约|门票|航班|火车|接送|早餐|午餐|晚餐)'
_ZH_EVENT = rf'{_ZH_VENUE}?{_ZH_ACTIVITY}'
_EN_EVENT = rf'(?:{EN_FIXED_EVENT}|hotel stay)\b'
_EVENT_NOUN = re.compile(rf'(?:{_ZH_EVENT}|{_EN_EVENT})$', re.I)
# A new event with its own singular date assertion is a separate clause.
_EVENT_ASSERTION = re.compile(rf'(?:{_ZH_EVENT}在|{_EN_EVENT}\s+(?:is|was)\b)', re.I)
# Only an independently named event or a separate outing can change the
# subject of a following clause. Unrecognised prose cannot clear a conflict.
_SEPARATE_ACTIVITY = re.compile(
    rf'(?:我们?\s*)?(?:在\S+{_ZH_ACTIVITY}|(?:去\s*)?{_ZH_VENUE}(?:{_ZH_ACTIVITY}|(?=安排|定在|在|$))'
    r'|(?:参观|游览|逛|前往)\s*\S+)'
    r'|(?:(?:I|we)\s+)?(?:go\s+to|visit|tour)\s+\S+'
    # Match the entire event before the venue-only fallback. A place prefix
    # alone cannot distinguish a coordinated noun from a new assertion.
    rf'|{_EN_EVENT}'
    r'|(?:is\s+for\s+)?(?:(?:the|my|our|a|an)\s+)?(?:hotel|airport|museum|train|flight)'
    rf'(?=\s+{_EN_EVENT}|\s+is\s+on\b|$)', re.I)
_LEAD = re.compile(
    rf'(?:(?:{_ZH_EVENT}|{_EN_EVENT})[\s,:，：]*)?'
    rf'(?:{_CLOCK_SPAN}\s*{_DASH}?\s*)?'
    rf'(?:在|于|(?:on\s+)?the|on|(?:the\s+)?{_DAYPART}\s+of)?', re.I)
_TIME_TAIL = re.compile(
    rf'(?:(?:的|in the\s+)?{_DAYPART}\s*)?'
    rf'(?:(?:{_DASH}\s*|(?:at|from)\s+)?{_CLOCK_SPAN})?', re.I)
_EVENT_START = re.compile(
    rf'(?:我(?:们)?|本人|大家|全体)?\s*(?:{_CLOCK}|要在|在|到达|前往|入住|住|参加|出发|固定|{_ZH_EVENT})'
    rf'|(?:(?:I|we)\s+)?(?:have|meet|arrive|leave|stay|visit|check in|depart)\b|{_EN_EVENT}', re.I)
_EDGE = ' \t\r\n,，:：()（）'
# A choice or another day unit anywhere in the same assertion makes the
# ordinal insufficient, even if intervening prose is not a recognised time.
_DAY_UNIT = rf'[{_NUMERAL}今明昨前后次隔翌另每][天日周月]|\b(?:days?|weeks?|months?|yesterday|today|tomorrow)\b'
_UNRESOLVED = re.compile(rf'或|还是|日期|{ISO}|\bor\b|{_DAY_UNIT}', re.I)
_DAY = re.compile(
    rf'第\s*(?P<zh>{_ZH_NUMBER})\s*天(?P<relative>[后之])?'
    r'|\bday\s+(?P<number>[+-]?\d+(?:\.\d+)?)\b'
    r'|\b(?P<ordinal>first|second|third)\s+day\b'
    rf'|(?P<unsupported>第\s*{_ZH_NUMBER}\s*日|最后一天|次日|翌日'
    r'|\b(?:\d+(?:st|nd|rd|th)|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|next|following)\s+day\b'
    r'|\bday\s+(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b)', re.I)
_ENGLISH_ORDINAL = {'first': 1, 'second': 2, 'third': 3}
_TENS = re.compile(r'([二三四五六七八九]?)十([一二三四五六七八九]?)')


def mentions_day(text):
    """A quote with day evidence must be checked against the complete original statement."""
    return _DAY.search(text) is not None


def fixed_clause_scope(text, date_patterns):
    """Identify date evidence and independent subjects, never a replacement date."""
    # Mask complete clock ranges first. Otherwise 09:00-10:00 could look like
    # a calendar date, or its dash could conceal a separate activity.
    clean = _CLAUSE_CLOCK.sub(' ', text)
    remainder = clean
    for pattern in date_patterns:
        remainder = pattern.sub(' ', remainder)
    remainder = re.sub(_DAY_UNIT, ' ', _DAY.sub(' ', remainder), flags=re.I)
    action = remainder.strip(_EDGE)
    action = action[_TIME_TAIL.match(action).end():].lstrip(_EDGE)
    subject = _SEPARATE_ACTIVITY.match(action)
    dated = clean != remainder
    bare = not dated and _EVENT_NOUN.search(text) is not None
    noun = subject and _EVENT_NOUN.fullmatch(subject[0]) and not _EVENT_ASSERTION.match(text)
    return dated, subject[0] if subject else None, bare, bool(noun)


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


def _check_context(before, after):
    # Only the clauses adjoining the ordinal can qualify it. The original
    # text, including separate planning instructions, stays intact for grounding.
    before = CLAUSE_BREAK.split(before)[-1]
    after = CLAUSE_BREAK.split(after, maxsplit=1)[0]
    for context in (before, after):
        if _UNRESOLVED.search(context):
            raise InvalidInput('fixed day has an alternative or relative date')
    if not _LEAD.fullmatch(before.strip(_EDGE)):
        raise InvalidInput('unconfirmed fixed day prefix')
    tail = after.strip(_EDGE)
    qualifier = _TIME_TAIL.match(tail)
    event = tail[qualifier.end():].strip(_EDGE)
    if event and not _EVENT_START.match(event):
        raise InvalidInput('unconfirmed fixed day suffix')


def _day_mentions(text):
    """Recognise one complete day or range before either caller uses a single endpoint."""
    text = _ZH_PAIR.sub(r'第\1天\2第\3天', text)
    text = _EN_PAIR.sub(r'day \1 \2 day \3', text)
    mentions = [(match, _ordinal(match)) for match in _DAY.finditer(text)]
    if not mentions:
        return text, mentions  # Literal dates are checked by the caller.
    _check_context(text[:mentions[0][0].start()], text[mentions[-1][0].end():])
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
