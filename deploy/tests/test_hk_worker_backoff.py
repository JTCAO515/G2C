"""CJ_WORKER_IDLE_BACKOFF_SECONDS: idle worker rounds back off; default 1 keeps the fixed 1s wait."""
import pytest

from deploy.hk import entrypoint


def waits(cap, rounds):
    pause, seen = 1, []
    for had_work in rounds:
        pause = entrypoint.idle_sleep(pause, had_work, cap)
        seen.append(pause)
    return seen


def test_default_and_one_are_the_fixed_second(monkeypatch):
    monkeypatch.delenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', raising=False)
    assert entrypoint.idle_backoff_cap() == 1
    monkeypatch.setenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', '1')
    assert entrypoint.idle_backoff_cap() == 1
    assert waits(1, [False] * 5 + [True, False]) == [1] * 7


def test_idle_rounds_double_up_to_the_cap():
    assert waits(5, [False] * 5) == [2, 4, 5, 5, 5]
    assert waits(2, [False] * 3) == [2, 2, 2]
    assert waits(4, [False] * 4) == [2, 4, 4, 4]


def test_a_round_with_work_returns_to_one_second_at_once():
    assert waits(5, [False, False, True, False]) == [2, 4, 1, 2]


def test_cap_stays_below_the_heartbeat_deadline():
    assert max(waits(5, [False] * 10)) < 15


@pytest.mark.parametrize('value', ['0', '6', '', 'abc', '-1', '2.5', ' 3', '10'])
def test_invalid_values_fail_at_startup(monkeypatch, value):
    monkeypatch.setenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', value)
    with pytest.raises(ValueError):
        entrypoint.idle_backoff_cap()


@pytest.mark.parametrize('value,cap', [('2', 2), ('3', 3), ('4', 4), ('5', 5)])
def test_valid_values(monkeypatch, value, cap):
    monkeypatch.setenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', value)
    assert entrypoint.idle_backoff_cap() == cap
