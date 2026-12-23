"""JT golden calibration set engine: TPR / TNR / Balanced Accuracy / Cohen's Kappa and promotion gate."""

from __future__ import annotations

from typing import Any

from .schema import CALIBRATION_TARGET_SAMPLES, RUBRIC_CHECKS, sha256_digest

CALIBRATION_VERSION = "liolab-calibration.1"
DEFAULT_JUDGE_ID = "deterministic-rubric-contract-v1"
DEFAULT_MIN_SAMPLES = CALIBRATION_TARGET_SAMPLES
DEFAULT_MIN_TPR = 0.85
DEFAULT_MIN_TNR = 0.85

ALLOWED_CALIBRATION_SPLITS = ("dev", "val")
VALID_RULE_KEYS = frozenset(["__overall__"] + [item["key"] for item in RUBRIC_CHECKS])
VALID_ORIGINS = frozenset(["jt_signed", "synthetic_demo"])


def _assert_split_allowed(split: str) -> str:
    norm = (split or "").strip().lower()
    if norm in ("sealed_holdout", "holdout"):
        raise PermissionError(
            "SealedHoldoutGuard: sealed_holdout cases are strictly forbidden in the calibration set."
        )
    if norm not in ALLOWED_CALIBRATION_SPLITS:
        raise ValueError(f"Invalid calibration split {split!r}; expected one of {ALLOWED_CALIBRATION_SPLITS}")
    return norm


def validate_calibration_label(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize one binary JT-vs-Judge calibration label record."""
    if not isinstance(raw, dict):
        raise ValueError("Calibration label must be a dict")
    split = _assert_split_allowed(str(raw.get("split", "")))
    case_id = str(raw.get("case_id", "")).strip()
    if not case_id or len(case_id) > 120:
        raise ValueError("case_id is required (1..120 chars)")
    if "sealed_holdout" in case_id.lower() or case_id.lower().startswith("hold_"):
        raise PermissionError("SealedHoldoutGuard: sealed_holdout case IDs cannot enter calibration.")
    rule_key = str(raw.get("rule_key", "__overall__")).strip()
    if rule_key not in VALID_RULE_KEYS:
        raise ValueError(f"Unknown rule_key {rule_key!r}")
    if not isinstance(raw.get("jt_pass"), bool):
        raise ValueError("jt_pass must be a boolean")
    if not isinstance(raw.get("judge_pass"), bool):
        raise ValueError("judge_pass must be a boolean")
    expected_note = str(raw.get("expected_note", "")).strip()
    if len(expected_note) > 500:
        raise ValueError("expected_note must be <= 500 chars")
    judge_id = str(raw.get("judge_id", DEFAULT_JUDGE_ID)).strip() or DEFAULT_JUDGE_ID
    sample_origin = str(raw.get("sample_origin", "jt_signed")).strip()
    if sample_origin not in VALID_ORIGINS:
        raise ValueError(f"sample_origin must be one of {sorted(VALID_ORIGINS)}")
    label_id = str(raw.get("label_id", "")).strip() or f"cal-{sha256_digest({'c': case_id, 'r': rule_key, 'j': judge_id})[:12]}"
    return {
        "label_id": label_id,
        "case_id": case_id,
        "split": split,
        "rule_key": rule_key,
        "judge_id": judge_id,
        "jt_pass": raw["jt_pass"],
        "judge_pass": raw["judge_pass"],
        "expected_note": expected_note,
        "sample_origin": sample_origin,
        "source_ref": str(raw["source_ref"]).strip()[:120] if raw.get("source_ref") else None,
    }


def _confusion_metrics(pairs: list[tuple[bool, bool]]) -> dict[str, Any]:
    tp = sum(1 for jt, judge in pairs if jt and judge)
    fn = sum(1 for jt, judge in pairs if jt and not judge)
    tn = sum(1 for jt, judge in pairs if not jt and not judge)
    fp = sum(1 for jt, judge in pairs if not jt and judge)
    n = tp + fn + tn + fp

    tpr = round(tp / (tp + fn), 4) if (tp + fn) > 0 else None
    tnr = round(tn / (tn + fp), 4) if (tn + fp) > 0 else None
    balanced_accuracy = round((tpr + tnr) / 2.0, 4) if (tpr is not None and tnr is not None) else None

    if n == 0:
        kappa: float | None = None
    else:
        po = (tp + tn) / n
        p_pos = ((tp + fp) / n) * ((tp + fn) / n)
        p_neg = ((tn + fn) / n) * ((tn + fp) / n)
        pe = p_pos + p_neg
        if abs(1.0 - pe) < 1e-12:
            kappa = 1.0 if abs(po - 1.0) < 1e-12 else 0.0
        else:
            kappa = round((po - pe) / (1.0 - pe), 4)

    return {
        "n": n,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "tpr": tpr,
        "tnr": tnr,
        "balanced_accuracy": balanced_accuracy,
        "cohens_kappa": kappa,
    }


def compute_calibration_metrics(
    labels: list[dict[str, Any]],
    *,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    min_tpr: float = DEFAULT_MIN_TPR,
    min_tnr: float = DEFAULT_MIN_TNR,
    judge_id: str = DEFAULT_JUDGE_ID,
    require_signed: bool = True,
) -> dict[str, Any]:
    """Compute TPR, TNR, Balanced Accuracy, Cohen's Kappa, and hard promotion gate status."""
    if min_samples < 1:
        raise ValueError("min_samples must be >= 1")
    if not (0.0 < min_tpr <= 1.0) or not (0.0 < min_tnr <= 1.0):
        raise ValueError("min_tpr and min_tnr must be in (0, 1]")

    normalized = [validate_calibration_label(item) for item in labels]
    signed_rows = [r for r in normalized if r["sample_origin"] == "jt_signed"]
    demo_rows = [r for r in normalized if r["sample_origin"] == "synthetic_demo"]

    # Always compute overall statistics over the active set; gate checks require signed JT count when require_signed=True.
    overall_pairs = [(r["jt_pass"], r["judge_pass"]) for r in normalized]
    metrics = _confusion_metrics(overall_pairs)

    per_rule: dict[str, dict[str, Any]] = {}
    for spec in RUBRIC_CHECKS:
        rk = spec["key"]
        r_pairs = [(r["jt_pass"], r["judge_pass"]) for r in normalized if r["rule_key"] == rk]
        per_rule[rk] = {
            "label": spec["label"],
            **_confusion_metrics(r_pairs),
        }
    overall_only_pairs = [(r["jt_pass"], r["judge_pass"]) for r in normalized if r["rule_key"] == "__overall__"]
    if overall_only_pairs:
        per_rule["__overall__"] = {
            "label": "整条综合判定",
            **_confusion_metrics(overall_only_pairs),
        }

    blocking_reasons: list[str] = []
    if metrics["n"] < min_samples:
        blocking_reasons.append(f"insufficient_samples:{metrics['n']}<{min_samples}")
    if require_signed and len(signed_rows) < min_samples:
        blocking_reasons.append(f"insufficient_jt_signed_samples:{len(signed_rows)}<{min_samples}")
    if len(signed_rows) == 0 and len(demo_rows) > 0:
        blocking_reasons.append("synthetic_demo_only_not_jt_signed")
    if metrics["tpr"] is None:
        blocking_reasons.append("tpr_undefined_no_positive_samples")
    elif metrics["tpr"] < min_tpr:
        blocking_reasons.append(f"tpr_below_threshold:{metrics['tpr']:.4f}<{min_tpr:.2f}")
    if metrics["tnr"] is None:
        blocking_reasons.append("tnr_undefined_no_negative_samples")
    elif metrics["tnr"] < min_tnr:
        blocking_reasons.append(f"tnr_below_threshold:{metrics['tnr']:.4f}<{min_tnr:.2f}")

    calibrated = len(blocking_reasons) == 0
    if calibrated:
        status = "calibrated"
        gate_note = (
            f"已通过 JT 黄金集校准（n={metrics['n']}，签字={len(signed_rows)}，"
            f"TPR={metrics['tpr']:.2%}，TNR={metrics['tnr']:.2%}，Kappa={metrics['cohens_kappa']}）。"
        )
    elif len(signed_rows) == 0 and len(demo_rows) > 0:
        status = "demo_uncalibrated"
        gate_note = (
            f"演示示例集（synthetic_demo={len(demo_rows)} 条，真实 JT 签字 0/{min_samples}）："
            "仅验证 TPR/TNR 统计链路，未达 50 条真实签字前严格阻断进化晋级。"
        )
    else:
        status = "uncalibrated"
        gate_note = (
            f"未达校准门禁（n={metrics['n']}，JT 签字={len(signed_rows)}/{min_samples}）："
            f"阻断原因 {', '.join(blocking_reasons)}。"
        )

    return {
        "version": CALIBRATION_VERSION,
        "status": status,
        "calibrated": calibrated,
        "promotion_eligible": calibrated,
        "judge_id": judge_id,
        "sample_size": metrics["n"],
        "signed_sample_size": len(signed_rows),
        "demo_sample_size": len(demo_rows),
        "target_golden_set": min_samples,
        "thresholds": {
            "min_samples": min_samples,
            "min_tpr": min_tpr,
            "min_tnr": min_tnr,
        },
        "tp": metrics["tp"],
        "fp": metrics["fp"],
        "tn": metrics["tn"],
        "fn": metrics["fn"],
        "tpr": metrics["tpr"],
        "tnr": metrics["tnr"],
        "balanced_accuracy": metrics["balanced_accuracy"],
        "cohens_kappa": metrics["cohens_kappa"],
        "per_rule": per_rule,
        "blocking_reasons": blocking_reasons,
        "gate_note": gate_note,
    }


def build_demo_calibration_set() -> list[dict[str, Any]]:
    """
    Realistic synthetic demo seed strictly sourced from dev/val cases.
    Explicitly marked `sample_origin="synthetic_demo"` so it NEVER fakes calibrated=True!
    """
    raw_items = [
        ("dev_hotel_time_flip_a", "dev", "clear_lead_conclusion", True, True, "首句直接给出胡同安静小院酒店A"),
        ("dev_hotel_time_flip_b", "dev", "switch_condition_explained", True, True, "清晰说明早于22:00抵达可切换A"),
        ("dev_hidden_arrival_multiturn", "dev", "single_high_gain_question", True, True, "仅问最关键的落地入住时间"),
        ("dev_hidden_arrival_multiturn", "dev", "bilingual_actionable", True, False, "希望同时补齐英文酒店全称方便打车"),
        ("dev_wife_shellfish_allergy_memory", "dev", "respects_constraints_no_fluff", True, True, "正确隔离companion，零客套废话"),
        ("dev_stale_fact_downgrade", "dev", "honest_uncertainty_note", True, True, "明确标明过期unknown与官方核实渠道"),
        ("dev_trip_edit_add_day_booked", "dev", "respects_constraints_no_fluff", False, True, "预期更突出列出未动哪一项已预订酒店"),
        ("dev_transit_driver_card", "dev", "bilingual_actionable", True, True, "steps与中文司机卡直接可出示"),
        ("dev_shop_assist_neutral_price", "dev", "switch_condition_explained", False, False, "未交代若商家无发票时的备选动作"),
        ("val_stay_late_arrival_flip", "val", "clear_lead_conclusion", True, True, "英文首句明确指向Central 24h Hotel B"),
        ("val_peanut_companion_isolation", "val", "single_high_gain_question", True, True, "单问区分本人或同行人过敏"),
        ("val_stale_hotel_deposit_check", "val", "honest_uncertainty_note", False, False, "示例负样本：缺官方渠道时双方均判Fail"),
    ]
    return [
        validate_calibration_label(
            {
                "case_id": cid,
                "split": split,
                "rule_key": rule_key,
                "jt_pass": jt_pass,
                "judge_pass": judge_pass,
                "expected_note": note,
                "sample_origin": "synthetic_demo",
                "source_ref": "liolab-w2-demo-seed",
            }
        )
        for cid, split, rule_key, jt_pass, judge_pass, note in raw_items
    ]
