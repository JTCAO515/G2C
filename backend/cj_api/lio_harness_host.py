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

What the wiring does not do, and where it goes:
- the system prompt still gets the provider's fixed suffix;
- the confirmed city comes from a short list of city names until the tools take a city themselves (#2735).
"""
from contextlib import closing
from dataclasses import replace
from datetime import datetime
import hashlib
import json
import logging
from zoneinfo import ZoneInfo

from .lio_harness import Ports, TurnRequest, handle_turn, harness_enabled
from .lio_harness.data import City, HistoryTurn, ModelTurn, Source, ToolCall, ToolResult, TurnState, Usage
from .lio_harness.switch import effort_enabled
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
        usage = Usage(counts.get('input_tokens') or 0, counts.get('output_tokens') or 0,
                      counts.get('cached_tokens'), counts.get('reasoning_tokens'))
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


class ConversationState:
    """The smallest StatePort: this conversation's traveler messages and Lio's replies, read the way the old chain reads
    them. The stretch snapshot, the day summaries, the traveler file and the trip come with #2654 (cj_api.lio_state)."""

    def __init__(self, planning, database, binding, original):
        self.planning, self.database, self.binding, self.original = planning, database, binding, original

    def load(self, request, mask=None):
        """(state, the conversation's planning context, the references of the earlier originals in the history)."""
        from .lio_dialogue_history import alternate, read_answers
        from .lio_planning_grounding import PlanningTurn
        texts, refs, previous = self.planning.context(self.binding, PlanningTurn(request.text, request.today), answer_only=True)
        texts = list(texts)
        replies, answered = read_answers(self.database, self.binding, [ref['message_id'] for ref in refs])
        earlier = alternate([], texts, refs, replies, answered, request.locale)[:-1]
        # The traveler's earlier words get the same masking as the current message, so each is the same bytes on
        # every turn it is sent.
        history = tuple(HistoryTurn('traveler', message['content'] if mask is None else mask(message['content']))
                        if message['role'] == 'user' else HistoryTurn('lio', message['content']) for message in earlier)
        waiting = type(previous) is dict and previous.get('status') == 'needs_details'
        return TurnState(history=history, legacy_planning_open=waiting), previous, tuple(refs)

    def commit(self, request, result):
        pass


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
    def __init__(self, legacy, database, *, enabled=harness_enabled, mask=None, memory_intent=None, programs=None, trace=None):
        self._old, self.database = legacy, database
        self._enabled, self._mask = enabled, mask
        self._memory_intent, self._programs, self._trace = memory_intent, dict(programs or {}), trace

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
            return self._old.execute(worker, binding, state, text, original)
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
        # The Memory mask (#2643, CJ_LIO_MEMORY_MASK): with it on, the old answer path leaves erased originals out of
        # what it sends the model, masks the origin of a stopped item, withholds replies that may repeat one, and
        # records which items each answer was given. The history read here does none of that yet (it comes with
        # cj_api.lio_state), so while the mask is on every turn stays on the old chain.
        from cj_memory.given import mask_enabled
        if mask_enabled():
            self._log(binding, 'declined:memory_mask', None)
            return None
        today = original.question_day or datetime.now(CHINA).date()
        # The same masking the history gets (#2661 S-5), so this message is byte-identical when it becomes history.
        request = TurnRequest(binding.run_id, binding.scope, binding.message_id, text if self._mask is None else self._mask(text),
                              original.locale, today)
        inner = ConversationState(getattr(self._old, 'legacy', self._old), self.database, binding, original)
        state, previous, run.refs = inner.load(request, self._mask)
        programs = {**BUILT_IN_PROGRAMS, **self._programs}
        # Routed once here, by rules only, so a turn that goes back to the old chain has begun no metered call.
        route = route_intent(request, state, safety_gate(request, state), memory_intent=self._memory_intent)
        channel = route.intent.channel
        if channel == 'legacy' or channel == 'program' and route.intent.key not in programs:
            self._log(binding, 'declined:' + ('legacy_intent' if channel == 'legacy' else 'no_program'), route.intent.key)
            return None
        city = self._city(run, request, state, previous) if channel in ('model', 'fixed') else None
        if city is not None:
            state = replace(state, city=City(city.name, city.adcode))
        ports = Ports(state=_Loaded(state, inner), model=WorkerModel(run, profile),
                      tools=WorkerTools(run, city, original.locale == 'zh'),
                      trace=self._trace if self._trace is not None else TraceStore(binding),
                      programs=self._programs, memory_intent=self._memory_intent)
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
        run.event('text_delta', result.reply.text if result.reply.text.strip() else conservative_text(request))
        # As the old answer path ends: the memory extraction of this traveler message is sent before the RUN completes
        # and published after. A fixed program reply (who are you) carries none, as in the old chain.
        memory = getattr(worker, 'lio_memory', None)
        publish = (memory.extract(worker, binding) if memory is not None and channel != 'program'
                   and getattr(worker, 'lio_no_memory_extract', None) != binding.run_id else None)
        run.event('completed')
        if publish is not None:
            publish()
        self._log(binding, result.trace.get('outcome', 'answered'), route.intent.key)
        return result

    def _city(self, run, request, state, previous):
        """The confirmed destination: the city named last (this message, then earlier ones, then the conversation's
        planning context), resolved by the registered city lookup to exactly one place; else None."""
        from cj_agent.provider import ProviderFailed, ProviderUnknown
        from .lio_city import CityReference
        from .local_lio_national import context_city
        term = city_term((request.text,))
        if term is None:
            # This message writes a city name only inside another name (南京路, Beijing duck): which city it is about is
            # not known, and an older message's city is not it (review of #2814: 成都… after "我上周在北京" became
            # Beijing). No city is the safe side: a city tool is withheld and the model asks.
            if writes_a_city_name(request.text):
                return None
            said = [turn.text for turn in reversed(state.history) if turn.role == 'traveler']
            term = city_term(said) or context_city(previous)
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
