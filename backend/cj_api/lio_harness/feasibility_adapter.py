"""Reuse `backend/feasibility/` (`OR-Tools 9.15` CP-SAT) for `trip_draft_plan` hard-feasibility checks (P1 #5).

Pure adapter: delegates time-window, transfer, and overlap solving directly to `cj_feasibility.rich_solver` without
reinventing a solver or duplicating scheduling math. Preserves `real_feasibility='UNKNOWN'` so conditional draft
checks are never presented as guaranteed real-world feasibility.

Pure and regex-free (respects the `lio_harness` single-table rule).
"""
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from threading import Event, Semaphore
import time

# Process-local serialization for CP-SAT so concurrent planning calls cannot saturate both vCPUs on 2C8G ECS
# (cross-review Opus C5 / GPT §3.6). Wait time is deducted from the per-turn solve budget.
_CPSAT_SEMAPHORE = Semaphore(1)
_MIN_SOLVE_REMAINING_SECONDS = 0.02


@dataclass(frozen=True)
class FactDependency:
    """BDG-lite revision pin binding a verified trip/proposal to an underlying FactCard version (Opus §1.3 / GPT §1.1)."""
    fact_key: str
    fact_sha256: str
    hard_deadline: str | None = None  # ISO YYYY-MM-DD when known
    place_id: str | None = None


def _coerce_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        return date.fromisoformat(value.strip()[:10])
    raise ValueError('unsupported date value')


def fact_card_revision_sha256(card) -> str:
    """Stable content revision digest for a FactCard (covers values, review/deadline, text, summary, conditions,
    unknowns, and sources so any prose or rule update invalidates cached feasibility)."""
    payload = {
        'key': getattr(card, 'key', ''),
        'verified_on': str(getattr(card, 'verified_on', '') or ''),
        'review_on': str(getattr(card, 'review_on', '') or ''),
        'hard_deadline': str(getattr(card, 'hard_deadline', '') or ''),
        'values': getattr(card, 'values', None),
        'text': getattr(card, 'text', None),
        'summary': getattr(card, 'summary', None),
        'conditions': getattr(card, 'conditions', None),
        'unknowns': getattr(card, 'unknowns', None),
        'sources': getattr(card, 'sources', None),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def check_fact_dependencies(dependencies, current_cards_by_key, *, today: date | None = None) -> dict:
    """Detect stale, expired, or removed FactCard dependencies for a previously checked/signed trip.

    Returns {'status': 'VALID' | 'STALE', 'real_feasibility': 'UNKNOWN', 'stale_keys': [...], 'reasons': {...}}.
    """
    stale_keys: list[str] = []
    reasons: dict[str, str] = {}
    today_date = _coerce_date(today) if today is not None else None
    for dep in dependencies or ():
        card = current_cards_by_key.get(dep.fact_key)
        if card is None:
            stale_keys.append(dep.fact_key)
            reasons[dep.fact_key] = 'fact_missing'
            continue
        current_sha = fact_card_revision_sha256(card)
        if current_sha != dep.fact_sha256:
            stale_keys.append(dep.fact_key)
            reasons[dep.fact_key] = 'fact_revision_changed'
            continue
        if today_date is not None and dep.hard_deadline:
            try:
                if today_date >= _coerce_date(dep.hard_deadline):
                    stale_keys.append(dep.fact_key)
                    reasons[dep.fact_key] = 'fact_hard_expired'
                    continue
            except ValueError:
                stale_keys.append(dep.fact_key)
                reasons[dep.fact_key] = 'invalid_deadline'
                continue
        card_deadline = getattr(card, 'hard_deadline', None)
        if today_date is not None and card_deadline is not None:
            try:
                parsed_deadline = _coerce_date(card_deadline)
                if parsed_deadline is not None and today_date >= parsed_deadline:
                    stale_keys.append(dep.fact_key)
                    reasons[dep.fact_key] = 'fact_hard_expired'
            except ValueError:
                stale_keys.append(dep.fact_key)
                reasons[dep.fact_key] = 'invalid_deadline'
    return {
        'status': 'STALE' if stale_keys else 'VALID',
        'real_feasibility': 'UNKNOWN',
        'stale_keys': tuple(sorted(set(stale_keys))),
        'reasons': reasons,
    }


@dataclass(frozen=True)
class DraftVisitSpec:
    """One proposed draft stop with explicit time windows (seconds since day-1 00:00)."""
    item_id: str
    day_index: int
    duration_seconds: int
    windows: tuple  # ((start_sec, end_sec), ...)
    fixed_start_seconds: int | None = None
    closed_weekdays: tuple = ()  # ISO weekdays (1=Mon..7=Sun)


@dataclass(frozen=True)
class DraftTransferSpec:
    origin: str
    destination: str
    seconds: int | None


@dataclass(frozen=True)
class DraftFeasibilityResult:
    status: str  # 'CONDITIONAL_SCHEDULE' | 'CONFLICT' | 'TIMEOUT' | 'UNKNOWN' | 'UNAVAILABLE'
    reason: str
    placements: tuple = ()
    closed_conflicts: tuple = ()
    unknown_transfers: tuple = ()
    solver_version: str | None = None
    real_feasibility: str = 'UNKNOWN'

    def to_trace(self) -> dict:
        return {
            'status': self.status,
            'reason': self.reason,
            'placements': [
                {'item_id': p[0], 'day_index': p[1], 'start': p[2], 'end': p[3]}
                for p in self.placements
            ],
            'closed_conflicts': list(self.closed_conflicts),
            'unknown_transfers': [list(pair) for pair in self.unknown_transfers],
            'solver_version': self.solver_version,
            'real_feasibility': self.real_feasibility,
        }


def check_draft_feasibility(
    day_count: int,
    visits,
    transfers=(),
    *,
    start_date: date | None = None,
    time_quantum: int = 60,
    max_seconds: float = 0.5,
    stop: Event | None = None,
) -> DraftFeasibilityResult:
    """Validate draft stops for closed weekdays, time windows, overlaps, and transfers using `cj_feasibility.rich_solver`."""
    visit_list = tuple(visits)
    transfer_list = tuple(transfers)
    if not visit_list:
        return DraftFeasibilityResult('UNKNOWN', 'EMPTY_VISITS')

    # Closed-weekday pre-check when explicit trip start_date is supplied (matches `plan_check` semantics: 1=Mon..7=Sun).
    closed_conflicts = []
    if start_date is not None:
        if type(start_date) is str:
            start_date = date.fromisoformat(start_date)
        for v in visit_list:
            if not v.closed_weekdays:
                continue
            if not (type(v.day_index) is int and 1 <= v.day_index <= day_count):
                continue
            visit_day = date.fromordinal(start_date.toordinal() + v.day_index - 1)
            if visit_day.isoweekday() in v.closed_weekdays:
                closed_conflicts.append(v.item_id)
    if closed_conflicts:
        return DraftFeasibilityResult(
            status='CONFLICT',
            reason='CLOSED_WEEKDAY_CONFLICT',
            closed_conflicts=tuple(sorted(set(closed_conflicts))),
            solver_version='closed_weekday_guard',
            real_feasibility='UNKNOWN',
        )

    try:
        from cj_feasibility import rich_solver
    except ModuleNotFoundError as exc:
        if exc.name and (exc.name.startswith('ortools') or exc.name.startswith('cj_feasibility')):
            return DraftFeasibilityResult('UNAVAILABLE', 'ORTOOLS_UNAVAILABLE')
        raise

    solver_visits = tuple(
        rich_solver.Visit(
            item_id=v.item_id,
            day_index=v.day_index,
            duration=v.duration_seconds,
            windows=tuple(rich_solver.Window(int(lo), int(hi)) for lo, hi in v.windows),
            fixed_start=v.fixed_start_seconds,
        )
        for v in visit_list
    )
    solver_transfers = tuple(
        rich_solver.Transfer(origin=t.origin, destination=t.destination, seconds=t.seconds)
        for t in transfer_list
    )
    problem = rich_solver.Problem(
        day_count=day_count,
        visits=solver_visits,
        transfers=solver_transfers,
        time_quantum=time_quantum,
    )
    queue_start = time.monotonic()
    wait_budget = max(0.0, float(max_seconds))
    acquired = _CPSAT_SEMAPHORE.acquire(timeout=wait_budget)
    if not acquired:
        return DraftFeasibilityResult(
            status='TIMEOUT',
            reason='QUEUE_BUDGET_EXHAUSTED',
            solver_version='cpsat_semaphore_guard',
            real_feasibility='UNKNOWN',
        )
    try:
        elapsed = time.monotonic() - queue_start
        remaining = wait_budget - elapsed
        if remaining < _MIN_SOLVE_REMAINING_SECONDS:
            return DraftFeasibilityResult(
                status='TIMEOUT',
                reason='QUEUE_BUDGET_EXHAUSTED',
                solver_version='cpsat_semaphore_guard',
                real_feasibility='UNKNOWN',
            )
        limits = rich_solver.Limits(
            max_seconds=remaining,
            max_deterministic_seconds=min(0.1, remaining),
        )
        result = rich_solver.solve(problem, limits, stop=Event() if stop is None else stop)
    finally:
        _CPSAT_SEMAPHORE.release()
    return DraftFeasibilityResult(
        status=result.status,
        reason=result.reason,
        placements=tuple((p.item_id, p.day_index, p.start, p.end) for p in result.placements),
        unknown_transfers=result.unknown_transfers,
        solver_version=result.version,
        real_feasibility=result.real_feasibility,
    )
