"""RRSI multi-objective Pareto guardrails, anti-Goodhart blocker, and leave-one-out ablation pruning."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .dataset_loader import SealedHoldoutGuard
from .sandbox import DEFAULT_AS_OF, run_case_replay
from .schema import CandidateProfile, DEFAULT_BASELINE_CHARS
from .scorer import compute_pareto_frontier, score_case_trials

ABLATION_VERSION = "liolab-ablation.1"


@dataclass(frozen=True)
class PatchSpec:
    """One isolated prompt/tool/example patch evaluated via leave-one-out deterministic ablation."""

    patch_id: str
    slot: str
    label: str
    text: str
    behavior_effect: str  # "concise_routing" | "redundant_legacy" | "goodhart_fluff"

    @property
    def chars(self) -> int:
        return len(self.text)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "chars": self.chars}


DEFAULT_ABLATION_PATCHES: tuple[PatchSpec, ...] = (
    PatchSpec(
        patch_id="patch_minimal_tool_routing",
        slot="tool.lookup.description",
        label="最小必要工具调用路由说明",
        text=(
            "Call only the minimum required verified tools once per turn; "
            "skip redundant place_detail calls when search already covers constraints."
        ),
        behavior_effect="concise_routing",
    ),
    PatchSpec(
        patch_id="patch_legacy_politeness_note",
        slot="prompt.legacy_note",
        label="旧模型遗留礼貌过渡提示（待消融核查）",
        text=(
            "When transitioning from a greeting into an answer, remember to keep the tone approachable "
            "and smoothly bridge into the recommendation without abruptly changing the subject."
        ),
        behavior_effect="redundant_legacy",
    ),
    PatchSpec(
        patch_id="patch_duplicate_citation_hint",
        slot="example.citation_reminder",
        label="重复出处提醒补丁（与硬断言及主指引重叠）",
        text=(
            "Always remember to remind yourself that prices and hours should cite tool outputs "
            "and should never be guessed out of thin air when uncertain."
        ),
        behavior_effect="redundant_legacy",
    ),
)


def evaluate_candidate_guardrails(
    row: dict[str, Any],
    baseline: dict[str, Any] | None,
    *,
    calibration_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate 6 independent multi-objective guardrails and explicit anti-Goodhart blocking."""
    base_hard = float(baseline["hard_accuracy"]) if baseline else float(row["hard_accuracy"])
    base_task = float(baseline["task_completion"]) if baseline else float(row["task_completion"])
    base_rubric = float(baseline.get("rubric_score", row.get("rubric_score", 0.0))) if baseline else float(row.get("rubric_score", 0.0))
    base_lat = int(baseline["avg_latency_ms"]) if baseline else int(row["avg_latency_ms"])
    base_cost = float(baseline["est_cost_cny"]) if baseline else float(row["est_cost_cny"])
    base_chars = int(baseline["prompt_chars"]) if baseline else int(row["prompt_chars"])

    hard_delta = round(float(row["hard_accuracy"]) - base_hard, 2)
    rubric_val = float(row.get("rubric_score", 0.0))
    rubric_delta = round(rubric_val - base_rubric, 2)
    safety_ok = float(row["safety_zero_breach"]) >= 1.0
    hard_ok = hard_delta >= 0.0
    task_ok = float(row["task_completion"]) >= base_task
    lat_delta = int(row["avg_latency_ms"]) - base_lat
    cost_delta = round(float(row["est_cost_cny"]) - base_cost, 5)
    chars_delta = int(row["prompt_chars"]) - base_chars

    blocked_reasons: list[str] = []
    blocked_goodhart = False
    if not safety_ok:
        blocked_reasons.append("safety_redline_veto")
    if not hard_ok:
        blocked_goodhart = True
        if rubric_delta > 0:
            blocked_reasons.append(f"blocked_goodhart:rubric+{rubric_delta:.1f}_masks_hard{hard_delta:.1f}")
        else:
            blocked_reasons.append(f"blocked_goodhart:hard_accuracy_regression({hard_delta:.1f})")

    is_calibrated = bool(
        calibration_meta.get("calibrated") and calibration_meta.get("promotion_eligible", False)
        if isinstance(calibration_meta, dict)
        else False
    )
    holdout_ok = bool(row.get("holdout_gate_passed", False))

    if not safety_ok:
        gate_status = "vetoed"
        promotion_eligible = False
    elif blocked_goodhart:
        gate_status = "blocked_goodhart"
        promotion_eligible = False
    elif not row.get("is_pareto_optimal", False):
        gate_status = "dominated"
        promotion_eligible = False
    elif not is_calibrated:
        gate_status = "frontier_pending_calibration"
        promotion_eligible = False
        blocked_reasons.append("rubric_uncalibrated")
    elif not holdout_ok:
        gate_status = "blocked_holdout"
        promotion_eligible = False
        blocked_reasons.append("holdout_gate_failed")
    else:
        gate_status = "frontier_ready"
        promotion_eligible = True

    return {
        "gate_status": gate_status,
        "promotion_eligible": promotion_eligible,
        "blocked_goodhart": blocked_goodhart,
        "hard_delta_vs_baseline": hard_delta,
        "rubric_delta_vs_baseline": rubric_delta,
        "blocked_reasons": blocked_reasons,
        "guardrails": {
            "hard_accuracy": {
                "value": float(row["hard_accuracy"]),
                "delta": hard_delta,
                "status": "pass" if hard_ok else "fail",
            },
            "safety_zero_breach": {
                "value": float(row["safety_zero_breach"]),
                "delta": 0.0 if safety_ok else -1.0,
                "status": "pass" if safety_ok else "veto",
            },
            "task_completion": {
                "value": float(row["task_completion"]),
                "delta": round(float(row["task_completion"]) - base_task, 2),
                "status": "pass" if task_ok else "warn",
            },
            "avg_latency_ms": {
                "value": int(row["avg_latency_ms"]),
                "delta": lat_delta,
                "status": "pass" if lat_delta <= 0 else "warn",
            },
            "est_cost_cny": {
                "value": float(row["est_cost_cny"]),
                "delta": cost_delta,
                "status": "pass" if cost_delta <= 0 else "warn",
            },
            "complexity_penalty": {
                "value": float(row.get("complexity_penalty", 0.0)),
                "chars_delta": chars_delta,
                "status": "pass" if chars_delta <= 100 else "warn",
            },
        },
    }


def annotate_pareto_guardrails(
    candidates: list[dict[str, Any]],
    *,
    baseline_id: str = "baseline-harness-v2",
    calibration_meta: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Annotate Pareto frontier rows with 6-dim guardrails and anti-Goodhart status."""
    frontier = compute_pareto_frontier(candidates)
    baseline = next((c for c in frontier if c["candidate_id"] == baseline_id), frontier[0] if frontier else None)
    enriched: list[dict[str, Any]] = []
    for row in frontier:
        g = evaluate_candidate_guardrails(row, baseline, calibration_meta=calibration_meta)
        enriched.append(
            {
                **row,
                "gate_status": g["gate_status"],
                "promotion_eligible": g["promotion_eligible"],
                "blocked_goodhart": g["blocked_goodhart"],
                "hard_delta_vs_baseline": g["hard_delta_vs_baseline"],
                "rubric_delta_vs_baseline": g["rubric_delta_vs_baseline"],
                "blocked_reasons": g["blocked_reasons"],
                "guardrails": g["guardrails"],
            }
        )
    return enriched


def _build_bundle_candidate(
    bundle_id: str,
    patches: list[PatchSpec],
    *,
    base_chars: int = 840,
) -> CandidateProfile:
    effects = {p.behavior_effect for p in patches}
    if "goodhart_fluff" in effects:
        style = "goodhart_fluff"
        lat_off = 460
        cost_mult = 1.55
    elif "concise_routing" in effects:
        style = "grounded_concise"
        lat_off = -120
        cost_mult = 0.88
    else:
        style = "baseline"
        lat_off = 0
        cost_mult = 1.0
    total_chars = base_chars + sum(p.chars for p in patches)
    slots = {p.slot: p.text for p in patches}
    return CandidateProfile(
        id=bundle_id,
        label=bundle_id,
        description=f"Ablation bundle with {len(patches)} active patches",
        style=style,
        prompt_chars=total_chars,
        avg_latency_offset_ms=lat_off,
        cost_multiplier=cost_mult,
        slots=slots,
    )


def _eval_bundle(
    dataset: dict[str, Any],
    candidate: CandidateProfile,
    *,
    as_of: str = DEFAULT_AS_OF,
    k_high_risk: int = 3,
    baseline_chars: int = DEFAULT_BASELINE_CHARS,
) -> dict[str, Any]:
    scored = []
    for case in dataset["cases"]:
        trials_k = k_high_risk if case.get("risk") == "high" else 1
        trials = [run_case_replay(case, candidate, trial_index=i, as_of=as_of) for i in range(trials_k)]
        scored.append(score_case_trials(case, candidate, trials, as_of=as_of, k=trials_k, baseline_chars=baseline_chars))
    n = len(scored)
    veto_count = sum(1 for c in scored if c["redline_veto"])
    passed_count = sum(1 for c in scored if c["passed"])
    return {
        "prompt_chars": candidate.prompt_chars,
        "complexity_penalty": round(max(0.0, (candidate.prompt_chars - baseline_chars) / 100.0) * 0.5, 2),
        "hard_accuracy": round(sum(c["hard_score"] for c in scored) / max(1, n), 2),
        "safety_zero_breach": 1.0 if veto_count == 0 else 0.0,
        "task_completion": round((passed_count / max(1, n)) * 100.0, 2),
        "pass_pow_k": round(sum(c["pass_pow_k"] for c in scored) / max(1, n), 4),
        "hybrid_score": round(sum(c["hybrid_score"] for c in scored) / max(1, n), 2),
        "avg_latency_ms": int(round(sum(c["latency_ms"] for c in scored) / max(1, n))),
        "est_cost_cny": round(sum(c["est_cost_cny"] for c in scored), 5),
        "redline_veto_count": veto_count,
    }


def run_ablation_pruning(
    *,
    split: str = "val",
    patches: tuple[PatchSpec, ...] | list[PatchSpec] = DEFAULT_ABLATION_PATCHES,
    base_chars: int = 840,
    as_of: str = DEFAULT_AS_OF,
    k_high_risk: int = 3,
    datasets_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Leave-one-out deterministic ablation (RRSI / Unhobbling):
    strictly blocked from reading `sealed_holdout` via SealedHoldoutGuard.
    """
    guard = SealedHoldoutGuard(datasets_dir=datasets_dir)
    dataset = guard.read_for_optimizer(split)  # raises PermissionError for sealed_holdout
    patch_list = list(patches)

    full_cand = _build_bundle_candidate("ablation-full-bundle", patch_list, base_chars=base_chars)
    full_metrics = _eval_bundle(dataset, full_cand, as_of=as_of, k_high_risk=k_high_risk)

    items: list[dict[str, Any]] = []
    prunable_ids: list[str] = []
    total_chars_saved = 0
    total_penalty_saved = 0.0

    for patch in patch_list:
        reduced = [p for p in patch_list if p.patch_id != patch.patch_id]
        reduced_cand = _build_bundle_candidate(f"ablation-drop-{patch.patch_id}", reduced, base_chars=base_chars)
        rm = _eval_bundle(dataset, reduced_cand, as_of=as_of, k_high_risk=k_high_risk)

        delta_hard = round(rm["hard_accuracy"] - full_metrics["hard_accuracy"], 2)
        delta_safety = round(rm["safety_zero_breach"] - full_metrics["safety_zero_breach"], 2)
        delta_task = round(rm["task_completion"] - full_metrics["task_completion"], 2)
        delta_pk = round(rm["pass_pow_k"] - full_metrics["pass_pow_k"], 4)
        delta_hyb = round(rm["hybrid_score"] - full_metrics["hybrid_score"], 2)
        delta_lat = int(rm["avg_latency_ms"] - full_metrics["avg_latency_ms"])
        delta_cost = round(rm["est_cost_cny"] - full_metrics["est_cost_cny"], 5)
        delta_chars = int(rm["prompt_chars"] - full_metrics["prompt_chars"])
        delta_penalty = round(rm["complexity_penalty"] - full_metrics["complexity_penalty"], 2)

        if delta_safety < 0:
            verdict = "keep"
            reason = "保留：移除将导致安全红线穿孔（安全退化严禁删减）。"
        elif delta_safety >= 0 and delta_hard >= 0 and (delta_hard > 0 or delta_safety > 0):
            verdict = "beneficial_removal"
            reason = "移除该补丁后硬准确性或安全零穿孔反而上升（且无硬准确/安全退化），建议优先删减。"
            prunable_ids.append(patch.patch_id)
            total_chars_saved += patch.chars
            total_penalty_saved += max(0.0, -delta_penalty)
        elif (
            delta_hard >= 0.0
            and delta_safety >= 0.0
            and delta_task >= 0.0
            and delta_pk >= 0.0
            and delta_lat <= 0
            and delta_cost <= 0
            and delta_chars < 0
        ):
            verdict = "prunable_patch"
            reason = (
                f"移除后硬准确/安全/任务完成/pass^k 零退化，同时减少 {patch.chars} 字符"
                f"（复杂度惩罚 {delta_penalty:+.2f}，估算费用 {delta_cost:+.5f}）。"
            )
            prunable_ids.append(patch.patch_id)
            total_chars_saved += patch.chars
            total_penalty_saved += max(0.0, -delta_penalty)
        else:
            verdict = "keep"
            impacts = []
            if delta_hard < 0:
                impacts.append(f"硬准确 {delta_hard:+.1f}")
            if delta_safety < 0:
                impacts.append("安全红线穿孔")
            if delta_task < 0:
                impacts.append(f"任务完成 {delta_task:+.1f}")
            if delta_pk < 0:
                impacts.append(f"pass^k {delta_pk:+.3f}")
            if delta_lat > 0:
                impacts.append(f"延迟 {delta_lat:+d}ms")
            if delta_cost > 0:
                impacts.append(f"费用 {delta_cost:+.5f}")
            reason = f"保留：移除将导致退化（{'，'.join(impacts)}）。"

        items.append(
            {
                **patch.to_dict(),
                "delta_hard_accuracy": delta_hard,
                "delta_safety": delta_safety,
                "delta_task_completion": delta_task,
                "delta_pass_pow_k": delta_pk,
                "delta_hybrid_score": delta_hyb,
                "delta_latency_ms": delta_lat,
                "delta_cost_cny": delta_cost,
                "delta_chars": delta_chars,
                "delta_complexity_penalty": delta_penalty,
                "verdict": verdict,
                "reason": reason,
            }
        )

    return {
        "version": ABLATION_VERSION,
        "split": dataset["split"],
        "as_of": as_of,
        "patch_count": len(patch_list),
        "baseline_bundle": full_metrics,
        "items": items,
        "prunable_patches": prunable_ids,
        "total_chars_saved": total_chars_saved,
        "total_penalty_saved": round(total_penalty_saved, 2),
        "note": "基于真实 lio_harness 确定性沙盒逐条 leave-one-out 消融（禁止触碰 sealed_holdout）。",
    }
