"""PII and payment-credential guard for commerce logs, snapshots and free-text fields.

Blocks passport numbers, Luhn-valid payment card numbers, CVV/CVC codes and raw credential
keys from entering logs, disclosure_snapshot or entitlement_payload free-text. Exception
messages never echo the detected secret value.
"""
import re
from typing import Any, Mapping

REDACTED = '[REDACTED]'

_SENSITIVE_KEY_NAMES = frozenset((
    'passport',
    'passport_no',
    'passport_number',
    'passport_id',
    'travel_document_no',
    'id_number',
    'national_id',
    'card_number',
    'pan',
    'primary_account_number',
    'credit_card',
    'debit_card',
    'cvv',
    'cvc',
    'cvv2',
    'security_code',
    'card_expiry',
    'bank_account',
    'iban',
))

_SENSITIVE_KEY_RE = re.compile(
    r'(?i)(?:^|[_.\s-])(?:'
    r'passport(?:_(?:no|number|id))?|travel_document_no|id_number|national_id|'
    r'card_number|primary_account_number|credit_card|debit_card|'
    r'cvv2?|cvc2?|security_code|card_expiry|bank_account|iban|pan'
    r')(?:$|[_.\s-])'
)

# Common passport formats: labeled passport values or letter+7..8 digits standalone tokens.
_PASSPORT_LABEL_RE = re.compile(
    r'(?i)(?:\bpassport(?:\s*(?:no|number|#))?|护照(?:号|号码)?)\s*[:=#：]?\s*([A-Z]{1,2}\d{6,8})\b'
)
_PASSPORT_TOKEN_RE = re.compile(r'(?i)(?<![A-Za-z0-9])([EGDPKSW][0-9]{8}|[A-Z]{2}[0-9]{7})(?![A-Za-z0-9])')
_CVV_LABEL_RE = re.compile(r'(?i)(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：]?\s*(\d{3,4})\b')
_CARD_CANDIDATE_RE = re.compile(r'(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)')
# ITU-T E.118 / ISO 7812 MII '89' is telecom-exclusive (never collides with payment card IINs).
_TELECOM_ICCID_RE = re.compile(r'89[0-9]{16,18}')


def _is_valid_telecom_iccid(key: str, value: Any) -> bool:
    return key == 'iccid' and isinstance(value, str) and bool(_TELECOM_ICCID_RE.fullmatch(value))


_CAMEL_BOUNDARY_1 = re.compile(r'([A-Z]+)([A-Z][a-z])')
_CAMEL_BOUNDARY_2 = re.compile(r'([a-z0-9])([A-Z])')

_DOB_KEY_RE = re.compile(
    r'(?i)(?:^|[_.\s-])(?:'
    r'dob(?:_(?:year|yr|month|day|str|date|value))?|'
    r'date_?of_?birth|'
    r'birth_?(?:date|day|year|yr|month)|'
    r'birthday|born_?on|year_?of_?birth|yob'
    r')(?:$|[_.\s-])'
)


def normalize_key_snake(raw_key: str) -> str:
    """Normalize a mapping key from camelCase / kebab-case to lowercase snake_case."""
    stripped = raw_key.strip().replace('-', '_')
    return _CAMEL_BOUNDARY_2.sub(r'\1_\2', _CAMEL_BOUNDARY_1.sub(r'\1_\2', stripped)).lower()


def is_dob_key(raw_key: str) -> bool:
    """Return True if a key name refers to date of birth or birth year after camelCase normalization."""
    lower = raw_key.strip().lower()
    snake = normalize_key_snake(raw_key)
    return bool(_DOB_KEY_RE.search(lower) or _DOB_KEY_RE.search(snake))


def _is_sensitive_key(key_str: str) -> bool:
    raw = key_str.strip()
    snake = normalize_key_snake(raw)
    lower = raw.lower()
    return (
        lower in _SENSITIVE_KEY_NAMES
        or snake in _SENSITIVE_KEY_NAMES
        or bool(_SENSITIVE_KEY_RE.search(lower))
        or bool(_SENSITIVE_KEY_RE.search(snake))
    )


class SensitiveDataError(ValueError):
    """Raised when passport, card PAN, CVV or forbidden credential fields are detected."""


def _luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    if len(set(digits)) == 1:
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


def find_sensitive_reason(text: str) -> str | None:
    """Return a non-secret violation reason if text contains passport/PAN/CVV, else None."""
    if not isinstance(text, str) or not text:
        return None
    if _CVV_LABEL_RE.search(text):
        return 'cvv_detected'
    if _PASSPORT_LABEL_RE.search(text) or _PASSPORT_TOKEN_RE.search(text):
        return 'passport_detected'
    for match in _CARD_CANDIDATE_RE.finditer(text):
        digits = match.group(1).replace(' ', '').replace('-', '')
        if _luhn_valid(digits):
            return 'payment_card_detected'
    return None


def assert_no_sensitive_data(value: Any, *, context: str = 'commerce_payload') -> None:
    """Recursively reject forbidden keys or passport/PAN/CVV values without echoing secrets."""
    if isinstance(value, str):
        reason = find_sensitive_reason(value)
        if reason is not None:
            raise SensitiveDataError(f'sensitive data forbidden in {context}: {reason}')
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        decoded = bytes(value).decode('utf-8', errors='replace')
        reason = find_sensitive_reason(decoded)
        if reason is not None:
            raise SensitiveDataError(f'sensitive data forbidden in {context}: {reason}')
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_str = str(key)
            raw_key = key_str.strip()
            key_lower = raw_key.lower()
            if _is_sensitive_key(raw_key):
                raise SensitiveDataError(f'sensitive key forbidden in {context}: {key_lower}')
            assert_no_sensitive_data(raw_key, context=context)
            if _is_valid_telecom_iccid(key_str, item):
                continue
            assert_no_sensitive_data(item, context=f'{context}.{key_lower}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_sensitive_data(item, context=context)


def redact_for_log(value: Any) -> Any:
    """Return a redacted copy safe for structured logs (never emits raw passport/PAN/CVV)."""
    if isinstance(value, str):
        text = _CVV_LABEL_RE.sub(lambda m: m.group(0).replace(m.group(1), REDACTED), value)
        text = _PASSPORT_LABEL_RE.sub(lambda m: m.group(0).replace(m.group(1), REDACTED), text)
        text = _PASSPORT_TOKEN_RE.sub(REDACTED, text)

        def _mask_card(match: re.Match[str]) -> str:
            raw = match.group(1)
            digits = raw.replace(' ', '').replace('-', '')
            return REDACTED if _luhn_valid(digits) else raw

        return _CARD_CANDIDATE_RE.sub(_mask_card, text)
    if isinstance(value, (bytes, bytearray, memoryview)):
        decoded = bytes(value).decode('utf-8', errors='replace')
        return redact_for_log(decoded) if find_sensitive_reason(decoded) is not None else value
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if _is_sensitive_key(key_str):
                result[key_str] = REDACTED
            elif _is_valid_telecom_iccid(key_str, item):
                result[key_str] = item
            else:
                result[key_str] = redact_for_log(item)
        return result
    if isinstance(value, list):
        return [redact_for_log(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_for_log(item) for item in value)
    return value
