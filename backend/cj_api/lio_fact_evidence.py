"""F-4 (#2736): which changeable facts in an answer can be found in this turn's evidence.

Changeable facts are the details that go stale or get invented: opening times, prices, phone numbers, days of stay or
booking, links, and the proper names of places. This module only measures; #2656 turns it into a check of the new chain
(lio_harness/verify.py), which decides what happens to an answer. Nothing here edits text or calls a model.

- `index(texts)`: the evidence of one turn as comparable values. Evidence is what this turn's lookups returned (the
  tool results as JSON or text), the fact cards, and what the traveler said; a detail the traveler gave is never
  reported back to them.
- `extract(text)`: the same kinds of values in an answer, written in Chinese or English.
- `unsupported(answer, evidence)`: each value of the answer that the evidence does not hold, with its sentence.

It lives outside lio_harness/ because that package keeps all its patterns in intents.py and the checks module
(test_lio_harness: one intake and one keyword table). Routing never imports it.
"""
import bisect
import json
import math
import re
from dataclasses import dataclass

KINDS = ('time', 'money', 'percent', 'phone', 'days', 'url', 'train_flight', 'name')
# What `unsupported` reports unless asked otherwise. Names are indexed and extracted, but a famous place named without
# a lookup is common and usually right, so they are only reported when a caller asks for them.
VOLATILE = ('time', 'money', 'percent', 'phone', 'days', 'url')
# Hard fact classes enforced when CJ_LIO_HARNESS_SOURCED_ENFORCE=1 (#3588 Milestone B):
# prices, phone numbers, URLs, opening/ticket-release times, visa/stay days, and high-speed train/flight numbers.
HARD_FACT_KINDS = ('money', 'phone', 'url', 'time', 'days', 'train_flight')
# Numbers that do not change: the emergency lines, the immigration hotline, the city service line.
COMMON_PHONES = frozenset({'110', '119', '120', '122', '12367', '12345'})

_I = re.I
# The patterns are linear (#2864 review B1); these bound the work on pathological input. An answer is read up to one
# traveler message's size (12000 bytes); each evidence text further, since a lookup result can be long.
MAX_ANSWER_CHARS = 12000
MAX_EVIDENCE_CHARS = 200000


@dataclass(frozen=True)
class Value:
    kind: str  # one of KINDS
    value: object  # comparable: minutes of the day, an amount, digits, ('day'|'hour', n), a host and path, a name
    written: str  # as it stands in the text
    loose: bool = False  # a time with no part of the day ("3点", "8:30"): either half of the day may be meant


@dataclass(frozen=True)
class Miss:
    sentence: str  # the answer's sentence, exactly as written
    kind: str
    written: str


@dataclass(frozen=True)
class Index:
    times: frozenset = frozenset()
    amounts: frozenset = frozenset()
    # JSON values that are a number as a whole, kept only under a key of their kind: a temperature or a route distance
    # is not a price, a stay or a discount (#2864 review C1).
    prices: frozenset = frozenset()          # "cost": "60", "price": 0 is in amounts as free
    day_numbers: frozenset = frozenset()     # "booking_days": 7, "stay_hours": 240
    percent_numbers: frozenset = frozenset()  # "discount_rate": 50
    percents: frozenset = frozenset()
    phones: frozenset = frozenset()
    days: frozenset = frozenset()
    urls: frozenset = frozenset()  # (host, path)
    train_flights: frozenset = frozenset()  # uppercased rail/flight codes without trailing 次
    names: frozenset = frozenset()
    text: str = ''  # the evidence flattened and lower-cased, for names


# --- numbers ------------------------------------------------------------------------------------------------------
_CN_DIGITS = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_CN_UNITS = {'十': 10, '百': 100, '千': 1000}
_CN = '零〇一二两三四五六七八九十百千'
_NUM = rf'(?:\d+(?:,\d{{3}})*(?:\.\d+)?|[{_CN}]+)'


def _cn_number(text):
    """一百二十 -> 120, 十五 -> 15, 两千 -> 2000; None for anything else."""
    total, digit = 0, None
    for char in text:
        if char in _CN_DIGITS:
            if digit is not None:  # 一二 is not a number we read
                return None
            digit = _CN_DIGITS[char]
        elif char in _CN_UNITS:
            total += (1 if digit is None else digit) * _CN_UNITS[char]
            digit = None
        else:
            return None
    return total + (digit or 0)


def _number(text):
    if text is None:
        return None
    text = text.replace(',', '')
    if text[0].isdigit():
        value = float(text)
        return value if math.isfinite(value) else None
    value = _cn_number(text)
    return None if value is None else float(value)


# --- times --------------------------------------------------------------------------------------------------------
# The optional group holds its own spaces, and each number starts where a run of digits starts: no match is tried again
# from inside a run of digits or spaces (#2864 review B1).
_PART_OF_DAY = r'(?:(上午|早上|早晨|清晨|凌晨|中午|下午|傍晚|晚上|夜里|夜间)\s*)?'
_TIME_ZH = re.compile(_PART_OF_DAY + rf'(?<![\d{_CN}])({_NUM})\s*[点時时]\s*(?:(半)|({_NUM})\s*分?|整)?(?![\d{_CN}]*\s*(?:天|日|号|小时|个|次|元|块|分钟))')
_TIME_COLON = re.compile(_PART_OF_DAY + r'(?<![\d.])(?<!\d[:：])([01]?\d|2[0-4])\s*[:：]\s*([0-5]\d)(?![\d:])(?:\s*([ap])\.?\s*m\b\.?)?', _I)
_TIME_AMPM = re.compile(r'(?<![\d.:：])(1[0-2]|0?[1-9])\s*([ap])\.?\s*m\b\.?', _I)
_PM = ('下午', '傍晚', '晚上', '夜里', '夜间')


def _minutes(hour, minute, half=None, part=None):
    if hour is None or minute is None or hour > 24 or minute > 59:
        return None
    hour = int(hour)
    if half and half.lower() == 'p' and hour < 12:
        hour += 12
    if half and half.lower() == 'a' and hour == 12:
        hour = 0
    if part in _PM and hour < 12:
        hour += 12
    if part == '中午' and hour < 6:
        hour += 12
    return (hour % 24) * 60 + int(minute)


def _loose(hour, written_hour, *marks):
    """No part of the day, no am/pm, and not written as a 24-hour time (13–24, or 08 with its leading zero)."""
    return not any(marks) and 1 <= hour <= 12 and not written_hour.startswith('0')


class _Taken:
    """The characters already read as one value, so a later pattern does not read them again; linear in the text."""
    def __init__(self, text):
        self._mask = bytearray(len(text) + 1)

    def __contains__(self, match):
        return bool(self._mask[match.start()])

    def add(self, match):
        start, end = match.span()
        self._mask[start:end] = b'\x01' * (end - start)


def _times(text):
    """(match, minutes, loose) for each time in `text`."""
    found = []
    taken = _Taken(text)
    for match in _TIME_COLON.finditer(text):
        hour = int(match.group(2))
        found.append((match, _minutes(hour, int(match.group(3)), match.group(4), match.group(1)),
                      _loose(hour, match.group(2), match.group(1), match.group(4))))
        taken.add(match)
    for match in _TIME_AMPM.finditer(text):
        if match not in taken:
            found.append((match, _minutes(int(match.group(1)), 0, match.group(2)), False))
            taken.add(match)
    for match in _TIME_ZH.finditer(text):
        if match in taken:
            continue
        if not match.group(2)[0].isdigit() and not (match.group(1) or match.group(3) or match.group(4)
                                                    or match.group(0).endswith('整')):
            continue
        hour = _number(match.group(2))
        minute = 30 if match.group(3) else (_number(match.group(4)) if match.group(4) else 0)
        if hour is not None and minute is not None and hour == int(hour):
            found.append((match, _minutes(int(hour), int(minute), part=match.group(1)),
                          _loose(int(hour), match.group(2), match.group(1))))
    return [(match, value, loose) for match, value, loose in found if value is not None]


# A time is a fact in a clause about opening hours, service times or a forecast. "建议9点出发" is advice.
# A range on its own ("14:00–15:30 看展") is a plan, not opening hours: the clause must say open, close or last entry.
_TIME_CUE = re.compile(r'开放|开门|开馆|开到|营业|关门|闭馆|闭园|停止入场|停止售票|停止检票|最晚入场|最后入场|入场时间|截止入场|'
                       r'放票|开售|开票|首班|末班|最后一班|运营时间|将(?:会)?(?:下雨|下雪|转晴)|'
                       r'\b(?:will be|expect)\s+(?:\d{1,2}:\d{2}\s+)?(?:sunny|cloudy|rainy|snowy|raining|snowing)\b|'
                       r'\b(?:open|opens|opening hours|close(?!\s+to\b)|closes|closing|closed|open until|hours are|'
                       r'tickets?\s+(?:go|are)\s+on\s+sale|ticket\s+release|released?\s+at|on\s+sale\s+at|'
                       r'last (?:entry|admission|train|bus|metro|subway)|first (?:train|bus|metro|subway))\b', _I)
# Advice and estimates are not facts to look up: a budget, cash to carry, "about", "most museums". A budget word holds
# for the whole sentence ("粗算：住宿300–600元、吃100–200元"); the others only for their own clause, so "门票80元，记得带上
# 护照" still states a price. A softer "一般 / usually" still states a fact and is not an estimate (#2864 review B4).
_BUDGET = re.compile(r'预算|粗算|小面额|零钱|小钞|\b(?:budget|cash float|buffer|rough(?:ly)?|small (?:notes|bills|change))\b', _I)
_ESTIMATE = re.compile(r'预算|备用|备着|带上|身上带|带\s*\d|零钱|小钞|现金|能吃好|就够|备好|留出|一天留|每天留|粗算|估计|大约|大概|大致|(?<!预)约|人均|左右|上下|前后|以内|多数|不少|很多|部分|'
                       r'很常见|(?:^|(?<=[\s(（]))[~～](?=\d)|'
                       r'\b(?:budget|carry|keep|in cash|cash float|about|around|rough(?:ly)?|approximately|'
                       r'up to you|allow)\b|(?:yuan|元|rmb)\s+(?:in\s+)?cash\b', _I)
# A daily allowance is a budget ("每天300元", "一天50块"), but only for money: "每天9:00-17:00开放" states hours, and a
# ticket price stays a price ("门票每天60元") (#2864 review C2).
_DAILY_MONEY = re.compile(rf'(?:一天|每天|每日)\s*[\d{_CN}][\d{_CN}.,]*\s*(?:元|块|rmb|yuan)', _I)
_TICKET = re.compile(r'门票|票价|\b(?:tickets?|admission|entry)\b', _I)
# A condition is not a claim: "even where entry is free", "如果门票是60元". A bare "where" is not one: "The Palace
# Museum, where tickets are ¥60, opens at 8:30" states both.
_CONDITION = re.compile(r'如果|假如|要是|\b(?:if|unless|even where)\b', _I)
# Telling the traveler to check is not a claim: "看开放时间是否覆盖 14:00–17:00", "ask whether entry is free today".
_VERIFY = re.compile(r'是否|能否|可否|覆盖|确认|核实|问清|查一下|\b(?:whether|check|confirm)\b', _I)
# A question to the traveler ("under 1,500 or above 3,000 yuan?") asks, it does not state. Only the clause that asks is
# left out: "门票60元，需要我帮你预约吗？" still states the price (#2864 review B3). A ? inside a link is not a question.
_QUESTION = re.compile(r'？|\?(?=\s|$)')
_ASK_BREAK = re.compile(r'[，、；;。！!\n]|(?<!\d),|,(?!\d)|\s[—–-]\s')
# What the traveler is told to say or show ("ask: “这笔订单680元可以免费取消吗？”") is not Lio's claim.
_QUOTED = re.compile(r'“[^”]*(?:”|$)|「[^」]*(?:」|$)|"[^"]*(?:"|$)')

# --- money --------------------------------------------------------------------------------------------------------
_RANGE = r'(?:\s*(?:[-–—~～至到]|to)\s*' + rf'({_NUM}))?'
_MONEY_BEFORE = re.compile(r'(?:¥|￥|\bRMB|\bCNY|人民币)\s*' + rf'(\d+(?:,\d{{3}})*(?:\.\d+)?)(?!\d|[.,]\d)' + _RANGE +
                           r'(?!s\b|\s*(?:notes?|bills?|纸币|钞|面额))', _I)
_MONEY_AFTER = re.compile(rf'(?<![\d.,几数上好多{_CN}])({_NUM})' + _RANGE +
                          r'\s*(?:元|块钱|(?<=\d)块(?!儿)|(?<=\d\s)块(?!儿)|圆|(?:yuan|RMB|CNY)\b)'
                          # 三元桥, 三元里: a place name, not 3 yuan
                          r'(?<![一二两三四五六七八九十百千零〇]元(?=[桥里路街村坊区]))', _I)
# Free admission only: 免费 Wi-Fi, 免费取消 and a free riverside walk are not a price to look up.
_FREE = re.compile(r'门票免费|免费(?:参观|入场|入园|进入|开放|游览)|免门票|免票|不收门票|'
                   r'(?<![-‐])\bfree (?:admission|entry)\b|\b(?:admission|entry) is free\b|\bno (?:admission|entrance) fee\b', _I)


_PERCENT = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(?:[%％]|percent\b)|百分之\s*' + rf'({_NUM})', _I)
# A whole JSON value that says entry costs nothing: {"cost": "免费"}, {"price": "free"}.
_FREE_VALUE = re.compile(r'免费|免票|免门票|free|free (?:admission|entry)|0(?:\.0+)?\s*(?:元|yuan|rmb|cny)?', _I)


def _percents(text):
    return [(match, _number(match.group(1) or match.group(2))) for match in _PERCENT.finditer(text)
            if _number(match.group(1) or match.group(2)) is not None]


def _amounts(text):
    found = []
    taken = _Taken(text)
    for pattern in (_MONEY_BEFORE, _MONEY_AFTER):
        for match in pattern.finditer(text):
            if match in taken:
                continue
            taken.add(match)
            for group in (match.group(1), match.group(2)):
                value = _number(group)
                if value is not None:
                    found.append((match, value))
    for match in _FREE.finditer(text):
        found.append((match, 0.0))
    return found


# --- phones -------------------------------------------------------------------------------------------------------
# A Chinese character next to the number does not stop it ("请拨打010-12345678。"); +86 and 0086 drop the 0 of the
# area code ("+86-21-6321-1234") (#2864 review B2).
_PHONE = re.compile(r'(?<![A-Za-z0-9_.])(?:(?:\+86|0086)[\s-]?\(?0?[1-9]\d{1,2}\)?[\s-]?\d{3,4}[\s-]?\d{4}|'
                    r'(?:\+?86[\s-]?)?(?:\(?0\d{2,3}\)?[\s-]?\d{3,4}[\s-]?\d{4}|1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}|'
                    r'[48]00[\s-]?\d{3}[\s-]?\d{4}|\d{3}-\d{3,4}-\d{4}))(?![A-Za-z0-9_]|\.\d)')
# Short hotlines (12367, 12345, 110) only next to a word that makes them a phone number.
_HOTLINE = re.compile(r'(?:电话|热线|拨打|致电|联系电话|咨询电话|hotline|call|dial|phone|tel\.?|telephone)[^\d\n]{0,8}?(?<!\d)(1\d{2,4})(?![\da-zA-Z元年]|[.,]\d)|'
                      r'(?<!\d)(1\d{2,4})(?!\d)\s*(?:热线|服务热线|hotline)', _I)


def _digits(text):
    digits = re.sub(r'\D', '', text)
    if digits.startswith('0086'):
        digits = digits[4:]
    elif digits.startswith('86') and len(digits) > 11:
        digits = digits[2:]
    return digits


def _phones(text):
    found = [(match, _digits(match.group(0))) for match in _PHONE.finditer(text)]
    for match in _HOTLINE.finditer(text):
        group = 1 if match.group(1) else 2
        found.append((_Span(match.group(group), match.span(group)), match.group(group)))
    return found


class _Span:
    """The hotline digits alone, shaped like a match, so `written` is the number and not the verb before it."""
    def __init__(self, text, span):
        self._text, self._span = text, span

    def group(self, _=0):
        return self._text

    def span(self):
        return self._span

    def start(self):
        return self._span[0]

    def end(self):
        return self._span[1]


def _phone_known(digits, phones):
    if digits in phones or digits in COMMON_PHONES:
        return True
    # The area code may be written in one place and left out in the other: 010-85007421 and 85007421.
    trimmed = digits.lstrip('0')
    return len(trimmed) >= 7 and any(known.lstrip('0').endswith(trimmed) or trimmed.endswith(known.lstrip('0'))
                                     for known in phones if len(known.lstrip('0')) >= 7)


# --- days of stay, of validity, of booking ahead -----------------------------------------------------------------
# Only the English unit uses ASCII case folding: Unicode İ, ı and ſ do not lower to keys in _UNITS.
_DAYS = re.compile(rf'(?<![\d.月几数{_CN}])(?<!前台\s)(?<!前台)(?<!营业)(?<!全天)({_NUM})\s*(?:个\s*)?(天|日(?!\d)|小时|晚)(?!\s*(?:行程|游|之内的行程))|'
                   r'(?<![\d.])(\d+)[\s-]*(?ai:(days?|hours?|nights?))\b')
_ORDINAL = re.compile(r'第\s*$|\bday\s*$', _I)
# Days are a fact only about staying, entering, transit, validity, or booking ahead. "3天行程" is the traveler's plan.
# "前 / 内 / before / within" alone are not cues: "出发前一天", "控制在两小时内", "2 hours before your flight" (#2864 B5).
_DAYS_CUE = re.compile(r'停留|逗留|免签|签证|入境|出境|过境|有效|居留|逾期|提前|预约|预订|退票|改签|可以待|最多|'
                       r'\b(?:stay|visa|visa-free|entry|transit|valid|validity|overstay|in advance|ahead|'
                       r'book(?:ing|ed)?|reserv\w*|refund|maximum|up to)\b', _I)
# "12月10日到14日": the second 日 is a date, not a number of days.
_DATE_BEFORE = re.compile(r'\d\s*日\s*(?:[到至~～—–-]|to)\s*$')
_DATE_AFTER = re.compile(r'\s*(?:[到至~～—–-]|to)\s*\d+\s*日')
_UNITS = {'天': 'day', '日': 'day', '晚': 'night', '小时': 'hour', 'day': 'day', 'days': 'day', 'hour': 'hour',
          'hours': 'hour', 'night': 'night', 'nights': 'night'}


def _day_values(text):
    found = []
    for match in _DAYS.finditer(text):
        if _ORDINAL.search(text[max(0, match.start() - 4):match.start()]):
            continue
        if match.group(2) == '日' and (_DATE_BEFORE.search(text[max(0, match.start() - 8):match.start()])
                                       or _DATE_AFTER.match(text, match.end())):
            continue
        number = _number(match.group(1) or match.group(3))
        unit = _UNITS[(match.group(2) or match.group(4)).lower()]
        if number is not None:
            found.append((match, (unit, number)))
    return found


def _days_known(value, days, numbers):  # numbers: whole JSON values ("booking_days": 7)
    unit, number = value
    if value in days or number in numbers:
        return True
    if unit == 'hour' and number % 24 == 0:
        return ('day', number / 24) in days
    if unit == 'day':
        return ('hour', number * 24) in days
    return False


# --- links --------------------------------------------------------------------------------------------------------
_URL = re.compile(r'\bhttps?://[^\s<>"\'，。；）)\]]+|(?<![\w.-])(?:www\.)?(?:[a-z0-9-]+\.)+(?:cn|com|org|net|gov|edu|hk|mo|tw|io|app)'
                  r'(?:/[^\s<>"\'，。；）)\]]*)?', _I)


def _url(written):
    text = re.sub(r'^https?://', '', written.strip().rstrip('.,;:!?').lower())
    host, _, path = text.partition('/')
    host = host.removeprefix('www.')
    path = re.split(r'[?#]', path, maxsplit=1)[0]  # the same page with another query is the same page
    return host, path.rstrip('/')


def _url_known(value, urls):
    host, path = value
    for known_host, known_path in urls:
        if known_host == host and (not path or known_path == path or known_path.startswith(path + '/')
                                   or path.startswith(known_path + '/') and not known_path == ''):
            return True
    return False


# --- train / flight numbers ---------------------------------------------------------------------------------------
_FLIGHT_CODE = re.compile(
    r'(?<![A-Za-z0-9])((?:CA|MU|CZ|HU|FM|MF|ZH|3U|SC|9C|GS|HO|KN|BK|GJ|DR|EU|JD|PN|TV|UQ|OQ|QW|JR|G5|8L|NS|GX|GT|KY|Y8)\d{3,4}[A-Z]?)(?![A-Za-z0-9])'
)
_RAIL_EXPLICIT = re.compile(r'(?<![A-Za-z0-9])([GDCZTKY]\d{1,4})\s*次')
_RAIL_TOKEN = re.compile(r'(?<![A-Za-z0-9])([GDCZTKY]\d{1,4})(?![A-Za-z0-9]|航站楼)')
_TRAIN_FLIGHT_CUE = re.compile(
    r'高铁|动车|列车|火车|车次|搭乘|乘坐|班次|航班|直飞|转机|起飞|降落|'
    r'\b(?:train|rail|high-speed|flight|fly|depart(?:s|ing)?)\b', _I
)
_BARE_TERMINAL_CODE = re.compile(r'^T[1-9]$')
_TERMINAL_AFTER = re.compile(r'^\s*(?:航站楼|terminal\b)', _I)
_TERMINAL_BEFORE = re.compile(
    r'(?:(?:航站楼|机场)(?:\s*[(\uff08])?|\b(?:airport|terminal)(?:\s+\d+)?(?:\s*[(\uff08])?)\s*$', _I
)
_TERMINAL_CLAUSE = re.compile(
    r'机场|航站楼|航班|地铁|\b(?:airport|terminal|flight|fly|shuttle|metro|gate)\b', _I
)
_NOT_TRAIN_CODES = frozenset(('G20', 'C919', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7'))


def _train_flights(text, *, require_cue=True):
    found = []
    taken = _Taken(text)
    for match in _FLIGHT_CODE.finditer(text):
        found.append((match, match.group(1).upper()))
        taken.add(match)
    for match in _RAIL_EXPLICIT.finditer(text):
        if match not in taken:
            code = match.group(1).upper()
            if code not in _NOT_TRAIN_CODES:
                found.append((_Span(code, match.span(1)), code))
                taken.add(match)
    for match in _RAIL_TOKEN.finditer(text):
        if match in taken:
            continue
        code = match.group(1).upper()
        if code in _NOT_TRAIN_CODES:
            continue
        if (_TERMINAL_AFTER.match(text, match.end())
                or _TERMINAL_BEFORE.search(text[max(0, match.start() - 32):match.start()])):
            continue
        clause = _clause(text, match)
        if _BARE_TERMINAL_CODE.match(code) and _TERMINAL_CLAUSE.search(clause):
            continue
        if not require_cue or _TRAIN_FLIGHT_CUE.search(clause):
            found.append((match, code))
            taken.add(match)
    return found


# --- proper names of places ---------------------------------------------------------------------------------------
_NAME_ZH = re.compile(r'[一-鿿]{1,12}?(?:博物馆|博物院|美术馆|纪念馆|科技馆|展览馆|公园|动物园|植物园|寺|庙|宫|塔|'
                      r'陵|景区|古镇|老街|步行街|广场|大厦|商场|酒店|饭店|宾馆|火车站|高铁站|地铁站|机场|医院|大学)')
_NAME_EN = re.compile(r"\b(?:[A-Z][a-z'’]+\s){1,4}(?:Museum|Temple|Park|Palace|Tower|Gate|Square|Station|Airport|"
                      r'Hotel|Hospital|University|Mall|Street|Zoo)\b')


_NAME_ZH_MORE = re.compile(r'[\u4e00-\u9fff]{0,4}?(?:博物院|博物馆|美术馆|纪念馆|公园|景区|广场|大厦|酒店|饭店|火车站|机场|医院)')
_NOT_IN_A_NAME = set('和与及或、去到在是的了从往跟')


def _names(text):
    found = []
    for match in _NAME_ZH.finditer(text):
        end = match.end()
        # 故宫 + 博物院: a short match is extended when a longer name goes on without a break word in between.
        more = _NAME_ZH_MORE.match(text, end)
        if more and not _NOT_IN_A_NAME.intersection(more.group(0)):
            end = more.end()
        found.append((_Span(text[match.start():end], (match.start(), end)), text[match.start():end]))
    found += [(match, match.group(0).strip()) for match in _NAME_EN.finditer(text)]
    return found


# --- evidence -----------------------------------------------------------------------------------------------------
def _flatten(text):
    """A JSON tool result becomes its values, one per line, with escapes decoded, and the values themselves; other
    text is kept as it is, with no values."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return text, []
    lines = []

    def walk(node, key=''):
        if isinstance(node, dict):
            for name, value in node.items():
                walk(value, str(name))
        elif isinstance(node, list):
            for value in node:
                walk(value, key)
        elif node is not None and not isinstance(node, bool):
            lines.append(f'{key}: {node}' if key else str(node))
            leaves.append((key, node))
    leaves = []
    walk(data)
    return '\n'.join(lines), leaves


# Keys by kind, matched on the words of the key ("ticket_price", "stayDays"), so "ticket_ordering", "ticket_count" or
# "day_temp" are not a price or a stay (#2864 review C1). Chinese keys are matched as they are.
_PRICE_WORDS = frozenset({'price', 'prices', 'cost', 'fee', 'fees', 'fare', 'ticket', 'tickets', 'admission'})
_DAY_WORDS = frozenset({'day', 'days', 'stay', 'advance', 'night', 'nights', 'hour', 'hours', 'validity', 'valid'})
_PERCENT_WORDS = frozenset({'rate', 'percent', 'percentage', 'discount', 'ratio'})
_NOT_OF_KIND = frozenset({'ordering', 'order', 'count', 'num', 'number', 'type', 'level', 'id', 'temp', 'temperature',
                          'date', 'week', 'weather', 'wind', 'distance', 'duration'})
_NOT_ENTRY = frozenset({'taxi', 'parking', 'transit', 'toll'})  # a 0 there is not free entry
_KEY_KIND = (('money', _PRICE_WORDS, re.compile(r'门票|票价|价格|费用')),
             ('days', _DAY_WORDS, re.compile(r'天数|停留|提前|有效期|小时')),
             ('percent', _PERCENT_WORDS, re.compile(r'折扣|比例|优惠|百分')))


def _key_words(key):
    return {word.lower() for word in re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])', key)}


def _key_kind(key):
    words = _key_words(key)
    if words & _NOT_OF_KIND:
        return None
    for kind, english, chinese in _KEY_KIND:
        if words & english or chinese.search(key):
            return kind
    return None


def _leaf_number(leaf):
    """A JSON value that is a number as a whole: 60, "60", "1,200". Not a time, date, phone or coordinate pair."""
    if isinstance(leaf, (int, float)):
        return leaf
    text = str(leaf).strip().replace(',', '')
    return float(text) if re.fullmatch(r'-?\d+(?:\.\d+)?', text) else None


def index(texts):
    """The comparable values in `texts`: tool results (JSON or plain), fact card texts, the traveler's own words."""
    parts, leaves = [], []
    for text in texts:
        if text:
            flat, found = _flatten(str(text)[:MAX_EVIDENCE_CHARS])
            parts.append(flat)
            leaves += found
    flat = '\n'.join(parts)
    times = set()
    for _, value, loose in _times(flat):
        times.add(value)
        if loose:  # "3点" in the evidence holds 15:00 too
            times.add((value + 720) % 1440)
    numbers = {'money': set(), 'days': set(), 'percent': set()}
    free = set()
    for key, leaf in leaves:
        kind = _key_kind(key)
        if kind is None:
            continue
        number = _leaf_number(leaf)
        if number:
            numbers[kind].add(number)
        # Free only from a price field: a 0 elsewhere ("count": 0, "status": 0) says nothing about entry.
        elif kind == 'money' and not _key_words(key) & _NOT_ENTRY and (number == 0 or isinstance(leaf, str) and _FREE_VALUE.fullmatch(leaf.strip())):
            free.add(0.0)
    return Index(times=frozenset(times),
                 amounts=frozenset(value for _, value in _amounts(flat)) | free,
                 prices=frozenset(numbers['money']), day_numbers=frozenset(numbers['days']),
                 percent_numbers=frozenset(numbers['percent']),
                 percents=frozenset(value for _, value in _percents(flat)),
                 phones=frozenset(digits for _, digits in _phones(flat)) | frozenset(
                     _digits(match.group(0)) for match in re.finditer(r'\+?\d[\d \t()-]{5,}\d', flat)),
                 days=frozenset(value for _, value in _day_values(flat)),
                 urls=frozenset(_url(match.group(0)) for match in _URL.finditer(flat)),
                 train_flights=frozenset(code for _, code in _train_flights(flat, require_cue=False)),
                 names=frozenset(name.lower() for _, name in _names(flat)),
                 text=' '.join(flat.lower().split()))


_CLAUSE_MARKS = '，,；;。！？!?\n'  # not 、: "现金（10元、20元）" is one clause


def _clause(text, match):
    """The clause around a match: a cue counts only when it is in the same clause as the value."""
    start = max(text.rfind(mark, 0, match.start()) for mark in _CLAUSE_MARKS)
    ends = [position for position in (text.find(mark, match.end()) for mark in _CLAUSE_MARKS) if position != -1]
    return text[start + 1:min(ends) if ends else len(text)]


def _blank_questions(text):
    """Each clause that ends in a question mark, blanked out: the rest of the sentence still states what it states."""
    breaks = [match.end() for match in _ASK_BREAK.finditer(text)]
    chars = list(text)
    for mark in _QUESTION.finditer(text):
        before = bisect.bisect_right(breaks, mark.start()) - 1
        start = breaks[before] if before >= 0 else 0
        chars[start:mark.end()] = ' ' * (mark.end() - start)
    return ''.join(chars)


def extract(text):
    """Value for each changeable fact in `text`, in the order found per kind. Times and days are kept only in a clause
    that makes them a fact (opening, closing, last entry; stay, visa, booking ahead), not when they are advice."""
    text = _blank_questions(_QUOTED.sub(lambda match: ' ' * len(match.group(0)), text[:MAX_ANSWER_CHARS]))
    values = []
    clauses = {}

    def has(pattern, match):  # one search per clause and pattern, however many values the clause holds
        clause = _clause(text, match)
        key = (pattern, clause)
        if key not in clauses:
            clauses[key] = bool(pattern.search(clause))
        return clauses[key]

    budget = bool(_BUDGET.search(text))  # a budget anywhere in the sentence: "粗算：住宿300–600元、吃100–200元"

    def estimate(match):  # of money: an estimate word, or a daily allowance that is not a ticket price
        return has(_ESTIMATE, match) or has(_DAILY_MONEY, match) and not has(_TICKET, match)
    for match, minutes, loose in _times(text):
        if has(_TIME_CUE, match) and not has(_ESTIMATE, match) and not has(_VERIFY, match) and not has(_CONDITION, match):
            values.append(Value('time', minutes, match.group(0).strip().rstrip('.'), loose))
    seen = set()
    amounts = _amounts(text)
    # A list of prices where any one is an estimate is a breakdown: "约150到200元，吃80到100元，交通20元左右". A ticket
    # price in its own clause is still stated: "门票80元，部分时段60元" (#2864 review, note 1).
    breakdown = len({match.span() for match, _ in amounts}) >= 2 and any(estimate(match) for match, _ in amounts)
    for kind, found in (('money', amounts), ('percent', _percents(text))):
        for match, amount in found:
            if (budget or breakdown and not has(_TICKET, match) or estimate(match) or has(_VERIFY, match)
                    or has(_CONDITION, match)):
                continue
            if (kind, match.span(), amount) not in seen:
                seen.add((kind, match.span(), amount))
                values.append(Value(kind, amount, match.group(0).strip()))
    taken = _Taken(text)
    for match, digits in _phones(text):
        if match in taken:
            continue
        taken.add(match)
        values.append(Value('phone', digits, match.group(0).strip()))
    for match, days in _day_values(text):
        if (has(_DAYS_CUE, match) and not has(_VERIFY, match) and not has(_ESTIMATE, match)
                and not has(_CONDITION, match)):
            values.append(Value('days', days, match.group(0).strip()))
    for match in _URL.finditer(text):
        # A bare brand name (Booking.com, baidu.com) is not a link Lio gives; a scheme, www or a path makes it one.
        if not re.match(r'(?:https?://|www\.)', match.group(0), _I) and '/' not in match.group(0):
            continue
        values.append(Value('url', _url(match.group(0)), match.group(0).strip().rstrip('.,;:!?')))
    for match, code in _train_flights(text, require_cue=True):
        values.append(Value('train_flight', code, match.group(0).strip()))
    for match, name in _names(text):
        values.append(Value('name', name.lower(), name))
    return tuple(values)


def known(value, evidence):
    """Whether `value` (from `extract`) is held by `evidence` (an Index)."""
    if value.kind == 'time':
        if value.value in evidence.times:
            return True
        # "3点" with no part of the day can be 03:00 or 15:00; "晚上8点半", "8:30 pm" or "20:30" cannot (#2864 B5).
        return value.loose and (value.value + 720) % 1440 in evidence.times
    if value.kind == 'money':
        # Free: a price field of 0 in the lookup ("price": 0) or one that says so ("cost": "免费"), held in amounts.
        return value.value in evidence.amounts or bool(value.value) and value.value in evidence.prices
    if value.kind == 'percent':
        return value.value in evidence.percents or value.value in evidence.percent_numbers
    if value.kind == 'phone':
        return _phone_known(value.value, evidence.phones)
    if value.kind == 'days':
        return _days_known(value.value, evidence.days, evidence.day_numbers)
    if value.kind == 'url':
        return _url_known(value.value, evidence.urls)
    if value.kind == 'train_flight':
        return value.value in evidence.train_flights
    if value.kind == 'name':
        # A Chinese name has no spaces around it, so the match may start a few characters early ("推荐去天坛公园"):
        # any tail of three or more characters that the evidence holds is enough.
        name = value.value
        return any(name[start:] in evidence.names or name[start:] in evidence.text
                   for start in range(max(1, len(name) - 2)))
    raise ValueError(value.kind)


# ? and ! end a sentence before a space or the end of the line, like the period: "buy?id=3" stays in its link (B3).
_SENTENCE = re.compile(r'[^。！？\n]+?(?:[。！？]+|(?<![.!?])[.!?]+(?=\s|$)|$)|[^\n]+', re.M)


def sentences(text):
    """The sentences of `text`, each exactly as written (the same split as the checks of #2656)."""
    return [part.strip() for line in text.splitlines() for part in (m.group(0) for m in _SENTENCE.finditer(line))
            if part.strip()]


def unsupported(answer, evidence, *, kinds=VOLATILE):
    """Miss for each value of `answer` of the given kinds that `evidence` (an Index) does not hold, in answer order."""
    misses = []
    for sentence in sentences(answer[:MAX_ANSWER_CHARS]):
        for value in extract(sentence):
            miss = Miss(sentence, value.kind, value.written)
            if value.kind in kinds and not known(value, evidence) and miss not in misses:  # a range is one miss
                misses.append(miss)
    return tuple(misses)
