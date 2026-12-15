"""Call point lio.reminder_text.1 (A-7 step 2, #2851): the adapter scores a model's card the way production would."""
import json

from eval.callsites import __main__ as cli
from eval.callsites.core import FakeClient, Reply, Run, parse_candidate, summarize
from eval.callsites.reminder_text import ReminderText


def test_forty_questions_five_records_a_kind_in_both_languages():
    cases = ReminderText().cases()
    assert len(cases) == 40
    assert {(c['record']['kind'], c['language']) for c in cases} == {
        (k, l) for k in ('booking_release', 'closed_day', 'last_service', 'weather_alert') for l in ('zh', 'en')}


def test_the_request_is_the_writers_own():
    adapter, case = ReminderText(), ReminderText().cases()[0]
    request = adapter.request(case)
    assert adapter.name == 'lio.reminder_text.1' and request['temperature'] == 0
    assert json.loads(request['messages'][0]['content'])['kind'] == case['record']['kind']


def test_a_restated_card_is_correct_and_a_promise_or_a_bad_object_is_not():
    adapter = ReminderText()
    case = next(c for c in adapter.cases() if c['id'] == 'closed-1-zh')
    good = adapter.score(case, json.dumps(dict(advice='请以官方为准，能换个日子就换。')))
    assert (good.format_ok, good.correct) == (True, True), good.detail
    promise = adapter.score(case, json.dumps(dict(advice='已为你改期。')))
    assert (promise.format_ok, promise.correct) == (True, False) and 'done_for_you' in promise.detail
    nothing = adapter.score(case, 'sure!')
    assert (nothing.format_ok, nothing.correct) == (False, False)


def test_an_offline_run_over_every_question_counts_format_failures_without_sending():
    run = Run(ReminderText(), ReminderText().cases(), [parse_candidate('deepseek:off')],
              FakeClient(lambda candidate, payload: Reply(text='{"nothing": true}', first_ms=1, total_ms=1)), repeats=1)
    assert run.go() is None
    assert len(run.rows) == 40 and not any(r['format_ok'] for r in run.rows)
    assert summarize(run.rows)


def test_the_cli_knows_the_call_point():
    assert cli.ADAPTERS['reminder_text'] is ReminderText
