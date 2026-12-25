"""Read-only client and audit repository for HK user feedback & Lio Lab 2.0 bad-case export (OW3 #3567).

Off unless `JT_WORKBENCH_FEEDBACK_SOCKET` points to the mounted `feedback.sock` file (`OPS-FEEDBACK.1`).
Enforces DOUBLE fail-closed 0070 consent verification (`cj_lio_chat_review_consent`):
  1. Host socket (`deploy/hk/ops_feedback_socket.py`) refuses to read/return unconsented text or trace.
  2. This client strips any text/trace fields whenever `consented is not True`, and refuses any export
     payload unless `source_consent_verified is True`, re-running secondary redaction before serving.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import importlib.util
import json
from pathlib import Path
import re
import socket
from threading import RLock
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .postgres import PostgresStore

SOCKET_VARIABLE = "JT_WORKBENCH_FEEDBACK_SOCKET"
VERSION = "OPS-FEEDBACK.1"
BADCASE_SCHEMA_VERSION = "g2c-liolab-badcase.1"  # legacy raw export — strictly refused
FICTIONALIZED_SCHEMA_VERSION = "g2c-liolab-fictionalized-case.1"
REVIEW_RETENTION_MAX_DAYS = 30
SAVED_MEMORY_INCLUDED = False
AI_TRAINING_ALLOWED = False
MAX_ANSWER = 256 * 1024
TIMEOUT = 5.0

FEEDBACK_ID_RE = re.compile(r"[0-9a-f]{32}")
ACCOUNT_DIGEST_RE = re.compile(r"[0-9a-f]{12}")
REF_RE = re.compile(r"[a-z0-9:_-]{1,64}")
CASE_ID_RE = re.compile(r"fc_[a-z0-9_-]{4,48}")
CLUSTER_ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,63}")
_INSTANT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

REQUIRED_REPLACED_ENTITIES = ("people", "dates", "venues", "family_composition")
FICTIONALIZED_EXPORT_KEYS = frozenset({
    "schema_version", "case_id", "cluster_id", "failure_mechanism",
    "minimal_premise", "turn_inputs", "expected_assertions",
    "fictionalized_attestation", "source_review_expires_at",
})
FORBIDDEN_EXPORT_KEYS = frozenset({
    "question", "transcript", "raw_transcript", "messages", "original_input",
    "redacted_problem", "redacted_expectation", "redacted_assistant_excerpt",
    "assistant_reply", "sanitized_context", "saved_memory", "saved_memories",
    "memories", "memory_items", "long_term_memory", "source_text", "user_text",
    "raw_text", "trace_summary", "feedback_summary", "account_digest", "scope",
    "email", "phone", "passport",
})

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
_PAREN_PHONE_RE = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s\-]?)?\(\d{2,5}\)[\s\-]?\d{3,4}[\s\-]?\d{3,4}(?!\d)")
_CN_ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
_PASSPORT_RE = re.compile(r"(?i)(?<![A-Za-z0-9])[A-Z]{1,2}\d{6,9}(?![A-Za-z0-9])")
_PRECISE_COORD_RE = re.compile(r"(?<![\d.])(-?\d{1,3}\.\d{3,12})(?:\s*,\s*|\s+)(-?\d{1,3}\.\d{3,12})(?![\d.])")
_DIGITS_RUN_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")


def _load_cj_redact():
    try:
        from cj_trace import redact
        if callable(getattr(redact, "redact_text", None)):
            return redact.redact_text, getattr(redact, "Counts", None), str(redact.VERSION)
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
                    return module.redact_text, getattr(module, "Counts", None), str(module.VERSION)
            except (ImportError, OSError):
                pass
    return None, None, "unavailable"


_REDACT_FN, _REDACT_COUNTS_CLS, _CJ_REDACT_VERSION = _load_cj_redact()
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


class FeedbackReviewExpired(Exception):
    """Review copy exceeded the mandatory 30-day retention limit and cannot be read or exported."""


class FeedbackExportRejected(Exception):
    """Fictionalized export violated contract, PII, attestation, or verbatim-overlap guard."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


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
    review_retention_max_days: int = REVIEW_RETENTION_MAX_DAYS
    expires_at: datetime | None = None
    review_expired: bool = False
    saved_memory_included: bool = SAVED_MEMORY_INCLUDED
    ai_training_allowed: bool = AI_TRAINING_ALLOWED


@dataclass(frozen=True)
class FeedbackListResult:
    generated_at: datetime
    items: tuple[FeedbackItem, ...]
    source_ready: bool
    review_retention_max_days: int = REVIEW_RETENTION_MAX_DAYS
    saved_memory_included: bool = SAVED_MEMORY_INCLUDED
    ai_training_allowed: bool = AI_TRAINING_ALLOWED
    expired_count: int = 0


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


def _luhn_ok(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _has_precise_coord(text: str) -> bool:
    for match in _PRECISE_COORD_RE.finditer(text):
        try:
            a, b = float(match.group(1)), float(match.group(2))
        except ValueError:
            continue
        if (-180 <= a <= 180 and -90 <= b <= 90) or (-90 <= a <= 90 and -180 <= b <= 180):
            return True
    return False


def contains_unredacted_pii(text: str) -> bool:
    if "\x00" in text:
        return True
    if "@" in text or _EMAIL_RE.search(text) or _SECRET_RE.search(text):
        return True
    if _CN_ID_RE.search(text) or _PHONE_RE.search(text) or _PAREN_PHONE_RE.search(text) or _PASSPORT_RE.search(text):
        return True
    if _has_precise_coord(text):
        return True
    for match in _DIGITS_RUN_RE.finditer(text):
        if _luhn_ok(re.sub(r"\D", "", match.group(0))):
            return True
    # Reuse cj_trace.redact (fail-closed on any secret/email/phone/id/card/coordinate/health/religion hit).
    redactor = _require_redactor()
    if callable(_REDACT_COUNTS_CLS):
        counts = _REDACT_COUNTS_CLS()
        try:
            redacted = redactor(text, counts)
        except TypeError:
            redacted = redactor(text)
        if counts or redacted != text:
            return True
    elif redactor(text) != text:
        return True
    return False


def find_forbidden_export_key(obj: object) -> str | None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_EXPORT_KEYS:
                return key
            nested = find_forbidden_export_key(value)
            if nested is not None:
                return nested
    elif isinstance(obj, list):
        for entry in obj:
            nested = find_forbidden_export_key(entry)
            if nested is not None:
                return nested
    return None


def _norm_overlap_text(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _cjk_count(text: str) -> int:
    return sum(1 for ch in text if "\u3400" <= ch <= "\u9fff")


def has_verbatim_source_overlap(candidate_texts: list[str], source_texts: list[str]) -> bool:
    norm_sources = []
    for s in source_texts:
        if not isinstance(s, str):
            continue
        ns = _norm_overlap_text(s)
        cjk_s = _cjk_count(ns)
        if len(ns) >= 10 or (cjk_s >= 4 and len(ns) >= 4):
            norm_sources.append((ns, cjk_s))
    if not norm_sources:
        return False
    for cand in candidate_texts:
        if not isinstance(cand, str):
            continue
        nc = _norm_overlap_text(cand)
        cjk_c = _cjk_count(nc)
        if len(nc) < 10 and not (cjk_c >= 4 and len(nc) >= 4):
            continue
        for ns, cjk_s in norm_sources:
            if nc == ns:
                return True
            if (len(nc) >= 16 or (cjk_c >= 4 and len(nc) >= 6)) and nc in ns:
                return True
            if (len(ns) >= 16 or (cjk_s >= 4 and len(ns) >= 6)) and ns in nc:
                return True
            if len(nc) >= 16 and len(ns) >= 16:
                c_grams = {nc[i:i + 8] for i in range(len(nc) - 7)}
                s_grams = {ns[i:i + 8] for i in range(len(ns) - 7)}
                if c_grams and s_grams:
                    if (len(c_grams & s_grams) / min(len(c_grams), len(s_grams))) >= 0.65:
                        return True
            elif cjk_c >= 4 and cjk_s >= 4 and len(nc) >= 6 and len(ns) >= 6:
                c_grams = {nc[i:i + 4] for i in range(len(nc) - 3)}
                s_grams = {ns[i:i + 4] for i in range(len(ns) - 3)}
                if c_grams and s_grams:
                    if (len(c_grams & s_grams) / min(len(c_grams), len(s_grams))) >= 0.65:
                        return True
    return False


def _parse_item(doc: object, *, now: datetime | None = None) -> FeedbackItem:
    base_expected = {
        "feedback_id", "account_digest", "submitted_at", "consented",
        "consent_text_version", "category", "has_source_ref", "run_status",
        "redacted_problem", "redacted_expectation", "trace_summary",
        "redaction_version", "can_export",
    }
    retention_keys = {
        "review_retention_max_days", "expires_at", "review_expired",
        "saved_memory_included", "ai_training_allowed",
    }
    if type(doc) is not dict or not (base_expected <= set(doc) <= base_expected | retention_keys):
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

    # P0 30-day retention & policy compliance guards (double fail-closed on workbench side).
    max_days = doc.get("review_retention_max_days", REVIEW_RETENTION_MAX_DAYS)
    if type(max_days) is not int or not 1 <= max_days <= REVIEW_RETENTION_MAX_DAYS:
        raise FeedbackUnavailable("retention_limit_exceeded")
    if doc.get("saved_memory_included", False) is not False:
        raise FeedbackUnavailable("saved_memory_forbidden")
    if doc.get("ai_training_allowed", False) is not False:
        raise FeedbackUnavailable("ai_training_forbidden")
    max_allowed_exp = submitted_at + timedelta(days=REVIEW_RETENTION_MAX_DAYS)
    expires_at = _parse_instant(doc["expires_at"]) if "expires_at" in doc and doc["expires_at"] is not None else max_allowed_exp
    if expires_at > max_allowed_exp:
        raise FeedbackUnavailable("retention_limit_exceeded")
    now_utc = (now or datetime.now(UTC)).astimezone(UTC)
    is_expired = bool(doc.get("review_expired") is True or now_utc >= expires_at)

    # Workbench-layer double fail-closed for 0070 consent AND 30-day expiry:
    # Unconsented or expired items strip every content/trace field unconditionally.
    if is_expired or doc["consented"] is not True:
        return FeedbackItem(
            feedback_id=fid,
            account_digest=acct,
            submitted_at=submitted_at,
            consented=bool(doc["consented"] is True),
            consent_text_version=None,
            category="unconsented" if doc["consented"] is not True else "general",
            has_source_ref=has_source_ref,
            run_status=run_status,
            redacted_problem=None,
            redacted_expectation=None,
            trace_summary=None,
            redaction_version=redaction_ver[:64],
            can_export=False,
            review_retention_max_days=REVIEW_RETENTION_MAX_DAYS,
            expires_at=expires_at,
            review_expired=is_expired,
            saved_memory_included=False,
            ai_training_allowed=False,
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
        review_retention_max_days=REVIEW_RETENTION_MAX_DAYS,
        expires_at=expires_at,
        review_expired=False,
        saved_memory_included=False,
        ai_training_allowed=False,
    )


def validate_fictionalized_case_payload(
    doc: object,
    *,
    expected_feedback_id: str,
    now: datetime | None = None,
    source_expires_at: datetime | None = None,
    source_texts: list[str] | None = None,
    source_account_digest: str | None = None,
    source_consent_verified: bool = True,
) -> dict[str, Any]:
    """Strictly validate `g2c-liolab-fictionalized-case.1` export payload (fail-closed)."""
    _require_redactor()
    if source_consent_verified is not True:
        raise FeedbackConsentRequired("consent_0070_not_granted")
    if type(doc) is not dict:
        raise FeedbackExportRejected("invalid_schema")
    bad_key = find_forbidden_export_key(doc)
    if bad_key is not None:
        raise FeedbackExportRejected(f"forbidden_field:{bad_key}")
    if set(doc) - FICTIONALIZED_EXPORT_KEYS:
        raise FeedbackExportRejected("unexpected_field")
    if set(doc) != FICTIONALIZED_EXPORT_KEYS:
        raise FeedbackExportRejected("invalid_schema")
    if doc.get("schema_version") != FICTIONALIZED_SCHEMA_VERSION:
        raise FeedbackExportRejected("invalid_schema_version")
    case_id = doc.get("case_id")
    if type(case_id) is not str or not CASE_ID_RE.fullmatch(case_id):
        raise FeedbackExportRejected("invalid_case_id")
    cluster_id = doc.get("cluster_id")
    if type(cluster_id) is not str or not CLUSTER_ID_RE.fullmatch(cluster_id):
        raise FeedbackExportRejected("invalid_cluster_id")
    failure_mechanism = doc.get("failure_mechanism")
    if type(failure_mechanism) is not str or failure_mechanism not in FAILURE_TAGS:
        raise FeedbackExportRejected("invalid_failure_mechanism")
    minimal_premise = doc.get("minimal_premise")
    if type(minimal_premise) is not str or not minimal_premise.strip() or len(minimal_premise) > 1000:
        raise FeedbackExportRejected("empty_required_field")
    minimal_premise = minimal_premise.strip()
    raw_turns = doc.get("turn_inputs")
    if (type(raw_turns) is not list or not 1 <= len(raw_turns) <= 20
            or any(type(t) is not str or not t.strip() or len(t) > 1000 for t in raw_turns)):
        raise FeedbackExportRejected("empty_required_field")
    turn_inputs = [t.strip() for t in raw_turns]
    raw_assertions = doc.get("expected_assertions")
    if (type(raw_assertions) is not list or not 1 <= len(raw_assertions) <= 20
            or any(type(a) is not str or not a.strip() or len(a) > 500 for a in raw_assertions)):
        raise FeedbackExportRejected("empty_required_field")
    expected_assertions = [a.strip() for a in raw_assertions]
    att = doc.get("fictionalized_attestation")
    if type(att) is not dict or att.get("attested") is not True:
        raise FeedbackExportRejected("missing_attestation")
    replaced = att.get("replaced_entities")
    if (type(replaced) is not dict
            or set(replaced) != set(REQUIRED_REPLACED_ENTITIES)
            or any(replaced.get(k) is not True for k in REQUIRED_REPLACED_ENTITIES)):
        raise FeedbackExportRejected("missing_attestation")
    now_utc = (now or datetime.now(UTC)).astimezone(UTC)
    exp_raw = doc.get("source_review_expires_at")
    try:
        exp_dt = _parse_instant(exp_raw)
    except FeedbackUnavailable:
        raise FeedbackExportRejected("invalid_expiry") from None
    max_exp = now_utc + timedelta(days=REVIEW_RETENTION_MAX_DAYS)
    if source_expires_at is not None:
        max_exp = min(max_exp, source_expires_at.astimezone(UTC))
    if exp_dt > max_exp:
        raise FeedbackExportRejected("retention_limit_exceeded")
    if exp_dt <= now_utc:
        raise FeedbackReviewExpired("review_expired")

    prose = [minimal_premise, *turn_inputs, *expected_assertions]
    for line in prose:
        if contains_unredacted_pii(line):
            raise FeedbackExportRejected("unredacted_pii_detected")
        if expected_feedback_id in line or (source_account_digest and source_account_digest in line):
            raise FeedbackExportRejected("source_identifier_leak")
    if source_texts and has_verbatim_source_overlap(prose, source_texts):
        raise FeedbackExportRejected("verbatim_source_overlap")

    payload = {
        "schema_version": FICTIONALIZED_SCHEMA_VERSION,
        "case_id": case_id,
        "cluster_id": cluster_id,
        "failure_mechanism": failure_mechanism,
        "minimal_premise": minimal_premise,
        "turn_inputs": turn_inputs,
        "expected_assertions": expected_assertions,
        "fictionalized_attestation": {
            "attested": True,
            "replaced_entities": {k: True for k in REQUIRED_REPLACED_ENTITIES},
        },
        "source_review_expires_at": exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if set(payload) != FICTIONALIZED_EXPORT_KEYS:
        raise FeedbackExportRejected("invalid_schema")
    return payload


def to_liolab_fictionalized_payload(
    validated_export: dict[str, Any],
    *,
    target_split: str = "dev",
    locale: str = "zh",
    risk: str = "normal",
    source_consent_verified: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Convert a validated jtadmin `g2c-liolab-fictionalized-case.1` export into canonical LioLab v2 wire shape (BUG-7).

    Callers should pass the output of `validate_fictionalized_case_payload()`. Independently enforces consent,
    strict schema keys, complete attestation, valid review expiry (and retention bounds when `now` is supplied),
    and zero unredacted PII so unvalidated dicts cannot slip through.
    """
    _require_redactor()
    if source_consent_verified is not True:
        raise FeedbackConsentRequired("consent_0070_not_granted")
    if type(validated_export) is not dict:
        raise FeedbackExportRejected("invalid_schema")
    bad_key = find_forbidden_export_key(validated_export)
    if bad_key is not None:
        raise FeedbackExportRejected(f"forbidden_field:{bad_key}")
    if set(validated_export) != FICTIONALIZED_EXPORT_KEYS:
        raise FeedbackExportRejected("invalid_schema")
    if validated_export.get("schema_version") != FICTIONALIZED_SCHEMA_VERSION:
        raise FeedbackExportRejected("invalid_schema_version")
    if target_split not in ("dev", "val"):
        raise FeedbackExportRejected("invalid_target_split")
    if risk not in ("normal", "high"):
        raise FeedbackExportRejected("invalid_risk")
    att = validated_export.get("fictionalized_attestation")
    if type(att) is not dict or att.get("attested") is not True:
        raise FeedbackExportRejected("missing_attestation")
    replaced = att.get("replaced_entities")
    if (type(replaced) is not dict
            or set(replaced) != set(REQUIRED_REPLACED_ENTITIES)
            or any(replaced.get(k) is not True for k in REQUIRED_REPLACED_ENTITIES)):
        raise FeedbackExportRejected("missing_attestation")
    try:
        exp_dt = _parse_instant(validated_export.get("source_review_expires_at"))
    except FeedbackUnavailable:
        raise FeedbackExportRejected("invalid_expiry") from None
    if now is not None:
        now_utc = now.astimezone(UTC)
        if exp_dt <= now_utc:
            raise FeedbackReviewExpired("review_expired")
        if exp_dt > now_utc + timedelta(days=REVIEW_RETENTION_MAX_DAYS):
            raise FeedbackExportRejected("retention_limit_exceeded")
    premise = str(validated_export.get("minimal_premise") or "").strip()
    turns = validated_export.get("turn_inputs")
    assertions = validated_export.get("expected_assertions")
    if (not premise
            or type(turns) is not list or not turns or any(type(t) is not str or not t.strip() for t in turns)
            or type(assertions) is not list or not assertions or any(type(a) is not str or not a.strip() for a in assertions)):
        raise FeedbackExportRejected("empty_required_field")
    for line in (premise, *turns, *assertions):
        if contains_unredacted_pii(line):
            raise FeedbackExportRejected("unredacted_pii_detected")
    return {
        "version": FICTIONALIZED_SCHEMA_VERSION,
        "case_id": validated_export["case_id"],
        "scenario_family": validated_export["cluster_id"],
        "failure_mechanism": validated_export["failure_mechanism"],
        "minimal_preconditions": [premise],
        "turns": [t.strip() for t in turns],
        "expected_assertions": [a.strip() for a in assertions],
        "fictionalized_attestation": True,
        "replacement_confirmation": {
            "people_replaced": True,
            "dates_replaced": True,
            "venues_replaced": True,
            "household_composition_replaced": True,
        },
        "source_review_expires_at": exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target_split": target_split,
        "locale": locale,
        "risk": risk,
    }


def validate_badcase_payload(doc: object, *, expected_feedback_id: str, expected_tag: str) -> dict:
    """Legacy raw bad-case export (`g2c-liolab-badcase.1`) is permanently disabled (fail-closed)."""
    _require_redactor()
    if type(doc) is not dict or doc.get("source_consent_verified") is not True:
        raise FeedbackConsentRequired("consent_0070_not_granted")
    raise FeedbackExportRejected("legacy_raw_export_disabled")


class FeedbackClient:
    def __init__(self, path: Path, *, timeout: float = TIMEOUT, clock=None) -> None:
        self._path, self._timeout = socket_path(str(path)), timeout
        self._clock = clock or (lambda: datetime.now(UTC))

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
        if outcome == "review_expired":
            raise FeedbackReviewExpired("review_expired")
        if outcome == "rejected":
            reason = str(answer.get("reason", "export_rejected"))[:64]
            raise FeedbackExportRejected(reason)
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
        base_keys = {"outcome", "generated_at", "items", "source_ready"}
        ret_keys = {"review_retention_max_days", "saved_memory_included", "ai_training_allowed", "expired_count"}
        if not (base_keys <= set(answer) <= base_keys | ret_keys):
            raise FeedbackUnavailable("answer")
        if type(answer["items"]) is not list or type(answer["source_ready"]) is not bool:
            raise FeedbackUnavailable("answer")
        if answer.get("saved_memory_included", False) is not False or answer.get("ai_training_allowed", False) is not False:
            raise FeedbackUnavailable("policy_violation")
        max_days = answer.get("review_retention_max_days", REVIEW_RETENTION_MAX_DAYS)
        if type(max_days) is not int or not 1 <= max_days <= REVIEW_RETENTION_MAX_DAYS:
            raise FeedbackUnavailable("retention_limit_exceeded")
        now_utc = self._clock().astimezone(UTC)
        parsed = tuple(_parse_item(item, now=now_utc) for item in answer["items"][:100])
        expired_count = sum(1 for item in parsed if item.review_expired)
        return FeedbackListResult(
            generated_at=_parse_instant(answer["generated_at"]),
            items=parsed,
            source_ready=answer["source_ready"],
            review_retention_max_days=REVIEW_RETENTION_MAX_DAYS,
            saved_memory_included=False,
            ai_training_allowed=False,
            expired_count=max(expired_count, int(answer.get("expired_count", 0)) if type(answer.get("expired_count")) is int else 0),
        )

    def detail(self, staff: str, feedback_id: str) -> FeedbackItem | None:
        if not FEEDBACK_ID_RE.fullmatch(feedback_id):
            raise ValueError("invalid feedback id")
        _require_redactor()
        answer = self._call({"op": "detail", "staff": staff, "feedback_id": feedback_id})
        if set(answer) != {"outcome", "item"}:
            raise FeedbackUnavailable("answer")
        now_utc = self._clock().astimezone(UTC)
        return None if answer["item"] is None else _parse_item(answer["item"], now=now_utc)

    def export_fictionalized(
        self,
        staff: str,
        feedback_id: str,
        fictionalized: dict[str, Any],
        *,
        source_expires_at: datetime | None = None,
        source_texts: list[str] | None = None,
        source_account_digest: str | None = None,
        source_consent_verified: bool = True,
    ) -> dict[str, Any]:
        if not FEEDBACK_ID_RE.fullmatch(feedback_id):
            raise ValueError("invalid feedback id")
        _require_redactor()
        now_utc = self._clock().astimezone(UTC)
        # Client-side fail-closed preflight before crossing the socket boundary.
        checked = validate_fictionalized_case_payload(
            fictionalized,
            expected_feedback_id=feedback_id,
            now=now_utc,
            source_expires_at=source_expires_at,
            source_texts=source_texts,
            source_account_digest=source_account_digest,
            source_consent_verified=source_consent_verified,
        )
        answer = self._call({
            "op": "export_fictionalized",
            "staff": staff,
            "feedback_id": feedback_id,
            "fictionalized": checked,
        })
        if set(answer) != {"outcome", "case"}:
            raise FeedbackUnavailable("answer")
        return validate_fictionalized_case_payload(
            answer["case"],
            expected_feedback_id=feedback_id,
            now=now_utc,
            source_expires_at=source_expires_at,
            source_texts=source_texts,
            source_account_digest=source_account_digest,
            source_consent_verified=source_consent_verified,
        )

    def export_badcase(self, staff: str, feedback_id: str, failure_tag: str) -> dict:
        if not FEEDBACK_ID_RE.fullmatch(feedback_id) or failure_tag not in FAILURE_TAGS:
            raise ValueError("invalid export args")
        _require_redactor()
        raise FeedbackExportRejected("legacy_raw_export_disabled")

    def cleanup_expired(self, staff: str) -> dict[str, Any]:
        answer = self._call({"op": "cleanup_expired", "staff": staff})
        expected = {"outcome", "review_retention_max_days", "expired_count", "expired_refs", "cleanup_mode"}
        if set(answer) != expected or type(answer["expired_count"]) is not int or type(answer["expired_refs"]) is not list:
            raise FeedbackUnavailable("answer")
        return {
            "review_retention_max_days": REVIEW_RETENTION_MAX_DAYS,
            "expired_count": answer["expired_count"],
            "expired_refs": [str(r) for r in answer["expired_refs"][:100] if FEEDBACK_ID_RE.fullmatch(str(r))],
            "cleanup_mode": str(answer["cleanup_mode"])[:32],
        }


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
