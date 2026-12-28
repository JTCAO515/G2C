"""M5 Issue #2505 (承接 #2467 / #2632) — L0 Planning Latency Contract, v4 Telemetry & Benchmark Tests.

Verifies:
  1. Exact nearest-rank p50/p95/p99 quantiles & 15,000 ms threshold boundary/delta semantics.
  2. Strict L0 4-bucket accounting (`valid`, `failed`, `timeout`, `missing_metric`): failed,
     timed-out, malformed, unmatched, or missing-metric samples are NEVER silently dropped and
     NEVER zero-filled (they occupy the `+inf` tail of complete-denominator quantiles).
  3. IRON RULE: `first_progress` (`status`, `progress`, `lio_progress.1:`, placeholder text,
     hidden thought markers) NEVER pollutes `first_text` / `t_useful_ms`.
  4. Real `TurnTelemetryTracker` + `DualTrackPlanner` + `V4ExecutionBridge` timing gap fixes:
     `accepted_at -> picked_up_at (queue_ms) -> first_progress_at -> first_text_at (t_useful_ms) -> completed_at`
     strict monotonic ordering (including deferred `finalize(close_terminal=False)` fix!).
  5. Insufficient sample gate (`n < 10` planning samples -> `INSUFFICIENT_SAMPLES`, exit code 2).
  6. HK `/lio-log` (`G2C-HK-lio-log.1`) `LIO_TIMING_ACCEPTED` + `LIO_TIMING` joining & scoring.
  7. End-to-end `--mode local-v4` real zero-cost benchmark (>=12 multi-city/multi-day/zh-en/
     cross-city + Tier 2 stub + 3 injected faults) and `--jsonl-out` -> `--mode evaluate-jsonl`
     round-trip regression gate.
"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / 'scripts'
for extra in (str(REPO_ROOT), str(SCRIPTS_DIR)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

import m5_planning_latency_benchmark as bench  # noqa: E402
from cj_api.lio_v4.execution_bridge import V4ExecutionBridge  # noqa: E402
from cj_api.lio_v4_planner import (  # noqa: E402
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanner,
    get_tier1_catalog,
)
from cj_api.lio_v4_telemetry import TurnTelemetryTracker  # noqa: E402
from cj_api.lio_v4_turns import (  # noqa: E402
    FocusLegInput,
    FocusRefsInput,
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
)


class _ManualMonoClockNs:
    def __init__(self, start_ns: int = 1_000_000_000) -> None:
        self._now = int(start_ns)

    def __call__(self) -> int:
        return self._now

    def now_ms(self) -> float:
        return self._now / 1_000_000.0

    def advance_ms(self, ms: float) -> int:
        self._now += int(round(ms * 1_000_000))
        return self._now


def _valid_sample(
    sample_id: str,
    t_useful_ms: float,
    *,
    queue_ms: float = 40.0,
    first_progress_ms: float = 120.0,
    complete_ms: float | None = None,
    track: str = 'tier1_curated',
) -> dict[str, object]:
    return {
        'sample_id': sample_id,
        'intent_category': 'planning',
        'track': track,
        'clock_origin': 'accepted_at',
        'queue_ms': queue_ms,
        'first_progress_ms': first_progress_ms,
        't_useful_ms': t_useful_ms,
        'complete_ms': complete_ms if complete_ms is not None else t_useful_ms + 50.0,
        'status': 'completed',
        'verified': True,
        'has_useful_output': True,
        'verified_block_count': 1,
    }


class M52505QuantileAndContractTests(unittest.TestCase):
    def test_exact_nearest_rank_p50_p95_p99_and_15s_boundary(self) -> None:
        # 100 ordered samples: 100, 200, ..., 10_000 ms -> exact nearest-rank p50=5000, p95=9500, p99=9900
        lines = [json.dumps(_valid_sample(f's{i:03d}', float(i * 100))) for i in range(1, 101)]
        samples, excluded, ignored = bench.parse_jsonl_lines(lines)
        self.assertEqual((len(samples), excluded, ignored), (100, 0, 0))
        rep = bench.evaluate_planning_samples(samples, candidate_version='Build 109-test')
        self.assertEqual(rep['verdict'], 'PASS')
        ft = rep['first_text_complete_denominator']
        self.assertEqual(ft['denominator_count'], 100)
        self.assertEqual(ft['p50_ms'], 5000.0)
        self.assertEqual(ft['p95_ms'], 9500.0)
        self.assertEqual(ft['p99_ms'], 9900.0)
        self.assertFalse(ft['p95_unbounded'])
        self.assertEqual(rep['delta_vs_15s_ms'], -5500.0)

        # Boundary: 10 samples with max == exact 15_000.0 ms -> PASS (delta == 0.0)
        at_bound = [json.dumps(_valid_sample(f'b{i}', 1000.0 * i if i < 10 else 15_000.0)) for i in range(1, 11)]
        s_ok, _, _ = bench.parse_jsonl_lines(at_bound)
        r_ok = bench.evaluate_planning_samples(s_ok)
        self.assertEqual(r_ok['verdict'], 'PASS')
        self.assertEqual(r_ok['first_text_complete_denominator']['p95_ms'], 15_000.0)
        self.assertEqual(r_ok['delta_vs_15s_ms'], 0.0)

        # Boundary: 10 samples with 10th sample == 15_001.0 ms -> FAIL (ceil(0.95*10)=10 -> 15001.0, delta=+1.0)
        over_bound = [json.dumps(_valid_sample(f'o{i}', 1000.0 * i if i < 10 else 15_001.0)) for i in range(1, 11)]
        s_over, _, _ = bench.parse_jsonl_lines(over_bound)
        r_over = bench.evaluate_planning_samples(s_over)
        self.assertEqual(r_over['verdict'], 'FAIL')
        self.assertEqual(r_over['counts']['valid'], 10)
        self.assertEqual(r_over['counts']['valid_over_15s'], 1)
        self.assertEqual(r_over['first_text_complete_denominator']['p95_ms'], 15_001.0)
        self.assertEqual(r_over['delta_vs_15s_ms'], 1.0)

        # Permanent 2026-12-08 plan3 failure baseline is always preserved verbatim
        hist = rep['historical_baseline_2026_12_08']
        self.assertEqual(hist['date'], '2026-12-08')
        self.assertEqual(hist['sample_id'], 'plan3')
        self.assertEqual(hist['first_progress_ms'], 18_046.0)
        self.assertEqual(hist['first_text_ms'], 18_046.0)
        self.assertEqual(hist['complete_ms'], 18_099.0)
        self.assertEqual(hist['delta_vs_15s_ms'], 3_046.0)

    def test_failed_timeout_and_missing_metric_never_silently_dropped_or_zero_filled(self) -> None:
        # 18 very fast valid samples (1,200 ms) + 1 failed (attempting to sneak t_useful_ms=0!) + 1 timeout
        records: list[dict[str, object]] = [_valid_sample(f'v{i:02d}', 1200.0) for i in range(1, 19)]
        records.append({
            'sample_id': 'f01_zero_fill_attempt',
            'status': 'failed',
            'error_code': 'SUPPLIER_STREAM_BROKEN',
            't_useful_ms': 0.0,  # MUST be ignored & placed in +inf tail, never zero-filled!
            'queue_ms': 10.0,
        })
        records.append({
            'sample_id': 't01_timeout',
            'status': 'timeout',
            'timed_out': True,
            't_useful_ms': 0.0,
            'queue_ms': 25.0,
        })
        samples, _, _ = bench.parse_jsonl_lines([json.dumps(r) for r in records])
        rep = bench.evaluate_planning_samples(samples)

        self.assertEqual(rep['counts']['total_planning_samples'], 20)
        self.assertEqual(rep['counts']['valid'], 18)
        self.assertEqual(rep['counts']['failed'], 1)
        self.assertEqual(rep['counts']['timeout'], 1)
        self.assertEqual(rep['counts']['missing_metric'], 0)
        # Valid-only diagnostic p95 is 1,200 ms, yet complete-denominator p95 MUST be unbounded (+inf) -> FAIL!
        self.assertEqual(rep['first_text_valid_only_diagnostic']['p95_ms'], 1200.0)
        self.assertTrue(rep['first_text_complete_denominator']['p95_unbounded'])
        self.assertIsNone(rep['first_text_complete_denominator']['p95_ms'])
        self.assertIsNone(rep['delta_vs_15s_ms'])
        self.assertEqual(rep['verdict'], 'FAIL')

        # 10 fast valid + 1 missing_metric + 1 corrupted JSON line -> N=12, 2 missing_metric -> FAIL!
        records2 = [json.dumps(_valid_sample(f'm{i:02d}', 900.0)) for i in range(1, 11)]
        records2.append(json.dumps({
            'sample_id': 'miss_no_accepted',
            'clock_origin': 'picked_up_at',  # excludes queue_ms!
            'first_text_ms': 900.0,
            'status': 'completed',
        }))
        records2.append('{not valid json!!!')
        s2, _, _ = bench.parse_jsonl_lines(records2)
        rep2 = bench.evaluate_planning_samples(s2)
        self.assertEqual(rep2['counts']['total_planning_samples'], 12)
        self.assertEqual(rep2['counts']['valid'], 10)
        self.assertEqual(rep2['counts']['missing_metric'], 2)
        self.assertTrue(rep2['first_text_complete_denominator']['p95_unbounded'])
        self.assertEqual(rep2['verdict'], 'FAIL')

        # Explicit accepted_at=None, negative queue skew, and complete_ms < first_text_ms all -> missing_metric
        bad_records = [
            {'sample_id': 'bad_acc_null', 'accepted_at': None, 'first_text_ms': 1000.0, 'status': 'completed'},
            {'sample_id': 'bad_neg_queue', 'queue_ms': -5.0, 'first_text_ms': 1000.0, 'status': 'completed'},
            {'sample_id': 'bad_before_pickup', 'queue_ms': 500.0, 'first_text_ms': 200.0, 'status': 'completed'},
            {'sample_id': 'bad_complete_inv', 'queue_ms': 10.0, 'first_text_ms': 1000.0, 'complete_ms': 900.0, 'status': 'completed'},
        ]
        s_bad, _, _ = bench.parse_jsonl_lines([json.dumps(r) for r in bad_records])
        self.assertEqual(len(s_bad), 4)
        for item in s_bad:
            self.assertEqual(item.bucket, 'missing_metric', msg=item)
            self.assertIsNone(item.t_useful_ms)

    def test_first_progress_never_miscounted_as_first_text(self) -> None:
        # 1. JSONL records with progress only, non-useful event kind, placeholder text, or hidden thought -> missing_metric!
        cases = [
            {
                'sample_id': 'progress_only_no_text',
                'queue_ms': 30.0,
                'first_progress_ms': 180.0,
                'first_text_ms': None,
                'status': 'completed',
            },
            {
                'sample_id': 'status_kind_masquerading',
                'queue_ms': 30.0,
                'first_progress_ms': 180.0,
                'first_text_ms': 180.0,
                'first_text_event_kind': 'status',
                'status': 'completed',
            },
            {
                'sample_id': 'progress_kind_masquerading',
                'queue_ms': 30.0,
                'first_text_ms': 200.0,
                'first_text_event_kind': 'progress',
                'status': 'completed',
            },
            {
                'sample_id': 'zh_placeholder_text',
                'queue_ms': 30.0,
                'first_text_ms': 220.0,
                'first_text_preview': '正在查询景点开放时间…',
                'status': 'completed',
            },
            {
                'sample_id': 'en_placeholder_text',
                'queue_ms': 30.0,
                'first_text_ms': 240.0,
                'first_text_preview': 'Checking the details...',
                'status': 'completed',
            },
            {
                'sample_id': 'hidden_thought_text',
                'queue_ms': 30.0,
                'first_text_ms': 260.0,
                'first_text_preview': '<think>internal reasoning</think>Day 1',
                'status': 'completed',
            },
        ]
        samples, _, _ = bench.parse_jsonl_lines([json.dumps(c) for c in cases])
        self.assertEqual(len(samples), len(cases))
        for s in samples:
            self.assertEqual(s.bucket, 'missing_metric', msg=f'{s.sample_id} must not be valid: {s}')
            self.assertIsNone(s.t_useful_ms)

        # 2. Direct TurnTelemetryTracker: status/progress record t_first_progress_ms ONLY, never t_useful_ms/t_text_ms
        clock = _ManualMonoClockNs(10_000_000_000)
        tracker = TurnTelemetryTracker(
            turn_id='turn-progress-guard',
            region='hk',
            intent='tier1_plan',
            track='tier1_curated',
            mono_ns_clock=clock,
        )
        clock.advance_ms(45.0)
        q_ms = tracker.mark_picked_up()
        self.assertAlmostEqual(q_ms, 45.0, places=3)
        # Idempotent second mark_picked_up keeps first pickup timestamp
        clock.advance_ms(20.0)
        self.assertAlmostEqual(tracker.mark_picked_up(), 45.0, places=3)

        # Emit progress & status -> sets t_first_progress_ms = 65.0 ms, leaves t_useful_ms/t_text_ms as None
        self.assertFalse(tracker.record_event('progress', text='正在核对景点'))
        clock.advance_ms(35.0)
        self.assertFalse(tracker.record_event('status', text='正在生成行程'))
        interim = tracker.finalize(close_terminal=False)
        self.assertAlmostEqual(interim.queue_ms or 0.0, 45.0, places=3)
        self.assertAlmostEqual(interim.t_first_progress_ms or 0.0, 65.0, places=3)
        self.assertIsNone(interim.t_useful_ms)
        self.assertIsNone(interim.t_text_ms)
        self.assertIsNone(interim.t_complete_ms)

        # Emit genuine verified planning output later
        clock.advance_ms(900.0)
        self.assertTrue(tracker.record_event('verified_block', verified=True, text='Day 1: Chen Clan Ancestral Hall'))
        clock.advance_ms(120.0)
        tracker.record_event('end')
        final = tracker.finalize(outcome='verified')
        self.assertAlmostEqual(final.queue_ms or 0.0, 45.0, places=3)
        self.assertAlmostEqual(final.t_first_progress_ms or 0.0, 65.0, places=3)
        self.assertAlmostEqual(final.t_useful_ms or 0.0, 1000.0, places=3)
        self.assertAlmostEqual(final.t_text_ms or 0.0, 1000.0, places=3)
        self.assertAlmostEqual(final.t_complete_ms or 0.0, 1120.0, places=3)
        self.assertLessEqual(final.queue_ms, final.t_first_progress_ms)
        self.assertLess(final.t_first_progress_ms, final.t_useful_ms)
        self.assertLessEqual(final.t_useful_ms, final.t_complete_ms)

    def test_insufficient_samples_returns_insufficient_samples_and_exit_code_2(self) -> None:
        # 1. Empty input -> INSUFFICIENT_SAMPLES
        rep_empty = bench.evaluate_planning_samples([])
        self.assertEqual(rep_empty['verdict'], 'INSUFFICIENT_SAMPLES')

        # 2. 9 valid fast samples (< 10) -> INSUFFICIENT_SAMPLES (CLI exit code 2)
        nine_lines = [json.dumps(_valid_sample(f'n{i}', 2200.0 + i * 100.0)) for i in range(1, 10)]
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / 'nine.jsonl'
            json_out = Path(tmp) / 'nine.json'
            md_out = Path(tmp) / 'nine.md'
            in_path.write_text('\n'.join(nine_lines) + '\n', encoding='utf-8')
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = bench.main([
                    '--mode', 'evaluate-jsonl',
                    '--input', str(in_path),
                    '--candidate-version', 'Build 109-rc',
                    '--json-out', str(json_out),
                    '--md-out', str(md_out),
                ])
            self.assertEqual(rc, 2)
            out = json.loads(json_out.read_text(encoding='utf-8'))
            self.assertEqual(out['verdict'], 'INSUFFICIENT_SAMPLES')
            self.assertEqual(out['counts']['valid'], 9)
            self.assertIn('INSUFFICIENT_SAMPLES', md_out.read_text(encoding='utf-8'))

        # 3. 12 records where 7 are consult (excluded) and only 5 are planning -> INSUFFICIENT_SAMPLES
        mixed = [
            json.dumps({**_valid_sample(f'c{i}', 1500.0), 'intent_category': 'consult'})
            for i in range(1, 8)
        ] + [
            json.dumps(_valid_sample(f'p{i}', 2500.0))
            for i in range(1, 6)
        ]
        s_mix, excl, _ = bench.parse_jsonl_lines(mixed)
        self.assertEqual((len(s_mix), excl), (5, 7))
        rep_mix = bench.evaluate_planning_samples(s_mix, excluded_non_planning_count=excl)
        self.assertEqual(rep_mix['verdict'], 'INSUFFICIENT_SAMPLES')
        self.assertEqual(rep_mix['counts']['excluded_non_planning'], 7)

    def test_hk_lio_log_jsonl_joining_queue_inclusion_and_unmatched_preservation(self) -> None:
        # 10 matched completed HK `/lio-log` lines (each queue=1000ms + first_text=3000ms = 4000ms)
        # + 1 ignored non-timing LIO_SWITCH line -> PASS!
        hk_lines = [
            json.dumps({
                'version': 'G2C-HK-lio-log.1',
                'at': '2026-12-28T06:00:00.000Z',
                'role': 'api',
                'line': 'LIO_SWITCH_APPLIED key=CJ_LIO_SKIP_INTAKE value=1',
            })
        ]
        for i in range(1, 11):
            mk = f'{i:016x}'
            acc = 1_700_000_000_000 + i * 10_000
            picked = acc + 1_000  # 1,000 ms queue
            hk_lines.append(json.dumps({
                'version': 'G2C-HK-lio-log.1',
                'at': '2026-12-28T06:00:01.000Z',
                'role': 'api',
                'line': f'LIO_TIMING_ACCEPTED message_key={mk} accepted_ms={acc}',
            }))
            hk_lines.append(json.dumps({
                'version': 'G2C-HK-lio-log.1',
                'at': '2026-12-28T06:00:05.000Z',
                'role': 'worker',
                'line': (
                    f'LIO_TIMING message_key={mk} run_id=run{i:02d} picked_up_ms={picked} '
                    f'started_ms=20 first_progress_ms=400 first_text_ms={2500 + i * 100} '
                    f'terminal_ms={3000 + i * 100} terminal=completed status=completed'
                ),
            }))

        samples, _, ignored = bench.parse_jsonl_lines(hk_lines)
        self.assertEqual((len(samples), ignored), (10, 1))
        rep = bench.evaluate_planning_samples(samples, candidate_version='Build 109 HK')
        self.assertEqual(rep['verdict'], 'PASS')
        # queue (1000) + max first_text_from_pickup (3500) = 4500 ms
        self.assertEqual(rep['queue_ms_observed']['p95_ms'], 1000.0)
        self.assertEqual(rep['first_progress_ms_observed_not_counted_as_first_text']['p95_ms'], 1400.0)
        self.assertEqual(rep['first_text_complete_denominator']['p95_ms'], 4500.0)
        self.assertEqual(rep['delta_vs_15s_ms'], -10_500.0)

        # Adding 1 unmatched LIO_TIMING run (no LIO_TIMING_ACCEPTED) MUST NOT be dropped -> missing_metric -> FAIL!
        hk_lines_unmatched = list(hk_lines)
        hk_lines_unmatched.append(json.dumps({
            'version': 'G2C-HK-lio-log.1',
            'at': '2026-12-28T06:01:00.000Z',
            'role': 'worker',
            'line': (
                'LIO_TIMING message_key=ffffffffffffffff run_id=run_unmatched picked_up_ms=1700000999000 '
                'started_ms=10 first_progress_ms=200 first_text_ms=1500 terminal_ms=1800 '
                'terminal=completed status=completed'
            ),
        }))
        s_unm, _, _ = bench.parse_jsonl_lines(hk_lines_unmatched)
        rep_unm = bench.evaluate_planning_samples(s_unm)
        self.assertEqual(rep_unm['counts']['total_planning_samples'], 11)
        self.assertEqual(rep_unm['counts']['valid'], 10)
        self.assertEqual(rep_unm['counts']['missing_metric'], 1)
        self.assertTrue(rep_unm['first_text_complete_denominator']['p95_unbounded'])
        self.assertEqual(rep_unm['verdict'], 'FAIL')

        # Adding a matched run with first_progress_ms=300 and first_text_ms=- MUST NOT use 300 -> missing_metric!
        hk_progress_only = [
            json.dumps({
                'version': 'G2C-HK-lio-log.1',
                'at': '2026-12-28T06:02:00.000Z',
                'role': 'api',
                'line': 'LIO_TIMING_ACCEPTED message_key=eeeeeeeeeeeeeeee accepted_ms=1700001000000',
            }),
            json.dumps({
                'version': 'G2C-HK-lio-log.1',
                'at': '2026-12-28T06:02:01.000Z',
                'role': 'worker',
                'line': (
                    'LIO_TIMING message_key=eeeeeeeeeeeeeeee run_id=run_prog_only picked_up_ms=1700001000200 '
                    'started_ms=5 first_progress_ms=300 first_text_ms=- terminal_ms=900 '
                    'terminal=completed status=completed'
                ),
            }),
        ]
        s_po, _, _ = bench.parse_jsonl_lines(hk_progress_only)
        self.assertEqual(len(s_po), 1)
        self.assertEqual(s_po[0].bucket, 'missing_metric')
        self.assertEqual(s_po[0].first_progress_ms, 500.0)
        self.assertIsNone(s_po[0].t_useful_ms)

    def test_v4_execution_bridge_and_planner_strict_monotonic_milestone_order(self) -> None:
        # Regression test for real timing gap fix: execute_and_emit_to_turn must NEVER freeze t_complete_ms < t_useful_ms!
        clock = _ManualMonoClockNs(5_000_000_000)
        planner = DualTrackPlanner(catalog=get_tier1_catalog(), mono_ns_clock=clock)
        bridge = V4ExecutionBridge(planner=planner, mono_ns_clock=clock, region='hk')
        engine = V4TurnEngine(
            mac_key=b'm5-2505-monotonic-order-key-32b!',
            mono_clock_ms=clock.now_ms,
            execution_bridge=bridge,
        )
        scope = 'acct:m5_2505_order'
        accept_ns = clock()
        req = TurnCreateRequest(
            request_id='req-order-1',
            episode_id='ep-order-1',
            journey_id=None,
            mode='preview',
            view=ViewGenerationInput(device_alias='ios', view_id='main', revision=1),
            legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
            focus_refs=FocusRefsInput(pace='balanced'),
            memory_epoch=1,
            locale='zh',
            input_ref='plan_gz',
        )
        created = engine.create_turn(scope, req)
        clock.advance_ms(85.0)  # Simulated queue wait
        plan_req = DualTrackPlanRequest(
            plan_id='plan-order-1',
            mode='single_city',
            legs=(DualTrackLegRequest(1, 'guangzhou', (1, 2)),),
            scope=scope,
            run_id=created.run_ref,
            locale='zh',
            region='hk',
        )
        outcome = bridge.execute_plan_for_turn(
            engine,
            scope,
            created.turn_id,
            plan_req,
            prompt_text='帮我规划广州两天行程',
            mode='preview',
            emit_progress_status=True,
            accept_mono_ns=accept_ns,
        )
        self.assertTrue(outcome.verified)
        t = outcome.telemetry
        self.assertIsNotNone(t.picked_up_mono_ns)
        self.assertAlmostEqual(t.queue_ms or 0.0, 85.0, places=3)
        self.assertIsNotNone(t.t_first_progress_ms)
        self.assertIsNotNone(t.t_useful_ms)
        self.assertIsNotNone(t.t_complete_ms)
        self.assertLessEqual(t.queue_ms, t.t_first_progress_ms)
        self.assertLessEqual(t.t_first_progress_ms, t.t_useful_ms)
        self.assertLessEqual(t.t_useful_ms, t.t_complete_ms)


class M52505LocalV4EndToEndRegressionTests(unittest.TestCase):
    def test_local_v4_benchmark_end_to_end_and_cli_jsonl_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / 'local_v4.json'
            md_path = Path(tmp) / 'local_v4.md'
            jsonl_path = Path(tmp) / 'local_v4.jsonl'
            eval_json_path = Path(tmp) / 'eval_roundtrip.json'

            buf1 = io.StringIO()
            with contextlib.redirect_stdout(buf1):
                rc_local = bench.main([
                    '--mode', 'local-v4',
                    '--candidate-version', 'Build 109-regression',
                    '--tier2-stub-latency-ms', '120',
                    '--json-out', str(json_path),
                    '--md-out', str(md_path),
                    '--jsonl-out', str(jsonl_path),
                ])
            self.assertEqual(rc_local, 0)

            bundle = json.loads(json_path.read_text(encoding='utf-8'))
            self.assertEqual(bundle['cost_usd'], 0.0)
            self.assertEqual(bundle['network_calls'], 0)
            self.assertEqual(bundle['legacy_planning_entry_count'], 0)
            self.assertGreaterEqual(len(bundle['scenarios']), 12)

            clean = bundle['clean_v4_benchmark']
            self.assertEqual(clean['verdict'], 'PASS')
            self.assertEqual(clean['counts']['valid'], len(bundle['scenarios']))
            self.assertEqual(clean['counts']['failed'], 0)
            self.assertEqual(clean['counts']['timeout'], 0)
            self.assertEqual(clean['counts']['missing_metric'], 0)
            self.assertTrue(clean['v4_stretch_5s_pass'])

            # Deterministic local regression gate: Tier 1 + Tier 2 stub p95 MUST stay well under 5,000 ms (and 15,000 ms)
            p95_ms = clean['first_text_complete_denominator']['p95_ms']
            self.assertIsNotNone(p95_ms)
            self.assertLess(p95_ms, 5_000.0)
            self.assertLess(clean['delta_vs_15s_ms'], -10_000.0)

            # Confirm bilingual (zh + en), multi-leg, compare, and both Tier 1 & Tier 2 tracks executed
            tracks = {row['track'] for row in bundle['scenarios']}
            locales = {row['locale'] for row in bundle['scenarios']}
            modes = {row['mode'] for row in bundle['scenarios']}
            self.assertEqual(tracks, {'tier1_curated', 'tier2_amap'})
            self.assertEqual(locales, {'zh', 'en'})
            self.assertEqual(modes, {'single_city', 'multi_leg', 'compare'})
            for row in bundle['scenarios']:
                self.assertLessEqual(row['queue_ms'], row['first_progress_ms'])
                self.assertLessEqual(row['first_progress_ms'], row['t_useful_ms'])
                self.assertLessEqual(row['t_useful_ms'], row['complete_ms'])
                self.assertLessEqual(row['compact_vector_tokens'], 120)

            # Confirm fault-injection audit proves complete-denominator fail-closed on failed/timeout/missing_metric
            fault_audit = bundle['fault_injection_audit']
            self.assertTrue(fault_audit['verified_fail_closed_denominator'])
            self.assertEqual(fault_audit['evaluation']['verdict'], 'FAIL')
            self.assertEqual(fault_audit['evaluation']['counts']['failed'], 1)
            self.assertEqual(fault_audit['evaluation']['counts']['timeout'], 1)
            self.assertEqual(fault_audit['evaluation']['counts']['missing_metric'], 1)

            # Round-trip the exported synthetic JSONL directly into `--mode evaluate-jsonl`:
            # Codex S06: MUST refuse L2 PASS (rc=3, verdict=SYNTHETIC_NOT_L2, evidence_tier=local_synthetic)
            # while still preserving exact sample counts & p95 latency diagnostics.
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_eval = bench.main([
                    '--mode', 'evaluate-jsonl',
                    '--input', str(jsonl_path),
                    '--candidate-version', 'Build 109-roundtrip',
                    '--json-out', str(eval_json_path),
                ])
            self.assertEqual(rc_eval, 3)
            rt = json.loads(eval_json_path.read_text(encoding='utf-8'))
            self.assertEqual(rt['verdict'], 'SYNTHETIC_NOT_L2')
            self.assertEqual(rt['evidence_tier'], 'local_synthetic')
            self.assertFalse(rt['l2_eligible'])
            self.assertEqual(rt['counts']['valid'], len(bundle['scenarios']))
            self.assertAlmostEqual(
                rt['first_text_complete_denominator']['p95_ms'],
                clean['first_text_complete_denominator']['p95_ms'],
                places=2,
            )

            # Markdown summary contains historical baseline & key contract markers
            md_text = md_path.read_text(encoding='utf-8')
            self.assertIn('18,046.00 ms', md_text)
            self.assertIn('+3,046.00 ms', md_text)
            self.assertIn('legacy_planning_entry_count = 0', md_text)


class M52505R1HardeningRegressionTests(unittest.TestCase):
    """Negative & positive regression coverage for all R1 P1-1..P1-5 and P2-1..P2-3 findings."""

    @staticmethod
    def _hk_wrap(role: str, line: str) -> str:
        return json.dumps({
            'version': 'G2C-HK-lio-log.1',
            'at': '2026-12-28T07:00:00.000Z',
            'role': role,
            'line': line,
        })

    def test_p1_1_orphan_lio_timing_accepted_never_silently_dropped(self) -> None:
        # 15 accepted messages, only 10 completed fast worker runs (5 dropped/crashed/stuck waiting) -> FAIL!
        lines: list[str] = []
        base_ms = 1_700_000_000_000
        for i in range(1, 16):
            mk = f'{i:016x}'
            acc = base_ms + i * 5_000
            lines.append(self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk} accepted_ms={acc}'))
            if i <= 10:
                lines.append(self._hk_wrap(
                    'worker',
                    f'LIO_TIMING message_key={mk} run_id=run{i:02d} picked_up_ms={acc + 100} '
                    f'started_ms=10 first_progress_ms=200 first_text_ms=1200 terminal_ms=1400 '
                    f'terminal=completed status=completed',
                ))

        parsed = bench.parse_jsonl_lines_detailed(lines)
        rep = bench.evaluate_planning_samples(
            parsed.samples,
            duplicate_lines_deduped=parsed.duplicate_lines_deduped,
        )
        self.assertEqual(rep['counts']['total_planning_samples'], 15)
        self.assertEqual(rep['counts']['valid'], 10)
        self.assertEqual(rep['counts']['missing_metric'], 5)
        self.assertTrue(rep['first_text_complete_denominator']['p95_unbounded'])
        self.assertEqual(rep['verdict'], 'FAIL')
        orphan_reasons = [d['bucket_reason'] for d in rep['non_valid_details']]
        self.assertEqual(orphan_reasons, ['UNMATCHED_ACCEPTED_NO_WORKER_RUN'] * 5)

    def test_p1_2_duplicate_idempotent_dedup_and_conflicting_duplicate_fail_closed(self) -> None:
        # 1. Single fast sample repeated 10 times via sample_id OR request_id -> total=1 -> INSUFFICIENT_SAMPLES (exit 2)
        one_rec = {
            'request_id': 'req-dup-001',
            'intent_category': 'planning',
            'track': 'tier1_curated',
            'clock_origin': 'accepted_at',
            'queue_ms': 25.0,
            'first_progress_ms': 80.0,
            't_useful_ms': 900.0,
            'complete_ms': 950.0,
            'status': 'completed',
            'verified': True,
        }
        dup_lines = [json.dumps(one_rec)] * 10
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / 'dup10.jsonl'
            json_out = Path(tmp) / 'dup10.json'
            in_path.write_text('\n'.join(dup_lines) + '\n', encoding='utf-8')
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = bench.main([
                    '--mode', 'evaluate-jsonl',
                    '--input', str(in_path),
                    '--json-out', str(json_out),
                ])
            self.assertEqual(rc, 2)
            out = json.loads(json_out.read_text(encoding='utf-8'))
            self.assertEqual(out['verdict'], 'INSUFFICIENT_SAMPLES')
            self.assertEqual(out['counts']['total_planning_samples'], 1)
            self.assertEqual(out['counts']['valid'], 1)
            self.assertEqual(out['counts']['duplicate_lines_deduped'], 9)

        # 2. Identical HK (message_key, run_id) duplicated 10 times -> total=1 -> INSUFFICIENT_SAMPLES
        hk_dup = [
            self._hk_wrap('api', 'LIO_TIMING_ACCEPTED message_key=1111111111111111 accepted_ms=1700000000000'),
        ] + [
            self._hk_wrap(
                'worker',
                'LIO_TIMING message_key=1111111111111111 run_id=rdup1 picked_up_ms=1700000000100 '
                'started_ms=10 first_progress_ms=100 first_text_ms=800 terminal_ms=900 '
                'terminal=completed status=completed',
            )
        ] * 10
        p_hk_dup = bench.parse_jsonl_lines_detailed(hk_dup)
        self.assertEqual(len(p_hk_dup.samples), 1)
        self.assertEqual(p_hk_dup.duplicate_lines_deduped, 9)
        r_hk_dup = bench.evaluate_planning_samples(
            p_hk_dup.samples,
            duplicate_lines_deduped=p_hk_dup.duplicate_lines_deduped,
        )
        self.assertEqual(r_hk_dup['verdict'], 'INSUFFICIENT_SAMPLES')

        # 3. Conflicting duplicate sample_id/request_id AND conflicting HK (message_key, run_id) -> missing_metric -> FAIL!
        records = [json.dumps(_valid_sample(f'ok_{i:02d}', 1500.0)) for i in range(1, 10)]
        records.append(json.dumps({**_valid_sample('conflict_10', 1200.0), 'request_id': 'req-c10'}))
        records.append(json.dumps({**_valid_sample('conflict_10', 9800.0), 'request_id': 'req-c10'}))
        p_conf = bench.parse_jsonl_lines_detailed(records)
        r_conf = bench.evaluate_planning_samples(p_conf.samples, duplicate_lines_deduped=p_conf.duplicate_lines_deduped)
        self.assertEqual(r_conf['counts']['total_planning_samples'], 10)
        self.assertEqual(r_conf['counts']['valid'], 9)
        self.assertEqual(r_conf['counts']['missing_metric'], 1)
        self.assertEqual(r_conf['counts']['duplicate_lines_deduped'], 1)
        self.assertEqual(r_conf['non_valid_details'][0]['bucket_reason'], 'CONFLICTING_DUPLICATE_SAMPLE')
        self.assertEqual(r_conf['verdict'], 'FAIL')

        # Conflicting HK (message_key, run_id) with different first_text_ms -> CONFLICTING_DUPLICATE_SAMPLE
        hk_conf = [
            self._hk_wrap('api', 'LIO_TIMING_ACCEPTED message_key=2222222222222222 accepted_ms=1700000000000'),
            self._hk_wrap(
                'worker',
                'LIO_TIMING message_key=2222222222222222 run_id=rconf1 picked_up_ms=1700000000100 '
                'started_ms=10 first_progress_ms=100 first_text_ms=800 terminal_ms=900 '
                'terminal=completed status=completed',
            ),
            self._hk_wrap(
                'worker',
                'LIO_TIMING message_key=2222222222222222 run_id=rconf1 picked_up_ms=1700000000100 '
                'started_ms=10 first_progress_ms=100 first_text_ms=5800 terminal_ms=5900 '
                'terminal=completed status=completed',
            ),
        ]
        p_hk_conf = bench.parse_jsonl_lines_detailed(hk_conf)
        self.assertEqual(len(p_hk_conf.samples), 1)
        self.assertEqual(p_hk_conf.samples[0].bucket, 'missing_metric')
        self.assertEqual(p_hk_conf.samples[0].bucket_reason, 'CONFLICTING_DUPLICATE_SAMPLE')

    def test_p1_3_out_of_order_accepted_takes_earliest_min_and_stable_chronological_sort(self) -> None:
        # 1. Out-of-order duplicate LIO_TIMING_ACCEPTED: later timestamp appears first, true earlier timestamp appears later!
        #    True queue + first_text = (1700000015000 - 1700000000000) + 1000 = 16,000 ms > 15,000 ms -> FAIL!
        lines: list[str] = []
        base = 1_700_000_000_000
        for i in range(1, 10):
            mk = f'{i:016x}'
            acc = base + i * 30_000
            lines.append(self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk} accepted_ms={acc}'))
            lines.append(self._hk_wrap(
                'worker',
                f'LIO_TIMING message_key={mk} run_id=r{i:02d} picked_up_ms={acc + 100} '
                f'started_ms=10 first_progress_ms=100 first_text_ms=1500 terminal_ms=1600 '
                f'terminal=completed status=completed',
            ))

        # 10th sample has out-of-order LIO_TIMING_ACCEPTED: retry (base + 14000) logged BEFORE original (base + 0)
        mk10 = f'{10:016x}'
        lines.append(self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk10} accepted_ms={base + 14_000}'))
        lines.append(self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk10} accepted_ms={base}'))
        lines.append(self._hk_wrap(
            'worker',
            f'LIO_TIMING message_key={mk10} run_id=r10 picked_up_ms={base + 15_000} '
            f'started_ms=10 first_progress_ms=200 first_text_ms=1000 terminal_ms=1200 '
            f'terminal=completed status=completed',
        ))

        parsed = bench.parse_jsonl_lines_detailed(lines)
        rep = bench.evaluate_planning_samples(parsed.samples)
        self.assertEqual(rep['counts']['total_planning_samples'], 10)
        self.assertEqual(rep['counts']['valid'], 10)
        self.assertEqual(rep['counts']['valid_over_15s'], 1)
        self.assertEqual(rep['first_text_complete_denominator']['p95_ms'], 16_000.0)
        self.assertEqual(rep['delta_vs_15s_ms'], 1_000.0)
        self.assertEqual(rep['verdict'], 'FAIL')
        # Also verify chronological sort put mk10 (accepted_ms=base) first before mk1 (base+30000)
        self.assertEqual(parsed.samples[0].sample_id, f'lio_timing:{mk10}:r10')

        # 2. Out-of-order failed run placed at end of file chronologically sits in middle -> breaks max_consecutive_valid!
        chrono_lines: list[str] = []
        for i in range(1, 22):
            if i == 11:
                continue  # append failed run #11 at the END of the file!
            mk = f'{100 + i:016x}'
            acc = base + i * 1_000
            chrono_lines.append(self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk} accepted_ms={acc}'))
            chrono_lines.append(self._hk_wrap(
                'worker',
                f'LIO_TIMING message_key={mk} run_id=c{i:02d} picked_up_ms={acc + 50} '
                f'started_ms=5 first_progress_ms=50 first_text_ms=500 terminal_ms=600 '
                f'terminal=completed status=completed',
            ))
        # Chronologically #11 (between #10 and #12), appended last in file
        mk11 = f'{111:016x}'
        acc11 = base + 11 * 1_000
        chrono_lines.append(self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk11} accepted_ms={acc11}'))
        chrono_lines.append(self._hk_wrap(
            'worker',
            f'LIO_TIMING message_key={mk11} run_id=c11 picked_up_ms={acc11 + 50} '
            f'started_ms=5 first_progress_ms=50 first_text_ms=- terminal_ms=600 '
            f'terminal=failed status=failed',
        ))
        p_ch = bench.parse_jsonl_lines_detailed(chrono_lines)
        r_ch = bench.evaluate_planning_samples(p_ch.samples)
        # Sorted: 10 valid (#1..#10), 1 failed (#11), 10 valid (#12..#21) -> max_consecutive_valid == 10 (NOT 20!)
        self.assertEqual(r_ch['counts']['max_consecutive_valid'], 10)
        self.assertEqual(r_ch['counts']['failed'], 1)

    def test_p1_4_malformed_lio_timing_lines_inside_hk_wrapper_go_to_missing_metric_not_ignored(self) -> None:
        lines = [
            self._hk_wrap('api', 'LIO_SWITCH_APPLIED key=CJ_LIO_SKIP_INTAKE value=1'),  # genuinely ignored non-timing
            self._hk_wrap('api', 'LIO_TIMING_ACCEPTED message_key=aaaaaaaaaaaaaaaa accepted_ms=-50'),  # negative!
            self._hk_wrap('api', 'LIO_TIMING_ACCEPTED message_key=truncated'),  # truncated!
            self._hk_wrap(
                'worker',
                'LIO_TIMING message_key=bbbbbbbbbbbbbbbb run_id=r1 picked_up_ms=1700000000100 '
                'started_ms=5 first_progress_ms=-10 first_text_ms=500 terminal_ms=600 '
                'terminal=completed status=completed',
            ),  # negative first_progress offset!
            self._hk_wrap('worker', 'LIO_TIMING message_key=cccccccccccccccc run_id=r2 picked_up_ms=1700000000100'),  # truncated!
        ]
        parsed = bench.parse_jsonl_lines_detailed(lines)
        self.assertEqual(parsed.ignored_non_timing, 1)
        self.assertEqual(len(parsed.samples), 4)
        for s in parsed.samples:
            self.assertEqual(s.bucket, 'missing_metric', msg=s)
            self.assertEqual(s.bucket_reason, 'MALFORMED_LIO_TIMING_LINE')

    def test_p1_5_and_p2_2_anti_pollution_clock_origin_monotonic_and_status_guards(self) -> None:
        # 1. Anti-pollution: blank preview, lio_progress.1:/lio_tool: prefix in preview or kind -> missing_metric
        polluted = [
            {**_valid_sample('p_empty_prev', 1000.0), 'first_text_preview': '   '},
            {**_valid_sample('p_prog_pref', 1000.0), 'first_text_preview': 'lio_progress.1:{"stage":"verify"}'},
            {**_valid_sample('p_tool_pref', 1000.0), 'first_text_preview': 'lio_tool:{"key":"weather"}'},
            {**_valid_sample('p_kind_prog', 1000.0), 'first_text_event_kind': 'lio_progress.1:verify'},
            {**_valid_sample('p_src_tool', 1000.0), 'first_text_source': 'lio_tool:place_search'},
        ]
        for rec in polluted:
            s = bench.classify_l0_record(rec, default_id='x')
            self.assertIsNotNone(s)
            self.assertEqual(s.bucket, 'missing_metric', msg=f'{rec["sample_id"]} must be missing_metric: {s}')
            self.assertIsNone(s.t_useful_ms)

        # 2. Clock origin allowlist rejects started_at / client_mono; P2-2 picked_up_at symmetrically adds queue_ms!
        for bad_origin in ('started_at', 'client_mono', 'first_progress_at', 'wall_unknown'):
            s_bad = bench.classify_l0_record(
                {**_valid_sample(f'bad_org_{bad_origin}', 1200.0), 'clock_origin': bad_origin},
                default_id='x',
            )
            self.assertIsNotNone(s_bad)
            self.assertEqual(s_bad.bucket, 'missing_metric', msg=s_bad)
            self.assertIn('UNSUPPORTED_CLOCK_ORIGIN', s_bad.bucket_reason)

        # P2-2: clock_origin='picked_up_at' + queue_ms=500 + fp=200 + ft=3000 + complete=3200 -> 700 / 3500 / 3700 VALID!
        s_sym = bench.classify_l0_record(
            {
                'sample_id': 'pickup_sym_ok',
                'clock_origin': 'picked_up_at',
                'queue_ms': 500.0,
                'first_progress_ms': 200.0,
                'first_text_ms': 3000.0,
                'complete_ms': 3200.0,
                'status': 'completed',
            },
            default_id='x',
        )
        self.assertIsNotNone(s_sym)
        self.assertEqual(s_sym.bucket, 'valid', msg=s_sym)
        self.assertEqual(s_sym.queue_ms, 500.0)
        self.assertEqual(s_sym.first_progress_ms, 700.0)
        self.assertEqual(s_sym.t_useful_ms, 3500.0)
        self.assertEqual(s_sym.complete_ms, 3700.0)

        # 3. Direct L0 monotonic order violations: negative first_progress_ms, first_progress_ms < queue_ms
        for bad_mono in (
            {**_valid_sample('neg_fp', 1000.0), 'first_progress_ms': -10.0},
            {**_valid_sample('fp_lt_q', 1000.0), 'queue_ms': 300.0, 'first_progress_ms': 150.0},
            {**_valid_sample('comp_lt_fp', 1000.0), 'first_progress_ms': 1200.0, 'complete_ms': 1100.0},
        ):
            s_m = bench.classify_l0_record(bad_mono, default_id='x')
            self.assertIsNotNone(s_m)
            self.assertEqual(s_m.bucket, 'missing_metric', msg=s_m)
            self.assertIsNone(s_m.t_useful_ms)

        # 4. HK LIO_TIMING monotonic offsets: started_ms <= first_progress_ms <= first_text_ms <= terminal_ms
        hk_bad_mono_cases = [
            'started_ms=300 first_progress_ms=100 first_text_ms=800 terminal_ms=900',
            'started_ms=10 first_progress_ms=1200 first_text_ms=800 terminal_ms=1500',
            'started_ms=10 first_progress_ms=200 first_text_ms=1500 terminal_ms=1200',
        ]
        for idx, fields in enumerate(hk_bad_mono_cases, start=1):
            mk = f'{500 + idx:016x}'
            hk_lines = [
                self._hk_wrap('api', f'LIO_TIMING_ACCEPTED message_key={mk} accepted_ms=1700000000000'),
                self._hk_wrap(
                    'worker',
                    f'LIO_TIMING message_key={mk} run_id=rmono{idx} picked_up_ms=1700000000100 '
                    f'{fields} terminal=completed status=completed',
                ),
            ]
            p_m = bench.parse_jsonl_lines_detailed(hk_lines)
            self.assertEqual(len(p_m.samples), 1)
            self.assertEqual(p_m.samples[0].bucket, 'missing_metric', msg=p_m.samples[0])
            self.assertIn('HK_MONOTONIC_ORDER_VIOLATION', p_m.samples[0].bucket_reason)

        # 5. status='exception' -> failed; terminal='unknown' with status='completed' -> missing_metric (NOT valid!)
        s_exc = bench.classify_l0_record(
            {**_valid_sample('exc_case', 900.0), 'status': 'exception', 'verified': None},
            default_id='x',
        )
        self.assertIsNotNone(s_exc)
        self.assertEqual(s_exc.bucket, 'failed')
        self.assertIsNone(s_exc.t_useful_ms)

        s_term_unk = bench.classify_l0_record(
            {**_valid_sample('term_unk', 900.0), 'status': 'completed', 'terminal': 'unknown'},
            default_id='x',
        )
        self.assertIsNotNone(s_term_unk)
        self.assertEqual(s_term_unk.bucket, 'missing_metric')
        self.assertEqual(s_term_unk.bucket_reason, 'UNRECOGNIZED_TERMINAL:unknown')
        self.assertIsNone(s_term_unk.t_useful_ms)

    def test_p2_1_render_local_v4_markdown_formats_fault_row_dynamically(self) -> None:
        bundle = bench.run_local_v4_benchmark(candidate_version='Build 109-p2-1')
        # Mutate a shallow copy of fault_eval to finite p95=4321.0 & verdict='PASS' to prove zero hardcoded '+inf'!
        mutated = json.loads(json.dumps(bundle))
        fe = mutated['fault_injection_audit']['evaluation']
        fe['verdict'] = 'PASS'
        fe['delta_vs_15s_ms'] = -10_679.0
        fe['first_text_complete_denominator']['p95_ms'] = 4321.0
        fe['first_text_complete_denominator']['p95_unbounded'] = False
        fe['first_text_complete_denominator']['p99_ms'] = 4999.0
        fe['first_text_complete_denominator']['p99_unbounded'] = False
        md = bench.render_local_v4_markdown(mutated)
        self.assertIn('4,321.00 ms', md)
        self.assertIn('4,999.00 ms', md)
        self.assertIn('-10,679.00 ms', md)
        self.assertNotIn('**+inf (UNBOUNDED)**', md)

    def test_p2_3_mark_picked_up_samples_clock_inside_lock_concurrently(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        clock = _ManualMonoClockNs(10_000_000_000)
        tracker = TurnTelemetryTracker(turn_id='t-conc-pickup', mono_ns_clock=clock)
        clock.advance_ms(33.0)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: tracker.mark_picked_up(), range(16)))
        self.assertTrue(all(abs(v - 33.0) < 1e-6 for v in results))
        rec = tracker.finalize(outcome='verified')
        self.assertAlmostEqual(rec.queue_ms or 0.0, 33.0, places=3)
        self.assertEqual(rec.segments['queue'].count, 1)

    def test_codex_s06_offline_synthetic_jsonl_never_labelled_l2_pass(self) -> None:
        """Codex S06: exporting local-v4 JSONL and feeding it to --mode evaluate-jsonl MUST refuse L2 PASS."""
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            jsonl_path = Path(td) / 'local_synth.jsonl'
            rc_local = bench.main(['--mode', 'local-v4', '--jsonl-out', str(jsonl_path)])
            self.assertEqual(rc_local, 0)
            self.assertTrue(jsonl_path.is_file())

            # Evaluate that exported synthetic JSONL via evaluate-jsonl -> MUST NOT pass as L2!
            json_out = Path(td) / 'eval.json'
            md_out = Path(td) / 'eval.md'
            rc_eval = bench.main([
                '--mode', 'evaluate-jsonl',
                '--input', str(jsonl_path),
                '--json-out', str(json_out),
                '--md-out', str(md_out),
            ])
            self.assertEqual(rc_eval, 3)
            report = json.loads(json_out.read_text(encoding='utf-8'))
            self.assertEqual(report['evidence_tier'], 'local_synthetic')
            self.assertFalse(report['l2_eligible'])
            self.assertEqual(report['verdict'], 'SYNTHETIC_NOT_L2')
            self.assertGreaterEqual(report['synthetic_sample_count'], 10)
            md = md_out.read_text(encoding='utf-8')
            self.assertNotIn('# Issue #2505 L2 规划类首段正文延迟评分报告（`PASS`）', md)
            self.assertIn('非 L2', md)

            # Even if someone strips `synthetic: true` and `source_format`, `simulated_stub_ms` still blocks L2!
            stripped_lines = []
            for raw in jsonl_path.read_text(encoding='utf-8').splitlines():
                obj = json.loads(raw)
                obj.pop('synthetic', None)
                obj.pop('source_format', None)
                stripped_lines.append(json.dumps(obj))
            parsed = bench.parse_jsonl_lines_detailed(stripped_lines)
            rep_stripped = bench.evaluate_planning_samples(parsed.samples, evaluation_scope='l2_jsonl')
            self.assertEqual(rep_stripped['evidence_tier'], 'local_synthetic')
            self.assertEqual(rep_stripped['verdict'], 'SYNTHETIC_NOT_L2')


if __name__ == '__main__':
    unittest.main()
