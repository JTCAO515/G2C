"""Zero-PII push/Live-Activity gate, allowlisted deep links & compliance guards for Proactive 2.0.

Combines:
  - `cj_api.commerce.orders.pii_guard` (Luhn PAN, passport, CN Resident ID, CVV, DOB, safe opaque IDs)
  - `cj_api.commerce.suppliers.logistics.sf_express` hotel room-number detection
  - NFKC + zero-width/format-char stripping + dash unification + homoglyph folding matching
    iOS `LioLiveActivityPrivacyGuard` (all 10 lock-screen PII categories)
  - Strict `go2china://` zero-query deep-link allowlist
  - ADR-0018 §2.4 non-medical/pharmacist-redline & eSIM neutral-wording compliance checks
"""
from __future__ import annotations

import re
from typing import Any, Mapping
import unicodedata
from urllib.parse import urlparse

from ..commerce.orders.pii_guard import (
    SensitiveDataError,
    assert_no_sensitive_data,
    find_sensitive_reason,
    generate_safe_opaque_id,
    is_dob_key,
    normalize_key_snake,
)
from ..commerce.suppliers.logistics.sf_express import _ROOM_KEY_RE, _ROOM_VALUE_RE

MAX_APNS_PAYLOAD_BYTES = 4096
MAX_DEEP_LINK_BYTES = 128

ALLOWED_DEEP_LINK_TARGETS: frozenset[str] = frozenset((
    'show-card/driver',
    'live-activity/next-stop',
    'live-activity/transit',
    'live-activity/visa-stay',
    'live-activity/attraction-entry',
    'live-activity/pickup-arrival',
    'live-activity/layover-turnback',
    'proactive/late-hotel-card',
    'proactive/weather-swap',
    'proactive/ticket-drop',
    'proactive/sf-luggage',
    'proactive/transit-240h',
    'proactive/hsr-boarding',
    'proactive/esim-survival',
    'proactive/closure-conflict',
    'proactive/tax-refund-check',
    'proactive/arrival-first-hour',
))

ALLOWED_PLATFORM_COLORS: frozenset[str] = frozenset(('green', 'blue', 'yellow', 'purple', 'orange'))
ALLOWED_PROACTIVE_ROUTE_KEYS: frozenset[str] = frozenset((
    'hsr_boarding',
    'late_hotel',
    'visa_exit',
    'ticket_drop',
    'weather_swap',
    'sf_luggage',
    'esim_survival',
    'closure_conflict',
    'tax_refund',
    'arrival_first_hour',
))

_GATE_CODE_RE = re.compile(r'^[A-Z]?[0-9]{1,2}[A-Z]?$', re.ASCII)
_TRANSIT_CODE_RE = re.compile(r'^(?:[GDCZTK]\d{1,4}|[A-Z]{2}\d{2,4}|[A-Z]\d[A-Z]?\d{2,4})$', re.ASCII)

_EXTRA_FORBIDDEN_KEY_RE = re.compile(
    r'(?i)(?:^|[_.-])(?:'
    r'phone|mobile|tel|telephone|email|e_mail|guest_name|full_name|passenger_name|real_name|'
    r'iccid|imsi|lpa|lpa_payload|activation_code|confirmation_code|booking_ref|pnr|ticket_no|'
    r'order_code|seat_number|seat_no|coach_number|coach_no|allergy|allergies|medical_condition|'
    r'dosage_advice|prescription|hospital_commission|private_note|home_address|nationality'
    r')(?:$|[_.-])'
)

_EMAIL_RE = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9.-])')
_INTL_PHONE_RE = re.compile(r'(?<![0-9A-Za-z])\+[0-9]{1,3}[\s.-]?\(?[0-9]{1,4}\)?(?:[\s.-]?[0-9]{2,4}){2,4}(?![0-9])')
_CN_MOBILE_RE = re.compile(r'(?<!\d)1[3-9][0-9][\s.-]?[0-9]{4}[\s.-]?[0-9]{4}(?!\d)')
_US_PHONE_RE = re.compile(r'(?<!\d)(?:\([0-9]{3}\)\s*|[0-9]{3}[-.])[0-9]{3}[-.][0-9]{4}(?!\d)')
_TELECOM_ICCID_RE = re.compile(r'(?<!\d)89[0-9]{16,18}(?!\d)')
_LPA_PAYLOAD_RE = re.compile(r'(?i)\bLPA:1\$[^\s]+')
_CONFIRMATION_LABEL_RE = re.compile(
    r'(?i)(?:\b(?:conf(?:irmation)?|booking\s*(?:ref|code|id)|pnr|ref(?:erence)?)\b|确认号|预订号|取票号|订单号)\s*[:：#=\-]?\s*[A-Z0-9-]{5,24}'
)
_RAIL_12306_ORDER_RE = re.compile(r'(?<![A-Za-z0-9])E[0-9]{9}(?![A-Za-z0-9])')
_COACH_SEAT_RE = re.compile(
    r'(?i)(?:\b(?:coach|car)\s*\d{1,2}\s*(?:seat\s*)?\d{1,2}[A-DF]\b|\d{1,2}车\s*\d{1,2}[A-DF](?:座)?)'
)
_NAME_LABEL_RE = re.compile(
    r'(?i)(?:\b(?:guest|passenger|holder|name)\b|姓名|住客|乘客)\s*[:：=]\s*[A-Za-z\u4e00-\u9fff]{2,}'
)
_ALLERGY_MEDICAL_RE = re.compile(
    r'(?i)(?:\b(?:peanut\s+allergy|shellfish\s+allergy|anaphylaxis|insulin|epipen|prescribe|dosage)\b|花生过敏|海鲜过敏|用药剂量|处方药推荐)'
)
_FORBIDDEN_ESIM_COMPLIANCE_RE = re.compile(
    r'(?i)(?:翻墙|梯子|科学上网|防火长城|绕过墙|bypass\s+gfw|great\s+firewall|\bvpn\b|circumvent|'
    r'contourner\s+le\s+pare-feu|обойти\s+блокировк|обход\s+блокировок|umgehen\s+der\s+firewall|'
    r'firewall\s+umgehen|壁を越え|방화벽\s*우회|data\s+routing\s+region)'
)

_DASH_CHARS = frozenset('\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d')
_INVISIBLE_CHARS = frozenset('\u034f\u00ad\u115f\u1160\u17b4\u17b5\u180e\u200b\u200c\u200d\u200e\u200f\u2060\u2061\u2062\u2063\u2064\ufeff')
_HOMOGLYPH_TABLE = str.maketrans({
    # Cyrillic uppercase & lowercase lookalikes
    '\u0410': 'A', '\u0430': 'a',
    '\u0412': 'B', '\u0432': 'b',
    '\u0421': 'C', '\u0441': 'c',
    '\u0415': 'E', '\u0435': 'e',
    '\u0401': 'E', '\u0451': 'e',
    '\u041d': 'H', '\u043d': 'h',
    '\u0406': 'I', '\u0456': 'i',
    '\u0408': 'J', '\u0458': 'j',
    '\u041a': 'K', '\u043a': 'k',
    '\u041c': 'M', '\u043c': 'm',
    '\u041e': 'O', '\u043e': 'o',
    '\u0420': 'P', '\u0440': 'p',
    '\u0405': 'S', '\u0455': 's',
    '\u0422': 'T', '\u0442': 't',
    '\u0423': 'Y', '\u0443': 'y',
    '\u0425': 'X', '\u0445': 'x',
    # Greek uppercase & lowercase lookalikes
    '\u0391': 'A', '\u03b1': 'a',
    '\u0392': 'B', '\u03b2': 'b',
    '\u0395': 'E', '\u03b5': 'e',
    '\u0396': 'Z', '\u03b6': 'z',
    '\u0397': 'H', '\u03b7': 'n',
    '\u0399': 'I', '\u03b9': 'i',
    '\u039a': 'K', '\u03ba': 'k',
    '\u039c': 'M', '\u03bc': 'm',
    '\u039d': 'N', '\u03bd': 'v',
    '\u039f': 'O', '\u03bf': 'o',
    '\u03a1': 'P', '\u03c1': 'p',
    '\u03a4': 'T', '\u03c4': 't',
    '\u03a5': 'Y', '\u03c5': 'u',
    '\u03a7': 'X', '\u03c7': 'x',
})

_SAFE_PROACTIVE_ID_KEYS = frozenset((
    'token_id',
    'event_id',
    'advisory_id',
    'activity_id',
    'activityid',
    'apns_id',
    'apns-collapse-id',
    'dedupe_key',
    'device_install_hash',
    'order_id',
))
_SAFE_PROACTIVE_ID_VALUE_RE = re.compile(
    r'^(?:(?:pt|pe|pa|co)_[0-9a-f]{16,32}|la_[a-z]{2,8}_[0-9a-f]{16}|[0-9a-f]{32,64})$',
    re.ASCII,
)


class Proactive2PrivacyError(SensitiveDataError):
    """Raised fail-closed when a Proactive 2.0 payload contains PII or disallowed fields."""


class Proactive2ComplianceError(ValueError):
    """Raised fail-closed on ADR-0018, Apple 3.1.1/4.5.4, or eSIM wording violations."""


def generate_token_id() -> str:
    return generate_safe_opaque_id('pt', nbytes=12)


def generate_event_id() -> str:
    return generate_safe_opaque_id('pe', nbytes=12)


def generate_advisory_id() -> str:
    return generate_safe_opaque_id('pa', nbytes=12)


def generate_activity_id(kind_tag: str = 'hsr') -> str:
    tag = re.sub(r'[^a-z]', '', kind_tag.lower())[:8] or 'hsr'
    return generate_safe_opaque_id(f'la_{tag}', nbytes=8)


def _is_variation_selector(ch: str) -> bool:
    cp = ord(ch)
    return (0xFE00 <= cp <= 0xFE0F) or (0xE0100 <= cp <= 0xE01EF)


def _normalize_variants(raw: str) -> tuple[str, ...]:
    stripped = ''.join(
        ' ' if ch in '\r\n\t' else ch
        for ch in raw
        if (
            ch not in _INVISIBLE_CHARS
            and not _is_variation_selector(ch)
            and (unicodedata.category(ch) not in ('Cf', 'Cc') or ch in '\r\n\t')
        )
    ).strip()
    if not stripped:
        return ()
    nfkc = ''.join('-' if ch in _DASH_CHARS else ch for ch in unicodedata.normalize('NFKC', stripped))
    # Strip combining marks (Mn, including diacritics/combining joiners) via NFD -> NFC
    no_marks = unicodedata.normalize(
        'NFC',
        ''.join(
            ch for ch in unicodedata.normalize('NFD', nfkc)
            if unicodedata.category(ch) != 'Mn' and ch not in _INVISIBLE_CHARS and not _is_variation_selector(ch)
        ),
    )
    folded = no_marks.translate(_HOMOGLYPH_TABLE)
    compact = re.sub(r'\s+', '', folded)
    seen: list[str] = []
    for candidate in (stripped, nfkc, no_marks, folded, compact):
        if candidate and candidate not in seen:
            seen.append(candidate)
    return tuple(seen)


def find_proactive_pii_reason(text: str) -> str | None:
    """Return a non-secret PII violation code if text leaks any lock-screen/APNs forbidden data."""
    if not isinstance(text, str) or not text:
        return None
    for variant in _normalize_variants(text):
        base_reason = find_sensitive_reason(variant)
        if base_reason is not None:
            return base_reason
        if _TELECOM_ICCID_RE.search(variant):
            return 'iccid_detected'
        if _LPA_PAYLOAD_RE.search(variant):
            return 'lpa_activation_detected'
        if _EMAIL_RE.search(variant):
            return 'email_detected'
        if _INTL_PHONE_RE.search(variant) or _CN_MOBILE_RE.search(variant) or _US_PHONE_RE.search(variant):
            return 'phone_detected'
        if _ROOM_VALUE_RE.search(variant):
            return 'hotel_room_detected'
        if _RAIL_12306_ORDER_RE.search(variant) or _CONFIRMATION_LABEL_RE.search(variant):
            return 'confirmation_code_detected'
        if _COACH_SEAT_RE.search(variant):
            return 'coach_seat_detected'
        if _NAME_LABEL_RE.search(variant):
            return 'person_name_detected'
        if _ALLERGY_MEDICAL_RE.search(variant):
            return 'allergy_or_medical_detected'
    return None


def assert_zero_pii_payload(value: Any, *, context: str = 'proactive_payload') -> None:
    """Recursively enforce fail-closed Zero-PII across APNs alerts, Live Activity states & events."""
    if isinstance(value, str):
        reason = find_proactive_pii_reason(value)
        if reason is not None:
            raise Proactive2PrivacyError(f'zero-PII violation in {context}: {reason}')
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        decoded = bytes(value).decode('utf-8', errors='replace')
        assert_zero_pii_payload(decoded, context=context)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_str = str(key).strip()
            key_variants = _normalize_variants(key_str) or (key_str,)
            lower = key_variants[-1].lower()
            for kv in key_variants:
                snake = normalize_key_snake(kv)
                kv_lower = kv.lower()
                if (
                    is_dob_key(kv)
                    or _ROOM_KEY_RE.search(kv)
                    or _ROOM_KEY_RE.search(snake)
                    or _EXTRA_FORBIDDEN_KEY_RE.search(kv_lower)
                    or _EXTRA_FORBIDDEN_KEY_RE.search(snake)
                ):
                    raise Proactive2PrivacyError(f'forbidden PII key in {context}: {kv_lower}')
                try:
                    assert_no_sensitive_data({kv: ''}, context=context)
                except SensitiveDataError as exc:
                    raise Proactive2PrivacyError(str(exc)) from exc
            if (
                lower in _SAFE_PROACTIVE_ID_KEYS
                and isinstance(item, str)
                and _SAFE_PROACTIVE_ID_VALUE_RE.fullmatch(item)
                and find_sensitive_reason(item) is None
            ):
                continue
            assert_zero_pii_payload(item, context=f'{context}.{lower}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_zero_pii_payload(item, context=context)


def assert_compliant_copy(text: str, *, context: str = 'proactive_copy') -> None:
    """Reject forbidden eSIM/VPN/GFW wording or medical dosage advice (full NFKC/homoglyph normalized)."""
    if not isinstance(text, str) or not text:
        return
    for variant in _normalize_variants(text):
        if _FORBIDDEN_ESIM_COMPLIANCE_RE.search(variant):
            raise Proactive2ComplianceError(f'forbidden connectivity wording in {context}')
        if _ALLERGY_MEDICAL_RE.search(variant):
            raise Proactive2ComplianceError(f'forbidden medical/dosage wording in {context}')


def validate_deep_link(raw: str) -> str:
    """Validate and normalize an allowlisted zero-query `go2china://` deep link."""
    if not isinstance(raw, str) or not raw or len(raw.encode('utf-8')) > MAX_DEEP_LINK_BYTES:
        raise Proactive2PrivacyError('invalid deep link length')
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise Proactive2PrivacyError('deep link contains control characters')
    parsed = urlparse(raw)
    if (
        parsed.scheme.lower() != 'go2china'
        or not parsed.netloc
        or '@' in parsed.netloc
        or ':' in parsed.netloc
        or parsed.query
        or parsed.fragment
        or '?' in raw
        or '#' in raw
    ):
        raise Proactive2PrivacyError('deep link must be a zero-query go2china:// allowlisted route')
    segments = parsed.path.split('/')
    if len(segments) != 2 or segments[0] != '' or segments[1] in ('', '.', '..'):
        raise Proactive2PrivacyError('deep link must have a single safe path segment')
    target = f'{parsed.netloc.lower()}/{segments[1].lower()}'
    if target not in ALLOWED_DEEP_LINK_TARGETS:
        raise Proactive2PrivacyError(f'deep link target not allowlisted: {target}')
    return f'go2china://{target}'


def validate_gate_code(raw: str | None) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise Proactive2PrivacyError('gateCode must be string or null')
    cleaned = raw.strip().upper()
    if not cleaned:
        return None
    if len(cleaned) > 8 or not _GATE_CODE_RE.fullmatch(cleaned):
        raise Proactive2PrivacyError('invalid gateCode format')
    return cleaned


def validate_transit_code(raw: str | None) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise Proactive2PrivacyError('transitCode must be string or null')
    cleaned = raw.strip().upper().replace(' ', '')
    if not cleaned:
        return None
    if len(cleaned) > 8 or not _TRANSIT_CODE_RE.fullmatch(cleaned):
        raise Proactive2PrivacyError('invalid transitCode format')
    return cleaned


def validate_platform_color(raw: str | None) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise Proactive2PrivacyError('platformColor must be string or null')
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    if cleaned not in ALLOWED_PLATFORM_COLORS:
        raise Proactive2PrivacyError(f'invalid platformColor: {cleaned}')
    return cleaned


def validate_proactive_route_key(raw: str | None) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise Proactive2PrivacyError('proactiveRouteKey must be string or null')
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    if cleaned not in ALLOWED_PROACTIVE_ROUTE_KEYS:
        raise Proactive2PrivacyError(f'invalid proactiveRouteKey: {cleaned}')
    return cleaned
