"""Three-split dataset loader, anti-leakage deduplication guard, and Sealed Holdout blind wall."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from typing import Any

from .schema import SPLITS, SUPPORTED_LOCALES, normalize_locale, sha256_digest

DATASETS_DIR = Path(__file__).parent / "datasets"
SPLIT_FILES = {
    "dev": "dev.v1.json",
    "val": "val.v1.json",
    "sealed_holdout": "sealed_holdout.v1.json",
}
_NORMALIZE_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)
_LOCALE_SUFFIXES = tuple(f"_{loc}" for loc in SUPPORTED_LOCALES)


def _case_cluster_and_family(case: dict[str, Any]) -> tuple[str, str]:
    cid = str(case.get("id") or case.get("case_id") or "").strip()
    raw_cluster = str(case.get("cluster_id") or "").strip()
    raw_family = str(case.get("scenario_family") or "").strip()

    def _strip_loc(token: str) -> str:
        for suf in _LOCALE_SUFFIXES:
            if token.endswith(suf) and len(token) > len(suf):
                return token[: -len(suf)]
        return token

    cluster = raw_cluster or raw_family or _strip_loc(cid)
    family = raw_family or raw_cluster or _strip_loc(cid)
    return cluster, family


def _normalize_split_locale(raw: Any) -> str:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return "unknown"
    try:
        return normalize_locale(str(raw))
    except ValueError:
        return "unknown"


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
    cross_split_cluster_leaks: list[dict[str, str]]
    cross_split_family_leaks: list[dict[str, str]]
    cluster_sets: dict[str, list[str]]
    locale_coverage: dict[str, dict[str, int]]
    missing_holdout_locales: list[str]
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


def verify_split_isolation(
    datasets_dir: Path | None = None,
    *,
    require_full_holdout_locales: bool = False,
) -> SplitIsolationReport:
    """Verify zero ID/text/cluster_id/scenario_family overlap across dev, val, and sealed_holdout,
    plus zero-PII hygiene and 8-locale coverage tracking."""
    loaded = {split: load_split(split, datasets_dir=datasets_dir) for split in SPLITS}
    seen_ids: dict[str, str] = {}
    seen_hashes: dict[str, tuple[str, str]] = {}
    seen_clusters: dict[str, str] = {}
    seen_families: dict[str, str] = {}
    dup_ids: list[str] = []
    id_leaks: list[dict[str, str]] = []
    text_leaks: list[dict[str, str]] = []
    cluster_leaks: list[dict[str, str]] = []
    family_leaks: list[dict[str, str]] = []
    cluster_leak_keys: set[tuple[str, str, str]] = set()
    family_leak_keys: set[tuple[str, str, str]] = set()
    cluster_sets: dict[str, set[str]] = {split: set() for split in SPLITS}
    locale_coverage: dict[str, dict[str, int]] = {
        split: {loc: 0 for loc in SUPPORTED_LOCALES}
        for split in SPLITS
    }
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

            cluster_id, family_id = _case_cluster_and_family(case)
            cluster_sets[split].add(cluster_id)
            if cluster_id in seen_clusters and seen_clusters[cluster_id] != split:
                key = (cluster_id, seen_clusters[cluster_id], split)
                if key not in cluster_leak_keys:
                    cluster_leak_keys.add(key)
                    cluster_leaks.append(
                        {"cluster_id": cluster_id, "split_a": seen_clusters[cluster_id], "split_b": split}
                    )
            else:
                seen_clusters[cluster_id] = split

            if family_id in seen_families and seen_families[family_id] != split:
                fkey = (family_id, seen_families[family_id], split)
                if fkey not in family_leak_keys:
                    family_leak_keys.add(fkey)
                    family_leaks.append(
                        {"scenario_family": family_id, "split_a": seen_families[family_id], "split_b": split}
                    )
            else:
                seen_families[family_id] = split

            loc = _normalize_split_locale(case.get("locale"))
            locale_coverage[split][loc] = locale_coverage[split].get(loc, 0) + 1

            if _contains_pii_like_text(case):
                pii_warnings.append(f"{split}:{cid}")

    missing_holdout_locales = [
        loc for loc in SUPPORTED_LOCALES if locale_coverage["sealed_holdout"].get(loc, 0) <= 0
    ]
    passed = (
        not dup_ids
        and not id_leaks
        and not text_leaks
        and not cluster_leaks
        and not family_leaks
        and not pii_warnings
        and (not require_full_holdout_locales or not missing_holdout_locales)
    )
    return SplitIsolationReport(
        passed=passed,
        counts={split: len(loaded[split]["cases"]) for split in SPLITS},
        dataset_hashes={split: loaded[split]["dataset_sha256"] for split in SPLITS},
        duplicate_ids=sorted(set(dup_ids)),
        cross_split_id_leaks=id_leaks,
        cross_split_text_leaks=text_leaks,
        cross_split_cluster_leaks=cluster_leaks,
        cross_split_family_leaks=family_leaks,
        cluster_sets={split: sorted(cluster_sets[split]) for split in SPLITS},
        locale_coverage=locale_coverage,
        missing_holdout_locales=missing_holdout_locales,
        pii_warnings=pii_warnings,
    )


def assert_zero_cluster_overlap(datasets_dir: Path | None = None) -> SplitIsolationReport:
    """Hard assertion verifying `set(dev.clusters) & set(val.clusters) == ∅` and zero overlap with `sealed_holdout`."""
    report = verify_split_isolation(datasets_dir=datasets_dir)
    dev_c = set(report.cluster_sets["dev"])
    val_c = set(report.cluster_sets["val"])
    hold_c = set(report.cluster_sets["sealed_holdout"])
    if dev_c & val_c:
        raise AssertionError(f"dev_val_cluster_overlap:{sorted(dev_c & val_c)}")
    if dev_c & hold_c:
        raise AssertionError(f"dev_holdout_cluster_overlap:{sorted(dev_c & hold_c)}")
    if val_c & hold_c:
        raise AssertionError(f"val_holdout_cluster_overlap:{sorted(val_c & hold_c)}")
    if report.cross_split_cluster_leaks:
        raise AssertionError(f"cross_split_cluster_leaks:{report.cross_split_cluster_leaks}")
    if report.cross_split_family_leaks:
        raise AssertionError(f"cross_split_family_leaks:{report.cross_split_family_leaks}")
    return report


def partition_cases_by_cluster(
    cases: list[dict[str, Any]],
    *,
    ratios: tuple[tuple[str, float], ...] = (("dev", 0.6), ("val", 0.2), ("sealed_holdout", 0.2)),
    seed: str = "liolab-cluster-split.1",
) -> dict[str, list[dict[str, Any]]]:
    """Deterministically split cases strictly by connected `(cluster_id, scenario_family)` groups.

    Guarantees mathematically that `set(dev.clusters) & set(val.clusters) == ∅` and zero intersection
    with `sealed_holdout` across both `cluster_id` and `scenario_family`.
    """
    if not ratios or abs(sum(w for _, w in ratios) - 1.0) > 1e-6 or any(w <= 0.0 for _, w in ratios):
        raise ValueError("ratios must be positive weights summing to 1.0")
    split_names = [name for name, _ in ratios]
    for name in split_names:
        _normalize_split(name)

    parent: dict[str, str] = {}

    def find(key: str) -> str:
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(a: str, b: str) -> None:
        ra, rb = sorted((find(a), find(b)))
        parent[rb] = ra

    case_keys: list[tuple[dict[str, Any], str, str]] = []
    for case in cases:
        cl, fam = _case_cluster_and_family(case)
        k_cl = f"cluster:{cl}"
        k_fam = f"family:{fam}"
        find(k_cl)
        find(k_fam)
        union(k_cl, k_fam)
        case_keys.append((case, k_cl, k_fam))

    comp_members: dict[str, set[str]] = {}
    for _, k_cl, k_fam in case_keys:
        root = find(k_cl)
        comp_members.setdefault(root, set()).update((k_cl, k_fam))

    # Deterministic cumulative thresholds in [0, 10000).
    thresholds: list[tuple[int, str]] = []
    acc = 0.0
    for name, weight in ratios:
        acc += weight
        thresholds.append((min(10000, int(round(acc * 10000))), name))
    thresholds[-1] = (10000, ratios[-1][0])

    out: dict[str, list[dict[str, Any]]] = {name: [] for name in split_names}
    comp_split: dict[str, str] = {}
    for root, members in sorted(comp_members.items()):
        comp_sig = sha256_digest({"seed": seed, "members": sorted(members)})
        bucket = int(comp_sig[:12], 16) % 10000
        chosen = split_names[-1]
        for limit, name in thresholds:
            if bucket < limit:
                chosen = name
                break
        comp_split[root] = chosen

    for case, k_cl, _ in case_keys:
        out[comp_split[find(k_cl)]].append(case)

    # Hard self-verification invariant before returning.
    seen_c: dict[str, str] = {}
    seen_f: dict[str, str] = {}
    for split_name, rows in out.items():
        for row in rows:
            cl, fam = _case_cluster_and_family(row)
            if cl in seen_c and seen_c[cl] != split_name:
                raise AssertionError(f"partition_cluster_overlap:{cl}")
            if fam in seen_f and seen_f[fam] != split_name:
                raise AssertionError(f"partition_family_overlap:{fam}")
            seen_c[cl] = split_name
            seen_f[fam] = split_name
    return out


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
