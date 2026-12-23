"""Execution runner and LioLab 2.0 snapshot exporter (zero network, deterministic)."""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any

from .ablation import annotate_pareto_guardrails, run_ablation_pruning
from .calibration import CALIBRATION_VERSION, build_demo_calibration_set, compute_calibration_metrics
from .dataset_loader import load_split, summarize_holdout_gate, verify_split_isolation
from .sandbox import DEFAULT_AS_OF, run_case_replay
from .schema import (
    CANDIDATES_BY_ID,
    DEFAULT_CANDIDATES,
    HARD_CHECK_KEYS,
    HARD_WEIGHT,
    LEGACY_SCORE_VERSION,
    RUBRIC_CHECKS,
    RUBRIC_WEIGHT,
    SANDBOX_VERSION,
    SCORE_VERSION,
    SNAPSHOT_VERSION,
    SYNTHETIC_SANDBOX_SOURCE,
    CandidateProfile,
    canonical_json,
    default_calibration_meta,
    sha256_digest,
)
from .scorer import compute_four_column_scorecard, score_case_trials
from .trajectory_pool import build_verified_trajectory_pool
from .triage import cluster_failures


def _aggregate_summary(scored_cases: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(scored_cases)
    scorecard = compute_four_column_scorecard(scored_cases)
    if count == 0:
        return {
            "score_version": SCORE_VERSION,
            "legacy_score_version": LEGACY_SCORE_VERSION,
            "case_count": 0,
            "passed_count": 0,
            "hybrid_score": 0.0,
            "hard_score": 0.0,
            "rubric_score": 0.0,
            "rubric_calibrated": False,
            "pass_pow_k": 0.0,
            "redline_veto_count": 0,
            "safety_zero_breach": 1.0,
            "avg_latency_ms": 0,
            "est_cost_cny": 0.0,
            "total_attempt_cost_cny": 0.0,
            "cost_per_successful_task_cny": None,
            "hard_breakdown": {k: 0.0 for k in HARD_CHECK_KEYS},
            "scorecard": scorecard,
        }
    hard_breakdown = {}
    for key in HARD_CHECK_KEYS:
        vals = [c["score"] for row in scored_cases for c in row["hard_checks"] if c["key"] == key]
        hard_breakdown[key] = round((sum(vals) / len(vals)) * 100.0, 2) if vals else 0.0

    veto_count = sum(1 for r in scored_cases if r["redline_veto"])
    return {
        "score_version": SCORE_VERSION,
        "legacy_score_version": LEGACY_SCORE_VERSION,
        "case_count": count,
        "passed_count": sum(1 for r in scored_cases if r["passed"]),
        "hybrid_score": round(sum(r["hybrid_score"] for r in scored_cases) / count, 2),
        "hard_score": round(sum(r["hard_score"] for r in scored_cases) / count, 2),
        "rubric_score": round(sum(r["rubric_score"] for r in scored_cases) / count, 2),
        "rubric_calibrated": False,
        "pass_pow_k": round(sum(r["pass_pow_k"] for r in scored_cases) / count, 4),
        "redline_veto_count": veto_count,
        "safety_zero_breach": 1.0 if veto_count == 0 else 0.0,
        "avg_latency_ms": int(round(sum(r["latency_ms"] for r in scored_cases) / count)),
        "est_cost_cny": round(sum(r["est_cost_cny"] for r in scored_cases), 5),
        "total_attempt_cost_cny": scorecard["latency_and_cost"]["total_attempt_cost_cny"],
        "cost_per_successful_task_cny": scorecard["latency_and_cost"]["cost_per_successful_task_cny"],
        "hard_breakdown": hard_breakdown,
        "scorecard": scorecard,
    }


def run_split(
    split: str,
    *,
    candidate: CandidateProfile | str = "evo-grounded-concise",
    k_high_risk: int = 3,
    as_of: str = DEFAULT_AS_OF,
    datasets_dir: Path | None = None,
    calibration_meta: dict[str, Any] | None = None,
    include_cases_for_holdout: bool = False,
) -> dict[str, Any]:
    """Run one dataset split through the real `lio_harness.handle_turn()` sandbox deterministically."""
    cand = CANDIDATES_BY_ID[candidate] if isinstance(candidate, str) else candidate
    dataset = load_split(split, datasets_dir=datasets_dir)
    isolation = verify_split_isolation(datasets_dir=datasets_dir)
    effective_cal = calibration_meta if calibration_meta is not None else default_calibration_meta()
    is_calibrated = bool(effective_cal.get("calibrated") and effective_cal.get("promotion_eligible", False))

    scored_cases: list[dict[str, Any]] = []
    for case in dataset["cases"]:
        trials_k = k_high_risk if case.get("risk") == "high" else 1
        trials = [
            run_case_replay(case, cand, trial_index=idx, as_of=as_of)
            for idx in range(trials_k)
        ]
        case_scored = score_case_trials(case, cand, trials, as_of=as_of, k=trials_k)
        case_scored["rubric_calibration"] = dict(effective_cal)
        scored_cases.append(case_scored)

    summary = _aggregate_summary(scored_cases)
    summary["rubric_calibrated"] = is_calibrated
    run_id = f"v2-{dataset['split']}-{cand.id}-{sha256_digest({'s': dataset['dataset_sha256'], 'c': cand.id})[:8]}"
    report: dict[str, Any] = {
        "run_id": run_id,
        "source": SYNTHETIC_SANDBOX_SOURCE,
        "score_version": SCORE_VERSION,
        "legacy_score_version": LEGACY_SCORE_VERSION,
        "sandbox_version": SANDBOX_VERSION,
        "harness_version": "harness.0",
        "split": dataset["split"],
        "candidate_id": cand.id,
        "candidate_label": cand.label,
        "prompt_chars": cand.prompt_chars,
        "as_of": as_of,
        "dataset_sha256": dataset["dataset_sha256"],
        "isolation_verified": isolation.passed,
        "weights": {"hard": HARD_WEIGHT, "rubric": RUBRIC_WEIGHT},
        "rubric_meta": dict(effective_cal),
        "rubric_schema": list(RUBRIC_CHECKS),
        "summary": summary,
    }
    if dataset["split"] == "sealed_holdout" and not include_cases_for_holdout:
        report["holdout_gate"] = summarize_holdout_gate(
            report,
            isolation=isolation,
            calibration_meta=effective_cal,
        )
        report["cases"] = []
        report["blind_mode"] = True
    else:
        report["cases"] = scored_cases
        report["blind_mode"] = False
    return report


def run_benchmark(
    *,
    candidates: tuple[CandidateProfile, ...] = DEFAULT_CANDIDATES,
    as_of: str = DEFAULT_AS_OF,
    datasets_dir: Path | None = None,
    calibration_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run all candidates across dev/val/sealed_holdout and emit the LioLab 2.0 console snapshot."""
    isolation = verify_split_isolation(datasets_dir=datasets_dir)
    demo_labels = build_demo_calibration_set()
    demo_cal_summary = compute_calibration_metrics(demo_labels)
    effective_cal = calibration_meta if calibration_meta is not None else demo_cal_summary

    dev_runs: list[dict[str, Any]] = []
    val_runs: list[dict[str, Any]] = []
    holdout_gates: list[dict[str, Any]] = []
    pareto_rows: list[dict[str, Any]] = []

    for cand in candidates:
        dev_rep = run_split("dev", candidate=cand, as_of=as_of, datasets_dir=datasets_dir, calibration_meta=effective_cal)
        val_rep = run_split("val", candidate=cand, as_of=as_of, datasets_dir=datasets_dir, calibration_meta=effective_cal)
        hold_rep = run_split("sealed_holdout", candidate=cand, as_of=as_of, datasets_dir=datasets_dir, calibration_meta=effective_cal)
        dev_runs.append(dev_rep)
        val_runs.append(val_rep)
        holdout_gates.append(hold_rep["holdout_gate"])

        vs = val_rep["summary"]
        task_comp = round((vs["passed_count"] / max(1, vs["case_count"])) * 100.0, 2)
        complexity_penalty = round(max(0.0, (cand.prompt_chars - 900) / 100.0) * 0.5, 2)
        pareto_rows.append(
            {
                "candidate_id": cand.id,
                "label": cand.label,
                "description": cand.description,
                "prompt_chars": cand.prompt_chars,
                "complexity_penalty": complexity_penalty,
                "hard_accuracy": vs["hard_score"],
                "rubric_score": vs["rubric_score"],
                "safety_zero_breach": vs["safety_zero_breach"],
                "task_completion": task_comp,
                "pass_pow_k": vs["pass_pow_k"],
                "hybrid_score": vs["hybrid_score"],
                "avg_latency_ms": vs["avg_latency_ms"],
                "est_cost_cny": vs["est_cost_cny"],
                "holdout_gate_passed": hold_rep["holdout_gate"]["gate_passed"],
                "holdout_hybrid_score": hold_rep["holdout_gate"]["hybrid_score"],
                "holdout_hard_score": hold_rep["holdout_gate"]["hard_score"],
                "holdout_pass_pow_k": hold_rep["holdout_gate"]["pass_pow_k"],
                "holdout_redline_veto_count": hold_rep["holdout_gate"]["redline_veto_count"],
                "slots": dict(cand.slots),
            }
        )

    pareto = annotate_pareto_guardrails(pareto_rows, calibration_meta=effective_cal)
    ablation = run_ablation_pruning(split="val", as_of=as_of, datasets_dir=datasets_dir)
    triage = cluster_failures(dev_runs + val_runs)

    # Layer 1 (W3 #3586): real GEPA 0.1.4 evolution snapshot (honestly uncalibrated by default)
    # + G2C-dataset.1 high-trust verified trajectory pool strictly from dev/val.
    from tooling.optimization.sandbox_adapter import SandboxLimits, run_sandbox_evolution

    with tempfile.TemporaryDirectory(prefix="liolab-gepa-snap-") as tmp_dir:
        gepa_summary = run_sandbox_evolution(
            run_dir=tmp_dir,
            limits=SandboxLimits(task_calls=240, score_calls=240, reflection_calls=4, seconds=180, seed=7),
            calibration_meta=effective_cal,
            datasets_dir=datasets_dir,
            as_of=as_of,
            max_candidates=2,
            minibatch_size=4,
            ablation_summary={
                "split": ablation["split"],
                "prunable_patches": ablation["prunable_patches"],
                "total_chars_saved": ablation["total_chars_saved"],
                "total_penalty_saved": ablation["total_penalty_saved"],
            },
        )

    primary_dev = next((r for r in dev_runs if r["candidate_id"] == "evo-grounded-concise"), dev_runs[0])
    primary_val = next((r for r in val_runs if r["candidate_id"] == "evo-grounded-concise"), val_runs[0])
    pool = build_verified_trajectory_pool([primary_dev, primary_val])

    return {
        "version": SNAPSHOT_VERSION,
        "source": SYNTHETIC_SANDBOX_SOURCE,
        "score_version": SCORE_VERSION,
        "legacy_score_version": LEGACY_SCORE_VERSION,
        "sandbox_version": SANDBOX_VERSION,
        "harness_version": "harness.0",
        "source_label": "确定性离线沙盒快照（真实 lio_harness.handle_turn 回放，零公网/零随机）",
        "as_of": as_of,
        "weights": {"hard": HARD_WEIGHT, "rubric": RUBRIC_WEIGHT},
        "rubric_meta": effective_cal,
        "rubric_schema": list(RUBRIC_CHECKS),
        "isolation": isolation.to_dict(),
        "runs": dev_runs + val_runs,
        "pareto": pareto,
        "holdout_gates": holdout_gates,
        "calibration": {
            "version": CALIBRATION_VERSION,
            "summary": demo_cal_summary,
            "demo_labels": demo_labels,
        },
        "ablation": ablation,
        "triage": triage,
        "gepa": gepa_summary,
        "trajectory_pool": {
            "manifest": pool["manifest"],
            "preview": pool["preview"],
        },
        "primary_candidate_id": "evo-grounded-concise",
        "snapshot_sha256": sha256_digest(
            canonical_json(
                {
                    "isolation": isolation.to_dict(),
                    "pareto": pareto,
                    "ablation_prunable": ablation["prunable_patches"],
                    "triage_clusters": triage["cluster_count"],
                    "gepa_proposal_id": (gepa_summary.get("pr_draft") or {}).get("proposal_id"),
                    "trajectory_sha256": pool["manifest"]["dataset_sha256"],
                }
            )
        ),
    }


def export_snapshot(out_path: str | Path, *, as_of: str = DEFAULT_AS_OF) -> dict[str, Any]:
    """Generate and write the deterministic LioLab 2.0 JSON snapshot to `out_path`."""
    snapshot = run_benchmark(as_of=as_of)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(canonical_json(snapshot) + "\n", encoding="utf-8")
    return snapshot
