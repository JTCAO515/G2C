"""English expense receipt export generator from cj_commerce_orders (ADR-0018 Wave C5).

Supports:
  - General commerce orders (eSIM, hotels, transfers, logistics, etc.)
  - Pilot-city experience deposits
  - Embedded insurance receipts
  - Guangzhou bilingual business escort per-visit receipts (gz_business_escort_zh_en)
  - China medical escort per-visit receipts (cn_medical_escort)

Hard compliance & privacy invariants:
  - Generates structured JSON + printable plain text + XSS-escaped HTML invoices.
  - Clearly discloses seller, MoR, legal entity (CN_GZ / HK / US_NM), tax breakdown, currency,
    payment status, and fulfillment status.
  - Medical escort receipts MANDATORILY carry the exact banner:
      "Service Fee Only — Paid by Traveler; No Hospital Commission"
    and reject any hospital_commission / referral_fee / diagnosis / dosage / cure claim.
  - Zero passport numbers, dates of birth (DOB), payment card PANs, or CVVs ever appear in
    exported payloads or stored metadata rows (allowlisted fields + recursive PII/redline checks).
  - Refuses to export personalized receipts for erased orders.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import csv
import hashlib
import html
import io
import json
import os
import re
import secrets
from typing import Any, Literal, Mapping, Sequence
import unicodedata

from ..currency import ZERO_DECIMAL_CURRENCIES as _ZERO_DECIMAL_CURRENCIES, format_iso4217_minor
from ..orders.pii_guard import (
    SensitiveDataError,
    assert_no_sensitive_data,
    generate_safe_opaque_id,
    is_dob_key,
    redact_for_log,
)
from ..orders.repository import CommerceOrder
from ..orders.state_machine import OrderStatus, PaymentStatus, RefundStatus
from ..pharmacy.bilingual_meds import assert_no_medical_redline
from ..registry import CommerceSwitches, LegalEntity
from ..suppliers.esim.base import utc_now, validate_currency

ExportFormat = Literal['json', 'text', 'html']
ServiceCategory = Literal[
    'general_commerce',
    'gz_business_escort_zh_en',
    'cn_medical_escort',
    'experience_deposit',
    'insurance',
]

SERVICE_CATEGORIES: frozenset[str] = frozenset((
    'general_commerce',
    'gz_business_escort_zh_en',
    'cn_medical_escort',
    'experience_deposit',
    'insurance',
))
EXPORT_FORMATS: frozenset[str] = frozenset(('json', 'text', 'html'))

BUSINESS_ESCORT_PRODUCT_CODE = 'gz_business_escort_zh_en'
MEDICAL_ESCORT_PRODUCT_CODE = 'cn_medical_escort'
MEDICAL_FEE_DISCLOSURE_EN = 'Service Fee Only — Paid by Traveler; No Hospital Commission'

LEGAL_ENTITY_DISPLAY_NAMES: Mapping[LegalEntity, str] = {
    'CN_GZ': 'Guangzhou Chuangjing Technology Co., Ltd. (CN_GZ)',
    'HK': 'Go2China Hong Kong Limited (HK)',
    'US_NM': 'Go2China US LLC (New Mexico, US_NM)',
}

_RECEIPT_NUMBER_RE = re.compile(r'^G2C-[A-Z0-9-]{6,64}$')
_RECEIPT_ID_RE = re.compile(r'^er_[0-9a-f]{32}$')
_SAFE_ENTITLEMENT_KEYS: frozenset[str] = frozenset((
    'service_code',
    'service_date',
    'city',
    'duration_label',
    'session_reference',
    'experience_type',
    'merchant_id',
))


class ExpenseReceiptError(ValueError):
    """Raised when an expense receipt cannot be generated safely or violates compliance guards."""


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ExpenseReceiptError(f'{field_name} must be timezone-aware')
    return value.astimezone(timezone.utc)


def _require_strict_int(value: object, field_name: str, *, min_value: int = 0) -> int:
    if type(value) is not int or value < min_value:
        raise ExpenseReceiptError(f'{field_name} must be an integer >= {min_value}')
    return value


_DASH_TRANSLATION = str.maketrans({
    '\u2010': '-',
    '\u2011': '-',
    '\u2012': '-',
    '\u2013': '-',
    '\u2014': '-',
    '\u2015': '-',
    '\u2212': '-',
    '\ufe58': '-',
    '\ufe63': '-',
    '\uff0d': '-',
})
_NMPA_APPROVAL_RE = re.compile(r'(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})')
_EAN13_CANDIDATE_RE = re.compile(r'(?<!\d)(69[0-9]{11})(?!\d)')
_SPACED_CN_ID_RE = re.compile(
    r'(?<![0-9])[1-9]\d{5}[\s.\-]?(?:19|20)\d{2}[\s.\-]?(?:0[1-9]|1[0-2])[\s.\-]?(?:0[1-9]|[12]\d|3[01])[\s.\-]?\d{3}[\dXx](?![0-9])'
)
_LABELED_ID_RE = re.compile(
    r'(?i)(?:身份证(?:号|号码)?|居民身份证|national\s*id(?:\s*(?:no\.?|number|#))?)\s*[:：#=\-]?\s*[0-9][0-9\s.\-]{13,21}[0-9Xx]?'
)
_SPACED_PASSPORT_LABEL_RE = re.compile(
    r'(?i)(?:\b(?:passport|passeport|pasaporte|reisepass)\b|护照(?:号|号码)?|パスポート|여권|паспорт)'
    r'\s*(?:no\.?|nr\.?|num(?:ber)?|#|号(?:码)?|番号|번호)?\s*[:：#=\-]?\s*'
    r'(?:[A-Z]{1,2}[\s\-]?[0-9](?:[\s\-]?[0-9]){5,8}|[0-9](?:[\s\-]?[0-9]){7,8})(?![A-Za-z0-9])'
)
_SPACED_PASSPORT_TOKEN_RE = re.compile(
    r'(?i)(?<![A-Za-z0-9])(?:[EGDPKSW][\s\-]?[0-9]{4}[\s\-]?[0-9]{4}|[A-Z]{2}[\s\-]?[0-9]{3}[\s\-]?[0-9]{4})(?![A-Za-z0-9])'
)
_UNIONPAY_BIN_RE = re.compile(r'(?<!\d)62(?:[\s\-]?\d){14,17}(?!\d)')
_LABELED_BANK_CARD_RE = re.compile(
    r'(?i)(?:银行卡(?:号|号码)?|储蓄卡号?|借记卡号?|信用卡号?|bank\s*(?:card|account)(?:\s*(?:no\.?|number|#))?)\s*[:：#=\-]?\s*(?:\d[\s\-]?){12,19}'
)
_CN_PHONE_RE = re.compile(r'(?<![0-9])(?:\+?86[\s.\-]?)?1[3-9]\d[\s.\-]?\d{4}[\s.\-]?\d{4}(?![0-9])')
_US_PHONE_RE = re.compile(r'(?<![0-9])(?:\+?1[\s.\-]?)?(?:\([2-9]\d{2}\)\s*|[2-9]\d{2}[\-.])[2-9]\d{2}[\-.]\d{4}(?![0-9])')
_INTL_PHONE_RE = re.compile(r'(?<![0-9A-Za-z])\+[1-9]\d{0,2}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,4}){2,4}(?![0-9])')
_LABELED_PHONE_RE = re.compile(r'(?i)(?:\b(?:tel|phone|mobile)\b|手机(?:号|号码)?|电话(?:号|号码)?|联系电话)\s*[:：#=\-]?\s*\+?\(?\d[\d\s().\-]{6,}')
_EMAIL_RE = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])')
_WECHAT_ID_RE = re.compile(
    r'(?i)(?:'
    r'(?:微信号|微信\s*ID|wechat\s*(?:id|account|no\.?))\s*[:：#=\-]?\s*[A-Za-z0-9_-]{4,32}|'
    r'(?:\bwechat\b|(?<![A-Za-z0-9])(?:vx|wx))\s*(?:[:：=]|id\s*[:：=]?|号\s*[:：=]?)\s*[A-Za-z0-9_-]{4,32}|'
    r'(?<![A-Za-z0-9_])wxid_[A-Za-z0-9_-]{4,32}(?![A-Za-z0-9_])'
    r')'
)
_HOTEL_ROOM_RE = re.compile(
    r'(?i)(?:'
    r'(?:\b(?:room|rm|suite|ste|apt|apartment|chambre|habitaci[oó]n|zimmer)\b|房间(?:号|号码)?|房号|客房号?|客室(?:番号)?|号室|객실\s*(?:번호)?|комната)\s*(?:no\.?|nr\.?|num(?:ber)?|#|号(?:码)?|番号|번호)?\s*(?:为|是)?\s*[:：#.=\-]?\s*[A-Z]?-?[0-9]{1,5}(?:-[0-9]{1,4})?[A-Z]?|'
    r'(?<![A-Za-z0-9])(?:B?[0-9]{1,2})\s*(?:(?:楼|层)\s*[-#]?\s*[0-9]{2,5}|F(?:\s*[-#]\s*|\s+)[0-9]{2,5})(?:[A-Z]?(?:\s*(?:室|房|号房|号室))?)?(?![A-Za-z0-9])|'
    r'(?<![0-9A-Za-z])\d{2,5}[A-Z]?\s*(?:室|号室|号房|房(?:间)?|호실?)(?![0-9A-Za-z])'
    r')'
)
_STREET_NUMBER_RE = re.compile(r'[\u4e00-\u9fff0-9]{1,16}(?:路|街|道|巷|弄|胡同|大道)\s*[0-9]{1,6}号(?!房|室)')


def normalize_for_security_scan(text: str) -> str:
    """NFKC-fold, strip Unicode Cf/zero-width characters, and unify dash glyphs."""
    nfkc = unicodedata.normalize('NFKC', text)
    no_cf = ''.join(ch for ch in nfkc if unicodedata.category(ch) != 'Cf')
    return no_cf.translate(_DASH_TRANSLATION)


def _is_valid_ean13(digits: str) -> bool:
    if len(digits) != 13 or not digits.isdigit():
        return False
    total = sum(int(ch) * (1 if idx % 2 == 0 else 3) for idx, ch in enumerate(digits[:12]))
    return ((10 - (total % 10)) % 10) == int(digits[12])


def _strip_exempt_tokens(text: str, *, allow_nmpa_and_ean13: bool) -> str:
    cleaned = _STREET_NUMBER_RE.sub(' ', text)
    if allow_nmpa_and_ean13:
        cleaned = _NMPA_APPROVAL_RE.sub(' ', cleaned)
        cleaned = _EAN13_CANDIDATE_RE.sub(
            lambda m: ' ' if _is_valid_ean13(m.group(1)) else m.group(0),
            cleaned,
        )
    return cleaned


def find_extended_pii_reason(
    text: str,
    *,
    forbid_room_number: bool = True,
    allow_nmpa_and_ean13: bool = False,
) -> str | None:
    """Detect normalized personal PII (PRC ID, passport, bank card/BIN, phone, email, WeChat ID, room)."""
    if not isinstance(text, str) or not text:
        return None
    norm = normalize_for_security_scan(text)
    if _LABELED_BANK_CARD_RE.search(norm):
        return 'bank_card_detected'
    if _LABELED_ID_RE.search(norm):
        return 'cn_id_detected'
    if _SPACED_PASSPORT_LABEL_RE.search(norm):
        return 'passport_detected'
    if _EMAIL_RE.search(norm):
        return 'email_detected'
    if _WECHAT_ID_RE.search(norm):
        return 'wechat_id_detected'

    scrubbed = _strip_exempt_tokens(norm, allow_nmpa_and_ean13=allow_nmpa_and_ean13)
    if _SPACED_CN_ID_RE.search(scrubbed):
        return 'cn_id_detected'
    if _UNIONPAY_BIN_RE.search(scrubbed):
        return 'bank_card_detected'
    if _SPACED_PASSPORT_TOKEN_RE.search(scrubbed):
        return 'passport_detected'
    if _CN_PHONE_RE.search(scrubbed) or _US_PHONE_RE.search(scrubbed) or _INTL_PHONE_RE.search(scrubbed) or _LABELED_PHONE_RE.search(scrubbed):
        return 'phone_detected'
    if forbid_room_number and _HOTEL_ROOM_RE.search(scrubbed):
        return 'room_number_detected'
    return None


def _assert_receipt_safe(
    value: Any,
    *,
    context: str,
    allow_medical_banner: bool = False,
    forbid_room_number: bool = False,
) -> None:
    if isinstance(value, str):
        norm = normalize_for_security_scan(value)
        reason = find_extended_pii_reason(norm, forbid_room_number=forbid_room_number)
        if reason is not None:
            raise SensitiveDataError(f'sensitive data forbidden in {context}: {reason}')
        pii_target = _strip_exempt_tokens(norm, allow_nmpa_and_ean13=False)
        assert_no_sensitive_data(pii_target, context=context)
        if allow_medical_banner:
            escaped_banner = html.escape(MEDICAL_FEE_DISCLOSURE_EN, quote=True)
            norm_banner = normalize_for_security_scan(MEDICAL_FEE_DISCLOSURE_EN)
            escaped_norm_banner = html.escape(norm_banner, quote=True)
            sanitized = (
                norm
                .replace(MEDICAL_FEE_DISCLOSURE_EN, ' ')
                .replace(escaped_banner, ' ')
                .replace(norm_banner, ' ')
                .replace(escaped_norm_banner, ' ')
            )
        else:
            sanitized = norm
        assert_no_medical_redline(
            _strip_exempt_tokens(sanitized, allow_nmpa_and_ean13=False),
            context=context,
        )
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            raw_key = str(key).strip()
            key_lower = raw_key.lower()
            if is_dob_key(raw_key):
                raise ExpenseReceiptError(f'date_of_birth key forbidden in {context}: {key_lower}')
            assert_no_sensitive_data({key: None}, context=context)
            assert_no_medical_redline({key: None}, context=context)
            if allow_medical_banner and key_lower == 'fee_disclosure' and item == MEDICAL_FEE_DISCLOSURE_EN:
                continue
            _assert_receipt_safe(
                item,
                context=f'{context}.{key_lower}',
                allow_medical_banner=allow_medical_banner,
                forbid_room_number=forbid_room_number,
            )
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            _assert_receipt_safe(
                item,
                context=context,
                allow_medical_banner=allow_medical_banner,
                forbid_room_number=forbid_room_number,
            )
        return
    assert_no_sensitive_data(value, context=context)
    assert_no_medical_redline(value, context=context)


def format_minor_amount(amount_minor: int, currency: str) -> str:
    """Format an integer minor-unit amount deterministically for printable English receipts."""
    _require_strict_int(amount_minor, 'amount_minor', min_value=0)
    return format_iso4217_minor(amount_minor, currency, thousands_sep=False)


@dataclass(frozen=True)
class ReceiptLineItem:
    description: str
    quantity: int
    unit_amount_minor: int
    amount_minor: int

    def __post_init__(self) -> None:
        if not isinstance(self.description, str) or not self.description.strip():
            raise ExpenseReceiptError('line item description is required')
        desc = self.description.strip()
        if len(desc) > 240:
            raise ExpenseReceiptError('line item description must be <= 240 characters')
        _require_strict_int(self.quantity, 'line_item.quantity', min_value=1)
        _require_strict_int(self.unit_amount_minor, 'line_item.unit_amount_minor', min_value=0)
        _require_strict_int(self.amount_minor, 'line_item.amount_minor', min_value=0)
        if self.quantity * self.unit_amount_minor != self.amount_minor:
            raise ExpenseReceiptError('line item amount_minor must equal quantity * unit_amount_minor')
        _assert_receipt_safe(desc, context='expense_receipt.line_item')
        object.__setattr__(self, 'description', desc)

    def to_dict(self, currency: str) -> dict[str, object]:
        return {
            'description': self.description,
            'quantity': self.quantity,
            'unit_amount_minor': self.unit_amount_minor,
            'amount_minor': self.amount_minor,
            'amount_formatted': format_minor_amount(self.amount_minor, currency),
        }


@dataclass(frozen=True)
class ReceiptMetadataRecord:
    """Row model matching public.cj_commerce_expense_receipts."""

    receipt_id: str
    order_id: str
    account_id: str | None
    receipt_number: str
    legal_entity: LegalEntity
    service_category: ServiceCategory
    export_format: ExportFormat
    currency: str
    gross_amount_minor: int
    tax_amount_minor: int
    redacted_summary: Mapping[str, Any]
    content_sha256: str
    generated_at: datetime
    erased_at: datetime | None = None

    def __post_init__(self) -> None:
        if not _RECEIPT_ID_RE.fullmatch(self.receipt_id):
            raise ExpenseReceiptError('receipt_id must match er_<32 hex>')
        if not _RECEIPT_NUMBER_RE.fullmatch(self.receipt_number):
            raise ExpenseReceiptError('invalid receipt_number format')
        if self.service_category not in SERVICE_CATEGORIES:
            raise ExpenseReceiptError(f'unsupported service_category: {self.service_category!r}')
        if self.export_format not in EXPORT_FORMATS:
            raise ExpenseReceiptError(f'unsupported export_format: {self.export_format!r}')
        if self.legal_entity not in ('CN_GZ', 'HK', 'US_NM'):
            raise ExpenseReceiptError(f'unsupported legal_entity: {self.legal_entity!r}')
        validate_currency(self.currency)
        _require_strict_int(self.gross_amount_minor, 'gross_amount_minor', min_value=0)
        _require_strict_int(self.tax_amount_minor, 'tax_amount_minor', min_value=0)
        if self.tax_amount_minor > self.gross_amount_minor:
            raise ExpenseReceiptError('tax_amount_minor cannot exceed gross_amount_minor')
        if not re.fullmatch(r'^[0-9a-f]{64}$', self.content_sha256):
            raise ExpenseReceiptError('content_sha256 must be 64 lowercase hex chars')
        if self.erased_at is not None and (self.account_id is not None or dict(self.redacted_summary)):
            raise ExpenseReceiptError('erased receipt metadata must clear account_id and redacted_summary')
        if (
            self.service_category == MEDICAL_ESCORT_PRODUCT_CODE
            and self.erased_at is None
            and self.redacted_summary.get('fee_disclosure') != MEDICAL_FEE_DISCLOSURE_EN
        ):
            raise ExpenseReceiptError(
                f'cn_medical_escort receipt requires fee_disclosure={MEDICAL_FEE_DISCLOSURE_EN!r}'
            )
        _assert_receipt_safe(
            {
                'receipt_id': self.receipt_id,
                'order_id': self.order_id,
                'receipt_number': self.receipt_number,
                'account_id': self.account_id,
            },
            context='expense_receipt_metadata',
        )
        _assert_receipt_safe(
            dict(self.redacted_summary),
            context='expense_receipt_metadata.redacted_summary',
            allow_medical_banner=(self.service_category == MEDICAL_ESCORT_PRODUCT_CODE),
        )


@dataclass(frozen=True)
class ExpenseReceipt:
    receipt_id: str
    receipt_number: str
    order_id: str
    account_id: str
    legal_entity: LegalEntity
    legal_entity_name: str
    seller_name: str
    mor_entity: str
    mode: str
    supplier_id: str
    product_type: str
    service_category: ServiceCategory
    export_format: ExportFormat
    currency: str
    gross_amount_minor: int
    tax_amount_minor: int | None
    net_amount_minor: int | None
    payment_status: str
    fulfillment_status: str
    refund_status: str
    line_items: tuple[ReceiptLineItem, ...]
    fee_disclosure: str | None
    notes: tuple[str, ...]
    generated_at: datetime
    json_payload: Mapping[str, Any]
    plain_text: str
    html: str
    content_sha256: str
    total_label: str = 'Total Paid'
    tax_status: Literal['known', 'unknown'] = 'known'

    def metadata_record(self) -> ReceiptMetadataRecord:
        tax_known = self.tax_amount_minor is not None
        redacted: dict[str, Any] = {
            'receipt_number': self.receipt_number,
            'seller_name': self.seller_name,
            'mor_entity': self.mor_entity,
            'service_category': self.service_category,
            'payment_status': self.payment_status,
            'fulfillment_status': self.fulfillment_status,
            'refund_status': self.refund_status,
            'total_label': self.total_label,
            'currency': self.currency,
            'gross_amount_formatted': format_minor_amount(self.gross_amount_minor, self.currency),
            'tax_status': 'known' if tax_known else 'unknown',
            'tax_amount_formatted': (
                format_minor_amount(self.tax_amount_minor, self.currency)
                if tax_known and self.tax_amount_minor is not None
                else 'Unknown'
            ),
        }
        if self.fee_disclosure is not None:
            redacted['fee_disclosure'] = self.fee_disclosure
        return ReceiptMetadataRecord(
            receipt_id=self.receipt_id,
            order_id=self.order_id,
            account_id=self.account_id,
            receipt_number=self.receipt_number,
            legal_entity=self.legal_entity,
            service_category=self.service_category,
            export_format=self.export_format,
            currency=self.currency,
            gross_amount_minor=self.gross_amount_minor,
            # DB column public.cj_commerce_expense_receipts.tax_amount_minor is NOT NULL DEFAULT 0;
            # redacted_summary.tax_status='unknown' and tax_amount_formatted='Unknown' preserve unknown-tax semantics.
            tax_amount_minor=0 if self.tax_amount_minor is None else self.tax_amount_minor,
            redacted_summary=redacted,
            content_sha256=self.content_sha256,
            generated_at=self.generated_at,
        )


def _infer_service_category(
    order: CommerceOrder,
    explicit: ServiceCategory | None,
) -> ServiceCategory:
    raw_code = str(
        order.entitlement_payload.get('service_code')
        or order.disclosure_snapshot.get('service_code')
        or ''
    ).strip().lower()
    product_type = str(order.product_type or '').strip().lower()
    inferred: ServiceCategory
    if raw_code == MEDICAL_ESCORT_PRODUCT_CODE or product_type == MEDICAL_ESCORT_PRODUCT_CODE:
        inferred = 'cn_medical_escort'
    elif raw_code == BUSINESS_ESCORT_PRODUCT_CODE or product_type == BUSINESS_ESCORT_PRODUCT_CODE:
        inferred = 'gz_business_escort_zh_en'
    elif product_type == 'insurance':
        inferred = 'insurance'
    elif product_type == 'voucher' and order.entitlement_payload.get('experience_type'):
        inferred = 'experience_deposit'
    else:
        inferred = 'general_commerce'

    if explicit is not None:
        if explicit not in SERVICE_CATEGORIES:
            raise ExpenseReceiptError(f'unsupported service_category: {explicit!r}')
        # Prevent downgrading a medical escort order to suppress the mandatory disclosure banner.
        if inferred == 'cn_medical_escort' and explicit != 'cn_medical_escort':
            raise ExpenseReceiptError('cn_medical_escort orders must use service_category=cn_medical_escort')
        return explicit
    return inferred


def _default_line_description(
    service_category: ServiceCategory,
    order: CommerceOrder,
    safe_meta: Mapping[str, str],
) -> str:
    city = safe_meta.get('city', '').strip()
    duration = safe_meta.get('duration_label', '').strip()
    if service_category == 'gz_business_escort_zh_en':
        suffix = f' ({duration})' if duration else ''
        return f'Guangzhou Bilingual Business Escort — Per-Visit Service Fee{suffix}'
    if service_category == 'cn_medical_escort':
        loc = f' in {city}' if city else ' in China'
        suffix = f' ({duration})' if duration else ''
        return f'Medical Escort & Translation Assistance{loc} — Per-Visit Service Fee Only{suffix}'
    if service_category == 'experience_deposit':
        exp_type = safe_meta.get('experience_type', 'experience')
        return f'Experience Reservation Deposit ({exp_type})'
    if service_category == 'insurance':
        return 'Embedded Travel Insurance Policy (Underwritten by Licensed Insurer)'
    return f'Go2China Order Service ({order.product_type})'


def _build_receipt_number(
    order: CommerceOrder,
    explicit: str | None,
    *,
    export_format: ExportFormat = 'json',
    revision_seed: str = '',
) -> str:
    if explicit is not None:
        cleaned = explicit.strip().upper()
        if not _RECEIPT_NUMBER_RE.fullmatch(cleaned):
            raise ExpenseReceiptError('receipt_number must match ^G2C-[A-Z0-9-]{6,64}$')
        return cleaned
    entity_token = order.legal_entity.replace('_', '')
    suffix = order.order_id.removeprefix('co_')[:12].upper()
    rev_material = (
        f'{order.order_id}:{order.payment_status.value}:{order.fulfillment_status.value}:'
        f'{order.refund_status.value}:{order.gross_amount_minor}:{order.currency}:'
        f'{export_format}:{revision_seed}'
    ).encode('utf-8')
    # Prefix revision token with 'R' so an all-digit 12-char order suffix followed by hex digits
    # can never accidentally form a 13–19 digit Luhn-valid payment-card false positive in pii_guard.
    rev_token = 'R' + hashlib.sha256(rev_material).hexdigest()[:7].upper()
    candidate = f'G2C-{entity_token}-{suffix}-{rev_token}'
    if not _RECEIPT_NUMBER_RE.fullmatch(candidate):
        raise ExpenseReceiptError('failed to derive valid receipt_number from order_id')
    return candidate


def _resolve_total_label(order: CommerceOrder) -> str:
    """Resolve an honest total line label from payment, fulfillment, and refund states.

    Unpaid, pending, failed/void, refunded, partially refunded, refunding, or unverified orders
    must NEVER be labeled 'Total Paid'.
    """
    payment = order.payment_status.value
    fulfillment = order.fulfillment_status.value
    refund = order.refund_status.value

    if payment in ('UNPAID', 'PENDING') or fulfillment in ('QUOTED', 'PAYMENT_PENDING'):
        return 'Order Amount (Unpaid)'
    if payment == 'FAILED' or fulfillment == 'FAILED':
        return 'Order Amount (Void / Failed)'
    if payment == 'REFUNDED' or refund == 'REFUNDED' or fulfillment == 'REFUNDED':
        return 'Original Amount (Refunded / Void)'
    if payment == 'PARTIALLY_REFUNDED' or refund == 'PARTIALLY_REFUNDED' or fulfillment == 'PARTIALLY_REFUNDED':
        return 'Gross Charged (Partially Refunded)'
    if payment == 'REFUNDING' or refund == 'REFUNDING' or fulfillment == 'REFUNDING':
        return 'Gross Charged (Refund Pending)'
    if fulfillment == 'UNKNOWN':
        return 'Order Amount (Pending Verification)'
    if payment == 'PAID' and fulfillment in ('PAID', 'BOOKING', 'CONFIRMED') and refund in ('NONE', 'FAILED'):
        return 'Total Paid'
    return 'Order Amount'


def _render_plain_text(payload: Mapping[str, Any]) -> str:
    total_label = str(payload.get('total_label') or 'Order Amount')
    lines = [
        'EXPENSE RECEIPT (ENGLISH)',
        '=' * 56,
        f"Receipt No:         {payload['receipt_number']}",
        f"Order ID:           {payload['order_id']}",
        f"Generated At (UTC): {payload['generated_at']}",
        f"Legal Entity:       {payload['legal_entity_name']}",
        f"Seller:             {payload['seller_name']}",
        f"Merchant of Record: {payload['mor_entity']}",
        f"Service Category:   {payload['service_category']}",
        f"Fulfillment Mode:   {payload['mode']}",
        f"Payment Status:     {payload['payment_status']}",
        f"Order Status:       {payload['fulfillment_status']}",
        f"Refund Status:      {payload['refund_status']}",
        f"Currency:           {payload['currency']}",
        '-' * 56,
        'LINE ITEMS:',
    ]
    for item in payload['line_items']:
        lines.append(f"  - {item['description']} x{item['quantity']}  {item['amount_formatted']}")
    lines.extend([
        '-' * 56,
        f"Subtotal (excl. tax): {payload['net_amount_formatted']}",
        f"Taxes & Fees:         {payload['tax_amount_formatted']}",
        f"{total_label + ':':<22}{payload['gross_amount_formatted']}",
    ])
    if payload.get('fee_disclosure'):
        lines.extend(['', f"DISCLOSURE: {payload['fee_disclosure']}"])
    if payload.get('notes'):
        lines.append('')
        lines.append('NOTES:')
        for note in payload['notes']:
            lines.append(f'  * {note}')
    return '\n'.join(lines) + '\n'


def _render_html(payload: Mapping[str, Any]) -> str:
    esc = lambda val: html.escape(str(val), quote=True)
    rows = ''.join(
        '<tr>'
        f"<td>{esc(item['description'])}</td>"
        f"<td style=\"text-align:right\">{esc(item['quantity'])}</td>"
        f"<td style=\"text-align:right\">{esc(item['amount_formatted'])}</td>"
        '</tr>'
        for item in payload['line_items']
    )
    disclosure_block = (
        f"<p class=\"disclosure\"><strong>{esc(payload['fee_disclosure'])}</strong></p>"
        if payload.get('fee_disclosure')
        else ''
    )
    notes_block = (
        '<ul>' + ''.join(f'<li>{esc(n)}</li>' for n in payload['notes']) + '</ul>'
        if payload.get('notes')
        else ''
    )
    return (
        '<!DOCTYPE html>'
        '<html lang="en"><head><meta charset="utf-8">'
        f"<title>Expense Receipt {esc(payload['receipt_number'])}</title>"
        '<style>'
        'body{font-family:system-ui,-apple-system,sans-serif;max-width:720px;margin:24px auto;color:#111;line-height:1.45}'
        'table{width:100%;border-collapse:collapse;margin:16px 0}'
        'th,td{border-bottom:1px solid #ddd;padding:8px 6px;text-align:left}'
        '.disclosure{padding:10px 12px;border:1px solid #333;background:#f7f7f7;margin:16px 0}'
        '.totals td{border-bottom:none;padding:4px 6px}'
        '</style></head><body>'
        '<h1>Expense Receipt</h1>'
        f"<p><strong>Receipt No:</strong> {esc(payload['receipt_number'])}<br>"
        f"<strong>Order ID:</strong> {esc(payload['order_id'])}<br>"
        f"<strong>Issued (UTC):</strong> {esc(payload['generated_at'])}<br>"
        f"<strong>Legal Entity:</strong> {esc(payload['legal_entity_name'])}<br>"
        f"<strong>Seller:</strong> {esc(payload['seller_name'])}<br>"
        f"<strong>Merchant of Record:</strong> {esc(payload['mor_entity'])}<br>"
        f"<strong>Service Category:</strong> {esc(payload['service_category'])}<br>"
        f"<strong>Currency:</strong> {esc(payload['currency'])}<br>"
        f"<strong>Payment Status:</strong> {esc(payload['payment_status'])} | "
        f"<strong>Order Status:</strong> {esc(payload['fulfillment_status'])} | "
        f"<strong>Refund Status:</strong> {esc(payload['refund_status'])}</p>"
        f'{disclosure_block}'
        '<table><thead><tr><th>Description</th><th style="text-align:right">Qty</th>'
        '<th style="text-align:right">Amount</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        '<table class="totals">'
        f"<tr><td>Subtotal (excl. tax)</td><td style=\"text-align:right\">{esc(payload['net_amount_formatted'])}</td></tr>"
        f"<tr><td>Taxes &amp; Fees</td><td style=\"text-align:right\">{esc(payload['tax_amount_formatted'])}</td></tr>"
        f"<tr><td><strong>{esc(payload.get('total_label') or 'Order Amount')}</strong></td><td style=\"text-align:right\"><strong>{esc(payload['gross_amount_formatted'])}</strong></td></tr>"
        '</table>'
        f'{notes_block}'
        '</body></html>'
    )


def generate_expense_receipt(
    order: CommerceOrder,
    *,
    export_format: ExportFormat = 'json',
    service_category: ServiceCategory | None = None,
    line_items: Sequence[ReceiptLineItem] | None = None,
    tax_amount_minor: int | None = None,
    service_description: str | None = None,
    receipt_number: str | None = None,
    extra_notes: Sequence[str] = (),
    now: datetime | None = None,
) -> ExpenseReceipt:
    """Build a PII-free, print-ready English expense receipt (JSON + text + HTML) from a CommerceOrder."""
    if export_format not in EXPORT_FORMATS:
        raise ExpenseReceiptError(f'unsupported export_format: {export_format!r}')
    if order.erased_at is not None or not order.user_id:
        raise ExpenseReceiptError('cannot export an expense receipt for an erased or unlinked order')
    if order.legal_entity not in LEGAL_ENTITY_DISPLAY_NAMES:
        raise ExpenseReceiptError(f'unsupported legal_entity: {order.legal_entity!r}')
    currency = validate_currency(order.currency)
    gross = _require_strict_int(order.gross_amount_minor, 'order.gross_amount_minor', min_value=0)

    # Reject any prohibited PII/DOB/PAN/CVV or medical/commission redline terms in source snapshots.
    _assert_receipt_safe(order.mor_entity, context='expense_receipt.mor_entity')
    _assert_receipt_safe(dict(order.disclosure_snapshot), context='expense_receipt.disclosure_snapshot')

    safe_meta: dict[str, str] = {}
    for key in _SAFE_ENTITLEMENT_KEYS:
        val = order.entitlement_payload.get(key)
        if isinstance(val, str) and val.strip():
            cleaned = val.strip()
            _assert_receipt_safe(cleaned, context=f'expense_receipt.entitlement.{key}')
            safe_meta[key] = cleaned

    resolved_category = _infer_service_category(order, service_category)
    raw_tax = (
        tax_amount_minor
        if tax_amount_minor is not None
        else order.disclosure_snapshot.get('taxes_and_fees_minor')
    )
    tax: int | None
    net: int | None
    tax_status: Literal['known', 'unknown']
    if raw_tax is None:
        tax = None
        net = None
        tax_status = 'unknown'
    else:
        tax = _require_strict_int(raw_tax, 'tax_amount_minor', min_value=0)
        if tax > gross:
            raise ExpenseReceiptError('tax_amount_minor cannot exceed order gross_amount_minor')
        net = gross - tax
        tax_status = 'known'
    total_label = _resolve_total_label(order)

    raw_seller = str(order.disclosure_snapshot.get('actual_seller') or order.mor_entity).strip()
    if not raw_seller:
        raw_seller = order.mor_entity
    _assert_receipt_safe(raw_seller, context='expense_receipt.seller_name')

    if line_items is not None:
        resolved_items = tuple(line_items)
        if not resolved_items:
            raise ExpenseReceiptError('line_items must not be empty when supplied')
        if sum(item.amount_minor for item in resolved_items) != gross:
            raise ExpenseReceiptError('sum of line_items amount_minor must equal order gross_amount_minor')
    else:
        desc = (
            service_description.strip()
            if isinstance(service_description, str) and service_description.strip()
            else _default_line_description(resolved_category, order, safe_meta)
        )
        resolved_items = (
            ReceiptLineItem(
                description=desc,
                quantity=1,
                unit_amount_minor=gross,
                amount_minor=gross,
            ),
        )

    notes_list: list[str] = []
    if safe_meta.get('service_date'):
        notes_list.append(f"Service Date: {safe_meta['service_date']}")
    if safe_meta.get('session_reference'):
        notes_list.append(f"Reference: {safe_meta['session_reference']}")
    if resolved_category == 'gz_business_escort_zh_en':
        notes_list.append('Offline per-visit business escort fee billed separately from app subscriptions.')
    for note in extra_notes:
        cleaned_note = str(note).strip()
        if cleaned_note:
            _assert_receipt_safe(cleaned_note, context='expense_receipt.note')
            notes_list.append(cleaned_note)

    fee_disclosure: str | None = (
        MEDICAL_FEE_DISCLOSURE_EN if resolved_category == 'cn_medical_escort' else None
    )
    if resolved_category == 'cn_medical_escort':
        # Guard against any indirect mention of hospital kickbacks across descriptions/notes.
        for item in resolved_items:
            _assert_receipt_safe(item.description, context='expense_receipt.medical_line_item')
        for note in notes_list:
            _assert_receipt_safe(note, context='expense_receipt.medical_note')

    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
    receipt_id = generate_safe_opaque_id('er', 16)
    resolved_number = _build_receipt_number(
        order,
        receipt_number,
        export_format=export_format,
        revision_seed=f'{stamp.isoformat()}:{receipt_id}',
    )
    entity_name = LEGAL_ENTITY_DISPLAY_NAMES[order.legal_entity]

    json_payload: dict[str, Any] = {
        'schema_version': 'g2c-expense-receipt.v1',
        'receipt_id': receipt_id,
        'receipt_number': resolved_number,
        'order_id': order.order_id,
        'legal_entity': order.legal_entity,
        'legal_entity_name': entity_name,
        'seller_name': raw_seller,
        'mor_entity': order.mor_entity,
        'mode': order.mode,
        'supplier_id': order.supplier_id,
        'product_type': order.product_type,
        'service_category': resolved_category,
        'currency': currency,
        'net_amount_minor': net,
        'tax_amount_minor': tax,
        'tax_status': tax_status,
        'gross_amount_minor': gross,
        'total_label': total_label,
        'net_amount_formatted': format_minor_amount(net, currency) if net is not None else 'Unknown',
        'tax_amount_formatted': format_minor_amount(tax, currency) if tax is not None else 'Unknown',
        'gross_amount_formatted': format_minor_amount(gross, currency),
        'payment_status': order.payment_status.value,
        'fulfillment_status': order.fulfillment_status.value,
        'refund_status': order.refund_status.value,
        'line_items': [item.to_dict(currency) for item in resolved_items],
        'fee_disclosure': fee_disclosure,
        'notes': notes_list,
        'generated_at': stamp.isoformat(),
    }
    _assert_receipt_safe(
        json_payload,
        context='expense_receipt.json_payload',
        allow_medical_banner=(resolved_category == 'cn_medical_escort'),
    )
    plain_text = _render_plain_text(json_payload)
    rendered_html = _render_html(json_payload)
    _assert_receipt_safe(
        plain_text,
        context='expense_receipt.plain_text',
        allow_medical_banner=(resolved_category == 'cn_medical_escort'),
    )
    _assert_receipt_safe(
        rendered_html,
        context='expense_receipt.html',
        allow_medical_banner=(resolved_category == 'cn_medical_escort'),
    )

    canonical = json.dumps(json_payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    content_sha256 = hashlib.sha256(canonical).hexdigest()

    return ExpenseReceipt(
        receipt_id=receipt_id,
        receipt_number=resolved_number,
        order_id=order.order_id,
        account_id=order.user_id,
        legal_entity=order.legal_entity,
        legal_entity_name=entity_name,
        seller_name=raw_seller,
        mor_entity=order.mor_entity,
        mode=order.mode,
        supplier_id=order.supplier_id,
        product_type=order.product_type,
        service_category=resolved_category,
        export_format=export_format,
        currency=currency,
        gross_amount_minor=gross,
        tax_amount_minor=tax,
        net_amount_minor=net,
        payment_status=order.payment_status.value,
        fulfillment_status=order.fulfillment_status.value,
        refund_status=order.refund_status.value,
        line_items=resolved_items,
        fee_disclosure=fee_disclosure,
        notes=tuple(notes_list),
        generated_at=stamp,
        json_payload=json_payload,
        plain_text=plain_text,
        html=rendered_html,
        content_sha256=content_sha256,
        total_label=total_label,
        tax_status=tax_status,
    )


class InMemoryExpenseReceiptRepository:
    def __init__(self) -> None:
        self._by_id: dict[str, ReceiptMetadataRecord] = {}

    def save(self, record: ReceiptMetadataRecord) -> ReceiptMetadataRecord:
        if any(r.receipt_number == record.receipt_number for r in self._by_id.values()):
            raise ExpenseReceiptError(f'duplicate receipt_number: {record.receipt_number}')
        self._by_id[record.receipt_id] = record
        return record

    def get(self, receipt_id: str) -> ReceiptMetadataRecord | None:
        return self._by_id.get(receipt_id)

    def list_for_account(self, account_id: str) -> list[ReceiptMetadataRecord]:
        return [r for r in self._by_id.values() if r.account_id == account_id and r.erased_at is None]


_RECEIPT_COLUMNS = (
    'receipt_id, order_id, account_id, receipt_number, legal_entity, service_category, '
    'export_format, currency, gross_amount_minor, tax_amount_minor, redacted_summary, '
    'content_sha256, generated_at, erased_at'
)
_INSERT_RECEIPT_COLUMNS = (
    'receipt_id, order_id, account_id, receipt_number, legal_entity, service_category, '
    'export_format, currency, gross_amount_minor, tax_amount_minor, redacted_summary, '
    'content_sha256, generated_at'
)


def _row_to_receipt_meta(row: tuple[Any, ...]) -> ReceiptMetadataRecord:
    return ReceiptMetadataRecord(
        receipt_id=row[0],
        order_id=row[1],
        account_id=row[2],
        receipt_number=row[3],
        legal_entity=row[4],
        service_category=row[5],
        export_format=row[6],
        currency=row[7],
        gross_amount_minor=int(row[8]),
        tax_amount_minor=int(row[9]),
        redacted_summary=dict(row[10] or {}),
        content_sha256=row[11],
        generated_at=row[12],
        erased_at=row[13],
    )


class PostgresExpenseReceiptRepository:
    """PostgreSQL repository operating on a scope-bound connection for migration 0079."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def save(self, record: ReceiptMetadataRecord) -> ReceiptMetadataRecord:
        with self._conn.cursor() as cur:
            cur.execute(
                f'INSERT INTO public.cj_commerce_expense_receipts ({_INSERT_RECEIPT_COLUMNS}) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s) '
                f'RETURNING {_RECEIPT_COLUMNS}',
                (
                    record.receipt_id,
                    record.order_id,
                    record.account_id,
                    record.receipt_number,
                    record.legal_entity,
                    record.service_category,
                    record.export_format,
                    record.currency,
                    record.gross_amount_minor,
                    record.tax_amount_minor,
                    json.dumps(dict(record.redacted_summary)),
                    record.content_sha256,
                    record.generated_at,
                ),
            )
            return _row_to_receipt_meta(cur.fetchone())

    def get(self, receipt_id: str) -> ReceiptMetadataRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_RECEIPT_COLUMNS} FROM public.cj_commerce_expense_receipts WHERE receipt_id = %s',
                (receipt_id,),
            )
            row = cur.fetchone()
        return None if row is None else _row_to_receipt_meta(row)


# ---------------------------------------------------------------------------
# Build 110 (B110-3): $9.99 Alipay/WeChat -> Concur/Expensify Business Expense Pack
# ---------------------------------------------------------------------------

SWITCH_EXPENSE_PACK_ENABLED = 'CJ_COMMERCE_EXPENSE_PACK_ENABLED'
EXPENSE_PACK_SKU = 'g2c_expense_pack_en_v1'
EXPENSE_PACK_PRICE_USD_MINOR = 999  # USD 9.99 per trip pack
EXPENSE_PACK_NON_TAX_DISCLAIMER_EN = (
    'Non-Tax-Invoice Summary — Not an official China VAT fapiao. '
    'Provided for overseas corporate expense categorization and multi-currency reconciliation only.'
)
FOREIGN_CARD_FEE_THRESHOLD_CNY_MINOR = 20000  # CNY 200.00
FOREIGN_CARD_FEE_RATE = Decimal('0.03')

WalletPaymentChannel = Literal['alipay', 'wechat_pay', 'g2c_order', 'card', 'cash']
InvoiceCategory = Literal['e_fapiao', 'regular_fapiao', 'special_fapiao', 'non_tax_summary']
ExpenseCategory = Literal[
    'dining',
    'transport',
    'lodging',
    'translation',
    'connectivity',
    'business_service',
    'shopping',
    'other',
]

_WALLET_PAYMENT_CHANNELS: frozenset[str] = frozenset(('alipay', 'wechat_pay', 'g2c_order', 'card', 'cash'))
INVOICE_CATEGORIES: frozenset[str] = frozenset((
    'e_fapiao',
    'regular_fapiao',
    'special_fapiao',
    'non_tax_summary',
))
_INVOICE_CATEGORY_LABELS: Mapping[str, str] = {
    'e_fapiao': 'Digital E-Fapiao (数电票)',
    'regular_fapiao': 'General VAT Fapiao (普通发票)',
    'special_fapiao': 'Special VAT Fapiao (增值税专用发票)',
    'non_tax_summary': 'Non-Tax Expense Summary (非税务报销凭证)',
}
_EXPENSE_CATEGORIES: frozenset[str] = frozenset((
    'dining',
    'transport',
    'lodging',
    'translation',
    'connectivity',
    'business_service',
    'shopping',
    'other',
))
_CONCUR_EXPENSE_TYPE_MAP: Mapping[str, str] = {
    'dining': 'Meals - Business',
    'transport': 'Ground Transportation',
    'lodging': 'Lodging',
    'translation': 'Translation & Interpreter Services',
    'connectivity': 'Telecom / Roaming Data',
    'business_service': 'Business Support Services',
    'shopping': 'Supplies & Incidentals',
    'other': 'Miscellaneous Travel Expense',
}
_EXPENSIFY_CATEGORY_MAP: Mapping[str, str] = {
    'dining': 'Meals & Entertainment',
    'transport': 'Travel - Ground',
    'lodging': 'Lodging',
    'translation': 'Professional Services',
    'connectivity': 'Telecommunications',
    'business_service': 'Professional Services',
    'shopping': 'Office & Travel Supplies',
    'other': 'Other Travel',
}
_PAYMENT_CHANNEL_LABELS: Mapping[str, str] = {
    'alipay': 'Alipay (International Card / Wallet)',
    'wechat_pay': 'WeChat Pay (International Card / Wallet)',
    'g2c_order': 'Go2China Verified Order',
    'card': 'International Card',
    'cash': 'Cash (CNY)',
}
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_CSV_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def is_expense_pack_enabled(
    env: Mapping[str, str] | None = None,
    switches: CommerceSwitches | None = None,
) -> bool:
    """Fail-closed gate for the $9.99 business expense pack endpoint.

    Requires CJ_COMMERCE_ENABLED=on, CJ_COMMERCE_NEW_SALES_PAUSED!=on, AND
    CJ_COMMERCE_EXPENSE_PACK_ENABLED=on. Any missing or invalid value fails closed.
    """
    source = os.environ if env is None else env
    active = CommerceSwitches.from_env(source) if switches is None else switches
    if not active.enabled or active.new_sales_paused:
        return False
    return source.get(SWITCH_EXPENSE_PACK_ENABLED, 'off') == 'on'


def _neutralize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection (OWASP CSV injection defense).

    Strips ALL Unicode Cf format/zero-width characters AND non-whitespace Cc control
    characters (\\x00..\\x08, \\x0b, \\x0c, \\x0e..\\x1f, \\x7f..\\x9f) first, flattens
    \\r\\n, \\n, \\r, \\t, \\u2028, and \\u2029 to spaces, and guards both raw leading
    control/formula prefixes and the first non-whitespace character after any Unicode
    whitespace so '\\x00=CMD|...', '\\x01+1', '\\u2028=1', '\\u200b=1', and '\\u3000+1'
    cannot bypass neutralization.
    """
    stripped = ''.join(
        ch for ch in value
        if unicodedata.category(ch) != 'Cf'
        and not (unicodedata.category(ch) == 'Cc' and ch not in ('\t', '\r', '\n'))
    )
    starts_with_control_or_formula = bool(stripped) and stripped[0] in (*_CSV_FORMULA_PREFIXES, '\n', '\u2028', '\u2029')
    cleaned = (
        stripped
        .replace('\r\n', ' ')
        .replace('\n', ' ')
        .replace('\r', ' ')
        .replace('\t', ' ')
        .replace('\u2028', ' ')
        .replace('\u2029', ' ')
    )
    first_non_ws = cleaned.lstrip()
    starts_with_formula_after_ws = bool(first_non_ws) and first_non_ws[0] in ('=', '+', '-', '@')
    if starts_with_control_or_formula or starts_with_formula_after_ws:
        return "'" + cleaned
    return cleaned


def _decimal_from_minor(amount_minor: int, currency: str) -> Decimal:
    code = validate_currency(currency)
    if code in _ZERO_DECIMAL_CURRENCIES:
        return Decimal(amount_minor)
    return (Decimal(amount_minor) / Decimal(100)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _format_decimal_amount(amount: Decimal, currency: str) -> str:
    code = validate_currency(currency)
    if code in _ZERO_DECIMAL_CURRENCIES:
        return str(amount.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    return f'{amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP):.2f}'


@dataclass(frozen=True)
class WalletExpenseEntry:
    """One PII-free travel expense entry (Go2China order or self-entered structured row)."""

    entry_date: str
    payment_channel: WalletPaymentChannel
    merchant_zh: str
    merchant_en: str
    category: ExpenseCategory
    amount_cny_minor: int
    fx_rate_cny_to_target: Decimal
    target_currency: str = 'USD'
    foreign_card_fee_applied: bool = False
    city: str = ''
    memo: str = ''
    receipt_ref: str = ''
    original_currency: str = 'CNY'
    original_amount_minor: int | None = None
    exact_target_amount_minor: int | None = None
    invoice_category: InvoiceCategory = 'non_tax_summary'
    fx_reference_note: str = ''

    def __post_init__(self) -> None:
        if not isinstance(self.entry_date, str) or not _ISO_DATE_RE.fullmatch(self.entry_date.strip()):
            raise ExpenseReceiptError('entry_date must match YYYY-MM-DD')
        try:
            date.fromisoformat(self.entry_date.strip())
        except ValueError as exc:
            raise ExpenseReceiptError('entry_date must be a valid calendar date') from exc
        if self.payment_channel not in _WALLET_PAYMENT_CHANNELS:
            raise ExpenseReceiptError(f'unsupported payment_channel: {self.payment_channel!r}')
        if self.category not in _EXPENSE_CATEGORIES:
            raise ExpenseReceiptError(f'unsupported expense category: {self.category!r}')
        if self.invoice_category not in INVOICE_CATEGORIES:
            raise ExpenseReceiptError(f'unsupported invoice_category: {self.invoice_category!r}')
        if not isinstance(self.merchant_en, str) or not self.merchant_en.strip():
            raise ExpenseReceiptError('merchant_en is required')
        if not isinstance(self.merchant_zh, str):
            raise ExpenseReceiptError('merchant_zh must be a string')
        if not isinstance(self.fx_reference_note, str):
            raise ExpenseReceiptError('fx_reference_note must be a string')
        _require_strict_int(self.amount_cny_minor, 'amount_cny_minor', min_value=0)
        orig_currency = validate_currency(self.original_currency)
        if self.original_amount_minor is not None:
            _require_strict_int(self.original_amount_minor, 'original_amount_minor', min_value=0)
        if self.exact_target_amount_minor is not None:
            _require_strict_int(self.exact_target_amount_minor, 'exact_target_amount_minor', min_value=0)
        validate_currency(self.target_currency)
        try:
            rate = Decimal(str(self.fx_rate_cny_to_target))
        except (InvalidOperation, ValueError) as exc:
            raise ExpenseReceiptError('fx_rate_cny_to_target must be a positive decimal') from exc
        if not rate.is_finite() or rate <= 0:
            raise ExpenseReceiptError('fx_rate_cny_to_target must be > 0')
        if len(self.merchant_en.strip()) > 160 or len(self.merchant_zh.strip()) > 160:
            raise ExpenseReceiptError('merchant name exceeds 160 chars')
        if (
            len(self.city.strip()) > 80
            or len(self.memo.strip()) > 240
            or len(self.receipt_ref.strip()) > 64
            or len(self.fx_reference_note.strip()) > 160
        ):
            raise ExpenseReceiptError('entry metadata exceeds length limits')

        # Hard zero-PII & medical redline gate across all text fields (forbidding room numbers too).
        _assert_receipt_safe(
            {
                'entry_date': self.entry_date,
                'merchant_zh': self.merchant_zh,
                'merchant_en': self.merchant_en,
                'city': self.city,
                'memo': self.memo,
                'receipt_ref': self.receipt_ref,
                'fx_reference_note': self.fx_reference_note,
            },
            context='expense_pack.entry',
            forbid_room_number=True,
        )
        object.__setattr__(self, 'entry_date', self.entry_date.strip())
        object.__setattr__(self, 'merchant_zh', self.merchant_zh.strip())
        object.__setattr__(self, 'merchant_en', self.merchant_en.strip())
        object.__setattr__(self, 'original_currency', orig_currency)
        object.__setattr__(self, 'target_currency', validate_currency(self.target_currency))
        object.__setattr__(self, 'fx_rate_cny_to_target', rate)
        object.__setattr__(self, 'city', self.city.strip())
        object.__setattr__(self, 'memo', self.memo.strip())
        object.__setattr__(self, 'receipt_ref', self.receipt_ref.strip())
        object.__setattr__(self, 'fx_reference_note', self.fx_reference_note.strip())

    @property
    def foreign_card_fee_cny_minor(self) -> int:
        if not self.foreign_card_fee_applied:
            return 0
        if self.original_currency != 'CNY':
            return 0
        if self.payment_channel not in ('alipay', 'wechat_pay'):
            return 0
        if self.amount_cny_minor <= FOREIGN_CARD_FEE_THRESHOLD_CNY_MINOR:
            return 0
        fee = (Decimal(self.amount_cny_minor) * FOREIGN_CARD_FEE_RATE).quantize(
            Decimal('1'), rounding=ROUND_HALF_UP
        )
        return int(fee)

    @property
    def total_cny_minor(self) -> int:
        return self.amount_cny_minor + self.foreign_card_fee_cny_minor

    @property
    def original_total_minor(self) -> int:
        if self.original_currency == 'CNY' and self.original_amount_minor is None:
            return self.total_cny_minor
        base = self.amount_cny_minor if self.original_amount_minor is None else self.original_amount_minor
        return base + (self.foreign_card_fee_cny_minor if self.original_currency == 'CNY' else 0)

    @property
    def converted_target_amount(self) -> Decimal:
        if self.exact_target_amount_minor is not None:
            return _decimal_from_minor(self.exact_target_amount_minor, self.target_currency)
        if self.original_currency == self.target_currency:
            return _decimal_from_minor(self.original_total_minor, self.target_currency)
        cny_major = _decimal_from_minor(self.total_cny_minor, 'CNY')
        raw = cny_major * self.fx_rate_cny_to_target
        if self.target_currency in _ZERO_DECIMAL_CURRENCIES:
            return raw.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        return raw.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def to_dict(self) -> dict[str, Any]:
        cny_major = _decimal_from_minor(self.amount_cny_minor, 'CNY')
        fee_major = _decimal_from_minor(self.foreign_card_fee_cny_minor, 'CNY')
        total_cny = _decimal_from_minor(self.total_cny_minor, 'CNY')
        orig_major = _decimal_from_minor(self.original_total_minor, self.original_currency)
        converted = self.converted_target_amount
        return {
            'entry_date': self.entry_date,
            'payment_channel': self.payment_channel,
            'payment_channel_label': _PAYMENT_CHANNEL_LABELS[self.payment_channel],
            'merchant_zh': self.merchant_zh,
            'merchant_en': self.merchant_en,
            'category': self.category,
            'concur_expense_type': _CONCUR_EXPENSE_TYPE_MAP[self.category],
            'expensify_category': _EXPENSIFY_CATEGORY_MAP[self.category],
            'city': self.city,
            'original_currency': self.original_currency,
            'original_amount_minor': self.original_total_minor,
            'original_amount_formatted': (
                f'{self.original_currency} {_format_decimal_amount(orig_major, self.original_currency)}'
            ),
            'amount_cny_minor': self.amount_cny_minor,
            'amount_cny_formatted': f'CNY {cny_major:.2f}',
            'foreign_card_fee_cny_minor': self.foreign_card_fee_cny_minor,
            'foreign_card_fee_formatted': f'CNY {fee_major:.2f}',
            'total_cny_minor': self.total_cny_minor,
            'total_cny_formatted': f'CNY {total_cny:.2f}',
            'fx_rate_cny_to_target': str(self.fx_rate_cny_to_target),
            'target_currency': self.target_currency,
            'converted_amount_formatted': (
                f'{self.target_currency} {_format_decimal_amount(converted, self.target_currency)}'
            ),
            'converted_amount_numeric': _format_decimal_amount(converted, self.target_currency),
            'memo': self.memo,
            'receipt_ref': self.receipt_ref,
            'invoice_category': self.invoice_category,
            'invoice_category_label': _INVOICE_CATEGORY_LABELS[self.invoice_category],
            'fx_reference_note': self.fx_reference_note,
        }


@dataclass(frozen=True)
class BusinessExpensePack:
    """Packaged $9.99 Alipay/WeChat -> Concur/Expensify English business expense bundle."""

    pack_id: str
    sku: str
    price_usd_minor: int
    trip_title: str
    target_currency: str
    entry_count: int
    total_cny_minor: int
    total_foreign_card_fee_cny_minor: int
    total_target_amount_formatted: str
    disclaimer: str
    generated_at: datetime
    json_payload: Mapping[str, Any]
    concur_csv: str
    expensify_csv: str
    plain_text: str
    printable_html: str
    content_sha256: str

    def to_response_dict(self) -> dict[str, Any]:
        return {
            'schema_version': 'g2c-business-expense-pack.v1',
            'pack_id': self.pack_id,
            'sku': self.sku,
            'price_usd_minor': self.price_usd_minor,
            'price_usd_formatted': format_minor_amount(self.price_usd_minor, 'USD'),
            'trip_title': self.trip_title,
            'target_currency': self.target_currency,
            'entry_count': self.entry_count,
            'total_cny_minor': self.total_cny_minor,
            'total_foreign_card_fee_cny_minor': self.total_foreign_card_fee_cny_minor,
            'total_target_amount_formatted': self.total_target_amount_formatted,
            'disclaimer': self.disclaimer,
            'generated_at': self.generated_at.isoformat(),
            'content_sha256': self.content_sha256,
            'exports': {
                'concur_csv': self.concur_csv,
                'expensify_csv': self.expensify_csv,
                'plain_text': self.plain_text,
                'printable_html': self.printable_html,
                'json': dict(self.json_payload),
            },
        }


def _build_concur_csv(entries: Sequence[WalletExpenseEntry]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'Transaction Date',
        'Expense Type',
        'Vendor',
        'City',
        'Payment Type',
        'Original Amount',
        'Original Currency',
        'Exchange Rate',
        'Approved Amount',
        'Reimbursement Currency',
        'Foreign Card Fee (CNY)',
        'Comment',
        'Receipt Ref',
        'Invoice Category',
        'FX Reference Note',
    ])
    for item in entries:
        vendor = f'{item.merchant_en} ({item.merchant_zh})' if item.merchant_zh else item.merchant_en
        comment_parts = [part for part in (item.memo, 'Non-Tax-Invoice Summary') if part]
        orig_major = _decimal_from_minor(item.original_total_minor, item.original_currency)
        fx_display = '1' if item.original_currency == item.target_currency else str(item.fx_rate_cny_to_target)
        fx_note = item.fx_reference_note or (
            f'Orig {item.original_currency} {_format_decimal_amount(orig_major, item.original_currency)} '
            f'@ ref FX {fx_display} -> {item.target_currency}'
        )
        writer.writerow([
            _neutralize_csv_cell(item.entry_date),
            _neutralize_csv_cell(_CONCUR_EXPENSE_TYPE_MAP[item.category]),
            _neutralize_csv_cell(vendor),
            _neutralize_csv_cell(item.city),
            _neutralize_csv_cell(_PAYMENT_CHANNEL_LABELS[item.payment_channel]),
            _format_decimal_amount(orig_major, item.original_currency),
            item.original_currency,
            fx_display,
            _format_decimal_amount(item.converted_target_amount, item.target_currency),
            item.target_currency,
            f'{_decimal_from_minor(item.foreign_card_fee_cny_minor, "CNY"):.2f}',
            _neutralize_csv_cell(' | '.join(comment_parts)),
            _neutralize_csv_cell(item.receipt_ref),
            _neutralize_csv_cell(_INVOICE_CATEGORY_LABELS[item.invoice_category]),
            _neutralize_csv_cell(fx_note),
        ])
    return buf.getvalue()


def _build_expensify_csv(entries: Sequence[WalletExpenseEntry], trip_tag: str) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'Timestamp',
        'Merchant',
        'Amount',
        'Currency',
        'Category',
        'Comment',
        'Tag',
        'Reimbursable',
        'Invoice Category',
        'FX Reference Note',
    ])
    for item in entries:
        merchant = f'{item.merchant_en} ({item.merchant_zh})' if item.merchant_zh else item.merchant_en
        orig_major = _decimal_from_minor(item.original_total_minor, item.original_currency)
        orig_fmt = f'{item.original_currency} {_format_decimal_amount(orig_major, item.original_currency)}'
        fx_display = '1' if item.original_currency == item.target_currency else str(item.fx_rate_cny_to_target)
        fx_note = item.fx_reference_note or (
            f'Orig {orig_fmt} @ ref FX {fx_display} -> {item.target_currency}'
        )
        comment_parts = [
            f'Paid via {_PAYMENT_CHANNEL_LABELS[item.payment_channel]}',
            orig_fmt if item.original_currency == item.target_currency else f'{orig_fmt} @ {item.fx_rate_cny_to_target}',
        ]
        if item.foreign_card_fee_cny_minor > 0:
            comment_parts.append(
                f'Incl. 3% card fee CNY {_decimal_from_minor(item.foreign_card_fee_cny_minor, "CNY"):.2f}'
            )
        if item.memo:
            comment_parts.append(item.memo)
        writer.writerow([
            _neutralize_csv_cell(item.entry_date),
            _neutralize_csv_cell(merchant),
            _format_decimal_amount(item.converted_target_amount, item.target_currency),
            item.target_currency,
            _neutralize_csv_cell(_EXPENSIFY_CATEGORY_MAP[item.category]),
            _neutralize_csv_cell('; '.join(comment_parts)),
            _neutralize_csv_cell(trip_tag),
            'Yes',
            _neutralize_csv_cell(_INVOICE_CATEGORY_LABELS[item.invoice_category]),
            _neutralize_csv_cell(fx_note),
        ])
    return buf.getvalue()


def _render_pack_plain_text(payload: Mapping[str, Any]) -> str:
    lines = [
        'CHINA BUSINESS EXPENSE SUMMARY (CONCUR / EXPENSIFY PACK)',
        '=' * 64,
        f"Pack ID:            {payload['pack_id']}",
        f"Trip:               {payload['trip_title']}",
        f"Generated At (UTC): {payload['generated_at']}",
        f"Entries:            {payload['entry_count']}",
        f"Total (CNY):        {payload['total_cny_formatted']}",
        f"3% Card Fees (CNY): {payload['total_foreign_card_fee_formatted']}",
        f"Total ({payload['target_currency']}):        {payload['total_target_amount_formatted']}",
        '-' * 64,
    ]
    for item in payload['entries']:
        lines.append(
            f"  {item['entry_date']} | {item['merchant_en']} | {item['concur_expense_type']} | "
            f"{item['total_cny_formatted']} -> {item['converted_amount_formatted']}"
        )
    lines.extend([
        '-' * 64,
        f"DISCLAIMER: {payload['disclaimer']}",
    ])
    return '\n'.join(lines) + '\n'


def _render_pack_html(payload: Mapping[str, Any]) -> str:
    esc = lambda val: html.escape(str(val), quote=True)
    rows = ''.join(
        '<tr>'
        f"<td>{esc(item['entry_date'])}</td>"
        f"<td>{esc(item['merchant_en'])}"
        + (f"<br><small>{esc(item['merchant_zh'])}</small>" if item['merchant_zh'] else '')
        + (f"<br><small>{esc(item['memo'])}</small>" if item['memo'] else '')
        + '</td>'
        f"<td>{esc(item['concur_expense_type'])}</td>"
        f"<td>{esc(item['payment_channel_label'])}</td>"
        f"<td style=\"text-align:right\">{esc(item['total_cny_formatted'])}</td>"
        f"<td style=\"text-align:right\"><strong>{esc(item['converted_amount_formatted'])}</strong></td>"
        '</tr>'
        for item in payload['entries']
    )
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>China Business Expense Pack — {esc(payload['trip_title'])}</title>"
        '<style>'
        'body{font-family:system-ui,-apple-system,sans-serif;max-width:840px;margin:24px auto;color:#111;line-height:1.45}'
        'table{width:100%;border-collapse:collapse;margin:16px 0}'
        'th,td{border-bottom:1px solid #ddd;padding:8px 6px;text-align:left;vertical-align:top}'
        '.disclaimer{padding:10px 12px;border:1px solid #444;background:#f8f8f8;margin:16px 0;font-size:13px}'
        '</style></head><body>'
        f"<h1>China Business Expense Summary — {esc(payload['trip_title'])}</h1>"
        f"<p><strong>Pack ID:</strong> {esc(payload['pack_id'])} | "
        f"<strong>Issued (UTC):</strong> {esc(payload['generated_at'])} | "
        f"<strong>Total ({esc(payload['target_currency'])}):</strong> {esc(payload['total_target_amount_formatted'])}</p>"
        f"<div class=\"disclaimer\"><strong>{esc(payload['disclaimer'])}</strong></div>"
        '<table><thead><tr><th>Date</th><th>Merchant</th><th>Concur Type</th><th>Channel</th>'
        '<th style="text-align:right">CNY Total</th><th style="text-align:right">Reimbursable</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        '</body></html>'
    )


def generate_business_expense_pack(
    entries: Sequence[WalletExpenseEntry],
    *,
    trip_title: str = 'China Business Trip',
    target_currency: str = 'USD',
    orders: Sequence[CommerceOrder] = (),
    expected_account_id: str | None = None,
    default_fx_rate_cny_to_target: Decimal = Decimal('0.1389'),
    now: datetime | None = None,
) -> BusinessExpensePack:
    """Package Go2China confirmed orders and structured expense rows into Concur/Expensify English exports."""
    clean_title = str(trip_title or '').strip()
    if not clean_title or len(clean_title) > 120:
        raise ExpenseReceiptError('trip_title must be 1..120 characters')
    _assert_receipt_safe(clean_title, context='expense_pack.trip_title', forbid_room_number=True)
    clean_currency = validate_currency(target_currency)

    try:
        safe_default_rate = Decimal(str(default_fx_rate_cny_to_target))
    except (InvalidOperation, ValueError) as exc:
        raise ExpenseReceiptError('default_fx_rate_cny_to_target must be a positive finite decimal') from exc
    if not safe_default_rate.is_finite() or safe_default_rate <= 0:
        raise ExpenseReceiptError('default_fx_rate_cny_to_target must be a positive finite decimal')

    combined: list[WalletExpenseEntry] = list(entries)
    seen_order_accounts: set[str] = set()
    for order in orders:
        if order.erased_at is not None or not order.user_id:
            raise ExpenseReceiptError('cannot include an erased or unlinked order in expense pack')
        if expected_account_id is not None and order.user_id != expected_account_id:
            raise ExpenseReceiptError('cross-account order forbidden in expense pack')
        seen_order_accounts.add(order.user_id)
        if len(seen_order_accounts) > 1:
            raise ExpenseReceiptError('cannot mix orders from multiple accounts in one expense pack')
        # Strict ADR-0018 PAID != CONFIRMED enforcement: only confirmed, paid, zero-refund orders are reimbursable.
        refunded_minor = order.disclosure_snapshot.get('refunded_amount_minor', 0)
        if refunded_minor not in (0, None):
            raise ExpenseReceiptError('orders with non-zero refunded_amount_minor cannot be exported')
        if (
            order.payment_status is not PaymentStatus.PAID
            or order.fulfillment_status is not OrderStatus.CONFIRMED
            or order.refund_status not in (RefundStatus.NONE, RefundStatus.FAILED)
        ):
            raise ExpenseReceiptError(
                'only paid, confirmed, non-refunded Go2China orders may be exported in a business expense pack'
            )
        receipt = generate_expense_receipt(order, now=now)
        exact_target_minor: int | None = None
        if order.currency == 'CNY':
            cny_minor = order.gross_amount_minor
            rate = Decimal('1') if clean_currency == 'CNY' else safe_default_rate
            if clean_currency == 'CNY':
                exact_target_minor = order.gross_amount_minor
        elif order.currency == clean_currency:
            # Convert via ISO-4217 major units so zero-decimal currencies (JPY/KRW/VND) never shrink 100x,
            # and preserve exact target currency minor units to avoid round-trip FX drift.
            order_major = _decimal_from_minor(order.gross_amount_minor, order.currency)
            cny_major = order_major / safe_default_rate
            cny_minor = int((cny_major * Decimal(100)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            rate = safe_default_rate
            exact_target_minor = order.gross_amount_minor
        else:
            raise ExpenseReceiptError(
                f'order currency {order.currency} must be CNY or match target_currency {clean_currency}'
            )
        combined.append(
            WalletExpenseEntry(
                entry_date=receipt.generated_at.date().isoformat(),
                payment_channel='g2c_order',
                merchant_zh='',
                merchant_en=receipt.seller_name,
                category='connectivity' if order.product_type == 'esim' else (
                    'lodging' if order.product_type == 'hotel' else (
                        'transport' if order.product_type in ('transfer', 'flight', 'train') else 'business_service'
                    )
                ),
                amount_cny_minor=cny_minor,
                fx_rate_cny_to_target=rate,
                target_currency=clean_currency,
                foreign_card_fee_applied=False,
                city=str(order.entitlement_payload.get('city') or ''),
                memo=f'Order {receipt.receipt_number}',
                receipt_ref=receipt.receipt_number,
                original_currency=order.currency,
                original_amount_minor=order.gross_amount_minor,
                exact_target_amount_minor=exact_target_minor,
            )
        )

    if not combined:
        raise ExpenseReceiptError('at least one expense entry is required')
    if len(combined) > 200:
        raise ExpenseReceiptError('maximum 200 entries per expense pack')
    for item in combined:
        if item.target_currency != clean_currency:
            raise ExpenseReceiptError('all entries in a pack must share the same target_currency')

    stamp = utc_now() if now is None else _require_aware_utc(now, 'now')
    pack_id = generate_safe_opaque_id('ep', 16)
    total_cny = sum(item.total_cny_minor for item in combined)
    total_fee_cny = sum(item.foreign_card_fee_cny_minor for item in combined)
    total_target = sum((item.converted_target_amount for item in combined), Decimal('0'))
    total_target_fmt = f'{clean_currency} {_format_decimal_amount(total_target, clean_currency)}'

    payload: dict[str, Any] = {
        'schema_version': 'g2c-business-expense-pack.v1',
        'pack_id': pack_id,
        'sku': EXPENSE_PACK_SKU,
        'price_usd_minor': EXPENSE_PACK_PRICE_USD_MINOR,
        'trip_title': clean_title,
        'target_currency': clean_currency,
        'entry_count': len(combined),
        'total_cny_minor': total_cny,
        'total_cny_formatted': format_minor_amount(total_cny, 'CNY'),
        'total_foreign_card_fee_cny_minor': total_fee_cny,
        'total_foreign_card_fee_formatted': format_minor_amount(total_fee_cny, 'CNY'),
        'total_target_amount_formatted': total_target_fmt,
        'disclaimer': EXPENSE_PACK_NON_TAX_DISCLAIMER_EN,
        'generated_at': stamp.isoformat(),
        'entries': [item.to_dict() for item in combined],
    }
    _assert_receipt_safe(payload, context='expense_pack.payload')

    concur_csv = _build_concur_csv(combined)
    expensify_csv = _build_expensify_csv(combined, trip_tag=clean_title)
    plain_text = _render_pack_plain_text(payload)
    printable_html = _render_pack_html(payload)

    for label, rendered in (
        ('concur_csv', concur_csv),
        ('expensify_csv', expensify_csv),
        ('plain_text', plain_text),
        ('printable_html', printable_html),
    ):
        _assert_receipt_safe(rendered, context=f'expense_pack.{label}')

    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    content_sha256 = hashlib.sha256(canonical).hexdigest()

    return BusinessExpensePack(
        pack_id=pack_id,
        sku=EXPENSE_PACK_SKU,
        price_usd_minor=EXPENSE_PACK_PRICE_USD_MINOR,
        trip_title=clean_title,
        target_currency=clean_currency,
        entry_count=len(combined),
        total_cny_minor=total_cny,
        total_foreign_card_fee_cny_minor=total_fee_cny,
        total_target_amount_formatted=total_target_fmt,
        disclaimer=EXPENSE_PACK_NON_TAX_DISCLAIMER_EN,
        generated_at=stamp,
        json_payload=payload,
        concur_csv=concur_csv,
        expensify_csv=expensify_csv,
        plain_text=plain_text,
        printable_html=printable_html,
        content_sha256=content_sha256,
    )


def redact_expense_pack_error(message: str) -> str:
    """Scrub any accidental sensitive value before writing audit/error logs."""
    return str(redact_for_log(message))
