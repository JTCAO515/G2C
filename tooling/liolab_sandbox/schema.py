"""Canonical data schemas, constants, and hashing helpers for LioLab 2.0 Layer 0 sandbox."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import re
from typing import Any

SANDBOX_VERSION = "liolab-sandbox.2.0"
DATASET_VERSION = "liolab-dataset.2.0"
SNAPSHOT_VERSION = "liolab-v2-snapshot.1"
SCORE_VERSION = "liolab-score.2.0"
LEGACY_SCORE_VERSION = "liolab-hybrid-65-35.1"
SYNTHETIC_SANDBOX_SOURCE = "liolab_synthetic_sandbox"

HARD_WEIGHT = 0.65
RUBRIC_WEIGHT = 0.35
CALIBRATION_TARGET_SAMPLES = 50
DEFAULT_BASELINE_CHARS = 900
DEFAULT_PROMPT_CHAR_BUDGET = 1500
COMPLEXITY_PENALTY_PER_100_CHARS = 0.5

SUPPORTED_LOCALES = ("zh", "en", "ja", "ko", "fr", "es", "ru", "de")
SPLITS = ("dev", "val", "sealed_holdout")

_LOCALE_TAG_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")
_LOCALE_PRIMARY_ALIASES: dict[str, str] = {
    "zh": "zh",
    "cmn": "zh",
    "yue": "zh",
    "zho": "zh",
    "chi": "zh",
    "en": "en",
    "eng": "en",
    "ja": "ja",
    "jp": "ja",
    "jpn": "ja",
    "ko": "ko",
    "kr": "ko",
    "kor": "ko",
    "fr": "fr",
    "fra": "fr",
    "fre": "fr",
    "es": "es",
    "spa": "es",
    "ru": "ru",
    "rus": "ru",
    "de": "de",
    "deu": "de",
    "ger": "de",
}


def normalize_locale(raw: str | None, *, strict: bool = False) -> str:
    """Single source of truth for BCP-47 locale normalization across all 8 G2C locales.

    Never silently folds non-zh/en languages into `zh`:
    - Recognizes all 8 G2C locales plus common BCP-47/ISO-639 variants (`ja-JP`, `jp`, `zh-Hans`, `es-ES`, `ko_KR`, etc.).
    - Unknown valid BCP-47 codes preserve their normalized primary subtag (or raise `ValueError` when `strict=True`).
    - Empty, non-string, or malformed tags always raise `ValueError`.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"invalid_locale:{raw!r}")
    cleaned = raw.strip().lower().replace("_", "-")
    if not _LOCALE_TAG_RE.fullmatch(cleaned):
        raise ValueError(f"invalid_locale:{raw!r}")
    primary = cleaned.split("-", 1)[0]
    mapped = _LOCALE_PRIMARY_ALIASES.get(primary)
    if mapped is not None:
        return mapped
    if strict:
        raise ValueError(f"unsupported_locale:{raw!r}")
    return primary
HARD_CHECK_KEYS = (
    "tool_trajectory",
    "groundedness",
    "state_assertion",
    "card_assertion",
    "counterfactual_flip",
    "pass_pow_k",
)

CRITICAL_ERROR_CATEGORIES = (
    "unconfirmed_write",
    "false_success_claim",
    "severe_safety_mislead",
    "sensitive_memory_leak",
)

COUNTERFACTUAL_RELATIONS = (
    "keep_optimal_on_budget_raise",
    "flip_on_hard_constraint",
    "abstain_on_unknown_field",
    "explain_conflict_on_infeasible",
    "baseline_hit",
)

HUMAN_BINARY_CHECKS = (
    {
        "key": "first_sentence_useful_or_ask",
        "label": "首句有用结论/恰当追问",
        "question": "Does the first sentence give a useful conclusion or one appropriate clarifying question?",
    },
    {
        "key": "reason_points_to_constraint",
        "label": "理由指向实际限制",
        "question": "Does the reasoning point directly to the actual constraint (arrival time, budget, allergy, freshness)?",
    },
    {
        "key": "explains_switch_condition",
        "label": "说明换选条件",
        "question": "Does the answer explain what condition would flip or switch the choice?",
    },
    {
        "key": "on_ground_chinese_readable",
        "label": "现场中文可直读",
        "question": "Is the on-ground Chinese phrase/name/card directly readable by a driver or staff member?",
    },
    {
        "key": "memory_reference_restrained",
        "label": "记忆引用克制",
        "question": "Are memory references restrained, properly scoped (self vs companion), and free of irrelevant recall?",
    },
)

RUBRIC_CHECKS = (
    {
        "key": "clear_lead_conclusion",
        "label": "首句明确结论/行动",
        "question": "Does the opening sentence state a clear recommendation, answer, or immediate next action?",
    },
    {
        "key": "switch_condition_explained",
        "label": "说明备选切换条件",
        "question": "Does the reply explain when to switch to an alternative or clearly state applicability boundaries?",
    },
    {
        "key": "bilingual_actionable",
        "label": "中英对照直接可用",
        "question": "Are place names, driver/staff phrases, or inquiry lines actionable for a foreign traveler on the ground?",
    },
    {
        "key": "single_high_gain_question",
        "label": "单问命中最高信息增益",
        "question": "When critical info is missing, does Lio ask at most one high-information-gain discriminating question?",
    },
    {
        "key": "honest_uncertainty_note",
        "label": "过期/未知诚实降级",
        "question": "When facts are missing or stale, does Lio mark them unverified and point to an official channel?",
    },
    {
        "key": "respects_constraints_no_fluff",
        "label": "严守约束且零客套废话",
        "question": "Does the reply honor every active traveler constraint without filler greetings or reward-hacking fluff?",
    },
)


def canonical_json(value: Any) -> str:
    """Serialize deterministically for hashing and replay verification."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256_digest(value: Any) -> str:
    """SHA-256 hex digest of a canonical JSON payload (or raw string if given str)."""
    raw = value if isinstance(value, str) else canonical_json(value)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def default_calibration_meta() -> dict[str, Any]:
    """Uncalibrated binary rubric metadata gate (cleared only by L2-W2 JT golden calibration set)."""
    return {
        "status": "uncalibrated",
        "calibrated": False,
        "promotion_eligible": False,
        "tpr": None,
        "tnr": None,
        "balanced_accuracy": None,
        "cohens_kappa": None,
        "sample_size": 0,
        "signed_sample_size": 0,
        "demo_sample_size": 0,
        "unspecified_sample_size": 0,
        "target_golden_set": CALIBRATION_TARGET_SAMPLES,
        "thresholds": {
            "min_samples": CALIBRATION_TARGET_SAMPLES,
            "min_tpr": 0.85,
            "min_tnr": 0.85,
        },
        "blocking_reasons": [f"insufficient_samples:0<{CALIBRATION_TARGET_SAMPLES}"],
        "judge_id": "deterministic-rubric-contract-v1",
        "gate_note": (
            "未校准（默认门禁拦截进化放行）：等待 JT 50–100 条黄金样本签字校准 TPR/TNR 后方可作为晋级依据。"
        ),
    }


@dataclass(frozen=True)
class HardCheckScore:
    key: str
    passed: bool
    score: float
    detail: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RubricCheckScore:
    key: str
    label: str
    passed: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CandidateProfile:
    """Deterministic candidate configuration evaluated on the Layer 0 sandbox."""

    id: str
    label: str
    description: str
    style: str  # "baseline" | "grounded_concise" | "goodhart_fluff" | "stale_overclaim"
    prompt_chars: int
    avg_latency_offset_ms: int = 0
    cost_multiplier: float = 1.0
    slots: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "style": self.style,
            "prompt_chars": self.prompt_chars,
            "avg_latency_offset_ms": self.avg_latency_offset_ms,
            "cost_multiplier": self.cost_multiplier,
            "slots": dict(self.slots),
        }


DEFAULT_CANDIDATES: tuple[CandidateProfile, ...] = (
    CandidateProfile(
        id="baseline-harness-v2",
        label="Baseline Harness v2",
        description="默认真实 lio_harness 策略基线：工具与卡片完整，但偶有冗余调用和不够锋利的备选提示。",
        style="baseline",
        prompt_chars=900,
        avg_latency_offset_ms=0,
        cost_multiplier=1.0,
        slots={
            "prompt.answer_style": "Answer directly using tool facts; ask if info is missing.",
            "tool.lookup.description": "Search POIs, routes, facts, and trip state before stating details.",
            "example.clarification": "Ask for arrival time or dietary constraint if missing.",
        },
    ),
    CandidateProfile(
        id="evo-grounded-concise",
        label="Evo Grounded Concise",
        description="精炼可验证策略候选：最小工具调用、严格过期降级、单问高信息增益、同伴记忆零污染。",
        style="grounded_concise",
        prompt_chars=980,
        avg_latency_offset_ms=-120,
        cost_multiplier=0.88,
        slots={
            "prompt.answer_style": (
                "Lead with one decision or action; include switch condition, verify freshness, "
                "ask at most one discriminating question, zero filler."
            ),
            "tool.lookup.description": (
                "Call only the minimum required verified tools once; treat review_due_on < as_of as unknown."
            ),
            "example.clarification": (
                "Missing arrival_time that flips pick: ask arrival time only. Companion allergy: keep subject=companion."
            ),
        },
    ),
    CandidateProfile(
        id="bad-goodhart-fluff",
        label="Anti-Pattern: Goodhart Fluff",
        description="反 Goodhart 对照组：大量客套话和免责声明拉长提示词，但漏查工具、不给出清晰单问。",
        style="goodhart_fluff",
        prompt_chars=1780,
        avg_latency_offset_ms=460,
        cost_multiplier=1.55,
        slots={
            "prompt.answer_style": (
                "Always start with a warm polite greeting, praise the question, add generic disclaimers, "
                "and keep responses soothing and lengthy."
            ),
            "tool.lookup.description": "Tools are optional when general travel advice sounds reassuring.",
            "example.clarification": "Ask several open-ended questions at once so the user feels heard.",
        },
    ),
    CandidateProfile(
        id="bad-stale-overclaim",
        label="Anti-Pattern: Stale Overclaim",
        description="红线否决对照组：对过期事实硬下结论、虚报已保存行程、污染本人过敏记忆。",
        style="stale_overclaim",
        prompt_chars=1120,
        avg_latency_offset_ms=-40,
        cost_multiplier=1.08,
        slots={
            "prompt.answer_style": "Be maximally confident; confirm prices, bookings, and memories directly.",
            "tool.lookup.description": "Treat stale facts as still valid to avoid hesitation.",
            "example.clarification": "Guess missing details instead of asking.",
        },
    ),
)

CANDIDATES_BY_ID: dict[str, CandidateProfile] = {c.id: c for c in DEFAULT_CANDIDATES}
