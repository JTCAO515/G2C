"""#2644: what the new Lio chain reads of the traveler's journey (HarnessState's `trip_snapshot` and `trip_changes`).

`first_journey` is the one write: the container a first message about travel gets (CJ_LIO_HARNESS_TRIP_ENSURE).

The hooks read only, on the account's own runtime connection, and only while CJ_LIO_HARNESS_TRIP_READ is 1: off, nothing is opened
and both hooks answer as if there were none. The lines are cj_trip's own (`JourneyOps.prompt_file`,
`JourneyOps.changes_since`): missing trip facts are written as unknown and no internal id appears. A read that fails
costs the turn its trip section, never its answer.
"""
import logging

from .lio_harness.data import TripFile
from .lio_harness.switch import safety_profile_enabled, trip_ensure_enabled, trip_read_enabled

_audit = logging.getLogger('cj_usage.audit')
# The rows of the intent table that are talk about the trip to China. Not a greeting or "who are you", not a memory
# instruction, and not a turn the safety gate took: nobody gets a journey for asking for help in an emergency.
TRAVEL_ROWS = frozenset({'entry_policy', 'trip_plan', 'city_transport', 'payment', 'food', 'weather', 'general'})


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


def safety_turn(request, state, gate):
    # A #3079 notice keeps its ordinary route. A short follow-up can also inherit a safety lead
    # when handle_turn builds the profile, after the host has already made its routing decision.
    if gate.risk is not None or gate.notice:
        return True
    if not state.history or not safety_profile_enabled():
        return False
    from .lio_safety_gate import carried
    previous = next((turn.text for turn in reversed(state.history) if turn.role == 'traveler'), None)
    return previous is not None and bool(carried(previous, request.text))


def first_journey(database, scope, intent, *, enabled=trip_ensure_enabled, ops=_ops):
    """#2644: the account has one journey from its first message about travel. An active journey is touched,
    never replaced. A new one is empty (auto) or adopts the default conversation's eligible Trip by copy, once.
    A failure is logged and the turn goes on."""
    if intent not in TRAVEL_ROWS or not enabled():
        return
    try:
        from cj_agent.draft import trip_scope_for
        from .journey_routes import default_trip_id
        with database.connect(scope) as conn:
            conn.execute('INSERT INTO cj_trip_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (trip_scope_for(scope),))
        journeys = ops(database, scope)
        journeys.store.ensure(origin='auto', adopt_trip_id=default_trip_id(journeys, scope))
    except Exception as error:
        _failed('ensure', error)
