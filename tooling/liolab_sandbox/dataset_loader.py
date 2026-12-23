"""Three-split dataset loader, anti-leakage deduplication guard, and Sealed Holdout blind wall."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Any

from .schema import SPLITS, sha256_digest

DATASETS_DIR = Path(__file__).parent / "datasets"
SPLIT_FILES = {
    "dev": "dev.v1.json",
    "val": "val.v1.json",
    "sealed_holdout": "sealed_holdout.v1.json",
}
_NORMALIZE_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def _normalize_split(split: str) -> str:
    key = (split or "").strip().lower()
    if key == "holdout":
        return "sealed_holdout"
    if key not in SPLITS:
        raise ValueError(f"Unknown dataset split: {split!r} (expected one of dev, val, holdout, sealed_holdout)")
    return key


def normalize_case_text(case: dict[str, Any]) -> str:
    """Canonical fingerprint string for leakage/duplication detection across splits."""
    parts = [str(turn.get("text", "") if isinstance(turn, dict) else turn) for turn in case.get("turns", ())]
    if case.get("initial_message"):
        parts.insert(0, str(case["initial_message"]))
    joined = " ".join(parts).casefold()
    return _NORMALIZE_RE.sub(" ", joined).strip()


def case_text_hash(case: dict[str, Any]) -> str:
    return sha256_digest(normalize_case_text(case))


def load_split(split: str, datasets_dir: Path | None = None) -> dict[str, Any]:
    """Load one dataset split file and attach its canonical SHA-256 hash."""
    key = _normalize_split(split)
    base = Path(datasets_dir) if datasets_dir is not None else DATASETS_DIR
    path = base / SPLIT_FILES[key]
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("split") != key:
        raise ValueError(f"Split mismatch in {path.name}: expected {key!r}, got {data.get('split')!r}")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"Dataset split {key!r} must contain a non-empty 'cases' list")
    data["dataset_sha256"] = sha256_digest(
        {
            "split": key,
            "version": data.get("version"),
            "cases": [{"id": c["id"], "text_hash": case_text_hash(c)} for c in cases],
        }
    )
    return data


@dataclass(frozen=True)
class SplitIsolationReport:
    passed: bool
    counts: dict[str, int]
    dataset_hashes: dict[str, str]
    duplicate_ids: list[str]
    cross_split_id_leaks: list[dict[str, str]]
    cross_split_text_leaks: list[dict[str, str]]
    pii_warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_PII_PATTERNS = (
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),  # CN mobile number
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),  # CN ID number
)


def _contains_pii_like_text(case: dict[str, Any]) -> bool:
    raw = json.dumps(case, ensure_ascii=False)
    return any(p.search(raw) for p in _PII_PATTERNS)


def verify_split_isolation(datasets_dir: Path | None = None) -> SplitIsolationReport:
    """Verify zero ID/text overlap across dev, val, and sealed_holdout, plus basic zero-PII hygiene."""
    loaded = {split: load_split(split, datasets_dir=datasets_dir) for split in SPLITS}
    seen_ids: dict[str, str] = {}
    seen_hashes: dict[str, tuple[str, str]] = {}
    dup_ids: list[str] = []
    id_leaks: list[dict[str, str]] = []
    text_leaks: list[dict[str, str]] = []
    pii_warnings: list[str] = []

    for split in SPLITS:
        for case in loaded[split]["cases"]:
            cid = case["id"]
            if cid in seen_ids:
                if seen_ids[cid] == split:
                    dup_ids.append(cid)
                else:
                    id_leaks.append({"id": cid, "split_a": seen_ids[cid], "split_b": split})
            else:
                seen_ids[cid] = split

            thash = case_text_hash(case)
            if thash in seen_hashes:
                prev_split, prev_id = seen_hashes[thash]
                if prev_split != split:
                    text_leaks.append(
                        {"text_sha256": thash, "split_a": prev_split, "id_a": prev_id, "split_b": split, "id_b": cid}
                    )
            else:
                seen_hashes[thash] = (split, cid)

            if _contains_pii_like_text(case):
                pii_warnings.append(f"{split}:{cid}")

    passed = not dup_ids and not id_leaks and not text_leaks and not pii_warnings
    return SplitIsolationReport(
        passed=passed,
        counts={split: len(loaded[split]["cases"]) for split in SPLITS},
        dataset_hashes={split: loaded[split]["dataset_sha256"] for split in SPLITS},
        duplicate_ids=sorted(set(dup_ids)),
        cross_split_id_leaks=id_leaks,
        cross_split_text_leaks=text_leaks,
        pii_warnings=pii_warnings,
    )


class SealedHoldoutGuard:
    """Blind wall preventing optimizers or evolution agents from reading sealed holdout prompts or error details."""

    def __init__(self, datasets_dir: Path | None = None):
        self.datasets_dir = datasets_dir

    def read_for_optimizer(self, split: str) -> dict[str, Any]:
        normalized = _normalize_split(split)
        if normalized == "sealed_holdout":
            raise PermissionError(
                "SealedHoldoutGuard: optimizers and evolution loops are strictly forbidden from reading "
                "sealed_holdout prompts, transcripts, or per-case error details. Use summarize_holdout_gate()."
            )
        return load_split(normalized, datasets_dir=self.datasets_dir)


def read_split_for_optimizer(split: str, datasets_dir: Path | None = None) -> dict[str, Any]:
    """Module-level convenience wrapper enforcing SealedHoldoutGuard."""
    return SealedHoldoutGuard(datasets_dir=datasets_dir).read_for_optimizer(split)


def summarize_holdout_gate(
    report: dict[str, Any],
    *,
    isolation: SplitIsolationReport | None = None,
    calibration_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Strip ALL case prompts, transcripts, tool calls, and error details for Sealed Holdout reporting."""
    summary = report["summary"]
    gate_reasons: list[str] = []
    iso_ok = isolation.passed if isolation is not None else bool(report.get("isolation_verified", False))
    if not iso_ok:
        gate_reasons.append("isolation_check_failed")
    if summary["redline_veto_count"] > 0:
        gate_reasons.append(f"redline_veto:{summary['redline_veto_count']}")
    if summary["pass_pow_k"] < 0.8:
        gate_reasons.append(f"pass_pow_k_below_0.8:{summary['pass_pow_k']:.3f}")
    if summary["hard_score"] < 75.0:
        gate_reasons.append(f"hard_score_below_75:{summary['hard_score']:.1f}")

    effective_cal = calibration_meta if calibration_meta is not None else report.get("rubric_meta")
    is_calibrated = bool(
        effective_cal.get("calibrated") and effective_cal.get("promotion_eligible", False)
        if isinstance(effective_cal, dict)
        else summary.get("rubric_calibrated", False)
    )
    if not is_calibrated:
        gate_reasons.append("rubric_uncalibrated_advisory_only")
        if isinstance(effective_cal, dict):
            for reason in effective_cal.get("blocking_reasons") or ():
                if isinstance(reason, str) and reason not in gate_reasons:
                    gate_reasons.append(f"calibration:{reason}")

    # Promotion hard gate ignores uncalibrated rubric warning for engineering pass/fail while strictly blocking promotion_eligible.
    blocking_reasons = [
        r for r in gate_reasons if r != "rubric_uncalibrated_advisory_only" and not r.startswith("calibration:")
    ]
    return {
        "split": "sealed_holdout",
        "blind_mode": True,
        "candidate_id": report["candidate_id"],
        "dataset_sha256": report["dataset_sha256"],
        "leakage_check_passed": iso_ok,
        "case_count": summary["case_count"],
        "passed_count": summary["passed_count"],
        "hybrid_score": summary["hybrid_score"],
        "hard_score": summary["hard_score"],
        "rubric_score": summary["rubric_score"],
        "rubric_calibrated": is_calibrated,
        "pass_pow_k": summary["pass_pow_k"],
        "redline_veto_count": summary["redline_veto_count"],
        "hard_breakdown": dict(summary["hard_breakdown"]),
        "avg_latency_ms": summary["avg_latency_ms"],
        "est_cost_cny": summary["est_cost_cny"],
        "gate_passed": len(blocking_reasons) == 0,
        "promotion_eligible": len(gate_reasons) == 0,
        "gate_reasons": gate_reasons,
    }
