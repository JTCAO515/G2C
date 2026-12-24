"""Quote freshness, seller/MoR disclosure snapshots, and anti-unlicensed-bundling cart splitting.

Enforces ADR-0018 section 4:
  - Expired quotes cannot be confirmed (fail-closed QuoteExpiredError).
  - Every commercial card discloses Partner status, actual seller, MoR, quote time, total
    price (with taxes/fees breakdown) and cancellation summary.
  - Verification status is strictly 'verified' (only with source and timestamp) or 'unknown'.
  - Cross-entity, cross-seller, cross-currency carts are automatically split.
  - Without a mainland Travel Agency license, 2+ core travel categories among
    {transport, lodging, tour} are never merged into a single package price.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Sequence

from .orders.pii_guard import assert_no_sensitive_data
from .registry import FulfillmentMode, LegalEntity, ProductType

BundleCategory = Literal['transport', 'lodging', 'tour', 'connectivity', 'logistics', 'voucher', 'insurance', 'other']
CORE_TRAVEL_CATEGORIES: frozenset[str] = frozenset(('transport', 'lodging', 'tour'))


class QuoteExpiredError(ValueError):
    """Raised when attempting to confirm or disclose an expired/invalid quote."""


@dataclass(frozen=True)
class Quote:
    quote_id: str
    supplier_id: str
    mor_entity: str
    seller_name: str
    legal_entity: LegalEntity
    mode: FulfillmentMode
    product_type: ProductType
    bundle_category: BundleCategory
    amount_minor: int
    taxes_and_fees_minor: int
    currency: str
    quoted_at: datetime
    expires_at: datetime
    cancellation_summary: str
    affiliate_partner: str | None = None
    verified_status: Literal['verified', 'unknown'] = 'unknown'
    verified_source: str | None = None
    verified_at: datetime | None = None


@dataclass(frozen=True)
class SplitOrderGroup:
    group_key: str
    legal_entity: LegalEntity
    mor_entity: str
    seller_name: str
    currency: str
    bundle_categories: tuple[BundleCategory, ...]
    items: tuple[Quote, ...]
    subtotal_minor: int
    separate_pricing_required: bool


@dataclass(frozen=True)
class CartSplitResult:
    orders: tuple[SplitOrderGroup, ...]
    split_applied: bool
    split_reasons: tuple[str, ...]


def _require_aware_utc(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f'{field} must be timezone-aware')
    return value.astimezone(timezone.utc)


def validate_quote_freshness(quote: Quote, *, now: datetime | None = None) -> None:
    """Reject expired or inverted quote timestamps (fail-closed)."""
    quoted = _require_aware_utc(quote.quoted_at, 'quoted_at')
    expires = _require_aware_utc(quote.expires_at, 'expires_at')
    if expires <= quoted:
        raise QuoteExpiredError(f'quote {quote.quote_id} has invalid expiry window')
    current = datetime.now(timezone.utc) if now is None else _require_aware_utc(now, 'now')
    if current >= expires:
        raise QuoteExpiredError(f'quote {quote.quote_id} expired at {expires.isoformat()}')


def build_disclosure_snapshot(
    quote: Quote,
    *,
    now: datetime | None = None,
    locale: str = 'en',
) -> dict[str, object]:
    """Generate an immutable, PII-checked disclosure summary for a fresh quote.

    amount_minor is the tax/fee-inclusive total; taxes_and_fees_minor must lie in [0, amount_minor].
    """
    current = datetime.now(timezone.utc) if now is None else _require_aware_utc(now, 'now')
    validate_quote_freshness(quote, now=current)
    if type(quote.amount_minor) is not int or quote.amount_minor < 0:
        raise ValueError('amount_minor must be a non-negative integer')
    if type(quote.taxes_and_fees_minor) is not int or quote.taxes_and_fees_minor < 0:
        raise ValueError('taxes_and_fees_minor must be a non-negative integer')
    if quote.taxes_and_fees_minor > quote.amount_minor:
        raise ValueError('taxes_and_fees_minor cannot exceed tax-inclusive amount_minor')
    assert_no_sensitive_data(quote.seller_name, context='disclosure.seller_name')
    assert_no_sensitive_data(quote.mor_entity, context='disclosure.mor_entity')
    assert_no_sensitive_data(quote.cancellation_summary, context='disclosure.cancellation_summary')

    verified_at_utc: datetime | None = None
    if quote.verified_at is not None:
        verified_at_utc = _require_aware_utc(quote.verified_at, 'verified_at')
        if verified_at_utc > current:
            raise ValueError('verified_at cannot be in the future')
    stripped_source = quote.verified_source.strip() if isinstance(quote.verified_source, str) else ''

    is_partner = quote.mode in ('L1', 'L2', 'L3', 'L4') or bool(quote.affiliate_partner)
    partner_label = ('合作' if locale == 'zh' else 'Partner') if is_partner else None
    # Fail-closed verification: 'verified' requires both non-blank source and non-future timestamp.
    has_proof = bool(stripped_source and verified_at_utc is not None)
    effective_verified = 'verified' if (quote.verified_status == 'verified' and has_proof) else 'unknown'

    return {
        'quote_id': quote.quote_id,
        'is_partner': is_partner,
        'partner_label': partner_label,
        'actual_seller': quote.seller_name,
        'mor_entity': quote.mor_entity,
        'legal_entity': quote.legal_entity,
        'mode': quote.mode,
        'supplier_id': quote.supplier_id,
        'product_type': quote.product_type,
        'quoted_at': _require_aware_utc(quote.quoted_at, 'quoted_at').isoformat(),
        'expires_at': _require_aware_utc(quote.expires_at, 'expires_at').isoformat(),
        'total_amount_minor': quote.amount_minor,
        'taxes_and_fees_minor': quote.taxes_and_fees_minor,
        'currency': quote.currency,
        'cancellation_summary': quote.cancellation_summary,
        'verified_status': effective_verified,
        'verified_source': stripped_source if effective_verified == 'verified' else None,
        'verified_at': (
            verified_at_utc.isoformat()
            if (effective_verified == 'verified' and verified_at_utc is not None)
            else None
        ),
    }


def split_checkout_cart(
    items: Sequence[Quote],
    *,
    has_travel_agency_license: bool = False,
) -> CartSplitResult:
    """Split cart by legal entity, MoR, seller, currency and anti-unlicensed-bundling rules.

    Without a mainland Travel Agency license, items spanning 2+ distinct core travel categories
    among {transport, lodging, tour} are forced into separate single-category orders so they
    can never be sold under a single combined package price.
    """
    if not items:
        return CartSplitResult(orders=(), split_applied=False, split_reasons=())

    reasons: set[str] = set()
    if len({item.legal_entity for item in items}) > 1:
        reasons.add('cross_legal_entity')
    if len({item.mor_entity for item in items}) > 1:
        reasons.add('cross_mor_entity')
    if len({item.seller_name for item in items}) > 1:
        reasons.add('cross_seller')
    if len({item.currency for item in items}) > 1:
        reasons.add('cross_currency')

    grouped: dict[tuple[str, str, str, str], list[Quote]] = {}
    for item in items:
        base_key = (item.legal_entity, item.mor_entity, item.seller_name, item.currency)
        grouped.setdefault(base_key, []).append(item)

    final_groups: list[SplitOrderGroup] = []
    anti_bundle_triggered = False

    for (legal_entity, mor_entity, seller_name, currency), group_items in grouped.items():
        present_core = {i.bundle_category for i in group_items if i.bundle_category in CORE_TRAVEL_CATEGORIES}
        if not has_travel_agency_license and len(present_core) >= 2:
            anti_bundle_triggered = True
            reasons.add('anti_unlicensed_bundling')
            buckets: dict[BundleCategory, list[Quote]] = {}
            for item in group_items:
                buckets.setdefault(item.bundle_category, []).append(item)
            for category, bucket_items in buckets.items():
                key = f'{legal_entity}:{mor_entity}:{seller_name}:{currency}:{category}'
                final_groups.append(
                    SplitOrderGroup(
                        group_key=key,
                        legal_entity=legal_entity,  # type: ignore[arg-type]
                        mor_entity=mor_entity,
                        seller_name=seller_name,
                        currency=currency,
                        bundle_categories=(category,),
                        items=tuple(bucket_items),
                        subtotal_minor=sum(i.amount_minor for i in bucket_items),
                        separate_pricing_required=True,
                    )
                )
        else:
            categories = tuple(sorted({i.bundle_category for i in group_items}))
            key = f'{legal_entity}:{mor_entity}:{seller_name}:{currency}'
            final_groups.append(
                SplitOrderGroup(
                    group_key=key,
                    legal_entity=legal_entity,  # type: ignore[arg-type]
                    mor_entity=mor_entity,
                    seller_name=seller_name,
                    currency=currency,
                    bundle_categories=categories,
                    items=tuple(group_items),
                    subtotal_minor=sum(i.amount_minor for i in group_items),
                    separate_pricing_required=False,
                )
            )

    split_applied = len(final_groups) > 1 or anti_bundle_triggered
    return CartSplitResult(
        orders=tuple(final_groups),
        split_applied=split_applied,
        split_reasons=tuple(sorted(reasons)),
    )
