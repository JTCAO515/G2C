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
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import os
import secrets
import threading
import time
from typing import Any, Callable, Literal, Mapping

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .affiliate.links import UnsafeDestinationError, build_affiliate_link
from .affiliate.router import AffiliateClickRecord, ClickRecorder
from .disclosure import Quote, QuoteExpiredError, build_disclosure_snapshot, validate_quote_freshness
from .ledger.service import LedgerService
from .orders.pii_guard import SensitiveDataError, assert_no_sensitive_data
from .orders.repository import (
    CommerceOrder,
    CreateOrderCommand,
    IdempotencyConflictError,
    InMemoryOrderRepository,
    OrderRepository,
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
    WebhookSignatureError,
    assert_not_apple_iap,
    assert_stripe_entity_policy,
    verify_stripe_webhook_signature,
)
from .registry import (
    CapabilityRegistry,
    CommerceSwitches,
    LegalEntity,
    PRODUCT_CATEGORY_SWITCH,
    ProductType,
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


@dataclass
class CommerceServices:
    order_repo: OrderRepository = field(default_factory=InMemoryOrderRepository)
    ledger_service: LedgerService | None = None
    esim_adapters: Mapping[str, EsimSupplierAdapter] = field(default_factory=dict)
    hotel_adapters: Mapping[str, HotelSupplierAdapter] = field(default_factory=dict)
    transfer_adapters: Mapping[str, TransferSupplierAdapter] = field(default_factory=dict)
    logistics_adapters: Mapping[str, SfExpressAdapter] = field(default_factory=dict)
    stripe_client: StripeCheckoutClient | None = None
    click_recorder: ClickRecorder | None = None
    capability_registry: CapabilityRegistry = field(default_factory=CapabilityRegistry)
    env_provider: Callable[[], Mapping[str, str]] = field(default_factory=lambda: (lambda: os.environ))
    auth_verifier: Callable[[Request], CallerIdentity] | None = None
    rate_limiter: SlidingWindowRateLimiter = field(default_factory=SlidingWindowRateLimiter)
    quote_store: InMemoryQuoteStore = field(default_factory=InMemoryQuoteStore)
    webhook_events: InMemoryWebhookEventStore = field(default_factory=InMemoryWebhookEventStore)
    clock: Callable[[], datetime] = _utc_now
    webhook_clock_ts: Callable[[], int] | None = None
    sandbox_mode: bool = False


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
    declared_value_minor: int = Field(ge=0)
    currency: str = Field(default='CNY', min_length=3, max_length=3)
    sender_handover_note: str = Field(default='', max_length=300)
    remark: str = Field(default='', max_length=300)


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


def _reverse_order_commissions(
    ledger: LedgerService | None,
    *,
    order: CommerceOrder,
    refunded_minor: int,
    now: datetime,
) -> None:
    if ledger is None or refunded_minor <= 0 or order.gross_amount_minor <= 0:
        return
    entries = ledger.list_order_commissions(order.order_id, currency=order.currency)
    reversals_by_orig: dict[str, list[Any]] = {}
    for row in entries:
        if row.status == 'reversed' and row.adjustment_ref:
            reversals_by_orig.setdefault(row.adjustment_ref, []).append(row)

    is_full = refunded_minor >= order.gross_amount_minor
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
            quote_id = 'qe_' + secrets.token_hex(12)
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

        try:
            assert_not_apple_iap(body.payment_channel)
            clean_currency = validate_currency(body.currency)
            if body.payment_channel == 'stripe':
                assert_stripe_entity_policy(
                    body.legal_entity,
                    product_type='esim',
                    bundle_category='connectivity',
                )
        except (PaymentPolicyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if body.device_compatibility_acknowledged is not True:
            raise HTTPException(status_code=400, detail='device_compatibility_acknowledgement_required')

        # Idempotent replay for an already-created client_request_id succeeds even if sales paused later.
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
            payload = _serialize_order(existing)
            payload['idempotent_replay'] = True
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
            quote = offer.to_quote(legal_entity=body.legal_entity, quote_id='qe_' + secrets.token_hex(12))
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
        if created and order.mode == 'L3' and body.payment_channel == 'stripe' and services.stripe_client is not None:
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
                    payment_channel=body.payment_channel,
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

        response_body = _serialize_order(order)
        response_body['idempotent_replay'] = not created
        response_body['payment_intent'] = payment_intent_info
        return JSONResponse(status_code=201 if created else 200, content=response_body)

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

        if reconcile and order.fulfillment_status is OrderStatus.UNKNOWN and order.supplier_order_id:
            adapter = services.esim_adapters.get(order.supplier_id)
            if adapter is not None:
                try:
                    status_res = adapter.get_order_status(order.supplier_order_id)
                except EsimSupplierError:
                    status_res = None
                if status_res is not None:
                    ent = _merge_status_entitlement(order, status_res)
                    order = services.order_repo.reconcile_unknown_order(
                        order.order_id,
                        status_res.verdict,
                        supplier_order_id=status_res.supplier_order_id,
                        entitlement_payload=ent,
                        now=services.clock(),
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

        now = services.clock()
        adapter = services.esim_adapters.get(order.supplier_id)
        if order.fulfillment_status is OrderStatus.UNKNOWN:
            if not order.supplier_order_id or adapter is None:
                raise HTTPException(status_code=409, detail='unknown_order_reconcile_required')
            try:
                status_res = adapter.get_order_status(order.supplier_order_id)
            except EsimSupplierError as exc:
                raise HTTPException(status_code=502, detail='supplier_reconcile_failed') from exc
            if status_res.verdict == 'still_unknown':
                raise HTTPException(status_code=409, detail='unknown_order_reconcile_required')
            merged_ent = _merge_status_entitlement(order, status_res)
            order = services.order_repo.reconcile_unknown_order(
                order.order_id,
                status_res.verdict,
                supplier_order_id=status_res.supplier_order_id,
                entitlement_payload=merged_ent,
                now=now,
            )

        pre_refund_status = order.fulfillment_status
        requires_supplier_check = bool(
            order.supplier_order_id
            and not order.entitlement_payload.get('supplier_refund_confirmed')
        )
        if requires_supplier_check and adapter is None:
            raise HTTPException(status_code=503, detail='esim_supplier_not_configured')

        try:
            order = services.order_repo.transition_order(order.order_id, OrderStatus.REFUNDING, now=now)
        except InvalidStateTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        refunded_minor = order.gross_amount_minor
        credit_type = order.entitlement_payload.get('credit_type')
        supplier_refund_status: str | None = None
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
            if refund_res.status == 'cancelled':
                # Respect explicit 0 (never rewrite cancelled 0 into gross_amount_minor).
                refunded_minor = refund_res.refunded_amount_minor
                supplier_refund_confirmed = True
            elif refund_res.status == 'refunded':
                if refund_res.refunded_amount_minor < 0 or refund_res.refunded_amount_minor > order.gross_amount_minor:
                    raise HTTPException(status_code=502, detail='invalid_supplier_refund_amount')
                if refund_res.refunded_amount_minor == 0 and order.gross_amount_minor > 0:
                    payload = _serialize_order(order)
                    payload['supplier_refund_status'] = 'pending_amount'
                    payload['refund_reason'] = refund_res.reason or 'supplier_refund_amount_pending'
                    return JSONResponse(status_code=202, content=payload)
                refunded_minor = refund_res.refunded_amount_minor
                supplier_refund_confirmed = True
            else:
                raise HTTPException(status_code=502, detail='invalid_supplier_refund_status')

        target = (
            OrderStatus.PARTIALLY_REFUNDED
            if 0 < refunded_minor < order.gross_amount_minor
            else OrderStatus.REFUNDED
        )
        ent = dict(order.entitlement_payload)
        if credit_type:
            ent['refund_credit_type'] = credit_type
        if clean_reason is not None:
            ent['refund_reason'] = clean_reason
        if supplier_refund_status is not None:
            ent['supplier_refund_status'] = supplier_refund_status
        if supplier_refund_confirmed and target is OrderStatus.REFUNDED:
            ent['supplier_refund_confirmed'] = True
            ent['supplier_refunded_amount_minor'] = refunded_minor
        ent['refunded_amount_minor'] = refunded_minor
        order = services.order_repo.transition_order(order.order_id, target, entitlement_payload=ent, now=now)
        _reverse_order_commissions(services.ledger_service, order=order, refunded_minor=refunded_minor, now=now)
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
            quote_id = 'qh_' + secrets.token_hex(12)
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
            quote_id = 'qt_' + secrets.token_hex(12)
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
            click_id = 'ac_' + secrets.token_hex(16)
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

        if not event.order_id:
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': 'ignored_no_order_id', 'event_id': event.event_id})

        order = services.order_repo.get_order(event.order_id)
        if order is None:
            raise HTTPException(status_code=404, detail='order_not_found')

        if order.legal_entity != legal_entity:
            raise HTTPException(status_code=400, detail='webhook_entity_mismatch')
        expected_pi_id = str(order.entitlement_payload.get('payment_intent_id') or '').strip()
        if expected_pi_id and event.payment_intent_id != expected_pi_id:
            raise HTTPException(status_code=400, detail='webhook_payment_intent_mismatch')
        stored_offer_id = str(order.entitlement_payload.get('offer_id') or '').strip()
        if event.offer_id and stored_offer_id and event.offer_id != stored_offer_id:
            raise HTTPException(status_code=400, detail='webhook_offer_mismatch')
        if event.event_type == 'payment_intent.succeeded':
            if event.amount_minor is None or event.amount_minor != order.gross_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            if event.currency is None or event.currency != order.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')
        else:
            if event.amount_minor is not None and event.amount_minor != order.gross_amount_minor:
                raise HTTPException(status_code=400, detail='webhook_amount_mismatch')
            if event.currency is not None and event.currency != order.currency:
                raise HTTPException(status_code=400, detail='webhook_currency_mismatch')

        now = services.clock()
        if event.event_type == 'payment_intent.payment_failed':
            if order.fulfillment_status is OrderStatus.PAYMENT_PENDING:
                order = services.order_repo.transition_order(order.order_id, OrderStatus.FAILED, now=now)
            services.webhook_events.mark_processed(dedup_key)
            return JSONResponse(status_code=200, content={'status': order.fulfillment_status.value, 'order_id': order.order_id})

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
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(
                    status_code=200,
                    content={
                        'status': 'UNKNOWN',
                        'order_id': order.order_id,
                        'supplier_order_id': order.supplier_order_id,
                    },
                )
            except (SupplierInsufficientBalanceError, SupplierActivationFailedError, SupplierOfferNotFoundError):
                order = services.order_repo.transition_order(order.order_id, OrderStatus.FAILED, now=now)
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(status_code=200, content={'status': 'FAILED', 'order_id': order.order_id})
            except EsimSupplierError:
                order = services.order_repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=now)
                services.webhook_events.mark_processed(dedup_key)
                return JSONResponse(status_code=200, content={'status': 'UNKNOWN', 'order_id': order.order_id})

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


def create_commerce_app(services: CommerceServices) -> FastAPI:
    """Create a standalone FastAPI app hosting the ADR-0018 commerce HTTP layer."""
    app = FastAPI(title='G2C Commerce API', docs_url=None, redoc_url=None, openapi_url=None)
    register_commerce_routes(app, services)
    return app
