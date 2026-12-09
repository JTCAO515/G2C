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


# #2622: CJ_LIO_MEMORY_FENCE_ONLY. Stored Memory that cannot be read gives no Memory, with every fence kept.
from contextlib import contextmanager

from cj_memory.domain import Conflict, StoredItemUnreadable, StoredMemoryUnusable, StoredProjectionMismatch
from cj_memory.runtime import FENCE_ONLY

UNUSABLE = [StoredItemUnreadable('invalid JSON'), StoredProjectionMismatch('stored memory projection mismatch')]


class Tx:
    def __init__(self, repository):
        self.repository = repository

    def lock_scope(self):
        if self.repository.scope_error is not None:
            raise self.repository.scope_error
        return self.repository.epoch

    def require_current(self, snapshot, subject, context):
        raise AssertionError('an epoch-only run never re-reads the stored items')


class Repository:
    def __init__(self, epoch=9):
        self.epoch, self.scope_error, self.transactions = epoch, None, 0

    @contextmanager
    def transaction(self):
        self.transactions += 1
        yield Tx(self)


class FenceService(Service):
    def __init__(self, ctx, repository):
        super().__init__(ctx)
        self.repository = repository


class Guard:
    def __init__(self, principal=('issuer', 'scope')):
        self.principal, self.stages = principal, []

    def __call__(self, stage):
        self.stages.append(stage)
        return self.principal


def fence_memory(error, *, repository=None, guard=None, max_bytes=32768):
    repository = repository or Repository()
    guard = guard or Guard()
    owner = RuntimeMemory(FenceService(Ctx(ITEMS, error), repository), guard, Selection('self', frozenset(SLOTS), max_bytes))
    return owner, repository, guard


@pytest.fixture
def fence_only(monkeypatch):
    monkeypatch.setenv(FENCE_ONLY, 'on')


def test_unusable_classes_keep_their_old_types():
    assert isinstance(UNUSABLE[0], InvalidInput) and isinstance(UNUSABLE[1], Unavailable)
    assert all(isinstance(error, StoredMemoryUnusable) for error in UNUSABLE)


@pytest.mark.parametrize('value', [None, 'off', 'ON', '1', ''])
@pytest.mark.parametrize('error', UNUSABLE)
def test_switch_not_on_still_denies_unusable_memory(monkeypatch, caplog, value, error):
    if value is None:
        monkeypatch.delenv(FENCE_ONLY, raising=False)
    else:
        monkeypatch.setenv(FENCE_ONLY, value)
    owner, repository, _ = fence_memory(error)
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'), pytest.raises(RuntimeDenied) as raised:
        owner.capture(BINDING)
    assert type(raised.value) is RuntimeDenied and raised.value.__cause__ is error
    assert audit(caplog, 'LIO_MEMORY_DEGRADED') == [] and repository.transactions == 0
    invalid = audit(caplog, 'LIO_MEMORY_FENCE_ONLY_INVALID')
    assert invalid == ([] if value in (None, 'off') else [f'LIO_MEMORY_FENCE_ONLY_INVALID value_length={len(value)} mode=off'])


@pytest.mark.parametrize('error', UNUSABLE)
def test_unusable_memory_gives_an_empty_payload_and_an_epoch_fence(fence_only, caplog, error):
    owner, repository, guard = fence_memory(error)
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        run = owner.capture(BINDING)
    assert json.loads(run.payload) == {'version': 'MEMORY-RUN-CONSUME@1', 'items': []}
    assert run.epoch_only and run.snapshot == Context((), 9) and run.principal == ('issuer', 'scope')
    assert 'runtime_fence_only' in guard.stages
    line, = audit(caplog, 'LIO_MEMORY_')
    assert line == f'LIO_MEMORY_DEGRADED run_id=r reason=unusable error={type(error).__name__}'
    assert SECRET not in '\n'.join(caplog.messages) and 'item-' not in line
    assert run.messages('hello')[-1] == {'role': 'user', 'content': 'hello'}


@pytest.mark.parametrize('error', [InvalidInput('typed storage not enabled'), Unavailable('typed storage not enabled'),
                                   Unavailable('scope unavailable'), Conflict('context changed'),
                                   InvalidInput('explicit typed selector and byte bound required')])
def test_configuration_and_other_denials_are_unchanged_with_the_switch_on(fence_only, caplog, error):
    owner, repository, _ = fence_memory(error)
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'), pytest.raises(RuntimeDenied) as raised:
        owner.capture(BINDING)
    assert raised.value.__cause__ is error and repository.transactions == 0
    assert audit(caplog, 'LIO_MEMORY_') == []


def test_an_owner_mismatch_is_denied_before_any_fallback(fence_only):
    owner, repository, _ = fence_memory(UNUSABLE[0], guard=Guard(('issuer', 'other')))
    with pytest.raises(RuntimeDenied) as raised:
        owner.capture(BINDING)
    assert str(raised.value) == 'memory RUN owner mismatch' and repository.transactions == 0


def test_an_identity_change_during_the_fallback_is_denied(fence_only):
    class Changing(Guard):
        def __call__(self, stage):
            super().__call__(stage)
            return ('issuer', 'scope', 'other') if stage == 'runtime_fence_only' else self.principal
    owner, _, _ = fence_memory(UNUSABLE[0], guard=Changing())
    with pytest.raises(RuntimeDenied) as raised:
        owner.capture(BINDING)
    assert str(raised.value) == 'memory identity changed'


def test_a_scope_that_cannot_be_locked_is_denied(fence_only, caplog):
    repository = Repository()
    repository.scope_error = Unavailable('scope unavailable')
    owner, _, _ = fence_memory(UNUSABLE[1], repository=repository)
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'), pytest.raises(RuntimeDenied):
        owner.capture(BINDING)
    assert audit(caplog, 'LIO_MEMORY_') == []


def test_a_budget_below_the_empty_envelope_still_denies(fence_only):
    owner, _, _ = fence_memory(UNUSABLE[0], max_bytes=1)
    with pytest.raises(RuntimeDenied) as raised:
        owner.capture(BINDING)
    assert isinstance(raised.value.__cause__, InvalidInput)


def test_hold_passes_on_the_same_epoch_and_principal(fence_only):
    owner, repository, guard = fence_memory(UNUSABLE[0])
    run = owner.capture(BINDING)
    with run.hold(BINDING) as check:
        check()
    assert guard.stages.count('runtime_publication') == 2


def test_hold_fails_once_memory_changed_during_the_run(fence_only):
    owner, repository, _ = fence_memory(UNUSABLE[0])
    run = owner.capture(BINDING)
    repository.epoch += 1          # a save, edit, pause, withdrawal or erasure
    with pytest.raises(RuntimeDenied) as raised:
        with run.hold(BINDING):
            pass
    assert str(raised.value) == 'memory context changed' and isinstance(raised.value.__cause__, Conflict)


def test_hold_fails_once_the_identity_changed(fence_only):
    guard = Guard()
    owner, _, _ = fence_memory(UNUSABLE[0], guard=guard)
    run = owner.capture(BINDING)
    guard.principal = ('issuer', 'scope', 'other')
    with pytest.raises(RuntimeDenied) as raised:
        with run.hold(BINDING):
            pass
    assert str(raised.value) == 'memory identity changed'


def test_a_history_run_keeps_the_epoch_fence_and_its_reference_checks(fence_only):
    from cj_memory.erasure_fence import HistoryRuntimeRun, References
    owner, repository, _ = fence_memory(UNUSABLE[0])
    checked = []

    class Recorded(References):
        def require_current(self, tx):
            checked.append(tx)
    history = HistoryRuntimeRun(owner.capture(BINDING), Recorded(frozenset(), frozenset()))
    assert history.epoch_only and history.snapshot == Context((), 9)
    with history.hold(BINDING) as check:
        check()
    assert len(checked) == 2
    repository.epoch += 1
    with pytest.raises(RuntimeDenied):
        with history.hold(BINDING):
            pass


# #2721: a RUN that gives the model no Memory although items may be saved says so (memory_unavailable).
def test_memory_unavailable_only_when_no_item_reaches_the_model(caplog, monkeypatch):
    assert not capture(caplog, ITEMS, size(ITEMS)).memory_unavailable                 # every item given
    assert not capture(caplog, ITEMS, size(ITEMS) - 1).memory_unavailable             # truncated, some given
    assert capture(caplog, ITEMS[1:2], size(ITEMS[1:2]) - 1).memory_unavailable       # every item past the budget
    assert not capture(caplog, (), size(())).memory_unavailable                       # nothing saved: empty is true
    monkeypatch.setenv(FENCE_ONLY, 'on')
    owner, _, _ = fence_memory(UNUSABLE[0])
    run = owner.capture(BINDING)
    assert run.epoch_only and run.memory_unavailable                                  # fence-only RUN


def test_a_history_run_keeps_memory_unavailable(caplog):
    from cj_memory.erasure_fence import HistoryRuntimeRun, References
    for items, budget, expected in ((ITEMS[1:2], size(ITEMS[1:2]) - 1, True), (ITEMS, size(ITEMS), False)):
        history = HistoryRuntimeRun(capture(caplog, items, budget), References(frozenset(), frozenset()))
        assert history.memory_unavailable is expected
