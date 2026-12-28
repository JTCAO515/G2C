"""Dual-channel Web Checkout orchestrator (Airwallex HK USD primary + Stripe HK/US fallback).

Supports:
  - `china_ready_starter_pack` ($34.99): transparently split per ADR-0018 §4.3 into
      1) 15-Day 10GB China Roaming eSIM ($19.99, physical/telecom service)
      2) 14-Day Explorer Trip Pass ($15.00, web cross-platform digital pass)
  - Individual Trip Pass SKUs ($11.99 .. $59.99) acquired directly on `go2china.space/checkout`
  - External physical service items (`esim` / `transfer`) eligible for member coupons ($5 / $8 off)

Fail-closed invariants:
  - Controlled by `CJ_COMMERCE_ENABLED=on`, `CJ_COMMERCE_WEB_CHECKOUT_ENABLED=on`, and
    `CJ_COMMERCE_NEW_SALES_PAUSED != on`.
  - Channel credentials come strictly from environment variables (Airwallex HK, Stripe HK, Stripe US).
    When no channel is configured, checkout fails closed with `WebCheckoutNotConfiguredError` (HTTP 503).
  - Never uses Apple IAP, never mixes Apple IAP with external channels, and respects US_NM CST/SOT guard.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import os
import threading
from typing import Any, Literal, Mapping

from .coupons import MemberCouponEngine
from .disclosure import Quote, split_checkout_cart
from .handoff_token import IssuedHandoffToken, WebToAppHandoffStore
from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .payments.airwallex_checkout import (
    AirwallexHKCheckoutClient,
    is_airwallex_hk_configured,
)
from .payments.stripe_checkout import (
    ENV_STRIPE_HK_SECRET_KEY,
    ENV_STRIPE_US_SECRET_KEY,
    PaymentNotConfiguredError,
    StripeCheckoutClient,
)
from .registry import CommerceSwitches, LegalEntity
from .trip_pass import (
    InMemoryTripPassStore,
    TRIP_PASS_BY_SKU_ID,
)

WebPaymentRail = Literal['airwallex_hk', 'stripe_hk', 'stripe_us']
WebCheckoutStatus = Literal['created', 'payment_pending', 'confirmed', 'failed', 'refunded']

STARTER_PACK_SKU_ID = 'china_ready_starter_pack'
STARTER_PACK_ESIM_MINOR = 1999       # $19.99 USD — 15-Day 10GB eSIM (HK/SG exit)
STARTER_PACK_PASS_MINOR = 1500       # $15.00 USD — 14-Day Explorer Pass web bundle rate (save $4.99)
STARTER_PACK_TOTAL_MINOR = STARTER_PACK_ESIM_MINOR + STARTER_PACK_PASS_MINOR  # $34.99 USD


class WebCheckoutNotConfiguredError(PaymentNotConfiguredError):
    """Raised fail-closed when web checkout switch is off or no payment rail has valid credentials."""


class WebCheckoutValidationError(ValueError):
    """Raised when a web checkout request has invalid SKU, missing eSIM consent, or rail mismatch."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_stripe_key_configured(env: Mapping[str, str], env_name: str) -> bool:
    raw = (env.get(env_name) or '').strip()
    if not raw or len(raw) < 10:
        return False
    lower = raw.lower()
    return not any(tok in lower for tok in ('placeholder', 'changeme', 'replace', 'dummy', '<'))


def available_web_payment_rails(env: Mapping[str, str] | None = None) -> tuple[WebPaymentRail, ...]:
    """Return configured external web payment rails in priority order (Airwallex HK USD first)."""
    source = os.environ if env is None else env
    rails: list[WebPaymentRail] = []
    if is_airwallex_hk_configured(source):
        rails.append('airwallex_hk')
    if _is_stripe_key_configured(source, ENV_STRIPE_HK_SECRET_KEY):
        rails.append('stripe_hk')
    if _is_stripe_key_configured(source, ENV_STRIPE_US_SECRET_KEY):
        rails.append('stripe_us')
    return tuple(rails)


def select_web_payment_rail(
    *,
    preferred_rail: WebPaymentRail | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[WebPaymentRail, LegalEntity]:
    """Select an active web payment rail or fail closed when none are configured."""
    available = available_web_payment_rails(env)
    if not available:
        raise WebCheckoutNotConfiguredError('no external web checkout payment rails configured')
    if preferred_rail is not None:
        if preferred_rail not in available:
            raise WebCheckoutNotConfiguredError(f'requested payment rail not configured: {preferred_rail}')
        chosen = preferred_rail
    else:
        chosen = available[0]
    entity: LegalEntity = 'US_NM' if chosen == 'stripe_us' else 'HK'
    return chosen, entity


@dataclass(frozen=True)
class WebCheckoutLineItem:
    item_code: str
    title_en: str
    title_zh: str
    category: Literal['physical_esim', 'digital_trip_pass']
    amount_minor: int
    currency: str
    seller_name: str
    mor_entity: str
    legal_entity: LegalEntity
    apple_policy_basis: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'item_code': self.item_code,
            'title_en': self.title_en,
            'title_zh': self.title_zh,
            'category': self.category,
            'amount_minor': self.amount_minor,
            'amount_display_usd': f'${self.amount_minor / 100:.2f}',
            'currency': self.currency,
            'seller_name': self.seller_name,
            'mor_entity': self.mor_entity,
            'legal_entity': self.legal_entity,
            'apple_policy_basis': self.apple_policy_basis,
        }


@dataclass(frozen=True)
class WebCheckoutSession:
    session_id: str
    client_request_id: str
    user_id: str
    sku_id: str
    payment_rail: WebPaymentRail
    legal_entity: LegalEntity
    payment_intent_id: str
    client_secret: str
    gross_amount_minor: int
    discount_minor: int
    net_amount_minor: int
    currency: str
    native_usd_settlement: bool
    line_items: tuple[WebCheckoutLineItem, ...]
    split_reasons: tuple[str, ...]
    status: WebCheckoutStatus
    esim_compatibility_acknowledged: bool
    entitlement_id: str | None = None
    coupon_ids: tuple[str, ...] = ()
    applied_coupon_id: str | None = None
    created_at: datetime = _utc_now()
    confirmed_at: datetime | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            'session_id': self.session_id,
            'sku_id': self.sku_id,
            'payment_rail': self.payment_rail,
            'legal_entity': self.legal_entity,
            'payment_intent_id': self.payment_intent_id,
            'client_secret': self.client_secret,
            'gross_amount_minor': self.gross_amount_minor,
            'discount_minor': self.discount_minor,
            'net_amount_minor': self.net_amount_minor,
            'net_display_usd': f'${self.net_amount_minor / 100:.2f}',
            'currency': self.currency,
            'native_usd_settlement': self.native_usd_settlement,
            'line_items': [li.to_dict() for li in self.line_items],
            'split_applied': len(self.line_items) > 1,
            'split_reasons': list(self.split_reasons),
            'status': self.status,
            'entitlement_id': self.entitlement_id,
            'unlocked_coupon_ids': list(self.coupon_ids),
            'applied_coupon_id': self.applied_coupon_id,
            'created_at': self.created_at.isoformat(),
            'confirmed_at': self.confirmed_at.isoformat() if self.confirmed_at else None,
        }


class WebCheckoutService:
    """Orchestrates fail-closed dual-channel Web Checkout, entitlement activation, and QR handoff."""

    def __init__(
        self,
        *,
        trip_pass_store: InMemoryTripPassStore,
        coupon_engine: MemberCouponEngine,
        handoff_store: WebToAppHandoffStore,
        airwallex_client: AirwallexHKCheckoutClient | None = None,
        stripe_client: StripeCheckoutClient | None = None,
    ) -> None:
        self._trip_pass_store = trip_pass_store
        self._coupon_engine = coupon_engine
        self._handoff_store = handoff_store
        self._airwallex_client = airwallex_client
        self._stripe_client = stripe_client
        self._lock = threading.RLock()
        self._sessions: dict[str, WebCheckoutSession] = {}
        self._by_req_id: dict[tuple[str, str], str] = {}
        self._by_pi: dict[str, str] = {}

    def public_rail_status(self, *, env: Mapping[str, str] | None = None) -> dict[str, Any]:
        source = os.environ if env is None else env
        switches = CommerceSwitches.from_env(source)
        web_switch_on = switches.enabled and (not switches.new_sales_paused) and switches.web_checkout_enabled
        rails = available_web_payment_rails(source) if web_switch_on else ()
        return {
            'checkout_enabled': bool(web_switch_on and rails),
            'web_checkout_switch_on': web_switch_on,
            'configured_rails': list(rails),
            'primary_rail': rails[0] if rails else None,
            'rails': {
                'airwallex_hk': {
                    'configured': 'airwallex_hk' in rails,
                    'legal_entity': 'HK',
                    'currency': 'USD',
                    'native_usd_settlement': True,
                },
                'stripe_hk': {
                    'configured': 'stripe_hk' in rails,
                    'legal_entity': 'HK',
                    'currency': 'USD',
                    'native_usd_settlement': False,
                },
                'stripe_us': {
                    'configured': 'stripe_us' in rails,
                    'legal_entity': 'US_NM',
                    'currency': 'USD',
                    'native_usd_settlement': True,
                    'cst_sot_guard': 'no_forward_airfare_or_hotel_principal',
                },
            },
        }

    def create_session(
        self,
        *,
        user_id: str,
        client_request_id: str,
        sku_id: str,
        preferred_rail: WebPaymentRail | None = None,
        esim_compatibility_acknowledged: bool = False,
        return_url: str | None = None,
        env: Mapping[str, str] | None = None,
        now: datetime | None = None,
    ) -> tuple[WebCheckoutSession, bool]:
        source = os.environ if env is None else env
        switches = CommerceSwitches.from_env(source)
        if not (switches.enabled and switches.web_checkout_enabled and not switches.new_sales_paused):
            raise WebCheckoutNotConfiguredError('web checkout is disabled (fail-closed)')

        clean_user = (user_id or '').strip()
        clean_req = (client_request_id or '').strip()
        clean_sku = (sku_id or '').strip()
        if not clean_user or not clean_req or not clean_sku:
            raise WebCheckoutValidationError('user_id, client_request_id, and sku_id are required')
        assert_no_sensitive_data({'req': clean_req, 'sku': clean_sku}, context='web_checkout.create')

        rail, legal_entity = select_web_payment_rail(preferred_rail=preferred_rail, env=source)
        stamp = _utc_now() if now is None else now
        seller_label = 'Go2China Hong Kong Limited (HK)' if legal_entity == 'HK' else 'Go2China US LLC (US_NM)'
        mor_label = f'G2C_{legal_entity}'

        with self._lock:
            existing_id = self._by_req_id.get((clean_user, clean_req))
            if existing_id is not None:
                existing = self._sessions[existing_id]
                if existing.sku_id != clean_sku or existing.payment_rail != rail:
                    raise WebCheckoutValidationError('client_request_id already bound to another checkout session')
                return existing, False

        line_items: list[WebCheckoutLineItem] = []
        split_reasons: tuple[str, ...] = ()
        if clean_sku == STARTER_PACK_SKU_ID:
            if not esim_compatibility_acknowledged:
                raise WebCheckoutValidationError(
                    'device compatibility acknowledgement is required for China Ready Starter Pack (includes eSIM)'
                )
            # Run ADR-0018 split_checkout_cart validation for transparent non-bundled line items.
            q_esim = Quote(
                quote_id=generate_safe_opaque_id('qe', 12),
                supplier_id='esim_access',
                mor_entity=mor_label,
                seller_name=seller_label,
                legal_entity=legal_entity,
                mode='L3',
                product_type='esim',
                bundle_category='connectivity',
                amount_minor=STARTER_PACK_ESIM_MINOR,
                taxes_and_fees_minor=0,
                currency='USD',
                quoted_at=stamp,
                expires_at=stamp + timedelta(minutes=30),
                cancellation_summary='Full refund before eSIM profile installation.',
            )
            q_pass = Quote(
                quote_id=generate_safe_opaque_id('qe', 12),
                supplier_id='g2c_trip_pass',
                mor_entity=mor_label,
                seller_name=f'{seller_label} Digital',
                legal_entity=legal_entity,
                mode='L3',
                product_type='esim',
                bundle_category='other',
                amount_minor=STARTER_PACK_PASS_MINOR,
                taxes_and_fees_minor=0,
                currency='USD',
                quoted_at=stamp,
                expires_at=stamp + timedelta(minutes=30),
                cancellation_summary='Refundable within 7 days if unused.',
            )
            split_result = split_checkout_cart([q_esim, q_pass], has_travel_agency_license=False)
            split_reasons = split_result.split_reasons
            line_items = [
                WebCheckoutLineItem(
                    item_code='esim_15d_10gb_hk_sg',
                    title_en='15-Day 10GB China Roaming eSIM (HK/SG Exit)',
                    title_zh='15天 10GB 中国漫游 eSIM（港新出口）',
                    category='physical_esim',
                    amount_minor=STARTER_PACK_ESIM_MINOR,
                    currency='USD',
                    seller_name=seller_label,
                    mor_entity=mor_label,
                    legal_entity=legal_entity,
                    apple_policy_basis='Apple 3.1.3(e) external telecom service',
                ),
                WebCheckoutLineItem(
                    item_code='pass_explorer_14d',
                    title_en='G2C 14-Day Explorer Trip Pass (Web Starter Rate)',
                    title_zh='Go2China 14天主力畅游证（启动包专享价）',
                    category='digital_trip_pass',
                    amount_minor=STARTER_PACK_PASS_MINOR,
                    currency='USD',
                    seller_name=f'{seller_label} Digital',
                    mor_entity=mor_label,
                    legal_entity=legal_entity,
                    apple_policy_basis='Apple 3.1.3(b) cross-platform web entitlement',
                ),
            ]
            gross_minor = STARTER_PACK_TOTAL_MINOR
        elif clean_sku in TRIP_PASS_BY_SKU_ID:
            sku = TRIP_PASS_BY_SKU_ID[clean_sku]
            line_items = [
                WebCheckoutLineItem(
                    item_code=sku.sku_id,
                    title_en=sku.name_en,
                    title_zh=sku.name_zh,
                    category='digital_trip_pass',
                    amount_minor=sku.price_usd_minor,
                    currency='USD',
                    seller_name=f'{seller_label} Digital',
                    mor_entity=mor_label,
                    legal_entity=legal_entity,
                    apple_policy_basis='Apple 3.1.3(b) cross-platform web entitlement',
                )
            ]
            gross_minor = sku.price_usd_minor
        else:
            raise WebCheckoutValidationError(f'unsupported web checkout sku_id: {clean_sku!r}')

        session_id = generate_safe_opaque_id('wc', 16)
        if rail == 'airwallex_hk':
            awx = self._airwallex_client or AirwallexHKCheckoutClient(env=source)
            pi = awx.create_payment_intent(
                legal_entity='HK',
                amount_minor=gross_minor,
                currency='USD',
                merchant_order_id=session_id,
                request_id=f'awx:{clean_req}',
                product_type='esim' if clean_sku == STARTER_PACK_SKU_ID else 'trip_pass',
                session_id=session_id,
                return_url=return_url,
                payment_channel='airwallex_hk',
            )
            pi_id = pi.payment_intent_id
            client_secret = pi.client_secret
            native_usd = pi.native_usd_settlement
        else:
            stripe = self._stripe_client or StripeCheckoutClient(env=source)
            pi_stripe = stripe.create_payment_intent(
                legal_entity=legal_entity,
                amount_minor=gross_minor,
                currency='USD',
                order_id=session_id,
                client_request_id=clean_req,
                product_type='esim' if clean_sku == STARTER_PACK_SKU_ID else 'trip_pass',
                supplier_id='g2c_web_checkout',
                offer_id=clean_sku,
                payment_channel=rail,
            )
            pi_id = pi_stripe.payment_intent_id
            client_secret = pi_stripe.client_secret
            native_usd = legal_entity == 'US_NM'

        session = WebCheckoutSession(
            session_id=session_id,
            client_request_id=clean_req,
            user_id=clean_user,
            sku_id=clean_sku,
            payment_rail=rail,
            legal_entity=legal_entity,
            payment_intent_id=pi_id,
            client_secret=client_secret,
            gross_amount_minor=gross_minor,
            discount_minor=0,
            net_amount_minor=gross_minor,
            currency='USD',
            native_usd_settlement=native_usd,
            line_items=tuple(line_items),
            split_reasons=split_reasons,
            status='payment_pending',
            esim_compatibility_acknowledged=esim_compatibility_acknowledged,
            created_at=stamp,
        )
        with self._lock:
            self._sessions[session.session_id] = session
            self._by_req_id[(clean_user, clean_req)] = session.session_id
            self._by_pi[pi_id] = session.session_id
        return session, True

    def confirm_payment(
        self,
        *,
        session_id: str | None = None,
        payment_intent_id: str | None = None,
        now: datetime | None = None,
    ) -> WebCheckoutSession:
        """Confirm a paid web checkout session, activate web Trip Pass entitlement, and unlock member coupons."""
        stamp = _utc_now() if now is None else now
        with self._lock:
            sid = session_id
            if sid is None and payment_intent_id:
                sid = self._by_pi.get(payment_intent_id.strip())
            if sid is None or sid not in self._sessions:
                raise LookupError('web checkout session not found')
            session = self._sessions[sid]
            if session.status == 'confirmed':
                return session
            if session.status in ('failed', 'refunded'):
                raise WebCheckoutValidationError(f'cannot confirm session in status={session.status}')

            pass_sku_id = 'pass_explorer_14d' if session.sku_id == STARTER_PACK_SKU_ID else session.sku_id
            pass_gross = STARTER_PACK_PASS_MINOR if session.sku_id == STARTER_PACK_SKU_ID else session.net_amount_minor
            entitlement, _ = self._trip_pass_store.activate_from_web_checkout(
                user_id=session.user_id,
                sku_id=pass_sku_id,
                checkout_session_id=session.session_id,
                legal_entity=session.legal_entity,
                gross_amount_minor=pass_gross,
                currency=session.currency,
                activated_at=stamp,
            )
            coupons = self._coupon_engine.issue_for_entitlement(entitlement, now=stamp)
            confirmed = replace(
                session,
                status='confirmed',
                entitlement_id=entitlement.entitlement_id,
                coupon_ids=tuple(c.coupon_id for c in coupons),
                confirmed_at=stamp,
            )
            self._sessions[sid] = confirmed
            return confirmed

    def get_session(self, session_id: str, *, caller_user_id: str | None = None) -> WebCheckoutSession | None:
        with self._lock:
            session = self._sessions.get((session_id or '').strip())
            if session is None:
                return None
            if caller_user_id is not None and session.user_id != caller_user_id:
                return None
            return session

    def issue_handoff_qr(
        self,
        *,
        session_id: str,
        caller_user_id: str,
        ttl_seconds: int = 300,
        now: datetime | None = None,
        env_override: Mapping[str, str] | None = None,
    ) -> IssuedHandoffToken:
        """Issue a short-lived single-use QR sync token ONLY after payment is confirmed."""
        session = self.get_session(session_id, caller_user_id=caller_user_id)
        if session is None:
            raise LookupError('web checkout session not found')
        if session.status != 'confirmed':
            raise WebCheckoutValidationError('handoff QR token requires confirmed payment status')
        return self._handoff_store.issue(
            owner_user_id=session.user_id,
            session_id=session.session_id,
            target_path='wallet/sync',
            entitlement_id=session.entitlement_id,
            order_ids=(session.session_id,),
            coupon_ids=session.coupon_ids,
            ttl_seconds=ttl_seconds,
            now=now,
            env_override=env_override,
        )
