"""#3012: run the actual capture budget, guard, command worker and timeline filter over a local store double."""
import json
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from cj_memory.domain import Command, Context, Item, StoredItemUnreadable
from cj_memory.given import item_digest, parse_given
from cj_memory.runtime import RuntimeMemory, Selection
from cj_message.lio_context import display_answer
from cj_message.lio_context_given import parse_context
from cj_message.lio_memory_commands import REPLIES
from cj_message.lio_plan_memory import answer_guarded
from cj_run.core import Binding
from test_worker_memory_commands import Extraction, ON, run

BINDING = Binding('scope', 'chat', 'g', 'm', 'r', 1)
QUESTIONS = {'zh': '你记得我什么', 'en': 'What do you remember about me?'}


def item(slot, text):
    command = Command('op-' + slot, 'id-' + slot, 'self', slot, 'preference', text, 'long_term', None,
                      'source-' + slot, 1, 'synthetic', b'{}')
    return Item(command, 1, 'active', datetime(2026, 12, 1, tzinfo=timezone.utc))


PACE = item('travel.pace', '我喜欢慢节奏的旅行')
HOTEL = item('lodging.style', 'I prefer luxury hotels.')
PRIVATE = item('diet.spicy', '我对花生过敏')
ALL = frozenset(i.command.slot for i in (PACE, HOTEL, PRIVATE))


class Store:
    def __init__(self, items):
        self.items = items
        self.repository = self

    def with_operation(self, guard, operation):
        guard('runtime_capture')
        return operation(self)

    def consume_current(self, subject, context, consumer, *, max_result_bytes):
        if self.items is None:
            raise StoredItemUnreadable('invalid JSON')
        return consumer(Context(self.items, 1))

    def transaction(self):
        return nullcontext(self)

    def lock_scope(self):
        return 1

    def require_current(self, snapshot, subject, context):
        assert snapshot == Context(self.items, 1)


def capture(items, budget=4000, slots=ALL):
    memory = RuntimeMemory(Store(items), lambda stage: ('issuer', 'scope'), Selection('self', slots, budget))
    return memory.capture(BINDING)


def answer(captured, locale, caplog, outcome, shown=()):
    caplog.clear()
    env = dict(ON, CJ_LIO_MEMORY_MASK='on', CJ_LIO_MEMORY_STATUS='on')
    with caplog.at_level('INFO', logger='cj_usage.audit'):
        status, state, tools, extraction, _ = run(QUESTIONS[locale], env, locale=locale, run=captured)
    assert status == 'completed' and tools.inputs is None and extraction.calls == []
    assert f'kind=list outcome={outcome}' in caplog.text
    assert '花生' not in state.text + caplog.text
    assert display_answer(state.text, locale) == state.text
    given = [parse_given(e) for e in state.effects if e.startswith('lio_memory_given:')]
    assert given == ([[item_digest(i.command.item_id) for i in shown]] if shown else [])
    context, = [parse_context(e) for e in state.effects if e.startswith('lio_context_given:')]
    assert context.memory is bool(shown)
    return state.text


@pytest.mark.parametrize('locale', QUESTIONS)
def test_empty_unreadable_all_cut_and_partial_are_distinct(locale, caplog, monkeypatch):
    monkeypatch.setenv('CJ_LIO_MEMORY_FENCE_ONLY', 'on')
    empty = answer(capture(()), locale, caplog, 'empty')
    assert empty == REPLIES['list', 'empty'][locale]
    unreadable = answer(capture(None), locale, caplog, 'unreadable')
    assert unreadable == REPLIES['list', 'unreadable'][locale]
    cut = answer(capture((HOTEL,), len(capture(()).payload)), locale, caplog, 'truncated')
    assert ('完整' if locale == 'zh' else 'full list') in cut
    partial = answer(capture((HOTEL, PACE), len(capture((HOTEL,)).payload)), locale, caplog, 'partial', (HOTEL,))
    assert ('部分' if locale == 'zh' else 'only show some') in partial
    assert 'luxury hotels' in partial.lower() and '慢节奏' not in partial
    assert len({empty, unreadable, cut, partial}) == 4


def test_slot_limit_and_guard_do_not_reveal_omitted_items(caplog):
    only_private = frozenset({'diet.spicy'})
    guarded = answer(capture((PRIVATE,)), 'zh', caplog, 'guarded')
    assert guarded == REPLIES['list', 'empty']['zh']
    assert answer(capture((PRIVATE,), slots=ALL - only_private), 'zh', caplog, 'guarded') == guarded
    full = answer(capture((PACE,)), 'zh', caplog, 'saved', (PACE,))
    assert answer(capture((PRIVATE, PACE), slots=ALL - only_private), 'zh', caplog, 'saved', (PACE,)) == full
    cut = answer(capture((PRIVATE, PACE), slots=only_private), 'zh', caplog, 'truncated')
    assert '慢节奏' not in cut
    partial = answer(capture((PRIVATE, HOTEL, PACE), slots=ALL - {'lodging.style'}), 'zh', caplog, 'partial', (PACE,))
    assert '慢节奏' in partial and 'hotel' not in partial.lower()


def test_unreadable_envelope_is_not_empty(caplog):
    captured = capture(())
    captured.payload = b'{bad json'
    assert answer(captured, 'en', caplog, 'unreadable') == REPLIES['list', 'unreadable']['en']


@pytest.mark.parametrize('payload', [b'{}', b'{"items":{}}', b'{"items":[null]}', b'{"items":[{"text":42}]}'])
def test_damaged_payload_is_unavailable_for_both_answers_and_commands(payload, caplog, monkeypatch):
    monkeypatch.setenv('CJ_LIO_MEMORY_STATUS', 'on')
    monkeypatch.setenv('CJ_LIO_MEMORY_GUARD', 'on')
    monkeypatch.setenv('CJ_LIO_MEMORY_CONSENT_REQUIRED', '0')
    captured = capture((HOTEL,))
    captured.payload = payload
    messages, given, status = answer_guarded(SimpleNamespace(memory_run=captured), BINDING, captured.messages('q'))
    assert (messages, given, status) == ([dict(role='user', content='q')], False, 'unavailable')
    for locale in QUESTIONS:
        assert answer(captured, locale, caplog, 'unreadable') == REPLIES['list', 'unreadable'][locale]


def mixed_capture(invalid):
    captured = capture((HOTEL,))
    packet = json.loads(captured.payload)
    packet['items'].append(invalid)
    captured.payload = json.dumps(packet).encode()
    return captured


@pytest.mark.parametrize('locale', QUESTIONS)
@pytest.mark.parametrize('invalid', [None, {'text': 42}])
def test_mixed_damage_withholds_the_whole_packet_from_answer_and_list(locale, invalid, caplog, monkeypatch):
    monkeypatch.setenv('CJ_LIO_MEMORY_STATUS', 'on')
    monkeypatch.setenv('CJ_LIO_MEMORY_GUARD', 'on')
    monkeypatch.setenv('CJ_LIO_MEMORY_CONSENT_REQUIRED', '1')
    captured = mixed_capture(invalid)
    question = '我喜欢什么住宿？' if locale == 'zh' else 'What lodging do I prefer?'
    worker = SimpleNamespace(memory_run=captured, lio_memory=Extraction())
    expected = [dict(role='user', content=question)]
    assert answer(captured, locale, caplog, 'unreadable') == REPLIES['list', 'unreadable'][locale]
    assert answer_guarded(worker, BINDING, captured.messages(question)) == (expected, False, 'unavailable')
    for consent, status in ((False, 'not_granted'), (None, None)):
        worker.lio_memory = Extraction(granted=consent)
        assert answer_guarded(worker, BINDING, captured.messages(question)) == (expected, False, status)


def test_a_valid_budget_cut_keeps_only_the_selected_hotel(monkeypatch):
    monkeypatch.setenv('CJ_LIO_MEMORY_STATUS', 'on')
    monkeypatch.setenv('CJ_LIO_MEMORY_GUARD', 'on')
    hotel = capture((HOTEL,))
    partial = capture((HOTEL, PACE), len(hotel.payload))
    cut = capture((HOTEL,), len(capture(()).payload))

    def read(captured):
        worker = SimpleNamespace(memory_run=captured, lio_memory=Extraction())
        return answer_guarded(worker, BINDING, captured.messages('q'))

    assert read(hotel) == read(partial) == (hotel.messages('q'), True, 'saved')
    assert read(cut) == ([dict(role='user', content='q')], False, 'unavailable')


def test_pool_restriction_takes_priority_over_a_mixed_packet(monkeypatch):
    from cj_api.local_app import ISSUER, scope_for

    subject = 'm4-synthetic-demo-pool00000001'
    monkeypatch.setenv('CJ_SIGNIN_POOL_MEMORY_OFF', 'on')
    monkeypatch.setenv('CJ_SIGNIN_POOL_SUBJECTS_JSON', json.dumps([subject]))
    monkeypatch.setenv('CJ_LIO_MEMORY_STATUS', 'on')
    monkeypatch.setenv('CJ_LIO_MEMORY_GUARD', 'on')
    binding = SimpleNamespace(scope=scope_for(ISSUER, subject), run_id='r')
    captured = mixed_capture(None)
    worker = SimpleNamespace(memory_run=captured, lio_memory=Extraction())
    assert answer_guarded(worker, binding, captured.messages('q')) == ([dict(role='user', content='q')], False, 'not_granted')
