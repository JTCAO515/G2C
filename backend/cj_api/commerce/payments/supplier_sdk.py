"""L2 supplier-hosted payment receipt verification abstraction.

Enforces ADR-0018 L2 invariants:
  - Merchant of Record (MoR) MUST be the supplier (never G2C_HK / G2C_CN_GZ / G2C_US_NM).
  - Amount and currency MUST exactly match the expected order totals.
  - Receipts are deduplicated idempotently by (supplier_id, receipt_id).
  - Never uses or touches Apple IAP.
  - Signature verification fails closed unless explicitly disabled in synthetic tests.
"""
from dataclasses import dataclass
import hashlib
import hmac
import re
import threading

from ..orders.pii_guard import assert_no_sensitive_data
from ..registry import FulfillmentMode
from .stripe_checkout import PaymentNotConfiguredError, PaymentPolicyError, WebhookSignatureError, assert_not_apple_iap

_CURRENCY_RE = re.compile(r'^[A-Z]{3}$')
_G2C_MOR_PREFIXES = ('g2c', 'go2china', 'guangzhou chuangjing', '创竞')


class SupplierReceiptVerificationError(ValueError):
    """Raised when an L2 supplier-hosted payment receipt fails MoR, amount, currency or status checks."""


class DuplicateReceiptError(ValueError):
    """Raised when a receipt_id was already claimed for a different order_id."""


@dataclass(frozen=True)
class SupplierSdkReceipt:
    supplier_id: str
    receipt_id: str
    order_id: str
    mode: FulfillmentMode
    mor_entity: str
    amount_minor: int
    currency: str
    status: str  # 'paid', 'succeeded', 'failed', 'refunded'
    signature: str | None = None
    payment_channel: str = 'supplier_hosted_sdk'


@dataclass(frozen=True)
class VerifiedSupplierReceipt:
    supplier_id: str
    receipt_id: str
    order_id: str
    mor_entity: str
    amount_minor: int
    currency: str
    status: str
    duplicate: bool


def compute_supplier_receipt_signature(receipt: SupplierSdkReceipt, signing_secret: str) -> str:
    canonical = (
        f'{receipt.supplier_id}|{receipt.receipt_id}|{receipt.order_id}|'
        f'{receipt.mode}|{receipt.mor_entity}|{receipt.amount_minor}|{receipt.currency.upper()}|{receipt.status}'
    ).encode('utf-8')
    return hmac.new(signing_secret.encode('utf-8'), canonical, hashlib.sha256).hexdigest()


class ReceiptDeduplicator:
    """Thread-safe in-memory idempotency guard for L2 supplier payment receipts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._claimed: dict[tuple[str, str], str] = {}

    def claim(self, supplier_id: str, receipt_id: str, order_id: str) -> bool:
        """Return True if newly claimed, False if idempotent replay for the same order_id."""
        key = (supplier_id, receipt_id)
        with self._lock:
            existing = self._claimed.get(key)
            if existing is None:
                self._claimed[key] = order_id
                return True
            if existing == order_id:
                return False
            raise DuplicateReceiptError(
                f'receipt {receipt_id!r} from {supplier_id!r} already bound to a different order'
            )


def _is_g2c_mor(mor_entity: str) -> bool:
    lower = mor_entity.strip().lower()
    return any(lower.startswith(prefix) or prefix in lower for prefix in _G2C_MOR_PREFIXES)


def verify_supplier_sdk_receipt(
    receipt: SupplierSdkReceipt,
    *,
    expected_supplier_id: str,
    expected_mor_entity: str,
    expected_order_id: str,
    expected_amount_minor: int,
    expected_currency: str,
    signing_secret: str | None = None,
    require_signature: bool = True,
    deduplicator: ReceiptDeduplicator | None = None,
) -> VerifiedSupplierReceipt:
    """Verify an L2 supplier-hosted payment receipt with MoR, amount, currency and dedup guards."""
    assert_not_apple_iap(receipt.payment_channel)
    if receipt.mode != 'L2':
        raise PaymentPolicyError(f'supplier_sdk verification only supports mode=L2, got {receipt.mode!r}')
    if not receipt.receipt_id.strip() or not receipt.order_id.strip() or not receipt.supplier_id.strip():
        raise SupplierReceiptVerificationError('receipt_id, order_id, and supplier_id are required')
    assert_no_sensitive_data(
        {
            'supplier_id': receipt.supplier_id,
            'receipt_id': receipt.receipt_id,
            'order_id': receipt.order_id,
            'mor_entity': receipt.mor_entity,
        },
        context='supplier_sdk.receipt',
    )
    if receipt.supplier_id != expected_supplier_id:
        raise SupplierReceiptVerificationError('receipt supplier_id does not match order supplier')
    if receipt.order_id != expected_order_id:
        raise SupplierReceiptVerificationError('receipt order_id does not match target order')
    if _is_g2c_mor(receipt.mor_entity):
        raise SupplierReceiptVerificationError('L2 receipt MoR must be the supplier, not a G2C entity')
    if receipt.mor_entity.strip() != expected_mor_entity.strip():
        raise SupplierReceiptVerificationError('receipt mor_entity does not match expected supplier MoR')

    got_currency = receipt.currency.strip().upper()
    want_currency = expected_currency.strip().upper()
    if not _CURRENCY_RE.fullmatch(got_currency) or got_currency != want_currency:
        raise SupplierReceiptVerificationError('receipt currency mismatch')
    if type(receipt.amount_minor) is not int or receipt.amount_minor != expected_amount_minor:
        raise SupplierReceiptVerificationError('receipt amount mismatch')
    if receipt.status not in ('paid', 'succeeded'):
        raise SupplierReceiptVerificationError(f'receipt status not settled: {receipt.status!r}')

    if require_signature:
        clean_secret = (signing_secret or '').strip()
        if not clean_secret:
            raise PaymentNotConfiguredError('missing L2 supplier receipt signing secret')
        if not receipt.signature or not receipt.signature.strip():
            raise WebhookSignatureError('missing L2 supplier receipt signature')
        expected_sig = compute_supplier_receipt_signature(receipt, clean_secret)
        if not hmac.compare_digest(expected_sig.lower(), receipt.signature.strip().lower()):
            raise WebhookSignatureError('invalid L2 supplier receipt signature')

    is_new = True
    if deduplicator is not None:
        is_new = deduplicator.claim(receipt.supplier_id, receipt.receipt_id, receipt.order_id)

    return VerifiedSupplierReceipt(
        supplier_id=receipt.supplier_id,
        receipt_id=receipt.receipt_id,
        order_id=receipt.order_id,
        mor_entity=receipt.mor_entity,
        amount_minor=receipt.amount_minor,
        currency=got_currency,
        status=receipt.status,
        duplicate=not is_new,
    )
