"""Step 5: the bounded tool loop. The model calls tools and writes a draft; code decides how many steps there are,
which tools this intent may use, and what a failed call tells the model (#2655: a tool error never voids the turn)."""
import json

from .data import Draft, DualFormResult, EvidenceStore, ModelRequest, ToolResult
from .failure import diagnose_model_turn, downgrade_reason_for_transition
from .intents import EDIT_TRIP, TOOL_NAMES
from .streaming import emit, status_event
from .switch import tool_enabled
from .tools import F3_NAMES, KB_NAMES, LOCAL_NAMES, OPTIONAL_NAMES, TRANSIT_NAMES
from .ports import ToolFailed

LOCAL_EXEMPT_TOOL_NAMES = frozenset((*LOCAL_NAMES, EDIT_TRIP))

NOT_FOR_THIS = ('This tool is not used for this kind of question. Answer from the fact cards and results you have, '
                'and say what you could not confirm.')
NEEDS_CITY = ('No destination city is confirmed yet, so this lookup cannot run. If the answer depends on the city, ask '
              'the traveler which city in one question; otherwise answer without this lookup.')
ALREADY_LOOKED_UP = ('This exact lookup was already made earlier in this answer; nothing new was looked up. Answer from '
                     'the earlier result and say what it does not cover.')
NO_SUCH_TOOL = ('There is no tool called "{name}". The tools for this question are: {tools}. Use one of them, or '
                'answer from what you have.')
BAD_ARGUMENTS = ('The arguments of this call were not one JSON object, so nothing was looked up. Send the call again '
                 'with a single JSON object holding the fields the tool definition lists.')
FAILED_BEFORE = ('This exact lookup already failed earlier in this answer; it was not tried again. Answer without it '
                 'and say what you could not confirm.')
TOOL_FAILED = 'This lookup failed and returned nothing. Answer without it and say what you could not confirm.'
TOO_MANY = ('Too many lookups for one answer; this one was not made. Answer from the results you have and say what '
            'they do not cover.')
_CITY_TOOLS = ('place_search', 'place_detail', 'place_route', 'weather')
# Model-channel travel intents that may invoke the 3 zero-network local KB tools when CJ_LIO_HARNESS_KB_TOOLS=1.
_KB_TOOL_INTENTS = frozenset((
    'general', 'city_transport', 'payment', 'food', 'weather', 'entry_policy',
    'trip_compare_decide', 'trip_draft_plan',
))
# The old chain's allowances (real_services.MAX_TOOLS_PER_RUN, one to four calls a round), kept as they were.
MAX_CALLS_PER_TURN = 8
MAX_CALLS_PER_STEP = 4


def _reject_json_constant(token):
    raise ValueError(f'non-JSON constant: {token}')


def query_of(call):
    """What a lookup asks, whatever order the model wrote its arguments in."""
    try:
        parsed = json.loads(call.arguments or '{}', parse_constant=_reject_json_constant)
        return call.name, json.dumps(parsed, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):  # cut off, empty or missing: `malformed` answers those; here they are just themselves
        return call.name, call.arguments


def _budget_exit_for_ports(ports):
    """Locate an active RegisteredExit/Native4RegisteredExit on `ports` without importing host modules."""
    for holder in (getattr(ports, 'tools', None), getattr(ports, 'model', None)):
        run = getattr(holder, 'run', None)
        worker = getattr(run, 'worker', None)
        budget_exit = getattr(worker, 'budget_exit', None)
        if budget_exit is not None:
            return budget_exit
    return getattr(ports, 'budget_exit', None)


def supported_tool_names_for_ports(ports):
    """Return the frozenset of tool names supported by the active exit, or None when unrestricted (#3653 RT-32)."""
    tools_port = getattr(ports, 'tools', None)
    direct = getattr(tools_port, 'supported_tool_names', None)
    if callable(direct):
        names = direct()
        return None if names is None else frozenset(names)
    budget_exit = _budget_exit_for_ports(ports)
    if budget_exit is not None:
        exit_fn = getattr(budget_exit, 'supported_tool_names', None)
        if callable(exit_fn):
            return frozenset(exit_fn(local_only_names=LOCAL_EXEMPT_TOOL_NAMES))
    return None


def filter_definitions_for_ports(definitions, ports):
    """Intersect tool definitions against the active exit's real supported capabilities (#3653 RT-32)."""
    supported = supported_tool_names_for_ports(ports)
    if supported is None:
        return tuple(definitions)
    return tuple(
        defn for defn in definitions
        if isinstance(defn, dict) and isinstance(defn.get('function'), dict) and defn['function'].get('name') in supported
    )


def resolve_model_call_budget(ports, *, max_model_calls=None, reserve_memory_calls=None):
    """Resolve `(total_model_cap, memory_extraction_reserve)` for bounded exits such as Native4 (#3653 RT-32)."""
    budget_exit = _budget_exit_for_ports(ports)
    cap = max_model_calls
    if cap is None:
        for obj in (getattr(ports, 'model', None), ports):
            candidate = getattr(obj, 'max_model_calls', None)
            if type(candidate) is int:
                cap = candidate
                break
    if cap is None and budget_exit is not None:
        candidate = getattr(budget_exit, 'MODEL_CALL_LIMIT', None)
        if type(candidate) is int:
            cap = candidate
    if cap is None:
        return None, 0
    if type(cap) is not int or cap < 0:
        raise ValueError('max_model_calls must be a non-negative int')
    if reserve_memory_calls is not None:
        if type(reserve_memory_calls) is not int or reserve_memory_calls < 0:
            raise ValueError('reserve_memory_calls must be a non-negative int')
        mem_reserve = reserve_memory_calls
    elif budget_exit is not None and type(getattr(budget_exit, 'MEMORY_EXTRACTION_RESERVE', None)) is int:
        mem_reserve = max(0, int(getattr(budget_exit, 'MEMORY_EXTRACTION_RESERVE')))
    else:
        mem_reserve = 1
    return cap, min(mem_reserve, cap)


def gated(call, route, state, *, ran=(), in_step=0, failed=(), query=query_of, supported_tools=None):
    """The error a withheld call returns, or None when the call may run. `ran` holds what the lookups that already ran
    in this turn asked (`query_of`: the name and the arguments in one order), `failed` those of them that failed, and
    `in_step` how many calls this model step made before this one. `query` is the tool port's own normalisation when it
    has one (#2814 review R-4: arguments that differ but ask the same were each metered)."""
    # An optional tool is a tool of the list only while its switch is on; off, the answers are what they always were.
    optional = OPTIONAL_NAMES + F3_NAMES + TRANSIT_NAMES + KB_NAMES
    # transit_route is also allowed on the city_transport row, and KB tools on model travel intents while enabled.
    allowed = (
        route.intent.tools
        + (TRANSIT_NAMES if route.intent.key == 'city_transport' else ())
        + (KB_NAMES if route.intent.key in _KB_TOOL_INTENTS else ())
    )
    listed = tuple(
        name for name in allowed
        if (name not in optional or tool_enabled(name))
        and (supported_tools is None or name in supported_tools)
    )
    # edit_trip is a tool only of the route that carries it (#2644); on every other turn it is a name there is no tool for.
    offered = call.name == EDIT_TRIP and call.name in route.intent.tools
    if call.name not in TOOL_NAMES and not offered and not (call.name in optional and tool_enabled(call.name)):
        return NO_SUCH_TOOL.format(name=call.name, tools=', '.join(listed) or 'none')
    if supported_tools is not None and call.name not in supported_tools:
        return NOT_FOR_THIS
    if call.name not in allowed:
        return NOT_FOR_THIS
    if call.name in _CITY_TOOLS and state.city is None:
        return NEEDS_CITY
    asked = query(call)
    if asked in failed:
        return FAILED_BEFORE
    if asked in ran:
        return ALREADY_LOOKED_UP
    if len(ran) >= MAX_CALLS_PER_TURN or in_step >= MAX_CALLS_PER_STEP:
        return TOO_MANY
    return None


def malformed(call):
    """BAD_ARGUMENTS when the model's arguments are not one JSON object (a cut-off or garbled tool round), else None.
    The old chain marked the whole round unknown here (#2655)."""
    try:
        parsed = json.loads(call.arguments or '{}', parse_constant=_reject_json_constant)
        return None if isinstance(parsed, dict) else BAD_ARGUMENTS
    except (TypeError, ValueError):
        return BAD_ARGUMENTS


def run_loop(context, route, ports, request, state, *, effort=None, no_think=False, model_id=None, calls=None, ran=None, failed=None, found=None,
             evidence_store=None, max_model_calls=None, reserve_memory_calls=None):
    """Returns the Draft. `calls` collects one trace record per model call and tool call. `ran` is the list of lookups
    already made in this turn; a retry passes the same list on, so the allowance and the no-repeat rule hold per turn.
    `found` collects what the successful lookups returned, for every attempt of the turn (the checks' evidence).
    Supports both `ToolResult` and `DualFormResult` (full structured evidence enters `evidence_store` and `found`,
    compact `model_summary` enters model context).

    RT-32 (#3653):
    - Intersects exposed tools against the active exit's real capabilities (`supported_tool_names_for_ports`),
      preventing unregistered tool calls from triggering `BudgetUnknown`.
    - When bounded by a total model+memory call ceiling (e.g. Native4 `NATIVE4_MODEL_CALLS=6`), explicitly
      reserves `memory_reserve` call(s) for post-turn memory extraction and disables tools on the final
      remaining step to guarantee final answer synthesis without ever exceeding the ceiling across retries.
    """
    messages = list(context.messages)
    effort = effort or route.intent.effort
    sources, names, show = [], [], []
    ran = [] if ran is None else ran
    failed = [] if failed is None else failed  # the lookups of `ran` that failed, kept across a retry the same way
    found = [] if found is None else found
    store = EvidenceStore() if evidence_store is None else evidence_store
    query = getattr(ports.tools, 'query', None) or query_of
    supported_tools = supported_tool_names_for_ports(ports)
    effective_tools = filter_definitions_for_ports(context.tools, ports)
    total_cap, memory_reserve = resolve_model_call_budget(
        ports, max_model_calls=max_model_calls, reserve_memory_calls=reserve_memory_calls,
    )
    budget_capped = False
    if total_cap is not None:
        prior_calls = sum(1 for item in (calls or ()) if isinstance(item, dict) and item.get('kind') == 'model')
        run_model_calls = getattr(getattr(ports.model, 'run', None), 'model_calls', 0)
        used_model_calls = max(prior_calls, run_model_calls if type(run_model_calls) is int else 0)
        answer_budget = max(0, total_cap - memory_reserve)
        remaining_calls = max(0, answer_budget - used_model_calls)
        if remaining_calls == 0:
            return Draft('', tuple(sources), 0, 'budget_exhausted', tuple(names),
                         (), tuple(found), tuple(show), evidence_store=store)
        effective_step_limit = min(route.intent.step_limit, remaining_calls)
        budget_capped = effective_step_limit < route.intent.step_limit
    else:
        effective_step_limit = route.intent.step_limit

    for step in range(effective_step_limit):
        last = step == effective_step_limit - 1
        step_no_think = bool(no_think and step < 2)
        asked = ModelRequest(context.system, effective_tools, tuple(messages), effort=effort, allow_tools=not last,
                             step=step, no_think=step_no_think, model_id=model_id)
        turn = ports.model.complete(asked)
        empty_reason = diagnose_model_turn(turn)
        draft_finish = ('content_filter' if turn.finish == 'content_filter'
                        else (turn.finish if not turn.tool_calls or not last else 'step_limit'))
        step_limit_hit = bool(last and turn.tool_calls and turn.finish != 'content_filter')
        if calls is not None:
            effective_mode = (turn.thinking_mode if getattr(turn, 'thinking_mode', None) is not None
                              else ('disabled' if asked.no_think else (effort or route.intent.effort)))
            entry = dict(kind='model', step=step, effort=effort,
                         thinking_mode=effective_mode,
                         **({'model_id': model_id} if model_id is not None else {}),
                         allow_tools=not last, messages=list(messages),
                         text=turn.text, tool_calls=[dict(name=c.name, arguments=c.arguments) for c in turn.tool_calls],
                         finish=turn.finish, prompt_tokens=turn.usage.prompt_tokens,
                         completion_tokens=turn.usage.completion_tokens, cache_hit_tokens=turn.usage.cache_hit_tokens,
                         cache_miss_tokens=turn.usage.cache_miss_tokens)
            if budget_capped:
                entry['budget_capped'] = True
                entry['reserved_memory_calls'] = memory_reserve
            if step == 0:
                prev_model = next((item for item in reversed(calls) if item.get('kind') == 'model'), None)
                if prev_model is not None:
                    prev_effort = prev_model.get('effort')
                    entry['retry'] = True
                    entry['retry_from_effort'] = prev_effort
                    reason = downgrade_reason_for_transition(prev_model.get('empty_reason'), prev_effort, effort)
                    if reason is not None:
                        entry['downgrade_reason'] = reason
            if empty_reason is not None:
                entry['empty_reason'] = empty_reason
                if empty_reason == 'thinking_exhausted':
                    entry['thinking_exhausted'] = True
            if step_limit_hit:
                entry['step_limit'] = True
                entry['draft_finish'] = draft_finish
            calls.append(entry)
        if not turn.tool_calls or last:
            return Draft(turn.text if not turn.tool_calls else '', tuple(sources), step + 1,
                         draft_finish, tuple(names),
                         tuple(messages[len(context.messages):]), tuple(found), tuple(show),
                         evidence_store=store)
        messages.append(turn.assistant_message())
        for index, call in enumerate(turn.tool_calls):
            withheld = gated(call, route, state, ran=ran, in_step=index, failed=failed, query=query,
                             supported_tools=supported_tools)
            if withheld is None:
                withheld = malformed(call)
            if withheld is None:
                ran.append(query(call))
                if getattr(ports, 'emit_event', None) is not None:
                    emit(ports, status_event(call.name, locale=getattr(request, 'locale', 'en'), stage='lookup'))
                try:
                    result = ports.tools.call(call, request, state)
                except ToolFailed as failure:
                    result = ToolResult(str(failure).strip() or TOOL_FAILED, ok=False)
                if not result.ok and not (result.content or '').strip():
                    result = ToolResult(TOOL_FAILED, ok=False, sources=result.sources, show=result.show, sent=result.sent)
            else:
                result = ToolResult(withheld, ok=False)
            if withheld is None and not result.ok:
                failed.append(query(call))
            if result.ok:
                names.append(call.name)
                sources += result.sources
                # One card of a kind per answer, the latest: a model that corrects itself must not leave the first
                # destination under the answer (compose keeps the first card of a kind).
                kinds = {card.kind for card in result.show}
                show = [card for card in show if card.kind not in kinds] + list(result.show)
                if isinstance(result, DualFormResult):
                    store.add(call.name, result.evidence, sources=result.sources)
                    found.append(result.evidence_text())
                else:
                    store.add(call.name, result.content, sources=result.sources)
                    found.append(result.content)
            if calls is not None:
                calls.append(dict(kind='tool', step=step, name=call.name, arguments=call.arguments, ok=result.ok,
                                  withheld=withheld is not None, content=result.content, sent=result.sent))
            messages.append(dict(role='tool', tool_call_id=call.id, content=result.content))
    raise AssertionError('unreachable: the last step always returns')
