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
from .lio_harness.trip_edit import ACCEPTED, EDIT_TARGET, NOT_SAVED, PROPOSED, UNAVAILABLE, UNKNOWN

_audit = logging.getLogger('cj_usage.audit')


def _ops(database, scope):
    from cj_agent.draft import trip_scope_for
    from cj_message.needs_binding import needs_scope_for
    from cj_trip.journey import JourneyConfirm, JourneyStore
    from cj_trip.journey_ops import JourneyOps
    from cj_trip.postgres import Repository

    repository = Repository(lambda: database.connect(scope), trip_scope_for(scope), confirm=JourneyConfirm(),
                            structured=True, calendar=True, rich=True)
    # The key signs confirmations; this object never issues or checks one.
    return JourneyOps(JourneyStore(repository), key=b'read-only: no confirmation is made here',
                      needs_scope=needs_scope_for(scope))


def _failed(what, error):
    from cj_agent.worker import _NEVER_SWALLOWED
    if isinstance(error, _NEVER_SWALLOWED):
        raise error
    _audit.info('LIO_HARNESS_TRIP_UNAVAILABLE read=%s error=%s', what, type(error).__name__)


def hooks(database, mask=None, *, enabled=trip_read_enabled, ops=_ops):
    """(trip_snapshot, trip_changes). `mask` is the id mask the earlier turns get (#2661 S-5): a trip line carries the
    traveler's own words too. A mask that raises is not caught: the text is then not sent at all."""
    def masked(lines):
        # One line stays one line: a description, a wish or a title may hold newlines, and the traveler's words must not
        # be able to start a line of App material (#2661 §2.5, as lio_state._noted does). split() takes U+2028 and U+0085 too.
        return tuple(' '.join((line if mask is None else mask(line)).split()) for line in lines)

    def snapshot(scope, as_of):
        if not enabled():
            return None
        try:
            saved, preview, version = ops(database, scope).prompt_file(as_of=as_of)
        except Exception as error:
            _failed('snapshot', error)
            return None
        return TripFile(masked(saved), masked(preview), None if version is None else str(version))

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


def _drops_unnamed(journeys, ops, request, state):
    """#2426: a re-plan keeps what the traveler settled. True when one proposal would remove or replace two or more items
    of theirs (origin `user`: edited by them or confirmed by them) that their message does not name. A single item may be
    pointed at without its name ("the second one"); the traveler sees it in the diff before anything changes."""
    handles_of = [op.get('item') for op in ops if type(op) is dict and op.get('op') in ('remove_item', 'replace_item')]
    if len(handles_of) < 2:
        return False
    from cj_trip.journey import handles
    snapshot = journeys.store.read_snapshot(as_of=state.stretch.started_at)
    if snapshot is None or snapshot.document is None:
        return False
    mapping, items = handles(snapshot), {item['id']: item for item in snapshot.document['items']}
    said = request.text.casefold()
    unnamed = set()
    for handle in handles_of:
        item = items.get(mapping.get(handle)) if type(handle) is str else None
        if item is None or snapshot.origins.get(item['id'], 'user') != 'user':
            continue
        place = item.get('place')
        names = [item['text']] + ([place.get('name_zh'), place.get('name_en')] if type(place) is dict else [])
        if not any(type(name) is str and name.strip() and name.casefold() in said for name in names):
            unnamed.add(item['id'])
    return len(unnamed) >= 2


def edit_tool():
    from cj_trip.journey_tool import EDIT_TRIP_TOOL
    return EDIT_TRIP_TOOL


def edit_trip(database, run, call, request, state, *, ops=_ops):
    """One edit_trip call of the model: a pending proposal through TripSavePort (#2690), never a change to the Trip. The
    handles are read on the snapshot section 4 showed. What the model gets back is fixed text and P4's reasons in words:
    no proposal reference, action id or item id."""
    import json
    from cj_trip.journey_tool import parse_arguments
    from .composition import CompositionUnavailable
    from .lio_trip_save import TripSavePort
    try:
        arguments = json.loads(call.arguments)
        proposed = parse_arguments(arguments)
    except (TypeError, ValueError):
        return ToolResult(NOT_AN_EDIT, ok=False)
    if state.stretch is None:
        return ToolResult(UNAVAILABLE, ok=False)
    try:
        journeys = ops(database, request.account)
        port = TripSavePort(request, journeys, n=1, handles_as_of=state.stretch.started_at)
        action = write_action(request, 'trip_save', _LABEL, EDIT_TARGET, arguments)
        if _drops_unnamed(journeys, proposed, request, state):
            # Refuse a new destructive edit, but report the original outcome on a retry.
            status = port.existing(action)
            if status is None:
                return ToolResult(NOT_SAVED + KEEP, ok=False)
        else:
            # Once submitted the turn must never fall back to the old chain.
            run.begun += 1
            status = perform(port, action)
    except CompositionUnavailable as error:
        _failed('edit', error)   # raised before anything is stored (0073 not applied)
        return ToolResult(UNAVAILABLE, ok=False)
    except Exception as error:
        _failed('edit', error)
        return ToolResult(UNKNOWN, ok=False)
    if status.state == 'proposed':
        return ToolResult(PROPOSED)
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
