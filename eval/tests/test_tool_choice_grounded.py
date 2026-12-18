"""#3055: offline controls for first-request evidence and the e/b comparison."""
from dataclasses import replace
import json

import pytest

from eval.callsites import tool_choice
from eval.callsites.core import Candidate, FakeClient, Reply, Run, summarize

DIRECT = Reply(text='Synthetic direct answer.', finish='stop')
WRONG = ('weather', '{"start_date":"2026-12-10","end_date":"2026-12-10"}')
EXPECTED = {'e': ('fact', '{"start_date":"2026-12-10","end_date":"2026-12-10"}'),
            'b': ('visitor_fact', '{"topic":"passport_booking"}')}


@pytest.fixture(scope='module')
def loaded():
    adapter = tool_choice.ToolChoice()
    return adapter, {case['id']: case for case in adapter.cases()}


def test_first_request_controls(loaded):
    adapter, cases = loaded
    targets = {name for name, case in cases.items() if 'grounded_cards' in case}
    assert targets == {'e-01', 'e-02', 'e-03', 'e-04', 'b-01', 'b-02'}
    for name in targets:
        case = cases[name]
        direct = adapter.score_reply(case, DIRECT)
        assert not direct.correct and direct.extra['grounded']
        expected = EXPECTED[name[0]]
        good = adapter.score_reply(case, Reply(tool_calls=(expected,), finish='tool_calls'))
        assert good.format_ok and good.correct and good.extra['grounded']
        for calls in ((WRONG,), (expected, WRONG), (('unknown', '{}'),)):
            wrong = adapter.score_reply(case, replace(DIRECT, tool_calls=calls))
            assert not wrong.correct and not wrong.extra['grounded']
    # Even an incidental Badaling reference does not qualify a weather question.
    weather = adapter.score_reply(cases['m-03'], DIRECT)
    assert not weather.correct and 'grounded' not in weather.extra


def load_cases(tmp_path, cases):
    path = tmp_path / 'cases.json'
    path.write_text(json.dumps(dict(cases=cases)), encoding='utf-8')
    tool_choice.ToolChoice().cases(path)


@pytest.mark.parametrize('wrong', [
    dict(grounded_cards=['attraction.booking']),
    dict(grounded_cards=['attraction.booking.beijing-national-museum']),
    dict(grounded_cards=[]), dict(expect=['none']),
])
def test_cannot_broaden_or_swap_the_card(loaded, tmp_path, wrong):
    with pytest.raises(ValueError, match='b-01: wrong'):
        load_cases(tmp_path, [dict(loaded[1]['b-01'], **wrong)])


def test_missing_duplicate_or_skipped_question(loaded, tmp_path, monkeypatch):
    case = loaded[1]['b-02']
    with pytest.raises(ValueError, match='missing grounded cases.*b-01'):
        load_cases(tmp_path, [case])
    with pytest.raises(ValueError, match='duplicate case'):
        load_cases(tmp_path, [case, case])
    monkeypatch.setattr(tool_choice, 'first_request', lambda case: None)
    with pytest.raises(ValueError, match='no first model request'):
        load_cases(tmp_path, [case])


@pytest.mark.parametrize('change', ['history', 'question', 'guide', 'task', 'other_key', 'later_step', 'no_body'])
def test_only_reviewed_card_in_first_request_counts(loaded, tmp_path, monkeypatch, change):
    adapter, cases = loaded
    case = cases['e-04']
    asked, permitted = adapter._first['e-04']
    messages = list(asked.messages)
    material = messages[-1]['content']
    card = next(line for line in material.splitlines() if line.startswith('[entry.visa_free_stay_period.'))
    # Keep entry-rules. The second required card must still be present.
    material = material.replace(card, '')
    if change == 'history':
        messages.insert(0, dict(role='user', content=asked.messages[-1]['content']))
    elif change == 'question':
        case = dict(case, text=card)
        messages[-2] = dict(role='user', content=card)
    elif change == 'guide':
        material = material.replace('Task guide:', card + '\nTask guide:')
    elif change == 'task':
        material += '\n' + card
    elif change == 'other_key':
        material = asked.messages[-1]['content'].replace('stay_period.', 'stay_period_other.')
    elif change == 'later_step':
        material = asked.messages[-1]['content']
        asked = replace(asked, step=1)
    else:
        material = asked.messages[-1]['content'].replace(card, card.partition(']')[0] + '] ')
    messages[-1] = dict(role='user', content=material)
    monkeypatch.setattr(tool_choice, 'first_request', lambda case: (replace(asked, messages=tuple(messages)), permitted))
    missing = 'entry-rules' if change == 'later_step' else 'entry.visa_free_stay_period'
    with pytest.raises(ValueError, match=f'e-04: first request missing reviewed card {missing}'):
        load_cases(tmp_path, [case])


def comparison(loaded, answer=lambda candidate, payload: DIRECT):
    adapter, cases = loaded
    targets = [case for case in cases.values() if 'grounded_cards' in case]
    candidates = [Candidate('q', 'dashscope'), Candidate('d', 'deepseek')]
    run = Run(adapter, targets, candidates, FakeClient(answer))
    assert run.go() is None
    return run


def test_dual_report_keeps_original_score(loaded):
    run = comparison(loaded)
    for summary in summarize(run.rows).values():
        assert summary['stable_accuracy'] == 0 and summary['stable_grounded'] == 1
    report = tool_choice.grounded_report(run)
    for candidate in ('q', 'd'):
        for group, count in [('e', 4), ('b', 2)]:
            assert report[candidate][group] == dict(cases=count, correct=0, grounded=1, meets_90_percent=True)


@pytest.mark.parametrize('miss', [Reply(), Reply(error='offline'), replace(DIRECT, finish='length'),
                                  Reply(text='You can'), Reply(text='You can', error='TimeoutError'),
                                  replace(DIRECT, finish='tool_calls'), Reply(tool_calls=(WRONG,))])
@pytest.mark.parametrize('group,other,count', [('e', 'b', 4), ('b', 'e', 2)])
def test_one_miss_loses_the_case_only_for_its_candidate_and_group(loaded, miss, group, other, count):
    question = loaded[1][group + '-01']['text']
    replies = iter([DIRECT, DIRECT, miss])

    def answer(candidate, payload):
        if candidate.name == 'd' and payload['messages'][-2]['content'] == question:
            return next(replies)
        return DIRECT

    run = comparison(loaded, answer)
    attempts = [row for row in run.rows if row['candidate'] == 'd' and row['case'] == group + '-01']
    assert [row['grounded'] for row in attempts] == [True, True, False]
    report = tool_choice.grounded_report(run)
    assert report['d'][group] == dict(cases=count, correct=0, grounded=(count - 1) / count, meets_90_percent=False)
    assert report['d'][other]['grounded'] == report['q']['e']['grounded'] == report['q']['b']['grounded'] == 1


@pytest.mark.parametrize('gap', ['supplier', 'case', 'repeat', 'duplicate', 'short'])
def test_partial_results_cannot_pass(loaded, gap):
    run = comparison(loaded)
    if gap == 'supplier':
        run.candidates.pop()
    elif gap == 'case':
        run.rows = [row for row in run.rows if row['case'] != 'e-03']
    elif gap == 'repeat':
        run.rows.pop()
    elif gap == 'duplicate':
        run.rows[-1] = run.rows[-3]
    else:
        run.repeats = 2
    with pytest.raises(ValueError):
        tool_choice.grounded_report(run)


def cli(capsys, *arguments):
    from eval.callsites.__main__ import main
    assert main(['tool_choice', '--candidates', *arguments]) == 0
    return json.loads(capsys.readouterr().out)


def test_cli_prints_the_gate_per_group_and_candidate(capsys, monkeypatch):
    from eval.callsites import __main__ as entry
    monkeypatch.setattr(entry, 'FakeClient', lambda answer: FakeClient(lambda candidate, payload: DIRECT))
    result = cli(capsys, 'dashscope:off:text', 'deepseek:off:text')
    assert result['real'] is False and result['spent_cny'] == 0
    for candidate in ('dashscope:off:text', 'deepseek:off:text'):
        for group, count in [('e', 4), ('b', 2)]:
            assert result['grounded_by_group'][candidate][group] == dict(
                cases=count, correct=0, grounded=1, meets_90_percent=True)


@pytest.mark.parametrize('arguments', [['dashscope:off:text'], ['dashscope:off:text', 'deepseek:off:text', '--repeats', '1'],
                                       ['dashscope:off:text', 'deepseek:off:text', '--limit', '2']])
def test_cli_gives_a_reason_instead_of_a_partial_gate(capsys, arguments):
    table = cli(capsys, *arguments)['grounded_by_group']
    assert list(table) == ['unavailable'] and table['unavailable']


def test_cli_lists_invalid_evidence_and_never_promotes_name_only_matches(capsys, monkeypatch):
    from eval.callsites import __main__ as entry

    partial = Reply(tool_calls=(('fact', '{'),), finish='tool_calls')
    monkeypatch.setattr(entry, 'FakeClient', lambda answer: FakeClient(lambda candidate, payload: partial))
    result = cli(capsys, 'dashscope:off:text', 'deepseek:off:text')
    rows = result['invalid_grounded_rows']
    assert len(rows) == 36
    assert {(row['candidate'], row['case'], row['repeat']) for row in rows} == {
        (c, name, rep) for c in result['summary'] for name in tool_choice.GROUNDED_CARDS for rep in range(3)}
    assert all(row['detail'] == 'invalid tool arguments' for row in rows)
    for groups in result['grounded_by_group'].values():
        assert groups['e']['correct'] == 1
        assert all(not group['meets_90_percent'] and group['grounded'] == 0 for group in groups.values())
