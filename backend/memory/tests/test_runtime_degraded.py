"""#2614: a selection past its byte budget is truncated by budget_order (or, when nothing fits, gives no Memory)
instead of denying the RUN; every other capture failure is still a plain RuntimeDenied."""
from datetime import datetime, timezone
import json
import logging

import pytest

from cj_memory.domain import Command, Context, InvalidInput, Item, Unavailable
from cj_memory.runtime import RuntimeDenied, RuntimeMemory, Selection, budget_order
from cj_run.core import Binding
from cj_strict_json import compact

BINDING = Binding('scope', 'chat', 'g', 'm', 'r', 1)
SECRET = '我喜欢豪华酒店。'
SLOTS = ('diet.spicy', 'lodging.style', 'travel.budget', 'travel.interests', 'travel.pace')


def item(n, slot, text, *, day, extent='long_term'):
    command = Command(operation_id=f'op-{n}', item_id=f'item-{n}', subject='self', slot=slot, kind='preference',
                      text=text, extent=extent, context_id=None if extent == 'long_term' else 'chat',
                      source_id=f'source-{n}', source_version=1, occurred_at='date unknown', raw=b'{}')
    return Item(command, 1, 'active', datetime(2026, 12, day, tzinfo=timezone.utc))


# Saved on 12-01..12-04; the newest (lodging.style) is the one the traveler just added.
ITEMS = (item(0, 'diet.spicy', 'Synthetic preference zero', day=2), item(1, 'lodging.style', SECRET, day=4),
         item(2, 'travel.budget', 'Synthetic preference two', day=3), item(3, 'travel.pace', 'Synthetic one', day=1))


class Ctx:
    def __init__(self, items, error=None):
        self.items, self.error = items, error

    def consume_current(self, subject, context, consumer, *, max_result_bytes):
        if self.error is not None:
            raise self.error
        result = consumer(Context(self.items, 7))
        if len(result) > max_result_bytes:
            raise InvalidInput('consumer must return bounded materialized bytes')
        return result


class Service:
    def __init__(self, ctx):
        self.ctx = ctx

    def with_operation(self, guard, operation):
        guard('runtime_capture')
        return operation(self.ctx)


def memory(ctx, max_bytes, principal=('issuer', 'scope')):
    return RuntimeMemory(Service(ctx), lambda stage: principal, Selection('self', frozenset(SLOTS), max_bytes))


def size(items):
    rows = [dict(subject='self', slot=i.command.slot, text=i.command.text, kind='preference', extent=i.command.extent,
                 source_id=i.command.source_id, source_version=1, version=1) for i in items]
    return len(compact({'version': 'MEMORY-RUN-CONSUME@1', 'items': rows}, allow_nan=True))


def audit(caplog, prefix):
    return [m for m in caplog.messages if m.startswith(prefix)]


def capture(caplog, items, max_bytes):
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        return memory(Ctx(items), max_bytes).capture(BINDING)


def test_within_budget_every_selected_item_is_given(caplog):
    run = capture(caplog, ITEMS, size(ITEMS))
    assert [i['source_id'] for i in json.loads(run.payload)['items']] == [f'source-{n}' for n in range(4)]
    assert audit(caplog, 'LIO_MEMORY_') == []


def test_four_items_past_the_budget_drop_the_oldest_and_keep_slot_order(caplog):
    run = capture(caplog, ITEMS, size(ITEMS) - 1)
    assert [i['source_id'] for i in json.loads(run.payload)['items']] == ['source-0', 'source-1', 'source-2']
    assert run.snapshot == Context(ITEMS, 7)                 # invalidation still covers every current item
    line, = audit(caplog, 'LIO_MEMORY_')
    assert line == f'LIO_MEMORY_TRUNCATED run_id=r items=4 dropped=1 slots=travel.pace bytes={size(ITEMS)} max_bytes={size(ITEMS) - 1}'


def test_a_tight_budget_keeps_the_newest_first(caplog):
    newest_two = (ITEMS[1], ITEMS[2])
    run = capture(caplog, ITEMS, size(newest_two))
    assert [i['source_id'] for i in json.loads(run.payload)['items']] == ['source-1', 'source-2']
    line, = audit(caplog, 'LIO_MEMORY_TRUNCATED ')
    assert ' dropped=2 slots=diet.spicy,travel.pace ' in line
    assert SECRET not in '\n'.join(caplog.messages) and 'source-' not in line


def test_a_single_item_past_the_budget_gives_no_memory(caplog):
    run = capture(caplog, ITEMS[1:2], size(ITEMS[1:2]) - 1)
    assert json.loads(run.payload) == {'version': 'MEMORY-RUN-CONSUME@1', 'items': []}
    assert run.snapshot == Context(ITEMS[1:2], 7)
    line, = audit(caplog, 'LIO_MEMORY_')
    assert line.startswith('LIO_MEMORY_DEGRADED run_id=r reason=oversize items=1 dropped=1 slots=lodging.style bytes=')
    assert SECRET not in '\n'.join(caplog.messages)


def test_budget_order_is_current_first_then_newest_then_slot():
    trip = item(4, 'travel.pace', 'Synthetic trip only', day=1, extent='current')
    same_day = item(5, 'diet.spicy', 'Synthetic same day', day=4)
    items = (*ITEMS, trip, same_day)
    assert budget_order(items) == [4, 5, 1, 2, 0, 3]
    assert budget_order(items) == budget_order(tuple(items))   # deterministic


def test_a_long_newest_item_is_skipped_and_the_rest_still_fit(caplog):
    long = item(4, 'travel.interests', 'Synthetic long preference ' + 'x' * 600, day=5)
    items = (*ITEMS, long)
    run = capture(caplog, items, size(ITEMS))
    assert [i['source_id'] for i in json.loads(run.payload)['items']] == [f'source-{n}' for n in range(4)]
    line, = audit(caplog, 'LIO_MEMORY_')
    assert line.startswith('LIO_MEMORY_TRUNCATED run_id=r items=5 dropped=1 slots=travel.interests ')


@pytest.mark.parametrize('error', [InvalidInput('invalid JSON'), Unavailable('stored memory projection mismatch')])
def test_unreadable_stored_memory_is_still_denied(caplog, error):
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'), pytest.raises(RuntimeDenied) as raised:
        memory(Ctx(ITEMS, error), 32768).capture(BINDING)
    assert type(raised.value) is RuntimeDenied and raised.value.__cause__ is error
    assert audit(caplog, 'LIO_MEMORY_') == []


def test_an_owner_mismatch_is_still_denied():
    with pytest.raises(RuntimeDenied) as raised:
        memory(Ctx(ITEMS), 32768, principal=('issuer', 'other')).capture(BINDING)
    assert type(raised.value) is RuntimeDenied and str(raised.value) == 'memory RUN owner mismatch'


def test_a_budget_below_the_empty_envelope_is_configuration_and_still_denies(caplog):
    with pytest.raises(RuntimeDenied) as raised:
        capture(caplog, ITEMS, 1)
    assert type(raised.value) is RuntimeDenied and isinstance(raised.value.__cause__, InvalidInput)
    assert audit(caplog, 'LIO_MEMORY_') == []
