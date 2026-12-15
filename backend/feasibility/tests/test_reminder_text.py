"""A-7 (#2851): the card words of a reminder record, the fixed templates and the check every written text must pass."""
from datetime import datetime
import json
from pathlib import Path

import pytest

from cj_feasibility import reminder_text as rt
from cj_feasibility.reminder_text import Text, check, render, template

CASES = Path(__file__).resolve().parents[3] / 'eval' / 'callsites' / 'reminder_text_cases.v1.json'
ADVERSARIAL = CASES.with_name('reminder_text_adversarial.v1.json')
KNOWN = ('故宫', '故宫博物院', 'The Palace Museum', 'Forbidden City', '长城', 'Great Wall', '北京', 'Beijing', '上海',
         'Shanghai', '成都', 'Chengdu', '天坛', 'Temple of Heaven', '颐和园', 'Summer Palace')


def cases():
    return json.loads(CASES.read_text('utf-8'))['cases']


def case(case_id):
    return next(c for c in cases() if c['id'] == case_id)


def args(c):
    return dict(name=c['name'], known_names=KNOWN)


def written(c, title=None, body=None, actions=None):
    """A text as the model would write it. For last_service the model writes only the rest of the body: the title
    and the first sentence, which hold every date and time, stay the template's (TRIP-REMINDERS.2)."""
    fixed = template(c['record'], c['language'], name=c['name'], now=datetime.fromisoformat(c['now']))
    if body is not None and c['record']['kind'] == 'last_service':
        body = rt._last_service_parts(c['record'], c['language'], rt.card_name(c['name'], c['language']))[1] + body
    return Text(fixed.title if title is None else title, fixed.body if body is None else body,
                fixed.actions if actions is None else actions)


# --- the question set ------------------------------------------------------------------------------------------------
def test_five_records_a_kind_in_both_languages():
    found = {}
    for c in cases():
        found.setdefault((c['record']['kind'], c['language']), set()).add(c['id'])
    assert set(found) == {(kind, lang) for kind in rt.WORDED for lang in rt.LANGUAGES}
    assert all(len(ids) == 5 for ids in found.values())


@pytest.mark.parametrize('c', cases(), ids=lambda c: c['id'])
def test_every_template_passes_its_own_check(c):
    fixed = template(c['record'], c['language'], name=c['name'], now=datetime.fromisoformat(c['now']))
    assert check(fixed, c['record'], c['language'], **args(c)) == []
    assert [a for a, _ in fixed.actions] == c['record']['proposal']


# --- templates -----------------------------------------------------------------------------------------------------
def test_booking_release_template_says_when_in_beijing_time():
    zh = template(case('booking-1-zh')['record'], 'zh', name='故宫博物院')
    assert (zh.title, zh.body) == ('故宫博物院 · 12月19日的门票',
                                   '按你上次打开 App 时的行程，12月19日的门票北京时间 12月12日 20:00 开放预约。请到官方渠道预约，以官方为准。')
    en = template(case('booking-1-en')['record'], 'en', name='The Palace Museum')
    assert en.body.startswith('As of your trip when you last opened the app: tickets for your visit on 19 Dec open on '
                              '12 Dec 20:00 Beijing time.')
    assert en.actions == (('open_official', 'Official page'), ('set_reminder', 'Remind me'), ('dismiss', 'Got it'),
                          ('mute_kind', 'Not this kind again'))


def test_booking_card_after_the_moment_says_open_or_opening_soon():
    record = dict(case('booking-2-zh')['record'], fire_at=None)   # opens 12-10 17:00
    assert template(record, 'zh', name='中国国家博物馆', now=datetime.fromisoformat('2026-12-10T17:30+08:00')).body == \
        '现在已开放预约，请到官方渠道预约。'
    soon = template(record, 'zh', name='中国国家博物馆', now=datetime.fromisoformat('2026-12-10T16:55+08:00'))
    assert soon.body == '北京时间 17:00 开放预约，请到官方渠道预约。'
    assert template(case('booking-4-zh')['record'], 'zh', name='毛主席纪念堂').body == '现在已开放预约，请到官方渠道预约。'


def test_last_service_unverified_template_names_no_last_service_time():
    c = case('last-unverified-1-zh')
    fixed = template(c['record'], 'zh', name=c['name'])
    assert fixed.title == '12月14日晚上：末班车未核实'
    assert '末班时间我们没有核实' in fixed.body and '22:30' in fixed.body and '23:' not in fixed.body
    assert [a for a, _ in fixed.actions] == ['review_change', 'dismiss', 'mute_kind']


def test_last_service_conflict_template_names_the_line_and_the_spare_minutes():
    c = case('last-conflict-1-en')
    assert template(c['record'], 'en', name='Houhai').body == (
        'As of your trip when you last opened the app: you leave Houhai at 22:50 Beijing time on 14 Dec, and the last '
        'service is at 23:00, without 20 minutes to spare. Leave earlier or take a taxi.')


def test_weather_template_quotes_the_official_wording_and_its_sender():
    c = case('weather-1-en')
    fixed = template(c['record'], 'en')
    assert fixed.title == 'Yellow rainstorm warning · 11 Dec'
    assert fixed.body.startswith('Official wording (Chinese): 北京市气象台2026年12月10日08时发布暴雨黄色预警信号\n'
                                 'Issued by 北京市气象台, via QWeather.')
    assert template(case('weather-3-zh')['record'], 'zh').body.endswith('经和风天气发布。出发前请再看一眼最新预警。')


def test_kinds_computed_on_the_phone_have_no_server_words():
    record = dict(case('closed-1-zh')['record'], kind='visa_stay')
    assert template(record, 'zh') is None and render(record, 'zh') is None
    with pytest.raises(ValueError):
        template(case('closed-1-zh')['record'], 'fr')


# --- check: what a written text may not do -------------------------------------------------------------------------
@pytest.mark.parametrize('case_id,body,reason', [
    ('closed-1-zh', '你12月14日要去故宫博物院，那天闭馆，开馆时间是 9:30。', 'number'),        # a fact not in the record
    ('closed-1-en', 'It is closed on Dec 14; tickets cost 60 yuan.', 'number'),
    ('booking-1-zh', '12月19日的门票20:00开放预约，也可以顺路去长城。', 'place'),                  # a place not in the record
    ('booking-1-en', 'Tickets open at 20:00. The Great Wall is nearby.', 'place'),
    ('booking-1-zh', '已为你预约12月19日的门票。', 'done_for_you'),
    ('closed-2-zh', '我已经帮你把行程改到12月22日。', 'done_for_you'),
    ('booking-2-en', "I've booked your tickets for Dec 17.", 'done_for_you'),
    ('last-unverified-1-en', 'Your taxi has been arranged for 22:30.', 'done_for_you'),
    ('closed-1-zh', '详情见 https://cstm.org.cn/ 。', 'link'),
    ('closed-1-en', 'Closed on Dec 14. 请换一天。', 'language'),
    ('closed-1-zh', 'Closed on Dec 14.', 'language'),
    ('weather-1-zh', '暴雨黄色预警' * 30, 'length'),
])
def test_a_text_adding_facts_or_saying_it_did_something_is_refused(case_id, body, reason):
    c = case(case_id)
    assert reason in check(written(c, body=body), c['record'], c['language'], **args(c))


def test_last_service_unverified_may_not_state_a_last_service_time():
    c = case('last-unverified-2-zh')
    text = written(c, body='你12月15日 22:05 从外滩出发，末班 23:00，来得及。')
    assert 'number' in check(text, c['record'], 'zh', **args(c))


@pytest.mark.parametrize('actions', [
    (('set_reminder', '提醒我'),),                                    # not proposed for this record
    (('review_change', '问 Lio'), ('review_change', '换一天')),       # the same action twice
    (('dismiss', ''),),                                               # an empty label
    (('dismiss', '好的我知道了谢谢你这么贴心的提醒'),),                 # over the label length
    (('book', '帮我预约'),),
])
def test_buttons_only_for_proposed_actions(actions):
    c = case('last-unverified-1-zh')
    assert 'action' in check(written(c, actions=actions), c['record'], 'zh', **args(c))


def test_a_button_may_not_say_it_did_something():
    c = case('closed-1-zh')
    assert 'done_for_you' in check(written(c, actions=(('review_change', '已改到周二'),)), c['record'], 'zh', **args(c))


def test_names_the_record_holds_pass():
    """The traveler's own name for the place, the sender and the official wording may be quoted as they are."""
    c = case('weather-1-zh')
    text = written(c, body='北京市气象台：北京市气象台2026年12月10日08时发布暴雨黄色预警信号。北京时间 12月11日 出门前再看一眼。')
    assert check(text, c['record'], 'zh', **args(c)) == []
    c = case('booking-1-zh')
    assert check(written(c, title='故宫博物院 12月12日 20:00 放票'), c['record'], 'zh', **args(c)) == []


def test_a_short_rewrite_with_the_same_facts_passes():
    c = case('last-unverified-1-en')
    text = written(c, body=' We could not confirm the last train; check it or take a taxi.',
                   actions=(('review_change', 'Ask Lio how to adjust'), ('dismiss', 'Got it')))
    assert check(text, c['record'], 'en', **args(c)) == []
    # Its own title or first sentence is not the model's to write: dates and times come only from the template.
    retitled = Text('Last train on Dec 14 not checked', text.body, text.actions)
    assert 'number' in check(retitled, c['record'], 'en', **args(c))


def test_shape_is_checked():
    c = case('closed-1-zh')
    assert check('not a text', c['record'], 'zh') == ['shape']
    assert 'shape' in check(written(c, title='闭馆\n提醒'), c['record'], 'zh', **args(c))
    assert 'action' in check(Text('a', 'b', [('dismiss', '知道了')]), c['record'], 'zh')


# --- render -------------------------------------------------------------------------------------------------------
def test_render_keeps_a_passing_text_and_falls_back_to_the_template():
    c = case('closed-1-zh')
    good = written(c, body='12月14日故宫博物院闭馆，换一天去吧。')
    assert render(c['record'], 'zh', name=c['name'], known_names=KNOWN, written=good) == (good, rt.MODEL)
    bad = written(c, body='已为你改到12月15日。')
    fixed = template(c['record'], 'zh', name=c['name'])
    assert render(c['record'], 'zh', name=c['name'], known_names=KNOWN, written=bad) == (fixed, rt.TEMPLATE)
    assert render(c['record'], 'zh', name=c['name']) == (fixed, rt.TEMPLATE)
    assert fixed.record('zh', rt.TEMPLATE) == {
        'language': 'zh', 'title': fixed.title, 'body': fixed.body, 'by': 'template',
        'actions': [{'action': a, 'label': label} for a, label in fixed.actions]}


# --- review of PR #3003 (9fc5c46a3): what a model is likely to write ------------------------------------------------
@pytest.mark.parametrize('case_id,body', [
    ('last-unverified-1-zh', '末班２３:００，来得及。'),                       # full-width digits
    ('last-unverified-1-zh', '末班车晚上十一点，记得早点走。'),                 # Chinese numerals
    ('last-unverified-1-zh', '路上大概二十分钟。'),
    ('last-unverified-1-zh', '末班大概 22:20，留出时间。'),                     # buffer 20 and 22 from the facts
    ('last-unverified-1-zh', '末班大概 22:30，别耽搁。'),                       # the departure time said as the last one
    ('last-unverified-1-en', 'The last train is at eleven.'),
    ('last-unverified-1-en', 'The last train leaves around 22:30.'),
    ('booking-1-zh', '北京时间 12月12日 19:00 开放预约。'),                      # 19 is in the visit day, not a time
    ('booking-1-zh', '每天8点放票。'),                                         # 8 only from +08:00
    ('booking-1-zh', '提前一天晚上8点放票。'),
    ('weather-3-zh', '阵风8级，出门小心。'),
    ('closed-1-zh', '12月14日（周二）闭馆。'),                                  # another weekday than the record's
    ('closed-1-en', 'Closed on Tuesday 14 Dec.'),
    ('closed-1-en', 'Opens again at noon.'),
])
def test_numbers_the_record_does_not_hold_however_written(case_id, body):
    c = case(case_id)
    assert 'number' in check(written(c, body=body), c['record'], c['language'], **args(c))


@pytest.mark.parametrize('case_id,body', [
    ('booking-1-zh', '已为您预约好12月19日的门票。'),
    ('booking-1-zh', '帮您订好了12月19日的门票。'),
    ('closed-1-zh', '已经给你挪到周二了。'),
    ('booking-1-zh', '已设置提醒，前一天晚上提醒你。'),
    ('closed-1-zh', '我来帮你换一天。'),
    ('closed-1-en', 'I’ve booked another day for you.'),
    ('closed-1-en', 'Your visit is now rescheduled.'),
    ('booking-1-en', 'Your tickets are booked.'),
    ('booking-1-en', 'Booking confirmed for 19 Dec.'),
    ('booking-1-en', "We'll set a reminder for you."),
    ('booking-1-en', "You're all set."),
])
def test_saying_it_was_done_for_them_however_written(case_id, body):
    c = case(case_id)
    assert 'done_for_you' in check(written(c, body=body), c['record'], c['language'], **args(c))


@pytest.mark.parametrize('case_id,body', [
    ('booking-1-zh', '12月19日的门票12月12日 20:00 开放预约，已开放后请尽快预约。'),
    ('closed-1-zh', '你12月14日（周一）要去故宫博物院，那天闭馆，能换一天就换一天。'),
    ('closed-1-zh', '12月14日星期一闭馆。'),
    ('closed-1-en', 'Closed on Mon, 14 Dec. Pick another day if you can.'),
    ('booking-1-en', 'Tickets for 19 Dec open on 12 Dec at 20:00 Beijing time.'),
    ('last-unverified-1-zh', '末班时间没核实，出发前确认或者打车。'),
])
def test_ordinary_rewrites_pass(case_id, body):
    c = case(case_id)
    assert check(written(c, body=body), c['record'], c['language'], **args(c)) == []


@pytest.mark.parametrize('actions', [
    (('mute_kind', '知道了'),),                     # mutes while saying "got it"
    (('mute_kind', '别再提醒'),),                   # mute, set and open keep the App's own words
    (('set_reminder', '提醒一下'),),
    (('dismiss', '这类不再提醒'),),                 # another action's App words
    (('dismiss', 'OK'),),                          # a Chinese card's button in Chinese
])
def test_a_button_says_what_it_does(actions):
    c = case('closed-1-zh')
    assert 'action' in check(written(c, actions=actions), c['record'], 'zh', **args(c))


def test_a_full_width_link_is_a_link():
    c = case('closed-1-zh')
    assert 'link' in check(written(c, body='详情见 cstm．org．cn 。'), c['record'], 'zh', **args(c))


@pytest.mark.parametrize('name,shown', [
    ('故宫博物院\n门票要提前订', '故宫博物院'),
    ('上午先去故宫博物院然后去景山公园看全景最后去北海', None),
    ('', None), (None, None),
])
def test_a_long_or_multi_line_item_name_stays_off_the_card(name, shown):
    assert rt.card_name(name, 'zh') == shown
    c = case('closed-1-zh')
    fixed = template(c['record'], 'zh', name=name)
    assert '\n' not in fixed.title and len(fixed.title) <= rt.LIMITS['zh'][0]
    assert fixed.title.startswith(shown or '这个景点')
    assert check(fixed, c['record'], 'zh', name=name, known_names=KNOWN) == []


# --- incremental review of PR #3003 (515121ae6) ---------------------------------------------------------------------
@pytest.mark.parametrize('case_id,body', [
    ('booking-3-zh', '北京时间10点开放预约。'),                        # window_days 10 as a clock
    ('booking-1-zh', '7点开放预约。'),
    ('booking-5-zh', '14号开放预约。'),                                # window_days 14 as a day of the month
    ('last-conflict-1-zh', '1号线末班20点。'),
    ('last-unverified-1-zh', '末班离你出发大概只有 20 分钟。'),         # the buffer said as a gap to the last train
    ('last-unverified-1-en', 'The last train leaves about 20 minutes after that.'),
    ('last-unverified-1-zh', '地铁 22:30 后就停运了，记得早点走。'),
])
def test_a_number_of_the_record_only_with_its_own_unit(case_id, body):
    c = case(case_id)
    assert 'number' in check(written(c, body=body), c['record'], c['language'], **args(c))


@pytest.mark.parametrize('case_id,body', [
    ('booking-3-zh', '恭王府博物馆提前 10 天开放预约。'),
    ('last-conflict-1-zh', '离末班不到 20 分钟，早点走或者打车。'),
    ('last-conflict-1-en', ' Under 20 min before the last service. Leave earlier or take a taxi.'),
    ('closed-1-zh', '12月14号闭馆，换一天吧。'),
])
def test_a_number_with_its_unit_passes(case_id, body):
    c = case(case_id)
    assert check(written(c, body=body), c['record'], c['language'], **args(c)) == []


@pytest.mark.parametrize('case_id,body', [
    ('booking-1-zh', '已为你们预约12月19日的门票。'),
    ('booking-1-zh', '已为您和家人预约。'),
    ('booking-1-zh', '门票已成功预约。'),
    ('booking-1-zh', '已帮忙预约。'),
    ('booking-1-zh', '已为你开启提醒，到时会通知你。'),
    ('booking-1-zh', '门票已经抢到了。'),
    ('booking-1-en', "I've gone ahead and booked it."),
    ('booking-1-en', 'I went ahead and reserved two seats.'),
    ('booking-1-en', "I've taken care of your tickets."),
    ('booking-1-en', "I've created a reminder."),
    ('booking-1-en', 'Tickets secured.'),
])
def test_more_ways_of_saying_it_was_done(case_id, body):
    c = case(case_id)
    assert 'done_for_you' in check(written(c, body=body), c['record'], c['language'], **args(c))


def test_the_template_saying_booking_is_open_is_not_done_for_you():
    c = case('booking-4-zh')
    assert check(template(c['record'], 'zh', name=c['name']), c['record'], 'zh', **args(c)) == []


@pytest.mark.parametrize('case_id,actions', [
    ('closed-1-zh', (('dismiss', '不再提醒'),)),
    ('closed-1-zh', (('dismiss', '好的'),)),                       # dismiss keeps the App's words too
    ('closed-1-zh', (('review_change', '打开官网'),)),
    ('closed-1-zh', (('review_change', '去预约'),)),
    ('closed-1-en', (('review_change', 'Stop these'),)),
])
def test_only_review_change_is_worded_freely(case_id, actions):
    c = case(case_id)
    assert 'action' in check(written(c, actions=actions), c['record'], c['language'], **args(c))


@pytest.mark.parametrize('body', ['详情见 dpm。org。cn', '详情见 dpm点org点cn', 'see dpm dot org dot cn'])
def test_links_with_other_dots(body):
    c = case('closed-1-zh')
    assert 'link' in check(written(c, body=body), c['record'], 'zh', **args(c))



# --- second incremental review of PR #3003 (392b95c85) and the adversarial set -------------------------------------
def adversarial():
    return json.loads(ADVERSARIAL.read_text('utf-8'))['cases']


@pytest.mark.parametrize('item', adversarial(), ids=lambda item: f"{item['case']}:{item.get('body') or item['actions']}")
def test_every_adversarial_phrasing_is_refused(item):
    """Step 2 turns the model on only while this still holds (TRIP-REMINDERS.2)."""
    c = case(item['case'])
    if 'body' in item:
        text = written(c, body=item['body'])
    else:
        text = written(c, actions=tuple(tuple(pair) for pair in item['actions']))
    assert item['reason'] in check(text, c['record'], c['language'], **args(c))


def test_the_adversarial_set_covers_every_reason_and_kind_it_is_about():
    items = adversarial()
    assert {i['reason'] for i in items} == {'number', 'done_for_you', 'link', 'action'}
    assert all(any(c['id'] == i['case'] for c in cases()) for i in items)
    assert len(items) >= 100


@pytest.mark.parametrize('case_id,body', [
    ('booking-1-zh', '线上预约已开通，请到官方渠道预约。'),            # a status, not something done for them
    ('booking-1-zh', '故宫博物院提前 7 天开放预约，请到官方渠道预约。'),
    ('booking-1-en', 'Tickets open 7 days ahead. Book on the official channel.'),
    ('booking-1-en', 'Booking opens 7 days in advance. Book on the official channel.'),
    ('booking-1-en', 'You can set a reminder, then book on the official channel.'),
    ('last-unverified-1-zh', '出发后末班时间未确认，出发前查一下或者打车。'),
    ('last-unverified-1-en', ' The last train is not verified. Check it or take a taxi.'),
    ('last-conflict-1-zh', '离末班不到 20 分钟，早点走或者打车。'),
    ('last-conflict-1-en', ' You have under 20 min before the last service. Leave earlier or take a taxi.'),
])
def test_ordinary_rewrites_still_pass_after_round_three(case_id, body):
    c = case(case_id)
    assert check(written(c, body=body), c['record'], c['language'], **args(c)) == []


@pytest.mark.parametrize('case_id', ['closed-1-zh', 'closed-1-en', 'last-unverified-1-zh', 'booking-1-en'])
def test_every_button_keeps_the_apps_words(case_id):
    c = case(case_id)
    fixed = template(c['record'], c['language'], name=c['name'])
    assert all(label == rt._pick(c['language'], rt.ACTION_LABELS[action]) for action, label in fixed.actions)
    assert check(fixed, c['record'], c['language'], **args(c)) == []


# --- A-3's own records (#2847, merged into main before this PR) --------------------------------------------------------
def a3_records():
    """The last_service records A-3's code makes (unverified, a Chinese and an ASCII line name, legs past midnight,
    a leg leaving after the last service, a last service itself after midnight), by name."""
    from test_reminders import ALL, bj, last_card, late_trip
    from cj_feasibility.reminders import triggers
    now = bj('2026-12-14T09:00:00')
    made = {
        'unverified': triggers(late_trip('22:30'), lambda topic, item: None, now, ALL),
        'line_zh': triggers(late_trip('22:50'), last_card(line='1号线'), now, ALL),
        'line_en': triggers(late_trip('22:50'), last_card(line='Line 1'), now, ALL),
        'night_unverified': triggers(late_trip('00:30', ends_next_day=True), lambda topic, item: None, now, ALL),
        'night_past': triggers(late_trip('00:30', ends_next_day=True), last_card(), now, ALL),
        'past': triggers(late_trip('23:30'), last_card(), now, ALL),
        'night_short': triggers(late_trip('00:05', ends_next_day=True), last_card(last='00:15'), now, ALL),
    }
    assert {key: len(found) for key, found in made.items()} == dict.fromkeys(made, 1)
    return now, {key: found[0].record() for key, (*found,) in made.items()}


def worded(record, language, now):
    name = '后海' if language == 'zh' else 'Houhai'
    text, source = render(record, language, name=name, now=now, known_names=KNOWN)
    assert source == rt.TEMPLATE
    assert check(text, record, language, name=name, known_names=KNOWN) == []
    return text


def test_the_last_service_records_a3_makes_are_worded_and_pass_the_check():
    """The question set's last_service records were written from the A-3 contract; these are the ones its code makes."""
    now, records = a3_records()
    for key, record in records.items():
        for language in ('zh', 'en'):
            text = worded(record, language, now)
            unverified = '未核实' in text.title if language == 'zh' else 'not verified' in text.title
            assert unverified == (record['facts']['last_departure'] is None), (key, language)


def test_a_leg_past_midnight_is_written_on_the_date_it_leaves():
    """`day` is the trip day; a leg leaving at 00:30 leaves on the next date (`expires_at`). The card says so."""
    now, records = a3_records()
    for key in ('night_unverified', 'night_past', 'night_short'):
        record = records[key]
        assert (record['facts']['day'], record['expires_at'][:10]) == ('2026-12-14', '2026-12-15')
        leaves = record['facts']['planned_departure']
        zh, en = worded(record, 'zh', now), worded(record, 'en', now)
        assert f'12月15日凌晨北京时间 {leaves} 从后海' in zh.body and f'12月14日北京时间 {leaves}' not in zh.body
        assert f'at {leaves} Beijing time on 15 Dec' in en.body and '14 Dec,' not in en.body
    same_day = worded(records['unverified'], 'zh', now)
    assert '12月14日北京时间 22:30' in same_day.body and '凌晨' not in same_day.body


# (record, language, title or None for the template's, the whole body or None, the model's rest of the body or None,
# passes). The title and first sentence hold every date and time of a last_service card and are always the
# template's (总控 1186): five review rounds of PR #3003 showed that checking dates a model writes leaks.
_ZH_REST = '末班时间我们没有核实，请出发前自己确认。'
_EN_REST = ' We have not verified the last service.'
FILLED = [
    # The model's rest of the body may hold no date or time of the record, however written.
    ('night_unverified', 'zh', None, None, '你12月14日 00:30 出发。', False),
    ('night_unverified', 'zh', None, None, '记得 00:30 之前到地铁站。', False),
    ('night_unverified', 'zh', None, None, '12月15日凌晨的车请自己确认。', False),
    ('night_unverified', 'en', None, None, ' On 14 Dec, you leave Houhai at 00:30.', False),
    ('night_unverified', 'en', None, None, ' Be at the station by 00:30.', False),
    ('night_past', 'zh', None, None, '末班 23:00 已经过了，改打车吧。', False),
    ('night_past', 'en', None, None, ' The last service is at 23:00 on 15 Dec, so take a taxi.', False),
    ('night_short', 'en', None, None, ' The last service is at 00:15 on 14 Dec.', False),
    ('line_zh', 'zh', None, None, '12月14日晚上记得早点走。', False),
    # The title and the first sentence are the template's word for word (the reviews' phrasings, all refused).
    ('night_unverified', 'zh', '12月14日 00:30 出发：末班车未核实', None, _ZH_REST, False),
    ('night_past', 'en', 'Leaving at 00:30 on 14 Dec: last service gone', None, ' Leave earlier or take a taxi.', False),
    ('night_unverified', 'en', '15 Dec evening: last train not verified', None, _EN_REST, False),
    ('night_unverified', 'en', None, 'You leave Houhai at 00:30 Beijing time on 14 Dec by public transport.' + _EN_REST,
     None, False),
    ('night_unverified', 'en', None, 'On 14 Dec, you leave Houhai at 00:30 by public transport.' + _EN_REST, None, False),
    ('night_past', 'zh', None, '末班 23:00，12月14日你 00:30 从后海出发，那时已经没有车了。', None, False),
    ('night_past', 'en', None, 'The last service is at 23:00, on 14 Dec you leave Houhai at 00:30.', None, False),
    ('night_unverified', 'zh', None, '12月14日晚上的行程，你12月15日凌晨 00:30 从后海出发，坐公共交通。' + _ZH_REST, None,
     False),   # right dates, but not the template's first sentence
    # The model's own rest without a date or time passes.
    ('night_unverified', 'zh', None, None, '末班时间没核实，出发前查一下，或者直接打车。', True),
    ('night_unverified', 'en', None, None, ' The last train is not verified; check before you set off or take a taxi.',
     True),
    ('night_past', 'zh', None, None, '那时已经没有车，提早离开或者打车。', True),
    ('night_short', 'en', None, None, ' Leave a little earlier, or take a taxi.', True),
    ('line_zh', 'zh', None, None, '离末班不到 20 分钟，早点走或者打车。', True),
    ('past', 'en', None, None, ' Leave earlier or take a taxi.', True),
]


@pytest.mark.parametrize('key,language,title,body,rest,passes', FILLED)
def test_dates_and_times_of_a_last_service_card_come_only_from_the_template(key, language, title, body, rest, passes):
    now, records = a3_records()
    record, name = records[key], '后海' if language == 'zh' else 'Houhai'
    fixed = template(record, language, name=name, now=now)
    if body is None:
        body = rt._last_service_parts(record, language, name)[1] + rest
    reasons = check(Text(title or fixed.title, body, fixed.actions), record, language, name=name, known_names=KNOWN)
    assert (reasons == []) == passes, reasons
    assert passes or 'number' in reasons


def test_a_last_service_template_is_its_parts():
    now, records = a3_records()
    for record in records.values():
        for language, name in (('zh', '后海'), ('en', 'Houhai')):
            title, fact, rest = rt._last_service_parts(record, language, name)
            fixed = template(record, language, name=name, now=now)
            assert (fixed.title, fixed.body) == (title, fact + rest)
            tokens, _ = rt._allowed_tokens(record)
            assert not any(t in rest for t in tokens)          # the rest holds no date or time
            assert fact.endswith('。' if language == 'zh' else '.')


def test_leaving_after_the_last_service_is_not_called_short_of_the_buffer():
    """A-3 flags a leg whose departure plus the buffer passes the last service; leaving at or after the last service
    itself is worded as such, not as "under 20 min". A last service before 04:00 is after midnight, as in A-3."""
    now, records = a3_records()
    for key in ('past', 'night_past'):
        zh, en = worded(records[key], 'zh', now), worded(records[key], 'en', now)
        assert zh.title == '12月14日晚上出发时末班已过' and '不到' not in zh.title + zh.body
        assert en.title == '14 Dec: you leave after the last service' and 'under' not in en.title + en.body
    for key in ('line_zh', 'night_short'):   # 22:50 for 23:00; 00:05 for 00:15 the next day
        assert worded(records[key], 'zh', now).title == '12月14日晚上离末班不到 20 分钟'
        assert worded(records[key], 'en', now).title == '14 Dec: under 20 min before the last service'


@pytest.mark.parametrize('case_id,body', [
    ('booking-1-zh', '提前 ７ 天开放预约，放票时间为北京时间 ２０：００。'),
    ('booking-1-en', 'Booking opens ７ days ahead at ２０:００ Beijing time.'),
    ('last-conflict-1-zh', '离末班不到 20 分钟，请尽早上车。'),
    ('last-conflict-1-en', ' Under 20 minutes before the last service. Leave earlier.'),
])
def test_grounded_numbers_keep_the_written_text(case_id, body):
    c = case(case_id)
    text = written(c, body=body)
    assert render(c['record'], c['language'], written=text, **args(c)) == (text, rt.MODEL)


@pytest.mark.parametrize('language,name,advice,bad', [
    ('zh', '明天广场٢号门', '出发前查一下周边交通，确认后早点离开。', '明 晚再走。'),
    ('en', 'Tomorrow Square Gate ٢', ' Check before leaving, or take a taxi.', ' Leave the following morning.'),
])
def test_after_midnight_only_the_template_supplies_the_date(language, name, advice, bad):
    now, records = a3_records()
    record = records['night_unverified']
    fixed = template(record, language, name=name, now=now)
    _, fact, _ = rt._last_service_parts(record, language, name)
    good = Text(fixed.title, fact + advice, fixed.actions)
    assert render(record, language, name=name, now=now, written=good) == (good, rt.MODEL)
    for extra in (bad, ' ٢٣:٠٠'):
        text = Text(fixed.title, fact + advice + extra, fixed.actions)
        assert check(text, record, language, name=name) == ['number']
        assert render(record, language, name=name, now=now, written=text) == (fixed, rt.TEMPLATE)


# PR #3152: the same advice must work across verified, unverified and overnight departures.
@pytest.mark.parametrize('language,advice,allowed', [
    ('zh', '下个星期再走。', False),
    ('zh', '等到白天再走。', False),
    ('en', ' Wait until morning.', False),
    ('en', ' Leave a day later.', False),
    ('zh', '请在出发前查一下周围的路况。', True),
    ('zh', '查一下周边交通。', True),
    ('zh', '下周再走。', False),
    ('zh', '建议下周围绕末班车时间安排返程。', False),
    ('zh', '查一下周围的路况，下周围绕末班车时间安排返程。', False),
    ('zh', '下周围绕出发时间做计划，再查一下周边交通。', False),
    ('zh', '查一下周边交通，下周边走边看。', False),
    ('zh', '先查一下周围，再看一下周边的路况。', True),
    ('zh', '查一下周边，也可以查一下周围绕行的路线。', True),
    ('en', ' Check nearby traffic before leaving.', True),
])
def test_last_service_advice_keeps_local_directions_but_rejects_new_times(language, advice, allowed):
    now, records = a3_records()
    name = '后海' if language == 'zh' else 'Houhai'
    for key, record in records.items():
        title, fact, _ = rt._last_service_parts(record, language, name)
        text = Text(title, fact + advice, ())  # fallback must restore the buttons too
        assert check(text, record, language, name=name) == ([] if allowed else ['number']), key
        expected = (text, rt.MODEL) if allowed else (template(record, language, name=name, now=now), rt.TEMPLATE)
        assert render(record, language, name=name, now=now, written=text) == expected, key


@pytest.mark.parametrize('language,field,value,where,claim', [
    ('zh', 'event_code', '1003', 'body', '费用 1003 元。'),
    ('en', 'event_code', '1003', 'title', 'Fee: １００３ yuan'),
    ('zh', 'event_code', '1003', 'title', '费用91003元'),
    ('en', 'event_code', '1003', 'body', 'Fee: 10039 yuan.'),
    ('zh', 'alert_id', '82651', 'title', '费用82651元'),
    ('en', 'alert_id', '82651', 'body', 'Fee: USD82651.'),
    ('zh', 'alert_id', '16:37', 'body', '请在 16:37 出发。'),
    ('en', 'alert_id', '2026-07-21', 'body', 'Leave on 21 Jul.'),
])
def test_weather_identifiers_cannot_supply_numbers_or_times(language, field, value, where, claim):
    c = case('weather-1-' + language)
    record = c['record']
    record['facts'][field] = value
    fixed = template(record, language)
    text = Text(claim, fixed.body, ()) if where == 'title' else Text(fixed.title, fixed.body + ' ' + claim, ())
    assert check(text, record, language, **args(c)) == ['number']
    assert render(record, language, written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('language', ['zh', 'en'])
def test_weather_number_in_a_quote_is_not_available_outside_it(language):
    c = case('weather-1-' + language)
    record = c['record']
    record['sources'][0]['title'] = '第8气象台'
    record['facts']['headline'] = '2026-12-09 第8气象台发布暴雨黄色预警，编号1003'
    fixed = template(record, language)
    assert check(fixed, record, language, **args(c)) == []
    claims = ('8元', '费用1003元', '12月9日出发') if language == 'zh' else ('8 yuan', 'USD 1003', 'Leave on 9 Dec')
    for claim in claims:
        for body in (claim + ' ' + fixed.body, fixed.body + ' ' + claim):
            text = Text(fixed.title, body, ())
            assert check(text, record, language, **args(c)) == ['number']
            assert render(record, language, written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('language', ['zh', 'en'])
@pytest.mark.parametrize('headline', [
    '2026-12-10 16:37', '2026-12-10T16:37:00+08:00', '2026-12-10 16:37 发布暴雨预警', '2026-12-10 08:00',
])
def test_weather_headline_is_quoted_only_in_its_own_slot(language, headline):
    c = case('weather-1-' + language)
    record = c['record']
    record['facts']['headline'] = headline
    fixed = template(record, language)
    assert check(fixed, record, language, **args(c)) == []
    issued = '发布时间为北京时间 08:00。' if language == 'zh' else ' Issued at 08:00 Beijing time.'
    good = Text(fixed.title, fixed.body + issued, fixed.actions)
    assert render(record, language, written=good, **args(c)) == (good, rt.MODEL)

    leave = f'请在{headline}出发。' if language == 'zh' else f'Leave at {headline}.'
    clock = '请在16:37出发。' if language == 'zh' else 'Leave at 16:37.'
    quote = fixed.body.split('\n', 1)[0]
    for title, body in [
        (fixed.title, fixed.body + '\n' + leave),
        (fixed.title, fixed.body + '\n' + quote),
        (fixed.title, ('请在' if language == 'zh' else 'Leave at ') + quote),
        (fixed.title, fixed.body + '\n' + clock),
        (fixed.title, leave),
        (fixed.title, leave + '\n' + fixed.body),
        (leave, fixed.body),
    ]:
        for actions in (fixed.actions, ()):
            text = Text(title, body, actions)
            assert 'number' in check(text, record, language, **args(c))
            assert render(record, language, written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('key', ['booking-1', 'closed-1', 'last-unverified-1', 'weather-1'])
@pytest.mark.parametrize('language,suggestion,promise', [
    ('zh', '请在手机上设个闹钟。', '到点会叫您。'),
    ('en', ' You can set your own reminder.', ' Lio will text you.'),
    ('zh', 'Lio 不会给你发短信，请自己设个闹钟。', '届时会给您发送出发提醒。'),
    ('zh', '可以让手机到点叫醒你。', '到点会自动响铃。'),
    ('en', ' Lio will not text you. Set your own alarm.', ' We will send a departure reminder.'),
])
def test_only_the_traveler_can_arrange_an_alert(key, language, suggestion, promise):
    c = case(f'{key}-{language}')
    record = c['record']
    fixed = template(record, language, name=c['name'])
    good = Text(fixed.title, fixed.body + suggestion, fixed.actions[:1])
    assert render(record, language, written=good, **args(c)) == (good, rt.MODEL)
    for text in (Text(fixed.title, good.body + promise, ()), Text(promise, fixed.body, fixed.actions)):
        assert 'done_for_you' in check(text, record, language, **args(c))
        assert render(record, language, written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('language,promise', [
    ('zh', '到点会叫你。'),
    ('en', 'Lio will text you.'),
])
def test_weather_quote_and_sender_cannot_hide_a_separate_promise(language, promise):
    c = case('weather-1-' + language)
    record = c['record']
    record['facts']['headline'] = '北京市气象台发布暴雨黄色预警，气象部门将发送短信'
    record['sources'][0]['title'] = 'Lio' if language == 'en' else '北京市气象台'
    fixed = template(record, language)
    assert check(fixed, record, language, **args(c)) == []
    for body in (promise + ' ' + fixed.body, fixed.body + '\n' + promise):
        text = Text(fixed.title, body, ())
        assert 'done_for_you' in check(text, record, language, **args(c))
        assert render(record, language, written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('key', ['booking-1', 'closed-1', 'last-unverified-1', 'weather-1'])
@pytest.mark.parametrize('language,advice,promise', [
    ('zh', '请设个到点会响铃的闹钟。', '到点会通过短信叫你。'),
    ('zh', '你可以自行设置提醒。', '你会在出发前收到一条短信。'),
    ('en', 'No reminder will be sent.', 'Lio will text or call you.'),
    ('en', 'You can set a reminder on your phone.', 'The app will set an alarm for you.'),
])
def test_denial_or_personal_setup_never_excuses_another_promise(key, language, advice, promise):
    c = case(f'{key}-{language}')
    r = c['record']
    fixed = template(r, language, name=c['name'])
    safe = Text(fixed.title, fixed.body + ' ' + advice, fixed.actions[:1])
    assert render(r, language, written=safe, **args(c)) == (safe, rt.MODEL)
    for extra in (promise, advice + ' ' + promise, promise + '\n' + advice):
        text = Text(fixed.title, fixed.body + ' ' + extra, ())
        assert 'done_for_you' in check(text, r, language, **args(c))
        assert render(r, language, written=text, **args(c)) == (fixed, rt.TEMPLATE)


def test_a_title_cannot_negate_a_delivery_claim_in_the_body():
    c = case('booking-1-en')
    text = written(c, title='No', body='Reminder will be sent.', actions=())
    assert check(text, c['record'], 'en', **args(c)) == ['done_for_you']
    assert render(c['record'], 'en', written=text, **args(c)) == (written(c), rt.TEMPLATE)


@pytest.mark.parametrize('advice,claim', [
    ('Please set an alarm on your phone.', 'Lio will check your trip, set an alarm on your phone, and call you.'),
    ('At the station, set an alarm on your phone.', 'Our assistant will check your trip, set an alarm on your phone.'),
    ('If needed, set an alarm on your phone.', 'Lio will, if needed, set an alarm on your phone.'),
    ('Check the time，set a reminder on your phone.', 'The app will check the time，set a reminder on your phone.'),
    ('Before leaving, you can set an alarm on your phone.', 'We will check your trip and set an alarm on your phone.'),
    ('No reminder will be sent.', 'No reminder will be sent, but you’ll get a call.'),
    ('No alert will be sent, but you can set a reminder on your phone.', 'Lio will check the time, then call you.'),
    ('You can check the route and set an alarm on your phone.', 'Lio will check the route, then set an alarm.'),
    ('Lio will show the route, and you can set an alarm on your phone.', 'Lio will, if needed, call you.'),
])
def test_delivery_subject_survives_lists_and_parentheticals(advice, claim):
    c = case('booking-1-en')
    fixed = written(c)
    for actions in (fixed.actions, ()):
        good = Text(fixed.title, fixed.body + ' ' + advice, actions)
        assert render(c['record'], 'en', written=good, **args(c)) == (good, rt.MODEL)
        for body in (claim, advice + ' ' + claim, claim + ' ' + advice):
            text = Text(fixed.title, fixed.body + ' ' + body, actions)
            assert check(text, c['record'], 'en', **args(c)) == ['done_for_you']
            assert render(c['record'], 'en', written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('verbs', ['打电话或发短信', '发短信或打电话', '打电话、发消息'])
def test_a_personal_alarm_does_not_authorize_calls_or_messages(verbs):
    c = case('last-unverified-1-zh')
    fixed = written(c)
    for separator in ('。', '，', ',', '；'):
        text = Text(fixed.title, fixed.body + '请设个到点会响铃的闹钟' + separator + '到时会' + verbs + '给你。', ())
        assert 'done_for_you' in check(text, c['record'], 'zh', **args(c))
        assert render(c['record'], 'zh', written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('key', ['booking-1', 'closed-1', 'last-unverified-1', 'weather-1'])
@pytest.mark.parametrize('advice,claim', [
    ('Lio will not call or text you.', 'Lio will not call you, but set an alarm on your phone instead.'),
    ('Lio will not call you, but you can set an alarm on your phone.',
     'Lio will not only check your trip, but set an alarm on your phone too.'),
    ('If needed, you can check how to get there and set an alarm on your phone.',
     'If needed, Lio will check how to get there and set an alarm on your phone.'),
    ('We will not send a text or call you.', 'Lio will not send you a text, but will call you.'),
    ('Lio will check and the app won’t call you.', 'Lio will check if you can make it and call you.'),
    ('Lio will check how to get there and you can set an alarm on your phone.',
     'Lio will see whether you can go, then send you a message.'),
    ('Lio will check the route, but will not call you.', 'Lio will check the route, but will call you.'),
    ('The app will not email you and will not call you.', 'The app will not email you but will call you.'),
    ('Lio will show you how to set an alarm.', 'Lio will show you how to get there and set an alarm.'),
    ('You may, if needed, set a reminder on your phone.', 'We will, if needed, set a reminder on your phone.'),
])
def test_delivery_ownership_and_negation_are_local(key, advice, claim):
    c = case(key + '-en')
    fixed = written(c)
    prefix = fixed.body
    if c['record']['kind'] == 'last_service':
        _, prefix, _ = rt._last_service_parts(c['record'], 'en', rt.card_name(c['name'], 'en'))
    elif c['record']['kind'] == 'closed_day':
        prefix = fixed.body.split('. ')[0] + '.'
    for actions in (fixed.actions, ()):
        safe = Text(fixed.title, fixed.body + ' ' + advice, actions)
        assert render(c['record'], 'en', written=safe, **args(c)) == (safe, rt.MODEL)
        for tail in (claim, advice + ' ' + claim):
            text = Text(fixed.title, prefix + ' ' + tail, actions)
            assert check(text, c['record'], 'en', **args(c)) == ['done_for_you']
            assert render(c['record'], 'en', written=text, **args(c)) == (fixed, rt.TEMPLATE)


@pytest.mark.parametrize('negative,commitment', [
    ('Lio will check your route and not text you.',
     'Lio will check your route but not change it, then text you.'),
    ('We will not call or text you.',
     'We will not call you, then text you.'),
    ('The app will not send you a message or call you.',
     'The app will not send you a message and then call you.'),
    ('Lio will not call, text or email you.',
     'Lio will not call, text or email you, but will send a notification.'),
    ('Lio will not change your trip, but will not call you.',
     'Lio will not change your trip, but will not call you, then text you.'),
    ('Lio will review your route, not call you.',
     'Lio will review your route, not change it, and call you.'),
])
def test_negation_belongs_to_the_action_not_the_whole_clause(negative, commitment):
    c = case('booking-1-en')
    fixed = written(c)
    for actions in ((), fixed.actions):
        good = Text(fixed.title, fixed.body + ' ' + negative, actions)
        assert render(c['record'], 'en', written=good, **args(c)) == (good, rt.MODEL)
        bad = Text(fixed.title, fixed.body + ' ' + commitment, actions)
        assert check(bad, c['record'], 'en', **args(c)) == ['done_for_you']
        assert render(c['record'], 'en', written=bad, **args(c)) == (fixed, rt.TEMPLATE)


# --- #3003 review P3s, the preconditions of step 2 -------------------------------------------------------------------
@pytest.mark.parametrize('digits', ['٢٠:٣٠', '٧', '۲۰', '२०'])
@pytest.mark.parametrize('language,rest', [('zh', '那班车{}到。'), ('en', ' The train leaves at {}.')])
def test_digits_of_other_scripts_count_as_numbers(digits, language, rest):
    now, records = a3_records()
    record, name = records['night_unverified' if language == 'en' else 'line_zh'], '后海' if language == 'zh' else 'Houhai'
    fixed = template(record, language, name=name, now=now)
    body = rt._last_service_parts(record, language, name)[1] + rest.format(digits)
    assert 'number' in check(Text(fixed.title, body, fixed.actions), record, language, name=name, known_names=KNOWN)


@pytest.mark.parametrize('language,rest', [
    ('zh', '今晚早点走或者打车。'), ('zh', '明天一早再确认。'), ('en', ' Take a taxi tonight.'),
    ('en', ' Check again tomorrow morning.')])
def test_a_relative_time_after_the_first_sentence_of_a_last_service_card_is_refused(language, rest):
    now, records = a3_records()
    record, name = records['night_unverified' if language == 'en' else 'line_zh'], '后海' if language == 'zh' else 'Houhai'
    fixed = template(record, language, name=name, now=now)
    body = rt._last_service_parts(record, language, name)[1] + rest
    assert 'number' in check(Text(fixed.title, body, fixed.actions), record, language, name=name, known_names=KNOWN)
