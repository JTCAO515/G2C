"""DeepSeek Flash for STREAM@2 answer turns only (#2299 option A), offline with synthetic SSE."""
from contextlib import contextmanager
from datetime import datetime, timezone
import asyncio
import json

import pytest

from cj_agent.lio_intake_optional_schema import response_format as intake_format
from cj_agent.provider import (
    DEEPSEEK_BASE, DEEPSEEK_MODEL, DEEPSEEK_REASONING_TOKENS, M4_BASE, M4_MODEL, M4_NATIVE_TURN_BUFFERED,
    DEEPSEEK_REASONING_CHARS, M4_NATIVE_TURN_PROFILE_V2, M4_NATIVE_TURN_STREAM, M4_SUPPLIERS, M4_TURN_FUNCTION_V2,
    _M4_REQUEST_SENT, DashScopeConfig, MeteredDashScopeProvider, ProviderFailed, ProviderUnknown, _m4_wire)
from cj_usage.authorization_budget import AuthorizationBudget, _price_receipt, canonical

QWEN_KEY = 'sk-synthetic-qwen-not-real'
DS_KEY = 'sk-synthetic-deepseek-not-real'
TOOLS = [{'type': 'function', 'function': {'name': 'fact', 'description': 'Test-only source',
          'parameters': {'type': 'object', 'properties': {'topic': {'type': 'string', 'minLength': 1, 'maxLength': 9}},
                         'required': ['topic'], 'additionalProperties': False}}}]
ATTEMPT = 'g2c1-' + 'a' * 32 + '-' + 'b' * 32
ANSWER = {'zh': '先去故宫，再去景山。', 'en': 'See the Palace Museum, then Jingshan.'}
USAGE = {'prompt_tokens': 1000, 'completion_tokens': 300, 'total_tokens': 1300,
         'completion_tokens_details': {'reasoning_tokens': 120}}
QWEN_USAGE = {'prompt_tokens': 900, 'completion_tokens': 100, 'total_tokens': 1000}


def budget(tmp_path):
    return AuthorizationBudget(tmp_path, clock=lambda: datetime(2026, 11, 4, tzinfo=timezone.utc))


def models(journal):
    deepseek = MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, DS_KEY, max_output_tokens=1536),
                                        journal)
    qwen = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY, max_output_tokens=1536), journal,
                                    answer=deepseek)
    return qwen, deepseek


def wire(*events, done=True):
    raw = b''.join(('data: ' + json.dumps(event, ensure_ascii=False) + '\n\n').encode() for event in events)
    return raw + (b'data: [DONE]\n\n' if done else b'')


def event(delta, finish=None, usage=None, model=DEEPSEEK_MODEL, rid='ds-original'):
    return dict(id=rid, object='chat.completion.chunk', model=model,
                choices=[dict(index=0, delta=delta, finish_reason=finish)], usage=usage)


def install(monkeypatch, model, sent, *replies, deadlines=None):
    """Replace the socket with canned SSE. Each call takes the next reply and records the body (and any per-call
    deadline that replaces the configured one)."""
    queue = list(replies)
    deadlines = [] if deadlines is None else deadlines

    @contextmanager
    def chunks(raw, guard, observation, guarded_connect=False, config=None):
        sent.append(json.loads(raw))
        deadlines.append(None if config is None else config.timeout_seconds)
        assert guard() is True
        yield iter((_M4_REQUEST_SENT, queue.pop(0)))
    monkeypatch.setattr(model, '_chunks', chunks)


def run(model, *, attempt=ATTEMPT, messages=None, **options):
    receipt = {}
    output = list(model.invoke(messages or [{'role': 'user', 'content': '北京两天怎么玩？'}],
                               options.pop('system', 'Answer the traveler'), attempt, receipt=receipt,
                               guard=lambda: True, **options))
    return output, receipt


def thinking_answer(text='先去故宫，再去景山。', *, thinking=('先想', '一想'), usage=USAGE, model=DEEPSEEK_MODEL,
                    rid='ds-original'):
    events = [event({'role': 'assistant', 'reasoning_content': part}, model=model, rid=rid) for part in thinking]
    events.append(event({'content': text}, model=model, rid=rid))
    events.append(event({}, 'stop', usage, model=model, rid=rid))
    return wire(*events)


def thinking_tool_call(*, thinking=('查一下',), model=DEEPSEEK_MODEL, rid='ds-original', usage=USAGE):
    events = [event({'role': 'assistant', 'reasoning_content': part}, model=model, rid=rid) for part in thinking]
    events.append(event({'tool_calls': [{'index': 0, 'id': 'call-1', 'type': 'function', 'function': {
        'name': 'fact', 'arguments': '{"topic":"故宫"}'}}]}, model=model, rid=rid))
    events.append(event({}, 'tool_calls', usage, model=model, rid=rid))
    return wire(*events)


def qwen_compact_reply():
    return wire(event({'tool_calls': [{'index': 0, 'id': 'call-1', 'type': 'function', 'function': {
        'name': M4_TURN_FUNCTION_V2, 'arguments': json.dumps({'answer': ANSWER}, ensure_ascii=False)}}]},
        model=M4_MODEL, rid='qwen'), event({}, 'tool_calls', QWEN_USAGE, model=M4_MODEL, rid='qwen'))


def walk(node):
    if isinstance(node, dict):
        yield from node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_stream2_answer_turn_goes_to_deepseek_with_low_thinking(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent, qwen_sent = [], []
    install(monkeypatch, deepseek, sent, thinking_answer())
    install(monkeypatch, qwen, qwen_sent)
    native_reply = {}
    output, receipt = run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply=native_reply)
    assert qwen_sent == [] and len(sent) == 1
    body = sent[0]
    assert body['model'] == DEEPSEEK_MODEL and 'enable_thinking' not in body
    assert body['thinking'] == {'type': 'enabled'} and body['reasoning_effort'] == 'low'
    assert body['tool_choice'] == 'auto' and 'parallel_tool_calls' not in body and 'response_format' not in body
    assert body['max_tokens'] == 1536 + DEEPSEEK_REASONING_TOKENS
    function = body['tools'][0]['function']
    assert function['name'] == 'fact' and 'strict' not in function
    assert not {'minLength', 'maxLength', 'minItems', 'maxItems', 'oneOf'} & set(walk(function['parameters']))
    assert ''.join(chunk for chunk in output if isinstance(chunk, str)) == '先去故宫，再去景山。'
    assert (receipt['model_id'], receipt['region'], receipt['endpoint']) == (DEEPSEEK_MODEL, 'cn-mainland', DEEPSEEK_BASE)
    assert receipt['usage'] == {'prompt_tokens': 1000, 'completion_tokens': 300, 'total_tokens': 1300,
                                'reasoning_tokens': 120}
    # Same journal, one attempt, priced at DeepSeek's own list price.
    rows = journal.inspect()
    assert [(row['attempt_id'], row['state']) for row in rows] == [(ATTEMPT, 'RECEIVED')]
    assert _price_receipt('model', canonical(rows[0]['receipt']).decode()) == 1000 * 20 + 300 * 80


def test_stream2_tool_round_keeps_reasoning_for_the_next_request(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    sent = []
    install(monkeypatch, deepseek, sent, thinking_tool_call())
    native_reply = {}
    run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply=native_reply)
    assert native_reply['assistant']['reasoning_content'] == '查一下'
    assert native_reply['assistant']['tool_calls'][0]['function']['name'] == 'fact'


def test_stream2_final_answer_sends_tool_choice_none(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    sent = []
    install(monkeypatch, deepseek, sent, thinking_answer())
    run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={}, final_answer=True)
    assert sent[0]['tool_choice'] == 'none'


@pytest.mark.parametrize('options', [
    dict(tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={}),
    dict(tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_STREAM, native_reply={}),
    dict(structured_profile='LIO-planning-intake.9', intake_source_index=0, system='Read the traveler request.'),
])
def test_every_other_call_stays_on_dashscope_byte_for_byte(tmp_path, monkeypatch, options):
    """With or without a DeepSeek answer provider, non-STREAM@2 requests are identical."""
    replies = {M4_NATIVE_TURN_PROFILE_V2: qwen_compact_reply,
               M4_NATIVE_TURN_STREAM: lambda: thinking_answer(thinking=(), usage=QWEN_USAGE, model=M4_MODEL, rid='q'),
               None: lambda: wire(event({'content': '{"x":1}'}, model=M4_MODEL, rid='q'),
                                  event({}, 'stop', QWEN_USAGE, model=M4_MODEL, rid='q'))}
    reply = replies[options.get('native_turn_profile')]
    bodies = []
    for with_answer in (True, False):
        journal = budget(tmp_path / str(with_answer))
        qwen, deepseek = models(journal)
        if not with_answer:
            qwen = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY, max_output_tokens=1536), journal)
        sent, ds_sent = [], []
        install(monkeypatch, qwen, sent, reply())
        install(monkeypatch, deepseek, ds_sent)
        _, receipt = run(qwen, **json.loads(json.dumps(options)))
        assert ds_sent == [] and receipt['model_id'] == M4_MODEL
        bodies.append(sent[0])
    assert bodies[0] == bodies[1]
    assert bodies[0]['enable_thinking'] is False and 'thinking' not in bodies[0]
    if 'structured_profile' in options:assert bodies[0]['response_format'] == intake_format(0)


@pytest.mark.parametrize('options', [
    dict(tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={}),
    dict(tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_STREAM, native_reply={}),
    dict(structured_profile='LIO-planning-intake.9', intake_source_index=0, system='Read the traveler request.'),
    dict(tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={}, wire_observer=lambda raw: None),
])
def test_deepseek_refuses_structured_calls_and_captured_wires_before_any_send(tmp_path, monkeypatch, options):
    journal = budget(tmp_path)
    _, deepseek = models(journal)
    sent = []
    install(monkeypatch, deepseek, sent, thinking_answer())
    with pytest.raises(ProviderFailed):
        run(deepseek, **options)
    assert sent == [] and journal.inspect() == []


def test_deepseek_failure_is_unknown_with_no_retry_or_fallback(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent, qwen_sent = [], []
    install(monkeypatch, deepseek, sent, thinking_answer(usage=None))  # receipt without usage
    install(monkeypatch, qwen, qwen_sent)
    with pytest.raises(ProviderUnknown):
        run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={})
    assert len(sent) == 1 and qwen_sent == []
    assert [row['state'] for row in journal.inspect()] == ['INTENT']


def test_deepseek_identity_and_secret_echo_are_still_enforced(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    install(monkeypatch, deepseek, [], thinking_answer(model=M4_MODEL))
    with pytest.raises(ProviderUnknown):
        run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={})
    install(monkeypatch, deepseek, [], thinking_tool_call(thinking=(DS_KEY[:9], DS_KEY[9:])))
    with pytest.raises(ProviderUnknown):
        run(qwen, attempt='second', tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={})
    assert [row['state'] for row in journal.inspect()] == ['INTENT', 'INTENT']


def test_tool_rounds_return_reasoning_to_deepseek_only(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    history = [{'role': 'user', 'content': '你好'}, {'role': 'assistant', 'content': '你好，我是 Lio。'},
               {'role': 'user', 'content': '北京天气？'},
               {'role': 'assistant', 'content': None, 'reasoning_content': '查天气',
                'tool_calls': [{'id': 'a', 'type': 'function', 'function': {'name': 'fact', 'arguments': '{}'}}]},
               {'role': 'tool', 'tool_call_id': 'a', 'content': '晴'},
               {'role': 'assistant', 'content': None,
                'tool_calls': [{'id': 'b', 'type': 'function', 'function': {'name': 'fact', 'arguments': '{}'}}]},
               {'role': 'tool', 'tool_call_id': 'b', 'content': '晴'}]
    for profile, model, reply in ((M4_NATIVE_TURN_BUFFERED, deepseek, thinking_answer()),
                                  (M4_NATIVE_TURN_STREAM, qwen,
                                   thinking_answer(thinking=(), usage=QWEN_USAGE, model=M4_MODEL, rid='q'))):
        sent = []
        install(monkeypatch, model, sent, reply)
        run(qwen, attempt='round-' + model.supplier.name, messages=history, tools=TOOLS,
            native_turn_profile=profile, native_reply={})
        assistants = [m for m in sent[0]['messages'] if m['role'] == 'assistant']
        if model is deepseek:
            # Every earlier assistant message carries the field DeepSeek requires with tools.
            assert [m['reasoning_content'] for m in assistants] == ['', '查天气', '']
        else:
            assert all('reasoning_content' not in m for m in assistants)
            assert sent[0]['parallel_tool_calls'] is True


def test_supplier_configuration_is_fixed(tmp_path):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    assert qwen.supplier_for(M4_NATIVE_TURN_BUFFERED) is deepseek.supplier
    assert qwen.supplier_for(M4_NATIVE_TURN_PROFILE_V2) is qwen.supplier and qwen.supplier_for(None) is qwen.supplier
    with pytest.raises(ProviderFailed):
        MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, 'deepseek-v4-pro', DS_KEY), journal)
    with pytest.raises(ProviderFailed):  # only DeepSeek may be the answer provider
        MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY), journal,
                                 answer=MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY), journal))
    with pytest.raises(ProviderFailed):  # DeepSeek never routes onward
        MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, DS_KEY), journal, answer=deepseek)
    with pytest.raises(ProviderFailed):  # same journal required
        MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY), budget(tmp_path / 'other'),
                                 answer=deepseek)
    assert 'not-real' not in repr(deepseek.config)


def test_reasoning_beyond_its_bound_is_rejected_unknown(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    half = 'x' * (DEEPSEEK_REASONING_CHARS // 2 + 1)
    install(monkeypatch, deepseek, [], thinking_answer(thinking=(half, half)))
    with pytest.raises(ProviderUnknown):
        run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={})
    assert [row['state'] for row in journal.inspect()] == ['INTENT']


def test_returned_thinking_fits_deepseek_input_bound_while_dashscope_keeps_32k(tmp_path, monkeypatch):
    assert M4_SUPPLIERS['dashscope'].input_bound == 32768 and M4_SUPPLIERS['deepseek'].input_bound == 262144
    qwen, deepseek = models(budget(tmp_path))
    history = [{'role': 'user', 'content': '北京天气？'},
               {'role': 'assistant', 'content': None, 'reasoning_content': '想' * 15000,
                'tool_calls': [{'id': 'a', 'type': 'function', 'function': {'name': 'fact', 'arguments': '{}'}}]},
               {'role': 'tool', 'tool_call_id': 'a', 'content': '晴'}]
    sent = []
    install(monkeypatch, deepseek, sent, thinking_answer())
    run(qwen, messages=history, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={})
    assert len(json.dumps(sent[0], ensure_ascii=False).encode()) > 32768
    long_history = [dict(history[0], content='问' * 12000)]
    with pytest.raises(ProviderFailed, match='bounded M4 model input'):
        run(qwen, attempt='dashscope-long', messages=long_history, tools=TOOLS,
            native_turn_profile=M4_NATIVE_TURN_STREAM, native_reply={})


def test_deepseek_wire_dials_its_own_host(monkeypatch):
    dialed = []

    async def refuse(host, port, **options):
        dialed.append((host, port, options['server_hostname']))
        raise OSError('offline test')
    monkeypatch.setattr(asyncio, 'open_connection', refuse)
    config = DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, DS_KEY, max_output_tokens=1536)
    async def drain():
        async for _ in _m4_wire(config, b'{}', lambda: True):
            pass
    with pytest.raises(Exception):
        asyncio.run(drain())
    assert dialed == [('api.deepseek.com', 443, 'api.deepseek.com')]
    assert M4_SUPPLIERS['deepseek'].target == '/chat/completions'
    assert M4_SUPPLIERS['dashscope'].target == '/compatible-mode/v1/chat/completions'
