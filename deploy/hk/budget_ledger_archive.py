"""Approved maintenance-window archive & rotation tool for HK `m4-outflows.sqlite` (NEW-001 Phase 1).

Keeps the active HK authorization journal below 1,000 rows without weakening ADR-0003 holds,
`sublimits` allocations, `adoption.json` dual-store replay anchors, or cumulative M4 limits.

Strict safety guarantees:
  1. Never runs automatically in production. `plan` and `verify` are strictly read-only
     (`?mode=ro` + `PRAGMA query_only=ON`). `rotate` requires explicit `--apply`,
     `--approval-ref`, and a brand-new `--archive-dir`, and fails closed if `adoption.lock`
     is held by a running worker.
  2. Never archives any unresolved `INTENT` row, any unpriceable `RECEIVED` row (full hold),
     any row on a capped `sublimits` line (e.g. `L`, `C`, `E`, `F`), any row belonging to a
     non-overridable fixed limit (`fact`, `currency`, `roadbook.1`, `menu.1`, `reminder.1`),
     or any row dated within the recent Beijing-day safety window (`>= today - keep_days`).
  3. Always creates and verifies an immutable pre-rotation backup (`pre-rotation-m4-outflows.sqlite`
     + `pre-rotation-adoption.json`) and immutable archived-rows ledger (`archived-attempts.sqlite`)
     BEFORE mutating the live journal.
  4. Mutates the live journal strictly under `fcntl.flock(LOCK_EX | LOCK_NB)`, `PRAGMA synchronous=FULL`,
     `BEGIN IMMEDIATE`, and the existing `WRITE_INTENT -> SQLite COMMIT -> ADOPTED` protocol
     (zero `adoption.json` schema change).
  5. Conserves cumulative call counts exactly and cumulative monetary ceilings conservatively
     (ceiling-rounded to whole CNY, never loosening any ceiling by even 10^-7 CNY) via
     `recommended_m4_limits_json` for `CJ_M4_LIMITS_JSON` in `common.env`.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import uuid
from zoneinfo import ZoneInfo

from cj_strict_json import compact, reject_duplicates
from cj_usage import (
    authorization_budget as budget_mod,
    hotel_budget,
    menu_budget,
    metro_nearby_budget,
    nearby_budget,
    reminder_budget,
    roadbook_budget,
    sublimits,
    transit_budget,
    translation_budget,
)
from scripts import m4_budget_transfer as transfer

MANIFEST_VERSION = 'G2C-m4-budget-archive.1'
BEIJING = ZoneInfo('Asia/Shanghai')
DEFAULT_TARGET_MAX_ROWS = 800
DEFAULT_MIN_KEEP_RECENT = 200
DEFAULT_KEEP_DAYS = 7
DEFAULT_AUTO_ARCHIVE_THRESHOLD_ROWS = 8000
DEFAULT_ARCHIVE_RETENTION_DAYS = 90

_DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_TRAILING_DAY_RE = re.compile(r':(\d{4}-\d{2}-\d{2})$')
_PINNED_KINDS = frozenset({'fact', 'currency'})
_PINNED_SERVICE_PREFIXES = (
    roadbook_budget.SERVICE + ':',
    menu_budget.SERVICE + ':',
    reminder_budget.SERVICE + ':',
)
_PINNED_SERVICES = frozenset({
    roadbook_budget.SERVICE,
    menu_budget.SERVICE,
    reminder_budget.SERVICE,
})
_TRANSLATION_PREFIX = translation_budget.SERVICE + ':'
_SEPARATE_SERVICE_LIMIT_KEYS = {
    hotel_budget.SERVICE: ('place', 'hotel'),
    metro_nearby_budget.SERVICE: ('place', 'metro_nearby'),
    roadbook_budget.AMAP_SERVICE: ('place', 'roadbook_amap'),
    transit_budget.SERVICE: (transit_budget.KIND, 'transit'),
    nearby_budget.SERVICE: ('place', 'nearby'),
}


def _file_sha256(path: Path) -> str:
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def _fsync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_json(path: Path, value: dict, *, exclusive: bool = False) -> None:
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(compact(value, sort_keys=True))
            output.write(b'\n')
            output.flush()
            os.fsync(output.fileno())
        if exclusive:
            os.link(temporary, path)
            temporary.unlink()
        else:
            temporary.replace(path)
        _fsync_dir(path.parent)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


_MAX_COMMON_ENV_BYTES = 256 * 1024


def _safe_manifest_filename(name: object, label: str) -> str:
    if (type(name) is not str or not name or '/' in name or '\\' in name
            or name in ('.', '..') or Path(name).name != name):
        raise ValueError(f'unsafe_manifest_filename:{label}')
    return name


def read_limits_from_common_env(common_env_path: Path) -> str:
    """Read CJ_M4_LIMITS_JSON from a host common.env file fail-closed.

    Returns the exact JSON string when present, or '{}' when the file genuinely
    contains no CJ_M4_LIMITS_JSON key. Rejects symlinks, oversize files,
    duplicate CJ_M4_LIMITS_JSON entries, and malformed JSON values.
    """
    path = Path(common_env_path)
    _check_regular_file(path, 'common_env')
    raw_bytes = path.read_bytes()
    if len(raw_bytes) > _MAX_COMMON_ENV_BYTES:
        raise ValueError('common_env_oversize')
    text = raw_bytes.decode('utf-8')
    found: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        key, sep, value = stripped.partition('=')
        if not sep:
            continue
        if key.strip() == budget_mod.M4_LIMITS_ENV:
            if found is not None:
                raise ValueError('duplicate_m4_limits_in_common_env')
            found = value.strip()
    if found is None:
        return '{}'
    # Validate strictly using runtime parser before returning.
    budget_mod.m4_limit_overrides(found)
    return found


def _check_regular_file(path: Path, label: str) -> None:
    try:
        meta = path.lstat()
    except FileNotFoundError:
        raise ValueError(f'{label}_missing') from None
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError(f'{label}_must_be_regular_file')


def _check_rollback_journal_header(db_path: Path) -> None:
    with db_path.open('rb') as source:
        header = source.read(20)
    if len(header) < 20 or header[:16] != b'SQLite format 3\x00' or header[18:20] != b'\x01\x01':
        raise ValueError('rollback_journal_sqlite_required')


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    _check_regular_file(db_path, 'sqlite_file')
    _check_rollback_journal_header(db_path)
    conn = sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    conn.execute('PRAGMA query_only=ON')
    return conn


def _connect_readwrite(db_path: Path) -> sqlite3.Connection:
    _check_regular_file(db_path, 'sqlite_file')
    _check_rollback_journal_header(db_path)
    conn = sqlite3.connect(db_path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10)
    conn.execute('PRAGMA synchronous=FULL')
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def _read_anchor(anchor_path: Path) -> dict:
    _check_regular_file(anchor_path, 'anchor')
    raw = anchor_path.read_bytes()
    value = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate_anchor_key'))
    if type(value) is not dict:
        raise ValueError('invalid_anchor_json')
    return value


def _verify_live_anchor(db: sqlite3.Connection, anchor: dict) -> tuple[str, str, tuple[int, str], str | None]:
    row = db.execute('SELECT identity,ledger_id FROM producer WHERE singleton=1').fetchone()
    if row is None:
        raise ValueError('producer_row_missing')
    producer_id, ledger_id = row
    if anchor.get('state') not in ('ADOPTED', sublimits.ADOPTED):
        raise ValueError('anchor_not_in_adopted_state')
    if anchor.get('ledger_id') != ledger_id:
        raise ValueError('anchor_ledger_id_mismatch')
    count, digest = budget_mod.journal_state(db)
    if (count, digest) != (anchor.get('attempt_count'), anchor.get('attempts_sha256')):
        raise ValueError('anchor_journal_digest_mismatch')
    allocations = sublimits.snapshot(db)
    if (anchor['state'] == sublimits.ADOPTED) != (allocations is not None):
        raise ValueError('anchor_sublimits_state_mismatch')
    if allocations is not None and anchor.get('sublimits_sha256') != allocations:
        raise ValueError('anchor_sublimits_digest_mismatch')
    # Validate every existing row conforms to transfer / release_export invariants.
    if transfer.attempts(db) != (count, digest):
        raise ValueError('attempt_validation_mismatch')
    return producer_id, ledger_id, (count, digest), allocations


def _default_effective_limits() -> dict[str, int]:
    return {
        'model_calls': budget_mod.LIMITS['model'][0],
        'model_cny': min(budget_mod.MODEL_STOP_CNY, budget_mod.MODEL_TOTAL_CNY),
        'tool_cny': min(budget_mod.TOOL_STOP_CNY, budget_mod.TOOL_TOTAL_CNY),
        'translation_cny': translation_budget.SUBLIMIT // budget_mod.CNY_SCALE,
        'lio_place': budget_mod.LIMITS['place'][0],
        'lio_route': budget_mod.LIMITS['route'][0],
        'lio_weather': budget_mod.LIMITS['weather'][0],
        'hotel': hotel_budget.M4_OPERATION_LIMIT,
        'nearby': nearby_budget.M4_OPERATION_LIMIT,
        'metro_nearby': metro_nearby_budget.M4_OPERATION_LIMIT,
        'transit': transit_budget.M4_OPERATION_LIMIT,
        'roadbook_amap': roadbook_budget.M4_AMAP_LIMIT,
    }


def _effective_limits(overrides: dict[str, int]) -> dict[str, int]:
    limits = _default_effective_limits()
    for key, value in overrides.items():
        if key == 'model_cny':
            limits[key] = min(budget_mod.MODEL_STOP_CNY, value)
        elif key == 'tool_cny':
            limits[key] = min(budget_mod.TOOL_STOP_CNY, value)
        else:
            limits[key] = value
    return limits


def _ceil_cny(fixed_1e7: int) -> int:
    if fixed_1e7 <= 0:
        return 0
    return (fixed_1e7 + budget_mod.CNY_SCALE - 1) // budget_mod.CNY_SCALE


def _extract_row_day(attempt_id: str, receipt_obj: dict | None) -> date | None:
    if type(receipt_obj) is dict:
        raw_day = receipt_obj.get('day')
        if type(raw_day) is str and _DAY_RE.fullmatch(raw_day):
            try:
                return date.fromisoformat(raw_day)
            except ValueError:
                pass
    match = _TRAILING_DAY_RE.search(attempt_id)
    if match is not None:
        try:
            return date.fromisoformat(match.group(1))
        except ValueError:
            pass
    return None


def _translation_request_key(attempt_id: str) -> str | None:
    if not attempt_id.startswith(_TRANSLATION_PREFIX):
        return None
    parts = attempt_id.split(':')
    if len(parts) == 4:
        return ':'.join(parts[:3])
    return attempt_id


def _load_sublimit_context(db: sqlite3.Connection) -> tuple[bool, dict[str, dict], dict[str, str]]:
    if not sublimits.is_active(db):
        return False, {}, {}
    policies = {
        line: json.loads(raw)
        for line, raw in db.execute('SELECT line,policy FROM sublimit ORDER BY line').fetchall()
    }
    for value in policies.values():
        sublimits.policy(value)
    attributions = dict(db.execute('SELECT attempt_id,line FROM attempt_sublimit ORDER BY attempt_id').fetchall())
    return True, policies, attributions


def _is_uncapped_policy(policy_obj: dict) -> bool:
    return all(value is None for value in policy_obj.values())


def _summarize_rows(rows: list[tuple[str, str, str, str, str | None]]) -> dict:
    """Exact accounting summary over a slice of `(id, kind, input_sha, state, receipt)` rows."""
    counts = dict.fromkeys(budget_mod.LIMITS, 0)
    estimates = dict.fromkeys(budget_mod.LIMITS, 0)
    holds = dict.fromkeys(budget_mod.LIMITS, 0)
    separate_counts = {
        'hotel': 0,
        'metro_nearby': 0,
        'roadbook_amap': 0,
        'transit': 0,
        'nearby_total': 0,
    }
    nearby_by_op = {op: 0 for op in nearby_budget.OPERATIONS}
    lio_counts = {'place': 0, 'route': 0, 'weather': 0}
    translation_1e7 = 0
    translation_count = 0

    for attempt_id, kind, _, state, raw_receipt in rows:
        counts[kind] += 1
        price = budget_mod._price_receipt(kind, raw_receipt) if state == 'RECEIVED' else None
        if price is None:
            holds[kind] += budget_mod.unit_hold(kind)
        else:
            estimates[kind] += price

        if kind == 'model' and attempt_id.startswith(_TRANSLATION_PREFIX):
            translation_count += 1
            if price is not None:
                translation_1e7 += price
            else:
                translation_1e7 += budget_mod.LIMITS['model'][1] * budget_mod.CNY_SCALE

        matched_separate = False
        for service, (reg_kind, limit_key) in _SEPARATE_SERVICE_LIMIT_KEYS.items():
            if kind == reg_kind and attempt_id.startswith(service + ':'):
                matched_separate = True
                if service == nearby_budget.SERVICE:
                    separate_counts['nearby_total'] += 1
                    parts = attempt_id.split(':')
                    op = parts[3] if len(parts) >= 5 else ''
                    nearby_by_op[op] = nearby_by_op.get(op, 0) + 1
                else:
                    separate_counts[limit_key] += 1
                break
        if not matched_separate and kind in lio_counts:
            lio_counts[kind] += 1

    model_1e7 = estimates['model'] + holds['model']
    tool_1e7 = sum(estimates[k] + holds[k] for k in budget_mod.LIMITS if k != 'model')
    return {
        'row_count': len(rows),
        'counts': counts,
        'estimates_1e7': estimates,
        'holds_1e7': holds,
        'model_total_1e7': model_1e7,
        'tool_total_1e7': tool_1e7,
        'translation_count': translation_count,
        'translation_total_1e7': translation_1e7,
        'lio_counts': lio_counts,
        'separate_counts': separate_counts,
        'nearby_by_operation': nearby_by_op,
    }


def _deductions_from_archived(archived_summary: dict) -> dict[str, int]:
    """Conservative ceiling deductions for `CJ_M4_LIMITS_JSON` keys."""
    nearby_deduct = max(archived_summary['nearby_by_operation'].values(), default=0)
    deductions = {
        'model_calls': archived_summary['counts']['model'],
        'model_cny': _ceil_cny(archived_summary['model_total_1e7']),
        'tool_cny': _ceil_cny(archived_summary['tool_total_1e7']),
        'translation_cny': _ceil_cny(archived_summary['translation_total_1e7']),
        'lio_place': archived_summary['lio_counts']['place'],
        'lio_route': archived_summary['lio_counts']['route'],
        'lio_weather': archived_summary['lio_counts']['weather'],
        'hotel': archived_summary['separate_counts']['hotel'],
        'nearby': nearby_deduct,
        'metro_nearby': archived_summary['separate_counts']['metro_nearby'],
        'transit': archived_summary['separate_counts']['transit'],
        'roadbook_amap': archived_summary['separate_counts']['roadbook_amap'],
    }
    return {key: value for key, value in deductions.items() if value > 0}


def _compute_recommended_limits(
    current_overrides: dict[str, int],
    archived_summary: dict,
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    current_effective = _effective_limits(current_overrides)
    deductions = _deductions_from_archived(archived_summary)
    recommended_overrides = dict(current_overrides)
    recommended_effective = dict(current_effective)
    for key, deduct in sorted(deductions.items()):
        if deduct > current_effective[key]:
            raise ValueError(f'archived_usage_exceeds_current_limit:{key}')
        new_value = current_effective[key] - deduct
        recommended_effective[key] = new_value
        recommended_overrides[key] = new_value
    # Validate the resulting CJ_M4_LIMITS_JSON using the runtime's own strict parser.
    budget_mod.m4_limit_overrides(compact(recommended_overrides, sort_keys=True).decode())
    return deductions, recommended_overrides, recommended_effective


def _classify_and_plan(
    db: sqlite3.Connection,
    *,
    today_beijing: date,
    keep_days: int,
    target_max_rows: int,
    min_keep_recent: int,
    current_limits_raw: str | None,
) -> dict:
    if keep_days < 1:
        raise ValueError('keep_days_must_be_at_least_1')
    if target_max_rows < 1:
        raise ValueError('target_max_rows_must_be_at_least_1')
    if min_keep_recent < 1:
        raise ValueError('min_keep_recent_must_be_at_least_1')

    current_overrides = budget_mod.m4_limit_overrides(current_limits_raw) if current_limits_raw is not None else {}
    cutoff_day = today_beijing - timedelta(days=keep_days)
    has_sublimits, policies, attributions = _load_sublimit_context(db)
    uncapped_lines = {line for line, pol in policies.items() if _is_uncapped_policy(pol)}
    capped_lines = sorted(set(policies) - uncapped_lines)

    raw_rows = db.execute(
        'SELECT rowid,id,kind,input_sha,state,receipt FROM attempt ORDER BY rowid ASC'
    ).fetchall()
    if not raw_rows:
        raise ValueError('empty_journal_cannot_rotate')

    # First pass: determine per-row pin reasons.
    pin_reasons: dict[str, str] = {}
    pinned_translation_groups: set[str] = set()
    for _, attempt_id, kind, _, state, raw_receipt in raw_rows:
        reason = None
        if state != 'RECEIVED':
            reason = 'unresolved_intent'
        else:
            price = budget_mod._price_receipt(kind, raw_receipt)
            if price is None:
                reason = 'unpriceable_hold'
            elif kind in _PINNED_KINDS:
                reason = 'non_overridable_kind'
            elif has_sublimits and attempt_id in attributions and attributions[attempt_id] not in uncapped_lines:
                reason = 'capped_sublimit'
            else:
                receipt_obj = json.loads(raw_receipt)
                svc = receipt_obj.get('service') if type(receipt_obj) is dict else None
                if attempt_id.startswith(_PINNED_SERVICE_PREFIXES) or (type(svc) is str and svc in _PINNED_SERVICES):
                    reason = 'non_overridable_service_sublimit'
                else:
                    row_day = _extract_row_day(attempt_id, receipt_obj)
                    if row_day is not None and row_day >= cutoff_day:
                        reason = 'recent_day'
        if reason is not None:
            pin_reasons[attempt_id] = reason
            group = _translation_request_key(attempt_id)
            if group is not None:
                pinned_translation_groups.add(group)

    # Propagate pinning across multi-stage translation requests so a request is never split.
    for _, attempt_id, _, _, _, _ in raw_rows:
        if attempt_id not in pin_reasons:
            group = _translation_request_key(attempt_id)
            if group is not None and group in pinned_translation_groups:
                pin_reasons[attempt_id] = 'translation_group_pinned'

    pinned_rows = [row for row in raw_rows if row[1] in pin_reasons]
    eligible_rows = [row for row in raw_rows if row[1] not in pin_reasons]

    desired_keep_eligible = max(min_keep_recent, target_max_rows - len(pinned_rows))
    keep_eligible_count = min(len(eligible_rows), desired_keep_eligible)

    if len(raw_rows) <= target_max_rows or keep_eligible_count >= len(eligible_rows):
        archive_candidates: list[tuple] = []
        kept_eligible = list(eligible_rows)
    else:
        split_idx = len(eligible_rows) - keep_eligible_count
        # Avoid splitting any translation.1 multi-stage request across the cut boundary.
        boundary_groups = {
            _translation_request_key(row[1])
            for row in eligible_rows[split_idx:]
            if _translation_request_key(row[1]) is not None
        }
        archive_candidates = []
        kept_eligible = []
        for idx, row in enumerate(eligible_rows):
            group = _translation_request_key(row[1])
            if idx < split_idx and (group is None or group not in boundary_groups):
                archive_candidates.append(row)
            else:
                kept_eligible.append(row)

    archived_ids = {row[1] for row in archive_candidates}
    all_5 = [row[1:] for row in raw_rows]
    archived_5 = [row[1:] for row in archive_candidates]
    retained_5 = [row[1:] for row in raw_rows if row[1] not in archived_ids]
    if not retained_5:
        raise ValueError('rotation_must_retain_at_least_one_attempt')

    pre_summary = _summarize_rows(all_5)
    archived_summary = _summarize_rows(archived_5)
    retained_summary = _summarize_rows(retained_5)

    # Assert exact conservation of counts, estimates, and holds.
    for kind in budget_mod.LIMITS:
        if pre_summary['counts'][kind] != retained_summary['counts'][kind] + archived_summary['counts'][kind]:
            raise ValueError(f'count_conservation_failed:{kind}')
        if pre_summary['estimates_1e7'][kind] != retained_summary['estimates_1e7'][kind] + archived_summary['estimates_1e7'][kind]:
            raise ValueError(f'estimate_conservation_failed:{kind}')
        if archived_summary['holds_1e7'][kind] != 0 or pre_summary['holds_1e7'][kind] != retained_summary['holds_1e7'][kind]:
            raise ValueError(f'hold_conservation_failed:{kind}')

    deductions, recommended_overrides, recommended_effective = _compute_recommended_limits(
        current_overrides, archived_summary
    )

    pin_reason_counts: dict[str, int] = {}
    for reason in pin_reasons.values():
        pin_reason_counts[reason] = pin_reason_counts.get(reason, 0) + 1

    capped_line_usage = {line: sublimits.usage(db, line) for line in capped_lines}
    return {
        'today_beijing': today_beijing.isoformat(),
        'cutoff_day': cutoff_day.isoformat(),
        'keep_days': keep_days,
        'target_max_rows': target_max_rows,
        'min_keep_recent': min_keep_recent,
        'has_sublimits': has_sublimits,
        'capped_lines': capped_lines,
        'capped_line_usage': capped_line_usage,
        'attributions': attributions,
        'total_rows': len(raw_rows),
        'pinned_count': len(pinned_rows),
        'pin_reason_counts': dict(sorted(pin_reason_counts.items())),
        'eligible_count': len(eligible_rows),
        'archived_rows': sorted(archived_5, key=lambda r: r[0]),
        'retained_rows': sorted(retained_5, key=lambda r: r[0]),
        'archived_ids': sorted(archived_ids),
        'pre_summary': pre_summary,
        'archived_summary': archived_summary,
        'retained_summary': retained_summary,
        'current_overrides': current_overrides,
        'deductions': deductions,
        'recommended_m4_limits_json': recommended_overrides,
        'recommended_effective_limits': recommended_effective,
        'within_target_after': len(retained_5) <= target_max_rows,
    }


def plan(
    journal_root: Path,
    anchor_path: Path,
    *,
    today_beijing: date | None = None,
    keep_days: int = DEFAULT_KEEP_DAYS,
    target_max_rows: int = DEFAULT_TARGET_MAX_ROWS,
    min_keep_recent: int = DEFAULT_MIN_KEEP_RECENT,
    current_limits_raw: str | None = None,
) -> dict:
    """Strictly read-only rotation plan and conservation preview."""
    today = today_beijing or datetime.now(BEIJING).date()
    db_path = Path(journal_root) / 'm4-outflows.sqlite'
    anchor = _read_anchor(Path(anchor_path))
    with closing(_connect_readonly(db_path)) as db:
        db.execute('BEGIN')
        producer_id, ledger_id, (count, digest), allocations = _verify_live_anchor(db, anchor)
        details = _classify_and_plan(
            db,
            today_beijing=today,
            keep_days=keep_days,
            target_max_rows=target_max_rows,
            min_keep_recent=min_keep_recent,
            current_limits_raw=current_limits_raw,
        )
    archived_count, archived_sha256 = budget_mod._journal_digest(details['archived_rows'])
    post_count, post_sha256 = budget_mod._journal_digest(details['retained_rows'])
    result = {
        'version': MANIFEST_VERSION,
        'mode': 'DRY_RUN_PLAN',
        'status': 'NOOP_ALREADY_WITHIN_TARGET' if archived_count == 0 else 'READY_FOR_APPROVED_ROTATION',
        'producer_id': producer_id,
        'ledger_id': ledger_id,
        'today_beijing': details['today_beijing'],
        'cutoff_day': details['cutoff_day'],
        'keep_days': details['keep_days'],
        'target_max_rows': details['target_max_rows'],
        'min_keep_recent': details['min_keep_recent'],
        'pre_anchor': {
            'state': anchor['state'],
            'attempt_count': count,
            'attempts_sha256': digest,
            'sublimits_sha256': allocations,
        },
        'post_preview': {
            'attempt_count': post_count,
            'attempts_sha256': post_sha256,
            'within_target': details['within_target_after'],
        },
        'archive_preview': {
            'archived_count': archived_count,
            'archived_sha256': archived_sha256,
            'pinned_count': details['pinned_count'],
            'pin_reason_counts': details['pin_reason_counts'],
            'eligible_count': details['eligible_count'],
        },
        'accounting': {
            'pre': details['pre_summary'],
            'archived': details['archived_summary'],
            'retained': details['retained_summary'],
            'capped_lines_preserved': details['capped_lines'],
            'current_overrides': details['current_overrides'],
            'limit_deductions': details['deductions'],
            'recommended_m4_limits_json': details['recommended_m4_limits_json'],
            'recommended_effective_limits': details['recommended_effective_limits'],
        },
    }
    result['plan_sha256'] = hashlib.sha256(compact(result, sort_keys=True)).hexdigest()
    return result


def _write_archive_sqlite(
    archive_db_path: Path,
    *,
    archived_rows: list[tuple[str, str, str, str, str | None]],
    archived_sublimits: list[tuple[str, str]],
    has_sublimits: bool,
    meta: dict,
) -> tuple[int, str, str]:
    fd = os.open(archive_db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(archive_db_path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10)) as conn:
        conn.execute('PRAGMA synchronous=FULL')
        with conn:
            conn.execute(
                'CREATE TABLE attempt('
                'id TEXT PRIMARY KEY,kind TEXT NOT NULL,input_sha TEXT NOT NULL,state TEXT NOT NULL,receipt TEXT)'
            )
            conn.executemany('INSERT INTO attempt VALUES(?,?,?,?,?)', archived_rows)
            if has_sublimits:
                conn.execute(
                    'CREATE TABLE attempt_sublimit(attempt_id TEXT PRIMARY KEY REFERENCES attempt(id),line TEXT NOT NULL)'
                )
                conn.executemany('INSERT INTO attempt_sublimit VALUES(?,?)', archived_sublimits)
            conn.execute('CREATE TABLE archive_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            conn.executemany(
                'INSERT INTO archive_meta VALUES(?,?)',
                [(k, v if type(v) is str else compact(v, sort_keys=True).decode()) for k, v in sorted(meta.items())],
            )
    _fsync_dir(archive_db_path.parent)
    with closing(_connect_readonly(archive_db_path)) as verify_conn:
        verify_conn.execute('BEGIN')
        count, digest = budget_mod.journal_state(verify_conn)
    return count, digest, _file_sha256(archive_db_path)


def _backup_live_sqlite(source_db: sqlite3.Connection, backup_path: Path) -> str:
    fd = os.open(backup_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(backup_path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10)) as target:
        target.execute('PRAGMA synchronous=FULL')
        source_db.backup(target)
    _fsync_dir(backup_path.parent)
    return _file_sha256(backup_path)


def _write_anchor_at(anchor_path: Path, value: dict) -> None:
    temporary = anchor_path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            json.dump(value, output)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(anchor_path)
        _fsync_dir(anchor_path.parent)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def rotate(
    journal_root: Path,
    anchor_path: Path,
    archive_dir: Path,
    *,
    approval_ref: str,
    apply: bool = False,
    today_beijing: date | None = None,
    keep_days: int = DEFAULT_KEEP_DAYS,
    target_max_rows: int = DEFAULT_TARGET_MAX_ROWS,
    min_keep_recent: int = DEFAULT_MIN_KEEP_RECENT,
    current_limits_raw: str | None = None,
) -> dict:
    """Execute an approved, backup-first, crash-safe ledger archive & rotation."""
    if not apply:
        raise ValueError('explicit_apply_flag_required_for_rotation')
    if type(approval_ref) is not str or not 1 <= len(approval_ref.strip()) <= 128:
        raise ValueError('explicit_approval_ref_required')
    if type(current_limits_raw) is not str or not current_limits_raw.strip():
        raise ValueError('explicit_current_limits_json_required')
    approval_ref = approval_ref.strip()
    # Validate current_limits_raw immediately before acquiring lock or touching files.
    budget_mod.m4_limit_overrides(current_limits_raw)
    archive_dir = Path(archive_dir)
    if archive_dir.exists() or archive_dir.is_symlink():
        raise ValueError('archive_dir_must_not_exist')

    journal_root = Path(journal_root)
    anchor_path = Path(anchor_path)
    db_path = journal_root / 'm4-outflows.sqlite'
    today = today_beijing or datetime.now(BEIJING).date()
    lock_path = anchor_path.parent / 'adoption.lock'

    with lock_path.open('a') as lock_handle:
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('adoption_lock_busy_stop_worker_first') from None

        anchor = _read_anchor(anchor_path)
        with closing(_connect_readwrite(db_path)) as db:
            # Phase A (read-only snapshot under adoption.lock): verify & plan, then end the
            # read transaction before sqlite3.Connection.backup() so backup() never contends
            # with an open write transaction on the same connection.
            db.execute('BEGIN')
            producer_id, ledger_id, (pre_count, pre_digest), pre_sublimits = _verify_live_anchor(db, anchor)
            details = _classify_and_plan(
                db,
                today_beijing=today,
                keep_days=keep_days,
                target_max_rows=target_max_rows,
                min_keep_recent=min_keep_recent,
                current_limits_raw=current_limits_raw,
            )
            db.rollback()
            archived_rows = details['archived_rows']
            if not archived_rows:
                return {
                    'version': MANIFEST_VERSION,
                    'status': 'NOOP_ALREADY_WITHIN_TARGET',
                    'ledger_id': ledger_id,
                    'attempt_count': pre_count,
                    'attempts_sha256': pre_digest,
                    'target_max_rows': target_max_rows,
                }

            rotation_id = uuid.uuid4().hex
            rotated_at_utc = datetime.now(timezone.utc).isoformat()
            archive_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
            _fsync_dir(archive_dir.parent)

            # Step 1: Full pre-rotation backup of live SQLite + adoption.json BEFORE any write.
            backup_db_path = archive_dir / 'pre-rotation-m4-outflows.sqlite'
            pre_backup_sha256 = _backup_live_sqlite(db, backup_db_path)
            with closing(_connect_readonly(backup_db_path)) as bconn:
                bconn.execute('BEGIN')
                if budget_mod.journal_state(bconn) != (pre_count, pre_digest):
                    raise ValueError('pre_rotation_backup_digest_mismatch')
                if sublimits.snapshot(bconn) != pre_sublimits:
                    raise ValueError('pre_rotation_backup_sublimits_mismatch')

            backup_anchor_path = archive_dir / 'pre-rotation-adoption.json'
            raw_anchor_bytes = anchor_path.read_bytes()
            fd = os.open(backup_anchor_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, 'wb') as out:
                out.write(raw_anchor_bytes)
                out.flush()
                os.fsync(out.fileno())
            _fsync_dir(archive_dir)
            pre_anchor_sha256 = _file_sha256(backup_anchor_path)

            # Step 2: Immutable archived-rows SQLite ledger.
            archived_id_set = set(details['archived_ids'])
            archived_sublimits = (
                sorted((aid, line) for aid, line in details['attributions'].items() if aid in archived_id_set)
                if details['has_sublimits']
                else []
            )
            archived_count_exp, archived_sha_exp = budget_mod._journal_digest(archived_rows)
            archived_db_path = archive_dir / 'archived-attempts.sqlite'
            archived_count, archived_sha256, archived_db_sha256 = _write_archive_sqlite(
                archived_db_path,
                archived_rows=archived_rows,
                archived_sublimits=archived_sublimits,
                has_sublimits=details['has_sublimits'],
                meta={
                    'version': MANIFEST_VERSION,
                    'rotation_id': rotation_id,
                    'approval_ref': approval_ref,
                    'producer_id': producer_id,
                    'ledger_id': ledger_id,
                    'rotated_at_utc': rotated_at_utc,
                    'today_beijing': details['today_beijing'],
                    'cutoff_day': details['cutoff_day'],
                    'pre_attempt_count': pre_count,
                    'pre_attempts_sha256': pre_digest,
                    'archived_count': archived_count_exp,
                    'archived_sha256': archived_sha_exp,
                    'current_overrides': details['current_overrides'],
                    'recommended_m4_limits_json': details['recommended_m4_limits_json'],
                },
            )
            if (archived_count, archived_sha256) != (archived_count_exp, archived_sha_exp):
                raise ValueError('archived_sqlite_verification_failed')

            # Step 3: Record ROTATE_INTENT manifest before mutating live store.
            manifest_path = archive_dir / 'archive-manifest.json'
            manifest = {
                'version': MANIFEST_VERSION,
                'state': 'ROTATE_INTENT',
                'rotation_id': rotation_id,
                'approval_ref': approval_ref,
                'producer_id': producer_id,
                'ledger_id': ledger_id,
                'rotated_at_utc': rotated_at_utc,
                'today_beijing': details['today_beijing'],
                'cutoff_day': details['cutoff_day'],
                'keep_days': details['keep_days'],
                'target_max_rows': details['target_max_rows'],
                'min_keep_recent': details['min_keep_recent'],
                'pre_anchor': {
                    'state': anchor['state'],
                    'attempt_count': pre_count,
                    'attempts_sha256': pre_digest,
                    'sublimits_sha256': pre_sublimits,
                },
                'files': {
                    'pre_rotation_sqlite': backup_db_path.name,
                    'pre_rotation_sqlite_sha256': pre_backup_sha256,
                    'pre_rotation_anchor': backup_anchor_path.name,
                    'pre_rotation_anchor_sha256': pre_anchor_sha256,
                    'archived_sqlite': archived_db_path.name,
                    'archived_sqlite_sha256': archived_db_sha256,
                },
                'archived': {
                    'attempt_count': archived_count,
                    'attempts_sha256': archived_sha256,
                    'sublimit_row_count': len(archived_sublimits),
                    'pinned_count': details['pinned_count'],
                    'pin_reason_counts': details['pin_reason_counts'],
                },
                'accounting': {
                    'pre': details['pre_summary'],
                    'archived': details['archived_summary'],
                    'retained': details['retained_summary'],
                    'capped_lines_preserved': details['capped_lines'],
                    'current_overrides': details['current_overrides'],
                    'limit_deductions': details['deductions'],
                    'recommended_m4_limits_json': details['recommended_m4_limits_json'],
                    'recommended_effective_limits': details['recommended_effective_limits'],
                },
            }
            _atomic_write_json(manifest_path, manifest, exclusive=True)

            # Step 4: Re-verify and mutate live SQLite inside BEGIN IMMEDIATE.
            db.execute('BEGIN IMMEDIATE')
            _, _, (check_count, check_digest), check_sublimits = _verify_live_anchor(db, anchor)
            if (check_count, check_digest) != (pre_count, pre_digest) or check_sublimits != pre_sublimits:
                db.rollback()
                raise ValueError('live_journal_changed_during_backup')
            id_params = [(aid,) for aid in details['archived_ids']]
            if details['has_sublimits']:
                db.executemany('DELETE FROM attempt_sublimit WHERE attempt_id=?', id_params)
            deleted = db.executemany('DELETE FROM attempt WHERE id=?', id_params).rowcount
            if deleted != archived_count:
                db.rollback()
                raise ValueError('live_delete_rowcount_mismatch')

            budget_mod._ensure_receipt_index(db)

            # Re-verify live rows, transfer validator, and exact conservation before COMMIT.
            post_count, post_digest = budget_mod.journal_state(db)
            if transfer.attempts(db) != (post_count, post_digest):
                db.rollback()
                raise ValueError('post_rotation_transfer_validation_failed')
            post_sublimits = sublimits.snapshot(db)
            for line in details['capped_lines']:
                if sublimits.usage(db, line) != details['capped_line_usage'][line]:
                    db.rollback()
                    raise ValueError(f'capped_sublimit_changed:{line}')

            # Two-store fence: WRITE_INTENT -> SQLite COMMIT -> ADOPTED (zero schema change).
            intent_anchor = dict(
                anchor,
                state='WRITE_INTENT',
                attempt_count=post_count,
                attempts_sha256=post_digest,
            )
            if post_sublimits is not None:
                intent_anchor['sublimits_sha256'] = post_sublimits
            _write_anchor_at(anchor_path, intent_anchor)
            db.commit()

        # Step 5: Finalize adoption.json state after SQLite COMMIT succeeded.
        final_state = sublimits.ADOPTED if 'sublimits_sha256' in intent_anchor else 'ADOPTED'
        final_anchor = dict(intent_anchor, state=final_state)
        _write_anchor_at(anchor_path, final_anchor)

        # Step 6: Finalize manifest as COMPLETE with post-rotation anchors.
        manifest['state'] = 'COMPLETE'
        manifest['post_anchor'] = {
            'state': final_state,
            'attempt_count': post_count,
            'attempts_sha256': post_digest,
            'sublimits_sha256': post_sublimits,
        }
        manifest['files']['post_live_sqlite_sha256'] = _file_sha256(db_path)
        _atomic_write_json(manifest_path, manifest)

    verification = verify(
        journal_root,
        anchor_path,
        archive_dir,
        current_limits_raw=None,
    )
    return {
        'version': MANIFEST_VERSION,
        'status': 'ROTATED_AND_VERIFIED',
        'rotation_id': rotation_id,
        'approval_ref': approval_ref,
        'archive_dir': str(archive_dir),
        'pre_attempt_count': pre_count,
        'archived_count': archived_count,
        'post_attempt_count': post_count,
        'within_target': post_count <= target_max_rows,
        'recommended_m4_limits_json': details['recommended_m4_limits_json'],
        'verification': verification,
    }


def verify(
    journal_root: Path,
    anchor_path: Path,
    archive_dir: Path,
    *,
    current_limits_raw: str | None = None,
) -> dict:
    """Strictly read-only independent audit of a completed archive rotation."""
    journal_root = Path(journal_root)
    anchor_path = Path(anchor_path)
    archive_dir = Path(archive_dir)
    manifest_path = archive_dir / 'archive-manifest.json'
    _check_regular_file(manifest_path, 'archive_manifest')
    manifest = json.loads(
        manifest_path.read_bytes(),
        object_pairs_hook=reject_duplicates(ValueError, 'duplicate_manifest_key'),
    )
    if type(manifest) is not dict or manifest.get('version') != MANIFEST_VERSION:
        raise ValueError('invalid_archive_manifest_version')
    if manifest.get('state') != 'COMPLETE':
        raise ValueError('archive_manifest_not_complete')

    files = manifest['files']
    if type(files) is not dict:
        raise ValueError('invalid_archive_manifest_files')
    pre_db_path = archive_dir / _safe_manifest_filename(files.get('pre_rotation_sqlite'), 'pre_rotation_sqlite')
    pre_anchor_path = archive_dir / _safe_manifest_filename(files.get('pre_rotation_anchor'), 'pre_rotation_anchor')
    archived_db_path = archive_dir / _safe_manifest_filename(files.get('archived_sqlite'), 'archived_sqlite')
    live_db_path = journal_root / 'm4-outflows.sqlite'

    raw_cutoff = manifest.get('cutoff_day')
    if type(raw_cutoff) is not str or not _DAY_RE.fullmatch(raw_cutoff):
        raise ValueError('invalid_manifest_cutoff_day')
    cutoff_day = date.fromisoformat(raw_cutoff)

    if _file_sha256(pre_db_path) != files['pre_rotation_sqlite_sha256']:
        raise ValueError('pre_rotation_sqlite_checksum_mismatch')
    if _file_sha256(pre_anchor_path) != files['pre_rotation_anchor_sha256']:
        raise ValueError('pre_rotation_anchor_checksum_mismatch')
    if _file_sha256(archived_db_path) != files['archived_sqlite_sha256']:
        raise ValueError('archived_sqlite_checksum_mismatch')

    pre_anchor = _read_anchor(pre_anchor_path)
    live_anchor = _read_anchor(anchor_path)

    with closing(_connect_readonly(pre_db_path)) as pre_db:
        pre_db.execute('BEGIN')
        _, pre_ledger_id, pre_state, pre_sublimits = _verify_live_anchor(pre_db, pre_anchor)
        pre_rows = pre_db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
        has_sublimits, pre_policies, pre_attributions = _load_sublimit_context(pre_db)
        uncapped_lines = {line for line, pol in pre_policies.items() if _is_uncapped_policy(pol)}
        capped_lines = sorted(set(pre_policies) - uncapped_lines)
        pre_capped_usage = {line: sublimits.usage(pre_db, line) for line in capped_lines}

    with closing(_connect_readonly(archived_db_path)) as arch_db:
        arch_db.execute('BEGIN')
        arch_count, arch_digest = budget_mod.journal_state(arch_db)
        if (arch_count, arch_digest) != (manifest['archived']['attempt_count'], manifest['archived']['attempts_sha256']):
            raise ValueError('archived_rows_digest_mismatch')
        arch_rows = arch_db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
        arch_sublimits = (
            dict(arch_db.execute('SELECT attempt_id,line FROM attempt_sublimit ORDER BY attempt_id').fetchall())
            if has_sublimits
            else {}
        )

    with closing(_connect_readonly(live_db_path)) as live_db:
        live_db.execute('BEGIN')
        _, live_ledger_id, live_state, live_sublimits = _verify_live_anchor(live_db, live_anchor)
        if not budget_mod._has_receipt_index(live_db):
            raise ValueError('live_receipt_index_missing')
        live_rows = live_db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
        live_capped_usage = {line: sublimits.usage(live_db, line) for line in capped_lines}
        _, _, live_attributions = _load_sublimit_context(live_db)

    if pre_ledger_id != live_ledger_id or pre_ledger_id != manifest['ledger_id']:
        raise ValueError('ledger_id_changed_across_rotation')
    if pre_state != (manifest['pre_anchor']['attempt_count'], manifest['pre_anchor']['attempts_sha256']):
        raise ValueError('pre_anchor_mismatch')
    if pre_sublimits != manifest['pre_anchor']['sublimits_sha256']:
        raise ValueError('pre_sublimits_mismatch')

    # Verify archived rows violate zero ADR-0003 / sublimits / cutoff-day pinning rules.
    for attempt_id, kind, _, state, raw_receipt in arch_rows:
        if state != 'RECEIVED':
            raise ValueError('archived_contains_unresolved_intent')
        if budget_mod._price_receipt(kind, raw_receipt) is None:
            raise ValueError('archived_contains_unpriceable_hold')
        if kind in _PINNED_KINDS:
            raise ValueError('archived_contains_non_overridable_kind')
        if has_sublimits and attempt_id in pre_attributions and pre_attributions[attempt_id] not in uncapped_lines:
            raise ValueError('archived_contains_capped_sublimit_row')
        receipt_obj = json.loads(raw_receipt)
        svc = receipt_obj.get('service') if type(receipt_obj) is dict else None
        if attempt_id.startswith(_PINNED_SERVICE_PREFIXES) or (type(svc) is str and svc in _PINNED_SERVICES):
            raise ValueError('archived_contains_non_overridable_service')
        row_day = _extract_row_day(attempt_id, receipt_obj)
        if row_day is not None and row_day >= cutoff_day:
            raise ValueError('archived_contains_recent_day_row')

    # Verify disjointness & exact union identity against pre-rotation snapshot.
    pre_map = {row[0]: row for row in pre_rows}
    arch_map = {row[0]: row for row in arch_rows}
    live_map = {row[0]: row for row in live_rows}
    if set(arch_map) & set(live_map):
        raise ValueError('archived_and_live_ids_overlap')
    for aid, row in arch_map.items():
        if pre_map.get(aid) != row:
            raise ValueError('archived_row_differs_from_pre_rotation')
        if has_sublimits and aid in pre_attributions and arch_sublimits.get(aid) != pre_attributions[aid]:
            raise ValueError('archived_sublimit_attribution_mismatch')

    expected_retained = {aid: row for aid, row in pre_map.items() if aid not in arch_map}
    archived_tr_groups = {
        _translation_request_key(aid) for aid in arch_map if _translation_request_key(aid) is not None
    }
    retained_tr_groups = {
        _translation_request_key(aid) for aid in expected_retained if _translation_request_key(aid) is not None
    }
    if archived_tr_groups & retained_tr_groups:
        raise ValueError('archived_splits_translation_group')
    exact_post_match = (live_state == (manifest['post_anchor']['attempt_count'], manifest['post_anchor']['attempts_sha256'])
                        and live_sublimits == manifest['post_anchor']['sublimits_sha256'])
    for aid, row in expected_retained.items():
        live_row = live_map.get(aid)
        if live_row is None:
            raise ValueError('retained_row_missing_or_modified_in_live')
        if exact_post_match or row[3] == 'RECEIVED':
            if live_row != row:
                raise ValueError('retained_row_missing_or_modified_in_live')
        elif live_row[:3] != row[:3]:
            raise ValueError('retained_row_missing_or_modified_in_live')
        if has_sublimits and aid in pre_attributions and live_attributions.get(aid) != pre_attributions[aid]:
            raise ValueError('retained_sublimit_attribution_mismatch')

    if exact_post_match:
        if set(live_map) != set(expected_retained):
            raise ValueError('live_set_differs_from_expected_retained')
        for line in capped_lines:
            if live_capped_usage[line] != pre_capped_usage[line]:
                raise ValueError(f'capped_line_usage_differs:{line}')
    elif live_state[0] < manifest['post_anchor']['attempt_count']:
        raise ValueError('live_attempt_count_regressed_below_post_anchor')

    # Exact accounting conservation check.
    pre_summary = _summarize_rows(pre_rows)
    arch_summary = _summarize_rows(arch_rows)
    retained_pre_summary = _summarize_rows(sorted(expected_retained.values(), key=lambda r: r[0]))
    for kind in budget_mod.LIMITS:
        if pre_summary['counts'][kind] != retained_pre_summary['counts'][kind] + arch_summary['counts'][kind]:
            raise ValueError(f'verify_count_conservation_failed:{kind}')
        if pre_summary['estimates_1e7'][kind] != retained_pre_summary['estimates_1e7'][kind] + arch_summary['estimates_1e7'][kind]:
            raise ValueError(f'verify_estimate_conservation_failed:{kind}')
        if arch_summary['holds_1e7'][kind] != 0 or pre_summary['holds_1e7'][kind] != retained_pre_summary['holds_1e7'][kind]:
            raise ValueError(f'verify_hold_conservation_failed:{kind}')

    limits_checked = False
    if current_limits_raw is not None:
        current_overrides = budget_mod.m4_limit_overrides(current_limits_raw)
        current_effective = _effective_limits(current_overrides)
        recommended_effective = manifest['accounting']['recommended_effective_limits']
        if type(recommended_effective) is not dict or set(recommended_effective) != set(budget_mod.M4_LIMIT_BOUNDS):
            raise ValueError('invalid_manifest_recommended_effective_limits')
        for key, rec_val in sorted(recommended_effective.items()):
            if type(rec_val) is not int or current_effective[key] > rec_val:
                raise ValueError(f'active_m4_limit_not_tightened:{key}')
        limits_checked = True

    return {
        'version': MANIFEST_VERSION,
        'result': 'BUDGET_ARCHIVE_VERIFY_OK',
        'rotation_id': manifest['rotation_id'],
        'ledger_id': live_ledger_id,
        'pre_attempt_count': pre_state[0],
        'archived_count': arch_count,
        'retained_pre_count': len(expected_retained),
        'live_attempt_count': live_state[0],
        'live_matches_post_anchor_exactly': exact_post_match,
        'live_receipt_index_present': True,
        'capped_lines_verified': capped_lines,
        'limits_tightening_verified': limits_checked,
    }


def prune_old_archives(
    archives_parent: Path,
    *,
    today_beijing: date | None = None,
    retention_days: int = DEFAULT_ARCHIVE_RETENTION_DAYS,
    apply: bool = False,
) -> dict:
    """#A05 SRE-08: identify (and when apply=True, prune) completed rotation archives older than retention_days.

    Only considers directories containing a verified `archive-manifest.json` (`MANIFEST_VERSION`)
    whose `today_beijing` is strictly older than `today - retention_days`. Never follows symlinks.
    """
    if type(retention_days) is not int or not 7 <= retention_days <= 3650:
        raise ValueError('retention_days_out_of_bounds')
    root = Path(archives_parent)
    today = today_beijing or datetime.now(BEIJING).date()
    cutoff = today - timedelta(days=retention_days)
    if not root.exists():
        return {'cutoff_beijing': cutoff.isoformat(), 'candidates': [], 'pruned': [], 'applied': bool(apply)}
    if root.is_symlink() or not root.is_dir():
        raise ValueError('archives_parent_must_be_real_directory')
    import shutil
    candidates: list[str] = []
    pruned: list[str] = []
    for child in sorted(root.iterdir()):
        if child.is_symlink() or not child.is_dir():
            continue
        manifest_path = child / 'archive-manifest.json'
        if not manifest_path.is_file() or manifest_path.is_symlink():
            continue
        try:
            doc = json.loads(
                manifest_path.read_bytes(),
                object_pairs_hook=reject_duplicates(ValueError, 'duplicate_manifest_key'),
            )
            day_str = doc.get('today_beijing') if isinstance(doc, dict) and doc.get('version') == MANIFEST_VERSION else None
            if type(day_str) is not str or not _DAY_RE.fullmatch(day_str):
                continue
            arch_day = date.fromisoformat(day_str)
        except (OSError, ValueError):
            continue
        if arch_day < cutoff:
            candidates.append(child.name)
            if apply:
                shutil.rmtree(child)
                pruned.append(child.name)
    return {
        'cutoff_beijing': cutoff.isoformat(),
        'candidates': candidates,
        'pruned': pruned,
        'applied': bool(apply),
    }


def auto_archive_if_needed(
    journal_root: Path,
    anchor_path: Path,
    archives_parent: Path,
    *,
    threshold_rows: int = DEFAULT_AUTO_ARCHIVE_THRESHOLD_ROWS,
    target_max_rows: int = DEFAULT_TARGET_MAX_ROWS,
    min_keep_recent: int = DEFAULT_MIN_KEEP_RECENT,
    keep_days: int = DEFAULT_KEEP_DAYS,
    retention_days: int = DEFAULT_ARCHIVE_RETENTION_DAYS,
    current_limits_raw: str | None = None,
    approval_ref: str = 'auto-maintenance-sre-08',
    apply: bool = False,
    today_beijing: date | None = None,
) -> dict:
    """#A05 SRE-08: threshold-gated maintenance check/rotation for `m4-outflows.sqlite`.

    Runs read-only `plan()` first; if `attempt_count < threshold_rows` (or nothing archivable),
    returns `status='BELOW_THRESHOLD'` / `'NOOP'` without touching the live journal. When
    `attempt_count >= threshold_rows` and `apply=True`, creates a timestamped immutable archive
    directory under `archives_parent`, runs backup-first `rotate()`, and prunes expired archives.
    """
    if type(threshold_rows) is not int or not 10 <= threshold_rows <= 1_000_000:
        raise ValueError('threshold_rows_out_of_bounds')
    today = today_beijing or datetime.now(BEIJING).date()
    preview = plan(
        journal_root,
        anchor_path,
        today_beijing=today,
        keep_days=keep_days,
        target_max_rows=target_max_rows,
        min_keep_recent=min_keep_recent,
        current_limits_raw=current_limits_raw,
    )
    total_rows = int(preview['pre_anchor']['attempt_count'])
    prune_info = prune_old_archives(
        archives_parent,
        today_beijing=today,
        retention_days=retention_days,
        apply=apply,
    )
    if total_rows < threshold_rows:
        return {
            'version': MANIFEST_VERSION,
            'status': 'BELOW_THRESHOLD',
            'attempt_count': total_rows,
            'threshold_rows': threshold_rows,
            'prune': prune_info,
        }
    if int(preview['archive_preview']['archived_count']) == 0:
        return {
            'version': MANIFEST_VERSION,
            'status': 'NO_ARCHIVABLE_ROWS',
            'attempt_count': total_rows,
            'threshold_rows': threshold_rows,
            'prune': prune_info,
        }
    if not apply:
        return {
            'version': MANIFEST_VERSION,
            'status': 'ROTATION_RECOMMENDED',
            'attempt_count': total_rows,
            'threshold_rows': threshold_rows,
            'archive_count': preview['archive_preview']['archived_count'],
            'recommended_m4_limits_json': preview['accounting']['recommended_m4_limits_json'],
            'prune': prune_info,
        }
    if current_limits_raw is None:
        raise ValueError('current_limits_required_for_auto_archive_apply')
    archives_parent = Path(archives_parent)
    archives_parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    archive_dir = archives_parent / f'm4-archive-{today.isoformat()}-{stamp}-{uuid.uuid4().hex[:8]}'
    rotated = rotate(
        journal_root,
        anchor_path,
        archive_dir,
        approval_ref=approval_ref,
        apply=True,
        today_beijing=today,
        keep_days=keep_days,
        target_max_rows=target_max_rows,
        min_keep_recent=min_keep_recent,
        current_limits_raw=current_limits_raw,
    )
    return {
        'version': MANIFEST_VERSION,
        'status': 'ROTATED',
        'attempt_count_before': total_rows,
        'threshold_rows': threshold_rows,
        'archive_dir': str(archive_dir),
        'rotation': rotated,
        'prune': prune_info,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest='command', required=True)

    def add_common(p: argparse.ArgumentParser, *, require_limits: bool = False) -> None:
        p.add_argument('--journal-root', type=Path, required=True, help='Directory holding m4-outflows.sqlite')
        p.add_argument('--anchor', type=Path, required=True, help='Path to control/budget/adoption.json')
        limits_group = p.add_mutually_exclusive_group(required=require_limits)
        limits_group.add_argument(
            '--current-limits-json',
            default=None,
            help="Explicit current CJ_M4_LIMITS_JSON string (pass '{}' when unset on host)",
        )
        limits_group.add_argument(
            '--common-env',
            type=Path,
            default=None,
            help='Read CJ_M4_LIMITS_JSON fail-closed from host common.env',
        )

    p_plan = sub.add_parser('plan', help='Read-only dry-run archive plan and conservation preview')
    add_common(p_plan, require_limits=False)
    p_plan.add_argument('--target-max-rows', type=int, default=DEFAULT_TARGET_MAX_ROWS)
    p_plan.add_argument('--min-keep-recent', type=int, default=DEFAULT_MIN_KEEP_RECENT)
    p_plan.add_argument('--keep-days', type=int, default=DEFAULT_KEEP_DAYS)
    p_plan.add_argument('--today', default=None, help='Override Beijing date YYYY-MM-DD (for drills/tests)')

    p_rot = sub.add_parser('rotate', help='Execute approved backup-first archive rotation')
    add_common(p_rot, require_limits=True)
    p_rot.add_argument('--archive-dir', type=Path, required=True, help='New non-existent directory for immutable archive')
    p_rot.add_argument('--approval-ref', required=True, help='JT approval / issue reference')
    p_rot.add_argument('--apply', action='store_true', help='Required explicit mutation confirmation flag')
    p_rot.add_argument('--target-max-rows', type=int, default=DEFAULT_TARGET_MAX_ROWS)
    p_rot.add_argument('--min-keep-recent', type=int, default=DEFAULT_MIN_KEEP_RECENT)
    p_rot.add_argument('--keep-days', type=int, default=DEFAULT_KEEP_DAYS)
    p_rot.add_argument('--today', default=None, help='Override Beijing date YYYY-MM-DD (for drills/tests)')

    p_ver = sub.add_parser('verify', help='Read-only independent audit of a completed archive directory')
    add_common(p_ver, require_limits=False)
    p_ver.add_argument('--archive-dir', type=Path, required=True)

    p_auto = sub.add_parser('auto', help='Threshold-gated periodic archive check/rotation & retention prune (#A05 SRE-08)')
    add_common(p_auto, require_limits=False)
    p_auto.add_argument('--archives-parent', type=Path, required=True)
    p_auto.add_argument('--threshold-rows', type=int, default=DEFAULT_AUTO_ARCHIVE_THRESHOLD_ROWS)
    p_auto.add_argument('--target-max-rows', type=int, default=DEFAULT_TARGET_MAX_ROWS)
    p_auto.add_argument('--min-keep-recent', type=int, default=DEFAULT_MIN_KEEP_RECENT)
    p_auto.add_argument('--keep-days', type=int, default=DEFAULT_KEEP_DAYS)
    p_auto.add_argument('--retention-days', type=int, default=DEFAULT_ARCHIVE_RETENTION_DAYS)
    p_auto.add_argument('--approval-ref', default='auto-maintenance-sre-08')
    p_auto.add_argument('--apply', action='store_true')
    p_auto.add_argument('--today', default=None)

    args = parser.parse_args(argv)
    resolved_limits = (
        read_limits_from_common_env(args.common_env)
        if args.common_env is not None
        else args.current_limits_json
    )
    if args.command == 'plan':
        today = date.fromisoformat(args.today) if args.today else None
        out = plan(
            args.journal_root,
            args.anchor,
            today_beijing=today,
            keep_days=args.keep_days,
            target_max_rows=args.target_max_rows,
            min_keep_recent=args.min_keep_recent,
            current_limits_raw=resolved_limits,
        )
    elif args.command == 'rotate':
        today = date.fromisoformat(args.today) if args.today else None
        out = rotate(
            args.journal_root,
            args.anchor,
            args.archive_dir,
            approval_ref=args.approval_ref,
            apply=args.apply,
            today_beijing=today,
            keep_days=args.keep_days,
            target_max_rows=args.target_max_rows,
            min_keep_recent=args.min_keep_recent,
            current_limits_raw=resolved_limits,
        )
    elif args.command == 'auto':
        today = date.fromisoformat(args.today) if args.today else None
        out = auto_archive_if_needed(
            args.journal_root,
            args.anchor,
            args.archives_parent,
            threshold_rows=args.threshold_rows,
            target_max_rows=args.target_max_rows,
            min_keep_recent=args.min_keep_recent,
            keep_days=args.keep_days,
            retention_days=args.retention_days,
            current_limits_raw=resolved_limits,
            approval_ref=args.approval_ref,
            apply=args.apply,
            today_beijing=today,
        )
    else:
        out = verify(
            args.journal_root,
            args.anchor,
            args.archive_dir,
            current_limits_raw=resolved_limits,
        )
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
