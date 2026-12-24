"""Strict commerce order state machine enforcing ADR-0018 section 5.2 and ADR-0014 semantics.

Lifecycle:
  QUOTED -> PAYMENT_PENDING -> PAID -> BOOKING -> CONFIRMED | UNKNOWN | FAILED
         -> REFUNDING -> REFUNDED | PARTIALLY_REFUNDED

Hard invariants:
  1. PAID != CONFIRMED (direct transition PAID -> CONFIRMED is forbidden; must pass BOOKING).
  2. Once an order enters UNKNOWN, blind rebooking/retrying supplier creation is forbidden;
     callers may only reconcile/poll_supplier or process an authoritative webhook verdict.
"""
from enum import StrEnum
from typing import Literal, Mapping


class OrderStatus(StrEnum):
    QUOTED = 'QUOTED'
    PAYMENT_PENDING = 'PAYMENT_PENDING'
    PAID = 'PAID'
    BOOKING = 'BOOKING'
    CONFIRMED = 'CONFIRMED'
    UNKNOWN = 'UNKNOWN'
    FAILED = 'FAILED'
    REFUNDING = 'REFUNDING'
    REFUNDED = 'REFUNDED'
    PARTIALLY_REFUNDED = 'PARTIALLY_REFUNDED'


class PaymentStatus(StrEnum):
    UNPAID = 'UNPAID'
    PENDING = 'PENDING'
    PAID = 'PAID'
    FAILED = 'FAILED'
    REFUNDING = 'REFUNDING'
    REFUNDED = 'REFUNDED'
    PARTIALLY_REFUNDED = 'PARTIALLY_REFUNDED'


class RefundStatus(StrEnum):
    NONE = 'NONE'
    REFUNDING = 'REFUNDING'
    PARTIALLY_REFUNDED = 'PARTIALLY_REFUNDED'
    REFUNDED = 'REFUNDED'
    FAILED = 'FAILED'


SupplierVerdict = Literal['confirmed', 'failed', 'not_found', 'still_unknown']

ALLOWED_TRANSITIONS: Mapping[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.QUOTED: frozenset((OrderStatus.PAYMENT_PENDING, OrderStatus.FAILED)),
    OrderStatus.PAYMENT_PENDING: frozenset((OrderStatus.PAID, OrderStatus.FAILED, OrderStatus.UNKNOWN)),
    # PAID != CONFIRMED: PAID must enter BOOKING before supplier confirmation.
    OrderStatus.PAID: frozenset((OrderStatus.BOOKING, OrderStatus.REFUNDING)),
    OrderStatus.BOOKING: frozenset((OrderStatus.CONFIRMED, OrderStatus.UNKNOWN, OrderStatus.FAILED)),
    # UNKNOWN resolves only via reconcile/poll_supplier or webhook.
    OrderStatus.UNKNOWN: frozenset((OrderStatus.CONFIRMED, OrderStatus.FAILED, OrderStatus.REFUNDING)),
    OrderStatus.CONFIRMED: frozenset((OrderStatus.REFUNDING,)),
    OrderStatus.FAILED: frozenset((OrderStatus.REFUNDING,)),
    OrderStatus.REFUNDING: frozenset((
        OrderStatus.CONFIRMED,
        OrderStatus.REFUNDED,
        OrderStatus.PARTIALLY_REFUNDED,
        OrderStatus.FAILED,
    )),
    OrderStatus.PARTIALLY_REFUNDED: frozenset((OrderStatus.REFUNDING, OrderStatus.REFUNDED)),
    OrderStatus.REFUNDED: frozenset(),
}

TERMINAL_STATUSES: frozenset[OrderStatus] = frozenset((OrderStatus.REFUNDED,))


class InvalidStateTransitionError(ValueError):
    """Raised when an order attempts an illegal status transition."""


class BlindRetryForbiddenError(RuntimeError):
    """Raised when code tries to rebook or re-submit a supplier order while in UNKNOWN."""


class PaymentNotConfirmationError(ValueError):
    """Raised when caller treats PAID as CONFIRMED without supplier confirmation."""


def parse_order_status(value: str | OrderStatus) -> OrderStatus:
    return value if isinstance(value, OrderStatus) else OrderStatus(value)


def validate_transition(
    current: str | OrderStatus,
    target: str | OrderStatus,
    *,
    payment_status: PaymentStatus | None = None,
) -> OrderStatus:
    """Validate and return target OrderStatus, or raise an explicit error."""
    src = parse_order_status(current)
    dst = parse_order_status(target)
    if src is OrderStatus.PAID and dst is OrderStatus.CONFIRMED:
        raise PaymentNotConfirmationError(
            'PAID does not equal CONFIRMED; transition through BOOKING after supplier confirmation'
        )
    if dst not in ALLOWED_TRANSITIONS[src]:
        raise InvalidStateTransitionError(f'illegal order transition: {src.value} -> {dst.value}')
    if (
        dst is OrderStatus.REFUNDING
        and payment_status is not None
        and payment_status in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED)
    ):
        raise InvalidStateTransitionError(
            f'cannot transition to REFUNDING when payment_status is {payment_status.value}'
        )
    return dst


def ensure_can_submit_booking(current: str | OrderStatus) -> None:
    """Allow entering BOOKING only from PAID; explicitly forbid blind retry from UNKNOWN."""
    src = parse_order_status(current)
    if src is OrderStatus.UNKNOWN:
        raise BlindRetryForbiddenError(
            'order status is UNKNOWN; blind rebooking is forbidden — run reconcile/poll_supplier or await webhook'
        )
    if src is not OrderStatus.PAID:
        raise InvalidStateTransitionError(f'cannot submit booking from status {src.value}; expected PAID')


def reconcile_unknown(current: str | OrderStatus, verdict: SupplierVerdict) -> OrderStatus:
    """Resolve an UNKNOWN order strictly from an authoritative supplier check or webhook verdict."""
    src = parse_order_status(current)
    if src is not OrderStatus.UNKNOWN:
        raise InvalidStateTransitionError(f'reconcile_unknown only applies to UNKNOWN orders, got {src.value}')
    if verdict == 'confirmed':
        return OrderStatus.CONFIRMED
    if verdict in ('failed', 'not_found'):
        return OrderStatus.FAILED
    if verdict == 'still_unknown':
        return OrderStatus.UNKNOWN
    raise ValueError(f'unknown supplier verdict: {verdict!r}')


def is_confirmed(status: str | OrderStatus) -> bool:
    """Strict confirmation check: PAID, PAYMENT_PENDING and UNKNOWN all return False."""
    return parse_order_status(status) is OrderStatus.CONFIRMED


def derive_payment_and_refund(
    target: OrderStatus,
    current_payment: PaymentStatus,
    current_refund: RefundStatus,
) -> tuple[PaymentStatus, RefundStatus]:
    """Keep payment_status and refund_status aligned without ever equating PAID with CONFIRMED."""
    if target is OrderStatus.PAYMENT_PENDING:
        return PaymentStatus.PENDING, current_refund
    if target is OrderStatus.PAID:
        return PaymentStatus.PAID, current_refund
    if target is OrderStatus.BOOKING:
        return current_payment, current_refund
    if target is OrderStatus.CONFIRMED:
        if current_payment is PaymentStatus.REFUNDING or current_refund is RefundStatus.REFUNDING:
            # Supplier rejected refund on a confirmed order; restore PAID/CONFIRMED and record refund failure.
            return PaymentStatus.PAID, RefundStatus.FAILED
        return current_payment, current_refund
    if target is OrderStatus.UNKNOWN:
        return current_payment, current_refund
    if target is OrderStatus.FAILED:
        if current_payment in (PaymentStatus.UNPAID, PaymentStatus.PENDING):
            next_payment = PaymentStatus.FAILED
        elif current_payment is PaymentStatus.REFUNDING:
            # Refund failed after customer payment succeeded; restore PAID instead of leaving REFUNDING.
            next_payment = PaymentStatus.PAID
        else:
            next_payment = current_payment
        next_refund = RefundStatus.FAILED if current_refund is RefundStatus.REFUNDING else current_refund
        return next_payment, next_refund
    if target is OrderStatus.REFUNDING:
        if current_payment in (PaymentStatus.UNPAID, PaymentStatus.PENDING, PaymentStatus.FAILED):
            raise InvalidStateTransitionError(
                f'cannot enter REFUNDING when payment_status is {current_payment.value}'
            )
        return PaymentStatus.REFUNDING, RefundStatus.REFUNDING
    if target is OrderStatus.PARTIALLY_REFUNDED:
        return PaymentStatus.PARTIALLY_REFUNDED, RefundStatus.PARTIALLY_REFUNDED
    if target is OrderStatus.REFUNDED:
        return PaymentStatus.REFUNDED, RefundStatus.REFUNDED
    return current_payment, current_refund
