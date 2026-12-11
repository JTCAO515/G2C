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
    fixed = template(c['record'], c['language'], name=c['name'], now=datetime.fromisoformat(c['now']))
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
    text = written(c, title='Last train on Dec 14 not checked',
                   body='You leave Houhai Bar Street at 22:30. We could not confirm the last train; check it or take '
                        'a taxi.', actions=(('review_change', 'Ask Lio how to adjust'), ('dismiss', 'Got it')))
    assert check(text, c['record'], 'en', **args(c)) == []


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
    ('last-unverified-1-zh', '你12月14日 22:30 从后海酒吧街出发，末班时间没核实，出发前确认或者打车。'),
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
    ('last-conflict-1-zh', '你22:50出发，离末班不到 20 分钟，早点走或者打车。'),
    ('last-conflict-1-en', 'Under 20 min before the last service. Leave earlier or take a taxi.'),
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
    ('last-unverified-1-zh', '你 22:30 出发后末班时间未确认，出发前查一下或者打车。'),   # the departure time next to "末班"
    ('last-unverified-1-en', 'You leave at 22:30 and the last train is not verified. Check it or take a taxi.'),
    ('last-conflict-1-zh', '离末班不到 20 分钟，早点走或者打车。'),
    ('last-conflict-1-en', 'You have under 20 min before the last service. Leave earlier or take a taxi.'),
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


_ZH_UNVERIFIED = '末班时间我们没有核实，请出发前自己确认。'
_EN_UNVERIFIED = ' We have not verified the last service.'
# (record, language, title or None for the template's, body, passes). night_past: leaves 00:30 on 15 Dec, last
# service 23:00 on 14 Dec; night_short: leaves 00:05 on 15 Dec, last service 00:15 on 15 Dec.
MISDATED = [
    ('night_past', 'zh', None, '你12月15日凌晨 00:30 从后海出发，末班 12月15日 23:00，那时已经没有车了。', False),
    ('night_past', 'en', None, 'You leave Houhai at 00:30 on 15 Dec, and the last service is at 23:00 on 15 Dec.', False),
    ('night_past', 'zh', '12月15日晚上出发时末班已过', '你12月15日凌晨 00:30 从后海出发，末班 23:00，那时已经没有车了。', False),
    ('night_past', 'en', '15 Dec evening: you leave after the last service',
     'You leave Houhai at 00:30 on 15 Dec, and the last service is at 23:00.', False),
    ('night_past', 'en', 'Evening of 15 Dec: you leave after the last service',
     'You leave Houhai at 00:30 on 15 Dec, and the last service is at 23:00.', False),
    ('night_past', 'zh', None, '你12月15日凌晨 00:30 从后海出发，末班 12月14日 23:00，那时已经没有车了。', True),
    ('night_past', 'en', None, 'You leave Houhai at 00:30 on 15 Dec, and the last service is at 23:00 on 14 Dec.', True),
    ('night_unverified', 'zh', None, '你12月14日 00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    ('night_unverified', 'zh', None, '你 00:30（12月14日）从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    ('night_unverified', 'zh', None, '你12月14日，00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai at 00:30 on 14 Dec.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai on Dec 14, 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai at 00:30, 14 Dec.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai on Dec 14, at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai on Dec. 14 at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'On 15 Dec you leave Houhai at 00:30 on 14 Dec.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai on Dec 15, at 00:30.' + _EN_UNVERIFIED, True),
    # A date standing on its own in the body goes back to the template, even a right one: dates stand only with their
    # time, as the template writes them.
    ('night_unverified', 'zh', None, '12月14日晚上的行程，你12月15日凌晨 00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    ('night_unverified', 'zh', None, '你12月15日 00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, True),
    ('night_short', 'zh', None, '你12月15日凌晨 00:05 从后海出发，末班 12月14日 00:15，留不出 20 分钟的余量。', False),
    ('night_short', 'en', None, 'You leave Houhai at 00:05 on 15 Dec, and the last service is at 00:15 on 14 Dec.', False),
    ('night_short', 'en', None, 'You leave Houhai at 00:05 on 15 Dec, and the last service is at 00:15 on 15 Dec.', True),
    ('unverified', 'zh', None, '你12月14日 22:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, True),
    ('unverified', 'en', None, 'You leave Houhai on 14 Dec, at 22:30.' + _EN_UNVERIFIED, True),
    ('line_zh', 'zh', None, '你12月14日 22:50 从后海出发，1号线末班 12月14日 23:00，留不出 20 分钟的余量。', True),
    # The template's own sentences with the wrong date: "Beijing time" takes no room.
    ('night_unverified', 'en', None, 'You leave Houhai at 00:30 Beijing time on 14 Dec by public transport.' + _EN_UNVERIFIED,
     False),
    ('night_past', 'en', None, 'You leave Houhai at 00:30 Beijing time on 15 Dec, and the last service is at 23:00 '
                               'Beijing time on 15 Dec.', False),
    ('night_short', 'en', None, 'You leave Houhai at 00:05 Beijing time on 15 Dec, and the last service is at 00:15 '
                                'Beijing time on 14 Dec.', False),
    ('night_unverified', 'zh', None, '你12月14日北京时间 00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    ('night_unverified', 'zh', None, '你12月14日北京时间00:30从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    # The gap is counted from the date's near end, whatever its length.
    ('night_unverified', 'en', None, '14 Dec: you leave at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'Dec 14: you leave at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, '2026-12-14: you leave at 00:30.' + _EN_UNVERIFIED, False),
    # "a.m." and "..." do not end the sentence; the next date at night or in the evening is not the night it means.
    ('night_unverified', 'en', None, 'You leave Houhai at 00:30 a.m. on 14 Dec.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'On 14 Dec... you leave at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'zh', None, '你12月15日的晚上 00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED, False),
    ('night_unverified', 'zh', '12月15日当天晚上：末班车未核实', '你12月15日凌晨 00:30 从后海出发，坐公共交通。' + _ZH_UNVERIFIED,
     False),
    ('night_unverified', 'en', None, 'You leave Houhai on 15 Dec at night, at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'You leave Houhai on 15 Dec in the evening, at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'On the evening of 14 Dec you leave Houhai at 00:30 on 15 Dec.' + _EN_UNVERIFIED, False),
    ('line_zh', 'zh', None, '12月14日晚上，你 22:50 从后海出发，1号线末班 23:00，留不出 20 分钟的余量。', False),
    ('line_zh', 'zh', None, '你12月14日晚上 22:50 从后海出发，1号线末班 23:00，留不出 20 分钟的余量。', True),
    # A date goes with the time next to it, not with one past another time.
    ('night_past', 'zh', None, '你12月15日凌晨 00:30 从后海出发，末班 23:00，那时已经没有车了。', True),
    ('night_past', 'zh', None, '你 00:30 从后海出发，末班 23:00（12月15日），那时已经没有车了。', False),
    # English with the date first and the place in between (review of 81039d679): the date is not next to its time.
    ('night_unverified', 'en', None, 'On 14 Dec, you leave Houhai at 00:30 by public transport.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'On 14 Dec you leave Houhai at 00:30 by public transport.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, '14 Dec: you leave Houhai at 00:30 by public transport.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'On 14 Dec, you will leave Houhai at 00:30.' + _EN_UNVERIFIED, False),
    ('night_unverified', 'en', None, 'On 2026-12-14, you take public transport and leave Houhai at 00:30.' + _EN_UNVERIFIED,
     False),
    ('night_unverified', 'en', None, 'On 14 Dec, you take public transport from Houhai at 00:30.' + _EN_UNVERIFIED, False),
    ('night_past', 'en', None, 'On 14 Dec, you leave Houhai at 00:30, after the last service at 23:00.', False),
    ('night_past', 'en', None, 'On 15 Dec, the last service from Houhai is at 23:00, before you leave at 00:30.', False),
    # Written as the template does, with the right dates: these pass.
    ('night_past', 'en', None, 'You leave Houhai at 00:30 on 15 Dec. Last train: 23:00.', True),
    ('night_past', 'zh', None, '末班 23:00，你12月15日凌晨 00:30 才出发。', True),
    ('night_past', 'en', None, 'You leave Houhai on 15 Dec at 00:30; the last service is at 23:00 on 14 Dec.', True),
]


@pytest.mark.parametrize('key,language,title,body,passes', MISDATED)
def test_a_written_text_puts_each_time_on_its_own_date(key, language, title, body, passes):
    """Each time of a last_service record is read with the date closest to it: a departure after midnight and a last
    service before 04:00 fall on the next date, the rest on the trip day. The next date is not an evening."""
    now, records = a3_records()
    record, name = records[key], '后海' if language == 'zh' else 'Houhai'
    fixed = template(record, language, name=name, now=now)
    reasons = check(Text(title or fixed.title, body, fixed.actions), record, language, name=name, known_names=KNOWN)
    assert (reasons == []) == passes, reasons
    assert passes or reasons == ['number']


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
