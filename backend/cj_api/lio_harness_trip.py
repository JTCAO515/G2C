"""#2644: what the new Lio chain reads of the traveler's journey (HarnessState's `trip_snapshot` and `trip_changes`).

Read only, on the account's own runtime connection, and only while CJ_LIO_HARNESS_TRIP_READ is 1: off, nothing is opened
and both hooks answer as if there were none. The lines are cj_trip's own (`JourneyOps.prompt_file`,
`JourneyOps.changes_since`): missing trip facts are written as unknown and no internal id appears. A read that fails
costs the turn its trip section, never its answer.
"""
import logging

from .lio_harness.data import ToolResult, TripFile, WriteStatus, write_action
from .lio_harness.ports import perform
from .lio_harness.switch import trip_edit_enabled, trip_read_enabled
from .lio_harness.trip_edit import ACCEPTED, EDIT_TARGET, NOT_SAVED, PROPOSED, UNAVAILABLE, UNKNOWN, proposed_replacing

_audit = logging.getLogger('cj_usage.audit')


def _default_plan_facts(today=None):
    """Build a real `plan_facts(topic, subject) -> FactValues | None` callable for `cj_feasibility.plan_check`
    backed by `cj_fact.card_lookup.card_for_place` and `cj_fact.card.values_on` (P0-3 fix)."""
    try:
        from cj_fact.card import values_on
        from cj_fact.card_lookup import card_for_place
        from cj_feasibility.plan_check import FactValues
        if today is None:
            from datetime import datetime
            from zoneinfo import ZoneInfo
            today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    except Exception:
        return None

    def lookup_facts(topic, subject):
        if topic not in ('hours', 'booking', 'closed') or not isinstance(subject, dict):
            return None
        city = subject.get('city')
        if isinstance(city, dict):
            city = city.get('name') or city.get('en') or city.get('zh') or city.get('adcode')
        place = subject.get('place') if isinstance(subject.get('place'), dict) else {}
        names = [
            subject.get('title'),
            subject.get('name'),
            place.get('name_zh'),
            place.get('name_en'),
            place.get('name'),
        ]
        names = [n for n in names if isinstance(n, str) and n.strip()]
        if not names:
            return None
        try:
            card = card_for_place(city, *names)
            if card is None:
                return None
            vals = values_on(card, today)
            if not vals:
                return None
            return FactValues(key=card.key, values=dict(vals))
        except Exception:
            return None

    return lookup_facts


def _ops(database, scope, *, observed_records=None, today=None):
    from cj_agent.draft import trip_scope_for
    from cj_message.needs_binding import needs_scope_for
    from cj_trip.journey import JourneyConfirm, JourneyStore
    from cj_trip.journey_ops import JourneyOps
    from cj_trip.postgres import Repository

    repository = Repository(lambda: database.connect(scope), trip_scope_for(scope), confirm=JourneyConfirm(),
                            structured=True, calendar=True, rich=True)
    verify_place = None
    if observed_records:
        try:
            from cj_trip.journey_places import observed_place_verifier
            verify_place = observed_place_verifier(observed_records)
        except Exception:
            verify_place = None
    # The key signs confirmations; this object never issues or checks one.
    return JourneyOps(
        JourneyStore(repository),
        key=b'read-only: no confirmation is made here',
        needs_scope=needs_scope_for(scope),
        verify_place=verify_place,
        plan_facts=_default_plan_facts(today),
    )


def _failed(what, error):
    from cj_agent.worker import _NEVER_SWALLOWED
    if isinstance(error, _NEVER_SWALLOWED):
        raise error
    _audit.info('LIO_HARNESS_TRIP_UNAVAILABLE read=%s error=%s', what, type(error).__name__)


def hooks(database, mask=None, *, enabled=trip_read_enabled, ops=_ops, refresh_basis=False):
    """(trip_snapshot, trip_changes). `mask` is the id mask the earlier turns get (#2661 S-5): a trip line carries the
    traveler's own words too. A mask that raises is not caught: the text is then not sent at all.

    Direct `snapshot(scope, as_of)` calls keep ADR-0014 §8's strict historical `as_of` contract (`prompt_file`),
    while `snapshot.refresh_basis(scope, as_of)` (and `refresh_basis=True`) uses `JourneyOps.prompt_basis` (P08)
    so `HarnessState.load` refreshes the structured read/edit basis whenever a formal journey or Trip version
    advances mid-stretch.
    """
    def masked(lines):
        # One line stays one line: a description, a wish or a title may hold newlines, and the traveler's words must not
        # be able to start a line of App material (#2661 §2.5, as lio_state._noted does). split() takes U+2028 and U+0085 too.
        return tuple(' '.join((line if mask is None else mask(line)).split()) for line in lines)

    def _read_snapshot(scope, as_of, *, use_basis):
        if not enabled():
            return None
        try:
            journeys = ops(database, scope)
            if use_basis and hasattr(journeys, 'prompt_basis'):
                saved, preview, version, effective_as_of = journeys.prompt_basis(as_of=as_of)
                return TripFile(
                    masked(saved),
                    masked(preview),
                    None if version is None else str(version),
                    as_of=effective_as_of,
                )
            saved, preview, version = journeys.prompt_file(as_of=as_of)
        except Exception as error:
            _failed('snapshot', error)
            return None
        return TripFile(masked(saved), masked(preview), None if version is None else str(version))

    def snapshot(scope, as_of):
        return _read_snapshot(scope, as_of, use_basis=refresh_basis)

    def snapshot_basis(scope, as_of):
        return _read_snapshot(scope, as_of, use_basis=True)

    snapshot.refresh_basis = snapshot_basis

    def changes(scope, since, locale):
        if not enabled():
            return ()
        try:
            lines = ops(database, scope).changes_since(since)
        except Exception as error:
            _failed('changes', error)
            return ()
        return masked(lines)

    return snapshot, changes


# ---------------------------------------------------------------- edit_trip (CJ_LIO_HARNESS_TRIP_EDIT)

# One proposal per traveler message: the write key is account, message, kind and this target.
_LABEL = '行程修改建议'
NOT_AN_EDIT = ('The arguments of this call were not {"ops": [...]}, so nothing was proposed. Send the call again with one '
               'JSON object holding only ops.')


KEEP = ('这份改动会删掉或换掉几项旅客自己定的安排，而旅客这句话里没有提到它们。重新安排时把这些保留下来，只改旅客点名的和你新加的；'
        '不确定要换哪几项，就问旅客一句。')


_MAX_ITEM_NAME = 60


def _display_name(raw, mask=None):
    parts = raw.split(' / ')
    if len(parts) == 2 and parts[0] == parts[1]:
        raw = parts[0]
    text = ' '.join((raw if mask is None else mask(raw)).split())
    return text if len(text) <= _MAX_ITEM_NAME else text[:_MAX_ITEM_NAME - 1] + '…'


def _parse_edit_call(raw):
    """(ops, ask_to_replace_confirmed) from the model's edit_trip arguments; ValueError on anything else."""
    import json
    from cj_trip.journey_tool import parse_arguments
    value = json.loads(raw)
    if type(value) is not dict or 'ops' not in value or not set(value) <= {'ops', 'ask_to_replace_confirmed'}:
        raise ValueError('edit_trip takes ops and optional boolean ask_to_replace_confirmed')
    ask_replace = value.get('ask_to_replace_confirmed', False)
    if type(ask_replace) is not bool:
        raise ValueError('ask_to_replace_confirmed must be a boolean')
    return parse_arguments({'ops': value['ops']}), ask_replace


def _handles_as_of(state):
    """P08: return the concrete DB snapshot timestamp paired with the handles rendered in section 4/6."""
    trip_as_of = getattr(getattr(state, 'trip', None), 'as_of', None)
    if trip_as_of is not None:
        return trip_as_of
    return state.stretch.started_at if state.stretch is not None else None


def _unnamed_user_items(journeys, ops, request, state):
    """#2426: distinct origin='user' item ids that this proposal would remove or replace without being named in the
    traveler's message. Empty when fewer than two remove/replace ops exist or no snapshot is available."""
    handles_of = [op.get('item') for op in ops if type(op) is dict and op.get('op') in ('remove_item', 'replace_item')]
    if len(handles_of) < 2:
        return ()
    from cj_trip.journey import handles
    snapshot = journeys.store.read_snapshot(as_of=_handles_as_of(state))
    if snapshot is None or snapshot.document is None:
        return ()
    mapping, items = handles(snapshot), {item['id']: item for item in snapshot.document['items']}
    said = request.text.casefold()
    unnamed = []
    seen = set()
    for handle in handles_of:
        item = items.get(mapping.get(handle)) if type(handle) is str else None
        if item is None or item['id'] in seen or snapshot.origins.get(item['id'], 'user') != 'user':
            continue
        place = item.get('place')
        names = [item['text']] + ([place.get('name_zh'), place.get('name_en')] if type(place) is dict else [])
        if not any(type(name) is str and name.strip() and name.casefold() in said for name in names):
            seen.add(item['id'])
            unnamed.append(item['id'])
    return tuple(unnamed)


def _drops_unnamed(journeys, ops, request, state):
    """#2426: a re-plan keeps what the traveler settled. True when one proposal would remove or replace two or more items
    of theirs (origin `user`: edited by them or confirmed by them) that their message does not name. A single item may be
    pointed at without its name ("the second one"); the traveler sees it in the diff before anything changes."""
    return len(_unnamed_user_items(journeys, ops, request, state)) >= 2


def _replaced_user_items(journeys, action_id, *, mask=None):
    """Display names of origin='user' items that the stored pending proposal would remove or replace."""
    original = journeys.query(action_id)
    if (original is None or original.action_id != action_id or original.state != 'proposed'
            or original.detail.get('status') != 'pending'):
        return ()
    names, seen = [], set()
    for entry in original.diff:
        if entry.get('kind') not in ('remove_item', 'replace_item'):
            continue
        if 'user' not in (entry.get('marks') or ()):
            continue
        item_id = entry.get('replaced') or entry.get('item')
        if item_id in seen:
            continue
        before = entry.get('before')
        raw = before.get('name') if type(before) is dict else None
        if type(raw) is not str or not raw.strip():
            continue
        label = _display_name(raw, mask)
        if not label:
            continue
        seen.add(item_id)
        names.append(label)
    return tuple(names)


def edit_tool():
    from cj_trip.journey_tool import EDIT_TRIP_TOOL
    return EDIT_TRIP_TOOL


def edit_trip(database, run, call, request, state, *, ops=_ops, mask=None):
    """One edit_trip call of the model: a pending proposal through TripSavePort (#2690), never a change to the Trip. The
    handles are read on the snapshot section 4 showed. What the model gets back is fixed text and P4's reasons in words:
    no proposal reference, action id or item id.

    #3414: when ask_to_replace_confirmed is true on a call that would replace or remove two or more unnamed
    origin='user' items, this submits only a pending proposal (still never modifying the Trip) and reports the exact
    confirmed items from the stored proposal diff for one-time confirmation in the App.
    """
    from .composition import CompositionUnavailable
    from .lio_trip_save import TripSavePort
    try:
        proposed, ask_replace = _parse_edit_call(call.arguments)
    except (TypeError, ValueError):
        return ToolResult(NOT_AN_EDIT, ok=False)
    if state.stretch is None:
        return ToolResult(UNAVAILABLE, ok=False)
    try:
        observed = getattr(run, 'observed_place_records', None)
        if ops is _ops:
            journeys = _ops(database, request.account, observed_records=observed, today=getattr(request, 'today', None))
        else:
            journeys = ops(database, request.account)
        port = TripSavePort(request, journeys, n=1, handles_as_of=_handles_as_of(state))
        action = write_action(request, 'trip_save', _LABEL, EDIT_TARGET, {'ops': proposed})
        unnamed = _unnamed_user_items(journeys, proposed, request, state)
        if len(unnamed) >= 2 and not ask_replace:
            # Refuse a new destructive edit, but report the original outcome on a retry.
            status = port.existing(action)
            if status is None:
                return ToolResult(NOT_SAVED + KEEP, ok=False)
        else:
            # Once submitted the turn must never fall back to the old chain.
            run.begun += 1
            status = perform(port, action)
        action_id = 'trip-ops-' + action.key[:32]

        def _conflict_suffix():
            raw = (
                port.last_conflict_lines(locale=getattr(request, 'locale', 'zh'), action_id=action_id)
                if hasattr(port, 'last_conflict_lines')
                else ()
            )
            if not (isinstance(raw, tuple) and raw):
                return ''
            safe_lines = [
                ' '.join((line if mask is None else mask(line)).split())
                for line in raw
                if isinstance(line, str) and line.strip()
            ]
            return ('\n' + '\n'.join(f'! {line}' for line in safe_lines)) if safe_lines else ''

        if status.state == 'proposed' and (ask_replace or len(unnamed) >= 2):
            replaced = _replaced_user_items(journeys, action_id, mask=mask)
            if len(replaced) >= 2:
                return ToolResult(proposed_replacing(replaced) + _conflict_suffix())
    except CompositionUnavailable as error:
        _failed('edit', error)   # raised before anything is stored (0073 not applied)
        return ToolResult(UNAVAILABLE, ok=False)
    except Exception as error:
        _failed('edit', error)
        return ToolResult(UNKNOWN, ok=False)
    if status.state == 'proposed':
        return ToolResult(PROPOSED + _conflict_suffix())
    if status.state == 'done':
        return ToolResult(ACCEPTED)
    if status.state == 'failed':
        return ToolResult(NOT_SAVED + (status.reason or ''), ok=False)
    return ToolResult(UNKNOWN, ok=False)


def write_reader(database, *, enabled=trip_edit_enabled, ops=_ops):
    """HarnessState's `write_reader`: the status lines of the proposals this stretch's RUNs made, as they stand now. A read
    that fails gives none, and with no status line nothing may be called saved (checks.write_claims)."""
    def read(scope, run_ids):
        if not run_ids or not enabled():
            return ()
        try:
            journeys = ops(database, scope)
            with journeys.repository.transaction() as cur:
                cur.execute("SELECT status,status='pending' AND expires_at>clock_timestamp() FROM cj_trip_ops_proposal "
                            'WHERE scope=%s AND message_scope=%s AND run_id=ANY(%s) '
                            "AND (scope,journey_id) IN (SELECT scope,journey_id FROM cj_journey WHERE state='active') "
                            'ORDER BY created_at DESC,proposal_id LIMIT 8',
                            (journeys.scope, scope, list(run_ids)))
                rows = cur.fetchall()
        except Exception as error:
            _failed('writes', error)
            return ()
        return tuple(_status(status, live) for status, live in reversed(rows))

    return read


def _status(status, live):
    from .lio_trip_save import _FAILED
    if status == 'accepted':
        return WriteStatus('trip_save', '旅客确认的行程改动', 'done')
    if live:
        return WriteStatus('trip_save', _LABEL, 'proposed')
    return WriteStatus('trip_save', _LABEL, 'failed', _FAILED.get(status, _FAILED['expired']))
