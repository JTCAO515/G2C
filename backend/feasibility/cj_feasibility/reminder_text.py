"""A-7 (#2851): the words of a reminder card, from a REMINDER-TRIGGER.1 record and nothing else.

Code decides whether and when a reminder fires (`reminders.triggers`); this module only words a record that already
exists. Two writers, one check:

* `template(record, language, *, name, now)` is the fixed wording, Chinese or English, for every kind the server
  computes (`booking_release`, `closed_day`, `last_service` with its `unverified` variant, `weather_alert`). It is also
  the fallback whenever another writer's text fails the check.
* A model may word the same record (step 2 of #2851, behind the new chain #2687); its text goes through `check` first.

`check(text, record, language, *, name, known_names)` gives the reasons a text is refused, empty when it passes:

* `number`: a digit run that the record's facts, the place name or the sources' titles do not hold (dates and times
  are allowed in their usual short forms: 12-14 gives 12 and 14, 20:00 gives 20 and 00);
* `place`: a known place or city name (`known_names`, given by the caller) that the record does not hold;
* `done_for_you`: words saying something was booked, changed, cancelled or notified for the traveler: nothing is ever
  done for them (plan principle 2);
* `action`: a button for an action the record does not propose, the same action twice, or an empty or long label;
* `link`: a web address (the card has its own official-page button);
* `language`: a Chinese title or body without Chinese, or English text with Chinese outside the place name and the official
  wording it quotes;
* `length` / `shape`: an empty or over-long title or body, a title over one line.

`render(...)` returns the model's text when it passes and the template otherwise, with who wrote it (`by`).

Pure: no database, HTTP, model, clock or environment. Times are Beijing time, as in the record.
"""
from dataclasses import dataclass
from datetime import date, datetime
import re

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
DONE_ZH = ('已为你', '已帮你', '已替你', '帮你订', '为你预约', '为你订', '已预约', '已预订', '已订好', '已订', '已购',
           '已买', '已改', '已修改', '已调整', '已更改', '已取消', '已通知', '已联系', '已提交', '已安排', '已设好',
           '已经帮', '已经为', '已经预约', '已经改', '已经取消', '已经通知', '我已经', '我已', '我们已')
DONE_EN = (r"(?:i|we)(?:'ve| have)? (?:booked|reserved|changed|updated|moved|cancell?ed|notified|contacted|"
           r"arranged|scheduled|submitted|bought|purchased)",
           r"(?:has|have|was|were) been (?:booked|reserved|changed|updated|moved|cancell?ed|notified|arranged|"
           r"scheduled|submitted|bought|purchased)",
           r"(?:booked|reserved|bought|purchased|arranged) (?:it )?for you", r"done for you")
_DONE_EN = re.compile(r'\b(?:' + '|'.join(DONE_EN) + r')\b', re.IGNORECASE)
_DIGITS = re.compile(r'[0-9]+')
_CJK = re.compile(r'[㐀-鿿豈-﫿]')
_LINK = re.compile(r'(?:https?://|www\.|\b[a-z0-9-]+\.(?:com|cn|org|net|gov)\b)', re.IGNORECASE)
_SPARE = ('北京时间', 'Beijing time')  # the time zone, not a place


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
    return f'{day.month}月{day.day}日' if language == 'zh' else f'{MONTHS[day.month - 1]} {day.day}'


def _clock(text):
    """'2026-12-07T20:00:00+08:00' or '20:00' -> '20:00'."""
    return text[11:16] if 'T' in text else text[:5]


def _actions(record, language):
    return tuple((a, _pick(language, ACTION_LABELS[a])) for a in record['proposal'] if a in ACTION_LABELS)


def template(record, language, *, name=None, now=None):
    """The fixed wording of one record; None for a kind the server does not word (computed on the phone)."""
    if language not in LANGUAGES:
        raise ValueError('language must be zh or en')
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
        if facts.get('last_departure') is None:
            return Text(f'{visit}晚上：末班车未核实' if zh else f'{visit} evening: last train not verified',
                        f'{as_of}，你{visit} {leaves} 从{stop}出发，坐公共交通。末班时间我们没有核实，请出发前自己确认，'
                        f'或者改打车。' if zh else
                        f'{as_of}: you leave {stop} at {leaves} on {visit} by public transport. We have not verified '
                        f'the last service. Check it before you set off, or take a taxi.', _actions(record, language))
        line = facts.get('line')
        last, spare = facts['last_departure'], facts['buffer_minutes']
        service = (f'{line}末班' if line else '末班') if zh else (f'the last {line} service' if line else 'the last service')
        return Text(f'{visit}晚上可能赶不上末班' if zh else f'{visit}: you may miss the last service',
                    f'{as_of}，你{visit} {leaves} 从{stop}出发，{service} {last}，留不出 {spare} 分钟的余量。'
                    f'可以提早离开，或者改打车。' if zh else
                    f'{as_of}: you leave {stop} at {leaves} on {visit}, and {service} is at {last}, without '
                    f'{spare} minutes to spare. Leave earlier or take a taxi.', _actions(record, language))
    # weather_alert
    visit = _day(facts['visit_day'], language)
    colour = _pick(language, COLOURS.get(facts.get('color'), ('', '')))
    sender = record['sources'][0]['title'] if record['sources'] else 'QWeather'
    via = (('经和风天气发布。' if zh else 'Via QWeather.') if sender == 'QWeather' else
           (f'{sender}发布（经和风天气）。' if zh else f'Issued by {sender}, via QWeather.'))
    check = _pick(language, ('出发前请再看一眼最新预警。', 'Check the latest warning before you go.'))
    event = facts.get('event_name') if zh else str(facts.get('event', '')).replace('_', ' ')
    return Text(f'{colour}{event}预警 · {visit}' if zh else f'{colour} {event} warning · {visit}'.strip(),
                f'{facts["headline"]}\n{via}{check}' if zh else
                f'Official wording (Chinese): {facts["headline"]}\n{via} {check}', _actions(record, language))


# ----------------------------------------------------------------------------------------------------------------
# Check.

def _allowed_strings(record, name):
    out = [name] if name else []
    out.extend(s['title'] for s in record['sources'])
    out.extend(v for v in record['facts'].values() if type(v) is str)
    return [s for s in out if s]


def _allowed_digits(record, name):
    """Every digit run the text may hold: those of the facts, the name and the sources' titles, with dates and
    times also in their short forms (2026-12-04 gives 2026, 12, 04 and 4)."""
    out = set()
    for text in [*_allowed_strings(record, name), *(str(v) for v in record['facts'].values() if type(v) is int)]:
        for run in _DIGITS.findall(text):
            out.add(run)
            out.add(str(int(run)))
    for key in ('day',):
        if record.get(key):
            for run in _DIGITS.findall(record[key]):
                out.update({run, str(int(run))})
    return out


def check(text, record, language, *, name=None, known_names=()):
    """Reasons the text is refused for this record, in a fixed order; empty when it passes."""
    reasons = []
    if type(text) is not Text or type(text.title) is not str or type(text.body) is not str:
        return ['shape']
    title_max, body_max, label_max = LIMITS[language]
    if not text.title.strip() or not text.body.strip() or '\n' in text.title:
        reasons.append('shape')
    if len(text.title) > title_max or len(text.body) > body_max:
        reasons.append('length')
    labels = [label for _, label in text.actions] if type(text.actions) is tuple else []
    whole = '\n'.join([text.title, text.body, *[str(label) for label in labels]])
    allowed = _allowed_strings(record, name)
    if not set(_DIGITS.findall(whole)) <= _allowed_digits(record, name):
        reasons.append('number')
    spared = whole
    for phrase in sorted(set(allowed) | set(_SPARE), key=len, reverse=True):
        spared = spared.replace(phrase, ' ')
    lowered = spared.lower()
    if any(known and known.lower() in lowered for known in known_names):
        reasons.append('place')
    if any(phrase in spared for phrase in DONE_ZH) or _DONE_EN.search(spared):
        reasons.append('done_for_you')
    seen = set()
    if type(text.actions) is not tuple:
        reasons.append('action')
    else:
        for pair in text.actions:
            if (type(pair) is not tuple or len(pair) != 2 or pair[0] not in record['proposal'] or pair[0] in seen
                    or type(pair[1]) is not str or not pair[1].strip() or len(pair[1]) > label_max):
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
