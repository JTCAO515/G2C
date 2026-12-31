"""Dual-channel Web Checkout orchestrator (Airwallex HK USD primary + Stripe HK/US fallback).

Supports:
  - `china_ready_starter_pack` ($34.99): transparently split per ADR-0018 §4.3 into
      1) 15-Day 10GB China Roaming eSIM ($19.99, physical/telecom service — provisioned via order_repo + esim_adapter)
      2) 14-Day Explorer Trip Pass ($15.00, web cross-platform digital pass)
  - Individual Trip Pass SKUs (`pass_sprint_7d` .. `pass_business_annual`, $11.99 .. $59.99)
    acquired directly on `go2china.space/checkout`

Fail-closed invariants:
  - Controlled by `CJ_COMMERCE_ENABLED=on`, `CJ_COMMERCE_WEB_CHECKOUT_ENABLED=on`, and
    `CJ_COMMERCE_NEW_SALES_PAUSED != on`.
  - For `china_ready_starter_pack`, ALSO requires `CJ_COMMERCE_ESIM_ENABLED=on`, `esim_access`
    supplier enabled, capability allowed for `web_checkout`, and a live `esim_adapter` + `order_repo`
    so Go2China NEVER collects $34.99 without fulfilling the eSIM line item!
  - Channel credentials come strictly from environment variables (Airwallex HK, Stripe HK, Stripe US).
    Placeholder or malformed keys fail closed with `WebCheckoutNotConfiguredError` (HTTP 503).
  - Never uses Apple IAP, never mixes Apple IAP with external channels, and respects US_NM CST/SOT guard.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
import threading
from typing import Any, Callable, Iterator, Literal, Mapping, Protocol

from .coupons import CouponEngineProtocol, MemberCouponEngine, PostgresMemberCouponEngine
from .disclosure import Quote, build_disclosure_snapshot, split_checkout_cart
from .handoff_token import IssuedHandoffToken, WebToAppHandoffStore
from .orders.pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .orders.repository import CreateOrderCommand, OrderRepository
from .orders.state_machine import OrderStatus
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
from .registry import CapabilityRegistry, CommerceSwitches, LegalEntity
from .suppliers.esim.base import (
    DEFAULT_ESIM_COMPATIBILITY,
    EsimSupplierAdapter,
    EsimSupplierError,
    SupplierActivationFailedError,
    SupplierInsufficientBalanceError,
    SupplierOfferNotFoundError,
    SupplierTimeoutUnknownError,
)
from .trip_pass import (
    InMemoryTripPassStore,
    PostgresTripPassStore,
    TRIP_PASS_BY_SKU_ID,
    TripPassStore,
)

WebPaymentRail = Literal['airwallex_hk', 'stripe_hk', 'stripe_us']
WebCheckoutStatus = Literal['created', 'payment_pending', 'confirmed', 'failed', 'refunded']

STARTER_PACK_SKU_ID = 'china_ready_starter_pack'
STARTER_PACK_ESIM_OFFER_ID = 'esim_cn_15d_10gb_hksg'
STARTER_PACK_ESIM_MINOR = 1999       # $19.99 USD — 15-Day 10GB eSIM (HK/SG exit)
STARTER_PACK_PASS_MINOR = 1500       # $15.00 USD — 14-Day Explorer Pass web bundle rate (save $4.99)
STARTER_PACK_TOTAL_MINOR = STARTER_PACK_ESIM_MINOR + STARTER_PACK_PASS_MINOR  # $34.99 USD

_PLACEHOLDER_KEY_RE = re.compile(
    r'(?i)(?:placeholder|changeme|replace|example|todo|tbd|dummy|fake_secret|<[^>]+>)'
)
_STRIPE_SECRET_PREFIX_RE = re.compile(r'^(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{8,}$')


class WebCheckoutNotConfiguredError(PaymentNotConfiguredError):
    """Raised fail-closed when web checkout switch is off or no payment rail has valid credentials."""


class WebCheckoutValidationError(ValueError):
    """Raised when a web checkout request has invalid SKU, missing eSIM consent, or rail mismatch."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_stripe_key_configured(env: Mapping[str, str], env_name: str) -> bool:
    raw = (env.get(env_name) or '').strip()
    if not raw or not _STRIPE_SECRET_PREFIX_RE.fullmatch(raw):
        return False
    return not bool(_PLACEHOLDER_KEY_RE.search(raw))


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
    esim_order_id: str | None = None
    esim_fulfillment_status: str | None = None
    coupon_ids: tuple[str, ...] = ()
    applied_coupon_id: str | None = None
    created_at: datetime = field(default_factory=_utc_now)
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
            'esim_order_id': self.esim_order_id,
            'esim_fulfillment_status': self.esim_fulfillment_status,
            'unlocked_coupon_ids': list(self.coupon_ids),
            'applied_coupon_id': self.applied_coupon_id,
            'created_at': self.created_at.isoformat(),
            'confirmed_at': self.confirmed_at.isoformat() if self.confirmed_at else None,
        }


class WebCheckoutSessionStore(Protocol):
    is_persistent: bool

    def get_by_request_id(self, user_id: str, client_request_id: str) -> WebCheckoutSession | None: ...
    def insert_session(self, session: WebCheckoutSession) -> tuple[WebCheckoutSession, bool]: ...
    def get_by_session_id(
        self,
        session_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None: ...
    def get_by_payment_intent_id(
        self,
        payment_intent_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None: ...
    def update_session(self, session: WebCheckoutSession) -> WebCheckoutSession: ...


class InMemoryWebCheckoutSessionStore:
    """Thread-safe in-memory Web Checkout session store for offline unit tests."""

    is_persistent: bool = False

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, WebCheckoutSession] = {}
        self._by_req_id: dict[tuple[str, str], str] = {}
        self._by_pi: dict[str, str] = {}

    def get_by_request_id(self, user_id: str, client_request_id: str) -> WebCheckoutSession | None:
        with self._lock:
            sid = self._by_req_id.get((user_id, client_request_id))
            return None if sid is None else self._sessions.get(sid)

    def insert_session(self, session: WebCheckoutSession) -> tuple[WebCheckoutSession, bool]:
        req_key = (session.user_id, session.client_request_id)
        with self._lock:
            existing_id = self._by_req_id.get(req_key)
            if existing_id is not None:
                return self._sessions[existing_id], False
            self._sessions[session.session_id] = session
            self._by_req_id[req_key] = session.session_id
            self._by_pi[session.payment_intent_id] = session.session_id
            return session, True

    def get_by_session_id(
        self,
        session_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None:
        with self._lock:
            session = self._sessions.get((session_id or '').strip())
            if session is None:
                return None
            if caller_user_id is not None and session.user_id != caller_user_id:
                return None
            return session

    def get_by_payment_intent_id(
        self,
        payment_intent_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None:
        with self._lock:
            sid = self._by_pi.get((payment_intent_id or '').strip())
            if sid is None:
                return None
            session = self._sessions.get(sid)
            if session is None:
                return None
            if caller_user_id is not None and session.user_id != caller_user_id:
                return None
            return session

    def update_session(self, session: WebCheckoutSession) -> WebCheckoutSession:
        with self._lock:
            self._sessions[session.session_id] = session
            return session


_WEB_CHECKOUT_SELECT_COLS = (
    'session_id, client_request_id, user_id, sku_id, payment_rail, legal_entity, '
    'payment_intent_id, client_secret, gross_amount_minor, discount_minor, net_amount_minor, '
    'currency, native_usd_settlement, line_items_json, split_reasons, status, '
    'esim_compatibility_acknowledged, entitlement_id, esim_order_id, esim_fulfillment_status, '
    'coupon_ids, applied_coupon_id, created_at, confirmed_at'
)
_WEB_CHECKOUT_INSERT_COLS = _WEB_CHECKOUT_SELECT_COLS + ', updated_at'


def _serialize_line_items(items: tuple[WebCheckoutLineItem, ...]) -> str:
    return json.dumps([
        {
            'item_code': li.item_code,
            'title_en': li.title_en,
            'title_zh': li.title_zh,
            'category': li.category,
            'amount_minor': li.amount_minor,
            'currency': li.currency,
            'seller_name': li.seller_name,
            'mor_entity': li.mor_entity,
            'legal_entity': li.legal_entity,
            'apple_policy_basis': li.apple_policy_basis,
        }
        for li in items
    ])


def _deserialize_line_items(raw: Any) -> tuple[WebCheckoutLineItem, ...]:
    if not raw:
        return ()
    data = json.loads(raw) if isinstance(raw, str) else raw
    return tuple(
        WebCheckoutLineItem(
            item_code=str(item['item_code']),
            title_en=str(item['title_en']),
            title_zh=str(item['title_zh']),
            category=item['category'],
            amount_minor=int(item['amount_minor']),
            currency=str(item['currency']),
            seller_name=str(item['seller_name']),
            mor_entity=str(item['mor_entity']),
            legal_entity=item['legal_entity'],
            apple_policy_basis=str(item['apple_policy_basis']),
        )
        for item in data
    )


def _row_to_web_checkout(row: tuple[Any, ...]) -> WebCheckoutSession:
    return WebCheckoutSession(
        session_id=row[0],
        client_request_id=row[1],
        user_id=row[2],
        sku_id=row[3],
        payment_rail=row[4],
        legal_entity=row[5],
        payment_intent_id=row[6],
        client_secret=row[7],
        gross_amount_minor=int(row[8]),
        discount_minor=int(row[9]),
        net_amount_minor=int(row[10]),
        currency=row[11],
        native_usd_settlement=bool(row[12]),
        line_items=_deserialize_line_items(row[13]),
        split_reasons=tuple(row[14] or ()),
        status=row[15],
        esim_compatibility_acknowledged=bool(row[16]),
        entitlement_id=row[17],
        esim_order_id=row[18],
        esim_fulfillment_status=row[19],
        coupon_ids=tuple(row[20] or ()),
        applied_coupon_id=row[21],
        created_at=row[22],
        confirmed_at=row[23],
    )


class PostgresWebCheckoutSessionStore:
    """PostgreSQL 17 persistent Web Checkout session store (migration 0088, FORCE RLS).

    Uses strictly non-superuser `cj_m1_runtime` connections for both user-scoped CRUD and
    verified payment webhook exact-key lookups (`cj.webhook_lookup_mode = 'verified_payment_webhook'`).
    """

    is_persistent: bool = True

    def __init__(
        self,
        conn: Any = None,
        *,
        connect_scoped: Callable[[str], Any] | None = None,
        connect_runtime: Callable[[], Any] | None = None,
        connect_webhook: Callable[[], Any] | None = None,
    ) -> None:
        if conn is None and connect_scoped is None:
            raise ValueError('PostgresWebCheckoutSessionStore requires either conn or connect_scoped')
        self._conn = conn
        self._connect_scoped = connect_scoped
        self._connect_runtime = connect_runtime
        self._connect_webhook = connect_webhook

    @contextmanager
    def _connection(self, scope: str | None) -> Iterator[Any]:
        if self._conn is not None:
            yield self._conn
            return
        if scope is not None and self._connect_scoped is not None:
            with self._connect_scoped(scope) as conn:
                conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
                yield conn
            return
        if self._connect_runtime is not None:
            with self._connect_runtime() as conn:
                yield conn
            return
        if self._connect_webhook is not None:
            with self._connect_webhook() as conn:
                yield conn
            return
        raise ValueError('scope or connect_runtime is required for PostgresWebCheckoutSessionStore operation')

    @contextmanager
    def scoped_transaction(self, scope: str) -> Iterator[Any]:
        """Yield a single ACID transaction connection scoped to `scope` (for atomic multi-table commits)."""
        if self._conn is not None:
            with self._conn.transaction():
                self._conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
                yield self._conn
            return
        assert self._connect_scoped is not None
        with self._connect_scoped(scope) as conn:
            conn.execute("SELECT pg_catalog.set_config('cj.message_scope', %s, true)", (scope,))
            yield conn

    @contextmanager
    def _webhook_lookup_connection(
        self,
        *,
        session_id: str | None = None,
        payment_intent_id: str | None = None,
    ) -> Iterator[Any]:
        """Run exact-key webhook lookup under `cj_m1_runtime` RLS without any BYPASSRLS role."""
        clean_sid = (session_id or '').strip()
        clean_pi = (payment_intent_id or '').strip()
        if self._conn is not None:
            with self._conn.cursor() as cur:
                cur.execute("SELECT COALESCE(pg_catalog.current_setting('cj.message_scope', true), '')")
                prev_scope = cur.fetchone()[0]
                cur.execute(
                    "SELECT "
                    "pg_catalog.set_config('cj.message_scope', '', true), "
                    "pg_catalog.set_config('cj.webhook_lookup_mode', 'verified_payment_webhook', true), "
                    "pg_catalog.set_config('cj.webhook_session_id', %s, true), "
                    "pg_catalog.set_config('cj.webhook_payment_intent_id', %s, true)",
                    (clean_sid, clean_pi),
                )
            try:
                yield self._conn
            finally:
                with self._conn.cursor() as cur:
                    cur.execute(
                        "SELECT "
                        "pg_catalog.set_config('cj.message_scope', %s, true), "
                        "pg_catalog.set_config('cj.webhook_lookup_mode', '', true), "
                        "pg_catalog.set_config('cj.webhook_session_id', '', true), "
                        "pg_catalog.set_config('cj.webhook_payment_intent_id', '', true)",
                        (prev_scope,),
                    )
            return

        if self._connect_runtime is not None:
            ctx = self._connect_runtime()
        elif self._connect_webhook is not None:
            ctx = self._connect_webhook()
        else:
            assert self._connect_scoped is not None
            ctx = self._connect_scoped('')

        with ctx as conn:
            conn.execute(
                "SELECT "
                "pg_catalog.set_config('cj.message_scope', '', true), "
                "pg_catalog.set_config('cj.webhook_lookup_mode', 'verified_payment_webhook', true), "
                "pg_catalog.set_config('cj.webhook_session_id', %s, true), "
                "pg_catalog.set_config('cj.webhook_payment_intent_id', %s, true)",
                (clean_sid, clean_pi),
            )
            yield conn

    def get_by_request_id(self, user_id: str, client_request_id: str) -> WebCheckoutSession | None:
        with self._connection(user_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_WEB_CHECKOUT_SELECT_COLS} FROM public.cj_commerce_web_checkouts '
                    'WHERE user_id = %s AND client_request_id = %s AND erased_at IS NULL',
                    (user_id, client_request_id),
                )
                row = cur.fetchone()
        return None if row is None else _row_to_web_checkout(row)

    def insert_session(self, session: WebCheckoutSession) -> tuple[WebCheckoutSession, bool]:
        with self._connection(session.user_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'INSERT INTO public.cj_commerce_web_checkouts ({_WEB_CHECKOUT_INSERT_COLS}) VALUES ('
                    '%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, '
                    '%s, %s, %s, %s, %s, %s, %s, %s, %s'
                    ') ON CONFLICT DO NOTHING '
                    f'RETURNING {_WEB_CHECKOUT_SELECT_COLS}',
                    (
                        session.session_id,
                        session.client_request_id,
                        session.user_id,
                        session.sku_id,
                        session.payment_rail,
                        session.legal_entity,
                        session.payment_intent_id,
                        session.client_secret,
                        session.gross_amount_minor,
                        session.discount_minor,
                        session.net_amount_minor,
                        session.currency,
                        session.native_usd_settlement,
                        _serialize_line_items(session.line_items),
                        list(session.split_reasons),
                        session.status,
                        session.esim_compatibility_acknowledged,
                        session.entitlement_id,
                        session.esim_order_id,
                        session.esim_fulfillment_status,
                        list(session.coupon_ids),
                        session.applied_coupon_id,
                        session.created_at,
                        session.confirmed_at,
                        session.created_at,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is not None:
                    return _row_to_web_checkout(inserted), True
                cur.execute(
                    f'SELECT {_WEB_CHECKOUT_SELECT_COLS} FROM public.cj_commerce_web_checkouts '
                    'WHERE user_id = %s AND client_request_id = %s AND erased_at IS NULL',
                    (session.user_id, session.client_request_id),
                )
                existing_row = cur.fetchone()
        if existing_row is None:
            raise WebCheckoutValidationError('checkout session conflict (payment_intent_id or request_id)')
        return _row_to_web_checkout(existing_row), False

    def get_by_session_id(
        self,
        session_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None:
        clean_sid = (session_id or '').strip()
        if not clean_sid:
            return None
        ctx = (
            self._connection(caller_user_id)
            if caller_user_id is not None
            else self._webhook_lookup_connection(session_id=clean_sid)
        )
        with ctx as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_WEB_CHECKOUT_SELECT_COLS} FROM public.cj_commerce_web_checkouts '
                    'WHERE session_id = %s AND erased_at IS NULL',
                    (clean_sid,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        sess = _row_to_web_checkout(row)
        if caller_user_id is not None and sess.user_id != caller_user_id:
            return None
        return sess

    def get_by_payment_intent_id(
        self,
        payment_intent_id: str,
        *,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None:
        clean_pi = (payment_intent_id or '').strip()
        if not clean_pi:
            return None
        ctx = (
            self._connection(caller_user_id)
            if caller_user_id is not None
            else self._webhook_lookup_connection(payment_intent_id=clean_pi)
        )
        with ctx as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT {_WEB_CHECKOUT_SELECT_COLS} FROM public.cj_commerce_web_checkouts '
                    'WHERE payment_intent_id = %s AND erased_at IS NULL',
                    (clean_pi,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        sess = _row_to_web_checkout(row)
        if caller_user_id is not None and sess.user_id != caller_user_id:
            return None
        return sess

    @staticmethod
    def lock_session_on_conn(conn: Any, session_id: str) -> WebCheckoutSession | None:
        with conn.cursor() as cur:
            cur.execute(
                f'SELECT {_WEB_CHECKOUT_SELECT_COLS} FROM public.cj_commerce_web_checkouts '
                'WHERE session_id = %s AND erased_at IS NULL FOR UPDATE',
                (session_id,),
            )
            row = cur.fetchone()
        return None if row is None else _row_to_web_checkout(row)

    @staticmethod
    def update_session_on_conn(
        conn: Any,
        session: WebCheckoutSession,
        *,
        now: datetime | None = None,
    ) -> WebCheckoutSession:
        stamp = _utc_now() if now is None else now
        with conn.cursor() as cur:
            cur.execute(
                'UPDATE public.cj_commerce_web_checkouts '
                'SET status = %s, entitlement_id = %s, esim_order_id = %s, '
                'esim_fulfillment_status = %s, coupon_ids = %s, applied_coupon_id = %s, '
                'confirmed_at = %s, updated_at = %s '
                f'WHERE session_id = %s RETURNING {_WEB_CHECKOUT_SELECT_COLS}',
                (
                    session.status,
                    session.entitlement_id,
                    session.esim_order_id,
                    session.esim_fulfillment_status,
                    list(session.coupon_ids),
                    session.applied_coupon_id,
                    session.confirmed_at,
                    stamp,
                    session.session_id,
                ),
            )
            row = cur.fetchone()
        if row is None:
            raise LookupError('web checkout session not found')
        return _row_to_web_checkout(row)

    def update_session(self, session: WebCheckoutSession) -> WebCheckoutSession:
        stamp = _utc_now()
        with self._connection(session.user_id) as conn:
            locked = self.lock_session_on_conn(conn, session.session_id)
            if locked is None:
                raise LookupError('web checkout session not found')
            return self.update_session_on_conn(conn, session, now=stamp)


class WebCheckoutService:
    """Orchestrates fail-closed dual-channel Web Checkout, eSIM fulfillment, Pass activation, and QR handoff."""

    def __init__(
        self,
        *,
        trip_pass_store: TripPassStore,
        coupon_engine: CouponEngineProtocol,
        handoff_store: WebToAppHandoffStore,
        session_store: WebCheckoutSessionStore | None = None,
        voice_wallet_port: Any | None = None,
        airwallex_client: AirwallexHKCheckoutClient | None = None,
        stripe_client: StripeCheckoutClient | None = None,
        order_repo: OrderRepository | None = None,
        esim_adapters: Mapping[str, EsimSupplierAdapter] | None = None,
        capability_registry: CapabilityRegistry | None = None,
        manual_followup_queue: Any | None = None,
    ) -> None:
        self._trip_pass_store = trip_pass_store
        self._coupon_engine = coupon_engine
        self._handoff_store = handoff_store
        self._session_store: WebCheckoutSessionStore = (
            session_store if session_store is not None else InMemoryWebCheckoutSessionStore()
        )
        self._voice_wallet_port = voice_wallet_port
        self._airwallex_client = airwallex_client
        self._stripe_client = stripe_client
        self._order_repo = order_repo
        self._esim_adapters = dict(esim_adapters) if esim_adapters else {}
        self._capability_registry = capability_registry or CapabilityRegistry()
        self._manual_followup_queue = manual_followup_queue
        self._lock = threading.RLock()
        self._in_flight_req_keys: set[tuple[str, str]] = set()
        self._confirming_sessions: set[str] = set()

    @property
    def is_persistent(self) -> bool:
        voice_ok = (
            True
            if self._voice_wallet_port is None
            else bool(getattr(self._voice_wallet_port, 'is_persistent', False))
        )
        return bool(
            getattr(self._session_store, 'is_persistent', False)
            and getattr(self._trip_pass_store, 'is_persistent', False)
            and getattr(self._coupon_engine, 'is_persistent', False)
            and voice_ok
        )

    def _can_use_pg_atomic_tx(self) -> bool:
        if not (
            isinstance(self._session_store, PostgresWebCheckoutSessionStore)
            and isinstance(self._trip_pass_store, PostgresTripPassStore)
            and isinstance(self._coupon_engine, PostgresMemberCouponEngine)
        ):
            return False
        if self._voice_wallet_port is None:
            return True
        from ..voice_wallet import PostgresVoiceWalletService
        return isinstance(self._voice_wallet_port, PostgresVoiceWalletService)

    def _starter_pack_esim_ready(
        self,
        *,
        legal_entity: LegalEntity,
        switches: CommerceSwitches,
    ) -> bool:
        if self._order_repo is None:
            return False
        if 'esim_access' not in self._esim_adapters:
            return False
        return self._capability_registry.is_action_allowed(
            'esim_access',
            'esim',
            'web_checkout',
            legal_entity,
            'book',
            switches=switches,
            has_existing_order=False,
        )

    def public_rail_status(self, *, env: Mapping[str, str] | None = None) -> dict[str, Any]:
        source = os.environ if env is None else env
        switches = CommerceSwitches.from_env(source)
        web_switch_on = switches.enabled and (not switches.new_sales_paused) and switches.web_checkout_enabled
        rails = available_web_payment_rails(source) if web_switch_on else ()
        primary = rails[0] if rails else None
        primary_entity: LegalEntity = 'US_NM' if primary == 'stripe_us' else 'HK'
        starter_esim_ready = bool(
            web_switch_on and primary is not None and self._starter_pack_esim_ready(
                legal_entity=primary_entity,
                switches=switches,
            )
        )
        return {
            'checkout_enabled': bool(web_switch_on and rails),
            'web_checkout_switch_on': web_switch_on,
            'configured_rails': list(rails),
            'primary_rail': primary,
            'starter_pack_esim_ready': starter_esim_ready,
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
        assert_no_sensitive_data({'client_request_id': clean_req, 'sku': clean_sku}, context='web_checkout.create')

        rail, legal_entity = select_web_payment_rail(preferred_rail=preferred_rail, env=source)
        stamp = _utc_now() if now is None else now
        seller_label = 'Go2China Hong Kong Limited (HK)' if legal_entity == 'HK' else 'Go2China US LLC (US_NM)'
        mor_label = f'G2C_{legal_entity}'

        req_key = (clean_user, clean_req)
        with self._lock:
            existing = self._session_store.get_by_request_id(clean_user, clean_req)
            if existing is not None:
                if existing.sku_id != clean_sku or existing.payment_rail != rail:
                    raise WebCheckoutValidationError('client_request_id already bound to another checkout session')
                return existing, False
            if req_key in self._in_flight_req_keys:
                raise WebCheckoutValidationError('checkout session creation already in progress for client_request_id')
            self._in_flight_req_keys.add(req_key)

        try:
            line_items: list[WebCheckoutLineItem] = []
            split_reasons: tuple[str, ...] = ()
            if clean_sku == STARTER_PACK_SKU_ID:
                if not esim_compatibility_acknowledged:
                    raise WebCheckoutValidationError(
                        'device compatibility acknowledgement is required for China Ready Starter Pack (includes eSIM)'
                    )
                # P0-2: Never collect $34.99 for Starter Pack unless physical eSIM supplier & switch are ready!
                if not self._starter_pack_esim_ready(legal_entity=legal_entity, switches=switches):
                    raise WebCheckoutNotConfiguredError(
                        'starter_pack_esim_supplier_unavailable: eSIM switch/supplier must be active before collecting $34.99'
                    )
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
                    product_type='trip_pass',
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
            # P1-3: Namespace upstream idempotency keys by user_id hash to prevent cross-account collisions.
            user_hash = hashlib.sha256(clean_user.encode('utf-8')).hexdigest()[:16]
            if rail == 'airwallex_hk':
                awx = self._airwallex_client or AirwallexHKCheckoutClient(env=source)
                pi = awx.create_payment_intent(
                    legal_entity='HK',
                    amount_minor=gross_minor,
                    currency='USD',
                    merchant_order_id=session_id,
                    request_id=f'awx:{user_hash}:{clean_req}',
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
                    client_request_id=f'wc:{user_hash}:{clean_req}',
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
            stored, created = self._session_store.insert_session(session)
            if not created and (stored.sku_id != clean_sku or stored.payment_rail != rail):
                raise WebCheckoutValidationError('client_request_id already bound to another checkout session')
            return stored, created
        finally:
            with self._lock:
                self._in_flight_req_keys.discard(req_key)

    def lookup_session(
        self,
        *,
        session_id: str | None = None,
        payment_intent_id: str | None = None,
        caller_user_id: str | None = None,
    ) -> WebCheckoutSession | None:
        if session_id:
            found = self._session_store.get_by_session_id(session_id.strip(), caller_user_id=caller_user_id)
            if found is not None:
                return found
        if payment_intent_id:
            return self._session_store.get_by_payment_intent_id(
                payment_intent_id.strip(),
                caller_user_id=caller_user_id,
            )
        return None

    def _provision_starter_pack_esim(
        self,
        session: WebCheckoutSession,
        *,
        now: datetime,
    ) -> tuple[str | None, str | None]:
        if session.sku_id != STARTER_PACK_SKU_ID:
            return None, None
        if self._order_repo is None:
            raise WebCheckoutNotConfiguredError('order_repo required for starter pack eSIM fulfillment')

        esim_client_req = f'starter_esim:{session.session_id}'
        existing = self._order_repo.get_by_client_request_id(esim_client_req)
        if existing is not None:
            return existing.order_id, existing.fulfillment_status.value

        q = Quote(
            quote_id=generate_safe_opaque_id('qe', 12),
            supplier_id='esim_access',
            mor_entity=f'G2C_{session.legal_entity}',
            seller_name='Go2China Hong Kong Limited (HK)' if session.legal_entity == 'HK' else 'Go2China US LLC (US_NM)',
            legal_entity=session.legal_entity,
            mode='L3',
            product_type='esim',
            bundle_category='connectivity',
            amount_minor=STARTER_PACK_ESIM_MINOR,
            taxes_and_fees_minor=0,
            currency=session.currency,
            quoted_at=now,
            expires_at=now + timedelta(minutes=30),
            cancellation_summary='Full refund before eSIM profile installation.',
        )
        disclosure = build_disclosure_snapshot(q, now=now)
        order, _ = self._order_repo.create_order(
            CreateOrderCommand(
                client_request_id=esim_client_req,
                user_id=session.user_id,
                subject=None,
                legal_entity=session.legal_entity,
                mode='L3',
                mor_entity=q.mor_entity,
                supplier_id='esim_access',
                product_type='esim',
                gross_amount_minor=STARTER_PACK_ESIM_MINOR,
                currency=session.currency,
                disclosure_snapshot=disclosure,
                entitlement_payload={
                    'starter_pack_session_id': session.session_id,
                    'payment_intent_id': session.payment_intent_id,
                    'offer_id': STARTER_PACK_ESIM_OFFER_ID,
                    'device_compatibility_acknowledged': session.esim_compatibility_acknowledged,
                    'device_compatibility': DEFAULT_ESIM_COMPATIBILITY.to_dict(),
                },
            ),
            now=now,
        )
        order = self._order_repo.transition_order(order.order_id, OrderStatus.PAYMENT_PENDING, now=now)
        order = self._order_repo.transition_order(order.order_id, OrderStatus.PAID, now=now)
        order = self._order_repo.attempt_booking(order.order_id, now=now)

        def _enqueue_manual_followup(failed_order: Any, *, reason: str) -> tuple[str, str]:
            if self._manual_followup_queue is not None:
                ticket = self._manual_followup_queue.enqueue(
                    order_id=failed_order.order_id,
                    platform_reference=esim_client_req,
                    supplier_id='esim_access',
                    legal_entity=session.legal_entity,
                    reason=reason,
                    now=now,
                )
                updated_ent = dict(failed_order.entitlement_payload)
                updated_ent['manual_followup_ticket_id'] = ticket.ticket_id
                updated_ent['manual_followup_queued_at'] = now.astimezone(timezone.utc).isoformat()
                self._order_repo.update_entitlement_payload(failed_order.order_id, updated_ent, now=now)
            return failed_order.order_id, 'manual_followup'

        adapter = self._esim_adapters.get('esim_access')
        if adapter is None:
            order = self._order_repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=now)
            return _enqueue_manual_followup(order, reason='starter_pack_esim_adapter_missing')

        try:
            prov = adapter.provision_order(
                order.order_id,
                STARTER_PACK_ESIM_OFFER_ID,
                idempotency_key=esim_client_req,
            )
        except SupplierTimeoutUnknownError as exc:
            order = self._order_repo.transition_order(
                order.order_id,
                OrderStatus.UNKNOWN,
                supplier_order_id=exc.supplier_order_id,
                now=now,
            )
            return _enqueue_manual_followup(order, reason='starter_pack_esim_timeout_unknown')
        except (SupplierInsufficientBalanceError, SupplierActivationFailedError, SupplierOfferNotFoundError) as exc:
            order = self._order_repo.transition_order(order.order_id, OrderStatus.FAILED, now=now)
            return _enqueue_manual_followup(order, reason=f'starter_pack_esim_failed:{type(exc).__name__}')
        except EsimSupplierError:
            order = self._order_repo.transition_order(order.order_id, OrderStatus.UNKNOWN, now=now)
            return _enqueue_manual_followup(order, reason='starter_pack_esim_supplier_error')

        ent = dict(order.entitlement_payload)
        ent.update(prov.to_entitlement_payload())
        target = (
            OrderStatus.CONFIRMED
            if prov.status == 'confirmed'
            else (OrderStatus.FAILED if prov.status == 'failed' else OrderStatus.UNKNOWN)
        )
        order = self._order_repo.transition_order(
            order.order_id,
            target,
            supplier_order_id=prov.supplier_order_id,
            entitlement_payload=ent,
            now=now,
        )
        if target in (OrderStatus.FAILED, OrderStatus.UNKNOWN):
            return _enqueue_manual_followup(order, reason=f'starter_pack_esim_{target.value.lower()}')
        return order.order_id, order.fulfillment_status.value

    def confirm_payment(
        self,
        *,
        session_id: str | None = None,
        payment_intent_id: str | None = None,
        expected_amount_minor: int | None = None,
        expected_currency: str | None = None,
        expected_legal_entity: LegalEntity | None = None,
        now: datetime | None = None,
    ) -> WebCheckoutSession:
        """Verify payment amount/currency/PI/entity, provision Starter eSIM OUTSIDE lock, then commit Pass & coupons."""
        stamp = _utc_now() if now is None else now
        # Phase 1: Validate & claim in-flight confirmation under lock so external HTTP never blocks other sessions.
        with self._lock:
            session = self.lookup_session(session_id=session_id, payment_intent_id=payment_intent_id)
            if session is None:
                raise LookupError('web checkout session not found')
            if payment_intent_id is not None and payment_intent_id.strip() != session.payment_intent_id:
                raise WebCheckoutValidationError('webhook_payment_intent_mismatch')
            if expected_legal_entity is not None and expected_legal_entity != session.legal_entity:
                raise WebCheckoutValidationError('webhook_entity_mismatch')
            if expected_currency is not None and expected_currency.strip().upper() != session.currency:
                raise WebCheckoutValidationError('webhook_currency_mismatch')
            if expected_amount_minor is not None and expected_amount_minor != session.net_amount_minor:
                raise WebCheckoutValidationError('webhook_amount_mismatch')
            if session.status == 'confirmed':
                return session
            if session.status in ('failed', 'refunded'):
                raise WebCheckoutValidationError(f'cannot confirm session in status={session.status}')
            if session.session_id in self._confirming_sessions:
                raise WebCheckoutValidationError('session confirmation already in progress')
            self._confirming_sessions.add(session.session_id)

        try:
            # Phase 2: Perform external eSIM supplier provisioning OUTSIDE self._lock!
            esim_order_id, esim_status = self._provision_starter_pack_esim(session, now=stamp)

            # Phase 3: Commit entitlement, coupons, voice pass grant, and final session state atomically.
            if self._can_use_pg_atomic_tx():
                assert isinstance(self._session_store, PostgresWebCheckoutSessionStore)
                from ..voice_wallet import PostgresVoiceWalletService

                with self._session_store.scoped_transaction(session.user_id) as conn:
                    latest = self._session_store.lock_session_on_conn(conn, session.session_id)
                    if latest is None:
                        raise LookupError('web checkout session not found')
                    if latest.status in ('failed', 'refunded', 'confirmed'):
                        return latest
                    tx_pass = PostgresTripPassStore(conn)
                    tx_coupons = PostgresMemberCouponEngine(conn)
                    tx_voice = (
                        PostgresVoiceWalletService(conn)
                        if self._voice_wallet_port is not None
                        else None
                    )
                    pass_sku_id = 'pass_explorer_14d' if latest.sku_id == STARTER_PACK_SKU_ID else latest.sku_id
                    pass_gross = STARTER_PACK_PASS_MINOR if latest.sku_id == STARTER_PACK_SKU_ID else latest.net_amount_minor
                    entitlement, _ = tx_pass.activate_from_web_checkout(
                        user_id=latest.user_id,
                        sku_id=pass_sku_id,
                        checkout_session_id=latest.session_id,
                        legal_entity=latest.legal_entity,
                        gross_amount_minor=pass_gross,
                        currency=latest.currency,
                        activated_at=stamp,
                    )
                    coupons = tx_coupons.issue_for_entitlement(entitlement, now=stamp)
                    if tx_voice is not None:
                        tx_voice.grant_trip_pass_minutes(
                            account_id=latest.user_id,
                            sku_id=entitlement.sku_id,
                            entitlement_id=entitlement.entitlement_id,
                            expires_at=entitlement.expires_at,
                            now=stamp,
                        )
                    confirmed = replace(
                        latest,
                        status='confirmed',
                        entitlement_id=entitlement.entitlement_id,
                        esim_order_id=esim_order_id,
                        esim_fulfillment_status=esim_status,
                        coupon_ids=tuple(c.coupon_id for c in coupons),
                        confirmed_at=stamp,
                    )
                    return self._session_store.update_session_on_conn(conn, confirmed, now=stamp)

            with self._lock:
                latest = self._session_store.get_by_session_id(
                    session.session_id,
                    caller_user_id=session.user_id,
                ) or session
                if latest.status in ('failed', 'refunded'):
                    return latest
                if latest.status == 'confirmed':
                    return latest
                pass_sku_id = 'pass_explorer_14d' if latest.sku_id == STARTER_PACK_SKU_ID else latest.sku_id
                pass_gross = STARTER_PACK_PASS_MINOR if latest.sku_id == STARTER_PACK_SKU_ID else latest.net_amount_minor
                entitlement, _ = self._trip_pass_store.activate_from_web_checkout(
                    user_id=latest.user_id,
                    sku_id=pass_sku_id,
                    checkout_session_id=latest.session_id,
                    legal_entity=latest.legal_entity,
                    gross_amount_minor=pass_gross,
                    currency=latest.currency,
                    activated_at=stamp,
                )
                try:
                    coupons = self._coupon_engine.issue_for_entitlement(entitlement, now=stamp)
                    if self._voice_wallet_port is not None:
                        self._voice_wallet_port.grant_trip_pass_minutes(
                            account_id=latest.user_id,
                            sku_id=entitlement.sku_id,
                            entitlement_id=entitlement.entitlement_id,
                            expires_at=entitlement.expires_at,
                            now=stamp,
                        )
                    confirmed = replace(
                        latest,
                        status='confirmed',
                        entitlement_id=entitlement.entitlement_id,
                        esim_order_id=esim_order_id,
                        esim_fulfillment_status=esim_status,
                        coupon_ids=tuple(c.coupon_id for c in coupons),
                        confirmed_at=stamp,
                    )
                    return self._session_store.update_session(confirmed)
                except Exception:
                    # Compensating rollback for non-PG/mixed stores so failed session updates leave zero orphan benefits.
                    self._trip_pass_store.revoke(
                        entitlement.entitlement_id,
                        reason='confirm_rollback',
                        now=stamp,
                        owner_user_id=latest.user_id,
                    )
                    self._coupon_engine.void_unredeemed_for_entitlement(
                        entitlement.entitlement_id,
                        now=stamp,
                        caller_user_id=latest.user_id,
                    )
                    if self._voice_wallet_port is not None:
                        self._voice_wallet_port.revoke_trip_pass_minutes(
                            account_id=latest.user_id,
                            entitlement_id=entitlement.entitlement_id,
                            now=stamp,
                        )
                    raise
        finally:
            with self._lock:
                self._confirming_sessions.discard(session.session_id)

    def handle_refund_or_revocation(
        self,
        *,
        session_id: str | None = None,
        payment_intent_id: str | None = None,
        target_status: Literal['refunded', 'failed'] = 'refunded',
        reason: str = 'payment_refunded',
        now: datetime | None = None,
    ) -> WebCheckoutSession:
        """Revoke Pass entitlement, void unredeemed coupons, and reverse promo ledger on refund/cancel/dispute."""
        stamp = _utc_now() if now is None else now
        if self._can_use_pg_atomic_tx():
            assert isinstance(self._session_store, PostgresWebCheckoutSessionStore)
            from ..voice_wallet import PostgresVoiceWalletService

            session = self.lookup_session(session_id=session_id, payment_intent_id=payment_intent_id)
            if session is None:
                raise LookupError('web checkout session not found')
            with self._session_store.scoped_transaction(session.user_id) as conn:
                latest = self._session_store.lock_session_on_conn(conn, session.session_id)
                if latest is None:
                    raise LookupError('web checkout session not found')
                tx_pass = PostgresTripPassStore(conn)
                tx_coupons = PostgresMemberCouponEngine(conn)
                tx_voice = (
                    PostgresVoiceWalletService(conn)
                    if self._voice_wallet_port is not None
                    else None
                )
                if latest.entitlement_id:
                    tx_pass.revoke(
                        latest.entitlement_id,
                        reason=reason,
                        now=stamp,
                        owner_user_id=latest.user_id,
                    )
                    tx_coupons.void_unredeemed_for_entitlement(
                        latest.entitlement_id,
                        now=stamp,
                        caller_user_id=latest.user_id,
                    )
                    if tx_voice is not None:
                        tx_voice.revoke_trip_pass_minutes(
                            account_id=latest.user_id,
                            entitlement_id=latest.entitlement_id,
                            now=stamp,
                        )
                if latest.esim_order_id:
                    tx_coupons.reverse_redemptions_for_order(
                        latest.esim_order_id,
                        now=stamp,
                        caller_user_id=latest.user_id,
                    )
                tx_coupons.reverse_redemptions_for_order(
                    latest.session_id,
                    now=stamp,
                    caller_user_id=latest.user_id,
                )
                if latest.status in ('failed', 'refunded'):
                    return latest
                updated = replace(latest, status=target_status)
                return self._session_store.update_session_on_conn(conn, updated, now=stamp)

        with self._lock:
            session = self.lookup_session(session_id=session_id, payment_intent_id=payment_intent_id)
            if session is None:
                raise LookupError('web checkout session not found')
            if session.entitlement_id:
                self._trip_pass_store.revoke(
                    session.entitlement_id,
                    reason=reason,
                    now=stamp,
                    owner_user_id=session.user_id,
                )
                self._coupon_engine.void_unredeemed_for_entitlement(
                    session.entitlement_id,
                    now=stamp,
                    caller_user_id=session.user_id,
                )
                if self._voice_wallet_port is not None:
                    self._voice_wallet_port.revoke_trip_pass_minutes(
                        account_id=session.user_id,
                        entitlement_id=session.entitlement_id,
                        now=stamp,
                    )
            if session.esim_order_id:
                self._coupon_engine.reverse_redemptions_for_order(
                    session.esim_order_id,
                    now=stamp,
                    caller_user_id=session.user_id,
                )
            self._coupon_engine.reverse_redemptions_for_order(
                session.session_id,
                now=stamp,
                caller_user_id=session.user_id,
            )
            if session.status in ('failed', 'refunded'):
                return session
            updated = replace(session, status=target_status)
            return self._session_store.update_session(updated)

    def get_session(self, session_id: str, *, caller_user_id: str | None = None) -> WebCheckoutSession | None:
        return self._session_store.get_by_session_id((session_id or '').strip(), caller_user_id=caller_user_id)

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
        order_ids = (session.session_id, session.esim_order_id) if session.esim_order_id else (session.session_id,)
        return self._handoff_store.issue(
            owner_user_id=session.user_id,
            session_id=session.session_id,
            target_path='wallet/sync',
            entitlement_id=session.entitlement_id,
            order_ids=order_ids,
            coupon_ids=session.coupon_ids,
            ttl_seconds=ttl_seconds,
            now=now,
            env_override=env_override,
        )
