"""LioLab 2.0 KB Gold 440 offline grounding & compliance red-line evaluation suite."""
from __future__ import annotations

import importlib
from typing import Any

from eval.kb_gold_440.dataset import (
    CANONICAL_DOMAIN_MAP,
    DATASET_VERSION,
    DEFAULT_DATASET_PATH,
    EXPECTED_GOLD_COUNT,
    PLACES_DOMAIN,
    DatasetValidationError,
    DialogueTurn,
    GoldDataset,
    GoldQuestion,
    HygieneAuditResult,
    HygieneFinding,
    audit_dataset_hygiene,
    audit_question_hygiene,
    classify_compliance_tags,
    filter_questions,
    infer_canonical_domain,
    is_place_kb_id,
    load_gold_dataset,
    normalize_for_safety_scan,
    stratified_sample,
    summarize_dataset,
    validate_question_record,
)

_EVALUATOR_EXPORTS: frozenset[str] = frozenset((
    'ACTIVE_PROVIDERS',
    'ActiveWhitelistOnlineAdapter',
    'AdapterCallResult',
    'ComplianceCheckResult',
    'ComplianceViolation',
    'DEFAULT_MAX_ONLINE_CALLS',
    'DryRunOfflineAdapter',
    'EVALUATOR_VERSION',
    'EvidenceFidelityResult',
    'GatingThresholds',
    'HallucinationCheckResult',
    'ModelAdapter',
    'PUBLIC_OFFICIAL_HOTLINES',
    'ProviderNotAllowedError',
    'ProviderSpec',
    'RecordedAnswersAdapter',
    'check_compliance_redlines',
    'check_evidence_tier_fidelity',
    'check_hallucination_and_forbidden_terms',
    'evaluate_dataset',
    'evaluate_single_case',
    'extract_phone_numbers',
    'load_recorded_answers',
    'render_markdown_report',
    'synthesize_dry_run_grounded_answer',
    'validate_provider_base_url',
))


def __getattr__(name: str) -> Any:
    # PEP 562 lazy export avoids eager import of `evaluator` before `python3 -m eval.kb_gold_440.evaluator`.
    if name in _EVALUATOR_EXPORTS:
        mod = importlib.import_module('eval.kb_gold_440.evaluator')
        return getattr(mod, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


__all__ = [
    'CANONICAL_DOMAIN_MAP',
    'DATASET_VERSION',
    'DEFAULT_DATASET_PATH',
    'DatasetValidationError',
    'DialogueTurn',
    'EXPECTED_GOLD_COUNT',
    'GoldDataset',
    'GoldQuestion',
    'HygieneAuditResult',
    'HygieneFinding',
    'PLACES_DOMAIN',
    'audit_dataset_hygiene',
    'audit_question_hygiene',
    'classify_compliance_tags',
    'filter_questions',
    'infer_canonical_domain',
    'is_place_kb_id',
    'load_gold_dataset',
    'normalize_for_safety_scan',
    'stratified_sample',
    'summarize_dataset',
    'validate_question_record',
    *sorted(_EVALUATOR_EXPORTS),
]
