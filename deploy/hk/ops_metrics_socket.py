"""Read-only operations metrics & AI token cost Unix socket for JT Workbench 2.0 (OW2 #3566).

Completely separate from SIGNIN-ADMIN.1 (deploy/hk/signin_admin.py) so existing contracts remain untouched.
Off by default: CJ_OPS_METRICS_ENABLED empty or absent means no socket and nothing loaded. When set to 1,
serves one private Unix socket at /run/g2c-ops-metrics/metrics.sock for the JT workbench, which mounts the
directory read-only. Directory must be a real directory owned by the serving user, mode 0750 or 2750; its
group is the workbench group (10031), and the socket is chowned to that group with mode 0660. One process at
a time holds metrics.lock (flock).

Single-line JSON in, single-line JSON out (protocol OPS-METRICS.1):
  {"version":"OPS-METRICS.1","op":"overview","staff":"<workbench username>"}
  {"version":"OPS-METRICS.1","op":"user_summary","staff":"<workbench username>","account":"<12>"}
Answers:
  {"outcome":"ok","snapshot":{...}} | {"outcome":"ok","summary":{...}|null}
  | {"outcome":"invalid"} | {"outcome":"unavailable"}

Privacy & security guarantees:
- Read-only REPEATABLE READ transactions with bounded lock_timeout (2s) and statement_timeout (5s).
- NEVER selects chat plaintext, email addresses, identity digests, credentials, or cj_lio_turn_trace
  input/output/meta columns.
- NEVER emits fabricated zeros when an optional source (DB, access log, pricing map, backup status) is
  absent or unreadable; unavailable sections are returned as null / "unknown".
- Logs nothing sensitive.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer, UnixStreamServer
import stat
import threading

from cj_strict_json import reject_duplicates

ENABLED_ENV = 'CJ_OPS_METRICS_ENABLED'
DATABASE_ENV = 'CJ_OPS_METRICS_URI'
ACCESS_LOG_DIR_ENV = 'CJ_OPS_METRICS_ACCESS_LOG_DIR'
BACKUP_STATUS_FILE_ENV = 'CJ_OPS_METRICS_BACKUP_STATUS_FILE'
MODEL_PRICING_ENV = 'CJ_OPS_METRICS_MODEL_PRICING_JSON'
DAILY_QUESTIONS_FILE_ENV = 'CJ_OPS_METRICS_DAILY_QUESTIONS_FILE'

VERSION = 'OPS-METRICS.1'
SOCKET = Path('/run/g2c-ops-metrics/metrics.sock')
MAX_REQUEST = 512
DAILY_DEMO_QUOTA = 400
SCOPE_PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
STAFF_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}')
ACCOUNT_RE = re.compile(r'[a-z0-9]{12}')
MODEL_NAME_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}')
ACCESS_FILE_RE = re.compile(r'access-([0-9]{4}-[0-9]{2}-[0-9]{2})\.jsonl')
OPS = {
    'overview': {'version', 'op', 'staff'},
    'user_summary': {'version', 'op', 'staff', 'account'},
}
TIMEOUTS = ("SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '5s'")
MAX_PRICING_BYTES = 32 * 1024
MAX_BACKUP_BYTES = 16 * 1024
MAX_DAILY_QUESTIONS_BYTES = 16 * 1024
MAX_ACCESS_BYTES_PER_FILE = 32 * 1024 * 1024
BACKUP_STALE_HOURS = 36


class Unavailable(Exception):
    """Metrics source refused or failed; answer nothing sensitive."""


def enabled(environ=os.environ) -> bool:
    value = environ.get(ENABLED_ENV, '')
    if value not in ('', '1'):
        raise ValueError('explicit ops metrics switch required')
    return value == '1'


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_pricing(raw: str | None) -> dict[str, dict[str, float]]:
    """Parse optional CJ_OPS_METRICS_MODEL_PRICING_JSON: {model: {input_per_1m_usd, output_per_1m_usd, cached_per_1m_usd}}."""
    if not raw or not raw.strip():
        return {}
    if len(raw.encode('utf-8')) > MAX_PRICING_BYTES:
        raise ValueError('pricing map too large')
    doc = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate pricing key'))
    if type(doc) is not dict:
        raise ValueError('pricing map must be an object')
    out: dict[str, dict[str, float]] = {}
    for model, rates in doc.items():
        if type(model) is not str or not MODEL_NAME_RE.fullmatch(model) or type(rates) is not dict:
            raise ValueError('invalid pricing entry')
        parsed: dict[str, float] = {}
        # Codex G07: never silently default missing input/output rates to 0.0 (fail closed).
        if 'input_per_1m_usd' not in rates or 'output_per_1m_usd' not in rates:
            raise ValueError('explicit input_per_1m_usd and output_per_1m_usd required')
        for key in ('input_per_1m_usd', 'output_per_1m_usd', 'cached_per_1m_usd'):
            val = rates[key] if key in rates else rates['input_per_1m_usd']
            if type(val) not in (int, float) or not math.isfinite(val) or val < 0 or val > 10000:
                raise ValueError('invalid pricing rate')
            parsed[key] = float(val)
        out[model] = parsed
    return out


def _estimate_cost(model: str, inp: int, out_tok: int, cached: int, pricing: dict[str, dict[str, float]]) -> float | None:
    rate = pricing.get(model)
    if rate is None:
        return None
    uncached = max(0, inp - min(inp, cached))
    cached_billable = min(inp, cached)
    cost = (
        (uncached / 1_000_000.0) * rate['input_per_1m_usd']
        + (cached_billable / 1_000_000.0) * rate['cached_per_1m_usd']
        + (out_tok / 1_000_000.0) * rate['output_per_1m_usd']
    )
    return round(cost, 6)


def _read_api_health(directory: Path | None, now: datetime) -> dict | None:
    """Aggregate 24h request error rate and P95 latency from deploy/hk/access_log.py daily files (read-only)."""
    if directory is None:
        return None
    try:
        dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        since = now - timedelta(hours=24)
        first_day = since.astimezone(timezone.utc).date().isoformat()
        total = 0
        errors = 0
        durations: list[float] = []
        for name in sorted(os.listdir(dir_fd)):
            match = ACCESS_FILE_RE.fullmatch(name)
            if match is None or match[1] < first_day:
                continue
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
            except OSError:
                continue
            try:
                with os.fdopen(fd, 'r', encoding='utf-8') as handle:
                    meta = os.fstat(handle.fileno())
                    if not stat.S_ISREG(meta.st_mode) or meta.st_size > MAX_ACCESS_BYTES_PER_FILE:
                        continue
                    for line in handle:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                        except ValueError:
                            continue
                        if type(rec) is not dict:
                            continue
                        if rec.get('phase', 'finished') != 'finished':
                            continue
                        ts_raw = rec.get('ts')
                        if type(ts_raw) is not str:
                            continue
                        try:
                            stamp = datetime.fromisoformat(ts_raw.replace('Z', '+00:00'))
                        except ValueError:
                            continue
                        if stamp.tzinfo is None or not (since <= stamp <= now + timedelta(minutes=5)):
                            continue
                        total += 1
                        status = rec.get('status')
                        if status is None or (type(status) is int and status >= 500):
                            errors += 1
                        dur = rec.get('duration_ms')
                        if type(dur) in (int, float) and math.isfinite(dur) and 0 <= dur <= 3_600_000:
                            durations.append(float(dur))
            except (OSError, UnicodeError):
                continue
        if total == 0:
            return {'window_hours': 24, 'total_requests': 0, 'error_requests': 0,
                    'error_rate_pct': None, 'p95_duration_ms': None}
        p95 = None
        if durations:
            durations.sort()
            idx = max(0, min(len(durations) - 1, math.ceil(0.95 * len(durations)) - 1))
            p95 = round(durations[idx], 1)
        return {
            'window_hours': 24,
            'total_requests': total,
            'error_requests': errors,
            'error_rate_pct': round((errors / total) * 100.0, 2),
            'p95_duration_ms': p95,
        }
    except OSError:
        return None
    finally:
        os.close(dir_fd)


def _unwrap_backup_doc(doc: dict) -> dict | None:
    """#A05 SRE-10: unwrap signed checkpoint envelope `{"value": {...}, "signature": "<128-hex>"}`.

    Verifies Ed25519 signature fail-closed when `CJ_BETA_RECOVERY_PUBLIC_B64` is configured;
    otherwise enforces canonical 64-byte hex signature shape before reading inner `value`.
    Plain unsigned backup status dicts remain accepted for offline fixtures.
    """
    if set(doc) == {'value', 'signature'}:
        inner = doc.get('value')
        sig = doc.get('signature')
        if type(inner) is not dict or type(sig) is not str or re.fullmatch(r'[0-9a-f]{128}', sig) is None:
            return None
        pub_b64 = os.environ.get('CJ_BETA_RECOVERY_PUBLIC_B64', '').strip()
        if pub_b64:
            try:
                import base64
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
                public = Ed25519PublicKey.from_public_bytes(base64.b64decode(pub_b64, validate=True))
                canonical = json.dumps(inner, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
                public.verify(bytes.fromhex(sig), canonical)
            except Exception:
                return None
        return inner
    return doc


def _read_backup_health(path: Path | None, now: datetime) -> dict:
    """Read backup status JSON (e.g. deploy/hk/backup.py daily.json) without modifying anything."""
    unknown = {'status': 'unknown', 'last_day': None, 'last_updated_at': None, 'state': None}
    if path is None:
        return unknown
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as handle:
            meta = os.fstat(handle.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_size > MAX_BACKUP_BYTES:
                return unknown
            raw = handle.read(MAX_BACKUP_BYTES + 1)
            mtime = datetime.fromtimestamp(meta.st_mtime, timezone.utc)
        if len(raw) > MAX_BACKUP_BYTES:
            return unknown
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(ValueError, 'duplicate backup key'))
        if type(doc) is not dict:
            return unknown
        doc = _unwrap_backup_doc(doc)
        if type(doc) is not dict:
            return unknown
        day = doc.get('day') if type(doc.get('day')) is str and re.fullmatch(r'[0-9]{8}', doc['day']) else None
        state = doc.get('state') if type(doc.get('state')) is str and re.fullmatch(r'[A-Z_]{1,32}', doc['state']) else None
        if day is None or state is None:
            return unknown
        age_hours = (now - mtime).total_seconds() / 3600.0
        if state == 'COMPLETE' and -1.0 <= age_hours <= BACKUP_STALE_HOURS:
            status = 'ok'
        elif state == 'COMPLETE':
            status = 'stale'
        else:
            status = 'incomplete'
        return {
            'status': status,
            'last_day': f'{day[:4]}-{day[4:6]}-{day[6:8]}',
            'last_updated_at': _iso_utc(mtime),
            'state': state,
        }
    except (OSError, ValueError, UnicodeError):
        return unknown


def _read_daily_questions(path: Path | None) -> dict:
    """Optional read-only aggregate rollup for Q2 (failing scenarios) & Q3 (unmet needs). Never fabricates rows."""
    not_configured = {
        'failing_scenarios': {
            'source_status': 'not_configured',
            'source_note': '未配置 CJ_OPS_METRICS_DAILY_QUESTIONS_FILE，场景汇总暂未接入。',
            'items': [],
        },
        'unmet_needs': {
            'source_status': 'not_configured',
            'source_kind': 'metrics',
            'source_note': '未配置 CJ_OPS_METRICS_DAILY_QUESTIONS_FILE，独立旅客未满足需求汇总暂未接入。',
            'total_distinct_travelers': 0,
            'total_raw_events': 0,
            'items': [],
        },
    }
    if path is None:
        return not_configured
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as handle:
            meta = os.fstat(handle.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_size > MAX_DAILY_QUESTIONS_BYTES:
                raise ValueError('bad rollup file')
            raw = handle.read(MAX_DAILY_QUESTIONS_BYTES + 1)
        if len(raw) > MAX_DAILY_QUESTIONS_BYTES:
            raise ValueError('rollup too large')
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(ValueError, 'duplicate rollup key'))
        if type(doc) is not dict:
            raise ValueError('rollup must be object')
        return doc
    except (OSError, ValueError, UnicodeError):
        return {
            'failing_scenarios': {
                'source_status': 'unavailable',
                'source_note': '场景汇总文件读取失败（fail-closed），不展示假数据。',
                'items': [],
            },
            'unmet_needs': {
                'source_status': 'unavailable',
                'source_kind': 'metrics',
                'source_note': '未满足需求汇总文件读取失败（fail-closed），不展示假数据。',
                'total_distinct_travelers': 0,
                'total_raw_events': 0,
                'items': [],
            },
        }


def _table_exists(cur, table_name: str) -> bool:
    row = cur.execute('SELECT to_regclass(%s) IS NOT NULL', (f'public.{table_name}',)).fetchone()
    return bool(row and row[0])


class OpsMetricsReader:
    def __init__(
        self,
        connect,
        *,
        access_log_dir: Path | None = None,
        backup_status_file: Path | None = None,
        daily_questions_file: Path | None = None,
        pricing: dict[str, dict[str, float]] | None = None,
        clock=None,
    ) -> None:
        self._connect = connect
        self._access_log_dir = access_log_dir
        self._backup_status_file = backup_status_file
        self._daily_questions_file = daily_questions_file
        self._pricing = dict(pricing or {})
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

    def overview(self, staff: str) -> dict:
        if type(staff) is not str or not STAFF_RE.fullmatch(staff):
            raise ValueError('staff reference required')
        now = self._clock().astimezone(timezone.utc)

        def read(cur):
            has_pool = _table_exists(cur, 'cj_signin_pool')
            has_receipts = _table_exists(cur, 'cj_message_receipt')
            has_trace = _table_exists(cur, 'cj_lio_turn_trace')

            active_users = {'dau_24h': None, 'wau_7d': None}
            funnel = {
                'pool_total': None, 'pool_unbound': None, 'pool_bound': None, 'pool_retired': None,
                'activated_7d': None, 'first_turn_users': None,
            }
            dialogues = {'turns_24h': None, 'turns_7d': None}

            if has_pool:
                total, unbound, bound, retired, bound_7d = cur.execute("""
                    SELECT count(*),
                           count(*) FILTER (WHERE state = 'unbound'),
                           count(*) FILTER (WHERE state = 'bound'),
                           count(*) FILTER (WHERE state = 'retired'),
                           count(*) FILTER (WHERE state = 'bound' AND bound_at >= %s)
                    FROM public.cj_signin_pool
                """, (now - timedelta(days=7),)).fetchone()
                funnel.update({
                    'pool_total': int(total),
                    'pool_unbound': int(unbound),
                    'pool_bound': int(bound),
                    'pool_retired': int(retired),
                    'activated_7d': int(bound_7d),
                })

            if has_receipts:
                today_bj = cur.execute(
                    "SELECT (%s::timestamptz AT TIME ZONE 'Asia/Shanghai')::date", (now,),
                ).fetchone()[0]
                dau, wau, turns_24h, turns_7d, first_turn = cur.execute("""
                    SELECT count(DISTINCT scope) FILTER (WHERE demo_question_day = %s),
                           count(DISTINCT scope) FILTER (WHERE demo_question_day BETWEEN %s AND %s),
                           count(*) FILTER (WHERE demo_question_day = %s),
                           count(*) FILTER (WHERE demo_question_day BETWEEN %s AND %s),
                           count(DISTINCT scope) FILTER (WHERE demo_question_day IS NOT NULL)
                    FROM public.cj_message_receipt
                """, (today_bj, today_bj - timedelta(days=6), today_bj,
                      today_bj, today_bj - timedelta(days=6), today_bj)).fetchone()
                active_users = {'dau_24h': int(dau), 'wau_7d': int(wau)}
                dialogues = {'turns_24h': int(turns_24h), 'turns_7d': int(turns_7d)}
                funnel['first_turn_users'] = int(first_turn)

            llm_usage = None
            if has_trace:
                # Strictly aggregate numeric token columns; never touch input/output/meta content columns.
                rows = cur.execute("""
                    SELECT name,
                           count(*) FILTER (WHERE created_at >= %s),
                           coalesce(sum(input_tokens) FILTER (WHERE created_at >= %s), 0),
                           coalesce(sum(output_tokens) FILTER (WHERE created_at >= %s), 0),
                           coalesce(sum(cached_tokens) FILTER (WHERE created_at >= %s), 0),
                           count(*),
                           coalesce(sum(input_tokens), 0),
                           coalesce(sum(output_tokens), 0),
                           coalesce(sum(cached_tokens), 0)
                    FROM public.cj_lio_turn_trace
                    WHERE kind = 'model' AND created_at >= %s
                    GROUP BY name
                    ORDER BY coalesce(sum(input_tokens), 0) + coalesce(sum(output_tokens), 0) DESC, name
                    LIMIT 50
                """, (
                    now - timedelta(hours=24), now - timedelta(hours=24),
                    now - timedelta(hours=24), now - timedelta(hours=24),
                    now - timedelta(days=7),
                )).fetchall()
                by_model = []
                total_tok_24h = 0
                total_tok_7d = 0
                cost_sum_24h = 0.0
                cost_sum_7d = 0.0
                all_priced = bool(self._pricing)
                for row in rows:
                    name = str(row[0])
                    if not MODEL_NAME_RE.fullmatch(name):
                        continue
                    c24, i24, o24, ca24, c7, i7, o7, ca7 = (int(v) for v in row[1:])
                    total_tok_24h += i24 + o24
                    total_tok_7d += i7 + o7
                    est_24 = _estimate_cost(name, i24, o24, ca24, self._pricing) if self._pricing else None
                    est_7 = _estimate_cost(name, i7, o7, ca7, self._pricing) if self._pricing else None
                    if est_24 is None or est_7 is None:
                        all_priced = False
                    else:
                        cost_sum_24h += est_24
                        cost_sum_7d += est_7
                    by_model.append({
                        'model': name,
                        'calls_24h': c24,
                        'input_tokens_24h': i24,
                        'output_tokens_24h': o24,
                        'cached_tokens_24h': ca24,
                        'calls_7d': c7,
                        'input_tokens_7d': i7,
                        'output_tokens_7d': o7,
                        'cached_tokens_7d': ca7,
                        'estimated_cost_usd_24h': est_24,
                        'estimated_cost_usd_7d': est_7,
                    })
                total_cost_24h = round(cost_sum_24h, 6) if (self._pricing and (not rows or all_priced)) else None
                total_cost_7d = round(cost_sum_7d, 6) if (self._pricing and (not rows or all_priced)) else None
                # Codex G07: numerator & denominator MUST share the exact same rolling 24h window and
                # model-active user cohort (never mix rolling 24h trace cost with Beijing calendar-day DAU).
                cohort_row = cur.execute("""
                    SELECT count(DISTINCT scope)
                    FROM public.cj_lio_turn_trace
                    WHERE kind = 'model' AND created_at >= %s
                """, (now - timedelta(hours=24),)).fetchone()
                active_model_users_24h = int(cohort_row[0]) if (cohort_row and cohort_row[0] is not None) else None
                per_active = (
                    round(total_cost_24h / active_model_users_24h, 6)
                    if (total_cost_24h is not None and active_model_users_24h is not None and active_model_users_24h > 0)
                    else None
                )
                llm_usage = {
                    'by_model': by_model,
                    'total_tokens_24h': total_tok_24h,
                    'total_tokens_7d': total_tok_7d,
                    'total_estimated_cost_usd_24h': total_cost_24h,
                    'total_estimated_cost_usd_7d': total_cost_7d,
                    'cost_per_active_user_usd_24h': per_active,
                    'pricing_configured': bool(self._pricing),
                }

            return {
                'generated_at': _iso_utc(now),
                'active_users': active_users,
                'funnel': funnel,
                'dialogues': dialogues,
                'llm_usage': llm_usage,
            }

        snapshot = self._run_ro(read)
        snapshot['api_health'] = _read_api_health(self._access_log_dir, now)
        snapshot['backup_health'] = _read_backup_health(self._backup_status_file, now)
        snapshot['daily_questions'] = _read_daily_questions(self._daily_questions_file)
        return snapshot

    def user_summary(self, staff: str, account: str) -> dict | None:
        if type(staff) is not str or not STAFF_RE.fullmatch(staff):
            raise ValueError('staff reference required')
        if type(account) is not str or not ACCOUNT_RE.fullmatch(account):
            raise ValueError('account number required')
        scope = SCOPE_PREFIX + account
        now = self._clock().astimezone(timezone.utc)

        def read(cur):
            has_pool = _table_exists(cur, 'cj_signin_pool')
            if has_pool:
                row = cur.execute('SELECT state FROM public.cj_signin_pool WHERE scope = %s', (scope,)).fetchone()
                if row is None:
                    return None
                if row[0] == 'retired':
                    return None
            turns_24h = turns_7d = turns_total = quota_used_today = None
            last_active_day = None
            if _table_exists(cur, 'cj_message_receipt'):
                today_bj = cur.execute(
                    "SELECT (%s::timestamptz AT TIME ZONE 'Asia/Shanghai')::date", (now,),
                ).fetchone()[0]
                t24, t7, ttot, quota_today, last_day = cur.execute("""
                    SELECT count(*) FILTER (WHERE demo_question_day = %s),
                           count(*) FILTER (WHERE demo_question_day BETWEEN %s AND %s),
                           count(*),
                           count(*) FILTER (WHERE demo_question_day = %s AND demo_chip_free IS NOT TRUE),
                           max(demo_question_day)
                    FROM public.cj_message_receipt
                    WHERE scope = %s
                """, (today_bj, today_bj - timedelta(days=6), today_bj, today_bj, scope)).fetchone()
                turns_24h = int(t24)
                turns_7d = int(t7)
                turns_total = int(ttot)
                quota_used_today = int(quota_today)
                last_active_day = last_day.isoformat() if last_day is not None else None

            tokens_24h = tokens_7d = None
            if _table_exists(cur, 'cj_lio_turn_trace'):
                tok24, tok7 = cur.execute("""
                    SELECT coalesce(sum(coalesce(input_tokens, 0) + coalesce(output_tokens, 0))
                                    FILTER (WHERE created_at >= %s), 0),
                           coalesce(sum(coalesce(input_tokens, 0) + coalesce(output_tokens, 0)), 0)
                    FROM public.cj_lio_turn_trace
                    WHERE scope = %s AND kind = 'model' AND created_at >= %s
                """, (now - timedelta(hours=24), scope, now - timedelta(days=7))).fetchone()
                tokens_24h = int(tok24)
                tokens_7d = int(tok7)

            trace_consent = None
            if _table_exists(cur, 'cj_lio_chat_review_consent'):
                crow = cur.execute("""
                    SELECT state FROM public.cj_lio_chat_review_consent
                    WHERE scope = %s ORDER BY seq DESC LIMIT 1
                """, (scope,)).fetchone()
                trace_consent = bool(crow and crow[0] == 'granted')

            return {
                'account': account,
                'dialogue_turns_24h': turns_24h,
                'dialogue_turns_7d': turns_7d,
                'dialogue_turns_total': turns_total,
                'quota_used_today': quota_used_today,
                'quota_limit_daily': DAILY_DEMO_QUOTA,
                'last_active_day': last_active_day,
                'tokens_24h': tokens_24h,
                'tokens_7d': tokens_7d,
                'trace_consent_enabled': trace_consent,
            }

        return self._run_ro(read)


def load_reader(environ=os.environ, *, connect=None) -> OpsMetricsReader | None:
    """None while the switch is off; otherwise the configured OpsMetricsReader, or ValueError."""
    if not enabled(environ):
        return None
    if connect is None:
        import psycopg
        uri = environ.get(DATABASE_ENV, '')
        if not uri:
            raise ValueError('explicit ops metrics database required')
        connect = lambda: psycopg.connect(uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                          application_name='g2c-ops-metrics')
    access_dir = Path(v) if (v := environ.get(ACCESS_LOG_DIR_ENV, '').strip()) else None
    backup_file = Path(v) if (v := environ.get(BACKUP_STATUS_FILE_ENV, '').strip()) else None
    dq_file = Path(v) if (v := environ.get(DAILY_QUESTIONS_FILE_ENV, '').strip()) else None
    pricing = parse_pricing(environ.get(MODEL_PRICING_ENV))
    return OpsMetricsReader(connect, access_log_dir=access_dir, backup_status_file=backup_file, daily_questions_file=dq_file, pricing=pricing)


def answer(reader: OpsMetricsReader, raw: bytes) -> dict:
    """One request line (bytes, newline included) -> fixed answer dict. Never raises."""
    try:
        if not raw.endswith(b'\n') or len(raw) > MAX_REQUEST:
            raise ValueError('request too long')
        request = json.loads(
            raw[:-1].decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate metrics field'),
        )
        if (type(request) is not dict or request.get('version') != VERSION
                or type(request.get('op')) is not str or request['op'] not in OPS
                or set(request) != OPS[request['op']]):
            raise ValueError('metrics request shape')
        if request['op'] == 'overview':
            return {'outcome': 'ok', 'snapshot': reader.overview(request['staff'])}
        return {'outcome': 'ok', 'summary': reader.user_summary(request['staff'], request['account'])}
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
        raise ValueError('owned ops metrics socket directory required')
    return info.st_gid


@contextmanager
def metrics_socket(environ=os.environ, *, path: Path | None = None, reader: OpsMetricsReader | None = None):
    reader = reader if reader is not None else load_reader(environ)
    if reader is None:
        yield
        return
    path = Path(path or SOCKET)
    group = _check_directory(path.parent)
    lock = os.open(path.parent / 'metrics.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('ops metrics socket already served') from None
        with _serve(path, group, reader):
            yield


@contextmanager
def _serve(path: Path, group: int, reader: OpsMetricsReader):
    if path.exists() or path.is_symlink():
        meta = path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
            raise ValueError('original ops metrics socket required')
        path.unlink()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            try:
                result = answer(reader, self.rfile.readline(MAX_REQUEST + 1))
            except OSError:
                return
            try:
                self.wfile.write(json.dumps(result, separators=(',', ':')).encode('ascii') + b'\n')
            except OSError:
                pass

    with ThreadingUnixStreamServer(str(path), Handler) as server:
        os.chown(path, -1, group)
        path.chmod(0o660)
        thread = threading.Thread(target=server.serve_forever, name='g2c-ops-metrics', daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Opt-in read-only ops metrics Unix socket')
    parser.add_argument('command', choices=('serve',))
    parser.add_argument('--socket', type=Path, default=SOCKET)
    args = parser.parse_args(argv)
    reader = load_reader()
    if reader is None:
        return 0
    stop = threading.Event()
    import signal
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _s, _f: stop.set())
    with metrics_socket(path=args.socket, reader=reader):
        stop.wait()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
