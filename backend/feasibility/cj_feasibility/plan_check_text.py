"""Words for the feasibility findings (F-5 #2737, F5-a): the traveler's lines and the model's lines.

Both are made by code from the findings; the model never retells them (M line, 12-09).

* `traveler_lines(result, document, locale)`: one short line per finding, Chinese or English, for the change card or
  the summary of a proposal (P4 places them). Unverified findings say so: "not verified, check the official source".
* `model_lines(result, handle_of)`: one line per finding for the tool result of `edit_trip`: the item handles (`d2.1`,
  P4's snapshot handles), the code and one instruction the model can act on. No internal item id is written: an item
  without a handle is left out, so a caller that maps no handle sends nothing it should not.

A taxi leg is called a taxi; a time is only ever the leg's own (#977).
"""
from .plan_check import CONFLICT, WARN

MODES = dict(zh=dict(walking='步行', transit='公共交通', taxi='打车'),
             en=dict(walking='on foot', transit='by public transport', taxi='by taxi'))
WEEKDAYS = dict(zh=('周一', '周二', '周三', '周四', '周五', '周六', '周日'),
                en=('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'))
NOT_VERIFIED = dict(zh='未核实，以官方为准', en='not verified, check the official source')

# code -> (zh, en) for the traveler; {a} / {b} are item names, the rest finding values.
TRAVELER = {
    'overlap': ('第{day}天「{a}」和「{b}」时间重叠。',
                'Day {day}: {a} and {b} overlap in time.'),
    'transfer_too_tight': ('第{day}天从「{a}」到「{b}」{mode}约 {travel_minutes} 分钟，加上缓冲要 {need_minutes} 分钟，'
                           '中间只留了 {gap_minutes} 分钟。',
                           'Day {day}: {a} to {b} takes about {travel_minutes} min {mode}, {need_minutes} min with '
                           'a buffer, but only {gap_minutes} min are left.'),
    'before_opening': ('第{day}天「{a}」{opens} 才开门，行程里 {start} 就到。',
                       'Day {day}: {a} opens at {opens}, but the plan arrives at {start}.'),
    'after_last_entry': ('第{day}天「{a}」最晚 {last_entry} 入场，行程里 {start} 才到。',
                         'Day {day}: last entry to {a} is {last_entry}, but the plan arrives at {start}.'),
    'after_closing': ('第{day}天「{a}」{closes} 关门，行程里的时间超出了。',
                      'Day {day}: {a} closes at {closes}, and the plan runs past it.'),
    'booking_too_late': ('第{day}天「{a}」至少要提前 {min_lead_days} 天预约，{visit_date} 去已经来不及订。',
                         'Day {day}: {a} must be booked at least {min_lead_days} days ahead; it is too late to book '
                         'for {visit_date}.'),
    'booking_opens_later': ('第{day}天「{a}」需要预约，{opens_on}{release}开放预约（提前 {window_days} 天）。',
                            'Day {day}: {a} needs booking; booking opens on {opens_on}{release} ({window_days} days '
                            'ahead).'),
    'booking_opens_today': ('第{day}天「{a}」需要预约，今天 {release_time} 开放预约（提前 {window_days} 天），可能很快约满。',
                            'Day {day}: {a} needs booking; booking opens today at {release_time} ({window_days} days '
                            'ahead) and may sell out fast.'),
    'booking_needed': ('第{day}天「{a}」需要预约，现在已经可以订，可能约满，请尽早预约。',
                       'Day {day}: {a} needs booking; booking is open now and may sell out, so book soon.'),
    'booking_required': ('「{a}」需要预约，最多提前 {window_days} 天{release}放票。',
                         '{a} needs booking; tickets are released up to {window_days} days ahead{release}.'),
    'booking_advised': ('「{a}」建议预约，也可以现场购票。',
                        '{a}: booking is advised; tickets may also be sold on site.'),
    'closed_on_date': ('第{day}天是{weekday}，「{a}」这天闭馆。',
                       'Day {day} is a {weekday}, and {a} is closed that day.'),
    'closed_weekdays': ('「{a}」{weekdays}闭馆，定日期时请避开。',
                        '{a} is closed on {weekdays}; avoid those days when you set the dates.'),
    'after_last_service': ('第{day}天从「{a}」出发是 {leaves}，公共交通末班 {last_service}，赶不上，可以改打车或提前离开。',
                           'Day {day}: leaving {a} at {leaves} misses the last public transport at {last_service}; '
                           'take a taxi or leave earlier.'),
}

# Unverified findings reach the traveler as one line per code listing the places or legs ({list}), not one line each.
UNVERIFIED_TRAVELER = {
    'transfer_unverified': ('这些路段的路程时间还没核实，请留足余量：{list}。',
                            'Travel time not verified yet for these legs; leave a margin: {list}.'),
    'hours_unverified': ('这些地方的开放时间{nv}：{list}。', 'Opening hours {nv}: {list}.'),
    'booking_unverified': ('这些地方需要预约，提前几天放票{nv}：{list}。',
                           'These need booking; how far ahead tickets are released is {nv}: {list}.'),
    'closed_unverified': ('这些地方的闭馆日{nv}：{list}。', 'Closed days {nv}: {list}.'),
    'closed_holiday_unverified': ('这些地方逢节假日是否照常闭馆{nv}：{list}。',
                                  'Whether these stay closed on the holiday is {nv}: {list}.'),
    'last_service_unverified': ('这些晚间公共交通的末班时间{nv}：{list}。',
                                'Last public transport time {nv} for these late legs: {list}.'),
}

# code -> instruction for the model (English, like the rest of the tool results).
MODEL = {
    'overlap': 'These two overlap. Change the time of one of them, or move one to another day.',
    'transfer_too_tight': 'Not enough time to get from the first to the second ({travel_minutes} min {mode} plus '
                          'a buffer needs {need_minutes} min, {gap_minutes} min left). Move the second later, end the '
                          'first earlier, or swap one of them for a nearer place.',
    'transfer_unverified': 'The travel time between these is not known. Do not tell the traveler it fits.',
    'before_opening': 'Arrives before it opens at {opens}. Start it at {opens} or later.',
    'after_last_entry': 'Arrives after the last entry at {last_entry}. Start it before {last_entry}, or move it.',
    'after_closing': 'Runs past closing at {closes}. End it by {closes}, start earlier, or move it.',
    'hours_unverified': 'Opening hours are not known. Do not state them as confirmed.',
    'booking_too_late': 'Needs booking at least {min_lead_days} days ahead, too late for {visit_date}. Move it to a '
                        'later day or choose another place.',
    'booking_opens_later': 'Needs booking; booking opens on {opens_on}. Tell the traveler when to book.',
    'booking_opens_today': 'Needs booking; booking opens today at {release_time}. Tell the traveler to book then.',
    'booking_needed': 'Needs booking and booking is open now. Tell the traveler to book soon.',
    'booking_required': 'Needs booking up to {window_days} days ahead. Tell the traveler.',
    'booking_advised': 'Booking advised (tickets also on site). Mention it.',
    'booking_unverified': 'Needs booking, but how far ahead is not known. Do not state a booking window.',
    'closed_on_date': 'Closed on this day of the week. Move it to another day or choose another place.',
    'closed_weekdays': 'Closed on some weekdays. Mention it; it matters once the dates are set.',
    'closed_unverified': 'Closed days are not known. Do not say it is open.',
    'closed_holiday_unverified': 'Usually closed on this weekday; whether the holiday changes that is not known. Do '
                                 'not say it is open or closed; tell the traveler to check.',
    'after_last_service': 'Leaving at {leaves} misses the last public transport at {last_service}. End earlier or '
                          'say the way back is by taxi.',
    'last_service_unverified': 'Late public transport and the last service time is not known. Do not promise it.',
}
CODES = (*TRAVELER, *UNVERIFIED_TRAVELER)


def _name(item, locale):
    place = item.get('place')
    if type(place) is dict:
        return place['name_zh'] if locale == 'zh' else place['name_en']
    return item['text']


def _values(finding, locale):
    values = dict(finding.values)
    if 'mode' in values:
        values['mode'] = MODES[locale].get(values['mode'], values['mode'])
    if 'weekday' in values:
        values['weekday'] = WEEKDAYS[locale][values['weekday'] - 1]
    if 'closed_weekdays' in values:
        names = [WEEKDAYS[locale][d - 1] for d in values['closed_weekdays']]
        values['weekdays'] = '、'.join(names) if locale == 'zh' else ', '.join(names)
    release = values.get('release_time')
    values['release'] = '' if release is None else (f' {release} ' if locale == 'zh' else f' at {release}')
    return values


def _subject(finding, by_id, language):
    names = [_name(by_id[i], language) for i in finding.item_ids]
    if len(names) == 1:
        if finding.code != 'closed_holiday_unverified':
            return names[0]
        return f'第{finding.day_index}天 {names[0]}' if language == 'zh' else f'{names[0]} (day {finding.day_index})'
    return f'第{finding.day_index}天 {names[0]}→{names[-1]}' if language == 'zh' else \
        f'day {finding.day_index} {names[0]} → {names[-1]}'


def traveler_lines(result, document, locale):
    """Conflicts first, then warnings (one line each), then one line per kind of what could not be checked."""
    language = 'zh' if locale == 'zh' else 'en'
    side = 0 if language == 'zh' else 1
    by_id = {item['id']: item for item in document['items']}
    out = []
    for level in (CONFLICT, WARN):
        for finding in result.findings:
            if finding.level != level:
                continue
            names = [_name(by_id[i], language) for i in finding.item_ids]
            out.append(TRAVELER[finding.code][side].format(day=finding.day_index, a=names[0], b=names[-1],
                                                           **_values(finding, language)))
    for code, (zh, en) in UNVERIFIED_TRAVELER.items():
        subjects = [_subject(f, by_id, language) for f in result.findings if f.code == code]
        if subjects:
            listed = ('、' if language == 'zh' else ', ').join(dict.fromkeys(subjects))
            out.append((zh, en)[side].format(list=listed, nv=NOT_VERIFIED[language]))
    return tuple(out)


def model_lines(result, handle_of):
    """`handle_of(item_id) -> str | None`. A finding whose items have no handle is left out."""
    out = []
    for finding in result.findings:
        handles = [handle_of(i) for i in finding.item_ids]
        if not handles or any(h is None for h in handles):
            continue
        values = _values(finding, 'en')
        out.append(f"{' '.join(handles)} {finding.code} ({finding.level}): {MODEL[finding.code].format(**values)}")
    return tuple(out)

