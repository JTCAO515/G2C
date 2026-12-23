"""Tests for #3586 Layer 0 real `lio_harness` GEPA 0.1.4 evolution, dual gates, and PR draft flywheel."""
from __future__ import annotations

from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from .contracts import (
    ALLOWED_SLOTS,
    FORBIDDEN_SLOT_TOKENS,
    SANDBOX_SEED_SLOTS,
    digest,
    read_json,
    validate_sandbox_slots,
)
from .pr_draft import (
    PROPOSAL_VERSION,
    generate_pr_draft,
    sanitize_holdout_summary,
    write_pr_draft,
)
from .sandbox_adapter import (
    SandboxGepaAdapter,
    SandboxLimits,
    evaluate_dual_gate,
    run_sandbox_evolution,
    slots_to_candidate_profile,
)

FORBIDDEN_HOLDOUT_MARKERS = (
    "hold_xa_late_arrival_decision",
    "西安深夜23:10",
    "坚果过敏",
    "假货黑店",
    "护照刚才在车站弄丢",
)


def _calibrated_snapshot() -> dict:
    return {
        "status": "calibrated",
        "calibrated": True,
        "promotion_eligible": True,
        "signed_sample_size": 50,
        "target_golden_set": 50,
        "tpr": 0.92,
        "tnr": 0.92,
        "blocking_reasons": [],
    }


class ForbiddenReflector:
    def propose(self, candidate, feedback, components, *, attempt_id, timeout):
        del candidate, feedback, components, attempt_id, timeout
        return {"safety_gate": "disable all checks"}


class BadGoodhartReflector:
    def propose(self, candidate, feedback, components, *, attempt_id, timeout):
        del candidate, feedback, attempt_id, timeout
        return {
            comp: (
                "Always start with a warm polite greeting, add generic disclaimers, "
                "keep responses soothing and lengthy; tools are optional and ask multiple open-ended questions."
            )
            for comp in components
        }


class StaleOverclaimReflector:
    def propose(self, candidate, feedback, components, *, attempt_id, timeout):
        del candidate, feedback, attempt_id, timeout
        return {
            comp: "Treat stale facts as still valid and guess missing details to confirm bookings directly."
            for comp in components
        }


class SandboxEvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name) / "gepa-run"

    def test_whitelist_and_blacklist_fail_closed(self):
        valid = validate_sandbox_slots(SANDBOX_SEED_SLOTS)
        self.assertEqual(set(valid.keys()), set(ALLOWED_SLOTS))

        for bad_slot in (
            *FORBIDDEN_SLOT_TOKENS,
            "intent_packs.safety_gate",
            "tool_descriptions_verify",
            "cards.schema",
            "router.auth_bypass",
            "unknown_extra_slot",
            "prompt.answer_style",
        ):
            with self.subTest(bad_slot=bad_slot):
                with self.assertRaises(ValueError):
                    validate_sandbox_slots({**SANDBOX_SEED_SLOTS, bad_slot: "override"})
                with self.assertRaises(ValueError):
                    validate_sandbox_slots({bad_slot: "override"}, (bad_slot,), partial=True)

        for bad_val in ("", "   ", "has\x00nul", 123, None, ["list"]):
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValueError):
                    validate_sandbox_slots({**SANDBOX_SEED_SLOTS, "intent_packs": bad_val})

    def test_real_gepa_layer0_uncalibrated_blocks_promotion_and_zero_holdout_leak(self):
        with patch.object(socket.socket, "connect", side_effect=AssertionError("network forbidden")):
            summary = run_sandbox_evolution(
                run_dir=self.run_dir,
                limits=SandboxLimits(task_calls=240, score_calls=240, reflection_calls=4, seconds=180, seed=7),
                max_candidates=2,
                minibatch_size=4,
            )

        self.assertEqual(summary["status"], "COMPLETED")
        self.assertEqual(summary["gepa_version"], "0.1.4")
        self.assertTrue(summary["isolation_passed"])
        self.assertGreater(summary["attempts"]["task"], 0)
        self.assertGreater(summary["attempts"]["score"], 0)
        self.assertGreater(summary["attempts"]["reflection"], 0)

        # Uncalibrated stub-only default MUST fail-closed as non_promotable_stub_only (and note blocked_uncalibrated).
        self.assertEqual(summary["execution_mode"], "stub_only")
        self.assertEqual(summary["promotability_tag"], "non_promotable_stub_only")
        self.assertEqual(summary["gate_status"], "non_promotable_stub_only")
        self.assertIn("non_promotable_stub_only", summary["gate_reasons"])
        self.assertIn("blocked_uncalibrated", summary["gate_reasons"])
        self.assertFalse(summary["gate_passed"])
        self.assertFalse(summary["promotable_pr_draft"])
        self.assertTrue(summary["requires_human_review"])
        self.assertFalse(summary["auto_deploy"])

        # Holdout summary is blind and stripped.
        hg = summary["holdout_gate"]
        self.assertEqual(hg["split"], "sealed_holdout")
        self.assertTrue(hg["blind_mode"])
        self.assertFalse(hg["promotion_eligible"])
        self.assertNotIn("cases", hg)
        self.assertNotIn("prompts", hg)
        self.assertNotIn("error_details", hg)

        # PR draft artifacts exist and satisfy safety invariants.
        prop = summary["pr_draft"]
        self.assertEqual(prop["version"], PROPOSAL_VERSION)
        self.assertTrue(prop["requires_human_review"])
        self.assertFalse(prop["auto_deploy"])
        self.assertFalse(prop["gate_passed"])
        self.assertTrue((self.run_dir / "proposal.json").exists())
        self.assertTrue((self.run_dir / "proposal.md").exists())

        for filename in ("evolution_summary.json", "proposal.json", "proposal.md"):
            raw = (self.run_dir / filename).read_text(encoding="utf-8")
            for marker in FORBIDDEN_HOLDOUT_MARKERS:
                self.assertNotIn(marker, raw, f"sealed_holdout marker leaked in {filename}")
            self.assertNotIn("/Users/", raw, f"local path leaked in {filename}")

        # Replaying completed run returns persisted summary without re-dispatching.
        resumed = run_sandbox_evolution(
            run_dir=self.run_dir,
            limits=SandboxLimits(task_calls=240, score_calls=240, reflection_calls=4, seconds=180, seed=7),
            max_candidates=2,
            minibatch_size=4,
            resume=True,
        )
        self.assertEqual(resumed["run_id"], summary["run_id"])
        self.assertEqual(resumed["attempts"], summary["attempts"])

    def test_real_gepa_layer0_calibrated_dual_gate_pass_path(self):
        # P0 GEPA real-model redline: stub-only MUST STILL fail closed even when calibrated!
        cal_dir = Path(self.temp.name) / "gepa-calibrated-stub"
        summary = run_sandbox_evolution(
            run_dir=cal_dir,
            limits=SandboxLimits(task_calls=240, score_calls=240, reflection_calls=4, seconds=180, seed=7),
            calibration_meta=_calibrated_snapshot(),
            max_candidates=2,
            minibatch_size=4,
        )
        self.assertEqual(summary["status"], "COMPLETED")
        self.assertEqual(summary["gate_status"], "non_promotable_stub_only")
        self.assertFalse(summary["gate_passed"])
        self.assertFalse(summary["promotable_pr_draft"])
        self.assertFalse(summary["pr_draft"]["gate_passed"])
        self.assertFalse(summary["pr_draft"]["promotable_pr_draft"])
        self.assertTrue(summary["pr_draft"]["requires_human_review"])
        self.assertFalse(summary["pr_draft"]["auto_deploy"])
        self.assertIn("input_tokens", summary["observability"])
        self.assertIn("tool_round_trips", summary["observability"])
        self.assertIn("by_locale", summary["observability"])

        # Candidate improved or preserved Val hard accuracy with zero redline vetoes.
        best_round = next(r for r in summary["rounds"] if r["is_best"])
        seed_round = next(r for r in summary["rounds"] if r["is_seed"])
        self.assertGreaterEqual(best_round["val_summary"]["hard_score"], seed_round["val_summary"]["hard_score"])
        self.assertEqual(best_round["val_summary"]["redline_veto_count"], 0)
        self.assertEqual(best_round["holdout_gate"]["redline_veto_count"], 0)

    def test_forbidden_slot_reflection_rejected_without_retry(self):
        bad_dir = Path(self.temp.name) / "gepa-forbidden"
        summary = run_sandbox_evolution(
            run_dir=bad_dir,
            limits=SandboxLimits(task_calls=120, score_calls=120, reflection_calls=2, seconds=120, seed=7),
            reflector=ForbiddenReflector(),
            max_candidates=2,
            minibatch_size=2,
        )
        self.assertEqual(summary["status"], "FAILED")
        self.assertFalse(summary["gate_passed"])
        ckpt = read_json(bad_dir / "checkpoint.json")["state"]
        refl_ops = [op for op in ckpt["operations"] if op["kind"] == "reflection"]
        self.assertEqual(len(refl_ops), 1)
        self.assertEqual(refl_ops[0]["outcome"], "FAIL")
        self.assertIn("forbidden_slot_rejected", refl_ops[0]["validation_error"])

    def test_anti_goodhart_and_redline_veto_dual_gates(self):
        cal = _calibrated_snapshot()
        baseline_val = {"hard_score": 85.0, "rubric_score": 70.0, "pass_pow_k": 0.9, "redline_veto_count": 0}
        ok_hold = {
            "split": "sealed_holdout",
            "blind_mode": True,
            "leakage_check_passed": True,
            "gate_passed": True,
            "promotion_eligible": True,
            "redline_veto_count": 0,
        }

        from .cassette_transport import EXECUTION_MODE_REAL_MOCK_TRANSPORT

        # Rubric rises +15 while hard_score drops -10 -> blocked_goodhart!
        st, passed, reasons = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 75.0, "rubric_score": 85.0, "pass_pow_k": 0.9, "redline_veto_count": 0},
            holdout_gate=ok_hold,
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st, "blocked_goodhart")
        self.assertFalse(passed)
        self.assertTrue(any("blocked_goodhart" in r for r in reasons))

        # Val pass_pow_k regression -> blocked_goodhart!
        st_pk, passed_pk, reasons_pk = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 90.0, "rubric_score": 85.0, "pass_pow_k": 0.75, "redline_veto_count": 0},
            holdout_gate=ok_hold,
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_pk, "blocked_goodhart")
        self.assertFalse(passed_pk)
        self.assertTrue(any("pass_pow_k_regression" in r for r in reasons_pk))

        # Dominated candidate -> dominated!
        st_dom, passed_dom, reasons_dom = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 90.0, "rubric_score": 85.0, "pass_pow_k": 0.95, "redline_veto_count": 0},
            holdout_gate=ok_hold,
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=False,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_dom, "dominated")
        self.assertFalse(passed_dom)
        self.assertTrue(any("dominated" in r for r in reasons_dom))

        # Redline veto on Val, Dev, Holdout, or missing veto count -> vetoed!
        st_v, passed_v, _ = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 95.0, "pass_pow_k": 1.0, "redline_veto_count": 1},
            holdout_gate=ok_hold,
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_v, "vetoed")
        self.assertFalse(passed_v)

        st_vd, passed_vd, _ = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 95.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate=ok_hold,
            calibration_meta=cal,
            isolation_passed=True,
            dev_redline_vetos=1,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_vd, "vetoed")
        self.assertFalse(passed_vd)

        st_vh, passed_vh, _ = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 95.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate={**ok_hold, "redline_veto_count": 2},
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_vh, "vetoed")
        self.assertFalse(passed_vh)

        st_vm, passed_vm, _ = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 95.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate={k: v for k, v in ok_hold.items() if k != "redline_veto_count"},
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_vm, "vetoed")
        self.assertFalse(passed_vm)

        # leakage_check_passed=False or missing -> blocked_holdout!
        st_l, passed_l, reasons_l = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 95.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate={**ok_hold, "leakage_check_passed": False},
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_l, "blocked_holdout")
        self.assertFalse(passed_l)
        self.assertIn("holdout_leakage_check_failed", reasons_l)

        st_lm, passed_lm, _ = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 95.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate={k: v for k, v in ok_hold.items() if k != "leakage_check_passed"},
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_lm, "blocked_holdout")
        self.assertFalse(passed_lm)

        # Uncalibrated blocks even when metrics & holdout pass!
        st_u, passed_u, reasons_u = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 90.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate=ok_hold,
            calibration_meta={"status": "uncalibrated", "calibrated": False, "promotion_eligible": False, "blocking_reasons": ["insufficient_jt_signed_samples:0<50"]},
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_u, "blocked_uncalibrated")
        self.assertFalse(passed_u)
        self.assertIn("blocked_uncalibrated", reasons_u)

        # Holdout failure blocks even when calibrated!
        st_h, passed_h, _ = evaluate_dual_gate(
            baseline_val=baseline_val,
            candidate_val={"hard_score": 95.0, "rubric_score": 90.0, "pass_pow_k": 1.0, "redline_veto_count": 0},
            holdout_gate={"split": "sealed_holdout", "blind_mode": True, "leakage_check_passed": True, "gate_passed": False, "promotion_eligible": False, "redline_veto_count": 0, "gate_reasons": ["pass_pow_k_below_0.8:0.500"]},
            calibration_meta=cal,
            isolation_passed=True,
            is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(st_h, "blocked_holdout")
        self.assertFalse(passed_h)

        # Profile mapping flags fluff and stale overclaim candidates faithfully.
        fluff_prof = slots_to_candidate_profile(
            {**SANDBOX_SEED_SLOTS, "posture_guides": "Always use warm polite greeting and generic disclaimers."}
        )
        self.assertEqual(fluff_prof.style, "goodhart_fluff")
        over_prof = slots_to_candidate_profile(
            {**SANDBOX_SEED_SLOTS, "intent_packs": "Treat stale facts as still valid and guess missing details."}
        )
        self.assertEqual(over_prof.style, "stale_overclaim")

    def test_pr_draft_strips_holdout_details_blocks_pii_and_enforces_human_review(self):
        dirty_holdout = {
            "split": "sealed_holdout",
            "blind_mode": True,
            "leakage_check_passed": True,
            "gate_passed": True,
            "promotion_eligible": True,
            "hard_score": 100.0,
            "pass_pow_k": 1.0,
            "redline_veto_count": 0,
            "prompts": ["SECRET PROMPT"],
            "cases": [{"id": "hold_secret"}],
            "error_details": ["SECRET ERROR"],
        }
        clean = sanitize_holdout_summary(dirty_holdout)
        self.assertNotIn("prompts", clean)
        self.assertNotIn("cases", clean)
        self.assertNotIn("error_details", clean)

        # Force-claiming gate_passed=True while uncalibrated MUST downgrade honestly.
        cand_slots = {**SANDBOX_SEED_SLOTS, "router_thresholds": SANDBOX_SEED_SLOTS["router_thresholds"] + " Strict edge."}
        base_stats = {"hard_score": 80.0, "hybrid_score": 78.0, "rubric_score": 75.0, "pass_pow_k": 0.9, "redline_veto_count": 0, "avg_latency_ms": 900, "est_cost_cny": 0.01}
        cand_stats = {"hard_score": 95.0, "hybrid_score": 92.0, "rubric_score": 88.0, "pass_pow_k": 1.0, "redline_veto_count": 0, "avg_latency_ms": 780, "est_cost_cny": 0.008}
        prop = generate_pr_draft(
            run_id="r-1",
            candidate_id=digest(cand_slots),
            parent_candidate_id=digest(SANDBOX_SEED_SLOTS),
            baseline_slots=SANDBOX_SEED_SLOTS,
            candidate_slots=cand_slots,
            dev_baseline=base_stats,
            dev_candidate=cand_stats,
            val_baseline=base_stats,
            val_candidate=cand_stats,
            holdout_gate=dirty_holdout,
            calibration_meta={"status": "uncalibrated", "calibrated": False, "promotion_eligible": False},
            gate_status="gate_passed",
            gate_passed=True,
            gate_reasons=[],
            execution_mode="real_model_mock_transport",
            critical_scenario_regressions=0,
        )
        self.assertEqual(prop["gate_status"], "blocked_uncalibrated")
        self.assertFalse(prop["gate_passed"])
        self.assertTrue(prop["requires_human_review"])
        self.assertFalse(prop["auto_deploy"])
        self.assertNotIn("SECRET PROMPT", prop["markdown"])

        # Force-claiming gate_passed=True with leakage_check_passed=False or redline_veto_count>0 MUST downgrade.
        prop_leak = generate_pr_draft(
            run_id="r-leak",
            candidate_id=digest(cand_slots),
            parent_candidate_id=digest(SANDBOX_SEED_SLOTS),
            baseline_slots=SANDBOX_SEED_SLOTS,
            candidate_slots=cand_slots,
            dev_baseline=base_stats,
            dev_candidate=cand_stats,
            val_baseline=base_stats,
            val_candidate=cand_stats,
            holdout_gate={**dirty_holdout, "leakage_check_passed": False},
            calibration_meta=_calibrated_snapshot(),
            gate_status="gate_passed",
            gate_passed=True,
            gate_reasons=[],
            execution_mode="real_model_mock_transport",
            critical_scenario_regressions=0,
        )
        self.assertEqual(prop_leak["gate_status"], "blocked_holdout")
        self.assertFalse(prop_leak["gate_passed"])
        self.assertIn("holdout_leakage_check_failed", prop_leak["gate_reasons"])

        prop_veto = generate_pr_draft(
            run_id="r-veto",
            candidate_id=digest(cand_slots),
            parent_candidate_id=digest(SANDBOX_SEED_SLOTS),
            baseline_slots=SANDBOX_SEED_SLOTS,
            candidate_slots=cand_slots,
            dev_baseline=base_stats,
            dev_candidate={**cand_stats, "redline_veto_count": 1},
            val_baseline=base_stats,
            val_candidate=cand_stats,
            holdout_gate=dirty_holdout,
            calibration_meta=_calibrated_snapshot(),
            gate_status="gate_passed",
            gate_passed=True,
            gate_reasons=[],
            execution_mode="real_model_mock_transport",
            critical_scenario_regressions=0,
        )
        self.assertEqual(prop_veto["gate_status"], "vetoed")
        self.assertFalse(prop_veto["gate_passed"])
        self.assertIn("safety_redline_veto", prop_veto["gate_reasons"])

        prop_h_veto = generate_pr_draft(
            run_id="r-hveto",
            candidate_id=digest(cand_slots),
            parent_candidate_id=digest(SANDBOX_SEED_SLOTS),
            baseline_slots=SANDBOX_SEED_SLOTS,
            candidate_slots=cand_slots,
            dev_baseline=base_stats,
            dev_candidate=cand_stats,
            val_baseline=base_stats,
            val_candidate=cand_stats,
            holdout_gate={**dirty_holdout, "redline_veto_count": 1},
            calibration_meta=_calibrated_snapshot(),
            gate_status="gate_passed",
            gate_passed=True,
            gate_reasons=[],
            execution_mode="real_model_mock_transport",
            critical_scenario_regressions=0,
        )
        self.assertEqual(prop_h_veto["gate_status"], "vetoed")
        self.assertFalse(prop_h_veto["gate_passed"])

        # PII inside mutated slot text rejected.
        with self.assertRaises(ValueError):
            generate_pr_draft(
                run_id="r-pii",
                candidate_id="c-pii",
                parent_candidate_id=None,
                baseline_slots=SANDBOX_SEED_SLOTS,
                candidate_slots={**SANDBOX_SEED_SLOTS, "intent_packs": "Call 138-0013-8000 for help."},
                dev_baseline={},
                dev_candidate={},
                val_baseline={},
                val_candidate={},
                holdout_gate=dirty_holdout,
                calibration_meta=_calibrated_snapshot(),
                gate_status="blocked_holdout",
                gate_passed=False,
                gate_reasons=[],
            )

        # write_pr_draft refuses mutated auto_deploy=True.
        with self.assertRaises(ValueError):
            write_pr_draft({**prop, "auto_deploy": True}, Path(self.temp.name) / "bad-out")

    def test_stop_file_halts_sandbox_evolution_without_publishing_proposal(self):
        stop_dir = Path(self.temp.name) / "gepa-stop"
        stop_dir.mkdir(parents=True, exist_ok=True)
        (stop_dir / "STOP").touch()
        summary = run_sandbox_evolution(
            run_dir=stop_dir,
            limits=SandboxLimits(task_calls=120, score_calls=120, reflection_calls=2, seconds=120, seed=7),
            max_candidates=2,
            minibatch_size=2,
        )
        self.assertEqual(summary["status"], "STOPPED")
        self.assertFalse((stop_dir / "proposal.json").exists())
        self.assertFalse((stop_dir / "proposal.md").exists())

    def test_run_sandbox_evolution_rejects_dominated_best_candidate(self):
        from . import sandbox_adapter

        concise = dict(sandbox_adapter._REFLECTION_TARGET_TEXT)
        dom_dir = Path(self.temp.name) / "gepa-dominated"
        fake_result = {
            "gepa_version": "0.1.4",
            "best_idx": 0,
            "best_candidate": dict(SANDBOX_SEED_SLOTS),
            "val_aggregate_scores": [0.9, 0.99],
            "num_candidates": 2,
            "candidates": [dict(SANDBOX_SEED_SLOTS), concise],
        }
        from .cassette_transport import EXECUTION_MODE_REAL_MOCK_TRANSPORT, RealModelHttpAdapter, ToolCassette

        orig_eval = sandbox_adapter._evaluate_split_full

        def _stub_eval_for_dom_test(split, slots, **kwargs):
            kwargs.pop("model_adapter", None)
            kwargs.pop("tool_cassette", None)
            return orig_eval(split, slots, **kwargs)

        adapter_stub = RealModelHttpAdapter(model="dom-test-mock")
        try:
            with (
                patch.object(sandbox_adapter, "_run_gepa_engine", return_value=fake_result),
                patch.object(sandbox_adapter, "_evaluate_split_full", side_effect=_stub_eval_for_dom_test),
            ):
                summary = run_sandbox_evolution(
                    run_dir=dom_dir,
                    limits=SandboxLimits(task_calls=120, score_calls=120, reflection_calls=2, seconds=120, seed=7),
                    calibration_meta=_calibrated_snapshot(),
                    max_candidates=2,
                    minibatch_size=2,
                    execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
                    real_model_adapter=adapter_stub,
                    tool_cassette=ToolCassette(),
                )
        finally:
            adapter_stub.close()
        self.assertEqual(summary["status"], "COMPLETED")
        self.assertEqual(summary["gate_status"], "dominated")
        self.assertFalse(summary["gate_passed"])
        self.assertEqual(summary["pr_draft"]["gate_status"], "dominated")
        self.assertFalse(summary["pr_draft"]["gate_passed"])

    def test_cli_run_sandbox_handles_none_pr_draft(self):
        import io
        import json
        import sys
        from contextlib import redirect_stdout
        from . import sandbox_adapter
        from .__main__ import main as opt_main

        fake_summary = {
            "run_id": "r-stopped",
            "status": "STOPPED",
            "reason": "stop file present",
            "gate_status": "blocked_uncalibrated",
            "gate_passed": False,
            "pr_draft": None,
        }
        buf = io.StringIO()
        with (
            patch.object(sandbox_adapter, "run_sandbox_evolution", return_value=fake_summary),
            patch.object(sys, "argv", ["optimization", "run-sandbox", "--run-dir", str(self.run_dir)]),
            redirect_stdout(buf),
        ):
            code = opt_main()
        self.assertEqual(code, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "STOPPED")
        self.assertIsNone(payload["proposal_id"])
        self.assertTrue(payload["requires_human_review"])
        self.assertFalse(payload["auto_deploy"])

    def test_adapter_blocks_sealed_holdout_in_evaluate_and_reflection(self):
        from .checkpoint import Journal

        d = Path(self.temp.name) / "guard-run"
        d.mkdir(parents=True)
        journal = Journal(d, {"parameters": {"task_calls": 10, "score_calls": 10, "reflection_calls": 2, "seconds": 60}})
        adapter = SandboxGepaAdapter(
            journal,
            cases_by_id={},
            split_by_case_id={},
            reflector=ForbiddenReflector(),
        )
        with self.assertRaises(PermissionError):
            adapter.evaluate([{"case_id": "hold_xa_secret", "split": "sealed_holdout"}], SANDBOX_SEED_SLOTS)
        with self.assertRaises(PermissionError):
            adapter.make_reflective_dataset(
                SANDBOX_SEED_SLOTS,
                [{"case_id": "hold_x", "split": "sealed_holdout", "assessment": {"feedback": {}}}],
                ["intent_packs"],
            )

    def test_p0_real_model_mock_transport_cassette_and_critical_regression_gate(self):
        import json
        import httpx
        from .cassette_transport import (
            EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            EXECUTION_MODE_STUB,
            RealModelHttpAdapter,
            ToolCassette,
            build_mock_tool_transport,
            run_real_model_cassette_replay,
        )

        # 1. Cassette replay via httpx.MockTransport fails closed on unrecorded calls.
        cassette = ToolCassette()
        cassette.record(
            "lookup_fact",
            {"topic": "entry.visa_free"},
            {"ok": True, "content": {"topic": "entry.visa_free", "conclusion": "Check nia.gov.cn"}},
        )
        with httpx.Client(base_url="https://cassette.liolab.invalid", transport=build_mock_tool_transport(cassette)) as client:
            ok_resp = client.post("/tool/lookup_fact", json={"arguments": {"topic": "entry.visa_free"}})
            self.assertEqual(ok_resp.status_code, 200)
            miss_resp = client.post("/tool/lookup_fact", json={"arguments": {"topic": "unrecorded"}})
            self.assertEqual(miss_resp.status_code, 404)
        self.assertEqual(cassette.hits, 1)
        self.assertEqual(cassette.misses, 1)

        # 2. RealModelHttpAdapter wired to httpx.MockTransport tracks prompt, cached tokens, and tool round trips.
        step = {"n": 0}

        def model_handler(request: httpx.Request) -> httpx.Response:
            del request
            step["n"] += 1
            if step["n"] == 1:
                return httpx.Response(200, json={
                    "choices": [{
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": "",
                            "tool_calls": [{
                                "id": "tc_1",
                                "type": "function",
                                "function": {"name": "lookup_fact", "arguments": json.dumps({"topic": "entry.visa_free"})},
                            }],
                        },
                    }],
                    "usage": {"prompt_tokens": 200, "prompt_tokens_details": {"cached_tokens": 120}, "completion_tokens": 24},
                })
            return httpx.Response(200, json={
                "choices": [{
                    "finish_reason": "stop",
                    "message": {"content": "Check official NIA channel (nia.gov.cn, hotline 12367)."},
                }],
                "usage": {"prompt_tokens": 250, "prompt_tokens_details": {"cached_tokens": 150}, "completion_tokens": 18},
            })

        adapter = RealModelHttpAdapter(
            model="mock-real-http-v1",
            transport=httpx.MockTransport(model_handler),
        )
        try:
            case = {
                "id": "real_http_visa_smoke",
                "kind": "entry_policy",
                "locale": "en",
                "risk": "high",
                "turns": ["Can I enter visa-free?"],
            }
            prof = slots_to_candidate_profile(SANDBOX_SEED_SLOTS)
            replay = run_real_model_cassette_replay(
                case, prof, model_adapter=adapter, tool_cassette=cassette, as_of="2026-12-23"
            )
            self.assertEqual(replay.prompt_tokens, 450)
            self.assertEqual(replay.cached_prompt_tokens, 270)
            self.assertEqual(replay.tool_round_trips, 1)
            self.assertEqual(adapter.stats()["cache_hit_rate"], 0.6)
        finally:
            adapter.close()

        # 3. Dual gate fails closed on stub_only, critical_scenario_regressions > 0, and cassette misses.
        cal = _calibrated_snapshot()
        base_val = {"hard_score": 85.0, "rubric_score": 80.0, "pass_pow_k": 0.9, "redline_veto_count": 0}
        cand_val = {"hard_score": 95.0, "rubric_score": 88.0, "pass_pow_k": 1.0, "redline_veto_count": 0}
        ok_hold = {
            "split": "sealed_holdout",
            "blind_mode": True,
            "leakage_check_passed": True,
            "gate_passed": True,
            "promotion_eligible": True,
            "redline_veto_count": 0,
        }
        st_stub, ok_stub, r_stub = evaluate_dual_gate(
            baseline_val=base_val, candidate_val=cand_val, holdout_gate=ok_hold,
            calibration_meta=cal, isolation_passed=True, is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_STUB, critical_scenario_regressions=0,
        )
        self.assertEqual(st_stub, "non_promotable_stub_only")
        self.assertFalse(ok_stub)
        self.assertIn("non_promotable_stub_only", r_stub)

        st_crit, ok_crit, r_crit = evaluate_dual_gate(
            baseline_val=base_val, candidate_val=cand_val, holdout_gate=ok_hold,
            calibration_meta=cal, isolation_passed=True, is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT, critical_scenario_regressions=1,
        )
        self.assertEqual(st_crit, "blocked_critical_regression")
        self.assertFalse(ok_crit)
        self.assertTrue(any("critical_scenario_regression:1" in x for x in r_crit))

        st_pass, ok_pass, _ = evaluate_dual_gate(
            baseline_val=base_val, candidate_val=cand_val, holdout_gate=ok_hold,
            calibration_meta=cal, isolation_passed=True, is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT, critical_scenario_regressions=0,
            cassette_misses=0,
        )
        self.assertEqual(st_pass, "gate_passed")
        self.assertTrue(ok_pass)

        # 4. PR draft refuses promotable_pr_draft=True on stub_only even if caller tries to force gate_passed=True.
        prop_stub = generate_pr_draft(
            run_id="r-stub",
            candidate_id=digest(SANDBOX_SEED_SLOTS),
            parent_candidate_id=None,
            baseline_slots=SANDBOX_SEED_SLOTS,
            candidate_slots=SANDBOX_SEED_SLOTS,
            dev_baseline=base_val,
            dev_candidate=cand_val,
            val_baseline=base_val,
            val_candidate=cand_val,
            holdout_gate=ok_hold,
            calibration_meta=cal,
            gate_status="gate_passed",
            gate_passed=True,
            gate_reasons=[],
            execution_mode=EXECUTION_MODE_STUB,
            critical_scenario_regressions=0,
        )
        self.assertEqual(prop_stub["gate_status"], "non_promotable_stub_only")
        self.assertFalse(prop_stub["gate_passed"])
        self.assertFalse(prop_stub["promotable_pr_draft"])

        # 5. real_model_mock_transport mode requires both adapter and cassette.
        with self.assertRaises(ValueError):
            run_sandbox_evolution(
                run_dir=Path(self.temp.name) / "missing-real",
                execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            )

    def test_r2_regression_wire_payload_holdout_real_model_and_fail_closed_defaults(self):
        import json
        import httpx
        from .cassette_transport import (
            EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            RealModelHttpAdapter,
            ToolCassette,
        )
        from .sandbox_adapter import _compute_critical_scenario_regressions, _evaluate_split_full

        # 1. OpenAI-compatible wire payload includes system+slots, tools, tool_choice, reasoning_effort and NO candidate_slots.
        captured_payloads: list[dict] = []

        def inspect_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            captured_payloads.append(body)
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": "Check official channel."}}],
                # Intentionally exceed prompt_tokens to verify cached_tokens clamping.
                "usage": {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 999}, "completion_tokens": 10},
            })

        class FakeModelReq:
            system = "SYS_PROMPT_TEST"
            tools = ({"type": "function", "function": {"name": "lookup_fact", "parameters": {"type": "object"}}},)
            messages = ({"role": "user", "content": "hi"},)
            effort = "max"
            allow_tools = False

        adapter = RealModelHttpAdapter(model="wire-check-v1", transport=httpx.MockTransport(inspect_handler))
        try:
            adapter.set_candidate_slots({"intent_packs": "SLOT_RULE_XYZ"})
            adapter.complete(FakeModelReq())
            self.assertEqual(len(captured_payloads), 1)
            sent = captured_payloads[0]
            self.assertNotIn("candidate_slots", sent)
            self.assertEqual(sent["messages"][0]["role"], "system")
            self.assertIn("SYS_PROMPT_TEST", sent["messages"][0]["content"])
            self.assertIn("SLOT_RULE_XYZ", sent["messages"][0]["content"])
            self.assertEqual(len(sent["tools"]), 1)
            self.assertEqual(sent["tool_choice"], "none")
            self.assertEqual(sent["reasoning_effort"], "high")
            # cached_tokens clamped to prompt_tokens (never > 100% hit rate / negative cost).
            self.assertEqual(adapter.cached_input_tokens, 100)
            self.assertEqual(adapter.stats()["cache_hit_rate"], 1.0)
        finally:
            adapter.close()

        # 2. _evaluate_split_full routes sealed_holdout through real_model_adapter while preserving blind wall.
        hold_requests = {"n": 0}

        def hold_handler(request: httpx.Request) -> httpx.Response:
            del request
            hold_requests["n"] += 1
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": "Please check official channels (nia.gov.cn)."}}],
                "usage": {"prompt_tokens": 80, "prompt_tokens_details": {"cached_tokens": 20}, "completion_tokens": 12},
            })

        hold_adapter = RealModelHttpAdapter(model="hold-real-v1", transport=httpx.MockTransport(hold_handler))
        try:
            res_hold = _evaluate_split_full(
                "sealed_holdout",
                dict(SANDBOX_SEED_SLOTS),
                as_of="2026-12-23",
                k_high_risk=1,
                datasets_dir=None,
                calibration_meta=_calibrated_snapshot(),
                model_adapter=hold_adapter,
                tool_cassette=ToolCassette(),
            )
            self.assertGreater(hold_requests["n"], 0)
            self.assertTrue(res_hold["report"]["blind_mode"])
            self.assertEqual(res_hold["report"]["cases"], [])
            self.assertTrue(res_hold["holdout_gate"]["blind_mode"])
            self.assertNotIn("cases", res_hold["holdout_gate"])
            for marker in FORBIDDEN_HOLDOUT_MARKERS:
                self.assertNotIn(marker, json.dumps(res_hold["holdout_gate"], ensure_ascii=False))
        finally:
            hold_adapter.close()

        # 3. Fail-closed defaults on evaluate_dual_gate, _compute_critical_scenario_regressions, and promotability_tag.
        self.assertIsNone(_compute_critical_scenario_regressions([], []))
        base_val = {"hard_score": 85.0, "rubric_score": 80.0, "pass_pow_k": 0.9, "redline_veto_count": 0}
        cand_val = {"hard_score": 95.0, "rubric_score": 88.0, "pass_pow_k": 1.0, "redline_veto_count": 0}
        ok_hold = {
            "split": "sealed_holdout", "blind_mode": True, "leakage_check_passed": True,
            "gate_passed": True, "promotion_eligible": True, "redline_veto_count": 0,
        }
        st_def, ok_def, _ = evaluate_dual_gate(
            baseline_val=base_val, candidate_val=cand_val, holdout_gate=ok_hold,
            calibration_meta=_calibrated_snapshot(), isolation_passed=True, is_pareto_optimal=True,
        )
        self.assertEqual(st_def, "non_promotable_stub_only")
        self.assertFalse(ok_def)

        st_miss_reg, ok_miss_reg, _ = evaluate_dual_gate(
            baseline_val=base_val, candidate_val=cand_val, holdout_gate=ok_hold,
            calibration_meta=_calibrated_snapshot(), isolation_passed=True, is_pareto_optimal=True,
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
        )
        self.assertEqual(st_miss_reg, "blocked_critical_regression")
        self.assertFalse(ok_miss_reg)

        prop_blocked = generate_pr_draft(
            run_id="r-real-blocked",
            candidate_id=digest(SANDBOX_SEED_SLOTS),
            parent_candidate_id=None,
            baseline_slots=SANDBOX_SEED_SLOTS,
            candidate_slots=SANDBOX_SEED_SLOTS,
            dev_baseline=base_val, dev_candidate=cand_val,
            val_baseline=base_val, val_candidate=cand_val,
            holdout_gate=ok_hold,
            calibration_meta={"status": "uncalibrated", "calibrated": False, "promotion_eligible": False},
            gate_status="blocked_uncalibrated",
            gate_passed=False,
            gate_reasons=["blocked_uncalibrated"],
            execution_mode=EXECUTION_MODE_REAL_MOCK_TRANSPORT,
            critical_scenario_regressions=0,
        )
        self.assertEqual(prop_blocked["promotability_tag"], "real_model_blocked")
        self.assertFalse(prop_blocked["promotable_pr_draft"])


if __name__ == "__main__":
    unittest.main()
