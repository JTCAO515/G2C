"""Zero-PII 6-Stage Conversion Funnel Telemetry (B110-1, #I05 §4.1).

Tracks the six closed conversion stages without ever storing or accepting PII:
  1. intent                 (intent_detected)
  2. exposure               (block_exposed)
  3. click                  (card_clicked)
  4. checkout_or_redirect   (checkout_or_redirect)
  5. confirmed_or_redeemed  (order_confirmed_or_redeemed)
  6. settled                (commission_settled)

Hard safety invariants (fail-closed):
- Strictly forbids PII in BOTH keys and values: passport numbers, phone/mobile numbers, hotel
  room numbers, email addresses, raw prompts/free-text messages, payment PANs (Luhn-checked),
  CVV/CVC, DOB, PNR, guest names, auth tokens/cookies.
- `sanitize_funnel_metadata` strips forbidden keys & redacts PII values; `FunnelEvent.create` and
  `FunnelRecorder.record` fail closed with `FunnelPIIViolationError` if any PII is supplied.
- ADR-0018 Official-Exclusive 10-Venue Firewall: events with `is_official_only=True` NEVER carry
  `sub_id`, NEVER carry `net_margin_minor > 0`, and NEVER enter commercial checkout/settled stages;
  their clicks are segregated into `trust_anchor_clicks` so commercial CTR is never polluted.
- Keyed HMAC actor anonymization (`anonymize_actor_ref`) + full `erase_actor` support for cleanup.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import os
import re
import threading
from typing import Any, Literal, Mapping, Sequence
from uuid import uuid4

from .lio_v4_geo_resolver import is_known_admin_adcode

FunnelStage = Literal[
    'intent',
    'exposure',
    'click',
    'checkout_or_redirect',
    'confirmed_or_redeemed',
    'settled',
]

FUNNEL_STAGES: tuple[FunnelStage, ...] = (
    'intent',
    'exposure',
    'click',
    'checkout_or_redirect',
    'confirmed_or_redeemed',
    'settled',
)
FUNNEL_STAGE_LABELS: Mapping[str, str] = {
    'intent': 'intent_detected',
    'exposure': 'block_exposed',
    'click': 'card_clicked',
    'checkout_or_redirect': 'checkout_or_redirect',
    'confirmed_or_redeemed': 'order_confirmed_or_redeemed',
    'settled': 'commission_settled',
}
COMMERCIAL_ONLY_STAGES: frozenset[str] = frozenset({'checkout_or_redirect', 'confirmed_or_redeemed', 'settled'})

SUPPORTED_LOCALES: frozenset[str] = frozenset({'zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de'})
ALLOWED_CATEGORIES: frozenset[str] = frozenset({
    'esim', 'hotel', 'attraction_ticket', 'transport', 'logistics',
    'voucher', 'insurance', 'human_service', 'affiliate', 'general',
})
ALLOWED_SURFACES: frozenset[str] = frozenset({
    'readiness_kit', 'chat_card', 'proactive_card', 'toolkit', 'web_plan', 'trip_bar',
})
ALLOWED_MODES: frozenset[str] = frozenset({'L0', 'L1', 'L2', 'L3', 'L4'})
ALLOWED_CURRENCIES: frozenset[str] = frozenset({'USD', 'CNY', 'HKD', 'EUR', 'GBP', 'JPY', 'KRW'})

ALLOWED_EVENT_KEYS: frozenset[str] = frozenset({
    'event_id', 'stage', 'occurred_at', 'city_key', 'locale', 'intent_type', 'category',
    'surface', 'mode', 'partner_id', 'attribution_id', 'sub_id', 'exp_variant',
    'is_official_only', 'dedupe_key', 'gross_minor', 'net_margin_minor', 'currency',
    'anon_actor_ref',
})

# Explicitly forbidden PII / free-text keys (matched case-insensitively on normalized key).
FORBIDDEN_PII_KEY_TOKENS: tuple[str, ...] = (
    'passport', 'phone', 'mobile', 'tel', 'room', 'email', 'mail',
    'prompt', 'raw_prompt', 'message_text', 'user_text', 'reply_text', 'transcript',
    'card', 'pan', 'cvv', 'cvc', 'dob', 'birth', 'id_card', 'national_id',
    'address', 'full_name', 'guest_name', 'first_name', 'last_name', 'pnr',
    'booking_name', 'token', 'authorization', 'cookie', 'secret', 'password',
)

_OPAQUE_TOKEN_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$')
_CITY_KEY_RE = re.compile(r'^CN_([0-9]{6})$')
_ANON_REF_RE = re.compile(r'^anon:[0-9a-f]{16,32}$')

# Deep PII value detectors (fail-closed on any field value).
_EMAIL_RE = re.compile(r'[^\s@<>\"\'(),;:]+@[^\s@<>\"\'(),;:]+\.[A-Za-z]{2,}')
_PASSPORT_LABEL_RE = re.compile(r'(?i)(?:passport|护照)(?:[\s_:=#-]*)(?:no|num|number|号|号码)?[\s_:=#-]*[A-Z]{1,2}\d{6,8}')
_PASSPORT_TOKEN_RE = re.compile(r'(?<![A-Za-z0-9])(?:[EGDPKSW][0-9]{8}|[A-Z]{2}[0-9]{7})(?![A-Za-z0-9])')
_CN_MOBILE_RE = re.compile(r'(?<!\d)1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)')
_INTL_PHONE_RE = re.compile(r'(?<!\w)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\w)')
_ROOM_NUMBER_RE = re.compile(r'(?i)(?:\broom\s*(?:no\.?|number|#)?\s*\d{2,5}\b|\brm\.?\s*#?\d{2,5}\b|房号\s*[:：#]?\s*\d{2,5}|\d{3,4}\s*号?房)')
_CARD_CANDIDATE_RE = re.compile(r'(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)')
_CVV_LABEL_RE = re.compile(r'(?i)(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：]?\s*\d{3,4}\b')
_DOB_LABEL_RE = re.compile(r'(?i)(?:\b(?:dob|date\s+of\s+birth|birth\s*date)|出生日期|生日)\s*[:=#：]?\s*\d{4}[-/.]?\d{1,2}[-/.]?\d{1,2}')

_DEFAULT_HMAC_KEY = os.urandom(32)


class FunnelTelemetryError(ValueError):
    """Base error for invalid funnel telemetry input."""


class FunnelPIIViolationError(FunnelTelemetryError):
    """Raised fail-closed when PII or raw prompt text is detected in a funnel event."""


class OfficialExclusiveFunnelError(FunnelTelemetryError):
    """Raised when an official-exclusive venue attempts to carry affiliate sub_id or commercial stage."""


def _luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not (13 <= len(digits) <= 19) or len(set(digits)) == 1:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


def _is_forbidden_key(key: str) -> bool:
    norm = str(key).strip().lower()
    if norm in ALLOWED_EVENT_KEYS:
        return False
    return any(tok in norm for tok in FORBIDDEN_PII_KEY_TOKENS)


def detect_pii_in_value(value: str) -> str | None:
    """Return PII violation label if `value` contains any PII pattern, else None."""
    if not isinstance(value, str) or not value:
        return None
    if _EMAIL_RE.search(value):
        return 'email'
    if _PASSPORT_LABEL_RE.search(value) or _PASSPORT_TOKEN_RE.search(value):
        return 'passport'
    if _CN_MOBILE_RE.search(value) or _INTL_PHONE_RE.search(value):
        return 'phone'
    if _ROOM_NUMBER_RE.search(value):
        return 'room_number'
    if _CVV_LABEL_RE.search(value):
        return 'cvv'
    if _DOB_LABEL_RE.search(value):
        return 'dob'
    for match in _CARD_CANDIDATE_RE.finditer(value):
        digits = match.group(1).replace(' ', '').replace('-', '')
        if _luhn_valid(digits):
            return 'payment_card'
    return None


def anonymize_actor_ref(raw_actor_id: str | None, *, hmac_key: bytes | None = None) -> str | None:
    """Convert any raw account/scope/user identifier into a one-way keyed HMAC reference."""
    if raw_actor_id is None:
        return None
    cleaned = str(raw_actor_id).strip()
    if not cleaned:
        return None
    if _ANON_REF_RE.fullmatch(cleaned):
        return cleaned
    key = _DEFAULT_HMAC_KEY if hmac_key is None else hmac_key
    digest = hmac.new(key, cleaned.encode('utf-8'), hashlib.sha256).hexdigest()[:20]
    return f'anon:{digest}'


def sanitize_funnel_metadata(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Strip any forbidden/unknown PII keys and drop values containing detected PII."""
    clean: dict[str, Any] = {}
    for key, val in raw.items():
        if key not in ALLOWED_EVENT_KEYS or _is_forbidden_key(key):
            continue
        if isinstance(val, str) and detect_pii_in_value(val) is not None:
            continue
        clean[key] = val
    return clean


def _validate_opaque(name: str, value: str | None, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise FunnelTelemetryError(f'{name}_required')
        return None
    if type(value) is not str:
        raise FunnelTelemetryError(f'{name}_must_be_string')
    pii = detect_pii_in_value(value)
    if pii is not None:
        raise FunnelPIIViolationError(f'pii_rejected_in_{name}:{pii}')
    if len(value) > 80 or ' ' in value or '\n' in value or '\r' in value or '\t' in value:
        raise FunnelPIIViolationError(f'free_text_or_raw_prompt_rejected_in_{name}')
    if not _OPAQUE_TOKEN_RE.fullmatch(value):
        raise FunnelTelemetryError(f'invalid_opaque_token:{name}')
    return value


def _validate_minor(name: str, value: int | None) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0 or value > 100_000_000_000:
        raise FunnelTelemetryError(f'invalid_minor_amount:{name}')
    return value


@dataclass(frozen=True)
class FunnelEvent:
    """Immutable, strictly validated zero-PII 6-stage conversion funnel event."""

    event_id: str
    stage: FunnelStage
    occurred_at: datetime
    city_key: str | None = None
    locale: str = 'en'
    intent_type: str = 'general'
    category: str = 'general'
    surface: str = 'chat_card'
    mode: str = 'L0'
    partner_id: str | None = None
    attribution_id: str | None = None
    sub_id: str | None = None
    exp_variant: str | None = None
    is_official_only: bool = False
    dedupe_key: str | None = None
    gross_minor: int | None = None
    net_margin_minor: int | None = None
    currency: str | None = None
    anon_actor_ref: str | None = None

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any], *, hmac_key: bytes | None = None) -> 'FunnelEvent':
        if not isinstance(payload, Mapping):
            raise FunnelTelemetryError('payload_mapping_required')

        # 1. Fail-closed check for forbidden PII keys or unknown extra keys.
        for key in payload.keys():
            if _is_forbidden_key(str(key)):
                raise FunnelPIIViolationError(f'forbidden_pii_key:{key}')
            if key not in ALLOWED_EVENT_KEYS:
                raise FunnelTelemetryError(f'unknown_funnel_field:{key}')

        stage = payload.get('stage')
        if stage not in FUNNEL_STAGES:
            raise FunnelTelemetryError(f'invalid_funnel_stage:{stage!r}')

        raw_ts = payload.get('occurred_at')
        if raw_ts is None:
            occurred_at = datetime.now(timezone.utc)
        elif isinstance(raw_ts, datetime):
            if raw_ts.tzinfo is None:
                raise FunnelTelemetryError('timezone_aware_occurred_at_required')
            occurred_at = raw_ts.astimezone(timezone.utc)
        elif isinstance(raw_ts, str):
            parsed = datetime.fromisoformat(raw_ts)
            if parsed.tzinfo is None:
                raise FunnelTelemetryError('timezone_aware_occurred_at_required')
            occurred_at = parsed.astimezone(timezone.utc)
        else:
            raise FunnelTelemetryError('invalid_occurred_at')

        event_id = _validate_opaque('event_id', payload.get('event_id') or f'fe_{uuid4().hex[:16]}', required=True)
        assert event_id is not None

        city_key = payload.get('city_key')
        if city_key is not None:
            if type(city_key) is not str:
                raise FunnelTelemetryError('invalid_city_key')
            m = _CITY_KEY_RE.fullmatch(city_key)
            if m is None or not is_known_admin_adcode(m.group(1)):
                raise FunnelTelemetryError(f'unknown_gbt2260_city_key:{city_key}')

        locale = payload.get('locale', 'en')
        if type(locale) is not str or locale not in SUPPORTED_LOCALES:
            raise FunnelTelemetryError(f'unsupported_locale:{locale!r}')

        category = payload.get('category', 'general')
        if type(category) is not str or category not in ALLOWED_CATEGORIES:
            raise FunnelTelemetryError(f'invalid_category:{category!r}')

        surface = payload.get('surface', 'chat_card')
        if type(surface) is not str or surface not in ALLOWED_SURFACES:
            raise FunnelTelemetryError(f'invalid_surface:{surface!r}')

        mode = payload.get('mode', 'L0')
        if type(mode) is not str or mode not in ALLOWED_MODES:
            raise FunnelTelemetryError(f'invalid_mode:{mode!r}')

        intent_type = _validate_opaque('intent_type', payload.get('intent_type', 'general'), required=True)
        assert intent_type is not None
        partner_id = _validate_opaque('partner_id', payload.get('partner_id'))
        attribution_id = _validate_opaque('attribution_id', payload.get('attribution_id'))
        sub_id = _validate_opaque('sub_id', payload.get('sub_id'))
        exp_variant = _validate_opaque('exp_variant', payload.get('exp_variant'))
        dedupe_key = _validate_opaque('dedupe_key', payload.get('dedupe_key'))

        is_official_only = payload.get('is_official_only', False)
        if type(is_official_only) is not bool:
            raise FunnelTelemetryError('is_official_only_must_be_bool')

        gross_minor = _validate_minor('gross_minor', payload.get('gross_minor'))
        net_margin_minor = _validate_minor('net_margin_minor', payload.get('net_margin_minor'))

        currency = payload.get('currency')
        if currency is not None and (type(currency) is not str or currency not in ALLOWED_CURRENCIES):
            raise FunnelTelemetryError(f'invalid_currency:{currency!r}')
        if (gross_minor is not None or net_margin_minor is not None) and currency is None:
            raise FunnelTelemetryError('currency_required_with_monetary_fields')

        # ADR-0018 Official-Exclusive 10-Venue Firewall.
        if is_official_only:
            if sub_id is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_affiliate_sub_id')
            if net_margin_minor is not None and net_margin_minor > 0:
                raise OfficialExclusiveFunnelError('official_only_forbids_commission_margin')
            if stage in COMMERCIAL_ONLY_STAGES:
                raise OfficialExclusiveFunnelError(f'official_only_forbids_commercial_stage:{stage}')

        raw_actor = payload.get('anon_actor_ref')
        if raw_actor is not None:
            if type(raw_actor) is not str:
                raise FunnelTelemetryError('invalid_anon_actor_ref')
            pii = detect_pii_in_value(raw_actor)
            if pii is not None:
                raise FunnelPIIViolationError(f'pii_rejected_in_anon_actor_ref:{pii}')
            if not _ANON_REF_RE.fullmatch(raw_actor):
                raw_actor = anonymize_actor_ref(raw_actor, hmac_key=hmac_key)

        return cls(
            event_id=event_id,
            stage=stage,
            occurred_at=occurred_at,
            city_key=city_key,
            locale=locale,
            intent_type=intent_type,
            category=category,
            surface=surface,
            mode=mode,
            partner_id=partner_id,
            attribution_id=attribution_id,
            sub_id=sub_id,
            exp_variant=exp_variant,
            is_official_only=is_official_only,
            dedupe_key=dedupe_key,
            gross_minor=gross_minor,
            net_margin_minor=net_margin_minor,
            currency=currency,
            anon_actor_ref=raw_actor,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'event_id': self.event_id,
            'stage': self.stage,
            'stage_label': FUNNEL_STAGE_LABELS[self.stage],
            'occurred_at': self.occurred_at.isoformat(),
            'city_key': self.city_key,
            'locale': self.locale,
            'intent_type': self.intent_type,
            'category': self.category,
            'surface': self.surface,
            'mode': self.mode,
            'partner_id': self.partner_id,
            'attribution_id': self.attribution_id,
            'sub_id': self.sub_id,
            'exp_variant': self.exp_variant,
            'is_official_only': self.is_official_only,
            'dedupe_key': self.dedupe_key,
            'gross_minor': self.gross_minor,
            'net_margin_minor': self.net_margin_minor,
            'currency': self.currency,
            'anon_actor_ref': self.anon_actor_ref,
        }


class InMemoryFunnelStore:
    """Thread-safe bounded zero-PII funnel event store with idempotent deduplication and actor erasure."""

    def __init__(self, *, max_events: int = 50_000, hmac_key: bytes | None = None) -> None:
        if type(max_events) is not int or max_events < 1:
            raise ValueError('positive max_events required')
        self._max_events = max_events
        self._hmac_key = _DEFAULT_HMAC_KEY if hmac_key is None else hmac_key
        self._lock = threading.Lock()
        self._events: OrderedDict[str, FunnelEvent] = OrderedDict()
        self._dedupe_keys: dict[str, str] = {}
        self.configured: bool = True

    def record(self, payload: Mapping[str, Any] | FunnelEvent) -> tuple[FunnelEvent, bool]:
        """Validate and store a zero-PII funnel event. Returns `(event, inserted)` (False on dedupe hit)."""
        event = (
            payload
            if isinstance(payload, FunnelEvent)
            else FunnelEvent.from_payload(payload, hmac_key=self._hmac_key)
        )
        with self._lock:
            if event.event_id in self._events:
                return self._events[event.event_id], False
            if event.dedupe_key is not None and event.dedupe_key in self._dedupe_keys:
                existing_id = self._dedupe_keys[event.dedupe_key]
                if existing_id in self._events:
                    return self._events[existing_id], False
            self._events[event.event_id] = event
            if event.dedupe_key is not None:
                self._dedupe_keys[event.dedupe_key] = event.event_id
            while len(self._events) > self._max_events:
                evicted_id, evicted = self._events.popitem(last=False)
                if evicted.dedupe_key is not None and self._dedupe_keys.get(evicted.dedupe_key) == evicted_id:
                    del self._dedupe_keys[evicted.dedupe_key]
        return event, True

    def list_events(
        self,
        *,
        city_key: str | None = None,
        locale: str | None = None,
        category: str | None = None,
        surface: str | None = None,
        mode: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[FunnelEvent]:
        with self._lock:
            items = list(self._events.values())
        out: list[FunnelEvent] = []
        for ev in items:
            if city_key is not None and ev.city_key != city_key:
                continue
            if locale is not None and ev.locale != locale:
                continue
            if category is not None and ev.category != category:
                continue
            if surface is not None and ev.surface != surface:
                continue
            if mode is not None and ev.mode != mode:
                continue
            if since is not None and ev.occurred_at < since:
                continue
            if until is not None and ev.occurred_at > until:
                continue
            out.append(ev)
        return out

    def erase_actor(self, anon_actor_ref: str) -> int:
        """Delete all funnel events belonging to one anonymized actor (account cleanup compliance)."""
        removed = 0
        with self._lock:
            for event_id in list(self._events.keys()):
                ev = self._events[event_id]
                if ev.anon_actor_ref == anon_actor_ref:
                    del self._events[event_id]
                    if ev.dedupe_key is not None and self._dedupe_keys.get(ev.dedupe_key) == event_id:
                        del self._dedupe_keys[ev.dedupe_key]
                    removed += 1
        return removed

    def count(self) -> int:
        with self._lock:
            return len(self._events)
