"""What a model-written closing advice may say (A-7 #2851): a closed list of whole clauses, by the card it is on.

`reminder_text.check` refuses what it can recognise: numbers, known places, promises, links. A place or an institution
that is in no list, a button the card does not have, or "wait until morning" are not recognisable that way. The model
only ever writes one closing sentence of advice, so that sentence is held to the other rule: split at punctuation,
every clause must be one of the clauses below, whole, and one that belongs on this card. Anything else is not shown and
the card keeps its template, so a missing clause costs a rewording, never a wrong card.

Clauses are whole on purpose: words that are each harmless make other sentences ("预约" + "确认" reads as a booking that
is confirmed). Adding one: it must be true on every card its list is for, alone and next to the others on that list.
"We have not verified the last service" is true only where the record has no last departure; "head out earlier" must
not be said under a typhoon warning; "book ahead" must not be said of a day the place is closed.
"""
import re
import unicodedata


def _zh(text):
    return frozenset(text.split())


def _en(text):
    return frozenset(' '.join(c.split()) for c in text.split('|') if c.strip())


LAST = 'last_service'
UNVERIFIED = 'last_service_unverified'
RAIN = 'weather_rain'
CLAUSES = {
    'zh': {
        'booking_release': _zh('请以官方为准 以官方为准 以官方公告为准 请到官方渠道预约 请到官方渠道看看 请到官方渠道查看 建议到官方渠道看看'),
        'closed_day': _zh('请以官方为准 以官方为准 以官方公告为准 能换个日子就换 可以换个日子 建议换个日子 请看看官方公告 建议看看官方公告'),
        'weather_alert': _zh('请以官方为准 以官方为准 出门前看看最新预警 出发前看看最新预警 请留意最新预警 留意最新预警 注意安全 路上小心'),
        RAIN: _zh('带好雨具 带上雨具 记得带伞 带把伞'),
        LAST: _zh('建议早点离开 建议提早离开 可以早点离开 可以提早离开 或者早点离开 改打车 可以改打车 或者改打车'),
        UNVERIFIED: _zh('末班时间我们没有核实 请出发前自己确认 请出发前确认'),
    },
    'en': {
        'booking_release': _en('''book on the official channel | check the official rules | check the official channel
            | check the official channel and the official rules | check the official notice'''),
        'closed_day': _en('''check the official rules | check the official notice | pick another day if you can
            | or pick another day if you can | check the official rules and pick another day if you can'''),
        'weather_alert': _en('''check the latest warning | check the latest warning before you go | take care | stay safe'''),
        RAIN: _en('''bring an umbrella | and bring an umbrella | bring rain gear | and bring rain gear'''),
        LAST: _en('''leave earlier | leave earlier or take a taxi | take a taxi | or take a taxi | you can take a taxi'''),
        UNVERIFIED: _en('''we have not verified the last service | check it before you set off
            | check it before you set off or take a taxi'''),
    },
}
_ANY = {language: frozenset().union(*lists.values()) for language, lists in CLAUSES.items()}
_BREAKS = re.compile('[，。、；,;!！.]+')
# What may be on the card, as written: letters or Chinese characters, spaces and these marks. A character that only
# folds into one of them (a circled or boxed character, a vertical comma) is not shown.
_SHOWN = {'zh': re.compile('[\u4e00-\u9fff，。、；！,;!.]+'), 'en': re.compile('[A-Za-z ,;!.]+')}


def _clauses(advice, language):
    text = unicodedata.normalize('NFC', advice).strip()
    if text != advice.strip() or not _SHOWN[language].fullmatch(text):
        return None
    parts = (c.strip() for c in _BREAKS.split(text))
    return [c if language == 'zh' else ' '.join(c.lower().split()) for c in parts if c]


def plain(advice, language):
    """True when every clause of `advice` is on some card's list, in the card's language."""
    if type(advice) is not str or language not in CLAUSES:
        return False
    clauses = _clauses(advice, language)
    return bool(clauses) and all(c in _ANY[language] for c in clauses)


def _lists_for(record):
    kind, facts = record.get('kind'), record.get('facts') or {}
    if kind == LAST:
        return (LAST, UNVERIFIED) if facts.get('last_departure') is None else (LAST,)
    if kind == 'weather_alert':
        return (kind, RAIN) if facts.get('event') == 'rainstorm' else (kind,)
    return (kind,)


def misplaced(advice, language, record):
    """True when `advice` has a listed clause that is not for this record's card. What is not listed at all is
    `plain`'s to refuse."""
    if type(advice) is not str or language not in CLAUSES:
        return False
    clauses = _clauses(advice, language) or ()
    here = frozenset().union(*(CLAUSES[language].get(name, ()) for name in _lists_for(record)))
    return any(c in _ANY[language] and c not in here for c in clauses)
