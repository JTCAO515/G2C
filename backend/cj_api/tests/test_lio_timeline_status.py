"""LIO-timeline-status.1: the per-account limiter and the switch (the data path is covered by lio_timeline_status_pg.py)."""
import os
from unittest.mock import patch

import pytest

from cj_api.lio_timeline_status import AccountLimiter, RateLimited, status_enabled


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_burst_then_refusal_then_refill_per_account():
    clock = Clock()
    limiter = AccountLimiter(burst=12, per_second=6.0, clock=clock)
    for _ in range(12):
        limiter.take('scope-a')
    with pytest.raises(RateLimited):
        limiter.take('scope-a')
    limiter.take('scope-b')  # another account is unaffected
    clock.now += 1.0  # six tokens come back
    for _ in range(6):
        limiter.take('scope-a')
    with pytest.raises(RateLimited):
        limiter.take('scope-a')


def test_idle_accounts_do_not_keep_the_table_growing():
    clock = Clock()
    limiter = AccountLimiter(burst=2, per_second=10.0, clock=clock, capacity=50)
    for index in range(40):
        limiter.take('scope-%d' % index)
    clock.now += 10.0  # every bucket is full again
    for index in range(40, 200):
        limiter.take('scope-%d' % index)
        clock.now += 0.001
    assert len(limiter._buckets) <= 51


def test_switch_is_off_unless_exactly_one():
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop('CJ_LIO_TIMELINE_STATUS', None)
        assert status_enabled() is False
    with patch.dict(os.environ, {'CJ_LIO_TIMELINE_STATUS': '1'}):
        assert status_enabled() is True
    with patch.dict(os.environ, {'CJ_LIO_TIMELINE_STATUS': 'on'}), pytest.raises(ValueError):
        status_enabled()
