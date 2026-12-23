"""Early Access approval queue (`/admin/early-access`) and HMAC intake webhook (`/webhooks/early-access`).

Aligns with `web/api/early-access.js` field schema and exact 9-value `refChannel` enum.

Privacy & security boundaries:
- Zero plaintext email is stored in `jt_workbench.early_access_requests`, `jt_workbench.early_access_audit`,
  or `jt_workbench.audit`. Emails are immediately masked (`a***@example.com`) and hashed with keyed
  HMAC-SHA256 (`JT_WORKBENCH_EARLY_ACCESS_HMAC_KEY`) for deduplication and lookup.
- Any email-shaped substring accidentally entered in a review reason or note is redacted before storage.
- Intake webhook (`POST /webhooks/early-access`) is off (503) unless `JT_WORKBENCH_EARLY_ACCESS_WEBHOOK_SECRET`
  and `JT_WORKBENCH_EARLY_ACCESS_HMAC_KEY` are explicitly configured; verifies `X-G2C-Timestamp` (±300s) and
  constant-time `X-G2C-Signature: sha256=<hex>` over `<timestamp>.<raw_body>`.
- Approval dispatches to an external controlled Unix socket (`EARLY-ACCESS-DISPATCH.1`, opt-in via
  `JT_WORKBENCH_EARLY_ACCESS_DISPATCH_SOCKET`). That external handler MUST be strictly idempotent by
  `request_id` (concurrent or retried approvals for the same `request_id` must not duplicate allowlist
  writes or invite emails). If unconfigured or unavailable, approval fails closed (503), leaves the
  application `pending`, records a DENIED audit row, and never fabricates `allowlist_ref` or
  `invite_status = 'sent'`.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime
import hashlib
import hmac
from html import escape
import json
import os
from pathlib import Path
import re
import secrets
import socket
from threading import RLock
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from cj_strict_json import reject_duplicates
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from psycopg.types.json import Jsonb

from . import pages
from .auth import Auth
from .rbac import EARLY_ACCESS_IMPORT_ROLES, EARLY_ACCESS_LOOKUP_ROLES, EARLY_ACCESS_MANAGE_ROLES, EARLY_ACCESS_READ_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Session

if TYPE_CHECKING:
    from .postgres import PostgresStore

ROOT = "/admin/early-access"
WEBHOOK_PATH = "/webhooks/early-access"

HMAC_KEY_ENV = "JT_WORKBENCH_EARLY_ACCESS_HMAC_KEY"
WEBHOOK_SECRET_ENV = "JT_WORKBENCH_EARLY_ACCESS_WEBHOOK_SECRET"
DISPATCH_SOCKET_ENV = "JT_WORKBENCH_EARLY_ACCESS_DISPATCH_SOCKET"
DISPATCH_VERSION = "EARLY-ACCESS-DISPATCH.1"

REF_CHANNELS = ("google", "bing", "chatgpt", "perplexity", "claude", "reddit", "social", "postcard", "direct")
REF_CHANNEL_LABELS = {
    "google": "Google 搜索",
    "bing": "Bing 搜索",
    "chatgpt": "ChatGPT",
    "perplexity": "Perplexity",
    "claude": "Claude",
    "reddit": "Reddit",
    "social": "社交媒体",
    "postcard": "明信片二维码",
    "direct": "直接访问",
}
SOURCES = (
    "Friend or family", "Search", "Instagram", "TikTok", "YouTube",
    "Xiaohongshu (RED)", "Reddit", "Event", "Other",
)
WINDOWS = ("Within 3 months", "3–6 months", "6–12 months", "Not sure", "Already in China")
DESTINATIONS = ("Beijing", "Shanghai", "Xi’an", "Chengdu", "Guangzhou & Shenzhen", "Not sure")
NEEDS = ("Payments", "Transport", "Trip planning", "Booking", "Food", "Language", "Visa & entry")

STATUSES = ("pending", "approved", "rejected")
STATUS_LABELS = {"pending": "待审批", "approved": "已批准", "rejected": "已驳回"}
INVITE_LABELS = {
    "not_sent": "未发送",
    "queued": "排队中",
    "sent": "已投递",
    "failed": "投递失败",
}

MAX_WEBHOOK_BYTES = 16 * 1024
MAX_IMPORT_BYTES = 32 * 1024
# URL-encoded 32 KB UTF-8 JSON can expand up to ~3x plus CSRF/field overhead.
MAX_IMPORT_FORM_BYTES = 128 * 1024
MAX_IMPORT_BATCH = 50
WEBHOOK_MAX_SKEW_SECONDS = 300
DISPATCH_TIMEOUT = 10.0
MAX_DISPATCH_ANSWER = 8 * 1024

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
_EMAIL_IN_TEXT_RE = re.compile(r"[^\s@<>\"'(),;:]+@[^\s@<>\"'(),;:]+\.[A-Za-z]{2,}")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_ALLOWLIST_REF_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_SIG_RE = re.compile(r"^sha256=([0-9a-f]{64})$")
_TIMEZONE = ZoneInfo("Asia/Shanghai")
_REJECT_DUPLICATE_KEYS = reject_duplicates(ValueError, "duplicate field")


class EarlyAccessError(ValueError):
    """Invalid input or state transition."""


class EarlyAccessConflict(EarlyAccessError):
    """Already decided or duplicate transition."""


class EarlyAccessUnavailable(RuntimeError):
    """External dispatch channel or HMAC key is not configured or failed."""


@dataclass(frozen=True)
class ValidatedLead:
    applicant_name: str
    email_mask: str
    email_hmac: str
    source_label: str
    ref_channel: str
    country: str
    travel_window: str
    destinations: tuple[str, ...]
    needs: tuple[str, ...]
    consent_abroad: bool


@dataclass(frozen=True)
class EarlyAccessRecord:
    request_id: str
    email_mask: str
    email_hmac: str
    applicant_name: str
    source_label: str
    ref_channel: str
    country: str
    travel_window: str
    destinations: tuple[str, ...]
    needs: tuple[str, ...]
    consent_abroad: bool
    status: str
    created_at: int
    reviewed_by: str | None = None
    reviewed_at: int | None = None
    review_note: str | None = None
    allowlist_ref: str | None = None
    invite_status: str = "not_sent"


@dataclass(frozen=True)
class EarlyAccessAuditEntry:
    timestamp: int
    actor: str | None
    action: str
    request_id: str | None
    ref_channel: str | None
    outcome: str
    note: str | None


@dataclass(frozen=True)
class DispatchResult:
    allowlist_ref: str
    invite_status: str  # "queued" | "sent"


def _scrub_emails(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(text.split())
    if not cleaned:
        return None
    return _EMAIL_IN_TEXT_RE.sub("[已脱敏邮箱]", cleaned)[:280]


def normalize_email(raw: object) -> str:
    if type(raw) is not str:
        raise EarlyAccessError("invalid_email")
    email = raw.strip().lower()
    if not email or len(email) > 254 or any(ord(ch) < 33 or ord(ch) > 126 for ch in email):
        raise EarlyAccessError("invalid_email")
    if not _EMAIL_RE.fullmatch(email):
        raise EarlyAccessError("invalid_email")
    return email


def mask_email(email: str) -> str:
    norm = normalize_email(email)
    local, domain = norm.split("@", 1)
    masked = f"{local[0]}***@{domain}"
    if len(masked) > 128:
        raise EarlyAccessError("invalid_email")
    return masked


def compute_email_hmac(key: bytes, email: str) -> str:
    if len(key) < 32:
        raise EarlyAccessUnavailable("hmac_key_required")
    norm = normalize_email(email)
    return hmac.new(key, b"g2c-early-access-email-v1:" + norm.encode("ascii"), hashlib.sha256).hexdigest()


def _clean_text(raw: object, limit: int) -> str:
    if raw is None:
        return ""
    if type(raw) is not str:
        raise EarlyAccessError("invalid_text")
    cleaned = " ".join(raw.replace("\0", "").split())
    if len(cleaned) > limit:
        raise EarlyAccessError("invalid_text")
    return _EMAIL_IN_TEXT_RE.sub("[已脱敏邮箱]", cleaned)[:limit]


def _clean_list(raw: object, allowed: tuple[str, ...]) -> tuple[str, ...]:
    if raw is None:
        return ()
    if type(raw) is not list:
        raise EarlyAccessError("invalid_list")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if type(item) is str and item in allowed and item not in seen:
            seen.add(item)
            out.append(item)
    return tuple(out)


def validate_lead(payload: object, hmac_key: bytes) -> ValidatedLead:
    if len(hmac_key) < 32:
        raise EarlyAccessUnavailable("hmac_key_required")
    if type(payload) is not dict:
        raise EarlyAccessError("invalid_body")
    if payload.get("consentAbroad") is not True:
        raise EarlyAccessError("consent_required")
    name = _clean_text(payload.get("name"), 100)
    if not name:
        raise EarlyAccessError("invalid_name")
    email = normalize_email(payload.get("email"))
    source = payload.get("source")
    if type(source) is not str or source not in SOURCES:
        raise EarlyAccessError("invalid_source")
    raw_channel = payload.get("refChannel", "direct")
    if raw_channel is None or raw_channel == "":
        ref_channel = "direct"
    elif type(raw_channel) is str and raw_channel in REF_CHANNELS:
        ref_channel = raw_channel
    else:
        raise EarlyAccessError("invalid_ref_channel")
    country = _clean_text(payload.get("country", ""), 80)
    raw_when = payload.get("when", "")
    if raw_when is None or raw_when == "":
        travel_window = ""
    elif type(raw_when) is str and raw_when in WINDOWS:
        travel_window = raw_when
    else:
        raise EarlyAccessError("invalid_when")
    destinations = _clean_list(payload.get("dest", []), DESTINATIONS)
    needs = _clean_list(payload.get("needs", []), NEEDS)
    return ValidatedLead(
        applicant_name=name,
        email_mask=mask_email(email),
        email_hmac=compute_email_hmac(hmac_key, email),
        source_label=source,
        ref_channel=ref_channel,
        country=country,
        travel_window=travel_window,
        destinations=destinations,
        needs=needs,
        consent_abroad=True,
    )


def verify_webhook_signature(
    secret: bytes, timestamp_header: str, signature_header: str, raw_body: bytes, now: float,
) -> bool:
    if len(secret) < 32:
        return False
    if not timestamp_header or not timestamp_header.isascii() or not timestamp_header.isdigit():
        return False
    ts = int(timestamp_header)
    if abs(now - ts) > WEBHOOK_MAX_SKEW_SECONDS:
        return False
    match = _SIG_RE.fullmatch(signature_header.strip())
    if match is None:
        return False
    expected = hmac.new(secret, timestamp_header.encode("ascii") + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, match.group(1))


def dispatch_socket_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or path.name != "early-access.sock":
        raise RuntimeError("invalid early access dispatch socket path")
    return path


class EarlyAccessDispatcher:
    """Controlled Unix socket client triggering allowlist write + welcome invite email outside workbench.

    Contract (`EARLY-ACCESS-DISPATCH.1`): the server MUST be strictly idempotent keyed on `request_id`,
    so concurrent or retried calls with the same `request_id` never duplicate allowlist entries or emails.
    """

    def __init__(self, path: Path, *, timeout: float = DISPATCH_TIMEOUT) -> None:
        self._path, self._timeout = dispatch_socket_path(str(path)), timeout

    def approve(self, record: EarlyAccessRecord, staff: str) -> DispatchResult:
        payload = {
            "version": DISPATCH_VERSION,
            "op": "approve",
            "request_id": record.request_id,
            "email_hmac": record.email_hmac,
            "applicant_name": record.applicant_name,
            "ref_channel": record.ref_channel,
            "staff": staff,
        }
        line = json.dumps(payload, separators=(",", ":")).encode("utf-8") + b"\n"
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self._timeout)
                client.connect(str(self._path))
                client.sendall(line)
                with client.makefile("rb") as stream:
                    raw = stream.readline(MAX_DISPATCH_ANSWER + 1)
        except OSError:
            raise EarlyAccessUnavailable("dispatch_socket_error") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_DISPATCH_ANSWER:
            raise EarlyAccessUnavailable("dispatch_answer_invalid")
        try:
            answer = json.loads(raw, object_pairs_hook=_REJECT_DUPLICATE_KEYS)
        except (ValueError, RecursionError):
            raise EarlyAccessUnavailable("dispatch_answer_invalid") from None
        if type(answer) is not dict:
            raise EarlyAccessUnavailable("dispatch_answer_invalid")
        outcome = answer.get("outcome")
        if outcome == "conflict":
            raise EarlyAccessConflict("dispatch_conflict")
        if outcome != "ok" or set(answer) != {"outcome", "allowlist_ref", "invite_status"}:
            raise EarlyAccessUnavailable("dispatch_refused")
        ref = answer["allowlist_ref"]
        invite = answer["invite_status"]
        if type(ref) is not str or not _ALLOWLIST_REF_RE.fullmatch(ref) or invite not in ("queued", "sent"):
            raise EarlyAccessUnavailable("dispatch_answer_invalid")
        return DispatchResult(allowlist_ref=ref, invite_status=invite)


def _row_to_record(row) -> EarlyAccessRecord:
    return EarlyAccessRecord(
        request_id=row[0],
        email_mask=row[1],
        email_hmac=row[2],
        applicant_name=row[3],
        source_label=row[4],
        ref_channel=row[5],
        country=row[6],
        travel_window=row[7],
        destinations=tuple(row[8] or ()),
        needs=tuple(row[9] or ()),
        consent_abroad=bool(row[10]),
        status=row[11],
        created_at=int(row[12]),
        reviewed_by=row[13],
        reviewed_at=int(row[14]) if row[14] is not None else None,
        review_note=row[15],
        allowlist_ref=row[16],
        invite_status=row[17],
    )


class EarlyAccessStore:
    """Repository backed by `jt_workbench.early_access_*` (PostgreSQL) or in-memory dicts (tests)."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._records: dict[str, EarlyAccessRecord] = {}
        self._by_hmac: dict[str, str] = {}
        self._audit_log: list[EarlyAccessAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.early_access_connection()

    def _record_local_audit(
        self,
        now: int,
        actor: str | None,
        action: str,
        request_id: str | None,
        ref_channel: str | None,
        outcome: str,
        note: str | None = None,
    ) -> None:
        clean_note = _scrub_emails(note)
        if self._pg is None:
            self._audit_log.append(
                EarlyAccessAuditEntry(now, actor, action, request_id, ref_channel, outcome, clean_note)
            )
            return
        self._db().execute("""
            INSERT INTO jt_workbench.early_access_audit (
                timestamp, actor, action, request_id, ref_channel, outcome, note
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (now, actor, action, request_id, ref_channel, outcome, clean_note))

    def enqueue(
        self,
        auth: Auth,
        lead: ValidatedLead,
        *,
        actor: str | None,
        audit_action: AuditAction = AuditAction.EARLY_ACCESS_ENQUEUE,
        local_action: str = "enqueue",
    ) -> tuple[EarlyAccessRecord, bool]:
        """Insert a validated lead if its HMAC is new. Returns `(record, created)`."""
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            existing = self._get_by_hmac(lead.email_hmac)
            if existing is not None:
                self._record_local_audit(now, actor, local_action, existing.request_id, existing.ref_channel, "duplicate")
                if audit_action is AuditAction.EARLY_ACCESS_ENQUEUE:
                    auth.store.append_audit(AuditEvent(
                        now, audit_action, actor, result=AuditResult.SUCCESS,
                        early_access_ref=existing.request_id,
                    ))
                return existing, False
            request_id = secrets.token_hex(16)
            record = EarlyAccessRecord(
                request_id=request_id,
                email_mask=lead.email_mask,
                email_hmac=lead.email_hmac,
                applicant_name=lead.applicant_name,
                source_label=lead.source_label,
                ref_channel=lead.ref_channel,
                country=lead.country,
                travel_window=lead.travel_window,
                destinations=lead.destinations,
                needs=lead.needs,
                consent_abroad=True,
                status="pending",
                created_at=now,
            )
            if self._pg is None:
                self._records[request_id] = record
                self._by_hmac[lead.email_hmac] = request_id
            else:
                self._db().execute("""
                    INSERT INTO jt_workbench.early_access_requests (
                        request_id, email_mask, email_hmac, applicant_name, source_label, ref_channel,
                        country, travel_window, destinations, needs, consent_abroad, status, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, true, 'pending', %s)
                """, (
                    record.request_id, record.email_mask, record.email_hmac, record.applicant_name,
                    record.source_label, record.ref_channel, record.country, record.travel_window,
                    Jsonb(list(record.destinations)), Jsonb(list(record.needs)), record.created_at,
                ))
            self._record_local_audit(now, actor, local_action, request_id, record.ref_channel, "success")
            if audit_action is AuditAction.EARLY_ACCESS_ENQUEUE:
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor, result=AuditResult.SUCCESS,
                    early_access_ref=request_id,
                ))
            return record, True

    def _get_by_hmac(self, digest: str) -> EarlyAccessRecord | None:
        if self._pg is None:
            rid = self._by_hmac.get(digest)
            return self._records.get(rid) if rid else None
        row = self._db().execute("""
            SELECT request_id, email_mask, email_hmac, applicant_name, source_label, ref_channel,
                   country, travel_window, destinations, needs, consent_abroad, status, created_at,
                   reviewed_by, reviewed_at, review_note, allowlist_ref, invite_status
            FROM jt_workbench.early_access_requests WHERE email_hmac = %s
        """, (digest,)).fetchone()
        return _row_to_record(row) if row else None

    def get(self, request_id: str) -> EarlyAccessRecord | None:
        if not _HEX32_RE.fullmatch(request_id):
            return None
        if self._pg is None:
            return self._records.get(request_id)
        row = self._db().execute("""
            SELECT request_id, email_mask, email_hmac, applicant_name, source_label, ref_channel,
                   country, travel_window, destinations, needs, consent_abroad, status, created_at,
                   reviewed_by, reviewed_at, review_note, allowlist_ref, invite_status
            FROM jt_workbench.early_access_requests WHERE request_id = %s
        """, (request_id,)).fetchone()
        return _row_to_record(row) if row else None

    def list_records(self, *, status: str = "", channel: str = "") -> tuple[EarlyAccessRecord, ...]:
        if self._pg is None:
            rows = sorted(self._records.values(), key=lambda r: (r.created_at, r.request_id), reverse=True)
            return tuple(
                r for r in rows
                if (not status or r.status == status) and (not channel or r.ref_channel == channel)
            )
        clauses: list[str] = []
        params: list[object] = []
        if status:
            clauses.append("status = %s")
            params.append(status)
        if channel:
            clauses.append("ref_channel = %s")
            params.append(channel)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._db().execute(f"""
            SELECT request_id, email_mask, email_hmac, applicant_name, source_label, ref_channel,
                   country, travel_window, destinations, needs, consent_abroad, status, created_at,
                   reviewed_by, reviewed_at, review_note, allowlist_ref, invite_status
            FROM jt_workbench.early_access_requests {where}
            ORDER BY created_at DESC, request_id DESC
        """, params).fetchall()
        return tuple(_row_to_record(r) for r in rows)

    def counts(self) -> dict[str, int]:
        if self._pg is None:
            c = Counter(r.status for r in self._records.values())
            return {
                "total": len(self._records),
                "pending": c["pending"],
                "approved": c["approved"],
                "rejected": c["rejected"],
            }
        total, pending, approved, rejected = self._db().execute("""
            SELECT count(*),
                   count(*) FILTER (WHERE status = 'pending'),
                   count(*) FILTER (WHERE status = 'approved'),
                   count(*) FILTER (WHERE status = 'rejected')
            FROM jt_workbench.early_access_requests
        """).fetchone()
        return {"total": int(total), "pending": int(pending), "approved": int(approved), "rejected": int(rejected)}

    def recent_audit(self, limit: int = 30) -> tuple[EarlyAccessAuditEntry, ...]:
        if self._pg is None:
            return tuple(reversed(self._audit_log[-limit:]))
        rows = self._db().execute("""
            SELECT timestamp, actor, action, request_id, ref_channel, outcome, note
            FROM jt_workbench.early_access_audit ORDER BY id DESC LIMIT %s
        """, (limit,)).fetchall()
        return tuple(EarlyAccessAuditEntry(*r) for r in rows)

    def find_by_hmac(self, digest: str) -> EarlyAccessRecord | None:
        if not _HEX64_RE.fullmatch(digest):
            return None
        return self._get_by_hmac(digest)

    def _update_decision(self, updated: EarlyAccessRecord) -> None:
        if self._pg is None:
            self._records[updated.request_id] = updated
            return
        cur = self._db().execute("""
            UPDATE jt_workbench.early_access_requests
            SET status = %s, reviewed_by = %s, reviewed_at = %s,
                review_note = %s, allowlist_ref = %s, invite_status = %s
            WHERE request_id = %s AND status = 'pending'
        """, (
            updated.status, updated.reviewed_by, updated.reviewed_at,
            updated.review_note, updated.allowlist_ref, updated.invite_status,
            updated.request_id,
        ))
        if cur.rowcount != 1:
            raise EarlyAccessConflict("already_reviewed")

    def approve(
        self,
        auth: Auth,
        actor: str,
        request_id: str,
        raw_note: str,
        dispatcher: EarlyAccessDispatcher | None,
    ) -> EarlyAccessRecord:
        note = _scrub_emails(raw_note)
        rejection: Exception | None = None
        record: EarlyAccessRecord | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            record = self.get(request_id)
            if record is None:
                raise HTTPException(404, "找不到该申请。")
            if record.status != "pending":
                self._record_local_audit(
                    now, actor, "approve", request_id, record.ref_channel, "denied", "already_decided",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.DENIED,
                    early_access_ref=request_id, early_access_reason="already_decided",
                ))
                rejection = EarlyAccessConflict("already_reviewed")
            elif dispatcher is None:
                self._record_local_audit(
                    now, actor, "dispatch_failed", request_id, record.ref_channel,
                    "unavailable", "准入与发信通道尚未配置",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.DENIED,
                    early_access_ref=request_id, early_access_reason="dispatch_channel_not_configured",
                ))
                rejection = EarlyAccessUnavailable("dispatch_channel_not_configured")
        if rejection is not None:
            raise rejection
        assert record is not None and dispatcher is not None
        # External Unix socket call outside the DB transaction lock.
        # EARLY-ACCESS-DISPATCH.1 MUST be strictly idempotent by request_id.
        try:
            dispatch = dispatcher.approve(record, actor)
        except EarlyAccessConflict:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(now, actor, "approve", request_id, record.ref_channel, "denied", "dispatch_conflict")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.DENIED,
                    early_access_ref=request_id, early_access_reason="dispatch_conflict",
                ))
            raise
        except EarlyAccessUnavailable:
            with auth.store.locked(), self._lock:
                now = int(auth.clock())
                self._record_local_audit(now, actor, "dispatch_failed", request_id, record.ref_channel, "unavailable", "dispatch_unavailable")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.DENIED,
                    early_access_ref=request_id, early_access_reason="dispatch_unavailable",
                ))
            raise
        updated: EarlyAccessRecord | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            current = self.get(request_id)
            if current is None or current.status != "pending":
                reason = "record_missing" if current is None else "already_decided"
                self._record_local_audit(
                    now, actor, "approve",
                    request_id if current is not None else None,
                    current.ref_channel if current is not None else record.ref_channel,
                    "denied", reason,
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.DENIED,
                    early_access_ref=request_id, early_access_reason=reason,
                ))
                rejection = EarlyAccessConflict("already_reviewed")
            else:
                candidate = replace(
                    current,
                    status="approved",
                    reviewed_by=actor,
                    reviewed_at=now,
                    review_note=note,
                    allowlist_ref=dispatch.allowlist_ref,
                    invite_status=dispatch.invite_status,
                )
                try:
                    self._update_decision(candidate)
                except EarlyAccessConflict as exc:
                    self._record_local_audit(
                        now, actor, "approve", request_id, current.ref_channel, "denied", "already_decided",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.DENIED,
                        early_access_ref=request_id, early_access_reason="already_decided",
                    ))
                    rejection = exc
                else:
                    self._record_local_audit(
                        now, actor, "approve", request_id, current.ref_channel, "success",
                        f"allowlist={dispatch.allowlist_ref}; invite={dispatch.invite_status}",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EARLY_ACCESS_APPROVE, actor, result=AuditResult.SUCCESS,
                        early_access_ref=request_id,
                        early_access_reason=_scrub_emails(note or f"allowlist={dispatch.allowlist_ref}"),
                    ))
                    updated = candidate
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated

    def reject(self, auth: Auth, actor: str, request_id: str, raw_note: str) -> EarlyAccessRecord:
        note = _scrub_emails(raw_note)
        if not note:
            raise EarlyAccessError("reason_required")
        rejection: Exception | None = None
        updated: EarlyAccessRecord | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            record = self.get(request_id)
            if record is None:
                raise HTTPException(404, "找不到该申请。")
            if record.status != "pending":
                self._record_local_audit(
                    now, actor, "reject", request_id, record.ref_channel, "denied", "already_decided",
                )
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EARLY_ACCESS_REJECT, actor, result=AuditResult.DENIED,
                    early_access_ref=request_id, early_access_reason="already_decided",
                ))
                rejection = EarlyAccessConflict("already_reviewed")
            else:
                candidate = replace(
                    record,
                    status="rejected",
                    reviewed_by=actor,
                    reviewed_at=now,
                    review_note=note,
                )
                try:
                    self._update_decision(candidate)
                except EarlyAccessConflict as exc:
                    self._record_local_audit(
                        now, actor, "reject", request_id, record.ref_channel, "denied", "already_decided",
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EARLY_ACCESS_REJECT, actor, result=AuditResult.DENIED,
                        early_access_ref=request_id, early_access_reason="already_decided",
                    ))
                    rejection = exc
                else:
                    self._record_local_audit(now, actor, "reject", request_id, record.ref_channel, "success", note)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EARLY_ACCESS_REJECT, actor, result=AuditResult.SUCCESS,
                        early_access_ref=request_id, early_access_reason=note,
                    ))
                    updated = candidate
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated


def _fmt_ts(ts: int | None) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(ts, UTC).astimezone(_TIMEZONE).strftime("%Y-%m-%d %H:%M")


def _badge(status: str) -> str:
    cls = {"pending": "pk-badge-warn", "approved": "pk-badge-ok", "rejected": "pk-badge-danger"}.get(status, "")
    return f'<span class="pk-badge {cls}">{escape(STATUS_LABELS.get(status, status))}</span>'


def render_early_access_page(
    session: Session,
    records: tuple[EarlyAccessRecord, ...],
    counts: dict[str, int],
    audits: tuple[EarlyAccessAuditEntry, ...],
    *,
    status_filter: str = "",
    channel_filter: str = "",
    dispatcher_configured: bool = False,
    hmac_configured: bool = False,
    webhook_configured: bool = False,
    notice: str = "",
    error: str = "",
    lookup_result: str = "",
    http_status: int = 200,
) -> Response:
    can_manage = session.role in EARLY_ACCESS_MANAGE_ROLES
    can_import = session.role in EARLY_ACCESS_IMPORT_ROLES
    can_lookup = session.role in EARLY_ACCESS_LOOKUP_ROLES

    banner = ""
    if notice:
        banner += f'<p class="notice" role="status">{escape(notice)}</p>'
    if error:
        banner += f'<p class="error" role="alert">{escape(error)}</p>'
    if not dispatcher_configured:
        banner += (
            '<p class="notice wb-warn-banner" role="status">'
            '准入白名单与 DirectMail 邀请投递通道尚未接入（<code>JT_WORKBENCH_EARLY_ACCESS_DISPATCH_SOCKET</code> 未配置）。'
            '当前点击「批准」会 fail-closed 拒绝并保留待审状态，绝不会伪造成功。'
            '</p>'
        )

    channel_summary = Counter(r.ref_channel for r in records)
    channel_chips = " ".join(
        f'<span class="ea-channel-chip">{escape(REF_CHANNEL_LABELS[ch])} · {channel_summary[ch]}</span>'
        for ch in REF_CHANNELS if channel_summary[ch]
    ) or '<span class="muted">暂无数据</span>'

    rows_html = []
    for rec in records:
        dests = "、".join(rec.destinations) if rec.destinations else "—"
        needs = "、".join(rec.needs) if rec.needs else "—"
        review_meta = "—"
        if rec.reviewed_by:
            review_meta = f"<code>{escape(rec.reviewed_by)}</code> · {_fmt_ts(rec.reviewed_at)}"
            if rec.review_note:
                review_meta += f'<div class="fc-sub">{escape(rec.review_note)}</div>'
        allow_meta = escape(INVITE_LABELS.get(rec.invite_status, rec.invite_status))
        if rec.allowlist_ref:
            allow_meta += f'<div class="fc-sub"><code>{escape(rec.allowlist_ref)}</code></div>'
        action_cell = '<span class="muted">只读</span>'
        if rec.status == "pending" and can_manage:
            action_cell = f'''
              <div class="ea-actions">
                <form method="post" action="{ROOT}/{rec.request_id}/approve" autocomplete="off">
                  {pages.csrf_field(session.csrf)}
                  <input type="text" name="note" maxlength="280" placeholder="审批备注（可选）">
                  <button type="submit">批准并入池</button>
                </form>
                <form method="post" action="{ROOT}/{rec.request_id}/reject" autocomplete="off">
                  {pages.csrf_field(session.csrf)}
                  <input type="text" name="note" maxlength="280" placeholder="驳回理由（必填）" required>
                  <button type="submit" class="danger">驳回</button>
                </form>
              </div>'''
        elif rec.status != "pending":
            action_cell = '<span class="muted">已归档</span>'
        rows_html.append(
            f'<tr>'
            f'<td>{_badge(rec.status)}<div class="fc-sub"><code>{escape(rec.request_id[:12])}</code></div>'
            f'<div class="fc-sub">{_fmt_ts(rec.created_at)}</div></td>'
            f'<td><strong>{escape(rec.applicant_name)}</strong>'
            f'<div class="fc-sub"><code>{escape(rec.email_mask)}</code></div>'
            f'<div class="fc-sub">跨境同意：已勾选</div></td>'
            f'<td><span class="ea-channel-chip">{escape(REF_CHANNEL_LABELS.get(rec.ref_channel, rec.ref_channel))}</span>'
            f'<div class="fc-sub">{escape(rec.source_label)}</div></td>'
            f'<td>{escape(rec.country or "—")}<div class="fc-sub">{escape(rec.travel_window or "—")}</div>'
            f'<div class="fc-sub">{escape(dests)}</div><div class="fc-sub">需求：{escape(needs)}</div></td>'
            f'<td>{review_meta}</td>'
            f'<td>{allow_meta}</td>'
            f'<td>{action_cell}</td>'
            f'</tr>'
        )

    lookup_html = ""
    if can_lookup:
        lk_msg = f'<p class="notice" role="status">{escape(lookup_result)}</p>' if lookup_result else ""
        if hmac_configured:
            lookup_html = f'''
              <section class="panel ea-tool">
                <h2>按邮箱 HMAC 反查申请</h2>
                {lk_msg}
                <form method="post" action="{ROOT}/lookup" autocomplete="off">
                  {pages.csrf_field(session.csrf)}
                  <label>邮箱<input type="email" name="email" maxlength="254" spellcheck="false" required></label>
                  <button type="submit" class="secondary">反查状态</button>
                </form>
                <p class="muted">仅在内存中计算 HMAC-SHA256 匹配，邮箱不落库、不回显、不进审计。</p>
              </section>'''
        else:
            lookup_html = (
                '<section class="panel ea-tool"><h2>按邮箱 HMAC 反查申请</h2>'
                '<p class="muted">未配置 <code>JT_WORKBENCH_EARLY_ACCESS_HMAC_KEY</code>，反查暂不可用。</p></section>'
            )

    import_html = ""
    if can_import:
        if hmac_configured:
            import_html = f'''
              <section class="panel ea-tool">
                <h2>受控 JSON 导入线索</h2>
                <p class="muted">兼容官网 2.0 <code>/api/early-access</code> 字段（单批最多 {MAX_IMPORT_BATCH} 条，须 <code>consentAbroad: true</code>）。入库即刻脱敏掩码并计算 HMAC-SHA256，丢弃明文邮箱。</p>
                <form method="post" action="{ROOT}/import" autocomplete="off">
                  {pages.csrf_field(session.csrf)}
                  <label>JSON 数组<textarea name="payload" rows="5" maxlength="{MAX_IMPORT_BYTES}" spellcheck="false" placeholder='[{{"name":"...","email":"...","source":"Search","refChannel":"google","consentAbroad":true}}]' required></textarea></label>
                  <button type="submit">校验并导入</button>
                </form>
              </section>'''
        else:
            import_html = (
                '<section class="panel ea-tool"><h2>受控 JSON 导入线索</h2>'
                '<p class="muted">未配置 <code>JT_WORKBENCH_EARLY_ACCESS_HMAC_KEY</code>，导入与 Webhook 入队已默认关闭。</p></section>'
            )

    audit_rows = "".join(
        f'<tr><td><time>{_fmt_ts(ev.timestamp)}</time></td><td><code>{escape(ev.action)}</code></td>'
        f'<td>{escape(ev.actor or "webhook")}</td>'
        f'<td><code>{escape(ev.request_id[:12] if ev.request_id else "—")}</code></td>'
        f'<td>{escape(ev.ref_channel or "—")}</td><td>{escape(ev.outcome)}</td>'
        f'<td>{escape(ev.note or "—")}</td></tr>'
        for ev in audits
    ) or '<tr><td colspan="7">暂无操作记录。</td></tr>'

    webhook_badge = "已启用 HMAC 验签" if (webhook_configured and hmac_configured) else "默认关闭（未配置密钥）"
    body = f'''
      <section class="ea">
        <div class="pk-heading">
          <div>
            <div class="pk-kicker">用户与准入　/　Early Access</div>
            <h1>Early Access 审批队列</h1>
            <p class="muted">对齐官网 2.0 <code>/api/early-access</code> 字段与 9 渠道枚举 · Webhook 状态：{escape(webhook_badge)} · 仅保存脱敏掩码与 HMAC-SHA256，零明文邮箱落库。</p>
          </div>
          <span class="pk-chip">双边审计 · Fail-Closed</span>
        </div>
        {banner}
        <dl class="fc-kpis" aria-label="Early Access 队列统计">
          <div class="panel fc-kpi"><dt>申请总数</dt><dd>{counts["total"]}</dd></div>
          <div class="panel fc-kpi fc-kpi-warn"><dt>待审批</dt><dd>{counts["pending"]}</dd></div>
          <div class="panel fc-kpi fc-kpi-ok"><dt>已批准入池</dt><dd>{counts["approved"]}</dd></div>
          <div class="panel fc-kpi fc-kpi-danger"><dt>已驳回</dt><dd>{counts["rejected"]}</dd></div>
        </dl>
        <div class="panel ea-channels"><strong>当前筛选渠道分布：</strong>{channel_chips}</div>
        <form class="panel fc-filters" method="get" action="{ROOT}" aria-label="筛选申请">
          <label>审批状态<select name="status"><option value="">全部</option>{pages.select_options(STATUS_LABELS, status_filter)}</select></label>
          <label>来源渠道<select name="channel"><option value="">全部</option>{pages.select_options(REF_CHANNEL_LABELS, channel_filter)}</select></label>
          <button type="submit">筛选</button><a href="{ROOT}">重置</a>
        </form>
        <section class="panel table-panel" aria-label="Early Access 申请列表">
          <table>
            <thead><tr>
              <th scope="col">状态 / 时间</th><th scope="col">申请人 / 掩码邮箱</th>
              <th scope="col">渠道 / 来源</th><th scope="col">旅行画像</th>
              <th scope="col">复核记录</th><th scope="col">白名单 / 邀请</th><th scope="col">操作</th>
            </tr></thead>
            <tbody>{"".join(rows_html) or '<tr><td colspan="7">没有符合条件的申请记录。</td></tr>'}</tbody>
          </table>
        </section>
        <div class="ea-tools-grid">{lookup_html}{import_html}</div>
        <section class="panel table-panel ea-audit" aria-label="Early Access 审计记录">
          <div class="fc-count"><strong>近期双边审计记录（不含任何邮箱明文）</strong></div>
          <div class="wb-table-scroll"><table>
            <thead><tr>
              <th scope="col">时间（UTC+8）</th><th scope="col">动作</th><th scope="col">操作者</th>
              <th scope="col">申请 ID</th><th scope="col">渠道</th><th scope="col">结果</th><th scope="col">备注</th>
            </tr></thead>
            <tbody>{audit_rows}</tbody>
          </table></div>
        </section>
      </section>'''
    return pages.page("Early Access 审批", body, session=session, status=http_status)


def register_early_access_routes(
    app: FastAPI,
    auth: Auth,
    origin: str,
    store: EarlyAccessStore,
    *,
    hmac_key: bytes | None = None,
    webhook_secret: bytes | None = None,
    dispatcher: EarlyAccessDispatcher | None = None,
) -> None:
    from .app import read_form, session_token

    key = hmac_key if hmac_key is not None and len(hmac_key) >= 32 else None
    wh_secret = webhook_secret if webhook_secret is not None and len(webhook_secret) >= 32 else None

    def _render(
        session: Session, *, status_filter: str = "", channel_filter: str = "",
        notice: str = "", error: str = "", lookup_result: str = "", http_status: int = 200,
    ) -> Response:
        with auth.store.locked():
            records = store.list_records(status=status_filter, channel=channel_filter)
            counts = store.counts()
            audits = store.recent_audit()
        return render_early_access_page(
            session, records, counts, audits,
            status_filter=status_filter, channel_filter=channel_filter,
            dispatcher_configured=dispatcher is not None,
            hmac_configured=key is not None,
            webhook_configured=wh_secret is not None,
            notice=notice, error=error, lookup_result=lookup_result,
            http_status=http_status,
        )

    @app.get(ROOT)
    def early_access_list(request: Request) -> Response:
        status_filter = request.query_params.get("status", "").strip()
        channel_filter = request.query_params.get("channel", "").strip()
        if (status_filter and status_filter not in STATUS_LABELS) or (
            channel_filter and channel_filter not in REF_CHANNEL_LABELS
        ):
            raise HTTPException(400, "筛选条件有误。")
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=EARLY_ACCESS_READ_ROLES)
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.VIEW, session.username))
        return _render(session, status_filter=status_filter, channel_filter=channel_filter)

    @app.post(WEBHOOK_PATH)
    async def early_access_webhook(request: Request) -> Response:
        if wh_secret is None or key is None:
            return JSONResponse({"ok": False, "error": "not_configured"}, status_code=503)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_WEBHOOK_BYTES:
                return JSONResponse({"ok": False, "error": "payload_too_large"}, status_code=413)
            raw.extend(chunk)
        body_bytes = bytes(raw)
        ts_headers = request.headers.getlist("x-g2c-timestamp")
        sig_headers = request.headers.getlist("x-g2c-signature")
        if len(ts_headers) != 1 or len(sig_headers) != 1:
            return JSONResponse({"ok": False, "error": "invalid_signature"}, status_code=403)
        ts_header, sig_header = ts_headers[0], sig_headers[0]
        with auth.store.locked():
            now = auth.clock()
        if not verify_webhook_signature(wh_secret, ts_header, sig_header, body_bytes, now):
            return JSONResponse({"ok": False, "error": "invalid_signature"}, status_code=403)
        try:
            payload = json.loads(body_bytes.decode("utf-8"), object_pairs_hook=_REJECT_DUPLICATE_KEYS)
        except (ValueError, UnicodeError):
            return JSONResponse({"ok": False, "error": "invalid_json"}, status_code=400)
        try:
            lead = validate_lead(payload, key)
        except EarlyAccessError as exc:
            code = 400 if str(exc) == "consent_required" else 422
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=code)
        except EarlyAccessUnavailable:
            return JSONResponse({"ok": False, "error": "not_configured"}, status_code=503)
        record, created = store.enqueue(auth, lead, actor=None)
        return JSONResponse({"ok": True, "request_id": record.request_id, "duplicate": not created})

    @app.post(f"{ROOT}/import")
    async def early_access_import(request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf", "payload"), limit=MAX_IMPORT_FORM_BYTES)
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=EARLY_ACCESS_IMPORT_ROLES, csrf=fields["csrf"])
        if key is None:
            return _render(session, error="未配置 HMAC 密钥，无法导入线索。", http_status=503)
        raw_text = fields["payload"]
        if len(raw_text.encode("utf-8")) > MAX_IMPORT_BYTES:
            return _render(session, error="导入载荷过大。", http_status=413)
        try:
            items = json.loads(raw_text, object_pairs_hook=_REJECT_DUPLICATE_KEYS)
        except ValueError:
            return _render(session, error="JSON 格式无效。", http_status=400)
        if type(items) is not list or not (1 <= len(items) <= MAX_IMPORT_BATCH):
            return _render(session, error=f"请提供包含 1 至 {MAX_IMPORT_BATCH} 条记录的 JSON 数组。", http_status=400)
        try:
            leads = [validate_lead(item, key) for item in items]
        except EarlyAccessError as exc:
            with auth.store.locked():
                auth.store.append_audit(AuditEvent(
                    auth.clock(), AuditAction.EARLY_ACCESS_IMPORT, session.username,
                    result=AuditResult.DENIED, early_access_ref="import:invalid",
                    early_access_reason=str(exc),
                ))
            return _render(session, error=f"校验未通过：{exc}。整批未导入。", http_status=400)
        inserted = 0
        duplicates = 0
        for lead in leads:
            _rec, created = store.enqueue(
                auth, lead, actor=session.username,
                audit_action=AuditAction.EARLY_ACCESS_IMPORT, local_action="import",
            )
            if created:
                inserted += 1
            else:
                duplicates += 1
        with auth.store.locked():
            auth.store.append_audit(AuditEvent(
                auth.clock(), AuditAction.EARLY_ACCESS_IMPORT, session.username,
                result=AuditResult.SUCCESS,
                early_access_ref=f"import:{inserted}:{duplicates}",
            ))
        return _render(session, notice=f"已导入 {inserted} 条新申请，跳过 {duplicates} 条重复申请（已即时脱敏）。")

    @app.post(f"{ROOT}/lookup")
    async def early_access_lookup(request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf", "email"))
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=EARLY_ACCESS_LOOKUP_ROLES, csrf=fields["csrf"])
        if key is None:
            return _render(session, error="未配置 HMAC 密钥，无法反查。", http_status=503)
        try:
            digest = compute_email_hmac(key, fields["email"])
        except EarlyAccessError:
            with auth.store.locked():
                auth.store.append_audit(AuditEvent(
                    auth.clock(), AuditAction.EARLY_ACCESS_LOOKUP, session.username,
                    result=AuditResult.DENIED, early_access_ref="invalid",
                ))
            return _render(session, error="邮箱格式无效。", http_status=400)
        with auth.store.locked():
            now = int(auth.clock())
            record = store.find_by_hmac(digest)
            ref = record.request_id if record else "miss"
            store._record_local_audit(
                now, session.username, "lookup",
                record.request_id if record else None,
                record.ref_channel if record else None,
                "success",
            )
            auth.store.append_audit(AuditEvent(
                now, AuditAction.EARLY_ACCESS_LOOKUP, session.username,
                result=AuditResult.SUCCESS, early_access_ref=ref,
            ))
        msg = (
            f"命中申请 {record.request_id[:12]}（状态：{STATUS_LABELS.get(record.status, record.status)}，"
            f"渠道：{REF_CHANNEL_LABELS.get(record.ref_channel, record.ref_channel)}）。"
            if record else "未找到该邮箱对应的 Early Access 申请。"
        )
        return _render(session, lookup_result=msg)

    @app.post(f"{ROOT}/{{request_id}}/approve")
    async def early_access_approve(request_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf", "note"))
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=EARLY_ACCESS_MANAGE_ROLES, csrf=fields["csrf"])
            actor = session.username
        if not _HEX32_RE.fullmatch(request_id):
            raise HTTPException(400, "申请编号无效。")
        try:
            store.approve(auth, actor, request_id, fields["note"], dispatcher)
        except EarlyAccessConflict:
            return _render(session, error="该申请已处理或通道返回冲突，请刷新核对。", http_status=409)
        except EarlyAccessUnavailable as exc:
            msg = (
                "准入白名单与邀请邮件通道尚未配置（fail-closed：未写入白名单，未发送邮件，状态保持待审批）。"
                if str(exc) == "dispatch_channel_not_configured"
                else "准入或发信通道暂不可用（fail-closed：状态保持待审批，请稍后重试）。"
            )
            return _render(session, error=msg, http_status=503)
        return RedirectResponse(ROOT, status_code=303)

    @app.post(f"{ROOT}/{{request_id}}/reject")
    async def early_access_reject(request_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf", "note"))
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=EARLY_ACCESS_MANAGE_ROLES, csrf=fields["csrf"])
            actor = session.username
        if not _HEX32_RE.fullmatch(request_id):
            raise HTTPException(400, "申请编号无效。")
        try:
            store.reject(auth, actor, request_id, fields["note"])
        except EarlyAccessError as exc:
            if isinstance(exc, EarlyAccessConflict):
                return _render(session, error="该申请已处理，不能重复驳回。", http_status=409)
            return _render(session, error="驳回必须填写 1 至 280 字的理由。", http_status=400)
        return RedirectResponse(ROOT, status_code=303)


def load_env_config(environ=os.environ) -> tuple[bytes | None, bytes | None, EarlyAccessDispatcher | None]:
    raw_hmac = environ.get(HMAC_KEY_ENV, "")
    raw_wh = environ.get(WEBHOOK_SECRET_ENV, "")
    raw_sock = environ.get(DISPATCH_SOCKET_ENV, "").strip()
    hmac_key = raw_hmac.encode("utf-8") if len(raw_hmac.encode("utf-8")) >= 32 else None
    wh_secret = raw_wh.encode("utf-8") if len(raw_wh.encode("utf-8")) >= 32 else None
    dispatcher = EarlyAccessDispatcher(Path(raw_sock)) if raw_sock else None
    return hmac_key, wh_secret, dispatcher
