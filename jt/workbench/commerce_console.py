"""ADR-0018 Commerce operations console (`/admin/commerce`, Wave C4b #3631).

Self-contained workbench module (does not import `backend/cj_api/commerce` at runtime because
the workbench Dockerfile only packages `jt/workbench/*`). Mirrors the exact enums, three-ledger
model, and safety invariants defined in `docs/adr/0018-commerce-and-third-party-fulfillment.md`:

- Strictly separates unconfigured empty state (`configured=False`, zero fabricated orders) from an
  attached live/injected repository (`configured=True`).
- Zero PII exposure: masks/redacts passport numbers, dates of birth, Luhn-valid payment card
  numbers, CVV/CVC codes, plaintext emails, and phone numbers before storage/display/auditing.
- All HTML output escapes user and store values with `html.escape(..., quote=True)`.
- Three-ledger reconciliation isolates `non_withdrawable_credit` from withdrawable cash
  commissions and surfaces dispute-frozen orders without mutating historical ledger rows.
- Pause New Sales (`POST /admin/commerce/pause`) requires admin/ops RBAC, same-origin CSRF, and
  an audit reason. Existing order lookup, voucher viewing, cancellation, and refund channels
  ALWAYS remain available even when a category or supplier is paused.
"""
from __future__ import annotations

from asyncio import to_thread
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
import hashlib
import hmac
from html import escape
import os
import re
from threading import Lock, RLock
from typing import Literal
import unicodedata
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import pages
from .auth import AccessDenied, Auth
from .rbac import AUDIT_READ_ROLES, BILLING_READ_ROLES, BILLING_WRITE_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Session

PATH = "/admin/commerce"
PAUSE_PATH = f"{PATH}/pause"
ORDER_DETAIL_PREFIX = f"{PATH}/orders"

LEGAL_ENTITIES = ("CN_GZ", "HK", "US_NM")
UNKNOWN_ENTITY = "UNKNOWN"
LEGAL_ENTITY_LABELS = {
    "CN_GZ": "广州创竞（CN_GZ）",
    "HK": "香港公司（HK）",
    "US_NM": "美国新墨西哥（US_NM）",
    UNKNOWN_ENTITY: "未知主体（孤儿分录）",
}
MODES = ("L0", "L1", "L2", "L3", "L4")
FILTER_MODES = ("L1", "L2", "L3", "L4", "L0")
MODE_LABELS = {
    "L0": "L0 免费信任基建",
    "L1": "L1 联盟深链",
    "L2": "L2 供应商 MoR",
    "L3": "L3 自收单转售",
    "L4": "L4 真人/直签核销",
}
ORDER_STATUSES = (
    "QUOTED",
    "PAYMENT_PENDING",
    "PAID",
    "BOOKING",
    "CONFIRMED",
    "UNKNOWN",
    "FAILED",
    "REFUNDING",
    "REFUNDED",
    "PARTIALLY_REFUNDED",
)
ORDER_STATUS_LABELS = {
    "QUOTED": "已报价（QUOTED）",
    "PAYMENT_PENDING": "待支付（PAYMENT_PENDING）",
    "PAID": "已支付待确认（PAID）",
    "BOOKING": "出单中（BOOKING）",
    "CONFIRMED": "已确认（CONFIRMED）",
    "UNKNOWN": "超时待核实（UNKNOWN）",
    "FAILED": "失败（FAILED）",
    "REFUNDING": "退款中（REFUNDING）",
    "REFUNDED": "已退款（REFUNDED）",
    "PARTIALLY_REFUNDED": "部分退款（PARTIALLY_REFUNDED）",
}
COMMISSION_STATUSES = ("estimated", "locked", "payable", "reversed", "non_withdrawable_credit")
REFUND_BLOCKING_STATUSES = frozenset(("REFUNDING", "REFUNDED", "PARTIALLY_REFUNDED"))
POST_PURCHASE_ACTIONS = frozenset(("order_status", "view_voucher", "cancel", "refund", "reconcile"))

CATEGORIES = (
    "esim",
    "hotel",
    "attraction_ticket",
    "transport",
    "logistics",
    "voucher",
    "insurance",
    "human_service",
    "affiliate",
)
CATEGORY_LABELS = {
    "esim": "eSIM 流量",
    "hotel": "涉外酒店",
    "attraction_ticket": "景点门票",
    "transport": "机票/高铁/接送机",
    "logistics": "顺丰行李与寄件",
    "voucher": "直签核销券",
    "insurance": "旅游保险",
    "human_service": "人工陪同/陪诊",
    "affiliate": "联盟外链导购",
}
KNOWN_SUPPLIERS = (
    "esim_access",
    "airalo",
    "alphacomm",
    "nuitee_liteapi",
    "tongcheng_hopegoo",
    "ctrip_ttd",
    "mozio",
    "sf_express_domestic",
    "sf_international",
    "local_direct",
    "cover_genius",
    "travelpayouts",
    "tripcom_affiliate",
    "klook_affiliate",
    "viator_affiliate",
    "12go_affiliate",
    "wise_affiliate",
    "bounce_affiliate",
    "meituan_affiliate",
    "douyin_affiliate",
    "g2c_concierge",
)

PRODUCT_TO_CATEGORY: dict[str, str] = {
    "esim": "esim",
    "hotel": "hotel",
    "attraction_ticket": "attraction_ticket",
    "flight": "transport",
    "train": "transport",
    "transfer": "transport",
    "luggage_delivery": "logistics",
    "parcel_export": "logistics",
    "voucher": "voucher",
    "insurance": "insurance",
    "human_service": "human_service",
    "fx": "affiliate",
    "luggage_storage": "affiliate",
    "local_guide": "affiliate",
}

ORDER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{2,63}$")
SCOPE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_USER_REF_HMAC_KEY = os.urandom(32)

# PII redaction patterns (zero passport / DOB / PAN / CVV / email / phone leakage).
REDACTED_PASSPORT = "[已脱敏证件]"
REDACTED_DOB = "[已脱敏出生日期]"
REDACTED_CARD = "[已脱敏卡号]"
REDACTED_CVV = "[已脱敏安全码]"
REDACTED_EMAIL = "[已脱敏邮箱]"
REDACTED_PHONE = "[已脱敏电话]"

_CVV_LABEL_RE = re.compile(r"(?i)(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：]?\s*(\d{3,4})\b")
_DOB_LABEL_RE = re.compile(
    r"(?i)(?:\b(?:dob|date\s+of\s+birth|birth\s*date|birthday)|出生日期|生日)\s*[:=#：]?\s*"
    r"(\d{4}年\d{1,2}月\d{1,2}日?|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|\d{8})"
)
_PASSPORT_LABEL_RE = re.compile(
    r"(?i)(?:\bpassport(?:\s*(?:no|number|#))?|护照(?:号|号码)?)\s*[:=#：]?\s*([A-Z]{1,2}\d{6,8})\b"
)
_PASSPORT_TOKEN_RE = re.compile(r"(?i)(?<![A-Za-z0-9])([EGDPKSW][0-9]{8}|[A-Z]{2}[0-9]{7})(?![A-Za-z0-9])")
_CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)")
_EMAIL_RE = re.compile(r"[^\s@<>\"'(),;:]+@[^\s@<>\"'(),;:]+\.[A-Za-z]{2,}")
_INTL_PHONE_RE = re.compile(r"(?<!\w)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\w)")
_CN_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)")

PauseCallback = Callable[[str, str, bool, str, str], None]
PauseReadbackCallback = Callable[[str, str], bool | None]
ReconciliationStatus = Literal["balanced", "variance", "pending_external_reconciliation"]
AnomalyKind = Literal[
    "unknown_timeout",
    "redemption_refund_conflict",
    "linked_transfer_anomaly",
    "ledger_variance",
    "non_withdrawable_credit",
]
ANOMALY_KIND_LABELS: dict[str, str] = {
    "unknown_timeout": "UNKNOWN 超时待核实",
    "redemption_refund_conflict": "核销与退款冲突（佣金冻结）",
    "linked_transfer_anomaly": "航班/酒店变动 · 关联接机异常",
    "ledger_variance": "三本账对账差异",
    "non_withdrawable_credit": "不可提现上游信用额度",
}
SEVERITY_LABELS = {"critical": "严重", "high": "高", "medium": "中", "info": "提示"}


class CommerceError(ValueError):
    """Invalid commerce console parameter."""


class PauseCallbackError(RuntimeError):
    """Injected pause-new-sales callback failed (fail-closed)."""


class PauseReadbackError(PauseCallbackError):
    """Order-taking service pause persistence read-back verification failed (fail-closed)."""


class CommerceUnconfiguredError(RuntimeError):
    """Pause-new-sales persistence backend is unconfigured or store is read-only (fail-closed)."""


def _luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not (13 <= len(digits) <= 19) or len(set(digits)) == 1:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


def scrub_pii(raw: str | None, *, max_len: int = 280) -> str:
    """Remove control chars and redact passport, DOB, card PAN, CVV, email, and phone numbers."""
    if not raw:
        return ""
    filtered = "".join(
        " " if ch in ("\t", "\n", "\r") or unicodedata.category(ch) in ("Zs", "Zl", "Zp")
        else "" if unicodedata.category(ch) in ("Cf", "Cc")
        else ch
        for ch in str(raw)
    )
    text = " ".join(filtered.split())
    text = _EMAIL_RE.sub(REDACTED_EMAIL, text)
    text = _DOB_LABEL_RE.sub(lambda m: m.group(0).replace(m.group(1), REDACTED_DOB), text)
    text = _CVV_LABEL_RE.sub(lambda m: m.group(0).replace(m.group(1), REDACTED_CVV), text)
    text = _PASSPORT_LABEL_RE.sub(lambda m: m.group(0).replace(m.group(1), REDACTED_PASSPORT), text)
    text = _PASSPORT_TOKEN_RE.sub(REDACTED_PASSPORT, text)

    def _mask_card(match: re.Match[str]) -> str:
        digits = match.group(1).replace(" ", "").replace("-", "")
        return REDACTED_CARD if _luhn_valid(digits) else match.group(1)

    text = _CARD_CANDIDATE_RE.sub(_mask_card, text)
    text = _INTL_PHONE_RE.sub(REDACTED_PHONE, text)
    text = _CN_MOBILE_RE.sub(REDACTED_PHONE, text)
    return text[:max_len]


def scrub_reason(raw: str | None, *, required: bool = False) -> str | None:
    cleaned = scrub_pii(raw, max_len=280)
    if not cleaned:
        if required:
            raise CommerceError("reason_required")
        return None
    return cleaned


def mask_user_ref(raw: str | None, *, hmac_key: bytes | None = None) -> str:
    """Convert any user identifier into an opaque non-PII keyed HMAC reference."""
    if not raw:
        return "—"
    stripped = raw.strip()
    if not stripped:
        return "—"
    if _EMAIL_RE.search(stripped) or _INTL_PHONE_RE.search(stripped) or _CN_MOBILE_RE.search(stripped):
        key = _USER_REF_HMAC_KEY if hmac_key is None else hmac_key
        digest = hmac.new(key, stripped.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
        return f"usr:redacted-{digest}"
    cleaned = scrub_pii(stripped, max_len=48)
    if len(cleaned) > 16 and not cleaned.startswith("usr:"):
        return f"{cleaned[:6]}****{cleaned[-4:]}"
    return cleaned


# ISO-4217 minor-unit precision tables (kept 1:1 with backend/cj_api/commerce/currency.py).
ZERO_DECIMAL_CURRENCIES: frozenset[str] = frozenset((
    "BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA",
    "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
))
THREE_DECIMAL_CURRENCIES: frozenset[str] = frozenset((
    "BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND",
))


def _currency_exponent(currency: str) -> int:
    code = currency.strip().upper()
    if code in ZERO_DECIMAL_CURRENCIES:
        return 0
    if code in THREE_DECIMAL_CURRENCIES:
        return 3
    return 2


def _format_minor(amount_minor: int, currency: str) -> str:
    code = currency.strip().upper()
    sign = "-" if amount_minor < 0 else ""
    abs_val = abs(amount_minor)
    exp = _currency_exponent(code)
    if exp == 0:
        return f"{sign}{code} {abs_val:,}"
    scale = 1000 if exp == 3 else 100
    return f"{sign}{code} {abs_val // scale:,}.{abs_val % scale:0{exp}d}"


def _format_ts(ts: int | datetime | None) -> str:
    if ts is None:
        return "—"
    if isinstance(ts, datetime):
        dt = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
        return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


@dataclass(frozen=True)
class CommerceOrderView:
    order_id: str
    user_ref: str
    legal_entity: str
    mode: str
    mor_entity: str
    supplier_id: str
    supplier_order_id: str | None
    product_type: str
    gross_amount_minor: int
    currency: str
    payment_status: str
    fulfillment_status: str
    refund_status: str
    trip_id: str | None = None
    created_at: int = 0
    updated_at: int = 0
    notes: str = ""
    dispute_frozen: bool = False

    def __post_init__(self) -> None:
        if not ORDER_ID_RE.fullmatch(self.order_id):
            raise CommerceError("invalid_order_id")


@dataclass(frozen=True)
class CommissionLedgerView:
    entry_id: str
    order_id: str
    contract_version: str
    sub_id: str | None
    eligible_base_minor: int
    currency: str
    expected_commission_minor: int
    confirmed_commission_minor: int | None
    status: str
    adjustment_ref: str | None = None
    created_at: int = 0


@dataclass(frozen=True)
class SettlementBatchView:
    batch_id: str
    receiving_entity: str
    payout_channel: str
    gross_payout_minor: int
    currency: str
    fx_rate: Decimal
    bank_fee_minor: int
    net_received_minor: int
    statement_ref: str
    reconciled_at: int | None = None
    created_at: int = 0


@dataclass(frozen=True)
class ReconciliationRow:
    currency: str
    legal_entity: str
    orders_count: int
    orders_gross_minor: int
    commission_estimated_minor: int
    commission_locked_minor: int
    commission_payable_minor: int
    commission_reversed_minor: int
    commission_confirmed_cash_minor: int
    non_withdrawable_credit_minor: int
    frozen_commission_minor: int
    settlement_gross_minor: int
    settlement_bank_fee_minor: int
    settlement_net_received_minor: int
    variance_minor: int
    orphan_reversals: int = 0
    orphan_commissions: int = 0
    settlement_batches_count: int = 0
    reconciled_batches_count: int = 0
    reconciliation_status: ReconciliationStatus = "pending_external_reconciliation"


@dataclass(frozen=True)
class CrossOrderAnomaly:
    anomaly_id: str
    kind: AnomalyKind
    severity: Literal["critical", "high", "medium", "info"]
    order_id: str
    summary: str
    recommended_action: str
    detected_at: int
    related_order_id: str | None = None
    trip_id: str | None = None
    status: str = "open"


@dataclass(frozen=True)
class CommissionFreeze:
    order_id: str
    reason: str
    voucher_ref: str
    frozen_at: int
    source: str = "redeem_conflict"


@dataclass(frozen=True)
class PauseState:
    scope_type: Literal["category", "supplier"]
    scope_key: str
    paused: bool
    reason: str
    updated_by: str
    updated_at: int


@dataclass(frozen=True)
class CommerceAuditEntry:
    timestamp: int
    actor: str
    action: str
    target_ref: str
    outcome: str
    reason: str | None = None


def compute_reconciliations(
    orders: Iterable[CommerceOrderView],
    commissions: Iterable[CommissionLedgerView],
    settlements: Iterable[SettlementBatchView],
    *,
    frozen_order_ids: frozenset[str] = frozenset(),
    entity_filter: str = "all",
) -> tuple[ReconciliationRow, ...]:
    """Compute three-ledger reconciliation per (legal_entity, currency) with strict credit isolation."""
    order_list = tuple(orders)
    comm_list = tuple(commissions)
    batch_list = tuple(settlements)

    order_entity: dict[str, str] = {o.order_id: o.legal_entity for o in order_list}
    entry_status: dict[str, str] = {c.entry_id: c.status for c in comm_list}

    keys: set[tuple[str, str]] = set()
    orders_by_key: defaultdict[tuple[str, str], list[CommerceOrderView]] = defaultdict(list)
    for o in order_list:
        if entity_filter != "all" and o.legal_entity != entity_filter:
            continue
        key = (o.legal_entity, o.currency)
        keys.add(key)
        orders_by_key[key].append(o)

    comms_by_key: defaultdict[tuple[str, str], list[CommissionLedgerView]] = defaultdict(list)
    for c in comm_list:
        entity = order_entity.get(c.order_id) or UNKNOWN_ENTITY
        if entity_filter != "all" and entity != entity_filter:
            continue
        key = (entity, c.currency)
        keys.add(key)
        comms_by_key[key].append(c)

    batches_by_key: defaultdict[tuple[str, str], list[SettlementBatchView]] = defaultdict(list)
    for b in batch_list:
        if entity_filter != "all" and b.receiving_entity != entity_filter:
            continue
        key = (b.receiving_entity, b.currency)
        keys.add(key)
        batches_by_key[key].append(b)

    rows: list[ReconciliationRow] = []
    for entity, currency in sorted(keys):
        o_group = orders_by_key[(entity, currency)]
        c_group = comms_by_key[(entity, currency)]
        b_group = batches_by_key[(entity, currency)]
        orders_gross = sum(o.gross_amount_minor for o in o_group)

        estimated = 0
        locked = 0
        payable = 0
        reversed_total = 0
        confirmed_cash = 0
        non_withdrawable = 0
        frozen_total = 0
        orphans = 0
        orphan_comms = len(c_group) if entity == UNKNOWN_ENTITY else 0

        for entry in c_group:
            effective = (
                entry.confirmed_commission_minor
                if entry.confirmed_commission_minor is not None
                else entry.expected_commission_minor
            )
            if entry.status == "non_withdrawable_credit":
                # Explicitly isolated from withdrawable cash commissions.
                non_withdrawable += effective
                continue
            if entry.status == "estimated":
                estimated += entry.expected_commission_minor
                if entry.order_id in frozen_order_ids:
                    frozen_total += entry.expected_commission_minor
            elif entry.status == "locked":
                locked += effective
                confirmed_cash += effective
                if entry.order_id in frozen_order_ids:
                    frozen_total += effective
            elif entry.status == "payable":
                payable += effective
                confirmed_cash += effective
                if entry.order_id in frozen_order_ids:
                    frozen_total += effective
            elif entry.status == "reversed":
                orig = entry_status.get(entry.adjustment_ref or "")
                reversed_total += effective
                if orig == "non_withdrawable_credit":
                    non_withdrawable += effective
                elif orig == "estimated":
                    estimated += entry.expected_commission_minor
                    if entry.order_id in frozen_order_ids:
                        frozen_total += entry.expected_commission_minor
                elif orig in ("locked", "payable"):
                    confirmed_cash += effective
                    if entry.order_id in frozen_order_ids:
                        frozen_total += effective
                else:
                    orphans += 1

        gross_payout = sum(b.gross_payout_minor for b in b_group)
        bank_fee = sum(b.bank_fee_minor for b in b_group)
        net_received = sum(b.net_received_minor for b in b_group)
        variance = net_received - confirmed_cash
        batches_count = len(b_group)
        reconciled_count = sum(1 for b in b_group if b.reconciled_at is not None)
        if variance != 0 or orphans > 0 or orphan_comms > 0:
            recon_status: ReconciliationStatus = "variance"
        elif (
            batches_count == 0
            or reconciled_count < batches_count
            or (
                confirmed_cash == 0
                and net_received == 0
                and (len(o_group) > 0 or estimated != 0 or non_withdrawable != 0)
            )
        ):
            # C05: Never report 0 == 0 as balanced when external partner statements/settlement batches are absent.
            recon_status = "pending_external_reconciliation"
        else:
            recon_status = "balanced"

        rows.append(ReconciliationRow(
            currency=currency,
            legal_entity=entity,
            orders_count=len(o_group),
            orders_gross_minor=orders_gross,
            commission_estimated_minor=estimated,
            commission_locked_minor=locked,
            commission_payable_minor=payable,
            commission_reversed_minor=reversed_total,
            commission_confirmed_cash_minor=confirmed_cash,
            non_withdrawable_credit_minor=non_withdrawable,
            frozen_commission_minor=frozen_total,
            settlement_gross_minor=gross_payout,
            settlement_bank_fee_minor=bank_fee,
            settlement_net_received_minor=net_received,
            variance_minor=variance,
            orphan_reversals=orphans,
            orphan_commissions=orphan_comms,
            settlement_batches_count=batches_count,
            reconciled_batches_count=reconciled_count,
            reconciliation_status=recon_status,
        ))
    return tuple(rows)


class CommerceStore:
    """Thread-safe commerce console store with optional live pause callback.

    When `configured=False` (default when no DB/upstream is wired), `/admin/commerce` honestly
    displays an empty unconfigured state and NEVER fabricates production orders.
    """

    def __init__(
        self,
        *,
        configured: bool = False,
        source_label: str | None = None,
        orders: Iterable[CommerceOrderView] = (),
        commissions: Iterable[CommissionLedgerView] = (),
        settlements: Iterable[SettlementBatchView] = (),
        anomalies: Iterable[CrossOrderAnomaly] = (),
        pause_states: Iterable[PauseState] = (),
        on_pause_change: PauseCallback | None = None,
        read_pause_state: PauseReadbackCallback | None = None,
        user_ref_hmac_key: bytes | None = None,
    ) -> None:
        self._lock = RLock()
        self._pause_lock = Lock()
        self.configured = configured
        self.source_label = source_label or ("实时注入仓储（live store）" if configured else "未接入数据源（unconfigured empty state）")
        self._on_pause_change = on_pause_change
        self._read_pause_state = read_pause_state
        self.user_ref_hmac_key = user_ref_hmac_key if user_ref_hmac_key is not None else _USER_REF_HMAC_KEY
        self._orders: dict[str, CommerceOrderView] = {o.order_id: o for o in orders}
        self._commissions: list[CommissionLedgerView] = list(commissions)
        self._settlements: list[SettlementBatchView] = list(settlements)
        self._anomalies: dict[str, CrossOrderAnomaly] = {a.anomaly_id: a for a in anomalies}
        self._pause_states: dict[tuple[str, str], PauseState] = {
            (p.scope_type, p.scope_key): p for p in pause_states
        }
        self._freezes: dict[str, CommissionFreeze] = {}
        self._audit: list[CommerceAuditEntry] = []

    @property
    def pause_configured(self) -> bool:
        """C02: Pause controls require BOTH live order-service persistence AND read-back verification.

        A read-only store (`configured=True` without `on_pause_change` + `read_pause_state`) MUST fail closed.
        """
        return self._on_pause_change is not None and self._read_pause_state is not None

    def add_order(self, order: CommerceOrderView) -> None:
        with self._lock:
            self._orders[order.order_id] = order

    def get_order(self, order_id: str) -> CommerceOrderView | None:
        with self._lock:
            return self._orders.get(order_id)

    def get_order_status(self, order_id: str) -> str | None:
        with self._lock:
            order = self._orders.get(order_id)
            return None if order is None else order.fulfillment_status

    def is_order_dispute_frozen(self, order_id: str) -> bool:
        with self._lock:
            order = self._orders.get(order_id)
            if order is not None and order.dispute_frozen:
                return True
            return order_id in self._freezes

    def add_commission(self, entry: CommissionLedgerView) -> None:
        if entry.status not in COMMISSION_STATUSES:
            raise CommerceError("invalid_commission_status")
        with self._lock:
            # Strictly append-only: duplicate entry_id rejected.
            if any(c.entry_id == entry.entry_id for c in self._commissions):
                raise CommerceError("duplicate_commission_entry")
            if entry.status == "reversed":
                if not entry.adjustment_ref:
                    raise CommerceError("invalid_reversal_ref")
                orig = next((c for c in self._commissions if c.entry_id == entry.adjustment_ref), None)
                if orig is None or orig.status == "reversed":
                    raise CommerceError("invalid_reversal_ref")
                if orig.order_id != entry.order_id or orig.currency != entry.currency:
                    raise CommerceError("reversal_mismatch")
                if (
                    entry.eligible_base_minor > 0
                    or entry.expected_commission_minor > 0
                    or (entry.confirmed_commission_minor is not None and entry.confirmed_commission_minor > 0)
                    or (
                        entry.expected_commission_minor >= 0
                        and (entry.confirmed_commission_minor is None or entry.confirmed_commission_minor >= 0)
                    )
                ):
                    raise CommerceError("reversal_must_be_negative")
            else:
                if entry.adjustment_ref is not None:
                    raise CommerceError("adjustment_ref_only_for_reversal")
                if (
                    entry.eligible_base_minor < 0
                    or entry.expected_commission_minor < 0
                    or (entry.confirmed_commission_minor is not None and entry.confirmed_commission_minor < 0)
                ):
                    raise CommerceError("commission_must_be_non_negative")
            self._commissions.append(entry)

    def add_settlement(self, batch: SettlementBatchView) -> None:
        with self._lock:
            if any(b.statement_ref == batch.statement_ref for b in self._settlements):
                raise CommerceError("duplicate_statement_ref")
            self._settlements.append(batch)

    def add_anomaly(self, anomaly: CrossOrderAnomaly) -> None:
        with self._lock:
            self._anomalies[anomaly.anomaly_id] = anomaly

    def record_audit(
        self, timestamp: int, actor: str, action: str, target_ref: str, outcome: str, reason: str | None = None,
    ) -> None:
        with self._lock:
            self._audit.append(CommerceAuditEntry(
                timestamp=timestamp,
                actor=scrub_pii(actor, max_len=48),
                action=scrub_pii(action, max_len=48),
                target_ref=scrub_pii(target_ref, max_len=80),
                outcome=scrub_pii(outcome, max_len=32),
                reason=scrub_reason(reason),
            ))

    def recent_audit(self, limit: int = 40) -> tuple[CommerceAuditEntry, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            return tuple(reversed(self._audit[-bounded:]))

    def list_orders(
        self, *, entity: str = "all", mode: str = "all", status: str = "all",
    ) -> tuple[CommerceOrderView, ...]:
        with self._lock:
            rows = [
                o for o in self._orders.values()
                if (entity == "all" or o.legal_entity == entity)
                and (mode == "all" or o.mode == mode)
                and (status == "all" or o.fulfillment_status == status)
            ]
            rows.sort(key=lambda o: (o.updated_at, o.created_at, o.order_id), reverse=True)
            return tuple(rows)

    def list_commissions_for_order(self, order_id: str) -> tuple[CommissionLedgerView, ...]:
        with self._lock:
            return tuple(c for c in self._commissions if c.order_id == order_id)

    def freeze_for_redemption_conflict(
        self,
        *,
        order_id: str,
        merchant_id: str,
        voucher_code: str,
        order_status: str,
        timestamp: int,
    ) -> CrossOrderAnomaly:
        """Record redemption/refund conflict and freeze commission settlement without mutating history."""
        safe_order = scrub_pii(order_id, max_len=64)
        safe_merchant = scrub_pii(merchant_id, max_len=48)
        masked_voucher = f"****{voucher_code[-2:]}" if len(voucher_code) >= 2 else "****"
        reason = f"核销冲突冻结佣金：订单 {safe_order} 状态 {order_status}，以发行方最终状态为准"
        with self._lock:
            if safe_order not in self._freezes:
                self._freezes[safe_order] = CommissionFreeze(
                    order_id=safe_order,
                    reason=reason,
                    voucher_ref=masked_voucher,
                    frozen_at=timestamp,
                )
            existing = self._orders.get(safe_order)
            if existing is not None and not existing.dispute_frozen:
                self._orders[safe_order] = replace(existing, dispute_frozen=True, updated_at=timestamp)
            anomaly_id = f"conflict:{safe_order}:{hashlib.sha256(f'{safe_merchant}:{voucher_code}'.encode()).hexdigest()[:8]}"
            anomaly = self._anomalies.get(anomaly_id)
            if anomaly is None:
                anomaly = CrossOrderAnomaly(
                    anomaly_id=anomaly_id,
                    kind="redemption_refund_conflict",
                    severity="critical",
                    order_id=safe_order,
                    trip_id=existing.trip_id if existing is not None else None,
                    summary=f"商户 {safe_merchant} 尝试核销券 {masked_voucher} 时订单处于 {order_status} 或争议冻结状态，已拒绝核销并冻结对应佣金结算。",
                    recommended_action="以发行方/支付渠道最终状态为准，核对完成后再决定解冻或写入负向冲正分录（禁止直接覆盖历史佣金账）。",
                    detected_at=timestamp,
                )
                self._anomalies[anomaly_id] = anomaly
                self.record_audit(timestamp, "redeem_portal", "redemption_refund_conflict", safe_order, "frozen", reason)
            return anomaly

    def pause_states(self) -> tuple[PauseState, ...]:
        with self._lock:
            return tuple(sorted(self._pause_states.values(), key=lambda p: (p.scope_type, p.scope_key)))

    def is_category_paused(self, category: str) -> bool:
        with self._lock:
            state = self._pause_states.get(("category", category))
            return bool(state and state.paused)

    def is_supplier_paused(self, supplier: str) -> bool:
        with self._lock:
            state = self._pause_states.get(("supplier", supplier))
            return bool(state and state.paused)

    def is_new_sale_allowed(self, category: str, supplier: str) -> bool:
        """Fail-closed when either the category or the supplier is paused."""
        if not self.configured:
            return False
        return not self.is_category_paused(category) and not self.is_supplier_paused(supplier)

    def is_post_purchase_allowed(self, action: str) -> bool:
        """Read, voucher access, cancel, refund, and reconcile ALWAYS remain available."""
        return action in POST_PURCHASE_ACTIONS

    def set_pause_state(
        self,
        *,
        scope_type: str,
        scope_key: str,
        paused: bool,
        reason: str,
        actor: str,
        timestamp: int,
    ) -> PauseState:
        if scope_type not in ("category", "supplier"):
            raise CommerceError("invalid_scope_type")
        key = scope_key.strip().lower()
        if scope_type == "category":
            if key not in CATEGORIES:
                raise CommerceError("invalid_category")
        elif not SCOPE_KEY_RE.fullmatch(key):
            raise CommerceError("invalid_supplier")
        clean_reason = scrub_reason(reason, required=True)
        assert clean_reason is not None
        if not self.pause_configured:
            outcome = "readonly_store" if self.configured else "unconfigured"
            self.record_audit(
                timestamp, actor,
                "pause_new_sales" if paused else "resume_new_sales",
                f"{scope_type}:{key}",
                outcome,
                clean_reason,
            )
            raise CommerceUnconfiguredError(
                "pause_readonly_store" if self.configured else "pause_backend_unconfigured"
            )
        # Serialize external pause persistence + read-back verification under a dedicated lock OUTSIDE
        # self._lock so reads, order lookup, and /redeem are never blocked by upstream jitter.
        with self._pause_lock:
            assert self._on_pause_change is not None and self._read_pause_state is not None
            try:
                self._on_pause_change(scope_type, key, paused, clean_reason, actor)
            except Exception as exc:
                self.record_audit(
                    timestamp, actor,
                    "pause_new_sales" if paused else "resume_new_sales",
                    f"{scope_type}:{key}",
                    "callback_failed",
                    clean_reason,
                )
                raise PauseCallbackError("pause_callback_failed") from exc
            try:
                observed = self._read_pause_state(scope_type, key)
            except Exception as exc:
                self.record_audit(
                    timestamp, actor,
                    "pause_new_sales" if paused else "resume_new_sales",
                    f"{scope_type}:{key}",
                    "readback_failed",
                    clean_reason,
                )
                raise PauseReadbackError("pause_readback_failed") from exc
            if type(observed) is not bool or observed is not paused:
                self.record_audit(
                    timestamp, actor,
                    "pause_new_sales" if paused else "resume_new_sales",
                    f"{scope_type}:{key}",
                    "readback_mismatch",
                    clean_reason,
                )
                raise PauseReadbackError("pause_readback_mismatch")
            state = PauseState(
                scope_type=scope_type,
                scope_key=key,
                paused=paused,
                reason=clean_reason,
                updated_by=scrub_pii(actor, max_len=48),
                updated_at=timestamp,
            )
            with self._lock:
                self._pause_states[(scope_type, key)] = state
                self.record_audit(
                    timestamp, actor,
                    "pause_new_sales" if paused else "resume_new_sales",
                    f"{scope_type}:{key}",
                    "success",
                    clean_reason,
                )
            return state

    def frozen_order_ids(self) -> frozenset[str]:
        with self._lock:
            ids = set(self._freezes.keys())
            for o in self._orders.values():
                if o.dispute_frozen:
                    ids.add(o.order_id)
            return frozenset(ids)

    def aggregate_anomalies(self, *, entity: str = "all") -> tuple[CrossOrderAnomaly, ...]:
        """Aggregate explicit anomalies plus derived UNKNOWN, hotel/transfer, and ledger variance alerts."""
        with self._lock:
            order_map = dict(self._orders)
            explicit = list(self._anomalies.values())
            freezes = dict(self._freezes)
            comm_list = list(self._commissions)
            batch_list = list(self._settlements)

        frozen_ids = frozenset(freezes.keys()) | frozenset(o.order_id for o in order_map.values() if o.dispute_frozen)
        results: dict[str, CrossOrderAnomaly] = {}
        for item in explicit:
            ord_obj = order_map.get(item.order_id)
            if entity != "all" and ord_obj is not None and ord_obj.legal_entity != entity:
                continue
            results[item.anomaly_id] = item

        # 1. UNKNOWN timeout orders (never blind-retry).
        by_trip: defaultdict[str, list[CommerceOrderView]] = defaultdict(list)
        for order in order_map.values():
            if entity != "all" and order.legal_entity != entity:
                continue
            if order.trip_id:
                by_trip[order.trip_id].append(order)
            if order.fulfillment_status == "UNKNOWN":
                aid = f"unknown:{order.order_id}"
                missing_sup_id = not (order.supplier_order_id and order.supplier_order_id.strip())
                results.setdefault(aid, CrossOrderAnomaly(
                    anomaly_id=aid,
                    kind="unknown_timeout",
                    severity="critical" if missing_sup_id else "high",
                    order_id=order.order_id,
                    trip_id=order.trip_id,
                    summary=(
                        f"订单 {order.order_id}（{order.supplier_id}）处于 UNKNOWN 超时待核实且缺少供应商单号（已入人工跟进）。"
                        if missing_sup_id
                        else f"订单 {order.order_id}（{order.supplier_id}）处于 UNKNOWN 超时待核实状态。"
                    ),
                    recommended_action=(
                        "按平台业务引用（client_request_id）向供应商反查并人工跟进核实；严禁盲目重试下单。"
                        if missing_sup_id
                        else "先凭原单号向供应商查单或等待 Webhook 终态回执；严禁盲目重试下单。"
                    ),
                    detected_at=order.updated_at or order.created_at,
                ))

        # 2. Hotel cancelled/failed/refunding with active linked transfer on same trip.
        for trip_id, trip_orders in by_trip.items():
            disrupted_hotels = [
                o for o in trip_orders
                if o.product_type == "hotel" and o.fulfillment_status in ("FAILED", "REFUNDING", "REFUNDED")
            ]
            active_transfers = [
                o for o in trip_orders
                if o.product_type == "transfer" and o.fulfillment_status in (
                    "QUOTED", "PAYMENT_PENDING", "PAID", "BOOKING", "CONFIRMED", "UNKNOWN",
                )
            ]
            for hotel in disrupted_hotels:
                for transfer in active_transfers:
                    aid = f"trip-transfer:{hotel.order_id}:{transfer.order_id}"
                    results.setdefault(aid, CrossOrderAnomaly(
                        anomaly_id=aid,
                        kind="linked_transfer_anomaly",
                        severity="high",
                        order_id=transfer.order_id,
                        related_order_id=hotel.order_id,
                        trip_id=trip_id,
                        summary=(
                            f"行程 {trip_id} 酒店单 {hotel.order_id} 已 {hotel.fulfillment_status}，"
                            f"但关联接机单 {transfer.order_id} 仍为 {transfer.fulfillment_status}（可能仍指向旧酒店）。"
                        ),
                        recommended_action="核实旅客新酒店/航班安排，联系承运方改派或协助发起退改。",
                        detected_at=max(hotel.updated_at, transfer.updated_at),
                    ))

        # 3. Three-ledger reconciliation variances & non-withdrawable credits.
        recons = compute_reconciliations(
            order_map.values(), comm_list, batch_list,
            frozen_order_ids=frozen_ids, entity_filter=entity,
        )
        for rec in recons:
            if rec.orphan_commissions > 0 or rec.legal_entity == UNKNOWN_ENTITY:
                aid = f"orphan-comm:{rec.currency}"
                results.setdefault(aid, CrossOrderAnomaly(
                    anomaly_id=aid,
                    kind="ledger_variance",
                    severity="high",
                    order_id=f"{UNKNOWN_ENTITY}-{rec.currency}",
                    summary=(
                        f"发现 {rec.orphan_commissions} 条未关联订单的孤儿佣金分录（{rec.currency}），"
                        f"已隔离至未知主体 {UNKNOWN_ENTITY}，未静默归入 HK。"
                    ),
                    recommended_action="核对缺失订单号或同步延迟，补齐订单归属后再重算三本账对账。",
                    detected_at=0,
                ))
            if rec.variance_minor != 0:
                aid = f"variance:{rec.legal_entity}:{rec.currency}"
                results.setdefault(aid, CrossOrderAnomaly(
                    anomaly_id=aid,
                    kind="ledger_variance",
                    severity="medium",
                    order_id=f"{rec.legal_entity}-{rec.currency}",
                    summary=(
                        f"{rec.legal_entity}（{rec.currency}）实收净额与已确认现金佣金存在差异："
                        f"{_format_minor(rec.variance_minor, rec.currency)}。"
                    ),
                    recommended_action="核对银行结汇手续费、在途打款批次与冲正分录，确认非漏账后归档。",
                    detected_at=0,
                ))
            if rec.non_withdrawable_credit_minor != 0:
                aid = f"credit:{rec.legal_entity}:{rec.currency}"
                results.setdefault(aid, CrossOrderAnomaly(
                    anomaly_id=aid,
                    kind="non_withdrawable_credit",
                    severity="info",
                    order_id=f"{rec.legal_entity}-{rec.currency}",
                    summary=(
                        f"{rec.legal_entity}（{rec.currency}）存在不可提现上游信用额度 "
                        f"{_format_minor(rec.non_withdrawable_credit_minor, rec.currency)}，已与现金佣金隔离统计。"
                    ),
                    recommended_action="仅可用于抵扣后续采购成本，禁止计入可提现现金收入。",
                    detected_at=0,
                ))

        rank = {"critical": 0, "high": 1, "medium": 2, "info": 3}
        return tuple(sorted(results.values(), key=lambda a: (rank.get(a.severity, 9), -a.detected_at, a.anomaly_id)))


def _status_badge(status: str) -> str:
    cls = "pk-badge-muted"
    if status == "CONFIRMED":
        cls = "pk-badge-ok"
    elif status in ("UNKNOWN", "FAILED", "REFUNDING"):
        cls = "pk-badge-danger"
    elif status in ("PAID", "BOOKING", "PARTIALLY_REFUNDED", "PAYMENT_PENDING"):
        cls = "pk-badge-warn"
    return f'<span class="pk-badge {cls}">{_esc(status)}</span>'


def _severity_badge(severity: str) -> str:
    cls = {
        "critical": "pk-badge-danger",
        "high": "pk-badge-danger",
        "medium": "pk-badge-warn",
        "info": "pk-badge-muted",
    }.get(severity, "pk-badge-muted")
    return f'<span class="pk-badge {cls}">{_esc(SEVERITY_LABELS.get(severity, severity))}</span>'


def _render_commerce_page(
    session: Session,
    store: CommerceStore,
    *,
    entity_filter: str,
    mode_filter: str,
    status_filter: str,
    notice: str = "",
    error_notice: str = "",
    status_code: int = 200,
) -> Response:
    can_write = session.role in BILLING_WRITE_ROLES
    can_audit = session.role in AUDIT_READ_ROLES
    orders = store.list_orders(entity=entity_filter, mode=mode_filter, status=status_filter)
    with store._lock:
        all_orders = tuple(store._orders.values())
        all_comms = tuple(store._commissions)
        all_batches = tuple(store._settlements)
    frozen_ids = store.frozen_order_ids()
    recons = compute_reconciliations(
        all_orders, all_comms, all_batches,
        frozen_order_ids=frozen_ids, entity_filter=entity_filter,
    )
    anomalies = store.aggregate_anomalies(entity=entity_filter)
    pause_states = store.pause_states()
    audits = store.recent_audit(limit=30) if can_audit else ()

    notice_html = f'<p class="notice" role="status">{_esc(notice)}</p>' if notice else ""
    error_html = f'<p class="error" role="alert">{_esc(error_notice)}</p>' if error_notice else ""

    if store.configured:
        source_banner = (
            f'<p class="notice cm-source-banner" role="status">'
            f'<strong>数据源状态：</strong>{_esc(store.source_label)} · '
            f'零 PII 脱敏已启用（不展示护照号 / 出生日期 / 卡号 / CVV / 明文邮箱或手机号）。</p>'
        )
    else:
        source_banner = (
            '<section class="panel dash-unavailable cm-empty-banner" role="status">'
            '<strong>交易台数据源未接入（Unconfigured Empty State）</strong>'
            '<p class="muted">当前未连接 <code>cj_commerce_orders</code> / 三本账实时仓储。'
            '本页严格展示空态，<strong>绝不伪造任何真实生产订单或营收数据</strong>。'
            '待仓储或适配通道接入后自动切换为实时视图；暂停新售控制仍严格保障查单与退款路径可用。</p>'
            '</section>'
        )

    entity_opts = {"all": "全部主体", **LEGAL_ENTITY_LABELS}
    mode_opts = {"all": "全部层级", **{m: MODE_LABELS[m] for m in FILTER_MODES}}
    status_opts = {"all": "全部状态", **{s: ORDER_STATUS_LABELS[s] for s in ORDER_STATUSES}}
    filter_html = f'''
      <form class="panel cm-filters" method="get" action="{PATH}" aria-label="筛选交易订单">
        <label>法定主体<select name="entity">{pages.select_options(entity_opts, entity_filter)}</select></label>
        <label>履约层级<select name="mode">{pages.select_options(mode_opts, mode_filter)}</select></label>
        <label>订单状态<select name="status">{pages.select_options(status_opts, status_filter)}</select></label>
        <div class="cm-filter-actions">
          <button type="submit">筛选</button>
          <a class="cm-reset-link" href="{PATH}">重置</a>
        </div>
      </form>'''

    # Reconciliation KPI & table
    if recons:
        recon_cards = []
        recon_rows = []
        for rec in recons:
            if rec.reconciliation_status == "balanced":
                diff_badge = '<span class="pk-badge pk-badge-ok" data-reconciliation-status="balanced">对账平衡</span>'
                diff_sub_note = ""
            elif rec.reconciliation_status == "pending_external_reconciliation":
                diff_badge = '<span class="pk-badge pk-badge-warn" data-reconciliation-status="pending_external_reconciliation">待外部核账</span>'
                diff_sub_note = "pending_external_reconciliation"
            else:
                diff_badge = '<span class="pk-badge pk-badge-danger" data-reconciliation-status="variance">存在差异</span>'
                diff_sub_note = ""
            frozen_badge = (
                f' <span class="pk-badge pk-badge-warn">冻结 {_esc(_format_minor(rec.frozen_commission_minor, rec.currency))}</span>'
                if rec.frozen_commission_minor else ""
            )
            credit_badge = (
                f' <span class="pk-badge pk-badge-muted">不可提现信用 {_esc(_format_minor(rec.non_withdrawable_credit_minor, rec.currency))}</span>'
                if rec.non_withdrawable_credit_minor else ""
            )
            recon_cards.append(f'''
              <article class="cm-kpi-card">
                <div class="cm-kpi-head">
                  <strong>{_esc(LEGAL_ENTITY_LABELS.get(rec.legal_entity, rec.legal_entity))} · {_esc(rec.currency)}</strong>
                  {diff_badge}
                </div>
                <dl class="cm-kpi-dl">
                  <div><dt>旅客订单总额</dt><dd><code>{_esc(_format_minor(rec.orders_gross_minor, rec.currency))}</code>（{_esc(rec.orders_count)} 单）</dd></div>
                  <div><dt>已确认现金佣金</dt><dd><code>{_esc(_format_minor(rec.commission_confirmed_cash_minor, rec.currency))}</code></dd></div>
                  <div><dt>银行实收净额</dt><dd><code>{_esc(_format_minor(rec.settlement_net_received_minor, rec.currency))}</code></dd></div>
                  <div><dt>对账差异</dt><dd><code class="{"cm-neg" if rec.variance_minor != 0 else ""}">{_esc(_format_minor(rec.variance_minor, rec.currency))}</code></dd></div>
                  <div><dt>不可提现上游信用</dt><dd><code>{_esc(_format_minor(rec.non_withdrawable_credit_minor, rec.currency))}</code></dd></div>
                </dl>
                <div class="cm-badges">{frozen_badge}{credit_badge}</div>
              </article>''')
            recon_rows.append(
                f'<tr>'
                f'<td data-label="主体/币种"><code>{_esc(rec.legal_entity)} · {_esc(rec.currency)}</code></td>'
                f'<td data-label="订单账总额"><code>{_esc(_format_minor(rec.orders_gross_minor, rec.currency))}</code></td>'
                f'<td data-label="预计佣金 estimated"><code>{_esc(_format_minor(rec.commission_estimated_minor, rec.currency))}</code></td>'
                f'<td data-label="锁定 locked"><code>{_esc(_format_minor(rec.commission_locked_minor, rec.currency))}</code></td>'
                f'<td data-label="应付 payable"><code>{_esc(_format_minor(rec.commission_payable_minor, rec.currency))}</code></td>'
                f'<td data-label="冲正 reversed"><code>{_esc(_format_minor(rec.commission_reversed_minor, rec.currency))}</code></td>'
                f'<td data-label="不可提现信用"><code>{_esc(_format_minor(rec.non_withdrawable_credit_minor, rec.currency))}</code></td>'
                f'<td data-label="实收净额 / 手续费"><code>{_esc(_format_minor(rec.settlement_net_received_minor, rec.currency))}</code>'
                f'<small class="cm-sub">费 {_esc(_format_minor(rec.settlement_bank_fee_minor, rec.currency))}</small></td>'
                f'<td data-label="差异">{diff_badge}<small class="cm-sub"><code>{_esc(_format_minor(rec.variance_minor, rec.currency))}</code>'
                f'{f" · {_esc(diff_sub_note)}" if diff_sub_note else ""}</small></td>'
                f'</tr>'
            )
        recon_html = f'''
          <section class="panel cm-section" aria-label="三本账对账差异面板">
            <h2>三本账对账差异（Orders vs Commission vs Settlement）</h2>
            <p class="muted"><code>non_withdrawable_credit</code>（不可提现上游信用/返点额度）严格与现金佣金隔离展示，绝不虚增可提现收入；冲正只追加负分录。</p>
            <div class="cm-kpi-grid">{"".join(recon_cards)}</div>
            <div class="wb-table-scroll cm-table-wrap">
              <table class="cm-stack-table">
                <thead><tr>
                  <th scope="col">主体 / 币种</th><th scope="col">订单账总额</th>
                  <th scope="col">estimated</th><th scope="col">locked</th><th scope="col">payable</th>
                  <th scope="col">reversed</th><th scope="col">不可提现信用</th>
                  <th scope="col">银行实收净额</th><th scope="col">差异告警</th>
                </tr></thead>
                <tbody>{"".join(recon_rows)}</tbody>
              </table>
            </div>
          </section>'''
    else:
        recon_html = '''
          <section class="panel cm-section" aria-label="三本账对账差异面板">
            <h2>三本账对账差异（Orders vs Commission vs Settlement）</h2>
            <p class="muted">暂无订单、佣金或结算批次记录。<code>estimated</code> / <code>locked</code> / <code>payable</code> / <code>reversed</code> / <code>non_withdrawable_credit</code> 在有真实数据后自动汇总。</p>
          </section>'''

    # Cross-order anomalies
    if anomalies:
        anom_cards = "".join(
            f'''<article class="cm-anomaly-card cm-sev-{_esc(a.severity)}">
              <div class="cm-anomaly-head">
                {_severity_badge(a.severity)}
                <strong>{_esc(ANOMALY_KIND_LABELS.get(a.kind, a.kind))}</strong>
              </div>
              <p class="cm-anomaly-summary">{_esc(scrub_pii(a.summary, max_len=360))}</p>
              <p class="cm-anomaly-meta">
                <span>主单：<code>{_esc(scrub_pii(a.order_id, max_len=64))}</code></span>
                {f'<span>关联单：<code>{_esc(scrub_pii(a.related_order_id, max_len=64))}</code></span>' if a.related_order_id else ''}
                {f'<span>行程：<code>{_esc(scrub_pii(a.trip_id, max_len=64))}</code></span>' if a.trip_id else ''}
              </p>
              <p class="muted cm-anomaly-action"><strong>处置建议：</strong>{_esc(scrub_pii(a.recommended_action, max_len=280))}</p>
            </article>'''
            for a in anomalies
        )
        anomaly_html = f'''
          <section class="panel cm-section" aria-label="跨订单异常聚合">
            <h2>跨订单异常聚合（共 {len(anomalies)} 项）</h2>
            <div class="cm-anomaly-grid">{anom_cards}</div>
          </section>'''
    else:
        anomaly_html = '''
          <section class="panel cm-section" aria-label="跨订单异常聚合">
            <h2>跨订单异常聚合</h2>
            <p class="muted">当前无 <code>UNKNOWN</code> 超时待核实、核销退款冲突或关联接机异常。</p>
          </section>'''

    # Pause New Sales controls
    pause_rows = "".join(
        f'<tr>'
        f'<td data-label="范围"><code>{_esc(p.scope_type)}</code></td>'
        f'<td data-label="标识"><code>{_esc(p.scope_key)}</code></td>'
        f'<td data-label="状态">{"<span class=\"pk-badge pk-badge-danger\">已暂停新售</span>" if p.paused else "<span class=\"pk-badge pk-badge-ok\">新售正常</span>"}</td>'
        f'<td data-label="审计原因">{_esc(scrub_pii(p.reason))}</td>'
        f'<td data-label="操作人/时间"><code>{_esc(p.updated_by)}</code><small class="cm-sub">{_esc(_format_ts(p.updated_at))}</small></td>'
        f'</tr>'
        for p in pause_states
    ) or '<tr><td colspan="5">暂无显式新售暂停记录（所有品类与供应商默认仍遵循底层特性开关门控）。</td></tr>'

    if can_write:
        cat_opts = {c: f"{CATEGORY_LABELS[c]}（{c}）" for c in CATEGORIES}
        sup_opts = {s: s for s in KNOWN_SUPPLIERS}
        disabled_attr = "" if store.pause_configured else " disabled"
        unconfigured_pause_note = (
            ""
            if store.pause_configured
            else (
                (
                    '<p class="notice" role="status"><strong>只读仓储模式：</strong>'
                    '当前仅接入只读数据源，未连接接单服务停售持久化与回读校验接口，以下表单已禁用；'
                    '直接 POST 将返回 <code>503</code>（fail-closed，绝不伪造成功状态）。</p>'
                )
                if store.configured
                else (
                    '<p class="notice" role="status"><strong>未接入后端：</strong>'
                    '当前数据源与停新售回调均未接入，以下表单已禁用；直接 POST 亦将返回 <code>503</code>（绝不伪造成功状态）。</p>'
                )
            )
        )
        pause_form_html = f'''
          {unconfigured_pause_note}
          <div class="cm-pause-forms">
            <form class="cm-pause-form" method="post" action="{PAUSE_PATH}">
              {pages.csrf_field(session.csrf)}
              <input type="hidden" name="scope_type" value="category">
              <h3>品类新售控制</h3>
              <label>品类<select name="scope_key"{disabled_attr}>{pages.select_options(cat_opts)}</select></label>
              <label>审计原因（必填）<input name="reason" maxlength="280" required{disabled_attr} placeholder="例如：供应商维护中，临时暂停新售"></label>
              <div class="buttons">
                <button type="submit" name="paused" value="1" class="danger"{disabled_attr}>一键停新售（Pause New Sales）</button>
                <button type="submit" name="paused" value="0" class="secondary"{disabled_attr}>恢复新售</button>
              </div>
            </form>
            <form class="cm-pause-form" method="post" action="{PAUSE_PATH}">
              {pages.csrf_field(session.csrf)}
              <input type="hidden" name="scope_type" value="supplier">
              <h3>供应商新售控制</h3>
              <label>供应商<select name="scope_key"{disabled_attr}>{pages.select_options(sup_opts)}</select></label>
              <label>审计原因（必填）<input name="reason" maxlength="280" required{disabled_attr} placeholder="例如：接口超时率异常，暂停新售"></label>
              <div class="buttons">
                <button type="submit" name="paused" value="1" class="danger"{disabled_attr}>一键停新售（Pause New Sales）</button>
                <button type="submit" name="paused" value="0" class="secondary"{disabled_attr}>恢复新售</button>
              </div>
            </form>
          </div>'''
    else:
        pause_form_html = '<p class="muted">当前角色仅只读查看；暂停/恢复新售仅限 <code>admin</code> / <code>ops</code>。</p>'

    pause_html = f'''
      <section class="panel cm-section" aria-label="品类与供应商一键停新售">
        <h2>品类 / 供应商一键停新售（Pause New Sales）</h2>
        <p class="notice"><strong>合规与连续性保障：</strong>暂停新售仅阻断新下单与新报价，<strong>查单、凭证查看、取消与退款通道始终保持可用（read / refund unaffected）</strong>。</p>
        {pause_form_html}
        <div class="wb-table-scroll cm-table-wrap">
          <table class="cm-stack-table">
            <thead><tr>
              <th scope="col">范围</th><th scope="col">标识</th><th scope="col">状态</th>
              <th scope="col">审计原因</th><th scope="col">操作人 / 时间</th>
            </tr></thead>
            <tbody>{pause_rows}</tbody>
          </table>
        </div>
      </section>'''

    # Orders table
    order_rows = []
    for o in orders:
        cat = PRODUCT_TO_CATEGORY.get(o.product_type, "affiliate")
        paused = store.is_category_paused(cat) or store.is_supplier_paused(o.supplier_id)
        pause_badge = '<span class="pk-badge pk-badge-warn">新售已停 · 查退可用</span>' if paused else ""
        freeze_badge = '<span class="pk-badge pk-badge-danger">争议冻结佣金</span>' if (o.order_id in frozen_ids) else ""
        safe_href = f"{ORDER_DETAIL_PREFIX}/{quote(o.order_id, safe='')}"
        order_rows.append(
            f'<tr>'
            f'<td data-label="订单号"><a href="{_esc(safe_href)}"><code>{_esc(scrub_pii(o.order_id, max_len=64))}</code></a>'
            f'<small class="cm-sub">用户：<code>{_esc(mask_user_ref(o.user_ref, hmac_key=store.user_ref_hmac_key))}</code></small></td>'
            f'<td data-label="主体/层级"><code>{_esc(o.legal_entity)}</code> · <code>{_esc(o.mode)}</code></td>'
            f'<td data-label="品类/供应商">{_esc(scrub_pii(o.product_type, max_len=64))}<small class="cm-sub"><code>{_esc(scrub_pii(o.supplier_id, max_len=64))}</code></small></td>'
            f'<td data-label="收款方 MoR">{_esc(scrub_pii(o.mor_entity, max_len=80))}</td>'
            f'<td data-label="金额"><code>{_esc(_format_minor(o.gross_amount_minor, o.currency))}</code></td>'
            f'<td data-label="状态">{_status_badge(o.fulfillment_status)}'
            f'<small class="cm-sub">付：{_esc(o.payment_status)} / 退：{_esc(o.refund_status)}</small>'
            f'<div class="cm-badges">{pause_badge}{freeze_badge}</div></td>'
            f'<td data-label="更新时间"><time>{_esc(_format_ts(o.updated_at or o.created_at))}</time></td>'
            f'</tr>'
        )
    orders_tbody = "".join(order_rows) or (
        '<tr><td colspan="7">当前筛选条件下暂无订单记录（未接入实时数据源时保持空态）。</td></tr>'
    )
    orders_html = f'''
      <section class="panel cm-section" aria-label="旅客订单账追踪总览">
        <h2>旅客订单账总览（共 {len(orders)} 单）</h2>
        <div class="wb-table-scroll cm-table-wrap">
          <table class="cm-stack-table">
            <thead><tr>
              <th scope="col">订单号</th><th scope="col">主体 / 层级</th>
              <th scope="col">品类 / 供应商</th><th scope="col">MoR</th>
              <th scope="col">金额</th><th scope="col">履约 / 退款状态</th><th scope="col">更新时间</th>
            </tr></thead>
            <tbody>{orders_tbody}</tbody>
          </table>
        </div>
      </section>'''

    audit_html = ""
    if can_audit:
        audit_rows = "".join(
            f'<tr>'
            f'<td data-label="时间"><time>{_esc(_format_ts(e.timestamp))}</time></td>'
            f'<td data-label="操作人"><code>{_esc(e.actor)}</code></td>'
            f'<td data-label="动作"><code>{_esc(e.action)}</code></td>'
            f'<td data-label="目标"><code>{_esc(e.target_ref)}</code></td>'
            f'<td data-label="结果"><code>{_esc(e.outcome)}</code></td>'
            f'<td data-label="原因">{_esc(e.reason or "—")}</td>'
            f'</tr>'
            for e in audits
        ) or '<tr><td colspan="6">暂无交易台操作审计记录。</td></tr>'
        audit_html = f'''
          <section class="panel cm-section" aria-label="交易台操作审计">
            <h2>交易台操作审计（只追加、已脱敏）</h2>
            <div class="wb-table-scroll cm-table-wrap">
              <table class="cm-stack-table">
                <thead><tr>
                  <th scope="col">时间（UTC）</th><th scope="col">操作人</th><th scope="col">动作</th>
                  <th scope="col">目标</th><th scope="col">结果</th><th scope="col">原因</th>
                </tr></thead>
                <tbody>{audit_rows}</tbody>
              </table>
            </div>
          </section>'''

    return pages.page(
        "Commerce 交易台",
        f'''
        <div class="cm-page">
          <div class="page-heading">
            <div>
              <div class="pk-kicker">ADR-0018 · WAVE C4b · THREE-LEDGER CONSOLE</div>
              <h1>Commerce 交易台</h1>
            </div>
            <a class="secondary cm-redeem-link" href="/redeem">合作商户核销页 /redeem →</a>
          </div>
          {notice_html}
          {error_html}
          {source_banner}
          {filter_html}
          {recon_html}
          {anomaly_html}
          {pause_html}
          {orders_html}
          {audit_html}
        </div>
        ''',
        session=session,
        status=status_code,
    )


def _render_order_detail(session: Session, store: CommerceStore, order: CommerceOrderView) -> Response:
    category = PRODUCT_TO_CATEGORY.get(order.product_type, "affiliate")
    new_sales_paused = store.is_category_paused(category) or store.is_supplier_paused(order.supplier_id)
    frozen = order.order_id in store.frozen_order_ids()
    comms = store.list_commissions_for_order(order.order_id)
    comm_rows = "".join(
        f'<tr>'
        f'<td data-label="分录 ID"><code>{_esc(c.entry_id)}</code></td>'
        f'<td data-label="状态"><code>{_esc(c.status)}</code></td>'
        f'<td data-label="预计佣金"><code>{_esc(_format_minor(c.expected_commission_minor, c.currency))}</code></td>'
        f'<td data-label="确认佣金"><code>{_esc(_format_minor(c.confirmed_commission_minor, c.currency) if c.confirmed_commission_minor is not None else "—")}</code></td>'
        f'<td data-label="冲正引用"><code>{_esc(c.adjustment_ref or "—")}</code></td>'
        f'</tr>'
        for c in comms
    ) or '<tr><td colspan="5">暂无关联佣金分录。</td></tr>'

    return pages.page(
        f"订单 {scrub_pii(order.order_id, max_len=64)}",
        f'''
        <div class="cm-page">
          <p><a href="{PATH}">← 返回 Commerce 交易台</a></p>
          <h1>订单详情 <code>{_esc(scrub_pii(order.order_id, max_len=64))}</code></h1>
          <p class="notice"><strong>售后通道状态：</strong>查单可用（<code>order_status: available</code>）· 退款可用（<code>refund: available</code>）· 新售状态：{"<strong>已暂停（read/refund unaffected）</strong>" if new_sales_paused else "<strong>跟随开关</strong>"}</p>
          {"<p class=\"error\" role=\"alert\"><strong>争议冻结：</strong>该订单存在核销/退款冲突，对应佣金结算已冻结，以发行方最终状态为准。</p>" if frozen else ""}
          <section class="panel cm-section">
            <h2>脱敏订单摘要</h2>
            <dl class="u360-dl">
              <dt>订单号</dt><dd><code>{_esc(scrub_pii(order.order_id, max_len=64))}</code></dd>
              <dt>用户引用（脱敏）</dt><dd><code>{_esc(mask_user_ref(order.user_ref, hmac_key=store.user_ref_hmac_key))}</code></dd>
              <dt>主体 / 层级</dt><dd><code>{_esc(order.legal_entity)}</code> · <code>{_esc(order.mode)}</code></dd>
              <dt>收款方 MoR</dt><dd>{_esc(scrub_pii(order.mor_entity, max_len=80))}</dd>
              <dt>品类 / 供应商</dt><dd>{_esc(scrub_pii(order.product_type, max_len=64))} · <code>{_esc(scrub_pii(order.supplier_id, max_len=64))}</code></dd>
              <dt>供应商单号</dt><dd><code>{_esc(scrub_pii(order.supplier_order_id, max_len=80) or "—")}</code></dd>
              <dt>金额</dt><dd><code>{_esc(_format_minor(order.gross_amount_minor, order.currency))}</code></dd>
              <dt>履约状态</dt><dd>{_status_badge(order.fulfillment_status)}</dd>
              <dt>支付 / 退款状态</dt><dd><code>{_esc(order.payment_status)}</code> / <code>{_esc(order.refund_status)}</code></dd>
              <dt>行程 ID</dt><dd><code>{_esc(scrub_pii(order.trip_id, max_len=80) or "—")}</code></dd>
              <dt>备注（已脱敏）</dt><dd>{_esc(scrub_pii(order.notes, max_len=280) or "—")}</dd>
              <dt>更新时间</dt><dd><time>{_esc(_format_ts(order.updated_at or order.created_at))}</time></dd>
            </dl>
          </section>
          <section class="panel cm-section">
            <h2>关联佣金账分录（只追加不可篡改）</h2>
            <div class="wb-table-scroll cm-table-wrap">
              <table class="cm-stack-table">
                <thead><tr>
                  <th scope="col">分录 ID</th><th scope="col">状态</th>
                  <th scope="col">预计佣金</th><th scope="col">确认佣金</th><th scope="col">冲正引用</th>
                </tr></thead>
                <tbody>{comm_rows}</tbody>
              </table>
            </div>
          </section>
        </div>
        ''',
        session=session,
    )


def register_commerce_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    store: CommerceStore,
) -> None:
    from .app import read_form, session_token

    @app.get(PATH)
    def commerce_home(request: Request) -> Response:
        rejection: Exception | None = None
        with auth.store.locked():
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in BILLING_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
            else:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        if rejection is not None:
            raise rejection
        entity = request.query_params.get("entity", "all")
        mode = request.query_params.get("mode", "all")
        status = request.query_params.get("status", "all")
        if (
            (entity != "all" and entity not in LEGAL_ENTITIES)
            or (mode != "all" and mode not in MODES)
            or (status != "all" and status not in ORDER_STATUSES)
            or any(k not in ("entity", "mode", "status") for k in request.query_params.keys())
            or any(len(request.query_params.getlist(k)) > 1 for k in ("entity", "mode", "status"))
        ):
            raise HTTPException(400, "筛选参数无效。")
        return _render_commerce_page(
            session, store,
            entity_filter=entity, mode_filter=mode, status_filter=status,
        )

    @app.get(ORDER_DETAIL_PREFIX + "/{order_id}")
    def commerce_order_detail(order_id: str, request: Request) -> Response:
        # Auth ALWAYS runs before validating path order_id format.
        rejection: Exception | None = None
        with auth.store.locked():
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in BILLING_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
            elif not ORDER_ID_RE.fullmatch(order_id):
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = HTTPException(400, "订单号格式无效。")
            else:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        if rejection is not None:
            raise rejection
        order = store.get_order(order_id)
        if order is None:
            raise HTTPException(404, "未找到该订单。")
        return _render_order_detail(session, store, order)

    @app.post(PAUSE_PATH)
    async def commerce_pause(request: Request) -> Response:
        fields = await read_form(request, origin, ("scope_type", "scope_key", "paused", "reason", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
                now = int(auth.clock())
                if session.role not in BILLING_WRITE_ROLES:
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.DENIED))
                    store.record_audit(now, session.username, "pause_new_sales", "denied_role", "denied", "role_not_allowed")
                    rejection = AccessDenied()
                elif fields["paused"] not in ("0", "1"):
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.DENIED))
                    rejection = HTTPException(400, "暂停状态参数无效。")
            if rejection is not None:
                raise rejection
            paused = fields["paused"] == "1"
            try:
                store.set_pause_state(
                    scope_type=fields["scope_type"].strip(),
                    scope_key=fields["scope_key"],
                    paused=paused,
                    reason=fields["reason"],
                    actor=session.username,
                    timestamp=now,
                )
            except CommerceError as exc:
                with auth.store.locked():
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.DENIED))
                return _render_commerce_page(
                    session, store,
                    entity_filter="all", mode_filter="all", status_filter="all",
                    error_notice=f"停新售操作未通过校验：{exc}",
                    status_code=400,
                )
            except CommerceUnconfiguredError:
                with auth.store.locked():
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.DENIED))
                msg = (
                    "当前交易台为只读仓储，未接入接单服务停售持久化与回读校验接口，操作未生效（fail-closed）。"
                    if store.configured
                    else "停新售后端与数据源均未接入，操作未生效（未写入模拟状态）。"
                )
                return _render_commerce_page(
                    session, store,
                    entity_filter="all", mode_filter="all", status_filter="all",
                    error_notice=msg,
                    status_code=503,
                )
            except PauseReadbackError:
                with auth.store.locked():
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.DENIED))
                return _render_commerce_page(
                    session, store,
                    entity_filter="all", mode_filter="all", status_filter="all",
                    error_notice="停售持久化回读校验未通过（fail-closed），状态未切换，请核查接单服务持久化存储。",
                    status_code=503,
                )
            except PauseCallbackError:
                with auth.store.locked():
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.DENIED))
                return _render_commerce_page(
                    session, store,
                    entity_filter="all", mode_filter="all", status_filter="all",
                    error_notice="停新售回调执行失败（fail-closed），状态未切换，请核查上游通道。",
                    status_code=503,
                )
            with auth.store.locked():
                auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username, result=AuditResult.SUCCESS))
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)
