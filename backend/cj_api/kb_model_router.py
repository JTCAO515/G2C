"""Deterministic tiered Alibaba Cloud DashScope Qwen model router ([Harness-KB-3], #2969).

Gated strictly behind `CJ_LIO_HARNESS_TIERED_QWEN` (default `'0'`, fail-closed):
  - When `'0'`, `lio_harness.turn` never invokes this router and `ModelRequest.model_id` stays `None`
    (100% zero side effects / zero behavioral change).
  - When `'1'`, each model attempt selects one strictly allowlisted DashScope Qwen model ID:
      * `qwen4-max` (`tier='max'`):
          - High-risk complex decisions on initial attempt (`attempt == 0` AND (`risk_level == 'high'` or `gate.risk == 'high'`)).
          - RT-18: Step 6 verification retries (`attempt >= 1`) are PERMANENTLY FORBIDDEN from auto-escalating to `qwen4-max`.
      * `qwen4-35b-a3b` (`tier='standard'`):
          - Any Step 6 retry (`attempt >= 1`, never escalating to `qwen4-max`),
          - Complex multi-city corridors (`len(turn_cities) >= 2`, e.g. 广佛 / 苏杭 / 京沪 / 大湾区),
          - Trip planning / compare-decide / edit intents (`trip_draft_plan`, `trip_compare_decide`, `trip_edit`),
          - Non-zh/en 6 supported locales (`ja`, `ko`, `fr`, `es`, `ru`, `de`),
          - Low-confidence turns lacking fresh verified S1/S2 official KB grounding (no KB hit, S3-only, expired-only, or grounding off).
      * `qwen3.8-flash` (`tier='flash'`):
          - Routine high-hit S1/S2 official-fact single-city (or national) `zh`/`en` Q&A on `attempt == 0`,
            backed by pre-injected S1 official facts and deterministic `AnswerBlock.v2` rich cards.

Invariants:
  - Strictly uses the existing Alibaba Cloud DashScope Qwen allowlist
    (`qwen3.8-flash`, `qwen-plus`, `qwen3.7-plus`, `qwen4-35b-a3b`, `qwen4-max`).
    NEVER emits Anthropic, OpenAI, or DeepSeek model IDs.
  - 100% zero-network, deterministic, microsecond latency.
  - Zero user PII in `ModelRoutingDecision.to_trace()`.
  - Never touches `Context.prefix_key()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import kb_harness_bridge as kb_bridge

# Exact DashScope Qwen allowlist mirrored from `cj_agent.provider.DASHSCOPE_ALLOWED_MODELS`.
DASHSCOPE_ALLOWED_QWEN_MODELS: tuple[str, ...] = (
    'qwen3.8-flash',
    'qwen-plus',
    'qwen3.7-plus',
    'qwen4-35b-a3b',
    'qwen4-max',
)
DASHSCOPE_ALLOWED_QWEN_SET: frozenset[str] = frozenset(DASHSCOPE_ALLOWED_QWEN_MODELS)

TIER_FLASH_MODEL = 'qwen3.8-flash'
TIER_STANDARD_MODEL = 'qwen4-35b-a3b'
TIER_MAX_MODEL = 'qwen4-max'

_FAST_LOCALES: frozenset[str] = frozenset(('zh', 'en'))
_COMPLEX_PLANNING_INTENTS: frozenset[str] = frozenset((
    'trip_draft_plan',
    'trip_compare_decide',
    'trip_edit',
))


@dataclass(frozen=True)
class ModelRoutingDecision:
    """Zero-PII deterministic routing decision for one model attempt."""

    model_id: str
    tier: str  # 'flash' | 'standard' | 'max'
    reason: str
    attempt: int
    locale: str
    city_count: int
    kb_hit_count: int
    kb_official_hit: bool

    def __post_init__(self) -> None:
        if self.model_id not in DASHSCOPE_ALLOWED_QWEN_SET:
            raise ValueError(f'disallowed DashScope model_id: {self.model_id!r}')
        if self.tier not in ('flash', 'standard', 'max'):
            raise ValueError(f'invalid routing tier: {self.tier!r}')

    def to_trace(self) -> dict[str, Any]:
        """Strictly zero-PII structured trace payload for `TurnResult.trace['model_routing']`."""
        return {
            'model_id': self.model_id,
            'tier': self.tier,
            'reason': self.reason,
            'attempt': int(self.attempt),
            'locale': self.locale,
            'city_count': int(self.city_count),
            'kb_hit_count': int(self.kb_hit_count),
            'kb_official_hit': bool(self.kb_official_hit),
        }


def _normalize_locale_code(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        return 'en'
    code = raw.strip().lower().split('-', 1)[0].split('_', 1)[0]
    if code in ('zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de'):
        return code
    return 'en'


def _extract_grounding_signals(grounding: Any, request: Any, state: Any, locale: str) -> tuple[int, int, bool]:
    """Return `(city_count, kb_hit_count, kb_official_hit)` without any PII or network calls."""
    turn_cities: tuple[str, ...] = ()
    blocks: tuple[Any, ...] = ()
    if grounding is not None:
        raw_cities = getattr(grounding, 'turn_cities', ()) or ()
        turn_cities = tuple(c for c in raw_cities if isinstance(c, str) and c)
        blocks = tuple(getattr(grounding, 'blocks', ()) or ())
    if not turn_cities:
        text = getattr(request, 'text', '') or ''
        attached = getattr(request, 'attached_entity', None)
        state_city = getattr(state, 'city', None) if state is not None else None
        if isinstance(text, str) and text.strip():
            turn_cities = kb_bridge.resolve_turn_kb_cities(
                text, attached_entity=attached, state_city=state_city, locale=locale,
            )
    hit_count = len(blocks)
    official_hit = any(
        getattr(block, 'evidence_level', None) == 'official_fact'
        and getattr(block, 'source_tier', None) in ('S1', 'S2')
        and not bool(getattr(block, 'is_expired', False))
        for block in blocks
    )
    return len(turn_cities), hit_count, official_hit


def select_tiered_qwen_model(
    request: Any,
    state: Any,
    route: Any,
    *,
    grounding: Any = None,
    attempt: int = 0,
    risk_level: str | None = None,
    gate: Any = None,
) -> ModelRoutingDecision:
    """Deterministically pick an allowlisted DashScope Qwen model tier for this harness attempt."""
    locale = _normalize_locale_code(getattr(request, 'locale', 'en'))
    intent_key = getattr(getattr(route, 'intent', None), 'key', '') or ''
    posture = getattr(route, 'posture', None)
    gate_risk = getattr(gate, 'risk', None) if gate is not None else None
    city_count, kb_hit_count, kb_official_hit = _extract_grounding_signals(grounding, request, state, locale)

    # RT-18: PERMANENTLY FORBID automatic escalation to `qwen4-max` on Step 6 retries (`attempt >= 1`).
    # Deterministic KB conflicts are repaired locally; any remaining retry stays at standard `qwen4-35b-a3b`.
    if attempt >= 1:
        return ModelRoutingDecision(
            model_id=TIER_STANDARD_MODEL,
            tier='standard',
            reason='step6_retry_no_max_escalation',
            attempt=attempt,
            locale=locale,
            city_count=city_count,
            kb_hit_count=kb_hit_count,
            kb_official_hit=kb_official_hit,
        )
    if risk_level == 'high' or gate_risk == 'high':
        return ModelRoutingDecision(
            model_id=TIER_MAX_MODEL,
            tier='max',
            reason='high_risk_decision',
            attempt=attempt,
            locale=locale,
            city_count=city_count,
            kb_hit_count=kb_hit_count,
            kb_official_hit=kb_official_hit,
        )

    # Tier 2 (Standard / qwen4-35b-a3b): multi-city, complex planning/decision, non-zh/en 6 locales,
    # or low-confidence turns without verified S1/S2 official KB grounding.
    if city_count >= 2:
        return ModelRoutingDecision(
            model_id=TIER_STANDARD_MODEL,
            tier='standard',
            reason='multi_city_corridor',
            attempt=attempt,
            locale=locale,
            city_count=city_count,
            kb_hit_count=kb_hit_count,
            kb_official_hit=kb_official_hit,
        )
    if intent_key in _COMPLEX_PLANNING_INTENTS or posture == 'plan':
        return ModelRoutingDecision(
            model_id=TIER_STANDARD_MODEL,
            tier='standard',
            reason='trip_planning_complex',
            attempt=attempt,
            locale=locale,
            city_count=city_count,
            kb_hit_count=kb_hit_count,
            kb_official_hit=kb_official_hit,
        )
    if locale not in _FAST_LOCALES:
        return ModelRoutingDecision(
            model_id=TIER_STANDARD_MODEL,
            tier='standard',
            reason='non_zh_en_locale',
            attempt=attempt,
            locale=locale,
            city_count=city_count,
            kb_hit_count=kb_hit_count,
            kb_official_hit=kb_official_hit,
        )
    if not kb_official_hit:
        return ModelRoutingDecision(
            model_id=TIER_STANDARD_MODEL,
            tier='standard',
            reason='low_confidence_kb_retrieval',
            attempt=attempt,
            locale=locale,
            city_count=city_count,
            kb_hit_count=kb_hit_count,
            kb_official_hit=kb_official_hit,
        )

    # Tier 1 (Flash / qwen3.8-flash): routine high-hit S1/S2 single-city/national zh/en Q&A.
    return ModelRoutingDecision(
        model_id=TIER_FLASH_MODEL,
        tier='flash',
        reason='s1_high_hit_zh_en',
        attempt=attempt,
        locale=locale,
        city_count=city_count,
        kb_hit_count=kb_hit_count,
        kb_official_hit=kb_official_hit,
    )
