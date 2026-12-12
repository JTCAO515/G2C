"""#2655: a terminal SSE frame with token counts is not a committed receipt.

Exercise the shared buffered provider with synthetic wire data and the local
authorization journal. No tool execution, RUN settlement or draft retry here.
"""
import pytest

from cj_agent.provider import M4_NATIVE_TURN_BUFFERED, ProviderUnknown, content_filtered
from cj_usage.metered_exit import BudgetUnknown
from test_provider_deepseek import ATTEMPT, TOOLS, USAGE, budget, event, install, models, thinking_answer, wire


def tool_reply(arguments):
    call = dict(index=0, id='call-1', type='function', function=dict(name='fact', arguments=arguments))
    return wire(event({'tool_calls': [call]}, 'tool_calls', USAGE))


def offline(tmp_path, monkeypatch, *replies):
    journal = budget(tmp_path)
    model, supplier = models(journal)
    sent = []
    install(monkeypatch, model, [])
    install(monkeypatch, supplier, sent, *replies)
    return journal, model, sent


def answer(model, receipt, native, counts, attempt=ATTEMPT):
    return model.invoke([{'role': 'user', 'content': 'How do I pay?'}], 'Answer the traveler', attempt,
                        tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, guarded_connect=True,
                        guard=lambda: True, effort='low', lio_answer=True, receipt=receipt,
                        native_reply=native, usage_out=counts)


@pytest.mark.parametrize('reply', [
    pytest.param(wire(event({'content': ''}, 'stop', USAGE)), id='empty-stop'),
    pytest.param(thinking_answer(' \n'), id='blank-stop'),
    pytest.param(wire(event({'reasoning_content': 'thinking', 'content': ''}, 'length', USAGE)), id='length'),
    pytest.param(wire(event({}, 'length'), dict(event({}, usage=USAGE), choices=[])), id='length-before-usage'),
    pytest.param(tool_reply('{"topic":'), id='broken-arguments'),
    pytest.param(tool_reply('{"topic":"a","topic":"b"}'), id='duplicate-field'),
    pytest.param(wire(event({'content': 'OK'}, 'stop', USAGE), done=False), id='no-done'),
    pytest.param(thinking_answer(usage=None), id='no-usage'),
    pytest.param(thinking_answer(usage=dict(USAGE, total_tokens=1)), id='wrong-total'),
    pytest.param(wire(event({'content': 'OK'}), event({}, 'stop', USAGE, rid='changed')), id='changed-id'),
])
def test_no_receipt_no_draft_or_tool_and_no_low_retry(tmp_path, monkeypatch, reply):
    journal, model, sent = offline(tmp_path, monkeypatch, reply)
    receipt, native, counts, output = {}, {}, {}, []
    with pytest.raises(ProviderUnknown) as caught:
        output.extend(answer(model, receipt, native, counts))
    assert not content_filtered(caught.value)
    assert [body['reasoning_effort'] for body in sent] == ['low']
    assert not any(isinstance(chunk, str) and chunk for chunk in output)
    assert (receipt, native, counts) == ({}, {}, {})
    assert [(r['attempt_id'], r['state'], r['receipt']) for r in journal.inspect()] == [(ATTEMPT, 'INTENT', None)]


def test_missing_topic_is_a_received_tool_turn_but_reused_receipt_is_not(tmp_path, monkeypatch):
    # A valid object can reach the host for field validation. A second,
    # distinct attempt with the same supplier ID must never expose the call.
    journal, model, sent = offline(tmp_path, monkeypatch, tool_reply('{}'), tool_reply('{}'))
    receipt, native, counts = {}, {}, {}
    list(answer(model, receipt, native, counts))
    assert receipt == journal.inspect()[0]['receipt']
    assert native['usage'] == counts and counts['input_tokens'] == USAGE['prompt_tokens']
    assert native['assistant']['tool_calls'][0]['function'] == {'name': 'fact', 'arguments': '{}'}

    second = ATTEMPT[:-1] + 'c'
    receipt, native, counts = {}, {}, {}
    with pytest.raises(BudgetUnknown, match='receipt identity reused'):
        list(answer(model, receipt, native, counts, second))
    assert len(sent) == 2
    assert (receipt, native, counts) == ({}, {}, {})
    assert [(r['attempt_id'], r['state']) for r in journal.inspect()] == [(ATTEMPT, 'RECEIVED'), (second, 'INTENT')]


def test_exhausted_allowance_stops_before_send(tmp_path, monkeypatch):
    monkeypatch.setenv('CJ_M4_LIMITS_JSON', '{"model_calls":0}')
    journal, model, sent = offline(tmp_path, monkeypatch)
    receipt, native, counts = {}, {}, {}
    with pytest.raises(BudgetUnknown, match='call allowance exhausted'):
        list(answer(model, receipt, native, counts))
    assert not sent and not journal.inspect()
    assert (receipt, native, counts) == ({}, {}, {})
