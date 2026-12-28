"""Deterministic unit & cross-module penetration tests for launch-readiness drills (#3653)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from unittest import mock

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from cj_api.lio_harness.failure import CONSERVATIVE
from cj_api.public_launch_guard import (
    FreeTierQuotaGuard,
    GlobalDailyCostBreaker,
    GlobalDailyCostConfig,
    RegistrationAbuseGuard,
    SWITCH_BLOCKED_SUBJECTS_JSON,
    USD_TO_MICRO_USD,
)
from cj_api.supabase_test_database import LARGE_POOL_MAX, POOL_MAX, XLARGE_POOL_MAX
from cj_api.travel_provider import SupplierPaymentRequired
from cj_api.worker_concurrency import PEAK_CONNECTIONS
from tooling.launch_readiness import (
    MAX_LOAD_CONCURRENCY,
    MAX_LOAD_REQUESTS,
    LoadGateThresholds,
    LoadSample,
    ProviderFailoverOrchestrator,
    TargetAuthorizationError,
    assess_pool_capacity,
    classify_supplier_outcome,
    main as drills_main,
    make_http_load_invoker,
    parse_db_checkout_logs,
    percentile_nearest_rank,
    run_concurrent_load_drill,
    run_failover_and_rollback_drill,
    run_pool_contention_benchmark,
    run_security_penetration_smoke,
    scan_log_lines_for_pii,
    summarize_samples,
    validate_target_url,
    verify_rls_and_erasure_migrations,
    verify_rollback_plan,
)


def _luhn_pan(prefix15: str) -> str:
    total = 0
    for idx, ch in enumerate(reversed(prefix15)):
        num = int(ch)
        if idx % 2 == 0:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return prefix15 + str((10 - (total % 10)) % 10)


class TestTargetAuthorizationDoubleGate:
    def test_dry_run_allows_prod_url_without_network(self):
        v = validate_target_url('https://api-beta.go2china.space/health/ready', dry_run=True)
        assert v.mode == 'dry_run'
        assert v.hostname == 'api-beta.go2china.space'
        assert v.is_loopback is False

        with mock.patch('tooling.launch_readiness.drills.HTTPSConnection') as mock_https:
            val, invoker = make_http_load_invoker('https://api-beta.go2china.space/health/ready', dry_run=True)
            assert val.mode == 'dry_run'
            sample = invoker(0)
            assert sample.ok and sample.status_code == 200
            mock_https.assert_not_called()

    @pytest.mark.parametrize(
        'url',
        [
            'http://127.0.0.1:8765/health/live',
            'http://localhost:8765/health/ready',
            'http://[::1]:8765/health/live',
            'http://[::ffff:127.0.0.1]:8765/health/live',
        ],
    )
    def test_loopback_hosts_allowed_live_without_double_gate(self, url: str):
        v = validate_target_url(url, dry_run=False)
        assert v.mode == 'loopback_live'
        assert v.is_loopback is True

    @pytest.mark.parametrize(
        'kwargs,expected_reason',
        [
            ({}, 'non_loopback_requires_allow_host'),
            ({'allow_target_host': 'api-beta.go2china.space'}, 'non_loopback_requires_confirm_drill'),
            ({'confirm_drill': True}, 'non_loopback_requires_allow_host'),
            ({'allow_target_host': '*.go2china.space', 'confirm_drill': True}, 'allow_target_host_mismatch'),
            ({'allow_target_host': 'go2china.space', 'confirm_drill': True}, 'allow_target_host_mismatch'),
            ({'allow_target_host': 'other.example.com', 'confirm_drill': True}, 'allow_target_host_mismatch'),
        ],
    )
    def test_non_loopback_live_requires_exact_double_gate(self, kwargs: dict, expected_reason: str):
        with pytest.raises(TargetAuthorizationError, match=expected_reason):
            validate_target_url('https://api-beta.go2china.space/health/ready', dry_run=False, **kwargs)

    def test_credentials_and_bad_schemes_rejected(self):
        with pytest.raises(TargetAuthorizationError, match='credentials_in_url_forbidden'):
            validate_target_url('https://user:pass@127.0.0.1/health/live', dry_run=True)
        with pytest.raises(TargetAuthorizationError, match='unsupported_scheme'):
            validate_target_url('ftp://127.0.0.1/health/live', dry_run=True)

    def test_credentials_and_bad_schemes_rejected(self):
        with pytest.raises(TargetAuthorizationError, match='credentials_in_url_forbidden'):
            validate_target_url('https://user:pass@127.0.0.1/health/live', dry_run=True)
        with pytest.raises(TargetAuthorizationError, match='unsupported_scheme'):
            validate_target_url('ftp://127.0.0.1/health/live', dry_run=True)

    @pytest.mark.parametrize(
        'url,expected_reason',
        [
            ('http://127.0.0.1:8765/health HTTP/1.1\r\nX-Injected: 1', 'control_or_whitespace_in_url_forbidden'),
            ('https://api-beta.go2china.space\n/health', 'control_or_whitespace_in_url_forbidden'),
            ('http://127.0.0.1:8765/health\r\n', 'control_or_whitespace_in_url_forbidden'),
            ('http://[::1%25lo0]:8765/health', 'ipv6_zone_id_forbidden'),
            ('http://[::1%lo0]:8765/health', 'ipv6_zone_id_forbidden'),
        ],
    )
    def test_control_whitespace_and_ipv6_zone_id_rejected(self, url: str, expected_reason: str):
        with pytest.raises(TargetAuthorizationError, match=expected_reason):
            validate_target_url(url, dry_run=True)

    def test_dry_run_requires_strict_bool(self):
        with pytest.raises(TargetAuthorizationError, match='invalid_dry_run_flag'):
            validate_target_url('http://127.0.0.1:8765/health', dry_run='false')  # type: ignore[arg-type]

    def test_http_invoker_rejects_redirect_and_preserves_query_string(self):
        fake_resp = mock.MagicMock()
        fake_resp.status = 302
        fake_resp.read.return_value = b''
        fake_conn = mock.MagicMock()
        fake_conn.getresponse.return_value = fake_resp

        with mock.patch('tooling.launch_readiness.drills.HTTPConnection', return_value=fake_conn) as mock_http:
            val, invoker = make_http_load_invoker(
                'http://127.0.0.1:8765/health/ready?full=1&v=2', dry_run=False
            )
            assert val.path == '/health/ready?full=1&v=2'
            sample = invoker(0)
            mock_http.assert_called_once_with('127.0.0.1', port=8765, timeout=10.0)
            fake_conn.request.assert_called_once()
            assert fake_conn.request.call_args.args[:2] == ('GET', '/health/ready?full=1&v=2')
            assert sample.ok is False
            assert sample.status_code == 302
            assert sample.error_code == 'http_302'

        fake_resp.status = 204
        with mock.patch('tooling.launch_readiness.drills.HTTPConnection', return_value=fake_conn):
            _, invoker_ok = make_http_load_invoker('http://127.0.0.1:8765/health/live', dry_run=False)
            ok_sample = invoker_ok(0)
            assert ok_sample.ok is True
            assert ok_sample.status_code == 204

    def test_non_loopback_exact_double_gate_validates_without_sending_http(self):
        v = validate_target_url(
            'https://api-beta.go2china.space/health/ready',
            dry_run=False,
            allow_target_host='API-BETA.go2china.space',
            confirm_drill=True,
        )
        assert v.mode == 'authorized_live'
        assert v.hostname == 'api-beta.go2china.space'


class TestLoadAndPostgresPoolBenchmarks:
    def test_percentile_and_summary_math(self):
        values = [float(i) for i in range(1, 101)]
        assert percentile_nearest_rank(values, 0.50) == 50.0
        assert percentile_nearest_rank(values, 0.95) == 95.0
        assert percentile_nearest_rank(values, 0.99) == 99.0

        samples = [LoadSample(elapsed_ms=float(i), ok=(i <= 98), status_code=200 if i <= 98 else 503) for i in range(1, 101)]
        report = summarize_samples(samples, duration_s=2.0)
        assert report.count == 100
        assert report.ok_count == 98
        assert report.error_count == 2
        assert report.error_rate == 0.02
        assert report.p50_ms == 50.0
        assert report.p95_ms == 95.0
        assert report.p99_ms == 99.0
        assert report.max_ms == 100.0
        assert report.rps == 50.0

    def test_concurrent_load_drill_gate_and_exception_safety(self):
        secret_msg = 'db_password=DO_NOT_LEAK'

        def _flaky(idx: int) -> LoadSample:
            if idx == 3:
                raise RuntimeError(secret_msg)
            return LoadSample(elapsed_ms=12.0, ok=True, status_code=200)

        result = run_concurrent_load_drill(
            _flaky,
            total_requests=20,
            concurrency=5,
            mode='simulated',
            thresholds=LoadGateThresholds(max_p95_ms=50.0, max_error_rate=0.01),
        )
        assert result['gate_passed'] is False
        assert result['error_codes'] == {'RuntimeError': 1}
        assert secret_msg not in json.dumps(result)

    def test_pool_capacity_assessment_matches_repo_constants(self):
        assert PEAK_CONNECTIONS == 7
        assert (POOL_MAX, LARGE_POOL_MAX, XLARGE_POOL_MAX) == (8, 32, 140)

        old_2c = assess_pool_capacity(
            api_pool_size=4, worker_pool_size=8, pg_max_connections=100, configured_worker_concurrency=4
        )
        assert old_2c.fits_max_connections is True
        assert old_2c.effective_worker_concurrency == 1
        assert any('worker_concurrency_capped_by_pool' in w for w in old_2c.warnings)

        upgraded = assess_pool_capacity(
            api_pool_size=8, worker_pool_size=28, pg_max_connections=100, configured_worker_concurrency=4
        )
        assert upgraded.fits_max_connections is True
        assert upgraded.effective_worker_concurrency == 4
        assert upgraded.headroom_connections == 54
        assert upgraded.worker_pool_tier == 'large'

        oversub = assess_pool_capacity(
            api_pool_size=20, worker_pool_size=140, pg_max_connections=100, configured_worker_concurrency=10
        )
        assert oversub.fits_max_connections is False
        assert oversub.headroom_connections < 0

        # Codex S01: full formula (P + Δ) × A + W + D + L + X + R MUST fail closed when exceeded!
        # HK 4 API processes + 1 rolling overlap × 8 = 40, W=42, D=1, L=2, X=6, R=10 => 101 > 100 -> FAIL CLOSED!
        hk_overflow = assess_pool_capacity(
            api_pool_size=8,
            worker_pool_size=42,
            pg_max_connections=100,
            configured_worker_concurrency=4,
            reserved_admin_connections=10,
            api_processes=4,
            rolling_overlap_processes=1,
            delivery_listener_connections=1,
            aux_listener_connections=2,
            run_lease_out_of_pool_connections=6,
        )
        assert hk_overflow.total_api_connections == 40
        assert hk_overflow.total_out_of_pool_connections == 9
        assert hk_overflow.total_reserved_connections == 101
        assert hk_overflow.headroom_connections == -1
        assert hk_overflow.fits_max_connections is False
        assert 'pool_plus_reserve_exceeds_pg_max_connections' in hk_overflow.warnings

        # With pg_max_connections=120, the exact same HK budget has +19 headroom and fits.
        hk_fit = assess_pool_capacity(
            api_pool_size=8,
            worker_pool_size=42,
            pg_max_connections=120,
            configured_worker_concurrency=4,
            reserved_admin_connections=10,
            api_processes=4,
            rolling_overlap_processes=1,
            delivery_listener_connections=1,
            aux_listener_connections=2,
            run_lease_out_of_pool_connections=6,
        )
        assert hk_fit.total_reserved_connections == 101
        assert hk_fit.headroom_connections == 19
        assert hk_fit.fits_max_connections is True

    def test_parse_real_m4_db_checkout_logs(self):
        clean_lines = [
            'M4_DB_CHECKOUT_SUMMARY pooled=true count=200 p50_ms=1.100 p95_ms=9.400 max_ms=22.000',
            'M4_DB_CHECKOUT_SUMMARY pooled=false count=12 p50_ms=4.200 p95_ms=18.500 max_ms=31.000',
        ]
        ok = parse_db_checkout_logs(clean_lines, max_p95_ms=50.0)
        assert ok['gate_passed'] is True
        assert ok['total_checkouts'] == 212
        assert ok['worst_p95_ms'] == 18.5
        assert ok['slow_events'] == 0

        slow_lines = [
            'M4_DB_CHECKOUT_SUMMARY pooled=true count=50 p50_ms=12.000 p95_ms=88.500 max_ms=612.300',
            'M4_DB_CHECKOUT_SLOW pid=42 pooled=true elapsed_ms=612.300',
        ]
        bad = parse_db_checkout_logs(slow_lines, max_p95_ms=50.0)
        assert bad['gate_passed'] is False
        assert bad['slow_events'] == 1
        assert bad['worst_p95_ms'] == 88.5

        empty = parse_db_checkout_logs([], max_p95_ms=50.0)
        assert empty['gate_passed'] is False
        assert empty['summary_lines'] == 0
        assert empty['total_checkouts'] == 0

        unrelated = parse_db_checkout_logs(['INFO hello world', 'M4_DB_OTHER status=ok'], max_p95_ms=50.0)
        assert unrelated['gate_passed'] is False
        assert unrelated['summary_lines'] == 0

        zero_count = parse_db_checkout_logs(
            ['M4_DB_CHECKOUT_SUMMARY pooled=true count=0 p50_ms=0.000 p95_ms=0.000 max_ms=0.000'],
            max_p95_ms=50.0,
        )
        assert zero_count['gate_passed'] is False
        assert zero_count['total_checkouts'] == 0

    def test_concurrent_load_drill_enforces_hard_caps(self):
        with pytest.raises(ValueError, match='total_requests'):
            run_concurrent_load_drill(
                lambda _i: LoadSample(elapsed_ms=1.0, ok=True),
                total_requests=MAX_LOAD_REQUESTS + 1,
                concurrency=1,
            )
        with pytest.raises(ValueError, match='concurrency'):
            run_concurrent_load_drill(
                lambda _i: LoadSample(elapsed_ms=1.0, ok=True),
                total_requests=10,
                concurrency=MAX_LOAD_CONCURRENCY + 1,
            )

    def test_pool_contention_benchmark_bounded(self):
        res = run_pool_contention_benchmark(pool_size=4, concurrency=12, total_ops=48, hold_ms=0.0, max_wait_p95_ms=200.0)
        assert res['bounded_invariant_ok'] is True
        assert res['peak_active'] <= 4
        assert res['percentiles']['count'] == 48
        assert res['percentiles']['error_count'] == 0


class TestProviderFailoverAndRollback:
    def test_classify_supplier_outcome_reuses_travel_provider(self):
        assert classify_supplier_outcome(200) == 'ok'
        assert classify_supplier_outcome(402) == 'payment_required'
        assert classify_supplier_outcome(429) == 'rate_limited'
        assert classify_supplier_outcome(504) == 'supplier_timeout'
        assert classify_supplier_outcome(200, timed_out=True) == 'supplier_timeout'
        assert classify_supplier_outcome(502) == 'supplier_unavailable'

    def test_402_exception_trips_immediately_and_rate_limit_fails_over(self):
        now = [100.0]
        orch = ProviderFailoverOrchestrator(failures_to_open=3, open_seconds=30.0, clock=lambda: now[0])

        def _pay_err(supplier: str) -> int:
            if supplier == 'deepseek':
                raise SupplierPaymentRequired()
            return 200

        res = orch.execute(_pay_err)
        assert res.served_by == 'dashscope'
        assert res.failover_triggered is True
        assert res.primary_state == 'open'
        assert res.error_code == 'payment_required'

        # 429 triggers failover without immediately opening breaker after 1 event.
        orch_429 = ProviderFailoverOrchestrator(failures_to_open=3, open_seconds=30.0, clock=lambda: now[0])
        r429 = orch_429.execute(lambda s: 429 if s == 'deepseek' else 200)
        assert r429.served_by == 'dashscope'
        assert r429.primary_state == 'closed'
        assert r429.error_code == 'rate_limited'

    def test_dual_outage_and_cost_breaker_integration(self):
        orch = ProviderFailoverOrchestrator(failures_to_open=1, open_seconds=30.0)
        down = orch.execute(lambda _s: 503, locale='en')
        assert down.served_by == 'conservative_fallback'
        assert down.fallback_text == CONSERVATIVE['en']

        breaker = GlobalDailyCostBreaker(GlobalDailyCostConfig(daily_budget_micro_usd=USD_TO_MICRO_USD))
        breaker.record_cost_micro_usd(USD_TO_MICRO_USD)
        orch_cost = ProviderFailoverOrchestrator(cost_breaker=breaker)
        called: list[str] = []
        blocked = orch_cost.execute(lambda s: (called.append(s), 200)[1])
        assert blocked.status_code == 503
        assert blocked.error_code == 'service_budget_paused'
        assert called == []

    def test_rollback_plan_validation_and_negative_cases(self):
        cur = 'a' * 40
        old = 'b' * 40
        op = 'c' * 40
        env = f'CJ_BETA_IMAGE=g2c-beta:{cur}\nCJ_BETA_OPERATOR_IMAGE=g2c-beta-operator:{op}\n'
        ok = verify_rollback_plan(
            current_source=cur,
            target_source=old,
            env_text=env,
            worker_env_text='CJ_MODEL_PROVIDER=deepseek\n',
            current_image_id='sha256:' + '1' * 64,
            rollback_image_id='sha256:' + '2' * 64,
            model_provider_override='dashscope',
        )
        assert ok['gate_passed'] is True
        assert ok['roundtrip_symmetric'] is True
        assert ok['model_provider_env_file'] == 'worker.env'
        assert ok['worker_env_model_provider_before'] == 'deepseek'

        # Reject duplicate CJ_BETA_IMAGE, CJ_MODEL_PROVIDER in compose.env, CRLF, bad image ID,
        # bool drain count, invalid provider, same SHA.
        bad = verify_rollback_plan(
            current_source=cur,
            target_source=cur,
            env_text=env + f'CJ_BETA_IMAGE=g2c-beta:{cur}\nCJ_MODEL_PROVIDER=deepseek\n',
            worker_env_text='CJ_MODEL_PROVIDER=unknown-llm\n',
            current_image_id='not-a-digest',
            rollback_image_id='sha256:' + '1' * 64,
            pending_count=False,  # type: ignore[arg-type]
            model_provider_override='unknown-llm',
        )
        assert bad['gate_passed'] is False
        assert 'rollback_target_equals_current' in bad['failures']
        assert 'invalid_or_identical_image_ids' in bad['failures']
        assert 'drain_not_empty' in bad['failures']
        assert 'invalid_model_provider_override' in bad['failures']
        assert 'duplicate_compose_selector:CJ_BETA_IMAGE' in bad['failures']
        assert 'model_provider_forbidden_in_compose_env' in bad['failures']
        assert 'invalid_worker_model_provider' in bad['failures']

        crlf = verify_rollback_plan(
            current_source=cur,
            target_source=old,
            env_text=env.replace('\n', '\r\n'),
            current_image_id='sha256:' + '1' * 64,
            rollback_image_id='sha256:' + '2' * 64,
        )
        assert crlf['gate_passed'] is False
        assert 'non_lf_compose_env' in crlf['failures']

    def test_full_failover_and_rollback_drill_summary(self):
        summary = run_failover_and_rollback_drill()
        assert summary.execution_mode == 'simulated_offline'
        assert summary.live_provider_auto_failover_wired is False
        assert summary.gate_passed is True
        assert summary.rollback_verification['gate_passed'] is True


class TestSecurityPiiAndRlsPenetration:
    def test_pii_scanner_catches_all_leak_classes_without_echoing_secrets(self):
        passport = 'G' + '98765432'
        pan = _luhn_pan('411111111111111')
        cvv = '913'
        email = 'leak.target@example.org'
        phone = '13812345678'
        token = 'sk-' + 'AbCdEf1234567890XyZ'
        ip = '198.51.100.24'
        subject = 'subj-leak-42'

        lines = [
            f'passport={passport} card={pan} cvv={cvv}',
            f'user email={email} mobile={phone} ip={ip}',
            f'Authorization: Bearer {token}',
            json.dumps({'dob': '1990-01-01', 'passportNo': passport}),
            f'LIO_DEBUG subject={subject} prompt=private_text status=200',
            json.dumps({'version': 'G2C-HK-lio-log.1', 'line': f'LIO_ERR text=hello'}),
        ]
        report = scan_log_lines_for_pii(lines)
        serialized = json.dumps(report)

        assert report['clean'] is False
        for expected in (
            'passport_detected',
            'payment_card_detected',
            'cvv_detected',
            'email_detected',
            'phone_detected',
            'raw_ip_detected',
            'credential_detected',
            'dob_key_detected',
            'lio_forbidden_token',
        ):
            assert expected in report['categories'], expected

        for secret in (passport, pan, cvv, email, phone, token, ip, subject, '1990-01-01', 'private_text'):
            assert secret not in serialized

    def test_opaque_commerce_ids_and_loopback_ip_do_not_false_positive(self):
        opaque_order = 'co_' + '9' * 32
        opaque_deposit = 'ed_' + '42' * 16
        report = scan_log_lines_for_pii([
            f'order_id={opaque_order} deposit_id={opaque_deposit} ip=127.0.0.1 status=200',
            'M4_DB_CHECKOUT_SUMMARY pooled=true count=20 p50_ms=1.000 p95_ms=4.000 max_ms=8.000',
            '2026-12-25T00:00:00Z INFO:cj_usage.audit:LIO_OK status=200',
            'password=[REDACTED]',
            json.dumps([{'password': '[REDACTED]'}]),
        ])
        assert report['clean'] is True
        assert report['finding_count'] == 0

    def test_pii_scanner_catches_prefixed_lio_segmented_phone_json_array_and_password(self):
        seg_phone = '+86-139-1234-5678'
        secret_pw = 'S3cretPass!99'
        report = scan_log_lines_for_pii([
            '2026-12-25T00:00:00Z LIO_PIPELINE_ERR subject=alice prompt=hidden_prompt status=500',
            'INFO:cj_usage.audit:LIO_PIPELINE_ERR subject=bob detail=hidden_detail status=503',
            f'phone={seg_phone}',
            json.dumps([{'event': 'auth', 'password': secret_pw}]),
            json.dumps([{'version': 'G2C-HK-lio-log.1', 'line': '2026-12-25T00:00:00Z LIO_ERR text=hidden_text'}]),
            f'db_password={secret_pw}',
        ])
        serialized = json.dumps(report)
        assert report['clean'] is False
        assert report['categories']['lio_forbidden_token'] == 3
        assert report['categories']['phone_detected'] == 1
        assert report['categories']['credential_detected'] == 2
        for secret in ('alice', 'bob', 'hidden_prompt', 'hidden_detail', 'hidden_text', seg_phone, secret_pw):
            assert secret not in serialized

    def test_real_rls_and_erasure_migrations_static_audit(self):
        migrations_dir = Path(__file__).resolve().parents[3] / 'backend' / 'migrations'
        audit = verify_rls_and_erasure_migrations(migrations_dir)
        assert audit['gate_passed'] is True
        assert audit['missing_migrations'] == []
        assert audit['tables_without_policy'] == []
        assert audit['tables_without_force'] == []
        assert audit['erasure_tables_covered'] is True
        assert audit['db_live_rls_probe_executed'] is False

    def test_rls_audit_rejects_missing_force_row_level_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            names = (
                '0011_local_runtime_rls.sql',
                '0015_memory_runtime_rls.sql',
                '0044_memory_item_erasure.sql',
                '0045_memory_payload_erasure.sql',
            )
            for name in names:
                (tmp_dir / name).write_text('-- empty\n', encoding='utf-8')
            (tmp_dir / names[0]).write_text(
                'ALTER TABLE public.cj_t1 ENABLE ROW LEVEL SECURITY;\n'
                'CREATE POLICY p_t1 ON public.cj_t1 USING (true);\n'
                'ALTER TABLE public.cj_memory_erasure_fence ENABLE ROW LEVEL SECURITY;\n'
                'CREATE POLICY p_fence ON public.cj_memory_erasure_fence USING (true);\n'
                'ALTER TABLE public.cj_memory_erasure_manifest ENABLE ROW LEVEL SECURITY;\n'
                'CREATE POLICY p_manifest ON public.cj_memory_erasure_manifest USING (true);\n',
                encoding='utf-8',
            )
            audit = verify_rls_and_erasure_migrations(tmp_dir)
            assert audit['gate_passed'] is False
            assert audit['tables_without_policy'] == []
            assert audit['erasure_tables_covered'] is True
            assert audit['tables_without_force'] == [
                'cj_memory_erasure_fence',
                'cj_memory_erasure_manifest',
                'cj_t1',
            ]

    def test_end_to_end_security_smoke_passes(self):
        smoke = run_security_penetration_smoke()
        assert smoke['gate_passed'] is True
        assert all(smoke['checks'].values())
        assert smoke['db_live_rls_probe_executed'] is False

    def test_cross_module_guards_block_abuse_and_exempt_erasure(self):
        reg = RegistrationAbuseGuard()
        assert reg.check_and_record('203.0.113.10', 'tester@example.com').allowed
        quota = FreeTierQuotaGuard.from_env({SWITCH_BLOCKED_SUBJECTS_JSON: json.dumps(['blocked-1'])})
        assert quota.check_and_record('blocked-1', path='/v1/messages').status_code == 403
        assert quota.check_and_record('blocked-1', path='/v1/account-cleanup-operations/op-1').allowed


class TestCLI:
    def test_cli_live_non_loopback_refused_with_exit_2(self, capsys):
        code = drills_main(['load', '--live', '--target-url', 'https://api-beta.go2china.space/health/live'])
        assert code == 2
        payload = json.loads(capsys.readouterr().out)
        assert payload['error'] == 'target_unauthorized'

    def test_cli_all_and_output_mode_0600(self, capsys):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / 'report.json'
            code = drills_main(['--output', str(out_path), 'all'])
            assert code == 0
            assert out_path.is_file()
            assert stat.S_IMODE(out_path.stat().st_mode) == 0o600
            data = json.loads(out_path.read_text(encoding='utf-8'))
            assert data['gate_passed'] is True
            assert data['mode'] == 'offline_suite'
            capsys.readouterr()

    def test_cli_scan_logs_exit_codes(self, capsys):
        with tempfile.TemporaryDirectory() as tmp:
            dirty = Path(tmp) / 'dirty.log'
            clean = Path(tmp) / 'clean.log'
            dirty.write_text('passport=E12345678\n', encoding='utf-8')
            clean.write_text('LIO_OK status=200\n', encoding='utf-8')

            assert drills_main(['scan-logs', '--input', str(dirty)]) == 1
            dirty_out = json.loads(capsys.readouterr().out)
            assert 'E12345678' not in json.dumps(dirty_out)

            assert drills_main(['scan-logs', '--input', str(clean)]) == 0
            clean_out = json.loads(capsys.readouterr().out)
            assert clean_out['clean'] is True

    def test_cli_pool_check_and_failover_and_security_smoke(self, capsys):
        assert drills_main([
            'pool-check', '--api-pool', '8', '--worker-pool', '28',
            '--pg-max-connections', '100', '--worker-concurrency', '4',
        ]) == 0
        capsys.readouterr()

        assert drills_main([
            'pool-check', '--api-pool', '20', '--worker-pool', '140',
            '--pg-max-connections', '100', '--worker-concurrency', '10',
        ]) == 1
        capsys.readouterr()

        assert drills_main(['failover-drill']) == 0
        capsys.readouterr()

        assert drills_main(['security-smoke']) == 0
        capsys.readouterr()

    def test_cli_load_rejects_excessive_requests_and_concurrency(self, capsys):
        assert drills_main(['load', '--requests', str(MAX_LOAD_REQUESTS + 1)]) == 2
        assert json.loads(capsys.readouterr().out)['error'] == 'ValueError'
        assert drills_main(['load', '--concurrency', str(MAX_LOAD_CONCURRENCY + 1)]) == 2
        assert json.loads(capsys.readouterr().out)['error'] == 'ValueError'

    def test_module_execution_emits_no_runtime_warning(self):
        repo_root = Path(__file__).resolve().parents[3]
        env = dict(os.environ)
        env['PYTHONPATH'] = f'backend:{repo_root}'
        proc = subprocess.run(
            [sys.executable, '-B', '-m', 'tooling.launch_readiness.drills', 'all'],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0
        assert 'RuntimeWarning' not in proc.stderr
        assert json.loads(proc.stdout)['gate_passed'] is True
