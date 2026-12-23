"""Sleep-time offline memory consolidation (#3589 Milestone C), reusing `memory_jobs` / `run_worker`.

No Procrastinate or new queue/daemon is introduced: `build_consolidation_job()` produces a versioned job payload
for the existing `memory_jobs` + `run_worker` pipeline, and `consolidate()` is a pure deterministic transition:
1. Respects `user_locked` / deleted tombstones strictly: a locked/deleted memory can NEVER be resurrected across
   any number of consolidation or replay cycles (matched by `id` or `(subject, slot, normalized_text)`).
2. Auto-expires `day_exception` (including missing `expires_at`), `journey`, and any record with `expires_at < as_of`.
3. Deduplicates exact repeats and resolves same-`(subject, slot)` conflicts via `temporal.superseded_by` while
   never letting `inferred_pending` overwrite `user_confirmed` or `user_stated`.
4. Refreshes the deterministic `"What Lio knows about you"` summary strictly from active `self` records with
   `user_confirmed` / `user_stated` provenance (never `turn_only`, `companion`, `gift_recipient`, `inferred_pending`,
   expired, superseded, or tombstoned records).
5. Emits lightweight `memory_toast` candidates only for meaningful long-term self updates/consolidations.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime

from cj_api.lio_memory_v2 import (
    PROVENANCE_RANK,
    MemoryRecord,
    TemporalValidity,
    can_persist_long_term_self,
    enforce_write_isolation,
    normalize_memory_text,
)

JOB_VERSION = 'MEMORY-CONSOLIDATE@1'
TRIGGERS = ('idle', 'post_trip', 'manual')


def _coerce_day(value, label):
    if isinstance(value, datetime):
        return value.date()
    if type(value) is date:
        return value
    if type(value) is str:
        return date.fromisoformat(value)
    raise ValueError(f'{label} must be a date or ISO date string')


@dataclass(frozen=True)
class Tombstone:
    """Permanent marker for a user-deleted or `user_locked` memory that consolidation must never resurrect."""
    record_id: str
    subject: str
    slot: str
    normalized_text: str
    locked_at: date | None = None
    reason: str = 'user_locked'

    def __post_init__(self):
        object.__setattr__(self, 'record_id', str(self.record_id).strip())
        object.__setattr__(self, 'subject', str(self.subject).strip())
        object.__setattr__(self, 'slot', str(self.slot).strip())
        object.__setattr__(self, 'normalized_text', normalize_memory_text(self.normalized_text))
        if self.locked_at is not None:
            object.__setattr__(self, 'locked_at', _coerce_day(self.locked_at, 'locked_at'))


@dataclass(frozen=True)
class ConsolidationResult:
    """Deterministic output of one sleep-time consolidation pass."""
    records: tuple
    active_records: tuple
    tombstones: tuple
    merged_ids: tuple
    superseded_pairs: tuple  # ((old_id, new_id), ...)
    expired_ids: tuple
    blocked_resurrections: tuple
    summary_items: tuple  # ((slot, text, scope, provenance), ...)
    toast_candidates: tuple  # dicts matching blocks.1 `memory_toast`
    as_of: date
    trigger: str
    version: str = JOB_VERSION
    pending_records: tuple = ()


def _tombstone_from_record(record: MemoryRecord, as_of: date) -> Tombstone:
    return Tombstone(
        record_id=record.id,
        subject=record.subject,
        slot=record.slot,
        normalized_text=normalize_memory_text(record.text),
        locked_at=as_of,
        reason='user_locked' if record.user_locked else 'deleted',
    )


def _merge_tombstones(explicit_tombstones, records, as_of):
    by_key = {}
    for raw in (*explicit_tombstones,):
        if not isinstance(raw, Tombstone):
            raise TypeError('tombstones must contain Tombstone instances')
        key = (raw.record_id, raw.subject, raw.slot, raw.normalized_text)
        by_key[key] = raw
    for rec in records:
        if rec.is_tombstone():
            stone = _tombstone_from_record(rec, as_of)
            key = (stone.record_id, stone.subject, stone.slot, stone.normalized_text)
            by_key.setdefault(key, stone)
    ordered = tuple(sorted(by_key.values(), key=lambda t: (t.subject, t.slot, t.normalized_text, t.record_id)))
    locked_ids = {t.record_id for t in ordered if t.record_id}
    locked_fingerprints = {(t.subject, t.slot, t.normalized_text) for t in ordered if t.normalized_text}
    return ordered, locked_ids, locked_fingerprints


def _authority_key(record: MemoryRecord):
    vf = record.temporal.valid_from or date.min
    return (
        PROVENANCE_RANK[record.provenance],
        vf.toordinal(),
        record.version,
        record.source_version,
        record.id,
    )


def _build_toast(record: MemoryRecord, *, superseded_old_id: str | None = None):
    summary = (
        f'Updated saved preference ({record.slot}): {record.text}'
        if superseded_old_id is not None
        else f'Remembered preference ({record.slot}): {record.text}'
    )
    summary = ' '.join(summary.split())
    if len(summary) > 120:
        summary = summary[:117] + '...'
    raw_id = f'toast_{record.id}'.casefold()
    safe_id = ''.join(ch if ch.isascii() and (('a' <= ch <= 'z') or ch.isdigit() or ch in '_-') else '_' for ch in raw_id)[:64]
    if not safe_id or not safe_id[0].isalnum():
        safe_id = 'toast_mem'
    return {
        'type': 'memory_toast',
        'toast_id': safe_id,
        'summary': summary,
        'scope': record.scope,
        'subject': record.subject,
        'actions': ['undo', 'dismiss'],
    }


def consolidate(
    records,
    *,
    tombstones=(),
    as_of: date,
    trigger: str = 'idle',
    prior_active_ids=(),
) -> ConsolidationResult:
    """Run one pure, idempotent sleep-time consolidation cycle.

    Re-running `consolidate()` on its own output (or with replayed pre-delete snapshots) preserves every tombstone,
    keeps `superseded_by` links stable, expires overdue `day_exception`/`journey` records, and never resurrects locked
    or deleted items.
    """
    if trigger not in TRIGGERS:
        raise ValueError(f'unsupported trigger: {trigger!r}')
    ref_day = _coerce_day(as_of, 'as_of')
    incoming = tuple(records)
    merged_tombstones, locked_ids, locked_fps = _merge_tombstones(tombstones, incoming, ref_day)

    prior_ids = frozenset(prior_active_ids)
    kept_records = {}
    pending_records = []
    blocked = []
    expired_ids = []
    merged_ids = []
    superseded_pairs = []
    candidates_by_group = {}
    yesterday = date.fromordinal(ref_day.toordinal() - 1)

    def _expire_temporal(temporal: TemporalValidity, *, prefer_valid_from: bool = False) -> TemporalValidity:
        if temporal.expires_at is not None and temporal.expires_at < ref_day:
            return temporal
        if prefer_valid_from and temporal.valid_from is not None and temporal.valid_from < ref_day:
            new_exp = temporal.valid_from
        else:
            new_exp = yesterday
        # Clamp valid_from <= new_exp so TemporalValidity invariant holds and expiry persists across replays.
        new_vf = new_exp if (temporal.valid_from is not None and temporal.valid_from > new_exp) else temporal.valid_from
        return replace(temporal, valid_from=new_vf, expires_at=new_exp)

    # Preserve input records uniquely by ID (preferring tombstones / higher authority if duplicate IDs are replayed).
    for raw in incoming:
        if raw.is_tombstone():
            rec = raw
        else:
            # Pass raw.temporal.valid_from (never ref_day) so missing-expires_at records are never renewed to today.
            rec = enforce_write_isolation(raw, today=raw.temporal.valid_from)
        raw_fp = (raw.subject, raw.slot, normalize_memory_text(raw.text))
        fp = (rec.subject, rec.slot, normalize_memory_text(rec.text))
        is_locked_match = rec.id in locked_ids or raw_fp in locked_fps or fp in locked_fps
        if rec.is_tombstone() or is_locked_match:
            if not rec.is_tombstone():
                blocked.append(rec.id)
            tombstoned = replace(rec, user_locked=True, deleted=True)
            kept_records[rec.id] = tombstoned
            continue
        if rec.scope == 'turn_only':
            continue
        if rec.temporal.superseded_by is not None:
            kept_records[rec.id] = rec
            continue
        if rec.temporal.is_expired(ref_day):
            expired_ids.append(rec.id)
            kept_records[rec.id] = rec
            continue
        # Future-dated records are not yet active and must not be falsely reported expired today.
        if rec.temporal.valid_from is not None and rec.temporal.valid_from > ref_day:
            if rec.scope == 'day_exception' and raw.temporal.expires_at is None:
                kept_records[rec.id] = replace(rec, temporal=raw.temporal)
            else:
                kept_records[rec.id] = rec
            continue
        # Expire missing-expires_at day_exception records BEFORE allowing enforce_write_isolation to fill ref_day.
        if (raw.scope == 'day_exception' and raw.temporal.expires_at is None) or (
            rec.scope == 'day_exception' and rec.temporal.expires_at is None
        ):
            expired_ids.append(rec.id)
            kept_records[rec.id] = replace(
                rec,
                scope='day_exception',
                temporal=_expire_temporal(rec.temporal, prefer_valid_from=True),
            )
            continue
        # On post_trip consolidation, expire journey records lacking an explicit future expires_at.
        if trigger == 'post_trip' and rec.scope == 'journey' and (
            raw.temporal.expires_at is None or raw.temporal.expires_at <= ref_day
        ):
            expired_ids.append(rec.id)
            kept_records[rec.id] = replace(rec, temporal=_expire_temporal(rec.temporal))
            continue
        prev = kept_records.get(rec.id)
        if prev is not None and prev.is_tombstone():
            blocked.append(rec.id)
            continue
        kept_records[rec.id] = rec
        # Keep inferred_pending records isolated in pending_records so callers never treat them as confirmed facts.
        if rec.provenance == 'inferred_pending':
            pending_records.append(rec)
            continue
        group_key = (rec.subject, rec.slot)
        candidates_by_group.setdefault(group_key, []).append(rec)

    active_records = []
    superseded_by_winner = {}
    for group_key in sorted(candidates_by_group):
        # Deduplicate exact same record IDs inside the group after tombstone check.
        unique_group = list({rec.id: rec for rec in candidates_by_group[group_key]}.values())
        ranked = sorted(unique_group, key=_authority_key, reverse=True)
        winner = ranked[0]
        winner_norm = normalize_memory_text(winner.text)
        active_records.append(winner)
        for loser in ranked[1:]:
            loser_norm = normalize_memory_text(loser.text)
            if loser_norm == winner_norm:
                merged_ids.append(loser.id)
            else:
                superseded_pairs.append((loser.id, winner.id))
                superseded_by_winner.setdefault(winner.id, loser.id)
            updated_temporal = replace(loser.temporal, superseded_by=winner.id)
            kept_records[loser.id] = replace(loser, temporal=updated_temporal)

    active_records.sort(key=lambda r: (r.subject, r.scope, r.slot, r.id))
    pending_unique = list({rec.id: rec for rec in pending_records}.values())
    pending_unique.sort(key=lambda r: (r.subject, r.scope, r.slot, r.id))
    all_records = tuple(sorted(kept_records.values(), key=lambda r: (r.subject, r.slot, r.id)))

    # Refresh "What Lio knows about you": strictly active self records with confirmed/stated provenance.
    summary_items = tuple(
        (rec.slot, rec.text, rec.scope, rec.provenance)
        for rec in active_records
        if rec.subject == 'self'
        and rec.scope in ('long_term', 'journey', 'day_exception')
        and rec.provenance in ('user_confirmed', 'user_stated')
    )

    toasts = []
    for rec in active_records:
        if not can_persist_long_term_self(rec):
            continue
        if rec.id in superseded_by_winner or (prior_ids and rec.id not in prior_ids):
            toasts.append(_build_toast(rec, superseded_old_id=superseded_by_winner.get(rec.id)))

    return ConsolidationResult(
        records=all_records,
        active_records=tuple(active_records),
        tombstones=merged_tombstones,
        merged_ids=tuple(sorted(set(merged_ids))),
        superseded_pairs=tuple(sorted(set(superseded_pairs))),
        expired_ids=tuple(sorted(set(expired_ids))),
        blocked_resurrections=tuple(sorted(set(blocked))),
        summary_items=summary_items,
        toast_candidates=tuple(toasts),
        as_of=ref_day,
        trigger=trigger,
        pending_records=tuple(pending_unique),
    )


def format_known_summary(result: ConsolidationResult, *, locale: str = 'en') -> str:
    """Render the refreshed `What Lio knows about you` summary from a `ConsolidationResult`."""
    zh = str(locale or '').casefold().startswith('zh')
    if not result.summary_items:
        return 'Lio 目前没有记住你的长期偏好。' if zh else 'Lio has no saved personal preferences for you right now.'
    heading = 'Lio 对你的了解' if zh else 'What Lio knows about you'
    scope_labels = (
        {'long_term': '长期', 'journey': '本趟行程', 'day_exception': '今日临时'}
        if zh
        else {'long_term': 'long-term', 'journey': 'this trip', 'day_exception': 'today only'}
    )
    lines = [heading]
    for slot, text, scope, _provenance in result.summary_items:
        lines.append(f'- {slot}: {text} ({scope_labels[scope]})')
    return '\n'.join(lines)


def build_consolidation_job(account_scope: str, *, trigger: str = 'idle', as_of: date, cursor_epoch: int = 0) -> dict:
    """Build a job descriptor for the existing `memory_jobs` / `run_worker` pipeline (no Procrastinate)."""
    if type(account_scope) is not str or not account_scope.strip():
        raise ValueError('account_scope must be a non-empty string')
    if trigger not in TRIGGERS:
        raise ValueError(f'unsupported trigger: {trigger!r}')
    if type(cursor_epoch) is not int or cursor_epoch < 0:
        raise ValueError('cursor_epoch must be a non-negative int')
    ref_day = _coerce_day(as_of, 'as_of')
    return {
        'version': JOB_VERSION,
        'queue': 'memory_jobs',
        'runner': 'run_worker',
        'account_scope': account_scope.strip(),
        'trigger': trigger,
        'as_of': ref_day.isoformat(),
        'cursor_epoch': cursor_epoch,
        'respects_user_locked': True,
    }
