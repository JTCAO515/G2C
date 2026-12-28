"""Order models and idempotent repositories (in-memory + PostgreSQL for migration 0078)."""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
import re
import secrets
import threading
from typing import Any, Mapping, Protocol

from ..registry import FulfillmentMode, LegalEntity, ProductType
from .pii_guard import assert_no_sensitive_data, generate_safe_opaque_id
from .state_machine import (
    OrderStatus,
    PaymentStatus,
    RefundStatus,
    SupplierVerdict,
    derive_payment_and_refund,
    ensure_can_submit_booking,
    reconcile_unknown,
    validate_transition,
)

_CLIENT_REQUEST_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,128}$')
_CURRENCY_RE = re.compile(r'^[A-Z]{3}$')


class IdempotencyConflictError(ValueError):
    """Raised when a client_request_id is replayed with conflicting order attributes."""


class OrderNotFoundError(LookupError):
    """Raised when an order_id cannot be found within the caller scope."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_order_id() -> str:
    return generate_safe_opaque_id('co', 16)


@dataclass(frozen=True)
class CommerceOrder:
    order_id: str
    client_request_id: str
    user_id: str | None
    subject: str | None
    legal_entity: LegalEntity
    mode: FulfillmentMode
    mor_entity: str
    supplier_id: str
    supplier_order_id: str | None
    product_type: ProductType
    gross_amount_minor: int
    currency: str
    payment_status: PaymentStatus
    fulfillment_status: OrderStatus
    refund_status: RefundStatus
    entitlement_payload: Mapping[str, Any]
    disclosure_snapshot: Mapping[str, Any]
    trip_id: str | None
    erased_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @property
    def is_confirmed(self) -> bool:
        """PAID never equals CONFIRMED."""
        return self.fulfillment_status is OrderStatus.CONFIRMED


@dataclass(frozen=True)
class CreateOrderCommand:
    client_request_id: str
    user_id: str
    legal_entity: LegalEntity
    mode: FulfillmentMode
    mor_entity: str
    supplier_id: str
    product_type: ProductType
    gross_amount_minor: int
    currency: str
    disclosure_snapshot: Mapping[str, Any]
    entitlement_payload: Mapping[str, Any] | None = None
    subject: str | None = None
    trip_id: str | None = None


def _validate_create(cmd: CreateOrderCommand) -> None:
    if not _CLIENT_REQUEST_ID_RE.fullmatch(cmd.client_request_id):
        raise ValueError('invalid client_request_id format')
    if not cmd.user_id or len(cmd.user_id) > 256:
        raise ValueError('invalid user_id')
    if cmd.subject is not None and (not cmd.subject or len(cmd.subject) > 256):
        raise ValueError('invalid subject')
    if cmd.legal_entity not in ('CN_GZ', 'HK', 'US_NM'):
        raise ValueError(f'unsupported legal_entity: {cmd.legal_entity}')
    if cmd.mode not in ('L0', 'L1', 'L2', 'L3', 'L4'):
        raise ValueError(f'unsupported mode: {cmd.mode}')
    if not cmd.mor_entity or len(cmd.mor_entity) > 128:
        raise ValueError('invalid mor_entity')
    if not cmd.supplier_id or len(cmd.supplier_id) > 64:
        raise ValueError('invalid supplier_id')
    if not cmd.product_type or len(cmd.product_type) > 64:
        raise ValueError('invalid product_type')
    if type(cmd.gross_amount_minor) is not int or cmd.gross_amount_minor < 0:
        raise ValueError('gross_amount_minor must be a non-negative integer')
    if not _CURRENCY_RE.fullmatch(cmd.currency):
        raise ValueError('currency must be 3 uppercase ISO letters')
    if cmd.trip_id is not None and (not cmd.trip_id or len(cmd.trip_id) > 128):
        raise ValueError('invalid trip_id')
    assert_no_sensitive_data(cmd.mor_entity, context='order.mor_entity')
    assert_no_sensitive_data(cmd.disclosure_snapshot, context='order.disclosure_snapshot')
    if cmd.entitlement_payload is not None:
        assert_no_sensitive_data(cmd.entitlement_payload, context='order.entitlement_payload')


def _assert_idempotent_match(existing: CommerceOrder, cmd: CreateOrderCommand) -> None:
    expected = (
        cmd.user_id,
        cmd.legal_entity,
        cmd.mode,
        cmd.mor_entity,
        cmd.supplier_id,
        cmd.product_type,
        cmd.gross_amount_minor,
        cmd.currency,
    )
    actual = (
        existing.user_id,
        existing.legal_entity,
        existing.mode,
        existing.mor_entity,
        existing.supplier_id,
        existing.product_type,
        existing.gross_amount_minor,
        existing.currency,
    )
    if actual != expected:
        raise IdempotencyConflictError(
            f'client_request_id {cmd.client_request_id!r} already bound to a different order payload'
        )


class OrderRepository(Protocol):
    def create_order(self, cmd: CreateOrderCommand, *, now: datetime | None = None) -> tuple[CommerceOrder, bool]: ...
    def get_order(self, order_id: str) -> CommerceOrder | None: ...
    def get_by_client_request_id(self, client_request_id: str) -> CommerceOrder | None: ...
    def get_by_payment_intent_id(self, payment_intent_id: str) -> CommerceOrder | None: ...
    def update_entitlement_payload(
        self,
        order_id: str,
        entitlement_payload: Mapping[str, Any],
        *,
        now: datetime | None = None,
    ) -> CommerceOrder: ...
    def transition_order(
        self,
        order_id: str,
        target: OrderStatus,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder: ...
    def attempt_booking(self, order_id: str, *, now: datetime | None = None) -> CommerceOrder: ...
    def reconcile_unknown_order(
        self,
        order_id: str,
        verdict: SupplierVerdict,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder: ...


class InMemoryOrderRepository:
    """Thread-safe deterministic store for unit tests and offline flows."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_id: dict[str, CommerceOrder] = {}
        self._by_req_id: dict[str, str] = {}

    def create_order(self, cmd: CreateOrderCommand, *, now: datetime | None = None) -> tuple[CommerceOrder, bool]:
        _validate_create(cmd)
        with self._lock:
            existing_id = self._by_req_id.get(cmd.client_request_id)
            if existing_id is not None:
                existing = self._by_id[existing_id]
                _assert_idempotent_match(existing, cmd)
                return existing, False
            stamp = _utc_now() if now is None else now
            order = CommerceOrder(
                order_id=_new_order_id(),
                client_request_id=cmd.client_request_id,
                user_id=cmd.user_id,
                subject=cmd.subject,
                legal_entity=cmd.legal_entity,
                mode=cmd.mode,
                mor_entity=cmd.mor_entity,
                supplier_id=cmd.supplier_id,
                supplier_order_id=None,
                product_type=cmd.product_type,
                gross_amount_minor=cmd.gross_amount_minor,
                currency=cmd.currency,
                payment_status=PaymentStatus.UNPAID,
                fulfillment_status=OrderStatus.QUOTED,
                refund_status=RefundStatus.NONE,
                entitlement_payload=dict(cmd.entitlement_payload or {}),
                disclosure_snapshot=dict(cmd.disclosure_snapshot),
                trip_id=cmd.trip_id,
                erased_at=None,
                created_at=stamp,
                updated_at=stamp,
            )
            self._by_id[order.order_id] = order
            self._by_req_id[order.client_request_id] = order.order_id
            return order, True

    def get_order(self, order_id: str) -> CommerceOrder | None:
        with self._lock:
            return self._by_id.get(order_id)

    def get_by_client_request_id(self, client_request_id: str) -> CommerceOrder | None:
        with self._lock:
            order_id = self._by_req_id.get(client_request_id)
            return None if order_id is None else self._by_id.get(order_id)

    def get_by_payment_intent_id(self, payment_intent_id: str) -> CommerceOrder | None:
        clean_pi = (payment_intent_id or '').strip()
        if not clean_pi:
            return None
        with self._lock:
            for order in self._by_id.values():
                if str(order.entitlement_payload.get('payment_intent_id') or '').strip() == clean_pi:
                    return order
        return None

    def update_entitlement_payload(
        self,
        order_id: str,
        entitlement_payload: Mapping[str, Any],
        *,
        now: datetime | None = None,
    ) -> CommerceOrder:
        assert_no_sensitive_data(entitlement_payload, context='order.entitlement_payload')
        with self._lock:
            order = self._by_id.get(order_id)
            if order is None:
                raise OrderNotFoundError(order_id)
            stamp = _utc_now() if now is None else now
            updated = replace(
                order,
                entitlement_payload=dict(entitlement_payload),
                updated_at=stamp,
            )
            self._by_id[order_id] = updated
            return updated

    def transition_order(
        self,
        order_id: str,
        target: OrderStatus,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder:
        if supplier_order_id is not None:
            assert_no_sensitive_data(supplier_order_id, context='order.supplier_order_id')
        if entitlement_payload is not None:
            assert_no_sensitive_data(entitlement_payload, context='order.entitlement_payload')
        with self._lock:
            order = self._by_id.get(order_id)
            if order is None:
                raise OrderNotFoundError(order_id)
            dst = validate_transition(order.fulfillment_status, target, payment_status=order.payment_status)
            next_payment, next_refund = derive_payment_and_refund(dst, order.payment_status, order.refund_status)
            stamp = _utc_now() if now is None else now
            updated = replace(
                order,
                fulfillment_status=dst,
                payment_status=next_payment,
                refund_status=next_refund,
                supplier_order_id=order.supplier_order_id if supplier_order_id is None else supplier_order_id,
                entitlement_payload=(
                    order.entitlement_payload if entitlement_payload is None else dict(entitlement_payload)
                ),
                updated_at=stamp,
            )
            self._by_id[order_id] = updated
            return updated

    def attempt_booking(self, order_id: str, *, now: datetime | None = None) -> CommerceOrder:
        with self._lock:
            order = self._by_id.get(order_id)
            if order is None:
                raise OrderNotFoundError(order_id)
            ensure_can_submit_booking(order.fulfillment_status)
            return self.transition_order(order_id, OrderStatus.BOOKING, now=now)

    def reconcile_unknown_order(
        self,
        order_id: str,
        verdict: SupplierVerdict,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder:
        with self._lock:
            order = self._by_id.get(order_id)
            if order is None:
                raise OrderNotFoundError(order_id)
            target = reconcile_unknown(order.fulfillment_status, verdict)
            if target is OrderStatus.UNKNOWN:
                clean_sid = supplier_order_id.strip() if isinstance(supplier_order_id, str) and supplier_order_id.strip() else None
                if (clean_sid and order.supplier_order_id is None) or entitlement_payload is not None:
                    if clean_sid is not None:
                        assert_no_sensitive_data(clean_sid, context='order.supplier_order_id')
                    if entitlement_payload is not None:
                        assert_no_sensitive_data(entitlement_payload, context='order.entitlement_payload')
                    stamp = _utc_now() if now is None else now
                    updated = replace(
                        order,
                        supplier_order_id=clean_sid if (clean_sid and order.supplier_order_id is None) else order.supplier_order_id,
                        entitlement_payload=(
                            order.entitlement_payload if entitlement_payload is None else dict(entitlement_payload)
                        ),
                        updated_at=stamp,
                    )
                    self._by_id[order_id] = updated
                    return updated
                return order
            return self.transition_order(
                order_id,
                target,
                supplier_order_id=supplier_order_id,
                entitlement_payload=entitlement_payload,
                now=now,
            )


_ORDER_COLUMNS = (
    'order_id, client_request_id, user_id, subject, legal_entity, mode, mor_entity, '
    'supplier_id, supplier_order_id, product_type, gross_amount_minor, currency, '
    'payment_status, fulfillment_status, refund_status, entitlement_payload, '
    'disclosure_snapshot, trip_id, erased_at, created_at, updated_at'
)
# Exclude erased_at from INSERT column list to match minimal column-level runtime grant in 0078.
_INSERT_ORDER_COLUMNS = (
    'order_id, client_request_id, user_id, subject, legal_entity, mode, mor_entity, '
    'supplier_id, supplier_order_id, product_type, gross_amount_minor, currency, '
    'payment_status, fulfillment_status, refund_status, entitlement_payload, '
    'disclosure_snapshot, trip_id, created_at, updated_at'
)


def _row_to_order(row: tuple[Any, ...]) -> CommerceOrder:
    return CommerceOrder(
        order_id=row[0],
        client_request_id=row[1],
        user_id=row[2],
        subject=row[3],
        legal_entity=row[4],
        mode=row[5],
        mor_entity=row[6],
        supplier_id=row[7],
        supplier_order_id=row[8],
        product_type=row[9],
        gross_amount_minor=int(row[10]),
        currency=row[11],
        payment_status=PaymentStatus(row[12]),
        fulfillment_status=OrderStatus(row[13]),
        refund_status=RefundStatus(row[14]),
        entitlement_payload=dict(row[15] or {}),
        disclosure_snapshot=dict(row[16] or {}),
        trip_id=row[17],
        erased_at=row[18],
        created_at=row[19],
        updated_at=row[20],
    )


class PostgresOrderRepository:
    """PostgreSQL repository operating on an already scope-bound psycopg connection/cursor."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def create_order(self, cmd: CreateOrderCommand, *, now: datetime | None = None) -> tuple[CommerceOrder, bool]:
        _validate_create(cmd)
        stamp = _utc_now() if now is None else now
        order_id = _new_order_id()
        with self._conn.cursor() as cur:
            cur.execute(
                f'INSERT INTO public.cj_commerce_orders ({_INSERT_ORDER_COLUMNS}) VALUES ('
                '%s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s'
                ') ON CONFLICT (client_request_id) DO NOTHING RETURNING ' + _ORDER_COLUMNS,
                (
                    order_id,
                    cmd.client_request_id,
                    cmd.user_id,
                    cmd.subject,
                    cmd.legal_entity,
                    cmd.mode,
                    cmd.mor_entity,
                    cmd.supplier_id,
                    cmd.product_type,
                    cmd.gross_amount_minor,
                    cmd.currency,
                    PaymentStatus.UNPAID.value,
                    OrderStatus.QUOTED.value,
                    RefundStatus.NONE.value,
                    json.dumps(dict(cmd.entitlement_payload or {})),
                    json.dumps(dict(cmd.disclosure_snapshot)),
                    cmd.trip_id,
                    stamp,
                    stamp,
                ),
            )
            inserted = cur.fetchone()
            if inserted is not None:
                return _row_to_order(inserted), True
            cur.execute(
                f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE client_request_id = %s',
                (cmd.client_request_id,),
            )
            existing_row = cur.fetchone()
        if existing_row is None:
            raise IdempotencyConflictError('client_request_id already claimed outside visible scope')
        existing = _row_to_order(existing_row)
        _assert_idempotent_match(existing, cmd)
        return existing, False

    def get_order(self, order_id: str) -> CommerceOrder | None:
        with self._conn.cursor() as cur:
            cur.execute(f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE order_id = %s', (order_id,))
            row = cur.fetchone()
        return None if row is None else _row_to_order(row)

    def get_by_client_request_id(self, client_request_id: str) -> CommerceOrder | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE client_request_id = %s',
                (client_request_id,),
            )
            row = cur.fetchone()
        return None if row is None else _row_to_order(row)

    def get_by_payment_intent_id(self, payment_intent_id: str) -> CommerceOrder | None:
        clean_pi = (payment_intent_id or '').strip()
        if not clean_pi:
            return None
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders "
                "WHERE entitlement_payload->>'payment_intent_id' = %s "
                "ORDER BY created_at DESC LIMIT 1",
                (clean_pi,),
            )
            row = cur.fetchone()
        return None if row is None else _row_to_order(row)

    def update_entitlement_payload(
        self,
        order_id: str,
        entitlement_payload: Mapping[str, Any],
        *,
        now: datetime | None = None,
    ) -> CommerceOrder:
        assert_no_sensitive_data(entitlement_payload, context='order.entitlement_payload')
        stamp = _utc_now() if now is None else now
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE order_id = %s FOR UPDATE',
                (order_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise OrderNotFoundError(order_id)
            cur.execute(
                'UPDATE public.cj_commerce_orders '
                'SET entitlement_payload = %s::jsonb, updated_at = %s '
                f'WHERE order_id = %s RETURNING {_ORDER_COLUMNS}',
                (json.dumps(dict(entitlement_payload)), stamp, order_id),
            )
            return _row_to_order(cur.fetchone())

    def _lock_and_update(
        self,
        cur: Any,
        order: CommerceOrder,
        dst: OrderStatus,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder:
        next_payment, next_refund = derive_payment_and_refund(dst, order.payment_status, order.refund_status)
        next_supplier_order_id = order.supplier_order_id if supplier_order_id is None else supplier_order_id
        next_entitlement = (
            order.entitlement_payload if entitlement_payload is None else dict(entitlement_payload)
        )
        stamp = _utc_now() if now is None else now
        cur.execute(
            'UPDATE public.cj_commerce_orders '
            'SET supplier_order_id = %s, payment_status = %s, fulfillment_status = %s, '
            'refund_status = %s, entitlement_payload = %s::jsonb, updated_at = %s '
            'WHERE order_id = %s RETURNING ' + _ORDER_COLUMNS,
            (
                next_supplier_order_id,
                next_payment.value,
                dst.value,
                next_refund.value,
                json.dumps(next_entitlement),
                stamp,
                order.order_id,
            ),
        )
        return _row_to_order(cur.fetchone())

    def transition_order(
        self,
        order_id: str,
        target: OrderStatus,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder:
        if supplier_order_id is not None:
            assert_no_sensitive_data(supplier_order_id, context='order.supplier_order_id')
        if entitlement_payload is not None:
            assert_no_sensitive_data(entitlement_payload, context='order.entitlement_payload')
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE order_id = %s FOR UPDATE',
                (order_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise OrderNotFoundError(order_id)
            order = _row_to_order(row)
            dst = validate_transition(order.fulfillment_status, target, payment_status=order.payment_status)
            return self._lock_and_update(
                cur,
                order,
                dst,
                supplier_order_id=supplier_order_id,
                entitlement_payload=entitlement_payload,
                now=now,
            )

    def attempt_booking(self, order_id: str, *, now: datetime | None = None) -> CommerceOrder:
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE order_id = %s FOR UPDATE',
                (order_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise OrderNotFoundError(order_id)
            order = _row_to_order(row)
            ensure_can_submit_booking(order.fulfillment_status)
            dst = validate_transition(
                order.fulfillment_status, OrderStatus.BOOKING, payment_status=order.payment_status
            )
            return self._lock_and_update(cur, order, dst, now=now)

    def reconcile_unknown_order(
        self,
        order_id: str,
        verdict: SupplierVerdict,
        *,
        supplier_order_id: str | None = None,
        entitlement_payload: Mapping[str, Any] | None = None,
        now: datetime | None = None,
    ) -> CommerceOrder:
        if supplier_order_id is not None:
            assert_no_sensitive_data(supplier_order_id, context='order.supplier_order_id')
        if entitlement_payload is not None:
            assert_no_sensitive_data(entitlement_payload, context='order.entitlement_payload')
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_ORDER_COLUMNS} FROM public.cj_commerce_orders WHERE order_id = %s FOR UPDATE',
                (order_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise OrderNotFoundError(order_id)
            order = _row_to_order(row)
            target = reconcile_unknown(order.fulfillment_status, verdict)
            if target is OrderStatus.UNKNOWN:
                clean_sid = supplier_order_id.strip() if isinstance(supplier_order_id, str) and supplier_order_id.strip() else None
                if (clean_sid and order.supplier_order_id is None) or entitlement_payload is not None:
                    return self._lock_and_update(
                        cur,
                        order,
                        OrderStatus.UNKNOWN,
                        supplier_order_id=clean_sid if (clean_sid and order.supplier_order_id is None) else None,
                        entitlement_payload=entitlement_payload,
                        now=now,
                    )
                return order
            dst = validate_transition(order.fulfillment_status, target, payment_status=order.payment_status)
            return self._lock_and_update(
                cur,
                order,
                dst,
                supplier_order_id=supplier_order_id,
                entitlement_payload=entitlement_payload,
                now=now,
            )
