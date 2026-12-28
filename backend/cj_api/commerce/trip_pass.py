"""ADR-0006 (2026-12-28 revision) Non-Renewing Trip Pass catalog & cross-platform entitlement store.

Apple compliance & accounting boundaries (strictly enforced):
  - Apple 3.1.1: In-app digital Trip Passes MUST be purchased via Apple StoreKit 2 IAP (`source_channel='apple_iap'`,
    `legal_entity='CN_GZ'`, `ledger_domain='apple_iap_digital'`). iOS in-app surfaces NEVER steer users to web checkout.
  - Apple 3.1.3(b): Web-acquired Trip Passes (`source_channel='web_checkout'`, `legal_entity='HK'|'US_NM'`,
    `ledger_domain='web_digital_pass'`) sync read-only to the same traveler's signed-in account.
  - Memory retention (ADR-0006): Expiry or revocation NEVER deletes user memories or Travel Wallet after-sales records.
  - P0 emergency assistance remains 100% free across all tiers including Free.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import re
import threading
from typing import Any, Literal, Mapping

from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .registry import LegalEntity

PassBillingKind = Literal['non_renewing', 'auto_renewable_yearly']
PassSourceChannel = Literal['apple_iap', 'web_checkout']
PassLedgerDomain = Literal['apple_iap_digital', 'web_digital_pass']
EntitlementStatus = Literal['active', 'expired', 'revoked']

IOS_IN_APP_STEERING_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/start',
    'buy on web',
    'cheaper on web',
    'avoid apple',
    'bypass iap',
    '网页购买更便宜',
    '去官网买会员',
)


class TripPassComplianceError(ValueError):
    """Raised when a Trip Pass operation violates Apple 3.1.1 / 3.1.3(b)/(e) or ADR-0006 rules."""


@dataclass(frozen=True)
class TripPassSku:
    sku_id: str
    apple_product_id: str
    name_en: str
    name_zh: str
    price_usd_minor: int
    duration_days: int
    billing_kind: PassBillingKind
    seat_count: int
    tier_rank: int
    highlighted: bool
    esim_coupon_minor: int
    transfer_coupon_minor: int
    esim_coupon_count: int
    concierge_credits: int
    includes_24_7_human: bool
    includes_expense_export: bool

    @property
    def price_display_usd(self) -> str:
        return f'${self.price_usd_minor / 100:.2f}'

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'price_usd_minor': self.price_usd_minor,
            'price_display_usd': self.price_display_usd,
            'currency': 'USD',
            'duration_days': self.duration_days,
            'billing_kind': self.billing_kind,
            'auto_renews': self.billing_kind == 'auto_renewable_yearly',
            'seat_count': self.seat_count,
            'highlighted': self.highlighted,
            'concierge_credits': self.concierge_credits,
            'includes_24_7_human': self.includes_24_7_human,
            'includes_expense_export': self.includes_expense_export,
            'member_physical_service_coupons': {
                'ledger_domain': 'physical_service_promo',
                'apple_3_1_3_e_isolated': True,
                'esim_discount_usd_minor': self.esim_coupon_minor,
                'esim_coupon_count': self.esim_coupon_count,
                'transfer_discount_usd_minor': self.transfer_coupon_minor,
                'transfer_coupon_count': 1,
            },
        }


TRIP_PASS_CATALOG: tuple[TripPassSku, ...] = (
    TripPassSku(
        sku_id='pass_sprint_7d',
        apple_product_id='space.go2china.app.pass.sprint7d',
        name_en='7-Day Sprint Pass',
        name_zh='7天短途通行证',
        price_usd_minor=1199,
        duration_days=7,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=10,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=1,
        includes_24_7_human=False,
        includes_expense_export=False,
    ),
    TripPassSku(
        sku_id='pass_explorer_14d',
        apple_product_id='space.go2china.app.pass.explorer14d',
        name_en='14-Day Explorer Pass',
        name_zh='14天主力畅游证',
        price_usd_minor=1999,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=20,
        highlighted=True,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=2,
        includes_24_7_human=False,
        includes_expense_export=True,
    ),
    TripPassSku(
        sku_id='pass_explorer_30d',
        apple_product_id='space.go2china.app.pass.explorer30d',
        name_en='30-Day Explorer Pass',
        name_zh='30天深度畅游证',
        price_usd_minor=2999,
        duration_days=30,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=30,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=3,
        includes_24_7_human=False,
        includes_expense_export=True,
    ),
    TripPassSku(
        sku_id='pass_duo_14d',
        apple_product_id='space.go2china.app.pass.duo14d',
        name_en='Duo 14-Day Pass',
        name_zh='双人14天同行证',
        price_usd_minor=3499,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=2,
        tier_rank=35,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=2,
        concierge_credits=3,
        includes_24_7_human=False,
        includes_expense_export=True,
    ),
    TripPassSku(
        sku_id='pass_guardian_14d',
        apple_product_id='space.go2china.app.pass.guardian14d',
        name_en='Guardian VIP Pass',
        name_zh='14天尊享守护证',
        price_usd_minor=4999,
        duration_days=14,
        billing_kind='non_renewing',
        seat_count=1,
        tier_rank=40,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=5,
        includes_24_7_human=True,
        includes_expense_export=True,
    ),
    TripPassSku(
        sku_id='pass_business_annual',
        apple_product_id='space.go2china.app.pass.business_annual',
        name_en='China Business Annual',
        name_zh='商旅年卡',
        price_usd_minor=5999,
        duration_days=365,
        billing_kind='auto_renewable_yearly',
        seat_count=1,
        tier_rank=50,
        highlighted=False,
        esim_coupon_minor=500,
        transfer_coupon_minor=800,
        esim_coupon_count=1,
        concierge_credits=8,
        includes_24_7_human=False,
        includes_expense_export=True,
    ),
)

TRIP_PASS_BY_SKU_ID: Mapping[str, TripPassSku] = {sku.sku_id: sku for sku in TRIP_PASS_CATALOG}
TRIP_PASS_BY_APPLE_PRODUCT_ID: Mapping[str, TripPassSku] = {
    sku.apple_product_id: sku for sku in TRIP_PASS_CATALOG
}

_SAFE_TX_REF_RE = re.compile(r'^[A-Za-z0-9_.:-]{4,128}$')
_APPLE_NUMERIC_TX_RE = re.compile(r'^[0-9]{1,20}$', re.ASCII)


def lookup_trip_pass(identifier: str) -> TripPassSku | None:
    clean = (identifier or '').strip()
    return TRIP_PASS_BY_SKU_ID.get(clean) or TRIP_PASS_BY_APPLE_PRODUCT_ID.get(clean)


def assert_no_ios_iap_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1: iOS in-app surfaces must never steer users to web checkout for digital Passes."""
    if surface.strip().lower() not in ('ios_native', 'ios', 'ios_app', 'storekit'):
        return
    lower = (text_or_url or '').strip().lower()
    for forbidden in IOS_IN_APP_STEERING_TERMS:
        if forbidden in lower:
            raise TripPassComplianceError(
                'Apple 3.1.1 violation: iOS in-app surface must not steer users away from IAP for digital Trip Passes'
            )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_aware_utc(dt: datetime, label: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f'{label} must be timezone-aware')
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class TripPassEntitlement:
    entitlement_id: str
    user_id: str
    sku_id: str
    apple_product_id: str
    source_channel: PassSourceChannel
    ledger_domain: PassLedgerDomain
    legal_entity: LegalEntity
    external_transaction_ref: str
    gross_amount_minor: int
    currency: str
    activated_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    companion_user_id: str | None = None

    def effective_status(self, now: datetime | None = None) -> EntitlementStatus:
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        if self.revoked_at is not None:
            return 'revoked'
        if current >= self.expires_at:
            return 'expired'
        return 'active'

    def is_active(self, now: datetime | None = None) -> bool:
        return self.effective_status(now) == 'active'

    def to_public_dict(self, *, now: datetime | None = None) -> dict[str, Any]:
        sku = TRIP_PASS_BY_SKU_ID[self.sku_id]
        status = self.effective_status(now)
        return {
            'entitlement_id': self.entitlement_id,
            'sku_id': self.sku_id,
            'apple_product_id': self.apple_product_id,
            'name_en': sku.name_en,
            'name_zh': sku.name_zh,
            'billing_kind': sku.billing_kind,
            'source_channel': self.source_channel,
            'ledger_domain': self.ledger_domain,
            'legal_entity': self.legal_entity,
            'status': status,
            'activated_at': self.activated_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'revoked_at': self.revoked_at.isoformat() if self.revoked_at else None,
            'memory_preserved': True,
            'p0_emergency_free': True,
            'wallet_orders_accessible': True,
        }


class InMemoryTripPassStore:
    """Thread-safe idempotent Trip Pass entitlement store keeping IAP and Web ledgers strictly separated."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_id: dict[str, TripPassEntitlement] = {}
        self._by_tx_key: dict[tuple[PassSourceChannel, str], str] = {}

    def activate_from_apple_iap(
        self,
        *,
        user_id: str,
        product_id_or_sku: str,
        apple_transaction_id: str,
        purchased_at: datetime,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> tuple[TripPassEntitlement, bool]:
        """Record an Apple StoreKit 2 IAP digital Trip Pass entitlement (CN_GZ / apple_iap_digital ledger)."""
        sku = lookup_trip_pass(product_id_or_sku)
        if sku is None:
            raise ValueError(f'unknown Trip Pass product/sku: {product_id_or_sku!r}')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='apple_iap',
            ledger_domain='apple_iap_digital',
            legal_entity='CN_GZ',
            external_transaction_ref=apple_transaction_id,
            gross_amount_minor=sku.price_usd_minor,
            currency='USD',
            activated_at=purchased_at,
            expires_at=expires_at,
            revoked_at=revoked_at,
        )

    def activate_from_web_checkout(
        self,
        *,
        user_id: str,
        sku_id: str,
        checkout_session_id: str,
        legal_entity: LegalEntity,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
    ) -> tuple[TripPassEntitlement, bool]:
        """Record a direct web-acquired Trip Pass entitlement (HK/US_NM / web_digital_pass ledger)."""
        if legal_entity not in ('HK', 'US_NM'):
            raise TripPassComplianceError(
                f'Web digital Trip Pass checkout requires HK or US_NM entity, got {legal_entity!r}'
            )
        sku = lookup_trip_pass(sku_id)
        if sku is None:
            raise ValueError(f'unknown Trip Pass sku: {sku_id!r}')
        if type(gross_amount_minor) is not int or gross_amount_minor <= 0:
            raise ValueError('gross_amount_minor must be a positive integer')
        if currency != 'USD':
            raise ValueError('web Trip Pass pricing must be settled in USD')
        return self._activate(
            user_id=user_id,
            sku=sku,
            source_channel='web_checkout',
            ledger_domain='web_digital_pass',
            legal_entity=legal_entity,
            external_transaction_ref=checkout_session_id,
            gross_amount_minor=gross_amount_minor,
            currency=currency,
            activated_at=activated_at,
            expires_at=None,
            revoked_at=None,
        )

    def _activate(
        self,
        *,
        user_id: str,
        sku: TripPassSku,
        source_channel: PassSourceChannel,
        ledger_domain: PassLedgerDomain,
        legal_entity: LegalEntity,
        external_transaction_ref: str,
        gross_amount_minor: int,
        currency: str,
        activated_at: datetime,
        expires_at: datetime | None,
        revoked_at: datetime | None,
    ) -> tuple[TripPassEntitlement, bool]:
        clean_user = (user_id or '').strip()
        clean_tx = (external_transaction_ref or '').strip()
        if not clean_user or len(clean_user) > 256:
            raise ValueError('invalid user_id')
        if not _SAFE_TX_REF_RE.fullmatch(clean_tx):
            raise ValueError('invalid external_transaction_ref')
        # Apple StoreKit 2 Transaction.id is a 64-bit unsigned integer (often 13-15 digits, ~10% Luhn-valid);
        # validate exact numeric/tx format without false-positiving as a payment card PAN.
        if not (source_channel == 'apple_iap' and _APPLE_NUMERIC_TX_RE.fullmatch(clean_tx)):
            assert_no_sensitive_data(clean_tx, context='trip_pass.external_transaction_ref')
        act_utc = _require_aware_utc(activated_at, 'activated_at')
        exp_utc = (
            act_utc + timedelta(days=sku.duration_days)
            if expires_at is None
            else _require_aware_utc(expires_at, 'expires_at')
        )
        if exp_utc <= act_utc:
            raise ValueError('expires_at must be strictly after activated_at')
        rev_utc = _require_aware_utc(revoked_at, 'revoked_at') if revoked_at is not None else None

        tx_key = (source_channel, clean_tx)
        with self._lock:
            existing_id = self._by_tx_key.get(tx_key)
            if existing_id is not None:
                existing = self._by_id[existing_id]
                if existing.user_id != clean_user or existing.sku_id != sku.sku_id:
                    raise TripPassComplianceError('transaction_ref already bound to another user or sku')
                if rev_utc is not None and existing.revoked_at is None:
                    updated = replace(existing, revoked_at=rev_utc, revocation_reason='apple_revocation')
                    self._by_id[existing_id] = updated
                    return updated, False
                return existing, False

            entitlement = TripPassEntitlement(
                entitlement_id=generate_safe_opaque_id('tp', 16),
                user_id=clean_user,
                sku_id=sku.sku_id,
                apple_product_id=sku.apple_product_id,
                source_channel=source_channel,
                ledger_domain=ledger_domain,
                legal_entity=legal_entity,
                external_transaction_ref=clean_tx,
                gross_amount_minor=gross_amount_minor,
                currency=currency,
                activated_at=act_utc,
                expires_at=exp_utc,
                revoked_at=rev_utc,
                revocation_reason='apple_revocation' if rev_utc is not None else None,
            )
            self._by_id[entitlement.entitlement_id] = entitlement
            self._by_tx_key[tx_key] = entitlement.entitlement_id
            return entitlement, True

    def get(self, entitlement_id: str) -> TripPassEntitlement | None:
        with self._lock:
            return self._by_id.get(entitlement_id)

    def revoke(
        self,
        entitlement_id: str,
        *,
        reason: str = 'refunded',
        now: datetime | None = None,
    ) -> TripPassEntitlement:
        stamp = _utc_now() if now is None else _require_aware_utc(now, 'now')
        clean_reason = (reason or 'refunded').strip()[:64]
        assert_no_sensitive_data(clean_reason, context='trip_pass.revocation_reason')
        with self._lock:
            existing = self._by_id.get(entitlement_id)
            if existing is None:
                raise LookupError(f'Trip Pass entitlement not found: {entitlement_id}')
            if existing.revoked_at is not None:
                return existing
            revoked = replace(existing, revoked_at=stamp, revocation_reason=clean_reason)
            self._by_id[entitlement_id] = revoked
            return revoked

    def list_for_user(self, user_id: str) -> tuple[TripPassEntitlement, ...]:
        clean = (user_id or '').strip()
        with self._lock:
            rows = [
                e for e in self._by_id.values()
                if e.user_id == clean or e.companion_user_id == clean
            ]
        rows.sort(key=lambda e: (e.activated_at, e.entitlement_id))
        return tuple(rows)

    def active_entitlement_for_user(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> TripPassEntitlement | None:
        """Return highest-tier active Trip Pass across apple_iap & web_checkout (Apple 3.1.3(b) sync)."""
        current = _utc_now() if now is None else _require_aware_utc(now, 'now')
        active = [e for e in self.list_for_user(user_id) if e.is_active(current)]
        if not active:
            return None
        active.sort(
            key=lambda e: (
                TRIP_PASS_BY_SKU_ID[e.sku_id].tier_rank,
                e.expires_at,
                e.entitlement_id,
            ),
            reverse=True,
        )
        return active[0]

    def ledger_totals_by_domain(self) -> dict[PassLedgerDomain, int]:
        """Audit helper proving Apple IAP revenue and Web digital Pass revenue stay strictly isolated."""
        totals: dict[PassLedgerDomain, int] = {'apple_iap_digital': 0, 'web_digital_pass': 0}
        with self._lock:
            for e in self._by_id.values():
                if e.revoked_at is None:
                    totals[e.ledger_domain] += e.gross_amount_minor
        return totals
