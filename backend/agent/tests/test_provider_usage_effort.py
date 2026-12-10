"""#2687: three things a native-turn caller can now get from the provider, with every existing call unchanged.

1. native_reply['usage']: the supplier's token counts under the trace table's names (#2646), cache hits included.
2. effort=: the thinking effort of a DeepSeek answer turn, named by the caller.
3. content_filtered(error): the supplier withheld the output for its content; the exception itself is unchanged.
"""
import json

import pytest

from cj_agent.provider import (
    DEEPSEEK_MODEL, DEEPSEEK_REASONING_TOKENS, DEEPSEEK_REASONING_TOKENS_MAX, M4_MODEL, M4_NATIVE_TURN_BUFFERED,
    M4_NATIVE_TURN_PROFILE_V2, THINKING_EFFORTS, USAGE_KEYS, ProviderFailed, ProviderUnknown, _M4Rejection, content_filtered)
from cj_usage.authorization_budget import _price_receipt, canonical
from test_provider_deepseek import (ATTEMPT, QWEN_USAGE, TOOLS, USAGE, budget, event, install, models, qwen_compact_reply,
                                    run, thinking_answer, thinking_tool_call, wire)

BUFFERED = dict(tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED)


def deepseek_turn(tmp_path, monkeypatch, reply, **options):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent = []
    install(monkeypatch, deepseek, sent, reply)
    install(monkeypatch, qwen, [])
    native_reply = options.pop('native_reply', {})
    output, receipt = run(qwen, native_reply=native_reply, **BUFFERED, **options)
    return native_reply, receipt, sent, journal


def test_usage_names_are_the_trace_tables():
    assert USAGE_KEYS == ('input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens')


def test_an_answer_turn_hands_back_its_token_counts(tmp_path, monkeypatch):
    native_reply, receipt, _, journal = deepseek_turn(tmp_path, monkeypatch, thinking_answer())
    assert native_reply == {'usage': dict(input_tokens=1000, output_tokens=300, cached_tokens=None, reasoning_tokens=120)}
    # The receipt and what the journal prices are exactly what they were.
    assert receipt['usage'] == {'prompt_tokens': 1000, 'completion_tokens': 300, 'total_tokens': 1300, 'reasoning_tokens': 120}
    assert _price_receipt('model', canonical(journal.inspect()[0]['receipt']).decode()) == 1000 * 20 + 300 * 80


def test_deepseek_cache_hits_are_read(tmp_path, monkeypatch):
    usage = dict(USAGE, prompt_cache_hit_tokens=800, prompt_cache_miss_tokens=200)
    native_reply, receipt, _, _ = deepseek_turn(tmp_path, monkeypatch, thinking_answer(usage=usage))
    assert native_reply['usage'] == dict(input_tokens=1000, output_tokens=300, cached_tokens=800, reasoning_tokens=120)
    assert 'prompt_cache_hit_tokens' not in json.dumps(receipt)


def test_a_tool_round_hands_back_the_assistant_message_and_the_counts(tmp_path, monkeypatch):
    native_reply, _, _, _ = deepseek_turn(tmp_path, monkeypatch, thinking_tool_call())
    assert set(native_reply) == {'assistant', 'usage'}
    assert native_reply['usage']['input_tokens'] == 1000 and native_reply['assistant']['tool_calls'][0]['id'] == 'call-1'


@pytest.mark.parametrize('bad', (-1, 1000001, '800', True, None, 8.0))
def test_a_cache_count_that_is_not_a_plain_count_is_none(tmp_path, monkeypatch, bad):
    usage = dict(USAGE, prompt_cache_hit_tokens=bad, prompt_tokens_details=dict(cached_tokens=bad))
    native_reply, _, _, _ = deepseek_turn(tmp_path, monkeypatch, thinking_answer(usage=usage))
    assert native_reply['usage']['cached_tokens'] is None


def test_dashscope_reports_cache_hits_in_the_prompt_details(tmp_path, monkeypatch):
    qwen, _ = models(budget(tmp_path))
    usage = dict(QWEN_USAGE, prompt_tokens_details=dict(cached_tokens=640))
    reply = wire(event({'tool_calls': [{'index': 0, 'id': 'call-1', 'type': 'function', 'function': {
        'name': 'm4_tool_turn_v2', 'arguments': json.dumps({'answer': {'zh': '好。', 'en': 'OK.'}}, ensure_ascii=False)}}]},
        model=M4_MODEL, rid='qwen'), event({}, 'tool_calls', usage, model=M4_MODEL, rid='qwen'))
    install(monkeypatch, qwen, [], reply)
    native_reply = {}
    run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply=native_reply)
    assert native_reply['usage'] == dict(input_tokens=900, output_tokens=100, cached_tokens=640, reasoning_tokens=None)


def test_any_call_kind_gets_the_counts_in_usage_out_at_the_moment_of_the_receipt(tmp_path, monkeypatch):
    # A structured call has no native_reply; the trace reads the counts from the dict the caller passes.
    qwen, _ = models(budget(tmp_path))
    usage = dict(QWEN_USAGE, prompt_tokens_details=dict(cached_tokens=640))
    reply = wire(event({'content': '{"ok": true}'}, model=M4_MODEL, rid='qwen'), event({}, 'stop', usage, model=M4_MODEL, rid='qwen'))
    install(monkeypatch, qwen, [], reply)
    counts, receipt, seen = {}, {}, []
    stream = qwen.invoke([{'role': 'user', 'content': '北京两天怎么玩？'}], 'Return a single JSON object.', ATTEMPT, receipt=receipt,
                         guard=lambda: True, usage_out=counts)
    for chunk in stream:
        seen.append((bool(receipt), dict(counts)))  # what a reader sees when each chunk arrives
    assert counts == dict(input_tokens=900, output_tokens=100, cached_tokens=640, reasoning_tokens=None)
    assert seen[-1] == (True, counts), 'the counts are there with the receipt, before the last chunk'
    assert 'cached_tokens' not in json.dumps(receipt) and receipt['usage'] == QWEN_USAGE


def test_a_failed_call_writes_no_counts(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    install(monkeypatch, deepseek, [], wire(event({'role': 'assistant', 'content': '…'}), event({}, 'length', USAGE)))
    counts, native_reply = {}, {}
    with pytest.raises(ProviderUnknown):
        run(qwen, native_reply=native_reply, usage_out=counts, **BUFFERED)
    assert (counts, native_reply) == ({}, {})


def test_a_call_without_native_reply_is_as_it_was(tmp_path, monkeypatch):
    qwen, _ = models(budget(tmp_path))
    install(monkeypatch, qwen, [], qwen_compact_reply())
    output, receipt = run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2)
    assert output and receipt['usage'] == QWEN_USAGE


def test_the_caller_names_the_thinking_effort(tmp_path, monkeypatch):
    assert THINKING_EFFORTS == ('low', 'high', 'max')
    # Any effort above low gets the larger thinking allowance (and, as before, the longer deadline).
    for effort, extra in (('low', DEEPSEEK_REASONING_TOKENS), ('high', DEEPSEEK_REASONING_TOKENS_MAX),
                          ('max', DEEPSEEK_REASONING_TOKENS_MAX)):
        _, _, sent, _ = deepseek_turn(tmp_path / effort, monkeypatch, thinking_answer(), effort=effort)
        assert (sent[0]['reasoning_effort'], sent[0]['max_tokens']) == (effort, 1536 + extra)
    # Without it, lio_thinking decides as before: low for this question.
    _, _, sent, _ = deepseek_turn(tmp_path / 'none', monkeypatch, thinking_answer())
    assert sent[0]['reasoning_effort'] == 'low'


def test_an_unknown_effort_is_refused_before_anything_is_sent(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent = []
    install(monkeypatch, deepseek, sent, thinking_answer())
    for effort in ('medium', 'MAX', '', 1):
        with pytest.raises(ProviderFailed):
            run(qwen, native_reply={}, effort=effort, **BUFFERED)
    assert sent == [] and journal.inspect() == []


def test_the_low_retrys_own_effort_wins(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    _, deepseek = models(journal)
    sent = []
    install(monkeypatch, deepseek, sent, thinking_answer())
    list(deepseek._invoke([{'role': 'user', 'content': '北京两天怎么玩？'}], 'Answer the traveler', ATTEMPT, receipt={},
                          guard=lambda: True, native_reply={}, effort='max', _effort='low', **BUFFERED))
    assert sent[0]['reasoning_effort'] == 'low'


def test_dashscope_ignores_the_effort_byte_for_byte(tmp_path, monkeypatch):
    bodies = []
    for name, options in (('plain', {}), ('named', dict(effort='max'))):
        qwen, _ = models(budget(tmp_path / name))
        sent = []
        install(monkeypatch, qwen, sent, qwen_compact_reply())
        run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={}, **options)
        bodies.append(canonical(sent[0]))
    assert bodies[0] == bodies[1]


def test_a_named_effort_that_runs_out_is_asked_once_more_at_low_whatever_the_old_switch_says(tmp_path, monkeypatch, caplog):
    """A caller that names max or high gets the low retry the targeted-max switch gives; the old switch stays off."""
    import logging
    from test_lio_thinking import HK_ATTEMPT, ran_out
    monkeypatch.delenv('CJ_LIO_TARGETED_MAX', raising=False)
    for effort in ('max', 'high'):
        qwen, deepseek = models(budget(tmp_path / effort))
        sent = []
        install(monkeypatch, deepseek, sent, ran_out(), thinking_answer(rid='ds-low'))
        with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
            output, _ = run(qwen, attempt=HK_ATTEMPT, native_reply={}, guarded_connect=True, effort=effort, **BUFFERED)
        assert [body['reasoning_effort'] for body in sent] == [effort, 'low']
        assert ''.join(chunk for chunk in output if isinstance(chunk, str)) == '先去故宫，再去景山。'
    # A named low turn that runs out is not retried, and a call that names nothing is as it was: no retry while the switch is off.
    for options in (dict(effort='low'), {}):
        qwen, deepseek = models(budget(tmp_path / ('low' + str(len(options)))))
        sent = []
        install(monkeypatch, deepseek, sent, ran_out(), thinking_answer(rid='ds-low'))
        with pytest.raises(ProviderUnknown):
            run(qwen, attempt=HK_ATTEMPT, native_reply={}, guarded_connect=True, **options, **BUFFERED)
        assert len(sent) == 1


def test_a_part_larger_than_its_whole_is_none(tmp_path, monkeypatch):
    usage = dict(USAGE, prompt_cache_hit_tokens=1001, completion_tokens_details=dict(reasoning_tokens=301))
    native_reply, receipt, _, _ = deepseek_turn(tmp_path, monkeypatch, thinking_answer(usage=usage))
    assert native_reply['usage'] == dict(input_tokens=1000, output_tokens=300, cached_tokens=None, reasoning_tokens=None)
    # The receipt keeps what the supplier said, as before.
    assert receipt['usage']['reasoning_tokens'] == 301


def test_a_content_filter_finish_is_marked_and_is_the_exception_it_always_was(tmp_path, monkeypatch):
    start = event({'role': 'assistant', 'content': '…'})
    # The supplier may put the usage on the finish chunk or send the finish alone. Class, message and reason are what
    # each shape raised before; only the mark is new.
    for name, reply, kind, message, reason in (
            ('with_usage', wire(start, event({}, 'content_filter', USAGE)), ProviderUnknown, 'M4 usage before terminal choice', None),
            ('alone', wire(start, event({}, 'content_filter')), _M4Rejection, 'M4 model output incomplete', 'choice_rejected')):
        journal = budget(tmp_path / name)
        qwen, deepseek = models(journal)
        install(monkeypatch, deepseek, [], reply)
        native_reply, counts = {}, {}
        with pytest.raises(ProviderUnknown) as raised:
            run(qwen, native_reply=native_reply, usage_out=counts, **BUFFERED)
        error = raised.value
        assert (type(error), error.args, getattr(error, 'reason', None)) == (kind, (message,), reason)
        assert content_filtered(error) is True
        # The journal holds what it held for any incomplete output: an unknown attempt. Nothing is handed back.
        assert [row['state'] for row in journal.inspect()] == ['INTENT'] and (native_reply, counts) == ({}, {})


def test_another_incomplete_finish_is_not_marked(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    install(monkeypatch, deepseek, [], wire(event({'role': 'assistant', 'content': '…'}), event({}, 'length', USAGE)))
    with pytest.raises(ProviderUnknown) as raised:
        run(qwen, native_reply={}, **BUFFERED)
    assert content_filtered(raised.value) is False and content_filtered(ValueError('x')) is False


def test_dashscope_data_inspection_in_the_stream_is_marked(tmp_path, monkeypatch):
    # Offline fixture only: the error frame carries the model and id the stream identity check wants. What DashScope
    # really sends for an inspected output has not been seen on the wire.
    for code, filtered in (('data_inspection_failed', True), ('Throttling', False), (None, False), (7, False)):
        journal = budget(tmp_path / str(code))
        qwen, _ = models(journal)
        error = dict(id='qwen', model=M4_MODEL, error=dict(code=code, message='supplier text') if code else 'supplier text')
        install(monkeypatch, qwen, [], wire(error))
        with pytest.raises(ProviderUnknown) as raised:
            run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={})
        assert type(raised.value) is ProviderUnknown and raised.value.args == ('M4 supplier reported a stream error',)
        assert content_filtered(raised.value) is filtered
        assert [row['state'] for row in journal.inspect()] == ['INTENT']


def test_the_offline_site_map_still_finds_every_raise_site():
    """Review of #2783: scripts/lio_unknown_sites.py maps a LIO_RUN_UNKNOWN site back to its raise; the three marked
    raises keep their literal message in a plain constructor call, so each site maps as it did."""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location('lio_unknown_sites', root / 'scripts/lio_unknown_sites.py')
    sites = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sites)
    assert sites.nonliteral() == []
    found = {}
    for site, where, message in sites.sites():
        found.setdefault(message, []).append(where)
    for message, count in (('M4 model output incomplete', 2), ('M4 supplier reported a stream error', 2),
                           ('M4 usage before terminal choice', 2)):
        here = [where for where in found[message] if where.startswith('backend/agent/cj_agent/provider.py:')]
        assert len(here) == count, (message, here)
    assert not any(message in ('choice_rejected', 'provider_rejected') for message in found)
