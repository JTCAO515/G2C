"""JT golden calibration set engine: TPR / TNR, Judgy bias correction, exact McNemar, and cluster-paired bootstrap."""

from __future__ import annotations

from datetime import date, datetime
import math
import random
import re
from typing import Any

from .schema import CALIBRATION_TARGET_SAMPLES, RUBRIC_CHECKS, sha256_digest

CALIBRATION_VERSION = "liolab-calibration.2"
DEFAULT_JUDGE_ID = "deterministic-rubric-contract-v1"
DEFAULT_MIN_SAMPLES = CALIBRATION_TARGET_SAMPLES
DEFAULT_MIN_TPR = 0.85
DEFAULT_MIN_TNR = 0.85
DEFAULT_JUDGY_MIN_POS = 10
DEFAULT_JUDGY_MIN_NEG = 10
MIN_YOUDEN_J = 0.05

_Z_TABLE = {
    0.90: 1.6448536269514722,
    0.95: 1.959963984540054,
    0.99: 2.5758293035489004,
}

ALLOWED_CALIBRATION_SPLITS = ("dev", "val")
VALID_RULE_KEYS = frozenset(["__overall__"] + [item["key"] for item in RUBRIC_CHECKS])
VALID_ORIGINS = frozenset(["jt_signed", "synthetic_demo", "unspecified"])
_FORBIDDEN_SIGNER_TOKENS = frozenset({
    "synthetic",
    "synthetic_demo",
    "auto",
    "bot",
    "llm",
    "demo",
    "unknown",
    "none",
    "null",
    "unspecified",
    "fake",
    "mock",
})
_FORBIDDEN_SIGNATURE_REF_TOKENS = ("synthetic", "demo-seed", "demo_seed", "fake", "mock")
_NON_HUMAN_STEM_RE = re.compile(
    r"(?:^|[\s_\-.:/])(?:synthetic|demo|auto|bot|llm|fake|mock|unknown|unspecified)(?:[0-9]+)?(?:$|[\s_\-.:/])",
    re.I,
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_iso_signed_at(raw_value: Any) -> str:
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise ValueError("missing_jt_signature_metadata:signed_at")
    text = raw_value.strip()
    if _ISO_DATE_RE.fullmatch(text):
        try:
            date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"invalid_jt_signature_metadata:signed_at={text!r}") from exc
        return text
    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_text)
    except ValueError as exc:
        raise ValueError(f"invalid_jt_signature_metadata:signed_at={text!r}") from exc
    if dt.tzinfo is None:
        raise ValueError("invalid_jt_signature_metadata:signed_at_requires_timezone_or_date")
    return text


def _has_non_human_stem(value: str) -> bool:
    lowered = value.casefold()
    return (
        lowered in _FORBIDDEN_SIGNER_TOKENS
        or bool(_NON_HUMAN_STEM_RE.search(lowered))
        or any(tok in lowered for tok in _FORBIDDEN_SIGNATURE_REF_TOKENS)
    )


def _validate_jt_signature_metadata(raw: dict[str, Any]) -> tuple[str, str, str]:
    """Fail-closed validation of mandatory human sign-off metadata for `sample_origin == 'jt_signed'`."""
    raw_by = raw.get("signed_by")
    if not isinstance(raw_by, str) or not raw_by.strip():
        raise ValueError("missing_jt_signature_metadata:signed_by")
    signed_by = raw_by.strip()
    if len(signed_by) < 2 or len(signed_by) > 80:
        raise ValueError("invalid_jt_signature_metadata:signed_by_length")
    if _has_non_human_stem(signed_by):
        raise ValueError(f"invalid_jt_signature_metadata:non_human_signed_by={signed_by!r}")

    signed_at = _validate_iso_signed_at(raw.get("signed_at"))

    raw_ref = raw.get("signature_ref")
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        raise ValueError("missing_jt_signature_metadata:signature_ref")
    signature_ref = raw_ref.strip()
    if len(signature_ref) < 4 or len(signature_ref) > 120:
        raise ValueError("invalid_jt_signature_metadata:signature_ref_length")
    if _has_non_human_stem(signature_ref):
        raise ValueError(f"invalid_jt_signature_metadata:non_human_signature_ref={signature_ref!r}")

    return signed_by, signed_at, signature_ref


def _assert_split_allowed(split: str) -> str:
    norm = (split or "").strip().lower()
    if norm in ("sealed_holdout", "holdout"):
        raise PermissionError(
            "SealedHoldoutGuard: sealed_holdout cases are strictly forbidden in the calibration set."
        )
    if norm not in ALLOWED_CALIBRATION_SPLITS:
        raise ValueError(f"Invalid calibration split {split!r}; expected one of {ALLOWED_CALIBRATION_SPLITS}")
    return norm


def validate_calibration_label(raw: dict[str, Any], *, strict_origin: bool = False) -> dict[str, Any]:
    """Validate and normalize one binary JT-vs-Judge calibration label record (Fail-Closed).

    Security invariant (Bug 1 / P0):
    - Missing or blank `sample_origin` NEVER defaults to `"jt_signed"`. It either raises `ValueError`
      (when `strict_origin=True`) or classifies as non-promotable `"unspecified"` (never counted toward
      `signed_sample_size` and never eligible to unlock promotion).
    - Any record claiming `sample_origin == "jt_signed"` MUST provide valid human signature metadata:
      `signed_by`, `signed_at`, and `signature_ref`.
    """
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

    raw_origin = raw.get("sample_origin")
    if raw_origin is None or (isinstance(raw_origin, str) and not raw_origin.strip()):
        if strict_origin:
            raise ValueError("sample_origin_required: sample_origin is required and never defaults to 'jt_signed'")
        sample_origin = "unspecified"
    else:
        if not isinstance(raw_origin, str):
            raise ValueError(f"sample_origin must be a string in {sorted(VALID_ORIGINS)}")
        sample_origin = raw_origin.strip()
        if sample_origin not in VALID_ORIGINS:
            raise ValueError(f"sample_origin must be one of {sorted(VALID_ORIGINS)}")

    signed_by: str | None = None
    signed_at: str | None = None
    signature_ref: str | None = None
    if sample_origin == "jt_signed":
        signed_by, signed_at, signature_ref = _validate_jt_signature_metadata(raw)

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
        "signed_by": signed_by,
        "signed_at": signed_at,
        "signature_ref": signature_ref,
        "source_ref": str(raw["source_ref"]).strip()[:120] if raw.get("source_ref") else None,
    }


def _confusion_metrics_with_raw(pairs: list[tuple[bool, bool]]) -> tuple[dict[str, Any], float | None, float | None]:
    tp = sum(1 for jt, judge in pairs if jt and judge)
    fn = sum(1 for jt, judge in pairs if jt and not judge)
    tn = sum(1 for jt, judge in pairs if not jt and not judge)
    fp = sum(1 for jt, judge in pairs if not jt and judge)
    n = tp + fn + tn + fp

    raw_tpr = tp / (tp + fn) if (tp + fn) > 0 else None
    raw_tnr = tn / (tn + fp) if (tn + fp) > 0 else None
    tpr = round(raw_tpr, 4) if raw_tpr is not None else None
    tnr = round(raw_tnr, 4) if raw_tnr is not None else None
    balanced_accuracy = (
        round((raw_tpr + raw_tnr) / 2.0, 4) if (raw_tpr is not None and raw_tnr is not None) else None
    )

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

    return (
        {
            "n": n,
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "tpr": tpr,
            "tnr": tnr,
            "balanced_accuracy": balanced_accuracy,
            "cohens_kappa": kappa,
        },
        raw_tpr,
        raw_tnr,
    )


def _confusion_metrics(pairs: list[tuple[bool, bool]]) -> dict[str, Any]:
    metrics, _, _ = _confusion_metrics_with_raw(pairs)
    return metrics


def _format_threshold_value(raw_value: float, rounded_value: float, threshold: float) -> str:
    return f"{raw_value:.6f}" if rounded_value >= threshold else f"{rounded_value:.4f}"


def _log_binom_prob(n: int, k: int) -> float:
    """Numerically stable exact Binomial(n, 0.5) probability mass using lgamma."""
    return math.exp(
        math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) - n * math.log(2.0)
    )


def _is_prob(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and 0.0 <= float(value) <= 1.0
    )


def _safe_round4(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        return round(float(value), 4)
    return None


def judgy_bias_correction(
    p_obs: float | None,
    n_obs: int,
    tpr: float | None,
    tnr: float | None,
    n_pos_cal: int,
    n_neg_cal: int,
    *,
    min_pos: int = DEFAULT_JUDGY_MIN_POS,
    min_neg: int = DEFAULT_JUDGY_MIN_NEG,
    min_youden_j: float = MIN_YOUDEN_J,
    confidence: float = 0.95,
) -> dict[str, Any]:
    """Judgy / Rogan-Gladen bias correction: theta_hat = (p_obs + TNR - 1) / (TPR + TNR - 1).

    Gracefully degrades when inputs are non-finite / out of [0, 1], calibration positives/negatives
    are below threshold, or Youden J (TPR + TNR - 1) is non-positive or weakly informative.
    """
    z = _Z_TABLE.get(confidence)
    if z is None:
        raise ValueError(f"Unsupported confidence level {confidence!r}; expected one of {sorted(_Z_TABLE)}")
    raw_counts = {
        "p_obs": _safe_round4(p_obs),
        "n_obs": int(n_obs),
        "tpr": _safe_round4(tpr),
        "tnr": _safe_round4(tnr),
        "n_pos_cal": int(n_pos_cal),
        "n_neg_cal": int(n_neg_cal),
        "min_pos_required": int(min_pos),
        "min_neg_required": int(min_neg),
        "confidence": confidence,
    }
    if n_obs <= 0 or p_obs is None or n_pos_cal < min_pos or n_neg_cal < min_neg or tpr is None or tnr is None:
        return {
            **raw_counts,
            "status": "insufficient_calibration_samples",
            "theta_hat": None,
            "raw_theta_hat": None,
            "clipped": False,
            "ci_low": None,
            "ci_high": None,
            "se": None,
        }
    if not (_is_prob(p_obs) and _is_prob(tpr) and _is_prob(tnr)):
        return {
            **raw_counts,
            "status": "invalid_inputs",
            "theta_hat": None,
            "raw_theta_hat": None,
            "clipped": False,
            "ci_low": None,
            "ci_high": None,
            "se": None,
        }
    p_val = float(p_obs)
    tpr_val = float(tpr)
    tnr_val = float(tnr)
    denom = tpr_val + tnr_val - 1.0
    if not math.isfinite(denom) or denom <= 0.0:
        return {
            **raw_counts,
            "status": "degenerate_judge_youden_non_positive",
            "theta_hat": None,
            "raw_theta_hat": None,
            "clipped": False,
            "ci_low": None,
            "ci_high": None,
            "se": None,
        }
    if denom < min_youden_j:
        return {
            **raw_counts,
            "status": "degenerate_judge_youden_weak",
            "theta_hat": None,
            "raw_theta_hat": None,
            "clipped": False,
            "ci_low": None,
            "ci_high": None,
            "se": None,
        }
    raw_theta = (p_val + tnr_val - 1.0) / denom
    theta_hat = max(0.0, min(1.0, raw_theta))
    clipped = theta_hat != raw_theta

    # Delta-method variance combining eval sampling variance and TPR/TNR calibration variances.
    var_p = p_val * (1.0 - p_val) / max(1, n_obs)
    var_tpr = tpr_val * (1.0 - tpr_val) / max(1, n_pos_cal)
    var_tnr = tnr_val * (1.0 - tnr_val) / max(1, n_neg_cal)
    var_theta = (var_p + (theta_hat ** 2) * var_tpr + ((1.0 - theta_hat) ** 2) * var_tnr) / (denom ** 2)
    se = math.sqrt(max(0.0, var_theta))
    ci_low = max(0.0, theta_hat - z * se)
    ci_high = min(1.0, theta_hat + z * se)
    return {
        **raw_counts,
        "status": "ok",
        "theta_hat": round(theta_hat, 4),
        "raw_theta_hat": round(raw_theta, 4),
        "clipped": clipped,
        "se": round(se, 4),
        "ci_low": round(ci_low, 4),
        "ci_high": round(ci_high, 4),
    }


def exact_paired_mcnemar(
    pairs_a_b: list[tuple[bool, bool]],
    *,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Exact two-sided paired McNemar test using Binomial(n01 + n10, 0.5) (zero external deps)."""
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    n11 = sum(1 for a, b in pairs_a_b if a and b)
    n10 = sum(1 for a, b in pairs_a_b if a and not b)
    n01 = sum(1 for a, b in pairs_a_b if (not a) and b)
    n00 = sum(1 for a, b in pairs_a_b if (not a) and (not b))
    n = n11 + n10 + n01 + n00
    disc = n01 + n10
    if n == 0:
        return {
            "method": "exact_binomial_two_sided",
            "status": "insufficient_pairs",
            "n_pairs": 0,
            "n11": 0,
            "n10": 0,
            "n01": 0,
            "n00": 0,
            "discordant": 0,
            "rate_a": None,
            "rate_b": None,
            "rate_diff": None,
            "odds_ratio": None,
            "p_value": None,
            "alpha": alpha,
            "significant": False,
        }
    rate_a = (n11 + n10) / n
    rate_b = (n11 + n01) / n
    if disc == 0:
        p_value = 1.0
        odds_ratio: float | None = None
    else:
        k = min(n01, n10)
        p_one = sum(_log_binom_prob(disc, i) for i in range(0, k + 1))
        p_value = min(1.0, 2.0 * p_one)
        odds_ratio = round(n01 / n10, 4) if n10 > 0 else None
    return {
        "method": "exact_binomial_two_sided",
        "status": "ok",
        "n_pairs": n,
        "n11": n11,
        "n10": n10,
        "n01": n01,
        "n00": n00,
        "discordant": disc,
        "rate_a": round(rate_a, 4),
        "rate_b": round(rate_b, 4),
        "rate_diff": round(rate_b - rate_a, 4),
        "odds_ratio": odds_ratio,
        "p_value": round(p_value, 6),
        "alpha": alpha,
        "significant": p_value < alpha,
    }


def cluster_paired_bootstrap(
    observations: list[dict[str, Any]],
    *,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 7,
) -> dict[str, Any]:
    """Paired cluster bootstrap resampling at `cluster_id` / `scenario_family` level.

    Prevents treating 7 language variants of the same scenario family as 7 independent samples.
    Each observation must have numeric `a`, `b`, and a cluster key (`cluster_id` or `scenario_family`).
    """
    if n_resamples < 100:
        raise ValueError("n_resamples must be >= 100")
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must be in (0, 1)")

    clusters: dict[str, list[float]] = {}
    for row in observations:
        cid = str(row.get("cluster_id") or row.get("scenario_family") or "").strip()
        if not cid:
            raise ValueError("Each observation requires cluster_id or scenario_family")
        a_val = row.get("a")
        b_val = row.get("b")
        if a_val is None or b_val is None:
            continue
        if isinstance(a_val, bool) or isinstance(b_val, bool):
            raise ValueError("Bootstrap values must be numeric, not booleans")
        fa = float(a_val)
        fb = float(b_val)
        if not (math.isfinite(fa) and math.isfinite(fb)):
            continue
        clusters.setdefault(cid, []).append(fb - fa)

    all_diffs = [d for diffs in clusters.values() for d in diffs]
    n_obs = len(all_diffs)
    cluster_keys = sorted(clusters.keys())
    n_clusters = len(cluster_keys)
    observed = (sum(all_diffs) / n_obs) if n_obs > 0 else None

    if n_clusters < 2 or observed is None:
        return {
            "method": "cluster_paired_bootstrap",
            "status": "insufficient_clusters",
            "cluster_count": n_clusters,
            "observation_count": n_obs,
            "observed_diff": round(observed, 6) if observed is not None else None,
            "ci_low": None,
            "ci_high": None,
            "p_value_two_sided": None,
            "confidence": confidence,
            "n_resamples": n_resamples,
            "seed": seed,
            "significant": False,
        }

    rng = random.Random(seed)
    boot_means: list[float] = []
    for _ in range(n_resamples):
        total = 0.0
        count = 0
        for _ in range(n_clusters):
            chosen = clusters[cluster_keys[rng.randrange(n_clusters)]]
            total += sum(chosen)
            count += len(chosen)
        boot_means.append(total / count)

    boot_means.sort()
    alpha = 1.0 - confidence
    lo_idx = max(0, min(n_resamples - 1, int(math.floor((alpha / 2.0) * n_resamples))))
    hi_idx = max(0, min(n_resamples - 1, int(math.ceil((1.0 - alpha / 2.0) * n_resamples)) - 1))
    ci_low = boot_means[lo_idx]
    ci_high = boot_means[hi_idx]
    # Two-sided bootstrap sign p-value: 2 * min(P(diff <= 0), P(diff >= 0)).
    le_zero = sum(1 for m in boot_means if m <= 0.0) / n_resamples
    ge_zero = sum(1 for m in boot_means if m >= 0.0) / n_resamples
    p_two = min(1.0, 2.0 * min(le_zero, ge_zero))
    return {
        "method": "cluster_paired_bootstrap",
        "status": "ok",
        "cluster_count": n_clusters,
        "observation_count": n_obs,
        "observed_diff": round(observed, 6),
        "ci_low": round(ci_low, 6),
        "ci_high": round(ci_high, 6),
        "p_value_two_sided": round(p_two, 6),
        "confidence": confidence,
        "n_resamples": n_resamples,
        "seed": seed,
        "significant": (ci_low > 0.0 or ci_high < 0.0),
    }


def _infer_cluster_id(case_row: dict[str, Any]) -> str:
    cid = str(case_row.get("case_id") or case_row.get("id") or "").strip()
    explicit = str(case_row.get("cluster_id") or case_row.get("scenario_family") or "").strip()
    target = explicit if (explicit and explicit != cid) else (explicit or cid)
    # Collapse trailing locale suffixes like _zh/_en/_ja/_ko/_fr/_es/_ru/_de when explicit is absent or equals case_id.
    if not explicit or explicit == cid:
        for suf in ("_zh", "_en", "_ja", "_ko", "_fr", "_es", "_ru", "_de"):
            if target.endswith(suf) and len(target) > len(suf):
                return target[: -len(suf)]
    return target or str(case_row.get("scenario") or "default")


def compare_runs_paired(
    run_a: dict[str, Any],
    run_b: dict[str, Any],
    *,
    n_resamples: int = 2000,
    seed: int = 7,
) -> dict[str, Any]:
    """Compare two version runs using exact paired McNemar (binary) and cluster bootstrap (continuous)."""
    cases_a = {c["case_id"]: c for c in run_a.get("cases", ())}
    cases_b = {c["case_id"]: c for c in run_b.get("cases", ())}
    common_ids = sorted(set(cases_a.keys()) & set(cases_b.keys()))

    binary_pairs: list[tuple[bool, bool]] = []
    metric_obs: dict[str, list[dict[str, Any]]] = {
        "hard_score": [],
        "rubric_score": [],
        "latency_ms": [],
        "time_to_first_useful_content_ms": [],
        "est_cost_cny": [],
    }
    for cid in common_ids:
        ca, cb = cases_a[cid], cases_b[cid]
        va, vb = ca.get("verdict"), cb.get("verdict")
        # Exclude UNKNOWN / UNRUN from paired binary pass McNemar comparison.
        if va not in ("UNKNOWN", "UNRUN") and vb not in ("UNKNOWN", "UNRUN"):
            binary_pairs.append((bool(ca.get("passed")), bool(cb.get("passed"))))
        cluster_id = _infer_cluster_id(cb)
        for mkey in metric_obs:
            metric_obs[mkey].append({
                "cluster_id": cluster_id,
                "a": ca.get(mkey),
                "b": cb.get(mkey),
            })

    return {
        "baseline_run_id": run_a.get("run_id"),
        "candidate_run_id": run_b.get("run_id"),
        "matched_cases": len(common_ids),
        "pass_rate_mcnemar": exact_paired_mcnemar(binary_pairs),
        "metrics_cluster_bootstrap": {
            key: cluster_paired_bootstrap(obs, n_resamples=n_resamples, seed=seed)
            for key, obs in metric_obs.items()
        },
    }


def compute_calibration_metrics(
    labels: list[dict[str, Any]],
    *,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    min_tpr: float = DEFAULT_MIN_TPR,
    min_tnr: float = DEFAULT_MIN_TNR,
    judge_id: str = DEFAULT_JUDGE_ID,
    require_signed: bool = True,
    eval_p_obs: float | None = None,
    eval_n_obs: int | None = None,
) -> dict[str, Any]:
    """Compute TPR, TNR, Balanced Accuracy, Cohen's Kappa, and hard promotion gate status."""
    if min_samples < 1:
        raise ValueError("min_samples must be >= 1")
    if not (0.0 < min_tpr <= 1.0) or not (0.0 < min_tnr <= 1.0):
        raise ValueError("min_tpr and min_tnr must be in (0, 1]")

    normalized = [validate_calibration_label(item) for item in labels]
    signed_rows = [
        r
        for r in normalized
        if r["sample_origin"] == "jt_signed"
        and bool(r.get("signed_by"))
        and bool(r.get("signed_at"))
        and bool(r.get("signature_ref"))
    ]
    demo_rows = [r for r in normalized if r["sample_origin"] == "synthetic_demo"]
    unspecified_rows = [r for r in normalized if r["sample_origin"] == "unspecified"]

    # Fail-closed: `unspecified` records NEVER enter active promotion metrics or `signed_sample_size`.
    # When require_signed=True and signed rows exist, strictly isolate metrics and gate checks to signed_rows.
    # Show synthetic_demo statistics only when zero signed rows exist, keeping demo_uncalibrated and gate blocked.
    if require_signed:
        active_rows = signed_rows if signed_rows else demo_rows
    else:
        eligible_non_unspecified = [r for r in normalized if r["sample_origin"] != "unspecified"]
        active_rows = eligible_non_unspecified if signed_rows or not demo_rows else demo_rows
    excluded_demo_count = len(demo_rows) if (require_signed and signed_rows and demo_rows) else 0
    excluded_unspecified_count = len(unspecified_rows)

    overall_pairs = [(r["jt_pass"], r["judge_pass"]) for r in active_rows]
    metrics, raw_tpr, raw_tnr = _confusion_metrics_with_raw(overall_pairs)
    n_pos_cal = metrics["tp"] + metrics["fn"]
    n_neg_cal = metrics["tn"] + metrics["fp"]
    if eval_p_obs is not None and eval_n_obs is not None and eval_n_obs > 0:
        judgy = judgy_bias_correction(
            eval_p_obs,
            eval_n_obs,
            raw_tpr,
            raw_tnr,
            n_pos_cal,
            n_neg_cal,
        )
    else:
        # Never plug in-sample calibration p_obs into Judgy (algebraically collapses to n_pos/n and violates independence).
        judgy = {
            "p_obs": None,
            "n_obs": 0,
            "tpr": _safe_round4(raw_tpr),
            "tnr": _safe_round4(raw_tnr),
            "n_pos_cal": int(n_pos_cal),
            "n_neg_cal": int(n_neg_cal),
            "min_pos_required": int(DEFAULT_JUDGY_MIN_POS),
            "min_neg_required": int(DEFAULT_JUDGY_MIN_NEG),
            "confidence": 0.95,
            "status": "awaiting_independent_eval_set",
            "theta_hat": None,
            "raw_theta_hat": None,
            "clipped": False,
            "ci_low": None,
            "ci_high": None,
            "se": None,
        }

    per_rule: dict[str, dict[str, Any]] = {}
    for spec in RUBRIC_CHECKS:
        rk = spec["key"]
        r_pairs = [(r["jt_pass"], r["judge_pass"]) for r in active_rows if r["rule_key"] == rk]
        per_rule[rk] = {
            "label": spec["label"],
            **_confusion_metrics(r_pairs),
        }
    overall_only_pairs = [(r["jt_pass"], r["judge_pass"]) for r in active_rows if r["rule_key"] == "__overall__"]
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
    if len(unspecified_rows) > 0 and len(signed_rows) < min_samples:
        blocking_reasons.append(f"unspecified_sample_origin_blocked:{len(unspecified_rows)}")
    if len(signed_rows) == 0 and len(demo_rows) > 0:
        blocking_reasons.append("synthetic_demo_only_not_jt_signed")
    if raw_tpr is None or metrics["tpr"] is None:
        blocking_reasons.append("tpr_undefined_no_positive_samples")
    elif raw_tpr < min_tpr:
        blocking_reasons.append(
            f"tpr_below_threshold:{_format_threshold_value(raw_tpr, metrics['tpr'], min_tpr)}<{min_tpr:.2f}"
        )
    if raw_tnr is None or metrics["tnr"] is None:
        blocking_reasons.append("tnr_undefined_no_negative_samples")
    elif raw_tnr < min_tnr:
        blocking_reasons.append(
            f"tnr_below_threshold:{_format_threshold_value(raw_tnr, metrics['tnr'], min_tnr)}<{min_tnr:.2f}"
        )

    demo_only = len(signed_rows) == 0 and len(demo_rows) > 0 and len(unspecified_rows) == 0
    calibrated = (len(blocking_reasons) == 0) and not demo_only
    excluded_parts: list[str] = []
    if excluded_demo_count > 0:
        excluded_parts.append(f"synthetic_demo={excluded_demo_count}")
    if excluded_unspecified_count > 0:
        excluded_parts.append(f"unspecified={excluded_unspecified_count}")
    excluded_note = f"（已排除 {', '.join(excluded_parts)} 条）" if excluded_parts else ""
    if calibrated:
        status = "calibrated"
        gate_note = (
            f"已通过 JT 黄金集校准（n={metrics['n']}，签字={len(signed_rows)}，"
            f"TPR={metrics['tpr']:.2%}，TNR={metrics['tnr']:.2%}，Kappa={metrics['cohens_kappa']}）{excluded_note}。"
        )
    elif demo_only:
        status = "demo_uncalibrated"
        gate_note = (
            f"演示示例集（synthetic_demo={len(demo_rows)} 条，真实 JT 签字 0/{min_samples}）："
            "仅验证 TPR/TNR 统计链路，未达 50 条真实签字前严格阻断进化晋级。"
        )
    else:
        status = "uncalibrated"
        gate_note = (
            f"未达校准门禁（n={metrics['n']}，JT 签字={len(signed_rows)}/{min_samples}）{excluded_note}："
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
        "unspecified_sample_size": len(unspecified_rows),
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
        "judgy_correction": judgy,
        "per_rule": per_rule,
        "blocking_reasons": blocking_reasons,
        "gate_note": gate_note,
    }


def _hypergeom_pmf(N_h: int, M_h: int, n_h: int, x: int) -> float:
    if x < 0 or x > n_h or x > M_h or (n_h - x) > (N_h - M_h):
        return 0.0
    return (math.comb(M_h, x) * math.comb(N_h - M_h, n_h - x)) / math.comb(N_h, n_h)


def _hypergeom_exact_bounds(N_h: int, n_h: int, x_h: int, alpha_layer: float) -> tuple[int, int]:
    """Two-sided finite-population Clopper-Pearson style exact inversion over M_h in [x_h, N_h-(n_h-x_h)]."""
    if n_h == N_h:
        return x_h, x_h
    lo_m = x_h
    hi_m = N_h - (n_h - x_h)
    valid: list[int] = []
    half = alpha_layer / 2.0
    for M_h in range(lo_m, hi_m + 1):
        p_le = sum(_hypergeom_pmf(N_h, M_h, n_h, k) for k in range(0, x_h + 1))
        p_ge = sum(_hypergeom_pmf(N_h, M_h, n_h, k) for k in range(x_h, n_h + 1))
        if p_le >= half - 1e-12 and p_ge >= half - 1e-12:
            valid.append(M_h)
    if not valid:
        return lo_m, hi_m
    return min(valid), max(valid)


def _require_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def compute_stratified_ht_audit(
    *,
    N_pass: int,
    N_fail: int,
    n_pass: int,
    n_fail: int,
    x_pass: int,
    x_fail: int,
    alpha: float = 0.05,
    min_youden_j: float = 0.60,
) -> dict[str, Any]:
    """Direct Stratified Horvitz-Thompson audit on Judge-stratified RC samples (Opus §4 / GPT §4).

    Replaces circular/biased Rogan-Gladen substitution on Judge-stratified samples:
    - True pass rate: theta_HT = W_p * (x_p/n_p) + W_f * (x_f/n_f) (design-unbiased).
    - Exact finite-population unbiased design variance with FPC (census stratum contributes 0).
    - Conservative exact Hypergeometric + Bonferroni 95% CI on finite population total M_p + M_f.
    - Bayes-inverted Sensitivity (Se), Specificity (Sp), and Youden's J from the weighted confusion matrix.
    """
    N_pass = _require_int("N_pass", N_pass)
    N_fail = _require_int("N_fail", N_fail)
    n_pass = _require_int("n_pass", n_pass)
    n_fail = _require_int("n_fail", n_fail)
    x_pass = _require_int("x_pass", x_pass)
    x_fail = _require_int("x_fail", x_fail)
    if N_pass < 0 or N_fail < 0 or (N_pass + N_fail) <= 0:
        raise ValueError("N_pass + N_fail must be positive")
    if not (0 <= n_pass <= N_pass) or not (0 <= n_fail <= N_fail):
        raise ValueError("stratum sample sizes must satisfy 0 <= n_h <= N_h")
    if not (0 <= x_pass <= n_pass) or not (0 <= x_fail <= n_fail):
        raise ValueError("stratum true-pass counts must satisfy 0 <= x_h <= n_h")
    if not (isinstance(alpha, (int, float)) and not isinstance(alpha, bool) and math.isfinite(alpha) and 0.0 < alpha < 1.0):
        raise ValueError("alpha must be strictly between 0 and 1")
    if not (isinstance(min_youden_j, (int, float)) and not isinstance(min_youden_j, bool) and math.isfinite(min_youden_j)):
        raise ValueError("min_youden_j must be a finite number")
    if (N_pass > 0 and n_pass == 0) or (N_fail > 0 and n_fail == 0):
        raise ValueError("every non-empty stratum requires n_h >= 1 for unbiased Horvitz-Thompson estimation")

    N = N_pass + N_fail
    W_p = N_pass / N
    W_f = N_fail / N
    p_p = (x_pass / n_pass) if n_pass > 0 else 0.0
    p_f = (x_fail / n_fail) if n_fail > 0 else 0.0
    theta_ht = W_p * p_p + W_f * p_f

    def _stratum_var(W_h: float, N_h: int, n_h: int, p_h: float) -> float | None:
        if N_h == 0 or n_h == N_h:
            return 0.0
        if n_h < 2:
            return None
        return (W_h ** 2) * (1.0 - n_h / N_h) * (p_h * (1.0 - p_h) / (n_h - 1))

    vp = _stratum_var(W_p, N_pass, n_pass, p_p)
    vf = _stratum_var(W_f, N_fail, n_fail, p_f)
    se_ht = math.sqrt(max(0.0, vp + vf)) if (vp is not None and vf is not None) else None

    non_census = int(0 < n_pass < N_pass) + int(0 < n_fail < N_fail)
    alpha_layer = alpha / max(non_census, 1)
    L_p, U_p = (0, 0) if N_pass == 0 else _hypergeom_exact_bounds(N_pass, n_pass, x_pass, alpha_layer)
    L_f, U_f = (0, 0) if N_fail == 0 else _hypergeom_exact_bounds(N_fail, n_fail, x_fail, alpha_layer)
    ci_low_exact = (L_p + L_f) / N
    ci_high_exact = (U_p + U_f) / N

    # Weighted confusion matrix (strictly inverse-probability weighted)
    tp = N_pass * p_p
    fp = N_pass * (1.0 - p_p)
    fn = N_fail * p_f
    tn = N_fail * (1.0 - p_f)
    se_judge = (tp / (tp + fn)) if (tp + fn) > 0 else None
    sp_judge = (tn / (tn + fp)) if (tn + fp) > 0 else None
    youden_j = (se_judge + sp_judge - 1.0) if (se_judge is not None and sp_judge is not None) else None
    judge_acc = (tp + tn) / N

    # J(M_p, M_f) is monotonically non-decreasing in M_p and non-increasing in M_f on 0 < M_p + M_f < N,
    # so the exact extrema over [L_p, U_p] x [L_f, U_f] occur in O(1) at corners (or adjacent interior points
    # when a corner hits the degenerate boundary (0, 0) or (N_pass, N_fail)).
    j_vals: list[float] = []
    for M_p, M_f in (
        (L_p, U_f),
        (U_p, L_f),
        (L_p + 1, U_f),
        (L_p, U_f - 1),
        (U_p - 1, L_f),
        (U_p, L_f + 1),
    ):
        if L_p <= M_p <= U_p and L_f <= M_f <= U_f:
            tot_pos = M_p + M_f
            tot_neg = N - tot_pos
            if tot_pos > 0 and tot_neg > 0:
                j_vals.append((M_p / tot_pos) + ((N_fail - M_f) / tot_neg) - 1.0)
    j_ci_low = min(j_vals) if j_vals else None
    j_ci_high = max(j_vals) if j_vals else None

    if youden_j is None:
        judge_gate = "insufficient_evidence"
    elif youden_j < min_youden_j:
        judge_gate = "fail"
    elif j_ci_low is not None and j_ci_low < min_youden_j:
        judge_gate = "insufficient_evidence"
    else:
        judge_gate = "pass"

    return {
        "method": "stratified_horvitz_thompson",
        "N": N,
        "N_pass": N_pass,
        "N_fail": N_fail,
        "n_pass": n_pass,
        "n_fail": n_fail,
        "x_pass": x_pass,
        "x_fail": x_fail,
        "theta_hat": round(theta_ht, 6),
        "se_hat": round(se_ht, 6) if se_ht is not None else None,
        "ci_exact_low": round(ci_low_exact, 6),
        "ci_exact_high": round(ci_high_exact, 6),
        "ppv": round(p_p, 6) if n_pass > 0 else None,
        "npv": round(1.0 - p_f, 6) if n_fail > 0 else None,
        "weighted_confusion": {
            "tp": round(tp, 4),
            "fp": round(fp, 4),
            "fn": round(fn, 4),
            "tn": round(tn, 4),
        },
        "judge_accuracy": round(judge_acc, 6),
        "sensitivity": round(se_judge, 6) if se_judge is not None else None,
        "specificity": round(sp_judge, 6) if sp_judge is not None else None,
        "youden_j": round(youden_j, 6) if youden_j is not None else None,
        "youden_j_ci_low": round(j_ci_low, 6) if j_ci_low is not None else None,
        "youden_j_ci_high": round(j_ci_high, 6) if j_ci_high is not None else None,
        "min_youden_j": min_youden_j,
        "judge_gate_status": judge_gate,
    }


def compute_discordant_pair_audit(
    strata: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Stratified Horvitz-Thompson estimator for true paired delta over {PP, PF, FP, FF} judge strata (Opus §4.5).

    Each stratum dict provides `N_g` (total pairs in cell) and `diffs` (list of human d_i = Y_cand - Y_base in {-1,0,1}).
    """
    valid_cells = ("PP", "PF", "FP", "FF")
    cell_N: dict[str, int] = {}
    for cell in valid_cells:
        entry = strata.get(cell) or {}
        N_g = _require_int(f"stratum {cell} N_g", entry.get("N_g", 0))
        if N_g < 0:
            raise ValueError(f"invalid stratum {cell}: N_g={N_g}")
        cell_N[cell] = N_g
    total_N = sum(cell_N.values())
    if total_N <= 0:
        raise ValueError("total pair count N must be positive")
    delta_hat = 0.0
    var_hat = 0.0
    var_defined = True
    cell_stats: dict[str, dict[str, Any]] = {}
    for cell in valid_cells:
        entry = strata.get(cell) or {}
        N_g = cell_N[cell]
        raw_diffs = entry.get("diffs") or ()
        diffs: list[float] = []
        for v in raw_diffs:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"invalid non-finite or boolean diff value in stratum {cell}")
            diffs.append(float(v))
        n_g = len(diffs)
        if N_g < 0 or n_g > N_g:
            raise ValueError(f"invalid stratum {cell}: N_g={N_g}, n_g={n_g}")
        if N_g == 0:
            cell_stats[cell] = {"N_g": 0, "n_g": 0, "mean_d": 0.0}
            continue
        if n_g == 0:
            raise ValueError(f"non-empty stratum {cell} requires at least 1 labeled sample")
        w_g = N_g / total_N
        mean_d = sum(diffs) / n_g
        delta_hat += w_g * mean_d
        if n_g < N_g:
            if n_g < 2:
                var_defined = False
            else:
                s2 = sum((d - mean_d) ** 2 for d in diffs) / (n_g - 1)
                var_hat += (w_g ** 2) * (1.0 - n_g / N_g) * (s2 / n_g)
        cell_stats[cell] = {"N_g": N_g, "n_g": n_g, "mean_d": round(mean_d, 6)}
    se = math.sqrt(max(0.0, var_hat)) if var_defined else None
    z95 = 1.959963984540054
    return {
        "method": "stratified_discordant_pair_delta",
        "N": total_N,
        "delta_hat": round(delta_hat, 6),
        "se_hat": round(se, 6) if se is not None else None,
        "ci95_low": round(max(-1.0, delta_hat - z95 * se), 6) if se is not None else None,
        "ci95_high": round(min(1.0, delta_hat + z95 * se), 6) if se is not None else None,
        "strata": cell_stats,
    }


def evaluate_paired_release_gate(
    pairs: list[tuple[bool, bool]],
    cluster_ids: list[str] | None = None,
    *,
    alpha: float = 0.05,
    min_delta: float = 0.0,
) -> dict[str, Any]:
    """Tri-state paired release gate (`pass` / `fail` / `insufficient_evidence`) requiring agreement between
    exact two-sided McNemar and scenario-clustered paired bootstrap (prevents N=40 4W/0L false-pass; GPT §4.7)."""
    if not (isinstance(alpha, (int, float)) and not isinstance(alpha, bool) and math.isfinite(alpha) and 0.0 < alpha < 1.0):
        raise ValueError("alpha must be strictly between 0 and 1")
    if cluster_ids is not None and len(cluster_ids) != len(pairs):
        raise ValueError("cluster_ids length must match pairs length")
    mcnemar = exact_paired_mcnemar(pairs, alpha=alpha)
    obs = [
        {"cluster_id": (cluster_ids[i] if cluster_ids is not None else f"pair_{i}"), "a": 1.0 if a else 0.0, "b": 1.0 if b else 0.0}
        for i, (a, b) in enumerate(pairs)
    ]
    boot = cluster_paired_bootstrap(obs, confidence=1.0 - alpha)
    delta = mcnemar.get("rate_diff")
    mc_sig = bool(mcnemar.get("significant"))
    boot_lo = boot.get("ci_low")
    boot_hi = boot.get("ci_high")
    boot_pos = isinstance(boot_lo, (int, float)) and boot_lo > 0
    boot_neg = isinstance(boot_hi, (int, float)) and boot_hi < 0

    if delta is None:
        verdict = "insufficient_evidence"
    elif mc_sig and boot_pos and delta >= min_delta:
        verdict = "pass"
    elif (mc_sig and delta < 0) or boot_neg:
        verdict = "fail"
    else:
        verdict = "insufficient_evidence"
    return {
        "verdict": verdict,
        "rate_diff": delta,
        "mcnemar": mcnemar,
        "cluster_bootstrap": boot,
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
