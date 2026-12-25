"""#2690: the trip_save WritePort for one authenticated turn, outside the database-free harness.

The host supplies its guarded JourneyOps and the snapshot time used for edit_trip handles. Only the App
can decide a proposal. After an uncertain submission, use query with the original turn and action.
"""
from dataclasses import dataclass, field
from datetime import datetime
import json

from psycopg import OperationalError
from psycopg.errors import CheckViolation

from cj_agent.draft import trip_scope_for
from cj_message.needs_binding import needs_scope_for
from cj_trip.domain import CommitUnknown, Denied
from cj_trip.journey_ops import JourneyOps, WISH_OPS
from cj_trip.journey_tool import parse_arguments, tool_result

from .composition import CompositionUnavailable
from .journey_routes import default_trip_id
from .lio_harness.data import TurnRequest, WriteAction, WriteStatus, write_action
from .lio_harness.trip_edit import EDIT_TARGET

_UNKNOWN = WriteStatus('trip_save', '行程修改建议', 'submitted_unknown')
_UNAVAILABLE = (CommitUnknown, TimeoutError, ConnectionError, OperationalError)
_FAILED = {'declined': '旅客已拒绝这份建议。', 'expired': '这份建议已过期。', 'superseded': '这份建议已被替换。'}


def _uncertain(error):
    # libpq can lose a connection without a SQLSTATE. Other server errors (including authorization)
    # must reach the host; only connection loss, timeouts and shutdown make the answer unavailable.
    return (not isinstance(error, OperationalError) or error.sqlstate is None or error.sqlstate.startswith('08')
            or error.sqlstate in ('55P03', '57014', '57P01', '57P02'))


@dataclass(frozen=True)
class TripSavePort:
    request: TurnRequest
    journey: JourneyOps
    n: int
    handles_as_of: datetime | None
    _feasibility_box: list = field(default_factory=list, repr=False, compare=False, hash=False)
    _feasibility_by_action: dict = field(default_factory=dict, repr=False, compare=False, hash=False)

    def __post_init__(self):
        owner = self.request.account
        if self.journey.scope != trip_scope_for(owner) or self.journey.needs_scope not in (None, needs_scope_for(owner)):
            raise Denied('trip_save scope mismatch')

    def last_conflict_lines(self, *, locale: str = 'zh', action_id: str | None = None) -> tuple[str, ...]:
        """Return deterministic code-formatted feasibility conflict lines from the most recent propose() result.

        When `action_id` is supplied, reads strictly the feasibility attached to that action (preventing stale
        conflict leakage if a `TripSavePort` is ever reused). Supports real `JourneyOps.plan_feasibility()` dicts
        (`{'state': 'checked', 'findings': (Finding(level='conflict'),), 'notes': {'zh': ..., 'en': ...},
        'model_lines': ...}`) as well as object-style feasibility stubs.
        """
        if action_id is not None:
            feas = self._feasibility_by_action.get(action_id)
        else:
            feas = self._feasibility_box[-1] if self._feasibility_box else None
        if feas is None:
            return ()
        is_dict = isinstance(feas, dict)
        findings = (feas.get('findings') if is_dict else getattr(feas, 'findings', None)) or ()
        notes_map = (feas.get('notes') if is_dict else getattr(feas, 'notes', None))
        model_lines = (feas.get('model_lines') if is_dict else getattr(feas, 'model_lines', None)) or ()

        conflict_findings = []
        for finding in findings:
            f_is_dict = isinstance(finding, dict)
            level = (finding.get('level') if f_is_dict else getattr(finding, 'level', None))
            severity = (finding.get('severity') if f_is_dict else getattr(finding, 'severity', None))
            code = (finding.get('code') if f_is_dict else getattr(finding, 'code', None))
            is_conflict = (
                str(level or '').casefold() == 'conflict'
                or str(severity or '').upper() == 'CONFLICT'
                or code in ('closed_on_date', 'closed_weekday', 'after_last_service', 'window_conflict', 'overlap')
            )
            if is_conflict:
                conflict_findings.append(finding)

        if not conflict_findings:
            return ()

        lines: list[str] = []
        # 1. Prefer real localized notes from JourneyOps.plan_feasibility()['notes'][lang] when present.
        if isinstance(notes_map, dict):
            lang = 'zh' if str(locale or '').casefold().startswith('zh') else 'en'
            for note in (notes_map.get(lang) or notes_map.get('en') or notes_map.get('zh') or ()):
                clean = ' '.join(str(note).split())[:160]
                if clean and clean not in lines:
                    lines.append(clean)
        # 2. Fall back to model_lines (real JourneyOps check output).
        if not lines and model_lines:
            for ml in model_lines:
                clean = ' '.join(str(ml).split())[:160]
                if clean and clean not in lines:
                    lines.append(clean)
        # 3. Fall back to finding message/detail or check:code.
        if not lines:
            for finding in conflict_findings:
                f_is_dict = isinstance(finding, dict)
                msg = (
                    (finding.get('message') or finding.get('detail'))
                    if f_is_dict
                    else (getattr(finding, 'message', None) or getattr(finding, 'detail', None))
                )
                if not msg:
                    chk = finding.get('check') if f_is_dict else getattr(finding, 'check', None)
                    cd = finding.get('code') if f_is_dict else getattr(finding, 'code', None)
                    msg = f'{chk}:{cd}' if (chk and cd) else str(cd or chk or 'conflict')
                clean = ' '.join(str(msg).split())[:160]
                if clean and clean not in lines:
                    lines.append(clean)
        return tuple(lines[:4])

    def _action_id(self, action):
        # WriteAction carries no principal. Bind both reads and writes to the original account and message.
        if action.kind != 'trip_save' or action.key != write_action(self.request, 'trip_save', '', action.target, {}).key:
            raise Denied('not a trip_save action for this turn')
        return 'trip-ops-' + action.key[:32]

    def existing(self, action: WriteAction) -> WriteStatus | None:
        """None only if the original key is known to have no receipt."""
        return self._read(self._action_id(action), missing=None)

    def submit(self, action: WriteAction) -> WriteStatus:
        action_id = self._action_id(action)
        # A replay may carry invalid arguments or refer to handles removed by the original action.
        # Only a successful lookup with no record permits a first submission.
        existing = self._read(action_id, missing=None)
        if existing is not None:
            return existing
        try:
            ops = parse_arguments(action.payload)
        except ValueError:
            return WriteStatus('trip_save', '行程修改建议', 'failed', '行程修改的格式不正确。')
        try:
            # A delayed edit may not create a replacement journey after the original ended.
            editing = action.target == EDIT_TARGET
            if not editing:
                self._ensure_journey()
            result = self.journey.propose(run_id=self.request.run_id, n=self.n, ops=ops,
                                          message_scope=self.request.account, handles_as_of=self.handles_as_of,
                                          action_id=action_id, **({'require_shown_trip': True} if editing else {}))
        except CheckViolation as error:
            # 0068 rejects the host's URL-based MESSAGE scope. Never invent an alias or expose the failing row.
            if error.diag.constraint_name != 'cj_trip_ops_proposal_message_scope_check':
                raise
            raise CompositionUnavailable('trip_save: MESSAGE scope incompatible with journey storage') from None
        except _UNAVAILABLE as error:
            if not _uncertain(error):
                raise
            return _UNKNOWN
        if result.action_id != action_id:
            return _UNKNOWN
        # Another submission can win between the lookup and propose. Even a refusal such as
        # invalid can precede the engine's id_reused check. Prefer the winner if there is one.
        if result.state == 'not_saved':
            if result.reason == 'id_reused':
                return self._read(action_id)
            refusal = WriteStatus('trip_save', '行程修改建议', 'failed', json.loads(tool_result(result))['reason'])
            return self._read(action_id, missing=refusal)
        if result.state == 'proposed':
            feas = getattr(result, 'feasibility', None)
            if feas is not None:
                self._feasibility_by_action[action_id] = feas
                self._feasibility_box.append(feas)
            else:
                self._feasibility_by_action.pop(action_id, None)
                self._feasibility_box.clear()
            return self._read(action_id, result.proposal_ref)
        return _UNKNOWN

    def _ensure_journey(self):
        """#2644: the first travel turn has a container (JOURNEY@1 origin ``auto``, ADR-0014 decision 1). A
        traveler with no Trip yet gets an undated journey with none; the Trip's content still arrives only as a
        proposal the traveler confirms in the App. As the App's own ensure does, a Trip the default conversation
        already holds is adopted by copy (once), never rewritten."""
        self.journey.store.ensure(origin='auto', adopt_trip_id=default_trip_id(self.journey, self.request.account))

    def query(self, action: WriteAction) -> WriteStatus:
        return self._read(self._action_id(action))

    def _read(self, action_id, expected_ref=None, *, missing=_UNKNOWN):
        try:
            original = self.journey.query(action_id)
            if original is None:
                return missing
            if (original.action_id != action_id or original.state != 'proposed'
                    or not original.proposal_ref or (expected_ref is not None and original.proposal_ref != expected_ref)):
                return _UNKNOWN
            status = original.detail.get('status')
            if status == 'accepted':
                # The traveler may have chosen a subset. The proposal's full diff is not the accepted diff.
                return WriteStatus('trip_save', '旅客确认的行程改动', 'done')
            if status in _FAILED:
                return WriteStatus('trip_save', '行程修改建议', 'failed', _FAILED[status])
            if status != 'pending':
                return _UNKNOWN
            # A row can still say pending after its lifetime or journey ended. Only live proposals are shown.
            snapshot = self.journey.store.read_snapshot()
        except _UNAVAILABLE as error:
            if not _uncertain(error):
                raise
            return _UNKNOWN
        if snapshot is None or not any(p.proposal_id == original.proposal_ref for p in snapshot.proposals):
            return _UNKNOWN
        # Only describe the original category. The diff also contains private free text and internal ids.
        kinds = {entry['kind'] for entry in original.diff}
        label = '行程修改建议'
        if kinds and kinds <= WISH_OPS:
            label = '想去清单的修改建议'
        elif kinds == {'set_fact'}:
            label = '出行信息的修改建议'
        return WriteStatus('trip_save', label, 'proposed')
