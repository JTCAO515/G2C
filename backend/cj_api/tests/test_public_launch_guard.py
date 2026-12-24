"""Unit tests for public-launch anti-abuse, free-tier quota, suspension, and LLM daily cost breaker (#3648)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import logging
import re

import pytest

from cj_api.public_launch_guard import (
    ALL_SWITCHES,
    CostAlertEvent,
    CostLedgerUpdate,
    DailyCostState,
    FreeTierQuotaConfig,
    FreeTierQuotaGuard,
    GlobalDailyCostBreaker,
    GlobalDailyCostConfig,
    InMemoryCostLedgerStore,
    InMemoryDailyQuotaStore,
    InMemorySlidingWindowStore,
    InMemorySubjectBlocklistStore,
    RegistrationAbuseConfig,
    RegistrationAbuseGuard,
    SWITCH_BLOCKED_SUBJECTS_JSON,
    SWITCH_FREE_DAILY_TURNS_LIMIT,
    SWITCH_FREE_RPM_LIMIT,
    SWITCH_LLM_COST_BREAKER_FORCE_OPEN,
    SWITCH_LLM_DAILY_BUDGET_USD,
    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO,
    SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS,
    SWITCH_SIGNUP_EMAIL_DAILY_LIMIT,
    SWITCH_SIGNUP_IP_DAILY_LIMIT,
    SWITCH_SIGNUP_IP_HOURLY_LIMIT,
    SlidingWindowCheckResult,
    USD_TO_MICRO_USD,
    hash_identifier,
    normalize_email,
    normalize_ip,
    usd_to_micro_usd,
)


class FakeClock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeWallClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, *, hours: float = 0, minutes: float = 0, seconds: float = 0, days: float = 0) -> None:
        self.now += timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)


def test_switch_constants_complete_and_unique():
    assert len(ALL_SWITCHES) == 10
    assert len(set(ALL_SWITCHES)) == 10


def test_normalization_and_hashing():
    assert normalize_email('  Alice.Smith@Example.COM ') == 'alice.smith@example.com'
    assert normalize_ip('::ffff:203.0.113.7') == '203.0.113.7'
    assert normalize_ip('2001:0db8:0000:0000:0000:0000:0000:0001') == '2001:db8::1'
    digest = hash_identifier('alice.smith@example.com')
    assert re.fullmatch(r'[0-9a-f]{16}', digest) is not None
    assert hash_identifier('alice.smith@example.com', salt='s1') != digest
    with pytest.raises(ValueError):
        normalize_ip('203.0.113.7%eth0')
    with pytest.raises(ValueError):
        normalize_email('not-an-email')
    with pytest.raises(ValueError):
        usd_to_micro_usd(0.1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        usd_to_micro_usd(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        usd_to_micro_usd('0.0000001')
    with pytest.raises(ValueError):
        usd_to_micro_usd(Decimal('NaN'))
    assert usd_to_micro_usd('12.345678') == 12_345_678
    assert usd_to_micro_usd(Decimal('0.1') + Decimal('0.2')) == 300_000


def test_registration_ip_hourly_and_daily_limits_with_retry_after():
    clock = FakeClock()
    guard = RegistrationAbuseGuard(
        RegistrationAbuseConfig(
            ip_hourly_limit=2,
            ip_daily_limit=3,
            email_cooldown_seconds=0,
            email_daily_limit=10,
        ),
        clock=clock,
    )

    d1 = guard.check_and_record('203.0.113.10', 'one@example.com')
    assert d1.allowed and d1.status_code == 200 and d1.remaining == 1

    # IPv4-mapped IPv6 shares the same IPv4 bucket.
    d2 = guard.check_and_record('::ffff:203.0.113.10', 'two@example.com')
    assert d2.allowed and d2.remaining == 0

    blocked_hour = guard.check_and_record('203.0.113.10', 'three@example.com')
    assert not blocked_hour.allowed
    assert blocked_hour.status_code == 429
    assert blocked_hour.code == 'signup_ip_hourly_limit_exceeded'
    assert blocked_hour.retry_after_seconds == 3600
    assert blocked_hour.headers() == {'Retry-After': '3600'}

    # Advance past 1 hour: 3rd attempt succeeds, 4th hits daily cap.
    clock.advance(3601)
    d3 = guard.check_and_record('203.0.113.10', 'three@example.com')
    assert d3.allowed

    blocked_day = guard.check_and_record('203.0.113.10', 'four@example.com')
    assert not blocked_day.allowed
    assert blocked_day.status_code == 429
    assert blocked_day.code == 'signup_ip_daily_limit_exceeded'
    assert blocked_day.retry_after_seconds > 80_000

    # After 24h from first attempt, one slot reopens.
    clock.advance(86_400 - 3600)
    assert guard.check_and_record('203.0.113.10', 'four@example.com').allowed


def test_registration_email_cooldown_daily_cap_and_atomic_rejection():
    clock = FakeClock()
    guard = RegistrationAbuseGuard(
        RegistrationAbuseConfig(
            ip_hourly_limit=2,
            ip_daily_limit=10,
            email_cooldown_seconds=60,
            email_daily_limit=2,
        ),
        clock=clock,
    )

    assert guard.check_and_record('198.51.100.1', 'User@Example.COM').allowed

    # Blocked by cooldown from a DIFFERENT IP; must not burn IP2's hourly quota!
    clock.advance(15)
    cooled = guard.check_and_record('198.51.100.2', 'user@example.com')
    assert not cooled.allowed
    assert cooled.status_code == 429
    assert cooled.code == 'signup_email_cooldown_active'
    assert cooled.retry_after_seconds == 45

    # IP2 should still have its full hourly quota of 2 after cooldown refusal.
    assert guard.check_and_record('198.51.100.2', 'other1@example.com').allowed
    assert guard.check_and_record('198.51.100.2', 'other2@example.com').allowed

    # After cooldown expires, email can send its 2nd daily code from IP3, then hits daily cap.
    clock.advance(46)
    assert guard.check_and_record('198.51.100.3', 'user@example.com').allowed
    clock.advance(61)
    daily_blocked = guard.check_and_record('198.51.100.4', 'user@example.com')
    assert not daily_blocked.allowed
    assert daily_blocked.code == 'signup_email_daily_limit_exceeded'
    assert daily_blocked.status_code == 429
    assert daily_blocked.retry_after_seconds > 86_000


def test_registration_bucket_eviction_and_store_isolation():
    clock = FakeClock()
    guard = RegistrationAbuseGuard(
        RegistrationAbuseConfig(
            ip_hourly_limit=5,
            ip_daily_limit=5,
            email_cooldown_seconds=120,
            email_daily_limit=2,
            max_buckets=3,
        ),
        clock=clock,
    )

    # Record victim email from first IP.
    assert guard.check_and_record('203.0.113.1', 'victim@example.com').allowed

    # Flood with random IPs & distinct decoy emails? First verify IP flood alone cannot evict email bucket.
    for idx in range(2, 12):
        assert guard.check_and_record(f'203.0.113.{idx}', None).allowed

    counts = guard.bucket_counts()
    assert counts['ip_buckets'] <= 3
    assert counts['email_buckets'] == 1

    # Victim email cooldown MUST still be intact despite IP bucket flood.
    blocked = guard.check_and_record('203.0.113.200', 'victim@example.com')
    assert not blocked.allowed and blocked.code == 'signup_email_cooldown_active'

    # Explicit prune removes buckets after TTL expiry.
    clock.advance(86_401)
    pruned = guard.prune_expired()
    assert pruned['ip_buckets_pruned'] == 3
    assert pruned['email_buckets_pruned'] == 1
    assert guard.bucket_counts() == {'ip_buckets': 0, 'email_buckets': 0}


def test_registration_zero_pii_in_logs(caplog):
    raw_ip = '203.0.113.42'
    raw_email = 'Secret.Traveler@Example.ORG'
    clock = FakeClock()
    guard = RegistrationAbuseGuard(
        RegistrationAbuseConfig(
            ip_hourly_limit=1,
            ip_daily_limit=5,
            email_cooldown_seconds=60,
            email_daily_limit=5,
        ),
        clock=clock,
    )

    with caplog.at_level(logging.DEBUG, logger='cj_usage.audit'):
        assert guard.check_and_record(raw_ip, raw_email).allowed
        assert not guard.check_and_record(raw_ip, raw_email).allowed
        assert not guard.check_and_record('bad-ip-literal', raw_email).allowed
        assert not guard.check_and_record(raw_ip, 'broken-email-literal').allowed

    log_text = caplog.text
    assert raw_ip not in log_text
    assert raw_email not in log_text
    assert raw_email.lower() not in log_text
    assert 'bad-ip-literal' not in log_text
    assert 'broken-email-literal' not in log_text
    assert hash_identifier(raw_ip) in log_text
    assert hash_identifier(normalize_email(raw_email)) in log_text


def test_free_tier_rpm_daily_quota_suspension_and_exemptions(caplog):
    clock = FakeClock()
    wall = FakeWallClock(datetime(2026, 12, 25, 23, 50, 0, tzinfo=timezone.utc))
    banned_subject = 'subj-banned-secret-999'
    normal_subject = 'subj-normal-user-111'

    guard = FreeTierQuotaGuard.from_env(
        {
            SWITCH_FREE_DAILY_TURNS_LIMIT: '3',
            SWITCH_FREE_RPM_LIMIT: '2',
            SWITCH_BLOCKED_SUBJECTS_JSON: json.dumps([banned_subject]),
        },
        clock=clock,
        wall_clock=wall,
    )
    assert banned_subject not in repr(guard.config)

    with caplog.at_level(logging.DEBUG, logger='cj_usage.audit'):
        # Banned subject immediately returns 403 account_suspended on guarded actions.
        denied = guard.check_and_record(banned_subject, action='chat_turn', path='/v1/messages')
        assert not denied.allowed
        assert denied.status_code == 403
        assert denied.code == 'account_suspended'

        # Account deletion/erasure and order lookup/refund MUST remain exempt!
        for action, path in (
            ('account_delete', '/v1/account/delete'),
            ('account_erasure', '/v1/account/erasure'),
            ('order_status', '/v1/commerce/orders/ord-1'),
            ('refund', '/v1/orders/ord-1/refund'),
        ):
            ok = guard.check_and_record(banned_subject, action=action, path=path)
            assert ok.allowed and ok.status_code == 200 and ok.code == 'exempt_path'

        # Path-only exemption and traversal rejection.
        assert guard.check_and_record(banned_subject, action='http', path='/v1/account/delete').allowed
        assert not guard.check_and_record(banned_subject, action='http', path='/v1/orders-abuse').allowed
        assert not guard.check_and_record(banned_subject, action='http', path='/v1/orders/../chat').allowed

        # Normal user: 2 RPM allowed, 3rd within 1 minute hits RPM without burning daily quota (still 1 left).
        assert guard.check_and_record(normal_subject).remaining == 2
        assert guard.check_and_record(normal_subject).remaining == 1
        rpm_blocked = guard.check_and_record(normal_subject)
        assert not rpm_blocked.allowed
        assert rpm_blocked.status_code == 429
        assert rpm_blocked.code == 'free_rpm_limit_exceeded'
        assert rpm_blocked.retry_after_seconds == 60

        # Advance 61s: 3rd daily turn succeeds (remaining 0), 4th hits daily cap.
        clock.advance(61)
        last = guard.check_and_record(normal_subject)
        assert last.allowed and last.remaining == 0
        clock.advance(61)
        daily_blocked = guard.check_and_record(normal_subject)
        assert not daily_blocked.allowed
        assert daily_blocked.status_code == 429
        assert daily_blocked.code == 'free_daily_quota_exceeded'
        assert daily_blocked.retry_after_seconds > 0

        # Exhausted user can still delete account / check orders.
        assert guard.check_and_record(normal_subject, action='order_status', path='/v1/orders/1').allowed

        # Dynamic suspend / unsuspend via pluggable store.
        guard.suspend(normal_subject)
        assert guard.is_suspended(normal_subject)
        assert guard.check_and_record(normal_subject, action='chat_turn').code == 'account_suspended'
        guard.unsuspend(normal_subject)
        assert not guard.is_suspended(normal_subject)

        # Roll over UTC midnight: daily quota resets automatically.
        wall.advance(minutes=15)
        clock.advance(61)
        reset_ok = guard.check_and_record(normal_subject)
        assert reset_ok.allowed and reset_ok.remaining == 2

    assert banned_subject not in caplog.text
    assert normal_subject not in caplog.text
    assert hash_identifier(banned_subject) in caplog.text


def test_global_daily_cost_breaker_warn_trip_rollover_and_force_open():
    events: list[CostAlertEvent] = []
    wall = FakeWallClock(datetime(2026, 12, 25, 15, 0, 0, tzinfo=timezone.utc))
    # Asia/Shanghai: 2026-12-25 15:00 UTC == 2026-12-25 23:00 CST (+08:00).
    breaker = GlobalDailyCostBreaker.from_env(
        {
            SWITCH_LLM_DAILY_BUDGET_USD: '10.00',
            SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '0.8',
            SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
        },
        day_timezone='Asia/Shanghai',
        on_alert=events.append,
        wall_clock=wall,
    )

    assert breaker.check().allowed
    # 79.9999% -> no warning yet.
    breaker.record_cost_micro_usd(8 * USD_TO_MICRO_USD - 1)
    assert events == []

    # Exact 80% -> emits budget_warning once.
    breaker.record_cost_micro_usd(1)
    assert [e.event_type for e in events] == ['budget_warning']

    # 90% -> no duplicate warning.
    breaker.record_cost_micro_usd(1 * USD_TO_MICRO_USD)
    assert [e.event_type for e in events] == ['budget_warning']

    # Pre-call check rejects an oversized request without tripping the breaker for smaller calls.
    would_exceed = breaker.check(estimated_micro_usd=2 * USD_TO_MICRO_USD)
    assert not would_exceed.allowed
    assert would_exceed.status_code == 503
    assert would_exceed.code == 'service_budget_paused'
    assert would_exceed.metadata['reason'] == 'budget_would_exceed'
    assert breaker.check(estimated_micro_usd=1 * USD_TO_MICRO_USD).allowed

    # Reaching 100% -> trips hard breaker and returns 503 service_budget_paused.
    breaker.record_cost_usd('1.00')
    assert [e.event_type for e in events] == ['budget_warning', 'budget_tripped']
    tripped = breaker.check()
    assert not tripped.allowed
    assert tripped.status_code == 503
    assert tripped.code == 'service_budget_paused'
    assert breaker.snapshot()['tripped'] is True
    assert breaker.snapshot()['day_key'] == '2026-12-25'

    # Cross Beijing midnight (16:00 UTC -> 2026-12-26 00:05 CST) -> auto-reset!
    wall.advance(hours=1, minutes=5)
    after_reset = breaker.check()
    assert after_reset.allowed
    assert after_reset.remaining == 10 * USD_TO_MICRO_USD
    assert breaker.snapshot()['day_key'] == '2026-12-26'
    assert [e.event_type for e in events] == ['budget_warning', 'budget_tripped', 'budget_reset']

    # Force-open immediately blocks and does NOT auto-reset across midnight.
    breaker.set_force_open(True)
    forced = breaker.check()
    assert not forced.allowed and forced.status_code == 503 and forced.code == 'service_budget_paused'
    assert forced.metadata['reason'] == 'force_open'

    wall.advance(days=1)
    still_forced = breaker.check()
    assert not still_forced.allowed and still_forced.status_code == 503
    assert still_forced.metadata['reason'] == 'force_open'
    assert breaker.snapshot()['day_key'] == '2026-12-27'


def test_global_cost_breaker_default_budget_is_fail_closed_and_callback_errors_do_not_break():
    def boom(_event: CostAlertEvent) -> None:
        raise RuntimeError('alert sink offline')

    # Unconfigured env defaults to $0 budget -> paused (fail-closed).
    default_breaker = GlobalDailyCostBreaker.from_env({}, on_alert=boom)
    d = default_breaker.check()
    assert not d.allowed and d.status_code == 503 and d.code == 'service_budget_paused'
    # Recording still trips cleanly even when alert sink raises.
    state = default_breaker.record_cost_micro_usd(100)
    assert state.tripped is True and state.spent_micro_usd == 100


def test_invalid_env_values_fail_closed_without_leaking_values(caplog):
    secret_marker = 'super-secret-subject-do-not-log'
    with caplog.at_level(logging.DEBUG, logger='cj_usage.audit'):
        reg = RegistrationAbuseGuard.from_env({
            SWITCH_SIGNUP_IP_HOURLY_LIMIT: 'abc',
            SWITCH_SIGNUP_IP_DAILY_LIMIT: '-5',
            SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS: '1.5',
            SWITCH_SIGNUP_EMAIL_DAILY_LIMIT: '999999',
        })
        assert reg.config.config_invalid is True
        d_reg = reg.check_and_record('203.0.113.1', 'a@example.com')
        assert not d_reg.allowed and d_reg.status_code == 503 and d_reg.code == 'guard_misconfigured'

        quota_bad_limits = FreeTierQuotaGuard.from_env({
            SWITCH_FREE_DAILY_TURNS_LIMIT: '-1',
            SWITCH_FREE_RPM_LIMIT: 'ten',
        })
        assert quota_bad_limits.config.config_invalid is True
        d_quota = quota_bad_limits.check_and_record('user-1')
        assert not d_quota.allowed and d_quota.status_code == 503 and d_quota.code == 'guard_misconfigured'
        assert quota_bad_limits.check_and_record('user-1', action='account_delete').allowed

        quota_bad_list = FreeTierQuotaGuard.from_env({
            SWITCH_BLOCKED_SUBJECTS_JSON: f'["{secret_marker}", "{secret_marker}"]',
        })
        assert quota_bad_list.config.block_all is True
        d_block = quota_bad_list.check_and_record('any-user', action='chat_turn')
        assert not d_block.allowed and d_block.status_code == 403 and d_block.code == 'account_suspended'
        assert quota_bad_list.check_and_record('any-user', path='/v1/account/delete').allowed

        cost_bad_budget = GlobalDailyCostBreaker.from_env({SWITCH_LLM_DAILY_BUDGET_USD: '-10'})
        assert cost_bad_budget.config.config_invalid is True
        assert not cost_bad_budget.check().allowed and cost_bad_budget.check().code == 'service_budget_paused'

        cost_bad_ratio = GlobalDailyCostBreaker.from_env({
            SWITCH_LLM_DAILY_BUDGET_USD: '50',
            SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '1.5',
        })
        assert cost_bad_ratio.config.config_invalid is True
        assert not cost_bad_ratio.check().allowed

        cost_bad_force = GlobalDailyCostBreaker.from_env({
            SWITCH_LLM_DAILY_BUDGET_USD: '50',
            SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'maybe',
        })
        assert cost_bad_force.config.config_invalid is True
        assert cost_bad_force.config.force_open is True
        assert not cost_bad_force.check().allowed

    assert secret_marker not in caplog.text
    assert 'maybe' not in caplog.text


def test_pluggable_stores_and_thread_safety_under_contention():
    # Registration guard: exactly ip_hourly_limit requests succeed across 32 concurrent threads.
    reg = RegistrationAbuseGuard(
        RegistrationAbuseConfig(
            ip_hourly_limit=5,
            ip_daily_limit=10,
            email_cooldown_seconds=0,
            email_daily_limit=100,
        ),
        ip_store=InMemorySlidingWindowStore(max_buckets=100),
        email_store=InMemorySlidingWindowStore(max_buckets=100),
    )
    with ThreadPoolExecutor(max_workers=16) as pool:
        reg_results = list(pool.map(
            lambda i: reg.check_and_record('203.0.113.55', f'u{i}@example.com').allowed,
            range(32),
        ))
    assert sum(reg_results) == 5

    # Free-tier guard: exactly daily_turns_limit requests succeed across 32 concurrent threads.
    quota = FreeTierQuotaGuard(
        FreeTierQuotaConfig(daily_turns_limit=7, rpm_limit=100),
        blocklist_store=InMemorySubjectBlocklistStore(),
        daily_store=InMemoryDailyQuotaStore(),
        rpm_store=InMemorySlidingWindowStore(default_ttl=60.0),
    )
    with ThreadPoolExecutor(max_workers=16) as pool:
        quota_results = list(pool.map(
            lambda _: quota.check_and_record('concurrent-user').allowed,
            range(32),
        ))
    assert sum(quota_results) == 7

    # Cost breaker: 100 concurrent increments of 100_000 micro-USD == exact 10 USD, 1 warn, 1 trip.
    alerts: list[CostAlertEvent] = []
    breaker = GlobalDailyCostBreaker(
        GlobalDailyCostConfig(
            daily_budget_micro_usd=10 * USD_TO_MICRO_USD,
            warn_ratio=Decimal('0.8'),
        ),
        store=InMemoryCostLedgerStore(),
        on_alert=alerts.append,
    )
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda _: breaker.record_cost_micro_usd(100_000), range(100)))

    snap = breaker.snapshot()
    assert snap['spent_micro_usd'] == 10 * USD_TO_MICRO_USD
    assert snap['request_count'] == 100
    assert snap['tripped'] is True
    assert [a.event_type for a in alerts].count('budget_warning') == 1
    assert [a.event_type for a in alerts].count('budget_tripped') == 1
    assert isinstance(InMemoryCostLedgerStore().get_state('2026-12-25'), DailyCostState)


def test_real_g2c_account_cleanup_and_order_exemptions_and_traversal_rejection():
    banned_subject = 'subj-suspended-compliance-check'
    guard = FreeTierQuotaGuard.from_env({SWITCH_BLOCKED_SUBJECTS_JSON: json.dumps([banned_subject])})

    real_exempt_paths = (
        '/v1/account-cleanup-operations',
        '/v1/account-cleanup-operations/op-1',
        '/v1/account-cleanup-operations/op-1/confirmation',
        '/v1/account-cleanup-preparations',
        '/v1/account-cleanup-preparations?action_id=act-1',
        '/v1/account-cleanup-progress',
        '/v1/account-cleanup-progress?operation_id=op-1',
        '/v1/cleanup-devices',
        '/v1/cleanup-device-calls',
        '/v1/cleanup-device-calls/inv-1',
        '/v1/cleanup-device-receipts',
        '/v1/cleanup-device-completions/inv-1',
        '/v2/cleanup-devices',
        '/v2/cleanup-device-calls',
        '/v2/cleanup-device-calls/inv-2',
        '/v2/cleanup-device-receipts',
        '/v2/cleanup-device-completions/inv-2',
        '/v3/cleanup-devices',
        '/v3/cleanup-device-calls',
        '/v3/cleanup-device-calls/inv-3',
        '/v3/cleanup-device-receipts',
        '/v3/cleanup-device-registrations',
        '/v3/cleanup-device-call-actions',
        '/v4/cleanup-devices',
        '/v4/cleanup-device-calls',
        '/v4/cleanup-device-calls/inv-4',
        '/v4/cleanup-device-receipts',
        '/v4/cleanup-device-registrations',
        '/v4/cleanup-device-call-actions',
        '/v1/commerce/orders/ord-1',
        '/v1/commerce/orders/ord-1/refund',
        '/v1/orders/ord-1',
        '/v1/orders/ord-1/refund',
    )
    for path in real_exempt_paths:
        decision = guard.check_and_record(banned_subject, action='http', path=path)
        assert decision.allowed and decision.status_code == 200 and decision.code == 'exempt_path', path

    non_exempt_and_bypass_paths = (
        '/v1/account-cleanup-operations-evil',
        '/v1/cleanup-devices-abuse',
        '/v1/commerce/esim/orders',
        '/v1/orders/..\\chat',
        '/v1/orders/\\../chat',
        '/v1/orders/1\\..\\..\\chat',
        '/v1/orders/1 ',
        '/v1/orders/%2e%2e/chat',
        '/v1/orders//chat',
        '/v1/orders/./chat',
        '/v1/orders/;chat',
        '/v1/orders/1\n',
        '/v1/orders/1\x00',
        '/v1/orders/\u200b1',
        '/v1/orders/../chat',
        '/v1/account-cleanup-operations/..\\messages',
        '/v1/account-cleanup-operations/%2e%2e/messages',
    )
    for path in non_exempt_and_bypass_paths:
        assert guard.is_exempt(path=path) is False, path
        decision = guard.check_and_record(banned_subject, action='http', path=path)
        assert not decision.allowed and decision.status_code == 403 and decision.code == 'account_suspended', path


def test_atomic_store_protocols_called_and_safe_under_contention():
    class SpySlidingWindowStore(InMemorySlidingWindowStore):
        def __init__(self) -> None:
            super().__init__()
            self.check_and_record_calls = 0

        def check_and_record(self, *args, **kwargs) -> SlidingWindowCheckResult:
            self.check_and_record_calls += 1
            return super().check_and_record(*args, **kwargs)

    class SpyDailyQuotaStore(InMemoryDailyQuotaStore):
        def __init__(self) -> None:
            super().__init__()
            self.check_and_increment_calls = 0

        def check_and_increment(self, day_key: str, subject_hash: str, limit: int) -> tuple[bool, int]:
            self.check_and_increment_calls += 1
            return super().check_and_increment(day_key, subject_hash, limit)

    class SpyCostLedgerStore(InMemoryCostLedgerStore):
        def __init__(self) -> None:
            super().__init__()
            self.add_cost_calls = 0

        def add_cost(self, *args, **kwargs) -> CostLedgerUpdate:
            self.add_cost_calls += 1
            return super().add_cost(*args, **kwargs)

    ip_store = SpySlidingWindowStore()
    email_store = SpySlidingWindowStore()
    reg = RegistrationAbuseGuard(
        RegistrationAbuseConfig(ip_hourly_limit=3, ip_daily_limit=5, email_cooldown_seconds=60, email_daily_limit=5),
        ip_store=ip_store,
        email_store=email_store,
    )
    assert reg.check_and_record('203.0.113.10', 'atomic@example.com').allowed
    assert reg.check_and_record('203.0.113.11', None).allowed
    assert ip_store.check_and_record_calls == 2
    assert email_store.check_and_record_calls == 1

    # Direct atomic multi-window + cooldown test on InMemorySlidingWindowStore.
    sw = InMemorySlidingWindowStore()
    r1 = sw.check_and_record('k', 100.0, windows=((60.0, 2), (3600.0, 2)), cooldown_seconds=10.0)
    assert r1.allowed and r1.counts == (1, 1)
    r_cool = sw.check_and_record('k', 105.0, windows=((60.0, 2), (3600.0, 2)), cooldown_seconds=10.0)
    assert not r_cool.allowed and r_cool.cooldown_violated and r_cool.retry_after_seconds == 5
    r2 = sw.check_and_record('k', 111.0, windows=((60.0, 2), (3600.0, 2)), cooldown_seconds=10.0)
    assert r2.allowed and r2.counts == (2, 2)
    r_win = sw.check_and_record('k', 125.0, windows=((60.0, 2), (3600.0, 2)), cooldown_seconds=10.0)
    assert not r_win.allowed and r_win.violated_window_seconds == 60.0
    assert sw.count_since('k', 0.0) == 2

    # Daily quota atomic check_and_increment via guard and direct contention.
    daily_store = SpyDailyQuotaStore()
    rpm_store = SpySlidingWindowStore()
    quota = FreeTierQuotaGuard(
        FreeTierQuotaConfig(daily_turns_limit=2, rpm_limit=10),
        daily_store=daily_store,
        rpm_store=rpm_store,
    )
    assert quota.check_and_record('u-atomic').allowed
    assert daily_store.check_and_increment_calls == 1
    assert rpm_store.check_and_record_calls == 1

    direct_daily = InMemoryDailyQuotaStore()
    assert direct_daily.check_and_increment('2026-12-25', 'h0', 0) == (False, 0)
    with ThreadPoolExecutor(max_workers=16) as pool:
        outcomes = list(pool.map(lambda _: direct_daily.check_and_increment('2026-12-25', 'h1', 6)[0], range(32)))
    assert sum(outcomes) == 6
    assert direct_daily.get_count('2026-12-25', 'h1') == 6

    # Cost ledger atomic add_cost via guard and direct allow_trip=False.
    cost_store = SpyCostLedgerStore()
    breaker = GlobalDailyCostBreaker(
        GlobalDailyCostConfig(daily_budget_micro_usd=2 * USD_TO_MICRO_USD, warn_ratio=Decimal('0.8')),
        store=cost_store,
    )
    breaker.record_cost_micro_usd(USD_TO_MICRO_USD)
    assert cost_store.add_cost_calls == 1

    direct_cost = InMemoryCostLedgerStore()
    no_trip = direct_cost.add_cost(
        '2026-12-25',
        500,
        budget_micro_usd=0,
        warn_ratio=Decimal('0.8'),
        allow_trip=False,
    )
    assert no_trip.state.spent_micro_usd == 500
    assert no_trip.state.request_count == 1
    assert no_trip.state.tripped is False
    assert no_trip.warn_triggered is False
    assert no_trip.trip_triggered is False


def test_unicode_digits_and_whitespace_blocklist_fail_closed():
    reg = RegistrationAbuseGuard.from_env({SWITCH_SIGNUP_IP_HOURLY_LIMIT: '١٠'})
    assert reg.config.config_invalid is True
    assert reg.check_and_record('203.0.113.1', 'a@example.com').code == 'guard_misconfigured'

    quota_digits = FreeTierQuotaGuard.from_env({SWITCH_FREE_DAILY_TURNS_LIMIT: '٣'})
    assert quota_digits.config.config_invalid is True
    assert quota_digits.check_and_record('u1').code == 'guard_misconfigured'

    cost_digits = GlobalDailyCostBreaker.from_env({
        SWITCH_LLM_DAILY_BUDGET_USD: '١٠.٥',
        SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '٠.٨',
    })
    assert cost_digits.config.config_invalid is True
    assert cost_digits.check().code == 'service_budget_paused'

    with pytest.raises(ValueError):
        usd_to_micro_usd('١٠.٥')

    # Empty string stays valid/open; whitespace-only fails closed (block_all=True).
    assert FreeTierQuotaGuard.from_env({SWITCH_BLOCKED_SUBJECTS_JSON: ''}).config.block_all is False
    for raw_ws in ('   ', '\t\n'):
        ws_guard = FreeTierQuotaGuard.from_env({SWITCH_BLOCKED_SUBJECTS_JSON: raw_ws})
        assert ws_guard.config.block_all is True
        blocked = ws_guard.check_and_record('u1', action='chat_turn')
        assert not blocked.allowed and blocked.status_code == 403 and blocked.code == 'account_suspended'
        assert ws_guard.check_and_record('u1', path='/v1/account-cleanup-operations').allowed


def test_lru_refreshes_on_denied_reads_for_rate_limit_and_daily_quota():
    clock = FakeClock()
    reg = RegistrationAbuseGuard(
        RegistrationAbuseConfig(
            ip_hourly_limit=1,
            ip_daily_limit=1,
            email_cooldown_seconds=0,
            email_daily_limit=10,
            max_buckets=2,
        ),
        clock=clock,
    )
    assert reg.check_and_record('203.0.113.1', None).allowed
    assert reg.check_and_record('203.0.113.2', None).allowed
    # Denied retry refreshes IP1 in LRU so IP2 is evicted instead of IP1.
    assert not reg.check_and_record('203.0.113.1', None).allowed
    assert reg.check_and_record('203.0.113.3', None).allowed
    assert not reg.check_and_record('203.0.113.1', None).allowed

    quota = FreeTierQuotaGuard(
        FreeTierQuotaConfig(daily_turns_limit=1, rpm_limit=10, max_buckets=2),
        clock=clock,
    )
    assert quota.check_and_record('u1').allowed
    assert quota.check_and_record('u2').allowed
    # Denied retry refreshes u1 in LRU so u2 is evicted instead of u1.
    assert not quota.check_and_record('u1').allowed
    assert quota.check_and_record('u3').allowed
    assert not quota.check_and_record('u1').allowed


def test_audit_action_sanitization_prevents_log_injection(caplog):
    reg = RegistrationAbuseGuard(
        RegistrationAbuseConfig(ip_hourly_limit=0, ip_daily_limit=1, email_cooldown_seconds=0, email_daily_limit=1),
    )
    quota = FreeTierQuotaGuard(FreeTierQuotaConfig(daily_turns_limit=0, rpm_limit=1))
    malicious_action = 'signup\nFAKE_AUDIT level=ok\r\nfoo=bar'

    with caplog.at_level(logging.DEBUG, logger='cj_usage.audit'):
        assert not reg.check_and_record('203.0.113.1', None, action=malicious_action).allowed
        assert not quota.check_and_record('u1', action=malicious_action).allowed

    assert 'signup\nFAKE_AUDIT' not in caplog.text
    assert 'FAKE_AUDIT level=ok' not in caplog.text
    assert '\r' not in caplog.text
    assert 'action=signup_FAKE_AUDIT_level_ok__foo_bar' in caplog.text


def test_cost_breaker_invalid_config_force_open_rollback_and_reentrant_alert():
    # config_invalid: does not emit budget_exhausted, does not auto-reset across days or set_force_open(False).
    invalid_events: list[CostAlertEvent] = []
    wall = FakeWallClock(datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc))
    invalid_breaker = GlobalDailyCostBreaker.from_env(
        {SWITCH_LLM_DAILY_BUDGET_USD: '-1'},
        on_alert=invalid_events.append,
        wall_clock=wall,
    )
    assert invalid_breaker.config.config_invalid is True
    recorded_invalid = invalid_breaker.record_cost_micro_usd(0)
    assert recorded_invalid.spent_micro_usd == 0 and recorded_invalid.request_count == 1
    assert not any(e.reason == 'budget_exhausted' for e in invalid_events)
    invalid_breaker.set_force_open(False)
    wall.advance(days=2)
    still_invalid = invalid_breaker.check()
    assert not still_invalid.allowed and still_invalid.metadata['reason'] == 'config_invalid'
    assert not any(e.event_type == 'budget_reset' for e in invalid_events)

    # force_open: record_cost_micro_usd tracks spend without emitting reason='budget_exhausted'.
    forced_events: list[CostAlertEvent] = []
    forced_breaker = GlobalDailyCostBreaker(
        GlobalDailyCostConfig(daily_budget_micro_usd=5 * USD_TO_MICRO_USD, force_open=True),
        on_alert=forced_events.append,
        wall_clock=wall,
    )
    forced_state = forced_breaker.record_cost_micro_usd(5 * USD_TO_MICRO_USD)
    assert forced_state.spent_micro_usd == 5 * USD_TO_MICRO_USD
    assert not any(e.reason == 'budget_exhausted' for e in forced_events)

    # Wall-clock rollback must not emit spurious budget_reset (neither on rollback nor recovery).
    rollback_events: list[CostAlertEvent] = []
    rb_wall = FakeWallClock(datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc))
    rb_breaker = GlobalDailyCostBreaker(
        GlobalDailyCostConfig(daily_budget_micro_usd=10 * USD_TO_MICRO_USD),
        on_alert=rollback_events.append,
        wall_clock=rb_wall,
    )
    assert rb_breaker.check().allowed
    rb_wall.advance(days=-1)
    assert rb_breaker.check().allowed
    rb_wall.advance(days=1)
    assert rb_breaker.check().allowed
    assert [e.event_type for e in rollback_events] == []
    rb_wall.advance(days=1)
    assert rb_breaker.check().allowed
    assert [e.event_type for e in rollback_events] == ['budget_reset']

    # on_alert runs outside self._lock: reentrant snapshot()/check() inside callback must not deadlock.
    reentrant_snapshots: list[dict[str, object]] = []
    reentrant_checks: list[bool] = []
    reentrant_breaker: GlobalDailyCostBreaker

    def on_alert(event: CostAlertEvent) -> None:
        if event.event_type == 'budget_warning':
            reentrant_snapshots.append(reentrant_breaker.snapshot())
            reentrant_checks.append(reentrant_breaker.check().allowed)

    reentrant_breaker = GlobalDailyCostBreaker(
        GlobalDailyCostConfig(daily_budget_micro_usd=USD_TO_MICRO_USD, warn_ratio=Decimal('0.8')),
        on_alert=on_alert,
    )
    reentrant_breaker.record_cost_micro_usd(800_000)
    assert len(reentrant_snapshots) == 1
    assert reentrant_snapshots[0]['spent_micro_usd'] == 800_000
    assert reentrant_checks == [True]


def test_in_memory_sliding_window_handles_out_of_order_timestamps():
    sw = InMemorySlidingWindowStore()
    sw.record('b1', 2000.0, max_window=3600.0)
    sw.record('b1', 1990.0, max_window=3600.0)
    assert sw.count_since('b1', 1995.0) == 1
    assert sw.count_since('b1', 1985.0) == 2
    assert sw.oldest_since('b1', 1985.0) == 1990.0
    assert sw.latest('b1') == 2000.0
