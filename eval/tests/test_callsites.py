"""#2650: the call point runner and the memory extraction adapter, offline (fake model only)."""
import json

import pytest

from eval.callsites import __main__ as cli
from eval.callsites.core import (Candidate, FakeClient, HttpClient, Ledger, Reply, Run, body, parse_candidate,
                                 summarize)
from eval.callsites.memory_extract import SCOPE, MemoryExtract, messages
from cj_memory_jobs import model_v2


def test_body_switches_thinking_and_output_per_supplier():
    request = dict(system='s', messages=[dict(role='user', content='u')], max_tokens=100)
    qwen = body(parse_candidate('dashscope'), request)
    assert qwen['enable_thinking'] is False and qwen['response_format'] == {'type': 'json_object'}
    assert qwen['messages'][0] == {'role': 'system', 'content': 's'} and qwen['max_tokens'] == 100
    low = body(parse_candidate('deepseek:low'), request)
    assert low['thinking'] == {'type': 'enabled'} and low['reasoning_effort'] == 'low' and low['max_tokens'] == 4196
    assert 'enable_thinking' not in low and low['model'] == 'deepseek-flash'
    off = body(parse_candidate('deepseek:off:text'), request)
    assert off['thinking'] == {'type': 'disabled'} and 'response_format' not in off
    with pytest.raises(ValueError):
        parse_candidate('openai:low')


def test_prices_are_the_ledgers_own():
    assert Candidate('q', 'dashscope').price() == (8, 27)
    assert Candidate('d', 'deepseek', 'low').price() == (20, 80)


def valid_output(case, slots):
    rows = messages(case)
    entries = [dict(subject='self', slot=slot, kind='preference', text=rows[-1].text[:20], extent='long_term',
                    occurred_at='unknown', evidence=[dict(ref=model_v2.reference(SCOPE, rows[-1]), quote=rows[-1].text[:10])])
               for slot in slots]
    return json.dumps(dict(version='MEMORY-EXTRACT@2', entries=entries), ensure_ascii=False)


def test_memory_adapter_uses_production_prompt_and_checks():
    adapter = MemoryExtract()
    cases = {case['id']: case for case in adapter.cases()}
    assert len(cases) >= 25 and any(not c['slots'] for c in cases.values()) and any(len(c['slots']) > 1 for c in cases.values())
    case = cases['pace-en']
    request = adapter.request(case)
    assert request['system'] == model_v2.SYSTEM
    data = json.loads(request['messages'][0]['content'])
    assert data['version'] == model_v2.DATA_VERSION and data['max_entries'] == 4 and data['subjects'] == ['self']
    assert data['messages'][0]['text'] == case['messages'][0]
    assert adapter.score(case, valid_output(case, ['travel.pace'])).correct is True
    wrong = adapter.score(case, valid_output(case, ['travel.budget']))
    assert wrong.format_ok and not wrong.correct
    forged = valid_output(case, ['travel.pace']).replace('message-v2:', 'message-v2:0')
    assert adapter.score(case, forged).format_ok is False
    assert adapter.score(case, valid_output(case, ['home.address'])).format_ok is False
    assert adapter.score(case, 'not json').format_ok is False


def test_run_counts_accuracy_format_empty_and_cost():
    adapter = MemoryExtract()
    case = next(c for c in adapter.cases() if c['id'] == 'pace-en')
    replies = iter([Reply(text=valid_output(case, ['travel.pace']), input_tokens=1000, output_tokens=100, first_ms=10, total_ms=50),
                    Reply(text='', finish='length', total_ms=90),
                    Reply(text='{"version":"x"}', input_tokens=1000, output_tokens=10, total_ms=40)])
    candidate = Candidate('d', 'deepseek', 'low')
    run = Run(adapter, [case], [candidate], FakeClient(lambda c, p: next(replies)), repeats=3)
    assert run.go() is None
    summary = summarize(run.rows)['d']
    assert summary['calls'] == 3 and summary['call_accuracy'] == round(1 / 3, 4) and summary['stable_accuracy'] == 0
    assert summary['empty'] == round(1 / 3, 4) and summary['format_failure'] == round(1 / 3, 4)
    assert summary['cost_cny'] == round((2000 * 20 + 110 * 80) / 1e7, 4)


def test_ledger_stops_before_the_ceiling_and_real_needs_one():
    adapter = MemoryExtract()
    cases = adapter.cases()[:3]
    sent = []
    client = FakeClient(lambda c, p: sent.append(1) or Reply(text='{}', input_tokens=10, output_tokens=10))
    run = Run(adapter, cases, [Candidate('d', 'deepseek', 'max')], client, repeats=1, ledger=Ledger(0.05))
    stopped = run.go()
    assert stopped and 'ceiling' in stopped and len(sent) < 3 and run.ledger.spent <= 0.05
    with pytest.raises(ValueError):
        Run(adapter, cases, [Candidate('d', 'deepseek')], HttpClient(), repeats=1)


def test_http_client_without_key_fails_the_row_without_sending(monkeypatch):
    monkeypatch.delenv('CJ_DEEPSEEK_API_KEY', raising=False)
    reply = HttpClient().send(Candidate('d', 'deepseek'), {})
    assert reply.error == 'missing CJ_DEEPSEEK_API_KEY'


def test_cli_offline_runs_end_to_end_and_real_needs_a_ceiling(capsys, tmp_path):
    out = tmp_path / 'rows.jsonl'
    assert cli.main(['memory_extract', '--candidates', 'dashscope', 'deepseek:low', '--repeats', '1', '--limit', '4',
                     '--out', str(out)]) == 0
    assert len(out.read_text().splitlines()) == 8
    assert json.loads(capsys.readouterr().out)['real'] is False
    with pytest.raises(SystemExit):
        cli.main(['memory_extract', '--candidates', 'deepseek', '--real'])
