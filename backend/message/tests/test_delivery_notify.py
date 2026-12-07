"""CJ_MESSAGE_DELIVERY_NOTIFY (#2239): enqueue() adds an empty pg_notify only when the switch is exactly '1'.

Real PG (commit delivers, rollback does not, LISTENer wakes within 1 s): scripts/hk_delivery_notify_local_check.py.
"""
import pytest

from cj_message.postgres import Transaction, delivery_notify_enabled
from cj_message.domain import Receipt

INSERT = 'INSERT INTO cj_message_delivery (scope, message_id, run_id) VALUES (%s,%s,%s)'
NOTIFY = "SELECT pg_notify('cj_message_delivery', '')"


class Cursor:
    def __init__(self):
        self.statements = []

    def execute(self, sql, args=()):
        self.statements.append((sql, args))


def enqueue():
    cursor = Cursor()
    Transaction(cursor, 'scope-a').enqueue(Receipt('m1', 'chat', 'g1', 1, 'run-1', 'sha'))
    return cursor.statements


@pytest.mark.parametrize('value', [None, '0'])
def test_off_by_default_keeps_the_exact_single_insert(monkeypatch, value):
    if value is None:
        monkeypatch.delenv('CJ_MESSAGE_DELIVERY_NOTIFY', raising=False)
    else:
        monkeypatch.setenv('CJ_MESSAGE_DELIVERY_NOTIFY', value)
    assert delivery_notify_enabled() is False
    assert enqueue() == [(INSERT, ('scope-a', 'm1', 'run-1'))]


def test_on_adds_one_empty_notification_after_the_insert(monkeypatch):
    monkeypatch.setenv('CJ_MESSAGE_DELIVERY_NOTIFY', '1')
    statements = enqueue()
    assert statements == [(INSERT, ('scope-a', 'm1', 'run-1')), (NOTIFY, ())]
    # The notification carries nothing of the message: no parameters, a constant empty payload.
    assert 'scope-a' not in statements[1][0] and 'm1' not in statements[1][0] and 'run-1' not in statements[1][0]


@pytest.mark.parametrize('value', ['', 'true', '2', ' 1', 'on'])
def test_anything_else_is_refused_before_any_write(monkeypatch, value):
    monkeypatch.setenv('CJ_MESSAGE_DELIVERY_NOTIFY', value)
    with pytest.raises(ValueError, match='explicit_message_delivery_notify_0_or_1_required'):
        delivery_notify_enabled()
    cursor = Cursor()
    with pytest.raises(ValueError):
        Transaction(cursor, 'scope-a').enqueue(Receipt('m1', 'chat', 'g1', 1, 'run-1', 'sha'))
    assert cursor.statements == []
