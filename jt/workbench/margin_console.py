"""Five-Dimensional Commercial Net Margin Cockpit (`/admin/commerce/margin`, jtadmin 3.0 Refs #2969).

Self-contained workbench module (never imports `backend/cj_api/commerce` at runtime so the
container image remains self-contained). Enforces all jtadmin 3.0 & ADR-0018 invariants:
- Pure integer ISO-4217 minor units + `Decimal` (`ROUND_HALF_UP`); ZERO float arithmetic.
- Strict three-entity ledger isolation (`CN_GZ`, `HK`, `US_NM`) by `(legal_entity, currency)` —
  never sums heterogeneous currencies without an explicit FX memo declaration.
- `non_withdrawable_credit_minor` is strictly excluded from Cash Net Margin (C04).
- Never marks `0 == 0` as reconciled/balanced (C05).
- Unconfigured live socket (`JT_WORKBENCH_MARGIN_SOCKET`, default off, protocol `OPS-MARGIN.1`)
  and empty snapshot store render an honest `unconfigured` empty state — zero fabricated figures.
- Least-privilege RBAC: `MARGIN_READ_ROLES = {ADMIN, OPS, AUDITOR}` (`SUPPORT` and `CONTENT`
  hard-blocked from P&L / bank settlement data); schedule version updates restricted to `ADMIN`.
- Transaction audit iron rule: denial/failure audits commit before any exception is raised.
- Zero PII, zero `<script>`, zero inline `style=`, strict SHA-256 CSP, 375px-430px 0-overflow.
"""
from __future__ import annotations

from asyncio import to_thread
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape
import json
from pathlib import Path
import re
import secrets
import socket
from threading import RLock
from typing import TYPE_CHECKING, Any, Sequence
from urllib.parse import urlencode

from cj_strict_json import reject_duplicates
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from . import commerce_console, pages
from .auth import AccessDenied, Auth
from .commerce_console import _currency_exponent, _format_minor, scrub_pii
from .picks_protocol import china_today
from .rbac import (
    AUDIT_READ_ROLES,
    MARGIN_READ_ROLES,
    MARGIN_SCHEDULE_ADMIN_ROLES,
    MARGIN_WRITE_ROLES,
)
from .store import AuditAction, AuditEvent, AuditResult, Role, Session

if TYPE_CHECKING:
    from .postgres import PostgresStore

PATH = "/admin/commerce/margin"
SUMMARY_JSON_PATH = f"{PATH}/summary.json"
IMPORT_PATH = f"{PATH}/snapshots/import"
SCHEDULES_PATH = f"{PATH}/schedules"

SOCKET_VARIABLE = "JT_WORKBENCH_MARGIN_SOCKET"
VERSION = "OPS-MARGIN.1"
MAX_ANSWER = 256 * 1024
TIMEOUT = 5.0

MAX_IMPORT_BATCH = 200
MAX_IMPORT_BYTES = 64 * 1024
MAX_IMPORT_FORM_BYTES = 256 * 1024
MAX_MINOR = 10_000_000_000_000
MAX_ORDERS = 100_000_000
MAX_BATCHES = 1_000_000
DEFAULT_VARIANCE_TOLERANCE_MINOR = 100  # $1.00 / ¥1.00

LEGAL_ENTITIES: tuple[str, ...] = ("CN_GZ", "HK", "US_NM")
LEGAL_ENTITY_LABELS: dict[str, str] = {
    "CN_GZ": "广州创竞（CN_GZ · Apple IAP SBP / 境内持牌）",
    "HK": "香港主体（HK · 国际主收单 Airwallex/Stripe/LiteAPI）",
    "US_NM": "美国新墨西哥（US_NM · 短周期 eSIM / 即时远程服务过渡）",
}

REVENUE_LINES: tuple[str, ...] = (
    "trip_pass",
    "esim",
    "hotel_commission",
    "remote_concierge",
    "audio_guide",
)
REVENUE_LINE_LABELS: dict[str, str] = {
    "trip_pass": "Trip Pass 通行证",
    "esim": "eSIM 批零差价",
    "hotel_commission": "LiteAPI / 联盟酒店分佣",
    "remote_concierge": "按次远程礼宾帮办",
    "audio_guide": "GPS 语音导览包",
}

RAIL_CODES: tuple[str, ...] = (
    "apple_iap_sbp",
    "apple_iap_std",
    "web_airwallex_hk",
    "web_stripe_hk",
    "web_stripe_us",
    "apple_pay_hk",
    "supplier_mor_l2",
    "l2_supplier_sdk",
    "l1_affiliate_cps",
    "cn_alipay_wechat",
    "b2b_wire",
)
RAIL_LABELS: dict[str, str] = {
    "apple_iap_sbp": "Apple IAP SBP (15%)",
    "apple_iap_std": "Apple IAP 标准 (30% 警戒)",
    "web_airwallex_hk": "Web Airwallex HK (~2.9% USD 原币)",
    "web_stripe_hk": "Web Stripe HK (~3.4% + FX)",
    "web_stripe_us": "Web Stripe US (~2.9% 过渡)",
    "apple_pay_hk": "Apple Pay HK (3.1.3(e) 实体)",
    "supplier_mor_l2": "L2 供应商托管 MoR",
    "l2_supplier_sdk": "L2 供应商 Payment SDK",
    "l1_affiliate_cps": "L1 受控联盟 CPS",
    "cn_alipay_wechat": "境内持牌支付宝/微信 (~0.6%)",
    "b2b_wire": "B2B 对公电汇",
}

ENTITY_ALLOWED_RAILS: dict[str, frozenset[str]] = {
    "CN_GZ": frozenset((
        "apple_iap_sbp", "apple_iap_std", "cn_alipay_wechat",
        "l2_supplier_sdk", "l1_affiliate_cps", "supplier_mor_l2",
    )),
    "HK": frozenset((
        "web_airwallex_hk", "web_stripe_hk", "apple_pay_hk",
        "supplier_mor_l2", "l2_supplier_sdk", "l1_affiliate_cps", "b2b_wire",
    )),
    "US_NM": frozenset((
        "web_stripe_us", "supplier_mor_l2", "l2_supplier_sdk", "l1_affiliate_cps",
    )),
}

MODES: tuple[str, ...] = ("L1", "L2", "L3", "L4")
COST_BASES: tuple[str, ...] = ("actual", "estimated")
RECON_STATES: tuple[str, ...] = ("estimated", "pending_settlement", "reconciled", "variance")
RECON_STATE_LABELS: dict[str, str] = {
    "estimated": "预估口径",
    "pending_settlement": "待外部核账",
    "reconciled": "已核销平账",
    "variance": "存在差异",
}
SUB_CATEGORIES: tuple[str, ...] = (
    "",
    "cn_medical_escort",
    "business_concierge",
    "restaurant_booking",
    "phone_assist",
    "starter_pack_pass",
    "starter_pack_esim",
    "audio_city_pack",
    "audio_single_route",
)
PERIODS: dict[str, str] = {
    "7d": "近 7 天",
    "30d": "近 30 天",
    "90d": "近 90 天",
    "mtd": "本月至今 (MTD)",
    "all": "全部已入库周期",
}
ANOMALY_SEVERITY_RANK: dict[str, int] = {"critical": 0, "high": 1, "medium": 2, "warn": 3}
ANOMALY_SEVERITY_LABELS: dict[str, str] = {"critical": "红线严重", "high": "高危异常", "medium": "待对账", "warn": "提示"}

CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
SOURCE_LABEL_RE = re.compile(r"^[a-z0-9._:-]{1,64}$")
_IPV4_RE = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")
_REJECT_DUPLICATES = reject_duplicates(ValueError, "duplicate margin payload field")


class MarginError(ValueError):
    """Invalid net margin snapshot or schedule parameter."""


class MarginConflict(MarginError):
    """Schedule version conflict."""


class MarginUnavailable(RuntimeError):
    """OPS-MARGIN.1 read-only socket unavailable or malformed."""


@dataclass(frozen=True)
class FeeScheduleSpec:
    key: str
    revenue_line: str
    rail_code: str
    legal_entity: str
    currency: str
    fee_bps: int
    fixed_fee_minor: int
    fx_spread_bps: int
    unit_cogs_minor: int
    healthy_margin_range: str
    note: str


# Immutable baseline reference schedules (never creates synthetic revenue or order rows).
DEFAULT_FEE_SCHEDULES: dict[str, FeeScheduleSpec] = {
    "trip_pass_apple_sbp": FeeScheduleSpec(
        "trip_pass_apple_sbp", "trip_pass", "apple_iap_sbp", "CN_GZ", "USD",
        1500, 0, 0, 110, "74–78%", "Apple Small Business Program 15%（Apple MoR 代扣全球 VAT）",
    ),
    "trip_pass_apple_std": FeeScheduleSpec(
        "trip_pass_apple_std", "trip_pass", "apple_iap_std", "CN_GZ", "USD",
        3000, 0, 0, 110, "59–63% (警戒)", "Apple 标准 30% 费率（触发 SBP 失效红线告警）",
    ),
    "trip_pass_web_airwallex_hk": FeeScheduleSpec(
        "trip_pass_web_airwallex_hk", "trip_pass", "web_airwallex_hk", "HK", "USD",
        290, 30, 0, 110, "84–90%", "Airwallex HK USD 原币直收（0% 强制换汇损）",
    ),
    "trip_pass_web_stripe_hk": FeeScheduleSpec(
        "trip_pass_web_stripe_hk", "trip_pass", "web_stripe_hk", "HK", "USD",
        340, 30, 175, 110, "80–86%", "Stripe HK 备选（含约 1.5–2.0% FX 汇损）",
    ),
    "trip_pass_web_stripe_us": FeeScheduleSpec(
        "trip_pass_web_stripe_us", "trip_pass", "web_stripe_us", "US_NM", "USD",
        290, 30, 150, 110, "81–87%", "Stripe US 过渡通道（境外卡含约 1.5% 跨境费）",
    ),
    "esim_web_hk": FeeScheduleSpec(
        "esim_web_hk", "esim", "web_airwallex_hk", "HK", "USD",
        290, 30, 0, 950, "35–48%", "HK L3 实体通信收单（Apple 3.1.3(e) 0% 苹果税）",
    ),
    "esim_web_us": FeeScheduleSpec(
        "esim_web_us", "esim", "web_stripe_us", "US_NM", "USD",
        290, 30, 150, 950, "33–45%", "US_NM 短周期 eSIM 过渡白名单",
    ),
    "hotel_liteapi_hk": FeeScheduleSpec(
        "hotel_liteapi_hk", "hotel_commission", "l2_supplier_sdk", "HK", "USD",
        0, 0, 50, 0, "92–97%", "LiteAPI / 联盟酒店确认分佣（供应商 MoR，零二清/零 SOT 风险）",
    ),
    "remote_concierge_hk": FeeScheduleSpec(
        "remote_concierge_hk", "remote_concierge", "web_airwallex_hk", "HK", "USD",
        290, 30, 0, 180, "65–85%", "国际按次远程礼宾（陪诊医院返佣强制 0）",
    ),
    "remote_concierge_cn": FeeScheduleSpec(
        "remote_concierge_cn", "remote_concierge", "cn_alipay_wechat", "CN_GZ", "CNY",
        60, 0, 0, 1200, "55–80%", "境内持牌通道（仅按次服务费，医院返佣强制 0）",
    ),
    "audio_guide_apple_sbp": FeeScheduleSpec(
        "audio_guide_apple_sbp", "audio_guide", "apple_iap_sbp", "CN_GZ", "USD",
        1500, 0, 0, 5, "80–85%", "iOS 站内离线语音导览包（3.1.1 IAP SBP 15%）",
    ),
    "audio_guide_web_hk": FeeScheduleSpec(
        "audio_guide_web_hk", "audio_guide", "web_airwallex_hk", "HK", "USD",
        290, 30, 0, 5, "92–95%", "Web / 海外定制社 B2B 语音导览包兑换码",
    ),
}


@dataclass(frozen=True)
class MarginCostScheduleRow:
    schedule_id: str
    rail_code: str
    legal_entity: str
    currency: str
    fee_bps: int
    fixed_fee_minor: int
    fx_spread_bps: int
    unit_cogs_minor: int
    effective_from: date
    version_num: int
    reason: str
    created_by: str
    created_at: int


@dataclass(frozen=True)
class MarginSnapshotRow:
    period_day: date
    legal_entity: str
    revenue_line: str
    rail_code: str
    mode: str
    currency: str
    orders_count: int
    gross_amount_minor: int
    refund_amount_minor: int
    indirect_tax_minor: int
    channel_fee_minor: int
    fulfillment_cogs_minor: int
    fx_bank_fee_minor: int
    promo_subsidy_minor: int
    non_withdrawable_credit_minor: int
    bank_net_received_minor: int
    reconciled_batches_count: int
    cost_basis: str
    reconciliation_state: str
    overdue_receivable_days: int
    medical_commission_minor: int
    sub_category: str
    source_label: str
    imported_by: str = ""
    imported_at: int = 0


@dataclass(frozen=True)
class MarginAuditEntry:
    timestamp: int
    actor: str
    action: str
    target_ref: str
    outcome: str
    reason: str | None


@dataclass(frozen=True)
class MarginAnomaly:
    anomaly_code: str
    severity: str
    legal_entity: str
    revenue_line: str
    rail_code: str
    currency: str
    title: str
    detail: str
    recommended_action: str
    variance_minor: int = 0


@dataclass(frozen=True)
class MarginGroupMetrics:
    revenue_line: str
    rail_code: str
    legal_entity: str
    currency: str
    orders_count: int
    gross_amount_minor: int
    refund_amount_minor: int
    gross_settled_minor: int
    indirect_tax_minor: int
    net_revenue_minor: int
    channel_fee_minor: int
    fulfillment_cogs_minor: int
    fx_bank_fee_minor: int
    promo_subsidy_minor: int
    total_direct_deductions_minor: int
    net_margin_minor: int
    net_margin_bps: int | None
    channel_fee_bps: int | None
    non_withdrawable_credit_minor: int
    bank_net_received_minor: int
    expected_bank_payout_minor: int
    settlement_variance_minor: int
    reconciled_batches_count: int
    reconciliation_state: str
    cost_basis: str
    has_anomaly: bool


@dataclass(frozen=True)
class EntityCurrencySummary:
    legal_entity: str
    currency: str
    orders_count: int
    net_revenue_minor: int
    channel_fee_minor: int
    fulfillment_cogs_minor: int
    fx_bank_fee_minor: int
    promo_subsidy_minor: int
    net_margin_minor: int
    net_margin_bps: int | None
    expected_bank_payout_minor: int
    bank_net_received_minor: int
    settlement_variance_minor: int
    non_withdrawable_credit_minor: int
    reconciled_batches_count: int
    compliance_ok: bool
    compliance_notes: tuple[str, ...]


@dataclass(frozen=True)
class TripPassRailComparison:
    rail_code: str
    legal_entity: str
    currency: str
    orders_count: int
    gross_settled_minor: int
    channel_fee_minor: int
    fx_bank_fee_minor: int
    net_margin_minor: int
    avg_fee_bps: int | None
    net_margin_bps: int | None
    savings_vs_sbp_bps: int | None


@dataclass(frozen=True)
class MarginReport:
    status: str  # "unconfigured" | "unavailable" | "live" | "snapshots"
    source_note: str
    total_orders: int
    currencies: tuple[str, ...]
    currency_totals: dict[str, dict[str, Any]]
    line_rail_groups: tuple[MarginGroupMetrics, ...]
    entity_summaries: tuple[EntityCurrencySummary, ...]
    trip_pass_comparison: tuple[TripPassRailComparison, ...]
    anomalies: tuple[MarginAnomaly, ...]
    pass_promo_memo_by_currency: dict[str, int]
    usd_equivalent_memo: dict[str, Any] | None


def _is_real_int(val: Any) -> bool:
    return type(val) is int


def _ratio_bps(numerator: int, denominator: int) -> int | None:
    if denominator <= 0:
        return None
    val = (Decimal(numerator) * Decimal(10_000) / Decimal(denominator)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP,
    )
    return int(val)


def _format_bps_pct(bps: int | None) -> str:
    if bps is None:
        return "—"
    pct = (Decimal(bps) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{pct}%"


def _validate_no_pii_string(value: str, field_name: str) -> None:
    if "@" in value or _IPV4_RE.search(value) or "::" in value:
        raise MarginError(f"pii_forbidden:{field_name}")
    if scrub_pii(value, max_len=len(value) * 4 + 256) != " ".join(value.split()):
        raise MarginError(f"pii_forbidden:{field_name}")


def _scrub_reason_strict(raw: str | None, *, required: bool = False) -> str | None:
    if raw is None:
        if required:
            raise MarginError("reason_required")
        return None
    cleaned = scrub_pii(raw, max_len=280)
    if not cleaned:
        if required:
            raise MarginError("reason_required")
        return None
    return cleaned


def validate_margin_snapshot_batch(raw_json: str) -> tuple[list[MarginSnapshotRow], dict[str, str] | None, str | None]:
    """Validate strictly-typed, PII-free `g2c-margin-snapshot.1` JSON batch."""
    if len(raw_json.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise MarginError("payload_too_large")
    try:
        parsed = json.loads(raw_json, object_pairs_hook=_REJECT_DUPLICATES)
    except ValueError:
        raise MarginError("invalid_json") from None
    if type(parsed) is not dict:
        raise MarginError("invalid_shape")
    allowed_top = {"schema_version", "rows", "fx_rates", "fx_as_of_date"}
    if not set(parsed) <= allowed_top:
        raise MarginError("unexpected_top_fields")
    if parsed.get("schema_version") != "g2c-margin-snapshot.1":
        raise MarginError("unsupported_schema_version")
    rows = parsed.get("rows")
    if type(rows) is not list or not rows or len(rows) > MAX_IMPORT_BATCH:
        raise MarginError("invalid_batch_size")

    fx_rates: dict[str, str] | None = None
    fx_as_of: str | None = None
    if "fx_rates" in parsed and parsed["fx_rates"] is not None:
        raw_fx = parsed["fx_rates"]
        if type(raw_fx) is not dict or not raw_fx or len(raw_fx) > 32:
            raise MarginError("invalid_fx_rates")
        fx_rates = {}
        for k, v in raw_fx.items():
            if type(k) is not str or not CURRENCY_RE.fullmatch(k) or type(v) is not str:
                raise MarginError("invalid_fx_rates")
            try:
                dec = Decimal(v)
            except Exception:
                raise MarginError("invalid_fx_rates") from None
            if not dec.is_finite() or dec <= 0:
                raise MarginError("invalid_fx_rates")
            fx_rates[k] = str(dec)
        raw_fx_date = parsed.get("fx_as_of_date")
        if type(raw_fx_date) is not str:
            raise MarginError("missing_fx_as_of_date")
        try:
            date.fromisoformat(raw_fx_date)
        except ValueError:
            raise MarginError("invalid_fx_as_of_date") from None
        fx_as_of = raw_fx_date

    allowed_row_keys = {
        "period_day", "legal_entity", "revenue_line", "rail_code", "mode", "currency",
        "orders_count", "gross_amount_minor", "refund_amount_minor", "indirect_tax_minor",
        "channel_fee_minor", "fulfillment_cogs_minor", "fx_bank_fee_minor", "promo_subsidy_minor",
        "non_withdrawable_credit_minor", "bank_net_received_minor", "reconciled_batches_count",
        "cost_basis", "reconciliation_state", "overdue_receivable_days",
        "medical_commission_minor", "sub_category", "source_label",
    }
    required_row_keys = {
        "period_day", "legal_entity", "revenue_line", "rail_code", "mode", "currency",
        "orders_count", "gross_amount_minor", "refund_amount_minor", "indirect_tax_minor",
        "channel_fee_minor", "fulfillment_cogs_minor", "fx_bank_fee_minor", "promo_subsidy_minor",
        "non_withdrawable_credit_minor", "bank_net_received_minor", "reconciled_batches_count",
        "cost_basis", "reconciliation_state", "source_label",
    }

    validated: list[MarginSnapshotRow] = []
    for item in rows:
        if type(item) is not dict or not set(item) <= allowed_row_keys:
            raise MarginError("invalid_row_fields")
        if not required_row_keys <= set(item):
            raise MarginError("missing_row_fields")

        raw_day = item["period_day"]
        if type(raw_day) is not str:
            raise MarginError("invalid_period_day")
        try:
            period_day = date.fromisoformat(raw_day)
        except ValueError:
            raise MarginError("invalid_period_day") from None

        entity = item["legal_entity"]
        if type(entity) is not str or entity not in LEGAL_ENTITIES:
            raise MarginError("invalid_legal_entity")
        line = item["revenue_line"]
        if type(line) is not str or line not in REVENUE_LINES:
            raise MarginError("invalid_revenue_line")
        rail = item["rail_code"]
        if type(rail) is not str or rail not in RAIL_CODES:
            raise MarginError("invalid_rail_code")
        if rail not in ENTITY_ALLOWED_RAILS[entity]:
            raise MarginError("illegal_entity_rail_combination")
        mode = item["mode"]
        if type(mode) is not str or mode not in MODES:
            raise MarginError("invalid_mode")
        currency = item["currency"]
        if type(currency) is not str or not CURRENCY_RE.fullmatch(currency):
            raise MarginError("invalid_currency")
        cost_basis = item["cost_basis"]
        if type(cost_basis) is not str or cost_basis not in COST_BASES:
            raise MarginError("invalid_cost_basis")
        recon_state = item["reconciliation_state"]
        if type(recon_state) is not str or recon_state not in RECON_STATES:
            raise MarginError("invalid_reconciliation_state")
        sub_cat = item.get("sub_category", "")
        if type(sub_cat) is not str or sub_cat not in SUB_CATEGORIES:
            raise MarginError("invalid_sub_category")
        source_label = item["source_label"]
        if type(source_label) is not str or not SOURCE_LABEL_RE.fullmatch(source_label):
            raise MarginError("invalid_source_label")
        _validate_no_pii_string(source_label, "source_label")

        int_fields = (
            "orders_count", "gross_amount_minor", "refund_amount_minor", "indirect_tax_minor",
            "channel_fee_minor", "fulfillment_cogs_minor", "fx_bank_fee_minor", "promo_subsidy_minor",
            "non_withdrawable_credit_minor", "bank_net_received_minor", "reconciled_batches_count",
        )
        nums: dict[str, int] = {}
        for key in int_fields:
            val = item[key]
            if not _is_real_int(val) or val < 0:
                raise MarginError(f"invalid_amount:{key}")
            if key == "orders_count":
                max_cap = MAX_ORDERS
            elif key == "reconciled_batches_count":
                max_cap = MAX_BATCHES
            else:
                max_cap = MAX_MINOR
            if val > max_cap:
                raise MarginError(f"amount_out_of_range:{key}")
            nums[key] = val

        overdue_days = item.get("overdue_receivable_days", 0)
        if not _is_real_int(overdue_days) or not (0 <= overdue_days <= 3650):
            raise MarginError("invalid_overdue_receivable_days")
        med_comm = item.get("medical_commission_minor", 0)
        if not _is_real_int(med_comm) or not (0 <= med_comm <= MAX_MINOR):
            raise MarginError("invalid_medical_commission_minor")

        if nums["refund_amount_minor"] > nums["gross_amount_minor"]:
            raise MarginError("refund_exceeds_gross")

        validated.append(MarginSnapshotRow(
            period_day=period_day,
            legal_entity=entity,
            revenue_line=line,
            rail_code=rail,
            mode=mode,
            currency=currency,
            orders_count=nums["orders_count"],
            gross_amount_minor=nums["gross_amount_minor"],
            refund_amount_minor=nums["refund_amount_minor"],
            indirect_tax_minor=nums["indirect_tax_minor"],
            channel_fee_minor=nums["channel_fee_minor"],
            fulfillment_cogs_minor=nums["fulfillment_cogs_minor"],
            fx_bank_fee_minor=nums["fx_bank_fee_minor"],
            promo_subsidy_minor=nums["promo_subsidy_minor"],
            non_withdrawable_credit_minor=nums["non_withdrawable_credit_minor"],
            bank_net_received_minor=nums["bank_net_received_minor"],
            reconciled_batches_count=nums["reconciled_batches_count"],
            cost_basis=cost_basis,
            reconciliation_state=recon_state,
            overdue_receivable_days=overdue_days,
            medical_commission_minor=med_comm,
            sub_category=sub_cat,
            source_label=source_label,
        ))
    return validated, fx_rates, fx_as_of


def compute_margin_report(
    rows: Sequence[MarginSnapshotRow],
    *,
    today: date | None = None,
    period: str = "all",
    entity: str = "all",
    line: str = "all",
    currency: str = "all",
    anomaly_only: bool = False,
    live_configured: bool = False,
    live_available: bool = False,
    tolerance_minor: int = DEFAULT_VARIANCE_TOLERANCE_MINOR,
    fx_rates: dict[str, str] | None = None,
    fx_as_of_date: str | None = None,
) -> MarginReport:
    """Compute exact integer/Decimal 5-line net margin report and all 9 compliance/reconciliation anomalies."""
    ref_day = today or date.today()
    min_day: date | None = None
    if period == "7d":
        min_day = ref_day - timedelta(days=6)
    elif period == "30d":
        min_day = ref_day - timedelta(days=29)
    elif period == "90d":
        min_day = ref_day - timedelta(days=89)
    elif period == "mtd":
        min_day = ref_day.replace(day=1)

    filtered: list[MarginSnapshotRow] = []
    for r in rows:
        if min_day is not None and r.period_day < min_day:
            continue
        if entity != "all" and r.legal_entity != entity:
            continue
        if line != "all" and r.revenue_line != line:
            continue
        if currency != "all" and r.currency != currency:
            continue
        filtered.append(r)

    if not filtered:
        if live_available:
            status = "live"
            source_note = "OPS-MARGIN.1 实时通道已连接，当前筛选条件下无结算记录（0 条）。"
        elif live_configured:
            status = "unavailable"
            source_note = (
                "OPS-MARGIN.1 实时通道已配置但当前不可用（fail-closed），且暂无已导入对账快照（绝不伪造任何营收或净毛利数字）。"
            )
        else:
            status = "unconfigured"
            source_note = (
                "五维净毛利实时通道未接入且暂无已导入对账快照（Unconfigured Empty State — 绝不伪造任何营收、通道费或净毛利数字）。"
            )
        return MarginReport(
            status=status,
            source_note=source_note,
            total_orders=0,
            currencies=(),
            currency_totals={},
            line_rail_groups=(),
            entity_summaries=(),
            trip_pass_comparison=(),
            anomalies=(),
            pass_promo_memo_by_currency={},
            usd_equivalent_memo=None,
        )

    anomalies: list[MarginAnomaly] = []
    seen_anomaly_keys: set[tuple[str, str, str, str, str]] = set()

    def _add_anomaly(a: MarginAnomaly) -> None:
        key = (a.anomaly_code, a.legal_entity, a.revenue_line, a.rail_code, a.currency)
        if key not in seen_anomaly_keys:
            seen_anomaly_keys.add(key)
            anomalies.append(a)

    # Row-level red-line checks (US_NM SOT, medical commission, SBP breach, overdue, non-withdrawable credit).
    group_buckets: dict[tuple[str, str, str, str], list[MarginSnapshotRow]] = defaultdict(list)
    entity_buckets: dict[tuple[str, str], list[MarginSnapshotRow]] = defaultdict(list)
    pass_promo_memo: dict[str, int] = defaultdict(int)

    for r in filtered:
        group_buckets[(r.revenue_line, r.rail_code, r.legal_entity, r.currency)].append(r)
        entity_buckets[(r.legal_entity, r.currency)].append(r)
        if r.revenue_line in ("esim", "remote_concierge") and r.promo_subsidy_minor > 0:
            pass_promo_memo[r.currency] += r.promo_subsidy_minor

        gross_settled = r.gross_amount_minor - r.refund_amount_minor
        actual_fee_bps = _ratio_bps(r.channel_fee_minor, gross_settled)

        # Rule 1: sbp_rate_breach
        if r.legal_entity == "CN_GZ" and (
            r.rail_code == "apple_iap_std"
            or (r.rail_code == "apple_iap_sbp" and actual_fee_bps is not None and actual_fee_bps > 1550)
        ):
            rate_txt = _format_bps_pct(actual_fee_bps) if actual_fee_bps is not None else "30.00%"
            _add_anomaly(MarginAnomaly(
                anomaly_code="sbp_rate_breach",
                severity="critical",
                legal_entity=r.legal_entity,
                revenue_line=r.revenue_line,
                rail_code=r.rail_code,
                currency=r.currency,
                title="Apple SBP 15% 费率失效 / 回退警戒",
                detail=f"{r.period_day.isoformat()} 实扣通道费率 {rate_txt}（超过 15.50% 红线）。",
                recommended_action="立即核查 App Store Connect Small Business Program 资格与税务状态。",
            ))

        # Rule 2: us_nm_sot_boundary_breach
        if r.legal_entity == "US_NM" and r.revenue_line == "hotel_commission" and r.mode in ("L2", "L3"):
            _add_anomaly(MarginAnomaly(
                anomaly_code="us_nm_sot_boundary_breach",
                severity="critical",
                legal_entity=r.legal_entity,
                revenue_line=r.revenue_line,
                rail_code=r.rail_code,
                currency=r.currency,
                title="触碰美国 CST / SOT 远期酒店本金红线",
                detail=f"US_NM 主体出现 hotel_commission ({r.mode}) 分录（{r.source_label}）。",
                recommended_action="立刻切回 HK 主体或降级为 L1 纯联盟跳转并停新售。",
            ))

        # Rule 3: medical_commission_breach
        if r.revenue_line == "remote_concierge" and r.medical_commission_minor != 0:
            _add_anomaly(MarginAnomaly(
                anomaly_code="medical_commission_breach",
                severity="critical",
                legal_entity=r.legal_entity,
                revenue_line=r.revenue_line,
                rail_code=r.rail_code,
                currency=r.currency,
                title="违反 ADR-0018 §2.4 公立医院零返佣红线",
                detail=f"检测到非零医疗返佣 {_format_minor(r.medical_commission_minor, r.currency)}。",
                recommended_action="冻结该笔结算分录并立即复核陪诊服务费口径（医院返佣必须严格为 0）。",
            ))

        # Rule 7: overdue_payout_receivable
        if r.overdue_receivable_days > 45 and (r.revenue_line == "hotel_commission" or r.mode == "L2"):
            sev = "critical" if r.overdue_receivable_days > 60 else "high"
            _add_anomaly(MarginAnomaly(
                anomaly_code="overdue_payout_receivable",
                severity=sev,
                legal_entity=r.legal_entity,
                revenue_line=r.revenue_line,
                rail_code=r.rail_code,
                currency=r.currency,
                title=f"上游应收佣金逾期 {r.overdue_receivable_days} 天未打款",
                detail=f"渠道 {r.rail_code} 应收佣金已超 {r.overdue_receivable_days} 天未到账。",
                recommended_action="核对供应商最低提现门槛（如 $50）与对公银行路由信息。",
            ))

    # Group aggregations by (revenue_line, rail_code, legal_entity, currency).
    groups: list[MarginGroupMetrics] = []
    line_order = {name: i for i, name in enumerate(REVENUE_LINES)}
    for key in sorted(group_buckets, key=lambda k: (line_order.get(k[0], 99), k[2], k[1], k[3])):
        r_line, rail, ent, curr = key
        items = group_buckets[key]
        orders = sum(x.orders_count for x in items)
        gross = sum(x.gross_amount_minor for x in items)
        refund = sum(x.refund_amount_minor for x in items)
        gross_settled = gross - refund
        tax = sum(x.indirect_tax_minor for x in items)
        net_rev = gross_settled - tax
        ch_fee = sum(x.channel_fee_minor for x in items)
        cogs = sum(x.fulfillment_cogs_minor for x in items)
        fx_fee = sum(x.fx_bank_fee_minor for x in items)
        promo = sum(x.promo_subsidy_minor for x in items)
        deductions = ch_fee + cogs + fx_fee + promo
        net_margin = net_rev - deductions
        non_wd = sum(x.non_withdrawable_credit_minor for x in items)
        bank_recv = sum(x.bank_net_received_minor for x in items)
        batches = sum(x.reconciled_batches_count for x in items)
        expected_bank = net_rev - ch_fee - fx_fee - promo
        variance = bank_recv - expected_bank if batches > 0 else 0

        has_estimated = any(x.cost_basis == "estimated" for x in items)
        cost_basis = "estimated" if has_estimated else "actual"
        has_pending = any(x.reconciliation_state in ("pending_settlement", "estimated") for x in items)
        has_explicit_var = any(x.reconciliation_state == "variance" for x in items)

        group_has_anom = False

        # Rule 4: negative_net_margin
        if net_margin < 0:
            group_has_anom = True
            _add_anomaly(MarginAnomaly(
                anomaly_code="negative_net_margin",
                severity="high",
                legal_entity=ent,
                revenue_line=r_line,
                rail_code=rail,
                currency=curr,
                title="负毛利倒挂（Net Margin < 0）",
                detail=f"{REVENUE_LINE_LABELS[r_line]} ({ent}/{rail}) 净毛利 {_format_minor(net_margin, curr)}。",
                recommended_action="核查券补贴、不可退通道费、工时成本或 FX 汇损并及时调价/控券。",
                variance_minor=net_margin,
            ))

        # Rule 5: settlement_variance
        if (batches > 0 and abs(variance) > tolerance_minor) or has_explicit_var:
            group_has_anom = True
            _add_anomaly(MarginAnomaly(
                anomaly_code="settlement_variance",
                severity="high",
                legal_entity=ent,
                revenue_line=r_line,
                rail_code=rail,
                currency=curr,
                title="三本账与银行实收存在对账差异",
                detail=(
                    f"预期银行实结 {_format_minor(expected_bank, curr)} vs 银行实收 "
                    f"{_format_minor(bank_recv, curr)}（差额 {_format_minor(variance, curr)}）。"
                ),
                recommended_action="核对中转行扣费、汇兑损益、Chargeback 拒付或漏录负向冲正分录。",
                variance_minor=variance,
            ))

        # Rule 6: pending_external_reconciliation (C05: never treat 0==0 as balanced)
        if (orders > 0 or gross > 0) and (batches == 0 or has_pending):
            group_has_anom = True
            _add_anomaly(MarginAnomaly(
                anomaly_code="pending_external_reconciliation",
                severity="medium",
                legal_entity=ent,
                revenue_line=r_line,
                rail_code=rail,
                currency=curr,
                title="待外部账单 / 银行流水核账",
                detail=f"{orders} 笔订单总额 {_format_minor(gross, curr)}，已核销批次 {batches}（C05 禁假平账）。",
                recommended_action="导入 Apple / Airwallex / Stripe / LiteAPI 对账单与银行回单后切换 reconciled。",
            ))

        # Rule 8: credit_commingling_guard
        if non_wd > 0:
            group_has_anom = True
            _add_anomaly(MarginAnomaly(
                anomaly_code="credit_commingling_guard",
                severity="warn",
                legal_entity=ent,
                revenue_line=r_line,
                rail_code=rail,
                currency=curr,
                title="存在不可提现上游信用池（已物理隔离）",
                detail=f"不可提现余额 {_format_minor(non_wd, curr)} 已从 Cash Net Margin 中剔除（C04）。",
                recommended_action="仅作为上游预付抵扣备查，严禁并入可提现现金净毛利。",
            ))

        # Rule 9: cost_basis_estimated_only
        if has_estimated and (orders > 0 or gross > 0):
            group_has_anom = True
            _add_anomaly(MarginAnomaly(
                anomaly_code="cost_basis_estimated_only",
                severity="warn",
                legal_entity=ent,
                revenue_line=r_line,
                rail_code=rail,
                currency=curr,
                title="当前毛利含预估履约成本（estimated）",
                detail=f"{REVENUE_LINE_LABELS[r_line]} ({ent}/{rail}) 尚未全部切换为供应商实账单 COGS。",
                recommended_action="导入周/月度供应商真实账单快照后自动升级为 actual 实算口径。",
            ))

        if any(
            a.legal_entity == ent and a.revenue_line == r_line and a.rail_code == rail and a.currency == curr
            for a in anomalies
        ):
            group_has_anom = True

        recon_state = (
            "variance" if ((batches > 0 and abs(variance) > tolerance_minor) or has_explicit_var)
            else "pending_settlement" if ((orders > 0 or gross > 0) and (batches == 0 or has_pending))
            else "reconciled" if batches > 0
            else "estimated"
        )
        groups.append(MarginGroupMetrics(
            revenue_line=r_line,
            rail_code=rail,
            legal_entity=ent,
            currency=curr,
            orders_count=orders,
            gross_amount_minor=gross,
            refund_amount_minor=refund,
            gross_settled_minor=gross_settled,
            indirect_tax_minor=tax,
            net_revenue_minor=net_rev,
            channel_fee_minor=ch_fee,
            fulfillment_cogs_minor=cogs,
            fx_bank_fee_minor=fx_fee,
            promo_subsidy_minor=promo,
            total_direct_deductions_minor=deductions,
            net_margin_minor=net_margin,
            net_margin_bps=_ratio_bps(net_margin, net_rev),
            channel_fee_bps=_ratio_bps(ch_fee, gross_settled),
            non_withdrawable_credit_minor=non_wd,
            bank_net_received_minor=bank_recv,
            expected_bank_payout_minor=expected_bank,
            settlement_variance_minor=variance,
            reconciled_batches_count=batches,
            reconciliation_state=recon_state,
            cost_basis=cost_basis,
            has_anomaly=group_has_anom,
        ))

    if anomaly_only:
        groups = [g for g in groups if g.has_anomaly]

    anomalies.sort(key=lambda a: (
        ANOMALY_SEVERITY_RANK.get(a.severity, 9),
        a.anomaly_code,
        a.legal_entity,
        a.revenue_line,
        a.rail_code,
    ))

    # Currency-level KPI totals (strictly isolated per ISO-4217 currency).
    currency_totals: dict[str, dict[str, Any]] = {}
    all_currencies = sorted({g.currency for g in groups} or {r.currency for r in filtered})
    for curr in all_currencies:
        c_rows = [r for r in filtered if r.currency == curr]
        gross = sum(r.gross_amount_minor for r in c_rows)
        refund = sum(r.refund_amount_minor for r in c_rows)
        gross_settled = gross - refund
        tax = sum(r.indirect_tax_minor for r in c_rows)
        net_rev = gross_settled - tax
        ch_fee = sum(r.channel_fee_minor for r in c_rows)
        cogs = sum(r.fulfillment_cogs_minor for r in c_rows)
        fx_fee = sum(r.fx_bank_fee_minor for r in c_rows)
        promo = sum(r.promo_subsidy_minor for r in c_rows)
        net_margin = net_rev - (ch_fee + cogs + fx_fee + promo)
        non_wd = sum(r.non_withdrawable_credit_minor for r in c_rows)
        currency_totals[curr] = {
            "orders_count": sum(r.orders_count for r in c_rows),
            "gross_amount_minor": gross,
            "refund_amount_minor": refund,
            "net_revenue_minor": net_rev,
            "channel_fee_minor": ch_fee,
            "channel_fee_bps": _ratio_bps(ch_fee, gross_settled),
            "fulfillment_cogs_minor": cogs,
            "fx_bank_fee_minor": fx_fee,
            "promo_subsidy_minor": promo,
            "net_margin_minor": net_margin,
            "net_margin_bps": _ratio_bps(net_margin, net_rev),
            "non_withdrawable_credit_minor": non_wd,
        }

    # Three-entity settlement summaries.
    entity_summaries: list[EntityCurrencySummary] = []
    ent_order = {e: i for i, e in enumerate(LEGAL_ENTITIES)}
    for (ent, curr), items in sorted(entity_buckets.items(), key=lambda kv: (ent_order.get(kv[0][0], 9), kv[0][1])):
        gross = sum(x.gross_amount_minor for x in items)
        refund = sum(x.refund_amount_minor for x in items)
        tax = sum(x.indirect_tax_minor for x in items)
        net_rev = (gross - refund) - tax
        ch_fee = sum(x.channel_fee_minor for x in items)
        cogs = sum(x.fulfillment_cogs_minor for x in items)
        fx_fee = sum(x.fx_bank_fee_minor for x in items)
        promo = sum(x.promo_subsidy_minor for x in items)
        net_margin = net_rev - (ch_fee + cogs + fx_fee + promo)
        expected_bank = net_rev - ch_fee - fx_fee - promo
        bank_recv = sum(x.bank_net_received_minor for x in items)
        batches = sum(x.reconciled_batches_count for x in items)
        variance = bank_recv - expected_bank if batches > 0 else 0
        non_wd = sum(x.non_withdrawable_credit_minor for x in items)

        ent_anoms = [a for a in anomalies if a.legal_entity == ent and a.currency == curr and a.severity == "critical"]
        notes: list[str] = []
        if ent == "CN_GZ":
            if any(a.anomaly_code == "sbp_rate_breach" for a in ent_anoms):
                notes.append("CN_GZ Apple SBP 15% 护栏：异常告警")
            else:
                notes.append("CN_GZ Apple SBP 15% 护栏：通过（≤15.5%）")
        elif ent == "US_NM":
            if any(a.anomaly_code == "us_nm_sot_boundary_breach" for a in ent_anoms):
                notes.append("US_NM CST/SOT 护栏：违规触发")
            else:
                notes.append("US_NM CST/SOT 护栏：通过（零远期酒店/机票代收）")
        else:
            notes.append("HK 国际收单主账本：原币结算隔离")
        if any(a.anomaly_code == "medical_commission_breach" for a in ent_anoms):
            notes.append("ADR-0018 §2.4 医疗零返佣：违规触发")

        entity_summaries.append(EntityCurrencySummary(
            legal_entity=ent,
            currency=curr,
            orders_count=sum(x.orders_count for x in items),
            net_revenue_minor=net_rev,
            channel_fee_minor=ch_fee,
            fulfillment_cogs_minor=cogs,
            fx_bank_fee_minor=fx_fee,
            promo_subsidy_minor=promo,
            net_margin_minor=net_margin,
            net_margin_bps=_ratio_bps(net_margin, net_rev),
            expected_bank_payout_minor=expected_bank,
            bank_net_received_minor=bank_recv,
            settlement_variance_minor=variance,
            non_withdrawable_credit_minor=non_wd,
            reconciled_batches_count=batches,
            compliance_ok=not ent_anoms,
            compliance_notes=tuple(notes),
        ))

    # Trip Pass side-by-side channel premium comparison.
    tp_groups = [g for g in groups if g.revenue_line == "trip_pass"]
    sbp_bps = next((g.channel_fee_bps for g in tp_groups if g.rail_code == "apple_iap_sbp"), 1500)
    trip_pass_comp: list[TripPassRailComparison] = []
    for g in tp_groups:
        effective_cost_bps = _ratio_bps(g.channel_fee_minor + g.fx_bank_fee_minor, g.gross_settled_minor)
        savings = (sbp_bps - effective_cost_bps) if (sbp_bps is not None and effective_cost_bps is not None) else None
        trip_pass_comp.append(TripPassRailComparison(
            rail_code=g.rail_code,
            legal_entity=g.legal_entity,
            currency=g.currency,
            orders_count=g.orders_count,
            gross_settled_minor=g.gross_settled_minor,
            channel_fee_minor=g.channel_fee_minor,
            fx_bank_fee_minor=g.fx_bank_fee_minor,
            net_margin_minor=g.net_margin_minor,
            avg_fee_bps=effective_cost_bps,
            net_margin_bps=g.net_margin_bps,
            savings_vs_sbp_bps=savings,
        ))

    # Optional explicit USD Equivalent Memo (NEVER used for bank booking/tax consolidation).
    usd_memo: dict[str, Any] | None = None
    if fx_rates and fx_as_of_date:
        usd_rev = Decimal(0)
        usd_margin = Decimal(0)
        missing_fx = []
        for curr, tot in currency_totals.items():
            rate_str = "1" if curr == "USD" else fx_rates.get(curr)
            if rate_str is None:
                missing_fx.append(curr)
                continue
            rate = Decimal(rate_str)
            # fx_rates[curr] is USD per 1 major unit of `curr`; scale minor units into USD minor units (exp=2).
            scale = Decimal(10) ** (2 - _currency_exponent(curr))
            usd_rev += Decimal(tot["net_revenue_minor"]) * rate * scale
            usd_margin += Decimal(tot["net_margin_minor"]) * rate * scale
        if not missing_fx:
            usd_memo = {
                "as_of": fx_as_of_date,
                "net_revenue_usd_minor": int(usd_rev.quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
                "net_margin_usd_minor": int(usd_margin.quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
                "disclaimer": "参考汇率折算仅供经营概览，不作跨主体银行记账或税务合并依据。",
            }

    return MarginReport(
        status="live" if live_available else "snapshots",
        source_note=(
            "数据源：OPS-MARGIN.1 只读实时通道"
            if live_available
            else "OPS-MARGIN.1 实时通道暂不可用，已降级展示 PostgreSQL 已导入聚合对账快照（零用户 PII）"
            if live_configured
            else "数据源：PostgreSQL 已导入聚合对账快照（零用户 PII）"
        ),
        total_orders=sum(r.orders_count for r in filtered),
        currencies=tuple(all_currencies),
        currency_totals=currency_totals,
        line_rail_groups=tuple(groups),
        entity_summaries=tuple(entity_summaries),
        trip_pass_comparison=tuple(trip_pass_comp),
        anomalies=tuple(anomalies),
        pass_promo_memo_by_currency=dict(pass_promo_memo),
        usd_equivalent_memo=usd_memo,
    )


class MarginClient:
    """Read-only private Unix-socket client for `OPS-MARGIN.1` (default off)."""

    def __init__(self, path: Path) -> None:
        if not path.is_absolute() or path.name != "margin.sock":
            raise ValueError("margin socket path must be absolute and named margin.sock")
        self._path = path

    def fetch_rows(self, staff: str, *, period: str = "30d") -> tuple[MarginSnapshotRow, ...]:
        req = {"version": VERSION, "op": "summary", "staff": staff, "period": period}
        line = (json.dumps(req, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(TIMEOUT)
                sock.connect(str(self._path))
                sock.sendall(line)
                with sock.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            raise MarginUnavailable("transport_failed") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise MarginUnavailable("bad_response")
        try:
            doc = json.loads(raw[:-1].decode("utf-8"), object_pairs_hook=_REJECT_DUPLICATES)
        except (ValueError, UnicodeError):
            raise MarginUnavailable("malformed_response") from None
        if type(doc) is not dict or doc.get("outcome") != "ok":
            raise MarginUnavailable("upstream_refused")
        raw_rows = doc.get("rows")
        if type(raw_rows) is not list:
            raise MarginUnavailable("malformed_rows")
        if not raw_rows:
            return ()
        payload = json.dumps({
            "schema_version": "g2c-margin-snapshot.1",
            "rows": raw_rows,
        })
        try:
            validated, _, _ = validate_margin_snapshot_batch(payload)
        except MarginError:
            raise MarginUnavailable("invalid_upstream_rows") from None
        return tuple(validated)


class MarginStore:
    """Repository backed by `jt_workbench.margin_*` (PG) or in-memory dicts (unit tests)."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._snapshots: dict[tuple[date, str, str, str, str, str], MarginSnapshotRow] = {}
        self._schedules: list[MarginCostScheduleRow] = []
        self._audit: list[MarginAuditEntry] = []
        self._fx_rates: dict[str, str] | None = None
        self._fx_as_of_date: str | None = None

    def latest_fx_memo(self) -> tuple[dict[str, str] | None, str | None]:
        with self._lock:
            if self._fx_rates and self._fx_as_of_date:
                return dict(self._fx_rates), self._fx_as_of_date
            return None, None

    def _db(self):
        assert self._pg is not None
        return self._pg.v3_connection()

    def _record_audit(
        self, now: int, actor: str, action: str, target_ref: str, outcome: str, reason: str | None = None,
    ) -> None:
        safe_reason = _scrub_reason_strict(reason)
        if self._pg is not None:
            self._db().execute(
                "INSERT INTO jt_workbench.margin_audit "
                "(timestamp, actor, action, target_ref, outcome, reason) VALUES (%s, %s, %s, %s, %s, %s)",
                (now, actor, action, target_ref, outcome, safe_reason),
            )
        else:
            self._audit.append(MarginAuditEntry(now, actor, action, target_ref, outcome, safe_reason))

    def list_snapshots(self, *, limit: int = 1000) -> tuple[MarginSnapshotRow, ...]:
        bounded = max(1, min(limit, 5000))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT period_day, legal_entity, revenue_line, rail_code, mode, currency, "
                    "orders_count, gross_amount_minor, refund_amount_minor, indirect_tax_minor, "
                    "channel_fee_minor, fulfillment_cogs_minor, fx_bank_fee_minor, promo_subsidy_minor, "
                    "non_withdrawable_credit_minor, bank_net_received_minor, reconciled_batches_count, "
                    "cost_basis, reconciliation_state, overdue_receivable_days, medical_commission_minor, "
                    "sub_category, source_label, imported_by, imported_at "
                    "FROM jt_workbench.margin_reconciliation_snapshots "
                    "ORDER BY period_day DESC, legal_entity, revenue_line LIMIT %s",
                    (bounded,),
                ).fetchall()
                return tuple(MarginSnapshotRow(*r) for r in rows)
            items = list(self._snapshots.values())
            items.sort(key=lambda r: (r.period_day, r.legal_entity, r.revenue_line), reverse=True)
            return tuple(items[:bounded])

    def list_schedules(self, *, limit: int = 100) -> tuple[MarginCostScheduleRow, ...]:
        bounded = max(1, min(limit, 500))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT schedule_id, rail_code, legal_entity, currency, fee_bps, fixed_fee_minor, "
                    "fx_spread_bps, unit_cogs_minor, effective_from, version_num, reason, created_by, created_at "
                    "FROM jt_workbench.margin_cost_schedules "
                    "ORDER BY created_at DESC, version_num DESC LIMIT %s",
                    (bounded,),
                ).fetchall()
                return tuple(MarginCostScheduleRow(*r) for r in rows)
            items = sorted(self._schedules, key=lambda s: (s.created_at, s.version_num), reverse=True)
            return tuple(items[:bounded])

    def recent_audit(self, *, limit: int = 50) -> tuple[MarginAuditEntry, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT timestamp, actor, action, target_ref, outcome, reason "
                    "FROM jt_workbench.margin_audit ORDER BY id DESC LIMIT %s",
                    (bounded,),
                ).fetchall()
                return tuple(MarginAuditEntry(*r) for r in rows)
            return tuple(reversed(self._audit[-bounded:]))

    def import_snapshots(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        raw_payload: str,
        reason: str,
    ) -> int:
        rejection: Exception | None = None
        imported_count = 0
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in MARGIN_WRITE_ROLES:
                self._record_audit(now, actor, "snapshot_import", "margin:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.MARGIN_SNAPSHOT_IMPORT, actor,
                    result=AuditResult.DENIED, margin_ref="margin:denied_role",
                    margin_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            else:
                try:
                    clean_reason = _scrub_reason_strict(reason, required=True)
                    assert clean_reason is not None
                    validated, fx_rates, fx_as_of = validate_margin_snapshot_batch(raw_payload)
                except MarginError as exc:
                    code = str(exc)
                    self._record_audit(now, actor, "snapshot_import", "margin:invalid", "invalid", code)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.MARGIN_SNAPSHOT_IMPORT, actor,
                        result=AuditResult.DENIED, margin_ref="margin:invalid",
                        margin_reason=code,
                    ))
                    rejection = exc
                else:
                    # Enforce identical mode-immutability on upsert across both PostgreSQL and memory store.
                    mode_conflict = False
                    seen_batch_modes: dict[tuple[date, str, str, str, str, str], str] = {}
                    for row in validated:
                        rkey = (
                            row.period_day, row.legal_entity, row.revenue_line,
                            row.rail_code, row.currency, row.source_label,
                        )
                        prev_in_batch = seen_batch_modes.get(rkey)
                        if prev_in_batch is not None and prev_in_batch != row.mode:
                            mode_conflict = True
                            break
                        seen_batch_modes[rkey] = row.mode
                        if self._pg is not None:
                            existing_row = self._db().execute(
                                "SELECT mode FROM jt_workbench.margin_reconciliation_snapshots "
                                "WHERE period_day = %s AND legal_entity = %s AND revenue_line = %s "
                                "AND rail_code = %s AND currency = %s AND source_label = %s",
                                rkey,
                            ).fetchone()
                            if existing_row is not None and existing_row[0] != row.mode:
                                mode_conflict = True
                                break
                        else:
                            existing_mem = self._snapshots.get(rkey)
                            if existing_mem is not None and existing_mem.mode != row.mode:
                                mode_conflict = True
                                break
                    if mode_conflict:
                        self._record_audit(now, actor, "snapshot_import", "margin:mode_conflict", "conflict", "mode_immutable_on_upsert")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.MARGIN_SNAPSHOT_IMPORT, actor,
                            result=AuditResult.DENIED, margin_ref="margin:mode_conflict",
                            margin_reason="mode_immutable_on_upsert",
                        ))
                        rejection = MarginConflict("mode_immutable_on_upsert")
                    else:
                        for row in validated:
                            if self._pg is not None:
                                self._db().execute(
                                    "INSERT INTO jt_workbench.margin_reconciliation_snapshots ("
                                    "period_day, legal_entity, revenue_line, rail_code, mode, currency, "
                                    "orders_count, gross_amount_minor, refund_amount_minor, indirect_tax_minor, "
                                    "channel_fee_minor, fulfillment_cogs_minor, fx_bank_fee_minor, promo_subsidy_minor, "
                                    "non_withdrawable_credit_minor, bank_net_received_minor, reconciled_batches_count, "
                                    "cost_basis, reconciliation_state, overdue_receivable_days, medical_commission_minor, "
                                    "sub_category, source_label, imported_by, imported_at"
                                    ") VALUES ("
                                    "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s"
                                    ") ON CONFLICT (period_day, legal_entity, revenue_line, rail_code, currency, source_label) "
                                    "DO UPDATE SET "
                                    "orders_count = EXCLUDED.orders_count, "
                                    "gross_amount_minor = EXCLUDED.gross_amount_minor, "
                                    "refund_amount_minor = EXCLUDED.refund_amount_minor, "
                                    "indirect_tax_minor = EXCLUDED.indirect_tax_minor, "
                                    "channel_fee_minor = EXCLUDED.channel_fee_minor, "
                                    "fulfillment_cogs_minor = EXCLUDED.fulfillment_cogs_minor, "
                                    "fx_bank_fee_minor = EXCLUDED.fx_bank_fee_minor, "
                                    "promo_subsidy_minor = EXCLUDED.promo_subsidy_minor, "
                                    "non_withdrawable_credit_minor = EXCLUDED.non_withdrawable_credit_minor, "
                                    "bank_net_received_minor = EXCLUDED.bank_net_received_minor, "
                                    "reconciled_batches_count = EXCLUDED.reconciled_batches_count, "
                                    "cost_basis = EXCLUDED.cost_basis, "
                                    "reconciliation_state = EXCLUDED.reconciliation_state, "
                                    "overdue_receivable_days = EXCLUDED.overdue_receivable_days, "
                                    "medical_commission_minor = EXCLUDED.medical_commission_minor, "
                                    "sub_category = EXCLUDED.sub_category, "
                                    "imported_by = EXCLUDED.imported_by, "
                                    "imported_at = EXCLUDED.imported_at",
                                    (
                                        row.period_day, row.legal_entity, row.revenue_line, row.rail_code, row.mode, row.currency,
                                        row.orders_count, row.gross_amount_minor, row.refund_amount_minor, row.indirect_tax_minor,
                                        row.channel_fee_minor, row.fulfillment_cogs_minor, row.fx_bank_fee_minor, row.promo_subsidy_minor,
                                        row.non_withdrawable_credit_minor, row.bank_net_received_minor, row.reconciled_batches_count,
                                        row.cost_basis, row.reconciliation_state, row.overdue_receivable_days, row.medical_commission_minor,
                                        row.sub_category, row.source_label, actor, now,
                                    ),
                                )
                            else:
                                stored = MarginSnapshotRow(
                                    period_day=row.period_day,
                                    legal_entity=row.legal_entity,
                                    revenue_line=row.revenue_line,
                                    rail_code=row.rail_code,
                                    mode=row.mode,
                                    currency=row.currency,
                                    orders_count=row.orders_count,
                                    gross_amount_minor=row.gross_amount_minor,
                                    refund_amount_minor=row.refund_amount_minor,
                                    indirect_tax_minor=row.indirect_tax_minor,
                                    channel_fee_minor=row.channel_fee_minor,
                                    fulfillment_cogs_minor=row.fulfillment_cogs_minor,
                                    fx_bank_fee_minor=row.fx_bank_fee_minor,
                                    promo_subsidy_minor=row.promo_subsidy_minor,
                                    non_withdrawable_credit_minor=row.non_withdrawable_credit_minor,
                                    bank_net_received_minor=row.bank_net_received_minor,
                                    reconciled_batches_count=row.reconciled_batches_count,
                                    cost_basis=row.cost_basis,
                                    reconciliation_state=row.reconciliation_state,
                                    overdue_receivable_days=row.overdue_receivable_days,
                                    medical_commission_minor=row.medical_commission_minor,
                                    sub_category=row.sub_category,
                                    source_label=row.source_label,
                                    imported_by=actor,
                                    imported_at=now,
                                )
                                self._snapshots[(
                                    row.period_day, row.legal_entity, row.revenue_line,
                                    row.rail_code, row.currency, row.source_label,
                                )] = stored
                        if fx_rates and fx_as_of:
                            self._fx_rates = dict(fx_rates)
                            self._fx_as_of_date = fx_as_of
                        imported_count = len(validated)
                        safe_ref = f"batch:{validated[0].period_day.strftime('%Y%m%d')}:{imported_count}"
                        audit_note = f"rows={imported_count} {clean_reason}"[:280]
                        self._record_audit(now, actor, "snapshot_import", safe_ref, "success", audit_note)
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.MARGIN_SNAPSHOT_IMPORT, actor,
                            result=AuditResult.SUCCESS, margin_ref=safe_ref,
                            margin_reason=audit_note,
                        ))
        if rejection is not None:
            raise rejection
        return imported_count

    def append_schedule_version(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        rail_code: str,
        legal_entity: str,
        currency: str,
        fee_bps_raw: str,
        fixed_fee_minor_raw: str,
        fx_spread_bps_raw: str,
        unit_cogs_minor_raw: str,
        effective_from_raw: str,
        reason: str,
    ) -> MarginCostScheduleRow:
        """Append-only versioned fee/COGS schedule (ADMIN only; never overwrites prior versions)."""
        rejection: Exception | None = None
        created: MarginCostScheduleRow | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in MARGIN_SCHEDULE_ADMIN_ROLES:
                self._record_audit(now, actor, "schedule_update", "sched:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.MARGIN_SCHEDULE_UPDATE, actor,
                    result=AuditResult.DENIED, margin_ref="sched:denied_role",
                    margin_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            else:
                try:
                    rail = rail_code.strip()
                    ent = legal_entity.strip()
                    curr = currency.strip().upper()
                    if ent not in LEGAL_ENTITIES:
                        raise MarginError("invalid_legal_entity")
                    if rail not in RAIL_CODES or rail not in ENTITY_ALLOWED_RAILS[ent]:
                        raise MarginError("illegal_entity_rail_combination")
                    if not CURRENCY_RE.fullmatch(curr):
                        raise MarginError("invalid_currency")

                    def _parse_uint(raw: str, name: str, upper: int) -> int:
                        s = raw.strip()
                        if not s.isascii() or not s.isdecimal():
                            raise MarginError(f"invalid_{name}")
                        v = int(s)
                        if not (0 <= v <= upper):
                            raise MarginError(f"invalid_{name}")
                        return v

                    fee_bps = _parse_uint(fee_bps_raw, "fee_bps", 10_000)
                    fixed_fee = _parse_uint(fixed_fee_minor_raw, "fixed_fee_minor", 100_000_000)
                    fx_bps = _parse_uint(fx_spread_bps_raw, "fx_spread_bps", 10_000)
                    unit_cogs = _parse_uint(unit_cogs_minor_raw, "unit_cogs_minor", 100_000_000)
                    try:
                        eff_day = date.fromisoformat(effective_from_raw.strip())
                    except ValueError:
                        raise MarginError("invalid_effective_from") from None
                    clean_reason = _scrub_reason_strict(reason, required=True)
                    assert clean_reason is not None
                except MarginError as exc:
                    code = str(exc)
                    self._record_audit(now, actor, "schedule_update", "sched:invalid", "invalid", code)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.MARGIN_SCHEDULE_UPDATE, actor,
                        result=AuditResult.DENIED, margin_ref="sched:invalid",
                        margin_reason=code,
                    ))
                    rejection = exc
                else:
                    if self._pg is not None:
                        prev = self._db().execute(
                            "SELECT COALESCE(MAX(version_num), 0)::int FROM jt_workbench.margin_cost_schedules "
                            "WHERE rail_code = %s AND legal_entity = %s AND currency = %s",
                            (rail, ent, curr),
                        ).fetchone()
                        next_ver = (int(prev[0]) if prev else 0) + 1
                    else:
                        existing = [
                            s.version_num for s in self._schedules
                            if s.rail_code == rail and s.legal_entity == ent and s.currency == curr
                        ]
                        next_ver = (max(existing) if existing else 0) + 1
                    sched = MarginCostScheduleRow(
                        schedule_id=secrets.token_hex(16),
                        rail_code=rail,
                        legal_entity=ent,
                        currency=curr,
                        fee_bps=fee_bps,
                        fixed_fee_minor=fixed_fee,
                        fx_spread_bps=fx_bps,
                        unit_cogs_minor=unit_cogs,
                        effective_from=eff_day,
                        version_num=next_ver,
                        reason=clean_reason,
                        created_by=actor,
                        created_at=now,
                    )
                    if self._pg is not None:
                        self._db().execute(
                            "INSERT INTO jt_workbench.margin_cost_schedules ("
                            "schedule_id, rail_code, legal_entity, currency, fee_bps, fixed_fee_minor, "
                            "fx_spread_bps, unit_cogs_minor, effective_from, version_num, reason, created_by, created_at"
                            ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                sched.schedule_id, sched.rail_code, sched.legal_entity, sched.currency,
                                sched.fee_bps, sched.fixed_fee_minor, sched.fx_spread_bps, sched.unit_cogs_minor,
                                sched.effective_from, sched.version_num, sched.reason, sched.created_by, sched.created_at,
                            ),
                        )
                    else:
                        self._schedules.append(sched)
                    safe_ref = f"sched:{rail[:24]}:v{next_ver}".lower()
                    audit_note = f"{ent}/{curr} fee={fee_bps}bps cogs={unit_cogs} {clean_reason}"[:280]
                    self._record_audit(now, actor, "schedule_update", safe_ref, "success", audit_note)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.MARGIN_SCHEDULE_UPDATE, actor,
                        result=AuditResult.SUCCESS, margin_ref=safe_ref,
                        margin_reason=audit_note,
                    ))
                    created = sched
        if rejection is not None:
            raise rejection
        assert created is not None
        return created


def build_summary_payload(report: MarginReport, *, as_of: date) -> dict[str, Any]:
    """Build strictly PII-free JSON monitoring summary for `/admin/commerce/margin/summary.json`."""
    return {
        "version": "g2c-margin-summary.1",
        "as_of": as_of.isoformat(),
        "status": report.status,
        "total_orders": report.total_orders,
        "currencies": list(report.currencies),
        "currency_totals": report.currency_totals,
        "anomalies_count": len(report.anomalies),
        "anomalies": [
            {
                "anomaly_code": a.anomaly_code,
                "severity": a.severity,
                "legal_entity": a.legal_entity,
                "revenue_line": a.revenue_line,
                "rail_code": a.rail_code,
                "currency": a.currency,
                "title": a.title,
                "variance_minor": a.variance_minor,
            }
            for a in report.anomalies
        ],
        "entities": [
            {
                "legal_entity": e.legal_entity,
                "currency": e.currency,
                "orders_count": e.orders_count,
                "net_revenue_minor": e.net_revenue_minor,
                "net_margin_minor": e.net_margin_minor,
                "net_margin_bps": e.net_margin_bps,
                "bank_net_received_minor": e.bank_net_received_minor,
                "settlement_variance_minor": e.settlement_variance_minor,
                "non_withdrawable_credit_minor": e.non_withdrawable_credit_minor,
                "compliance_ok": e.compliance_ok,
            }
            for e in report.entity_summaries
        ],
        "trip_pass_comparison": [
            {
                "rail_code": c.rail_code,
                "legal_entity": c.legal_entity,
                "currency": c.currency,
                "orders_count": c.orders_count,
                "avg_fee_bps": c.avg_fee_bps,
                "net_margin_bps": c.net_margin_bps,
                "savings_vs_sbp_bps": c.savings_vs_sbp_bps,
            }
            for c in report.trip_pass_comparison
        ],
        "pass_promo_memo_by_currency": report.pass_promo_memo_by_currency,
        "usd_equivalent_memo": report.usd_equivalent_memo,
    }


def _render_margin_page(
    session: Session,
    *,
    report: MarginReport,
    today: date,
    filters: dict[str, str],
    available_currencies: tuple[str, ...],
    custom_schedules: tuple[MarginCostScheduleRow, ...],
    audits: tuple[MarginAuditEntry, ...] | None,
    notice: str = "",
    error_notice: str = "",
    status: int = 200,
) -> Response:
    can_write = session.role in MARGIN_WRITE_ROLES
    can_schedule = session.role in MARGIN_SCHEDULE_ADMIN_ROLES

    status_chip = (
        '<span class="pk-badge pk-badge-ok">OPS-MARGIN.1 实时</span>'
        if report.status == "live"
        else '<span class="pk-badge pk-badge-ok">PostgreSQL 已导入快照</span>'
        if report.status == "snapshots"
        else '<span class="pk-badge pk-badge-danger">实时通道暂不可用 (Unavailable)</span>'
        if report.status == "unavailable"
        else '<span class="pk-badge pk-badge-warn">未接入空态 (Unconfigured)</span>'
    )
    notice_html = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    error_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""

    # Filter bar
    entity_opts = {"all": "全部主体", **{e: e for e in LEGAL_ENTITIES}}
    line_opts = {"all": "全部 5 条收入线", **REVENUE_LINE_LABELS}
    curr_opts = {"all": "全部币种", **{c: c for c in available_currencies}}
    anom_opts = {"": "全部行", "1": "仅看待对账/异常"}
    filter_html = (
        f'<form class="panel mg-filters" method="get" action="{PATH}" aria-label="筛选净毛利驾驶舱">'
        f'<label>周期<select name="period">{pages.select_options(PERIODS, filters["period"])}</select></label>'
        f'<label>法定主体<select name="entity">{pages.select_options(entity_opts, filters["entity"])}</select></label>'
        f'<label>收入线<select name="line">{pages.select_options(line_opts, filters["line"])}</select></label>'
        f'<label>币种<select name="currency">{pages.select_options(curr_opts, filters["currency"])}</select></label>'
        f'<label>异常筛选<select name="anomaly_only">{pages.select_options(anom_opts, filters["anomaly_only"])}</select></label>'
        f'<div class="mg-filter-actions"><button type="submit">筛选</button>'
        f'<a class="mg-reset-link" href="{PATH}">重置</a></div>'
        '</form>'
    )

    # Empty state or KPI cards
    if report.status == "unavailable":
        kpi_section = (
            '<section class="panel mg-empty-banner" role="alert">'
            '<strong>OPS-MARGIN.1 实时通道暂不可用（Fail-Closed）</strong>'
            f'<p class="muted">{escape(report.source_note)}</p>'
            '<p class="muted">请检查 <code>JT_WORKBENCH_MARGIN_SOCKET</code> 后端进程与权限，或由授权角色导入真实聚合对账 JSON 快照作为只读备援。</p>'
            '</section>'
        )
    elif report.status == "unconfigured":
        kpi_section = (
            '<section class="panel mg-empty-banner" role="status">'
            '<strong>五维净毛利实时通道未接入且暂无已导入对账快照</strong>'
            f'<p class="muted">{escape(report.source_note)}</p>'
            '<p class="muted">本页仅展示下方不可变参考费率基线与三主体合规护栏说明；授权角色（<code>admin</code> / <code>ops</code>）可直接导入真实聚合对账 JSON 快照。</p>'
            '</section>'
        )
    else:
        kpi_blocks: list[str] = []
        for curr in report.currencies:
            tot = report.currency_totals[curr]
            margin_cls = " mg-kpi-danger" if tot["net_margin_minor"] < 0 else " mg-kpi-ok"
            anom_cls = " mg-kpi-danger" if report.anomalies else " mg-kpi-ok"
            kpi_blocks.append(
                f'<section class="mg-currency-block" aria-label="{escape(curr)} 核心净毛利指标">'
                f'<h2>核心净毛利 KPI（{escape(curr)} 单币种独立口径 · {tot["orders_count"]:,} 笔）</h2>'
                '<dl class="mg-kpis">'
                f'<div class="panel mg-kpi"><dt>实收净额 (Net Revenue)</dt>'
                f'<dd>{escape(_format_minor(tot["net_revenue_minor"], curr))}</dd>'
                f'<div class="mg-kpi-sub">毛额 {escape(_format_minor(tot["gross_amount_minor"], curr))} · 退款 {escape(_format_minor(tot["refund_amount_minor"], curr))}</div></div>'
                f'<div class="panel mg-kpi"><dt>通道与支付费</dt>'
                f'<dd>{escape(_format_minor(tot["channel_fee_minor"], curr))}</dd>'
                f'<div class="mg-kpi-sub">平均费率 {escape(_format_bps_pct(tot["channel_fee_bps"]))} · FX/银行费 {escape(_format_minor(tot["fx_bank_fee_minor"], curr))}</div></div>'
                f'<div class="panel mg-kpi"><dt>直接履约成本 (COGS)</dt>'
                f'<dd>{escape(_format_minor(tot["fulfillment_cogs_minor"], curr))}</dd>'
                f'<div class="mg-kpi-sub">实体服务券补贴 {escape(_format_minor(tot["promo_subsidy_minor"], curr))}</div></div>'
                f'<div class="panel mg-kpi{margin_cls}"><dt>真实净毛利 (Cash Net Margin)</dt>'
                f'<dd>{escape(_format_minor(tot["net_margin_minor"], curr))}</dd>'
                f'<div class="mg-kpi-sub">净毛利率 {escape(_format_bps_pct(tot["net_margin_bps"]))}</div></div>'
                f'<div class="panel mg-kpi"><dt>不可提现上游信用池（隔离）</dt>'
                f'<dd>{escape(_format_minor(tot["non_withdrawable_credit_minor"], curr))}</dd>'
                f'<div class="mg-kpi-sub">C04 铁律：严禁并入现金净毛利</div></div>'
                f'<div class="panel mg-kpi{anom_cls}"><dt>待对账与红线异常总数</dt>'
                f'<dd>{len(report.anomalies)}</dd>'
                f'<div class="mg-kpi-sub">覆盖 9 类自动红线核验</div></div>'
                '</dl></section>'
            )
        if report.usd_equivalent_memo:
            m = report.usd_equivalent_memo
            kpi_blocks.append(
                '<section class="panel mg-memo-box">'
                f'<strong>参考汇总折算（USD Equivalent Memo · 汇率基准日 {escape(m["as_of"])}）</strong>'
                f'<p>折算净收入 {escape(_format_minor(m["net_revenue_usd_minor"], "USD"))} · '
                f'折算净毛利 {escape(_format_minor(m["net_margin_usd_minor"], "USD"))}</p>'
                f'<p class="muted">{escape(m["disclaimer"])}</p></section>'
            )
        elif len(report.currencies) > 1:
            kpi_blocks.append(
                '<section class="panel mg-memo-box">'
                '<strong>跨币种折算提示：</strong>未提供参考汇率，请按单币种账本独立核对（严禁直接将 CNY/HKD/USD 相加）。'
                '</section>'
            )
        kpi_section = "".join(kpi_blocks)

    # Top anomaly alert wall
    anomaly_section = ""
    if report.anomalies:
        cards = []
        for a in report.anomalies:
            badge_cls = "pk-badge-danger" if a.severity in ("critical", "high") else "pk-badge-warn"
            cards.append(
                f'<article class="mg-anomaly-card mg-sev-{escape(a.severity)}">'
                '<div class="mg-anomaly-head">'
                f'<span class="pk-badge {badge_cls}">{escape(ANOMALY_SEVERITY_LABELS.get(a.severity, a.severity))}</span>'
                f'<code>{escape(a.anomaly_code)}</code>'
                f'<span class="pk-badge pk-badge-neutral">{escape(a.legal_entity)} · {escape(a.currency)}</span>'
                '</div>'
                f'<h3>{escape(a.title)}</h3>'
                f'<p class="mg-anomaly-detail">{escape(a.detail)}</p>'
                f'<p class="mg-anomaly-action"><strong>处置建议：</strong>{escape(a.recommended_action)}</p>'
                '</article>'
            )
        anomaly_section = (
            '<section class="panel mg-section" aria-label="待对账与合规红线异常告警">'
            f'<h2>待对账与合规红线异常（{len(report.anomalies)} 项）</h2>'
            f'<div class="mg-anomaly-grid">{"".join(cards)}</div></section>'
        )

    # Five-line waterfall table
    waterfall_rows = []
    for g in report.line_rail_groups:
        row_cls = ' class="mg-row-anomaly"' if g.has_anomaly else ""
        state_badge_cls = (
            "pk-badge-danger" if g.reconciliation_state == "variance" or g.net_margin_minor < 0
            else "pk-badge-ok" if g.reconciliation_state == "reconciled"
            else "pk-badge-warn"
        )
        waterfall_rows.append(
            f'<tr{row_cls}>'
            f'<td data-label="收入线 / 通道"><strong>{escape(REVENUE_LINE_LABELS.get(g.revenue_line, g.revenue_line))}</strong>'
            f'<div class="fc-sub">{escape(RAIL_LABELS.get(g.rail_code, g.rail_code))} · <code>{escape(g.legal_entity)}</code></div></td>'
            f'<td data-label="订单数">{g.orders_count:,}</td>'
            f'<td data-label="毛额 / 退款">{escape(_format_minor(g.gross_amount_minor, g.currency))}'
            f'<div class="fc-sub">退 {escape(_format_minor(g.refund_amount_minor, g.currency))}</div></td>'
            f'<td data-label="通道费 (费率)">{escape(_format_minor(g.channel_fee_minor, g.currency))}'
            f'<div class="fc-sub">{escape(_format_bps_pct(g.channel_fee_bps))}</div></td>'
            f'<td data-label="履约 COGS / FX / 券">{escape(_format_minor(g.fulfillment_cogs_minor, g.currency))}'
            f'<div class="fc-sub">FX {escape(_format_minor(g.fx_bank_fee_minor, g.currency))} · 券 {escape(_format_minor(g.promo_subsidy_minor, g.currency))}</div></td>'
            f'<td data-label="真实净毛利"><strong>{escape(_format_minor(g.net_margin_minor, g.currency))}</strong>'
            f'<div class="fc-sub">毛利率 {escape(_format_bps_pct(g.net_margin_bps))} · 不可提现 {escape(_format_minor(g.non_withdrawable_credit_minor, g.currency))}</div></td>'
            f'<td data-label="对账与成本口径"><span class="pk-badge {state_badge_cls}">{escape(RECON_STATE_LABELS.get(g.reconciliation_state, g.reconciliation_state))}</span>'
            f'<div class="fc-sub">COGS: <code>{escape(g.cost_basis)}</code></div></td>'
            '</tr>'
        )
    waterfall_section = (
        '<section class="panel table-panel mg-section" aria-label="五维收入线净毛利瀑布明细">'
        '<div class="fc-count"><strong>五维收入线净毛利瀑布明细</strong>（整数最小货币单位 + Decimal 精确核算）</div>'
        '<div class="wb-table-scroll"><table class="mg-stack-table"><thead><tr>'
        '<th scope="col">收入线 / 通道 / 主体</th><th scope="col">订单数</th>'
        '<th scope="col">毛额 / 退款</th><th scope="col">通道费 (率)</th>'
        '<th scope="col">履约成本 / FX / 券</th><th scope="col">真实净毛利</th>'
        '<th scope="col">对账与口径</th>'
        f'</tr></thead><tbody>{"".join(waterfall_rows) or "<tr><td colspan=\"7\">暂无已导入对账快照明细。</td></tr>"}'
        '</tbody></table></div></section>'
    )

    # Trip Pass channel premium comparison strip
    tp_comp_section = ""
    if report.trip_pass_comparison:
        tp_rows = []
        for c in report.trip_pass_comparison:
            save_txt = (
                f"+{c.savings_vs_sbp_bps} bps" if (c.savings_vs_sbp_bps is not None and c.savings_vs_sbp_bps > 0)
                else f"{c.savings_vs_sbp_bps} bps" if c.savings_vs_sbp_bps is not None
                else "—"
            )
            tp_rows.append(
                '<tr>'
                f'<td data-label="收款通道"><strong>{escape(RAIL_LABELS.get(c.rail_code, c.rail_code))}</strong>'
                f'<div class="fc-sub"><code>{escape(c.legal_entity)}</code></div></td>'
                f'<td data-label="订单数">{c.orders_count:,}</td>'
                f'<td data-label="综合通道+FX费率">{escape(_format_bps_pct(c.avg_fee_bps))}</td>'
                f'<td data-label="净毛利率">{escape(_format_bps_pct(c.net_margin_bps))}</td>'
                f'<td data-label="相对 Apple SBP 15% 省费"><code>{escape(save_txt)}</code></td>'
                '</tr>'
            )
        tp_comp_section = (
            '<section class="panel table-panel mg-section" aria-label="Trip Pass 通道溢价直视">'
            '<div class="fc-count"><strong>Trip Pass 通道净留存对比（Apple SBP 15% vs Web Airwallex HK ~2.9% vs Stripe）</strong></div>'
            '<div class="wb-table-scroll"><table class="mg-stack-table"><thead><tr>'
            '<th scope="col">收款通道 / 主体</th><th scope="col">订单数</th>'
            '<th scope="col">综合通道+FX费率</th><th scope="col">净毛利率</th><th scope="col">相对 SBP 省费 (bps)</th>'
            f'</tr></thead><tbody>{"".join(tp_rows)}</tbody></table></div></section>'
        )

    # Three-entity settlement cards
    ent_cards = []
    if report.entity_summaries:
        for e in report.entity_summaries:
            comp_badge = (
                '<span class="pk-badge pk-badge-ok">红线通过</span>'
                if e.compliance_ok
                else '<span class="pk-badge pk-badge-danger">存在红线告警</span>'
            )
            ent_cards.append(
                '<article class="mg-entity-card">'
                f'<div class="mg-entity-head"><strong>{escape(LEGAL_ENTITY_LABELS.get(e.legal_entity, e.legal_entity))}</strong>'
                f'<span><code>{escape(e.currency)}</code> {comp_badge}</span></div>'
                '<dl class="mg-entity-dl">'
                f'<div><dt>净收入</dt><dd>{escape(_format_minor(e.net_revenue_minor, e.currency))}</dd></div>'
                f'<div><dt>应结现金净毛利</dt><dd>{escape(_format_minor(e.net_margin_minor, e.currency))} ({escape(_format_bps_pct(e.net_margin_bps))})</dd></div>'
                f'<div><dt>银行已核销实收</dt><dd>{escape(_format_minor(e.bank_net_received_minor, e.currency))}（{e.reconciled_batches_count} 批）</dd></div>'
                f'<div><dt>银行对账差异</dt><dd>{escape(_format_minor(e.settlement_variance_minor, e.currency))}</dd></div>'
                f'<div><dt>不可提现信用池</dt><dd>{escape(_format_minor(e.non_withdrawable_credit_minor, e.currency))}</dd></div>'
                '</dl>'
                f'<p class="fc-sub">{" · ".join(escape(n) for n in e.compliance_notes)}</p>'
                '</article>'
            )
    else:
        for ent in LEGAL_ENTITIES:
            ent_cards.append(
                '<article class="mg-entity-card">'
                f'<div class="mg-entity-head"><strong>{escape(LEGAL_ENTITY_LABELS[ent])}</strong>'
                '<span class="pk-badge pk-badge-neutral">暂无结算数据</span></div>'
                '<p class="muted">导入该主体真实结算快照后展示分币种银行实收与对账差异。</p></article>'
            )
    entity_section = (
        '<section class="panel mg-section" aria-label="三主体独立结算口径">'
        '<h2>三主体独立结算口径（CN_GZ / HK / US_NM）</h2>'
        f'<div class="mg-entity-grid">{"".join(ent_cards)}</div>'
        + (
            '<p class="fc-sub"><strong>Pass 联动实体服务券交叉补贴备查（Apple 3.1.3(e) 独立备查 Memo）：</strong>'
            + " · ".join(f"{escape(c)} {escape(_format_minor(v, c))}" for c, v in sorted(report.pass_promo_memo_by_currency.items()))
            + '</p>'
            if report.pass_promo_memo_by_currency else ""
        )
        + '</section>'
    )

    # Reference baseline + versioned fee schedules table
    base_sched_rows = "".join(
        '<tr>'
        f'<td data-label="收入线 / 通道"><strong>{escape(REVENUE_LINE_LABELS[s.revenue_line])}</strong>'
        f'<div class="fc-sub"><code>{escape(s.rail_code)}</code> · {escape(s.legal_entity)}</div></td>'
        f'<td data-label="币种"><code>{escape(s.currency)}</code></td>'
        f'<td data-label="基准通道费">{escape(_format_bps_pct(s.fee_bps))} + {escape(_format_minor(s.fixed_fee_minor, s.currency))}</td>'
        f'<td data-label="FX 汇损 / 单笔 COGS">{escape(_format_bps_pct(s.fx_spread_bps))} / {escape(_format_minor(s.unit_cogs_minor, s.currency))}</td>'
        f'<td data-label="健康毛利区间">{escape(s.healthy_margin_range)}<div class="fc-sub">{escape(s.note)}</div></td>'
        '</tr>'
        for s in DEFAULT_FEE_SCHEDULES.values()
    )
    custom_sched_rows = "".join(
        '<tr>'
        f'<td data-label="版本 / 通道"><code>v{s.version_num}</code> · <code>{escape(s.rail_code)}</code>'
        f'<div class="fc-sub">{escape(s.legal_entity)} · 生效 {escape(s.effective_from.isoformat())}</div></td>'
        f'<td data-label="币种"><code>{escape(s.currency)}</code></td>'
        f'<td data-label="费率">{escape(_format_bps_pct(s.fee_bps))} + {escape(_format_minor(s.fixed_fee_minor, s.currency))}</td>'
        f'<td data-label="FX / 单笔 COGS">{escape(_format_bps_pct(s.fx_spread_bps))} / {escape(_format_minor(s.unit_cogs_minor, s.currency))}</td>'
        f'<td data-label="操作人 / 理由"><code>{escape(s.created_by)}</code> · {escape(s.reason)}</td>'
        '</tr>'
        for s in custom_schedules
    )
    schedules_section = (
        '<section class="panel table-panel mg-section" aria-label="五维费率基线与版本化成本表">'
        '<div class="fc-count"><strong>五维费率基线参考表</strong>（只读基线，不产生虚构营收）</div>'
        '<div class="wb-table-scroll"><table class="mg-stack-table"><thead><tr>'
        '<th scope="col">收入线 / 通道</th><th scope="col">币种</th>'
        '<th scope="col">通道费基线</th><th scope="col">FX / 估算单笔 COGS</th><th scope="col">健康净毛利与说明</th>'
        f'</tr></thead><tbody>{base_sched_rows}</tbody></table></div>'
        + (
            '<div class="fc-count"><strong>已追加自定义费率版本（只追加，永不篡改历史）</strong></div>'
            '<div class="wb-table-scroll"><table class="mg-stack-table"><thead><tr>'
            '<th scope="col">版本 / 通道</th><th scope="col">币种</th><th scope="col">费率</th>'
            '<th scope="col">FX / COGS</th><th scope="col">创建人与理由</th>'
            f'</tr></thead><tbody>{custom_sched_rows}</tbody></table></div>'
            if custom_sched_rows else ""
        )
        + '</section>'
    )

    # Admin/Ops controlled tools
    tools_blocks: list[str] = []
    if can_write:
        tools_blocks.append(
            f'<section class="panel mg-tool"><h2>导入聚合对账快照 JSON（零 PII）</h2>'
            '<p class="muted">遵循 <code>g2c-margin-snapshot.1</code>，所有金额为非负整数最小货币单位，严禁邮箱/卡号/护照号/IP。</p>'
            f'<form method="post" action="{IMPORT_PATH}">{pages.csrf_field(session.csrf)}'
            '<label>JSON 快照载荷<textarea name="payload" rows="7" required placeholder=\'{"schema_version":"g2c-margin-snapshot.1","rows":[...]}\'></textarea></label>'
            '<label>导入审计理由（必填）<input name="reason" maxlength="240" required></label>'
            '<button type="submit">校验并导入对账快照</button></form></section>'
        )
    if can_schedule:
        tools_blocks.append(
            f'<section class="panel mg-tool"><h2>追加费率 / COGS 新版本（仅 ADMIN · 只追加）</h2>'
            '<p class="muted">历史版本永久只读可重放，本操作仅追加新 <code>version_num</code>。</p>'
            f'<form method="post" action="{SCHEDULES_PATH}">{pages.csrf_field(session.csrf)}'
            f'<label>法定主体<select name="legal_entity">{pages.select_options({e: e for e in LEGAL_ENTITIES})}</select></label>'
            f'<label>收款通道<select name="rail_code">{pages.select_options(RAIL_LABELS)}</select></label>'
            '<label>ISO 币种（如 USD/CNY）<input name="currency" maxlength="3" value="USD" required></label>'
            '<label>渠道费率（bps，如 1500 = 15.00%）<input name="fee_bps" inputmode="numeric" maxlength="5" value="290" required></label>'
            '<label>固定费（minor，如 30 = $0.30）<input name="fixed_fee_minor" inputmode="numeric" maxlength="9" value="30" required></label>'
            '<label>FX 汇损（bps）<input name="fx_spread_bps" inputmode="numeric" maxlength="5" value="0" required></label>'
            '<label>单笔预估 COGS（minor）<input name="unit_cogs_minor" inputmode="numeric" maxlength="9" value="110" required></label>'
            f'<label>生效日期<input type="date" name="effective_from" value="{escape(today.isoformat())}" required></label>'
            '<label>变更审计理由（必填）<input name="reason" maxlength="240" required></label>'
            '<button type="submit">追加新费率版本</button></form></section>'
        )
    tools_section = f'<div class="mg-tools-grid">{"".join(tools_blocks)}</div>' if tools_blocks else ""

    # Audit log section
    audit_section = ""
    if audits is not None:
        a_rows = "".join(
            f'<tr><td data-label="时间戳">{a.timestamp}</td>'
            f'<td data-label="操作人"><code>{escape(a.actor)}</code></td>'
            f'<td data-label="动作"><code>{escape(a.action)}</code></td>'
            f'<td data-label="引用"><code>{escape(a.target_ref)}</code></td>'
            f'<td data-label="结果"><code>{escape(a.outcome)}</code></td>'
            f'<td data-label="理由">{escape(a.reason or "—")}</td></tr>'
            for a in audits
        ) or '<tr><td colspan="6">暂无净毛利审计记录。</td></tr>'
        audit_section = (
            '<section class="panel table-panel mg-section" aria-label="净毛利审计日志">'
            '<div class="fc-count"><strong>净毛利驾驶舱审计日志</strong>（只追加不可篡改 · 零 PII）</div>'
            '<div class="wb-table-scroll"><table class="mg-stack-table"><thead><tr>'
            '<th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>'
            '<th scope="col">目标引用</th><th scope="col">结果</th><th scope="col">理由</th>'
            f'</tr></thead><tbody>{a_rows}</tbody></table></div></section>'
        )

    body = (
        '<section class="mg-page">'
        '<div class="pk-heading"><div>'
        '<div class="pk-kicker">jtadmin 3.0 · 五维商业净毛利驾驶舱 / Net Margin Cockpit</div>'
        '<h1>五维商业净毛利驾驶舱</h1>'
        f'<p class="muted">基准日（UTC+8）<time>{escape(today.isoformat())}</time> · '
        '严格最小权限（客服角色禁止访问 P&amp;L / 银行结算）· 三主体独立核算</p>'
        '</div>'
        '<div class="mg-head-actions">'
        f'{status_chip}'
        f'<a class="kb-json-link" href="{commerce_console.PATH}">‹ Commerce 交易台</a>'
        f'<a class="kb-json-link" href="{SUMMARY_JSON_PATH}">summary.json</a>'
        '</div></div>'
        f'{notice_html}{error_html}{filter_html}{kpi_section}{anomaly_section}'
        f'{waterfall_section}{tp_comp_section}{entity_section}{schedules_section}'
        f'{tools_section}{audit_section}</section>'
    )
    return pages.page("五维商业净毛利驾驶舱", body, session=session, status=status)


def register_margin_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    client: MarginClient | None,
    store: MarginStore,
) -> None:
    """Attach `/admin/commerce/margin*` routes to the workbench FastAPI app."""
    from .app import read_form, session_token

    def _load_rows_and_report(
        session: Session,
        today: date,
        *,
        period: str,
        entity: str,
        line: str,
        currency: str,
        anomaly_only: bool,
    ) -> tuple[MarginReport, tuple[str, ...]]:
        live_rows: tuple[MarginSnapshotRow, ...] = ()
        live_available = False
        if client is not None:
            try:
                live_rows = client.fetch_rows(session.username, period=period)
                live_available = True
            except MarginUnavailable:
                live_available = False
        fx_rates: dict[str, str] | None = None
        fx_as_of: str | None = None
        if live_available:
            all_rows = live_rows
        else:
            with auth.store.locked(), store._lock:
                all_rows = store.list_snapshots()
                fx_rates, fx_as_of = store.latest_fx_memo()
        available_currencies = tuple(sorted({r.currency for r in all_rows}))
        report = compute_margin_report(
            all_rows,
            today=today,
            period=period,
            entity=entity,
            line=line,
            currency=currency,
            anomaly_only=anomaly_only,
            live_configured=client is not None,
            live_available=live_available,
            fx_rates=fx_rates,
            fx_as_of_date=fx_as_of,
        )
        return report, available_currencies

    @app.get(PATH)
    def margin_cockpit(request: Request) -> Response:
        rejection: Exception | None = None
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in MARGIN_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
        if rejection is not None:
            raise rejection

        params = request.query_params
        allowed = {"period", "entity", "line", "currency", "anomaly_only"}
        if len(params.multi_items()) != len(params) or set(params) - allowed:
            raise HTTPException(400, "筛选参数无效。")

        period = params.get("period", "all").strip() or "all"
        entity = params.get("entity", "all").strip() or "all"
        line = params.get("line", "all").strip() or "all"
        currency = params.get("currency", "all").strip() or "all"
        anomaly_only_raw = params.get("anomaly_only", "").strip()

        if period not in PERIODS:
            raise HTTPException(400, "周期筛选无效。")
        if entity != "all" and entity not in LEGAL_ENTITIES:
            raise HTTPException(400, "主体筛选无效。")
        if line != "all" and line not in REVENUE_LINES:
            raise HTTPException(400, "收入线筛选无效。")
        if currency != "all" and not CURRENCY_RE.fullmatch(currency):
            raise HTTPException(400, "币种筛选无效。")
        if anomaly_only_raw not in ("", "1"):
            raise HTTPException(400, "异常筛选参数无效。")

        today = date.fromisoformat(china_today(now))
        report, available_currencies = _load_rows_and_report(
            session,
            today,
            period=period,
            entity=entity,
            line=line,
            currency=currency,
            anomaly_only=(anomaly_only_raw == "1"),
        )
        with auth.store.locked(), store._lock:
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            schedules = store.list_schedules(limit=50)
            audits = store.recent_audit(limit=30) if session.role in AUDIT_READ_ROLES else None
        return _render_margin_page(
            session,
            report=report,
            today=today,
            filters={
                "period": period,
                "entity": entity,
                "line": line,
                "currency": currency,
                "anomaly_only": anomaly_only_raw,
            },
            available_currencies=available_currencies,
            custom_schedules=schedules,
            audits=audits,
        )

    @app.get(SUMMARY_JSON_PATH)
    def margin_summary_json(request: Request) -> Response:
        rejection: Exception | None = None
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in MARGIN_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
        if rejection is not None:
            raise rejection
        if len(request.query_params) > 0:
            raise HTTPException(400, "不支持的查询参数。")
        today = date.fromisoformat(china_today(now))
        report, _ = _load_rows_and_report(
            session, today, period="all", entity="all", line="all", currency="all", anomaly_only=False,
        )
        with auth.store.locked():
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        return JSONResponse(build_summary_payload(report, as_of=today))

    @app.post(IMPORT_PATH)
    async def margin_import_snapshots(request: Request) -> Response:
        fields = await read_form(request, origin, ("payload", "reason", "csrf"), limit=MAX_IMPORT_FORM_BYTES)
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                store.import_snapshots(
                    auth, session.username, session.role,
                    raw_payload=fields["payload"],
                    reason=fields["reason"],
                )
            except AccessDenied as exc:
                rejection = exc
            except MarginConflict as exc:
                rejection = HTTPException(409, f"净毛利快照冲突：{exc}")
            except MarginError as exc:
                rejection = HTTPException(400, f"净毛利快照导入失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)

    @app.post(SCHEDULES_PATH)
    async def margin_append_schedule(request: Request) -> Response:
        fields = await read_form(
            request,
            origin,
            (
                "rail_code", "legal_entity", "fee_bps", "fixed_fee_minor",
                "currency", "fx_spread_bps", "unit_cogs_minor",
                "effective_from", "reason", "csrf",
            ),
        )
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                store.append_schedule_version(
                    auth, session.username, session.role,
                    rail_code=fields["rail_code"],
                    legal_entity=fields["legal_entity"],
                    currency=fields["currency"],
                    fee_bps_raw=fields["fee_bps"],
                    fixed_fee_minor_raw=fields["fixed_fee_minor"],
                    fx_spread_bps_raw=fields["fx_spread_bps"],
                    unit_cogs_minor_raw=fields["unit_cogs_minor"],
                    effective_from_raw=fields["effective_from"],
                    reason=fields["reason"],
                )
            except AccessDenied as exc:
                rejection = exc
            except MarginConflict as exc:
                rejection = HTTPException(409, f"费率版本冲突：{exc}")
            except MarginError as exc:
                rejection = HTTPException(400, f"费率参数无效：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)
