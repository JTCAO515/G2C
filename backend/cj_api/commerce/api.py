"""Mountable FastAPI HTTP layer for ADR-0018 Wave C2a commerce operations.

Kept intentionally decoupled from backend/cj_api/local_app.py (parallel PR #3021 boundary).
Callers mount it via register_commerce_routes(app, services) or create_commerce_app(services).

Security & compliance invariants:
  - Fail-closed caller authentication (401 unless an explicit auth_verifier is configured).
  - Thread-safe in-memory sliding-window rate limiting (429 with Retry-After).
  - Strict product_type allowlist derived from registry.PRODUCT_CATEGORY_SWITCH.
  - officialOnly venues NEVER pollute affiliate click attribution metrics.
  - All commerce switches default off (503 for new sales when master/category/supplier is off
    or CJ_COMMERCE_NEW_SALES_PAUSED=on); post-purchase order lookup, LPA install links, and
    refunds ALWAYS stay available for existing orders.
  - Device compatibility acknowledgement is mandatory before eSIM order creation.
  - Quotes are checked for freshness (expired quote -> 409).
  - Stripe webhook enforces HMAC-SHA256 + replay window and strict PAID -> BOOKING ->
    CONFIRMED | UNKNOWN | FAILED transitions; UNKNOWN strictly forbids blind re-provisioning.
"""
from collections import deque
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import logging
import os
import re
import secrets
import threading
import time
from typing import Any, Callable, Literal, Mapping

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..public_launch_runtime import extract_client_ip

from .affiliate.links import UnsafeDestinationError, build_affiliate_link
from .affiliate.router import AffiliateClickRecord, ClickRecorder
from .coupons import (
    CouponComplianceError,
    CouponEngineProtocol,
    CouponValidationError,
    MemberCouponEngine,
    forbid_iap_physical_mix,
)
from .disclosure import Quote, QuoteExpiredError, build_disclosure_snapshot, validate_quote_freshness
from .handoff_token import (
    HandoffNotConfiguredError,
    HandoffTokenExpiredError,
    HandoffTokenInvalidError,
    HandoffTokenOwnershipError,
    HandoffTokenReplayedError,
    WebToAppHandoffStore,
)
from .ledger.service import LedgerService
from .orders.pii_guard import SensitiveDataError, assert_no_sensitive_data, generate_safe_opaque_id
from .payments.airwallex_checkout import (
    AirwallexHKCheckoutClient,
    AirwallexNotConfiguredError,
    verify_airwallex_webhook_signature,
)
from .sku_catalog import DEFAULT_PRODUCT_CATALOG, ProductCatalogRegistry
from .trip_pass import (
    AppleIapVerificationError,
    AppleIapVerifierNotConfiguredError,
    AppleTransactionJwsVerifier,
    InMemoryTripPassStore,
    TRIP_PASS_CATALOG,
    TripPassComplianceError,
    TripPassStore,
    X5cAppleStoreKitJwsVerifier,
)
from .web_checkout import (
    WebCheckoutNotConfiguredError,
    WebCheckoutService,
    WebCheckoutSessionStore,
    WebCheckoutValidationError,
    WebPaymentRail,
)
from ..voice_wallet import (
    InMemoryVoiceWalletService,
    VoiceWalletCaller,
    VoiceWalletConflictError,
    VoiceWalletHttpServices,
    VoiceWalletPort,
    register_voice_wallet_routes,
)
from ..trip_share import (
    InMemoryTripShareRepository,
    TripSharePIIViolationError,
    TripShareValidationError,
    VoteReaction,
)
from .orders.repository import (
    CommerceOrder,
    CreateOrderCommand,
    IdempotencyConflictError,
    InMemoryOrderRepository,
    OrderRepository,
    PostgresOrderRepository,
)
from .orders.state_machine import (
    BlindRetryForbiddenError,
    InvalidStateTransitionError,
    OrderStatus,
    PaymentStatus,
)
from .payments.stripe_checkout import (
    PaymentNotConfiguredError,
    PaymentPolicyError,
    StripeCheckoutClient,
    StripeRefundError,
    WebhookSignatureError,
    assert_not_apple_iap,
    assert_stripe_entity_policy,
    verify_stripe_webhook_signature,
)
from .readiness import (
    DeviceCompatibilityInput,
    TripStopInput,
    derive_trip_readiness_kit,
)
from .sourcing_pro import (
    InMemorySourcingProStore,
    SampleShipmentBridgeRequest,
    SourcingComplianceError,
    SourcingProDisabledError,
    SourcingProError,
    build_sourcing_partner_referral,
    build_sourcing_pro_catalog_snapshot,
    estimate_sample_shipping_bridge,
)
from .receipts.expense_export import (
    ExpenseCategory,
    ExpenseReceiptError,
    WalletExpenseEntry,
    WalletPaymentChannel,
    generate_business_expense_pack,
    is_expense_pack_enabled,
    redact_expense_pack_error,
)
from .registry import (
    CapabilityRegistry,
    CommerceSwitches,
    LegalEntity,
    PRODUCT_CATEGORY_SWITCH,
    ProductType,
    is_multi_worker_runtime,
)
from .suppliers.esim.base import (
    DEFAULT_ESIM_COMPATIBILITY,
    EsimSupplierAdapter,
    EsimSupplierError,
    ForbiddenEsimCopyError,
    SupplierActivationFailedError,
    SupplierInsufficientBalanceError,
    SupplierNotConfiguredError,
    SupplierOfferNotFoundError,
    SupplierTimeoutUnknownError,
    normalize_exit_region,
    validate_currency,
)
from .suppliers.experiences.creatrip_deposit import (
    ExperienceDepositRepository,
    PostgresExperienceDepositRepository,
)
from .suppliers.hotels.base import (
    HotelBookingRejectedError,
    HotelPaymentContractError,
    HotelRateOffer,
    HotelSearchQuery,
    HotelSupplierAdapter,
    HotelSupplierError,
    LateArrivalNoteRequiredError,
    LookToBookQueryError,
    LookToBookRateLimitError,
)
from .suppliers.logistics.sf_express import (
    DeliveryWindowViolationError,
    DomesticLuggageRequest,
    InternationalParcelRequest,
    LogisticsError,
    LogisticsPiiError,
    LogisticsValidationError,
    SUPPLIER_ID_DOMESTIC,
    SUPPLIER_ID_INTERNATIONAL,
    SfExpressAdapter,
)
from .suppliers.transfers.base import (
    FlightArrivalInfo,
    TransferSearchQuery,
    TransferSupplierAdapter,
    TransferSupplierError,
    TransferValidationError,
)

ALLOWED_PRODUCT_TYPES: frozenset[str] = frozenset(PRODUCT_CATEGORY_SWITCH.keys())
_STRIPE_ENTITIES: frozenset[str] = frozenset(('HK', 'US_NM'))
_CHANNEL_IOS_NATIVE = 'ios_native'


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class CallerIdentity:
    user_id: str
    subject: str | None = None
    is_admin: bool = False


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window limiter keyed by (scope, caller_key)."""

    def __init__(
        self,
        *,
        limits: Mapping[str, tuple[int, float]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limits: dict[str, tuple[int, float]] = dict(limits or {
            'affiliate_resolve': (30, 60.0),
            'esim_offers': (60, 60.0),
            'esim_orders': (15, 60.0),
            'orders_read': (60, 60.0),
            'orders_refund': (10, 60.0),
            'hotel_search': (10, 60.0),
            'hotel_prebook': (15, 60.0),
            'transfer_search': (20, 60.0),
            'logistics_quote': (20, 60.0),
            'readiness_derive': (60, 60.0),
            'expense_pack_export': (15, 60.0),
            'trip_pass_sync': (30, 60.0),
            'coupon_redeem': (20, 60.0),
            'web_checkout_create': (15, 60.0),
            'handoff_qr': (20, 60.0),
            'trip_share_create': (20, 60.0),
            'trip_share_read': (60, 60.0),
            'trip_share_vote': (30, 60.0),
            'sourcing_pro_read': (60, 60.0),
            'sourcing_pro_action': (20, 60.0),
        })
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def allow(self, scope: str, key: str) -> tuple[bool, int]:
        limit_cfg = self._limits.get(scope)
        if limit_cfg is None:
            return True, 0
        max_requests, window_seconds = limit_cfg
        now = self._clock()
        cutoff = now - window_seconds
        bucket_key = (scope, key)
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            if bucket is None:
                bucket = deque()
                self._buckets[bucket_key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0


@dataclass(frozen=True)
class StoredQuote:
    quote: Quote
    offer_id: str
    owner_user_id: str
    compatibility: dict[str, object]
    roaming_exit_region: str | None = None
    credit_type: str | None = None


class InMemoryQuoteStore:
    """Stores recently quoted offers so order creation verifies server-issued freshness & terms."""

    def __init__(self, *, max_entries: int = 2048) -> None:
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self._entries: dict[str, StoredQuote] = {}

    def put(self, entry: StoredQuote) -> None:
        with self._lock:
            if len(self._entries) >= self._max_entries:
                oldest_key = next(iter(self._entries))
                self._entries.pop(oldest_key, None)
            self._entries[entry.quote.quote_id] = entry

    def get(self, quote_id: str) -> StoredQuote | None:
        with self._lock:
            return self._entries.get(quote_id)


class InMemoryWebhookEventStore:
    """Thread-safe idempotency set for processed webhook event IDs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processed: set[str] = set()

    def is_processed(self, event_id: str) -> bool:
        with self._lock:
            return event_id in self._processed

    def mark_processed(self, event_id: str) -> None:
        with self._lock:
            self._processed.add(event_id)


@dataclass(frozen=True)
class ManualFollowupItem:
    """Ops follow-up ticket for UNKNOWN timeout orders whose supplier_order_id could not be resolved automatically."""

    ticket_id: str
    order_id: str
    platform_reference: str
    supplier_id: str
    legal_entity: LegalEntity
    reason: str
    queued_at: datetime


class InMemoryManualFollowupQueue:
    """Thread-safe idempotent manual follow-up queue for unresolved UNKNOWN timeout orders."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items_by_order: dict[str, ManualFollowupItem] = {}

    def enqueue(
        self,
        *,
        order_id: str,
        platform_reference: str,
        supplier_id: str,
        legal_entity: LegalEntity,
        reason: str,
        now: datetime,
    ) -> ManualFollowupItem:
        with self._lock:
            existing = self._items_by_order.get(order_id)
            if existing is not None:
                return existing
            item = ManualFollowupItem(
                ticket_id=generate_safe_opaque_id('mf', 12),
                order_id=order_id,
                platform_reference=platform_reference,
                supplier_id=supplier_id,
                legal_entity=legal_entity,
                reason=reason,
                queued_at=now,
            )
            self._items_by_order[order_id] = item
            return item

    def get(self, order_id: str) -> ManualFollowupItem | None:
        with self._lock:
            return self._items_by_order.get(order_id)

    def list_items(self) -> tuple[ManualFollowupItem, ...]:
        with self._lock:
            return tuple(self._items_by_order.values())


@dataclass
class CommerceServices:
    order_repo: OrderRepository = field(default_factory=InMemoryOrderRepository)
    experience_deposit_repo: ExperienceDepositRepository | None = None
    ledger_service: LedgerService | None = None
    esim_adapters: Mapping[str, EsimSupplierAdapter] = field(default_factory=dict)
    hotel_adapters: Mapping[str, HotelSupplierAdapter] = field(default_factory=dict)
    transfer_adapters: Mapping[str, TransferSupplierAdapter] = field(default_factory=dict)
    logistics_adapters: Mapping[str, SfExpressAdapter] = field(default_factory=dict)
    stripe_client: StripeCheckoutClient | None = None
    airwallex_client: AirwallexHKCheckoutClient | None = None
    apple_jws_verifier: AppleTransactionJwsVerifier | None = None
    voice_pack_jws_verifier: AppleTransactionJwsVerifier | None = None
    trip_pass_store: TripPassStore = field(default_factory=InMemoryTripPassStore)
    sourcing_pro_store: InMemorySourcingProStore = field(default_factory=InMemorySourcingProStore)
    coupon_engine: CouponEngineProtocol = field(default_factory=MemberCouponEngine)
    handoff_store: WebToAppHandoffStore = field(default_factory=WebToAppHandoffStore)
    trip_share_repo: InMemoryTripShareRepository = field(default_factory=InMemoryTripShareRepository)
    web_checkout_session_store: WebCheckoutSessionStore | None = None
    web_checkout_service: WebCheckoutService | None = None
    voice_wallet_service: VoiceWalletPort | None = None
    click_recorder: ClickRecorder | None = None
    capability_registry: CapabilityRegistry = field(default_factory=CapabilityRegistry)
    env_provider: Callable[[], Mapping[str, str]] = field(default_factory=lambda: (lambda: os.environ))
    auth_verifier: Callable[[Request], CallerIdentity] | None = None
    rate_limiter: SlidingWindowRateLimiter = field(default_factory=SlidingWindowRateLimiter)
    quote_store: InMemoryQuoteStore = field(default_factory=InMemoryQuoteStore)
    webhook_events: InMemoryWebhookEventStore = field(default_factory=InMemoryWebhookEventStore)
    manual_followup_queue: InMemoryManualFollowupQueue = field(default_factory=InMemoryManualFollowupQueue)
    clock: Callable[[], datetime] = _utc_now
    webhook_clock_ts: Callable[[], int] | None = None
    sandbox_mode: bool = False
    sku_catalog: ProductCatalogRegistry | None = None


class CreateEsimOrderRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    client_request_id: str = Field(min_length=1, max_length=128)
    offer_id: str = Field(min_length=1, max_length=128)
    quote_id: str | None = Field(default=None, max_length=128)
    supplier_id: str = Field(default='esim_access', min_length=1, max_length=64)
    legal_entity: LegalEntity = 'HK'
    currency: str = Field(default='USD', min_length=3, max_length=3)
    device_compatibility_acknowledged: bool = False
    trip_id: str | None = Field(default=None, max_length=128)
    payment_channel: str = Field(default='stripe', min_length=1, max_length=32)


class RefundOrderRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    reason: str | None = Field(default=None, max_length=256)
    amount_minor: int | None = Field(default=None, ge=1)


class AffiliateResolveRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    partner_id: str = Field(min_length=1, max_length=64)
    product_type: str = Field(min_length=1, max_length=64)
    destination_url: str | None = Field(default=None, max_length=1024)
    venue_id: str | None = Field(default=None, max_length=128)
    venue_name: str | None = Field(default=None, max_length=256)
    session_seed: str | None = Field(default=None, max_length=256)


class HotelRatesSearchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    supplier_id: str = Field(default='nuitee_liteapi', min_length=1, max_length=64)
    legal_entity: LegalEntity = 'HK'
    session_id: str = Field(min_length=1, max_length=128)
    city: str = Field(min_length=1, max_length=100)
    country_code: str = Field(default='CN', min_length=2, max_length=2)
    checkin: date
    checkout: date
    adults: int = Field(ge=1, le=50)
    children: int = Field(default=0, ge=0, le=50)
    currency: str = Field(default='USD', min_length=3, max_length=3)
    estimated_arrival_local_time: str | None = Field(default=None, max_length=16)
    late_arrival_note: str | None = Field(default=None, max_length=500)


class HotelPrebookRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    client_request_id: str = Field(min_length=1, max_length=128)
    offer_id: str = Field(min_length=1, max_length=128)
    quote_id: str | None = Field(default=None, max_length=128)
    supplier_id: str = Field(default='nuitee_liteapi', min_length=1, max_length=64)
    legal_entity: LegalEntity = 'HK'
    late_arrival_note: str | None = Field(default=None, max_length=500)


class TransferSearchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    supplier_id: str = Field(default='mozio', min_length=1, max_length=64)
    legal_entity: LegalEntity = 'HK'
    airport_code: str = Field(min_length=3, max_length=3)
    dropoff_area: str = Field(min_length=1, max_length=200)
    direction: Literal['airport_to_city', 'city_to_airport'] = 'airport_to_city'
    flight_number: str = Field(min_length=2, max_length=16)
    departure_date: date | None = None
    arrival_date: date
    arrival_local_time: str = Field(min_length=4, max_length=8)
    crosses_midnight: bool = False
    passengers: int = Field(ge=1, le=16)
    luggage_pieces: int = Field(ge=0, le=24)
    currency: str = Field(default='USD', min_length=3, max_length=3)
    requires_non_cn_phone_support: bool = True


class DomesticLuggageQuoteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    supplier_id: str = Field(default=SUPPLIER_ID_DOMESTIC, min_length=1, max_length=64)
    origin_city: str = Field(min_length=1, max_length=64)
    destination_city: str = Field(min_length=1, max_length=64)
    sender_location_name: str = Field(min_length=1, max_length=160)
    receiver_location_name: str = Field(min_length=1, max_length=160)
    sender_handover_note: str = Field(min_length=1, max_length=300)
    receiver_handover_note: str = Field(min_length=1, max_length=300)
    bag_count: int = Field(ge=1, le=20)
    total_weight_kg: float = Field(gt=0, le=70.0)
    pickup_at: datetime
    promised_delivery_at: datetime
    checkout_at: datetime
    remark: str = Field(default='', max_length=300)
    currency: str = Field(default='CNY', min_length=3, max_length=3)


class InternationalParcelQuoteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    supplier_id: str = Field(default=SUPPLIER_ID_INTERNATIONAL, min_length=1, max_length=64)
    origin_city: str = Field(min_length=1, max_length=64)
    destination_country: str = Field(min_length=2, max_length=2)
    weight_kg: float = Field(gt=0, le=70.0)
    declared_category: str = Field(min_length=1, max_length=80)
    item_description: str = Field(min_length=1, max_length=300)
    declared_value_minor: int = Field(ge=0, le=100_000_000)
    currency: str = Field(default='CNY', min_length=3, max_length=3)
    sender_handover_note: str = Field(default='', max_length=300)
    remark: str = Field(default='', max_length=300)


class ReadinessStopPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')

    name_zh: str = Field(default='', max_length=160)
    name_en: str = Field(default='', max_length=160)
    visit_date: date | None = None


class ReadinessDeriveRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    trip_days: int = Field(ge=1, le=180)
    stops: list[ReadinessStopPayload] = Field(default_factory=list, max_length=100)
    device_region: str | None = Field(default=None, max_length=40)
    device_model: str | None = Field(default=None, max_length=80)
    carrier_locked: bool = False
    hardware_supports_esim: bool = True
    ios_version_major: int | None = Field(default=None, ge=1, le=99)
    ios_version_minor: int | None = Field(default=None, ge=0, le=99)
    origin_region: str | None = Field(default=None, max_length=64)
    next_region: str | None = Field(default=None, max_length=64)
    has_domestic_flight: bool = False
    include_all_official_anchors: bool = True
    locale: str = Field(default='en', max_length=16)


class ExpensePackEntryPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')

    entry_date: str = Field(min_length=10, max_length=10)
    payment_channel: WalletPaymentChannel
    merchant_zh: str = Field(default='', max_length=160)
    merchant_en: str = Field(min_length=1, max_length=160)
    category: ExpenseCategory = 'other'
    amount_cny_minor: int = Field(ge=0)
    fx_rate_cny_to_target: str = Field(min_length=1, max_length=32)
    target_currency: str = Field(default='USD', min_length=3, max_length=3)
    foreign_card_fee_applied: bool = False
    city: str = Field(default='', max_length=80)
    memo: str = Field(default='', max_length=240)
    receipt_ref: str = Field(default='', max_length=64)


class ExpensePackExportRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    trip_title: str = Field(default='China Business Trip', min_length=1, max_length=120)
    target_currency: str = Field(default='USD', min_length=3, max_length=3)
    entries: list[ExpensePackEntryPayload] = Field(min_length=1, max_length=200)


class SourcingSampleEstimateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    origin_city: str = Field(min_length=1, max_length=64)
    destination_country: str = Field(min_length=2, max_length=2)
    weight_kg: float = Field(gt=0.0, le=70.0)
    sample_category: str = Field(min_length=1, max_length=80)
    item_description: str = Field(min_length=1, max_length=300)
    declared_value_minor: int = Field(ge=0, le=100_000_000)
    currency: str = Field(default='CNY', min_length=3, max_length=3)
    sender_handover_note: str = Field(
        default='Market booth or hotel front desk pickup (no room number)',
        max_length=300,
    )
    remark: str = Field(default='', max_length=300)
    locale: str = Field(default='en', min_length=2, max_length=16)


class SourcingPartnerReferralRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    partner_id: str = Field(min_length=1, max_length=32)
    hub_id: str | None = Field(default=None, max_length=32)
    locale: str = Field(default='en', min_length=2, max_length=16)


def _require_caller(services: CommerceServices, request: Request) -> CallerIdentity:
    if services.auth_verifier is None:
        raise HTTPException(status_code=401, detail='authentication_required')
    caller = services.auth_verifier(request)
    if caller is None or not caller.user_id:
        raise HTTPException(status_code=401, detail='authentication_required')
    return caller


def _enforce_rate_limit(services: CommerceServices, scope: str, key: str) -> None:
    allowed, retry_after = services.rate_limiter.allow(scope, key)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail='rate_limit_exceeded',
            headers={'Retry-After': str(retry_after)},
        )


def _serialize_order(order: CommerceOrder) -> dict[str, object]:
    entitlement = dict(order.entitlement_payload or {})
    return {
        'order_id': order.order_id,
        'client_request_id': order.client_request_id,
        'legal_entity': order.legal_entity,
        'mode': order.mode,
        'mor_entity': order.mor_entity,
        'supplier_id': order.supplier_id,
        'supplier_order_id': order.supplier_order_id,
        'product_type': order.product_type,
        'gross_amount_minor': order.gross_amount_minor,
        'currency': order.currency,
        'payment_status': order.payment_status.value,
        'fulfillment_status': order.fulfillment_status.value,
        'refund_status': order.refund_status.value,
        'is_confirmed': order.is_confirmed,
        'lpa_activation_code': entitlement.get('lpa_activation_code'),
        'apple_universal_install_url': entitlement.get('apple_universal_install_url'),
        'roaming_exit_region': entitlement.get('roaming_exit_region'),
        'credit_type': entitlement.get('credit_type'),
        'device_compatibility': entitlement.get('device_compatibility') or DEFAULT_ESIM_COMPATIBILITY.to_dict(),
        'entitlement_payload': entitlement,
        'disclosure_snapshot': dict(order.disclosure_snapshot),
        'trip_id': order.trip_id,
        'created_at': order.created_at.astimezone(timezone.utc).isoformat(),
        'updated_at': order.updated_at.astimezone(timezone.utc).isoformat(),
    }


def _check_order_owner(order: CommerceOrder | None, caller: CallerIdentity) -> CommerceOrder:
    if order is None:
        raise HTTPException(status_code=404, detail='order_not_found')
    if not caller.is_admin and order.user_id != caller.user_id:
        raise HTTPException(status_code=404, detail='order_not_found')
    return order


def _new_sale_denial_detail(switches: CommerceSwitches, *, category_on: bool, supplier_id: str) -> str:
    if not switches.enabled:
        return 'commerce_disabled'
    if switches.new_sales_paused:
        return 'new_sales_paused'
    if not category_on:
        return 'category_disabled'
    if supplier_id not in switches.enabled_suppliers:
        return 'supplier_disabled'
    return 'action_not_allowed'


def _merge_status_entitlement(order: CommerceOrder, status_res: Any) -> dict[str, Any]:
    ent = dict(order.entitlement_payload)
    if status_res.lpa_activation_code:
        ent['lpa_activation_code'] = status_res.lpa_activation_code
    if status_res.apple_universal_install_url:
        ent['apple_universal_install_url'] = status_res.apple_universal_install_url
    if status_res.iccid:
        ent['iccid'] = status_res.iccid
    if status_res.credit_type:
        ent['credit_type'] = status_res.credit_type
    return ent


def _resolve_experience_deposit_repo(services: CommerceServices) -> ExperienceDepositRepository | None:
    if services.experience_deposit_repo is not None:
        return services.experience_deposit_repo
    if isinstance(services.order_repo, PostgresOrderRepository):
        return PostgresExperienceDepositRepository(services.order_repo._conn)
    return None


def _is_experience_deposit_order(order: CommerceOrder) -> bool:
    return (
        order.product_type == 'voucher'
        or order.supplier_id == 'creatrip_deposit'
        or bool(order.entitlement_payload.get('experience_type'))
        or bool(order.entitlement_payload.get('deposit_id'))
    )


def _prior_total_refunded_minor(order: CommerceOrder) -> int:
    raw = order.entitlement_payload.get('total_refunded_minor')
    if raw is None:
        raw = order.entitlement_payload.get('refunded_amount_minor', 0)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return 0
    return raw


def _reverse_order_commissions(
    ledger: LedgerService | None,
    *,
    order: CommerceOrder,
    refunded_minor: int,
    now: datetime,
    force_full: bool = False,
) -> None:
    if ledger is None or order.gross_amount_minor <= 0:
        return
    if not force_full and refunded_minor <= 0:
        return
    entries = ledger.list_order_commissions(order.order_id, currency=order.currency)
    reversals_by_orig: dict[str, list[Any]] = {}
    for row in entries:
        if row.status == 'reversed' and row.adjustment_ref:
            reversals_by_orig.setdefault(row.adjustment_ref, []).append(row)

    is_full = force_full or refunded_minor >= order.gross_amount_minor
    for entry in entries:
        if entry.status == 'reversed':
            continue
        if entry.eligible_base_minor <= 0:
            continue
        target_exp = (
            entry.expected_commission_minor
            if is_full
            else (entry.expected_commission_minor * refunded_minor) // order.gross_amount_minor
        )
        target_base = entry.eligible_base_minor if is_full else min(entry.eligible_base_minor, refunded_minor)
        prior = reversals_by_orig.get(entry.entry_id, ())
        prior_exp = sum(-row.expected_commission_minor for row in prior)
        prior_base = sum(-row.eligible_base_minor for row in prior)
        exp_delta = max(0, target_exp - prior_exp)
        base_delta = max(0, target_base - prior_base)
        conf_delta: int | None = None
        if entry.confirmed_commission_minor is not None:
            target_conf = (
                entry.confirmed_commission_minor
                if is_full
                else (entry.confirmed_commission_minor * refunded_minor) // order.gross_amount_minor
            )
            prior_conf = sum(-(row.confirmed_commission_minor or 0) for row in prior)
            conf_delta = max(0, target_conf - prior_conf)
        if exp_delta == 0 and base_delta == 0 and (conf_delta is None or conf_delta == 0):
            continue
        ledger.reverse_commission_entry(
            entry.entry_id,
            expected_reversal_minor=exp_delta,
            confirmed_reversal_minor=conf_delta,
            eligible_base_delta_minor=base_delta,
            now=now,
        )


def register_commerce_routes(app: FastAPI, services: CommerceServices) -> None:
    """Register all ADR-0018 Wave C2a HTTP routes on the provided FastAPI app."""

    @app.get('/v1/commerce/capabilities')
    def commerce_capabilities() -> dict[str, object]:
        switches = CommerceSwitches.from_env(services.env_provider())
        summary = switches.public_summary()
        summary['sandbox_mode'] = services.sandbox_mode
        return summary

    @app.get('/v1/commerce/esim/offers')
    def list_esim_offers(
        request: Request,
        days: int = Query(ge=1, le=365),
        data_gb_min: float = Query(ge=0.0, le=1000.0),
        currency: str = Query(default='USD', min_length=3, max_length=3),
        exit_region: str | None = Query(default=None),
        supplier_id: str = Query(default='esim_access', min_length=1, max_length=64),
        legal_entity: LegalEntity = Query(default='HK'),
    ) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'esim_offers', caller.user_id)
        try:
            clean_currency = validate_currency(currency)
            clean_exit = normalize_exit_region(exit_region)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            supplier_id,
            'esim',
            _CHANNEL_IOS_NATIVE,
            legal_entity,
            'search',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.esim_enabled,
                    supplier_id=supplier_id,
                ),
            )

        adapter = services.esim_adapters.get(supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='esim_supplier_not_configured')

        try:
            offers = adapter.search_offers(
                days=days,
                data_gb_min=data_gb_min,
                currency=clean_currency,
                exit_region=clean_exit,
            )
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='esim_supplier_not_configured') from exc
        except ForbiddenEsimCopyError as exc:
            raise HTTPException(status_code=502, detail='esim_supplier_copy_rejected') from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except EsimSupplierError as exc:
            raise HTTPException(status_code=502, detail='esim_supplier_unavailable') from exc

        now = services.clock()
        items: list[dict[str, object]] = []
        for offer in offers:
            quote_id = generate_safe_opaque_id('qe', 12)
            quote = offer.to_quote(legal_entity=legal_entity, quote_id=quote_id)
            disclosure = build_disclosure_snapshot(quote, now=now)
            services.quote_store.put(
                StoredQuote(
                    quote=quote,
                    offer_id=offer.offer_id,
                    owner_user_id=caller.user_id,
                    compatibility=offer.compatibility.to_dict(),
                    roaming_exit_region=offer.roaming_exit_region,
                    credit_type=offer.credit_type,
                )
            )
            row = offer.to_dict(quote_id=quote_id)
            row['disclosure'] = disclosure
            items.append(row)

        return {
            'supplier_id': supplier_id,
            'legal_entity': legal_entity,
            'currency': clean_currency,
            'exit_region': clean_exit,
            'offers': items,
        }

    @app.post('/v1/commerce/esim/orders')
    def create_esim_order(request: Request, body: CreateEsimOrderRequest) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'esim_orders', caller.user_id)

        normalized_channel = body.payment_channel.strip().lower()
        try:
            assert_not_apple_iap(normalized_channel)
            forbid_iap_physical_mix(payment_channel=normalized_channel, product_types=['esim'])
            clean_currency = validate_currency(body.currency)
            if normalized_channel == 'stripe':
                assert_stripe_entity_policy(
                    body.legal_entity,
                    product_type='esim',
                    bundle_category='connectivity',
                )
        except (CouponComplianceError, PaymentPolicyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if body.device_compatibility_acknowledged is not True:
            raise HTTPException(status_code=400, detail='device_compatibility_acknowledgement_required')

        # Idempotent replay for an already-created client_request_id succeeds even if sales paused later.
        # C03: For PAYMENT_PENDING / QUOTED orders, restore the original Stripe PaymentIntent session
        # WITHOUT creating a second PaymentIntent or double-charging.
        def _resume_existing_payment_session(
            target_order: CommerceOrder,
            *,
            offer_id_hint: str,
            now_stamp: datetime,
        ) -> tuple[CommerceOrder, dict[str, object] | None]:
            if target_order.mode != 'L3' or normalized_channel != 'stripe' or services.stripe_client is None:
                return target_order, None
            existing_pi_id = str(target_order.entitlement_payload.get('payment_intent_id') or '').strip()
            if target_order.fulfillment_status is OrderStatus.PAYMENT_PENDING and existing_pi_id:
                try:
                    pi = services.stripe_client.retrieve_payment_intent(
                        legal_entity=target_order.legal_entity,
                        payment_intent_id=existing_pi_id,
                        expected_amount_minor=target_order.gross_amount_minor,
                        expected_currency=target_order.currency,
                        expected_order_id=target_order.order_id,
                        payment_channel=normalized_channel,
                    )
                except PaymentNotConfiguredError as exc:
                    raise HTTPException(status_code=503, detail='payment_provider_not_configured') from exc
                except PaymentPolicyError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                except (RuntimeError, ValueError) as exc:
                    raise HTTPException(status_code=502, detail='payment_provider_unavailable') from exc
                if pi.status in ('requires_payment_method', 'requires_confirmation', 'requires_action'):
                    return target_order, {
                        'payment_intent_id': pi.payment_intent_id,
                        'client_secret': pi.client_secret,
                        'status': pi.status,
                        'payment_method_types': list(pi.payment_method_types),
                        'merchant_descriptor': pi.merchant_descriptor,
                        'resumed': True,
                    }
                return target_order, {
                    'payment_intent_id': pi.payment_intent_id,
                    'status': pi.status,
                    'resumed': False,
                }
            if target_order.fulfillment_status is OrderStatus.QUOTED and not existing_pi_id:
                # P1-2: QUOTED order with no PaymentIntent yet is a new payment initiation; enforce
                # switches (new sales allowed) AND quote freshness (disclosure_snapshot.expires_at).
                switches = CommerceSwitches.from_env(services.env_provider())
                if not services.capability_registry.is_action_allowed(
                    target_order.supplier_id,
                    'esim',
                    _CHANNEL_IOS_NATIVE,
                    target_order.legal_entity,
                    'book',
                    switches=switches,
                    has_existing_order=False,
                ):
                    raise HTTPException(
                        status_code=503,
                        detail=_new_sale_denial_detail(
                            switches,
                            category_on=switches.esim_enabled,
                            supplier_id=target_order.supplier_id,
                        ),
                    )
                raw_expires_at = target_order.disclosure_snapshot.get('expires_at')
                if not isinstance(raw_expires_at, str) or not raw_expires_at.strip():
                    raise HTTPException(status_code=409, detail='quote_expired')
                try:
                    parsed_exp = datetime.fromisoformat(raw_expires_at.strip().replace('Z', '+00:00'))
                except ValueError as exc:
                    raise HTTPException(status_code=409, detail='quote_expired') from exc
                if parsed_exp.tzinfo is None:
                    parsed_exp = parsed_exp.replace(tzinfo=timezone.utc)
                now_utc = now_stamp.astimezone(timezone.utc) if now_stamp.tzinfo else now_stamp.replace(tzinfo=timezone.utc)
                if now_utc > parsed_exp.astimezone(timezone.utc):
                    raise HTTPException(status_code=409, detail='quote_expired')

                try:
                    pi = services.stripe_client.create_payment_intent(
                        legal_entity=target_order.legal_entity,
                        amount_minor=target_order.gross_amount_minor,
                        currency=target_order.currency,
                        order_id=target_order.order_id,
                        client_request_id=target_order.client_request_id,
                        product_type='esim',
                        supplier_id=target_order.supplier_id,
                        offer_id=offer_id_hint,
                        bundle_category='connectivity',
                        payment_channel=normalized_channel,
                    )
                except PaymentNotConfiguredError as exc:
                    raise HTTPException(status_code=503, detail='payment_provider_not_configured') from exc
                except PaymentPolicyError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                except RuntimeError as exc:
                    raise HTTPException(status_code=502, detail='payment_provider_unavailable') from exc

                updated_ent = dict(target_order.entitlement_payload)
                updated_ent['payment_intent_id'] = pi.payment_intent_id
                if pi.status in ('requires_payment_method', 'requires_confirmation', 'requires_action'):
                    target_order = services.order_repo.transition_order(
                        target_order.order_id,
                        OrderStatus.PAYMENT_PENDING,
                        entitlement_payload=updated_ent,
                        now=now_stamp,
                    )
                    return target_order, {
                        'payment_intent_id': pi.payment_intent_id,
                        'client_secret': pi.client_secret,
                        'status': pi.status,
                        'payment_method_types': list(pi.payment_method_types),
                        'merchant_descriptor': pi.merchant_descriptor,
                        'resumed': True,
                    }
                # Non-payable PI returned (e.g. stale canceled / already processing / succeeded):
                # NEVER return client_secret or resumed=True; close stale canceled PI cleanly.
                target_order = services.order_repo.update_entitlement_payload(
                    target_order.order_id,
                    updated_ent,
                    now=now_stamp,
                )
                if pi.status == 'canceled':
                    target_order = services.order_repo.transition_order(
                        target_order.order_id,
                        OrderStatus.FAILED,
                        now=now_stamp,
                    )
                return target_order, {
                    'payment_intent_id': pi.payment_intent_id,
                    'status': pi.status,
                    'resumed': False,
                }
            return target_order, None

        existing = services.order_repo.get_by_client_request_id(body.client_request_id)
        if existing is not None:
            if not caller.is_admin and existing.user_id != caller.user_id:
                raise HTTPException(status_code=409, detail='client_request_id_conflict')
            if (
                existing.supplier_id != body.supplier_id
                or existing.legal_entity != body.legal_entity
                or existing.currency != clean_currency
                or existing.entitlement_payload.get('offer_id') != body.offer_id
            ):
                raise HTTPException(status_code=409, detail='client_request_id_conflict')
            existing, resumed_pi = _resume_existing_payment_session(
                existing,
                offer_id_hint=body.offer_id,
                now_stamp=services.clock(),
            )
            payload = _serialize_order(existing)
            payload['idempotent_replay'] = True
            payload['payment_intent'] = resumed_pi
            return JSONResponse(status_code=200, content=payload)

        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            body.supplier_id,
            'esim',
            _CHANNEL_IOS_NATIVE,
            body.legal_entity,
            'book',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.esim_enabled,
                    supplier_id=body.supplier_id,
                ),
            )

        adapter = services.esim_adapters.get(body.supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='esim_supplier_not_configured')

        now = services.clock()
        if body.quote_id is not None:
            stored = services.quote_store.get(body.quote_id)
            if stored is None or (not caller.is_admin and stored.owner_user_id != caller.user_id):
                raise HTTPException(status_code=409, detail='quote_not_found')
            if (
                stored.offer_id != body.offer_id
                or stored.quote.supplier_id != body.supplier_id
                or stored.quote.legal_entity != body.legal_entity
                or stored.quote.currency != clean_currency
            ):
                raise HTTPException(status_code=400, detail='quote_mismatch')
            quote = stored.quote
            compatibility = stored.compatibility
            roaming_exit_region = stored.roaming_exit_region
            credit_type = stored.credit_type
        else:
            try:
                offer = adapter.quote_offer(body.offer_id, currency=clean_currency)
            except SupplierNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail='esim_supplier_not_configured') from exc
            except SupplierOfferNotFoundError as exc:
                raise HTTPException(status_code=404, detail='offer_not_found') from exc
            except EsimSupplierError as exc:
                raise HTTPException(status_code=502, detail='esim_supplier_unavailable') from exc
            quote = offer.to_quote(legal_entity=body.legal_entity, quote_id=generate_safe_opaque_id('qe', 12))
            compatibility = offer.compatibility.to_dict()
            roaming_exit_region = offer.roaming_exit_region
            credit_type = offer.credit_type

        try:
            validate_quote_freshness(quote, now=now)
            disclosure = build_disclosure_snapshot(quote, now=now)
        except QuoteExpiredError as exc:
            raise HTTPException(status_code=409, detail='quote_expired') from exc

        initial_entitlement: dict[str, object] = {
            'offer_id': body.offer_id,
            'quote_id': quote.quote_id,
            'device_compatibility_acknowledged': True,
            'device_compatibility': compatibility,
            'roaming_exit_region': roaming_exit_region,
            'credit_type': credit_type,
        }
        try:
            assert_no_sensitive_data(initial_entitlement, context='api.create_esim_order')
            order, created = services.order_repo.create_order(
                CreateOrderCommand(
                    client_request_id=body.client_request_id,
                    user_id=caller.user_id,
                    subject=caller.subject,
                    legal_entity=body.legal_entity,
                    mode=quote.mode,
                    mor_entity=quote.mor_entity,
                    supplier_id=body.supplier_id,
                    product_type='esim',
                    gross_amount_minor=quote.amount_minor,
                    currency=clean_currency,
                    disclosure_snapshot=disclosure,
                    entitlement_payload=initial_entitlement,
                    trip_id=body.trip_id,
                ),
                now=now,
            )
        except IdempotencyConflictError as exc:
            raise HTTPException(status_code=409, detail='client_request_id_conflict') from exc
        except (SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        payment_intent_info: dict[str, object] | None = None
        if created and order.mode == 'L3' and normalized_channel == 'stripe' and services.stripe_client is not None:
            try:
                pi = services.stripe_client.create_payment_intent(
                    legal_entity=order.legal_entity,
                    amount_minor=order.gross_amount_minor,
                    currency=order.currency,
                    order_id=order.order_id,
                    client_request_id=order.client_request_id,
                    product_type='esim',
                    supplier_id=order.supplier_id,
                    offer_id=body.offer_id,
                    bundle_category='connectivity',
                    payment_channel=normalized_channel,
                )
            except PaymentNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail='payment_provider_not_configured') from exc
            except PaymentPolicyError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except RuntimeError as exc:
                raise HTTPException(status_code=502, detail='payment_provider_unavailable') from exc

            updated_entitlement = dict(order.entitlement_payload)
            updated_entitlement['payment_intent_id'] = pi.payment_intent_id
            order = services.order_repo.transition_order(
                order.order_id,
                OrderStatus.PAYMENT_PENDING,
                entitlement_payload=updated_entitlement,
                now=now,
            )
            payment_intent_info = {
                'payment_intent_id': pi.payment_intent_id,
                'client_secret': pi.client_secret,
                'status': pi.status,
                'payment_method_types': list(pi.payment_method_types),
                'merchant_descriptor': pi.merchant_descriptor,
            }
        elif not created:
            order, payment_intent_info = _resume_existing_payment_session(
                order,
                offer_id_hint=body.offer_id,
                now_stamp=now,
            )

        response_body = _serialize_order(order)
        response_body['idempotent_replay'] = not created
        response_body['payment_intent'] = payment_intent_info
        return JSONResponse(status_code=201 if created else 200, content=response_body)

    def _enqueue_manual_followup(
        target_order: CommerceOrder,
        *,
        reason: str,
        now_stamp: datetime,
    ) -> tuple[CommerceOrder, ManualFollowupItem]:
        item = services.manual_followup_queue.enqueue(
            order_id=target_order.order_id,
            platform_reference=target_order.client_request_id,
            supplier_id=target_order.supplier_id,
            legal_entity=target_order.legal_entity,
            reason=reason,
            now=now_stamp,
        )
        ent = dict(target_order.entitlement_payload)
        ent['manual_followup_required'] = True
        ent['manual_followup_reason'] = reason
        ent['manual_followup_ticket_id'] = item.ticket_id
        ent['manual_followup_platform_ref'] = target_order.client_request_id
        ent['manual_followup_queued_at'] = now_stamp.astimezone(timezone.utc).isoformat()
        updated_order = services.order_repo.update_entitlement_payload(target_order.order_id, ent, now=now_stamp)
        return updated_order, item

    def _reconcile_unknown_order_via_adapter(
        target_order: CommerceOrder,
        *,
        now_stamp: datetime,
        raise_on_supplier_error: bool = False,
    ) -> tuple[CommerceOrder, EsimOrderStatusResult | None]:
        adapter = services.esim_adapters.get(target_order.supplier_id)
        if adapter is None:
            if not target_order.supplier_order_id:
                target_order, _ = _enqueue_manual_followup(
                    target_order,
                    reason='unknown_missing_supplier_order_id_no_adapter',
                    now_stamp=now_stamp,
                )
            return target_order, None
        status_res: EsimOrderStatusResult | None = None
        try:
            if target_order.supplier_order_id:
                status_res = adapter.get_order_status(target_order.supplier_order_id)
            else:
                # C03: Missing supplier_order_id -> reverse-lookup by platform business reference.
                status_res = adapter.lookup_order_by_client_reference(
                    order_id=target_order.order_id,
                    idempotency_key=target_order.client_request_id,
                )
        except EsimSupplierError as exc:
            if not target_order.supplier_order_id:
                target_order, _ = _enqueue_manual_followup(
                    target_order,
                    reason='unknown_client_ref_lookup_failed',
                    now_stamp=now_stamp,
                )
            if raise_on_supplier_error:
                raise HTTPException(status_code=502, detail='supplier_reconcile_failed') from exc
            return target_order, None

        if status_res is None:
            # Supplier API does not support reverse-lookup by platform reference -> manual ops queue.
            target_order, _ = _enqueue_manual_followup(
                target_order,
                reason='unknown_missing_supplier_order_id_manual_lookup_required',
                now_stamp=now_stamp,
            )
            return target_order, None

        if status_res.verdict == 'still_unknown':
            resolved_sid = status_res.supplier_order_id.strip() if status_res.supplier_order_id else ''
            if not target_order.supplier_order_id and resolved_sid:
                # P2-5: Persist discovered supplier_order_id immediately so subsequent reconciles query directly.
                target_order = services.order_repo.reconcile_unknown_order(
                    target_order.order_id,
                    'still_unknown',
                    supplier_order_id=resolved_sid,
                    now=now_stamp,
                )
            elif not target_order.supplier_order_id and not resolved_sid:
                target_order, _ = _enqueue_manual_followup(
                    target_order,
                    reason='unknown_client_ref_still_unknown',
                    now_stamp=now_stamp,
                )
            return target_order, status_res

        ent = _merge_status_entitlement(target_order, status_res)
        if ent.get('manual_followup_required'):
            ent['manual_followup_required'] = False
            ent['manual_followup_resolved_at'] = now_stamp.astimezone(timezone.utc).isoformat()
        resolved_sid = status_res.supplier_order_id.strip() if status_res.supplier_order_id else None
        reconciled = services.order_repo.reconcile_unknown_order(
            target_order.order_id,
            status_res.verdict,
            supplier_order_id=resolved_sid or target_order.supplier_order_id,
            entitlement_payload=ent,
            now=now_stamp,
        )
        return reconciled, status_res

    @app.get('/v1/commerce/orders/{order_id}')
    def get_order(
        request: Request,
        order_id: str,
        reconcile: bool = Query(default=False),
    ) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'orders_read', caller.user_id)
        order = _check_order_owner(services.order_repo.get_order(order_id), caller)

        # Post-purchase lookup & LPA retrieval ALWAYS remain allowed even when switches are off/paused.
        switches = CommerceSwitches.from_env(services.env_provider())
        channel = _CHANNEL_IOS_NATIVE if order.mode in ('L2', 'L3', 'L4') else 'in_app_safari'
        if not services.capability_registry.is_action_allowed(
            order.supplier_id,
            order.product_type,
            channel,
            order.legal_entity,
            'order_status',
            switches=switches,
            has_existing_order=True,
        ):
            raise HTTPException(status_code=403, detail='order_status_not_supported')

        if reconcile and order.fulfillment_status is OrderStatus.UNKNOWN:
            order, _ = _reconcile_unknown_order_via_adapter(
                order,
                now_stamp=services.clock(),
                raise_on_supplier_error=False,
            )
        return _serialize_order(order)

    @app.post('/v1/commerce/orders/{order_id}/refund')
    def refund_order(
        request: Request,
        order_id: str,
        body: RefundOrderRequest | None = None,
    ) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'orders_refund', caller.user_id)
        order = _check_order_owner(services.order_repo.get_order(order_id), caller)

        # Post-purchase refunds ALWAYS remain allowed even when switches are off/paused.
        switches = CommerceSwitches.from_env(services.env_provider())
        channel = _CHANNEL_IOS_NATIVE if order.mode in ('L2', 'L3', 'L4') else 'in_app_safari'
        if not services.capability_registry.is_action_allowed(
            order.supplier_id,
            order.product_type,
            channel,
            order.legal_entity,
            'refund',
            switches=switches,
            has_existing_order=True,
        ):
            raise HTTPException(status_code=403, detail='refund_not_supported')

        # Validate caller-supplied refund reason PII up front before any state or supplier mutation.
        clean_reason: str | None = None
        if body and body.reason:
            try:
                assert_no_sensitive_data(body.reason, context='refund.reason')
            except SensitiveDataError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            clean_reason = body.reason

        if order.fulfillment_status is OrderStatus.REFUNDED:
            return JSONResponse(status_code=200, content=_serialize_order(order))

        if order.fulfillment_status is OrderStatus.REFUNDING:
            # Refund is already in progress or timed out ambiguously; forbid blind retry/bypass.
            raise HTTPException(status_code=409, detail='refund_in_progress_reconcile_required')

        if order.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED):
            raise HTTPException(status_code=409, detail='order_not_paid')

        if order.entitlement_payload.get('dispute_frozen'):
            raise HTTPException(status_code=409, detail='order_dispute_frozen')
        if order.entitlement_payload.get('refund_dispute_frozen'):
            raise HTTPException(status_code=409, detail='voucher_already_redeemed_dispute_frozen')

        now = services.clock()

        deposit_repo = _resolve_experience_deposit_repo(services)
        if deposit_repo is None and _is_experience_deposit_order(order):
            if order.entitlement_payload.get('voucher_status') in ('redeemed', 'refund_dispute_frozen'):
                raise HTTPException(status_code=409, detail='voucher_already_redeemed_dispute_frozen')
            raise HTTPException(status_code=503, detail='experience_deposit_verification_unavailable')

        prior_refunded_minor = _prior_total_refunded_minor(order)
        remaining_refundable_minor = max(0, order.gross_amount_minor - prior_refunded_minor)
        requested_amount_minor = body.amount_minor if body is not None else None
        if requested_amount_minor is not None and requested_amount_minor <= 0:
            raise HTTPException(status_code=400, detail='invalid_refund_amount')
        if requested_amount_minor is not None and requested_amount_minor > remaining_refundable_minor:
            raise HTTPException(status_code=409, detail='refund_amount_exceeds_remaining')

        # C04: Every customer refund of a paid order (>0 remaining) MUST have a verifiable original
        # payment-channel refund path — never fabricate REFUNDED/PARTIALLY_REFUNDED without a real rail receipt.
        # For non-Stripe rails where refund gateway is unconfigured, still run the redeemed-deposit guard
        # first so an already-redeemed voucher surfaces 409 dispute-frozen before returning 503.
        payment_intent_id = str(order.entitlement_payload.get('payment_intent_id') or '').strip()
        if remaining_refundable_minor > 0:
            if order.legal_entity in _STRIPE_ENTITIES:
                if not payment_intent_id:
                    raise HTTPException(
                        status_code=409,
                        detail='missing_payment_rail_reference_reconcile_required',
                    )
                if services.stripe_client is None:
                    raise HTTPException(status_code=503, detail='payment_provider_not_configured')
            else:
                if deposit_repo is not None:
                    dep_record, dep_blocked = deposit_repo.guard_refund_and_freeze_if_redeemed(
                        order_repo=services.order_repo,
                        order_id=order.order_id,
                        reason=clean_reason or 'refund_requested_after_voucher_redemption',
                        now=now,
                    )
                    if dep_blocked:
                        frozen_ent = dict(order.entitlement_payload)
                        frozen_ent['refund_dispute_frozen'] = True
                        frozen_ent['voucher_status'] = 'refund_dispute_frozen'
                        frozen_ent['commission_frozen'] = True
                        if dep_record is not None:
                            frozen_ent['deposit_id'] = dep_record.deposit_id
                        services.order_repo.update_entitlement_payload(order.order_id, frozen_ent, now=now)
                        raise HTTPException(status_code=409, detail='voucher_already_redeemed_dispute_frozen')
                raise HTTPException(status_code=503, detail='payment_rail_refund_not_configured')

        adapter = services.esim_adapters.get(order.supplier_id)
        if order.fulfillment_status is OrderStatus.UNKNOWN:
            order, status_res = _reconcile_unknown_order_via_adapter(
                order,
                now_stamp=now,
                raise_on_supplier_error=True,
            )
            if order.fulfillment_status is OrderStatus.UNKNOWN or status_res is None or status_res.verdict == 'still_unknown':
                raise HTTPException(status_code=409, detail='unknown_order_reconcile_required')

        pre_refund_status = order.fulfillment_status
        requires_supplier_check = bool(
            order.supplier_order_id
            and not order.entitlement_payload.get('supplier_refund_confirmed')
            and order.product_type == 'esim'
        )
        if requires_supplier_check and adapter is None:
            raise HTTPException(status_code=503, detail='esim_supplier_not_configured')

        # P0-1: Single atomic lock acquisition (cj_commerce_orders -> cj_commerce_experience_deposits):
        # verify voucher is NOT redeemed/frozen AND transition cj_commerce_orders -> REFUNDING
        # BEFORE releasing either lock, closing the TOCTOU redeem-vs-refund double-spend window.
        try:
            if deposit_repo is not None:
                order, _, dep_blocked = deposit_repo.guard_and_begin_refund(
                    order_repo=services.order_repo,
                    order_id=order.order_id,
                    reason=clean_reason or 'refund_requested_after_voucher_redemption',
                    now=now,
                )
                if dep_blocked:
                    raise HTTPException(status_code=409, detail='voucher_already_redeemed_dispute_frozen')
                if order.fulfillment_status is OrderStatus.REFUNDED:
                    return JSONResponse(status_code=200, content=_serialize_order(order))
            else:
                order = services.order_repo.transition_order(order.order_id, OrderStatus.REFUNDING, now=now)
        except InvalidStateTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        customer_refund_delta_minor = (
            requested_amount_minor if requested_amount_minor is not None else remaining_refundable_minor
        )
        new_total_refunded_minor = prior_refunded_minor + customer_refund_delta_minor
        credit_type = order.entitlement_payload.get('credit_type')
        supplier_refund_status: str | None = None
        supplier_refunded_minor: int | None = None
        supplier_non_withdrawable_credit_minor: int | None = None
        supplier_refund_confirmed = False
        if requires_supplier_check and order.supplier_order_id and adapter is not None:
            try:
                refund_res = adapter.cancel_or_refund(order.supplier_order_id)
            except EsimSupplierError as exc:
                # Stay in REFUNDING on timeout/5xx/supplier errors to prevent blind retries and bypasses.
                raise HTTPException(status_code=502, detail='supplier_refund_failed') from exc
            if refund_res.credit_type:
                credit_type = refund_res.credit_type
            supplier_refund_status = refund_res.status
            if refund_res.status == 'rejected':
                rejected_ent = dict(order.entitlement_payload)
                if credit_type:
                    rejected_ent['refund_credit_type'] = credit_type
                rejected_ent['refund_rejected_reason'] = refund_res.reason
                if clean_reason is not None:
                    rejected_ent['refund_reason'] = clean_reason
                order = services.order_repo.transition_order(
                    order.order_id,
                    pre_refund_status,
                    entitlement_payload=rejected_ent,
                    now=now,
                )
                payload = _serialize_order(order)
                payload['refund_reason'] = refund_res.reason
                return JSONResponse(status_code=409, content=payload)
            if refund_res.status == 'pending':
                return JSONResponse(status_code=202, content=_serialize_order(order))

            # Strictly validate supplier refund currency matches order currency (fail-closed).
            try:
                supplier_currency = validate_currency(refund_res.currency)
            except ValueError as exc:
                raise HTTPException(status_code=502, detail='supplier_refund_currency_mismatch') from exc
            if supplier_currency != order.currency:
                raise HTTPException(status_code=502, detail='supplier_refund_currency_mismatch')

            if refund_res.status == 'cancelled':
                if (
                    type(refund_res.refunded_amount_minor) is not int
                    or refund_res.refunded_amount_minor < 0
                    or refund_res.refunded_amount_minor > order.gross_amount_minor
                ):
                    raise HTTPException(status_code=502, detail='invalid_supplier_refund_amount')
                supplier_refunded_minor = refund_res.refunded_amount_minor
                # C04 hidden branch 1: supplier `cancelled` with amount=0 on a CONFIRMED order with no
                # explicit approved customer refund amount MUST NOT mark the order REFUNDED; hold in
                # REFUNDING (202) until explicit customer refund amount + real payment-rail receipt.
                if (
                    refund_res.refunded_amount_minor == 0
                    and order.gross_amount_minor > 0
                    and requested_amount_minor is None
                    and pre_refund_status is not OrderStatus.FAILED
                ):
                    pending_ent = dict(order.entitlement_payload)
                    if credit_type:
                        pending_ent['refund_credit_type'] = credit_type
                    if clean_reason is not None:
                        pending_ent['refund_reason'] = clean_reason
                    pending_ent['supplier_refund_status'] = 'cancelled'
                    pending_ent['supplier_refunded_amount_minor'] = 0
                    pending_ent['payment_rail_refund_required'] = True
                    order = services.order_repo.update_entitlement_payload(order.order_id, pending_ent, now=now)
                    payload = _serialize_order(order)
                    payload['supplier_refund_status'] = 'cancelled_zero_reconcile_required'
                    payload['payment_rail_refund_required'] = True
                    payload['refund_reason'] = (
                        refund_res.reason or 'supplier_cancelled_zero_requires_payment_rail_receipt'
                    )
                    return JSONResponse(status_code=202, content=payload)
                customer_refund_delta_minor = (
                    requested_amount_minor if requested_amount_minor is not None else remaining_refundable_minor
                )
                new_total_refunded_minor = prior_refunded_minor + customer_refund_delta_minor
                supplier_refund_confirmed = True
            elif refund_res.status == 'refunded':
                if (
                    type(refund_res.refunded_amount_minor) is not int
                    or refund_res.refunded_amount_minor < 0
                    or refund_res.refunded_amount_minor > order.gross_amount_minor
                ):
                    raise HTTPException(status_code=502, detail='invalid_supplier_refund_amount')
                if refund_res.refunded_amount_minor == 0 and order.gross_amount_minor > 0:
                    payload = _serialize_order(order)
                    payload['supplier_refund_status'] = 'pending_amount'
                    payload['refund_reason'] = refund_res.reason or 'supplier_refund_amount_pending'
                    return JSONResponse(status_code=202, content=payload)
                supplier_refunded_minor = refund_res.refunded_amount_minor
                if credit_type == 'non_withdrawable_credit':
                    supplier_non_withdrawable_credit_minor = refund_res.refunded_amount_minor
                    # C04 hidden branch 2: supplier non_withdrawable_credit returned to G2C's wholesale
                    # supplier balance is NOT a traveler partial cash refund — never mark the traveler
                    # order PARTIALLY_REFUNDED from a partial non-withdrawable supplier credit without
                    # an explicit customer refund amount + verified original payment-channel receipt!
                    if requested_amount_minor is None and 0 < refund_res.refunded_amount_minor < remaining_refundable_minor:
                        pending_ent = dict(order.entitlement_payload)
                        pending_ent['refund_credit_type'] = credit_type
                        pending_ent['supplier_refund_status'] = 'non_withdrawable_credit_only'
                        pending_ent['supplier_refunded_amount_minor'] = refund_res.refunded_amount_minor
                        pending_ent['supplier_non_withdrawable_credit_minor'] = refund_res.refunded_amount_minor
                        pending_ent['payment_rail_refund_required'] = True
                        if clean_reason is not None:
                            pending_ent['refund_reason'] = clean_reason
                        order = services.order_repo.update_entitlement_payload(order.order_id, pending_ent, now=now)
                        payload = _serialize_order(order)
                        payload['supplier_refund_status'] = 'non_withdrawable_credit_only'
                        payload['payment_rail_refund_required'] = True
                        payload['refund_reason'] = 'supplier_non_withdrawable_credit_not_customer_refund'
                        return JSONResponse(status_code=202, content=payload)
                if requested_amount_minor is not None:
                    customer_refund_delta_minor = requested_amount_minor
                    new_total_refunded_minor = prior_refunded_minor + customer_refund_delta_minor
                elif refund_res.refunded_amount_minor == order.gross_amount_minor:
                    customer_refund_delta_minor = remaining_refundable_minor
                    new_total_refunded_minor = order.gross_amount_minor
                elif prior_refunded_minor + refund_res.refunded_amount_minor <= order.gross_amount_minor:
                    customer_refund_delta_minor = refund_res.refunded_amount_minor
                    new_total_refunded_minor = prior_refunded_minor + customer_refund_delta_minor
                else:
                    # Over-refund attempt: stay in REFUNDING and fail closed without calling Stripe.
                    raise HTTPException(status_code=502, detail='refund_amount_exceeds_order_gross')
                supplier_refund_confirmed = True
            else:
                raise HTTPException(status_code=502, detail='invalid_supplier_refund_status')

        if customer_refund_delta_minor <= 0 or new_total_refunded_minor > order.gross_amount_minor:
            raise HTTPException(status_code=502, detail='refund_amount_exceeds_order_gross')

        # Issue real Stripe /v1/refunds call with Idempotency-Key and strictly require a verified
        # original-payment-channel refund receipt before transitioning to REFUNDED / PARTIALLY_REFUNDED.
        payment_rail_refund_receipt_id: str | None = None
        refund_seq = int(order.entitlement_payload.get('refund_count', 0) or 0) + 1
        stripe_refund = None
        if order.legal_entity in _STRIPE_ENTITIES and payment_intent_id and services.stripe_client is not None:
            refund_idem_key = f'refund:{order.order_id}:{refund_seq}'
            try:
                stripe_refund = services.stripe_client.create_refund(
                    legal_entity=order.legal_entity,
                    payment_intent_id=payment_intent_id,
                    amount_minor=customer_refund_delta_minor,
                    currency=order.currency,
                    order_id=order.order_id,
                    idempotency_key=refund_idem_key,
                    reason='requested_by_customer',
                )
            except PaymentNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail='payment_provider_not_configured') from exc
            except PaymentPolicyError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except StripeRefundError as exc:
                # Stay in REFUNDING (fail-closed) on Stripe error/timeout so refund cannot be blindly bypassed.
                raise HTTPException(status_code=502, detail='stripe_refund_failed') from exc

        # P1-1: Re-read the LIVE order under repository lock after Stripe HTTP returns and perform
        # field-level delta merge so concurrent charge.dispute.created / charge.refunded webhook writes
        # (dispute_frozen, dispute_id, commission_frozen, stripe_charge_id, last_refund_event_id) are
        # NEVER overwritten and an already-finalized order returns HTTP 200 cleanly (zero 500s).
        repo_lock = getattr(services.order_repo, '_lock', None) or nullcontext()
        with repo_lock:
            latest = services.order_repo.get_order(order.order_id) or order
            merged = dict(latest.entitlement_payload)
            if credit_type:
                merged['refund_credit_type'] = credit_type
            if clean_reason is not None:
                merged['refund_reason'] = clean_reason
            if supplier_refund_status is not None:
                merged['supplier_refund_status'] = supplier_refund_status
            if supplier_refunded_minor is not None:
                merged['supplier_refunded_amount_minor'] = supplier_refunded_minor
            if supplier_non_withdrawable_credit_minor is not None:
                merged['supplier_non_withdrawable_credit_minor'] = supplier_non_withdrawable_credit_minor

            if stripe_refund is not None:
                merged['refund_count'] = max(int(merged.get('refund_count', 0) or 0), refund_seq)
                merged['last_stripe_refund_id'] = stripe_refund.refund_id
                if stripe_refund.status == 'pending':
                    already_finalized = latest.fulfillment_status is OrderStatus.REFUNDED or (
                        latest.fulfillment_status is OrderStatus.PARTIALLY_REFUNDED
                        and _prior_total_refunded_minor(latest) >= new_total_refunded_minor
                    )
                    if already_finalized:
                        prior_ids = list(merged.get('stripe_refund_ids') or [])
                        if stripe_refund.refund_id not in prior_ids:
                            prior_ids.append(stripe_refund.refund_id)
                        merged['stripe_refund_ids'] = prior_ids
                        merged['payment_rail_refund_receipt_id'] = stripe_refund.refund_id
                        merged['payment_rail_refund_verified'] = True
                        if supplier_refund_confirmed:
                            merged['supplier_refund_confirmed'] = True
                        order = services.order_repo.update_entitlement_payload(order.order_id, merged, now=now)
                        return JSONResponse(status_code=200, content=_serialize_order(order))
                    merged['stripe_refund_status'] = stripe_refund.status
                    merged['stripe_pending_refund_id'] = stripe_refund.refund_id
                    merged['stripe_pending_refund_amount_minor'] = customer_refund_delta_minor
                    order = services.order_repo.update_entitlement_payload(order.order_id, merged, now=now)
                    payload = _serialize_order(order)
                    payload['stripe_refund_status'] = 'pending'
                    return JSONResponse(status_code=202, content=payload)
                if stripe_refund.status != 'succeeded':
                    merged['stripe_refund_status'] = stripe_refund.status
                    services.order_repo.update_entitlement_payload(order.order_id, merged, now=now)
                    raise HTTPException(status_code=502, detail=f'stripe_refund_{stripe_refund.status}')
                if stripe_refund.amount_minor != customer_refund_delta_minor or stripe_refund.currency != latest.currency:
                    merged['stripe_refund_status'] = stripe_refund.status
                    services.order_repo.update_entitlement_payload(order.order_id, merged, now=now)
                    raise HTTPException(status_code=502, detail='stripe_refund_receipt_mismatch')
                merged['stripe_refund_status'] = 'succeeded'
                prior_ids = list(merged.get('stripe_refund_ids') or [])
                if stripe_refund.refund_id not in prior_ids:
                    prior_ids.append(stripe_refund.refund_id)
                merged['stripe_refund_ids'] = prior_ids
                payment_rail_refund_receipt_id = stripe_refund.refund_id

            if not payment_rail_refund_receipt_id:
                raise HTTPException(status_code=503, detail='payment_rail_refund_receipt_required')

            effective_total_refunded = min(
                latest.gross_amount_minor,
                max(_prior_total_refunded_minor(latest), new_total_refunded_minor),
            )
            if effective_total_refunded == latest.gross_amount_minor:
                target = OrderStatus.REFUNDED
            elif 0 < effective_total_refunded < latest.gross_amount_minor:
                target = OrderStatus.PARTIALLY_REFUNDED
            else:
                raise HTTPException(status_code=502, detail='invalid_customer_refund_amount')

            # P1-4: Once upstream supplier cancel_or_refund succeeded and customer rail refund succeeded,
            # persist supplier_refund_confirmed=True on BOTH PARTIALLY_REFUNDED and REFUNDED so a later
            # remainder refund never re-calls a non-reentrant upstream cancel endpoint.
            if supplier_refund_confirmed:
                merged['supplier_refund_confirmed'] = True
            merged['payment_rail_refund_receipt_id'] = payment_rail_refund_receipt_id
            merged['payment_rail_refund_verified'] = True
            merged.pop('payment_rail_refund_required', None)
            merged.pop('stripe_pending_refund_id', None)
            merged.pop('stripe_pending_refund_amount_minor', None)
            merged['total_refunded_minor'] = effective_total_refunded
            merged['refunded_amount_minor'] = effective_total_refunded
            merged['last_refund_delta_minor'] = customer_refund_delta_minor

            if latest.fulfillment_status is OrderStatus.REFUNDED:
                order = services.order_repo.update_entitlement_payload(order.order_id, merged, now=now)
            elif latest.fulfillment_status is OrderStatus.PARTIALLY_REFUNDED:
                if target is OrderStatus.PARTIALLY_REFUNDED:
                    order = services.order_repo.update_entitlement_payload(order.order_id, merged, now=now)
                else:
                    services.order_repo.transition_order(order.order_id, OrderStatus.REFUNDING, now=now)
                    order = services.order_repo.transition_order(
                        order.order_id,
                        OrderStatus.REFUNDED,
                        entitlement_payload=merged,
                        now=now,
                    )
            else:
                order = services.order_repo.transition_order(
                    order.order_id,
                    target,
                    entitlement_payload=merged,
                    now=now,
                )

        if deposit_repo is not None and order.fulfillment_status is OrderStatus.REFUNDED:
            deposit_repo.cancel_if_unredeemed(order_repo=services.order_repo, order_id=order.order_id, now=now)
        services.coupon_engine.reverse_redemptions_for_order(
            order.order_id,
            now=now,
            caller_user_id=order.user_id,
        )
        _reverse_order_commissions(
            services.ledger_service,
            order=order,
            refunded_minor=effective_total_refunded,
            now=now,
            force_full=(order.fulfillment_status is OrderStatus.REFUNDED),
        )
        return JSONResponse(status_code=200, content=_serialize_order(order))

    hotel_offer_lock = threading.Lock()
    hotel_offer_cache: dict[str, tuple[str, HotelRateOffer]] = {}

    def _store_hotel_offer(quote_id: str, owner_id: str, offer: HotelRateOffer) -> None:
        with hotel_offer_lock:
            hotel_offer_cache.pop(quote_id, None)
            if len(hotel_offer_cache) >= 2048:
                oldest = next(iter(hotel_offer_cache))
                hotel_offer_cache.pop(oldest, None)
            hotel_offer_cache[quote_id] = (owner_id, offer)

    def _find_hotel_offer(
        owner_id: str,
        *,
        is_admin: bool,
        offer_id: str,
        supplier_id: str,
        quote_id: str | None = None,
    ) -> tuple[str, HotelRateOffer] | None:
        with hotel_offer_lock:
            if quote_id is not None:
                entry = hotel_offer_cache.get(quote_id)
                if entry is None:
                    return None
                cached_owner, candidate = entry
                if not is_admin and cached_owner != owner_id:
                    return None
                return quote_id, candidate
            for cached_quote_id, (cached_owner, candidate) in reversed(hotel_offer_cache.items()):
                if (
                    (is_admin or cached_owner == owner_id)
                    and candidate.offer_id == offer_id
                    and candidate.supplier_id == supplier_id
                ):
                    return cached_quote_id, candidate
        return None

    @app.post('/v1/commerce/hotels/rates')
    def search_hotel_rates(request: Request, body: HotelRatesSearchRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'hotel_search', caller.user_id)
        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            body.supplier_id,
            'hotel',
            _CHANNEL_IOS_NATIVE,
            body.legal_entity,
            'search',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.hotel_enabled,
                    supplier_id=body.supplier_id,
                ),
            )
        adapter = services.hotel_adapters.get(body.supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='hotel_supplier_not_configured')
        try:
            query = HotelSearchQuery(
                city=body.city,
                checkin=body.checkin,
                checkout=body.checkout,
                adults=body.adults,
                children=body.children,
                currency=body.currency,
                country_code=body.country_code,
                estimated_arrival_local_time=body.estimated_arrival_local_time,
                late_arrival_note=body.late_arrival_note,
            )
            offers = adapter.search_rates(
                query,
                session_id=body.session_id,
                subject_id=caller.user_id,
            )
        except LookToBookRateLimitError as exc:
            raise HTTPException(
                status_code=429,
                detail='look_to_book_rate_limit_exceeded',
                headers={'Retry-After': str(exc.retry_after_seconds)},
            ) from exc
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='hotel_supplier_not_configured') from exc
        except (LookToBookQueryError, LateArrivalNoteRequiredError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (HotelSupplierError, EsimSupplierError) as exc:
            raise HTTPException(status_code=502, detail='hotel_supplier_unavailable') from exc

        now = services.clock()
        items: list[dict[str, object]] = []
        for offer in offers:
            quote_id = generate_safe_opaque_id('qh', 12)
            quote = offer.to_quote(quote_id=quote_id)
            disclosure = build_disclosure_snapshot(quote, now=now)
            _store_hotel_offer(quote_id, caller.user_id, offer)
            row = offer.to_dict(quote_id=quote_id)
            row['disclosure'] = disclosure
            items.append(row)
        return {
            'supplier_id': body.supplier_id,
            'legal_entity': body.legal_entity,
            'currency': query.currency,
            'late_arrival_risk': query.late_arrival_risk,
            'offers': items,
        }

    @app.post('/v1/commerce/hotels/prebook')
    def prebook_hotel(request: Request, body: HotelPrebookRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'hotel_prebook', caller.user_id)
        if not body.client_request_id.strip():
            raise HTTPException(status_code=400, detail='client_request_id is required')
        clean_quote_id: str | None = None
        if body.quote_id is not None:
            clean_quote_id = body.quote_id.strip()
            if not clean_quote_id:
                raise HTTPException(status_code=400, detail='quote_id must not be blank')
        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            body.supplier_id,
            'hotel',
            _CHANNEL_IOS_NATIVE,
            body.legal_entity,
            'hold',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.hotel_enabled,
                    supplier_id=body.supplier_id,
                ),
            )
        adapter = services.hotel_adapters.get(body.supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='hotel_supplier_not_configured')
        found = _find_hotel_offer(
            caller.user_id,
            is_admin=caller.is_admin,
            offer_id=body.offer_id,
            supplier_id=body.supplier_id,
            quote_id=clean_quote_id,
        )
        if found is None:
            raise HTTPException(status_code=404, detail='hotel_offer_not_found')
        matched_quote_id, matched_offer = found
        if (
            matched_offer.offer_id != body.offer_id
            or matched_offer.supplier_id != body.supplier_id
            or matched_offer.legal_entity != body.legal_entity
        ):
            raise HTTPException(status_code=400, detail='quote_mismatch')
        try:
            validate_quote_freshness(
                matched_offer.to_quote(quote_id=matched_quote_id),
                now=services.clock(),
            )
        except QuoteExpiredError as exc:
            raise HTTPException(status_code=409, detail='quote_expired') from exc
        try:
            result = adapter.prebook(
                matched_offer,
                client_request_id=body.client_request_id,
                late_arrival_note=body.late_arrival_note,
            )
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='hotel_supplier_not_configured') from exc
        except SupplierTimeoutUnknownError as exc:
            raise HTTPException(status_code=504, detail='hotel_prebook_unknown_reconcile_required') from exc
        except (LateArrivalNoteRequiredError, HotelPaymentContractError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except HotelBookingRejectedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (HotelSupplierError, EsimSupplierError) as exc:
            raise HTTPException(status_code=502, detail='hotel_supplier_unavailable') from exc
        return result.to_dict()

    @app.post('/v1/commerce/transfers/search')
    def search_transfers(request: Request, body: TransferSearchRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'transfer_search', caller.user_id)
        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            body.supplier_id,
            'transfer',
            _CHANNEL_IOS_NATIVE,
            body.legal_entity,
            'search',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.transport_enabled,
                    supplier_id=body.supplier_id,
                ),
            )
        adapter = services.transfer_adapters.get(body.supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='transfer_supplier_not_configured')
        try:
            flight = FlightArrivalInfo(
                flight_number=body.flight_number,
                departure_date=body.departure_date,
                arrival_date=body.arrival_date,
                arrival_local_time=body.arrival_local_time,
                crosses_midnight=body.crosses_midnight,
            )
            query = TransferSearchQuery(
                airport_code=body.airport_code,
                dropoff_area=body.dropoff_area,
                direction=body.direction,
                flight=flight,
                passengers=body.passengers,
                luggage_pieces=body.luggage_pieces,
                currency=body.currency,
                requires_non_cn_phone_support=body.requires_non_cn_phone_support,
            )
            offers = adapter.search_transfers(query)
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='transfer_supplier_not_configured') from exc
        except (TransferValidationError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (TransferSupplierError, EsimSupplierError) as exc:
            raise HTTPException(status_code=502, detail='transfer_supplier_unavailable') from exc

        now = services.clock()
        items = []
        for offer in offers:
            quote_id = generate_safe_opaque_id('qt', 12)
            row = offer.to_dict(quote_id=quote_id)
            row['disclosure'] = build_disclosure_snapshot(offer.to_quote(quote_id=quote_id), now=now)
            items.append(row)
        return {
            'supplier_id': body.supplier_id,
            'legal_entity': body.legal_entity,
            'currency': query.currency,
            'offers': items,
        }

    @app.post('/v1/commerce/logistics/domestic-luggage/quote')
    def quote_domestic_luggage(request: Request, body: DomesticLuggageQuoteRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'logistics_quote', caller.user_id)
        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            body.supplier_id,
            'luggage_delivery',
            _CHANNEL_IOS_NATIVE,
            'CN_GZ',
            'quote',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.logistics_enabled,
                    supplier_id=body.supplier_id,
                ),
            )
        adapter = services.logistics_adapters.get(body.supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='logistics_supplier_not_configured')
        try:
            req = DomesticLuggageRequest(
                origin_city=body.origin_city,
                destination_city=body.destination_city,
                sender_location_name=body.sender_location_name,
                receiver_location_name=body.receiver_location_name,
                sender_handover_note=body.sender_handover_note,
                receiver_handover_note=body.receiver_handover_note,
                bag_count=body.bag_count,
                total_weight_kg=body.total_weight_kg,
                pickup_at=body.pickup_at,
                promised_delivery_at=body.promised_delivery_at,
                checkout_at=body.checkout_at,
                remark=body.remark,
                currency=body.currency,
            )
            quote = adapter.quote_domestic_luggage(req)
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='logistics_supplier_not_configured') from exc
        except (DeliveryWindowViolationError, LogisticsPiiError, LogisticsValidationError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (LogisticsError, EsimSupplierError) as exc:
            raise HTTPException(status_code=502, detail='logistics_supplier_unavailable') from exc

        payload = quote.to_dict()
        payload['disclosure'] = build_disclosure_snapshot(quote.to_quote(), now=services.clock())
        return payload

    @app.post('/v1/commerce/logistics/international/quote')
    def quote_international_parcel(request: Request, body: InternationalParcelQuoteRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'logistics_quote', caller.user_id)
        switches = CommerceSwitches.from_env(services.env_provider())
        if not services.capability_registry.is_action_allowed(
            body.supplier_id,
            'parcel_export',
            _CHANNEL_IOS_NATIVE,
            'CN_GZ',
            'quote',
            switches=switches,
            has_existing_order=False,
        ):
            raise HTTPException(
                status_code=503,
                detail=_new_sale_denial_detail(
                    switches,
                    category_on=switches.logistics_enabled,
                    supplier_id=body.supplier_id,
                ),
            )
        adapter = services.logistics_adapters.get(body.supplier_id)
        if adapter is None:
            raise HTTPException(status_code=503, detail='logistics_supplier_not_configured')
        try:
            req = InternationalParcelRequest(
                origin_city=body.origin_city,
                destination_country=body.destination_country,
                weight_kg=body.weight_kg,
                declared_category=body.declared_category,
                item_description=body.item_description,
                declared_value_minor=body.declared_value_minor,
                currency=body.currency,
                sender_handover_note=body.sender_handover_note,
                remark=body.remark,
            )
            quote = adapter.quote_international_parcel(req)
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='logistics_supplier_not_configured') from exc
        except (LogisticsPiiError, LogisticsValidationError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (LogisticsError, EsimSupplierError) as exc:
            raise HTTPException(status_code=502, detail='logistics_supplier_unavailable') from exc

        payload = quote.to_dict()
        payload['disclosure'] = build_disclosure_snapshot(quote.to_quote(), now=services.clock())
        return payload

    @app.post('/v1/commerce/affiliate/resolve')
    def resolve_affiliate(request: Request, body: AffiliateResolveRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'affiliate_resolve', caller.user_id)

        if body.product_type not in ALLOWED_PRODUCT_TYPES:
            raise HTTPException(status_code=400, detail=f'unsupported product_type: {body.product_type}')

        env = services.env_provider()
        switches = CommerceSwitches.from_env(env)
        try:
            result = build_affiliate_link(
                partner_id=body.partner_id,
                product_type=body.product_type,
                destination_url=body.destination_url,
                venue_id=body.venue_id,
                venue_name=body.venue_name,
                session_seed=body.session_seed,
                env=env,
                switches=switches,
            )
        except (ValueError, UnsafeDestinationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        click_id: str | None = None
        # officialOnly venues must NEVER pollute affiliate click attribution metrics.
        if not result.official_only and services.click_recorder is not None:
            click_id = generate_safe_opaque_id('ac', 16)
            services.click_recorder.record(
                AffiliateClickRecord(
                    click_id=click_id,
                    sub_id=result.sub_id,
                    partner_id=result.partner_id,
                    product_type=result.product_type,
                    destination_url_hash=result.destination_url_hash,
                    affiliate_active=result.affiliate_active,
                    created_at=services.clock(),
                )
            )

        return {
            'click_id': click_id,
            'partner_id': result.partner_id,
            'product_type': result.product_type,
            'url': result.url,
            'sub_id': result.sub_id,
            'destination_url_hash': result.destination_url_hash,
            'affiliate_active': result.affiliate_active,
            'official_only': result.official_only,
            'disclosure': result.disclosure,
            'official_guidance_en': result.official_guidance_en,
            'official_guidance_zh': result.official_guidance_zh,
        }

    # ------------------------------------------------------------------
    # Build 115 Track A: Single shared VoiceWalletPort instance wired across WebCheckoutService,
    # Trip Pass Apple IAP sync, and `/v1/voice/wallet/*` HTTP routes so default in-memory setups
    # never split balances across separate instances.
    # ------------------------------------------------------------------
    _existing_wc_wallet = (
        getattr(services.web_checkout_service, '_voice_wallet_port', None)
        if services.web_checkout_service is not None
        else None
    )
    shared_voice_wallet: VoiceWalletPort = (
        services.voice_wallet_service
        if services.voice_wallet_service is not None
        else (
            _existing_wc_wallet
            if _existing_wc_wallet is not None
            else InMemoryVoiceWalletService()
        )
    )

    # ------------------------------------------------------------------
    # B110-5: Shared WebCheckoutService instance (wired BEFORE stripe_webhook so Stripe HK/US
    # webhooks for `wc_*` web checkout sessions route seamlessly into web_checkout).
    # ------------------------------------------------------------------
    web_checkout = services.web_checkout_service or WebCheckoutService(
        trip_pass_store=services.trip_pass_store,
        coupon_engine=services.coupon_engine,
        handoff_store=services.handoff_store,
        session_store=services.web_checkout_session_store,
        voice_wallet_port=shared_voice_wallet,
        airwallex_client=services.airwallex_client,
        stripe_client=services.stripe_client,
        order_repo=services.order_repo,
        esim_adapters=services.esim_adapters,
        capability_registry=services.capability_registry,
        manual_followup_queue=services.manual_followup_queue,
    )

    _VOTER_TOKEN_RE = re.compile(r'^[a-f0-9]{32}\Z', re.ASCII)

    def _trusted_client_ip(request: Request) -> str:
        # Reuse public_launch_runtime.extract_client_ip: trusts single-hop Caddy X-Forwarded-For,
        # collapsing multi-hop/spoofed comma chains onto UNATTRIBUTED_IP (0.0.0.0).
        client_host = request.client.host if request.client and request.client.host else None
        return extract_client_ip(request.headers, client_host=client_host)

    def _require_persistent_store_if_multi_worker(store_obj: Any, env: Mapping[str, str]) -> None:
        if is_multi_worker_runtime(env) and not getattr(store_obj, 'is_persistent', False):
            raise HTTPException(
                status_code=503,
                detail='persistent_store_required_for_multi_worker',
            )

    @app.post('/v1/commerce/webhooks/stripe/{legal_entity}')
    async def stripe_webhook(legal_entity: str, request: Request) -> JSONResponse:
        if legal_entity not in _STRIPE_ENTITIES:
            raise HTTPException(status_code=400, detail='unsupported_stripe_entity')
        raw_body = await request.body()
        sig_header = request.headers.get('Stripe-Signature')
        now_ts = (
            services.webhook_clock_ts()
            if services.webhook_clock_ts is not None
            else int(services.clock().timestamp())
        )
        try:
            event = verify_stripe_webhook_signature(
                raw_body,
                sig_header,
                legal_entity=legal_entity,  # type: ignore[arg-type]
                env=services.env_provider(),
                now_ts=now_ts,
            )
        except PaymentNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='webhook_secret_not_configured') from exc
        except (WebhookSignatureError, PaymentPolicyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        dedup_key = f'stripe:{legal_entity}:{event.event_id}'
        if services.webhook_events.is_processed(dedup_key):
            return JSONResponse(status_code=200, content={'status': 'duplicate_ignored', 'event_id': event.event_id})

        order: CommerceOrder | None = None
        if event.order_id:
            order = services.order_repo.get_order(event.order_id)
        elif event.payment_intent_id:
            order = services.order_repo.get_by_payment_intent_id(event.payment_intent_id)
        else:
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': 'ignored_no_order_id', 'event_id': event.event_id})

        if order is None:
            env = services.env_provider()
            is_wc_ref = bool(event.order_id and event.order_id.startswith('wc_'))
            wc_session = web_checkout.lookup_session(
                session_id=event.order_id,
                payment_intent_id=event.payment_intent_id,
            )
            if is_wc_ref or wc_session is not None:
                _require_persistent_store_if_multi_worker(web_checkout, env)
            if wc_session is None:
                raise HTTPException(status_code=404, detail='order_not_found')
            if wc_session.legal_entity != legal_entity:
                raise HTTPException(status_code=400, detail='webhook_entity_mismatch')
            if event.payment_intent_id != wc_session.payment_intent_id:
                raise HTTPException(status_code=400, detail='webhook_payment_intent_mismatch')
            if event.currency is None or event.currency != wc_session.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')
            now = services.clock()
            if event.event_type == 'payment_intent.succeeded':
                if event.amount_minor is None or event.amount_minor != wc_session.net_amount_minor:
                    raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
                try:
                    confirmed = web_checkout.confirm_payment(
                        session_id=wc_session.session_id,
                        payment_intent_id=event.payment_intent_id,
                        expected_amount_minor=event.amount_minor,
                        expected_currency=event.currency,
                        expected_legal_entity=legal_entity,  # type: ignore[arg-type]
                        now=now,
                    )
                except WebCheckoutValidationError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(
                    status_code=200,
                    content={
                        'status': confirmed.status,
                        'session_id': confirmed.session_id,
                        'entitlement_id': confirmed.entitlement_id,
                        'esim_order_id': confirmed.esim_order_id,
                        'esim_fulfillment_status': confirmed.esim_fulfillment_status,
                        'unlocked_coupon_ids': list(confirmed.coupon_ids),
                    },
                )
            if event.event_type in ('charge.refunded', 'charge.dispute.created'):
                if event.event_type == 'charge.refunded':
                    if (
                        event.amount_refunded_minor is None
                        or event.amount_refunded_minor <= 0
                        or event.amount_refunded_minor > wc_session.net_amount_minor
                    ):
                        raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
                elif event.amount_minor is None or event.amount_minor <= 0 or event.amount_minor > wc_session.net_amount_minor:
                    raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
                updated = web_checkout.handle_refund_or_revocation(
                    session_id=wc_session.session_id,
                    payment_intent_id=event.payment_intent_id,
                    target_status='refunded',
                    reason=f'stripe_{event.event_type}',
                    now=now,
                )
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(
                    status_code=200,
                    content={
                        'status': updated.status,
                        'session_id': updated.session_id,
                        'entitlement_id': updated.entitlement_id,
                    },
                )
            if event.event_type == 'payment_intent.canceled':
                updated = web_checkout.handle_refund_or_revocation(
                    session_id=wc_session.session_id,
                    payment_intent_id=event.payment_intent_id,
                    target_status='failed',
                    reason='stripe_payment_intent_canceled',
                    now=now,
                )
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(status_code=200, content={'status': updated.status, 'session_id': updated.session_id})
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': 'ignored', 'session_id': wc_session.session_id})

        if order.legal_entity != legal_entity:
            raise HTTPException(status_code=400, detail='webhook_entity_mismatch')
        expected_pi_id = str(order.entitlement_payload.get('payment_intent_id') or '').strip()
        # P1-3: Enforce PaymentIntent binding:
        # 1) When expected_pi_id is present, event.payment_intent_id MUST match it;
        # 2) When expected_pi_id is absent, event.payment_intent_id MUST NOT belong to another order,
        #    and any Stripe order past QUOTED MUST already carry a matching non-empty expected_pi_id.
        if expected_pi_id:
            if event.payment_intent_id != expected_pi_id:
                raise HTTPException(status_code=400, detail='webhook_payment_intent_mismatch')
        else:
            if event.payment_intent_id:
                other = services.order_repo.get_by_payment_intent_id(event.payment_intent_id)
                if other is not None and other.order_id != order.order_id:
                    raise HTTPException(status_code=400, detail='webhook_payment_intent_mismatch')
            if order.fulfillment_status is not OrderStatus.QUOTED:
                raise HTTPException(status_code=400, detail='webhook_payment_intent_mismatch')
        stored_offer_id = str(order.entitlement_payload.get('offer_id') or '').strip()
        if event.offer_id and stored_offer_id and event.offer_id != stored_offer_id:
            raise HTTPException(status_code=400, detail='webhook_offer_mismatch')
        if event.event_type == 'payment_intent.succeeded':
            if event.amount_minor is None or event.amount_minor != order.gross_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            if event.currency is None or event.currency != order.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')
        elif event.event_type == 'charge.refunded':
            if event.currency is None or event.currency != order.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')
            if event.amount_minor is not None and event.amount_minor != order.gross_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            if (
                event.amount_refunded_minor is None
                or event.amount_refunded_minor < 0
                or event.amount_refunded_minor > order.gross_amount_minor
            ):
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
        elif event.event_type == 'charge.dispute.created':
            if event.currency is None or event.currency != order.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')
            if event.amount_minor is None or event.amount_minor <= 0 or event.amount_minor > order.gross_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
        else:
            if event.amount_minor is not None and event.amount_minor != order.gross_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            if event.currency is not None and event.currency != order.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')

        now = services.clock()
        deposit_repo = _resolve_experience_deposit_repo(services)

        # P0-04: payment_intent.payment_failed is retryable on Stripe (PaymentIntent stays
        # requires_payment_method); NEVER move a retryable PAYMENT_PENDING order to FAILED.
        if event.event_type == 'payment_intent.payment_failed':
            attempts = int(order.entitlement_payload.get('payment_failed_attempts', 0) or 0) + 1
            if order.fulfillment_status is OrderStatus.PAYMENT_PENDING:
                failed_ent = dict(order.entitlement_payload)
                failed_ent['payment_failed_attempts'] = attempts
                failed_ent['last_payment_failed_event_id'] = event.event_id
                failed_ent['last_payment_failed_at'] = now.astimezone(timezone.utc).isoformat()
                if event.last_payment_error_code:
                    failed_ent['last_payment_error_code'] = event.last_payment_error_code
                order = services.order_repo.update_entitlement_payload(order.order_id, failed_ent, now=now)
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={
                    'status': order.fulfillment_status.value,
                    'order_id': order.order_id,
                    'retryable': order.fulfillment_status is OrderStatus.PAYMENT_PENDING,
                    'payment_failed_attempts': int(order.entitlement_payload.get('payment_failed_attempts', 0) or 0),
                },
            )

        if event.event_type == 'payment_intent.canceled':
            if order.fulfillment_status is OrderStatus.PAYMENT_PENDING:
                order = services.order_repo.transition_order(order.order_id, OrderStatus.FAILED, now=now)
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': order.fulfillment_status.value, 'order_id': order.order_id})

        if event.event_type == 'charge.refunded':
            wh_lock = getattr(services.order_repo, '_lock', None) or nullcontext()
            with wh_lock:
                order = services.order_repo.get_order(order.order_id) or order
                if order.fulfillment_status is OrderStatus.BOOKING:
                    raise HTTPException(status_code=409, detail='order_booking_in_progress_retry_later')
                # P1-3: Reject unpaid orders (including unpaid FAILED) cleanly with 409 instead of 500.
                if (
                    order.fulfillment_status in (OrderStatus.QUOTED, OrderStatus.PAYMENT_PENDING)
                    or order.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED)
                ):
                    raise HTTPException(status_code=409, detail='order_not_paid_for_refund_webhook')
                prior_refunded = _prior_total_refunded_minor(order)
                webhook_refunded = event.amount_refunded_minor or 0
                # P1-3: Reject contradictory refunded=true with partial amount_refunded_minor != gross.
                if event.refunded_full is True and webhook_refunded != order.gross_amount_minor:
                    raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
                cumulative_refunded = max(prior_refunded, webhook_refunded)
                if cumulative_refunded > order.gross_amount_minor:
                    raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
                if cumulative_refunded == 0:
                    services.webhook_events.mark_processed(dedup_key)
                    return JSONResponse(
                        status_code=200,
                        content={'status': order.fulfillment_status.value, 'order_id': order.order_id, 'total_refunded_minor': 0},
                    )
                target = (
                    OrderStatus.REFUNDED
                    if cumulative_refunded >= order.gross_amount_minor
                    else OrderStatus.PARTIALLY_REFUNDED
                )
                ent = dict(order.entitlement_payload)
                ent['total_refunded_minor'] = cumulative_refunded
                ent['refunded_amount_minor'] = cumulative_refunded
                ent['last_refund_event_id'] = event.event_id
                ent['payment_rail_refund_verified'] = True
                if event.charge_id:
                    ent['stripe_charge_id'] = event.charge_id
                ent.pop('stripe_pending_refund_id', None)
                ent.pop('stripe_pending_refund_amount_minor', None)

                if order.fulfillment_status is OrderStatus.REFUNDED:
                    order = services.order_repo.update_entitlement_payload(order.order_id, ent, now=now)
                elif order.fulfillment_status is OrderStatus.REFUNDING:
                    order = services.order_repo.transition_order(order.order_id, target, entitlement_payload=ent, now=now)
                elif order.fulfillment_status is OrderStatus.PARTIALLY_REFUNDED and target is OrderStatus.PARTIALLY_REFUNDED:
                    order = services.order_repo.update_entitlement_payload(order.order_id, ent, now=now)
                else:
                    order = services.order_repo.transition_order(order.order_id, OrderStatus.REFUNDING, now=now)
                    order = services.order_repo.transition_order(order.order_id, target, entitlement_payload=ent, now=now)

            if deposit_repo is not None:
                dep = deposit_repo.get_by_order_id(order.order_id)
                if dep is not None and dep.voucher_status == 'redeemed':
                    deposit_repo.freeze_for_dispute(
                        order_repo=services.order_repo,
                        order_id=order.order_id,
                        reason=f'stripe_charge_refunded_after_redeem:{event.event_id}',
                        now=now,
                    )
                elif dep is not None and dep.voucher_status == 'issued' and target is OrderStatus.REFUNDED:
                    deposit_repo.cancel_if_unredeemed(order_repo=services.order_repo, order_id=order.order_id, now=now)

            services.coupon_engine.reverse_redemptions_for_order(
                order.order_id,
                now=now,
                caller_user_id=order.user_id,
            )
            _reverse_order_commissions(
                services.ledger_service,
                order=order,
                refunded_minor=cumulative_refunded,
                now=now,
                force_full=(target is OrderStatus.REFUNDED),
            )
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={
                    'status': order.fulfillment_status.value,
                    'order_id': order.order_id,
                    'total_refunded_minor': cumulative_refunded,
                },
            )

        if event.event_type == 'charge.dispute.created':
            wh_lock = getattr(services.order_repo, '_lock', None) or nullcontext()
            with wh_lock:
                order = services.order_repo.get_order(order.order_id) or order
                ent = dict(order.entitlement_payload)
                ent['dispute_frozen'] = True
                ent['refund_dispute_frozen'] = True
                ent['commission_frozen'] = True
                if event.dispute_id:
                    ent['dispute_id'] = event.dispute_id
                if event.dispute_reason:
                    ent['dispute_reason'] = event.dispute_reason
                if event.amount_minor is not None:
                    ent['dispute_amount_minor'] = event.amount_minor
                if event.charge_id:
                    ent['stripe_charge_id'] = event.charge_id
                ent['dispute_created_at'] = now.astimezone(timezone.utc).isoformat()
                order = services.order_repo.update_entitlement_payload(order.order_id, ent, now=now)
            if deposit_repo is not None:
                deposit_repo.freeze_for_dispute(
                    order_repo=services.order_repo,
                    order_id=order.order_id,
                    reason=f'stripe_dispute:{event.dispute_id or event.event_id}',
                    now=now,
                )
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={
                    'status': 'dispute_frozen',
                    'order_id': order.order_id,
                    'dispute_id': event.dispute_id,
                    'dispute_frozen': True,
                },
            )

        if event.event_type != 'payment_intent.succeeded':
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': 'ignored_event_type', 'event_type': event.event_type})

        # Strictly enforce: PAID -> BOOKING -> CONFIRMED | UNKNOWN | FAILED.
        # UNKNOWN forbids blind re-provisioning; reconcile via supplier query only.
        if order.fulfillment_status is OrderStatus.UNKNOWN:
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={'status': 'unknown_blind_retry_blocked', 'order_id': order.order_id},
            )

        # Fail-closed on unexpected pre-payment states: NEVER swallow captured funds with HTTP 200 or mark_processed!
        if order.fulfillment_status is OrderStatus.QUOTED:
            raise HTTPException(status_code=409, detail='order_not_payment_pending_retry_later')
        if order.fulfillment_status is OrderStatus.FAILED:
            if order.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED):
                raise HTTPException(status_code=409, detail='payment_succeeded_on_failed_order_reconcile_required')
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={'status': order.fulfillment_status.value, 'order_id': order.order_id},
            )

        if order.fulfillment_status in (
            OrderStatus.BOOKING,
            OrderStatus.CONFIRMED,
            OrderStatus.REFUNDING,
            OrderStatus.REFUNDED,
            OrderStatus.PARTIALLY_REFUNDED,
        ):
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': order.fulfillment_status.value, 'order_id': order.order_id})

        if order.fulfillment_status is OrderStatus.PAYMENT_PENDING:
            order = services.order_repo.transition_order(order.order_id, OrderStatus.PAID, now=now)

        if order.fulfillment_status is OrderStatus.PAID:
            try:
                order = services.order_repo.attempt_booking(order.order_id, now=now)
            except BlindRetryForbiddenError:
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(
                    status_code=200,
                    content={'status': 'unknown_blind_retry_blocked', 'order_id': order.order_id},
                )

            adapter = services.esim_adapters.get(order.supplier_id)
            offer_id = stored_offer_id
            if adapter is None or not offer_id:
                order = services.order_repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=now)
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(status_code=200, content={'status': order.fulfillment_status.value, 'order_id': order.order_id})

            try:
                prov = adapter.provision_order(
                    order.order_id,
                    offer_id,
                    idempotency_key=order.client_request_id,
                )
            except SupplierTimeoutUnknownError as exc:
                order = services.order_repo.transition_order(
                    order.order_id,
                    OrderStatus.UNKNOWN,
                    supplier_order_id=exc.supplier_order_id,
                    now=now,
                )
                followup_ticket_id: str | None = None
                if not order.supplier_order_id:
                    order, mf_item = _enqueue_manual_followup(
                        order,
                        reason='provision_timeout_missing_supplier_order_id',
                        now_stamp=now,
                    )
                    followup_ticket_id = mf_item.ticket_id
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(
                    status_code=200,
                    content={
                        'status': 'UNKNOWN',
                        'order_id': order.order_id,
                        'supplier_order_id': order.supplier_order_id,
                        'manual_followup_required': followup_ticket_id is not None,
                        'manual_followup_ticket_id': followup_ticket_id,
                    },
                )
            except (SupplierInsufficientBalanceError, SupplierActivationFailedError, SupplierOfferNotFoundError):
                order = services.order_repo.transition_order(order.order_id, OrderStatus.FAILED, now=now)
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(status_code=200, content={'status': 'FAILED', 'order_id': order.order_id})
            except EsimSupplierError:
                order = services.order_repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=now)
                followup_ticket_id = None
                if not order.supplier_order_id:
                    order, mf_item = _enqueue_manual_followup(
                        order,
                        reason='provision_error_missing_supplier_order_id',
                        now_stamp=now,
                    )
                    followup_ticket_id = mf_item.ticket_id
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(
                    status_code=200,
                    content={
                        'status': 'UNKNOWN',
                        'order_id': order.order_id,
                        'manual_followup_required': followup_ticket_id is not None,
                        'manual_followup_ticket_id': followup_ticket_id,
                    },
                )

            ent = dict(order.entitlement_payload)
            ent.update(prov.to_entitlement_payload())
            ent['offer_id'] = offer_id
            if prov.status == 'confirmed':
                order = services.order_repo.transition_order(
                    order.order_id,
                    OrderStatus.CONFIRMED,
                    supplier_order_id=prov.supplier_order_id,
                    entitlement_payload=ent,
                    now=now,
                )
            elif prov.status == 'failed':
                order = services.order_repo.transition_order(
                    order.order_id,
                    OrderStatus.FAILED,
                    supplier_order_id=prov.supplier_order_id,
                    entitlement_payload=ent,
                    now=now,
                )
            else:
                order = services.order_repo.transition_order(
                    order.order_id,
                    OrderStatus.UNKNOWN,
                    supplier_order_id=prov.supplier_order_id,
                    entitlement_payload=ent,
                    now=now,
                )

        services.webhook_events.mark_processed(dedup_key)
        return JSONResponse(
            status_code=200,
            content={
                'status': order.fulfillment_status.value,
                'order_id': order.order_id,
                'is_confirmed': order.is_confirmed,
                'supplier_order_id': order.supplier_order_id,
            },
        )

    @app.post('/v1/commerce/readiness/derive')
    def derive_readiness_kit(request: Request, body: ReadinessDeriveRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'readiness_derive', caller.user_id)
        try:
            stops = tuple(
                TripStopInput(name_zh=s.name_zh, name_en=s.name_en, visit_date=s.visit_date)
                for s in body.stops
            )
            device = DeviceCompatibilityInput(
                device_region=body.device_region,
                device_model=body.device_model,
                carrier_locked=body.carrier_locked,
                hardware_supports_esim=body.hardware_supports_esim,
                ios_version_major=body.ios_version_major,
                ios_version_minor=body.ios_version_minor,
            )
            return derive_trip_readiness_kit(
                trip_days=body.trip_days,
                stops=stops,
                device=device,
                origin_region=body.origin_region,
                next_region=body.next_region,
                has_domestic_flight=body.has_domestic_flight,
                include_all_official_anchors=body.include_all_official_anchors,
                locale=body.locale,
                now=services.clock(),
            )
        except (SensitiveDataError, ValueError) as exc:
            logging.getLogger('cj_usage.audit').warning(
                'READINESS_DERIVE_REJECTED reason=%s',
                redact_expense_pack_error(str(exc)),
            )
            raise HTTPException(status_code=400, detail='invalid_readiness_request') from exc

    @app.post('/v1/commerce/receipts/expense-pack/export')
    def export_business_expense_pack(request: Request, body: ExpensePackExportRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'expense_pack_export', caller.user_id)
        env = services.env_provider()
        switches = CommerceSwitches.from_env(env)
        if not is_expense_pack_enabled(env=env, switches=switches):
            raise HTTPException(status_code=503, detail='expense_pack_disabled')
        try:
            entries = tuple(
                WalletExpenseEntry(
                    entry_date=e.entry_date,
                    payment_channel=e.payment_channel,
                    merchant_zh=e.merchant_zh,
                    merchant_en=e.merchant_en,
                    category=e.category,
                    amount_cny_minor=e.amount_cny_minor,
                    fx_rate_cny_to_target=Decimal(e.fx_rate_cny_to_target),
                    target_currency=e.target_currency,
                    foreign_card_fee_applied=e.foreign_card_fee_applied,
                    city=e.city,
                    memo=e.memo,
                    receipt_ref=e.receipt_ref,
                )
                for e in body.entries
            )
            pack = generate_business_expense_pack(
                entries,
                trip_title=body.trip_title,
                target_currency=body.target_currency,
                now=services.clock(),
            )
            return pack.to_response_dict()
        except (ExpenseReceiptError, SensitiveDataError, ValueError, InvalidOperation) as exc:
            logging.getLogger('cj_usage.audit').warning(
                'EXPENSE_PACK_EXPORT_REJECTED reason=%s',
                redact_expense_pack_error(str(exc)),
            )
            raise HTTPException(status_code=400, detail='invalid_expense_pack_request') from exc

    # ------------------------------------------------------------------
    # B110-5: ADR-0006 Trip Pass (JWS verified), Member Physical-Service Coupons (3.1.3(e)),
    # Dual-Channel Web Checkout (Airwallex HK + Stripe HK/US), Handoff QR,
    # and Login-Free Allowlist-Redacted Public Trip Share (/t/{short_id}).
    # ------------------------------------------------------------------

    class AppleIapSyncRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        signed_transaction_info: str = Field(min_length=32, max_length=16384)

    class DuoCompanionBindRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        entitlement_id: str = Field(min_length=4, max_length=64)
        companion_user_id: str = Field(min_length=1, max_length=256)

    class CouponPreviewRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        coupon_id: str = Field(min_length=4, max_length=64)
        product_type: str = Field(min_length=1, max_length=32)
        payment_channel: str = Field(min_length=1, max_length=32)
        gross_amount_minor: int = Field(ge=1)
        currency: str = Field(default='USD', min_length=3, max_length=3)

    class CouponRedeemRequest(CouponPreviewRequest):
        order_id: str = Field(min_length=4, max_length=64)
        legal_entity: LegalEntity = 'HK'

    class WebCheckoutCreateRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        client_request_id: str = Field(min_length=1, max_length=128)
        sku_id: str = Field(min_length=1, max_length=64)
        preferred_rail: WebPaymentRail | None = None
        esim_compatibility_acknowledged: bool = False
        return_url: str | None = Field(default=None, max_length=512)

    class HandoffIssueRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        session_id: str = Field(min_length=4, max_length=64)
        ttl_seconds: int = Field(default=300, ge=30, le=600)

    class HandoffRedeemRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        token: str = Field(min_length=16, max_length=256)

    class TripShareCreateRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        trip: dict[str, Any]
        ttl_days: int = Field(default=90, ge=1, le=180)
        noindex: bool = True
        strict_reject_forbidden_keys: bool = False

    class TripShareVoteRequest(BaseModel):
        model_config = ConfigDict(extra='forbid')

        day_index: int = Field(ge=1, le=30)
        stop_index: int = Field(ge=1, le=20)
        reaction: VoteReaction

    @app.get('/v1/commerce/trip-pass/catalog')
    def get_trip_pass_catalog() -> dict[str, object]:
        env = services.env_provider()
        active_catalog = services.sku_catalog if services.sku_catalog is not None else ProductCatalogRegistry.from_env(env)
        return {
            'schema': 'G2C-trip-pass-catalog.1',
            'adr_ref': 'ADR-0006',
            'p0_emergency_free': True,
            'memory_never_auto_deleted': True,
            'plans': [spec.to_public_dict() for spec in active_catalog.trip_passes],
        }

    @app.post('/v1/commerce/trip-pass/apple-iap/sync')
    def sync_apple_iap_trip_pass(request: Request, body: AppleIapSyncRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'trip_pass_sync', caller.user_id)
        env = services.env_provider()
        switches = CommerceSwitches.from_env(env)
        if not (switches.enabled and switches.trip_pass_enabled):
            raise HTTPException(status_code=503, detail='trip_pass_disabled')
        _require_persistent_store_if_multi_worker(services.trip_pass_store, env)
        _require_persistent_store_if_multi_worker(services.coupon_engine, env)
        _require_persistent_store_if_multi_worker(shared_voice_wallet, env)
        active_catalog = services.sku_catalog if services.sku_catalog is not None else ProductCatalogRegistry.from_env(env)
        verifier = services.apple_jws_verifier or X5cAppleStoreKitJwsVerifier.from_env(
            env,
            allowed_product_ids=active_catalog.trip_pass_product_ids,
            catalog=active_catalog,
        )
        if verifier is None:
            raise HTTPException(status_code=503, detail='apple_iap_verifier_not_configured')
        now = services.clock()
        try:
            verified_tx = verifier.verify_signed_transaction(body.signed_transaction_info, now=now)
            entitlement, created = services.trip_pass_store.activate_from_verified_apple_jws(
                user_id=caller.user_id,
                verified_tx=verified_tx,
                catalog=active_catalog,
            )
            if entitlement.revoked_at is not None:
                services.coupon_engine.void_unredeemed_for_entitlement(
                    entitlement.entitlement_id,
                    now=now,
                    caller_user_id=caller.user_id,
                )
                shared_voice_wallet.revoke_trip_pass_minutes(
                    account_id=caller.user_id,
                    entitlement_id=entitlement.entitlement_id,
                    apple_transaction_id=verified_tx.transaction_id,
                    now=now,
                )
                coupons = services.coupon_engine.list_for_user(caller.user_id)
            elif entitlement.is_active(now):
                coupons = services.coupon_engine.issue_for_entitlement(
                    entitlement,
                    now=now,
                    catalog=active_catalog,
                )
                shared_voice_wallet.grant_trip_pass_minutes(
                    account_id=caller.user_id,
                    sku_id=entitlement.sku_id,
                    entitlement_id=entitlement.entitlement_id,
                    expires_at=entitlement.expires_at,
                    apple_transaction_id=verified_tx.transaction_id,
                    environment=verified_tx.environment,
                    bundle_id=verified_tx.bundle_id,
                    catalog=active_catalog,
                    now=now,
                )
            else:
                coupons = services.coupon_engine.list_for_user(caller.user_id)
        except AppleIapVerifierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='apple_iap_verifier_not_configured') from exc
        except AppleIapVerificationError as exc:
            raise HTTPException(status_code=400, detail='invalid_apple_jws_transaction') from exc
        except TripPassComplianceError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except VoiceWalletConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (ValueError, SensitiveDataError) as exc:
            raise HTTPException(status_code=400, detail='invalid_apple_iap_sync') from exc
        is_revoked = entitlement.revoked_at is not None
        return {
            'acknowledged': True,
            'delivered': not is_revoked,
            'status': 'revoked' if is_revoked else ('activated' if created else 'already_activated'),
            'created': created,
            'revoked': is_revoked,
            'transaction_id': verified_tx.transaction_id,
            'product_id': verified_tx.product_id,
            'entitlement': entitlement.to_public_dict(now=now, catalog=active_catalog),
            'member_coupons': [c.to_public_dict(now=now) for c in coupons],
        }

    @app.post('/v1/commerce/trip-pass/duo/bind-companion')
    def bind_duo_trip_pass_companion(request: Request, body: DuoCompanionBindRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'trip_pass_sync', caller.user_id)
        env = services.env_provider()
        switches = CommerceSwitches.from_env(env)
        if not (switches.enabled and switches.trip_pass_enabled):
            raise HTTPException(status_code=503, detail='trip_pass_disabled')
        _require_persistent_store_if_multi_worker(services.trip_pass_store, env)
        now = services.clock()
        try:
            updated = services.trip_pass_store.bind_companion(
                entitlement_id=body.entitlement_id,
                owner_user_id=caller.user_id,
                companion_user_id=body.companion_user_id,
                now=now,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail='trip_pass_not_found') from exc
        except TripPassComplianceError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except VoiceWalletConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (ValueError, SensitiveDataError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {'entitlement': updated.to_public_dict(now=now)}

    @app.get('/v1/commerce/trip-pass/entitlement')
    def get_trip_pass_entitlement(request: Request) -> dict[str, object]:
        caller = _require_caller(services, request)
        env = services.env_provider()
        _require_persistent_store_if_multi_worker(services.trip_pass_store, env)
        _require_persistent_store_if_multi_worker(services.coupon_engine, env)
        now = services.clock()
        active = services.trip_pass_store.active_entitlement_for_user(caller.user_id, now=now)
        coupons = services.coupon_engine.list_for_user(caller.user_id)
        return {
            'active': active is not None,
            'entitlement': active.to_public_dict(now=now) if active else None,
            'member_coupons': [c.to_public_dict(now=now) for c in coupons],
            'memory_preserved': True,
            'p0_emergency_free': True,
            'wallet_orders_accessible': True,
        }

    @app.post('/v1/commerce/coupons/preview')
    def preview_member_coupon(request: Request, body: CouponPreviewRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'coupon_redeem', caller.user_id)
        env = services.env_provider()
        switches = CommerceSwitches.from_env(env)
        if not (switches.enabled and switches.trip_pass_enabled):
            raise HTTPException(status_code=503, detail='trip_pass_disabled')
        _require_persistent_store_if_multi_worker(services.coupon_engine, env)
        try:
            app_result = services.coupon_engine.preview_discount(
                coupon_id=body.coupon_id,
                user_id=caller.user_id,
                product_type=body.product_type,
                payment_channel=body.payment_channel,
                gross_amount_minor=body.gross_amount_minor,
                currency=body.currency,
                now=services.clock(),
            )
        except CouponComplianceError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (CouponValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            'coupon_id': app_result.coupon_id,
            'product_type': app_result.product_type,
            'gross_amount_minor': app_result.gross_amount_minor,
            'discount_minor': app_result.discount_minor,
            'net_payable_minor': app_result.net_payable_minor,
            'currency': app_result.currency,
            'payment_channel': app_result.payment_channel,
            'ledger_domain': app_result.ledger_domain,
        }

    @app.post('/v1/commerce/coupons/redeem')
    def redeem_member_coupon(request: Request, body: CouponRedeemRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'coupon_redeem', caller.user_id)
        env = services.env_provider()
        switches = CommerceSwitches.from_env(env)
        if not (switches.enabled and switches.trip_pass_enabled):
            raise HTTPException(status_code=503, detail='trip_pass_disabled')
        _require_persistent_store_if_multi_worker(services.coupon_engine, env)

        # P0-5: Bind coupon redemption strictly to an owned, pre-payment order in order_repo.
        order = services.order_repo.get_order(body.order_id)
        if order is None or (not caller.is_admin and order.user_id != caller.user_id):
            raise HTTPException(status_code=404, detail='order_not_found')
        if order.fulfillment_status not in (OrderStatus.QUOTED, OrderStatus.PAYMENT_PENDING):
            raise HTTPException(status_code=409, detail='order_not_eligible_for_coupon')
        clean_currency = body.currency.strip().upper()
        if (
            order.product_type != body.product_type
            or order.currency != clean_currency
            or order.gross_amount_minor != body.gross_amount_minor
            or order.legal_entity != body.legal_entity
        ):
            raise HTTPException(status_code=400, detail='order_coupon_mismatch')

        try:
            forbid_iap_physical_mix(payment_channel=body.payment_channel, product_types=[order.product_type])
            app_result, entry = services.coupon_engine.redeem_for_order(
                coupon_id=body.coupon_id,
                user_id=caller.user_id,
                order_id=order.order_id,
                legal_entity=order.legal_entity,
                product_type=order.product_type,
                payment_channel=body.payment_channel,
                gross_amount_minor=order.gross_amount_minor,
                currency=order.currency,
                now=services.clock(),
            )
        except CouponComplianceError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (CouponValidationError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            'coupon_id': app_result.coupon_id,
            'order_id': entry.order_id,
            'gross_amount_minor': app_result.gross_amount_minor,
            'discount_minor': app_result.discount_minor,
            'net_payable_minor': app_result.net_payable_minor,
            'currency': app_result.currency,
            'ledger_entry_id': entry.entry_id,
            'ledger_domain': entry.ledger_domain,
            'accounting_bucket': entry.accounting_bucket,
        }

    @app.get('/v1/commerce/web-checkout/status')
    def get_web_checkout_status() -> dict[str, object]:
        env = services.env_provider()
        if is_multi_worker_runtime(env) and not getattr(web_checkout, 'is_persistent', False):
            return {
                'checkout_enabled': False,
                'web_checkout_switch_on': False,
                'configured_rails': [],
                'primary_rail': None,
                'starter_pack_esim_ready': False,
                'reason': 'persistent_store_required_for_multi_worker',
                'rails': {},
            }
        return web_checkout.public_rail_status(env=env)

    @app.post('/v1/commerce/web-checkout/sessions')
    def create_web_checkout_session(request: Request, body: WebCheckoutCreateRequest) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'web_checkout_create', caller.user_id)
        env = services.env_provider()
        _require_persistent_store_if_multi_worker(web_checkout, env)
        try:
            session, created = web_checkout.create_session(
                user_id=caller.user_id,
                client_request_id=body.client_request_id,
                sku_id=body.sku_id,
                preferred_rail=body.preferred_rail,
                esim_compatibility_acknowledged=body.esim_compatibility_acknowledged,
                return_url=body.return_url,
                env=env,
                now=services.clock(),
            )
        except (WebCheckoutNotConfiguredError, AirwallexNotConfiguredError, PaymentNotConfiguredError) as exc:
            raise HTTPException(status_code=503, detail='web_checkout_not_configured') from exc
        except (WebCheckoutValidationError, PaymentPolicyError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(status_code=201 if created else 200, content=session.to_public_dict())

    @app.get('/v1/commerce/web-checkout/sessions/{session_id}')
    def get_web_checkout_session(request: Request, session_id: str) -> dict[str, object]:
        caller = _require_caller(services, request)
        _require_persistent_store_if_multi_worker(web_checkout, services.env_provider())
        session = web_checkout.get_session(session_id, caller_user_id=caller.user_id)
        if session is None:
            raise HTTPException(status_code=404, detail='web_checkout_session_not_found')
        return session.to_public_dict()

    @app.post('/v1/commerce/webhooks/airwallex/HK')
    async def airwallex_hk_webhook(request: Request) -> JSONResponse:
        raw_body = await request.body()
        env = services.env_provider()
        _require_persistent_store_if_multi_worker(web_checkout, env)
        now_dt = services.clock()
        now_ms = int((services.webhook_clock_ts() if services.webhook_clock_ts else now_dt.timestamp()) * 1000)
        try:
            event = verify_airwallex_webhook_signature(
                raw_body,
                timestamp_header=request.headers.get('x-timestamp'),
                signature_header=request.headers.get('x-signature'),
                env=env,
                now_ms=now_ms,
            )
        except (AirwallexNotConfiguredError, PaymentNotConfiguredError) as exc:
            raise HTTPException(status_code=503, detail='airwallex_webhook_not_configured') from exc
        except (WebhookSignatureError, SensitiveDataError, ValueError) as exc:
            raise HTTPException(status_code=400, detail='invalid_airwallex_webhook') from exc

        dedup_key = f'awx_hk:{event.event_id}'
        if services.webhook_events.is_processed(dedup_key):
            return JSONResponse(status_code=200, content={'status': 'duplicate_ignored', 'event_id': event.event_id})

        session = web_checkout.lookup_session(
            session_id=event.session_id or event.merchant_order_id,
            payment_intent_id=event.payment_intent_id,
        )
        if session is None:
            raise HTTPException(status_code=404, detail='web_checkout_session_not_found')
        if session.payment_rail != 'airwallex_hk' or session.legal_entity != 'HK':
            raise HTTPException(status_code=400, detail='webhook_entity_mismatch')
        if not event.payment_intent_id or event.payment_intent_id != session.payment_intent_id:
            raise HTTPException(status_code=400, detail='webhook_payment_intent_mismatch')
        if event.currency != session.currency:
            raise HTTPException(status_code=400, detail='webhook_currency_mismatch')

        if event.event_name == 'payment_intent.succeeded':
            if event.merchant_order_id != session.session_id:
                raise HTTPException(status_code=400, detail='webhook_merchant_order_mismatch')
            if event.status != 'SUCCEEDED':
                raise HTTPException(status_code=400, detail='webhook_status_not_succeeded')
            if event.amount_minor != session.net_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            try:
                confirmed = web_checkout.confirm_payment(
                    session_id=session.session_id,
                    payment_intent_id=event.payment_intent_id,
                    expected_amount_minor=event.amount_minor,
                    expected_currency=event.currency,
                    expected_legal_entity='HK',
                    now=now_dt,
                )
            except WebCheckoutValidationError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={
                    'status': confirmed.status,
                    'session_id': confirmed.session_id,
                    'entitlement_id': confirmed.entitlement_id,
                    'esim_order_id': confirmed.esim_order_id,
                    'esim_fulfillment_status': confirmed.esim_fulfillment_status,
                    'unlocked_coupon_ids': list(confirmed.coupon_ids),
                },
            )

        if event.event_name in ('refund.succeeded', 'payment_dispute.created'):
            if event.merchant_order_id is not None and event.merchant_order_id != session.session_id:
                raise HTTPException(status_code=400, detail='webhook_merchant_order_mismatch')
            if event.amount_minor is None or event.amount_minor <= 0 or event.amount_minor > session.net_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            updated = web_checkout.handle_refund_or_revocation(
                session_id=session.session_id,
                payment_intent_id=event.payment_intent_id,
                target_status='refunded',
                reason=f'airwallex_{event.event_name}',
                now=now_dt,
            )
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(
                status_code=200,
                content={
                    'status': updated.status,
                    'session_id': updated.session_id,
                    'entitlement_id': updated.entitlement_id,
                },
            )

        if event.event_name in ('payment_intent.cancelled', 'payment_intent.canceled'):
            if event.merchant_order_id is not None and event.merchant_order_id != session.session_id:
                raise HTTPException(status_code=400, detail='webhook_merchant_order_mismatch')
            updated = web_checkout.handle_refund_or_revocation(
                session_id=session.session_id,
                payment_intent_id=event.payment_intent_id,
                target_status='failed',
                reason='airwallex_payment_cancelled',
                now=now_dt,
            )
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': updated.status, 'session_id': updated.session_id})

        services.webhook_events.mark_processed(dedup_key)
        return JSONResponse(status_code=200, content={'status': 'ignored', 'event_name': event.event_name})

    @app.post('/v1/commerce/web-checkout/handoff-tokens')
    def issue_web_handoff_qr(request: Request, body: HandoffIssueRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'handoff_qr', caller.user_id)
        env = services.env_provider()
        _require_persistent_store_if_multi_worker(services.handoff_store, env)
        try:
            issued = web_checkout.issue_handoff_qr(
                session_id=body.session_id,
                caller_user_id=caller.user_id,
                ttl_seconds=body.ttl_seconds,
                now=services.clock(),
                env_override=env,
            )
        except HandoffNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='handoff_not_configured') from exc
        except LookupError as exc:
            raise HTTPException(status_code=404, detail='web_checkout_session_not_found') from exc
        except (WebCheckoutValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return issued.to_public_dict()

    @app.post('/v1/commerce/web-checkout/handoff-tokens/redeem')
    def redeem_web_handoff_qr(request: Request, body: HandoffRedeemRequest) -> dict[str, object]:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'handoff_qr', caller.user_id)
        env = services.env_provider()
        _require_persistent_store_if_multi_worker(services.handoff_store, env)
        _require_persistent_store_if_multi_worker(services.trip_pass_store, env)
        _require_persistent_store_if_multi_worker(services.coupon_engine, env)
        now = services.clock()
        try:
            record = services.handoff_store.redeem(
                token=body.token,
                caller_user_id=caller.user_id,
                now=now,
                env_override=env,
            )
        except HandoffNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='handoff_not_configured') from exc
        except HandoffTokenReplayedError as exc:
            raise HTTPException(status_code=409, detail='handoff_token_replayed') from exc
        except HandoffTokenExpiredError as exc:
            raise HTTPException(status_code=410, detail='handoff_token_expired') from exc
        except HandoffTokenOwnershipError as exc:
            raise HTTPException(status_code=403, detail='handoff_token_ownership_mismatch') from exc
        except (HandoffTokenInvalidError, ValueError) as exc:
            raise HTTPException(status_code=400, detail='handoff_token_invalid') from exc

        active = services.trip_pass_store.active_entitlement_for_user(caller.user_id, now=now)
        coupons = services.coupon_engine.list_for_user(caller.user_id)
        return {
            'synced': True,
            'target_path': record.target_path,
            'session_id': record.session_id,
            'entitlement': active.to_public_dict(now=now) if active else None,
            'member_coupons': [c.to_public_dict(now=now) for c in coupons],
            'order_ids': list(record.order_ids),
        }

    @app.post('/v1/trip-shares')
    def create_public_trip_share(request: Request, body: TripShareCreateRequest) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'trip_share_create', caller.user_id)
        _require_persistent_store_if_multi_worker(services.trip_share_repo, services.env_provider())
        try:
            snap = services.trip_share_repo.create_share(
                owner_user_id=caller.user_id,
                raw_trip=body.trip,
                ttl_days=body.ttl_days,
                noindex=body.noindex,
                strict_reject_forbidden_keys=body.strict_reject_forbidden_keys,
                now=services.clock(),
            )
        except TripSharePIIViolationError as exc:
            raise HTTPException(status_code=422, detail='trip_share_pii_rejected') from exc
        except (TripShareValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(status_code=201, content=snap.to_public_dict())

    @app.get('/v1/trip-shares/{short_id}')
    def get_public_trip_share(request: Request, short_id: str) -> JSONResponse:
        # Login-free public endpoint; rate-limited by trusted proxy IP + strict allowlist redaction verified on serve.
        _require_persistent_store_if_multi_worker(services.trip_share_repo, services.env_provider())
        _enforce_rate_limit(services, 'trip_share_read', _trusted_client_ip(request))
        snap = services.trip_share_repo.get_public(short_id, increment_views=True, now=services.clock())
        if snap is None:
            return JSONResponse(
                status_code=404,
                content={'detail': 'trip_share_not_found'},
                headers={'Cache-Control': 'private, no-store', 'X-Robots-Tag': 'noindex, nofollow'},
            )
        return JSONResponse(
            status_code=200,
            content=snap.to_public_dict(),
            headers={
                'Cache-Control': 'private, no-store',
                'X-Robots-Tag': 'noindex, nofollow' if snap.noindex else 'index, follow',
            },
        )

    @app.post('/v1/trip-shares/{short_id}/votes')
    def vote_public_trip_share(request: Request, short_id: str, body: TripShareVoteRequest) -> dict[str, object]:
        _require_persistent_store_if_multi_worker(services.trip_share_repo, services.env_provider())
        client_ip = _trusted_client_ip(request)
        raw_voter_token = (request.headers.get('x-g2c-voter-token') or '').strip().lower()
        if raw_voter_token and _VOTER_TOKEN_RE.fullmatch(raw_voter_token):
            voter_fp = f'{client_ip}:{raw_voter_token}'
        else:
            voter_fp = client_ip
        _enforce_rate_limit(services, 'trip_share_vote', f'{short_id}:{client_ip}')
        if voter_fp != client_ip:
            _enforce_rate_limit(services, 'trip_share_vote', f'{short_id}:{voter_fp}')
        try:
            snap = services.trip_share_repo.record_vote(
                short_id=short_id,
                day_index=body.day_index,
                stop_index=body.stop_index,
                reaction=body.reaction,
                voter_fingerprint=voter_fp,
                now=services.clock(),
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail='trip_share_not_found') from exc
        except (TripShareValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {'short_id': snap.short_id, 'votes': {k: dict(v) for k, v in snap.votes.items()}}

    @app.delete('/v1/trip-shares/{short_id}')
    def revoke_public_trip_share(request: Request, short_id: str) -> JSONResponse:
        caller = _require_caller(services, request)
        _require_persistent_store_if_multi_worker(services.trip_share_repo, services.env_provider())
        revoked = services.trip_share_repo.revoke(
            short_id=short_id,
            caller_user_id=caller.user_id,
            now=services.clock(),
        )
        if not revoked:
            raise HTTPException(status_code=404, detail='trip_share_not_found')
        return JSONResponse(
            status_code=200,
            content={'revoked': True, 'short_id': short_id},
            headers={'Cache-Control': 'private, no-store'},
        )

    @app.get('/v1/commerce/sourcing-pro/catalog')
    def get_sourcing_pro_catalog(
        request: Request,
        surface: str = Query(default='ios_native', max_length=32),
        locale: str = Query(default='en', max_length=16),
    ) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'sourcing_pro_read', caller.user_id)
        if surface not in ('ios_native', 'web_checkout'):
            raise HTTPException(status_code=400, detail='invalid_sourcing_surface')
        return JSONResponse(
            status_code=200,
            content=build_sourcing_pro_catalog_snapshot(
                surface=surface,
                env=services.env_provider(),
                locale=locale,
            ),
            headers={'Cache-Control': 'private, no-store'},
        )

    @app.post('/v1/commerce/sourcing-pro/sample-shipping/estimate')
    def estimate_sourcing_sample_shipping(
        request: Request,
        body: SourcingSampleEstimateRequest,
    ) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'sourcing_pro_action', caller.user_id)
        env = services.env_provider()
        sf_adapter = services.logistics_adapters.get(SUPPLIER_ID_INTERNATIONAL)
        try:
            payload = estimate_sample_shipping_bridge(
                SampleShipmentBridgeRequest(
                    origin_city=body.origin_city,
                    destination_country=body.destination_country,
                    weight_kg=body.weight_kg,
                    sample_category=body.sample_category,
                    item_description=body.item_description,
                    declared_value_minor=body.declared_value_minor,
                    currency=body.currency,
                    sender_handover_note=body.sender_handover_note,
                    remark=body.remark,
                ),
                env=env,
                sf_adapter=sf_adapter,
                locale=body.locale,
            )
        except SourcingProDisabledError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except SourcingComplianceError as exc:
            raise HTTPException(status_code=400, detail='sourcing_compliance_rejected') from exc
        except (LogisticsPiiError, SensitiveDataError) as exc:
            raise HTTPException(status_code=400, detail='prohibited_sensitive_data') from exc
        except (LogisticsValidationError, SourcingProError, ValueError) as exc:
            raise HTTPException(status_code=400, detail='invalid_sample_shipment_request') from exc
        except SupplierNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail='logistics_supplier_not_configured') from exc
        except (LogisticsError, EsimSupplierError) as exc:
            raise HTTPException(status_code=502, detail='logistics_supplier_unavailable') from exc
        return JSONResponse(
            status_code=200,
            content=payload,
            headers={'Cache-Control': 'private, no-store'},
        )

    @app.post('/v1/commerce/sourcing-pro/partner-referrals')
    def create_sourcing_partner_referral(
        request: Request,
        body: SourcingPartnerReferralRequest,
    ) -> JSONResponse:
        caller = _require_caller(services, request)
        _enforce_rate_limit(services, 'sourcing_pro_action', caller.user_id)
        try:
            payload = build_sourcing_partner_referral(
                body.partner_id,
                env=services.env_provider(),
                locale=body.locale,
                hub_id=body.hub_id,
            )
        except SourcingComplianceError as exc:
            raise HTTPException(status_code=400, detail='sourcing_compliance_rejected') from exc
        except SensitiveDataError as exc:
            raise HTTPException(status_code=400, detail='prohibited_sensitive_data') from exc
        except SourcingProError as exc:
            code = str(exc) if str(exc) in ('unknown_sourcing_partner', 'invalid_sourcing_hub') else 'invalid_sourcing_partner_request'
            raise HTTPException(status_code=400, detail=code) from exc
        return JSONResponse(
            status_code=200,
            content=payload,
            headers={'Cache-Control': 'private, no-store'},
        )

    # ------------------------------------------------------------------
    # Build 115 Track A: Mount Call Lio Voice Minutes Wallet HTTP routes
    # (fail-closed 503 while CJ_VOICE_WALLET_ENABLED is off).
    # ------------------------------------------------------------------
    def _wallet_auth(req: Request) -> VoiceWalletCaller | None:
        if services.auth_verifier is None:
            return None
        identity = services.auth_verifier(req)
        if identity is None or not identity.user_id:
            return None
        return VoiceWalletCaller(account_id=identity.user_id, is_admin=identity.is_admin)

    register_voice_wallet_routes(
        app,
        VoiceWalletHttpServices(
            wallet=shared_voice_wallet,
            apple_jws_verifier=services.voice_pack_jws_verifier,
            auth_verifier=_wallet_auth,
            env_provider=services.env_provider,
            clock=services.clock,
            catalog=services.sku_catalog,
        ),
    )


def create_commerce_app(services: CommerceServices) -> FastAPI:
    """Create a standalone FastAPI app hosting the ADR-0018 commerce HTTP layer."""
    app = FastAPI(title='G2C Commerce API', docs_url=None, redoc_url=None, openapi_url=None)
    register_commerce_routes(app, services)
    return app
