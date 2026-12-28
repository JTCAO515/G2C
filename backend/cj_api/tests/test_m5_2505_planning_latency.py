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

            # Round-trip the exported JSONL directly into `--mode evaluate-jsonl`
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_eval = bench.main([
                    '--mode', 'evaluate-jsonl',
                    '--input', str(jsonl_path),
                    '--candidate-version', 'Build 109-roundtrip',
                    '--json-out', str(eval_json_path),
                ])
            self.assertEqual(rc_eval, 0)
            rt = json.loads(eval_json_path.read_text(encoding='utf-8'))
            self.assertEqual(rt['verdict'], 'PASS')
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


if __name__ == '__main__':
    unittest.main()
