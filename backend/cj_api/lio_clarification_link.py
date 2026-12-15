"""Clarification link (#3222, JT 12-15 "加，进 101"): bind a short reply to the question Lio just asked.

Today the next turn recomputes what is still missing, and the model decides whether "5" or "北京" answers the question.
This module is the deterministic half: from the stored planning context it works out WHICH fields the last question
asked for (`missing_fields`, an upper bound), and `link_reply` binds a reply to one of them only when the whole message is nothing but
that answer. Anything else (a question, a request, a longer sentence, a reading two asked fields could share, a city
that is not on the list) returns None and the existing path decides. The rules are conservative, not a proof: they are
checked by the tests and the review, and a wrong link is still possible for a wording nobody tried.

Pure functions, no I/O, nothing imported from the planning host. NOT wired into the host in this change: wiring is a
separate, reviewed step in `local_lio_national.py`. See docs/design/lio-clarification-link.md.
"""
from dataclasses import dataclass
import calendar
import logging
import os
import re

SWITCH = 'CJ_LIO_CLARIFICATION_LINK'   # worker only; off unless exactly '1'; any other value is off with an audit code
_audit = logging.getLogger('cj_usage.audit')

# The order Lio asks in (`_clarify` prompts): one question may ask several, the reply may answer only the first.
FIELDS = ('city', 'duration_days', 'start_date', 'party_size')
MAX_REPLY = 24

_ZH_DIGITS = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_EN_NUMBERS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}
_NUMBER = r'(?:\d{1,2}|[零〇一二两三四五六七八九十]{1,3}|one|two|three|four|five|six|seven|eight|nine|ten)'
_END = r'[\s。.!！]*'
_DAYS = re.compile(rf'\s*(?:(?P<zh>{_NUMBER})\s*(?P<unit>天|日)|(?P<en>{_NUMBER})\s+days?|(?:for\s+)?(?P<en2>{_NUMBER})\s+days?){_END}', re.I)
_PARTY = re.compile(rf'\s*(?:(?:我们)?(?P<zh>{_NUMBER})\s*(?:个人|人|位|口人)|(?P<en>{_NUMBER})\s+(?:people|persons|of us|adults)|'
                    rf'(?P<solo>just me|only me|alone|solo|我一个人|一个人|就我|我自己)|'
                    rf'(?P<pair>我们俩|我俩|两个人|两位)){_END}', re.I)
# Without a year only the written forms count (3月5日, Dec 20). "3-5", "3.5", "3/5" are ranges, decimals or a month-day
# order that differs by region; they need a four-digit year to be a date.
_DATE = re.compile(r'\s*(?:(?P<year>\d{4})\s*[年/.-]\s*(?P<month>\d{1,2})\s*[月/.-]\s*(?P<day>\d{1,2})|'
                   r'(?P<zmonth>\d{1,2})\s*月\s*(?P<zday>\d{1,2}))\s*(?:日|号)?' + _END + '|'
                   r'\s*(?P<en_month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(?P<en_day>\d{1,2})(?:st|nd|rd|th)?'
                   + _END, re.I)
_MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
_CITIES = {'北京': 'beijing', '上海': 'shanghai', '成都': 'chengdu', '杭州': 'hangzhou', '西安': 'xian',
           'beijing': 'beijing', 'shanghai': 'shanghai', 'chengdu': 'chengdu', 'hangzhou': 'hangzhou',
           "xi'an": 'xian', 'xian': 'xian'}
_CITY = re.compile(r"\s*(?:去|到|想去|in\s+|to\s+)?(?P<name>[一-鿿]{2,3}|[a-z' ]{3,12})" + _END, re.I)
_BARE = re.compile(rf'\s*(?P<n>\d{{1,2}}|[零〇一二两三四五六七八九十]{{1,3}}){_END}')
_SPLIT = re.compile(r'[?？]|\b(?:can|could|should|how|what|when|where|why|do|does|is|are|please)\b|'
                    r'吗|呢|怎么|什么|能不能|可以|帮我|请|如果|或者|还是', re.I)


@dataclass(frozen=True)
class Link:
    field: str
    value: object   # int for duration_days / party_size, a city key, ('month', 'day'[, 'year']) for start_date
    quote: str      # the traveler's words that carry the value (the whole reply)


def _int(word):
    word = word.strip().casefold()
    if word.isdigit():
        return int(word)
    if word in _EN_NUMBERS:
        return _EN_NUMBERS[word]
    if word == '十':
        return 10
    if len(word) == 2 and word[0] == '十' and word[1] in _ZH_DIGITS:
        return 10 + _ZH_DIGITS[word[1]]
    if len(word) == 2 and word[1] == '十' and word[0] in _ZH_DIGITS:
        return _ZH_DIGITS[word[0]] * 10
    if len(word) == 3 and word[1] == '十' and word[0] in _ZH_DIGITS and word[2] in _ZH_DIGITS:
        return _ZH_DIGITS[word[0]] * 10 + _ZH_DIGITS[word[2]]
    if len(word) == 1 and word in _ZH_DIGITS:
        return _ZH_DIGITS[word]
    return None


def missing_fields(context):
    """The fields still missing in a stored `needs_details` planning context, in asking order. This is an UPPER BOUND of
    what the last question asked: the host often asks only the first one or two. The wiring step must pass `link_reply`
    the fields the question really asked (the host knows them when it calls `_clarify`) and store them in the context;
    passing this bound is safe only because `link_reply` refuses every reading that two fields could share."""
    try:
        if context['status'] != 'needs_details' or type(context['facts']) is not dict:
            return ()
        return tuple(field for field in FIELDS if field not in context['facts'])
    except (KeyError, TypeError):
        return ()


def _days(text, date_asked=False):
    match = _DAYS.fullmatch(text)
    if match is not None and match['unit'] == '日' and date_asked:
        return None   # "5日" can be the 5th
    number = _int(match['zh'] or match['en'] or match['en2']) if match else None
    return number if number and 1 <= number <= 60 else None


def _party(text):
    match = _PARTY.fullmatch(text)
    if match is None:
        return None
    if match['solo']:
        return 1
    if match['pair']:
        return 2
    number = _int(match['zh'] or match['en'])
    return number if number and 1 <= number <= 30 else None


def _date(text):
    match = _DATE.fullmatch(text)
    if match is None:
        return None
    if match['en_month']:
        month, day, year = _MONTHS.index(match['en_month'].casefold()[:3]) + 1, int(match['en_day']), None
    elif match['year']:
        month, day, year = int(match['month']), int(match['day']), int(match['year'])
    else:
        month, day, year = int(match['zmonth']), int(match['zday']), None
    if year is not None and not 1900 <= year <= 2100:
        return None
    if not (1 <= month <= 12 and 1 <= day <= calendar.monthrange(year or 2024, month)[1]):
        return None
    return (month, day) if year is None else (month, day, year)


def _city(text):
    match = _CITY.fullmatch(text)
    return _CITIES.get(match['name'].strip().casefold()) if match else None


_READERS = {'duration_days': _days, 'party_size': _party, 'start_date': _date, 'city': _city}


def link_reply(text, asked, locale=None):
    """Bind `text` to one of the `asked` fields, or None. A link needs ALL of: the reply is short (<= MAX_REPLY
    characters), has no question or request word, is wholly one answer of an asked field's type, and exactly one asked field
    can read it. A bare number reads as both days and people, so it binds only when just one of the two was asked."""
    if type(text) is not str or not asked:
        return None
    reply = text.strip()
    if not reply or len(reply) > MAX_REPLY or _SPLIT.search(reply):
        return None
    reads = []
    date_asked = 'start_date' in asked
    for field in asked:
        reader = _READERS.get(field)
        value = (_days(reply, date_asked) if field == 'duration_days' else reader(reply)) if reader is not None else None
        if value is not None:
            reads.append(Link(field, value, reply))
    bare = _BARE.fullmatch(reply)
    if bare is not None:
        number = _int(bare['n'])
        numeric = [field for field in asked if field in ('duration_days', 'party_size')]
        limits = {'duration_days': 60, 'party_size': 30}
        if len(numeric) == 1 and not date_asked and number and 1 <= number <= limits[numeric[0]]:
            reads.append(Link(numeric[0], number, reply))
    return reads[0] if len(reads) == 1 else None


def enabled(*, environ=None):
    """CJ_LIO_CLARIFICATION_LINK: off unless exactly '1'. A mistyped worker.env line never fails an answer."""
    value = (os.environ if environ is None else environ).get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_CLARIFICATION_LINK_INVALID value_length=%d', len(value))
        return False
    return value == '1'


KEY = 'clarification_asked'


def asked_marker(message_id, fields):
    """What the host stores in the planning context when it asks (only) `fields`: {KEY: {message_id, fields}}."""
    return {KEY: dict(message_id=message_id, fields=list(fields))}


def linked_days(previous, text, last_message_id):
    """The days a short reply gives to a "how many days?" question, as a `Link`, or None.

    Only the question the host itself wrote down counts: `previous` must carry the marker `asked_marker` stored when the
    host asked ONLY for the days, and it must name the traveler message right before this one (`last_message_id`). A marker
    that was copied forward past another turn (a consultation in between, say) is not about this reply. Nothing is inferred
    from which facts are missing."""
    try:
        marker = previous[KEY]
        if (last_message_id is None or type(marker) is not dict or set(marker) != {'message_id', 'fields'}
                or marker['message_id'] != last_message_id or marker['fields'] != ['duration_days']):
            return None
    except (KeyError, TypeError):
        return None
    link = link_reply(text, ('duration_days',))
    return link if link is not None and link.field == 'duration_days' else None
