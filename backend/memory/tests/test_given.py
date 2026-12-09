"""P-3 (#2643): the `lio_memory_given` record holds sha256(item_id) only (cj_memory.given)."""
import json
from hashlib import sha256
from types import SimpleNamespace
from unittest import mock

import pytest

from cj_memory import given as g


def run(ids, payload_ids=None):
    items = tuple(SimpleNamespace(command=SimpleNamespace(item_id=i, source_id='s-' + i, text='t ' + i)) for i in ids)
    payload = dict(version='MEMORY-RUN-CONSUME@1', items=[dict(source_id='s-' + i) for i in (payload_ids or ids)])
    return SimpleNamespace(payload=json.dumps(payload).encode(), snapshot=SimpleNamespace(items=items))


@pytest.fixture
def on():
    with mock.patch.dict('os.environ', {g.SWITCH: 'on'}):
        yield


def test_switch_is_off_unless_exactly_on(caplog):
    with mock.patch.dict('os.environ', {}, clear=True):
        assert g.mask_enabled() is False and g.given_effect(run(['a'])) is None
    for value in ('ON', '1', 'true', ' on'):
        with mock.patch.dict('os.environ', {g.SWITCH: value}), caplog.at_level('WARNING', 'cj_usage.audit'):
            assert g.mask_enabled() is False
    assert 'LIO_MEMORY_MASK_INVALID' in caplog.text and 'true' not in caplog.text


def test_digest_is_sha256_of_the_item_id_like_the_erasure_fence():
    assert g.item_digest('history-item-v1:abc') == sha256(b'history-item-v1:abc').hexdigest()
    from cj_memory_withdrawal.erasure_store import reference_digest
    assert g.item_digest('3f1c-uuid') == reference_digest('item', '3f1c-uuid')


def test_record_holds_digests_only_in_payload_order(on):
    value = g.given_effect(run(['b', 'a'], payload_ids=['a', 'b', 'a']))
    assert value.startswith(g.GIVEN_EFFECT)
    record = json.loads(value.removeprefix(g.GIVEN_EFFECT))
    assert record == dict(complete=True, item_sha256=[g.item_digest('a'), g.item_digest('b')])
    assert '"a"' not in value and 'item_ids' not in value and 't a' not in value
    assert g.parse_given(value) == record['item_sha256']


def test_guard_filter_and_nothing_given(on):
    assert g.parse_given(g.given_effect(run(['a', 'b']), keep=lambda c: c.item_id == 'b')) == [g.item_digest('b')]
    assert g.parse_given(g.given_effect(run(['a']), given=False)) == []


def test_an_item_outside_the_snapshot_or_the_id_form_records_nothing(on):
    # Review of #2726: never a complete record that silently skipped an item the model was given.
    assert g.given_effect(run(['a'], payload_ids=['a', 'z'])) is None
    assert g.given_effect(run(['bad id with spaces'])) is None
    assert g.given_effect(run(['x' * 300])) is None
    assert g.parse_given(g.given_effect(run(['history-item-v1:' + '0' * 64]))) == [g.item_digest('history-item-v1:' + '0' * 64)]


def test_unreadable_payload_records_nothing(on):
    broken = SimpleNamespace(payload=b'not json', snapshot=SimpleNamespace(items=()))
    assert g.given_effect(broken) is None and g.given_effect(None) is None


def test_more_than_the_bound_is_recorded_incomplete_and_never_trusted(on):
    ids = ['i%d' % n for n in range(g.MAX_GIVEN + 1)]
    value = g.given_effect(run(ids))
    record = json.loads(value.removeprefix(g.GIVEN_EFFECT))
    assert record['complete'] is False and len(record['item_sha256']) == g.MAX_GIVEN
    assert g.parse_given(value) is None


@pytest.mark.parametrize('value', [
    'lio_memory_used:{"complete":true,"item_sha256":[]}',
    g.GIVEN_EFFECT + '{"complete":true,"item_ids":["a"]}',
    g.GIVEN_EFFECT + '{"complete":true,"item_sha256":["a"]}',
    g.GIVEN_EFFECT + '{"complete":true,"item_sha256":["' + 'A' * 64 + '"]}',
    g.GIVEN_EFFECT + '{"complete":"true","item_sha256":[]}',
    g.GIVEN_EFFECT + '{"complete":true,"item_sha256":[],"extra":1}',
    g.GIVEN_EFFECT + 'not json',
])
def test_anything_but_an_exact_complete_record_is_none(value):
    assert g.parse_given(value) is None
