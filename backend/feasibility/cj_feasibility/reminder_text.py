"""A-7 (#2851): the words of a reminder card, from a REMINDER-TRIGGER.1 record and nothing else.

Code decides whether and when a reminder fires (`reminders.triggers`); this module only words a record that already
exists. Two writers, one check:

* `template(record, language, *, name, now)` is the fixed wording, Chinese or English, for every kind the server
  computes (`booking_release`, `closed_day`, `last_service` with its `unverified` variant, `weather_alert`). It is also
  the fallback whenever another writer's text fails the check.
* A model may word the same record (step 2 of #2851, behind the new chain #2687); its text goes through `check` first.
  For `last_service` the server supplies the title and first sentence. Only the advice that follows is rewritten,
  and relative dates like "tonight" there are refused as `number` too.

`check(text, record, language, *, name, known_names)` gives the reasons a text is refused, empty when it passes:

* `number`: a number the record does not hold. After NFKC, any digit left outside allowed facts counts. Dates and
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

# Exempt just the traveler's setup instruction, never the rest of the sentence or a later promise.
_SELF_SETUP_ZH = re.compile(
    r'(?:^|[。！？!?，,；;\n])\s*(?:请|你可(?:以)?|可以|建议你|记得)(?:在手机上)?(?:自己|自行)?'
    r'设(?:置|定)?(?:一?个)?(?:(?:到点|到时|定时|准时)?(?:会|自动)?响铃的)?(?:闹钟|闹铃|提醒)(?=$|[。！？!?，,；;\n])')
# A comma alone does not turn a service's predicate into a traveler instruction.
_SERVICE_EN = r'(?:i|we|lio|app|system|assistant)'
_USER_EN = (r'(?:^|[.!?。！？,;、\n]|\b(?:but|and|then|yet)\b)\s*(?:(?:but|and|then|yet)\s+)?'
            r'(?:please|you\s+(?:can|could|may|should))\b')
# Only a short introductory clause, an imperative, or a traveler subject licenses "set ... on your phone".
# Never consume another clause, and retain the lead for all other checks.
_SELF_SETUP_EN = re.compile(
    rf"""(?P<lead>
         (?:^|[.!?。！？\n])\s*(?:(?:if|when|before|after|for|to|at|in)\b[^.!?。！？,;\n]*[,;]\s*)?
       | (?:{_USER_EN}|(?:^|[.!?。！？\n])\s*(?:check|review)\b)
         (?:\s*,\s*(?:if|when)\b[^,.!?。！？;\n]*,|[^.!?。！？,;\n]*?(?:[,;、]|\s+and\b))?\s*
    ) (?:then\s+)?set\s+(?:an?|your(?:\s+own)?)\s+
    (?:alarm|reminder)\s+on\s+your\s+(?:phone|device)\b""", re.IGNORECASE | re.VERBOSE)
_MESSAGE_ZH = r'(?:一?[条个])?(?:出发|预约|行程|天气|推送)?(?:短信|消息|通知|提醒|闹铃|闹钟)'
_WHEN_ZH = r'(?:在?[^。，,！!？?；;不没]{1,6}?(?:之前|前|之时|时|之后|后)|到点|到时|届时)'
_MEDIUM_ZH = r'(?:短信|电话|消息|邮件)'
_CHANNEL_ZH = rf'(?:通过|用|以){_MEDIUM_ZH}(?:[或和、]{_MEDIUM_ZH})?(?:的方式)?'
_OUTGOING_ZH = rf'(?:打电话|(?:发(?:送|出)?|推送){_MESSAGE_ZH})'
_PROMISE_ZH = re.compile(
    rf"""(?<!不)(?<!不会)(?<!让手机)(?:会|将|到点|到时|届时|稍后|自动|我(?:们)?|Lio)
         (?:就|再|准时|提前|自动|到点|到时|稍后|直接|马上|在?出发前)* (?:{_WHEN_ZH})? (?:{_CHANNEL_ZH})?
         (?:(?:叫醒?|喊|唤醒|联系|致电|提醒|通知)你 | (?:给|替|帮|代)你打电话 | 打电话给你 | 响铃
            | (?:给你|向你|为你)?(?:发(?:送|出)?|推送){_MESSAGE_ZH}
            | {_OUTGOING_ZH}(?:(?:或者?|和|、|,|并|及)(?:给你)?{_OUTGOING_ZH})+(?:给你|(?=$|[。!！？?,;；]))
            | (?:给你|为你|帮你|替你)设(?:好|置)?(?:一?个)?(?:提醒|闹钟|闹铃))
       | 你(?:将会?|会|到时|届时)(?:{_WHEN_ZH})?(?:{_CHANNEL_ZH})?(?:自动)?收到{_MESSAGE_ZH}
       | (?:闹钟|闹铃|铃声)(?:到点|到时|届时)?(?:就会|会|将|自动)(?:自动|准时)?响""",
    re.IGNORECASE | re.VERBOSE)
_MESSAGE_EN = r'(?:texts?|messages?|alerts?|reminders?|notifications?|alarms?|sms)'
_DELIVERY_EN = r'(?:(?:an?|another|your)\s+)?(?:(?:automatic|push|departure|booking|trip|weather)\s+){0,2}' + _MESSAGE_EN
_WILL_EN = r"(?:'ll|\s+(?:will|shall)|(?:'m|'re|'s|\s+(?:am|are|is))\s+going\s+to)\b"
_FUTURE_EN = _WILL_EN + r"\s+(?:(?:also|still|automatically|then|just|make\s+sure\s+to)\s+)?"
# A service subject can carry across coordinated actions. A negation must qualify the action itself,
# or link it directly to a denied alternative ("not call you or send a message").
_SERVICE_FUTURE_EN = re.compile(rf"\b{_SERVICE_EN}(?:{_WILL_EN}|\s+won't\b)", re.IGNORECASE)
_SCOPE_END_EN = re.compile(rf'[.!?。！？]|{_USER_EN}|{_SERVICE_FUTURE_EN.pattern}', re.IGNORECASE)
_DENIED_ACTION_EN = re.compile(
    r"\b(?:not|never|won't|nor(?:\s+(?:will|shall)\s+\w+)?)\s+(?:(?!only\b)[a-z]+ly\s+)*\Z", re.IGNORECASE)
_ALTERNATIVE_EN = re.compile(r'\s*,?\s*or\s+', re.IGNORECASE)
_USER_INFINITIVE_EN = re.compile(r'\b(?:help|let|show)\s+you\s+(?:how\s+to\s+|to\s+)?\Z', re.IGNORECASE)
_CONTACT_EN = r'(?:text|message|ping|alert|call|email|wake|remind|notify|buzz)'
_JOIN_EN = r'(?:\s+(?:or|and)\s+|,\s*(?:(?:or|and)\s+)?)'
# A negative determiner applies only to the following subject within the same line.
_NO_DELIVERY_EN = re.compile(r'\bno[ \t]+(?:(?:text|phone|push|automatic|departure|booking|trip|weather)[ \t]+)?\Z',
                             re.IGNORECASE)
_SERVICE_ACTION_EN = re.compile(
    rf"""\b(?:{_CONTACT_EN}(?:{_JOIN_EN}{_CONTACT_EN})*\s+you | ring\s+your\s+phone | give\s+you\s+a\s+call
            | (?:set|schedule|create)\s+(?:up\s+)?{_DELIVERY_EN}
            | (?:send|push)\s+(?:you\s+)?{_DELIVERY_EN})\b""", re.IGNORECASE | re.VERBOSE)
_PROMISE_EN = re.compile(
    rf"""\b(?:
         you{_FUTURE_EN}(?:(?:get|receive|be\s+sent)\s+(?:{_DELIVERY_EN}|(?:a\s+)?(?:phone\s+)?calls?)
            | be\s+(?:notified|reminded|alerted|texted))
       | (?P<passive>{_MESSAGE_EN}|phone|calls?){_FUTURE_EN}
         (?:be\s+(?:sent|delivered|set|made|placed)|ring|sound|go\s+off|pop\s+up)
    )\b""", re.IGNORECASE | re.VERBOSE)
_CJK = re.compile(r'[㐀-鿿豈-﫿]')
_LINK = re.compile(r'(?:https?://|www\s*[.。点]|(?<![a-z0-9-])[a-z0-9-]+\s*(?:\.|。|点|dot|\(dot\))\s*'
                   r'(?:com|cn|org|net|gov|edu|io|info|top|xyz|hk)(?![a-z0-9]))', re.IGNORECASE)
_WEATHER_PREFIX = 'Official wording (Chinese): '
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
# Only the verb complement in 查一下周围 / 看一下周边 is spatial context. In 下周围绕, 下周 is still a date.
_NEARBY_CHECK = re.compile(r'(?:[查找看搜问]|查询|确认|核对|了解|留意)一下(?=\s*周[围边])')
# Even without digits, a relative date in the advice can move a departure across midnight.
_LAST_RELATIVE = re.compile(
    r'[今明昨]\s*[天日早晨午晚夜儿]|后\s*[天日]|[次翌隔]\s*[天日晨晚]|'
    r'[本这下]\s*(?:一?个\s*)?(?:周|星期|礼拜)|'
    r'凌晨|清晨|(?<![尽提趁])早上|上午|中午|下午|傍晚|晚上|半夜|天亮|天明|白天|深夜|'
    r'\b(?:today|tonight|tomorrow|yesterday|morning|afternoon|evening|dawn|dusk|daybreak|daylight|'
    r'(?:this|next|last|following|previous)\s+(?:day|night|week|weekend)|'
    r'(?:in|after|within|wait)\s+an?\s+(?:hour|day|week)|an?\s+(?:hour|day|week)\s+(?:later|earlier|from now))\b',
    re.IGNORECASE | re.ASCII)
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


def _last_service_parts(record, language, name):
    """(title, first sentence, the rest of the body) of a last_service card. The title and the first sentence hold
    every date and time of the card, filled here from the record; a written text keeps them word for word and may
    reword only the rest, which holds no date or time (`check`). `name` is already `card_name`d."""
    facts, zh = record['facts'], language == 'zh'
    as_of = _pick(language, AS_OF)
    stop = name or _pick(language, ('上一项', 'your previous stop'))
    visit = _day(facts['day'], language)
    leaves = facts['planned_departure']
    # A leg leaving after midnight leaves on the next date (`expires_at`), not on the trip day (`day`).
    night = _leaves_next_day(record)
    when = (f'{_day(record["expires_at"][:10], language)}凌晨北京时间 {leaves}' if night else
            f'{visit}北京时间 {leaves}') if zh else \
        f'at {leaves} Beijing time on {_day(record["expires_at"][:10] if night else facts["day"], language)}'
    if facts.get('last_departure') is None:
        if zh:
            return (f'{visit}晚上：末班车未核实', f'{as_of}，你{when} 从{stop}出发，坐公共交通。',
                    '末班时间我们没有核实，请出发前自己确认，或者改打车。')
        return (f'{visit} evening: last train not verified', f'{as_of}: you leave {stop} {when} by public transport.',
                ' We have not verified the last service. Check it before you set off, or take a taxi.')
    line = facts.get('line')
    last, spare = facts['last_departure'], facts['buffer_minutes']
    if zh:
        service = f'{line}末班' if line else '末班'
    else:  # a Chinese line name is not put in an English sentence
        service = f'the last {line} service' if line and line.isascii() else 'the last service'
    if _past_last_service(record):  # leaving at or after the last service, not just short of the buffer
        if zh:
            return (f'{visit}晚上出发时末班已过', f'{as_of}，你{when} 从{stop}出发，{service} {last}，那时已经没有车了。',
                    '可以提早离开，或者改打车。')
        return (f'{visit}: you leave after the last service',
                f'{as_of}: you leave {stop} {when}, and {service} is at {last}, before you leave.',
                ' Leave earlier or take a taxi.')
    if zh:
        return (f'{visit}晚上离末班不到 {spare} 分钟', f'{as_of}，你{when} 从{stop}出发，{service} {last}，留不出 {spare} 分钟的余量。',
                '可以提早离开，或者改打车。')
    return (f'{visit}: under {spare} min before the last service',
            f'{as_of}: you leave {stop} {when}, and {service} is at {last}, without {spare} minutes to spare.',
            ' Leave earlier or take a taxi.')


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
        title, fact, rest = _last_service_parts(record, language, name)
        return Text(title, fact + rest, _actions(record, language))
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
                f'{_WEATHER_PREFIX}{facts["headline"]}\n{via} {check}', _actions(record, language))


# ----------------------------------------------------------------------------------------------------------------
# Check.

def _fold(text):
    """NFKC (full-width digits and dots become ASCII), curly apostrophes straight, 您 as 你."""
    return unicodedata.normalize('NFKC', text).replace('’', "'").replace('‘', "'").replace('您', '你')


_DATE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')
_CLOCK = re.compile(r'(\d{2}):(\d{2})')


# A code or ID may look like a number, date or clock. Only the fields used for that purpose can supply one.
_QUOTED_FACTS = {'weather_alert': ('event_name',), 'last_service': ('line',)}
_TIME_FACTS = {
    'booking_release': ('visit_day', 'first_day', 'opens_at'),
    'closed_day': ('visit_day',),
    'last_service': ('day', 'planned_departure', 'last_departure'),
    'weather_alert': ('visit_day', 'issued_at', 'expires_at'),
}


def _allowed_strings(record, name):
    """Strings quoted as they are: the item name, the sources' titles and the record's text facts (official wording,
    sender, line). Dates and times are not among them: those must appear in a short form (`_allowed_tokens`)."""
    out = [name] if name else []
    out.extend(s['title'] for s in record['sources'])
    quotes = (record['facts'].get(key) for key in _QUOTED_FACTS.get(record['kind'], ()))
    out.extend(v for v in quotes if type(v) is str and not _DATE.match(v) and not _CLOCK.fullmatch(v))
    return [_fold(s) for s in out if s]


def _weather_advice(body, record, language):
    """Separate one official quote from the writer's text. Keep any extra words before the English label
    visible to the checks and flag a misplaced label, even if the headline consists entirely of valid tokens."""
    headline = record['facts']['headline']
    if not headline:
        return body, False
    before, quote, after = body.partition(headline)
    if not quote or '\n' in before:
        return body, False
    if not after or after.startswith('\n'):
        if not before:
            return ' ' + after, False
        if language == 'en' and before.endswith(_WEATHER_PREFIX):
            return before + ' ' + after, before != _WEATHER_PREFIX
    if (language == 'zh' and record['sources'] and before == record['sources'][0]['title'] + '：'
            and after.startswith('。')):
        return before + ' ' + after, False
    return body, False


def _allowed_tokens(record):
    """(dates and times in their short forms, {whole number: ((before, after), ...)}) the text may hold."""
    tokens, numbers = set(), {}
    unverified = record['kind'] == 'last_service' and record['facts'].get('last_departure') is None
    for key, value in record['facts'].items():
        if type(value) is int and key in _NUMBER_CONTEXT and not (unverified and key == 'buffer_minutes'):
            numbers[str(value)] = _NUMBER_CONTEXT[key]
    departs = [record['expires_at']] if _leaves_next_day(record) else []
    times = (record['facts'].get(key) for key in _TIME_FACTS.get(record['kind'], ()))
    for value in [record.get('day'), *times, *departs]:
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


def _off_template(text, record, name, language):
    """A last_service text whose dates or times are not the template's: its title and first sentence must be the
    template's word for word (they hold every date and time, filled from the record), and the rest of the body may
    hold none of the record's dates or times. The model rewords only that rest."""
    if record['kind'] != 'last_service':
        return False
    title, fact, _ = _last_service_parts(record, language, name)
    if text.title != title or not text.body.startswith(fact):
        return True
    rest = _fold(text.body[len(fact):])
    if _LAST_RELATIVE.search(_NEARBY_CHECK.sub(' ', rest)):
        return True
    tokens, _ = _allowed_tokens(record)
    return any(re.search(r'(?<![0-9])' + re.escape(_fold(t)) + r'(?![0-9])', rest, re.IGNORECASE) for t in tokens)


def _label_ok(action, label, language, label_max):
    if type(label) is not str or not label.strip() or len(label) > label_max:
        return False
    if language == 'zh' and not _CJK.search(label):
        return False
    return action in FIXED_LABELS and label == _pick(language, ACTION_LABELS[action])


def _done_for_you(checked, spared):
    # Source names can hide the speaker, so check promises before name masking. Keep the established
    # completed-action checks on the text with names removed.
    if _DONE_ZH.search(_SELF_SETUP_ZH.sub(' ', spared)) or _DONE_EN.search(_SELF_SETUP_EN.sub(r'\g<lead> ', spared)):
        return True
    if _PROMISE_ZH.search(re.sub(r'\s+', '', _SELF_SETUP_ZH.sub(' ', checked))):
        return True
    for speaker in _SERVICE_FUTURE_EN.finditer(checked):
        start = speaker.end()
        boundary = _SCOPE_END_EN.search(checked, start)
        end = boundary.start() if boundary else len(checked)
        previous = speaker.start()
        denied = False
        for action in _SERVICE_ACTION_EN.finditer(checked, start, end):
            lead = checked[previous:action.start()]
            denied = bool(_DENIED_ACTION_EN.search(lead) or (denied and _ALTERNATIVE_EN.fullmatch(lead)))
            if not denied and not _USER_INFINITIVE_EN.search(lead):
                return True
            previous = action.end()
    for match in _PROMISE_EN.finditer(checked):
        if match['passive'] and _NO_DELIVERY_EN.search(checked, 0, match.start()):
            continue
        return True
    return False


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
    checked, misplaced = whole, False
    if record['kind'] == 'weather_alert':
        advice, misplaced = _weather_advice(text.body, record, language)
        checked = _fold('\n'.join([text.title, advice, *labels]))
        # The issue date and clock may both be valid separately. They do not authorize reusing the headline.
        headline = _fold(record['facts']['headline'])
        if _DATE.match(headline) and headline in checked:
            misplaced = True
    left = _strip_allowed(checked, record, name)
    unverified = record['kind'] == 'last_service' and record['facts'].get('last_departure') is None
    if (misplaced or any(ch.isdigit() for ch in left) or _ZH_NUMERALS.search(left) or _EN_NUMBERS.search(left)
            or (unverified and _LAST_CLOCK.search(whole)) or _off_template(text, record, name, language)):
        reasons.append('number')
    spared = checked
    for phrase in sorted(set(_allowed_strings(record, name)) | set(_SPARE), key=len, reverse=True):
        spared = spared.replace(phrase, ' ')
    lowered = spared.lower()
    if any(known and known.lower() in lowered for known in known_names):
        reasons.append('place')
    if _done_for_you(checked, spared):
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
