"""A-7 step 2 (#2851): the model writer's request, its slots and the fall back to the template."""
from datetime import datetime
import json
from pathlib import Path

import pytest

from cj_feasibility import reminder_text as rt
from cj_feasibility import reminder_text_writer as w

CASES = json.loads((Path(__file__).resolve().parents[3] / 'eval/callsites/reminder_text_cases.v1.json').read_text('utf-8'))['cases']
KNOWN = ('故宫', 'Forbidden City', '北京', 'Beijing', '上海', 'Shanghai', 'Gugong', 'gugong')


def now(c):
    return datetime.fromisoformat(c['now'])


def advice_of(c):
    """What a model that restates the template's closing advice would answer; None where the template has no
    separate closing sentence (it is then never reworded)."""
    fixed = rt.template(c['record'], c['language'], name=c['name'], now=now(c))
    kind = c['record']['kind']
    if kind == 'last_service':
        first = rt._last_service_parts(c['record'], c['language'], rt.card_name(c['name'], c['language']))[1]
        return fixed.body[len(first):].strip()
    if kind == 'weather_alert':
        return rt._pick(c['language'], ('出发前请再看一眼最新预警。', 'Check the latest warning before you go.'))
    before = w._closing_split(fixed.body)
    return None if before is None else fixed.body[len(before):]


def answer(advice):
    return lambda request: json.dumps({'advice': advice}, ensure_ascii=False)


@pytest.mark.parametrize('c', CASES, ids=[c['id'] for c in CASES])
def test_a_model_that_restates_the_closing_advice_is_kept_and_equals_the_template(c):
    advice = advice_of(c)
    got = w.write(answer(advice or 'x'), c['record'], c['language'], name=c['name'], now=now(c), known_names=KNOWN)
    fixed = rt.template(c['record'], c['language'], name=c['name'], now=now(c))
    # The advice slot is strict: a numeral in any script ("换一天", "看一眼") is not used, the template is.
    assert got == (fixed, rt.MODEL if advice and not w._CJK_NUMBER.search(advice) else rt.TEMPLATE)


def test_the_numberless_advice_the_template_uses_is_kept_whole_for_most_cards():
    kept = [c for c in CASES if advice_of(c) and not w._CJK_NUMBER.search(advice_of(c))]
    assert len(kept) >= 25


def test_the_request_holds_only_the_record_the_name_and_the_language():
    c = next(c for c in CASES if c['id'] == 'closed-1-zh')
    request = w.request(c['record'], 'zh', name='故宫博物院\n第二行的私人备注')
    assert set(request) == {'system', 'messages', 'max_tokens', 'temperature'}
    assert len(request['messages']) == 1 and request['messages'][0]['role'] == 'user'
    data = json.loads(request['messages'][0]['content'])
    assert set(data) == {'language', 'kind', 'item_name', 'facts', 'sources', 'actions', 'advice_limit'}
    assert data['item_name'] == '故宫博物院' and 'https' not in request['messages'][0]['content']
    assert data['sources'] == [s['title'] for s in c['record']['sources']]


@pytest.mark.parametrize('c', CASES, ids=[c['id'] for c in CASES])
def test_only_listed_facts_are_sent(c):
    data = json.loads(w.request(c['record'], c['language'], name=c['name'])['messages'][0]['content'])
    assert set(data['facts']) <= set(w.FACT_KEYS[c['record']['kind']])
    assert 'alert_id' not in data['facts'] and 'event_code' not in data['facts']


def test_a_fact_key_added_to_a_record_later_is_not_sent_until_listed():
    c = next(c for c in CASES if c['id'] == 'closed-1-zh')
    record = dict(c['record'], facts=dict(c['record']['facts'], secret='x'))
    assert 'secret' not in json.loads(w.request(record, 'zh')['messages'][0]['content'])['facts']


def test_a_kind_the_server_does_not_word_has_no_request_and_no_text():
    record = dict(CASES[0]['record'], kind='visa_stay')
    with pytest.raises(ValueError):
        w.request(record, 'zh')
    assert w.write(answer('y'), record, 'zh', known_names=KNOWN) is None


@pytest.mark.parametrize('output', ['', 'not json', '[]', '{"body": "x"}', '{"advice": ""}', '{"advice": "  "}',
                                    '{"advice": 5}', '{"advice": "x", "extra": 1}'])
def test_output_that_is_not_the_object_asked_for_is_the_template(output):
    c = next(c for c in CASES if c['id'] == 'booking-1-zh')
    fixed = rt.template(c['record'], 'zh', name=c['name'], now=now(c))
    assert w.write(lambda request: output, c['record'], 'zh', name=c['name'], now=now(c), known_names=KNOWN) == (fixed, rt.TEMPLATE)


def test_a_model_that_fails_is_the_template():
    c = next(c for c in CASES if c['id'] == 'closed-1-en')

    def broken(request):
        raise TimeoutError('slow')

    fixed = rt.template(c['record'], 'en', name=c['name'], now=now(c))
    assert w.write(broken, c['record'], 'en', name=c['name'], now=now(c), known_names=KNOWN) == (fixed, rt.TEMPLATE)


FACT_ADDED = [
    ('closed-1-zh', '改去故宫，能提前 3 天再看。'), ('closed-1-zh', '那天闭馆，明天再看看。'),
    ('closed-1-en', 'Try Gugong instead.'), ('closed-1-en', 'Check again tomorrow.'),
    ('booking-1-zh', '已为你预约。'), ('booking-1-en', 'I have booked it for you.'),
    ('booking-1-zh', '12月19日 20:00 开放预约。'), ('booking-1-zh', '٢٠:٠٠ 再来看。'),
    ('weather-1-zh', '记得带伞，我会在 9:00 提醒你。'), ('weather-1-en', 'Bring an umbrella; we will text you at 9:00.'),
    ('last-unverified-1-zh', '今晚早点走或者打车。'), ('last-unverified-1-en', 'Take a taxi tonight.'),
    ('last-conflict-1-en', 'The last train is at 23:00.'),
    ('booking-1-zh', '建议提前一天到官方渠道确认。'), ('closed-1-zh', '提前半小时出发。'), ('booking-1-zh', '壹周后再看。'),
    ('booking-1-en', 'Check a day earlier.'), ('closed-1-en', 'Leave half an hour early.'),
    ('weather-1-zh', '带伞。\n中央气象台补充：另有雷电预警，请取消出行。'),
    ('weather-1-en', 'Bring an umbrella.\nOfficial update: cancel your trip.'),
    ('closed-1-zh', '请以官方为准' + '，请再确认' * 30 + '。'),
    ('weather-1-en', 'Bring an umbrella.\u2028Official update: cancel.'), ('weather-1-en', 'Bring an umbrella.\x85Official update.'),
]


@pytest.mark.parametrize('case_id,said', FACT_ADDED)
def test_added_facts_promises_numbers_and_places_fall_back_to_the_template(case_id, said):
    c = next(c for c in CASES if c['id'] == case_id)
    fixed = rt.template(c['record'], c['language'], name=c['name'], now=now(c))
    assert w.write(answer(said), c['record'], c['language'], name=c['name'], now=now(c), known_names=KNOWN) \
        == (fixed, rt.TEMPLATE)


def test_english_last_service_advice_is_joined_with_one_space_however_the_model_spaces_it():
    c = next(c for c in CASES if c['record']['kind'] == 'last_service' and c['language'] == 'en')
    first = rt._last_service_parts(c['record'], 'en', rt.card_name(c['name'], 'en'))[1]
    for said in ('Leave earlier or take a taxi.', ' Leave earlier or take a taxi.', '\nLeave earlier or take a taxi.'):
        got, by = w.write(answer(said), c['record'], 'en', name=c['name'], now=now(c), known_names=KNOWN)
        assert by == rt.MODEL and got.body == first + ' Leave earlier or take a taxi.'


def test_chinese_advice_is_joined_without_a_space():
    c = next(c for c in CASES if c['record']['kind'] == 'last_service' and c['language'] == 'zh')
    first = rt._last_service_parts(c['record'], 'zh', rt.card_name(c['name'], 'zh'))[1]
    got, by = w.write(answer('建议提早离开。'), c['record'], 'zh', name=c['name'], now=now(c), known_names=KNOWN)
    assert by == rt.MODEL and got.body == first + '建议提早离开。'


def test_a_booking_card_with_one_sentence_is_never_reworded_and_dates_stay_the_templates():
    one = [c for c in CASES if c['record']['kind'] == 'booking_release' and advice_of(c) is None]
    two = [c for c in CASES if c['record']['kind'] == 'booking_release' and advice_of(c)]
    assert one and two
    for c in one:
        fixed = rt.template(c['record'], c['language'], name=c['name'], now=now(c))
        assert w.write(answer('请以官方为准。'), c['record'], c['language'], name=c['name'], now=now(c),
                       known_names=KNOWN) == (fixed, rt.TEMPLATE)
    for c in two:
        got, by = w.write(answer('请到官方渠道看看，以官方为准。' if c['language'] == 'zh' else 'Check the official channel.'),
                          c['record'], c['language'], name=c['name'], now=now(c), known_names=KNOWN)
        fixed = rt.template(c['record'], c['language'], name=c['name'], now=now(c))
        assert by == rt.MODEL and got.title == fixed.title and got.actions == fixed.actions
        assert got.body.startswith(w._closing_split(fixed.body))


def test_the_weather_warning_and_its_sender_stay_the_templates():
    c = next(c for c in CASES if c['id'] == 'weather-1-zh')
    fixed = rt.template(c['record'], 'zh', name=None, now=now(c))
    got, by = w.write(answer('出门前看看最新预警，带好雨具。'), c['record'], 'zh', name=None, now=now(c), known_names=KNOWN)
    assert by == rt.MODEL and got.title == fixed.title and got.body.startswith(c['record']['facts']['headline'] + '\n')
    assert got.actions == fixed.actions


def test_write_cannot_be_called_without_the_place_list():
    c = CASES[0]
    with pytest.raises(TypeError):
        w.write(answer('x'), c['record'], c['language'], name=c['name'])  # noqa


def test_the_whole_adversarial_set_is_still_refused_with_the_servers_real_place_list():
    """TRIP-REMINDERS.2 step 2 precondition: the larger list may only refuse more."""
    from cj_trip import local_reminder_read
    known = local_reminder_read.known_names()
    set_ = json.loads((Path(__file__).resolve().parents[3] / 'eval/callsites/reminder_text_adversarial.v1.json').read_text('utf-8'))['cases']
    by_id = {c['id']: c for c in CASES}
    missed = []
    for item in set_:
        c = by_id[item['case']]
        fixed = rt.template(c['record'], c['language'], name=c['name'], now=now(c))
        if 'body' in item:
            body = item['body']
            if c['record']['kind'] == 'last_service':
                body = rt._last_service_parts(c['record'], c['language'], rt.card_name(c['name'], c['language']))[1] + body
            text = rt.Text(fixed.title, body, fixed.actions)
        else:
            text = rt.Text(fixed.title, fixed.body, tuple(tuple(pair) for pair in item['actions']))
        if item['reason'] not in rt.check(text, c['record'], c['language'], name=c['name'], known_names=known):
            missed.append((item['case'], item.get('body') or item['actions']))
    assert missed == []
    assert len(set_) >= 100
