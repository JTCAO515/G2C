"""Layer 0 deterministic lio_harness replay sandbox, 65/35 anti-Goodhart scorer, calibration, ablation, and triage."""

from .ablation import (
    DEFAULT_ABLATION_PATCHES,
    PatchSpec,
    annotate_pareto_guardrails,
    evaluate_candidate_guardrails,
    run_ablation_pruning,
)
from .calibration import (
    CALIBRATION_VERSION,
    build_demo_calibration_set,
    compute_calibration_metrics,
    validate_calibration_label,
)
from .dataset_loader import (
    SealedHoldoutGuard,
    SplitIsolationReport,
    load_split,
    read_split_for_optimizer,
    summarize_holdout_gate,
    verify_split_isolation,
)
from .runner import export_snapshot, run_benchmark, run_split
from .sandbox import ReplayResult, run_case_replay
from .schema import (
    CALIBRATION_TARGET_SAMPLES,
    HARD_WEIGHT,
    RUBRIC_CHECKS,
    RUBRIC_WEIGHT,
    SANDBOX_VERSION,
    canonical_json,
    sha256_digest,
)
from .scorer import (
    compute_pareto_frontier,
    pass_at_k,
    pass_pow_k,
    score_case_trials,
    to_gepa_evaluation_record,
)
from .triage import (
    BADCASE_SCHEMA_VERSION,
    cluster_failures,
    find_pii_kinds,
    promote_to_regression_case,
    validate_badcase_payload,
)

__all__ = [
    "BADCASE_SCHEMA_VERSION",
    "CALIBRATION_TARGET_SAMPLES",
    "CALIBRATION_VERSION",
    "DEFAULT_ABLATION_PATCHES",
    "HARD_WEIGHT",
    "RUBRIC_CHECKS",
    "RUBRIC_WEIGHT",
    "SANDBOX_VERSION",
    "PatchSpec",
    "ReplayResult",
    "SealedHoldoutGuard",
    "SplitIsolationReport",
    "annotate_pareto_guardrails",
    "build_demo_calibration_set",
    "canonical_json",
    "cluster_failures",
    "compute_calibration_metrics",
    "compute_pareto_frontier",
    "evaluate_candidate_guardrails",
    "export_snapshot",
    "find_pii_kinds",
    "load_split",
    "pass_at_k",
    "pass_pow_k",
    "promote_to_regression_case",
    "read_split_for_optimizer",
    "run_ablation_pruning",
    "run_benchmark",
    "run_case_replay",
    "run_split",
    "score_case_trials",
    "sha256_digest",
    "summarize_holdout_gate",
    "to_gepa_evaluation_record",
    "validate_badcase_payload",
    "validate_calibration_label",
    "verify_split_isolation",
]
