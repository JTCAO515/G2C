"""DeepSeek Flash behind CJ_MODEL_PROVIDER=deepseek (#2299 option B), offline with synthetic SSE."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json

import pytest

from cj_agent.lio_intake_optional_schema import response_format as intake_format
from cj_agent.provider import (
    DEEPSEEK_BASE, DEEPSEEK_MODEL, DEEPSEEK_REASONING_TOKENS, M4_BASE, M4_MODEL, M4_NATIVE_TURN_PROFILE_V2,
    M4_NATIVE_TURN_STREAM, M4_TURN_FUNCTION_V2, _M4_REQUEST_SENT, DashScopeConfig, LocalSchemaRejected,
    MeteredDashScopeProvider, ProviderFailed, ProviderUnknown, m4_fallback_attempt)
from cj_usage.authorization_budget import AuthorizationBudget, _price_receipt, canonical
from cj_usage.metered_exit import GuardedWireWrite, UNLOCKED_WIRE_START

QWEN_KEY = 'sk-synthetic-qwen-not-real'
DS_KEY = 'sk-synthetic-deepseek-not-real'
TOOLS = [{'type': 'function', 'function': {'name': 'fact', 'description': 'Test-only source',
          'parameters': {'type': 'object', 'properties': {'topic': {'type': 'string', 'minLength': 1, 'maxLength': 9}},
                         'required': ['topic'], 'additionalProperties': False}}}]
ATTEMPT = 'g2c1-' + 'a' * 32 + '-' + 'b' * 32
ANSWER = {'zh': '先去故宫，再去景山。', 'en': 'See the Palace Museum, then Jingshan.'}
USAGE = {'prompt_tokens': 1000, 'completion_tokens': 300, 'total_tokens': 1300,
         'completion_tokens_details': {'reasoning_tokens': 120}}


def budget(tmp_path):
    return AuthorizationBudget(tmp_path, clock=lambda: datetime(2026, 11, 4, tzinfo=timezone.utc))


def models(journal, *, fallback=True):
    qwen = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY, max_output_tokens=1536), journal)
    deepseek = MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, DS_KEY, max_output_tokens=1536),
                                        journal, fallback=qwen if fallback else None)
    return qwen, deepseek


def wire(*events, done=True):
    raw = b''.join(('data: ' + json.dumps(event, ensure_ascii=False) + '\n\n').encode() for event in events)
    return raw + (b'data: [DONE]\n\n' if done else b'')


def event(delta, finish=None, usage=None, model=DEEPSEEK_MODEL, rid='ds-original'):
    return dict(id=rid, object='chat.completion.chunk', model=model,
                choices=[dict(index=0, delta=delta, finish_reason=finish)], usage=usage)


def install(monkeypatch, model, sent, *replies, guarded=None):
    """Replace the socket with canned SSE. Each call takes the next reply and records the body."""
    queue = list(replies)

    @contextmanager
    def chunks(raw, guard, observation, guarded_connect=False):
        sent.append(json.loads(raw))
        assert guard() is True
        if guarded_connect:
            # The host performs this write under the RUN fence.
            yield iter((GuardedWireWrite(lambda: guarded.append(len(sent))), _M4_REQUEST_SENT, queue.pop(0)))
        else:
            yield iter((_M4_REQUEST_SENT, queue.pop(0)))
    monkeypatch.setattr(model, '_chunks', chunks)


def run(model, *, attempt=ATTEMPT, **options):
    receipt = {}
    output = []
    for chunk in model.invoke([{'role': 'user', 'content': '北京两天怎么玩？'}], options.pop('system', 'Answer the traveler'),
                              attempt, receipt=receipt, guard=lambda: True, **options):
        if isinstance(chunk, GuardedWireWrite):
            chunk.write()  # what the RUN host does, under its dispatch fence
        output.append(chunk)
    return output, receipt


def compact_reply(arguments, *, thinking=('先想', '一想'), usage=USAGE, model=DEEPSEEK_MODEL, rid='ds-original'):
    events = [event({'role': 'assistant', 'reasoning_content': part}, model=model, rid=rid) for part in thinking]
    events.append(event({'tool_calls': [{'index': 0, 'id': 'call-1', 'type': 'function', 'function': {
        'name': M4_TURN_FUNCTION_V2, 'arguments': json.dumps(arguments, ensure_ascii=False)}}]}, model=model, rid=rid))
    events.append(event({}, 'tool_calls', usage, model=model, rid=rid))
    return wire(*events)


def qwen_compact_reply(arguments):
    return compact_reply(arguments, thinking=(), usage={'prompt_tokens': 900, 'completion_tokens': 100,
                                                        'total_tokens': 1000}, model=M4_MODEL, rid='qwen-fallback')


def walk(node):
    if isinstance(node, dict):
        yield from node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_dashscope_request_is_unchanged(tmp_path, monkeypatch):
    qwen, _ = models(budget(tmp_path))
    sent = []
    install(monkeypatch, qwen, sent, qwen_compact_reply({'answer': ANSWER}))
    output, receipt = run(qwen, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={})
    body = sent[0]
    assert body['model'] == M4_MODEL and body['enable_thinking'] is False and 'thinking' not in body
    assert body['tool_choice'] == {'type': 'function', 'function': {'name': M4_TURN_FUNCTION_V2}}
    assert body['parallel_tool_calls'] is False and body['tools'][0]['function']['strict'] is True
    assert body['max_tokens'] == 1536 and 'reasoning_effort' not in body
    assert (receipt['model_id'], receipt['region'], receipt['endpoint']) == (M4_MODEL, 'cn-beijing', M4_BASE)
    assert set(receipt['usage']) == {'prompt_tokens', 'completion_tokens', 'total_tokens'}
    assert json.loads(output[-1])['answer'] == {'zh': ANSWER['zh'], 'en': ANSWER['en']}


def test_deepseek_compact_turn_request_thinks_low_and_names_no_function(tmp_path, monkeypatch):
    _, deepseek = models(budget(tmp_path))
    sent = []
    install(monkeypatch, deepseek, sent, compact_reply({'answer': ANSWER}))
    native_reply = {}
    output, receipt = run(deepseek, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply=native_reply)
    body = sent[0]
    assert body['model'] == DEEPSEEK_MODEL and 'enable_thinking' not in body
    assert body['thinking'] == {'type': 'enabled'} and body['reasoning_effort'] == 'low'
    assert body['tool_choice'] == 'auto' and 'parallel_tool_calls' not in body
    assert body['max_tokens'] == 1536 + DEEPSEEK_REASONING_TOKENS
    function = body['tools'][0]['function']
    assert function['name'] == M4_TURN_FUNCTION_V2 and 'strict' not in function
    assert not {'minLength', 'maxLength', 'minItems', 'maxItems', 'oneOf'} & set(walk(function['parameters']))
    # Settled at DeepSeek's identity; the thinking stays for the next tool round.
    assert (receipt['model_id'], receipt['region'], receipt['endpoint']) == (DEEPSEEK_MODEL, 'cn-mainland', DEEPSEEK_BASE)
    assert receipt['usage'] == {'prompt_tokens': 1000, 'completion_tokens': 300, 'total_tokens': 1300,
                                'reasoning_tokens': 120}
    assert native_reply['assistant']['reasoning_content'] == '先想一想'
    assert json.loads(output[-1])['answer'] == {'zh': ANSWER['zh'], 'en': ANSWER['en']}
    assert deepseek.fallback.calls == 0


def test_deepseek_structured_output_is_json_object_with_the_schema_in_the_prompt(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    sent = []
    install(monkeypatch, deepseek, sent, wire(event({'content': '{}'}), event({}, 'stop', USAGE)))
    install(monkeypatch, qwen, sent, wire(event({'content': '{"strict": true}'}, model=M4_MODEL, rid='q'),
                                          event({}, 'stop', USAGE, model=M4_MODEL, rid='q')), guarded=[])
    output, receipt = run(deepseek, structured_profile='LIO-planning-intake.9', intake_source_index=0,
                          system='Read the traveler request.')
    assert output[-1] == '{"strict": true}' and receipt['model_id'] == M4_MODEL
    body = sent[0]
    schema = intake_format(0)['json_schema']['schema']
    assert body['response_format'] == {'type': 'json_object'}
    prompt = body['messages'][0]['content']
    assert 'json' in prompt and prompt.endswith(json.dumps(schema, ensure_ascii=False, separators=(',', ':')))
    # `{}` misses the schema: settled, then retried once on DashScope's strict schema.
    assert [row['attempt_id'] for row in deepseek.authorization.inspect()][0] == ATTEMPT
    assert sent[1]['response_format'] == intake_format(0) and sent[1]['model'] == M4_MODEL


def test_local_schema_failure_settles_and_falls_back_once_under_the_fence(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent, guarded = [], []
    # DeepSeek answered in plain text instead of calling the function.
    install(monkeypatch, deepseek, sent, wire(event({'content': 'Palace Museum first.'}), event({}, 'stop', USAGE)))
    install(monkeypatch, qwen, sent, qwen_compact_reply({'answer': ANSWER}), guarded=guarded)
    native_reply = {}
    output, receipt = run(deepseek, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2,
                          native_reply=native_reply)
    rows = journal.inspect()
    fallback = m4_fallback_attempt(ATTEMPT)
    assert [(row['attempt_id'], row['state'], row['receipt']['model_id']) for row in rows] == [
        (ATTEMPT, 'RECEIVED', DEEPSEEK_MODEL), (fallback, 'RECEIVED', M4_MODEL)]
    assert fallback.startswith('g2c1-' + 'a' * 32 + '-') and len(fallback) == len(ATTEMPT)
    # The fallback is DashScope's unchanged strict request, sent through the host's fence.
    assert sent[1]['tool_choice'] == {'type': 'function', 'function': {'name': M4_TURN_FUNCTION_V2}}
    assert sent[1]['enable_thinking'] is False and guarded == [2]
    assert UNLOCKED_WIRE_START in output and any(isinstance(chunk, GuardedWireWrite) for chunk in output)
    assert receipt['model_id'] == M4_MODEL and 'reasoning_content' not in native_reply['assistant']
    assert json.loads(output[-1])['answer'] == {'zh': ANSWER['zh'], 'en': ANSWER['en']}
    # Both receipts are priced, each at its own supplier's price.
    assert _price_receipt('model', canonical(rows[0]['receipt']).decode()) == 1000 * 20 + 300 * 80
    assert _price_receipt('model', canonical(rows[1]['receipt']).decode()) == 900 * 8 + 100 * 27


@pytest.mark.parametrize('arguments', [
    {'answer': {'zh': '', 'en': 'x'}},          # minLength, not sent to DeepSeek
    {'answer': {'zh': '   ', 'en': 'x'}},       # pattern \S
    {'answer': ANSWER, 'calls': []},            # oneOf, not sent to DeepSeek
    {'calls': [{'name': 'fact', 'arguments': {'topic': 'x' * 10}}]},  # tool maxLength
])
def test_arguments_outside_the_original_schema_fall_back(tmp_path, monkeypatch, arguments):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent = []
    install(monkeypatch, deepseek, sent, compact_reply(arguments))
    install(monkeypatch, qwen, sent, qwen_compact_reply({'answer': ANSWER}), guarded=[])
    output, receipt = run(deepseek, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={})
    assert len(sent) == 2 and receipt['model_id'] == M4_MODEL
    assert [row['state'] for row in journal.inspect()] == ['RECEIVED', 'RECEIVED']


def test_without_fallback_a_local_failure_is_settled_unknown(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    _, deepseek = models(journal, fallback=False)
    install(monkeypatch, deepseek, [], compact_reply({'answer': {'zh': '', 'en': ''}}))
    with pytest.raises(LocalSchemaRejected) as rejected:
        run(deepseek, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={})
    assert isinstance(rejected.value, ProviderUnknown)
    assert [row['state'] for row in journal.inspect()] == ['RECEIVED']


def test_incomplete_receipt_never_falls_back(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    sent = []
    install(monkeypatch, deepseek, sent, wire(event({'content': 'not json'}), event({}, 'stop', None)))
    with pytest.raises(ProviderUnknown) as unknown:
        run(deepseek, structured_profile='LIO-planning-intake.9', intake_source_index=0, system='Read the request.')
    assert not isinstance(unknown.value, LocalSchemaRejected)
    assert len(sent) == 1 and qwen.calls == 0
    assert [row['state'] for row in journal.inspect()] == ['INTENT']


def test_deepseek_identity_and_secret_echo_are_still_enforced(tmp_path, monkeypatch):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    install(monkeypatch, deepseek, [], compact_reply({'answer': ANSWER}, model=M4_MODEL))
    with pytest.raises(ProviderUnknown):
        run(deepseek, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={})
    install(monkeypatch, deepseek, [], compact_reply({'answer': ANSWER}, thinking=(DS_KEY[:9], DS_KEY[9:])))
    with pytest.raises(ProviderUnknown):
        run(deepseek, attempt='second', tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_PROFILE_V2, native_reply={})
    assert qwen.calls == 0 and [row['state'] for row in journal.inspect()] == ['INTENT', 'INTENT']


def test_tool_rounds_return_reasoning_to_deepseek_only(tmp_path, monkeypatch):
    qwen, deepseek = models(budget(tmp_path))
    history = [{'role': 'user', 'content': '北京天气？'},
               {'role': 'assistant', 'content': None, 'reasoning_content': '查天气',
                'tool_calls': [{'id': 'a', 'type': 'function', 'function': {'name': 'fact', 'arguments': '{}'}}]},
               {'role': 'tool', 'tool_call_id': 'a', 'content': '晴'},
               {'role': 'assistant', 'content': None,
                'tool_calls': [{'id': 'b', 'type': 'function', 'function': {'name': 'fact', 'arguments': '{}'}}]},
               {'role': 'tool', 'tool_call_id': 'b', 'content': '晴'}]
    answer = wire(event({'content': '晴天，适合出门。'}), event({}, 'stop', USAGE))
    qwen_answer = answer.replace(DEEPSEEK_MODEL.encode(), M4_MODEL.encode()).replace(b'ds-original', b'q')
    for model, reply in ((deepseek, answer), (qwen, qwen_answer)):
        sent = []
        install(monkeypatch, model, sent, reply)
        list(model.invoke(history, 'Answer the traveler', 'round-' + model.supplier.name, receipt={},
                          guard=lambda: True, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_STREAM,
                          native_reply={}))
        assistants = [m for m in sent[0]['messages'] if m['role'] == 'assistant']
        if model is deepseek:
            # A DashScope-fallback round has no thinking; DeepSeek still requires the field.
            assert [m['reasoning_content'] for m in assistants] == ['查天气', '']
            assert sent[0]['tool_choice'] == 'auto' and 'parallel_tool_calls' not in sent[0]
        else:
            assert all('reasoning_content' not in m for m in assistants)
            assert sent[0]['parallel_tool_calls'] is True


def test_supplier_configuration_is_fixed(tmp_path):
    journal = budget(tmp_path)
    qwen, deepseek = models(journal)
    with pytest.raises(ProviderFailed):
        MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, 'deepseek-v4-pro', DS_KEY), journal)
    with pytest.raises(ProviderFailed):  # DashScope never has a fallback
        MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY), journal, fallback=qwen)
    with pytest.raises(ProviderFailed):  # the fallback is DashScope on the same journal
        MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, DS_KEY), journal, fallback=deepseek)
    with pytest.raises(ProviderFailed):
        MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, DS_KEY), budget(tmp_path / 'other'),
                                 fallback=qwen)
    assert 'not-real' not in repr(deepseek.config)


def test_fallback_attempt_keeps_the_registered_scope():
    derived = m4_fallback_attempt(ATTEMPT)
    assert derived == 'g2c1-' + 'a' * 32 + '-' + hashlib.sha256((ATTEMPT + '.qwen').encode()).hexdigest()[:32]
    assert m4_fallback_attempt('original-answer') == 'original-answer.qwen'
