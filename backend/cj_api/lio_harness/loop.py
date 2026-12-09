"""Step 5: the bounded tool loop. The model calls tools and writes a draft; code decides how many steps there are,
which tools this intent may use, and what a failed call tells the model (#2655: a tool error never voids the turn)."""
import json

from .data import Draft, ModelRequest, ToolResult

NOT_FOR_THIS = ('This tool is not used for this kind of question. Answer from the fact cards and results you have, '
                'and say what you could not confirm.')
NEEDS_CITY = ('No destination city is confirmed yet, so this lookup cannot run. If the answer depends on the city, ask '
              'the traveler which city in one question; otherwise answer without this lookup.')
ALREADY_LOOKED_UP = ('This exact lookup was already made earlier in this answer; nothing new was looked up. Answer from '
                     'the earlier result and say what it does not cover.')
TOO_MANY = ('Too many lookups for one answer; this one was not made. Answer from the results you have and say what '
            'they do not cover.')
_CITY_TOOLS = ('place_search', 'place_detail', 'place_route', 'weather')
# The old chain's allowances (real_services.MAX_TOOLS_PER_RUN, one to four calls a round), kept as they were.
MAX_CALLS_PER_TURN = 8
MAX_CALLS_PER_STEP = 4


def query_of(call):
    """What a lookup asks, whatever order the model wrote its arguments in."""
    try:
        return call.name, json.dumps(json.loads(call.arguments), sort_keys=True, ensure_ascii=False)
    except ValueError:
        return call.name, call.arguments


def gated(call, route, state, *, ran=(), in_step=0):
    """The error a withheld call returns, or None when the call may run. `ran` holds the (name, arguments) pairs that
    already ran in this turn and `in_step` how many calls this model step made before this one."""
    if call.name not in route.intent.tools:
        return NOT_FOR_THIS
    if call.name in _CITY_TOOLS and state.city is None:
        return NEEDS_CITY
    if query_of(call) in ran:
        return ALREADY_LOOKED_UP
    if len(ran) >= MAX_CALLS_PER_TURN or in_step >= MAX_CALLS_PER_STEP:
        return TOO_MANY
    return None


def run_loop(context, route, ports, request, state, *, effort=None, calls=None, ran=None):
    """Returns the Draft. `calls` collects one trace record per model call and tool call. `ran` is the list of lookups
    already made in this turn; a retry passes the same list on, so the allowance and the no-repeat rule hold per turn."""
    messages = list(context.messages)
    effort = effort or route.intent.effort
    sources, names = [], []
    ran = [] if ran is None else ran
    for step in range(route.intent.step_limit):
        last = step == route.intent.step_limit - 1
        asked = ModelRequest(context.system, context.tools, tuple(messages), effort=effort, allow_tools=not last, step=step)
        turn = ports.model.complete(asked)
        if calls is not None:
            calls.append(dict(kind='model', step=step, effort=effort, allow_tools=not last, messages=list(messages),
                              text=turn.text, tool_calls=[dict(name=c.name, arguments=c.arguments) for c in turn.tool_calls],
                              finish=turn.finish, prompt_tokens=turn.usage.prompt_tokens,
                              completion_tokens=turn.usage.completion_tokens, cache_hit_tokens=turn.usage.cache_hit_tokens,
                              cache_miss_tokens=turn.usage.cache_miss_tokens))
        if not turn.tool_calls or last:
            return Draft(turn.text if not turn.tool_calls else '', tuple(sources), step + 1,
                         turn.finish if not turn.tool_calls else 'step_limit', tuple(names),
                         tuple(messages[len(context.messages):]))
        messages.append(turn.assistant_message())
        for index, call in enumerate(turn.tool_calls):
            withheld = gated(call, route, state, ran=ran, in_step=index)
            if withheld is None:
                ran.append(query_of(call))
                result = ports.tools.call(call, request, state)
            else:
                result = ToolResult(withheld, ok=False)
            if result.ok:
                names.append(call.name)
                sources += result.sources
            if calls is not None:
                calls.append(dict(kind='tool', step=step, name=call.name, arguments=call.arguments, ok=result.ok,
                                  withheld=withheld is not None, content=result.content))
            messages.append(dict(role='tool', tool_call_id=call.id, content=result.content))
    raise AssertionError('unreachable: the last step always returns')
