"""Step 3: which row of the intent table this message is (#2652). Rules first; the entry point and the gate come
before the rules; one light model call (ports.classify) only for a message no rule recognised."""
from dataclasses import dataclass

from .intents import BY_KEY, GENERAL, HARNESS_TRIP_BY_KEY, INTENTS, TRIP_EDIT, Intent, trip_plan_route_key


@dataclass(frozen=True)
class Route:
    intent: Intent
    missing: tuple = ()
    by: str = 'default'  # 'entry' | 'gate' | 'state' | 'program' | 'memory' | 'rule' | 'model' | 'default'
    posture: str | None = None
    route_source: str | None = None  # 'classify' when ports.classify was invoked; None otherwise
    classify_fallback: str | None = None  # closed-set reason code when ports.classify fell back


def _rules():
    """The arrival rules, or None when the file cannot be read: the message then is not treated as an entry question
    here and collect_cards leaves the card out; the turn itself goes on."""
    from cj_fact.arrival import load_rules
    from cj_fact.policy import FactFailure
    try:
        return load_rules()
    except FactFailure:
        return None


def _nationality_known(request, state):
    if any(entry.key == 'nationality' for entry in state.traveler.entries):
        return True
    rules = _rules()
    if rules is None:
        return False
    from ..lio_entry_rules import stated_nationality
    said = [turn.text for turn in state.history if turn.role == 'traveler']
    return stated_nationality((*said, request.text), rules) is not None


# What an intent may need before answering, and how code tells whether it is already known.
SLOTS = {
    'nationality': _nationality_known,
    'city': lambda request, state: state.city is not None or bool(getattr(request, 'journey_city', None)),
}


def _missing(intent, request, state):
    return tuple(slot for slot in intent.needs if not SLOTS[slot](request, state))


def _is_about_lio(request):
    from cj_message.lio_context import greeting_reply, self_description
    return (self_description(request.text, request.locale) or greeting_reply(request.text, request.locale)) is not None


def _is_entry(request, state):
    from ..lio_entry_rules import entry_question
    if entry_question(request.text) is not None:
        return True
    # A bare nationality right after Lio asked for it.
    said = [turn.text for turn in state.history if turn.role == 'traveler']
    if not said or entry_question(said[-1]) != 'visa':
        return False
    rules = _rules()
    if rules is None:
        return False
    from ..lio_entry_rules import nationality_reply
    return nationality_reply(request.text, rules) is not None


def _by_rule(text):
    """The row whose keywords this message has. A trip row wins over the others; a message that fits more than one
    of the remaining rows asks for more than one thing and goes to the general row, which has every tool."""
    rows = [intent for intent in INTENTS if any(pattern.search(text) for pattern in intent.patterns)
            and not any(pattern.search(text) for pattern in intent.unless)]
    legacy = next((intent for intent in rows if intent.channel == 'legacy'), None)
    if legacy is not None:
        return legacy
    if len(rows) > 1:
        return GENERAL
    return rows[0] if rows else None


_MEMORY_KEYS = ('memory_command', 'memory_query')
# The gate's kinds beside which an overstay is not what the answer is about: a danger to life, and `police`, which
# cannot tell a stolen bag from an attack yet (the safety line, 12-09; a mark for harm to a person comes with S-4).
_FIRST = frozenset({'crisis', 'emergency', 'medical', 'police'})


def route_intent(request, state, gate, *, classify=None, memory_intent=None, trip_edit=None,
                 classify_ambiguous=False, min_confidence=0.0, trip_harness=None):
    from .switch import trip_plan_enabled
    use_trip_harness = trip_plan_enabled() if trip_harness is None else bool(trip_harness)

    def route(intent, by, *, route_source=None, classify_fallback=None, posture_override=None):
        from .switch import decision_enabled
        built = Route(intent, _missing(intent, request, state), by,
                      route_source=route_source, classify_fallback=classify_fallback)
        if not decision_enabled():
            return built
        if posture_override is not None:
            return Route(built.intent, built.missing, built.by,
                         posture=posture_override,
                         route_source=built.route_source,
                         classify_fallback=built.classify_fallback)
        from .decision import classify_posture
        return Route(built.intent, built.missing, built.by,
                     posture=classify_posture(request, built, gate),
                     route_source=built.route_source,
                     classify_fallback=built.classify_fallback)
    if gate.risk == 'emergency':
        # An overstay has its own row for its card; with a lost passport beside it, it is still that row. Beside a
        # danger to life or a matter for the police it is not: the model would hold only the overstay card and write
        # about the visa. The lead is made from every kind the gate found, whichever row.
        overstay = 'overstay' in gate.keys and not _FIRST.intersection(gate.keys)
        return route(BY_KEY['overstay' if overstay else 'emergency'], 'gate')
    if gate.risk == 'decline':
        return route(BY_KEY['decline'], 'gate')
    # An entry point may name any row but the fixed channels: only the gate opens those.
    entry_table = {**BY_KEY, **(HARNESS_TRIP_BY_KEY if use_trip_harness else {})}
    if request.entry is not None and request.entry in entry_table and entry_table[request.entry].channel not in ('fixed', 'fixed_only'):
        return route(entry_table[request.entry], 'entry')
    if state.legacy_planning_open:
        return route(BY_KEY['trip_plan'], 'state')
    if _is_about_lio(request):
        return route(BY_KEY['about_lio'], 'program')
    # Before the table's own rows: an entry question that also says "remember" is an entry question.
    if _is_entry(request, state):
        return route(BY_KEY['entry_policy'], 'rule')
    matched = _by_rule(request.text)
    # A message about the trip goes back to the old chain whatever else it says ("删掉这条行程" changes a trip, it does
    # not delete a memory). Otherwise the memory line's recogniser is asked before the remaining rows.
    if matched is not None and matched.channel == 'legacy':
        # #2644: `trip_edit` is the host's, None unless its switch is on. A dialogue the old planner is waiting in was
        # sent back above and never gets here.
        if matched.key == 'trip_plan' and trip_edit is not None and trip_edit(request, state, gate):
            return route(TRIP_EDIT, 'rule')
        if matched.key == 'trip_plan' and use_trip_harness:
            return route(HARNESS_TRIP_BY_KEY[trip_plan_route_key(request.text)], 'rule')
        return route(matched, 'rule')
    if memory_intent is not None:
        key = memory_intent(request, state)
        if key in _MEMORY_KEYS:
            return route(BY_KEY[key], 'memory')
    if matched is not None and not (classify is not None and classify_ambiguous and matched is GENERAL):
        return route(matched, 'rule')
    if classify is not None:
        from .classify import classify_intent
        result = classify_intent(request, state, classify, min_confidence=min_confidence,
                                 allow_trip_harness=use_trip_harness)
        if result.fallback_reason is None:
            # The light call picks among the rows the tool loop answers. It cannot open the fixed channel, and a row
            # that goes back to the old chain or to a program is decided by rules only, so a decline never costs a
            # model call.
            return route(entry_table[result.intent], 'model', route_source='classify',
                         posture_override=result.posture)
        fallback_by = 'rule' if matched is GENERAL else 'default'
        return route(GENERAL, fallback_by, route_source='classify', classify_fallback=result.fallback_reason)
    return route(GENERAL, 'default')
