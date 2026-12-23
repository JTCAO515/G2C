"""Commercialization & Apple IAP billing / promo / refund desk (`/admin/billing`, OW4 #3568).

Strict security & privacy guarantees:
- Subscription & order read-only lookup calls default-off `OPS-BILLING.1` Unix socket
  (`JT_WORKBENCH_BILLING_SOCKET`). When unconfigured, honestly displays "Apple IAP 账单通道未接入"
  and never fabricates entitlement records.
- Promo / redemption codes: stores ONLY masked prefix/mask (`G2CP****9X2K`) and SHA-256 hash.
  Plaintext redemption codes are NEVER stored in PostgreSQL, NEVER written to audit logs, and
  NEVER echoed back in HTML responses or error messages.
- Apple IAP refund verification tickets enforce four-eyes review (`author != reviewer`) both in
  application logic and via PostgreSQL CHECK constraints.
- Transaction audit iron rule: denial/failure audits commit by exiting `with auth.store.locked(), self._lock:`
  BEFORE raising any exception.
- Auth (`auth.require_session()`) ALWAYS runs BEFORE validating path `batch_id` / `ticket_id` format.
"""
from __future__ import annotations

from asyncio import to_thread
from dataclasses import dataclass, replace
import hashlib
from html import escape
import json
from pathlib import Path
import re
import secrets
import socket
from threading import RLock
from typing import TYPE_CHECKING
import unicodedata

from cj_strict_json import reject_duplicates
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import pages
from .auth import AccessDenied, Auth
from .rbac import (
    AUDIT_READ_ROLES,
    BILLING_APPROVE_ROLES,
    BILLING_READ_ROLES,
    BILLING_TICKET_CREATE_ROLES,
    BILLING_WRITE_ROLES,
)
from .store import AuditAction, AuditEvent, AuditResult, Role, Session

if TYPE_CHECKING:
    from .postgres import PostgresStore

PATH = "/admin/billing"
SOCKET_VARIABLE = "JT_WORKBENCH_BILLING_SOCKET"
VERSION = "OPS-BILLING.1"
MAX_ANSWER = 32 * 1024
TIMEOUT = 5.0

PRODUCT_TIERS = ("monthly", "annual", "trip_pass", "vip_beta")
REFUND_PRODUCT_TIERS = (*PRODUCT_TIERS, "unknown")
PRODUCT_TIER_LABELS = {
    "monthly": "月度订阅（monthly）",
    "annual": "年度订阅（annual）",
    "trip_pass": "行程通行证（trip_pass）",
    "vip_beta": "内测权益（vip_beta）",
    "unknown": "未知档位（unknown）",
}
PROMO_STATES = ("active", "exhausted", "expired", "disabled")
PROMO_STATE_LABELS = {
    "active": "生效中",
    "exhausted": "已领完",
    "expired": "已过期",
    "disabled": "已停用",
}
REFUND_STATES = ("pending", "approved", "rejected")
REFUND_STATE_LABELS = {
    "pending": "待复核",
    "approved": "已核准",
    "rejected": "已驳回",
}

ACCOUNT_ID_RE = re.compile(r"^[a-z0-9]{12}$")
TX_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
PROMO_RAW_RE = re.compile(r"^[A-Za-z0-9-]{10,36}$")
PROMO_NORM_RE = re.compile(r"^[A-Z0-9]{10,32}$")
_EMAIL_IN_TEXT_RE = re.compile(r"[^\s@<>\"'(),;:]+@[^\s@<>\"'(),;:]+\.[A-Za-z]{2,}")
_REJECT_DUPLICATES = reject_duplicates(ValueError, "duplicate billing response field")


class BillingError(ValueError):
    """Invalid billing input."""


class BillingConflict(BillingError):
    """Duplicate promo hash or already-decided ticket/batch."""


class BillingUnavailable(RuntimeError):
    """OPS-BILLING.1 socket unconfigured, unreachable, or malformed."""


@dataclass(frozen=True)
class EntitlementSnapshot:
    account_id: str
    order_ref_mask: str | None
    product_tier: str
    state: str
    expires_at: str | None
    environment: str
    auto_renew: bool
    updated_at: str | None


@dataclass(frozen=True)
class BillingLookupResult:
    source_ready: bool
    generated_at: str
    entitlement: EntitlementSnapshot | None


@dataclass(frozen=True)
class PromoBatch:
    batch_id: str
    code_prefix: str
    code_sha256: str
    code_last4_mask: str
    campaign: str
    product_tier: str
    max_redemptions: int
    redeemed_count: int
    expires_at: int | None
    state: str
    reason: str
    created_by: str
    created_at: int
    disabled_by: str | None = None
    disabled_at: int | None = None
    disable_reason: str | None = None


@dataclass(frozen=True)
class RefundTicket:
    ticket_id: str
    account_id: str
    order_ref_mask: str
    product_tier: str
    reason: str
    author: str
    created_at: int
    state: str = "pending"
    reviewer: str | None = None
    reviewed_at: int | None = None
    review_note: str | None = None


@dataclass(frozen=True)
class BillingAuditEntry:
    timestamp: int
    actor: str
    action: str
    target_ref: str
    outcome: str
    reason: str | None


def _scrub_reason(raw: str | None, *, required: bool = False) -> str | None:
    if raw is None:
        if required:
            raise BillingError("reason_required")
        return None
    filtered = "".join(
        " " if ch in ("\t", "\n", "\r") or unicodedata.category(ch) in ("Zs", "Zl", "Zp")
        else "" if unicodedata.category(ch) in ("Cf", "Cc")
        else ch
        for ch in raw
    )
    cleaned = " ".join(filtered.split())
    if not cleaned:
        if required:
            raise BillingError("reason_required")
        return None
    return _EMAIL_IN_TEXT_RE.sub("[已脱敏邮箱]", cleaned)[:280]


def mask_order_ref(raw: str) -> str:
    cleaned = raw.strip()
    if "@" in cleaned or not TX_ID_RE.fullmatch(cleaned):
        raise BillingError("invalid_order_ref")
    tail = cleaned[-4:]
    return f"****{tail}"


def hash_and_mask_promo_code(raw_code: str) -> tuple[str, str, str]:
    """Return (prefix, sha256_hex, masked_label). Plaintext code is never retained."""
    raw = raw_code.strip()
    if not PROMO_RAW_RE.fullmatch(raw):
        raise BillingError("invalid_promo_code")
    normalized = raw.replace("-", "").upper()
    if not PROMO_NORM_RE.fullmatch(normalized):
        raise BillingError("invalid_promo_code")
    prefix = normalized[:4]
    tail = normalized[-4:] if len(normalized) >= 12 else normalized[-2:]
    masked = f"{prefix}****{tail}"
    digest = hashlib.sha256(normalized.encode("ascii")).hexdigest()
    return prefix, digest, masked


class BillingClient:
    """Read-only private Unix-socket client for `OPS-BILLING.1`."""

    def __init__(self, path: Path) -> None:
        if not path.is_absolute():
            raise ValueError("billing socket path must be absolute")
        self._path = path

    def lookup(
        self, staff: str, *, account_id: str | None = None, original_transaction_id: str | None = None,
    ) -> BillingLookupResult:
        if (account_id is None) == (original_transaction_id is None):
            raise BillingError("exactly_one_lookup_key_required")
        if account_id is not None and not ACCOUNT_ID_RE.fullmatch(account_id):
            raise BillingError("invalid_account_id")
        if original_transaction_id is not None and not TX_ID_RE.fullmatch(original_transaction_id):
            raise BillingError("invalid_transaction_id")
        req = {
            "version": VERSION,
            "op": "lookup",
            "staff": staff,
            "account_id": account_id,
            "original_transaction_id": original_transaction_id,
        }
        line = (json.dumps(req, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(TIMEOUT)
                sock.connect(str(self._path))
                sock.sendall(line)
                with sock.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            raise BillingUnavailable("transport_failed") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise BillingUnavailable("bad_response")
        try:
            doc = json.loads(raw[:-1].decode("utf-8"), object_pairs_hook=_REJECT_DUPLICATES)
        except (ValueError, UnicodeError):
            raise BillingUnavailable("malformed_response") from None
        if type(doc) is not dict or doc.get("outcome") != "ok":
            raise BillingUnavailable("upstream_refused")
        source_ready = doc.get("source_ready")
        if type(source_ready) is not bool:
            raise BillingUnavailable("bad_source_ready")
        gen = str(doc.get("generated_at") or "")[:64]
        raw_ent = doc.get("entitlement")
        if raw_ent is None:
            return BillingLookupResult(source_ready=source_ready, generated_at=gen, entitlement=None)
        if type(raw_ent) is not dict:
            raise BillingUnavailable("bad_entitlement")
        ent = EntitlementSnapshot(
            account_id=str(raw_ent.get("account_id") or "")[:32],
            order_ref_mask=str(raw_ent["order_ref_mask"])[:32] if raw_ent.get("order_ref_mask") is not None else None,
            product_tier=str(raw_ent.get("product_tier") or "unknown")[:32],
            state=str(raw_ent.get("state") or "unknown")[:32],
            expires_at=str(raw_ent["expires_at"])[:64] if raw_ent.get("expires_at") is not None else None,
            environment=str(raw_ent.get("environment") or "unknown")[:32],
            auto_renew=bool(raw_ent.get("auto_renew", False)),
            updated_at=str(raw_ent["updated_at"])[:64] if raw_ent.get("updated_at") is not None else None,
        )
        return BillingLookupResult(source_ready=source_ready, generated_at=gen, entitlement=ent)


class BillingStore:
    """Repository backed by `jt_workbench.billing_*` (PG) or in-memory dicts (unit tests)."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._promos: dict[str, PromoBatch] = {}
        self._promo_hashes: set[str] = set()
        self._tickets: dict[str, RefundTicket] = {}
        self._audit: list[BillingAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.ow4_connection()

    def _record_audit(
        self, now: int, actor: str, action: str, target_ref: str, outcome: str, reason: str | None = None,
    ) -> None:
        safe_reason = _scrub_reason(reason)
        if self._pg is not None:
            self._db().execute(
                "INSERT INTO jt_workbench.billing_audit "
                "(timestamp, actor, action, target_ref, outcome, reason) VALUES (%s, %s, %s, %s, %s, %s)",
                (now, actor, action, target_ref, outcome, safe_reason),
            )
        else:
            self._audit.append(BillingAuditEntry(now, actor, action, target_ref, outcome, safe_reason))

    def list_promos(self, *, state: str = "all", limit: int = 100) -> tuple[PromoBatch, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                if state != "all":
                    rows = self._db().execute(
                        "SELECT batch_id, code_prefix, code_sha256, code_last4_mask, campaign, product_tier, "
                        "max_redemptions, redeemed_count, expires_at, state, reason, created_by, created_at, "
                        "disabled_by, disabled_at, disable_reason "
                        "FROM jt_workbench.billing_promo_batches WHERE state = %s ORDER BY created_at DESC LIMIT %s",
                        (state, bounded),
                    ).fetchall()
                else:
                    rows = self._db().execute(
                        "SELECT batch_id, code_prefix, code_sha256, code_last4_mask, campaign, product_tier, "
                        "max_redemptions, redeemed_count, expires_at, state, reason, created_by, created_at, "
                        "disabled_by, disabled_at, disable_reason "
                        "FROM jt_workbench.billing_promo_batches ORDER BY created_at DESC LIMIT %s",
                        (bounded,),
                    ).fetchall()
                return tuple(PromoBatch(*r) for r in rows)
            items = [p for p in self._promos.values() if state == "all" or p.state == state]
            items.sort(key=lambda p: p.created_at, reverse=True)
            return tuple(items[:bounded])

    def list_refund_tickets(self, *, state: str = "all", limit: int = 100) -> tuple[RefundTicket, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                if state != "all":
                    rows = self._db().execute(
                        "SELECT ticket_id, account_id, order_ref_mask, product_tier, reason, author, "
                        "created_at, state, reviewer, reviewed_at, review_note "
                        "FROM jt_workbench.billing_refund_tickets WHERE state = %s ORDER BY created_at DESC LIMIT %s",
                        (state, bounded),
                    ).fetchall()
                else:
                    rows = self._db().execute(
                        "SELECT ticket_id, account_id, order_ref_mask, product_tier, reason, author, "
                        "created_at, state, reviewer, reviewed_at, review_note "
                        "FROM jt_workbench.billing_refund_tickets ORDER BY created_at DESC LIMIT %s",
                        (bounded,),
                    ).fetchall()
                return tuple(RefundTicket(*r) for r in rows)
            items = [t for t in self._tickets.values() if state == "all" or t.state == state]
            items.sort(key=lambda t: t.created_at, reverse=True)
            return tuple(items[:bounded])

    def recent_audit(self, limit: int = 50) -> tuple[BillingAuditEntry, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT timestamp, actor, action, target_ref, outcome, reason "
                    "FROM jt_workbench.billing_audit ORDER BY id DESC LIMIT %s",
                    (bounded,),
                ).fetchall()
                return tuple(BillingAuditEntry(*r) for r in rows)
            return tuple(reversed(self._audit[-bounded:]))

    def pending_refund_count(self) -> int:
        with self._lock:
            if self._pg is not None:
                row = self._db().execute(
                    "SELECT count(*)::int FROM jt_workbench.billing_refund_tickets WHERE state = 'pending'"
                ).fetchone()
                return int(row[0]) if row else 0
            return sum(1 for t in self._tickets.values() if t.state == "pending")

    def create_promo(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        raw_code: str,
        campaign: str,
        product_tier: str,
        max_redemptions_raw: str,
        reason: str,
    ) -> PromoBatch:
        rejection: Exception | None = None
        created: PromoBatch | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in BILLING_WRITE_ROLES:
                self._record_audit(now, actor, "promo_create", "promo:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.BILLING_PROMO_CREATE, actor,
                    result=AuditResult.DENIED, billing_ref="promo:denied_role",
                    billing_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            else:
                try:
                    prefix, code_sha256, masked = hash_and_mask_promo_code(raw_code)
                    clean_campaign = " ".join(campaign.replace("\0", "").split())
                    if not 1 <= len(clean_campaign) <= 80:
                        raise BillingError("invalid_campaign")
                    clean_campaign = _EMAIL_IN_TEXT_RE.sub("[已脱敏邮箱]", clean_campaign)[:80]
                    if product_tier not in PRODUCT_TIERS:
                        raise BillingError("invalid_product_tier")
                    max_raw = max_redemptions_raw.strip()
                    if not max_raw.isascii() or not max_raw.isdecimal():
                        raise BillingError("invalid_max_redemptions")
                    max_redemptions = int(max_raw)
                    if not 1 <= max_redemptions <= 100_000:
                        raise BillingError("invalid_max_redemptions")
                    clean_reason = _scrub_reason(reason, required=True)
                    assert clean_reason is not None
                except BillingError as exc:
                    code = str(exc)
                    # NEVER pass raw_code to audit!
                    self._record_audit(now, actor, "promo_create", "promo:invalid", "invalid", code)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_PROMO_CREATE, actor,
                        result=AuditResult.DENIED, billing_ref="promo:invalid",
                        billing_reason=code,
                    ))
                    rejection = exc
                else:
                    # Check duplicate hash before inserting.
                    if self._pg is not None:
                        dup = self._db().execute(
                            "SELECT 1 FROM jt_workbench.billing_promo_batches WHERE code_sha256 = %s",
                            (code_sha256,),
                        ).fetchone()
                        is_dup = dup is not None
                    else:
                        is_dup = code_sha256 in self._promo_hashes
                    if is_dup:
                        self._record_audit(now, actor, "promo_create", f"promo:{code_sha256[:16]}", "conflict", "duplicate_code_hash")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.BILLING_PROMO_CREATE, actor,
                            result=AuditResult.DENIED, billing_ref=f"promo:{code_sha256[:16]}",
                            billing_reason="duplicate_code_hash",
                        ))
                        rejection = BillingConflict("duplicate_code_hash")
                    else:
                        batch_id = secrets.token_hex(16)
                        batch = PromoBatch(
                            batch_id=batch_id,
                            code_prefix=prefix,
                            code_sha256=code_sha256,
                            code_last4_mask=masked,
                            campaign=clean_campaign,
                            product_tier=product_tier,
                            max_redemptions=max_redemptions,
                            redeemed_count=0,
                            expires_at=None,
                            state="active",
                            reason=clean_reason,
                            created_by=actor,
                            created_at=now,
                        )
                        if self._pg is not None:
                            self._db().execute(
                                "INSERT INTO jt_workbench.billing_promo_batches "
                                "(batch_id, code_prefix, code_sha256, code_last4_mask, campaign, product_tier, "
                                "max_redemptions, redeemed_count, expires_at, state, reason, created_by, created_at) "
                                "VALUES (%s, %s, %s, %s, %s, %s, %s, 0, NULL, 'active', %s, %s, %s)",
                                (batch.batch_id, batch.code_prefix, batch.code_sha256, batch.code_last4_mask,
                                 batch.campaign, batch.product_tier, batch.max_redemptions, batch.reason,
                                 batch.created_by, batch.created_at),
                            )
                        else:
                            self._promos[batch_id] = batch
                            self._promo_hashes.add(code_sha256)
                        safe_ref = f"promo:{batch_id[:16]}"
                        audit_note = f"prefix={prefix.lower()} tier={product_tier} max={max_redemptions}"
                        self._record_audit(now, actor, "promo_create", safe_ref, "success", audit_note)
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.BILLING_PROMO_CREATE, actor,
                            result=AuditResult.SUCCESS, billing_ref=safe_ref,
                            billing_reason=audit_note,
                        ))
                        created = batch
        if rejection is not None:
            raise rejection
        assert created is not None
        return created

    def disable_promo(self, auth: Auth, actor: str, role: Role, batch_id: str, reason: str) -> PromoBatch:
        rejection: Exception | None = None
        updated: PromoBatch | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in BILLING_WRITE_ROLES:
                self._record_audit(now, actor, "promo_disable", "promo:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.BILLING_PROMO_DISABLE, actor,
                    result=AuditResult.DENIED, billing_ref="promo:denied_role",
                    billing_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(batch_id):
                self._record_audit(now, actor, "promo_disable", "invalid_id", "invalid", "invalid_batch_id")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.BILLING_PROMO_DISABLE, actor,
                    result=AuditResult.DENIED, billing_ref="invalid_id",
                    billing_reason="invalid_batch_id",
                ))
                rejection = BillingError("invalid_batch_id")
            else:
                safe_ref = f"promo:{batch_id[:16]}"
                try:
                    clean_reason = _scrub_reason(reason, required=True)
                    assert clean_reason is not None
                except BillingError:
                    self._record_audit(now, actor, "promo_disable", safe_ref, "invalid", "reason_required")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_PROMO_DISABLE, actor,
                        result=AuditResult.DENIED, billing_ref=safe_ref,
                        billing_reason="reason_required",
                    ))
                    rejection = BillingError("reason_required")
                else:
                    if self._pg is not None:
                        row = self._db().execute(
                            "SELECT batch_id, code_prefix, code_sha256, code_last4_mask, campaign, product_tier, "
                            "max_redemptions, redeemed_count, expires_at, state, reason, created_by, created_at, "
                            "disabled_by, disabled_at, disable_reason "
                            "FROM jt_workbench.billing_promo_batches WHERE batch_id = %s FOR UPDATE",
                            (batch_id,),
                        ).fetchone()
                        batch = PromoBatch(*row) if row else None
                    else:
                        batch = self._promos.get(batch_id)
                    if batch is None:
                        self._record_audit(now, actor, "promo_disable", safe_ref, "not_found", "batch_not_found")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.BILLING_PROMO_DISABLE, actor,
                            result=AuditResult.DENIED, billing_ref=safe_ref,
                            billing_reason="batch_not_found",
                        ))
                        rejection = BillingError("batch_not_found")
                    elif batch.state == "disabled":
                        self._record_audit(now, actor, "promo_disable", safe_ref, "conflict", "already_disabled")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.BILLING_PROMO_DISABLE, actor,
                            result=AuditResult.DENIED, billing_ref=safe_ref,
                            billing_reason="already_disabled",
                        ))
                        rejection = BillingConflict("already_disabled")
                    else:
                        if self._pg is not None:
                            self._db().execute(
                                "UPDATE jt_workbench.billing_promo_batches "
                                "SET state = 'disabled', disabled_by = %s, disabled_at = %s, disable_reason = %s "
                                "WHERE batch_id = %s",
                                (actor, now, clean_reason, batch_id),
                            )
                        updated = replace(batch, state="disabled", disabled_by=actor, disabled_at=now, disable_reason=clean_reason)
                        if self._pg is None:
                            self._promos[batch_id] = updated
                        self._record_audit(now, actor, "promo_disable", safe_ref, "success", clean_reason)
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.BILLING_PROMO_DISABLE, actor,
                            result=AuditResult.SUCCESS, billing_ref=safe_ref,
                            billing_reason=clean_reason,
                        ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated

    def create_refund_ticket(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        account_id: str,
        order_ref_raw: str,
        product_tier: str,
        reason: str,
    ) -> RefundTicket:
        rejection: Exception | None = None
        created: RefundTicket | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in BILLING_TICKET_CREATE_ROLES:
                self._record_audit(now, actor, "refund_create", "refund:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.BILLING_REFUND_CREATE, actor,
                    result=AuditResult.DENIED, billing_ref="refund:denied_role",
                    billing_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            else:
                try:
                    acc = account_id.strip()
                    if not ACCOUNT_ID_RE.fullmatch(acc):
                        raise BillingError("invalid_account_id")
                    masked_ref = mask_order_ref(order_ref_raw)
                    if product_tier not in REFUND_PRODUCT_TIERS:
                        raise BillingError("invalid_product_tier")
                    clean_reason = _scrub_reason(reason, required=True)
                    assert clean_reason is not None
                except BillingError as exc:
                    code = str(exc)
                    self._record_audit(now, actor, "refund_create", "refund:invalid", "invalid", code)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_REFUND_CREATE, actor,
                        result=AuditResult.DENIED, billing_ref="refund:invalid",
                        billing_reason=code,
                    ))
                    rejection = exc
                else:
                    ticket_id = secrets.token_hex(16)
                    ticket = RefundTicket(
                        ticket_id=ticket_id,
                        account_id=acc,
                        order_ref_mask=masked_ref,
                        product_tier=product_tier,
                        reason=clean_reason,
                        author=actor,
                        created_at=now,
                    )
                    if self._pg is not None:
                        self._db().execute(
                            "INSERT INTO jt_workbench.billing_refund_tickets "
                            "(ticket_id, account_id, order_ref_mask, product_tier, reason, author, created_at, state) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')",
                            (ticket.ticket_id, ticket.account_id, ticket.order_ref_mask,
                             ticket.product_tier, ticket.reason, ticket.author, ticket.created_at),
                        )
                    else:
                        self._tickets[ticket_id] = ticket
                    safe_ref = f"refund:{ticket_id[:16]}"
                    self._record_audit(now, actor, "refund_create", safe_ref, "success", clean_reason)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_REFUND_CREATE, actor,
                        result=AuditResult.SUCCESS, billing_ref=safe_ref,
                        billing_reason=clean_reason,
                    ))
                    created = ticket
        if rejection is not None:
            raise rejection
        assert created is not None
        return created

    def decide_refund_ticket(
        self,
        auth: Auth,
        reviewer: str,
        role: Role,
        ticket_id: str,
        decision: str,
        review_note: str,
    ) -> RefundTicket:
        rejection: Exception | None = None
        updated: RefundTicket | None = None
        audit_action = (
            AuditAction.BILLING_REFUND_APPROVE if decision == "approve" else AuditAction.BILLING_REFUND_REJECT
        )
        local_action = "refund_approve" if decision == "approve" else "refund_reject"
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in BILLING_APPROVE_ROLES:
                self._record_audit(now, reviewer, local_action, "refund:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, audit_action, reviewer,
                    result=AuditResult.DENIED, billing_ref="refund:denied_role",
                    billing_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(ticket_id):
                self._record_audit(now, reviewer, local_action, "invalid_id", "invalid", "invalid_ticket_id")
                auth.store.append_audit(AuditEvent(
                    now, audit_action, reviewer,
                    result=AuditResult.DENIED, billing_ref="invalid_id",
                    billing_reason="invalid_ticket_id",
                ))
                rejection = BillingError("invalid_ticket_id")
            elif decision not in ("approve", "reject"):
                safe_ref = f"refund:{ticket_id[:16]}"
                self._record_audit(now, reviewer, "refund_reject", safe_ref, "invalid", "invalid_decision")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.BILLING_REFUND_REJECT, reviewer,
                    result=AuditResult.DENIED, billing_ref=safe_ref,
                    billing_reason="invalid_decision",
                ))
                rejection = BillingError("invalid_decision")
            else:
                safe_ref = f"refund:{ticket_id[:16]}"
                try:
                    clean_note = _scrub_reason(review_note, required=True)
                    assert clean_note is not None
                except BillingError:
                    self._record_audit(now, reviewer, local_action, safe_ref, "invalid", "reason_required")
                    auth.store.append_audit(AuditEvent(
                        now, audit_action, reviewer,
                        result=AuditResult.DENIED, billing_ref=safe_ref,
                        billing_reason="reason_required",
                    ))
                    rejection = BillingError("reason_required")
                else:
                    if self._pg is not None:
                        row = self._db().execute(
                            "SELECT ticket_id, account_id, order_ref_mask, product_tier, reason, author, "
                            "created_at, state, reviewer, reviewed_at, review_note "
                            "FROM jt_workbench.billing_refund_tickets WHERE ticket_id = %s FOR UPDATE",
                            (ticket_id,),
                        ).fetchone()
                        ticket = RefundTicket(*row) if row else None
                    else:
                        ticket = self._tickets.get(ticket_id)
                    if ticket is None:
                        self._record_audit(now, reviewer, local_action, safe_ref, "not_found", "ticket_not_found")
                        auth.store.append_audit(AuditEvent(
                            now, audit_action, reviewer,
                            result=AuditResult.DENIED, billing_ref=safe_ref,
                            billing_reason="ticket_not_found",
                        ))
                        rejection = BillingError("ticket_not_found")
                    elif ticket.state != "pending":
                        self._record_audit(now, reviewer, local_action, safe_ref, "conflict", "already_decided")
                        auth.store.append_audit(AuditEvent(
                            now, audit_action, reviewer,
                            result=AuditResult.DENIED, billing_ref=safe_ref,
                            billing_reason="already_decided",
                        ))
                        rejection = BillingConflict("already_decided")
                    elif ticket.author == reviewer:
                        self._record_audit(now, reviewer, local_action, safe_ref, "denied", "four_eyes_self_review_denied")
                        auth.store.append_audit(AuditEvent(
                            now, audit_action, reviewer,
                            result=AuditResult.DENIED, billing_ref=safe_ref,
                            billing_reason="four_eyes_self_review_denied",
                        ))
                        rejection = AccessDenied()
                    else:
                        new_state = "approved" if decision == "approve" else "rejected"
                        if self._pg is not None:
                            self._db().execute(
                                "UPDATE jt_workbench.billing_refund_tickets "
                                "SET state = %s, reviewer = %s, reviewed_at = %s, review_note = %s "
                                "WHERE ticket_id = %s",
                                (new_state, reviewer, now, clean_note, ticket_id),
                            )
                        updated = replace(ticket, state=new_state, reviewer=reviewer, reviewed_at=now, review_note=clean_note)
                        if self._pg is None:
                            self._tickets[ticket_id] = updated
                        self._record_audit(now, reviewer, local_action, safe_ref, "success", clean_note)
                        auth.store.append_audit(AuditEvent(
                            now, audit_action, reviewer,
                            result=AuditResult.SUCCESS, billing_ref=safe_ref,
                            billing_reason=clean_note,
                        ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated


def _render_billing_page(
    session: Session,
    *,
    billing_configured: bool,
    lookup_result: BillingLookupResult | None,
    lookup_error: str,
    promos: tuple[PromoBatch, ...],
    promo_filter: str,
    tickets: tuple[RefundTicket, ...],
    ticket_filter: str,
    audits: tuple[BillingAuditEntry, ...] | None,
    notice: str = "",
    error_notice: str = "",
    status: int = 200,
) -> Response:
    notice_html = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    error_html = f'<p class="error" role="alert">{escape(error_notice)}</p>' if error_notice else ""
    can_write = session.role in BILLING_WRITE_ROLES
    can_ticket = session.role in BILLING_TICKET_CREATE_ROLES
    can_approve = session.role in BILLING_APPROVE_ROLES

    if not billing_configured:
        lookup_section = '''
          <section class="panel dash-unavailable" role="status">
            <strong>Apple IAP 账单通道未接入</strong>
            <p class="muted">当前未配置 <code>JT_WORKBENCH_BILLING_SOCKET</code>（默认关闭）。接入 <code>OPS-BILLING.1</code> 只读通道后可按脱敏 <code>account_id</code> 或 <code>original_transaction_id</code> 查询权益态、到期日与产品档位。本页绝不展示假订单。</p>
          </section>'''
    else:
        res_html = ""
        if lookup_error:
            res_html = f'<p class="error" role="alert">{escape(lookup_error)}</p>'
        elif lookup_result is not None:
            if not lookup_result.source_ready:
                res_html = '<p class="notice" role="status">上游 Apple IAP 权益表（<code>cj_iap_entitlement</code>）尚未部署，未返回任何模拟数据。</p>'
            elif lookup_result.entitlement is None:
                res_html = '<p class="muted">未查询到匹配的订阅或订单记录。</p>'
            else:
                ent = lookup_result.entitlement
                res_html = f'''
                  <dl class="u360-dl">
                    <dt>账号 ID</dt><dd><code>{escape(ent.account_id)}</code></dd>
                    <dt>订单参考（脱敏）</dt><dd><code>{escape(ent.order_ref_mask or "—")}</code></dd>
                    <dt>产品档位</dt><dd><code>{escape(ent.product_tier)}</code></dd>
                    <dt>权益态</dt><dd><code>{escape(ent.state)}</code></dd>
                    <dt>到期日（UTC）</dt><dd><code>{escape(ent.expires_at or "—")}</code></dd>
                    <dt>环境 / 自动续订</dt><dd><code>{escape(ent.environment)}</code> · {"是" if ent.auto_renew else "否"}</dd>
                  </dl>'''
        lookup_section = f'''
          <section class="panel bl-section">
            <h2>订阅与订单只读查询（OPS-BILLING.1）</h2>
            <form class="fb-filters" method="post" action="{PATH}/lookup">
              {pages.csrf_field(session.csrf)}
              <label>账号 ID（12 位小写字母数字）<input name="account_id" maxlength="12" placeholder="可选"></label>
              <label>original_transaction_id<input name="original_transaction_id" maxlength="32" placeholder="可选，仅审计脱敏后四位"></label>
              <button type="submit">只读查询</button>
            </form>
            {res_html}
          </section>'''

    promo_opts = {"all": "全部状态", **PROMO_STATE_LABELS}
    promo_rows = []
    for p in promos:
        disable_form = (
            f'<form class="sw-inline-form" method="post" action="{PATH}/promos/{escape(p.batch_id, quote=True)}/disable">'
            f'{pages.csrf_field(session.csrf)}'
            '<input name="reason" maxlength="200" placeholder="停用理由（必填）" required>'
            '<button type="submit" class="danger">停用</button></form>'
            if (can_write and p.state != "disabled") else "—"
        )
        promo_rows.append(
            f'<tr><td><code>{escape(p.code_last4_mask)}</code><br><span class="fc-sub"><code>{escape(p.code_sha256[:12])}…</code></span></td>'
            f'<td>{escape(p.campaign)}</td><td><code>{escape(p.product_tier)}</code></td>'
            f'<td>{p.redeemed_count} / {p.max_redemptions}</td>'
            f'<td><code>{escape(PROMO_STATE_LABELS.get(p.state, p.state))}</code></td>'
            f'<td><code>{escape(p.created_by)}</code></td><td>{disable_form}</td></tr>'
        )
    promo_tbody = "".join(promo_rows) or '<tr><td colspan="7">暂无兑换码批次登记。</td></tr>'

    promo_create_html = (
        f'''
          <section class="panel ea-tool">
            <h2>登记兑换码批次（仅存掩码与 SHA-256）</h2>
            <p class="muted">明文兑换码仅在内存完成哈希后立即丢弃，绝不落库、绝不写审计日志。</p>
            <form method="post" action="{PATH}/promos" autocomplete="off">
              {pages.csrf_field(session.csrf)}
              <label>兑换码（10–36 位字母/数字/连字符，提交后不回显）<input type="password" name="promo_code" maxlength="36" required></label>
              <label>活动名<input name="campaign" maxlength="80" required></label>
              <label>产品档位<select name="product_tier">{pages.select_options({k: PRODUCT_TIER_LABELS[k] for k in PRODUCT_TIERS})}</select></label>
              <label>最大核销次数<input name="max_redemptions" inputmode="numeric" maxlength="6" value="1" required></label>
              <label>申请理由（必填）<input name="reason" maxlength="200" required></label>
              <button type="submit">登记兑换码批次</button>
            </form>
          </section>'''
        if can_write else ""
    )

    ticket_rows = []
    for t in tickets:
        decide_html = (
            f'<div class="ea-actions">'
            f'<form class="sw-inline-form" method="post" action="{PATH}/refunds/{escape(t.ticket_id, quote=True)}/decide">'
            f'{pages.csrf_field(session.csrf)}'
            '<input type="hidden" name="decision" value="approve">'
            '<input name="review_note" maxlength="200" placeholder="核准理由" required>'
            '<button type="submit">核准</button></form>'
            f'<form class="sw-inline-form" method="post" action="{PATH}/refunds/{escape(t.ticket_id, quote=True)}/decide">'
            f'{pages.csrf_field(session.csrf)}'
            '<input type="hidden" name="decision" value="reject">'
            '<input name="review_note" maxlength="200" placeholder="驳回理由" required>'
            '<button type="submit" class="danger">驳回</button></form></div>'
            if (can_approve and t.state == "pending" and t.author != session.username)
            else ('<span class="muted">等待另一名复核人（四眼原则）</span>' if t.state == "pending" else escape(t.review_note or "—"))
        )
        ticket_rows.append(
            f'<tr><td><code>{escape(t.ticket_id[:12])}</code></td>'
            f'<td><code>{escape(t.account_id)}</code></td>'
            f'<td><code>{escape(t.order_ref_mask)}</code></td>'
            f'<td><code>{escape(t.product_tier)}</code></td>'
            f'<td>{escape(t.reason)}</td>'
            f'<td><code>{escape(t.author)}</code></td>'
            f'<td><code>{escape(REFUND_STATE_LABELS.get(t.state, t.state))}</code></td>'
            f'<td>{decide_html}</td></tr>'
        )
    ticket_tbody = "".join(ticket_rows) or '<tr><td colspan="8">暂无客诉退款核验工单。</td></tr>'

    ticket_create_html = (
        f'''
          <section class="panel ea-tool">
            <h2>新建 Apple IAP 客诉与退款核验工单</h2>
            <p class="muted">提交后必须由另一名 <code>admin</code> / <code>ops</code> 复核确认或驳回（四眼原则：<code>author != reviewer</code>）。</p>
            <form method="post" action="{PATH}/refunds">
              {pages.csrf_field(session.csrf)}
              <label>账号 ID（12 位小写字母数字）<input name="account_id" maxlength="12" required></label>
              <label>脱敏订单参考（保存为 ****后四位）<input name="order_ref" maxlength="32" required></label>
              <label>产品档位<select name="product_tier">{pages.select_options(PRODUCT_TIER_LABELS)}</select></label>
              <label>客诉与核验理由（必填，禁填邮箱）<input name="reason" maxlength="200" required></label>
              <button type="submit">创建退款核验单</button>
            </form>
          </section>'''
        if can_ticket else ""
    )

    audit_html = ""
    if audits is not None:
        a_rows = "".join(
            f'<tr><td>{a.timestamp}</td><td><code>{escape(a.actor)}</code></td>'
            f'<td><code>{escape(a.action)}</code></td><td><code>{escape(a.target_ref)}</code></td>'
            f'<td><code>{escape(a.outcome)}</code></td><td>{escape(a.reason or "—")}</td></tr>'
            for a in audits
        ) or '<tr><td colspan="6">暂无商业化审计记录。</td></tr>'
        audit_html = f'''
          <section class="panel table-panel bl-audit">
            <div class="fc-count"><strong>商业化与售后审计日志</strong>（只追加不可篡改，零明文兑换码与邮箱）</div>
            <div class="wb-table-scroll"><table><thead><tr>
              <th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>
              <th scope="col">目标引用</th><th scope="col">结果</th><th scope="col">理由 / 备注</th>
            </tr></thead><tbody>{a_rows}</tbody></table></div>
          </section>'''

    return pages.page(
        "商业化与售后",
        f'''
        <div class="page-heading">
          <div>
            <div class="pk-kicker">OW4 · OPS-BILLING.1 · Apple IAP</div>
            <h1>商业化与订阅售后台</h1>
          </div>
        </div>
        <p class="notice"><strong>安全边界：</strong>兑换码仅保存脱敏掩码与 SHA-256 哈希；客诉退款核验强制四眼复核（<code>author != reviewer</code>）与双边不可篡改审计。</p>
        {notice_html}
        {error_html}
        {lookup_section}
        <section class="panel table-panel bl-section">
          <div class="fc-count"><strong>受控兑换码批次</strong></div>
          <form class="fb-filters" method="get" action="{PATH}" aria-label="筛选兑换码与工单">
            <label>兑换码状态<select name="promo_state">{pages.select_options(promo_opts, promo_filter)}</select></label>
            <label>退款工单状态<select name="ticket_state">{pages.select_options({"all": "全部状态", **REFUND_STATE_LABELS}, ticket_filter)}</select></label>
            <button type="submit">筛选</button>
          </form>
          <div class="wb-table-scroll"><table><thead><tr>
            <th scope="col">掩码 / 哈希摘要</th><th scope="col">活动</th><th scope="col">档位</th>
            <th scope="col">核销进度</th><th scope="col">状态</th><th scope="col">创建人</th><th scope="col">操作</th>
          </tr></thead><tbody>{promo_tbody}</tbody></table></div>
        </section>
        <section class="panel table-panel bl-section">
          <div class="fc-count"><strong>Apple IAP 客诉与退款核验工单</strong>（四眼原则）</div>
          <div class="wb-table-scroll"><table><thead><tr>
            <th scope="col">工单 ID</th><th scope="col">账号 ID</th><th scope="col">订单参考</th>
            <th scope="col">档位</th><th scope="col">理由</th><th scope="col">创建人</th>
            <th scope="col">状态</th><th scope="col">复核操作 / 备注</th>
          </tr></thead><tbody>{ticket_tbody}</tbody></table></div>
        </section>
        <div class="ea-tools-grid">{promo_create_html}{ticket_create_html}</div>
        {audit_html}
        ''',
        session=session,
        status=status,
    )


def register_billing_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    client: BillingClient | None,
    store: BillingStore,
) -> None:
    from .app import read_form, session_token

    @app.get(PATH)
    def billing_page(request: Request) -> Response:
        rejection: Exception | None = None
        promo_filter = request.query_params.get("promo_state", "all")
        ticket_filter = request.query_params.get("ticket_state", "all")
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            if session.role not in BILLING_READ_ROLES:
                auth.store.append_audit(AuditEvent(int(auth.clock()), AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
            elif (promo_filter != "all" and promo_filter not in PROMO_STATES) or (
                ticket_filter != "all" and ticket_filter not in REFUND_STATES
            ):
                rejection = HTTPException(400, "筛选参数无效。")
            else:
                auth.store.append_audit(AuditEvent(int(auth.clock()), AuditAction.VIEW, session.username))
                promos = store.list_promos(state=promo_filter)
                tickets = store.list_refund_tickets(state=ticket_filter)
                audits = store.recent_audit(limit=30) if session.role in AUDIT_READ_ROLES else None
        if rejection is not None:
            raise rejection
        return _render_billing_page(
            session,
            billing_configured=client is not None,
            lookup_result=None,
            lookup_error="",
            promos=promos,
            promo_filter=promo_filter,
            tickets=tickets,
            ticket_filter=ticket_filter,
            audits=audits,
        )

    @app.post(PATH + "/lookup")
    async def billing_lookup(request: Request) -> Response:
        fields = await read_form(request, origin, ("account_id", "original_transaction_id", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                if session.role not in BILLING_READ_ROLES:
                    now = int(auth.clock())
                    store._record_audit(now, session.username, "query_subscription", "query:denied_role", "denied", "role_not_allowed")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_QUERY, session.username,
                        result=AuditResult.DENIED, billing_ref="query:denied_role",
                        billing_reason="role_not_allowed",
                    ))
                    rejection = AccessDenied()
            if rejection is not None:
                raise rejection

            acc = fields["account_id"].strip() or None
            tx = fields["original_transaction_id"].strip() or None
            if (acc is None) == (tx is None):
                with auth.store.locked(), store._lock:
                    now = int(auth.clock())
                    store._record_audit(now, session.username, "query_subscription", "query:invalid", "invalid", "key_count_invalid")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_QUERY, session.username,
                        result=AuditResult.DENIED, billing_ref="query:invalid",
                        billing_reason="key_count_invalid",
                    ))
                raise HTTPException(400, "请且仅填写账号 ID 或 original_transaction_id 中的一项。")

            if (acc is not None and not ACCOUNT_ID_RE.fullmatch(acc)) or (
                tx is not None and ("@" in tx or not TX_ID_RE.fullmatch(tx))
            ):
                with auth.store.locked(), store._lock:
                    now = int(auth.clock())
                    store._record_audit(now, session.username, "query_subscription", "query:invalid", "invalid", "invalid_lookup_key")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BILLING_QUERY, session.username,
                        result=AuditResult.DENIED, billing_ref="query:invalid",
                        billing_reason="invalid_lookup_key",
                    ))
                raise HTTPException(400, "账号 ID 或订单交易号格式无效。")
            safe_ref = f"acct:{acc}" if acc else f"tx:{(tx or '')[-4:].lower()}"

            lookup_result = None
            lookup_error = ""
            status_code = 200
            if client is None:
                lookup_error = "Apple IAP 账单通道未接入。"
                status_code = 503
                outcome = "unavailable"
            else:
                try:
                    lookup_result = client.lookup(session.username, account_id=acc, original_transaction_id=tx)
                    outcome = "success"
                except BillingUnavailable:
                    lookup_error = "Apple IAP 账单通道暂不可用（fail-closed）。"
                    status_code = 503
                    outcome = "unavailable"

            with auth.store.locked(), store._lock:
                now = int(auth.clock())
                store._record_audit(now, session.username, "query_subscription", safe_ref, outcome, lookup_error or None)
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.BILLING_QUERY, session.username,
                    result=AuditResult.SUCCESS if outcome == "success" else AuditResult.DENIED,
                    billing_ref=safe_ref,
                    billing_reason=None if outcome == "success" else "channel_unavailable",
                ))
                promos = store.list_promos()
                tickets = store.list_refund_tickets()
                audits = store.recent_audit(limit=30) if session.role in AUDIT_READ_ROLES else None
            return _render_billing_page(
                session,
                billing_configured=client is not None,
                lookup_result=lookup_result,
                lookup_error=lookup_error,
                promos=promos,
                promo_filter="all",
                tickets=tickets,
                ticket_filter="all",
                audits=audits,
                status=status_code,
            )

        return await to_thread(execute)

    @app.post(PATH + "/promos")
    async def billing_create_promo(request: Request) -> Response:
        fields = await read_form(
            request, origin, ("promo_code", "campaign", "product_tier", "max_redemptions", "reason", "csrf"),
        )
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                try:
                    store.create_promo(
                        auth, session.username, session.role,
                        raw_code=fields["promo_code"],
                        campaign=fields["campaign"],
                        product_tier=fields["product_tier"].strip(),
                        max_redemptions_raw=fields["max_redemptions"],
                        reason=fields["reason"],
                    )
                except AccessDenied as exc:
                    rejection = exc
                except BillingConflict:
                    rejection = HTTPException(409, "该兑换码哈希已存在，拒绝重复登记。")
                except BillingError as exc:
                    rejection = HTTPException(400, f"兑换码登记参数无效：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/promos/{batch_id}/disable")
    async def billing_disable_promo(batch_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("reason", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            # Auth ALWAYS runs before validating path batch_id format.
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                try:
                    store.disable_promo(auth, session.username, session.role, batch_id, fields["reason"])
                except AccessDenied as exc:
                    rejection = exc
                except BillingConflict:
                    rejection = HTTPException(409, "该批次已停用。")
                except BillingError as exc:
                    status_code = 404 if str(exc) == "batch_not_found" else 400
                    rejection = HTTPException(status_code, f"停用失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/refunds")
    async def billing_create_refund(request: Request) -> Response:
        fields = await read_form(
            request, origin, ("account_id", "order_ref", "product_tier", "reason", "csrf"),
        )
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                try:
                    store.create_refund_ticket(
                        auth, session.username, session.role,
                        account_id=fields["account_id"],
                        order_ref_raw=fields["order_ref"],
                        product_tier=fields["product_tier"].strip(),
                        reason=fields["reason"],
                    )
                except AccessDenied as exc:
                    rejection = exc
                except BillingError as exc:
                    rejection = HTTPException(400, f"创建退款核验单失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/refunds/{ticket_id}/decide")
    async def billing_decide_refund(ticket_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("decision", "review_note", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            # Auth ALWAYS runs before validating path ticket_id format.
            rejection: Exception | None = None
            with auth.store.locked(), store._lock:
                session = auth.require_session(token, csrf=fields["csrf"])
                try:
                    store.decide_refund_ticket(
                        auth, session.username, session.role,
                        ticket_id, fields["decision"].strip(), fields["review_note"],
                    )
                except AccessDenied as exc:
                    rejection = exc
                except BillingConflict:
                    rejection = HTTPException(409, "工单已复核完成，请刷新列表。")
                except BillingError as exc:
                    status_code = 404 if str(exc) == "ticket_not_found" else 400
                    rejection = HTTPException(status_code, f"复核失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(PATH, status_code=303)

        return await to_thread(execute)
