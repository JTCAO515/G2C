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
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
from socketserver import StreamRequestHandler, UnixStreamServer
import stat
import threading

from cj_strict_json import reject_duplicates

ENABLED_ENV = 'CJ_OPS_FEEDBACK_ENABLED'
DATABASE_ENV = 'CJ_OPS_FEEDBACK_URI'

VERSION = 'OPS-FEEDBACK.1'
BADCASE_SCHEMA_VERSION = 'g2c-liolab-badcase.1'
SOCKET = Path('/run/g2c-ops-feedback/feedback.sock')
MAX_REQUEST = 1024
MAX_TEXT_FIELD = 1200
MAX_EXCERPT = 1000
MAX_TRACE_CALLS = 20

STAFF_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}')
FEEDBACK_ID_RE = re.compile(r'[0-9a-f]{32}')
CONSENT_FILTERS = frozenset({'all', 'consented', 'unconsented'})
CATEGORIES = frozenset({'all', 'safety', 'hallucination', 'tool_error', 'latency', 'general', 'unconsented'})
FAILURE_TAGS = frozenset({
    'hallucination', 'safety_miss', 'tool_failure', 'wrong_language',
    'incomplete_answer', 'outdated_fact', 'ux_confusion', 'other',
})
OPS = {
    'list': {'version', 'op', 'staff', 'consent', 'category', 'limit'},
    'detail': {'version', 'op', 'staff', 'feedback_id'},
    'export_case': {'version', 'op', 'staff', 'feedback_id', 'failure_tag'},
}
TIMEOUTS = ("SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '5s'")

_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_SECRET_RE = re.compile(r'(?i)\b(?:bearer\s+[A-Za-z0-9._~+/=-]{8,}|sk-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9._-]{10,})')
_PHONE_RE = re.compile(r'(?<!\d)\+?\d[\d\s\-]{7,16}\d(?!\d)')
_CN_ID_RE = re.compile(r'(?<!\d)\d{17}[\dXx](?!\d)')


def _load_cj_redact():
    try:
        from cj_trace import redact
        if callable(getattr(redact, 'redact_text', None)):
            return redact.redact_text, str(redact.VERSION)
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
                    return module.redact_text, str(module.VERSION)
            except (ImportError, OSError):
                pass
    return None, 'unavailable'


_REDACT_FN, _CJ_REDACT_VERSION = _load_cj_redact()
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


def _extract_trace_summary(cur, scope: str, run_id: str) -> tuple[list[dict], str | None, str | None]:
    """Read ONLY unexpired, unerased redacted trace rows for a CONSENTED scope."""
    rows = cur.execute("""
        SELECT kind, name, status, duration_ms, input_tokens, output_tokens, input, output
        FROM public.cj_lio_turn_trace
        WHERE scope = %s AND run_id = %s
          AND expires_at > clock_timestamp() AND erased_at IS NULL
        ORDER BY started_at, id
        LIMIT %s
    """, (scope, run_id, MAX_TRACE_CALLS)).fetchall()
    calls: list[dict] = []
    question: str | None = None
    assistant_excerpt: str | None = None
    for kind, name, status, duration_ms, inp_tok, out_tok, inp_json, out_json in rows:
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


def _latest_consent(cur, scope: str, has_consent_table: bool) -> tuple[bool, str | None]:
    """Fail-closed 0070 consent check: True ONLY when the latest row has state == 'granted'."""
    if not has_consent_table:
        return False, None
    row = cur.execute("""
        SELECT state, consent_text_version FROM public.cj_lio_chat_review_consent
        WHERE scope = %s ORDER BY seq DESC LIMIT 1
    """, (scope,)).fetchone()
    if row is None or row[0] != 'granted':
        return False, None
    ver = row[1] if type(row[1]) is str and re.fullmatch(r'[A-Za-z0-9._:-]{1,64}', row[1]) else None
    return True, ver


def _build_item(
    cur,
    *,
    scope: str,
    action_id: str,
    original_input: bytes | memoryview | None,
    source_reference: object,
    submitted_at: datetime,
    has_consent_table: bool,
    has_trace_table: bool,
    include_trace: bool,
    prechecked_consent: tuple[bool, str | None] | None = None,
) -> tuple[dict, str | None, str | None]:
    _require_redactor()
    fid = feedback_id_for(scope, action_id)
    acct = account_digest(scope)
    run_id, run_status = _parse_source_ref(source_reference)
    if prechecked_consent is not None:
        consented, consent_ver = prechecked_consent
        if consented is not True:
            consented, consent_ver = False, None
        elif not (type(consent_ver) is str and re.fullmatch(r'[A-Za-z0-9._:-]{1,64}', consent_ver)):
            consent_ver = None
    else:
        consented, consent_ver = _latest_consent(cur, scope, has_consent_table)
    if not consented or original_input is None:
        # P0 fail-closed: do NOT decode original_input, do NOT query trace, return metadata only.
        return ({
            'feedback_id': fid,
            'account_digest': acct,
            'submitted_at': _iso_utc(submitted_at),
            'consented': False,
            'consent_text_version': None,
            'category': 'unconsented',
            'has_source_ref': run_id is not None,
            'run_status': run_status,
            'redacted_problem': None,
            'redacted_expectation': None,
            'trace_summary': None,
            'redaction_version': REDACTION_VERSION,
            'can_export': False,
        }, None, None)

    parsed = _parse_original_input(original_input)
    problem_clean = sanitize_text(parsed[0]) if parsed else ''
    expectation_clean = sanitize_text(parsed[1]) if parsed else ''
    category = _derive_category(problem_clean, run_status)
    trace_calls: list[dict] | None = None
    question: str | None = None
    assistant_excerpt: str | None = None
    if include_trace and has_trace_table and run_id is not None:
        trace_calls, question, assistant_excerpt = _extract_trace_summary(cur, scope, run_id)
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
    }, question, assistant_excerpt)


class OpsFeedbackReader:
    def __init__(self, connect, *, clock=None) -> None:
        self._connect = connect
        self._clock = clock or (lambda: datetime.now(timezone.utc))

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
                return {'generated_at': _iso_utc(now), 'items': [], 'source_ready': False}
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')
            fetch_limit = min(limit * 3, 300)
            if has_consent:
                consent_clause = ''
                if consent == 'consented':
                    consent_clause = "AND c.state = 'granted'"
                elif consent == 'unconsented':
                    consent_clause = "AND COALESCE(c.state = 'granted', false) = false"
                rows = cur.execute(f"""
                    SELECT f.scope,
                           f.action_id,
                           CASE WHEN c.state = 'granted' THEN f.original_input END AS original_input,
                           f.source_reference,
                           f.submitted_at,
                           COALESCE(c.state = 'granted', false) AS consented,
                           CASE WHEN c.state = 'granted' THEN c.consent_text_version END AS consent_text_version
                    FROM public.cj_feedback_action AS f
                    LEFT JOIN LATERAL (
                        SELECT state, consent_text_version
                        FROM public.cj_lio_chat_review_consent
                        WHERE scope = f.scope
                        ORDER BY seq DESC
                        LIMIT 1
                    ) AS c ON true
                    WHERE f.operation = 'submit'
                      {consent_clause}
                    ORDER BY f.submitted_at DESC
                    LIMIT %s
                """, (fetch_limit,)).fetchall()
            else:
                if consent == 'consented':
                    return {'generated_at': _iso_utc(now), 'items': [], 'source_ready': True}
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
                    ORDER BY f.submitted_at DESC
                    LIMIT %s
                """, (fetch_limit,)).fetchall()
            items: list[dict] = []
            for scope, action_id, original_input, source_ref, submitted_at, row_consented, row_cver in rows:
                is_granted = row_consented is True
                item, _q, _a = _build_item(
                    cur, scope=scope, action_id=action_id, original_input=original_input,
                    source_reference=source_ref, submitted_at=submitted_at,
                    has_consent_table=has_consent, has_trace_table=has_trace, include_trace=False,
                    prechecked_consent=(is_granted, row_cver if is_granted else None),
                )
                if consent == 'consented' and not item['consented']:
                    continue
                if consent == 'unconsented' and item['consented']:
                    continue
                if category != 'all' and item['category'] != category:
                    continue
                items.append(item)
                if len(items) >= limit:
                    break
            return {'generated_at': _iso_utc(now), 'items': items, 'source_ready': True}

        return self._run_ro(read)

    def _find_row(self, cur, feedback_id: str):
        return cur.execute("""
            SELECT scope, action_id, original_input, source_reference, submitted_at
            FROM public.cj_feedback_action
            WHERE operation = 'submit'
              AND substring(encode(sha256(convert_to(scope || ':' || action_id, 'UTF8')), 'hex'), 1, 32) = %s
            LIMIT 1
        """, (feedback_id,)).fetchone()

    def detail(self, staff: str, feedback_id: str) -> dict | None:
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(feedback_id) is not str or not FEEDBACK_ID_RE.fullmatch(feedback_id)):
            raise ValueError('invalid detail params')
        _require_redactor()

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return None
            row = self._find_row(cur, feedback_id)
            if row is None:
                return None
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')
            scope, action_id, original_input, source_ref, submitted_at = row
            item, _q, _a = _build_item(
                cur, scope=scope, action_id=action_id, original_input=original_input,
                source_reference=source_ref, submitted_at=submitted_at,
                has_consent_table=has_consent, has_trace_table=has_trace, include_trace=True,
            )
            return item

        return self._run_ro(read)

    def export_case(self, staff: str, feedback_id: str, failure_tag: str) -> dict:
        if (type(staff) is not str or not STAFF_RE.fullmatch(staff)
                or type(feedback_id) is not str or not FEEDBACK_ID_RE.fullmatch(feedback_id)
                or failure_tag not in FAILURE_TAGS):
            raise ValueError('invalid export params')
        _require_redactor()
        now = self._clock().astimezone(timezone.utc)

        def read(cur):
            if not _table_exists(cur, 'cj_feedback_action'):
                return {'outcome': 'not_found'}
            row = self._find_row(cur, feedback_id)
            if row is None:
                return {'outcome': 'not_found'}
            has_consent = _table_exists(cur, 'cj_lio_chat_review_consent')
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')
            scope, action_id, original_input, source_ref, submitted_at = row
            consented, _ver = _latest_consent(cur, scope, has_consent)
            if not consented:
                # P0 fail-closed: refuse export before touching feedback text or trace rows.
                return {'outcome': 'consent_required'}
            item, question, assistant_excerpt = _build_item(
                cur, scope=scope, action_id=action_id, original_input=original_input,
                source_reference=source_ref, submitted_at=submitted_at,
                has_consent_table=has_consent, has_trace_table=has_trace, include_trace=True,
            )
            if item['consented'] is not True:
                return {'outcome': 'consent_required'}
            primary_question = sanitize_text(question or item['redacted_problem'] or '', max_chars=MAX_EXCERPT)
            if not primary_question:
                return {'outcome': 'invalid'}
            hint = sanitize_text(item['redacted_expectation'] or '', max_chars=MAX_EXCERPT)
            if not hint:
                hint = f'Avoid {failure_tag} and return verified, safe guidance.'
            sanitized_context = {
                'category': item['category'],
                'feedback_summary': sanitize_text(item['redacted_problem'] or '', max_chars=MAX_TEXT_FIELD),
                'run_status': item['run_status'],
                'trace_calls': [
                    {
                        'kind': c['kind'],
                        'name': c['name'],
                        'status': c['status'],
                        'duration_ms': c['duration_ms'],
                    }
                    for c in (item['trace_summary'] or [])
                ],
                'redacted_assistant_excerpt': sanitize_text(assistant_excerpt or '', max_chars=MAX_EXCERPT) or None,
                'redaction_version': REDACTION_VERSION,
            }
            return {
                'outcome': 'ok',
                'case': {
                    'schema_version': BADCASE_SCHEMA_VERSION,
                    'case_id': f'bc_{feedback_id}',
                    'question': primary_question,
                    'sanitized_context': sanitized_context,
                    'failure_tag': failure_tag,
                    'expected_behavior_hint': hint,
                    'source_consent_verified': True,
                    'exported_at': _iso_utc(now),
                },
            }

        return self._run_ro(read)


def load_reader(environ=os.environ, *, connect=None) -> OpsFeedbackReader | None:
    """None while the switch is off; otherwise the configured OpsFeedbackReader, or fail closed."""
    if not enabled(environ):
        return None
    if not callable(_REDACT_FN):
        raise RuntimeError('cj_trace.redact unavailable')
    if connect is None:
        import psycopg
        uri = environ.get(DATABASE_ENV, '')
        if not uri:
            raise ValueError('explicit ops feedback database required')
        connect = lambda: psycopg.connect(uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                          application_name='g2c-ops-feedback')
    return OpsFeedbackReader(connect)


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

    with UnixStreamServer(str(path), Handler) as server:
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
