"""A-7 (#2851): the card words of a reminder record, the fixed templates and the check every written text must pass."""
from datetime import datetime
import json
from pathlib import Path

import pytest

from cj_feasibility import reminder_text as rt
from cj_feasibility.reminder_text import Text, check, render, template

CASES = Path(__file__).resolve().parents[3] / 'eval' / 'callsites' / 'reminder_text_cases.v1.json'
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
    assert all(len(ids) >= 5 for ids in found.values())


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
    assert en.body.startswith('As of your trip when you last opened the app: tickets for your visit on Dec 19 open on '
                              'Dec 12 20:00 Beijing time.')
    assert en.actions == (('open_official', 'Official page'), ('set_reminder', 'Remind me'), ('dismiss', 'Got it'),
                          ('mute_kind', 'Not this kind again'))


def test_booking_card_after_the_moment_says_open_or_opening_soon():
    record = dict(case('booking-4-zh')['record'])   # fire_at null, opens 12-08 12:30
    assert template(record, 'zh', name='毛主席纪念堂', now=datetime.fromisoformat('2026-12-10T09:00+08:00')).body == \
        '现在已开放预约，请到官方渠道预约。'
    soon = template(record, 'zh', name='毛主席纪念堂', now=datetime.fromisoformat('2026-12-08T12:25+08:00'))
    assert soon.body == '北京时间 12:30 开放预约，请到官方渠道预约。'


def test_last_service_unverified_template_names_no_last_service_time():
    c = case('last-unverified-1-zh')
    fixed = template(c['record'], 'zh', name=c['name'])
    assert fixed.title == '12月14日晚上：末班车未核实'
    assert '末班时间我们没有核实' in fixed.body and '22:30' in fixed.body and '23:' not in fixed.body
    assert [a for a, _ in fixed.actions] == ['review_change', 'dismiss', 'mute_kind']


def test_last_service_conflict_template_names_the_line_and_the_spare_minutes():
    c = case('last-conflict-1-en')
    assert template(c['record'], 'en', name='Houhai').body == (
        'As of your trip when you last opened the app: you leave Houhai at 22:50 on Dec 14, and the last 1号线 service '
        'is at 23:00, without 20 minutes to spare. Leave earlier or take a taxi.')


def test_weather_template_quotes_the_official_wording_and_its_sender():
    c = case('weather-1-en')
    fixed = template(c['record'], 'en')
    assert fixed.title == 'Yellow rainstorm warning · Dec 11'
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
    ('closed-1-zh', '你12月14日要去中国科学技术馆，那天闭馆，开馆时间是 9:30。', 'number'),        # a fact not in the record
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
                        'a taxi.', actions=(('review_change', 'Other ways back'), ('dismiss', 'OK')))
    assert check(text, c['record'], 'en', **args(c)) == []


def test_shape_is_checked():
    c = case('closed-1-zh')
    assert check('not a text', c['record'], 'zh') == ['shape']
    assert 'shape' in check(written(c, title='闭馆\n提醒'), c['record'], 'zh', **args(c))
    assert 'action' in check(Text('a', 'b', [('dismiss', '知道了')]), c['record'], 'zh')


# --- render -------------------------------------------------------------------------------------------------------
def test_render_keeps_a_passing_text_and_falls_back_to_the_template():
    c = case('closed-1-zh')
    good = written(c, body='12月14日中国科学技术馆闭馆，换一天去吧。')
    assert render(c['record'], 'zh', name=c['name'], known_names=KNOWN, written=good) == (good, rt.MODEL)
    bad = written(c, body='已为你改到12月15日。')
    fixed = template(c['record'], 'zh', name=c['name'])
    assert render(c['record'], 'zh', name=c['name'], known_names=KNOWN, written=bad) == (fixed, rt.TEMPLATE)
    assert render(c['record'], 'zh', name=c['name']) == (fixed, rt.TEMPLATE)
    assert fixed.record('zh', rt.TEMPLATE) == {
        'language': 'zh', 'title': fixed.title, 'body': fixed.body, 'by': 'template',
        'actions': [{'action': a, 'label': label} for a, label in fixed.actions]}
