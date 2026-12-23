"""Read-only client and audit repository for HK user feedback & Lio Lab 2.0 bad-case export (OW3 #3567).

Off unless `JT_WORKBENCH_FEEDBACK_SOCKET` points to the mounted `feedback.sock` file (`OPS-FEEDBACK.1`).
Enforces DOUBLE fail-closed 0070 consent verification (`cj_lio_chat_review_consent`):
  1. Host socket (`deploy/hk/ops_feedback_socket.py`) refuses to read/return unconsented text or trace.
  2. This client strips any text/trace fields whenever `consented is not True`, and refuses any export
     payload unless `source_consent_verified is True`, re-running secondary redaction before serving.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import importlib.util
import json
from pathlib import Path
import re
import socket
from threading import RLock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .postgres import PostgresStore

SOCKET_VARIABLE = "JT_WORKBENCH_FEEDBACK_SOCKET"
VERSION = "OPS-FEEDBACK.1"
BADCASE_SCHEMA_VERSION = "g2c-liolab-badcase.1"
MAX_ANSWER = 256 * 1024
TIMEOUT = 5.0

FEEDBACK_ID_RE = re.compile(r"[0-9a-f]{32}")
ACCOUNT_DIGEST_RE = re.compile(r"[0-9a-f]{12}")
REF_RE = re.compile(r"[a-z0-9:_-]{1,64}")
_INSTANT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

CONSENT_FILTERS = ("all", "consented", "unconsented")
CATEGORIES = ("all", "safety", "hallucination", "tool_error", "latency", "general", "unconsented")
FAILURE_TAGS = (
    "hallucination",
    "safety_miss",
    "tool_failure",
    "wrong_language",
    "incomplete_answer",
    "outdated_fact",
    "ux_confusion",
    "other",
)
FAILURE_TAG_LABELS = {
    "hallucination": "幻觉 / 事实错误",
    "safety_miss": "安全 / 过敏 / 合规遗漏",
    "tool_failure": "工具调用失败 / 报错",
    "wrong_language": "语种错乱 / 翻译异常",
    "incomplete_answer": "回答不完整 / 缺关键步骤",
    "outdated_fact": "过期事实 / 闭店信息",
    "ux_confusion": "交互 / 引导困惑",
    "other": "其他坏案例",
}
CATEGORY_LABELS = {
    "all": "全部类别",
    "safety": "安全相关",
    "hallucination": "幻觉 / 错误",
    "tool_error": "工具错误",
    "latency": "延迟 / 超时",
    "general": "常规反馈",
    "unconsented": "未授权（仅元信息）",
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_SECRET_RE = re.compile(r"(?i)\b(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|sk-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9._-]{10,})")
_PHONE_RE = re.compile(r"(?<!\d)\+?\d[\d\s\-]{7,16}\d(?!\d)")
_CN_ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")


def _load_cj_redact():
    try:
        from cj_trace import redact
        if callable(getattr(redact, "redact_text", None)):
            return redact.redact_text, str(redact.VERSION)
    except (ImportError, OSError):
        pass
    candidate = Path(__file__).resolve().parents[2] / "backend" / "trace" / "cj_trace" / "redact.py"
    if candidate.is_file():
        spec = importlib.util.spec_from_file_location("_g2c_wb_cj_trace_redact", candidate)
        if spec is not None and spec.loader is not None:
            try:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                if callable(getattr(module, "redact_text", None)):
                    return module.redact_text, str(module.VERSION)
            except (ImportError, OSError):
                pass
    return None, "unavailable"


_REDACT_FN, _CJ_REDACT_VERSION = _load_cj_redact()
REDACTION_VERSION = f"{_CJ_REDACT_VERSION}+wb-mask.1" if _REDACT_FN is not None else "unavailable"
_SAFE_AUDIT_CODE_RE = re.compile(r"[a-z0-9_:,.-]{1,64}")


class FeedbackUnavailable(Exception):
    """Socket missing, timed out, malformed, or refused: never fabricate rows."""


def _require_redactor():
    if not callable(_REDACT_FN):
        raise FeedbackUnavailable("redactor_unavailable")
    return _REDACT_FN


class FeedbackConsentRequired(Exception):
    """0070 chat review consent is missing or withdrawn; content/export forbidden."""


class FeedbackNotFound(Exception):
    """Feedback item does not exist."""


@dataclass(frozen=True)
class TraceCallSummary:
    kind: str
    name: str
    status: str
    duration_ms: int | None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class FeedbackItem:
    feedback_id: str
    account_digest: str
    submitted_at: datetime
    consented: bool
    consent_text_version: str | None
    category: str
    has_source_ref: bool
    run_status: str | None
    redacted_problem: str | None
    redacted_expectation: str | None
    trace_summary: tuple[TraceCallSummary, ...] | None
    redaction_version: str
    can_export: bool


@dataclass(frozen=True)
class FeedbackListResult:
    generated_at: datetime
    items: tuple[FeedbackItem, ...]
    source_ready: bool


@dataclass(frozen=True)
class FeedbackAuditEntry:
    timestamp: int
    actor: str
    action: str
    feedback_ref: str
    consent_verified: bool
    failure_tag: str | None
    outcome: str
    note: str | None


def socket_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or path.name != "feedback.sock":
        raise RuntimeError("invalid ops feedback socket path")
    return path


def sanitize_text(value: object, *, max_chars: int = 1200) -> str:
    redactor = _require_redactor()
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", "").strip()
    if not text:
        return ""
    text = redactor(text)
    text = _SECRET_RE.sub("[secret]", text)
    text = _EMAIL_RE.sub("[email]", text)
    text = _CN_ID_RE.sub("[id]", text)
    text = _PHONE_RE.sub("[phone]", text)
    text = text.replace("@", "[at]")
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + "..."
    return text


def scrub_audit_note(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    if not callable(_REDACT_FN):
        raw = value.replace("\x00", "").strip()
        if not raw:
            return None
        return raw if _SAFE_AUDIT_CODE_RE.fullmatch(raw) else "redactor_unavailable"
    cleaned = " ".join(sanitize_text(value, max_chars=280).split())
    return cleaned or None


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def _parse_instant(val: object) -> datetime:
    if type(val) is not str or not _INSTANT_RE.fullmatch(val):
        raise FeedbackUnavailable("bad timestamp")
    try:
        return datetime.strptime(val, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise FeedbackUnavailable("bad timestamp") from None


def _parse_opt_int(val: object) -> int | None:
    if val is None:
        return None
    if type(val) is not int or val < 0:
        raise FeedbackUnavailable("bad int")
    return val


def _parse_item(doc: object) -> FeedbackItem:
    expected = {
        "feedback_id", "account_digest", "submitted_at", "consented",
        "consent_text_version", "category", "has_source_ref", "run_status",
        "redacted_problem", "redacted_expectation", "trace_summary",
        "redaction_version", "can_export",
    }
    if type(doc) is not dict or set(doc) != expected:
        raise FeedbackUnavailable("bad feedback item")
    fid = doc["feedback_id"]
    acct = doc["account_digest"]
    if type(fid) is not str or not FEEDBACK_ID_RE.fullmatch(fid):
        raise FeedbackUnavailable("bad feedback_id")
    if type(acct) is not str or not ACCOUNT_DIGEST_RE.fullmatch(acct):
        raise FeedbackUnavailable("bad account_digest")
    submitted_at = _parse_instant(doc["submitted_at"])
    has_source_ref = doc["has_source_ref"]
    if type(has_source_ref) is not bool:
        raise FeedbackUnavailable("bad has_source_ref")
    run_status = doc["run_status"]
    if run_status is not None and type(run_status) is not str:
        raise FeedbackUnavailable("bad run_status")
    redaction_ver = str(doc["redaction_version"]) if type(doc["redaction_version"]) is str else REDACTION_VERSION

    # Workbench-layer double fail-closed for 0070 consent:
    # Anything other than literal boolean True strips every content/trace field unconditionally.
    if doc["consented"] is not True:
        return FeedbackItem(
            feedback_id=fid,
            account_digest=acct,
            submitted_at=submitted_at,
            consented=False,
            consent_text_version=None,
            category="unconsented",
            has_source_ref=has_source_ref,
            run_status=run_status,
            redacted_problem=None,
            redacted_expectation=None,
            trace_summary=None,
            redaction_version=redaction_ver[:64],
            can_export=False,
        )

    cat = doc["category"]
    if type(cat) is not str or cat not in CATEGORIES or cat == "all":
        cat = "general"
    cver = doc["consent_text_version"]
    clean_cver = cver if type(cver) is str and re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", cver) else None
    problem = sanitize_text(doc["redacted_problem"]) if doc["redacted_problem"] is not None else ""
    expectation = sanitize_text(doc["redacted_expectation"]) if doc["redacted_expectation"] is not None else ""
    trace_calls: tuple[TraceCallSummary, ...] | None = None
    if doc["trace_summary"] is not None:
        if type(doc["trace_summary"]) is not list:
            raise FeedbackUnavailable("bad trace summary")
        parsed_calls: list[TraceCallSummary] = []
        for entry in doc["trace_summary"][:20]:
            if type(entry) is not dict:
                raise FeedbackUnavailable("bad trace call")
            parsed_calls.append(TraceCallSummary(
                kind=str(entry.get("kind", ""))[:32],
                name=sanitize_text(str(entry.get("name", "")), max_chars=128),
                status=sanitize_text(str(entry.get("status", "")), max_chars=64),
                duration_ms=_parse_opt_int(entry.get("duration_ms")),
                input_tokens=_parse_opt_int(entry.get("input_tokens")),
                output_tokens=_parse_opt_int(entry.get("output_tokens")),
            ))
        trace_calls = tuple(parsed_calls)
    can_export = bool(doc["can_export"] is True and (problem or trace_calls))
    return FeedbackItem(
        feedback_id=fid,
        account_digest=acct,
        submitted_at=submitted_at,
        consented=True,
        consent_text_version=clean_cver,
        category=cat,
        has_source_ref=has_source_ref,
        run_status=run_status,
        redacted_problem=problem,
        redacted_expectation=expectation,
        trace_summary=trace_calls,
        redaction_version=f"{redaction_ver[:40]}+{REDACTION_VERSION}",
        can_export=can_export,
    )


def validate_badcase_payload(doc: object, *, expected_feedback_id: str, expected_tag: str) -> dict:
    """Strictly verify Lio Lab 2.0 bad-case export contract (`g2c-liolab-badcase.1`)."""
    _require_redactor()
    if type(doc) is not dict:
        raise FeedbackUnavailable("bad export object")
    if doc.get("source_consent_verified") is not True:
        raise FeedbackConsentRequired("consent_0070_not_granted")
    if doc.get("schema_version") != BADCASE_SCHEMA_VERSION:
        raise FeedbackUnavailable("bad schema_version")
    if doc.get("case_id") != f"bc_{expected_feedback_id}":
        raise FeedbackUnavailable("bad case_id")
    if doc.get("failure_tag") != expected_tag or expected_tag not in FAILURE_TAGS:
        raise FeedbackUnavailable("bad failure_tag")
    question = sanitize_text(doc.get("question"), max_chars=1000)
    if not question:
        raise FeedbackUnavailable("empty question")
    hint = sanitize_text(doc.get("expected_behavior_hint"), max_chars=1000)
    if not hint:
        hint = f"Avoid {expected_tag} and return verified, safe guidance."
    raw_ctx = doc.get("sanitized_context")
    if type(raw_ctx) is not dict:
        raise FeedbackUnavailable("bad sanitized_context")
    raw_calls = raw_ctx.get("trace_calls", [])
    if type(raw_calls) is not list:
        raise FeedbackUnavailable("bad trace_calls")
    clean_calls = []
    for call in raw_calls[:20]:
        if type(call) is not dict:
            continue
        clean_calls.append({
            "kind": sanitize_text(str(call.get("kind", "")), max_chars=32),
            "name": sanitize_text(str(call.get("name", "")), max_chars=128),
            "status": sanitize_text(str(call.get("status", "")), max_chars=64),
            "duration_ms": _parse_opt_int(call.get("duration_ms")),
        })
    excerpt = raw_ctx.get("redacted_assistant_excerpt")
    clean_excerpt = sanitize_text(excerpt, max_chars=1000) if isinstance(excerpt, str) and excerpt.strip() else None
    exported_at = _parse_instant(doc.get("exported_at")).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "schema_version": BADCASE_SCHEMA_VERSION,
        "case_id": f"bc_{expected_feedback_id}",
        "question": question,
        "sanitized_context": {
            "category": sanitize_text(str(raw_ctx.get("category", "general")), max_chars=32) or "general",
            "feedback_summary": sanitize_text(str(raw_ctx.get("feedback_summary", "")), max_chars=1200),
            "run_status": sanitize_text(str(raw_ctx["run_status"]), max_chars=32) if isinstance(raw_ctx.get("run_status"), str) else None,
            "trace_calls": clean_calls,
            "redacted_assistant_excerpt": clean_excerpt,
            "redaction_version": REDACTION_VERSION,
        },
        "failure_tag": expected_tag,
        "expected_behavior_hint": hint,
        "source_consent_verified": True,
        "exported_at": exported_at,
    }
    serialized = json.dumps(payload, ensure_ascii=False)
    if "@" in serialized:
        raise FeedbackUnavailable("unredacted_email_marker")
    return payload


class FeedbackClient:
    def __init__(self, path: Path, *, timeout: float = TIMEOUT) -> None:
        self._path, self._timeout = socket_path(str(path)), timeout

    def _call(self, request: dict) -> dict:
        line = json.dumps(dict(request, version=VERSION), separators=(",", ":")).encode("ascii") + b"\n"
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self._timeout)
                client.connect(str(self._path))
                client.sendall(line)
                with client.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            raise FeedbackUnavailable("socket") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise FeedbackUnavailable("answer")
        try:
            answer = json.loads(raw, object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            raise FeedbackUnavailable("answer") from None
        if type(answer) is not dict or "outcome" not in answer:
            raise FeedbackUnavailable("answer")
        outcome = answer["outcome"]
        if outcome == "consent_required":
            raise FeedbackConsentRequired("consent_0070_not_granted")
        if outcome == "not_found":
            raise FeedbackNotFound("not_found")
        if outcome != "ok":
            raise FeedbackUnavailable(str(outcome))
        return answer

    def list_items(
        self,
        staff: str,
        *,
        consent: str = "all",
        category: str = "all",
        limit: int = 50,
    ) -> FeedbackListResult:
        if consent not in CONSENT_FILTERS or category not in CATEGORIES:
            raise ValueError("invalid feedback filter")
        _require_redactor()
        answer = self._call({
            "op": "list",
            "staff": staff,
            "consent": consent,
            "category": category,
            "limit": limit,
        })
        if set(answer) != {"outcome", "generated_at", "items", "source_ready"}:
            raise FeedbackUnavailable("answer")
        if type(answer["items"]) is not list or type(answer["source_ready"]) is not bool:
            raise FeedbackUnavailable("answer")
        return FeedbackListResult(
            generated_at=_parse_instant(answer["generated_at"]),
            items=tuple(_parse_item(item) for item in answer["items"][:100]),
            source_ready=answer["source_ready"],
        )

    def detail(self, staff: str, feedback_id: str) -> FeedbackItem | None:
        if not FEEDBACK_ID_RE.fullmatch(feedback_id):
            raise ValueError("invalid feedback id")
        _require_redactor()
        answer = self._call({"op": "detail", "staff": staff, "feedback_id": feedback_id})
        if set(answer) != {"outcome", "item"}:
            raise FeedbackUnavailable("answer")
        return None if answer["item"] is None else _parse_item(answer["item"])

    def export_badcase(self, staff: str, feedback_id: str, failure_tag: str) -> dict:
        if not FEEDBACK_ID_RE.fullmatch(feedback_id) or failure_tag not in FAILURE_TAGS:
            raise ValueError("invalid export args")
        _require_redactor()
        answer = self._call({
            "op": "export_case",
            "staff": staff,
            "feedback_id": feedback_id,
            "failure_tag": failure_tag,
        })
        if set(answer) != {"outcome", "case"}:
            raise FeedbackUnavailable("answer")
        return validate_badcase_payload(
            answer["case"], expected_feedback_id=feedback_id, expected_tag=failure_tag,
        )


class FeedbackAuditStore:
    """Append-only audit trail for feedback reads & bad-case exports (PostgreSQL or in-memory)."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._pg = pg
        self._lock = RLock()
        self._entries: list[FeedbackAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.ow3_connection()

    def record(
        self,
        now: int,
        actor: str,
        action: str,
        feedback_ref: str,
        *,
        consent_verified: bool,
        outcome: str,
        failure_tag: str | None = None,
        note: str | None = None,
    ) -> None:
        clean_ref = feedback_ref if REF_RE.fullmatch(feedback_ref) else "invalid_ref"
        clean_note = scrub_audit_note(note)
        tag = failure_tag if failure_tag in FAILURE_TAGS else None
        if self._pg is None:
            with self._lock:
                self._entries.append(
                    FeedbackAuditEntry(now, actor, action, clean_ref, bool(consent_verified), tag, outcome, clean_note)
                )
            return
        self._db().execute("""
            INSERT INTO jt_workbench.feedback_audit (
                timestamp, actor, action, feedback_ref, consent_verified, failure_tag, outcome, note
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (now, actor, action, clean_ref, bool(consent_verified), tag, outcome, clean_note))

    def recent(self, limit: int = 30) -> tuple[FeedbackAuditEntry, ...]:
        if self._pg is None:
            with self._lock:
                return tuple(reversed(self._entries[-limit:]))
        rows = self._db().execute("""
            SELECT timestamp, actor, action, feedback_ref, consent_verified, failure_tag, outcome, note
            FROM jt_workbench.feedback_audit ORDER BY id DESC LIMIT %s
        """, (limit,)).fetchall()
        return tuple(FeedbackAuditEntry(*r) for r in rows)
