"""Member-exclusive physical-service discount coupon engine (strict Apple 3.1.1 & 3.1.3(e) isolation).

Purchasing any ADR-0006 Trip Pass unlocks physical/real-world service coupons:
  - eSIM instant discount:             $5.00 USD (500 cents) off external eSIM orders
  - Airport transfer instant discount: $8.00 USD (800 cents) off external pickup/transfer orders

Compliance & accounting red lines (fail-closed):
  1. Physical vs Digital isolation (Apple 3.1.3(e) vs 3.1.1):
     - Coupons ONLY apply to real-world/physical service product types (`esim`, `transfer`) settled
       on external payment rails (`stripe`, `airwallex`, `apple_pay_external`, `supplier_sdk`,
       `web_checkout`, `cn_split_pay`).
     - Any attempt to redeem a coupon on Apple IAP (`apple_iap`, `iap`, `storekit`, `app_store_iap`)
       or against a digital product (`trip_pass`, `digital_pass`, `subscription`, `audio_guide`)
       immediately raises `CouponComplianceError`.
     - Any attempt to bundle a digital Trip Pass and a physical service inside one Apple IAP
       transaction immediately raises `CouponComplianceError` (`forbid_iap_physical_mix`).
  2. Strict ledger isolation:
     - Coupon discounts are recorded exclusively in the append-only `physical_service_promo` ledger
       with `accounting_bucket='non_withdrawable_promo_discount'`.
     - They NEVER mix into `apple_iap_digital` revenue AND NEVER inflate withdrawable cash partner
       commissions.
     - Refunding a discounted physical order appends a negative reversal entry (append-only; history
       is never mutated or deleted).
  3. Pass revocation coupling:
     - If the issuing Trip Pass is refunded/revoked, all UNREDEEMED coupons issued by that Pass are
       immediately voided (`status='voided_pass_revoked'`).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import threading
from typing import Any, Literal, Mapping, Sequence

from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .payments.stripe_checkout import assert_not_apple_iap
from .registry import LegalEntity
from .trip_pass import (
    TRIP_PASS_BY_SKU_ID,
    TripPassEntitlement,
)

CouponProductType = Literal['esim', 'transfer']
CouponStatus = Literal['available', 'redeemed', 'expired', 'voided_pass_revoked']
CouponLedgerDirection = Literal['redeem_contra', 'refund_reversal']

ALLOWED_COUPON_PRODUCTS: frozenset[str] = frozenset(('esim', 'transfer'))
FORBIDDEN_DIGITAL_PRODUCTS: frozenset[str] = frozenset((
    'trip_pass',
    'digital_pass',
    'subscription',
    'membership',
    'audio_guide',
    'in_app_purchase',
))
ALLOWED_EXTERNAL_PAYMENT_CHANNELS: frozenset[str] = frozenset((
    'stripe',
    'stripe_hk',
    'stripe_us',
    'airwallex',
    'airwallex_hk',
    'apple_pay_external',
    'supplier_sdk',
    'web_checkout',
    'cn_split_pay',
))

DEFAULT_ESIM_DISCOUNT_MINOR = 500       # $5.00 USD
DEFAULT_TRANSFER_DISCOUNT_MINOR = 800   # $8.00 USD
MIN_ORDER_FLOOR_BY_PRODUCT: Mapping[str, int] = {
    'esim': 600,       # Order must be at least $6.00 USD so net payable stays >= $1.00
    'transfer': 1000,  # Order must be at least $10.00 USD so net payable stays >= $2.00
}
COUPON_LEDGER_DOMAIN = 'physical_service_promo'
COUPON_ACCOUNTING_BUCKET = 'non_withdrawable_promo_discount'


class CouponComplianceError(ValueError):
    """Raised when an operation violates Apple 3.1.1 / 3.1.3(e) or ledger isolation rules."""


class CouponValidationError(ValueError):
    """Raised when a coupon is expired, already redeemed, wrong owner/product, or below floor."""


class ImmutablePromoLedgerError(RuntimeError):
    """Raised on any attempt to mutate or delete physical-service promo ledger rows."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_utc(dt: datetime, label: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f'{label} must be timezone-aware')
    return dt.astimezone(timezone.utc)


def assert_coupon_channel_isolated(*, payment_channel: str, product_type: str) -> None:
    """Fail-closed Apple 3.1.1 / 3.1.3(e) barrier for physical-service coupon redemption."""
    clean_channel = (payment_channel or '').strip().lower()
    clean_product = (product_type or '').strip().lower()
    try:
        assert_not_apple_iap(clean_channel)
    except ValueError as exc:
        raise CouponComplianceError(
            'Apple 3.1.3(e) isolation violation: physical-service coupons must never touch Apple IAP'
        ) from exc
    if clean_channel not in ALLOWED_EXTERNAL_PAYMENT_CHANNELS:
        raise CouponComplianceError(
            f'Apple 3.1.3(e) isolation violation: unsupported payment channel {payment_channel!r}'
        )
    if clean_product in FORBIDDEN_DIGITAL_PRODUCTS or clean_product not in ALLOWED_COUPON_PRODUCTS:
        raise CouponComplianceError(
            f'Apple 3.1.3(e) isolation violation: coupons only apply to physical services (esim/transfer), not {product_type!r}'
        )


def forbid_iap_physical_mix(*, payment_channel: str, product_types: Sequence[str]) -> None:
    """Reject mixing digital Trip Pass and physical services inside any Apple IAP transaction."""
    clean_channel = (payment_channel or '').strip().lower()
    normalized = {str(p).strip().lower() for p in product_types if str(p).strip()}
    if not normalized:
        raise CouponComplianceError('product_types must not be empty')
    is_iap = clean_channel in ('apple_iap', 'iap', 'storekit', 'app_store_iap') or 'storekit' in clean_channel
    has_digital = bool(normalized & FORBIDDEN_DIGITAL_PRODUCTS)
    has_physical = bool(normalized - FORBIDDEN_DIGITAL_PRODUCTS)
    if is_iap and has_physical:
        raise CouponComplianceError(
            'Apple 3.1.1 / 3.1.3(e) violation: Apple IAP must never bundle physical/real-world services'
        )
    if not is_iap and has_digital and has_physical and clean_channel == 'ios_native':
        raise CouponComplianceError(
            'Apple 3.1.1 violation: iOS native external checkout must never bundle digital Trip Passes'
        )


@dataclass(frozen=True)
class MemberCoupon:
    coupon_id: str
    user_id: str
    entitlement_id: str
    sku_id: str
    product_type: CouponProductType
    seat_index: int
    discount_minor: int
    currency: str
    min_order_minor: int
    status: CouponStatus
    issued_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None = None
    redeemed_order_id: str | None = None
    redeemed_payment_channel: str | None = None
    redeemed_gross_amount_minor: int | None = None
    redeemed_legal_entity: LegalEntity | None = None
    voided_at: datetime | None = None
    ledger_domain: str = COUPON_LEDGER_DOMAIN

    def effective_status(self, now: datetime | None = None) -> CouponStatus:
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        if self.status in ('redeemed', 'voided_pass_revoked'):
            return self.status
        if current >= self.expires_at:
            return 'expired'
        return 'available'

    def to_public_dict(self, *, now: datetime | None = None) -> dict[str, Any]:
        return {
            'coupon_id': self.coupon_id,
            'entitlement_id': self.entitlement_id,
            'sku_id': self.sku_id,
            'product_type': self.product_type,
            'seat_index': self.seat_index,
            'discount_minor': self.discount_minor,
            'discount_display_usd': f'${self.discount_minor / 100:.2f}',
            'currency': self.currency,
            'min_order_minor': self.min_order_minor,
            'status': self.effective_status(now),
            'issued_at': self.issued_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'redeemed_order_id': self.redeemed_order_id,
            'ledger_domain': self.ledger_domain,
            'apple_3_1_3_e_physical_service_only': True,
        }


@dataclass(frozen=True)
class CouponQuoteApplication:
    coupon_id: str
    product_type: CouponProductType
    gross_amount_minor: int
    discount_minor: int
    net_payable_minor: int
    currency: str
    payment_channel: str
    ledger_domain: str = COUPON_LEDGER_DOMAIN


@dataclass(frozen=True)
class PhysicalServicePromoLedgerEntry:
    entry_id: str
    coupon_id: str
    entitlement_id: str
    order_id: str
    legal_entity: LegalEntity
    product_type: CouponProductType
    payment_channel: str
    direction: CouponLedgerDirection
    discount_delta_minor: int
    currency: str
    ledger_domain: str
    accounting_bucket: str
    adjustment_ref: str | None
    created_at: datetime


class MemberCouponEngine:
    """Thread-safe physical-service coupon manager + append-only promo ledger isolated from IAP."""

    is_persistent: bool = False

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._coupons: dict[str, MemberCoupon] = {}
        self._by_issue_key: dict[tuple[str, CouponProductType, int], str] = {}
        self._ledger: list[PhysicalServicePromoLedgerEntry] = []
        self._redeem_entry_by_coupon: dict[str, str] = {}
        self._coupons_by_order_id: dict[str, list[str]] = {}

    def issue_for_entitlement(
        self,
        entitlement: TripPassEntitlement,
        *,
        now: datetime | None = None,
    ) -> tuple[MemberCoupon, ...]:
        """Idempotently unlock member-exclusive eSIM ($5) and pickup ($8) coupons for an active Pass."""
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        if not entitlement.is_active(current):
            raise CouponValidationError('cannot issue coupons for inactive, expired, or revoked Trip Pass')
        sku = TRIP_PASS_BY_SKU_ID.get(entitlement.sku_id)
        if sku is None:
            raise CouponValidationError(f'unknown Trip Pass sku: {entitlement.sku_id!r}')

        grants: list[tuple[CouponProductType, int, int]] = []
        for seat in range(1, sku.esim_coupon_count + 1):
            grants.append(('esim', seat, sku.esim_coupon_minor))
        grants.append(('transfer', 1, sku.transfer_coupon_minor))

        issued: list[MemberCoupon] = []
        with self._lock:
            for product_type, seat_idx, discount_minor in grants:
                key = (entitlement.entitlement_id, product_type, seat_idx)
                existing_id = self._by_issue_key.get(key)
                if existing_id is not None:
                    issued.append(self._coupons[existing_id])
                    continue
                coupon = MemberCoupon(
                    coupon_id=generate_safe_opaque_id('cp', 16),
                    user_id=entitlement.user_id,
                    entitlement_id=entitlement.entitlement_id,
                    sku_id=entitlement.sku_id,
                    product_type=product_type,
                    seat_index=seat_idx,
                    discount_minor=discount_minor,
                    currency='USD',
                    min_order_minor=MIN_ORDER_FLOOR_BY_PRODUCT[product_type],
                    status='available',
                    issued_at=current,
                    expires_at=entitlement.expires_at,
                )
                self._coupons[coupon.coupon_id] = coupon
                self._by_issue_key[key] = coupon.coupon_id
                issued.append(coupon)
        return tuple(issued)

    def list_for_user(
        self,
        user_id: str,
        *,
        product_type: CouponProductType | None = None,
    ) -> tuple[MemberCoupon, ...]:
        clean = (user_id or '').strip()
        with self._lock:
            rows = [
                c for c in self._coupons.values()
                if c.user_id == clean and (product_type is None or c.product_type == product_type)
            ]
        rows.sort(key=lambda c: (c.issued_at, c.product_type, c.seat_index, c.coupon_id))
        return tuple(rows)

    def get(self, coupon_id: str) -> MemberCoupon | None:
        with self._lock:
            return self._coupons.get(coupon_id)

    def preview_discount(
        self,
        *,
        coupon_id: str,
        user_id: str,
        product_type: str,
        payment_channel: str,
        gross_amount_minor: int,
        currency: str,
        now: datetime | None = None,
    ) -> CouponQuoteApplication:
        """Validate all Apple 3.1.3(e) & business rules and return net payable amount without mutating state."""
        assert_coupon_channel_isolated(payment_channel=payment_channel, product_type=product_type)
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        if type(gross_amount_minor) is not int or gross_amount_minor <= 0:
            raise CouponValidationError('gross_amount_minor must be a positive integer')
        if (currency or '').strip().upper() != 'USD':
            raise CouponValidationError('member coupons apply strictly to USD-denominated physical service quotes')
        with self._lock:
            coupon = self._coupons.get((coupon_id or '').strip())
            if coupon is None or coupon.user_id != (user_id or '').strip():
                raise CouponValidationError('coupon not found for caller')
            eff = coupon.effective_status(current)
            if eff != 'available':
                raise CouponValidationError(f'coupon is not available (status={eff})')
            if coupon.product_type != product_type:
                raise CouponValidationError(
                    f'coupon is restricted to {coupon.product_type}, cannot apply to {product_type}'
                )
            if gross_amount_minor < coupon.min_order_minor:
                raise CouponValidationError(
                    f'order amount {gross_amount_minor} below minimum {coupon.min_order_minor} for coupon'
                )
            net = gross_amount_minor - coupon.discount_minor
            return CouponQuoteApplication(
                coupon_id=coupon.coupon_id,
                product_type=coupon.product_type,
                gross_amount_minor=gross_amount_minor,
                discount_minor=coupon.discount_minor,
                net_payable_minor=net,
                currency='USD',
                payment_channel=payment_channel.strip().lower(),
            )

    def redeem_for_order(
        self,
        *,
        coupon_id: str,
        user_id: str,
        order_id: str,
        legal_entity: LegalEntity,
        product_type: str,
        payment_channel: str,
        gross_amount_minor: int,
        currency: str,
        now: datetime | None = None,
    ) -> tuple[CouponQuoteApplication, PhysicalServicePromoLedgerEntry]:
        """Atomically redeem a physical-service coupon for an external order and append promo ledger entry."""
        assert_coupon_channel_isolated(payment_channel=payment_channel, product_type=product_type)
        if legal_entity not in ('HK', 'US_NM'):
            raise CouponComplianceError(
                f'USD physical-service member coupons are restricted to HK or US_NM entities, got {legal_entity!r}'
            )
        clean_order = (order_id or '').strip()
        if not clean_order:
            raise ValueError('order_id is required')
        assert_no_sensitive_data({'order_id': clean_order}, context='coupon')
        clean_currency = (currency or '').strip().upper()
        clean_channel = payment_channel.strip().lower()
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')

        with self._lock:
            coupon = self._coupons.get((coupon_id or '').strip())
            if coupon is None or coupon.user_id != (user_id or '').strip():
                raise CouponValidationError('coupon not found for caller')

            # Idempotent replay on the exact same order_id MUST verify all parameters match the original
            # redemption and return the originally frozen gross/net amounts (never recomputing negative nets).
            if coupon.status == 'redeemed' and coupon.redeemed_order_id == clean_order:
                frozen_gross = coupon.redeemed_gross_amount_minor
                if (
                    frozen_gross is None
                    or gross_amount_minor != frozen_gross
                    or product_type != coupon.product_type
                    or clean_currency != coupon.currency
                    or legal_entity != coupon.redeemed_legal_entity
                    or clean_channel != (coupon.redeemed_payment_channel or clean_channel)
                ):
                    raise CouponValidationError('idempotent replay parameter mismatch for redeemed coupon')
                entry_id = self._redeem_entry_by_coupon[coupon.coupon_id]
                existing_entry = next(e for e in self._ledger if e.entry_id == entry_id)
                app = CouponQuoteApplication(
                    coupon_id=coupon.coupon_id,
                    product_type=coupon.product_type,
                    gross_amount_minor=frozen_gross,
                    discount_minor=coupon.discount_minor,
                    net_payable_minor=frozen_gross - coupon.discount_minor,
                    currency=coupon.currency,
                    payment_channel=coupon.redeemed_payment_channel or clean_channel,
                )
                return app, existing_entry

            app = self.preview_discount(
                coupon_id=coupon.coupon_id,
                user_id=user_id,
                product_type=product_type,
                payment_channel=payment_channel,
                gross_amount_minor=gross_amount_minor,
                currency=clean_currency,
                now=current,
            )
            updated = replace(
                coupon,
                status='redeemed',
                redeemed_at=current,
                redeemed_order_id=clean_order,
                redeemed_payment_channel=app.payment_channel,
                redeemed_gross_amount_minor=gross_amount_minor,
                redeemed_legal_entity=legal_entity,
            )
            entry = PhysicalServicePromoLedgerEntry(
                entry_id=generate_safe_opaque_id('cl', 16),
                coupon_id=coupon.coupon_id,
                entitlement_id=coupon.entitlement_id,
                order_id=clean_order,
                legal_entity=legal_entity,
                product_type=coupon.product_type,
                payment_channel=app.payment_channel,
                direction='redeem_contra',
                discount_delta_minor=coupon.discount_minor,
                currency='USD',
                ledger_domain=COUPON_LEDGER_DOMAIN,
                accounting_bucket=COUPON_ACCOUNTING_BUCKET,
                adjustment_ref=None,
                created_at=current,
            )
            self._coupons[coupon.coupon_id] = updated
            self._ledger.append(entry)
            self._redeem_entry_by_coupon[coupon.coupon_id] = entry.entry_id
            self._coupons_by_order_id.setdefault(clean_order, []).append(coupon.coupon_id)
            return app, entry

    def reverse_redemptions_for_order(
        self,
        order_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[PhysicalServicePromoLedgerEntry, ...]:
        """Automatically append refund_reversal promo-ledger rows for every coupon redeemed on order_id."""
        clean_order = (order_id or '').strip()
        if not clean_order:
            return ()
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            cids = list(self._coupons_by_order_id.get(clean_order, ()))
            reversals: list[PhysicalServicePromoLedgerEntry] = []
            for cid in cids:
                reversals.append(
                    self.reverse_redemption_for_refund(coupon_id=cid, order_id=clean_order, now=current)
                )
            return tuple(reversals)

    def reverse_redemption_for_refund(
        self,
        *,
        coupon_id: str,
        order_id: str,
        now: datetime | None = None,
    ) -> PhysicalServicePromoLedgerEntry:
        """Append a negative promo-ledger reversal when a discounted physical order is refunded."""
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._lock:
            orig_id = self._redeem_entry_by_coupon.get((coupon_id or '').strip())
            if orig_id is None:
                raise LookupError(f'no redemption ledger entry found for coupon {coupon_id!r}')
            original = next(e for e in self._ledger if e.entry_id == orig_id)
            if original.order_id != order_id:
                raise CouponValidationError('order_id mismatch for coupon reversal')
            for row in self._ledger:
                if row.adjustment_ref == original.entry_id and row.direction == 'refund_reversal':
                    return row
            reversal = PhysicalServicePromoLedgerEntry(
                entry_id=generate_safe_opaque_id('cl', 16),
                coupon_id=original.coupon_id,
                entitlement_id=original.entitlement_id,
                order_id=original.order_id,
                legal_entity=original.legal_entity,
                product_type=original.product_type,
                payment_channel=original.payment_channel,
                direction='refund_reversal',
                discount_delta_minor=-original.discount_delta_minor,
                currency=original.currency,
                ledger_domain=COUPON_LEDGER_DOMAIN,
                accounting_bucket=COUPON_ACCOUNTING_BUCKET,
                adjustment_ref=original.entry_id,
                created_at=current,
            )
            self._ledger.append(reversal)
            return reversal

    def void_unredeemed_for_entitlement(
        self,
        entitlement_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[MemberCoupon, ...]:
        """Void all unredeemed coupons belonging to a refunded/revoked Trip Pass."""
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        voided: list[MemberCoupon] = []
        with self._lock:
            for cid, coupon in list(self._coupons.items()):
                if coupon.entitlement_id == entitlement_id and coupon.status == 'available':
                    updated = replace(coupon, status='voided_pass_revoked', voided_at=current)
                    self._coupons[cid] = updated
                    voided.append(updated)
        return tuple(voided)

    def ledger_entries(self) -> tuple[PhysicalServicePromoLedgerEntry, ...]:
        with self._lock:
            return tuple(self._ledger)

    def net_promo_subsidy_minor(self, *, legal_entity: LegalEntity | None = None) -> int:
        with self._lock:
            return sum(
                e.discount_delta_minor
                for e in self._ledger
                if legal_entity is None or e.legal_entity == legal_entity
            )

    def delete_ledger_entry(self, entry_id: str) -> None:
        raise ImmutablePromoLedgerError(
            f'promo ledger entry {entry_id} is append-only; append a refund_reversal instead'
        )
