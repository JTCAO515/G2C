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
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import html
import json
import re
import secrets
from typing import Any, Literal, Mapping, Sequence

from ..orders.pii_guard import assert_no_sensitive_data, is_dob_key
from ..orders.repository import CommerceOrder
from ..pharmacy.bilingual_meds import assert_no_medical_redline
from ..registry import LegalEntity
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

_ZERO_DECIMAL_CURRENCIES: frozenset[str] = frozenset(('JPY', 'KRW', 'VND'))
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


def _assert_receipt_safe(value: Any, *, context: str, allow_medical_banner: bool = False) -> None:
    assert_no_sensitive_data(value, context=context)
    if isinstance(value, str):
        if allow_medical_banner:
            escaped_banner = html.escape(MEDICAL_FEE_DISCLOSURE_EN, quote=True)
            sanitized = value.replace(MEDICAL_FEE_DISCLOSURE_EN, ' ').replace(escaped_banner, ' ')
        else:
            sanitized = value
        assert_no_medical_redline(sanitized, context=context)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            raw_key = str(key).strip()
            key_lower = raw_key.lower()
            if is_dob_key(raw_key):
                raise ExpenseReceiptError(f'date_of_birth key forbidden in {context}: {key_lower}')
            assert_no_medical_redline({key: None}, context=context)
            if allow_medical_banner and key_lower == 'fee_disclosure' and item == MEDICAL_FEE_DISCLOSURE_EN:
                continue
            _assert_receipt_safe(
                item,
                context=f'{context}.{key_lower}',
                allow_medical_banner=allow_medical_banner,
            )
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            _assert_receipt_safe(item, context=context, allow_medical_banner=allow_medical_banner)
        return
    assert_no_medical_redline(value, context=context)


def format_minor_amount(amount_minor: int, currency: str) -> str:
    """Format an integer minor-unit amount deterministically for printable English receipts."""
    _require_strict_int(amount_minor, 'amount_minor', min_value=0)
    code = validate_currency(currency)
    if code in _ZERO_DECIMAL_CURRENCIES:
        return f'{code} {amount_minor}'
    major = Decimal(amount_minor) / Decimal(100)
    return f'{code} {major:.2f}'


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
    tax_amount_minor: int
    net_amount_minor: int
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

    def metadata_record(self) -> ReceiptMetadataRecord:
        redacted: dict[str, Any] = {
            'receipt_number': self.receipt_number,
            'seller_name': self.seller_name,
            'mor_entity': self.mor_entity,
            'service_category': self.service_category,
            'payment_status': self.payment_status,
            'fulfillment_status': self.fulfillment_status,
            'currency': self.currency,
            'gross_amount_formatted': format_minor_amount(self.gross_amount_minor, self.currency),
            'tax_amount_formatted': format_minor_amount(self.tax_amount_minor, self.currency),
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
            tax_amount_minor=self.tax_amount_minor,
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
    rev_token = hashlib.sha256(rev_material).hexdigest()[:8].upper()
    candidate = f'G2C-{entity_token}-{suffix}-{rev_token}'
    if not _RECEIPT_NUMBER_RE.fullmatch(candidate):
        raise ExpenseReceiptError('failed to derive valid receipt_number from order_id')
    return candidate


def _render_plain_text(payload: Mapping[str, Any]) -> str:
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
        f"Total Paid:           {payload['gross_amount_formatted']}",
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
        f"<tr><td><strong>Total</strong></td><td style=\"text-align:right\"><strong>{esc(payload['gross_amount_formatted'])}</strong></td></tr>"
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
        else order.disclosure_snapshot.get('taxes_and_fees_minor', 0)
    )
    tax = _require_strict_int(raw_tax, 'tax_amount_minor', min_value=0)
    if tax > gross:
        raise ExpenseReceiptError('tax_amount_minor cannot exceed order gross_amount_minor')
    net = gross - tax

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
    receipt_id = 'er_' + secrets.token_hex(16)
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
        'gross_amount_minor': gross,
        'net_amount_formatted': format_minor_amount(net, currency),
        'tax_amount_formatted': format_minor_amount(tax, currency),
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
