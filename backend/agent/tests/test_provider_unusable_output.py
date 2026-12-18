"""#2655: which failed answer calls get a diagnostic mark, at the real provider parser over synthetic wire data.

The mark changes nothing else: the same ProviderUnknown, no receipt, no text or call handed on, the attempt still an
unknown INTENT. It is for diagnosis only: no caller asks again on it. The new chain asks again only after a settled
receipt (reask_settled, native_reply['unusable']; cj_api/tests/test_lio_harness_empty_reask.py and lio_harness_pg.py).
"""
import pytest

from cj_agent.provider import ProviderUnknown, content_filtered, output_unusable
from test_provider_deepseek import ATTEMPT, USAGE, event, thinking_answer, wire
from test_provider_receipts import answer, offline, tool_reply


@pytest.mark.parametrize(('reply', 'kind'), [
    pytest.param(wire(event({'content': ''}, 'stop', USAGE)), 'empty', id='empty-stop'),
    pytest.param(thinking_answer(' \n'), 'empty', id='blank-stop'),
    pytest.param(wire(event({'reasoning_content': 'thinking', 'content': ''}, 'length', USAGE)), 'length', id='length'),
    pytest.param(wire(event({'content': 'Start in'}, 'length', USAGE)), 'length', id='length-with-text'),
    pytest.param(wire(event({}, 'length'), dict(event({}, usage=USAGE), choices=[])), 'length', id='length-before-usage'),
    pytest.param(tool_reply('{"topic":'), 'arguments', id='broken-arguments'),
    pytest.param(tool_reply(''), 'arguments', id='no-arguments'),
    pytest.param(tool_reply('{"topic":"a","topic":"b"}'), None, id='duplicate-field'),
    pytest.param(wire(event({'content': 'OK'}, 'stop', USAGE), done=False), None, id='no-done'),
    pytest.param(wire(event({'content': ''}, 'stop', USAGE), done=False), None, id='empty-no-done'),
    pytest.param(wire(event({'content': ''}, 'stop')), None, id='empty-no-usage'),
    pytest.param(thinking_answer(usage=None), None, id='no-usage'),
    pytest.param(thinking_answer(usage=dict(USAGE, total_tokens=1)), None, id='wrong-total'),
    pytest.param(wire(event({'content': 'OK'}), event({}, 'stop', USAGE, rid='changed')), None, id='changed-id'),
    pytest.param(wire(event({'content': ''}, 'content_filter', USAGE)), None, id='content-filter'),
])
def test_only_a_cut_off_empty_or_unreadable_output_is_marked(tmp_path, monkeypatch, reply, kind):
    journal, model, sent = offline(tmp_path, monkeypatch, reply)
    receipt, native, counts, output = {}, {}, {}, []
    with pytest.raises(ProviderUnknown) as caught:
        output.extend(answer(model, receipt, native, counts))
    assert output_unusable(caught.value) == kind
    assert len(sent) == 1
    assert not any(isinstance(chunk, str) and chunk for chunk in output)
    assert (receipt, native, counts) == ({}, {}, {})
    assert [(r['attempt_id'], r['state'], r['receipt']) for r in journal.inspect()] == [(ATTEMPT, 'INTENT', None)]


def test_a_content_filter_keeps_its_own_mark_and_an_unmarked_error_has_none():
    error = ProviderUnknown('x')
    assert output_unusable(error) is None and not content_filtered(error)
    error.output_unusable = 'something else'
    assert output_unusable(error) is None
