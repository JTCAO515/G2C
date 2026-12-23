"""Controlled client and append-only audit repository for SERVICE-REQUEST@1 (OW4 #3568).

Off unless `JT_WORKBENCH_CONCIERGE_SOCKET` points to `/run/g2c-ops-concierge/concierge.sock`
(`OPS-CONCIERGE.1`). Mirrors `backend/service_request/cj_service_request/contract.py` & `store.py`
without importing CJ runtime DB credentials into the workbench container.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import socket
from threading import RLock
from typing import TYPE_CHECKING
import unicodedata

from cj_strict_json import reject_duplicates

if TYPE_CHECKING:
    from .postgres import PostgresStore

SOCKET_VARIABLE = "JT_WORKBENCH_CONCIERGE_SOCKET"
VERSION = "OPS-CONCIERGE.1"
MAX_ANSWER = 256 * 1024
READ_TIMEOUT = 5.0
WRITE_TIMEOUT = 15.0

STATES = (
    "draft", "user_confirmed", "submitted", "accepted", "quoted", "arranged",
    "in_progress", "completed", "user_cancelled", "unavailable", "outcome_unknown",
)
STATE_LABELS = {
    "draft": "草稿",
    "user_confirmed": "用户已确认",
    "submitted": "已提交待认领",
    "accepted": "已认领待报价",
    "quoted": "已报价待排期",
    "arranged": "已派单待履约",
    "in_progress": "履约中",
    "completed": "已完成",
    "user_cancelled": "用户取消",
    "unavailable": "无法履约",
    "outcome_unknown": "结果未知（需对账）",
}
TERMINAL = frozenset({"completed", "user_cancelled", "unavailable", "outcome_unknown"})
TRANSITIONS = {
    "submitted": ("accepted", "unavailable", "user_cancelled"),
    "accepted": ("quoted", "unavailable", "user_cancelled"),
    "quoted": ("quoted", "arranged", "unavailable", "user_cancelled"),
    "arranged": ("in_progress", "unavailable", "user_cancelled", "outcome_unknown"),
    "in_progress": ("completed", "outcome_unknown"),
    "outcome_unknown": ("completed", "unavailable"),
}
EVIDENCE = {
    "accepted": "staff_accept",
    "quoted": "quote",
    "arranged": "arrangement",
    "in_progress": "arrival",
    "completed": "completion_summary",
    "user_cancelled": "cancellation",
    "unavailable": "unavailable_reason",
    "outcome_unknown": "unknown_reason",
}
STAFF_TARGETS = frozenset(EVIDENCE)
TARGET_LABELS = {
    "accepted": "认领（accepted）",
    "quoted": "报价（quoted）",
    "arranged": "派单（arranged）",
    "in_progress": "到达开始履约（in_progress）",
    "completed": "完成履约（completed）",
    "user_cancelled": "登记用户取消（user_cancelled）",
    "unavailable": "标记无法履约（unavailable）",
    "outcome_unknown": "标记结果未知（outcome_unknown）",
}
TIME_WINDOW_LABELS = {
    "half_day_am": "上午半日",
    "half_day_pm": "下午半日",
    "full_day": "全天",
}
SLA_THRESHOLDS_HOURS = {
    "submitted": 2,
    "accepted": 4,
    "quoted": 24,
}

REQUEST_ID_RE = re.compile(r"sr_[0-9a-f]{32}")
LOCAL_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_EMAIL_IN_TEXT_RE = re.compile(r"[^\s@<>\"'(),;:]+@[^\s@<>\"'(),;:]+\.[A-Za-z]{2,}")
_REJECT_DUPLICATES = reject_duplicates(ValueError, "duplicate concierge response field")


class ConciergeError(ValueError):
    """Invalid input or state transition."""


class ConciergeNotFound(ConciergeError):
    """Service request does not exist."""


class ConciergeConflict(ConciergeError):
    """State transition rejected by SERVICE-REQUEST@1."""


class ConciergeFeatureDisabled(ConciergeError):
    """CJ_SERVICE_REQUEST_ENABLED is off for non-terminal transitions."""


class ConciergeUnavailable(RuntimeError):
    """Socket missing, timed out, malformed, or refused on read."""


class ConciergeOutcomeUnknown(RuntimeError):
    """Write outcome unknown: reconcile the original request before retrying."""


@dataclass(frozen=True)
class ConciergeSummary:
    request_id: str
    state: str
    submitted_at: str
    service_date: str | None
    time_window: str | None
    sla_alert: str | None = None  # "overdue" | "reconcile" | None


@dataclass(frozen=True)
class ConciergeDetail:
    request_id: str
    state: str
    submitted_at: str
    note_cleared_at: str | None
    details: dict
    human_service: dict
    quote: dict | None
    history: tuple[dict, ...]
    staff_targets: tuple[str, ...]


@dataclass(frozen=True)
class ConciergeAuditEntry:
    timestamp: int
    actor: str
    action: str
    request_ref: str
    target_state: str | None
    outcome: str
    note: str | None


def scrub_note(text: str | None, *, limit: int = 280) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(text.replace("\0", "").split())
    if not cleaned:
        return None
    return _EMAIL_IN_TEXT_RE.sub("[已脱敏邮箱]", cleaned)[:limit]


def _parse_iso(stamp: str) -> datetime | None:
    if type(stamp) is not str:
        return None
    try:
        raw = stamp[:-1] + "+00:00" if stamp.endswith("Z") else stamp
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def compute_sla_alert(state: str, submitted_at: str, *, now: datetime) -> str | None:
    if state == "outcome_unknown":
        return "reconcile"
    threshold = SLA_THRESHOLDS_HOURS.get(state)
    if threshold is None:
        return None
    submitted = _parse_iso(submitted_at)
    if submitted is None:
        return None
    elapsed_hours = (now - submitted).total_seconds() / 3600.0
    if elapsed_hours >= threshold:
        return "overdue"
    return None


def validate_nonblank_text(value: object, limit: int) -> str:
    if type(value) is not str or "\x00" in value or len(value) > limit:
        raise ConciergeError("invalid_text")
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise ConciergeError("invalid_text")
    stripped = "".join(
        ch for ch in value if unicodedata.category(ch) not in ("Cf", "Zs", "Zl", "Zp", "Cc")
    ).strip()
    if not stripped:
        raise ConciergeError("evidence_required")
    return value.strip()


def validate_quote_input(
    amount_minor_raw: str, instructions_en: str, instructions_zh: str,
) -> dict:
    raw = amount_minor_raw.strip()
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 9:
        raise ConciergeError("invalid_quote_amount")
    amount = int(raw)
    if not 0 < amount <= 100_000_000:
        raise ConciergeError("invalid_quote_amount")
    return {
        "amount_minor": amount,
        "currency": "CNY",
        "payment": "outside_app",
        "instructions_en": validate_nonblank_text(instructions_en, 500),
        "instructions_zh": validate_nonblank_text(instructions_zh, 500),
    }


def validate_escort_input(
    display_name: str, local_time: str, place: str,
) -> dict:
    lt = local_time.strip()
    if not LOCAL_TIME_RE.fullmatch(lt):
        raise ConciergeError("invalid_arrival_time")
    return {
        "escort_display_name": validate_nonblank_text(display_name, 40),
        "arrival": {
            "local_time": lt,
            "place": validate_nonblank_text(place, 200),
        },
    }


def _parse_summary(row: object, *, now: datetime) -> ConciergeSummary:
    if type(row) is not dict:
        raise ConciergeUnavailable("bad summary")
    rid = row.get("request_id")
    state = row.get("state")
    submitted_at = row.get("submitted_at")
    if (type(rid) is not str or not REQUEST_ID_RE.fullmatch(rid)
            or type(state) is not str or state not in STATES
            or type(submitted_at) is not str):
        raise ConciergeUnavailable("bad summary fields")
    return ConciergeSummary(
        request_id=rid,
        state=state,
        submitted_at=submitted_at,
        service_date=row.get("service_date") if isinstance(row.get("service_date"), str) else None,
        time_window=row.get("time_window") if isinstance(row.get("time_window"), str) else None,
        sla_alert=compute_sla_alert(state, submitted_at, now=now),
    )


def _parse_detail(doc: object) -> ConciergeDetail:
    if type(doc) is not dict:
        raise ConciergeUnavailable("bad detail")
    rid = doc.get("request_id")
    state = doc.get("state")
    submitted_at = doc.get("submitted_at")
    if (type(rid) is not str or not REQUEST_ID_RE.fullmatch(rid)
            or type(state) is not str or state not in STATES
            or type(submitted_at) is not str):
        raise ConciergeUnavailable("bad detail fields")
    details = doc.get("details") if isinstance(doc.get("details"), dict) else {}
    human = doc.get("human_service") if isinstance(doc.get("human_service"), dict) else {}
    quote = doc.get("quote") if isinstance(doc.get("quote"), dict) else None
    raw_history = doc.get("history")
    if type(raw_history) is not list:
        raise ConciergeUnavailable("bad history")
    targets = doc.get("staff_targets")
    if type(targets) is not list or any(type(t) is not str or t not in STAFF_TARGETS for t in targets):
        raise ConciergeUnavailable("bad targets")
    cleared = doc.get("note_cleared_at") if isinstance(doc.get("note_cleared_at"), str) else None
    return ConciergeDetail(
        request_id=rid,
        state=state,
        submitted_at=submitted_at,
        note_cleared_at=cleared,
        details=dict(details),
        human_service=dict(human),
        quote=dict(quote) if quote is not None else None,
        history=tuple(h for h in raw_history if isinstance(h, dict)),
        staff_targets=tuple(targets),
    )


class ConciergeClient:
    """Private Unix-socket client for `OPS-CONCIERGE.1`."""

    def __init__(self, path: Path) -> None:
        if not path.is_absolute():
            raise ValueError("concierge socket path must be absolute")
        self._path = path

    def _call(self, payload: dict, *, write: bool) -> dict:
        line = (json.dumps(
            {"version": VERSION, **payload}, ensure_ascii=True, separators=(",", ":"),
        ) + "\n").encode("ascii")
        timeout = WRITE_TIMEOUT if write else READ_TIMEOUT
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                sock.connect(str(self._path))
                sock.sendall(line)
                with sock.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            if write:
                raise ConciergeOutcomeUnknown("write_transport_failed") from None
            raise ConciergeUnavailable("read_transport_failed") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            if write:
                raise ConciergeOutcomeUnknown("bad_write_response")
            raise ConciergeUnavailable("bad_read_response")
        try:
            answer = json.loads(raw[:-1].decode("utf-8"), object_pairs_hook=_REJECT_DUPLICATES)
        except (ValueError, UnicodeError):
            if write:
                raise ConciergeOutcomeUnknown("malformed_write_response") from None
            raise ConciergeUnavailable("malformed_read_response") from None
        if type(answer) is not dict or type(answer.get("outcome")) is not str:
            if write:
                raise ConciergeOutcomeUnknown("bad_write_shape")
            raise ConciergeUnavailable("bad_read_shape")
        outcome = answer["outcome"]
        if outcome == "ok":
            return answer
        if outcome == "not_found":
            raise ConciergeNotFound("not_found")
        if outcome == "feature_disabled":
            raise ConciergeFeatureDisabled("feature_disabled")
        if outcome == "conflict":
            raise ConciergeConflict("invalid_transition")
        if outcome == "invalid":
            raise ConciergeError(str(answer.get("detail") or "invalid_input"))
        if outcome == "unknown_outcome" or write:
            raise ConciergeOutcomeUnknown("unknown_outcome")
        raise ConciergeUnavailable("unavailable")

    def list_requests(self, staff: str, *, now: datetime | None = None) -> tuple[ConciergeSummary, ...]:
        answer = self._call({"op": "list", "staff": staff}, write=False)
        rows = answer.get("requests")
        if type(rows) is not list:
            raise ConciergeUnavailable("bad list payload")
        clock = now if now is not None else datetime.now(UTC)
        return tuple(_parse_summary(r, now=clock) for r in rows)

    def detail(self, staff: str, request_id: str) -> ConciergeDetail:
        if not REQUEST_ID_RE.fullmatch(request_id):
            raise ConciergeError("invalid_request_id")
        answer = self._call({"op": "detail", "staff": staff, "request_id": request_id}, write=False)
        return _parse_detail(answer.get("request"))

    def advance(
        self,
        staff: str,
        request_id: str,
        target: str,
        evidence_body: str,
        *,
        quote: dict | None = None,
        escort: dict | None = None,
    ) -> ConciergeDetail:
        if not REQUEST_ID_RE.fullmatch(request_id):
            raise ConciergeError("invalid_request_id")
        if target not in STAFF_TARGETS:
            raise ConciergeError("invalid_target")
        answer = self._call({
            "op": "advance",
            "staff": staff,
            "request_id": request_id,
            "target": target,
            "evidence_body": evidence_body,
            "quote": quote,
            "escort": escort,
        }, write=True)
        try:
            return _parse_detail(answer.get("request"))
        except ConciergeUnavailable:
            raise ConciergeOutcomeUnknown("malformed_write_detail") from None

    def clear_note(self, staff: str, request_id: str) -> ConciergeDetail:
        if not REQUEST_ID_RE.fullmatch(request_id):
            raise ConciergeError("invalid_request_id")
        answer = self._call({"op": "clear_note", "staff": staff, "request_id": request_id}, write=True)
        try:
            return _parse_detail(answer.get("request"))
        except ConciergeUnavailable:
            raise ConciergeOutcomeUnknown("malformed_write_detail") from None


class ConciergeAuditStore:
    """Append-only audit repository backed by `jt_workbench.concierge_audit` (PG) or memory."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._entries: list[ConciergeAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.ow4_connection()

    def record(
        self,
        timestamp: int,
        actor: str,
        action: str,
        request_ref: str,
        *,
        target_state: str | None = None,
        outcome: str,
        note: str | None = None,
    ) -> None:
        safe_note = scrub_note(note)
        entry = ConciergeAuditEntry(timestamp, actor, action, request_ref, target_state, outcome, safe_note)
        with self._lock:
            if self._pg is not None:
                self._db().execute(
                    "INSERT INTO jt_workbench.concierge_audit "
                    "(timestamp, actor, action, request_ref, target_state, outcome, note) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (entry.timestamp, entry.actor, entry.action, entry.request_ref,
                     entry.target_state, entry.outcome, entry.note),
                )
            else:
                self._entries.append(entry)

    def recent(self, limit: int = 50) -> tuple[ConciergeAuditEntry, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT timestamp, actor, action, request_ref, target_state, outcome, note "
                    "FROM jt_workbench.concierge_audit ORDER BY id DESC LIMIT %s",
                    (bounded,),
                ).fetchall()
                return tuple(ConciergeAuditEntry(*r) for r in rows)
            return tuple(reversed(self._entries[-bounded:]))
