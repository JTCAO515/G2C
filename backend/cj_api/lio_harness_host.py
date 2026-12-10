"""The new Lio chain on the worker's RUN exit (#2687): where cj_api.lio_harness meets the old worker.

HarnessDispatch wraps the worker's `lio_planning` object. With CJ_LIO_HARNESS off (the default) it only passes every
call on. With it on for this account, one traveler message goes through lio_harness.handle_turn; a turn the new chain
does not take (planning, an unhandled program intent) is handed to the old object unchanged, before any metered call.

Nothing here opens a new exit: the model is called through the registered `model.tool_turn` operation and the tools
through `tool.place`, `tool.weather`, `tool.fact`, `tool.visitor_fact` and `tool.lio_city.1`, so metering,
authorization and the Memory fence are the worker's own. Their exceptions are not caught here, except a tool's own
ProviderUnknown / ProviderFailed, which becomes an error the model can act on (the operation's outcome stays in the
usage journal as recorded).

Three things come from the provider once its part of #2687 is on main, and are simply absent before it: the token
counts of each model call (native_reply['usage']), the thinking effort the intent names (ModelInput.effort, sent only
while CJ_LIO_HARNESS_EFFORT is 1), and a content-filter refusal as ModelTurn(finish='content_filter').

The turn's state is cj_api.lio_state.HarnessState (#2654): the account's one timeline, this stretch as history and
the days before it as a summary. The Memory mask (#2643, CJ_LIO_MEMORY_MASK) is applied to it by `memory_masker`, the
references of every earlier original it hands over go to the Memory fence with each model call, and what the turn
handed its models is recorded with the answer (`lio_context_given`), as the worker does for the old answer path.

What the wiring does not do, and where it goes:
- the system prompt still gets the provider's fixed suffix;
- the confirmed city comes from a short list of city names until the tools take a city themselves (#2735);
- the other hooks of HarnessState (the traveler file, the trip, write results, the safety items) are not passed yet:
  each comes with its own line's function. No Memory item reaches the model through this chain until then.
"""
from collections import OrderedDict
from contextlib import closing
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime
import hashlib
import json
import logging
import threading
from zoneinfo import ZoneInfo

from .lio_harness import Ports, TurnRequest, handle_turn, harness_enabled
from .lio_harness.data import City, ModelTurn, Source, ToolCall, ToolResult, Usage
from .lio_harness.switch import effort_enabled
from .lio_harness.cards import effect as show_effect
from .lio_harness.gate import safety_gate
from .lio_harness.router import route_intent
from .lio_harness.turn import BUILT_IN_PROGRAMS

_audit = logging.getLogger('cj_usage.audit')
CHINA = ZoneInfo('Asia/Shanghai')
BAD_ARGUMENTS = ('The arguments of this lookup were not valid, so it was not made. Use exactly the fields in the tool '
                 'definition, or answer without this lookup and say what you could not confirm.')
TOO_MANY_LOOKUPS = ('Too many lookups for one answer; this one was not made. Answer from the results you have and say what '
                    'they do not cover.')
LOOKUP_FAILED = ('This lookup failed just now and returned nothing. Answer from what you have and say what you could not '
                 'confirm; do not make the same lookup again.')
ACTIVITY = {'place': 'checking_places', 'weather': 'checking_weather', 'fact': 'checking_travel_information',
            'visitor_fact': 'checking_travel_information'}
# Stopgap (#2735 gives the tools a city of their own): the cities the place data covers, by the names a traveler
# writes. The name is only what is looked up; the confirmed city is what tool.lio_city.1 resolves it to.
CITY_TERMS = (('北京', ('beijing',)), ('上海', ('shanghai',)), ('成都', ('chengdu',)), ('杭州', ('hangzhou',)),
              ('西安', ("xi'an", 'xian')), ('广州', ('guangzhou',)), ('深圳', ('shenzhen',)), ('重庆', ('chongqing',)),
              ('南京', ('nanjing',)), ('苏州', ('suzhou',)), ('厦门', ('xiamen',)), ('青岛', ('qingdao',)),
              ('昆明', ('kunming',)), ('桂林', ('guilin',)))


# A city name that is part of another name is not where the traveler is: 南京路 is a street in Shanghai, 北京烤鸭 a dish.
NOT_THE_CITY = ('路', '东路', '西路', '南路', '北路', '中路', '街', '大道', '大街', '河', '门', '啤酒', '烤鸭', '菜', '话')
NOT_THE_CITY_WORDS = ('road', 'street', 'avenue', 'river', 'duck', 'beer', 'gate', 'cuisine', 'style', 'opera', 'dialect')
# ...unless the next word only begins like one: 成都街头小吃 is street food in Chengdu, 西安门票 a ticket in Xi'an.
# Only where the reading is not in doubt: 重庆路上 can be "on Chongqing Road" and 上海南京路线 "line … of Nanjing Road",
# so 路上 and 路线 stay out.
STILL_THE_CITY = ('街头', '街边', '门票', '菜市场')
STILL_THE_CITY_WORDS = ('street food', 'street snack')


def _last(text, term, followers, *, word=False):
    """Where `term` is written last in `text` as a city, or -1: an occurrence followed by one of `followers` is skipped."""
    position = len(text)
    while True:
        position = text.rfind(term, 0, position)
        if position < 0:
            return -1
        rest = text[position + len(term):]
        rest = rest.lstrip() if word else rest
        if not rest.startswith(followers) or rest.startswith(STILL_THE_CITY_WORDS if word else STILL_THE_CITY):
            return position


def _words(text):
    folded = text.casefold().replace('’', "'")
    return ' ' + ''.join(c if c.isalnum() or c == "'" else ' ' for c in folded) + ' '


def writes_a_city_name(text):
    """A city name of the table is written in this text at all, as a city or inside another name (南京路)."""
    words = _words(text)
    return any(name in text or any(' ' + alias + ' ' in words for alias in aliases) for name, aliases in CITY_TERMS)


def city_term(texts):
    """The city name written last, in the newest of these texts that names one (texts: newest first); else None."""
    for text in texts:
        words = _words(text)
        found = [(max(_last(text, name, NOT_THE_CITY),
                      *(_last(words, ' ' + alias + ' ', NOT_THE_CITY_WORDS, word=True) for alias in aliases)), name)
                 for name, aliases in CITY_TERMS]
        position, name = max(found)
        if position >= 0:
            return name
    return None


class _Run:
    """One RUN as the new chain writes it: the worker's state after each event, and how many metered calls were begun."""

    def __init__(self, worker, binding, state):
        self.worker, self.binding, self.state, self.first = worker, binding, state, state
        self.model_calls = self.step_tools = self.begun = self.lookups = 0
        self.refs = ()  # the earlier originals whose text is in the model input: the Memory fence checks them

    def event(self, kind, value=''):
        self.state = self.worker._event(self.binding, self.state, kind, value)


class WorkerModel:
    """ModelPort over the registered `model.tool_turn` operation."""

    def __init__(self, run, profile):
        self.run, self.profile = run, profile

    def complete(self, request):
        from dataclasses import fields
        from cj_agent import provider
        from .real_services import ModelInput
        run = self.run
        # Only with the provider part of #2687 on main does ModelInput take an effort; only with the switch on is it sent.
        named = ({'effort': request.effort} if effort_enabled() and any(f.name == 'effort' for f in fields(ModelInput)) else {})
        filtered = getattr(provider, 'content_filtered', None)
        messages = [dict(message) for message in request.messages]
        # As the old answer path does: the erasure fence gets the references of every earlier original it is sent.
        if run.refs:
            run.worker._model_history(run.binding, messages, request.system, message_refs=run.refs)
        else:
            run.worker._model_history(run.binding, messages, request.system)
        native_reply = {}
        key = 'model.tool_turn.' + str(run.model_calls)
        run.model_calls += 1
        run.begun += 1
        run.step_tools = 0
        # confirmed_destination stays True so the tool list is the same on every call; the harness loop withholds a city
        # tool while no city is confirmed.
        chunks = run.worker._registered_stream(run.binding, key, 'model.tool_turn', ModelInput(
            messages, request.system, run.worker.provider, native_reply, final_answer=not request.allow_tools,
            turn_profile=self.profile, lio_answer=True, national=True, confirmed_destination=True, **named))
        text, called = [], False
        try:
            with closing(chunks):
                for chunk in chunks:
                    if 'assistant' in native_reply:
                        called = True
                    elif chunk:
                        text.append(chunk)
        except provider.ProviderUnknown as error:
            if filtered is None or filtered(error) is not True:
                raise
            # The supplier withheld the output for its content. The attempt stays unknown in the usage journal, as it
            # always did; the turn goes on to its fixed lead or the conservative answer (#2661).
            _audit.info('LIO_HARNESS_MODEL_FILTERED run_id=%s step=%d', run.binding.run_id, request.step)
            return ModelTurn(finish='content_filter')
        counts = native_reply.get('usage') or {}
        # By name (#2814 review P2-U: by position the reasoning count landed in cache_miss_tokens). The misses are the
        # input the cache did not cover; unknown when the provider gave no cache count. Reasoning tokens are not kept.
        prompt, cached = counts.get('input_tokens') or 0, counts.get('cached_tokens')
        usage = Usage(prompt_tokens=prompt, completion_tokens=counts.get('output_tokens') or 0, cache_hit_tokens=cached,
                      cache_miss_tokens=None if cached is None else max(prompt - cached, 0))
        if not called:
            return ModelTurn(''.join(text), usage=usage)
        assistant = native_reply['assistant']
        return ModelTurn(message=assistant, usage=usage, tool_calls=tuple(
            ToolCall(call['id'], call['function']['name'], call['function']['arguments']) for call in assistant['tool_calls']))


class WorkerTools:
    """ToolPort over the registered tool operations, with the old chain's projection of each result."""

    def __init__(self, run, city, chinese):
        self.run, self.city, self.chinese = run, city, chinese

    def definitions(self):
        return tuple(self.run.worker.tools.national_tools)

    def query(self, call):
        """What the call asks once normalised as `call` runs it (canonical_tool): two calls that differ only in how the
        model wrote the same lookup are one lookup, metered once (#2814 review R-4). A call it cannot normalise is just
        itself (`call` answers it with BAD_ARGUMENTS)."""
        from cj_agent.provider import ProviderUnknown
        from .lio_harness.loop import query_of
        from .real_services import canonical_tool
        try:
            name, arguments = canonical_tool(call.name, call.arguments, city=self.city)
            return name, json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
        except (ProviderUnknown, ValueError, KeyError, TypeError, StopIteration):
            return query_of(call)

    def call(self, call, request, state):
        from cj_agent.provider import ProviderFailed, ProviderUnknown
        from cj_message.lio_context import LioToolProgress
        from cj_usage.authorization_budget import canonical
        from .real_services import canonical_tool
        run = self.run
        try:
            name, arguments = canonical_tool(call.name, call.arguments, city=self.city)
        except (ProviderUnknown, ValueError, KeyError, TypeError, StopIteration):
            return ToolResult(BAD_ARGUMENTS, ok=False)
        # The old chain's allowance for one RUN, the city lookup included (real_services.MAX_TOOLS_PER_RUN).
        from .lio_harness.loop import MAX_CALLS_PER_TURN
        if run.lookups >= MAX_CALLS_PER_TURN:
            return ToolResult(TOO_MANY_LOOKUPS, ok=False)
        run.lookups += 1
        key = 'tool.' + str(run.model_calls - 1) + '.' + str(run.step_tools)
        run.step_tools += 1
        run.begun += 1
        reference = 'op-' + hashlib.sha256((run.binding.run_id + '\0' + key).encode()).hexdigest()
        argument = (arguments, reference, self.city) if self.city is not None else (arguments, reference)
        pieces = []
        try:
            with closing(run.worker._registered_stream(run.binding, key, 'tool.' + name, argument,
                                                       progress=LioToolProgress(key, ACTIVITY[name]))) as stream:
                for part in stream:
                    if isinstance(part, LioToolProgress):
                        run.event('effect_committed', part.effect())
                    else:
                        pieces.append(part)
        except (ProviderUnknown, ProviderFailed) as error:
            run.event('effect_committed', LioToolProgress(key, None).effect())
            _audit.info('LIO_HARNESS_TOOL_FAILED run_id=%s tool=%s error=%s', run.binding.run_id, name, type(error).__name__)
            return ToolResult(LOOKUP_FAILED, ok=False)
        run.event('effect_committed', LioToolProgress(key, None).effect())
        data = json.loads(''.join(pieces))
        if name == 'place' and data.get('provider_code') == '10012':
            # As the old chain (#2878): the RUN fails, but not silently; the supplier code and the tool name only, never
            # the key, the request or the traveler's words.
            _audit.warning('LIO_TOOL_PROVIDER_DENIED run_id=%s code=10012 tool=%s', run.binding.run_id, call.name)
            raise ProviderFailed('place service permission denied; operator action required')
        result, sources = self._project(key, name, data, arguments)
        content = canonical(dict(results=[dict(index=0, name=call.name, tool=name, result=result)])).decode()
        return ToolResult(content, sources=sources)

    def _project(self, key, name, data, arguments):
        """What the model reads and the sources the traveler sees, as RealTools.answer shapes them."""
        from urllib.parse import urlencode
        from .real_services import _lio_tool_result
        chinese = self.chinese
        if name == 'visitor_fact':
            sources = tuple(Source(key + ':' + entry['id'], ('旅行信息（' + entry['checked_on'] + '核对）' if chinese else
                                                           'Travel guidance (checked ' + entry['checked_on'] + ')'),
                                   entry['source_urls'][0]) for entry in data['entries'])
            return dict(data_origin=data['data_origin'], status=data['status'], entries=[
                dict(text=entry['text_zh' if chinese else 'text_en'], source_urls=entry['source_urls'],
                     checked_on=entry['checked_on'], expires_on=entry['expires_on']) for entry in data['entries']]), sources
        public = None
        if name == 'place':
            origin = data.get('source')
            if origin is not None and origin['endpoint']:
                received = origin['received_at']
                title, url = ('高德地图', 'Amap'), None
                if data['routes']:
                    route = data['query']
                    url = 'https://uri.amap.com/navigation?' + urlencode({
                        'from': route['origin']['coordinate']['raw'], 'to': route['destination']['coordinate']['raw'],
                        'mode': {'walking': 'walk', 'driving': 'car'}[route['mode']], 'callnative': 0})
                    title = ('高德地图路线', 'Amap directions')
                elif len(data['places']) == 1 and (point := data['places'][0]['coordinate']['value']) is not None:
                    url = 'https://uri.amap.com/marker?' + urlencode({'position': point['raw']})
                public = dict(title=title[0] if chinese else title[1], url=url,
                              observed_at=received['iso8601'] if received is not None else None)
        elif data['source_url']:
            title = {'weather': ('高德天气', 'Amap Weather'), 'fact': ('国家移民管理局', 'National Immigration Administration')}[name]
            public = dict(title=title[0] if chinese else title[1], url=data['source_url'] if name == 'fact' else None,
                          observed_at=data['retrieved_at'])
        sources = () if public is None else (Source(key, public['title'], public['url'], public['observed_at']),)
        return _lio_tool_result(name, data, public, chinese, arguments), sources


# The turn being loaded, for `memory_masker` (HarnessState calls it with the database, the scope and the turns only):
# (the RUN's binding, the locale of the placeholder). A context variable set around `load` and reset after it, so two
# RUNs never see each other's; unset, the masker decides nothing.
_LOADING = ContextVar('lio_harness_loading', default=None)
_STATES, _STATES_LOCK = OrderedDict(), threading.Lock()   # (id(database), id(mask)) -> (database, mask, HarnessState)
_STATES_KEPT = 8  # the worker has one database; more only in tests


def shared_state(database, mask):
    """The process's one HarnessState for this database and id mask. The worker builds its host again for every scope
    on every loop, and the state must outlive that: it remembers each stretch's snapshot key between turns
    (prefix_break). Its tables are keyed by scope and locked, so the scopes' threads may share it."""
    from .lio_state import HarnessState
    with _STATES_LOCK:
        held = _STATES.get((id(database), id(mask)))
        if held is None or held[0] is not database or held[1] is not mask:
            held = _STATES[id(database), id(mask)] = (database, mask, HarnessState(database, masker=memory_masker, id_mask=mask))
            while len(_STATES) > _STATES_KEPT:
                _STATES.popitem(last=False)
        return held[2]


def memory_masker(database, scope, turns):
    """HarnessState's `masker` over the R line's rules (cj_api.lio_memory_mask, #2643): the earlier turns as the models
    may see them, or None when the switch is off or the mask cannot be decided (HarnessState then sends all or nothing).

    The turns are handed to read_mask conversation by conversation (this RUN's conversation with its own binding;
    another one up to the newest of these turns), and read_mask weighs each against the whole account (#3016): every
    conversation's erased originals, stopped origins and records, so a reply that saw another conversation's turn is
    withheld when that turn's original or reply is. A turn it drops (an erased original) is left out; an original that
    is the origin of a stopped item becomes the placeholder and loses its reply; a reply that may repeat a stopped
    item or original is withheld (the turn then reads as unanswered). A RUN handed another conversation's turns is
    recorded complete by HarnessState.load, like any other, except when the account is past read_mask's MAX_SCAN:
    then read_mask weighs each conversation on its own, as before #3016 (`Mask.within_conversation`), the turns are
    returned as `WithinConversation` and HarnessState.load records such a RUN incomplete (B1 of #3023).

    All the masks must be of one Memory epoch, and that epoch must still be current after the last one was read (the
    reply texts were read before): a stop committed in between gives None."""
    from types import SimpleNamespace
    from cj_memory.given import mask_enabled
    if not mask_enabled():
        return None
    from .lio_memory_mask import PLACEHOLDER, log, read_mask, still_current
    loading = _LOADING.get()
    if loading is None:
        return None   # not called from this module's load: no binding and no placeholder language, so nothing is decided
    current, locale = loading
    run_id = current.run_id
    groups = {}
    for turn in turns:
        groups.setdefault((turn.conversation_id, turn.generation), []).append(turn)
    masks, binding = {}, None
    for (conversation, generation), group in groups.items():
        here = (conversation, generation) == (current.conversation_id, current.generation)
        binding = SimpleNamespace(scope=scope, run_id=run_id, conversation_id=conversation, generation=generation,
                                  message_sequence=current.message_sequence if here
                                  else max(turn.sequence for turn in group) + 1)
        mask = read_mask(database, binding, [dict(conversation_id=turn.conversation_id, generation=turn.generation,
                                                  sequence=turn.sequence, message_id=turn.message_id,
                                                  input_sha256=turn.input_sha256) for turn in group])
        if mask is None:
            return None
        masks[conversation, generation] = mask
    if not masks:
        return ()
    if len({mask.epoch for mask in masks.values()}) != 1 or not still_current(database, binding, mask):
        _audit.info('LIO_MEMORY_MASK_STALE run_id=%s', run_id)
        return None
    placeholder = PLACEHOLDER['zh' if locale == 'zh' else 'en']
    kept = []
    for turn in turns:
        mask = masks[turn.conversation_id, turn.generation]
        if turn.message_id in mask.dropped:
            continue
        if turn.message_id in mask.masked:
            turn = replace(turn, text=placeholder, reply=None)
        elif turn.message_id in mask.withheld:
            turn = replace(turn, reply=None)
        kept.append(turn)
    for key, mask in masks.items():   # counts only, one line per conversation
        log(binding, mask, sum(1 for turn in kept if (turn.conversation_id, turn.generation) == key and turn.reply is not None))
    if any(mask.within_conversation for mask in masks.values()):
        from .lio_state import WithinConversation
        return WithinConversation(kept)
    return tuple(kept)


class _Loaded:
    """handle_turn's StatePort for one turn: the state was read once, before the city was confirmed."""

    def __init__(self, state, inner):
        self.state, self.inner = state, inner

    def load(self, request):
        return self.state

    def commit(self, request, result):
        self.inner.commit(request, result)


def slim_trace(trace):
    """The turn trace as the trace store gets it (#2646). Every registered call already has its own row there with its
    exact input and output, so a call here keeps only what ties it to that row (the operation key, within this RUN)
    and what the row does not have: the step, the effort, the token counts, and for a tool what was asked and what
    the model was told (a withheld call has no row at all)."""
    # A call the tool port answered without dispatching (arguments refused, allowance used up) has no row either.
    undispatched = (BAD_ARGUMENTS, TOO_MANY_LOOKUPS)
    calls, model_index, tool_index = [], -1, 0
    for call in trace.get('calls', ()):
        if call['kind'] == 'model':
            model_index, tool_index = model_index + 1, 0
            calls.append(dict(kind='model', key='model.tool_turn.' + str(model_index), step=call['step'], effort=call['effort'],
                              allow_tools=call['allow_tools'], finish=call['finish'], text_chars=len(call['text']),
                              tool_calls=call['tool_calls'], prompt_tokens=call['prompt_tokens'],
                              completion_tokens=call['completion_tokens'], cache_hit_tokens=call['cache_hit_tokens'],
                              cache_miss_tokens=call['cache_miss_tokens']))
        else:
            key = None
            if not call['withheld'] and not (call['ok'] is False and call['content'] in undispatched):
                key, tool_index = 'tool.' + str(model_index) + '.' + str(tool_index), tool_index + 1
            calls.append(dict(kind='tool', key=key, step=call['step'], name=call['name'], arguments=call['arguments'],
                              ok=call['ok'], withheld=call['withheld'], content=call['content']))
    return {**trace, 'calls': calls} if 'calls' in trace else dict(trace)


class TraceStore:
    """TracePort over cj_trace.record (#2646): one `harness.turn` note per turn, masked and stored there. Before the
    trace package is on main, and for an account it does not trace, nothing happens."""

    def __init__(self, binding):
        self.binding = binding

    def record(self, trace):
        try:
            import cj_trace
        except ImportError:
            return
        try:
            cj_trace.record(self.binding, 'note', 'harness.turn', input=slim_trace(trace), output=trace.get('outcome'),
                            status='ok', meta={key: trace.get(key) for key in ('chain', 'prompt', 'intents')})
        except Exception as error:
            # Best effort: an answer already paid for is never lost to its own trace.
            _audit.info('LIO_HARNESS_TRACE_FAILED run_id=%s error=%s', self.binding.run_id, type(error).__name__)


class HarnessDispatch:
    def __init__(self, legacy, database, *, enabled=harness_enabled, mask=None, memory_intent=None, programs=None, trace=None,
                 state=None):
        self._old, self.database = legacy, database
        self._enabled, self._mask = enabled, mask
        self._memory_intent, self._programs, self._trace = memory_intent, dict(programs or {}), trace
        # `mask` (#2661 S-5) is applied to the earlier turns there and to the current message here, so each is the same
        # bytes every time it is sent.
        self._state = shared_state(database, mask) if state is None else state

    def __getattr__(self, name):
        # Everything but `execute` is the old object's: scene_context, answer_context, safety_originals, legacy, ...
        # (`_old` itself is read without coming back here, so a copy that has no state yet fails plainly.)
        try:
            old = object.__getattribute__(self, '_old')
        except AttributeError:
            raise AttributeError(name) from None
        return getattr(old, name)

    def execute(self, worker, binding, state, text, original):
        if not self._enabled(binding.scope):
            return self._old.execute(worker, binding, state, text, original)
        run = _Run(worker, binding, state)
        try:
            result = self._turn(run, text, original)
        except Exception as error:
            from cj_agent.worker import _NEVER_SWALLOWED
            if isinstance(error, _NEVER_SWALLOWED) or run.begun or run.state is not run.first:
                raise
            # Nothing metered was begun and nothing was written: the old chain answers, as if the switch were off.
            self._log(binding, 'error:' + type(error).__name__, None)
            result = None
        if result is None:
            answered = self._old.execute(worker, binding, state, text, original)
            if answered is None:
                # The old planning object did not take it either, so the worker's old ordinary answer path answers. Its own
                # line (not LIO_HARNESS_TURN, whose one line per turn is already written): retirement batch 1 (#2657) waits
                # until no turn is answered this way.
                _audit.info('LIO_LEGACY_PATH run_id=%s path=ordinary', binding.run_id)
            return answered
        return run.state

    def _log(self, binding, outcome, intent):
        _audit.info('LIO_HARNESS_TURN run_id=%s outcome=%s intent=%s', binding.run_id, outcome, intent or '-')

    def _profile(self, worker, binding):
        """The answer-turn profile this account already has, or None: the new chain needs a native, incremental turn
        and the nationwide tools."""
        from cj_agent.provider import M4_NATIVE_TURN_BUFFERED, M4_NATIVE_TURN_STREAM
        from .local_app import ISSUER, scope_for
        tools = worker.tools
        if tools is None or binding.scope not in {scope_for(ISSUER, subject) for subject in tools.services.national_subjects}:
            return None
        # A RUN bound to runtime candidate text has its answer prompt rewritten from the old prompt's own anchors; the
        # new prompt has none of them and every call would end unknown. The candidate is not on worker.tools: it is on
        # a copy made for that RUN, and what the RUN carries is its exit's registry (runtime_run_requests,
        # LocalBudgetRouter.for_run). So the new chain takes a RUN only when its exits are the worker's own, each one:
        # a registry bound or wrapped for the RUN (a candidate, the simulator), or an exit with no
        # registry, stays on the old chain.
        registry = getattr(getattr(worker, 'budget_exit', None), 'registrations', None)
        own = getattr(tools, 'registrations', None)
        if (registry is None or own is None or dict(registry) != dict(own)
                or getattr(tools, 'runtime_fragments', None) is not None):
            return None
        if binding.scope in tools.buffered_streaming_scopes:
            return M4_NATIVE_TURN_BUFFERED
        if binding.scope in tools.streaming_scopes:
            return M4_NATIVE_TURN_STREAM
        return None

    def _turn(self, run, text, original):
        """The finished turn's result, written to the RUN; None when the old chain is to answer."""
        worker, binding = run.worker, run.binding
        profile = self._profile(worker, binding)
        if profile is None:
            self._log(binding, 'declined:profile', None)
            return None
        today = original.question_day or datetime.now(CHINA).date()
        # The same masking the history gets (#2661 S-5), so this message is byte-identical when it becomes history.
        request = TurnRequest(binding.run_id, binding.scope, binding.message_id, text if self._mask is None else self._mask(text),
                              original.locale, today)
        # The state is read once, here: under the Memory mask when CJ_LIO_MEMORY_MASK is on (memory_masker), and
        # noted for this RUN's lio_context_given record as it is read (#2643; the worker began the record and this
        # runs in its call, inside running(run_id)). A turn that then goes back to the old chain keeps those notes:
        # the old chain adds its own and the worker records both, which can only withhold more later, never less.
        inner = self._state
        loading = _LOADING.set((binding, original.locale))
        try:
            state = inner.load(request)
        finally:
            _LOADING.reset(loading)
        # As the old answer path does: the erasure fence gets the reference of every earlier original handed over.
        # No record of them (the load found no current message) is not "none": no model is called on this chain.
        refs = inner.refs(request)
        if refs is None:
            raise LookupError('the state has no record of what it handed over')
        run.refs = tuple(refs)
        programs = {**BUILT_IN_PROGRAMS, **self._programs}
        # Routed once here, by rules only, so a turn that goes back to the old chain has begun no metered call.
        route = route_intent(request, state, safety_gate(request, state), memory_intent=self._memory_intent)
        channel = route.intent.channel
        if channel == 'legacy' or channel == 'program' and route.intent.key not in programs:
            self._log(binding, 'declined:' + ('legacy_intent' if channel == 'legacy' else 'no_program'), route.intent.key)
            return None
        city = self._city(run, request, state) if channel in ('model', 'fixed') else None
        # Only a city the registered lookup confirmed in this RUN counts: the tools are given that one, or none.
        state = replace(state, city=None if city is None else City(city.name, city.adcode))
        ports = Ports(state=_Loaded(state, inner), model=WorkerModel(run, profile),
                      tools=WorkerTools(run, city, original.locale == 'zh'),
                      trace=self._trace if self._trace is not None else TraceStore(binding),
                      programs=self._programs, memory_intent=self._memory_intent, shows_cards=True)
        result = handle_turn(request, ports)
        if not result.handled:
            # Only a program that could not answer gets here, and it has begun nothing (the city is not looked up for it).
            if run.begun or run.state is not run.first:
                raise RuntimeError('the new chain declined after it had begun')
            self._log(binding, 'declined:' + str(result.reason), route.intent.key)
            return None
        from cj_message.lio_context import LioCitation
        from .lio_harness.failure import conservative_text
        for source in result.reply.sources:
            run.event('effect_committed', LioCitation(source.key, source.title, source.url, source.observed_at).effect())
        # LIO-answer-rich.2 (#2836): the reply's catalogue cards, one effect, after the sources and before the text, so a
        # reader never sees the text of a reply whose cards are still to come. Written whatever App reads it later; a
        # reply with no card that passes the catalogue writes none. Older images ignore the prefix.
        shown = show_effect(result.reply.cards)
        if shown is not None:
            run.event('effect_committed', shown)
        run.event('text_delta', result.reply.text if result.reply.text.strip() else conservative_text(request))
        self._record_given(run)
        # As the old answer path ends: the memory extraction of this traveler message is sent before the RUN completes
        # and published after. A fixed program reply (who are you) carries none, as in the old chain. Nor does a turn
        # whose answer the supplier withheld for its content: the old chain's RUN ends unknown there and extracts
        # nothing, and a message refused for its content is not one to learn from (#2814 review, ninth round).
        filtered = any(call.get('kind') == 'model' and call.get('finish') == 'content_filter'
                       for call in result.trace.get('calls', ()))
        memory = getattr(worker, 'lio_memory', None)
        publish = (memory.extract(worker, binding) if memory is not None and channel != 'program' and not filtered
                   and getattr(worker, 'lio_no_memory_extract', None) != binding.run_id else None)
        run.event('completed')
        if publish is not None:
            publish()
        self._log(binding, result.trace.get('outcome', 'answered'), route.intent.key)
        return result

    def _record_given(self, run):
        """P-3 follow-up (#2643): which earlier originals and replies this answer's models were handed, written with
        the answer as the worker writes it for the old answer path (this chain completes the RUN itself, so the
        worker's own write is never reached). Nothing unless the worker began the record (CJ_LIO_MEMORY_MASK on).
        `memory=False`: this chain hands the model no Memory item (the traveler file is not passed yet; when it is,
        this must say so). A failure never touches the answer: that reply then keeps the rule before records."""
        from cj_agent.worker import _NEVER_SWALLOWED
        from cj_memory.given import mask_enabled
        if not mask_enabled():
            return
        try:
            from cj_message.lio_context_given import take
            record = take(run.binding.run_id, memory=False)
            if record is not None:
                run.event('effect_committed', record)
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            _audit.info('LIO_CONTEXT_GIVEN_UNAVAILABLE run_id=%s error=%s', run.binding.run_id, type(error).__name__)

    def _city(self, run, request, state):
        """The confirmed destination: the city named last (this message, then the earlier ones of this stretch as the
        models see them, then the city the conversation's stored planning context resolved), confirmed by the
        registered city lookup to exactly one place; else None."""
        from cj_agent.provider import ProviderFailed, ProviderUnknown
        from .lio_city import CityReference
        term = city_term((request.text,))
        if term is None:
            # This message writes a city name only inside another name (南京路, Beijing duck): which city it is about is
            # not known, and an older message's city is not it (review of #2814: 成都… after "我上周在北京" became
            # Beijing). No city is the safe side: a city tool is withheld and the model asks.
            if writes_a_city_name(request.text):
                return None
            # The masked history, never the originals behind it: a placeholder names no city.
            said = [turn.text for turn in reversed(state.history) if turn.role == 'traveler']
            term = city_term(said) or (state.city.name if state.city is not None else None)
        if term is None:
            return None
        run.begun += 1
        run.lookups += 1
        try:
            resolution = run.worker.tools.resolve_city(run.worker, run.binding, dict(query=term, normalized_name=None, province=None))
        except (ProviderUnknown, ProviderFailed) as error:
            _audit.info('LIO_HARNESS_TOOL_FAILED run_id=%s tool=lio_city error=%s', run.binding.run_id, type(error).__name__)
            return None
        if resolution.get('status') != 'resolved' or len(resolution['candidates']) != 1:
            return None
        from dataclasses import asdict
        from .lio_weather import CITY_EFFECT
        city = CityReference(**resolution['candidates'][0])
        # The same effect the old planning step writes when it confirms a city.
        run.event('effect_committed', CITY_EFFECT + json.dumps(asdict(city), ensure_ascii=False, separators=(',', ':')))
        return city
