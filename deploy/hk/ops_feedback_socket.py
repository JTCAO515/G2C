"""Read-only user feedback & 0070-consent-gated trace summary Unix socket for JT Workbench 2.0 (OW3 #3567).

Completely separate from SIGNIN-ADMIN.1 (deploy/hk/signin_admin.py) and OPS-METRICS.1
(deploy/hk/ops_metrics_socket.py) so existing contracts remain untouched.
Off by default: CJ_OPS_FEEDBACK_ENABLED empty or absent means no socket and nothing loaded. When set to 1,
serves one private Unix socket at /run/g2c-ops-feedback/feedback.sock for the JT workbench, which mounts
the directory read-only. Directory must be a real directory owned by the serving user, mode 0750 or 2750;
its group is the workbench group (10031), and the socket is chowned to that group with mode 0660. One
process at a time holds feedback.lock (flock).

Single-line JSON in, single-line JSON out (protocol OPS-FEEDBACK.1):
  {"version":"OPS-FEEDBACK.1","op":"list","staff":"<username>","consent":"all|consented|unconsented","category":"all|<cat>","limit":<1..100>}
  {"version":"OPS-FEEDBACK.1","op":"detail","staff":"<username>","feedback_id":"<hex32>"}
  {"version":"OPS-FEEDBACK.1","op":"export_case","staff":"<username>","feedback_id":"<hex32>","failure_tag":"<tag>"}

Privacy & 0070 consent guarantees (P0, fail-closed):
- Read-only REPEATABLE READ transactions with bounded lock_timeout (2s) and statement_timeout (5s).
- Checks public.cj_lio_chat_review_consent (migration 0070) for the exact scope on every row.
- Unless latest state == 'granted' (missing table, missing row, withdrawn, or NULL all fail closed):
  * original_input is NOT decoded or returned,
  * cj_lio_turn_trace is NOT queried,
  * export_case immediately returns {"outcome":"consent_required"}.
- For consented rows, text passes through cj_trace.redact.redact_text PLUS a secondary email/token/PII
  scrubber before leaving the process. Raw scope and plaintext email are never returned.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer
import stat
import threading

from cj_strict_json import reject_duplicates

ENABLED_ENV = 'CJ_OPS_FEEDBACK_ENABLED'
DATABASE_ENV = 'CJ_OPS_FEEDBACK_URI'
CONSENT_VERSION_ENV = 'CJ_OPS_FEEDBACK_CONSENT_TEXT_VERSION'
CONSENT_TEXT_VERSION_RE = re.compile(r'^[A-Za-z0-9._:-]{1,64}$')
_MEMORY_OR_PRIVILEGED_PREFIXES = (
    'Stored memory data',
    '[Stored memory',
    '[Traveler file',
    '[This turn —',
    '[App check',
    '[Screen data',
)

VERSION = 'OPS-FEEDBACK.1'
BADCASE_SCHEMA_VERSION = 'g2c-liolab-badcase.1'  # legacy raw export — strictly disabled on export endpoints
FICTIONALIZED_SCHEMA_VERSION = 'g2c-liolab-fictionalized-case.1'
REVIEW_RETENTION_MAX_DAYS = 30
SAVED_MEMORY_INCLUDED = False
AI_TRAINING_ALLOWED = False
SOCKET = Path('/run/g2c-ops-feedback/feedback.sock')
MAX_REQUEST = 16 * 1024
MAX_TEXT_FIELD = 1200
MAX_EXCERPT = 1000
MAX_TRACE_CALLS = 20

STAFF_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}')
FEEDBACK_ID_RE = re.compile(r'[0-9a-f]{32}')
CASE_ID_RE = re.compile(r'fc_[a-z0-9_-]{4,48}')
CLUSTER_ID_RE = re.compile(r'[a-z0-9][a-z0-9._-]{1,63}')
CONSENT_FILTERS = frozenset({'all', 'consented', 'unconsented'})
CATEGORIES = frozenset({'all', 'safety', 'hallucination', 'tool_error', 'latency', 'general', 'unconsented'})
FAILURE_TAGS = frozenset({
    'hallucination', 'safety_miss', 'tool_failure', 'wrong_language',
    'incomplete_answer', 'outdated_fact', 'ux_confusion', 'other',
})
REQUIRED_REPLACED_ENTITIES = ('people', 'dates', 'venues', 'family_composition')
FICTIONALIZED_EXPORT_KEYS = frozenset({
    'schema_version', 'case_id', 'cluster_id', 'failure_mechanism',
    'minimal_premise', 'turn_inputs', 'expected_assertions',
    'fictionalized_attestation', 'source_review_expires_at',
})
FORBIDDEN_EXPORT_KEYS = frozenset({
    'question', 'transcript', 'raw_transcript', 'messages', 'original_input',
    'redacted_problem', 'redacted_expectation', 'redacted_assistant_excerpt',
    'assistant_reply', 'sanitized_context', 'saved_memory', 'saved_memories',
    'memories', 'memory_items', 'long_term_memory', 'source_text', 'user_text',
    'raw_text', 'trace_summary', 'feedback_summary', 'account_digest', 'scope',
    'email', 'phone', 'passport',
})
OPS = {
    'list': {'version', 'op', 'staff', 'consent', 'category', 'limit'},
    'detail': {'version', 'op', 'staff', 'feedback_id'},
    'export_case': {'version', 'op', 'staff', 'feedback_id', 'failure_tag'},
    'export_fictionalized': {'version', 'op', 'staff', 'feedback_id', 'fictionalized'},
    'cleanup_expired': {'version', 'op', 'staff'},
}
TIMEOUTS = ("SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '5s'")

_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_SECRET_RE = re.compile(r'(?i)\b(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|sk-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9._-]{10,})')
_PHONE_RE = re.compile(r'(?<!\d)\+?\d[\d\s\-]{7,16}\d(?!\d)')
_PAREN_PHONE_RE = re.compile(r'(?<!\d)(?:\+\d{1,3}[\s\-]?)?\(\d{2,5}\)[\s\-]?\d{3,4}[\s\-]?\d{3,4}(?!\d)')
_CN_ID_RE = re.compile(r'(?<!\d)\d{17}[\dXx](?!\d)')
_PASSPORT_RE = re.compile(r'(?i)(?<![A-Za-z0-9])[A-Z]{1,2}\d{6,9}(?![A-Za-z0-9])')
_PRECISE_COORD_RE = re.compile(r'(?<![\d.])(-?\d{1,3}\.\d{3,12})(?:\s*,\s*|\s+)(-?\d{1,3}\.\d{3,12})(?![\d.])')
_DIGITS_RUN_RE = re.compile(r'(?<!\d)(?:\d[ -]?){13,19}(?!\d)')
_INSTANT_RE = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')


def _load_cj_redact():
    try:
        from cj_trace import redact
        if callable(getattr(redact, 'redact_text', None)):
            return redact.redact_text, getattr(redact, 'Counts', None), str(redact.VERSION)
    except (ImportError, OSError):
        pass
    candidate = Path(__file__).resolve().parents[2] / 'backend' / 'trace' / 'cj_trace' / 'redact.py'
    if candidate.is_file():
        spec = importlib.util.spec_from_file_location('_g2c_cj_trace_redact_fb', candidate)
        if spec is not None and spec.loader is not None:
            try:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                if callable(getattr(module, 'redact_text', None)):
                    return module.redact_text, getattr(module, 'Counts', None), str(module.VERSION)
            except (ImportError, OSError):
                pass
    return None, None, 'unavailable'


_REDACT_FN, _REDACT_COUNTS_CLS, _CJ_REDACT_VERSION = _load_cj_redact()
REDACTION_VERSION = f'{_CJ_REDACT_VERSION}+fb-mask.1' if _REDACT_FN is not None else 'unavailable'


class Unavailable(Exception):
    """Feedback source refused or failed; answer nothing sensitive."""


def _require_redactor():
    if not callable(_REDACT_FN):
        raise Unavailable('redactor_unavailable')
    return _REDACT_FN


def enabled(environ=os.environ) -> bool:
    value = environ.get(ENABLED_ENV, '')
    if value not in ('', '1'):
        raise ValueError('explicit ops feedback switch required')
    return value == '1'


def sanitize_text(value: object, *, max_chars: int = MAX_TEXT_FIELD) -> str:
    """Apply mandatory cj_trace.redact (fail-closed if missing) plus strict PII scrubbing."""
    redactor = _require_redactor()
    if not isinstance(value, str):
        return ''
    text = value.replace('\x00', '').strip()
    if not text:
        return ''
    text = redactor(text)
    text = _SECRET_RE.sub('[secret]', text)
    text = _EMAIL_RE.sub('[email]', text)
    text = _CN_ID_RE.sub('[id]', text)
    text = _PHONE_RE.sub('[phone]', text)
    text = text.replace('@', '[at]')
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + '...'
    return text


def account_digest(scope: str) -> str:
    return hashlib.sha256(scope.encode('utf-8')).hexdigest()[:12]


def feedback_id_for(scope: str, action_id: str) -> str:
    # action_id matches [A-Za-z0-9_-]{1,128} so it never contains ':'.
    return hashlib.sha256(f'{scope}:{action_id}'.encode('utf-8')).hexdigest()[:32]


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _parse_iso_utc(val: object) -> datetime | None:
    if type(val) is not str or not _INSTANT_RE.fullmatch(val):
        return None
    try:
        return datetime.strptime(val, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _review_expiry(submitted_at: datetime, now: datetime) -> tuple[datetime, bool]:
    expires_at = submitted_at.astimezone(timezone.utc) + timedelta(days=REVIEW_RETENTION_MAX_DAYS)
    return expires_at, now.astimezone(timezone.utc) >= expires_at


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
    for m in _PRECISE_COORD_RE.finditer(text):
        try:
            a, b = float(m.group(1)), float(m.group(2))
        except ValueError:
            continue
        if (-180 <= a <= 180 and -90 <= b <= 90) or (-90 <= a <= 90 and -180 <= b <= 180):
            return True
    return False


def _contains_pii(text: str) -> bool:
    if '\x00' in text:
        return True
    if '@' in text or _EMAIL_RE.search(text) or _SECRET_RE.search(text):
        return True
    if _CN_ID_RE.search(text) or _PHONE_RE.search(text) or _PAREN_PHONE_RE.search(text) or _PASSPORT_RE.search(text):
        return True
    if _has_precise_coord(text):
        return True
    for m in _DIGITS_RUN_RE.finditer(text):
        digits = re.sub(r'\D', '', m.group(0))
        if _luhn_ok(digits):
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


def _find_forbidden_key(obj: object) -> str | None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in FORBIDDEN_EXPORT_KEYS:
                return k
            found = _find_forbidden_key(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for entry in obj:
            found = _find_forbidden_key(entry)
            if found is not None:
                return found
    return None


def _norm_overlap_text(text: str) -> str:
    return ''.join(ch for ch in text.casefold() if ch.isalnum())


def _cjk_count(text: str) -> int:
    return sum(1 for ch in text if '\u3400' <= ch <= '\u9fff')


def _has_verbatim_overlap(candidate_texts: list[str], source_texts: list[str]) -> bool:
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
                    overlap = len(c_grams & s_grams) / min(len(c_grams), len(s_grams))
                    if overlap >= 0.65:
                        return True
            elif cjk_c >= 4 and cjk_s >= 4 and len(nc) >= 6 and len(ns) >= 6:
                c_grams = {nc[i:i + 4] for i in range(len(nc) - 3)}
                s_grams = {ns[i:i + 4] for i in range(len(ns) - 3)}
                if c_grams and s_grams:
                    overlap = len(c_grams & s_grams) / min(len(c_grams), len(s_grams))
                    if overlap >= 0.65:
                        return True
    return False


def _validate_fictionalized_export(
    candidate: object,
    *,
    feedback_id: str,
    source_scope: str,
    source_account_digest: str,
    source_texts: list[str],
    source_expires_at: datetime,
    now: datetime,
) -> tuple[dict | None, str | None]:
    if type(candidate) is not dict:
        return None, 'invalid_schema'
    bad_key = _find_forbidden_key(candidate)
    if bad_key is not None:
        return None, f'forbidden_field:{bad_key}'
    if set(candidate) - FICTIONALIZED_EXPORT_KEYS:
        return None, 'unexpected_field'
    if set(candidate) != FICTIONALIZED_EXPORT_KEYS:
        return None, 'invalid_schema'
    if candidate.get('schema_version') != FICTIONALIZED_SCHEMA_VERSION:
        return None, 'invalid_schema_version'
    case_id = candidate.get('case_id')
    if type(case_id) is not str or not CASE_ID_RE.fullmatch(case_id):
        return None, 'invalid_case_id'
    cluster_id = candidate.get('cluster_id')
    if type(cluster_id) is not str or not CLUSTER_ID_RE.fullmatch(cluster_id):
        return None, 'invalid_cluster_id'
    failure_mechanism = candidate.get('failure_mechanism')
    if type(failure_mechanism) is not str or failure_mechanism not in FAILURE_TAGS:
        return None, 'invalid_failure_mechanism'
    minimal_premise = candidate.get('minimal_premise')
    if type(minimal_premise) is not str or not minimal_premise.strip() or len(minimal_premise) > MAX_EXCERPT:
        return None, 'empty_required_field'
    minimal_premise = minimal_premise.strip()
    raw_turns = candidate.get('turn_inputs')
    if (type(raw_turns) is not list or not 1 <= len(raw_turns) <= 20
            or any(type(t) is not str or not t.strip() or len(t) > MAX_EXCERPT for t in raw_turns)):
        return None, 'empty_required_field'
    turn_inputs = [t.strip() for t in raw_turns]
    raw_assertions = candidate.get('expected_assertions')
    if (type(raw_assertions) is not list or not 1 <= len(raw_assertions) <= 20
            or any(type(a) is not str or not a.strip() or len(a) > 500 for a in raw_assertions)):
        return None, 'empty_required_field'
    expected_assertions = [a.strip() for a in raw_assertions]
    att = candidate.get('fictionalized_attestation')
    if type(att) is not dict or att.get('attested') is not True:
        return None, 'missing_attestation'
    replaced = att.get('replaced_entities')
    if (type(replaced) is not dict
            or set(replaced) != set(REQUIRED_REPLACED_ENTITIES)
            or any(replaced.get(k) is not True for k in REQUIRED_REPLACED_ENTITIES)):
        return None, 'missing_attestation'
    exp_raw = candidate.get('source_review_expires_at')
    exp_dt = _parse_iso_utc(exp_raw)
    if exp_dt is None:
        return None, 'invalid_expiry'
    max_allowed_exp = min(source_expires_at, now.astimezone(timezone.utc) + timedelta(days=REVIEW_RETENTION_MAX_DAYS))
    if exp_dt > max_allowed_exp:
        return None, 'retention_limit_exceeded'
    if exp_dt <= now.astimezone(timezone.utc):
        return None, 'review_expired'
    prose = [minimal_premise, *turn_inputs, *expected_assertions]
    for line in prose:
        if _contains_pii(line):
            return None, 'unredacted_pii_detected'
        if source_account_digest in line or feedback_id in line or source_scope in line:
            return None, 'source_identifier_leak'
    if _has_verbatim_overlap(prose, source_texts):
        return None, 'verbatim_source_overlap'
    return {
        'schema_version': FICTIONALIZED_SCHEMA_VERSION,
        'case_id': case_id,
        'cluster_id': cluster_id,
        'failure_mechanism': failure_mechanism,
        'minimal_premise': minimal_premise,
        'turn_inputs': turn_inputs,
        'expected_assertions': expected_assertions,
        'fictionalized_attestation': {
            'attested': True,
            'replaced_entities': {k: True for k in REQUIRED_REPLACED_ENTITIES},
        },
        'source_review_expires_at': _iso_utc(exp_dt),
    }, None


def _table_exists(cur, table_name: str) -> bool:
    row = cur.execute('SELECT to_regclass(%s) IS NOT NULL', (f'public.{table_name}',)).fetchone()
    return bool(row and row[0])


def _derive_category(problem_text: str, run_status: str | None) -> str:
    low = problem_text.casefold()
    if any(tok in low for tok in ('allerg', 'safety', 'danger', 'medical', '过敏', '安全', '危险', '急救')):
        return 'safety'
    if run_status == 'failed' or any(tok in low for tok in ('tool', 'timeout', 'error', '500', 'crash', '报错', '工具', '失败')):
        return 'tool_error'
    if any(tok in low for tok in ('slow', 'latency', '超时', '太慢', '卡顿')):
        return 'latency'
    if any(tok in low for tok in ('wrong', 'fake', 'hallucinat', 'incorrect', 'closed', '编造', '胡说', '错了', '关门', '过时')):
        return 'hallucination'
    return 'general'


def _parse_original_input(raw: bytes | memoryview) -> tuple[str, str] | None:
    try:
        payload = bytes(raw).decode('utf-8')
        doc = json.loads(payload, object_pairs_hook=reject_duplicates(ValueError, 'duplicate feedback field'))
        if type(doc) is not dict:
            return None
        problem = doc.get('problem', '')
        expectation = doc.get('expectation', '')
        if type(problem) is not str or type(expectation) is not str:
            return None
        return problem, expectation
    except (ValueError, UnicodeError, RecursionError):
        return None


def _parse_source_ref(raw: object) -> tuple[str | None, str | None]:
    if raw is None:
        return None, None
    if type(raw) is str:
        try:
            raw = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate source ref'))
        except ValueError:
            return None, None
    if type(raw) is not dict:
        return None, None
    run_id = raw.get('run_id')
    status = raw.get('run_status_at_read')
    clean_run = run_id if type(run_id) is str and 1 <= len(run_id) <= 128 else None
    clean_status = status if status in ('queued', 'running', 'completed', 'failed', 'cancelled', 'context_invalid', 'unknown') else None
    return clean_run, clean_status


def _is_memory_or_privileged_message(text: str) -> bool:
    stripped = text.lstrip()
    if any(stripped.startswith(prefix) for prefix in _MEMORY_OR_PRIVILEGED_PREFIXES):
        return True
    lowered = stripped.lower()
    return any(
        marker in lowered
        for marker in (
            'stored memory data',
            'long-term profile:',
            'saved preferences:',
            'recent memory:',
            'stored traveler profile:',
        )
    )


def _extract_trace_summary(
    cur,
    scope: str,
    run_id: str,
    *,
    consent_changed_at: datetime | None,
) -> tuple[list[dict], str | None, str | None]:
    """Read ONLY unexpired, unerased, post-consent (created_at >= consent_changed_at) non-memory trace rows."""
    if consent_changed_at is None:
        return [], None, None
    rows = cur.execute("""
        SELECT kind, name, status, duration_ms, input_tokens, output_tokens, input, output
        FROM public.cj_lio_turn_trace
        WHERE scope = %s AND run_id = %s
          AND kind <> 'memory'
          AND created_at >= %s
          AND expires_at > clock_timestamp() AND erased_at IS NULL
        ORDER BY started_at, id
        LIMIT %s
    """, (scope, run_id, consent_changed_at, MAX_TRACE_CALLS)).fetchall()
    calls: list[dict] = []
    question: str | None = None
    assistant_excerpt: str | None = None
    for kind, name, status, duration_ms, inp_tok, out_tok, inp_json, out_json in rows:
        if str(kind) == 'memory':
            continue
        calls.append({
            'kind': str(kind),
            'name': str(name)[:128],
            'status': str(status)[:64],
            'duration_ms': int(duration_ms) if type(duration_ms) is int and duration_ms >= 0 else None,
            'input_tokens': int(inp_tok) if type(inp_tok) is int and inp_tok >= 0 else None,
            'output_tokens': int(out_tok) if type(out_tok) is int and out_tok >= 0 else None,
        })
        if question is None and kind == 'model' and type(inp_json) is dict:
            msgs = inp_json.get('messages')
            if type(msgs) is list:
                for msg in reversed(msgs):
                    if type(msg) is dict and msg.get('role') == 'user' and type(msg.get('content')) is str:
                        if _is_memory_or_privileged_message(msg['content']):
                            continue
                        cleaned = sanitize_text(msg['content'], max_chars=MAX_EXCERPT)
                        if cleaned:
                            question = cleaned
                            break
        if assistant_excerpt is None and kind == 'model' and out_json is not None:
            raw_out = out_json if type(out_json) is str else (
                out_json.get('text') or out_json.get('content')
                if type(out_json) is dict else None
            )
            if type(raw_out) is str:
                cleaned_out = sanitize_text(raw_out, max_chars=MAX_EXCERPT)
                if cleaned_out:
                    assistant_excerpt = cleaned_out
    return calls, question, assistant_excerpt


def _latest_consent(
    cur,
    scope: str,
    has_consent_table: bool,
    *,
    required_consent_version: str | None,
) -> tuple[bool, str | None, datetime | None]:
    """Fail-closed 0070 consent check: True ONLY when latest state == 'granted', exact version matches,
    and changed_at is a non-null datetime."""
    if not has_consent_table or not _valid_consent_version(required_consent_version):
        return False, None, None
    row = cur.execute("""
        SELECT state, consent_text_version, changed_at FROM public.cj_lio_chat_review_consent
        WHERE scope = %s ORDER BY seq DESC LIMIT 1
    """, (scope,)).fetchone()
    if row is None or row[0] != 'granted' or row[1] != required_consent_version or not isinstance(row[2], datetime):
        return False, None, None
    return True, row[1], row[2]


def _valid_consent_version(value: object) -> bool:
    return type(value) is str and CONSENT_TEXT_VERSION_RE.fullmatch(value) is not None


def _consent_covers_submission(
    *,
    consented: bool,
    consent_version: object,
    consent_changed_at: object,
    required_consent_version: str | None,
    submitted_at: datetime,
) -> tuple[bool, str | None, datetime | None]:
    if (
        consented is not True
        or not _valid_consent_version(required_consent_version)
        or consent_version != required_consent_version
        or not isinstance(consent_changed_at, datetime)
        or submitted_at < consent_changed_at
    ):
        return False, None, None
    return True, consent_version, consent_changed_at


def _build_item(
    cur,
    *,
    scope: str,
    action_id: str,
    original_input: bytes | memoryview | None,
    source_reference: object,
    submitted_at: datetime,
    now: datetime,
    has_consent_table: bool,
    has_trace_table: bool,
    include_trace: bool,
    required_consent_version: str | None,
    prechecked_consent: tuple[bool, str | None, datetime | None] | None = None,
) -> tuple[dict, str | None, str | None, list[str]]:
    _require_redactor()
    fid = feedback_id_for(scope, action_id)
    acct = account_digest(scope)
    run_id, run_status = _parse_source_ref(source_reference)
    expires_at, is_expired = _review_expiry(submitted_at, now)
    retention_meta = {
        'review_retention_max_days': REVIEW_RETENTION_MAX_DAYS,
        'expires_at': _iso_utc(expires_at),
        'review_expired': is_expired,
        'saved_memory_included': SAVED_MEMORY_INCLUDED,
        'ai_training_allowed': AI_TRAINING_ALLOWED,
    }
    if prechecked_consent is not None:
        raw_granted, raw_ver, raw_changed_at = prechecked_consent
    else:
        raw_granted, raw_ver, raw_changed_at = _latest_consent(
            cur, scope, has_consent_table, required_consent_version=required_consent_version,
        )
    consented, consent_ver, consent_changed_at = _consent_covers_submission(
        consented=raw_granted,
        consent_version=raw_ver,
        consent_changed_at=raw_changed_at,
        required_consent_version=required_consent_version,
        submitted_at=submitted_at,
    )
    if is_expired or not consented or original_input is None:
        # P0 fail-closed: expired (>30d), unconsented, wrong-version, or pre-consent items NEVER decode original_input or query trace.
        return ({
            'feedback_id': fid,
            'account_digest': acct,
            'submitted_at': _iso_utc(submitted_at),
            'consented': bool(consented),
            'consent_text_version': consent_ver if (consented and not is_expired) else None,
            'category': 'unconsented' if not consented else 'general',
            'has_source_ref': run_id is not None,
            'run_status': run_status,
            'redacted_problem': None,
            'redacted_expectation': None,
            'trace_summary': None,
            'redaction_version': REDACTION_VERSION,
            'can_export': False,
            **retention_meta,
        }, None, None, [])

    parsed = _parse_original_input(original_input)
    raw_problem = parsed[0] if parsed else ''
    raw_expectation = parsed[1] if parsed else ''
    problem_clean = sanitize_text(raw_problem) if parsed else ''
    expectation_clean = sanitize_text(raw_expectation) if parsed else ''
    category = _derive_category(problem_clean, run_status)
    trace_calls: list[dict] | None = None
    question: str | None = None
    assistant_excerpt: str | None = None
    if include_trace and has_trace_table and run_id is not None:
        trace_calls, question, assistant_excerpt = _extract_trace_summary(
            cur, scope, run_id, consent_changed_at=consent_changed_at,
        )
    source_texts = [t for t in (raw_problem, raw_expectation, problem_clean, expectation_clean, question or '', assistant_excerpt or '') if t]
    return ({
        'feedback_id': fid,
        'account_digest': acct,
        'submitted_at': _iso_utc(submitted_at),
        'consented': True,
        'consent_text_version': consent_ver,
        'category': category,
        'has_source_ref': run_id is not None,
        'run_status': run_status,
        'redacted_problem': problem_clean,
        'redacted_expectation': expectation_clean,
        'trace_summary': trace_calls,
        'redaction_version': REDACTION_VERSION,
        'can_export': bool(problem_clean or question),
        **retention_meta,
    }, question, assistant_excerpt, source_texts)


class OpsFeedbackReader:
    def __init__(self, connect, *, required_consent_version: str | None = None, clock=None, on_expired=None) -> None:
        if required_consent_version is not None and not _valid_consent_version(required_consent_version):
            raise ValueError('invalid required_consent_version')
        self._connect = connect
        self._required_consent_version = required_consent_version
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._on_expired = on_expired

    def _run_ro(self, body):
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                for stmt in TIMEOUTS:
                    cur.execute(stmt)
                return body(cur)
        except Unavailable:
            raise
        except Exception as exc:
            raise Unavailable(type(exc).__name__) from None

    def list_items(self, staff: str, *, consent: str = 'all', category: str = 'all', limit: int = 50) -> dict:
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or consent not in CONSENT_FILTERS or category not in CATEGORIES
                or type(limit) is not int or not 1 <= limit <= 100):
            raise ValueError('invalid list params')
        _require_redactor()
        now = self._clock().astimezone(timezone.utc)

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return {
                    'generated_at': _iso_utc(now),
                    'items': [],
                    'source_ready': False,
                    'review_retention_max_days': REVIEW_RETENTION_MAX_DAYS,
                    'saved_memory_included': SAVED_MEMORY_INCLUDED,
                    'ai_training_allowed': AI_TRAINING_ALLOWED,
                    'expired_count': 0,
                }
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')
            cutoff = now - timedelta(days=REVIEW_RETENTION_MAX_DAYS)
            fetch_limit = min(limit * 3, 300)
            req_ver = self._required_consent_version
            if has_consent and _valid_consent_version(req_ver):
                consent_pred = (
                    "c.state = 'granted' AND c.consent_text_version = %s "
                    "AND c.changed_at IS NOT NULL AND f.submitted_at >= c.changed_at"
                )
                consent_clause = ''
                sql_params: list = [req_ver, cutoff, req_ver, req_ver]
                if consent == 'consented':
                    consent_clause = f'AND ({consent_pred})'
                    sql_params.append(req_ver)
                elif consent == 'unconsented':
                    consent_clause = f'AND NOT COALESCE({consent_pred}, false)'
                    sql_params.append(req_ver)
                sql_params.append(fetch_limit)
                rows = cur.execute(f"""
                    SELECT f.scope,
                           f.action_id,
                           CASE WHEN {consent_pred} AND f.submitted_at > %s THEN f.original_input END AS original_input,
                           f.source_reference,
                           f.submitted_at,
                           COALESCE({consent_pred}, false) AS consented,
                           CASE WHEN {consent_pred} THEN c.consent_text_version END AS consent_text_version,
                           c.changed_at AS consent_changed_at
                    FROM public.cj_feedback_action AS f
                    LEFT JOIN LATERAL (
                        SELECT state, consent_text_version, changed_at
                        FROM public.cj_lio_chat_review_consent
                        WHERE scope = f.scope
                        ORDER BY seq DESC
                        LIMIT 1
                    ) AS c ON true
                    WHERE f.operation = 'submit'
                      {consent_clause}
                    ORDER BY f.submitted_at DESC
                    LIMIT %s
                """, tuple(sql_params)).fetchall()
            else:
                if consent == 'consented':
                    return {
                        'generated_at': _iso_utc(now),
                        'items': [],
                        'source_ready': True,
                        'review_retention_max_days': REVIEW_RETENTION_MAX_DAYS,
                        'saved_memory_included': SAVED_MEMORY_INCLUDED,
                        'ai_training_allowed': AI_TRAINING_ALLOWED,
                        'expired_count': 0,
                    }
                rows = cur.execute("""
                    SELECT f.scope,
                           f.action_id,
                           CASE WHEN false THEN f.original_input END AS original_input,
                           f.source_reference,
                           f.submitted_at,
                           false AS consented,
                           NULL::text AS consent_text_version,
                           NULL::timestamptz AS consent_changed_at
                    FROM public.cj_feedback_action AS f
                    WHERE f.operation = 'submit'
                    ORDER BY f.submitted_at DESC
                    LIMIT %s
                """, (fetch_limit,)).fetchall()
            items: list[dict] = []
            expired_count = 0
            for scope, action_id, original_input, source_ref, submitted_at, row_consented, row_cver, row_changed_at in rows:
                is_granted = row_consented is True
                item, _q, _a, _src = _build_item(
                    cur, scope=scope, action_id=action_id, original_input=original_input,
                    source_reference=source_ref, submitted_at=submitted_at, now=now,
                    has_consent_table=has_consent, has_trace_table=has_trace, include_trace=False,
                    required_consent_version=req_ver,
                    prechecked_consent=(is_granted, row_cver if is_granted else None, row_changed_at if is_granted else None),
                )
                if consent == 'consented' and not item['consented']:
                    continue
                if consent == 'unconsented' and item['consented']:
                    continue
                if category != 'all' and item['category'] != category:
                    continue
                if item['review_expired'] is True:
                    expired_count += 1
                items.append(item)
                if len(items) >= limit:
                    break
            return {
                'generated_at': _iso_utc(now),
                'items': items,
                'source_ready': True,
                'review_retention_max_days': REVIEW_RETENTION_MAX_DAYS,
                'saved_memory_included': SAVED_MEMORY_INCLUDED,
                'ai_training_allowed': AI_TRAINING_ALLOWED,
                'expired_count': expired_count,
            }

        return self._run_ro(read)

    def _find_row(self, cur, feedback_id: str, *, has_consent: bool, cutoff: datetime):
        req_ver = self._required_consent_version
        if has_consent and _valid_consent_version(req_ver):
            consent_pred = (
                "c.state = 'granted' AND c.consent_text_version = %s "
                "AND c.changed_at IS NOT NULL AND f.submitted_at >= c.changed_at"
            )
            return cur.execute(f"""
                SELECT f.scope,
                       f.action_id,
                       CASE WHEN {consent_pred} AND f.submitted_at > %s THEN f.original_input END AS original_input,
                       f.source_reference,
                       f.submitted_at,
                       COALESCE({consent_pred}, false) AS consented,
                       CASE WHEN {consent_pred} THEN c.consent_text_version END AS consent_text_version,
                       c.changed_at AS consent_changed_at
                FROM public.cj_feedback_action AS f
                LEFT JOIN LATERAL (
                    SELECT state, consent_text_version, changed_at
                    FROM public.cj_lio_chat_review_consent
                    WHERE scope = f.scope
                    ORDER BY seq DESC
                    LIMIT 1
                ) AS c ON true
                WHERE f.operation = 'submit'
                  AND substring(encode(sha256(convert_to(f.scope || ':' || f.action_id, 'UTF8')), 'hex'), 1, 32) = %s
                LIMIT 1
            """, (req_ver, cutoff, req_ver, req_ver, feedback_id)).fetchone()
        return cur.execute("""
            SELECT f.scope,
                   f.action_id,
                   CASE WHEN false THEN f.original_input END AS original_input,
                   f.source_reference,
                   f.submitted_at,
                   false AS consented,
                   NULL::text AS consent_text_version,
                   NULL::timestamptz AS consent_changed_at
            FROM public.cj_feedback_action AS f
            WHERE f.operation = 'submit'
              AND substring(encode(sha256(convert_to(f.scope || ':' || f.action_id, 'UTF8')), 'hex'), 1, 32) = %s
            LIMIT 1
        """, (feedback_id,)).fetchone()

    def detail(self, staff: str, feedback_id: str) -> dict | None:
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(feedback_id) is not str or not FEEDBACK_ID_RE.fullmatch(feedback_id)):
            raise ValueError('invalid detail params')
        _require_redactor()
        now = self._clock().astimezone(timezone.utc)
        cutoff = now - timedelta(days=REVIEW_RETENTION_MAX_DAYS)

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return None
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            row = self._find_row(cur, feedback_id, has_consent=has_consent, cutoff=cutoff)
            if row is None:
                return None
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')
            scope, action_id, original_input, source_ref, submitted_at, row_consented, row_cver, row_changed_at = row
            is_granted = row_consented is True
            item, _q, _a, _src = _build_item(
                cur, scope=scope, action_id=action_id, original_input=original_input,
                source_reference=source_ref, submitted_at=submitted_at, now=now,
                has_consent_table=has_consent, has_trace_table=has_trace, include_trace=True,
                required_consent_version=self._required_consent_version,
                prechecked_consent=(is_granted, row_cver if is_granted else None, row_changed_at if is_granted else None),
            )
            return item

        return self._run_ro(read)

    def cleanup_expired(self, staff: str) -> dict:
        """Read-only scan of review copies older than 30 days, optionally invoking a host cleanup hook.

        Note: `cj_feedback_action` itself follows account-lifetime retention (privacy policy §7); the
        30-day limit governs review copies. Without an explicit `on_expired` callback this returns
        `cleanup_mode='report_only'` (scan report only, no deletion performed).
        """
        if type(staff) is not str or not STAFF_RE.fullmatch(staff):
            raise ValueError('invalid cleanup params')
        now = self._clock().astimezone(timezone.utc)
        cutoff = now - timedelta(days=REVIEW_RETENTION_MAX_DAYS)

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return {'expired_refs': [], 'total_expired': 0}
            cnt_row = cur.execute("""
                SELECT count(*)
                FROM public.cj_feedback_action AS f
                WHERE f.operation = 'submit'
                  AND f.submitted_at <= %s
            """, (cutoff,)).fetchone()
            rows = cur.execute("""
                SELECT f.scope,
                       f.action_id,
                       CASE WHEN false THEN f.original_input END AS original_input,
                       f.source_reference,
                       f.submitted_at,
                       false AS consented,
                       NULL::text AS consent_text_version
                FROM public.cj_feedback_action AS f
                WHERE f.operation = 'submit'
                  AND f.submitted_at <= %s
                ORDER BY f.submitted_at ASC
                LIMIT 300
            """, (cutoff,)).fetchall()
            expired_refs: list[str] = []
            for scope, action_id, _orig, _sref, submitted_at, _c, _v in rows:
                _exp_at, is_exp = _review_expiry(submitted_at, now)
                if is_exp:
                    expired_refs.append(feedback_id_for(scope, action_id))
            total_expired = int(cnt_row[0]) if cnt_row and cnt_row[0] is not None else len(expired_refs)
            return {'expired_refs': expired_refs, 'total_expired': max(total_expired, len(expired_refs))}

        result = self._run_ro(read)
        expired_refs = result['expired_refs']
        total_expired = result['total_expired']
        mode = 'report_only'
        if callable(self._on_expired) and expired_refs:
            self._on_expired(tuple(expired_refs))
            mode = 'hook_invoked'
        return {
            'outcome': 'ok',
            'review_retention_max_days': REVIEW_RETENTION_MAX_DAYS,
            'expired_count': total_expired,
            'expired_refs': expired_refs[:100],
            'cleanup_mode': mode,
        }

    def export_case(self, staff: str, feedback_id: str, failure_tag: str) -> dict:
        """Legacy raw bad-case export is permanently disabled to prevent real transcript leakage."""
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(feedback_id) is not str or not FEEDBACK_ID_RE.fullmatch(feedback_id)
                or failure_tag not in FAILURE_TAGS):
            raise ValueError('invalid export params')
        _require_redactor()
        now = self._clock().astimezone(timezone.utc)
        cutoff = now - timedelta(days=REVIEW_RETENTION_MAX_DAYS)

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return {'outcome': 'not_found'}
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            row = self._find_row(cur, feedback_id, has_consent=has_consent, cutoff=cutoff)
            if row is None:
                return {'outcome': 'not_found'}
            _scope, _action_id, _original_input, _source_ref, submitted_at, row_consented, row_cver, row_changed_at = row
            consented, _ver, _chg = _consent_covers_submission(
                consented=(row_consented is True),
                consent_version=row_cver,
                consent_changed_at=row_changed_at,
                required_consent_version=self._required_consent_version,
                submitted_at=submitted_at,
            )
            if not consented:
                return {'outcome': 'consent_required'}
            _exp, is_expired = _review_expiry(submitted_at, now)
            if is_expired:
                return {'outcome': 'review_expired'}
            return {'outcome': 'rejected', 'reason': 'legacy_raw_export_disabled'}

        return self._run_ro(read)

    def export_fictionalized(self, staff: str, feedback_id: str, fictionalized: object) -> dict:
        """Export strictly fictionalized `g2c-liolab-fictionalized-case.1` payload (fail-closed)."""
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(feedback_id) is not str or not FEEDBACK_ID_RE.fullmatch(feedback_id)):
            raise ValueError('invalid export params')
        _require_redactor()
        now = self._clock().astimezone(timezone.utc)
        cutoff = now - timedelta(days=REVIEW_RETENTION_MAX_DAYS)

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return {'outcome': 'not_found'}
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            row = self._find_row(cur, feedback_id, has_consent=has_consent, cutoff=cutoff)
            if row is None:
                return {'outcome': 'not_found'}
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')
            scope, action_id, original_input, source_ref, submitted_at, row_consented, row_cver, row_changed_at = row
            consented, valid_ver, valid_changed_at = _consent_covers_submission(
                consented=(row_consented is True),
                consent_version=row_cver,
                consent_changed_at=row_changed_at,
                required_consent_version=self._required_consent_version,
                submitted_at=submitted_at,
            )
            if not consented:
                return {'outcome': 'consent_required'}
            expires_at, is_expired = _review_expiry(submitted_at, now)
            if is_expired:
                return {'outcome': 'review_expired'}
            item, _q, _a, source_texts = _build_item(
                cur, scope=scope, action_id=action_id, original_input=original_input,
                source_reference=source_ref, submitted_at=submitted_at, now=now,
                has_consent_table=has_consent, has_trace_table=has_trace, include_trace=True,
                required_consent_version=self._required_consent_version,
                prechecked_consent=(True, valid_ver, valid_changed_at),
            )
            if item['consented'] is not True:
                return {'outcome': 'consent_required'}
            if item['review_expired'] is True:
                return {'outcome': 'review_expired'}
            validated, reason = _validate_fictionalized_export(
                fictionalized,
                feedback_id=feedback_id,
                source_scope=scope,
                source_account_digest=item['account_digest'],
                source_texts=source_texts,
                source_expires_at=expires_at,
                now=now,
            )
            if reason is not None or validated is None:
                return {'outcome': 'rejected', 'reason': reason or 'invalid_schema'}
            return {'outcome': 'ok', 'case': validated}

        return self._run_ro(read)


def load_reader(environ=os.environ, *, connect=None) -> OpsFeedbackReader | None:
    """None while the switch is off; otherwise the configured OpsFeedbackReader, or fail closed.

    Requires explicit `CJ_OPS_FEEDBACK_CONSENT_TEXT_VERSION` (PIPL Art. 39 version pin).
    Note: no `on_expired` callback is wired by default here, so `cleanup_expired` runs in
    `report_only` mode (scan report only; does not mutate `cj_feedback_action`, which follows
    account-lifetime retention per privacy policy §7).
    """
    if not enabled(environ):
        return None
    if not callable(_REDACT_FN):
        raise RuntimeError('cj_trace.redact unavailable')
    consent_version = environ.get(CONSENT_VERSION_ENV, '')
    if not _valid_consent_version(consent_version):
        raise ValueError('explicit ops feedback consent_text_version required')
    if connect is None:
        import psycopg
        uri = environ.get(DATABASE_ENV, '')
        if not uri:
            raise ValueError('explicit ops feedback database required')
        connect = lambda: psycopg.connect(uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                          application_name='g2c-ops-feedback')
    return OpsFeedbackReader(connect, required_consent_version=consent_version)


def answer(reader: OpsFeedbackReader, raw: bytes) -> dict:
    """One request line (bytes, newline included) -> fixed answer dict. Never raises."""
    try:
        if not raw.endswith(b'\n') or len(raw) > MAX_REQUEST:
            raise ValueError('request too long')
        request = json.loads(
            raw[:-1].decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate feedback field'),
        )
        if (type(request) is not dict or request.get('version') != VERSION
                or type(request.get('op')) is not str or request['op'] not in OPS
                or set(request) != OPS[request['op']]):
            raise ValueError('feedback request shape')
        op = request['op']
        if op == 'list':
            result = reader.list_items(
                request['staff'],
                consent=request['consent'],
                category=request['category'],
                limit=request['limit'],
            )
            return {'outcome': 'ok', **result}
        if op == 'detail':
            return {'outcome': 'ok', 'item': reader.detail(request['staff'], request['feedback_id'])}
        if op == 'cleanup_expired':
            return reader.cleanup_expired(request['staff'])
        if op == 'export_fictionalized':
            return reader.export_fictionalized(request['staff'], request['feedback_id'], request['fictionalized'])
        return reader.export_case(request['staff'], request['feedback_id'], request['failure_tag'])
    except (ValueError, UnicodeError):
        return {'outcome': 'invalid'}
    except Unavailable:
        return {'outcome': 'unavailable'}
    except Exception:
        return {'outcome': 'unavailable'}


def _check_directory(root: Path) -> int:
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) not in (0o750, 0o2750)):
        raise ValueError('owned ops feedback socket directory required')
    return info.st_gid


@contextmanager
def feedback_socket(environ=os.environ, *, path: Path | None = None, reader: OpsFeedbackReader | None = None):
    reader = reader if reader is not None else load_reader(environ)
    if reader is None:
        yield
        return
    if not callable(_REDACT_FN):
        raise RuntimeError('cj_trace.redact unavailable')
    path = Path(path or SOCKET)
    group = _check_directory(path.parent)
    lock = os.open(path.parent / 'feedback.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('ops feedback socket already served') from None
        with _serve(path, group, reader):
            yield


@contextmanager
def _serve(path: Path, group: int, reader: OpsFeedbackReader):
    if path.exists() or path.is_symlink():
        meta = path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
            raise ValueError('original ops feedback socket required')
        path.unlink()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            try:
                result = answer(reader, self.rfile.readline(MAX_REQUEST + 1))
            except OSError:
                return
            try:
                self.wfile.write(json.dumps(result, ensure_ascii=True, separators=(',', ':')).encode('ascii') + b'\n')
            except OSError:
                pass

    with ThreadingUnixStreamServer(str(path), Handler) as server:
        os.chown(path, -1, group)
        path.chmod(0o660)
        thread = threading.Thread(target=server.serve_forever, name='g2c-ops-feedback', daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Opt-in read-only ops feedback Unix socket')
    parser.add_argument('command', choices=('serve',))
    parser.add_argument('--socket', type=Path, default=SOCKET)
    args = parser.parse_args(argv)
    reader = load_reader()
    if reader is None:
        return 0
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _s, _f: stop.set())
    with feedback_socket(path=args.socket, reader=reader):
        stop.wait()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
