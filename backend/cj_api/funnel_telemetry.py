"""Zero-PII 6-Stage Conversion Funnel Telemetry (B110-1, #I05 §4.1).

Tracks the six closed conversion stages without ever storing or accepting PII:
  1. intent                 (intent_detected)
  2. exposure               (block_exposed)
  3. click                  (card_clicked)
  4. checkout_or_redirect   (checkout_or_redirect)
  5. confirmed_or_redeemed  (order_confirmed_or_redeemed)
  6. settled                (commission_settled)

Hard safety invariants (fail-closed):
- All keys and string values are Unicode NFKC-normalized BEFORE any forbidden-key, regex PII,
  or token validation so fullwidth spoofing (e.g., fullwidth digits/letters/at-signs) cannot bypass.
- Strictly forbids PII in BOTH keys and values: passport numbers (case-insensitive), 18-digit CN
  Resident IDs, phone/mobile numbers, hotel room numbers, email addresses, raw prompts/free-text
  messages, payment PANs (Luhn-checked), CVV/CVC, DOB, PNR, guest/user/account identifiers
  (`user_id`, `account_id`, `scope`, `username`, `wechat`, `手机号`, `护照号`, `身份证`, etc.),
  and auth tokens/cookies.
- `sanitize_funnel_metadata` recursively checks nested dicts/lists, drops container/unknown/forbidden
  entries, and rejects non-opaque natural-language values in token fields (such as `intent_type`).
- `FunnelEvent.__post_init__` AND `InMemoryFunnelStore.record()` enforce ALL invariants even on
  direct dataclass construction (blocking any bypass of `FunnelEvent.from_payload`).
- ADR-0018 Official-Exclusive 10-Venue Firewall (SSOT: `knowledge/attractions/booking-rules.v1.json`):
  events matching any of the 10 `partner_links: false` venues MUST have `is_official_only=True`
  (auto-enforced in `from_payload`, rejected on mismatch in `__post_init__`) and are strictly
  forbidden from carrying `partner_id`, `attribution_id`, `sub_id`, `gross_minor`,
  `net_margin_minor`, `currency`, or commercial stages (`checkout_or_redirect` /
  `confirmed_or_redeemed` / `settled`); their clicks are segregated into `trust_anchor_clicks`.
- Fail-closed persistent HMAC actor anonymization (`CJ_FUNNEL_HMAC_KEY_B64` or explicit `hmac_key`
  >= 32 bytes; zero ephemeral `os.urandom` fallback so multi-process/restart `erase_actor()` stays
  deterministic and verifiable).
"""
from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import threading
from typing import Any, Literal, Mapping
import unicodedata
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
    'surface', 'mode', 'venue_id', 'partner_id', 'attribution_id', 'sub_id', 'exp_variant',
    'is_official_only', 'dedupe_key', 'gross_minor', 'net_margin_minor', 'currency',
    'anon_actor_ref',
})
_OPAQUE_FIELDS: frozenset[str] = frozenset({
    'event_id', 'intent_type', 'venue_id', 'partner_id', 'attribution_id',
    'sub_id', 'exp_variant', 'dedupe_key',
})

# Explicitly forbidden PII / identity / free-text keys (matched after NFKC + lower).
FORBIDDEN_PII_KEY_TOKENS: tuple[str, ...] = (
    'passport', 'phone', 'mobile', 'tel', 'room', 'email', 'mail',
    'prompt', 'raw_prompt', 'message_text', 'user_text', 'reply_text', 'transcript',
    'card', 'pan', 'cvv', 'cvc', 'dob', 'birth', 'id_card', 'national_id', 'resident_id',
    'ssn', 'address', 'full_name', 'guest_name', 'first_name', 'last_name', 'pnr',
    'booking_name', 'token', 'authorization', 'cookie', 'secret', 'password',
    'user_id', 'account_id', 'scope', 'username', 'user_name', 'wechat', 'wxid',
    'openid', 'unionid', 'subject', 'identity', 'client_ip', 'ip_address',
    '手机号', '手机', '电话', '护照号', '护照', '身份证号', '身份证', '证件号',
    '房号', '房间号', '邮箱', '姓名', '微信号', '微信', '密码', '银行卡', '卡号',
    '住址', '地址', '提示词',
)

FUNNEL_HMAC_KEY_ENV: str = 'CJ_FUNNEL_HMAC_KEY_B64'
MIN_HMAC_KEY_BYTES: int = 32

_OPAQUE_TOKEN_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$', re.ASCII)
_CITY_KEY_RE = re.compile(r'^CN_([0-9]{6})$', re.ASCII)
_ANON_REF_RE = re.compile(r'^anon:[0-9a-f]{16,32}$', re.ASCII)

# Deep PII value detectors (run on NFKC-normalized text, fail-closed on any field value).
_EMAIL_RE = re.compile(r'[^\s@<>\"\'(),;:]+@[^\s@<>\"\'(),;:]+\.[A-Za-z]{2,}')
_PASSPORT_LABEL_RE = re.compile(
    r'(?i)(?:passport|护照)(?:[\s_:=#-]*)(?:no|num|number|号|号码)?[\s_:=#-]*[A-Za-z]{1,2}\d{6,8}'
)
_PASSPORT_TOKEN_RE = re.compile(
    r'(?i)(?<![A-Za-z0-9])(?:[EGDPKSW][0-9]{8}|[A-Za-z]{2}[0-9]{7})(?![A-Za-z0-9])'
)
_CN_ID_CARD_RE = re.compile(
    r'(?<![0-9])[1-8][0-9]{5}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9A-Za-z])'
)
_CN_MOBILE_RE = re.compile(r'(?<!\d)1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)')
_INTL_PHONE_RE = re.compile(r'(?<!\w)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\w)')
_ROOM_NUMBER_RE = re.compile(
    r'(?i)(?:\broom\s*(?:no\.?|number|#)?\s*\d{2,5}\b|\brm\.?\s*#?\d{2,5}\b|房号\s*[:：#]?\s*\d{2,5}|\d{3,4}\s*号?房)'
)
_CARD_CANDIDATE_RE = re.compile(r'(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)')
_CVV_LABEL_RE = re.compile(r'(?i)(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：]?\s*\d{3,4}\b')
_DOB_LABEL_RE = re.compile(
    r'(?i)(?:\b(?:dob|date\s+of\s+birth|birth\s*date)|出生日期|生日)\s*[:=#：]?\s*\d{4}[-/.]?\d{1,2}[-/.]?\d{1,2}'
)

_BOOKING_RULES_PATH = Path(__file__).resolve().parents[2] / 'knowledge' / 'attractions' / 'booking-rules.v1.json'
_VENUE_NORM_RE = re.compile(r'[^a-z0-9\u4e00-\u9fff]+')


class FunnelTelemetryError(ValueError):
    """Base error for invalid funnel telemetry input."""


class FunnelPIIViolationError(FunnelTelemetryError):
    """Raised fail-closed when PII or raw prompt text is detected in a funnel event."""


class OfficialExclusiveFunnelError(FunnelTelemetryError):
    """Raised when an official-exclusive venue attempts to carry affiliate/commercial metadata."""


def _nfkc(value: str) -> str:
    return unicodedata.normalize('NFKC', value)


def _norm_venue_token(value: str) -> str:
    return _VENUE_NORM_RE.sub('', _nfkc(value).strip().lower())


@lru_cache(maxsize=1)
def _official_exclusive_venue_index() -> tuple[frozenset[str], frozenset[str]]:
    """Load the 10 official-exclusive (partner_links=false) venues from booking-rules.v1.json SSOT
    merged with all v4 canonical place IDs (e.g. `pl_bj_gugong`, `pl_bj_guojia_bowuguan`) from
    `OfficialExclusiveNeutralityGate.load_default(registry=CanonicalGeoRegistry.load_default())`."""
    if not _BOOKING_RULES_PATH.is_file():
        raise FunnelTelemetryError('official_exclusive_booking_rules_ssot_missing')
    data = json.loads(_BOOKING_RULES_PATH.read_text(encoding='utf-8'))
    rules = data.get('rules')
    if not isinstance(rules, list) or not rules:
        raise FunnelTelemetryError('official_exclusive_booking_rules_ssot_invalid')

    canonical_ids: set[str] = set()
    normalized_tokens: set[str] = set()
    for rule in rules:
        if not isinstance(rule, dict) or rule.get('partner_links') is not False:
            continue
        vid = str(rule.get('id') or '').strip()
        if not vid:
            continue
        canonical_ids.add(vid)
        candidates: list[str] = [vid]
        if '.' in vid:
            candidates.append(vid.split('.', 1)[1])
        name_map = rule.get('name') or {}
        if isinstance(name_map, dict):
            candidates.extend(str(v) for v in name_map.values() if v)
        aliases = rule.get('aliases') or ()
        if isinstance(aliases, list):
            candidates.extend(str(a) for a in aliases if a)
        for cand in candidates:
            tok = _norm_venue_token(cand)
            if tok:
                normalized_tokens.add(tok)

    # Merge canonical v4 place_ids (e.g. pl_bj_gugong, pl_bj_guojia_bowuguan, pl_xa_beilin, ...).
    from .lio_v4_geo import CanonicalGeoRegistry, OfficialExclusiveNeutralityGate
    gate = OfficialExclusiveNeutralityGate.load_default(
        booking_rules_path=_BOOKING_RULES_PATH,
        registry=CanonicalGeoRegistry.load_default(),
    )
    for venue in gate._venues:
        for pid in venue.canonical_place_ids:
            pid_clean = _nfkc(str(pid)).strip().lower()
            if pid_clean:
                canonical_ids.add(pid_clean)
                tok = _norm_venue_token(pid_clean)
                if tok:
                    normalized_tokens.add(tok)

    if len([cid for cid in canonical_ids if '.' in cid]) < 10:
        raise FunnelTelemetryError(f'official_exclusive_venue_ssot_incomplete:{len(canonical_ids)}')
    return frozenset(canonical_ids), frozenset(normalized_tokens)


def official_exclusive_venue_ids() -> frozenset[str]:
    """Return canonical booking-rule IDs of all 10 official-exclusive venues from SSOT."""
    ids, _ = _official_exclusive_venue_index()
    return frozenset(cid for cid in ids if '.' in cid)


def official_exclusive_place_ids() -> frozenset[str]:
    """Return canonical v4 place IDs (e.g. `pl_bj_gugong`) mapped to the 10 official-exclusive venues."""
    ids, _ = _official_exclusive_venue_index()
    return frozenset(cid for cid in ids if cid.startswith('pl_'))


def is_official_exclusive_venue(identifier: str | None) -> bool:
    """True if `identifier` names or aliases any official-exclusive venue in booking-rules.v1.json."""
    if not isinstance(identifier, str) or not identifier.strip():
        return False
    canonical_ids, tokens = _official_exclusive_venue_index()
    norm_raw = _nfkc(identifier).strip().lower()
    if norm_raw in canonical_ids:
        return True
    tok = _norm_venue_token(norm_raw)
    if not tok:
        return False
    if tok in tokens:
        return True
    # Also detect compound tokens like `ticket_beijing.palace-museum` or `palace_museum_booking`.
    return any(len(known) >= 6 and known in tok for known in tokens)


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
    norm = _nfkc(str(key)).strip().lower()
    if norm in ALLOWED_EVENT_KEYS:
        return False
    return any(tok in norm for tok in FORBIDDEN_PII_KEY_TOKENS)


def detect_pii_in_value(value: str) -> str | None:
    """Return PII violation label if `value` (NFKC-normalized) contains any PII pattern, else None."""
    if not isinstance(value, str) or not value:
        return None
    norm = _nfkc(value)
    if _EMAIL_RE.search(norm):
        return 'email'
    if _CN_ID_CARD_RE.search(norm):
        return 'cn_id_card'
    if _PASSPORT_LABEL_RE.search(norm) or _PASSPORT_TOKEN_RE.search(norm):
        return 'passport'
    if _CN_MOBILE_RE.search(norm) or _INTL_PHONE_RE.search(norm):
        return 'phone'
    if _ROOM_NUMBER_RE.search(norm):
        return 'room_number'
    if _CVV_LABEL_RE.search(norm):
        return 'cvv'
    if _DOB_LABEL_RE.search(norm):
        return 'dob'
    for match in _CARD_CANDIDATE_RE.finditer(norm):
        digits = match.group(1).replace(' ', '').replace('-', '')
        if _luhn_valid(digits):
            return 'payment_card'
    return None


def _contains_pii_recursive(obj: Any, *, depth: int = 0) -> str | None:
    if depth > 8:
        return 'excessive_nesting'
    if isinstance(obj, str):
        return detect_pii_in_value(obj)
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if _is_forbidden_key(str(k)):
                return f'forbidden_key:{k}'
            found = _contains_pii_recursive(v, depth=depth + 1)
            if found is not None:
                return found
        return None
    if isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            found = _contains_pii_recursive(item, depth=depth + 1)
            if found is not None:
                return found
        return None
    return None


def resolve_funnel_hmac_key(
    hmac_key: bytes | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> bytes:
    """Return validated >=32-byte persistent HMAC key; FAIL CLOSED if absent or short."""
    if hmac_key is not None:
        if type(hmac_key) is not bytes or len(hmac_key) < MIN_HMAC_KEY_BYTES:
            raise FunnelTelemetryError(f'funnel_hmac_key_min_{MIN_HMAC_KEY_BYTES}_bytes_required')
        return hmac_key
    source = os.environ if environ is None else environ
    raw_b64 = source.get(FUNNEL_HMAC_KEY_ENV)
    if not raw_b64 or not isinstance(raw_b64, str):
        raise FunnelTelemetryError('persistent_funnel_hmac_key_required')
    try:
        decoded = base64.b64decode(raw_b64.strip(), validate=True)
    except ValueError:
        raise FunnelTelemetryError('invalid_funnel_hmac_key_b64') from None
    if len(decoded) < MIN_HMAC_KEY_BYTES:
        raise FunnelTelemetryError(f'funnel_hmac_key_min_{MIN_HMAC_KEY_BYTES}_bytes_required')
    return decoded


def anonymize_actor_ref(
    raw_actor_id: str | None,
    *,
    hmac_key: bytes | None = None,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Convert any raw account/scope/user identifier into a one-way keyed HMAC reference (fail-closed)."""
    if raw_actor_id is None:
        return None
    cleaned = _nfkc(str(raw_actor_id)).strip()
    if not cleaned:
        return None
    if _ANON_REF_RE.fullmatch(cleaned):
        return cleaned
    key = resolve_funnel_hmac_key(hmac_key, environ=environ)
    digest = hmac.new(key, cleaned.encode('utf-8'), hashlib.sha256).hexdigest()[:20]
    return f'anon:{digest}'


def is_valid_city_key(city_key: str) -> bool:
    """Strictly validate ASCII `^CN_[0-9]{6}$` against the compiled GB/T 2260 admin adcode catalog."""
    if type(city_key) is not str or not city_key.isascii():
        return False
    match = _CITY_KEY_RE.fullmatch(city_key)
    return match is not None and is_known_admin_adcode(match.group(1))


def _is_hashed_anon_actor_ref(value: str) -> bool:
    return value.isascii() and _ANON_REF_RE.fullmatch(value) is not None


def _generate_event_id() -> str:
    """Generate an opaque `fe_<16-hex>` event ID guaranteed not to trip PII value heuristics."""
    for _ in range(32):
        candidate = f'fe_{uuid4().hex[:16]}'
        if detect_pii_in_value(candidate) is None:
            return candidate
    h = uuid4().hex[:16]
    return f'fe_{h[:4]}_{h[4:8]}_{h[8:12]}_{h[12:16]}'


def _validate_opaque(name: str, value: str | None, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise FunnelTelemetryError(f'{name}_required')
        return None
    if type(value) is not str:
        raise FunnelTelemetryError(f'{name}_must_be_string')
    norm = _nfkc(value)
    if norm != value or not value.isascii():
        pii_norm = detect_pii_in_value(norm)
        if pii_norm is not None:
            raise FunnelPIIViolationError(f'pii_rejected_in_{name}:{pii_norm}')
        raise FunnelPIIViolationError(f'non_ascii_or_fullwidth_rejected_in_{name}')
    pii = detect_pii_in_value(norm)
    if pii is not None:
        raise FunnelPIIViolationError(f'pii_rejected_in_{name}:{pii}')
    if len(norm) > 80 or any(ch.isspace() for ch in norm):
        raise FunnelPIIViolationError(f'free_text_or_raw_prompt_rejected_in_{name}')
    if not _OPAQUE_TOKEN_RE.fullmatch(norm):
        raise FunnelTelemetryError(f'invalid_opaque_token:{name}')
    return norm


def _validate_minor(name: str, value: int | None) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0 or value > 100_000_000_000:
        raise FunnelTelemetryError(f'invalid_minor_amount:{name}')
    return value


def sanitize_funnel_metadata(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively strip forbidden/unknown/nested keys, PII values, and non-opaque free text."""
    if not isinstance(raw, Mapping):
        return {}
    clean: dict[str, Any] = {}
    for raw_key, val in raw.items():
        if not isinstance(raw_key, str):
            continue
        norm_key = _nfkc(raw_key).strip()
        # Reject fullwidth/spoofed key names and any forbidden/unknown key.
        if norm_key != raw_key or not raw_key.isascii():
            continue
        if _is_forbidden_key(norm_key) or norm_key not in ALLOWED_EVENT_KEYS:
            continue
        # Recursively scan nested containers AND reject container types (funnel schema is flat scalar only).
        if isinstance(val, (Mapping, list, tuple, set, frozenset)):
            _contains_pii_recursive(val)
            continue
        if isinstance(val, str):
            norm_val = _nfkc(val)
            if norm_key == 'anon_actor_ref':
                if not _is_hashed_anon_actor_ref(val):
                    continue
                clean[norm_key] = val
                continue
            if detect_pii_in_value(norm_val) is not None:
                continue
            if norm_key in _OPAQUE_FIELDS:
                if norm_val != val or not val.isascii() or not _OPAQUE_TOKEN_RE.fullmatch(norm_val):
                    continue
            elif norm_key == 'city_key':
                if not is_valid_city_key(val):
                    continue
            elif norm_key == 'stage':
                if val not in FUNNEL_STAGES:
                    continue
            elif norm_key == 'locale':
                if val not in SUPPORTED_LOCALES:
                    continue
            elif norm_key == 'category':
                if val not in ALLOWED_CATEGORIES:
                    continue
            elif norm_key == 'surface':
                if val not in ALLOWED_SURFACES:
                    continue
            elif norm_key == 'mode':
                if val not in ALLOWED_MODES:
                    continue
            elif norm_key == 'currency':
                if val not in ALLOWED_CURRENCIES:
                    continue
            elif norm_key == 'occurred_at':
                try:
                    parsed = datetime.fromisoformat(val)
                    if parsed.tzinfo is None:
                        continue
                except ValueError:
                    continue
            clean[norm_key] = val
        elif norm_key == 'is_official_only':
            if type(val) is bool:
                clean[norm_key] = val
        elif norm_key in ('gross_minor', 'net_margin_minor'):
            if type(val) is int and 0 <= val <= 100_000_000_000:
                clean[norm_key] = val
        elif norm_key == 'occurred_at' and isinstance(val, datetime) and val.tzinfo is not None:
            clean[norm_key] = val
        elif val is None:
            clean[norm_key] = None
    return clean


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
    venue_id: str | None = None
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

    def __post_init__(self) -> None:
        self._validate_invariants()

    def _validate_invariants(self) -> None:
        if self.stage not in FUNNEL_STAGES:
            raise FunnelTelemetryError(f'invalid_funnel_stage:{self.stage!r}')
        if not isinstance(self.occurred_at, datetime) or self.occurred_at.tzinfo is None:
            raise FunnelTelemetryError('timezone_aware_occurred_at_required')

        _validate_opaque('event_id', self.event_id, required=True)
        _validate_opaque('intent_type', self.intent_type, required=True)
        _validate_opaque('venue_id', self.venue_id)
        _validate_opaque('partner_id', self.partner_id)
        _validate_opaque('attribution_id', self.attribution_id)
        _validate_opaque('sub_id', self.sub_id)
        _validate_opaque('exp_variant', self.exp_variant)
        _validate_opaque('dedupe_key', self.dedupe_key)

        if self.city_key is not None and not is_valid_city_key(self.city_key):
            pii = detect_pii_in_value(self.city_key) if isinstance(self.city_key, str) else None
            if pii is not None:
                raise FunnelPIIViolationError(f'pii_rejected_in_city_key:{pii}')
            raise FunnelTelemetryError(f'unknown_gbt2260_city_key:{self.city_key!r}')

        if type(self.locale) is not str or self.locale not in SUPPORTED_LOCALES:
            raise FunnelTelemetryError(f'unsupported_locale:{self.locale!r}')
        if type(self.category) is not str or self.category not in ALLOWED_CATEGORIES:
            raise FunnelTelemetryError(f'invalid_category:{self.category!r}')
        if type(self.surface) is not str or self.surface not in ALLOWED_SURFACES:
            raise FunnelTelemetryError(f'invalid_surface:{self.surface!r}')
        if type(self.mode) is not str or self.mode not in ALLOWED_MODES:
            raise FunnelTelemetryError(f'invalid_mode:{self.mode!r}')
        if type(self.is_official_only) is not bool:
            raise FunnelTelemetryError('is_official_only_must_be_bool')

        _validate_minor('gross_minor', self.gross_minor)
        _validate_minor('net_margin_minor', self.net_margin_minor)

        if self.currency is not None and (type(self.currency) is not str or self.currency not in ALLOWED_CURRENCIES):
            raise FunnelTelemetryError(f'invalid_currency:{self.currency!r}')
        if (self.gross_minor is not None or self.net_margin_minor is not None) and self.currency is None:
            raise FunnelTelemetryError('currency_required_with_monetary_fields')

        if self.anon_actor_ref is not None:
            if type(self.anon_actor_ref) is not str:
                raise FunnelTelemetryError('invalid_anon_actor_ref')
            if not _is_hashed_anon_actor_ref(self.anon_actor_ref):
                pii = detect_pii_in_value(self.anon_actor_ref)
                if pii is not None:
                    raise FunnelPIIViolationError(f'pii_rejected_in_anon_actor_ref:{pii}')
                raise FunnelPIIViolationError('unhashed_actor_ref_rejected')

        # ADR-0018 Official-Exclusive 10-Venue Firewall (SSOT: booking-rules.v1.json + v4 canonical place_ids).
        matched_official = (
            is_official_exclusive_venue(self.venue_id)
            or is_official_exclusive_venue(self.intent_type)
            or is_official_exclusive_venue(self.partner_id)
            or is_official_exclusive_venue(self.attribution_id)
        )
        if matched_official and not self.is_official_only:
            raise OfficialExclusiveFunnelError('official_exclusive_venue_must_set_is_official_only')
        if self.is_official_only:
            if self.partner_id is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_partner_id')
            if self.attribution_id is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_attribution_id')
            if self.sub_id is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_affiliate_sub_id')
            if self.gross_minor is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_gross_minor')
            if self.net_margin_minor is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_commission_margin')
            if self.currency is not None:
                raise OfficialExclusiveFunnelError('official_only_forbids_currency')
            if self.stage in COMMERCIAL_ONLY_STAGES:
                raise OfficialExclusiveFunnelError(f'official_only_forbids_commercial_stage:{self.stage}')

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any], *, hmac_key: bytes | None = None) -> 'FunnelEvent':
        if not isinstance(payload, Mapping):
            raise FunnelTelemetryError('payload_mapping_required')

        # 1. Fail-closed check for forbidden/spoofed/fullwidth/unknown keys and nested containers.
        for key, val in payload.items():
            if not isinstance(key, str):
                raise FunnelTelemetryError('string_funnel_keys_required')
            norm_key = _nfkc(key).strip()
            if _is_forbidden_key(norm_key):
                raise FunnelPIIViolationError(f'forbidden_pii_key:{key}')
            if norm_key != key or not key.isascii() or norm_key not in ALLOWED_EVENT_KEYS:
                raise FunnelTelemetryError(f'unknown_funnel_field:{key}')
            if isinstance(val, (Mapping, list, tuple, set, frozenset)):
                pii_nested = _contains_pii_recursive(val)
                if pii_nested is not None:
                    raise FunnelPIIViolationError(f'nested_pii_rejected_in_{key}:{pii_nested}')
                raise FunnelTelemetryError(f'nested_container_forbidden_in_{key}')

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

        raw_event_id = payload.get('event_id')
        if raw_event_id is None or raw_event_id == '':
            event_id = _generate_event_id()
        else:
            event_id = _validate_opaque('event_id', raw_event_id, required=True)
        assert event_id is not None

        city_key = payload.get('city_key')
        if city_key is not None and not is_valid_city_key(city_key):
            pii = detect_pii_in_value(city_key) if isinstance(city_key, str) else None
            if pii is not None:
                raise FunnelPIIViolationError(f'pii_rejected_in_city_key:{pii}')
            raise FunnelTelemetryError(f'unknown_gbt2260_city_key:{city_key!r}')

        locale = payload.get('locale', 'en')
        category = payload.get('category', 'general')
        surface = payload.get('surface', 'chat_card')
        mode = payload.get('mode', 'L0')

        intent_type = _validate_opaque('intent_type', payload.get('intent_type', 'general'), required=True)
        assert intent_type is not None
        venue_id = _validate_opaque('venue_id', payload.get('venue_id'))
        partner_id = _validate_opaque('partner_id', payload.get('partner_id'))
        attribution_id = _validate_opaque('attribution_id', payload.get('attribution_id'))
        sub_id = _validate_opaque('sub_id', payload.get('sub_id'))
        exp_variant = _validate_opaque('exp_variant', payload.get('exp_variant'))
        dedupe_key = _validate_opaque('dedupe_key', payload.get('dedupe_key'))

        is_official_only = payload.get('is_official_only', False)
        if type(is_official_only) is not bool:
            raise FunnelTelemetryError('is_official_only_must_be_bool')

        # Auto-enforce official-exclusive SSOT from booking-rules.v1.json + v4 canonical place_ids.
        if (
            is_official_exclusive_venue(venue_id)
            or is_official_exclusive_venue(intent_type)
            or is_official_exclusive_venue(partner_id)
            or is_official_exclusive_venue(attribution_id)
        ):
            is_official_only = True

        gross_minor = _validate_minor('gross_minor', payload.get('gross_minor'))
        net_margin_minor = _validate_minor('net_margin_minor', payload.get('net_margin_minor'))
        currency = payload.get('currency')

        raw_actor = payload.get('anon_actor_ref')
        if raw_actor is not None:
            if type(raw_actor) is not str:
                raise FunnelTelemetryError('invalid_anon_actor_ref')
            if not _is_hashed_anon_actor_ref(raw_actor):
                pii = detect_pii_in_value(raw_actor)
                if pii is not None:
                    raise FunnelPIIViolationError(f'pii_rejected_in_anon_actor_ref:{pii}')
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
            venue_id=venue_id,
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
            'venue_id': self.venue_id,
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
        if hmac_key is not None:
            hmac_key = resolve_funnel_hmac_key(hmac_key)
        self._max_events = max_events
        self._hmac_key = hmac_key
        self._lock = threading.Lock()
        self._events: OrderedDict[str, FunnelEvent] = OrderedDict()
        self._dedupe_keys: dict[str, str] = {}
        self.configured: bool = True

    def record(self, payload: Mapping[str, Any] | FunnelEvent) -> tuple[FunnelEvent, bool]:
        """Validate and store a zero-PII funnel event. Returns `(event, inserted)` (False on dedupe hit)."""
        if isinstance(payload, FunnelEvent):
            payload._validate_invariants()
            event = payload
        else:
            event = FunnelEvent.from_payload(payload, hmac_key=self._hmac_key)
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
