"""M5 Public Launch Pre-Launch Security, Failover & Concurrency Penetration Suite (Issue #3653).

Registered as `m5_prelaunch_security_penetration` in `scripts/pg_suites.py`.
Runs against a fresh private Unix-socket PostgreSQL 17.11 cluster with full migrations
`0001..0084`, strictly non-superuser `cj_m1_runtime` and `cj_local_cleanup` roles,
real RS256 `AdmissionChecker`, FastAPI `/v2/turns` + `PgV4TurnStore` + `V4ExecutionBridge`,
`AccessLog`, and `lio_log`.

Covers:
  1. Stepped concurrency (6 / 8 / 10 / 12) + constrained pool (`max_size=8`) P95 stress,
     100% `409 REQUEST_ID_CONFLICT` accuracy, zero dirty GUC / idle-in-tx leakage,
     and pool-saturation backpressure regression (`PoolTimeout` -> HTTP 503 `PERMIT_TIMEOUT`, 0 HTTP 500).
  2. Single-supplier arrears/quota, timeout, and HTTP 502 / stream-EOF fault injection:
     fail-closed `stop`, zero `verified_block`, `legacy_planning_entry_count == 0`,
     zero silent supplier switching or double billing, preserved `read/help/receipt/erasure`,
     hot-switch one-click rollback/restore, S27.16 46/46 pin check, and `cj_v4_restore_fence_pin`
     instance-drift + rogue-policy fail-closed rehearsal.
  3. Cross-account RLS penetration (`max_size=2` pool under 12 concurrent threads across
     v4 + legacy `cj_message_*`/`cj_trip_record` tables + post-rollback zero GUC residue),
     full structured log / HTTP error / PG `stop`-payload PII sentinel scan (plus negative
     scanner self-test), and immediate memory erasure (`0044` non-UUID + `0083` +
     `cj_v4_cleanup_erase_roots` + Case #28 `SAVED` receipt preservation +
     `cj_v4_cleanup_purge_account` physical purge).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

import m5_prelaunch_drill as drill  # noqa: E402


def _assert_pii_scanner_negative_self_tests() -> None:
    """Verify the PII sentinel scanner actively catches every sentinel class (never a silent no-op)."""
    for label, sample in (
        ('email', f'leaked user={drill.SENTINEL_EMAIL}'),
        ('password', f'pw={drill.SENTINEL_PASSWORD}'),
        ('passport', f'doc={drill.SENTINEL_PASSPORT}'),
        ('allergy', f'note={drill.SENTINEL_ALLERGY}'),
        ('hotel_zh', f'place={drill.SENTINEL_HOTEL_ZH}'),
        ('divorce_zh', f'ctx={drill.SENTINEL_DIVORCE_ZH}'),
        ('hotel_en', f'ctx={drill.SENTINEL_HOTEL_EN}'),
        ('api_key', f'key={drill.SENTINEL_API_KEY}'),
        ('amap_key', f'amap={drill.SENTINEL_AMAP_KEY}'),
        ('bearer_jwt', 'Authorization: Bearer eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.sig1234567890'),
    ):
        res = drill.scan_texts_for_pii({'self_test': [sample]})
        assert res['passed'] is False and res['leak_count'] >= 1, (label, res)
    clean = drill.scan_texts_for_pii({'clean_test': ['LIO_EXTERNAL_GUARD bucket=amap outcome=breaker_open refused=1']})
    assert clean['passed'] is True and clean['leak_count'] == 0, clean


def _main() -> None:
    os.environ['CJ_ENV'] = 'local'
    _assert_pii_scanner_negative_self_tests()
    print('PASS 0: PII sentinel scanner negative self-tests (10/10 classes caught) OK')

    report = drill.run_all_drills(
        steps=(6, 8, 10, 12),
        rounds_per_worker=2,
        pool_max=8,
        cluster_name='m5_prelaunch_sec_pen',
        port=55949,
    )
    assert report['overall_passed'] is True, report
    assert report['environment']['external_cloud_llm_cost_usd'] == 0.0
    assert report['environment']['pg_listen_addresses'] == ''
    manifest = json.loads((ROOT / 'backend/migrations/manifest.json').read_text(encoding='utf-8'))
    max_migration_v = max(int(m['version']) for m in manifest['migrations'])
    assert report['environment']['migrations_applied'] == f'0001..{max_migration_v:04d}'

    # 1. Stepped Concurrency (6 / 8 / 10 / 12) + Pool Backpressure + Zero Dirty GUC
    d1 = report['drill_1_concurrency_stress']
    assert d1['passed'] is True
    assert [s['concurrency'] for s in d1['steps']] == [6, 8, 10, 12]
    assert d1['legacy_planning_entry_count'] == 0
    for step in d1['steps']:
        assert step['error_count'] == 0 and step['error_rate_pct'] == 0.0, step
        assert step['pool_checkout']['p95_ms'] is not None and not step['pool_checkout']['p95_unbounded'], step
        assert step['e2e_latency']['p95_ms'] is not None and not step['e2e_latency']['p95_unbounded'], step
        assert step['t_useful_latency']['p95_ms'] is not None and not step['t_useful_latency']['p95_unbounded'], step
        assert step['idempotent_burst']['conflict_409_accuracy_pct'] == 100.0, step
        assert step['idempotent_burst']['pg_binding_rows'] == 1, step
        assert step['pool_hygiene']['dirty_guc_connections'] == 0, step
        assert step['pool_hygiene']['idle_in_tx_sessions'] == 0, step
    sat = d1['pool_saturation_backpressure']
    assert sat == {
        'saturated_status': 503,
        'saturated_code': 'PERMIT_TIMEOUT',
        'http_500_count': 0,
        'post_release_recovery_status': 200,
    }, sat
    print('PASS 1: Stepped 6/8/10/12 concurrency stress, 100% 409 accuracy, 503 backpressure & 0 dirty GUCs OK')

    # 2. Single-Supplier Failover (Quota/Timeout/502) + Hot-Switch Rollback + Pin Rehearsal
    d2 = report['drill_2_failover_and_rollback']
    assert d2['passed'] is True
    assert len(d2['fault_scenarios']) == 6
    assert d2['legacy_modules_loaded'] == []
    assert d2['external_guard_breaker_tripped'] is True
    assert d2['global_llm_cost_breaker_503_with_exemptions'] is True
    assert d2['preserved_capabilities_verified'] == ['read', 'help', 'receipt', 'erasure']
    for row in d2['fault_scenarios']:
        assert row['passed'] is True
        assert row['verified_block_count'] == 0
        assert row['t_useful_ms'] is None
        assert row['legacy_planning_entry_count'] == 0
        assert row['fallback_to_legacy'] is False
        assert row['supplier_switched'] is False
        assert row['duplicate_billing_prevented'] is True
        assert row['reservations_before_replay'] == row['reservations_after_replay']
    hs = d2['hot_switches_rollback_restore']
    assert all(hs.values()), hs
    pin = d2['restore_fence_pin_and_s27_16']
    assert pin['s27_16_pinned_files_count'] == 46
    assert pin['s27_16_mismatched'] == []
    assert pin['instance_drift_fail_closed_503'] is True
    assert pin['rogue_policy_fail_closed_503'] is True
    assert pin['post_reconcile_recovered_200'] is True
    print('PASS 2: Single-supplier arrears/timeout/502 failover, hot-switch rollback & 46/46 S27.16 + restore pin OK')

    # 3. Cross-Account RLS (max_size=2) + Structured Log PII Scan + Immediate Memory Erasure & Account Purge
    d3 = report['drill_3_security_pii_erasure']
    assert d3['passed'] is True
    rls = d3['cross_account_rls']
    assert rls['pool_max_size'] == 2 and rls['concurrent_threads'] == 12
    assert rls['total_probes'] >= 600
    assert rls['cross_account_leaks'] == 0
    assert rls['existence_oracle_mismatches'] == 0
    assert rls['retired_account_w_denials'] >= 60
    assert rls['double_guc_mismatch_rows'] == 0
    assert rls['unrelated_roles_42501_denials'] == len(drill.ZERO_ACCESS_LOGIN_ROLES) * len(drill.V4_ALL_TABLES)
    assert rls['post_rollback_pool_hygiene']['clean'] is True

    pii = d3['pii_log_desensitization_scan']
    assert pii['passed'] is True and pii['leak_count'] == 0, pii
    assert pii['total_lines_scanned'] >= 50, pii

    era = d3['memory_erasure_and_account_purge']
    assert era['erasure_0044_non_uuid_root_blocked_permit'] is True
    assert era['erasure_0044_non_uuid_root_blocked_extract'] is True
    assert era['erasure_0044_non_uuid_emit_stop_only'] is True
    assert era['erasure_0044_case28_receipt_saved_redacted'] is True
    assert era['unerased_payload_rows_remaining'] == 0
    assert era['replay_prose_resurrection_count'] == 0
    assert era['slot_2_immutable_ordinal_preserved'] is True
    assert era['case28_saved_receipt_intact_after_physical_erase'] is True
    assert era['purge_denied_without_account_fence'] is True
    assert era['cross_account_purge_denied'] is True
    assert all(v == 0 for v in era['account_purge_post_counts'].values()), era['account_purge_post_counts']
    assert era['other_account_u_intact'] is True
    assert era['purged_account_jwt_status'] == 403
    print('PASS 3: Cross-account RLS (max_size=2), zero-PII log/stop scan, 0044+0083 erasure, Case #28 & purge OK')
    print('PASS ALL M5 Pre-Launch Security, Failover & Concurrency Penetration PG 17.11 checks (#3653)!')


if __name__ == '__main__':
    _main()
