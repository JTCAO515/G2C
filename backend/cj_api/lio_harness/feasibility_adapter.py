"""Reuse `backend/feasibility/` (`OR-Tools 9.15` CP-SAT) for `trip_draft_plan` hard-feasibility checks (P1 #5).

Pure adapter: delegates time-window, transfer, and overlap solving directly to `cj_feasibility.rich_solver` without
reinventing a solver or duplicating scheduling math. Preserves `real_feasibility='UNKNOWN'` so conditional draft
checks are never presented as guaranteed real-world feasibility.

Pure and regex-free (respects the `lio_harness` single-table rule).
"""
from dataclasses import dataclass
from datetime import date
from threading import Event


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
    limits = rich_solver.Limits(
        max_seconds=max_seconds,
        max_deterministic_seconds=min(0.1, max_seconds),
    )
    result = rich_solver.solve(problem, limits, stop=Event() if stop is None else stop)
    return DraftFeasibilityResult(
        status=result.status,
        reason=result.reason,
        placements=tuple((p.item_id, p.day_index, p.start, p.end) for p in result.placements),
        unknown_transfers=result.unknown_transfers,
        solver_version=result.version,
        real_feasibility=result.real_feasibility,
    )
