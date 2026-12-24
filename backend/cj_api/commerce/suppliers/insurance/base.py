"""Unified embedded travel insurance adapter contract (ADR-0018 Wave C5).

Hard compliance invariants:
  - Strictly legal_entity='HK' and mode='L2' (G2C never self-insures under any entity).
  - Both mor_entity and underwriter_name MUST disclose the licensed insurer/partner (never G2C).
  - Zero passport numbers, dates of birth (DOB), payment card PANs, or CVVs allowed in requests,
    quotes, or logs. Coarse age_band strings (e.g. '18-39') are used instead of DOB.
  - Missing provider API credentials always fail closed with SupplierNotConfiguredError.
  - Mutating policy issuance/cancellation calls NEVER blind-retry on 5xx/timeout; they raise
    SupplierTimeoutUnknownError so orders transition to UNKNOWN.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, timezone
import re
from typing import Any, Literal, Mapping
from urllib.parse import quote, urlparse

from ...disclosure import Quote
from ...orders.pii_guard import SensitiveDataError, assert_no_sensitive_data, is_dob_key
from ...orders.state_machine import SupplierVerdict
from ..esim.base import (
    SupplierAuthError,
    SupplierNotConfiguredError,
    SupplierProtocolError,
    SupplierTimeoutUnknownError,
    validate_currency,
)

LEGAL_ENTITY: Literal['HK'] = 'HK'
MODE: Literal['L2'] = 'L2'
_ISO2_RE = re.compile(r'^[A-Z]{2}$')
_AGE_BAND_RE = re.compile(r'^\d{1,3}-\d{1,3}$|^\d{1,3}\+$')
_G2C_UNDERWRITER_TOKENS = (
    'g2c',
    'go2china',
    'go 2 china',
    'go-2-china',
    'guangzhou chuangjing',
    'chuangjing',
    '创竞',
)


class InsuranceSupplierError(RuntimeError):
    """Base error for embedded insurance adapters."""


class InsurancePolicyError(InsuranceSupplierError, ValueError):
    """Raised when an insurance contract violates HK/L2/licensed-insurer policy invariants."""


class InsuranceValidationError(InsuranceSupplierError, ValueError):
    """Raised when an insurance request or response fails schema validation."""


class InsurancePolicyRejectedError(InsuranceSupplierError):
    """Raised when an insurer explicitly rejects policy issuance (non-5xx 4xx)."""


def _require_strict_int(value: object, field_name: str, *, min_value: int = 0, max_value: int | None = None) -> int:
    if type(value) is not int or value < min_value:
        raise InsuranceValidationError(f'{field_name} must be an integer >= {min_value}')
    if max_value is not None and value > max_value:
        raise InsuranceValidationError(f'{field_name} must be <= {max_value}')
    return value


def _require_strict_date(value: object, field_name: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise InsuranceValidationError(f'{field_name} must be a calendar date (not datetime)')
    return value


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InsuranceValidationError(f'{field_name} must be timezone-aware')
    return value.astimezone(timezone.utc)


def _require_non_blank(value: object, field_name: str, *, max_len: int = 200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InsuranceValidationError(f'{field_name} is required')
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise InsuranceValidationError(f'{field_name} must be <= {max_len} characters')
    return cleaned


def _validate_https_doc_url(raw_url: str, field_name: str) -> str:
    cleaned = _require_non_blank(raw_url, field_name, max_len=512)
    parsed = urlparse(cleaned)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise InsuranceValidationError(f'{field_name} must be a valid HTTPS URL without userinfo')
    return cleaned


def encode_path_segment(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise InsuranceValidationError(f'{field_name} must be a string')
    cleaned = value.strip()
    if (
        not cleaned
        or value != cleaned
        or cleaned in ('.', '..')
        or '/' in cleaned
        or '\\' in cleaned
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)
    ):
        raise InsuranceValidationError(f'invalid {field_name}')
    return quote(cleaned, safe='')


def _validate_age_band(raw: object) -> str:
    band = _require_non_blank(raw, 'age_band', max_len=16)
    if not _AGE_BAND_RE.fullmatch(band):
        raise InsuranceValidationError("age_band must be a coarse range such as '18-39' or '65+'")
    if band.endswith('+'):
        low = int(band[:-1])
        if not (0 <= low <= 120):
            raise InsuranceValidationError('age_band lower bound must be between 0 and 120')
    else:
        low_str, high_str = band.split('-', 1)
        low, high = int(low_str), int(high_str)
        if not (0 <= low <= high <= 120):
            raise InsuranceValidationError('age_band must satisfy 0 <= low <= high <= 120')
    return band


def assert_no_insurance_pii(value: Any, *, context: str = 'insurance') -> None:
    """Reject passport numbers, DOB fields, payment card PANs, and CVVs without echoing secrets."""
    assert_no_sensitive_data(value, context=context)
    if isinstance(value, Mapping):
        for key, item in value.items():
            raw_key = str(key).strip()
            if is_dob_key(raw_key):
                raise SensitiveDataError(f'date_of_birth key forbidden in {context}: {raw_key.lower()}')
            assert_no_insurance_pii(item, context=f'{context}.{raw_key.lower()}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_insurance_pii(item, context=context)


def assert_licensed_insurer_disclosure(*, legal_entity: str, mode: str, mor_entity: str, underwriter_name: str) -> None:
    if legal_entity != 'HK':
        raise InsurancePolicyError(
            f'embedded insurance must operate under legal_entity=HK, got {legal_entity!r}'
        )
    if mode != 'L2':
        raise InsurancePolicyError(
            f'embedded insurance must use mode=L2 (licensed insurer MoR), got {mode!r}'
        )
    clean_mor = _require_non_blank(mor_entity, 'mor_entity', max_len=128)
    clean_uw = _require_non_blank(underwriter_name, 'underwriter_name', max_len=160)
    if any(tok in clean_mor.lower() for tok in _G2C_UNDERWRITER_TOKENS):
        raise InsurancePolicyError('G2C cannot act as insurance MoR; disclose the licensed insurer/partner')
    if any(tok in clean_uw.lower() for tok in _G2C_UNDERWRITER_TOKENS):
        raise InsurancePolicyError('G2C cannot self-underwrite insurance; disclose the licensed insurer')


@dataclass(frozen=True)
class InsuranceQuoteRequest:
    destination_country: str
    residence_country: str
    trip_start: date
    trip_end: date
    traveler_count: int
    age_band: str
    currency: str = 'USD'
    extra_fields: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        dest = _require_non_blank(self.destination_country, 'destination_country', max_len=2).upper()
        res = _require_non_blank(self.residence_country, 'residence_country', max_len=2).upper()
        if not _ISO2_RE.fullmatch(dest) or not _ISO2_RE.fullmatch(res):
            raise InsuranceValidationError('destination_country and residence_country must be ISO-2 codes')
        start = _require_strict_date(self.trip_start, 'trip_start')
        end = _require_strict_date(self.trip_end, 'trip_end')
        if end <= start:
            raise InsuranceValidationError('trip_end must be strictly after trip_start')
        _require_strict_int(self.traveler_count, 'traveler_count', min_value=1, max_value=20)
        band = _validate_age_band(self.age_band)
        clean_currency = validate_currency(self.currency)
        if self.extra_fields:
            assert_no_insurance_pii(dict(self.extra_fields), context='insurance_quote_request')
        object.__setattr__(self, 'destination_country', dest)
        object.__setattr__(self, 'residence_country', res)
        object.__setattr__(self, 'age_band', band)
        object.__setattr__(self, 'currency', clean_currency)

    @property
    def trip_days(self) -> int:
        return (self.trip_end - self.trip_start).days

    def to_payload(self) -> dict[str, Any]:
        return {
            'destination_country': self.destination_country,
            'residence_country': self.residence_country,
            'trip_start': self.trip_start.isoformat(),
            'trip_end': self.trip_end.isoformat(),
            'traveler_count': self.traveler_count,
            'age_band': self.age_band,
            'currency': self.currency,
        }


@dataclass(frozen=True)
class InsuranceQuote:
    quote_id: str
    supplier_id: str
    mor_entity: str
    underwriter_name: str
    product_name: str
    coverage_summary: str
    policy_terms_url: str
    gross_amount_minor: int
    taxes_and_fees_minor: int
    currency: str
    quoted_at: datetime
    expires_at: datetime
    cancellation_summary: str
    legal_entity: Literal['HK'] = LEGAL_ENTITY
    mode: Literal['L2'] = MODE
    verified_status: Literal['verified', 'unknown'] = 'unknown'

    def __post_init__(self) -> None:
        assert_licensed_insurer_disclosure(
            legal_entity=self.legal_entity,
            mode=self.mode,
            mor_entity=self.mor_entity,
            underwriter_name=self.underwriter_name,
        )
        _require_non_blank(self.quote_id, 'quote_id', max_len=128)
        _require_non_blank(self.supplier_id, 'supplier_id', max_len=64)
        clean_name = _require_non_blank(self.product_name, 'product_name', max_len=160)
        clean_cov = _require_non_blank(self.coverage_summary, 'coverage_summary', max_len=500)
        clean_cancel = _require_non_blank(self.cancellation_summary, 'cancellation_summary', max_len=300)
        clean_terms = _validate_https_doc_url(self.policy_terms_url, 'policy_terms_url')
        _require_strict_int(self.gross_amount_minor, 'gross_amount_minor', min_value=0)
        _require_strict_int(self.taxes_and_fees_minor, 'taxes_and_fees_minor', min_value=0)
        if self.taxes_and_fees_minor > self.gross_amount_minor:
            raise InsuranceValidationError('taxes_and_fees_minor cannot exceed gross_amount_minor')
        clean_currency = validate_currency(self.currency)
        quoted = _require_aware_utc(self.quoted_at, 'quoted_at')
        expires = _require_aware_utc(self.expires_at, 'expires_at')
        if expires <= quoted:
            raise InsuranceValidationError('expires_at must be after quoted_at')
        assert_no_insurance_pii(
            {
                'mor_entity': self.mor_entity,
                'underwriter_name': self.underwriter_name,
                'product_name': clean_name,
                'coverage_summary': clean_cov,
                'cancellation_summary': clean_cancel,
            },
            context='insurance_quote',
        )
        object.__setattr__(self, 'product_name', clean_name)
        object.__setattr__(self, 'coverage_summary', clean_cov)
        object.__setattr__(self, 'cancellation_summary', clean_cancel)
        object.__setattr__(self, 'policy_terms_url', clean_terms)
        object.__setattr__(self, 'currency', clean_currency)
        object.__setattr__(self, 'quoted_at', quoted)
        object.__setattr__(self, 'expires_at', expires)

    @property
    def disclosure_en(self) -> str:
        return (
            f'Underwritten and issued by licensed insurer {self.underwriter_name} '
            f'(Merchant of Record: {self.mor_entity}). G2C is not an insurer and does not self-underwrite.'
        )

    @property
    def disclosure_zh(self) -> str:
        return (
            f'本保单由持牌保险公司 {self.underwriter_name} 承保与签发'
            f'（收款方 MoR：{self.mor_entity}）。G2C 非保险机构，不自行承保。'
        )

    def to_quote(self) -> Quote:
        return Quote(
            quote_id=self.quote_id,
            supplier_id=self.supplier_id,
            mor_entity=self.mor_entity,
            seller_name=self.underwriter_name,
            legal_entity=self.legal_entity,
            mode=self.mode,
            product_type='insurance',
            bundle_category='insurance',
            amount_minor=self.gross_amount_minor,
            taxes_and_fees_minor=self.taxes_and_fees_minor,
            currency=self.currency,
            quoted_at=self.quoted_at,
            expires_at=self.expires_at,
            cancellation_summary=self.cancellation_summary,
            verified_status=self.verified_status,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            'quote_id': self.quote_id,
            'supplier_id': self.supplier_id,
            'legal_entity': self.legal_entity,
            'mode': self.mode,
            'mor_entity': self.mor_entity,
            'underwriter_name': self.underwriter_name,
            'product_name': self.product_name,
            'coverage_summary': self.coverage_summary,
            'policy_terms_url': self.policy_terms_url,
            'gross_amount_minor': self.gross_amount_minor,
            'taxes_and_fees_minor': self.taxes_and_fees_minor,
            'currency': self.currency,
            'quoted_at': self.quoted_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'cancellation_summary': self.cancellation_summary,
            'disclosure_en': self.disclosure_en,
            'disclosure_zh': self.disclosure_zh,
            'verified_status': self.verified_status,
        }


@dataclass(frozen=True)
class InsurancePolicyRequest:
    order_id: str
    quote_id: str
    client_request_id: str
    policyholder_email: str
    traveler_count: int
    age_band: str
    currency: str = 'USD'
    extra_fields: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        _require_non_blank(self.order_id, 'order_id', max_len=128)
        _require_non_blank(self.quote_id, 'quote_id', max_len=128)
        _require_non_blank(self.client_request_id, 'client_request_id', max_len=128)
        email = _require_non_blank(self.policyholder_email, 'policyholder_email', max_len=254)
        if '@' not in email:
            raise InsuranceValidationError('policyholder_email must contain @')
        _require_strict_int(self.traveler_count, 'traveler_count', min_value=1, max_value=20)
        band = _validate_age_band(self.age_band)
        clean_currency = validate_currency(self.currency)
        scan: dict[str, Any] = {
            'order_id': self.order_id,
            'quote_id': self.quote_id,
            'client_request_id': self.client_request_id,
            'policyholder_email': email,
        }
        if self.extra_fields:
            scan['extra_fields'] = dict(self.extra_fields)
        assert_no_insurance_pii(scan, context='insurance_policy_request')
        object.__setattr__(self, 'policyholder_email', email)
        object.__setattr__(self, 'age_band', band)
        object.__setattr__(self, 'currency', clean_currency)

    def to_payload(self) -> dict[str, Any]:
        return {
            'order_id': self.order_id,
            'quote_id': self.quote_id,
            'policyholder_email': self.policyholder_email,
            'traveler_count': self.traveler_count,
            'age_band': self.age_band,
            'currency': self.currency,
        }


@dataclass(frozen=True)
class InsurancePolicyResult:
    supplier_id: str
    policy_id: str
    order_id: str
    mor_entity: str
    underwriter_name: str
    status: Literal['confirmed', 'pending', 'unknown', 'failed']
    policy_number: str | None
    gross_amount_minor: int
    currency: str
    certificate_url: str | None = None
    legal_entity: Literal['HK'] = LEGAL_ENTITY
    mode: Literal['L2'] = MODE

    def __post_init__(self) -> None:
        assert_licensed_insurer_disclosure(
            legal_entity=self.legal_entity,
            mode=self.mode,
            mor_entity=self.mor_entity,
            underwriter_name=self.underwriter_name,
        )
        _require_non_blank(self.policy_id, 'policy_id', max_len=128)
        _require_strict_int(self.gross_amount_minor, 'gross_amount_minor', min_value=0)
        validate_currency(self.currency)
        if self.certificate_url is not None:
            _validate_https_doc_url(self.certificate_url, 'certificate_url')
        assert_no_insurance_pii(
            {
                'supplier_id': self.supplier_id,
                'policy_id': self.policy_id,
                'order_id': self.order_id,
                'mor_entity': self.mor_entity,
                'underwriter_name': self.underwriter_name,
                'status': self.status,
                'policy_number': self.policy_number,
                'currency': self.currency,
                'certificate_url': self.certificate_url,
            },
            context='insurance_policy_result',
        )


@dataclass(frozen=True)
class InsurancePolicyStatusResult:
    supplier_id: str
    policy_id: str
    verdict: SupplierVerdict
    raw_status: str
    policy_number: str | None = None

    def __post_init__(self) -> None:
        assert_no_insurance_pii(
            {
                'supplier_id': self.supplier_id,
                'policy_id': self.policy_id,
                'verdict': self.verdict,
                'raw_status': self.raw_status,
                'policy_number': self.policy_number,
            },
            context='insurance_policy_status_result',
        )


@dataclass(frozen=True)
class InsuranceCancelResult:
    supplier_id: str
    policy_id: str
    status: Literal['cancelled', 'rejected', 'pending']
    refunded_amount_minor: int
    currency: str
    reason: str = ''

    def __post_init__(self) -> None:
        _require_strict_int(self.refunded_amount_minor, 'refunded_amount_minor', min_value=0)
        validate_currency(self.currency)
        assert_no_insurance_pii(
            {
                'supplier_id': self.supplier_id,
                'policy_id': self.policy_id,
                'status': self.status,
                'currency': self.currency,
                'reason': self.reason,
            },
            context='insurance_cancel_result',
        )


class InsuranceSupplierAdapter(ABC):
    """Unified embedded insurance adapter slot (legal_entity='HK', mode='L2')."""

    supplier_id: str
    legal_entity: Literal['HK'] = LEGAL_ENTITY
    mode: Literal['L2'] = MODE

    @abstractmethod
    def quote_policies(self, req: InsuranceQuoteRequest) -> list[InsuranceQuote]: ...

    @abstractmethod
    def issue_policy(self, req: InsurancePolicyRequest) -> InsurancePolicyResult: ...

    @abstractmethod
    def get_policy_status(self, policy_id: str) -> InsurancePolicyStatusResult: ...

    @abstractmethod
    def cancel_policy(self, policy_id: str, *, idempotency_key: str | None = None) -> InsuranceCancelResult: ...


__all__ = (
    'LEGAL_ENTITY',
    'MODE',
    'InsuranceCancelResult',
    'InsurancePolicyError',
    'InsurancePolicyRejectedError',
    'InsurancePolicyRequest',
    'InsurancePolicyResult',
    'InsurancePolicyStatusResult',
    'InsuranceQuote',
    'InsuranceQuoteRequest',
    'InsuranceSupplierAdapter',
    'InsuranceSupplierError',
    'InsuranceValidationError',
    'SupplierAuthError',
    'SupplierNotConfiguredError',
    'SupplierProtocolError',
    'SupplierTimeoutUnknownError',
    'assert_licensed_insurer_disclosure',
    'assert_no_insurance_pii',
    'encode_path_segment',
)
