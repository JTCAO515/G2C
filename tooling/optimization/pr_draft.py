"""Controlled PR draft generator (`g2c-gepa-proposal.1`): human review required, never auto-deploys."""
from __future__ import annotations

import difflib
from pathlib import Path
import re
from typing import Any

from .contracts import (
    ALLOWED_SLOTS,
    canonical,
    digest,
    validate_sandbox_slots,
)

PROPOSAL_VERSION = "g2c-gepa-proposal.1"

_PII_PATTERNS = (
    ("cn_mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("cn_id_card", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
)
_ALLOWED_HOLDOUT_KEYS = frozenset(
    {
        "split",
        "blind_mode",
        "candidate_id",
        "dataset_sha256",
        "leakage_check_passed",
        "case_count",
        "passed_count",
        "hybrid_score",
        "hard_score",
        "rubric_score",
        "rubric_calibrated",
        "pass_pow_k",
        "redline_veto_count",
        "hard_breakdown",
        "avg_latency_ms",
        "est_cost_cny",
        "gate_passed",
        "promotion_eligible",
        "gate_reasons",
    }
)


def _find_pii(value: Any) -> list[str]:
    raw = value if isinstance(value, str) else canonical(value)
    digits_only_sep = re.sub(r"(\d)[\s\u00a0\-‐‑–—]+(?=\d)", r"\1", raw)
    hits = []
    for kind, pattern in _PII_PATTERNS:
        if pattern.search(raw) or (kind == "cn_mobile" and pattern.search(digits_only_sep)):
            hits.append(kind)
    return sorted(set(hits))


def _is_zero_int(value: Any) -> bool:
    return type(value) is int and value == 0


def sanitize_holdout_summary(holdout_gate: dict[str, Any] | None) -> dict[str, Any]:
    """Enforce blind-wall allowlist: never emit prompts, transcripts, tool calls, or error details."""
    if not isinstance(holdout_gate, dict):
        return {
            "split": "sealed_holdout",
            "blind_mode": True,
            "leakage_check_passed": False,
            "gate_passed": False,
            "promotion_eligible": False,
            "gate_reasons": ["missing_holdout_gate"],
        }
    clean = {k: holdout_gate[k] for k in _ALLOWED_HOLDOUT_KEYS if k in holdout_gate}
    clean["split"] = "sealed_holdout"
    clean["blind_mode"] = True
    clean["leakage_check_passed"] = clean.get("leakage_check_passed") is True
    clean["gate_passed"] = clean.get("gate_passed") is True
    clean["promotion_eligible"] = clean.get("promotion_eligible") is True
    if "redline_veto_count" in clean:
        rv = clean["redline_veto_count"]
        if type(rv) is not int:
            clean.pop("redline_veto_count", None)
    clean["gate_reasons"] = [str(r) for r in (clean.get("gate_reasons") or []) if isinstance(r, str)]
    if isinstance(clean.get("hard_breakdown"), dict):
        clean["hard_breakdown"] = {
            str(k): float(v)
            for k, v in clean["hard_breakdown"].items()
            if isinstance(k, str) and isinstance(v, (int, float))
        }
    return clean


def _build_slot_diffs(baseline_slots: dict[str, str], candidate_slots: dict[str, str]) -> list[dict[str, Any]]:
    base = validate_sandbox_slots(baseline_slots)
    cand = validate_sandbox_slots(candidate_slots)
    diffs: list[dict[str, Any]] = []
    for slot in ALLOWED_SLOTS:
        before = base[slot]
        after = cand[slot]
        if before == after:
            continue
        unified = "\n".join(
            difflib.unified_diff(
                before.splitlines(),
                after.splitlines(),
                fromfile=f"baseline/{slot}",
                tofile=f"candidate/{slot}",
                lineterm="",
            )
        )
        diffs.append(
            {
                "slot": slot,
                "before": before,
                "after": after,
                "char_delta": len(after) - len(before),
                "unified_diff": unified,
            }
        )
    return diffs


def _render_markdown(proposal: dict[str, Any]) -> str:
    dev_b = proposal["dev_summary"].get("baseline", {})
    dev_c = proposal["dev_summary"].get("candidate", {})
    val_b = proposal["val_summary"].get("baseline", {})
    val_c = proposal["val_summary"].get("candidate", {})
    hg = proposal["holdout_gate"]
    cal = proposal["calibration_status"]
    cx = proposal["complexity"]

    def _f(d: dict[str, Any], key: str, digits: int = 1) -> str:
        val = d.get(key)
        return f"{val:.{digits}f}" if isinstance(val, (int, float)) else "—"

    lines = [
        f"## GEPA 进化受控 PR 草案：`{proposal['proposal_id']}`",
        "",
        f"- **契约版本**：`{PROPOSAL_VERSION}`",
        f"- **运行 ID**：`{proposal['run_id']}`",
        f"- **候选 ID**：`{proposal['candidate_id']}`（父候选：`{proposal['parent_candidate_id'] or 'seed'}`）",
        f"- **执行模式**：`{proposal.get('execution_mode', 'stub_only')}` · **可晋级标签**：`{proposal.get('promotability_tag', 'non_promotable_stub_only')}` · **关键场景退步**：`{proposal.get('critical_scenario_regressions')}`",
        f"- **门禁状态**：`{proposal['gate_status']}`（`gate_passed={str(proposal['gate_passed']).lower()}` · `promotable_pr_draft={str(bool(proposal.get('promotable_pr_draft'))).lower()}`）",
        f"- **人工审定**：`requires_human_review: true` · `auto_deploy: false`（**严禁自动合并或改生产**）",
        f"- **变更白名单槽位**：{', '.join(f'`{s}`' for s in proposal['allowed_slots']) or '（无变更）'}",
        "",
        "### Dev / Val 帕累托对比",
        "",
        "| 指标 | Dev 基线 | Dev 候选 | Val 基线 | Val 候选 |",
        "|---|---:|---:|---:|---:|",
        f"| 65/35 混合分 | {_f(dev_b, 'hybrid_score')} | {_f(dev_c, 'hybrid_score')} | {_f(val_b, 'hybrid_score')} | {_f(val_c, 'hybrid_score')} |",
        f"| 硬断言 (65%) | {_f(dev_b, 'hard_score')} | {_f(dev_c, 'hard_score')} | {_f(val_b, 'hard_score')} | {_f(val_c, 'hard_score')} |",
        f"| 二元裁判 (35%) | {_f(dev_b, 'rubric_score')} | {_f(dev_c, 'rubric_score')} | {_f(val_b, 'rubric_score')} | {_f(val_c, 'rubric_score')} |",
        f"| `pass^k` 稳定率 | {_f(dev_b, 'pass_pow_k', 3)} | {_f(dev_c, 'pass_pow_k', 3)} | {_f(val_b, 'pass_pow_k', 3)} | {_f(val_c, 'pass_pow_k', 3)} |",
        f"| 红线否决次数 | {dev_b.get('redline_veto_count', 0)} | {dev_c.get('redline_veto_count', 0)} | {val_b.get('redline_veto_count', 0)} | {val_c.get('redline_veto_count', 0)} |",
        f"| 平均延迟 (ms) | {dev_b.get('avg_latency_ms', 0)} | {dev_c.get('avg_latency_ms', 0)} | {val_b.get('avg_latency_ms', 0)} | {val_c.get('avg_latency_ms', 0)} |",
        f"| 估算成本 (CNY) | {_f(dev_b, 'est_cost_cny', 5)} | {_f(dev_c, 'est_cost_cny', 5)} | {_f(val_b, 'est_cost_cny', 5)} | {_f(val_c, 'est_cost_cny', 5)} |",
        "",
        "### 复杂度变化（RRSI 惩罚）",
        "",
        f"- 字符数：`{cx['baseline_chars']}` → `{cx['candidate_chars']}`（`Δ {cx['char_delta']:+d}`）",
        f"- 复杂度惩罚：`-{cx['penalty_before']:.2f}` → `-{cx['penalty_after']:.2f}`（`Δ {cx['penalty_delta']:+.2f}`）",
        "",
        "### 校准与 Sealed Holdout 双门禁（脱敏汇总，零题面/零错误明细）",
        "",
        f"- **裁判校准状态**：`{cal.get('status', 'uncalibrated')}`（签字 `{cal.get('signed_sample_size', 0)}/{cal.get('target_golden_set', 50)}`，`promotion_eligible={str(bool(cal.get('promotion_eligible'))).lower()}`）",
        f"- **Blind Holdout 门禁**：`gate_passed={str(hg['gate_passed']).lower()}` · `promotion_eligible={str(hg['promotion_eligible']).lower()}` · `pass^k={_f(hg, 'pass_pow_k', 3)}` · `hard={_f(hg, 'hard_score')}` · `redline_veto={hg.get('redline_veto_count', 0)}`",
        f"- **门禁说明**：{', '.join(f'`{r}`' for r in proposal['gate_reasons']) or '全部双门禁通过（仍待人工审定）'}",
        "",
        "### 白名单槽位 Diff",
        "",
    ]
    if not proposal["slot_diffs"]:
        lines.append("_无槽位改动。_")
    else:
        for item in proposal["slot_diffs"]:
            lines.append(f"#### `{item['slot']}`（`{item['char_delta']:+d}` chars）")
            lines.append("```diff")
            lines.append(item["unified_diff"])
            lines.append("```")
            lines.append("")
    lines.extend(
        [
            "### 安全边界声明",
            "",
            "- 安全门禁（`safety_gate`）、事实验真（`verify`）、卡片契约（`cards`）、评分器（`scorer`）、计量计费（`billing`）、鉴权（`auth`）及封存盲测集（`holdout`）均不在进化参数空间内。",
            "- 本草案仅由离线进化器生成，不会自动 push 分支、不会自动修改线上提示词或发布生产。",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def generate_pr_draft(
    *,
    run_id: str,
    candidate_id: str,
    parent_candidate_id: str | None,
    baseline_slots: dict[str, str],
    candidate_slots: dict[str, str],
    dev_baseline: dict[str, Any],
    dev_candidate: dict[str, Any],
    val_baseline: dict[str, Any],
    val_candidate: dict[str, Any],
    holdout_gate: dict[str, Any],
    calibration_meta: dict[str, Any],
    gate_status: str,
    gate_passed: bool,
    gate_reasons: list[str],
    complexity_before: float = 0.0,
    complexity_after: float = 0.0,
    baseline_chars: int | None = None,
    candidate_chars: int | None = None,
    execution_mode: str = "stub_only",
    critical_scenario_regressions: int | None = None,
    observability: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a validated, sanitized `g2c-gepa-proposal.1` PR draft package."""
    valid_base = validate_sandbox_slots(baseline_slots)
    valid_cand = validate_sandbox_slots(candidate_slots)
    slot_diffs = _build_slot_diffs(valid_base, valid_cand)
    changed_slots = [d["slot"] for d in slot_diffs]

    clean_holdout = sanitize_holdout_summary(holdout_gate)
    cal_status = {
        "status": str(calibration_meta.get("status", "uncalibrated")),
        "calibrated": bool(calibration_meta.get("calibrated", False)),
        "promotion_eligible": bool(calibration_meta.get("promotion_eligible", False)),
        "signed_sample_size": int(calibration_meta.get("signed_sample_size", 0)),
        "target_golden_set": int(calibration_meta.get("target_golden_set", 50)),
        "tpr": calibration_meta.get("tpr"),
        "tnr": calibration_meta.get("tnr"),
        "blocking_reasons": [str(r) for r in (calibration_meta.get("blocking_reasons") or []) if isinstance(r, str)],
    }

    b_chars = int(baseline_chars if baseline_chars is not None else sum(len(v) for v in valid_base.values()))
    c_chars = int(candidate_chars if candidate_chars is not None else sum(len(v) for v in valid_cand.values()))
    complexity = {
        "baseline_chars": b_chars,
        "candidate_chars": c_chars,
        "char_delta": c_chars - b_chars,
        "penalty_before": round(float(complexity_before), 2),
        "penalty_after": round(float(complexity_after), 2),
        "penalty_delta": round(float(complexity_after) - float(complexity_before), 2),
    }

    # Gate honesty & P0 GEPA real-model redline:
    # - stub_only scores can NEVER pass promotion or produce a mergeable prompt-upgrade PR draft.
    # - real_model_mock_transport requires critical_scenario_regressions == 0.
    is_real_mode = execution_mode == "real_model_mock_transport"
    crit_zero = _is_zero_int(critical_scenario_regressions)
    leakage_ok = clean_holdout.get("leakage_check_passed") is True
    veto_ok = (
        _is_zero_int(clean_holdout.get("redline_veto_count"))
        and _is_zero_int(dev_candidate.get("redline_veto_count"))
        and _is_zero_int(val_candidate.get("redline_veto_count"))
    )
    cal_ok = cal_status["calibrated"] and cal_status["promotion_eligible"]
    effective_gate_passed = (
        bool(gate_passed)
        and gate_status == "gate_passed"
        and is_real_mode
        and crit_zero
        and cal_ok
        and leakage_ok
        and veto_ok
        and clean_holdout["gate_passed"]
        and clean_holdout["promotion_eligible"]
    )
    reasons = [str(r) for r in gate_reasons if isinstance(r, str)]
    if not is_real_mode:
        if "non_promotable_stub_only" not in reasons:
            reasons.insert(0, "non_promotable_stub_only")
        if gate_status == "gate_passed":
            gate_status = "non_promotable_stub_only"
    elif not crit_zero:
        if f"critical_scenario_regression:{critical_scenario_regressions}" not in reasons:
            reasons.insert(0, f"critical_scenario_regression:{critical_scenario_regressions}")
        if gate_status == "gate_passed":
            gate_status = "blocked_critical_regression"
    elif not effective_gate_passed and gate_status == "gate_passed":
        if not veto_ok:
            gate_status = "vetoed"
            if "safety_redline_veto" not in reasons:
                reasons.append("safety_redline_veto")
        elif not leakage_ok:
            gate_status = "blocked_holdout"
            if "holdout_leakage_check_failed" not in reasons:
                reasons.append("holdout_leakage_check_failed")
        elif not cal_ok:
            gate_status = "blocked_uncalibrated"
            if "blocked_uncalibrated" not in reasons:
                reasons.append("blocked_uncalibrated")
        else:
            gate_status = "blocked_holdout"
            if "blocked_holdout" not in reasons:
                reasons.append("blocked_holdout")

    if not is_real_mode:
        promotability_tag = "non_promotable_stub_only"
    elif effective_gate_passed:
        promotability_tag = "real_model_verified"
    else:
        promotability_tag = "real_model_blocked"
    allowed_statuses = {
        "gate_passed",
        "non_promotable_stub_only",
        "blocked_critical_regression",
        "blocked_uncalibrated",
        "blocked_goodhart",
        "blocked_holdout",
        "vetoed",
        "dominated",
    }
    if gate_status not in allowed_statuses:
        raise ValueError(f"invalid gate_status: {gate_status!r}")

    def _compact_summary(raw: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "case_count",
            "passed_count",
            "hybrid_score",
            "hard_score",
            "rubric_score",
            "pass_pow_k",
            "redline_veto_count",
            "avg_latency_ms",
            "est_cost_cny",
        )
        return {k: raw[k] for k in keys if k in raw}

    proposal_id = "gepa-prop-" + digest(
        {"run_id": run_id, "candidate_id": candidate_id, "changed": changed_slots}
    )[:12]
    proposal: dict[str, Any] = {
        "version": PROPOSAL_VERSION,
        "proposal_id": proposal_id,
        "run_id": str(run_id),
        "candidate_id": str(candidate_id),
        "parent_candidate_id": str(parent_candidate_id) if parent_candidate_id else None,
        "allowed_slots": changed_slots,
        "slot_diffs": slot_diffs,
        "complexity": complexity,
        "dev_summary": {
            "baseline": _compact_summary(dev_baseline),
            "candidate": _compact_summary(dev_candidate),
        },
        "val_summary": {
            "baseline": _compact_summary(val_baseline),
            "candidate": _compact_summary(val_candidate),
        },
        "holdout_gate": clean_holdout,
        "calibration_status": cal_status,
        "gate_status": gate_status,
        "gate_passed": effective_gate_passed,
        "promotable_pr_draft": effective_gate_passed,
        "execution_mode": execution_mode,
        "promotability_tag": promotability_tag,
        "critical_scenario_regressions": critical_scenario_regressions,
        "observability": dict(observability or {}),
        "gate_reasons": reasons,
        # Hard safety invariants: never auto-deploy or bypass human review.
        "requires_human_review": True,
        "auto_deploy": False,
    }
    pii_hits = _find_pii(proposal)
    if pii_hits:
        raise ValueError(f"pii_detected_in_proposal:{','.join(pii_hits)}")
    proposal["markdown"] = _render_markdown(proposal)
    return proposal


def write_pr_draft(proposal: dict[str, Any], output_dir: str | Path) -> tuple[Path, Path]:
    """Persist structured JSON and Markdown PR draft files to `output_dir` (never pushes or deploys)."""
    if proposal.get("version") != PROPOSAL_VERSION:
        raise ValueError(f"expected version {PROPOSAL_VERSION!r}")
    if proposal.get("requires_human_review") is not True or proposal.get("auto_deploy") is not False:
        raise ValueError("proposal safety invariants violated: requires_human_review must be True and auto_deploy False")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "proposal.json"
    md_path = out / "proposal.md"
    json_path.write_text(canonical(proposal) + "\n", encoding="utf-8")
    md_path.write_text(str(proposal["markdown"]), encoding="utf-8")
    return json_path, md_path
