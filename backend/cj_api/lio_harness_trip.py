"""#2644: what the new Lio chain reads of the traveler's journey (HarnessState's `trip_snapshot` and `trip_changes`).

`first_journey` is the one write: the container a first message about travel gets (CJ_LIO_HARNESS_TRIP_ENSURE).

The hooks read only, on the account's own runtime connection, and only while CJ_LIO_HARNESS_TRIP_READ is 1: off, nothing is opened
and both hooks answer as if there were none. The lines are cj_trip's own (`JourneyOps.prompt_file`,
`JourneyOps.changes_since`): missing trip facts are written as unknown and no internal id appears. A read that fails
costs the turn its trip section, never its answer.
"""
import logging
import re

from .lio_clarification_link import FIELDS, link_reply
from .lio_harness.data import TripFile
from .lio_harness.switch import safety_profile_enabled, trip_ensure_enabled, trip_read_enabled
from .lio_planning_grounding import EARLIER_DURATION, NEGATED, NUMBER, OPEN_PLAN, PLAN_REQUEST
from .lio_positive_trip import known_destination, supports

_audit = logging.getLogger('cj_usage.audit')
# Eligible rows only. The host also needs evidence in this turn before it can call first_journey.
TRAVEL_ROWS = frozenset({'entry_policy', 'trip_plan', 'city_transport', 'payment', 'food', 'weather', 'general'})

# The router sends even "plan my homework" to the old chain. Here the request must target a trip,
# or bind a travel action to a recognised destination (@). A time or companion may follow it,
# but "visit China Daily online" is not a visit to China.
_AFTER_PLACE = (
    r'(?=$| (?:with|next|this|from|starting|during|in|on|tomorrow|soon|please)\b|'
    r' for (?:me|us|next|this|(?:my|our) (?:family|parents|kids|children|friends)|'
    rf'(?:a|{NUMBER}) (?:weeks?|days?|months?|family|adults?|people|kids))\b)')
_DAYS = rf'(?:(?:{NUMBER}|a)[- ])?(?:(?:full|whole|relaxed|easy) )?days?'
_PLAN_GOAL = re.compile(
    rf'(?:{_DAYS} )?(?:@ )?(?:trip|itinerary|visit)(?:$| (?:in|to|for) @{_AFTER_PLACE})|'
    rf'{_DAYS} in @{_AFTER_PLACE}')
_WHEN = r'(?:(?:下+|本|这)个?(?:周|星期|月|礼拜)(?:[一二三四五六日天末])?|明天|后天|明年|\d{1,2}月(?:\d{1,2}[日号])?)'
_ZH_TRIP = re.compile(
    rf'(?:{_WHEN}|入境后)?的?(?:(?:{NUMBER})[天日]的?)?(?:去|到|在)?@?的?(?:行程|旅行|旅游|自由行)')
_TOGETHER = rf'带[着上]?(?:(?:{NUMBER})个?)?(?:爸妈|父母|孩子|小孩|家人|朋友|老人)'
_ZH_PLAN_GOAL = re.compile(
    rf'{_WHEN}?的?(?:去|到|在)?@(?:玩)?(?:一整天|整整一天|(?:{NUMBER})[天日])'
    rf'(?:游|的?行程|怎么安排|怎么玩|推荐去哪)?(?:{_TOGETHER}|$)')
_VISIT = re.compile(
    rf'{_WHEN}?(?:我们?|帮我)?{_WHEN}?(?:想|要|打算|计划|准备)?{_WHEN}?(?:{_TOGETHER})?'
    rf'去@(?:旅行|旅游|游玩|(?:玩|逛)(?:(?:{NUMBER}|几)天|$)|$)|'
    rf'(?:i would like |we have ){_DAYS} in @{_AFTER_PLACE}|'
    r"(?:(?:i|we) (?:will|(?:plan|want|would like) to) (?:visit|travel to|go to)|(?:i am|i'm|we are|we're) "
    r'(?:visiting|travelling to|traveling to|going to|planning a trip to)) @' + _AFTER_PLACE)
_ADVICE = re.compile(
    r"(?:(?:it is |it's |for )?my )?first (?:time in|trip to|visit to) @|(?:这是我|我)?第一次[去来]@|"
    r'(?:去|来)@(?:旅行|旅游)(?:需要注意什么|有什么建议)|'
    r'(?:what (?:should|can) (?:i|we) (?:see|visit|do)|(?:what are (?:some |the )?)?'
    r'(?:things to do|places to visit|must-see sights|tourist attractions)) in @|'
    r'(?:(?:any )?travel tips|what should i pack) for @|@(?:有什么好玩的|怎么玩|有哪些景点)')


def travel_request(text, cities):
    from .lio_exploration_profile import _PLAN_CONTEXT
    from .lio_flow_intake import _META_REQUEST
    from .lio_plan_understanding import _original_clauses, _quoted_source, _source_sentence

    # A greeting can precede a request, but never join a place in one clause to a verb in another.
    for start, end, clause in _original_clauses(text):
        if _META_REQUEST.match(clause):
            return False
        if (_travel_clause(clause, cities) and not _quoted_source(text, start, end)
                and not _PLAN_CONTEXT.search(_source_sentence(text, start, end))):
            return True
    return False


def _travel_clause(clause, cities):
    from .lio_flow_intake import _EN_REQ_HEAD, _ZH_REQ_HEAD, _one_day_quote

    if '@' in clause or NEGATED.search(clause):
        return False
    clause = re.sub(r'^(?:can|could|would) you please ', 'please ', clause)
    if known_destination(clause) or OPEN_PLAN.fullmatch(clause):
        return True
    city = cities.search(clause)
    if city and _one_day_quote(clause, city[0]):
        return True
    planning = PLAN_REQUEST.match(clause)
    if (city and (planning or EARLIER_DURATION.search(clause))
            and supports('city', clause, city[0], registered_city_terms=(city[0],))):
        return True
    shape = re.sub(r'\bchina\b|中国', '@', cities.sub('@', clause))
    # A request head must govern the journey itself, not e.g. an essay about a trip.
    head = re.match(_EN_REQ_HEAD, shape)
    if not head and planning:
        head = re.match(r'(?:please )?(?:put together|draft) (?:a |an |my |our )?', shape)
    if head:
        return bool(_PLAN_GOAL.match(shape, head.end()))
    head = re.match(_ZH_REQ_HEAD, shape)
    return bool((head and _ZH_TRIP.fullmatch(shape, head.end()))
                or _ZH_PLAN_GOAL.match(shape, head.end() if head else 0)
                or _VISIT.match(shape) or _ADVICE.fullmatch(shape))


_ASKED = {
    'city': re.compile(r'哪个城市|哪座城市|(?:which|what) city'),
    'duration_days': re.compile(r'几天|多少天|how many days'),
    'start_date': re.compile(r'哪天开始|哪天出发|what date|when .*start'),
    'party_size': re.compile(r'几个人|多少人|how many people'),
}


def travel_reply(question, text):
    # Require a self-describing answer before looking at Lio's wording. The host has no trusted
    # clarification marker for a bare number. No slot is filled and no save is granted here.
    reply = link_reply(text, FIELDS)
    return reply is not None and bool(_ASKED[reply.field].search(question.casefold()))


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
