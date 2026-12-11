"""A-7 (#2851): the words of a reminder card, from a REMINDER-TRIGGER.1 record and nothing else.

Code decides whether and when a reminder fires (`reminders.triggers`); this module only words a record that already
exists. Two writers, one check:

* `template(record, language, *, name, now)` is the fixed wording, Chinese or English, for every kind the server
  computes (`booking_release`, `closed_day`, `last_service` with its `unverified` variant, `weather_alert`). It is also
  the fallback whenever another writer's text fails the check.
* A model may word the same record (step 2 of #2851, behind the new chain #2687); its text goes through `check` first.

`check(text, record, language, *, name, known_names)` gives the reasons a text is refused, empty when it passes:

* `number`: a number the record does not hold. The text is NFKC-folded first, so full-width digits count. Dates and
  times must appear whole, as a short form of a value of the record (`12月14日`, `14 Dec`, `20:00`); a bare number only
  as a whole fact value in the template's own phrasing (`提前 7 天` / `7 days ahead` for `window_days`, `不到 20 分钟` /
  `under 20 min` for `buffer_minutes`); digits inside the item name, the sources' titles and the official wording are
  left alone. Chinese numerals with a unit (`九点`, `二十分钟`), English number words (`eleven`, `noon`), a weekday
  other than the record's, and, for an unverified last service, any clock time next to "last service", "停运" and the
  like are refused too;
* `place`: a known place or city name (`known_names`, given by the caller) that the record does not hold;
* `done_for_you`: words saying something was booked, changed, cancelled, set or notified for the traveler, or that
  it will be (您 read as 你, curly apostrophes as straight): nothing is ever done for them (plan principle 2). Some words
  are refused wherever they stand (`提醒你`, `搞定`, `到手`, `booked`, `remind you`), so a correct sentence using them
  falls back to the template;
* `action`: a button for an action the record does not propose, the same action twice, or any label but the App's
  own (what a button does must be what it says);
* `link`: a web address, full-width dots, `。`, `点` and `dot` included (the card has its own official-page button);
* `language`: a Chinese title or body without Chinese, or English text with Chinese outside the place name and the official
  wording it quotes;
* `length` / `shape`: an empty or over-long title or body, a title over one line.

`render(...)` returns the model's text when it passes and the template otherwise, with who wrote it (`by`).

Pure: no database, HTTP, model, clock or environment. Times are Beijing time, as in the record.
"""
from dataclasses import dataclass
from datetime import date, datetime
import re
import unicodedata

LANGUAGES = ('zh', 'en')
TEMPLATE, MODEL = 'template', 'model'
ACTION_LABELS = {  # the App's own button words (LioReminderBoard)
    'open_official': ('打开官方页面', 'Official page'),
    'set_reminder': ('提醒我', 'Remind me'),
    'review_change': ('问 Lio 怎么调整', 'Ask Lio how to adjust'),
    'dismiss': ('知道了', 'Got it'),
    'mute_kind': ('这类不再提醒', 'Not this kind again'),
}
WORDED = ('booking_release', 'closed_day', 'last_service', 'weather_alert')
LIMITS = {'zh': (30, 140, 12), 'en': (80, 320, 32)}  # title, body, button label (characters)
COLOURS = {'yellow': ('黄色', 'Yellow'), 'amber': ('琥珀色', 'Amber'), 'orange': ('橙色', 'Orange'),
           'red': ('红色', 'Red'), 'purple': ('紫色', 'Purple'), 'black': ('黑色', 'Black')}
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
WEEKDAYS = (('周一', 'Monday'), ('周二', 'Tuesday'), ('周三', 'Wednesday'), ('周四', 'Thursday'), ('周五', 'Friday'),
            ('周六', 'Saturday'), ('周日', 'Sunday'))
AS_OF = ('按你上次打开 App 时的行程', 'As of your trip when you last opened the app')
# Words that say something was done for the traveler. Matched case-insensitively, English as whole words.
_ZH_VERBS = ('预约|预订|订|买|购|抢|改|调整|调|更改|挪|换|移|取消|通知|联系|提交|安排|设置|设好|设定|设了|加|'
             '定好|办好|办理|下单|拿下|搞定')
# For someone: 你 / 你们 / 大家 / 你全家, with "and your family and friends" kept short.
_YOU = r'(?:为|帮|给|替)(?:你们?|大家)?(?:全家|家人|一家)?(?:和[^。，,.!！?？；;\n]{1,8})?'
_YOU_VERBS = _ZH_VERBS + '|开启|打开|创建|开通|把'
DONE_ZH = (r'已经?(?:成功|帮忙|顺利)?(?:' + _YOU + ')?(?:' + _ZH_VERBS + ')',
           _YOU + '(?:' + _YOU_VERBS + ')',
           _YOU + r'[^。，,.!！?？；;\n]{0,8}?(?:' + _YOU_VERBS + ')(?:好|了|完|上|下)',
           r'(?:约|订|抢|买|下单|购票|订票|预约|预订)(?:已经?)?(?:成功|到了|完成)',
           r'(?:门票|票|预约|预订|提醒|通知)[^。，,.!！?？；;\n]{0,2}?(?:已经?)?(?:完成|到手|生效|设置好|设好|开好|拿到)',
           r'(?:开启|打开|创建|开通|设置|设好|设定|定)了?(?:提醒|通知|闹钟)',
           r'提醒你|通知你|告诉你|搞定|到手|拿下|下单',  # anywhere: a promise or a done deal
           r'我们?(?:已|已经|这就|马上|会|来|到时|届时)', r'安排好了|处理好了|改好了|订好了|约好了')
_DONE_ZH = re.compile('|'.join(DONE_ZH))
_EN_DONE = ('booked|reserved|confirmed|rescheduled|changed|updated|moved|cancell?ed|notified|contacted|arranged|'
            'scheduled|submitted|bought|purchased|set|sorted|added|switched|secured|created|turned on|enabled|got')
DONE_EN = (r"(?:i|we|ive|weve|lio)(?:'ve|'ll|'d| have| has| will| had)?\s+(?:already\s+|just\s+|now\s+)?(?:" +
           _EN_DONE + r"|book|reserve|change|move|cancel|notify|arrange|set|add|switch|remind|let)",
           # anywhere: a done deal or a promise
           r"booked|reserved|secured|purchased|bought|remind you|let you know|notify you|got your tickets?",
           r"you'?re (?:all )?(?:booked|reserved|set|confirmed|in)",
           r"(?:reminders?|alarms?|alerts?|notifications?) (?:is |are |has been |have been )?(?:created|set|added|"
           r"scheduled|on|enabled)",
           r"(?:has|have|had|was|were) (?:now |already )?been (?:" + _EN_DONE + ")",
           r"(?:is|are|was|were)\s+(?:now\s+|all\s+|already\s+)?(?:" + _EN_DONE + ")",
           r"(?:" + _EN_DONE + r") (?:it |them |this )?for you", r"done for you", r"booking confirmed",
           r"all set", r"(?:gone|went) ahead and", r"taken care of",
           r"(?:tickets?|booking|seats?|reservation) (?:is |are )?(?:secured|confirmed|booked|reserved)")
_DONE_EN = re.compile(r'\b(?:' + '|'.join(DONE_EN) + r')\b', re.IGNORECASE)
_DIGITS = re.compile(r'[0-9]+')
_CJK = re.compile(r'[㐀-鿿豈-﫿]')
_LINK = re.compile(r'(?:https?://|www\s*[.。点]|(?<![a-z0-9-])[a-z0-9-]+\s*(?:\.|。|点|dot|\(dot\))\s*'
                   r'(?:com|cn|org|net|gov|edu|io|info|top|xyz|hk)(?![a-z0-9]))', re.IGNORECASE)
_SPARE = ('北京时间', 'Beijing time')  # the time zone, not a place
_ZH_NUMERALS = re.compile(r'[〇零二三四五六七八九十百千万两]|一(?=[点时分刻月日号级元块岁米度周]|小时|分钟|公里)|'
                          r'(?:周|星期|礼拜)[一二三四五六日天]')
_EN_NUMBERS = re.compile(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
                         r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|hundred|"
                         r"noon|midday|midnight|o'clock|half past|quarter (?:past|to)|monday|tuesday|wednesday|"
                         r"thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b",
                         re.IGNORECASE)
_LAST_WORDS = r"(?:末班|最后一班|停运|收车|停止运营|last (?:train|service|bus|subway|metro|run)|stops? running)"
_LAST_CLOCK = re.compile(_LAST_WORDS + r"[^。.，,；;!！?？\n]{0,15}?[0-9]{1,2}\s*[:：点]|"
                         r"[0-9]{1,2}\s*[:：点][0-9]{0,2}\s*(?:后|以后|之后|过后|左右|前后)?\s*(?:就|便|即)?\s*"
                         r"(?:会\s*)?" + _LAST_WORDS, re.IGNORECASE)
# A whole number of the record may stand only in the template's own phrasing: (before, after) around it. "提前 7 天"
# passes; "7 点", "7 天后" and "还有 20 分钟末班" do not.
_NUMBER_CONTEXT = {
    'window_days': ((r'提前\s*', r'\s*天(?!后|以后|之后|内)'),
                    (r'(?:^|(?<=[\s(]))', r'\s*days?\s+(?:ahead|in advance)\b')),
    'buffer_minutes': ((r'(?:不到|少于|不足|留不出)\s*', r'\s*分钟'),
                       (r'(?:under|less than|fewer than|without)\s+', r'\s*min(?:ute)?s?\b')),
}
NAME_MAX = {'zh': 14, 'en': 40}  # a longer item name is not put on a card (an item's text may run to 500)
FIXED_LABELS = tuple(ACTION_LABELS)  # every button keeps the App's own words
EVENTS_EN = {'typhoon': 'typhoon', 'rainstorm': 'rainstorm', 'snowstorm': 'snowstorm', 'cold_wave': 'cold wave',
             'gale': 'gale', 'sandstorm': 'sandstorm', 'high_temperature': 'high heat', 'lightning': 'lightning',
             'hail': 'hail', 'fog': 'fog', 'sand_dust': 'blowing sand'}  # the App's words (LioWeatherWarning)


@dataclass(frozen=True)
class Text:
    title: str
    body: str
    actions: tuple  # ((action, label), ...)

    def record(self, language, by):
        return {'language': language, 'title': self.title, 'body': self.body,
                'actions': [{'action': a, 'label': label} for a, label in self.actions], 'by': by}


# ----------------------------------------------------------------------------------------------------------------
# Template.

def _pick(language, pair):
    return pair[0] if language == 'zh' else pair[1]


def _day(text, language):
    day = date.fromisoformat(text)
    return f'{day.month}月{day.day}日' if language == 'zh' else f'{day.day} {MONTHS[day.month - 1]}'


def _clock(text):
    """'2026-12-07T20:00:00+08:00' or '20:00' -> '20:00'."""
    return text[11:16] if 'T' in text else text[:5]


def _minutes(text):
    return int(text[:2]) * 60 + int(text[3:5])


def _leaves_next_day(record):
    """A last_service leg leaving after midnight: its departure (`expires_at`) is on the date after the trip day."""
    expires = record.get('expires_at')
    return (record['kind'] == 'last_service' and type(expires) is str and _DATE.match(expires) is not None
            and expires[:10] != record['facts'].get('day'))


def _past_last_service(record):
    """The leg leaves at or after the last service itself (A-3's own rule: a last service before
    `plan_check.RULES.next_day_before` is after midnight)."""
    from .plan_check import RULES
    facts = record['facts']
    last, leaves = facts.get('last_departure'), facts.get('planned_departure')
    if type(last) is not str or type(leaves) is not str or not _CLOCK.fullmatch(last) or not _CLOCK.fullmatch(leaves):
        return False
    last_at = _minutes(last) + (1440 if _minutes(last) < _minutes(RULES.next_day_before) else 0)
    return _minutes(leaves) + (1440 if _leaves_next_day(record) else 0) >= last_at


def _actions(record, language):
    return tuple((a, _pick(language, ACTION_LABELS[a])) for a in record['proposal'] if a in ACTION_LABELS)


def card_name(name, language):
    """The item's name as a card may hold it: its first line, or None when empty or longer than `NAME_MAX`."""
    first = (name or '').strip().split('\n', 1)[0].strip()
    return first if first and len(first) <= NAME_MAX[language] else None


def template(record, language, *, name=None, now=None):
    """The fixed wording of one record; None for a kind the server does not word (computed on the phone)."""
    if language not in LANGUAGES:
        raise ValueError('language must be zh or en')
    name = card_name(name, language)
    kind, facts, zh = record['kind'], record['facts'], language == 'zh'
    if kind not in WORDED:
        return None
    as_of = _pick(language, AS_OF)
    if kind == 'booking_release':
        sight = name or _pick(language, ('这个景点', 'This sight'))
        visit = _day(facts['visit_day'], language)
        check = _pick(language, ('请到官方渠道预约，以官方为准。', 'Book on the official channel; check the official rules.'))
        opens = facts.get('opens_at')
        if record['fire_at'] is not None and opens:
            when = f'{_day(opens[:10], language)} {_clock(opens)}'
            return Text(f'{sight} · {visit}的门票' if zh else f'{sight}: tickets for {visit}',
                        f'{as_of}，{visit}的门票北京时间 {when} 开放预约。{check}' if zh else
                        f'{as_of}: tickets for your visit on {visit} open on {when} Beijing time. {check}',
                        _actions(record, language))
        if record['fire_at'] is not None:
            first = _day(facts['first_day'], language)
            return Text(f'{sight} · {visit}的门票' if zh else f'{sight}: tickets for {visit}',
                        f'{as_of}，{first}起可以预约{visit}的参观，官方未公布具体放票时间。{check}' if zh else
                        f'{as_of}: from {first} you can book your visit on {visit}. The release time is not '
                        f'published. {check}', _actions(record, language))
        soon = opens is not None and now is not None and datetime.fromisoformat(opens) > now
        if soon:
            return Text(f'{sight} · {visit}的门票' if zh else f'{sight}: tickets for {visit}',
                        f'北京时间 {_clock(opens)} 开放预约，请到官方渠道预约。' if zh else
                        f'Booking opens at {_clock(opens)} Beijing time. Book on the official channel.',
                        _actions(record, language))
        return Text(f'{sight} · {visit}的门票' if zh else f'{sight}: tickets for {visit}',
                    '现在已开放预约，请到官方渠道预约。' if zh else 'Booking is open now. Book on the official channel.',
                    _actions(record, language))
    if kind == 'closed_day':
        sight = name or _pick(language, ('这个景点', 'This sight'))
        visit = _day(facts['visit_day'], language)
        weekday = _pick(language, WEEKDAYS[int(facts['weekday']) - 1])
        return Text(f'{sight} {visit}闭馆' if zh else f'{sight} is closed on {visit}',
                    f'{as_of}，你{visit}（{weekday}）要去{sight}，那天闭馆。请以官方为准，能换一天就换一天。' if zh else
                    f'{as_of}: you plan to visit {sight} on {visit}, a {weekday}, and it is closed that day. Check the '
                    f'official rules and pick another day if you can.', _actions(record, language))
    if kind == 'last_service':
        stop = name or _pick(language, ('上一项', 'your previous stop'))
        visit = _day(facts['day'], language)
        leaves = facts['planned_departure']
        # A leg leaving after midnight leaves on the next date (`expires_at`), not on the trip day (`day`).
        night = _leaves_next_day(record)
        when = (f'{_day(record["expires_at"][:10], language)}凌晨北京时间 {leaves}' if night else
                f'{visit}北京时间 {leaves}') if zh else \
            f'at {leaves} Beijing time on {_day(record["expires_at"][:10] if night else facts["day"], language)}'
        if facts.get('last_departure') is None:
            return Text(f'{visit}晚上：末班车未核实' if zh else f'{visit} evening: last train not verified',
                        f'{as_of}，你{when} 从{stop}出发，坐公共交通。末班时间我们没有核实，'
                        f'请出发前自己确认，或者改打车。' if zh else
                        f'{as_of}: you leave {stop} {when} by public transport. We have not verified '
                        f'the last service. Check it before you set off, or take a taxi.', _actions(record, language))
        line = facts.get('line')
        last, spare = facts['last_departure'], facts['buffer_minutes']
        if zh:
            service = f'{line}末班' if line else '末班'
        else:  # a Chinese line name is not put in an English sentence
            service = f'the last {line} service' if line and line.isascii() else 'the last service'
        if _past_last_service(record):  # leaving at or after the last service, not just short of the buffer
            return Text(f'{visit}晚上出发时末班已过' if zh else f'{visit}: you leave after the last service',
                        f'{as_of}，你{when} 从{stop}出发，{service} {last}，那时已经没有车了。'
                        f'可以提早离开，或者改打车。' if zh else
                        f'{as_of}: you leave {stop} {when}, and {service} is at {last}, before you leave. Leave '
                        f'earlier or take a taxi.', _actions(record, language))
        return Text(f'{visit}晚上离末班不到 {spare} 分钟' if zh else f'{visit}: under {spare} min before the last service',
                    f'{as_of}，你{when} 从{stop}出发，{service} {last}，留不出 {spare} 分钟的余量。'
                    f'可以提早离开，或者改打车。' if zh else
                    f'{as_of}: you leave {stop} {when}, and {service} is at {last}, without '
                    f'{spare} minutes to spare. Leave earlier or take a taxi.', _actions(record, language))
    # weather_alert
    visit = _day(facts['visit_day'], language)
    colour = _pick(language, COLOURS.get(facts.get('color'), ('', '')))
    sender = record['sources'][0]['title'] if record['sources'] else 'QWeather'
    via = (('经和风天气发布。' if zh else 'Via QWeather.') if sender == 'QWeather' else
           (f'{sender}发布（经和风天气）。' if zh else f'Issued by {sender}, via QWeather.'))
    check = _pick(language, ('出发前请再看一眼最新预警。', 'Check the latest warning before you go.'))
    event = facts.get('event_name') if zh else EVENTS_EN.get(facts.get('event'), 'weather')
    english = f'{colour} {event}' if colour else event[:1].upper() + event[1:]
    return Text(f'{colour}{event}预警 · {visit}' if zh else f'{english} warning · {visit}',
                f'{facts["headline"]}\n{via}{check}' if zh else
                f'Official wording (Chinese): {facts["headline"]}\n{via} {check}', _actions(record, language))


# ----------------------------------------------------------------------------------------------------------------
# Check.

def _fold(text):
    """NFKC (full-width digits and dots become ASCII), curly apostrophes straight, 您 as 你."""
    return unicodedata.normalize('NFKC', text).replace('’', "'").replace('‘', "'").replace('您', '你')


_DATE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')
_CLOCK = re.compile(r'(\d{2}):(\d{2})')


def _allowed_strings(record, name):
    """Strings quoted as they are: the item name, the sources' titles and the record's text facts (official wording,
    sender, line). Dates and times are not among them: those must appear in a short form (`_allowed_tokens`)."""
    out = [name] if name else []
    out.extend(s['title'] for s in record['sources'])
    out.extend(v for v in record['facts'].values()
               if type(v) is str and not _DATE.match(v) and not _CLOCK.fullmatch(v))
    return [_fold(s) for s in out if s]


def _allowed_tokens(record):
    """(dates and times in their short forms, {whole number: ((before, after), ...)}) the text may hold."""
    tokens, numbers = set(), {}
    unverified = record['kind'] == 'last_service' and record['facts'].get('last_departure') is None
    for key, value in record['facts'].items():
        if type(value) is int and key in _NUMBER_CONTEXT and not (unverified and key == 'buffer_minutes'):
            numbers[str(value)] = _NUMBER_CONTEXT[key]
    departs = [record['expires_at']] if _leaves_next_day(record) else []
    for value in [record.get('day'), *record['facts'].values(), *departs]:
        if type(value) is not str:
            continue
        if (day := _DATE.match(value)) is not None:
            y, m, d = (int(x) for x in day.groups())
            mon = MONTHS[m - 1]
            tokens.update({value[:10], f'{y}年{m}月{d}日', f'{m}月{d}日', f'{m:02d}月{d:02d}日', f'{m}月{d}号', f'{m}/{d}', f'{m}-{d}',
                           f'{m:02d}-{d:02d}', f'{mon} {d}', f'{d} {mon}', f'{mon}. {d}'})
        clock = _CLOCK.fullmatch(value) or (_CLOCK.match(value[11:16]) if len(value) >= 16 and value[10] == 'T' else None)
        if clock is not None:
            h, mi = int(clock.group(1)), int(clock.group(2))
            tokens.update({f'{h:02d}:{mi:02d}', f'{h}:{mi:02d}'})
    return tokens, numbers


def _strip_allowed(text, record, name):
    """The text with everything the record allows taken out; what is left must hold no number."""
    for phrase in sorted(set(_allowed_strings(record, name)), key=len, reverse=True):
        text = text.replace(phrase, ' ')
    weekday = record['facts'].get('weekday') if record['kind'] == 'closed_day' else None
    if type(weekday) is int and 1 <= weekday <= 7:
        zh, en = WEEKDAYS[weekday - 1]
        words = [zh, '星期' + zh[1], '礼拜' + zh[1], en, en[:3]] + (['周天', '星期天', '礼拜天'] if weekday == 7 else [])
        for word in words:
            text = re.sub(r'(?<![A-Za-z])' + re.escape(word) + r'(?![A-Za-z])', ' ', text, flags=re.IGNORECASE)
    tokens, numbers = _allowed_tokens(record)
    for token in sorted(tokens, key=len, reverse=True):
        text = re.sub(r'(?<![0-9])(?<![0-9]:)' + re.escape(token) + r'(?![0-9]|:[0-9])', ' ', text)
    for number, phrasings in numbers.items():
        for before, after in phrasings:
            text = re.sub('(' + before + r')(?<![0-9])' + re.escape(number) + r'(?![0-9])(?=' + after + ')', r'\1 ',
                          text, flags=re.IGNORECASE | re.MULTILINE)
    return text


def _true_day(record, clock):
    """The date a last_service time falls on: the trip day, or the next date for a departure after midnight
    (`expires_at`) and for a last service before `plan_check.RULES.next_day_before` (A-3's own rule)."""
    from .plan_check import RULES
    day = date.fromisoformat(record['facts']['day'])
    facts = record['facts']
    if clock == facts.get('planned_departure'):
        late = _leaves_next_day(record)
    else:
        late = _minutes(clock) < _minutes(RULES.next_day_before)
    return day.fromordinal(day.toordinal() + 1) if late else day


_MONTH_DOT = re.compile(r'\b(' + '|'.join(MONTHS) + r')\.\s', re.IGNORECASE)
# A sentence ends at these; an English full stop only before a capital or the end ("a.m. on", "..." do not end it).
_STOP = re.compile(r'[。！!？?；;\n]|\.(?=\s+[A-Z]|\s*$)')
_EVENING_AFTER = re.compile(r'^\s*(?:的|当天|那天|那个)?\s*(?:晚上|晚间|夜里|夜晚|当晚|深夜)|'
                            r'^[\s,]*(?:(?:in|on|at|during)\s+the\s+|at\s+)?(?:evening|night)\b', re.IGNORECASE)
_EVENING_BEFORE = re.compile(r'(?:evening|night)(?:\s+of)?\s*$', re.IGNORECASE)


def _misdated(text, record):
    """A last_service time written next to a date it does not fall on (A-3: `day` is the trip day; a departure after
    midnight and a last service before 04:00 fall on the next date). For each time of the record, the date closest to
    it in the same sentence, before or after, with at most 20 characters between the two (commas count as the same
    sentence; "Beijing time" counts as one space), must be its own date. The next date may not be called an evening
    either."""
    if record['kind'] != 'last_service':
        return False
    facts = record['facts']
    day = date.fromisoformat(facts['day'])
    days = (day, day.fromordinal(day.toordinal() + 1))
    text = _MONTH_DOT.sub(r'\1 ', _fold(text))
    for spare in _SPARE:  # one space: the time zone takes no room, and keeps a date and a time apart
        text = text.replace(spare, ' ')
    spans = []
    for d in days:
        tokens, _ = _allowed_tokens({'kind': 'closed_day', 'day': d.isoformat(), 'facts': {}})
        for token in tokens:
            for m in re.finditer(r'(?<![0-9])' + re.escape(_fold(token)) + r'(?![0-9])', text, re.IGNORECASE):
                spans.append((m.start(), m.end(), d))
    clocks = [c for c in (facts.get('planned_departure'), facts.get('last_departure'))
              if type(c) is str and _CLOCK.fullmatch(c)]
    pattern = {c: f'(?<![0-9])(?:{c[:2]}|{int(c[:2])}):{c[3:]}(?![0-9])' for c in clocks}
    times = [(m.start(), m.end()) for c in clocks for m in re.finditer(pattern[c], text)]
    for clock in clocks:
        true = _true_day(record, clock)
        for m in re.finditer(pattern[clock], text):
            stops_before = [s.end() for s in _STOP.finditer(text, 0, m.start())]
            low = stops_before[-1] if stops_before else 0
            after_stop = _STOP.search(text, m.end())
            high = after_stop.start() if after_stop else len(text)
            # The gap is counted between the time and the date's near end, whatever the date's own length.
            # A date with another time of the record between it and this time is that time's date, not this one's.
            before = [sp for sp in spans if low <= sp[0] and sp[1] <= m.start() and m.start() - sp[1] <= 20
                      and not any(sp[1] <= t0 and t1 <= m.start() for t0, t1 in times)]
            after = [sp for sp in spans if m.end() <= sp[0] and sp[1] <= high and sp[0] - m.end() <= 20
                     and not any(m.end() <= t0 and t1 <= sp[0] for t0, t1 in times)]
            # The date closest to the time on either side (both when equally close) is the one it is read with.
            near = [(m.start() - sp[1], sp) for sp in before] + [(sp[0] - m.end(), sp) for sp in after]
            if near and any(sp[2] != true for gap, sp in near if gap == min(g for g, _ in near)):
                return True
    for start, end, d in spans:
        if d == days[1] and (_EVENING_AFTER.search(text[end:end + 20]) or _EVENING_BEFORE.search(text[max(0, start - 12):start])):
            return True
    return False


def _label_ok(action, label, language, label_max):
    if type(label) is not str or not label.strip() or len(label) > label_max:
        return False
    if language == 'zh' and not _CJK.search(label):
        return False
    return action in FIXED_LABELS and label == _pick(language, ACTION_LABELS[action])


def check(text, record, language, *, name=None, known_names=()):
    """Reasons the text is refused for this record, in a fixed order; empty when it passes."""
    reasons = []
    if type(text) is not Text or type(text.title) is not str or type(text.body) is not str:
        return ['shape']
    name = card_name(name, language)
    title_max, body_max, label_max = LIMITS[language]
    if not text.title.strip() or not text.body.strip() or '\n' in text.title:
        reasons.append('shape')
    if len(text.title) > title_max or len(text.body) > body_max:
        reasons.append('length')
    labels = ([str(pair[1]) for pair in text.actions if type(pair) is tuple and len(pair) == 2]
              if type(text.actions) is tuple else [])
    whole = _fold('\n'.join([text.title, text.body, *labels]))
    left = _strip_allowed(whole, record, name)
    unverified = record['kind'] == 'last_service' and record['facts'].get('last_departure') is None
    if (_DIGITS.search(left) or _ZH_NUMERALS.search(left) or _EN_NUMBERS.search(left)
            or (unverified and _LAST_CLOCK.search(whole)) or _misdated(text.title + '\n' + text.body, record)):
        reasons.append('number')
    spared = whole
    for phrase in sorted(set(_allowed_strings(record, name)) | set(_SPARE), key=len, reverse=True):
        spared = spared.replace(phrase, ' ')
    lowered = spared.lower()
    if any(known and known.lower() in lowered for known in known_names):
        reasons.append('place')
    if _DONE_ZH.search(spared) or _DONE_EN.search(spared):
        reasons.append('done_for_you')
    seen = set()
    if type(text.actions) is not tuple:
        reasons.append('action')
    else:
        for pair in text.actions:
            if (type(pair) is not tuple or len(pair) != 2 or pair[0] not in record['proposal'] or pair[0] in seen
                    or not _label_ok(pair[0], pair[1], language, label_max)):
                reasons.append('action')
                break
            seen.add(pair[0])
    if _LINK.search(whole):
        reasons.append('link')
    if language == 'zh' and not (_CJK.search(text.title) and _CJK.search(text.body)):
        reasons.append('language')
    if language == 'en' and _CJK.search(spared):
        reasons.append('language')
    return reasons


def render(record, language, *, name=None, now=None, known_names=(), written=None):
    """(Text, by) for one record: the model's `written` text when it passes `check`, else the template; None for a kind
    the server does not word."""
    fixed = template(record, language, name=name, now=now)
    if fixed is None:
        return None
    if written is not None and not check(written, record, language, name=name, known_names=known_names):
        return written, MODEL
    return fixed, TEMPLATE
