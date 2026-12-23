"""Lightweight closed-enum intent classifier contract and fail-closed parser (#2688, M-1b).

Zero database, zero network, zero environment reads, and no regex module (keeps the single-table rule in
`test_lio_harness.py`). Allowed output intents and thinking-level mappings come directly from `intents.py`
as the single source of truth. Invalid, out-of-range, disallowed-channel, timed-out, or raising classifiers
always fail closed to `general` without leaking traveler text, raw model output, or internal identifiers.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import json
import math
from typing import Protocol

from cj_strict_json import reject_duplicates

from .data import ModelRequest, TurnRequest, TurnState
from .decision import POSTURES
from .intents import (
    BUDGET_TIERS,
    BY_KEY,
    CLASSIFIABLE_KEYS,
    GENERAL,
    HARNESS_TRIP_BY_KEY,
    ThinkingSpec,
    classifiable_keys,
    thinking_level,
    thinking_spec,
)

CLASSIFY_VERSION = 'classify.1'
ALLOWED_INTENTS: tuple[str, ...] = CLASSIFIABLE_KEYS
ALLOWED_INTENT_SET: frozenset[str] = frozenset(ALLOWED_INTENTS)
ALLOWED_POSTURES: tuple[str, ...] = POSTURES
_ALLOWED_POSTURE_SET: frozenset[str] = frozenset(ALLOWED_POSTURES)
DEFAULT_INTENT: str = GENERAL.key
DEFAULT_MIN_CONFIDENCE: float = 0.0
FALLBACK_REASONS: tuple[str, ...] = (
    'unconfigured',
    'invalid_output',
    'invalid_intent',
    'disallowed_channel',
    'low_confidence',
    'timeout',
    'error',
)
_FALLBACK_SET = frozenset(FALLBACK_REASONS)
_ALLOWED_PAYLOAD_KEYS = frozenset({'intent', 'confidence', 'is_plain_fact_consult', 'posture'})
_SOURCES = frozenset({'classify', 'none'})
_REJECT_DUPLICATES = reject_duplicates(ValueError, 'duplicate key')

# Terse closed-enum prompt for future lightweight host adapters (`ModelRequest.purpose='route'`).
CLASSIFY_SYSTEM_PROMPT = (
    'Classify one traveler message into exactly one allowed intent key and return a single JSON object. '
    'Allowed intent keys: entry_policy (visa, transit, entry rules), city_transport (metro, bus, taxi, directions), '
    'payment (Alipay, WeChat Pay, cash, cards, ATM), food (restaurants, dishes, diet, spicy), '
    'weather (forecast, rain, temperature), general (anything else or multiple requests). '
    'Set confidence to a number from 0 to 1. '
    'Set posture to one of plan, decide, do, explain, troubleshoot, or null. '
    'Set is_plain_fact_consult to true only when the whole message is a standalone factual question '
    'that asks for no itinerary creation, change, save, or undo; otherwise false. '
    'Return only the keys intent, confidence, posture, and is_plain_fact_consult.'
)
_TRIP_HARNESS_PROMPT_SUFFIX = (
    ' Additional allowed intent keys: trip_compare_decide (comparing cities, hotels, restaurants, or options to pick one), '
    'trip_draft_plan (drafting a multi-stop/multi-day itinerary or what-if plan preview).'
)


@dataclass(frozen=True)
class ClassifyResult:
    """Validated closed-enum classification outcome (metadata only, no traveler text)."""
    intent: str = DEFAULT_INTENT
    confidence: float | None = None
    fallback_reason: str | None = None
    is_plain_fact_consult: bool | None = None
    thinking_level: str = GENERAL.effort
    budget_tier: str = BUDGET_TIERS[GENERAL.effort]
    source: str = 'classify'
    posture: str | None = None

    def __post_init__(self):
        if type(self.intent) is not str or (self.intent not in ALLOWED_INTENT_SET and self.intent not in HARNESS_TRIP_BY_KEY):
            raise ValueError('intent must be an allowed classifiable intent')
        ok_conf, confidence = _parse_confidence(self.confidence)
        if not ok_conf:
            raise ValueError('confidence must be None or a finite number in [0, 1]')
        object.__setattr__(self, 'confidence', confidence)
        if self.fallback_reason is not None and (
            type(self.fallback_reason) is not str or self.fallback_reason not in _FALLBACK_SET
        ):
            raise ValueError('invalid fallback_reason')
        if self.is_plain_fact_consult is not None and type(self.is_plain_fact_consult) is not bool:
            raise ValueError('is_plain_fact_consult must be bool or None')
        if self.posture is not None and (type(self.posture) is not str or self.posture not in _ALLOWED_POSTURE_SET):
            raise ValueError('invalid posture')
        if type(self.thinking_level) is not str or self.thinking_level not in BUDGET_TIERS:
            raise ValueError('invalid thinking_level')
        if type(self.budget_tier) is not str or self.budget_tier != BUDGET_TIERS[self.thinking_level]:
            raise ValueError('budget_tier does not match thinking_level')
        if type(self.source) is not str or self.source not in _SOURCES:
            raise ValueError('invalid classify source')
        if self.fallback_reason is not None and (
            self.intent != DEFAULT_INTENT or self.is_plain_fact_consult is not None or self.posture is not None
        ):
            raise ValueError('fallback results must use default intent without is_plain_fact_consult or posture')
        if self.source == 'none' and self.fallback_reason != 'unconfigured':
            raise ValueError("source 'none' requires fallback_reason='unconfigured'")
        if self.fallback_reason == 'unconfigured' and self.source != 'none':
            raise ValueError("fallback_reason 'unconfigured' requires source='none'")

    @property
    def accepted(self) -> bool:
        return self.fallback_reason is None

    def as_trace(self) -> dict:
        """Return a JSON-serialisable trace dict with no traveler text, raw output, or IDs."""
        data = {
            'version': CLASSIFY_VERSION,
            'intent': self.intent,
            'confidence': self.confidence,
            'fallback_reason': self.fallback_reason,
            'is_plain_fact_consult': self.is_plain_fact_consult,
            'thinking_level': self.thinking_level,
            'budget_tier': self.budget_tier,
            'source': self.source,
        }
        if self.posture is not None:
            data['posture'] = self.posture
        return data


class ClassifyPort(Protocol):
    """Callable matching `Ports.classify`: returns an enum key, payload mapping, or `ClassifyResult`."""

    def __call__(self, request: TurnRequest, state: TurnState) -> str | Mapping | ClassifyResult | None:
        ...


def classify_schema(*, allow_trip_harness: bool = False) -> dict:
    """Return the strict JSON Schema constraining lightweight classifier output to `intents.py`."""
    return {
        'type': 'object',
        'additionalProperties': False,
        'required': ['intent'],
        'properties': {
            'intent': {'type': 'string', 'enum': list(classifiable_keys(include_trip_harness=allow_trip_harness))},
            'confidence': {'type': ['number', 'null'], 'minimum': 0.0, 'maximum': 1.0},
            'posture': {'type': ['string', 'null'], 'enum': [*ALLOWED_POSTURES, None]},
            'is_plain_fact_consult': {'type': ['boolean', 'null']},
        },
    }


def build_classify_request(
    request: TurnRequest,
    state: TurnState | None = None,
    *,
    allow_trip_harness: bool = False,
) -> ModelRequest:
    """Build a tool-less `ModelRequest(purpose='route')` containing only the current message text."""
    del state  # Reserved for future adapter context; keep lightweight route calls minimal and cache-friendly.
    system = CLASSIFY_SYSTEM_PROMPT + (_TRIP_HARNESS_PROMPT_SUFFIX if allow_trip_harness else '')
    return ModelRequest(
        system=system,
        tools=(),
        messages=({'role': 'user', 'content': request.text},),
        effort='low',
        allow_tools=False,
        step=0,
        purpose='route',
    )


def _check_min_confidence(min_confidence: float) -> float:
    if isinstance(min_confidence, bool) or not isinstance(min_confidence, (int, float)):
        raise ValueError('min_confidence must be a finite number in [0, 1]')
    try:
        value = float(min_confidence)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError('min_confidence must be a finite number in [0, 1]') from exc
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError('min_confidence must be a finite number in [0, 1]')
    return 0.0 if value == 0.0 else value


def _accepted(
    intent: str,
    *,
    confidence: float | None = None,
    is_plain_fact_consult: bool | None = None,
    posture: str | None = None,
    source: str = 'classify',
) -> ClassifyResult:
    if intent in HARNESS_TRIP_BY_KEY:
        row = HARNESS_TRIP_BY_KEY[intent]
        effort = row.effort
    else:
        effort = thinking_spec(intent).effort
    return ClassifyResult(
        intent=intent,
        confidence=confidence,
        fallback_reason=None,
        is_plain_fact_consult=is_plain_fact_consult,
        thinking_level=effort,
        budget_tier=BUDGET_TIERS[effort],
        source=source,
        posture=posture,
    )


def _fallback(
    reason: str,
    *,
    confidence: float | None = None,
    source: str = 'classify',
) -> ClassifyResult:
    safe_reason = reason if reason in _FALLBACK_SET else 'error'
    safe_source = 'none' if safe_reason == 'unconfigured' else (
        source if (source in _SOURCES and source != 'none') else 'classify'
    )
    spec = thinking_spec(DEFAULT_INTENT)
    return ClassifyResult(
        intent=DEFAULT_INTENT,
        confidence=confidence,
        fallback_reason=safe_reason,
        is_plain_fact_consult=None,
        thinking_level=spec.effort,
        budget_tier=spec.budget_tier,
        source=safe_source,
        posture=None,
    )


def _reject_non_finite(token):
    raise ValueError('non-finite constant')


def _parse_json_object(text: str):
    return json.loads(
        text,
        object_pairs_hook=_REJECT_DUPLICATES,
        parse_constant=_reject_non_finite,
    )


def _parse_confidence(value) -> tuple[bool, float | None]:
    if value is None:
        return True, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False, None
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError):
        return False, None
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        return False, None
    return True, (0.0 if number == 0.0 else number)


def _parse_bool_or_none(value) -> tuple[bool, bool | None]:
    if value is None:
        return True, None
    if type(value) is bool:
        return True, value
    return False, None


def _parse_posture_or_none(value) -> tuple[bool, str | None]:
    if value is None:
        return True, None
    if type(value) is str and value.strip() in _ALLOWED_POSTURE_SET:
        return True, value.strip()
    return False, None


def _intent_error(raw_key, *, allow_trip_harness: bool = False) -> str | None:
    if type(raw_key) is not str:
        return 'invalid_output'
    key = raw_key.strip()
    if not key:
        return 'invalid_intent'
    if key in ALLOWED_INTENT_SET or (allow_trip_harness and key in HARNESS_TRIP_BY_KEY):
        return None
    if key in BY_KEY and BY_KEY[key].channel != 'model':
        return 'disallowed_channel'
    return 'invalid_intent'


def _resolve_validated(
    raw_intent,
    raw_confidence,
    raw_plain_fact,
    raw_posture=None,
    *,
    min_confidence: float,
    source: str,
    allow_trip_harness: bool = False,
) -> ClassifyResult:
    err = _intent_error(raw_intent, allow_trip_harness=allow_trip_harness)
    if err is not None:
        return _fallback(err, source=source)
    intent = raw_intent.strip()
    ok_conf, confidence = _parse_confidence(raw_confidence)
    if not ok_conf:
        return _fallback('invalid_output', source=source)
    ok_fact, is_plain_fact_consult = _parse_bool_or_none(raw_plain_fact)
    if not ok_fact:
        return _fallback('invalid_output', source=source)
    ok_posture, posture = _parse_posture_or_none(raw_posture)
    if not ok_posture:
        return _fallback('invalid_output', source=source)
    if min_confidence > 0.0 and (confidence is None or confidence < min_confidence):
        return _fallback('low_confidence', confidence=confidence, source=source)
    return _accepted(
        intent,
        confidence=confidence,
        is_plain_fact_consult=is_plain_fact_consult,
        posture=posture,
        source=source,
    )


def parse_classify_output(
    raw,
    *,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    allow_trip_harness: bool = False,
) -> ClassifyResult:
    """Strictly parse and validate a raw classifier output; never raises on bad output."""
    threshold = _check_min_confidence(min_confidence)
    if isinstance(raw, ClassifyResult):
        if raw.source == 'none' or raw.fallback_reason == 'unconfigured':
            return _fallback('invalid_output', source='classify')
        source = raw.source if raw.source in _SOURCES else 'classify'
        if raw.fallback_reason is not None:
            ok_conf, confidence = _parse_confidence(raw.confidence)
            kept_conf = confidence if (raw.fallback_reason == 'low_confidence' and ok_conf) else None
            return _fallback(raw.fallback_reason, confidence=kept_conf, source=source)
        return _resolve_validated(
            raw.intent,
            raw.confidence,
            raw.is_plain_fact_consult,
            raw.posture,
            min_confidence=threshold,
            source=source,
            allow_trip_harness=allow_trip_harness,
        )
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return _fallback('invalid_intent')
        if text.startswith('{'):
            try:
                parsed = _parse_json_object(text)
            except (ValueError, TypeError, RecursionError):
                return _fallback('invalid_output')
            if not isinstance(parsed, Mapping):
                return _fallback('invalid_output')
            raw = parsed
        else:
            return _resolve_validated(
                text, None, None, None,
                min_confidence=threshold, source='classify', allow_trip_harness=allow_trip_harness,
            )
    if isinstance(raw, Mapping):
        if 'intent' not in raw or not set(raw.keys()).issubset(_ALLOWED_PAYLOAD_KEYS):
            return _fallback('invalid_output')
        return _resolve_validated(
            raw['intent'],
            raw.get('confidence'),
            raw.get('is_plain_fact_consult'),
            raw.get('posture'),
            min_confidence=threshold,
            source='classify',
            allow_trip_harness=allow_trip_harness,
        )
    return _fallback('invalid_output')


def classify_intent(
    request: TurnRequest,
    state: TurnState,
    port: ClassifyPort | None,
    *,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    allow_trip_harness: bool = False,
) -> ClassifyResult:
    """Invoke `port` and return a strictly validated `ClassifyResult`.

    Fail-closed on unconfigured, non-callable, timed-out, raising, or malformed classifier outputs.
    Never logs or returns traveler text, raw model output, exception messages, or internal IDs.
    """
    threshold = _check_min_confidence(min_confidence)
    if port is None:
        return _fallback('unconfigured', source='none')
    if not callable(port):
        return _fallback('invalid_output', source='classify')
    try:
        raw = port(request, state)
    except TimeoutError:
        return _fallback('timeout', source='classify')
    except Exception:
        return _fallback('error', source='classify')
    try:
        return parse_classify_output(raw, min_confidence=threshold, allow_trip_harness=allow_trip_harness)
    except Exception:
        return _fallback('error', source='classify')


def may_consult_in_planning(
    result: ClassifyResult,
    *,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
) -> bool:
    """True only when an accepted closed-enum result explicitly marks a plain factual question.

    Reserved for future 7-language planning-consult routing (#2807): any fallback, missing flag,
    non-boolean flag, disallowed intent, or confidence below `min_confidence` returns False.
    """
    threshold = _check_min_confidence(min_confidence)
    if not isinstance(result, ClassifyResult):
        return False
    if result.fallback_reason is not None or result.intent not in ALLOWED_INTENT_SET:
        return False
    if result.is_plain_fact_consult is not True:
        return False
    if threshold > 0.0:
        ok_conf, confidence = _parse_confidence(result.confidence)
        if not ok_conf or confidence is None or confidence < threshold:
            return False
    return True


__all__ = [
    'ALLOWED_INTENTS',
    'ALLOWED_INTENT_SET',
    'ALLOWED_POSTURES',
    'CLASSIFY_SYSTEM_PROMPT',
    'CLASSIFY_VERSION',
    'ClassifyPort',
    'ClassifyResult',
    'DEFAULT_INTENT',
    'DEFAULT_MIN_CONFIDENCE',
    'FALLBACK_REASONS',
    'ThinkingSpec',
    'build_classify_request',
    'classify_intent',
    'classify_schema',
    'may_consult_in_planning',
    'parse_classify_output',
    'thinking_level',
    'thinking_spec',
]
