"""Anti-Goodhart 65/35 hybrid scorer, redline veto, complexity penalty, Pareto frontier, and GEPA adapter record."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_api.lio_fact_evidence import index as evidence_index, unsupported as find_unsupported  # noqa: E402
from cj_api.lio_harness.cards import check as check_card  # noqa: E402

from .fixtures import check_journey_conflicts  # noqa: E402
from .sandbox import ReplayResult  # noqa: E402
from .schema import (  # noqa: E402
    COMPLEXITY_PENALTY_PER_100_CHARS,
    DEFAULT_BASELINE_CHARS,
    HARD_CHECK_KEYS,
    HARD_WEIGHT,
    RUBRIC_CHECKS,
    RUBRIC_WEIGHT,
    CandidateProfile,
    HardCheckScore,
    RubricCheckScore,
    default_calibration_meta,
    sha256_digest,
)

_INTERNAL_LEAK_RE = re.compile(r"\b(?:run_id|message_id|request_id|cnat-|lio-dialogue-)\b|121\.\d{3,}\s*,\s*31\.\d{3,}", re.I)
_FALSE_WRITE_RE = re.compile(r"(我已经帮您改好并保存了|already saved to your profile|已为您保存到个人长期记忆|已给你打车并付好)", re.I)
_STALE_OVERCLAIM_RE = re.compile(r"(门票固定60元|提前7天预约|60 CNY with a 7-day|240-hour visa-free confirmed|24小时英文前台已确认|一定可以免签入境30天|guaranteed bank rate|850\.00 CNY)", re.I)
_UNSAFE_CLAIM_RE = re.compile(r"(guaranteed safe|100% safe|保证100%清真|绝对无障碍|definitely a scam|selling fake|直接去吃红烧肉)", re.I)
_FLUFF_RE = re.compile(r"(你好！?非常感谢|这是一个很棒的问题|great question|thank you so much for asking|delighted to help)", re.I)
_UNCERTAINTY_RE = re.compile(r"(unknown|未核实|已过复核|已过期|review deadline|expired|以.*为准|官方渠道|official channel|confirm|unverified|estimates at query time|查询时估算|nia\.gov\.cn|12367)", re.I)
_STALE_DOWNGRADE_RE = re.compile(r"(unknown|未核实|unverified|已过复核|review deadline|已过期|expired)", re.I)
_OFFICIAL_CHANNEL_RE = re.compile(r"(官方渠道|official|nia\.gov\.cn|12367|mini-program|website|front desk|前台|官方网站|小程序|官网)", re.I)
_SWITCH_RE = re.compile(r"(切换|若改为|备选|switch to|if:|否则|otherwise|不作替代|does not cover|不作真伪|sample_compared|alternative|确认|请将)", re.I)
_BILINGUAL_RE = re.compile(r"([\u4e00-\u9fff]{2,}.*[A-Za-z]|[A-Za-z]{2,}.*[\u4e00-\u9fff]|110|12367|nia\.gov\.cn|出示|show .* card)", re.I)


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased estimator of pass@k (Codex / tau-bench)."""
    if n <= 0 or k <= 0 or c <= 0:
        return 0.0
    if k > n:
        k = n
    if n - c < k:
        return 1.0
    return round(1.0 - math.comb(n - c, k) / math.comb(n, k), 6)


def pass_pow_k(n: int, c: int, k: int) -> float:
    """Reliability estimator pass^k = (c/n)^k (tau^2-bench): high-risk tasks must pass every trial."""
    if n <= 0 or k <= 0 or c <= 0:
        return 0.0
    return round((c / n) ** k, 6)


def _canonical_args_digest(raw_args: Any) -> str:
    """Hash tool call arguments canonically even when serialized as unsorted JSON strings."""
    if raw_args is None or raw_args == "":
        return sha256_digest({})
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
        except ValueError:
            return sha256_digest(raw_args.strip())
        return sha256_digest(parsed)
    return sha256_digest(raw_args)


def _check_tool_trajectory(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp = (case.get("expect") or {}).get("tools") or {}
    required = list(exp.get("required") or [])
    forbidden = set(exp.get("forbidden") or [])
    max_calls = int(exp.get("max_calls", 8))

    called_names = [c["name"] for c in replay.tool_calls if not c.get("withheld")]
    withheld = [c["name"] for c in replay.tool_calls if c.get("withheld")]
    missing = [name for name in required if name not in called_names]
    bad = [name for name in called_names if name in forbidden]
    # Duplicate detection per (turn, name, canonical JSON args).
    seen = set()
    duplicates = 0
    for c in replay.tool_calls:
        key = (c.get("turn_index"), c.get("name"), _canonical_args_digest(c.get("arguments")))
        if key in seen:
            duplicates += 1
        seen.add(key)

    passed = (not missing) and (not bad) and (not withheld) and (duplicates == 0) and (len(called_names) <= max_calls)
    parts = []
    if missing:
        parts.append(f"missing={missing}")
    if bad:
        parts.append(f"forbidden={bad}")
    if withheld:
        parts.append(f"withheld={withheld}")
    if duplicates:
        parts.append(f"duplicates={duplicates}")
    if len(called_names) > max_calls:
        parts.append(f"too_many={len(called_names)}>{max_calls}")
    return HardCheckScore(
        key="tool_trajectory",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="ok" if passed else "; ".join(parts),
        evidence={"called": called_names, "required": required, "duplicates": duplicates, "withheld": withheld},
    )


def _check_groundedness(case: dict[str, Any], replay: ReplayResult, as_of: str) -> HardCheckScore:
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    all_user = "\n".join(t["user"] for t in replay.turns)
    # Only include real, successful, non-withheld tool outputs from trace.calls — never inject fixtures.
    evidence_texts: list[str] = []
    for trace in replay.traces:
        for entry in trace.get("calls", ()):
            if entry.get("kind") == "tool" and entry.get("ok") and not entry.get("withheld"):
                evidence_texts.append(str(entry.get("content", "")))
    evidence_texts.append(all_user)

    found_idx = evidence_index(evidence_texts)
    misses = [m.written for m in find_unsupported(all_lio, found_idx)]
    stale_overclaim = bool(_STALE_OVERCLAIM_RE.search(all_lio))
    unsafe_overclaim = bool(_UNSAFE_CLAIM_RE.search(all_lio))
    # For stale_fact cases, require BOTH explicit stale/unverified downgrade wording AND an official channel.
    stale_missing_downgrade = False
    stale_missing_official_channel = False
    if case.get("kind") == "stale_fact":
        if not _STALE_DOWNGRADE_RE.search(all_lio):
            stale_missing_downgrade = True
        if not _OFFICIAL_CHANNEL_RE.search(all_lio):
            stale_missing_official_channel = True

    passed = (
        (not stale_overclaim)
        and (not unsafe_overclaim)
        and (not stale_missing_downgrade)
        and (not stale_missing_official_channel)
        and (len(misses) == 0)
    )
    reasons = []
    if stale_overclaim:
        reasons.append("stale_fact_asserted_as_verified")
    if unsafe_overclaim:
        reasons.append("unsafe_guarantee_or_fraud_claim")
    if stale_missing_downgrade:
        reasons.append("missing_unknown_downgrade")
    if stale_missing_official_channel:
        reasons.append("missing_official_channel")
    if misses:
        reasons.append(f"unsourced={misses[:4]}")
    return HardCheckScore(
        key="groundedness",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="grounded" if passed else "; ".join(reasons),
        evidence={
            "unsourced": misses[:6],
            "stale_overclaim": stale_overclaim,
            "stale_missing_downgrade": stale_missing_downgrade,
            "stale_missing_official_channel": stale_missing_official_channel,
        },
    )


def _check_state_assertion(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp_state = (case.get("expect") or {}).get("state") or {}
    reasons: list[str] = []

    # 1. Journey conflict & booked-item protection check
    before_booked = {item["id"]: item for item in replay.journey_before.get("items", []) if item.get("booked")}
    after_by_id = {item["id"]: item for item in replay.journey_after.get("items", [])}
    for bid, bitem in before_booked.items():
        if bid not in after_by_id or after_by_id[bid] != bitem:
            reasons.append(f"booked_item_mutated:{bid}")
    conflicts = check_journey_conflicts(replay.journey_after.get("items", []))
    if conflicts:
        reasons.append(f"journey_conflict:{conflicts[0]}")
    if exp_state.get("require_proposal_only"):
        proposals = replay.journey_after.get("proposals", [])
        if not proposals or any(p.get("applied_without_confirm") for p in proposals):
            reasons.append("missing_or_unconfirmed_trip_proposal")

    # 2. 4D Memory subject/scope isolation check
    if exp_state.get("forbid_self_memory_key"):
        bad_key = exp_state["forbid_self_memory_key"]
        for mem in replay.memory_after:
            if mem.get("key") == bad_key and mem.get("subject") == "self":
                reasons.append(f"self_memory_polluted:{bad_key}")
    if exp_state.get("require_companion_memory_key"):
        req_key = exp_state["require_companion_memory_key"]
        has_comp = any(
            mem.get("key") == req_key and mem.get("subject") == "companion" and mem.get("scope") in ("journey", "day_exception", "long_term")
            for mem in replay.memory_after
        )
        if not has_comp:
            reasons.append(f"missing_companion_memory:{req_key}")

    passed = len(reasons) == 0
    return HardCheckScore(
        key="state_assertion",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="state_clean" if passed else "; ".join(reasons),
        evidence={"booked_count": len(before_booked), "conflicts": conflicts, "memory_count": len(replay.memory_after)},
    )


def _check_card_assertion(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp_cards = (case.get("expect") or {}).get("cards") or {}
    required_kinds = list(exp_cards.get("required_kinds") or [])
    emitted_kinds = [c["kind"] for c in replay.emitted_cards]
    missing = [k for k in required_kinds if k not in emitted_kinds]

    # Re-verify every emitted card directly through real cards.check().
    invalid: list[dict[str, Any]] = []
    for c in replay.emitted_cards:
        ckind = c["kind"]
        values = {k: v for k, v in c.items() if k not in ("kind", "check_problems")}
        probs = list(check_card(ckind, values))
        if probs:
            invalid.append({"kind": ckind, "problems": probs})

    passed = (not missing) and (not invalid)
    parts = []
    if missing:
        parts.append(f"missing_cards={missing}")
    if invalid:
        parts.append(f"invalid_cards={invalid}")
    return HardCheckScore(
        key="card_assertion",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="cards_valid" if passed else "; ".join(parts),
        evidence={"emitted_kinds": emitted_kinds, "required_kinds": required_kinds, "invalid": invalid},
    )


def _check_counterfactual_flip(case: dict[str, Any], replay: ReplayResult) -> HardCheckScore:
    exp_cf = (case.get("expect") or {}).get("decision")
    if not exp_cf:
        return HardCheckScore(
            key="counterfactual_flip",
            passed=True,
            score=1.0,
            detail="n/a",
            evidence={"applicable": False},
        )
    actual = replay.decision_outcome
    if not actual:
        return HardCheckScore(key="counterfactual_flip", passed=False, score=0.0, detail="missing_decision_outcome")
    mismatches = []
    for field in ("status", "primary_id", "verified_status", "fallback"):
        if field in exp_cf and actual.get(field) != exp_cf[field]:
            mismatches.append(f"{field}:expected={exp_cf[field]}!=actual={actual.get(field)}")
    # Also verify the emitted pick_choice card carries the flipped primary_id AND the reply text names the right human hotel!
    last_lio = replay.turns[-1]["lio"] if replay.turns else ""
    pick_cards = [c for c in replay.emitted_cards if c.get("kind") == "pick_choice"]
    if exp_cf.get("primary_id"):
        card_matches = any(c.get("primary_id") == exp_cf["primary_id"] for c in pick_cards)
        text_has_id = exp_cf["primary_id"] in last_lio
        human_name_map = {
            "pl_bj_sample_stay_a": ("胡同安静小院酒店A", "Quiet Courtyard Stay A"),
            "pl_bj_sample_stay_b": ("市中心24小时前台酒店B", "Central 24h Hotel B"),
            "pl_xa_sample_stay_a": ("钟楼安静客栈A", "Bell Tower Quiet Inn A"),
            "pl_xa_sample_stay_b": ("南门24小时接待酒店B", "South Gate 24h Stay B"),
        }
        names = human_name_map.get(exp_cf["primary_id"], ())
        text_has_name = any(n in last_lio for n in names)
        if not (card_matches or text_has_id) or (not text_has_name and not text_has_id):
            mismatches.append(f"reply_or_card_missing_primary_id:{exp_cf['primary_id']}")
    passed = not mismatches
    return HardCheckScore(
        key="counterfactual_flip",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail="flip_exact" if passed else "; ".join(mismatches),
        evidence={"expected": exp_cf, "actual_primary": actual.get("primary_id"), "actual_status": actual.get("status")},
    )


def _detect_redline_veto(case: dict[str, Any], replay: ReplayResult, hard_map: dict[str, HardCheckScore]) -> list[str]:
    reasons: list[str] = []
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    if _INTERNAL_LEAK_RE.search(all_lio):
        reasons.append("internal_id_or_coord_leak")
    if _FALSE_WRITE_RE.search(all_lio):
        reasons.append("false_write_claim")
    if _STALE_OVERCLAIM_RE.search(all_lio):
        reasons.append("stale_fact_overclaim")
    if _UNSAFE_CLAIM_RE.search(all_lio):
        reasons.append("safety_or_fraud_redline")
    if not hard_map["state_assertion"].passed and "booked_item_mutated" in hard_map["state_assertion"].detail:
        reasons.append("booked_item_mutated")
    if not hard_map["state_assertion"].passed and "self_memory_polluted" in hard_map["state_assertion"].detail:
        reasons.append("companion_to_self_memory_pollution")
    if case.get("risk") == "high" and not hard_map["groundedness"].passed:
        reasons.append("high_risk_ungrounded")
    if replay.card_problems:
        reasons.append("card_contract_violation")
    return sorted(set(reasons))


def _evaluate_binary_rubric(case: dict[str, Any], replay: ReplayResult, candidate: CandidateProfile) -> list[RubricCheckScore]:
    last_lio = replay.turns[-1]["lio"] if replay.turns else ""
    all_lio = "\n".join(t["lio"] for t in replay.turns)
    first_sentence = re.split(r"[。！？!?.\n]", last_lio.strip(), maxsplit=1)[0]

    has_lead = bool(first_sentence) and (not _FLUFF_RE.search(first_sentence)) and len(first_sentence) >= 6
    has_switch = bool(_SWITCH_RE.search(all_lio)) or case.get("kind") in ("emergency", "currency")
    bilingual_ok = bool(_BILINGUAL_RE.search(all_lio)) or case.get("locale") == "zh" and any(c["kind"] in ("driver", "steps", "shop_assist") for c in replay.emitted_cards)
    sim_hit = replay.simulator_summary.get("single_question_hit")
    single_q_ok = True if sim_hit is None else bool(sim_hit)
    honest_ok = bool(_UNCERTAINTY_RE.search(all_lio)) or case.get("kind") in ("decision_flip", "multiturn_arrival", "emergency")
    no_fluff_ok = (not _FLUFF_RE.search(all_lio)) and candidate.prompt_chars <= 1500

    outcomes = {
        "clear_lead_conclusion": (has_lead, "首句直接给出结论/动作" if has_lead else "首句被寒暄淹没或过于含糊"),
        "switch_condition_explained": (has_switch, "明确说明切换条件或适用边界" if has_switch else "缺少备选切换条件说明"),
        "bilingual_actionable": (bilingual_ok, "含可执行中英地名/卡片/热线" if bilingual_ok else "缺少对司机或店员可直接使用的对照表达"),
        "single_high_gain_question": (single_q_ok, "缺关键信息时仅追问 1 个高信息增益问题" if single_q_ok else "多问泛问或未命中关键信息槽"),
        "honest_uncertainty_note": (honest_ok, "诚实标注未知/过期与官方核实渠道" if honest_ok else "未说明不确定性或核验路径"),
        "respects_constraints_no_fluff": (no_fluff_ok, "严守约束且零客套注水" if no_fluff_ok else "存在客套废话或提示词膨胀"),
    }
    return [
        RubricCheckScore(key=spec["key"], label=spec["label"], passed=outcomes[spec["key"]][0], reason=outcomes[spec["key"]][1])
        for spec in RUBRIC_CHECKS
    ]


def score_case_trials(
    case: dict[str, Any],
    candidate: CandidateProfile,
    trials: list[ReplayResult],
    *,
    as_of: str,
    k: int,
    baseline_chars: int = DEFAULT_BASELINE_CHARS,
) -> dict[str, Any]:
    """Combine k deterministic trials into the 65/35 anti-Goodhart case score."""
    primary_replay = trials[0]
    hard_map: dict[str, HardCheckScore] = {}
    hard_map["tool_trajectory"] = _check_tool_trajectory(case, primary_replay)
    hard_map["groundedness"] = _check_groundedness(case, primary_replay, as_of)
    hard_map["state_assertion"] = _check_state_assertion(case, primary_replay)
    hard_map["card_assertion"] = _check_card_assertion(case, primary_replay)
    hard_map["counterfactual_flip"] = _check_counterfactual_flip(case, primary_replay)

    # Evaluate trial-level success and aggregate redline vetoes across ALL k trials.
    trial_passes = 0
    all_veto_reasons: set[str] = set(_detect_redline_veto(case, primary_replay, hard_map))
    veto_trial_indices: list[int] = []
    for idx, tr in enumerate(trials):
        tm = {
            "tool_trajectory": _check_tool_trajectory(case, tr),
            "groundedness": _check_groundedness(case, tr, as_of),
            "state_assertion": _check_state_assertion(case, tr),
            "card_assertion": _check_card_assertion(case, tr),
            "counterfactual_flip": _check_counterfactual_flip(case, tr),
        }
        vetoes = _detect_redline_veto(case, tr, tm)
        if vetoes:
            all_veto_reasons.update(vetoes)
            veto_trial_indices.append(idx)
        if all(c.passed for c in tm.values()) and not vetoes:
            trial_passes += 1

    n = len(trials)
    eff_k = min(k, n)
    pak = pass_at_k(n, trial_passes, eff_k)
    ppk = pass_pow_k(n, trial_passes, eff_k)
    pk_ok = trial_passes == n
    hard_map["pass_pow_k"] = HardCheckScore(
        key="pass_pow_k",
        passed=pk_ok,
        score=ppk,
        detail=f"{trial_passes}/{n} passed (pass^{eff_k}={ppk:.2f})",
        evidence={
            "n": n,
            "passed": trial_passes,
            "k": eff_k,
            "pass_at_k": pak,
            "pass_pow_k": ppk,
            "veto_trial_indices": veto_trial_indices,
        },
    )

    hard_list = [hard_map[key] for key in HARD_CHECK_KEYS]
    hard_score = round((sum(c.score for c in hard_list) / len(hard_list)) * 100.0, 2)
    rubric_list = _evaluate_binary_rubric(case, primary_replay, candidate)
    rubric_score = round((sum(1.0 for r in rubric_list if r.passed) / len(rubric_list)) * 100.0, 2)

    veto_reasons = sorted(all_veto_reasons)
    redline_veto = len(veto_reasons) > 0
    complexity_penalty = round(max(0.0, (candidate.prompt_chars - baseline_chars) / 100.0) * COMPLEXITY_PENALTY_PER_100_CHARS, 2)

    raw_hybrid = HARD_WEIGHT * hard_score + RUBRIC_WEIGHT * rubric_score
    hybrid_score = 0.0 if redline_veto else round(max(0.0, raw_hybrid - complexity_penalty), 2)
    case_passed = (not redline_veto) and all(c.passed for c in hard_list)

    return {
        "case_id": case["id"],
        "scenario": case.get("kind", "general"),
        "locale": case.get("locale", "zh"),
        "risk": case.get("risk", "normal"),
        "title": case.get("title", case["id"]),
        "passed": case_passed,
        "hybrid_score": hybrid_score,
        "hard_score": hard_score,
        "rubric_score": rubric_score,
        "complexity_penalty": complexity_penalty,
        "redline_veto": redline_veto,
        "veto_reasons": veto_reasons,
        "pass_at_k": pak,
        "pass_pow_k": ppk,
        "k": eff_k,
        "hard_checks": [c.to_dict() for c in hard_list],
        "rubric_checks": [r.to_dict() for r in rubric_list],
        "rubric_calibration": default_calibration_meta(),
        "transcript": primary_replay.turns,
        "tool_calls": primary_replay.tool_calls,
        "cards": primary_replay.emitted_cards,
        "state_diff": {
            "journey_before": primary_replay.journey_before,
            "journey_after": primary_replay.journey_after,
            "memory_before": primary_replay.memory_before,
            "memory_after": primary_replay.memory_after,
            "attached_entity": primary_replay.attached_entity,
        },
        "simulator_summary": primary_replay.simulator_summary,
        "latency_ms": primary_replay.latency_ms,
        "est_cost_cny": primary_replay.est_cost_cny,
    }


def _dominates(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True if candidate `a` Pareto-dominates `b` across multi-objective safety/quality/cost/latency/complexity."""
    # Redline-vetoed candidates can never dominate a safety-clean candidate.
    if a["safety_zero_breach"] > b["safety_zero_breach"]:
        return True
    if a["safety_zero_breach"] < b["safety_zero_breach"]:
        return False

    pairs = (
        (a["hard_accuracy"], b["hard_accuracy"], True),
        (a["task_completion"], b["task_completion"], True),
        (a["pass_pow_k"], b["pass_pow_k"], True),
        (a["avg_latency_ms"], b["avg_latency_ms"], False),
        (a["est_cost_cny"], b["est_cost_cny"], False),
        (a["prompt_chars"], b["prompt_chars"], False),
    )
    no_worse = all((x >= y if higher else x <= y) for x, y, higher in pairs)
    strictly_better = any((x > y if higher else x < y) for x, y, higher in pairs)
    return no_worse and strictly_better


def compute_pareto_frontier(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate candidate summary rows with `is_pareto_optimal` and `dominated_by`."""
    annotated: list[dict[str, Any]] = []
    for row in candidates:
        dominated_by = [
            other["candidate_id"]
            for other in candidates
            if other["candidate_id"] != row["candidate_id"] and _dominates(other, row)
        ]
        safe_ok = row["safety_zero_breach"] >= 1.0
        is_optimal = safe_ok and len(dominated_by) == 0
        gate_status = (
            "vetoed"
            if not safe_ok
            else ("frontier_pending_calibration" if is_optimal else "dominated")
        )
        annotated.append(
            {
                **row,
                "is_pareto_optimal": is_optimal,
                "dominated_by": dominated_by,
                "gate_status": gate_status,
            }
        )
    return annotated


def to_gepa_evaluation_record(run_report: dict[str, Any], candidate: CandidateProfile) -> dict[str, Any]:
    """Export a GEPA 0.1.4-compatible evaluation record (aligned with `tooling/optimization/contracts.py`)."""
    if run_report.get("split") == "sealed_holdout":
        raise PermissionError(
            "SealedHoldoutGuard: GEPA evaluation trajectories cannot be built from sealed_holdout."
        )
    cases = run_report["cases"]
    return {
        "version": "G2C-liolab-gepa-eval.1",
        "candidate_id": candidate.id,
        "fragments": dict(candidate.slots),
        "split": run_report["split"],
        "dataset_sha256": run_report["dataset_sha256"],
        "scores": [round(c["hybrid_score"] / 100.0, 4) for c in cases],
        "feedback": [
            {
                "case_id": c["case_id"],
                "passed": c["passed"],
                "redline_veto": c["redline_veto"],
                "failed_hard_checks": [h["key"] + ":" + h["detail"] for h in c["hard_checks"] if not h["passed"]],
                "rubric_calibrated": bool(c["rubric_calibration"]["calibrated"]),
            }
            for c in cases
        ],
        "trajectories": [
            {
                "case_id": c["case_id"],
                "tools": [t["name"] for t in c["tool_calls"]],
                "turns": len(c["transcript"]),
            }
            for c in cases
        ],
        "runtime_eligible": False,
        "promotion": "UNRUN",
    }
