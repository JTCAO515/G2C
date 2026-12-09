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
import json
import re
from dataclasses import dataclass

KINDS = ('time', 'money', 'phone', 'days', 'url', 'name')
# What `unsupported` reports unless asked otherwise. Names are indexed and extracted, but a famous place named without
# a lookup is common and usually right, so they are only reported when a caller asks for them.
VOLATILE = ('time', 'money', 'phone', 'days', 'url')
# Numbers that do not change: the emergency lines, the immigration hotline, the city service line.
COMMON_PHONES = frozenset({'110', '119', '120', '122', '12367', '12345'})

_I = re.I


@dataclass(frozen=True)
class Value:
    kind: str  # one of KINDS
    value: object  # comparable: minutes of the day, an amount, digits, ('day'|'hour', n), a host and path, a name
    written: str  # as it stands in the text


@dataclass(frozen=True)
class Miss:
    sentence: str  # the answer's sentence, exactly as written
    kind: str
    written: str


@dataclass(frozen=True)
class Index:
    times: frozenset = frozenset()
    amounts: frozenset = frozenset()
    numbers: frozenset = frozenset()  # every bare number in the evidence: a price in JSON is often just a number
    phones: frozenset = frozenset()
    days: frozenset = frozenset()
    urls: frozenset = frozenset()  # (host, path)
    names: frozenset = frozenset()
    text: str = ''  # the evidence flattened and lower-cased, for names and the free-of-charge wording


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
        return float(text)
    value = _cn_number(text)
    return None if value is None else float(value)


# --- times --------------------------------------------------------------------------------------------------------
_PART_OF_DAY = r'(上午|早上|早晨|清晨|凌晨|中午|下午|傍晚|晚上|夜里|夜间)?\s*'
_TIME_ZH = re.compile(_PART_OF_DAY + rf'({_NUM})\s*[点時时]\s*(?:(半)|({_NUM})\s*分?|整)?(?![\d{_CN}]*\s*(?:天|日|号|小时|个|次|元|块|分钟))')
_TIME_COLON = re.compile(_PART_OF_DAY + r'(?<![\d.:：])([01]?\d|2[0-4])\s*[:：]\s*([0-5]\d)(?![\d:])(?:\s*([ap])\.?\s*m\b\.?)?', _I)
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


def _times(text):
    found = []
    taken = []
    for match in _TIME_COLON.finditer(text):
        found.append((match, _minutes(int(match.group(2)), int(match.group(3)), match.group(4), match.group(1))))
        taken.append(match.span())
    for match in _TIME_AMPM.finditer(text):
        if not any(start <= match.start() < end for start, end in taken):
            found.append((match, _minutes(int(match.group(1)), 0, match.group(2))))
            taken.append(match.span())
    for match in _TIME_ZH.finditer(text):
        if any(start <= match.start() < end for start, end in taken):
            continue
        if not match.group(2)[0].isdigit() and not (match.group(1) or match.group(3) or match.group(4)
                                                    or match.group(0).endswith('整')):
            continue
        hour = _number(match.group(2))
        minute = 30 if match.group(3) else (_number(match.group(4)) if match.group(4) else 0)
        if hour is not None and minute is not None and hour == int(hour):
            found.append((match, _minutes(int(hour), int(minute), part=match.group(1))))
    return [(match, value) for match, value in found if value is not None]


# A time is a fact only in a clause about when something is open, starts, runs or stops. "建议9点出发" is advice.
# A range on its own ("14:00–15:30 看展") is a plan, not opening hours: the clause must say open, close or last entry.
_TIME_CUE = re.compile(r'开放|开门|开馆|营业|关门|闭馆|闭园|停止入场|停止售票|停止检票|最晚入场|最后入场|入场时间|截止入场|'
                       r'首班|末班|最后一班|运营时间|'
                       r'\b(?:open|opens|opening hours|close(?!\s+to\b)|closes|closing|closed|hours are|last (?:entry|admission|train|bus|'
                       r'metro|subway)|first (?:train|bus|metro|subway))\b', _I)
# Advice and estimates are not facts to look up: a budget, cash to carry, "about", "most museums".
_ESTIMATE = re.compile(r'预算|备用|备着|带上|身上带|带\s*\d|零钱|小钞|现金|能吃好|就够|备好|留出|一天留|每天留|粗算|估计|大约|大概|大致|(?<!预)约|人均|左右|上下|前后|以内|多数|不少|很多|部分|一般|通常|经常|常常|'
                       r'\b(?:budget|carry|keep|in cash|cash float|about|around|rough(?:ly)?|approximately|typical(?:ly)?|usually|many|most|some|say|'
                       r'up to you|allow)\b', _I)
# Telling the traveler to check is not a claim: "看开放时间是否覆盖 14:00–17:00", "ask whether entry is free today".
_VERIFY = re.compile(r'是否|覆盖|确认|核实|问清|查一下|\b(?:whether|check|confirm)\b', _I)
# A question to the traveler ("under 1,500 or above 3,000 yuan?") asks, it does not state.
_ASKS = re.compile(r'[?？]\s*$')
# What the traveler is told to say or show ("ask: “这笔订单680元可以免费取消吗？”") is not Lio's claim.
_QUOTED = re.compile(r'“[^”]*(?:”|$)|「[^」]*(?:」|$)|"[^"]*(?:"|$)')

# --- money --------------------------------------------------------------------------------------------------------
_RANGE = r'(?:\s*(?:[-–—~～至到]|to)\s*' + rf'({_NUM}))?'
_MONEY_BEFORE = re.compile(r'(?:¥|￥|\bRMB|\bCNY|人民币)\s*' + rf'(\d+(?:,\d{{3}})*(?:\.\d+)?)' + _RANGE +
                           r'(?!\s*(?:notes?|bills?|纸币|钞|面额))', _I)
_MONEY_AFTER = re.compile(rf'(?<![\d.,几数上好多])({_NUM})' + _RANGE + r'\s*(?:元|块钱|块(?!儿)|圆|\byuan\b|\bRMB\b|\bCNY\b)', _I)
# Free admission only: 免费 Wi-Fi, 免费取消 and a free riverside walk are not a price to look up.
_FREE = re.compile(r'门票免费|免费(?:参观|入场|入园|进入|开放|游览)|免门票|免票|不收门票|'
                   r'(?<![-‐])\bfree (?:admission|entry)\b|\b(?:admission|entry) is free\b|\bno (?:admission|entrance) fee\b', _I)


def _amounts(text):
    found = []
    taken = []
    for pattern in (_MONEY_BEFORE, _MONEY_AFTER):
        for match in pattern.finditer(text):
            if any(start <= match.start() < end for start, end in taken):
                continue
            taken.append(match.span())
            for group in (match.group(1), match.group(2)):
                value = _number(group)
                if value is not None:
                    found.append((match, value))
    for match in _FREE.finditer(text):
        found.append((match, 0.0))
    return found


# --- phones -------------------------------------------------------------------------------------------------------
_PHONE = re.compile(r'(?<![\w.])(?:\+?86[\s-]?)?(?:\(?0\d{2,3}\)?[\s-]?\d{3,4}[\s-]?\d{4}|1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}|'
                    r'[48]00[\s-]?\d{3}[\s-]?\d{4}|\d{3}-\d{3,4}-\d{4})(?!\w|\.\d)')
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
_DAYS = re.compile(rf'(?<![\d.月几数])(?<!前台\s)(?<!前台)(?<!营业)(?<!全天)({_NUM})\s*(?:个)?\s*(天|日(?!\d)|小时|晚)(?!\s*(?:行程|游|之内的行程))|'
                   r'(?<![\d.])(\d+)[\s-]*(days?|hours?|nights?)\b', _I)
_ORDINAL = re.compile(r'第\s*$|\bday\s*$', _I)
# Days are a fact only about staying, entering, transit, validity, or booking ahead. "3天行程" is the traveler's plan.
_DAYS_CUE = re.compile(r'停留|逗留|免签|签证|入境|出境|过境|有效|居留|逾期|提前|以内|之内|内|前|预约|预订|退票|改签|可以待|最多|'
                       r'\b(?:stay|visa|visa-free|entry|transit|valid|validity|overstay|in advance|ahead|before|within|'
                       r'book(?:ing|ed)?|reserv\w*|refund|maximum|up to)\b', _I)
_UNITS = {'天': 'day', '日': 'day', '晚': 'night', '小时': 'hour', 'day': 'day', 'days': 'day', 'hour': 'hour',
          'hours': 'hour', 'night': 'night', 'nights': 'night'}


def _day_values(text):
    found = []
    for match in _DAYS.finditer(text):
        if _ORDINAL.search(text[max(0, match.start() - 4):match.start()]):
            continue
        number = _number(match.group(1) or match.group(3))
        unit = _UNITS[(match.group(2) or match.group(4)).lower()]
        if number is not None:
            found.append((match, (unit, number)))
    return found


def _days_known(value, days, numbers):
    unit, number = value
    if value in days or number in numbers:
        return True
    if unit == 'hour' and number % 24 == 0:
        return ('day', number / 24) in days
    if unit == 'day':
        return ('hour', number * 24) in days
    return False


# --- links --------------------------------------------------------------------------------------------------------
_URL = re.compile(r'\bhttps?://[^\s<>"\'，。；）)\]]+|\b(?:www\.)?(?:[a-z0-9-]+\.)+(?:cn|com|org|net|gov|edu|hk|mo|tw|io|app)'
                  r'(?:/[^\s<>"\'，。；）)\]]*)?', _I)


def _url(written):
    text = re.sub(r'^https?://', '', written.strip().rstrip('.,;:!?').lower())
    host, _, path = text.partition('/')
    host = host.removeprefix('www.')
    return host, path.rstrip('/')


def _url_known(value, urls):
    host, path = value
    for known_host, known_path in urls:
        if known_host == host and (not path or known_path == path or known_path.startswith(path + '/')
                                   or path.startswith(known_path + '/') and not known_path == ''):
            return True
    return False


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
    """A JSON tool result becomes its values, one per line, with escapes decoded; other text is kept as it is."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return text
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
    walk(data)
    return '\n'.join(lines)


_BARE = re.compile(r'(?<![\d.])\d+(?:\.\d+)?')


def index(texts):
    """The comparable values in `texts`: tool results (JSON or plain), fact card texts, the traveler's own words."""
    flat = '\n'.join(_flatten(text) for text in texts if text)
    return Index(times=frozenset(value for _, value in _times(flat)),
                 amounts=frozenset(value for _, value in _amounts(flat)),
                 numbers=frozenset(float(number) for number in _BARE.findall(flat.replace(',', ''))),
                 phones=frozenset(digits for _, digits in _phones(flat)) | frozenset(
                     _digits(match.group(0)) for match in re.finditer(r'\+?\d[\d\s()-]{5,}\d', flat)),
                 days=frozenset(value for _, value in _day_values(flat)),
                 urls=frozenset(_url(match.group(0)) for match in _URL.finditer(flat)),
                 names=frozenset(name.lower() for _, name in _names(flat)),
                 text=' '.join(flat.lower().split()))


_CLAUSE_MARKS = '，,、；;。！？!?\n'


def _clause(text, match):
    """The clause around a match: a cue counts only when it is in the same clause as the value."""
    start = max(text.rfind(mark, 0, match.start()) for mark in _CLAUSE_MARKS)
    ends = [position for position in (text.find(mark, match.end()) for mark in _CLAUSE_MARKS) if position != -1]
    return text[start + 1:min(ends) if ends else len(text)]


def extract(text):
    """Value for each changeable fact in `text`, in the order found per kind. Times and days are kept only in a clause
    that makes them a fact (opening, closing, last entry; stay, visa, booking ahead), not when they are advice."""
    text = _QUOTED.sub(lambda match: ' ' * len(match.group(0)), text)
    values = []
    if _ASKS.search(text) and len(sentences(text)) <= 1:
        return ()
    hedged = bool(_ESTIMATE.search(text))  # an estimate anywhere in the sentence: "粗算：住宿300–600元、吃100–200元"
    for match, minutes in _times(text):
        clause = _clause(text, match)
        if _TIME_CUE.search(clause) and not _ESTIMATE.search(clause) and not _VERIFY.search(clause):
            values.append(Value('time', minutes, match.group(0).strip().rstrip('.')))
    seen = set()
    for match, amount in _amounts(text):
        if hedged or _VERIFY.search(_clause(text, match)):
            continue
        if (match.span(), amount) not in seen:
            seen.add((match.span(), amount))
            values.append(Value('money', amount, match.group(0).strip()))
    taken = []
    for match, digits in _phones(text):
        if any(start <= match.start() < end for start, end in taken):
            continue
        taken.append(match.span())
        values.append(Value('phone', digits, match.group(0).strip()))
    for match, days in _day_values(text):
        clause = _clause(text, match)
        if _DAYS_CUE.search(clause) and not _VERIFY.search(clause) and not _ESTIMATE.search(clause):
            values.append(Value('days', days, match.group(0).strip()))
    for match in _URL.finditer(text):
        # A bare brand name (Booking.com, baidu.com) is not a link Lio gives; a scheme, www or a path makes it one.
        if not re.match(r'(?:https?://|www\.)', match.group(0), _I) and '/' not in match.group(0):
            continue
        values.append(Value('url', _url(match.group(0)), match.group(0).strip().rstrip('.,;:!?')))
    for match, name in _names(text):
        values.append(Value('name', name.lower(), name))
    return tuple(values)


def known(value, evidence):
    """Whether `value` (from `extract`) is held by `evidence` (an Index)."""
    if value.kind == 'time':
        if value.value in evidence.times:
            return True
        # "3点" with no part of the day can be 03:00 or 15:00; either way round, accept the other half of the day.
        return any(other in evidence.times for other in (value.value + 720, value.value - 720) if 0 <= other < 1440)
    if value.kind == 'money':
        if value.value == 0.0:
            return 0.0 in evidence.amounts
        return value.value in evidence.amounts or value.value in evidence.numbers
    if value.kind == 'phone':
        return _phone_known(value.value, evidence.phones)
    if value.kind == 'days':
        return _days_known(value.value, evidence.days, evidence.numbers)
    if value.kind == 'url':
        return _url_known(value.value, evidence.urls)
    if value.kind == 'name':
        # A Chinese name has no spaces around it, so the match may start a few characters early ("推荐去天坛公园"):
        # any tail of three or more characters that the evidence holds is enough.
        name = value.value
        return any(name[start:] in evidence.names or name[start:] in evidence.text
                   for start in range(max(1, len(name) - 2)))
    raise ValueError(value.kind)


_SENTENCE = re.compile(r'[^。！？!?\n]+?(?:[。！？!?]+|\.(?=\s|$)|$)|[^\n]+', re.M)


def sentences(text):
    """The sentences of `text`, each exactly as written (the same split as the checks of #2656)."""
    return [part.strip() for line in text.splitlines() for part in (m.group(0) for m in _SENTENCE.finditer(line))
            if part.strip()]


def unsupported(answer, evidence, *, kinds=VOLATILE):
    """Miss for each value of `answer` of the given kinds that `evidence` (an Index) does not hold, in answer order."""
    misses = []
    for sentence in sentences(answer):
        for value in extract(sentence):
            miss = Miss(sentence, value.kind, value.written)
            if value.kind in kinds and not known(value, evidence) and miss not in misses:  # a range is one miss
                misses.append(miss)
    return tuple(misses)
